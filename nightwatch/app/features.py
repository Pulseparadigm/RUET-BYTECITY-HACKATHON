"""Keyword table: features (f.*) and built-in facts, computed from a night's history."""
from dataclasses import dataclass
from .timeutil import parse_date

OUT = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})


class Rec:
    """One processed event in a night's history."""
    __slots__ = ("seq", "t", "type", "e", "dt")

    def __init__(self, seq, t, typ, e, dt):
        self.seq, self.t, self.type, self.e, self.dt = seq, t, typ, e, dt


def _cust(e):
    return (e.get("customer") or {}).get("id")


KEYS = {
    "account": lambda e: e.get("account_id"),
    "customer": _cust,
    "card": lambda e: e.get("card_id"),
    "device": lambda e: e.get("device_id"),
    "payee": lambda e: (e.get("counterparty") or {}).get("account_id"),
}


def _cp_first_seen_null(e):
    return (e.get("counterparty") or {}).get("first_seen") is None


FILTERS = {
    None: lambda e: True,
    "failed": lambda e: e.get("success") is False,
    "small": lambda e: isinstance(e.get("amount"), int) and e["amount"] <= 100,
    "big": lambda e: isinstance(e.get("amount"), int) and e["amount"] >= 10000,
    "newcp": _cp_first_seen_null,
}

GETTERS = {
    "amount": lambda e: e.get("amount"),
    "agent_id": lambda e: e.get("agent_id"),
    "account_id": lambda e: e.get("account_id"),
    "customer_id": _cust,
    "device_id": lambda e: e.get("device_id"),
    "memo": lambda e: e.get("memo"),
    "method": lambda e: e.get("method"),
    "new_device_id": lambda e: e.get("new_device_id"),
}


@dataclass(frozen=True)
class Spec:
    name: str
    agg: str            # count sum max distinct since latest
    types: frozenset
    key: str
    window: int = None  # minutes
    inc: bool = False   # the current event counts too if it qualifies
    flt: str = None
    field: str = None   # distinct / latest / since target


SPECS = {}


def _add(name, agg, types, key, window=None, inc=False, flt=None, field=None):
    SPECS[name] = Spec(name, agg, frozenset(types), key, window, inc, flt, field)


T, M, C, B, L = "TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "LOGIN"
for n in (10, 15, 20, 25, 30):
    _add(f"f.out_count_{n}m", "count", OUT, "account", n)
_add("f.out_cnt_60m", "count", OUT, "account", 60)
_add("f.bills_20m", "count", {B}, "account", 20)
_add("f.card_30m", "count", {C}, "card", 30)
_add("f.card_cnt_5m", "count", {C}, "card", 5)
_add("f.card_count_10m", "count", {C}, "card", 10)
_add("f.card_txn_15m", "count", {C}, "card", 15)
_add("f.small_card_10m", "count", {C}, "card", 10, flt="small")
_add("f.cashouts_10m", "count", {M}, "account", 10)
_add("f.cash_count_60m", "count", {M}, "customer", 60)
_add("f.dev_big_60m", "count", {T, M}, "device", 60, flt="big")
_add("f.dev_fail_30m", "count", {L}, "device", 30, flt="failed")
_add("f.failed_25m", "count", {L}, "customer", 25, flt="failed")
for n in (20, 30, 45, 60):
    _add(f"f.failed_logins_{n}m", "count", {L}, "customer", n, flt="failed")
_add("f.agents_90m", "distinct", {M}, "account", 90, inc=True, field="agent_id")
_add("f.cp_senders_30m", "distinct", {T}, "payee", 30, inc=True, field="account_id")
_add("f.dev_people_60m", "distinct", {L, T}, "device", 60, field="customer_id")
_add("f.devices_60m", "distinct", {L}, "customer", 60, field="device_id")
_add("f.payers_60m", "distinct", {T}, "payee", 60, field="account_id")
_add("f.senders_15m", "distinct", {T}, "payee", 15, inc=True, field="account_id")
_add("f.senders_to_cp_60m", "distinct", {T}, "payee", 60, inc=True, field="account_id")
_add("f.cust_amt_60m", "sum", {T, L}, "customer", 60, field="amount")
_add("f.out_new_sum_90m", "sum", {T}, "account", 90, flt="newcp", field="amount")
_add("f.out_sum_30m_inc", "sum", OUT, "account", 30, inc=True, field="amount")
for n in (15, 30, 60, 90):
    _add(f"f.out_sum_{n}m", "sum", OUT, "account", n, field="amount")
