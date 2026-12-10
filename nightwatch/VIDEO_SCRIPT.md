# Explanation video script (about 5 minutes)

Record your screen (OBS, or Win+G on Windows) while reading the narration. Each section lists what to show.
The video is only used as a tie-break, so clear and honest beats polished.

## 1. The problem (0:00-0:30)
**Show:** the Problem Statement PDF, page "What You Are Building".
**Say:** "Night Watch is a real-time fraud rule engine for a fictional bank. Rules arrive as spoken English and
change mid-night. Events arrive late, twice, out of order, or never. Money must stay correct. I built one HTTP
service with two endpoints, /health and /decide."

## 2. Architecture (0:30-1:15)
**Show:** the folder tree in the editor, then HANDOFF.md section 3.
**Say:** "It is FastAPI with one in-memory session per night. validation.py checks requests and returns the exact
error codes. session.py handles ordering and the bank. compiler.py turns English rules into JSON rules.
features.py computes the facts and history features. engine.py evaluates the rules."

## 3. Ordering and reliability (1:15-2:15)
**Show:** app/session.py `submit`, `_drain`, `_gap_fired`.
**Say:** "Every night has a cursor. An event is processed only when its seq is next. If seq 4 arrives before 3, it waits.
If 3 never comes, a timer gives up after the gap timeout and the night moves on. Duplicates get the stored answer, a
different payload gets 409, and a late copy of a skipped event gets STALE_SEQ. Invalid events never take a seq's turn."

## 4. The bank pipeline (2:15-3:00)
**Show:** `_money` in session.py.
**Say:** "Money in is credited. A frozen account is declined, then insufficient funds, then the rule engine. A HOLD
reserves the amount. If the hour's analyst capacity is used up it becomes APPROVE with HOLD_CAPACITY_EXCEEDED.
Analyst verdicts release or capture holds, and a FRAUD verdict marks the payee as a confirmed fraudster."

## 5. The rule compiler (3:00-4:00)
**Show:** the two rule texts from Night 0 in the Rule Language PDF, then tests/test_compiler.py.
**Say:** "The desk speaks each rule in English following fixed conventions. I extract the outcome, parse the and/or/not
structure, then map each phrase to a keyword from the table, using the window, event types and key to pick the exact
feature. Anything the table does not define becomes a missing fact, which is what the spec requires. Both wordings of the
Night 0 rule compile to exactly the JSON shown in the PDF."

## 6. Testing and honesty (4:00-4:45)
**Show:** the terminal running `python -m pytest -q tests`, all green.
**Say:** "I replay Night 0 including the out-of-order wave, and test gaps, duplicates, errors, holds, freezes and
internal transfers. The known weak spot is compiler coverage: hidden nights use other wording, so some phrasings may
degrade to a missing fact. When several rules match, the most severe decision wins, DECLINE over HOLD over
APPROVE, and the reason codes come only from the rules with that winning decision."

## 7. Close (4:45-5:00)
**Say:** "That is Night Watch: ordered, idempotent, ledger-correct, and rule-driven. Thanks for watching."

## Before you record
- Run the tests once so the green output is ready.
- Have the deployed URL open and show `/health` returning {"status":"ok"} if you have deployed it.
- Keep it under the length the submission form allows.
