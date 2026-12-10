"""Black-box checks of a running Night Watch service against the problem statement.

Usage: python spec_check.py https://your-service.example.com
Each check states the spec section it comes from. Exit code 0 if all pass.
"""
import asyncio, copy, datetime as dt, json, random, sys, time, uuid
import httpx

T0 = dt.datetime(2026, 12, 10, 22, 30, tzinfo=dt.timezone(dt.timedelta(hours=6)))
PROFILE = {"segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
           "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Rajshahi"}
RESULTS = []


def ts(m, s=0):
    return (T0 + dt.timedelta(minutes=m, seconds=s)).isoformat()


def cust(i):
    return {"id": f"C-{i}", **PROFILE}


def rule(rid, prio, text, enabled=True):
    return {"id": rid, "priority": prio, "enabled": enabled, "text": text}


def ruleset(rules, default=("APPROVE", "NONE"), version="T"):
    return {"version": version, "default": {"decision": default[0], "reason": default[1]}, "rules": rules}


HOLD_1000 = "If the amount is 1000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."


class Night:
    def __init__(self, c, name, balances=None, rules=(), default=("APPROVE", "NONE"), cap=5, gap=1500):
        self.c, self.name = c, name
        self.sid = f"T-{name}-{uuid.uuid4().hex[:8]}"
        self.balances = balances or {1: 100000}
        self.rs = ruleset(list(rules), default)
        self.cap, self.gap = cap, gap

    def ev(self, seq, typ, m, s=0, **f):
        e = {"session_id": self.sid, "seq": seq, "type": typ, "ts": ts(m, s), "received_at": ts(m, s + 1)}
        e.update(f)
        return e

    def start_ev(self):
        return self.ev(1, "SESSION_START", 0, config={
            "night_start": ts(0), "night_end": ts(330), "hold_capacity_per_hour": self.cap,
            "gap_timeout_ms": self.gap,
            "accounts": [{"account_id": f"A-{i}", "customer_id": f"C-{i}", "balance": b} for i, b in self.balances.items()],
            "rules": self.rs})

    def transfer(self, seq, m, amt, acct=1, cp="X-1", first_seen=None, rail="NPSB", device="D-1", geo="Dhaka", memo="hi", s=0):
        return self.ev(seq, "TRANSFER", m, s, customer=cust(acct), account_id=f"A-{acct}", amount=amt, rail=rail,
                       device_id=device, geo=geo, memo=memo,
                       counterparty={"account_id": cp, "bank": "Other Bank", "name": "Payee", "first_seen": first_seen})

    def cashout(self, seq, m, amt, acct=1, agent="AG-1"):
        return self.ev(seq, "MFS_CASHOUT", m, customer=cust(acct), account_id=f"A-{acct}", amount=amt, agent_id=agent, geo="Dhaka")

    def card(self, seq, m, amt, acct=1, card="K-1", country="BD"):
        return self.ev(seq, "CARD_TXN", m, customer=cust(acct), account_id=f"A-{acct}", amount=amt, card_id=card,
                       merchant={"id": "M-1", "category": "GROCERY", "country": country}, entry_mode="ONLINE")

    def bill(self, seq, m, amt, acct=1):
        return self.ev(seq, "BILL_PAY", m, customer=cust(acct), account_id=f"A-{acct}", amount=amt, biller_category="ELECTRICITY")

    def salary(self, seq, m, amt, acct=1):
        return self.ev(seq, "SALARY_CREDIT", m, customer=cust(acct), account_id=f"A-{acct}", amount=amt, source="ACME")

    def remit(self, seq, m, amt, acct=1):
        return self.ev(seq, "REMITTANCE_IN", m, customer=cust(acct), account_id=f"A-{acct}", amount=amt, source_country="MY")

    def login(self, seq, m, ok=True, acct=1, device="D-1", s=0):
        return self.ev(seq, "LOGIN", m, s, customer=cust(acct), device_id=device, geo="Dhaka", success=ok)

    def verdict(self, seq, m, ref, v):
        return self.ev(seq, "ANALYST_VERDICT", m, ref_seq=ref, verdict=v)

    async def send(self, e, raw=None):
        t = time.time()
        if raw is not None:
            r = await self.c.post("/decide", content=raw, headers={"content-type": "application/json"})
        else:
            r = await self.c.post("/decide", json=e)
        dt_ = time.time() - t
        try:
            body = r.json()
        except ValueError:
            body = {"_raw": r.text[:200]}
        return r.status_code, body, dt_

    async def start(self):
        st, body, _ = await self.send(self.start_ev())
        check(self.name, "SESSION_START gives ACK", (st, body), 200, decision="ACK")


