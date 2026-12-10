# Night Watch (Byte City AI Hackathon, Mission 01)

Real-time fraud-rule engine: `GET /health`, `POST /decide`.

## Run
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt pytest
.venv\Scripts\python -m uvicorn app.main:app --port 8000 --workers 1
.venv\Scripts\python -m pytest -q tests
```
Keep `--workers 1`: each night's state lives in memory.

## Deploy
Any host that runs a Dockerfile (Render, Railway, Fly.io...). The `Dockerfile` reads `$PORT`.
Free tiers cold-start, which is fine (the grader waits 90 s for `/health`). Keep it up until 12 Dec 22:00.

## Layout
- `app/main.py` routes, JSON/validation errors
- `app/validation.py` request schema -> 400 codes
- `app/session.py` per-night ordering (buffer, gap timeout, duplicates, stale), ledger, holds, freezes, pipeline
- `app/compiler.py` English rule text -> compiled rule JSON (keyword table)
- `app/features.py` built-in facts and all `f.*` features
- `app/engine.py` conditions, operators, priority/stop evaluation

## Judgement calls (the spec is silent)
- Several rules match: most severe decision wins (DECLINE > HOLD > APPROVE); `reason_codes` are the
  non-NONE reasons of matched rules in evaluation order, de-duplicated; `["NONE"]` if none.
- A gap is given up after `gap_timeout_ms`; every missing slot below the lowest waiting event is skipped together.
- Duplicate detection ignores `received_at`.
- Anything the keyword table does not define compiles to an always-missing fact (`x.unknown`), never a 422.

## Known limits
The compiler is deterministic and phrase-based. It passes the Night 0 texts and a set of varied
phrasings, but hidden nights use other wording, so unusual phrasings may compile wrongly (they then
degrade to "missing", not a crash). Extend the patterns in `app/compiler.py` as you find misses.
