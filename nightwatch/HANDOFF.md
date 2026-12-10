# HANDOFF: Night Watch (Byte City AI Hackathon, Mission 01)

Written so another agent can continue without the original conversation.

## 1. Task
Build an HTTPS service with `GET /health` and `POST /decide` that acts as a real-time fraud-rule engine
for simulated banking "nights". Source docs (read them first, they are the spec):
- `../BYTECITY_AIHackathon_RUET_CSEFEST_2K27/problem_set/Night_Watch_Problem_Statement.pdf`
- `../BYTECITY_AIHackathon_RUET_CSEFEST_2K27/problem_set/Night_Watch_Rule_Language.pdf` (rule language + keyword table)
- `tests/Night_Watch_Night_0.json` (practice night with exact expected responses; not the hidden test set)

Deadlines: submissions lock 10 Dec 2026, 10:00 PM BDT; service must stay up until 12 Dec 10:00 PM.
Submit: base URL + GitHub repo + explanation video (tie-break only). None of that is done yet.
Scoring (100 marks): facts/features 18, rule engine 14, concurrency 12, out-of-order 12, consequences/Taka 12,
ledger 10, idempotency 9, validation 7, isolation 6. Responses are compared field by field; limit 8 s per request.

## 2. Status
DONE and tested locally (8 tests pass): everything below. NOT done: deployment, git repo, explanation video,
optional LLM fallback for the compiler, any load testing beyond unit tests.

## 3. Layout (`nightwatch/`)
| File | Role |
|---|---|
| `app/main.py` | FastAPI routes. Parses JSON (`MALFORMED_JSON`), validates, finds/creates the session, calls `Session.submit`. |
| `app/validation.py` | Envelope + per-type field checks -> 400 `MISSING_FIELD` / `INVALID_FIELD` / `UNKNOWN_TYPE` / `UNKNOWN_ACCOUNT`. `null` counts as missing except `memo` and `counterparty.first_seen`. |
| `app/session.py` | One night: ordering buffer, gap timer, duplicates, ledger, holds, freezes, hold capacity, verdicts, the 7-step pipeline. |
| `app/compiler.py` | English rule text -> compiled rule JSON (see section 5). Largest and riskiest file. |
| `app/features.py` | `SPECS` registry of all `f.*` features, built-in facts (`FactCtx`), history `Rec`. |
| `app/engine.py` | Condition/operator evaluation, priority+id ordering, stop, decision combining. |
| `app/timeutil.py` | Timestamp/date parsing (Dhaka UTC+6). |
| `tests/` | `test_night0.py` (replays the practice night incl. out-of-order wave), `test_behaviour.py`, `test_compiler.py`. |
| `Dockerfile`, `requirements.txt`, `README.md`, `.gitignore` | Deployment/run. |

## 4. How a request flows
1. `main.decide`: parse -> `validate_envelope` -> session lookup (`SESSION_START` creates the `Session`) -> `validate_event` -> `Session.submit`.
2. `submit`: already processed -> same stored reply (or 409 `PAYLOAD_MISMATCH`; `received_at` is ignored when comparing);
   already buffered -> join the same future; `seq < cursor` and never processed -> 409 `STALE_SEQ`; else buffer and `_drain`.
3. `_drain` (under a per-session `asyncio.Lock`) processes events strictly in seq order. If the next seq is missing and later ones wait,
   a timer (`gap_timeout_ms`) skips ALL missing slots below the lowest waiting seq. Invalid (400) events never reach the buffer, so they do not consume a seq.
