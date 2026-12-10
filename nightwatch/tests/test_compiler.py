import json
from app.compiler import compile_text

R1 = ("If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, "
      "and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing "
      "payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as "
      "an account takeover, freeze the account, and don't check any further rules.")
R2 = ("Decline it as an account takeover and freeze the account when three things come together: the customer's latest SIM swap "
      "was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, and either the amount is at least "
      "50000 Taka or this account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) "
      "in the 10 minutes before this one. Once that matches, don't check any further rules.")
R3 = ("If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 "
      "minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.")

W1 = {"when": {"all": [
    {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
    {"fact": "counterparty.is_new", "op": "eq", "value": True},
    {"any": [{"fact": "event.amount", "op": "gte", "value": 50000},
             {"fact": "f.out_count_10m", "op": "gte", "value": 1}]}]},
    "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True}, "stop": True}
W3 = {"when": {"all": [{"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                       {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]},
      "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False}, "stop": False}

def L(f, op, v):
    return {"fact": f, "op": op, "value": v}


def test_variety():
    c = lambda t: compile_text(t)[0]["when"]
    assert c("If the memo contains any of these, ignoring case: \"invest\", \"bonus\", hold it for the analysts as a social engineering scam, and keep checking the rest.") \
        == L("event.memo", "contains_any", ["invest", "bonus"])
    assert c("Decline it as card testing when both the number of card payments of the same card in the 5 minutes before this one is 3 or more and the amount is less than 100 Taka, and keep checking the rest.") \
        == {"all": [L("f.card_cnt_5m", "gte", 3), L("event.amount", "lt", 100)]}
    assert c("When it is not the case that either the transfer was sent by RTGS or the payee is \"Rakib Traders\", hold it for the analysts with no fraud reason, and keep checking the rest.") \
        == {"not": {"any": [L("event.rail", "eq", "RTGS"), L("event.counterparty.name", "eq", "Rakib Traders")]}}
    assert c("If the merchant's country is none of these: \"BD\", decline it as card testing, and keep checking the rest.") \
        == L("event.merchant.country", "not_in", ["BD"])
    # something the table does not define reads as a missing fact (always false)
    assert c("Decline it as mule activity when the customer's risk score is at least 80, and keep checking the rest.")["fact"] == "x.unknown"
    assert c("Decline it as an account takeover when the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account in the 30 minutes before this one, including this one, is at least 90000 Taka, and keep checking the rest.") \
        == L("f.out_sum_30m_inc", "gte", 90000)


def test_night0():
    assert compile_text(R1)[0] == W1
    assert compile_text(R2)[0] == W1
    assert compile_text(R3)[0] == W3
