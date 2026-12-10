import asyncio, copy, time
import httpx
from app.main import app, SESSIONS

CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
        "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"}
CUST2 = dict(CUST, id="C-2")


def ts(m, s=0):
    from datetime import datetime, timedelta
    d = datetime(2026, 12, 10, 22, 0, 0) + timedelta(minutes=m, seconds=s)
    return d.strftime("%Y-%m-%dT%H:%M:%S") + "+06:00"


def ev(seq, typ, m=None, **kw):
    m = seq if m is None else m
    return {"session_id": "S", "seq": seq, "type": typ, "ts": ts(m), "received_at": ts(m, 1), **kw}


def start(rules, cap=5, gap=300, bal=100000):
    return ev(1, "SESSION_START", config={
        "night_start": ts(0), "night_end": ts(300), "hold_capacity_per_hour": cap, "gap_timeout_ms": gap,
        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": bal},
                     {"account_id": "A-2", "customer_id": "C-2", "balance": 1000}],
        "rules": {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": rules}})


def tr(seq, amt, rail="NPSB", cp="X-9", m=None, first_seen=None, **kw):
    return ev(seq, "TRANSFER", m, customer=CUST, account_id="A-1", amount=amt, rail=rail, device_id="D", geo="Dhaka",
              counterparty={"account_id": cp, "bank": "B", "name": "N", "first_seen": first_seen}, **kw)


HOLD_BIG = {"id": "R-H", "priority": 1, "enabled": True,
            "text": "If the amount is 5000 Taka or more, then hold it for the analysts as an account takeover, and keep checking the rest."}
DECL = {"id": "R-D", "priority": 2, "enabled": True,
        "text": "Decline it as a social engineering scam and freeze the account when the amount is more than 50000 Taka. Don't check any further rules."}


def run(coro):
    SESSIONS.clear()
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            return await coro(c)
    return asyncio.run(go())


def post(c, e):
    return c.post("/decide", json=e)


def test_hold_capacity_balance_verdict_freeze():
    async def go(c):
        assert (await post(c, start([HOLD_BIG, DECL], cap=1))).status_code == 200
        r = (await post(c, tr(2, 6000))).json()
        assert r["decision"] == "HOLD" and r["balance_after"] == 94000 and r["reason_codes"] == ["ACCOUNT_TAKEOVER"]
        r = (await post(c, tr(3, 7000))).json()   # capacity 1 used -> approve
        assert r["decision"] == "APPROVE" and r["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"] and r["matched_rules"] == ["R-H"]
        assert r["balance_after"] == 87000
        r = (await post(c, ev(4, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"))).json()
        assert r["decision"] == "ACK"
        r = (await post(c, tr(5, 100, cp="X-9"))).json()
        assert r["balance_after"] == 87000 + 6000 - 100  # FRAUD verdict released the hold
        r = (await post(c, tr(6, 200000))).json()
        assert r["decision"] == "DECLINE" and r["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    run(go)


def test_freeze_then_frozen():
    async def go(c):
        await post(c, start([DECL], bal=500000))
        r = (await post(c, tr(2, 60000))).json()
        assert r["decision"] == "DECLINE" and r["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
        r = (await post(c, tr(3, 10))).json()
        assert r["reason_codes"] == ["ACCOUNT_FROZEN"] and r["matched_rules"] == []
        r = (await post(c, ev(4, "SALARY_CREDIT", customer=CUST, account_id="A-1", amount=50, source="X"))).json()
        assert r["decision"] == "APPROVE" and r["balance_after"] == 500050
    run(go)


def test_duplicate_mismatch_stale_and_gap():
    async def go(c):
        await post(c, start([HOLD_BIG], gap=300))
        a = await post(c, tr(2, 6000))
        b = await post(c, tr(2, 6000))
        assert a.json() == b.json()
        assert (await post(c, tr(2, 6001))).status_code == 409
        assert (await post(c, tr(2, 6001))).json() == {"error": "PAYLOAD_MISMATCH"}
        # seq 3 never arrives: seq 4 waits ~gap then proceeds
        t0 = time.time()
        r = await post(c, tr(4, 100))
        assert r.status_code == 200 and 0.25 < time.time() - t0 < 1.5
        late = await post(c, tr(3, 100))
        assert late.status_code == 409 and late.json() == {"error": "STALE_SEQ"}
    run(go)


def test_errors():
    async def go(c):
        r = await c.post("/decide", content=b"{nope")
        assert (r.status_code, r.json()) == (400, {"error": "MALFORMED_JSON"})
        r = await c.post("/decide", content=b"[1]")
        assert r.json() == {"error": "MALFORMED_JSON"}
        assert (await post(c, tr(2, 5))).json() == {"error": "UNKNOWN_SESSION"}
        await post(c, start([]))
        bad = tr(2, 5); bad["type"] = "NOPE"
        assert (await post(c, bad)).json() == {"error": "UNKNOWN_TYPE"}
        bad = tr(2, 5); del bad["rail"]
        assert (await post(c, bad)).json() == {"error": "MISSING_FIELD"}
        bad = tr(2, 5); bad["amount"] = 0
        assert (await post(c, bad)).json() == {"error": "INVALID_FIELD"}
        bad = tr(2, 5); bad["amount"] = 1.5
        assert (await post(c, bad)).json() == {"error": "INVALID_FIELD"}
        bad = tr(2, 5); bad["ts"] = "yesterday"
        assert (await post(c, bad)).json() == {"error": "INVALID_FIELD"}
        bad = tr(2, 5); bad["account_id"] = "A-77"
        assert (await post(c, bad)).json() == {"error": "UNKNOWN_ACCOUNT"}
        bad = tr(2, 5, rail="INTERNAL", cp="A-77")
        assert (await post(c, bad)).json() == {"error": "UNKNOWN_ACCOUNT"}
        # invalid events do not consume their seq
        assert (await post(c, tr(2, 5))).status_code == 200
    run(go)


def test_internal_transfer_credit_and_hold_legit():
    async def go(c):
        await post(c, start([HOLD_BIG]))
        r = (await post(c, tr(2, 1000, rail="INTERNAL", cp="A-2"))).json()
        assert r["decision"] == "APPROVE"
        r = (await post(c, ev(3, "SALARY_CREDIT", customer=CUST2, account_id="A-2", amount=1, source="s"))).json()
        assert r["balance_after"] == 2001
        r = (await post(c, tr(4, 8000, rail="INTERNAL", cp="A-2"))).json()
        assert r["decision"] == "HOLD"
        await post(c, ev(5, "ANALYST_VERDICT", ref_seq=4, verdict="LEGIT"))
        r = (await post(c, ev(6, "SALARY_CREDIT", customer=CUST2, account_id="A-2", amount=1, source="s"))).json()
        assert r["balance_after"] == 2001 + 8000 + 1
    run(go)
