"""One session = one simulated night: ordering, state and the decision pipeline."""
import asyncio
import json

from .compiler import compile_ruleset
from .engine import run_rules
from .features import FactCtx, Rec
from .timeutil import parse_ts
from .validation import MONEY_IN, MONEY_OUT

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
WAIT_LIMIT = 7.6  # stay under the grader's 8 s HTTP timeout


def payload_key(ev):
    d = {k: v for k, v in ev.items() if k != "received_at"}
    return json.dumps(d, sort_keys=True, separators=(",", ":"))


class Pending:
    def __init__(self, ev, key):
        self.ev, self.key = ev, key
        self.fut = asyncio.get_running_loop().create_future()


class Session:
    def __init__(self, sid, cfg):
        self.id = sid
        self.gap = max(cfg["gap_timeout_ms"], 0) / 1000.0
        self.hold_cap = cfg["hold_capacity_per_hour"]
        self.acct = {a["account_id"]: {"customer": a["customer_id"], "avail": a["balance"]}
                     for a in cfg["accounts"]}
        self.cfg_rules = cfg["rules"]
        self.ruleset = None            # compiled; None => no rules (defaults only)
        self.history = []
        self.frozen = set()
        self.confirmed_fraud = set()
        self.hold_used = {}
        self.holds = {}                # seq -> dict(open, account, amount, internal_to)
        self.txns = {}                 # seq -> dict(type, cp)
        self.processed = {}            # seq -> (status, body, key)
        self.buffer = {}
        self.cursor = 1
        self.lock = asyncio.Lock()
        self.timer = None
        self.timer_for = None

    # ------------------------------------------------------------ ordering
    async def submit(self, ev):
        seq, key = ev["seq"], payload_key(ev)
        if seq in self.processed:
            st, body, k = self.processed[seq]
            return (st, body) if k == key else (409, {"error": "PAYLOAD_MISMATCH"})
        if seq in self.buffer:
            p = self.buffer[seq]
            if p.key != key:
                return 409, {"error": "PAYLOAD_MISMATCH"}
            return await self._wait(p)
        if seq < self.cursor:
            return 409, {"error": "STALE_SEQ"}
        p = Pending(ev, key)
        self.buffer[seq] = p
        await self._drain()
        return await self._wait(p)

    async def _wait(self, p):
        try:
            return await asyncio.wait_for(asyncio.shield(p.fut), WAIT_LIMIT)
        except asyncio.TimeoutError:
            return 503, {"error": "TIMEOUT"}

    async def _drain(self):
        async with self.lock:
            while self.cursor in self.buffer:
                p = self.buffer.pop(self.cursor)
                try:
                    res = await self._process(p.ev)
                except Exception as exc:  # never leave a waiter hanging
                    res = (500, {"error": "INTERNAL", "detail": str(exc)})
                    print("process error", repr(exc))
                else:
                    self.processed[self.cursor] = (res[0], res[1], p.key)
                self.cursor += 1
                if not p.fut.done():
                    p.fut.set_result(res)
            self._manage_timer()

    def _manage_timer(self):
        if self.timer is not None and self.timer_for != self.cursor:
            self.timer.cancel()
            self.timer = None
        if self.buffer and self.cursor not in self.buffer and self.timer is None:
            self.timer_for = self.cursor
            self.timer = asyncio.get_running_loop().call_later(self.gap, self._gap_fired, self.cursor)

    def _gap_fired(self, expected):
        self.timer = None
        if self.cursor != expected or not self.buffer or self.cursor in self.buffer:
            return
        self.cursor = min(self.buffer)   # give up every missing slot below the lowest waiting event
        asyncio.ensure_future(self._drain())

    # ------------------------------------------------------------ processing
    async def _process(self, ev):
        typ = ev["type"]
        dt = parse_ts(ev["ts"])
        rec = Rec(ev["seq"], int(dt.timestamp()), typ, ev, dt)
        if typ == "SESSION_START":
            return await self._set_rules(self.cfg_rules, first=True)
        if typ == "RULES_UPDATE":
            return await self._set_rules(ev["rules"], first=False)
        if typ == "ANALYST_VERDICT":
            self._verdict(ev)
            self.history.append(rec)
            return 200, dict(ACK)
        if typ in MONEY_IN or typ in MONEY_OUT:
            body = self._money(rec)
            self.history.append(rec)
            return 200, body
        self.history.append(rec)
        return 200, dict(ACK)

    async def _set_rules(self, rs, first):
        try:
            self.ruleset = await compile_ruleset(rs)
        except Exception as exc:
            print("compile failed", repr(exc))
            if first:
                self.ruleset = None
            return 422, {"error": "COMPILATION_FAILED"}
        return 200, dict(ACK)

    def _verdict(self, ev):
        ref = ev["ref_seq"]
        tx = self.txns.get(ref)
        if tx is None:
            return
        if tx["type"] == "TRANSFER" and ev["verdict"] == "FRAUD":
            self.confirmed_fraud.add(tx["cp"])
        h = self.holds.get(ref)
        if h and h["open"]:
            h["open"] = False
            if ev["verdict"] == "FRAUD":
                self.acct[h["account"]]["avail"] += h["amount"]
            elif h["internal_to"] in self.acct:
                self.acct[h["internal_to"]]["avail"] += h["amount"]

    def _money(self, rec):
        e, seq, amt = rec.e, rec.seq, rec.e["amount"]
        a = self.acct[e["account_id"]]
        cp = e.get("counterparty", {}).get("account_id") if rec.type == "TRANSFER" else None
        if rec.type == "TRANSFER":
            self.txns[seq] = {"type": "TRANSFER", "cp": cp}
        base = {"matched_rules": [], "actions": []}
        if rec.type in MONEY_IN:                                     # step 1
            a["avail"] += amt
            return {**base, "decision": "APPROVE", "reason_codes": ["NONE"], "balance_after": a["avail"],
                    "facts": {}, "explanation": f"APPROVE: incoming {rec.type} of {amt} credited."}
        if e["account_id"] in self.frozen:                           # step 2
            return {**base, "decision": "DECLINE", "reason_codes": ["ACCOUNT_FROZEN"],
                    "balance_after": a["avail"], "facts": {},
                    "explanation": "DECLINE: the account is frozen."}
        if a["avail"] < amt:                                         # step 3
            return {**base, "decision": "DECLINE", "reason_codes": ["INSUFFICIENT_FUNDS"],
                    "balance_after": a["avail"], "facts": {},
                    "explanation": f"DECLINE: available balance {a['avail']} is lower than amount {amt}."}
        # step 4: rule engine
        ctx = FactCtx(self, rec, a["avail"])
        if self.ruleset is None:
            d = self._default_for_no_rules()
            decision, reasons, matched, freeze, facts = d[0], d[1], [], False, {}
        else:
            decision, reasons, matched, freeze, facts = run_rules(self.ruleset, ctx)
        reason_codes = reasons or ["NONE"]
        if decision == "HOLD":                                       # step 5
            hk = (rec.dt.date().isoformat(), rec.dt.hour)
            if self.hold_used.get(hk, 0) >= self.hold_cap:
                decision, reason_codes = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            else:
                self.hold_used[hk] = self.hold_used.get(hk, 0) + 1
        actions = []                                                 # step 6
        if decision == "DECLINE" and freeze:
            actions = [{"type": "FREEZE", "account_id": e["account_id"]}]
            self.frozen.add(e["account_id"])
        if decision in ("APPROVE", "HOLD"):                          # step 7
            a["avail"] -= amt
            if decision == "APPROVE" and rec.type == "TRANSFER" and e["rail"] == "INTERNAL" and cp in self.acct:
                self.acct[cp]["avail"] += amt
            if decision == "HOLD":
                internal = cp if (rec.type == "TRANSFER" and e["rail"] == "INTERNAL") else None
                self.holds[seq] = {"open": True, "account": e["account_id"], "amount": amt,
                                   "internal_to": internal}
        expl = f"{decision} " + (f"by {', '.join(matched)} " if matched else "by ruleset default ") + \
            f"({', '.join(reason_codes)})"
        if facts:
            expl += "; facts: " + ", ".join(f"{k}={json.dumps(v)}" for k, v in facts.items())
        return {"decision": decision, "reason_codes": reason_codes, "matched_rules": matched,
                "actions": actions, "balance_after": a["avail"], "facts": facts, "explanation": expl + "."}

    def _default_for_no_rules(self):
        # After a failed SESSION_START the night has no rules: the ruleset's default applies.
        d = (self.cfg_rules or {}).get("default") or {"decision": "APPROVE", "reason": "NONE"}
        return d["decision"], ([d["reason"]] if d["reason"] != "NONE" else [])