def check(group, desc, got, status=200, facts=None, absent_facts=(), **exp):
    st, body = got[0], got[1]
    errs = []
    if st != status:
        errs.append(f"status {st} != {status} body={body}")
    for k, v in exp.items():
        if body.get(k) != v:
            errs.append(f"{k}: got {body.get(k)!r}, want {v!r}")
    for k, v in (facts or {}).items():
        fv = (body.get("facts") or {}).get(k, "<absent>")
        if fv != v:
            errs.append(f"facts.{k}: got {fv!r}, want {v!r}")
    for k in absent_facts:
        if (body.get("facts") or {}).get(k) is not None:
            errs.append(f"facts.{k} should not be reported, got {(body.get('facts') or {}).get(k)!r}")
    RESULTS.append((group, desc, not errs, errs))
    return body


def err(code, status=400):
    return {"error": code}


# ---------------------------------------------------------------- tests

async def t_validation(c):
    g = "validation (8.4)"
    n = Night(c, "val", {1: 50000, 2: 1000})
    await n.start()
    good = n.transfer(2, 10, 1000)

    async def bad(desc, mutate=None, raw=None, code="", status=400):
        e = copy.deepcopy(good)
        if mutate:
            mutate(e)
        st, body, _ = await n.send(e, raw=raw)
        check(g, desc, (st, body), status, error=code)

    await bad("body not JSON -> MALFORMED_JSON", raw=b"{not json", code="MALFORMED_JSON")
    await bad("JSON array -> MALFORMED_JSON", raw=b"[1,2]", code="MALFORMED_JSON")
    await bad("unknown session -> UNKNOWN_SESSION", lambda e: e.update(session_id="NO-SUCH-" + uuid.uuid4().hex), code="UNKNOWN_SESSION")
    await bad("unknown type -> UNKNOWN_TYPE", lambda e: e.update(type="WIRE"), code="UNKNOWN_TYPE")
    await bad("amount absent -> MISSING_FIELD", lambda e: e.pop("amount"), code="MISSING_FIELD")
    await bad("amount null -> MISSING_FIELD", lambda e: e.update(amount=None), code="MISSING_FIELD")
    await bad("customer absent -> MISSING_FIELD", lambda e: e.pop("customer"), code="MISSING_FIELD")
    await bad("counterparty.first_seen key absent -> MISSING_FIELD", lambda e: e["counterparty"].pop("first_seen"), code="MISSING_FIELD")
    await bad("ts absent -> MISSING_FIELD", lambda e: e.pop("ts"), code="MISSING_FIELD")
    await bad("amount 0 -> INVALID_FIELD", lambda e: e.update(amount=0), code="INVALID_FIELD")
    await bad("amount -5 -> INVALID_FIELD", lambda e: e.update(amount=-5), code="INVALID_FIELD")
    await bad("amount 1.5 -> INVALID_FIELD", lambda e: e.update(amount=1.5), code="INVALID_FIELD")
    await bad("amount \"1000\" -> INVALID_FIELD", lambda e: e.update(amount="1000"), code="INVALID_FIELD")
    await bad("amount true -> INVALID_FIELD", lambda e: e.update(amount=True), code="INVALID_FIELD")
    await bad("rail SWIFT -> INVALID_FIELD", lambda e: e.update(rail="SWIFT"), code="INVALID_FIELD")
    await bad("malformed ts -> INVALID_FIELD", lambda e: e.update(ts="2026-12-10 22:40:00"), code="INVALID_FIELD")
    await bad("segment VIP -> INVALID_FIELD", lambda e: e["customer"].update(segment="VIP"), code="INVALID_FIELD")
    await bad("seq as string -> INVALID_FIELD", lambda e: e.update(seq="2"), code="INVALID_FIELD")
    await bad("account_id not in config -> UNKNOWN_ACCOUNT", lambda e: e.update(account_id="A-999"), code="UNKNOWN_ACCOUNT")
    await bad("INTERNAL payee not in config -> UNKNOWN_ACCOUNT",
              lambda e: (e.update(rail="INTERNAL"), e["counterparty"].update(account_id="A-999")), code="UNKNOWN_ACCOUNT")
    await bad("LOGIN success \"yes\" -> INVALID_FIELD", raw=json.dumps({**n.login(2, 10), "success": "yes"}).encode(), code="INVALID_FIELD")
    await bad("verdict MAYBE -> INVALID_FIELD", raw=json.dumps(n.verdict(2, 10, 1, "MAYBE")).encode(), code="INVALID_FIELD")

    e = copy.deepcopy(good); e.pop("memo")
    st, body, _ = await n.send(e)
    check(g, "after 22 invalid seq-2 events, valid seq 2 (memo absent) is processed; nothing was debited",
          (st, body), decision="APPROVE", balance_after=49000)
    st, body, _ = await n.send(n.transfer(3, 11, 1000, memo=None))
    check(g, "memo null is allowed", (st, body), decision="APPROVE", balance_after=48000)
    st, body, _ = await n.send(n.login(4, 12))
    check(g, "non-money event: exact ACK body", (st, body), decision="ACK", reason_codes=["NONE"], matched_rules=[], actions=[])
    RESULTS.append((g, "non-money event: no balance_after", body.get("balance_after") is None, [f"balance_after={body.get('balance_after')}"]))


