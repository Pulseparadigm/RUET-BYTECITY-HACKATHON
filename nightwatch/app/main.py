import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .session import Session
from .validation import Err, validate_envelope, validate_event, validate_start

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
SESSIONS = {}


def _bad(*a):
    raise ValueError("bad constant")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request):
    raw = await request.body()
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
