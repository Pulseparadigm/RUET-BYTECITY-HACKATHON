"""Request validation. Each invalid event has exactly one problem (statement 8.4)."""
from .timeutil import parse_ts, parse_date

MONEY_IN = {"SALARY_CREDIT", "REMITTANCE_IN"}
MONEY_OUT = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
EVENT_TYPES = MONEY_IN | MONEY_OUT | {
    "ANALYST_VERDICT", "BENEFICIARY_ADD", "DEVICE_CHANGE", "LOGIN", "PASSWORD_RESET",
    "RULES_UPDATE", "SESSION_END", "SESSION_START", "SIM_SWAP",
}
SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
AGE_BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}
RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
ENTRY_MODES = {"ONLINE", "POS"}
VERDICTS = {"FRAUD", "LEGIT"}


class Err(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _str(v):
    return isinstance(v, str)


def _pos(v):
    return is_int(v) and v > 0


def _nonneg(v):
    return is_int(v) and v >= 0


def _ts(v):
    return parse_ts(v) is not None


def _enum(s):
    return lambda v: isinstance(v, str) and v in s


def need(obj, key, check, nullable=False):
    if not isinstance(obj, dict) or key not in obj:
        raise Err(400, "MISSING_FIELD")
    v = obj[key]
    if v is None:
        if nullable:
            return None
        raise Err(400, "MISSING_FIELD")
    if not check(v):
        raise Err(400, "INVALID_FIELD")
    return v


def opt(obj, key, check):
    v = obj.get(key)
    if v is not None and not check(v):
        raise Err(400, "INVALID_FIELD")


def _block(obj, key):
    return need(obj, key, lambda v: isinstance(v, dict))


def validate_envelope(o):
    need(o, "session_id", _str)
    need(o, "seq", _pos)
    t = need(o, "type", _str)
    need(o, "ts", _ts)
    need(o, "received_at", _ts)
    if t not in EVENT_TYPES:
        raise Err(400, "UNKNOWN_TYPE")
    return t


def _customer(o):
    c = _block(o, "customer")
    need(c, "id", _str)
    need(c, "segment", _enum(SEGMENTS))
    need(c, "age_band", _enum(AGE_BANDS))
    need(c, "account_age_days", _nonneg)
    need(c, "last_active_days", _nonneg)
    need(c, "avg_monthly_out", _nonneg)
    need(c, "home_geo", _str)


def _ruleset(rs):
    if not isinstance(rs, dict):
        raise Err(400, "INVALID_FIELD")
    need(rs, "rules", lambda v: isinstance(v, list))
    d = rs.get("default")
    if d is not None and not isinstance(d, dict):
        raise Err(400, "INVALID_FIELD")


def validate_start(o):
    cfg = _block(o, "config")
    need(cfg, "night_start", _ts)
    need(cfg, "night_end", _ts)
    need(cfg, "hold_capacity_per_hour", _nonneg)
    need(cfg, "gap_timeout_ms", _nonneg)
    accts = need(cfg, "accounts", lambda v: isinstance(v, list))
    for a in accts:
        if not isinstance(a, dict):
            raise Err(400, "INVALID_FIELD")
        need(a, "account_id", _str)
        need(a, "customer_id", _str)
        need(a, "balance", is_int)
    _ruleset(need(cfg, "rules", lambda v: isinstance(v, dict)))


def validate_event(o, typ, accounts):
    """accounts: dict of the session's A- accounts."""
    if typ == "SESSION_END":
        return
    if typ == "RULES_UPDATE":
        _ruleset(need(o, "rules", lambda v: isinstance(v, dict)))
        return
    if typ == "ANALYST_VERDICT":
        need(o, "ref_seq", _pos)
        need(o, "verdict", _enum(VERDICTS))
        return
    _customer(o)
    if typ == "SIM_SWAP":
        return
    if typ == "LOGIN":
        need(o, "device_id", _str); need(o, "geo", _str)
        need(o, "success", lambda v: isinstance(v, bool))
        return
    if typ == "DEVICE_CHANGE":
        need(o, "old_device_id", _str); need(o, "new_device_id", _str)
        return
    if typ == "PASSWORD_RESET":
        need(o, "device_id", _str); need(o, "method", _str)
        return
    if typ == "BENEFICIARY_ADD":
        b = _block(o, "beneficiary")
        need(b, "account_id", _str); need(b, "bank", _str); need(b, "name", _str)
        return
    # money events
    need(o, "account_id", _str)
    need(o, "amount", _pos)
    if typ == "SALARY_CREDIT":
        need(o, "source", _str)
    elif typ == "REMITTANCE_IN":
        need(o, "source_country", _str)
    elif typ == "BILL_PAY":
        need(o, "biller_category", _str)
    elif typ == "CARD_TXN":
        need(o, "card_id", _str)
        m = _block(o, "merchant")
        need(m, "id", _str); need(m, "category", _str); need(m, "country", _str)
        need(o, "entry_mode", _enum(ENTRY_MODES))
    elif typ == "MFS_CASHOUT":
        need(o, "agent_id", _str); need(o, "geo", _str)
        opt(o, "memo", _str)
    elif typ == "TRANSFER":
        need(o, "rail", _enum(RAILS))
        need(o, "device_id", _str); need(o, "geo", _str)
        cp = _block(o, "counterparty")
        need(cp, "account_id", _str); need(cp, "bank", _str); need(cp, "name", _str)
        need(cp, "first_seen", lambda v: parse_date(v) is not None, nullable=True)
        opt(o, "memo", _str)
    if o["account_id"] not in accounts:
        raise Err(400, "UNKNOWN_ACCOUNT")
    if typ == "TRANSFER" and o["rail"] == "INTERNAL" and o["counterparty"]["account_id"] not in accounts:
        raise Err(400, "UNKNOWN_ACCOUNT")