4. `_process` runs the money pipeline (statement 10.2): credit-in -> frozen -> insufficient funds -> rule engine -> hold capacity
   (HOLD becomes APPROVE + `HOLD_CAPACITY_EXCEEDED` when the hour's capacity is used) -> freeze action -> apply money effect.
   History append happens after processing, so features see only earlier events.
5. Ledger: APPROVE debits; HOLD reserves (debits available); verdict FRAUD releases, LEGIT captures (and credits an INTERNAL payee);
   approved INTERNAL transfers credit the receiver at once; FRAUD on any processed TRANSFER marks its payee `confirmed_fraud`.

## 5. The compiler (`compiler.py`)
Steps: normalise + mask quoted strings / value lists / parentheses / "or more|less" -> extract outcome by regex
(`approve|hold|decline it`, reason phrase, `freeze the account`, `don't check any further rules` / `keep checking the rest`) ->
clean filler words -> `parse_cond` (recursive: `not`, `both..and`, `either..or`, "all of these:" / "N things:" lists, bare `and`/`or` chains split on the WORDS only, commas can sit inside a leaf) ->
`parse_leaf` (window extraction, operator+value, then subject: `_builtin` -> `resolve_feature` -> `_FIELDS` -> enum words).
- `resolve_feature` extracts aggregate kind / event types / key / window / "includes this one" flag and matches a `SPECS` entry exactly. A window the table does not define gives no match -> unknown.
- Unknown/undefined things compile to `x.unknown` (always missing, so the leaf is false). The compiler never returns 422 for bad wording; a rule that fails entirely is replaced by a never-matching rule.
- NOTE: the source contains literal `⟦ ⟧` placeholder characters. Use the Edit tool, not `\u27e6` escapes, when patching regexes there.

## 6. Judgement calls (spec is silent; change if evidence appears)
- Multiple matched rules: most severe decision wins (DECLINE > HOLD > APPROVE). `reason_codes` = non-NONE reasons of matched rules in evaluation order, de-duplicated, else `["NONE"]`.
- Freeze only if the final decision is DECLINE and a matched DECLINE rule has `freeze`.
- Gap handling skips every missing slot below the lowest waiting event at once.
- `facts` holds every non-`event.*` fact/feature of every ENABLED rule (even after a stop), `null` for missing; omitted for responses that never reached the engine (`{}`).
- No-rules night (failed SESSION_START): the config ruleset's `default` applies.

## 7. Known weak spots / next steps (highest value first)
1. Compiler coverage. Hidden nights word rules differently. Write many more paraphrases per keyword in `tests/test_compiler.py`
   (the Rule Language PDF 1.7 lists the desk's conventions: boundaries, lists, "is missing or null", enum plain words, etc.) and extend patterns.
   Weak areas: "includes this one" detection, enum plain-word phrasing, `age_band`, boolean negations, `event.type` by plain name (not implemented), date-style values.
2. Optional LLM fallback (not written): call an LLM with the keyword table when a leaf is unresolved. Must stay under the 8 s limit; keep it opt-in via an env key.
3. Deploy (Render/Railway/Fly via the Dockerfile; one worker only), then run the Night 0 replay against the public URL. Keep it up until 12 Dec 22:00.
4. Push to a GitHub repo (public or shared with the organiser) and record the explanation video.
5. Load test: several nights at once, bursts of ~30 requests, duplicates, out-of-order waves (stagger up to 100 ms), late copies after 4 s.
6. Unverified details: explanation text format (not scored), `balance_after` on declined events (currently the unchanged balance).

## 8. Environment notes
- Windows, Git Bash/PowerShell. Python 3.11 at `F:\pyhton-3.11`. Project venv: `.venv` inside this folder; the user wants installs kept on F: (not C:).
  An early global `pip install` of fastapi/uvicorn/httpx/pytest went to `C:\Users\johnd\AppData\Roaming\Python\Python311`; the user was told and can ask for removal.
- Run tests: `.venv\Scripts\python -m pytest -q tests` (from `nightwatch/`).
- Run server: `.venv\Scripts\python -m uvicorn app.main:app --port 8000 --workers 1`.
- Avoid broad process kills (`taskkill` by name); one such command was denied by the permission classifier. Start servers as a child process and terminate that child.