_add("f.card_max_120m", "max", {C}, "card", 120, inc=True, field="amount")
_add("f.card_max_30m", "max", {C}, "card", 30, field="amount")
_add("f.cash_max_45m", "max", {M}, "account", 45, field="amount")
_add("f.tr_max_60m", "max", {T}, "account", 60, field="amount")
_add("f.last_memo", "latest", {T}, "account", field="memo")
_add("f.last_out_memo", "latest", {T, M}, "account", field="memo")
_add("f.last_reset_method", "latest", {"PASSWORD_RESET"}, "customer", field="method")
_add("f.new_device", "latest", {"DEVICE_CHANGE"}, "customer", field="new_device_id")
_add("f.mins_since_device_change", "since", {"DEVICE_CHANGE"}, "customer")
_add("f.mins_since_fail", "since", {L}, "customer", flt="failed")
_add("f.mins_since_login", "since", {L}, "customer", flt="success")
_add("f.mins_since_out", "since", OUT, "account")
_add("f.mins_since_reset", "since", {"PASSWORD_RESET"}, "customer")
_add("f.mins_since_sim_swap", "since", {"SIM_SWAP"}, "customer")

BUILTINS = {
    "account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new", "counterparty.first_seen_days", "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
}
BOOL_FACTS = {"txn.geo_is_home", "counterparty.is_new", "counterparty.confirmed_fraud"}


def is_known(name):
    return name in SPECS or name in BUILTINS


def _flt_ok(flt, e):
    if flt == "success":
        return e.get("success") is True
    return FILTERS[flt](e)


def _vkey(v):
    return (type(v).__name__, v)


def compute_feature(spec, cur, history):
    k = KEYS[spec.key](cur.e)
    if k is None:
        return None
    kget = KEYS[spec.key]
    lo = None if spec.window is None else cur.t - spec.window * 60
    cands = []
    for h in history:
        if h.type not in spec.types:
            continue
        if lo is not None and h.t < lo:
            continue
        if h.t > cur.t:
            continue
        hk = kget(h.e)
        if hk is None or _vkey(hk) != _vkey(k):
            continue
        if not _flt_ok(spec.flt, h.e):
            continue
        cands.append(h)
    if spec.inc and cur.type in spec.types and _flt_ok(spec.flt, cur.e):
        cands = cands + [cur]
    agg = spec.agg
    if agg == "count":
        return len(cands)
    if agg == "since":
        return (cur.t - cands[-1].t) // 60 if cands else None
    if agg == "latest":
        if not cands:
            return None
        return GETTERS[spec.field](cands[-1].e)
    g = GETTERS[spec.field]
    if agg == "distinct":
        return len({_vkey(v) for v in (g(h.e) for h in cands) if v is not None})
    vals = [g(h.e) for h in cands]
    vals = [v for v in vals if isinstance(v, int) and not isinstance(v, bool)]
    if agg == "sum":
        return sum(vals)
    if agg == "max":
        return max(vals) if vals else None
    return None


class FactCtx:
    """Resolves fact keywords for one event that reaches the rule engine."""

    def __init__(self, sess, cur, avail_before):
        self.sess, self.cur, self.avail = sess, cur, avail_before
        self.cache = {}

    def get(self, name):
        if name in self.cache:
            return self.cache[name]
        v = self._get(name)
        self.cache[name] = v
        return v

    def _get(self, name):
        cur = self.cur
        if name.startswith("event."):
            v = cur.e
            for part in name[6:].split("."):
                if isinstance(v, dict) and part in v:
                    v = v[part]
                else:
                    return None
            return None if isinstance(v, (list, dict)) else v
        if name in SPECS:
            return compute_feature(SPECS[name], cur, self.sess.history)
        e = cur.e
        cp = e.get("counterparty") if isinstance(e.get("counterparty"), dict) else None
        if name == "account.balance":
            return self.avail
        if name == "txn.hour":
            return cur.dt.hour
        if name == "txn.geo_is_home":
            if "geo" not in e:
                return None
            return e["geo"] == (e.get("customer") or {}).get("home_geo")
        if name == "txn.amount_pct_of_monthly_avg":
            return e["amount"] * 100 // max(1, e["customer"]["avg_monthly_out"])
        if cur.type != "TRANSFER" or cp is None:
            return None
        if name == "counterparty.is_new":
            return cp.get("first_seen") is None
        if name == "counterparty.first_seen_days":
            d = parse_date(cp.get("first_seen"))
            return None if d is None else (cur.dt.date() - d).days
        if name == "counterparty.confirmed_fraud":
            return cp["account_id"] in self.sess.confirmed_fraud
        if name == "counterparty.mins_since_beneficiary_add":
            cid = (e.get("customer") or {}).get("id")
            for h in reversed(self.sess.history):
                if h.type == "BENEFICIARY_ADD" and _cust(h.e) == cid and \
                        (h.e.get("beneficiary") or {}).get("account_id") == cp["account_id"]:
                    return (cur.t - h.t) // 60
            return None
        return None
