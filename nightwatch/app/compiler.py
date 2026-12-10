"""English rule text -> compiled rule (Rule Language 1.1), following the desk's conventions (1.7).

Pipeline: mask quotes/lists/parentheses -> pull out the outcome (decision, reason, freeze, stop)
-> parse the condition's and/or/not structure -> resolve each leaf to (fact, operator, value)
using the keyword table.  Anything the table does not define becomes the always-missing fact
"x.unknown", which is exactly how the engine must treat it (Rule Language 1.6 item 5).
"""
import asyncio
import json
import re
import unicodedata

from . import llm
from .features import SPECS, BUILTINS, OUT

UNKNOWN = "x.unknown"
NEVER = {"any": []}

_QUOTES = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'"})

REASONS = [
    (r"account[\s-]*takeover", "ACCOUNT_TAKEOVER"),
    (r"mule[\s-]*activity", "MULE_ACTIVITY"),
    (r"social[\s-]*engineering[\s-]*scam", "SOCIAL_ENGINEERING_SCAM"),
    (r"card[\s-]*testing", "CARD_TESTING"),
    (r"dormant[\s-]*reactivation", "DORMANT_REACTIVATION"),
    (r"no[\s-]*fraud[\s-]*reason", "NONE"),
]
_REASON_ALT = "|".join(p for p, _ in REASONS)


class Ctx:
    def __init__(self):
        self.q, self.lists, self.paren, self.consts = [], [], [], []


# ---------------------------------------------------------------- masking
def _mask(s, ctx):
    s = unicodedata.normalize("NFC", s).translate(_QUOTES)
    s = re.sub(r"\s+", " ", s).strip()

    def q(m):
        ctx.q.append(m.group(1))
        return f"⟦q{len(ctx.q) - 1}⟧"
    return re.sub(r'"([^"]*)"', q, s)


_ITEM = r"(?:⟦q\d+⟧|-?\d+\b|true|false|null)"
_LIST = rf"{_ITEM}(?:\s*,\s*(?:(?:and|or)\s+)?{_ITEM}|\s+(?:and|or)\s+{_ITEM})*"


