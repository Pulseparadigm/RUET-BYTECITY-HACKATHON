import asyncio, json, pathlib
import httpx
from app.main import app, SESSIONS

NIGHT = json.loads((pathlib.Path(__file__).parent / "Night_Watch_Night_0.json").read_text(encoding="utf8"))
GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after"]


def check(got, exp):
    for k in GRADED:
        if k in exp:
            assert got.get(k) == exp[k], (k, got, exp)
    for k, v in exp.get("facts", {}).items():
        assert got["facts"].get(k) == v, (k, got["facts"], v)


async def _run():
    SESSIONS.clear()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        dl = NIGHT["deliveries"]
        i = 0
        while i < len(dl):
            d = dl[i]
            if d["wave"] == "seq":
                r = await c.post("/decide", json=d["event"])
                assert r.status_code == d["status"]
                check(r.json(), d["body"])
                i += 1
            else:  # out-of-order block: send in listed order, 20 ms apart
                block = [x for x in dl if x["wave"] == d["wave"] and x.get("block") == d.get("block")]
                order = NIGHT["waves"][0]["order"]
                block.sort(key=lambda x: order.index(x["event"]["seq"]))
                assert block[0]["event"]["seq"] == 4  # seq 4 really is sent first
                async def send(x, delay):
                    await asyncio.sleep(delay)
                    return await c.post("/decide", json=x["event"])
                rs = await asyncio.gather(*[send(x, n * 0.02) for n, x in enumerate(block)])
                for x, r in zip(block, rs):
                    assert r.status_code == x["status"]
                    check(r.json(), x["body"])
                i += len(block)


def test_replay_night0():
    asyncio.run(_run())
