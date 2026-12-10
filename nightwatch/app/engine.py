"""Rule evaluation: conditions, operators, rule ordering (Rule Language 1.2-1.5)."""
import unicodedata
from .features import is_known


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _same(a, b):
    return type(a) is type(b) and a == b


def eval_leaf(fact, op, value, ctx):
    v = ctx.get(fact)
    if op == "is_missing":
        return v is None
    if v is None:
        return False
    if op in ("eq", "neq"):
        if not _same(v, value):
            return False
        return (v == value) if op == "eq" else (v != value)
    if op in ("gt", "gte", "lt", "lte"):
        if not _is_int(v) or not _is_int(value):
            return False
        return {"gt": v > value, "gte": v >= value, "lt": v < value, "lte": v <= value}[op]
    if op in ("in", "not_in"):
        if not isinstance(value, list):
            return False
        hit = any(_same(v, x) for x in value)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if not isinstance(v, str) or not isinstance(value, list):
            return False
        hay = unicodedata.normalize("NFC", v).lower()
        return any(isinstance(x, str) and unicodedata.normalize("NFC", x).lower() in hay for x in value)
    return False


def eval_cond(c, ctx):
    if "all" in c:
        return all(eval_cond(x, ctx) for x in c["all"])
    if "any" in c:
        return any(eval_cond(x, ctx) for x in c["any"])
    if "not" in c:
        return not eval_cond(c["not"], ctx)
    return eval_leaf(c["fact"], c["op"], c.get("value"), ctx)


def collect_facts(c, out):
    if "all" in c:
        for x in c["all"]:
            collect_facts(x, out)
    elif "any" in c:
        for x in c["any"]:
            collect_facts(x, out)
    elif "not" in c:
        collect_facts(c["not"], out)
    else:
        out.add(c["fact"])


SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def run_rules(ruleset, ctx):
    """Returns (decision, reasons, matched_ids, freeze, facts)."""
    rules = [r for r in ruleset["rules"] if r.get("enabled", True)]
    rules.sort(key=lambda r: (r["priority"], r["id"]))
    names = set()
    for r in rules:
        collect_facts(r["when"], names)
    facts = {n: ctx.get(n) for n in sorted(names) if not n.startswith("event.") and is_known(n)}
    matched, reasons, freeze = [], [], False
    decision = None
    for r in rules:
        if not eval_cond(r["when"], ctx):
            continue
        matched.append(r["id"])
        th = r["then"]
        if decision is None or SEVERITY[th["decision"]] > SEVERITY[decision]:
            decision = th["decision"]
        if th["reason"] != "NONE" and th["reason"] not in reasons:
            reasons.append(th["reason"])
        if th["decision"] == "DECLINE" and th.get("freeze"):
            freeze = True
        if r["stop"]:
            break
    if not matched:
        d = ruleset["default"]
        return d["decision"], ([d["reason"]] if d["reason"] != "NONE" else []), [], False, facts
    return decision, reasons, matched, freeze, facts