def _mask_structure(s, ctx):
    # empty groups / lists
    s = re.sub(r"\b(?:all of )?an empty list of conditions (?:are|is) met(?:,? which is always true)?",
               lambda m: _const(ctx, {"all": []}), s, flags=re.I)
    s = re.sub(r"\b(?:any one of |one of |any of )?an empty list of conditions (?:are|is) met"
               r"(?:,? which is never true)?", lambda m: _const(ctx, {"any": []}), s, flags=re.I)
    s = re.sub(r"\b(?:an )?empty list of values(?:,? which is never true)?",
               lambda m: _list(ctx, []), s, flags=re.I)
    # list operators -> tokens
    s = re.sub(r"\b(?:is|are) none of(?: these)?\s*:?", " NONEOF ", s, flags=re.I)
    s = re.sub(r"\b(?:is|are) one of(?: these)?\s*:?", " ONEOF ", s, flags=re.I)
    s = re.sub(r"\bcontains? any of(?: these)?\s*,?\s*ignoring case\s*:?", " CONTAINSANY ", s, flags=re.I)
    s = re.sub(r"\bcontains? any of(?: these)?\s*:?", " CONTAINSANY ", s, flags=re.I)

    def lst(m):
        items = []
        for it in re.findall(_ITEM, m.group(2)):
            if it.startswith("⟦q"):
                items.append(ctx.q[int(it[2:-1])])
            elif it in ("true", "false"):
                items.append(it == "true")
            elif it == "null":
                items.append(None)
            else:
                items.append(int(it))
        return m.group(1) + " " + _list(ctx, items)
    s = re.sub(rf"(NONEOF|ONEOF|CONTAINSANY)\s*({_LIST})", lst, s)

    def par(m):
        ctx.paren.append(m.group(1))
        return f"⟦p{len(ctx.paren) - 1}⟧"
    s = re.sub(r"\(([^)]*)\)", par, s)
    s = re.sub(r"\bor more\b", " ORMORE ", s, flags=re.I)
    s = re.sub(r"\bor less\b", " ORLESS ", s, flags=re.I)
    # fixed phrases whose and/or must never split the condition
    s = re.sub(r"\bmissing or null\b", " MISSINGORNULL ", s, flags=re.I)
    s = re.sub(r"\bup to and including\b", " UPTOINCLUDING ", s, flags=re.I)
    prev = None
    while prev != s:  # lists of event kinds: "transfers or MFS cash-outs", "logged in or made transfers"
        prev = s
        s = re.sub(rf"({_KIND})(\s*,\s*(?:(?:or|and)\s+)?|\s+(?:or|and)\s+)(?=(?:a |an )?{_KIND})", r"\1 / ", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


_KIND = (r"\b(?:transfers?|transferred|(?:mfs )?cash-?outs?|card payments?|bill payments?|logins?|logged in|log in|"
         r"made (?:a )?transfers?|made (?:a )?card payments?|password resets?|sim swaps?|device changes?)\b")


def _const(ctx, c):
    ctx.consts.append(c)
    return f" ⟦c{len(ctx.consts) - 1}⟧ "


def _list(ctx, items):
    ctx.lists.append(items)
    return f"⟦l{len(ctx.lists) - 1}⟧"


# ---------------------------------------------------------------- outcome
def _outcome(s):
    """Returns (then dict, stop, remaining text)."""
    decision = None
    m = re.search(r"\b(approve|hold|decline)\s+(?:it|the (?:payment|transaction|event))\b(?:\s+for\s+the\s+analysts)?", s, re.I)
    if m:
        decision = m.group(1).upper()
        s = s[:m.start()] + " " + s[m.end():]
    reason = "NONE"
    m = re.search(rf"(?:,?\s*(?:as|with)\s+(?:an?\s+|the\s+)?)({_REASON_ALT})", s, re.I)
    if m:
        for pat, code in REASONS:
            if re.fullmatch(pat, m.group(1), re.I):
                reason = code
        s = s[:m.start()] + " " + s[m.end():]
    freeze = False
    m = re.search(r",?\s*(?:and\s+)?(?:also\s+)?freeze the account", s, re.I)
    if m:
        freeze = True
        s = s[:m.start()] + " " + s[m.end():]
    stop = False
    m = re.search(r",?\s*(?:and\s+)?(?:do\s*n[o']?t|do not|don't)\s+check any further rules", s, re.I)
    if m:
        stop = True
        s = s[:m.start()] + " " + s[m.end():]
    else:
        m = re.search(r",?\s*(?:and\s+)?keep checking the rest", s, re.I)
        if m:
            s = s[:m.start()] + " " + s[m.end():]
    if decision is None:
        return None, stop, s
    then = {"decision": decision, "reason": reason, "freeze": freeze and decision == "DECLINE"}
    return then, stop, s


_FILLER = re.compile(
    r"\bonce (?:that|it|this|all of (?:that|this|those)|they) (?:matches|match|is met|are met|applies|holds|comes true)\b"
    r"|\b(?:this|the rule|it) (?:applies|matches|fires|triggers) (?:when|if|whenever|only when)\b"
    r"|\bwhen(?:ever)? (?:that|this) (?:matches|happens)\b"
    r"|\bin that case\b|\bif so\b|\botherwise\b.*$", re.I)
_LEAD = re.compile(r"^(?:\s|,|;|:|\.|-|then|if|when|whenever|once|in case|provided that|where|but|also|and|so|just|only|"
                   r"on top of (?:both of |all of )?(?:those|that|these|them)|in addition|plus|as well)\b[\s,:;.]*", re.I)


def _clean(s):
    s = _FILLER.sub(" ", s)
    prev = None
    while prev != s:
        prev = s
        s = _LEAD.sub("", s.strip(" ,;:."))
    s = re.sub(r"\s*,?\s*(?:then|and)\s*$", "", s.strip(" ,;:."), flags=re.I)
    return s.strip(" ,;:.")


# ---------------------------------------------------------------- structure
_TOK = re.compile(r"\b(both|either)\b|\b(and|or)\b|([,;])", re.I)


def _split(s, words, commas=True):
    depth, pieces, last = 0, [], 0
    for m in _TOK.finditer(s):
        if m.group(1):
            depth += 1
        elif m.group(2):
            if depth > 0:
                depth -= 1
            elif m.group(2).lower() in words:
                pieces.append(s[last:m.start()])
                last = m.end()
        elif commas and depth == 0:
            pieces.append(s[last:m.start()])
            last = m.end()
    pieces.append(s[last:])
    return [p.strip(" ,;:.") for p in pieces if p.strip(" ,;:.")]


_NUMWORD = r"(?:two|three|four|five|six|seven|eight|\d+)"
_ALL_OPEN = re.compile(rf"^(?:all of (?:these|the following|them)|every one of (?:these|the following)|each of these|"
                       rf"all {_NUMWORD}(?: of these)?(?: things| conditions)?|{_NUMWORD} things|{_NUMWORD} conditions)"
                       rf"(?: (?:come together|are true|hold|must (?:all )?hold|are all true|all hold|are met))?\s*[:,]?\s*", re.I)
_ANY_OPEN = re.compile(rf"^(?:any one of (?:these|the following)(?: {_NUMWORD}(?: things)?)?|any of (?:these|the following)|"
                       rf"at least one of (?:these|the following)|one of these(?: things)?|any one of {_NUMWORD} things|"
                       rf"either of these(?: {_NUMWORD} things)?|any {_NUMWORD} things?)"
                       rf"(?: (?:is true|holds|applies|is met))?\s*[:,]?\s*", re.I)
_NOT_OPEN = re.compile(r"^(?:it(?: is|'s| isn't| is not) not the case that|it is false that|not the case that|it is not true that)\s+", re.I)


def parse_cond(s, ctx, flags):
    s = _clean(s)
    if not s:
        return NEVER
    m = _NOT_OPEN.match(s)
    if m:
        return {"not": parse_cond(s[m.end():], ctx, flags)}
    m = _ANY_OPEN.match(s)
    if m:
        return _group("any", _items(s[m.end():], ("or",), ctx, flags))
    m = _ALL_OPEN.match(s)
    if m:
        return _group("all", _items(s[m.end():], ("and",), ctx, flags))
    m = re.match(r"^both\s+(?!of (?:those|these|them))", s, re.I)
    if m:
        return _group("all", _items(s[m.end():], ("and",), ctx, flags))
    m = re.match(r"^either\s+", s, re.I)
    if m:
        return _group("any", _items(s[m.end():], ("or",), ctx, flags))
    # bare chains split only on the words and/or (commas may sit inside a leaf)
    parts = _split(s, ("and",), commas=False)
    if len(parts) > 1:
        return _group("all", [parse_cond(p, ctx, flags) for p in parts])
    parts = _split(s, ("or",), commas=False)
    if len(parts) > 1:
        return _group("any", [parse_cond(p, ctx, flags) for p in parts])
    return parse_leaf(s, ctx, flags)


def _has_top(s, word):
    depth = 0
    for m in _TOK.finditer(s):
        if m.group(1):
            depth += 1
        elif m.group(2):
            if depth > 0:
                depth -= 1
            elif m.group(2).lower() == word:
                return True
    return False


def _items(s, words, ctx, flags):
    if ";" in s:
        parts = [p.strip(" ,;:.") for p in s.split(";") if p.strip(" ,;:.")]
    else:
        parts = _split(s, words)
    return [parse_cond(p, ctx, flags) for p in parts]


def _group(kind, items):
    return {kind: items}


# ---------------------------------------------------------------- leaves
_TYPE_PATS = [
    ("TRANSFER", r"\btransfers?\b|\btransferred\b"),
    ("MFS_CASHOUT", r"mfs\s*cash[\s-]*outs?|\bcash[\s-]*outs?\b|\bcashouts?\b|cashed out"),
    ("CARD_TXN", r"card\s*(?:payments?|transactions?|txns?|purchases?)"),
    ("BILL_PAY", r"bill\s*payments?|\bbills?\b"),
    ("LOGIN", r"\blogins?\b|log(?:ged|ging|s)?\s+in\b|sign(?:ed|s)?[\s-]*in\b"),
]
_WIN = [
    re.compile(r"(?:\b(?:in|during|within|over|across|for)\s+)?(?:the\s+)?(?:(?:last|past|previous|preceding)\s+)?"
               r"(\d+)[\s-]*minutes?\s+(?:before|prior\s+to|ahead\s+of|leading\s+up\s+to|preceding|uptoincluding|up\s+to)\s+"
               r"(?:this|the\s+current|the)(?:\s+(?:one|event|payment|transfer|cash-?out|login|transaction|txn))?", re.I),
    re.compile(r"\b(?:in|during|over|within|across)\s+the\s+(?:last|past|previous)\s+(\d+)\s+minutes?"
               r"(?:\s+uptoincluding this(?: one| event)?)?", re.I),
    re.compile(r"\b(\d+)[\s-]*minute\s+window\b", re.I),
]
_NEG_INC = re.compile(r"\bexcluding\b|\bnot counting\b|\bdoes not count\b", re.I)
_INC = re.compile(r"includ|counting this|counts? too|as well|also counts?|"
                  r"this (?:one|event|payment|transfer|cash-?out|card payment) (?:also|too)|with this (?:one|event)|and this (?:one|event|payment)", re.I)


def _expand(s, ctx):
    return re.sub(r"⟦p(\d+)⟧", lambda m: " (" + ctx.paren[int(m.group(1))] + ") ", s)


def _detect_types(low):
    ts = {n for n, p in _TYPE_PATS if re.search(p, low)}
    if not ts and re.search(r"outgoing|payments? (?:going|leaving) |money out|spend", low):
        return set(OUT)
    return ts


def _detect_key(low):
    if re.search(r"same device|this device|the device|device", low):
        return "device"
    if re.search(r"same payee|this payee|same recipient|payee'?s? account|same beneficiary|the payee|a payee", low):
        return "payee"
    if re.search(r"same card|this card|the card", low):
        return "card"
    if re.search(r"same account|this account|the account|from the account", low):
        return "account"
    if re.search(r"same customer|this customer|the customer|customer", low):
        return "customer"
    return None


def resolve_feature(low, window):
    """Return a feature name (SPECS key) for the leaf, or None. low: lower-cased, window phrase removed."""
    types = _detect_types(low)
    fail = bool(re.search(r"\bfail|unsuccessful|did not succeed|didn't succeed", low))
    # ---- minutes since
    if window is None and re.search(r"minutes?\s+(?:ago|since|have passed|has passed)|\bsince\b|how long", low):
        if re.search(r"\bsim\b", low):
            return "f.mins_since_sim_swap"
        if re.search(r"password", low):
            return "f.mins_since_reset"
        if re.search(r"device change|changed (?:the |their |his |her )?device|moved .*device|new device", low):
            return "f.mins_since_device_change"
        if "LOGIN" in types:
            return "f.mins_since_fail" if fail else "f.mins_since_login"
        if types or re.search(r"outgoing|payment", low):
            return "f.mins_since_out"
        return None
    # ---- latest value
    if window is None:
        if re.search(r"\bmemo\b", low) and re.search(r"latest|last|most recent|previous|earlier", low):
            return "f.last_out_memo" if (types & {"MFS_CASHOUT"} or re.search(r"outgoing", low)) else "f.last_memo"
        if re.search(r"method", low) and re.search(r"reset", low):
            return "f.last_reset_method"
        if re.search(r"new device", low) and re.search(r"latest|last|most recent|changed", low):
            return "f.new_device"
        return None
    # ---- windowed aggregates
    if re.search(r"\b(?:largest|biggest|highest|maximum|max)\b", low):
        agg = "max"
    elif re.search(r"\b(?:sum|total)\b|added up|in total", low):
        agg = "sum"
    elif re.search(r"\b(?:different|distinct|separate|unique)\b", low):
        agg = "distinct"
    else:
        agg = "count"
    inc = bool(_INC.search(low)) and not _NEG_INC.search(low)
    key = _detect_key(low)
    flt = None
    if fail and "LOGIN" in types:
        flt = "failed"
    elif "CARD_TXN" in types and agg == "count" and (re.search(r"\bsmall", low) or re.search(r"\b100\b", low)):
        flt = "small"
    elif agg == "count" and re.search(r"\b10000\b|big10000", low):
        flt = "big"
    elif agg == "sum" and re.search(r"never paid|new payee|not paid before|first[ _]seen|new payees|first-time", low):
        flt = "newcp"
    if agg == "distinct":
        if re.search(r"agents?", low):
            types, key, field = {"MFS_CASHOUT"}, "account", "agent_id"
        elif re.search(r"customers|people|users|persons", low):
            field = "customer_id"
        elif re.search(r"devices", low):
            field = "device_id"
        else:
            field = "account_id"
            key = "payee"
    else:
        field = None
    best, best_score = None, -1
    for sp in SPECS.values():
        if sp.agg != agg or sp.window != window or sp.types != frozenset(types):
            continue
        if sp.flt != flt:
            continue
        if field and sp.field != field:
            continue
        score = 2 if (key is None or sp.key == key) else 0
        score += 1 if sp.inc == inc else 0
        if score > best_score:
            best, best_score = sp.name, score
    return best


def _builtin(low, has_str):
    if re.search(r"beneficiar", low) and re.search(r"minutes?|since|ago", low):
        return "counterparty.mins_since_beneficiary_add"
    if re.search(r"first paid|first[ _]seen", low) and re.search(r"days?", low):
        return "counterparty.first_seen_days"
    if re.search(r"confirmed|fraudster", low):
        return "counterparty.confirmed_fraud"
    if re.search(r"never (?:paid|been paid|sent)|new payee|payee .*\bnew\b|first time|not paid before|not paid this payee|"
                 r"has not paid|hasn't paid|never before paid|first-time payee|payee is new", low):
        return "counterparty.is_new"
    if re.search(r"percent|%|percentage", low) and re.search(r"monthly|average", low):
        return "txn.amount_pct_of_monthly_avg"
    if re.search(r"monthly average|average monthly", low) and re.search(r"amount|payment|transfer", low) and \
            not re.search(r"customer's average|customer average", low):
        return "txn.amount_pct_of_monthly_avg"
    if re.search(r"\b(?:geo|city|district|place|location)\b", low) and re.search(r"\bhome\b|usual", low) and not has_str:
        return "txn.geo_is_home"
    if re.search(r"\bhour\b|o'clock|\bclock\b", low):
        return "txn.hour"
    if re.search(r"\bbalance\b|could still spend|still spend|available (?:funds|balance)", low):
        return "account.balance"
    return None


_ENUMS = {
    "event.rail": [("NPSB", r"\bnpsb\b"), ("BEFTN", r"\bbeftn\b"), ("RTGS", r"\brtgs\b"),
                   ("INTERNAL", r"\binternal\b|within (?:the|this) bank|same bank")],
    "event.customer.segment": [("STUDENT", r"\bstudents?\b"), ("SALARIED", r"\bsalaried\b"), ("BUSINESS", r"\bbusiness\b"),
                               ("ELDERLY", r"\belderly\b"), ("EXPAT_FAMILY", r"\bexpat[\s_-]*family\b"),
                               ("GENERAL", r"\bgeneral\b")],
    "event.entry_mode": [("ONLINE", r"\bonline\b"), ("POS", r"\bpos\b|point[\s-]of[\s-]sale|in person|in-store")],
    "event.verdict": [("FRAUD", r"\bfraud\b"), ("LEGIT", r"\blegit(?:imate)?\b")],
}

_FIELDS = [
    (r"account age|(?:account|it) (?:is|was|has been|opened).{0,25}days|days since the account|account.{0,20}opened|days old", "event.customer.account_age_days"),
    (r"last active|last been active|inactive|dormant for|days since the customer was last", "event.customer.last_active_days"),
    (r"average monthly|monthly (?:outgoing|average)", "event.customer.avg_monthly_out"),
    (r"segment|elderly|student|salaried|expat", "event.customer.segment"),
    (r"age band|aged?\b|years old", "event.customer.age_band"),
    (r"home (?:geo|city|district|location|place)|usual (?:geo|city|district|location|place)", "event.customer.home_geo"),
    (r"payee'?s? account|counterparty account|destination account|recipient'?s? account", "event.counterparty.account_id"),
    (r"payee'?s? bank|counterparty bank|recipient'?s? bank", "event.counterparty.bank"),
    (r"payee'?s? name|counterparty name|name of the payee|recipient'?s? name", "event.counterparty.name"),
    (r"first paid|first[ _]seen", "event.counterparty.first_seen"),
    (r"\bpayee\b|\brecipient\b", "event.counterparty.name"),
    (r"\bmemo\b|\bnote\b|description", "event.memo"),
    (r"merchant'?s? country|country of the merchant|merchant.{0,12}country", "event.merchant.country"),
    (r"merchant'?s? category|category of the merchant|merchant category|what the merchant sells|merchant.{0,12}categor|sells", "event.merchant.category"),
    (r"merchant", "event.merchant.id"),
    (r"entry mode|point of sale|\bpos\b|\bonline\b", "event.entry_mode"),
    (r"\bcard\b", "event.card_id"),
    (r"\bagent\b", "event.agent_id"),
    (r"biller|bill category|kind of bill|type of bill|\bthe bill\b(?! payment)", "event.biller_category"),
    (r"source country|country .{0,20}remit|remit.{0,20}(?:from|country)|came from", "event.source_country"),
    (r"paid the salary|salary .{0,15}paid by|\bsource\b|employer", "event.source"),
    (r"old device", "event.old_device_id"),
    (r"new device", "event.new_device_id"),
    (r"\bdevice\b", "event.device_id"),
    (r"reset method|\bmethod\b", "event.method"),
    (r"\brail\b|sent (?:by|via|through)|npsb|beftn|rtgs", "event.rail"),
    (r"\bgeo\b|\bcity\b|\bdistrict\b|\bplace\b|\blocation\b|made in|made from|where", "event.geo"),
    (r"log(?:in)?.{0,15}(?:succe|fail)|succe|fail", "event.success"),
    (r"verdict", "event.verdict"),
    (r"ref[ _]seq", "event.ref_seq"),
    (r"customer id|customer is c-|customer'?s id", "event.customer.id"),
    (r"amount|\btaka\b|worth", "event.amount"),
]
_STRING_FIELDS = {
    "event.customer.segment", "event.customer.age_band", "event.customer.home_geo", "event.counterparty.account_id",
    "event.counterparty.bank", "event.counterparty.name", "event.counterparty.first_seen", "event.memo",
    "event.merchant.country", "event.merchant.category", "event.merchant.id", "event.entry_mode", "event.card_id",
    "event.agent_id", "event.biller_category", "event.source_country", "event.source", "event.old_device_id",
    "event.new_device_id", "event.device_id", "event.method", "event.rail", "event.geo", "event.verdict",
    "event.customer.id", "event.type",
}
_TYPE_NAMES = {"TRANSFER": "TRANSFER", "MFS_CASHOUT": "MFS_CASHOUT", "CARD_TXN": "CARD_TXN", "BILL_PAY": "BILL_PAY",
               "LOGIN": "LOGIN"}


def _vlist(ctx, tok):
    return ctx.lists[int(tok[2:-1])]


def _num(v):
    return int(v)


def parse_leaf(txt, ctx, flags):
    t = txt.strip(" ,;:.")
    m = re.fullmatch(r"⟦c(\d+)⟧", t)
    if m:
        return ctx.consts[int(m.group(1))]
    full = _expand(t, ctx)
    low = full.lower()
    et = _event_type_leaf(low)
    if et:
        return et
    # thresholds that belong to a feature's definition, not to the comparison
    low = re.sub(r"\b(?:of|worth|for)\s+(?:at least\s+10000|10000(?: taka)? ormore)(?: taka)?(?: each)?", " big10000 ", low)
    low = re.sub(r"\b(?:of|worth|for)\s+(?:at most\s+100|no more than\s+100|100(?: taka)? orless)(?: taka)?(?: each)?", " small100 ", low)
    # ---- window
    window = None
    for rx in _WIN:
        m = rx.search(low)
        if m:
            window = int(m.group(1))
            keep = " including " if re.search(r"includ", low[m.start():m.end()]) else " "
            low = (low[:m.start()] + keep + low[m.end():]).strip()
            break
    # ---- operator + value
    op = value = None
    subject = low
    m = re.search(r"\b(oneof|noneof|containsany)\s*⟦l(\d+)⟧", low)
    if m:
        op = {"oneof": "in", "noneof": "not_in", "containsany": "contains_any"}[m.group(1)]
        value = ctx.lists[int(m.group(2))]
        subject = (low[:m.start()] + " " + low[m.end():])
    elif re.search(r"\bis (?:missing|null)\b|\bmissing or null\b|\bmissingornull\b|\bis missing\b", low):
        op, value = "is_missing", None
        subject = re.sub(r"\b(?:is |are )?(?:missingornull|missing or null|missing|null)\b", " ", low)
    else:
        m = re.search(r"(?:is |are )?(?:not equal to|something other than|different from|does not equal|isn't)\s+(.+)$", low)
        if m:
            op, vtext = "neq", m.group(1)
            subject = low[:m.start()]
            value = _typed(vtext, ctx)
        if op is None:
            rules = [
                ("gte", r"(?:at least|a minimum of|minimum of)\s+(-?\d+)"),
                ("gte", r"(-?\d+)(?:[^\d,;⟦]{0,40}?)\bormore\b"),
                ("lte", r"(?:no more than|at most|a maximum of|maximum of)\s+(-?\d+)"),
                ("lte", r"(-?\d+)(?:[^\d,;⟦]{0,40}?)\borless\b"),
                ("gt", r"more than\s+(-?\d+)"),
                ("lt", r"less than\s+(-?\d+)"),
            ]
            low2 = low
            for o, rx in rules:
                m = re.search(rx, low2)
                if m:
                    op, value = o, int(m.group(1))
                    subject = (low2[:m.start()] + " " + low2[m.end():])
                    break
        if op is None:
            m = re.search(r"\b(?:is|are|equals?|was|were|being)\s+(?:exactly\s+|equal to\s+)?"
                          r"(?:the (?:number|string)\s+)?(⟦q\d+⟧|(?:-?\d+|true|false|null)\b)", low)
            if m and not re.search(r"\bis (?:a|an|the)\b", low[m.start():m.end()]):
                op, subject = "eq", low[:m.start()] + " " + low[m.end():]
                value = _typed(m.group(1), ctx, whole=low[m.start():m.end()])
        if op is None:  # "came from "MY"", "was made in "Dhaka"": a lone quoted value means equality
            m = re.search(r"⟦q(\d+)⟧", low)
            if m:
                op, value = "eq", ctx.q[int(m.group(1))]
                subject = low[:m.start()] + " " + low[m.end():]
    # ---- subject
    fact = None
    has_str = bool(re.search(r"⟦q\d+⟧", low)) or (op in ("in", "not_in", "contains_any") and bool(value))
    if window is not None:  # a window means a history feature (built-in facts have none)
        fact = resolve_feature(re.sub(r"⟦[a-z]\d+⟧", " ", low), window)
    fact = fact or _builtin(subject, has_str) or _builtin(low, has_str)
    if fact is None:
        fact = resolve_feature(re.sub(r"⟦[a-z]\d+⟧", " ", low), window)
        if fact is None and window is not None:
            flags["unresolved"] = True
            return _leaf(UNKNOWN, op or "eq", value if op else 1)
    if fact is None:
        field = _field(subject if subject.strip() else low, low)
        if field is None:
            flags["unresolved"] = True
            return _leaf(UNKNOWN, op or "eq", value if op else True)
        fact = field
    # ---- enum / age-band plain words, booleans, remaining defaults
    if fact in _ENUMS or fact == "event.customer.age_band":
        return _enum_leaf(fact, op, value, low, ctx)
    if fact in ("txn.geo_is_home", "counterparty.is_new", "counterparty.confirmed_fraud", "event.success"):
        return _bool_leaf(fact, op, value, low)
    if op is None:
        flags["unresolved"] = True
        return _leaf(fact, "eq", True)
    return _leaf(fact, op, value)


def _leaf(f, op, v):
    return {"fact": f, "op": op, "value": v}


_PLAIN_TYPES = [  # keyword table "plain name" column
    ("LOGIN", r"log-?ins?"), ("DEVICE_CHANGE", r"device changes?"), ("SIM_SWAP", r"sim swaps?"),
    ("PASSWORD_RESET", r"password resets?"), ("BENEFICIARY_ADD", r"beneficiary adds?"), ("TRANSFER", r"transfers?"),
    ("MFS_CASHOUT", r"(?:mfs )?cash-?outs?"), ("CARD_TXN", r"card payments?"), ("BILL_PAY", r"bill payments?"),
    ("SALARY_CREDIT", r"salary credits?"), ("REMITTANCE_IN", r"incoming remittances?|remittances?"),
    ("ANALYST_VERDICT", r"analyst verdicts?"),
]
_PT_ALT = "|".join(p for _, p in _PLAIN_TYPES)


def _event_type_leaf(low):
    """'the event is a card payment', 'this is not an MFS cash-out', 'it is a transfer / a bill payment'."""
    m = re.fullmatch(rf"(?:the event|this event|the current event|this|it)\s*(?:is|'s|was)\s+(not\s+)?"
                     rf"((?:an?\s+)?(?:{_PT_ALT})(?:\s*/\s*(?:an?\s+)?(?:{_PT_ALT}))*)", low.strip())
    if not m:
        return None
    names = []
    for part in re.split(r"\s*/\s*", m.group(2)):
        part = re.sub(r"^an?\s+", "", part)
        for code, p in _PLAIN_TYPES:
            if re.fullmatch(p, part):
                names.append(code)
                break
    if len(names) == 1:
        return _leaf("event.type", "neq" if m.group(1) else "eq", names[0])
    return _leaf("event.type", "not_in" if m.group(1) else "in", names)


def _typed(text, ctx, whole=""):
    text = text.strip(" .")
    m = re.search(r"(?:the )?string\s+(⟦q\d+⟧)", text) or re.search(r"(⟦q\d+⟧)", text)
    if m:
        return ctx.q[int(re.search(r"\d+", m.group(1)).group())]
    m = re.search(r"\b(true|false|null)\b", text)
    if m:
        return {"true": True, "false": False, "null": None}[m.group(1)]
    m = re.search(r"-?\d+", text)
    if m:
        return int(m.group())
    return text


def _field(subject, low):
    # event type by plain name ("the event is a card payment")
    for pat, f in _FIELDS:
        if re.search(pat, subject):
            return f
    return None


def _enum_leaf(fact, op, value, low, ctx):
    if fact == "event.customer.age_band":
        m = re.search(r"(\d\d)\s*(?:-|–|to)\s*(\d\d)", low)
        if m:
            band = f"{m.group(1)}-{m.group(2)}"
        elif re.search(r"\b60\b", low):
            band = "60+"
        else:
            band = value if isinstance(value, str) else None
        if op in ("in", "not_in") and isinstance(value, list):
            return _leaf(fact, op, value)
        return _leaf(fact, "neq" if op == "neq" else "eq", band)
    if op in ("in", "not_in") and isinstance(value, list):
        return _leaf(fact, op, value)
    if isinstance(value, str):
        return _leaf(fact, op or "eq", value)
    found = [code for code, pat in _ENUMS[fact] if re.search(pat, low)]
    if not found:
        return _leaf(fact, op or "eq", value)
    if len(found) == 1:
        return _leaf(fact, "neq" if op == "neq" else "eq", found[0])
    return _leaf(fact, "not_in" if op == "neq" else "in", found)


def _bool_leaf(fact, op, value, low):
    # A value of another type ("the number 1", "the string \"true\"") is kept as said: strict typing
    # then makes eq/neq false (Rule Language 1.4). Never coerce it to a boolean.
    if op in ("eq", "neq") and (isinstance(value, int) and not isinstance(value, bool)
                                or isinstance(value, str) and re.search(r"⟦q\d+⟧", low)):
        return _leaf(fact, op, value)
    if fact == "event.success":
        if op in ("eq", "neq") and isinstance(value, bool):
            return _leaf(fact, op, value)
        return _leaf(fact, "eq", not bool(re.search(r"fail|unsuccessful|not succe|did not|didn't", low)))
    if op in ("eq", "neq") and isinstance(value, bool):
        return _leaf(fact, op, value)
    if op == "is_missing":
        return _leaf(fact, op, None)
    m = re.search(r"\b(true|false)\b", low)
    return _leaf(fact, "eq", (m.group(1) == "true") if m else True)


# ---------------------------------------------------------------- rule / ruleset
def compile_text(text):
    """Returns (rule dict without id/priority, flags). Raises ValueError if no outcome found."""
    ctx, flags = Ctx(), {"unresolved": False}
    s = _mask(text, ctx)
    s = _mask_structure(s, ctx)
    then, stop, rest = _outcome(s)
    if then is None:
        raise ValueError("no decision in rule text")
    sentences = [x for x in re.split(r"(?<=\.)\s+", rest) if x.strip()]
    conds = []
    for sent in sentences:
        c = _clean(sent)
        if re.search(r"[A-Za-z⟦]", c) and len(c) > 0:
            conds.append(c)
    cond_text = " and ".join(conds) if len(conds) > 1 else (conds[0] if conds else "")
    when = parse_cond(cond_text, ctx, flags) if cond_text else NEVER
    return {"when": when, "then": then, "stop": stop}, flags


async def compile_ruleset(rs):
    default = rs.get("default") or {"decision": "APPROVE", "reason": "NONE"}
    out, unsure = [], []
    for r in rs.get("rules", []):
        try:
            c, flags = compile_text(r["text"])
            if flags.get("unresolved") and r.get("enabled", True):
                unsure.append((len(out), r["text"]))
        except Exception as exc:
            print("rule", r.get("id"), "did not compile:", repr(exc))
            c = {"when": NEVER, "then": {"decision": "APPROVE", "reason": "NONE", "freeze": False}, "stop": False}
        out.append({"id": r["id"], "priority": r["priority"], "enabled": bool(r.get("enabled", True)), **c})
    if unsure and llm.ENABLED:  # optional AI fallback, only for conditions the compiler could not resolve
        answers = await asyncio.gather(*(llm.translate(t) for _, t in unsure))
        for (i, _), when in zip(unsure, answers):
            if when is not None:
                print("rule", out[i]["id"], "condition from AI fallback:", json.dumps(when))
                out[i]["when"] = when
    return {"default": default, "rules": out}
