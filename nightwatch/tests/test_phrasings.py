"""Paraphrase coverage: one condition per keyword-table row, worded the way Rule Language 1.7 allows.
Run: python -m pytest -q tests/test_phrasings.py   (or python tests/test_phrasings.py for a report)
"""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app.compiler import compile_text

TAIL = ", hold it for the analysts as mule activity, and keep checking the rest."
OUT4 = "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"


def L(f, op, v):
    return {"fact": f, "op": op, "value": v}


CASES = [
    # ---- built-in facts
    ("the account's available balance just before this event is less than 5000 Taka", L("account.balance", "lt", 5000)),
    ("what the customer could still spend from the account before this event is 1000 or less", L("account.balance", "lte", 1000)),
    ("the hour on a Dhaka clock when it happened is 2 or more", L("txn.hour", "gte", 2)),
    ("the Dhaka hour of the event is less than 5", L("txn.hour", "lt", 5)),
    ("the place it was made is the customer's home area", L("txn.geo_is_home", "eq", True)),
    ("whether the event was made in the customer's home city is false", L("txn.geo_is_home", "eq", False)),
    ("the amount as a percentage of the customer's average monthly outgoing amount is 300 or more", L("txn.amount_pct_of_monthly_avg", "gte", 300)),
    ("the amount is at least 500 percent of the customer's monthly average outgoing", L("txn.amount_pct_of_monthly_avg", "gte", 500)),
    ("it's a transfer to a payee they have never paid before", L("counterparty.is_new", "eq", True)),
    ("the payee is new", L("counterparty.is_new", "eq", True)),
    ("the customer first paid this payee 3 days ago or less", L("counterparty.first_seen_days", "lte", 3)),
    ("the number of days since the customer first paid this payee is less than 7", L("counterparty.first_seen_days", "lt", 7)),
    ("the bank's analysts have confirmed the payee as a fraudster", L("counterparty.confirmed_fraud", "eq", True)),
    ("the payee was added as a beneficiary 10 minutes ago or less", L("counterparty.mins_since_beneficiary_add", "lte", 10)),
    ("the minutes since the customer last added this payee as a beneficiary is less than 30", L("counterparty.mins_since_beneficiary_add", "lt", 30)),
    # ---- event fields
    ("the amount is 50000 Taka or more", L("event.amount", "gte", 50000)),
    ("it was sent by RTGS", L("event.rail", "eq", "RTGS")),
    ("the rail is one of these: \"NPSB\", \"BEFTN\"", L("event.rail", "in", ["NPSB", "BEFTN"])),
    ("the customer is elderly", L("event.customer.segment", "eq", "ELDERLY")),
    ("the customer is aged 60 or more", L("event.customer.age_band", "eq", "60+")),
    ("the customer's age band is 18-25", L("event.customer.age_band", "eq", "18-25")),
    ("the account was opened 30 days ago or less", L("event.customer.account_age_days", "lte", 30)),
    ("the customer was last active 180 days or more before tonight", L("event.customer.last_active_days", "gte", 180)),
    ("the customer's average monthly outgoing amount is 0", L("event.customer.avg_monthly_out", "eq", 0)),
    ("the memo contains any of these, ignoring case: \"gift\", \"lottery\"", L("event.memo", "contains_any", ["gift", "lottery"])),
    ("the memo is missing or null", L("event.memo", "is_missing", None)),
    ("the merchant's country is none of these: \"BD\"", L("event.merchant.country", "not_in", ["BD"])),
    ("the merchant category is \"GAMING\"", L("event.merchant.category", "eq", "GAMING")),
    ("the card was used online", L("event.entry_mode", "eq", "ONLINE")),
    ("the bill is one of these: \"GAS\"", L("event.biller_category", "in", ["GAS"])),
    ("the remittance came from \"MY\"", L("event.source_country", "eq", "MY")),
    ("the payee's bank is \"Eastern Bank\"", L("event.counterparty.bank", "eq", "Eastern Bank")),
    ("the payee's name contains any of these, ignoring case: \"traders\"", L("event.counterparty.name", "contains_any", ["traders"])),
    ("the geo is not equal to \"Dhaka\"", L("event.geo", "neq", "Dhaka")),
    ("the MFS agent is \"AG-7\"", L("event.agent_id", "eq", "AG-7")),
    # ---- features
    (f"the account has already sent 1 or more {OUT4} in the 10 minutes before this one", L("f.out_count_10m", "gte", 1)),
    (f"the number of {OUT4} from the same account in the 30 minutes before this one is 5 or more", L("f.out_count_30m", "gte", 5)),
    (f"the number of {OUT4} from this account in the 60 minutes before this one is 4 or more", L("f.out_cnt_60m", "gte", 4)),
    (f"the total amount of {OUT4} from this account in the 60 minutes before this one is 100000 Taka or more", L("f.out_sum_60m", "gte", 100000)),
    (f"the sum of the amounts of {OUT4} from this account in the 30 minutes up to and including this one is 50000 or more", L("f.out_sum_30m_inc", "gte", 50000)),
    ("the account's previous outgoing payment (a transfer, MFS cash-out, card payment or bill payment) was 2 minutes ago or less", L("f.mins_since_out", "lte", 2)),
    ("the customer has failed to log in 2 or more times in the 45 minutes before this event", L("f.failed_logins_45m", "gte", 2)),
    ("the number of failed logins by this customer in the 20 minutes before this event is 3 or more", L("f.failed_logins_20m", "gte", 3)),
    ("the customer failed to log in 3 or more times in the 25 minutes before this event", L("f.failed_25m", "gte", 3)),
    ("the customer failed to log in 3 or more times in the 15 minutes before this event", L("x.unknown", "gte", 3)),
    ("the customer's SIM was swapped 60 minutes ago or less", L("f.mins_since_sim_swap", "lte", 60)),
    ("the customer changed their device 30 minutes ago or less", L("f.mins_since_device_change", "lte", 30)),
    ("the customer's password was reset 20 minutes ago or less", L("f.mins_since_reset", "lte", 20)),
    ("the method of the customer's latest password reset is \"CALL_CENTER\"", L("f.last_reset_method", "eq", "CALL_CENTER")),
    ("the customer's last successful login was 5 minutes ago or less", L("f.mins_since_login", "lte", 5)),
    ("the customer's latest failed login was 10 minutes ago or less", L("f.mins_since_fail", "lte", 10)),
    ("the new device from the customer's latest device change is \"D-9\"", L("f.new_device", "eq", "D-9")),
    ("the customer logged in from 3 or more different devices in the 60 minutes before this event", L("f.devices_60m", "gte", 3)),
    ("3 or more different customers logged in or made transfers from this device in the 60 minutes before this event", L("f.dev_people_60m", "gte", 3)),
    ("this device had 3 or more failed logins in the 30 minutes before this event", L("f.dev_fail_30m", "gte", 3)),
    ("this device made 2 or more transfers or MFS cash-outs of at least 10000 Taka each in the 60 minutes before this one", L("f.dev_big_60m", "gte", 2)),
    ("the payee received transfers from 3 or more different accounts in the 60 minutes before this one", L("f.payers_60m", "gte", 3)),
    ("the payee received transfers from 3 or more different accounts in the 60 minutes up to and including this one", L("f.senders_to_cp_60m", "gte", 3)),
    ("the number of different accounts that sent transfers to this payee in the 15 minutes before this one, counting this one, is 4 or more", L("f.senders_15m", "gte", 4)),
    ("the number of different accounts that sent transfers to this payee in the 30 minutes before this one, including this one, is 4 or more", L("f.cp_senders_30m", "gte", 4)),
    ("the total this account sent by transfer to payees it had never paid before in the 90 minutes before this one is 30000 Taka or more", L("f.out_new_sum_90m", "gte", 30000)),
    ("the largest transfer from this account in the 60 minutes before this one is 20000 Taka or more", L("f.tr_max_60m", "gte", 20000)),
    ("the memo of this account's previous transfer contains any of these, ignoring case: \"gift\"", L("f.last_memo", "contains_any", ["gift"])),
    ("the memo of this account's previous transfer or MFS cash-out contains any of these, ignoring case: \"gift\"", L("f.last_out_memo", "contains_any", ["gift"])),
    ("the total amount of the customer's transfers and logins in the 60 minutes before this one is 50000 or more", L("f.cust_amt_60m", "gte", 50000)),
    ("this card was used for 3 or more card payments in the 30 minutes before this one", L("f.card_30m", "gte", 3)),
    ("the same card made 3 or more card payments in the 5 minutes before this one", L("f.card_cnt_5m", "gte", 3)),
    ("the number of card payments with this card in the 10 minutes before this one is 3 or more", L("f.card_count_10m", "gte", 3)),
    ("the number of card payments with this card in the 15 minutes before this one is 3 or more", L("f.card_txn_15m", "gte", 3)),
    ("the largest card payment on this card in the 120 minutes up to and including this one is 20000 or more", L("f.card_max_120m", "gte", 20000)),
    ("the largest card payment on this card in the 30 minutes before this one is 20000 or more", L("f.card_max_30m", "gte", 20000)),
    ("this card made 3 or more card payments of 100 Taka or less in the 10 minutes before this one", L("f.small_card_10m", "gte", 3)),
    ("the account used 3 or more different MFS agents in the 90 minutes up to and including this one", L("f.agents_90m", "gte", 3)),
    ("the customer made 2 or more MFS cash-outs in the 60 minutes before this one", L("f.cash_count_60m", "gte", 2)),
    ("the largest MFS cash-out from this account in the 45 minutes before this one is 20000 or more", L("f.cash_max_45m", "gte", 20000)),
    ("the account made 2 or more MFS cash-outs in the 10 minutes before this one", L("f.cashouts_10m", "gte", 2)),
    ("the account made 2 or more bill payments in the 20 minutes before this one", L("f.bills_20m", "gte", 2)),
    # ---- event type by plain name
    ("the event is a card payment", L("event.type", "eq", "CARD_TXN")),
    ("this is an MFS cash-out", L("event.type", "eq", "MFS_CASHOUT")),
    ("it is not a transfer", L("event.type", "neq", "TRANSFER")),
    ("the event is a card payment or a bill payment", L("event.type", "in", ["CARD_TXN", "BILL_PAY"])),
    # ---- compound
    ("either the memo is missing or null or the amount is 1000 or more",
     {"any": [L("event.memo", "is_missing", None), L("event.amount", "gte", 1000)]}),
    ("it's a transfer to a payee they have never paid before and the amount is 50000 Taka or more",
     {"all": [L("counterparty.is_new", "eq", True), L("event.amount", "gte", 50000)]}),
    ("the account made 2 or more transfers or MFS cash-outs in the 10 minutes before this one", L("x.unknown", "gte", 2)),
    # ---- types and undefined things
    ("whether the payee is new equals the number 1", L("counterparty.is_new", "eq", 1)),
    ("the amount is equal to the string \"7000\"", L("event.amount", "eq", "7000")),
    ("the customer's risk score is 80 or more", L("x.unknown", "gte", 80)),
]


def run():
    bad = []
    for cond, want in CASES:
        try:
            got = compile_text("If " + cond + TAIL)[0]["when"]
        except Exception as e:  # noqa: BLE001
            got = f"ERROR {e}"
        if got != want:
            bad.append((cond, want, got))
    return bad


def test_phrasings():
    bad = run()
    assert not bad, "\n".join(f"{c}\n   want {json.dumps(w)}\n   got  {json.dumps(g)}" for c, w, g in bad)


if __name__ == "__main__":
    bad = run()
    for c, w, g in bad:
        print(f"MISS: {c}\n   want {json.dumps(w)}\n   got  {json.dumps(g)}")
    print(f"\n{len(CASES) - len(bad)}/{len(CASES)} phrasings compile correctly")
