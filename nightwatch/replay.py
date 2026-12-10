"""Replay the Night 0 practice night against a running server and compare graded fields.

Usage: python replay.py https://your-service.example.com
Exit code 0 if every response matches, 1 otherwise.
"""
import asyncio, json, pathlib, sys, time
import httpx

NIGHT = json.loads((pathlib.Path(__file__).parent / "tests" / "Night_Watch_Night_0.json").read_text(encoding="utf8"))
GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after"]


def diff(got_status, got, d):
    errs = []
    if got_status != d["status"]:
        errs.append(f"status {got_status} != {d['status']}")
    exp = d["body"]
    for k in GRADED:
        if k in exp and got.get(k) != exp[k]:
            errs.append(f"{k}: got {got.get(k)!r}, want {exp[k]!r}")
    for k, v in exp.get("facts", {}).items():
        if (got.get("facts") or {}).get(k) != v:
            errs.append(f"facts.{k}: got {(got.get('facts') or {}).get(k)!r}, want {v!r}")
    return errs


async def main(base):
    base = base.rstrip("/")
    async with httpx.AsyncClient(base_url=base, timeout=90) as c:
        t = time.time()
        r = await c.get("/health")
        print(f"/health -> {r.status_code} {r.text[:200]} ({time.time() - t:.1f}s)")
        dl, i, bad, slow = NIGHT["deliveries"], 0, 0, 0

        async def send(x, delay=0.0):
            await asyncio.sleep(delay)
            t0 = time.time()
            r = await c.post("/decide", json=x["event"])
            return r, time.time() - t0

        while i < len(dl):
            d = dl[i]
            if d["wave"] == "seq":
                batch = [(d, await send(d))]
                i += 1
            else:  # out-of-order block, sent in the listed order 20 ms apart
                block = [x for x in dl if x["wave"] == d["wave"] and x.get("block") == d.get("block")]
                order = NIGHT["waves"][0]["order"]
                block.sort(key=lambda x: order.index(x["event"]["seq"]))
                rs = await asyncio.gather(*[send(x, n * 0.02) for n, x in enumerate(block)])
                batch = list(zip(block, rs))
                i += len(block)
            for x, (r, dt) in batch:
                try:
                    body = r.json()
                except ValueError:
                    body = {}
                errs = diff(r.status_code, body, x)
                slow += dt > 8
                tag = "OK  " if not errs else "FAIL"
                print(f"{tag} seq={x['event'].get('seq')} type={x['event'].get('type')} {dt*1000:.0f}ms")
                for e in errs:
                    print("     ", e)
                bad += bool(errs)
        print(f"\n{len(dl) - bad}/{len(dl)} matched, {slow} over 8 s")
        return 0 if bad == 0 and slow == 0 else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(asyncio.run(main(sys.argv[1])))