async def t_ledger(c):
    g = "ledger (10.1-10.2)"
    n = Night(c, "ledger", {1: 10000, 2: 500})
    await n.start()
    s = lambda e: n.send(e)
    check(g, "transfer 3000 approved", (await s(n.transfer(2, 10, 3000)))[:2], decision="APPROVE", reason_codes=["NONE"], matched_rules=[], actions=[], balance_after=7000)
    check(g, "transfer 8000 > balance -> INSUFFICIENT_FUNDS", (await s(n.transfer(3, 11, 8000)))[:2], decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"], matched_rules=[], actions=[], balance_after=7000)
    check(g, "salary credit 5000", (await s(n.salary(4, 12, 5000)))[:2], decision="APPROVE", reason_codes=["NONE"], balance_after=12000)
    check(g, "transfer of exactly the balance approved", (await s(n.transfer(5, 13, 12000)))[:2], decision="APPROVE", balance_after=0)
    check(g, "remittance 20000", (await s(n.remit(6, 14, 20000)))[:2], decision="APPROVE", balance_after=20000)
    check(g, "INTERNAL transfer 6000 to A-2", (await s(n.transfer(7, 15, 6000, rail="INTERNAL", cp="A-2", first_seen="2026-01-01")))[:2], decision="APPROVE", balance_after=14000)
    check(g, "receiver A-2 was credited (500+6000)", (await s(n.transfer(8, 16, 6500, acct=2)))[:2], decision="APPROVE", balance_after=0)
    check(g, "MFS cash-out debits", (await s(n.cashout(9, 17, 1000)))[:2], decision="APPROVE", balance_after=13000)
    check(g, "card payment debits", (await s(n.card(10, 18, 1000)))[:2], decision="APPROVE", balance_after=12000)
    check(g, "bill payment debits", (await s(n.bill(11, 19, 1000)))[:2], decision="APPROVE", balance_after=11000)


async def t_holds(c):
    g = "holds, capacity, verdicts (10.3-10.4)"
    n = Night(c, "holds", {1: 100000, 2: 0}, [rule("R-H", 10, HOLD_1000)], cap=2)
    await n.start()
    s = lambda e: n.send(e)
    check(g, "1st hold of hour 22 reserves", (await s(n.transfer(2, 10, 1000)))[:2], decision="HOLD", reason_codes=["MULE_ACTIVITY"], matched_rules=["R-H"], balance_after=99000)
    check(g, "2nd hold of hour 22", (await s(n.transfer(3, 11, 2000)))[:2], decision="HOLD", balance_after=97000)
    check(g, "3rd hold, capacity 2 used -> APPROVE + HOLD_CAPACITY_EXCEEDED", (await s(n.transfer(4, 12, 3000)))[:2], decision="APPROVE", reason_codes=["HOLD_CAPACITY_EXCEEDED"], matched_rules=["R-H"], balance_after=94000)
    check(g, "FRAUD verdict on open hold -> ACK", (await s(n.verdict(5, 13, 2, "FRAUD")))[:2], decision="ACK")
    check(g, "...released 1000", (await s(n.transfer(6, 14, 500)))[:2], decision="APPROVE", balance_after=94500)
    await s(n.verdict(7, 15, 3, "LEGIT"))
    await s(n.verdict(8, 16, 3, "FRAUD"))
    await s(n.verdict(9, 17, 4, "LEGIT"))
    check(g, "LEGIT captures; later verdicts on resolved/non-HOLD change nothing", (await s(n.transfer(10, 18, 100)))[:2], decision="APPROVE", balance_after=94400)
    check(g, "capacity resets in hour 23", (await s(n.transfer(11, 35, 5000, rail="INTERNAL", cp="A-2", first_seen="2026-01-01")))[:2], decision="HOLD", balance_after=89400)
    check(g, "held INTERNAL transfer does not credit receiver yet", (await s(n.transfer(12, 36, 100, acct=2)))[:2], decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"], balance_after=0)
    await s(n.verdict(13, 37, 11, "LEGIT"))
    check(g, "LEGIT on held INTERNAL credits receiver", (await s(n.transfer(14, 38, 100, acct=2)))[:2], decision="APPROVE", balance_after=4900)
    check(g, "sender balance unchanged by capture", (await s(n.transfer(15, 39, 200)))[:2], decision="APPROVE", balance_after=89200)


async def t_default_hold(c):
    g = "holds, capacity, verdicts (10.3-10.4)"
    n = Night(c, "defhold", {1: 10000}, [], default=("HOLD", "NONE"), cap=1)
    await n.start()
    check(g, "no rules, default HOLD -> HOLD", (await n.send(n.transfer(2, 10, 1000)))[:2], decision="HOLD", reason_codes=["NONE"], matched_rules=[], balance_after=9000)
    check(g, "default HOLD over capacity -> APPROVE + HOLD_CAPACITY_EXCEEDED", (await n.send(n.transfer(3, 11, 1000)))[:2], decision="APPROVE", reason_codes=["HOLD_CAPACITY_EXCEEDED"], matched_rules=[], balance_after=8000)


async def t_freeze(c):
    g = "freeze (10.2 step 6, 10.5)"
    n = Night(c, "freeze", {1: 20000}, [rule("R-F", 10, "If the amount is 5000 Taka or more, decline it as an account takeover, freeze the account, and don't check any further rules."),
                                        rule("R-D", 20, "If the amount is 3000 Taka or more, decline it as a social engineering scam, and keep checking the rest.")])
    await n.start()
    s = lambda e: n.send(e)
    check(g, "DECLINE rule without freeze -> no action", (await s(n.transfer(2, 10, 4000)))[:2], decision="DECLINE", reason_codes=["SOCIAL_ENGINEERING_SCAM"], matched_rules=["R-D"], actions=[], balance_after=20000)
    check(g, "DECLINE + freeze rule -> FREEZE action", (await s(n.transfer(3, 11, 6000)))[:2], decision="DECLINE", reason_codes=["ACCOUNT_TAKEOVER"], matched_rules=["R-F"], actions=[{"type": "FREEZE", "account_id": "A-1"}], balance_after=20000)
    check(g, "frozen account -> ACCOUNT_FROZEN", (await s(n.transfer(4, 12, 100)))[:2], decision="DECLINE", reason_codes=["ACCOUNT_FROZEN"], matched_rules=[], actions=[], balance_after=20000)
    check(g, "frozen is checked before funds", (await s(n.transfer(5, 13, 999999)))[:2], decision="DECLINE", reason_codes=["ACCOUNT_FROZEN"])
    check(g, "money in still credited to frozen account", (await s(n.salary(6, 14, 1000)))[:2], decision="APPROVE", balance_after=21000)
    check(g, "cash-out from frozen declined", (await s(n.cashout(7, 15, 100)))[:2], decision="DECLINE", reason_codes=["ACCOUNT_FROZEN"], balance_after=21000)


async def t_confirmed_fraud(c):
    g = "confirmed fraud (10.4)"
    n = Night(c, "cfraud", {1: 100000, 2: 100000}, [rule("R-CF", 10, "If the bank's analysts have confirmed this payee as a fraudster, decline it as mule activity, and don't check any further rules.")])
    await n.start()
    s = lambda e: n.send(e)
    check(g, "before verdict: payee not confirmed", (await s(n.transfer(2, 10, 1000, cp="X-9")))[:2], decision="APPROVE", facts={"counterparty.confirmed_fraud": False})
    await s(n.verdict(3, 11, 2, "FRAUD"))
    check(g, "FRAUD verdict on approved transfer marks payee for everyone", (await s(n.transfer(4, 12, 1000, acct=2, cp="X-9")))[:2], decision="DECLINE", reason_codes=["MULE_ACTIVITY"], matched_rules=["R-CF"], facts={"counterparty.confirmed_fraud": True})
    check(g, "other payees unaffected", (await s(n.transfer(5, 13, 1000, cp="X-8")))[:2], decision="APPROVE", facts={"counterparty.confirmed_fraud": False})


async def t_idempotency(c):
    g = "idempotency (6, 8.4)"
    n = Night(c, "idem", {1: 100000}, [rule("R-H", 10, HOLD_1000)])
    await n.start()
    e2 = n.transfer(2, 10, 1000)
    st, first, _ = await n.send(e2)
    check(g, "first answer HOLD", (st, first), decision="HOLD", balance_after=99000)
    await n.send(n.ev(3, "RULES_UPDATE", 11, rules=ruleset([], version="EMPTY")))
    st, again, _ = await n.send(copy.deepcopy(e2))
    RESULTS.append((g, "duplicate after rules changed repeats the first answer exactly", st == 200 and again == first, [f"got {again}"]))
    e2b = copy.deepcopy(e2); e2b["amount"] = 2000
    check(g, "same seq, other payload -> 409 PAYLOAD_MISMATCH", (await n.send(e2b))[:2], 409, error="PAYLOAD_MISMATCH")
    check(g, "duplicate SESSION_START -> ACK", (await n.send(n.start_ev()))[:2], decision="ACK")
    check(g, "next event uses the new ruleset, balance not double-debited", (await n.send(n.transfer(4, 12, 1000)))[:2], decision="APPROVE", balance_after=98000)


async def t_ooo(c):
    g = "out-of-order (6, 6.2)"
    out10 = "If this account has already made 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, hold it for the analysts as card testing, and keep checking the rest."
    n = Night(c, "ooo", {1: 100000}, [rule("R-O", 10, out10)])
    await n.start()
    evs = {2: n.transfer(2, 10, 1000), 3: n.transfer(3, 11, 1000), 4: n.login(4, 12)}

    async def later(e, d):
        await asyncio.sleep(d)
        return await n.send(e)
    r4, r3, r2 = await asyncio.gather(later(evs[4], 0), later(evs[3], 0.03), later(evs[2], 0.06))
    check(g, "wave 4,3,2: seq 2 decided first", r2[:2], decision="APPROVE", balance_after=99000, facts={"f.out_count_10m": 0})
    check(g, "wave 4,3,2: seq 3 sees seq 2", r3[:2], decision="HOLD", balance_after=98000, facts={"f.out_count_10m": 1})
    check(g, "wave 4,3,2: seq 4 ACK", r4[:2], decision="ACK")

    st, b6, t6 = await n.send(n.transfer(6, 14, 1000))  # seq 5 is lost
    check(g, "seq 5 lost: seq 6 answered after the gap timeout", (st, b6), decision="HOLD", facts={"f.out_count_10m": 2})
    RESULTS.append((g, f"gap wait ~1.5 s, under 8 s (took {t6:.2f}s)", 1.3 <= t6 < 8, [f"took {t6:.2f}s"]))
    check(g, "late seq 5 -> 409 STALE_SEQ", (await n.send(n.login(5, 13)))[:2], 409, error="STALE_SEQ")

    e8 = n.transfer(8, 16, 1000)
    r8a, r8b, r7 = await asyncio.gather(later(e8, 0), later(copy.deepcopy(e8), 0.02), later(n.login(7, 15), 0.3))
    RESULTS.append((g, "duplicate of a buffered event gets the same answer", r8a[:2] == r8b[:2] and r8a[0] == 200, [f"{r8a[:2]} vs {r8b[:2]}"]))
    check(g, "buffered seq 8 decided after seq 7 arrives", r8a[:2], decision="HOLD", balance_after=96000)
    RESULTS.append((g, f"buffered seq 8 waited for seq 7, not the gap timeout (took {r8a[2]:.2f}s)", r8a[2] < 1.2, [f"took {r8a[2]:.2f}s"]))


async def t_concurrency(c, tag=""):
    g = "concurrency (6.2 rush hour)"
    n = Night(c, "rush" + tag, {1: 10000})
    await n.start()
    evs = [n.transfer(seq, 10, 1000, s=seq) for seq in range(2, 32)]
    random.shuffle(evs)
    t = time.time()
    rs = await asyncio.gather(*[n.send(e) for e in evs])
    took = time.time() - t
    by = {e["seq"]: r for e, r in zip(evs, rs)}
    ok_app = all(by[s][1].get("decision") == "APPROVE" and by[s][1].get("balance_after") == 10000 - 1000 * (s - 1) for s in range(2, 12))
    ok_dec = all(by[s][1].get("decision") == "DECLINE" and by[s][1].get("reason_codes") == ["INSUFFICIENT_FUNDS"] and by[s][1].get("balance_after") == 0 for s in range(12, 32))
    RESULTS.append((g, f"30 simultaneous 1000-Taka transfers on 10000{tag}: seq 2-11 approved in order", ok_app, [str({s: (by[s][1].get('decision'), by[s][1].get('balance_after')) for s in range(2, 12)})]))
    RESULTS.append((g, f"... seq 12-31 INSUFFICIENT_FUNDS, balance 0{tag}", ok_dec, [str({s: (by[s][1].get('decision'), by[s][1].get('balance_after')) for s in range(12, 32)})]))
    RESULTS.append((g, f"... all within 8 s (took {took:.2f}s){tag}", all(r[2] < 8 for r in rs), [f"max {max(r[2] for r in rs):.2f}s"]))


async def t_isolation(c):
    g = "isolation (6)"
    a = Night(c, "isoA", {1: 5000}); b = Night(c, "isoB", {1: 5000})
    await asyncio.gather(a.start(), b.start())
    ra, rb = await asyncio.gather(a.send(a.transfer(2, 10, 3000)), b.send(b.transfer(2, 10, 4000)))
    check(g, "night A, same account id", ra[:2], decision="APPROVE", balance_after=2000)
    check(g, "night B, same account id", rb[:2], decision="APPROVE", balance_after=1000)
    await asyncio.gather(t_concurrency(c, " (night X)"), t_concurrency(c, " (night Y)"))


async def t_engine(c):
    g = "rule engine (Rule Language 1.2-1.4)"
    rules = [
        rule("R-B", 10, "If the amount is 100 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."),
        rule("R-A", 10, "If the amount is 100 Taka or more, hold it for the analysts as card testing, and keep checking the rest."),
        rule("R-C", 5, "If the customer's SIM was swapped 60 minutes ago or less, decline it as an account takeover, and don't check any further rules.", enabled=False),
        rule("R-D", 30, "If the amount is 100 Taka or more, approve it with no fraud reason, and don't check any further rules."),
        rule("R-E", 40, "If the amount is 100 Taka or more, decline it as a dormant reactivation, and keep checking the rest."),
    ]
    n = Night(c, "engine", {1: 100000}, rules)
    await n.start()
    b = check(g, "priority, id tie-break, stop, disabled rule skipped", (await n.send(n.transfer(2, 10, 500)))[:2],
              matched_rules=["R-A", "R-B", "R-D"], reason_codes=["CARD_TESTING", "MULE_ACTIVITY"], absent_facts=["f.mins_since_sim_swap", "event.amount"])
    RESULTS.append((g, f"(info) combined decision of HOLD,HOLD,APPROVE = {b.get('decision')}", True, []))

    rules2 = [
        rule("R-N", 10, "If it is not the case that the merchant's country is \"BD\", hold it for the analysts as card testing, and keep checking the rest."),
        rule("R-Q", 20, "If the merchant's country is not equal to \"BD\", decline it as card testing, and keep checking the rest."),
        rule("R-T", 30, "If whether the payee is new equals the number 1, decline it as mule activity, and keep checking the rest."),
        rule("R-M", 40, "If the memo is missing or null, decline it as a social engineering scam, and keep checking the rest."),
    ]
    n2 = Night(c, "engine2", {1: 100000}, rules2)
    await n2.start()
    check(g, "missing fact: neq false, not(eq) true, wrong type never matches", (await n2.send(n2.transfer(2, 10, 500)))[:2],
          decision="HOLD", matched_rules=["R-N"], reason_codes=["CARD_TESTING"])
    check(g, "is_missing on null memo", (await n2.send(n2.transfer(3, 11, 500, memo=None)))[:2],
          decision="DECLINE", matched_rules=["R-N", "R-M"])

    n3 = Night(c, "engine3", {1: 100000}, [rule("R-U", 10, "If the customer's risk score is 80 or more, decline it as an account takeover, and keep checking the rest.")])
    await n3.start()
    check(g, "undefined fact (risk score) is missing -> rule never matches", (await n3.send(n3.transfer(2, 10, 500)))[:2], decision="APPROVE", matched_rules=[])


async def main(base):
    async with httpx.AsyncClient(base_url=base.rstrip("/"), timeout=30) as c:
        r = await c.get("/health", timeout=90)
        RESULTS.append(("health (5)", "GET /health -> 200 {\"status\":\"ok\"}", r.status_code == 200 and r.json() == {"status": "ok"}, [r.text[:100]]))
        await asyncio.gather(t_validation(c), t_ledger(c), t_holds(c), t_default_hold(c), t_freeze(c),
                             t_confirmed_fraud(c), t_idempotency(c), t_engine(c))
        await t_ooo(c)
        await t_isolation(c)
    bad = 0
    for grp in dict.fromkeys(g for g, *_ in RESULTS):
        rows = [r for r in RESULTS if r[0] == grp]
        print(f"\n== {grp}: {sum(r[2] for r in rows)}/{len(rows)}")
        for _, desc, ok, errs in rows:
            print(("  OK   " if ok else "  FAIL ") + desc)
            if not ok:
                bad += 1
                for e in errs:
                    print("         " + str(e)[:400])
    print(f"\nTOTAL {len(RESULTS) - bad}/{len(RESULTS)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(asyncio.run(main(sys.argv[1])))
