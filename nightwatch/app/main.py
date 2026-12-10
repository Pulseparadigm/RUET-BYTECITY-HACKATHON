import json
import os
import time
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from .session import Session
from .validation import Err, validate_envelope, validate_event, validate_start

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
SESSIONS = {}

# Traffic log: one JSON line per /decide call, written to stdout (Render dashboard logs)
# and appended to LOG_FILE. Logging must never break a request.
LOG_FILE = os.environ.get("LOG_FILE", "traffic.jsonl")
LOG_TOKEN = os.environ.get("LOG_TOKEN", "")
_MAX = 20000


def _log(raw, status, body, ms):
    try:
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "ms": round(ms, 2),
            "status": status,
            "request": raw.decode("utf-8", "replace")[:_MAX],
            "response": body,
        }
        line = json.dumps(rec, ensure_ascii=False)
        print("TRAFFIC " + line, flush=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _bad(*a):
    raise ValueError("bad constant")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request):
    t0 = time.perf_counter()
    raw = await request.body()
    resp = await _decide(raw)
    try:
        body = json.loads(resp.body)
    except Exception:
        body = None
    _log(raw, resp.status_code, body, (time.perf_counter() - t0) * 1000)
    return resp


@app.get("/admin/traffic")
async def traffic(token: str = "", tail: int = 200):
    if not LOG_TOKEN or token != LOG_TOKEN:
        return JSONResponse({"error": "NOT_FOUND"}, status_code=404)
    try:
        with open(LOG_FILE, encoding="utf-8") as f:
            lines = f.readlines()[-max(1, tail):]
    except FileNotFoundError:
        lines = []
    return PlainTextResponse("".join(lines), media_type="application/x-ndjson")


async def _decide(raw):
    try:
        obj = json.loads(raw.decode("utf-8"), parse_constant=_bad)
    except Exception:
        return JSONResponse({"error": "MALFORMED_JSON"}, status_code=400)
    if not isinstance(obj, dict):
        return JSONResponse({"error": "MALFORMED_JSON"}, status_code=400)
    try:
        typ = validate_envelope(obj)
        sess = SESSIONS.get(obj["session_id"])
        if typ == "SESSION_START":
            validate_start(obj)
            if sess is None:
                sess = SESSIONS[obj["session_id"]] = Session(obj["session_id"], obj["config"])
        else:
            if sess is None:
                raise Err(400, "UNKNOWN_SESSION")
            validate_event(obj, typ, sess.acct)
    except Err as e:
        return JSONResponse({"error": e.code}, status_code=e.status)
    status, body = await sess.submit(obj)
    return JSONResponse(body, status_code=status)
