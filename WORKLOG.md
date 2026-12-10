# Agent handoff log

Shared notes for any agent (or person) working in this repo. Anyone may edit this file.

**Rule:** after doing any work, add an entry to the work log and update "Current state" and "Next steps".

## Project

- RUET ByteCity Hackathon, "Night Watch" problem.
- Team remote `origin`: https://github.com/Pulseparadigm/RUET-BYTECITY-HACKATHON (branch `main`)
- Submission repo, remote `mine`: https://github.com/rifaro7/RUET-BYTECITY-HACKATHON (public). Keep in sync: `git push origin main && git push mine main`.
- Local path: `/Users/rifa/bytecityhacka`

## Files

| Path | What it is |
| --- | --- |
| `problem_set/Night_Watch_Problem_Statement.pdf` | Problem statement (read) |
| `problem_set/Night_Watch_Rule_Language.pdf` | Rule language spec (read) |
| `problem_set/Night_Watch_Night_0.json` | Night 0 data (not yet read) |
| `nightwatch/replay.py` | Replays Night 0 against any URL: `nightwatch/.venv/bin/python nightwatch/replay.py <base-url>` |
| `nightwatch/spec_check.py` | 100 black-box checks against any URL (validation, ledger, holds, freeze, idempotency, ordering, concurrency, isolation, engine): `nightwatch/.venv/bin/python nightwatch/spec_check.py <base-url>` |
| `nightwatch/tests/test_phrasings.py` | 87 rule wordings, one or more per keyword-table row; run in pytest |
| `WORKLOG.md` | This log |

## Current state

**Submission URL:** https://night-watch-rifa.onrender.com (Render, deployed from `rifaro7/RUET-BYTECITY-HACKATHON`; Night 0 replay 7/7). Older service, same code: https://night-watch-1s95.onrender.com (Render, free tier, deployed from the public repo link, so it does NOT auto-deploy: after pushing, open the service and use Manual Deploy > Deploy latest commit). Night 0 replay against it: 7/7.

Teammate's app is in `nightwatch/` (commit `9eadc33`, pulled). Read `nightwatch/HANDOFF.md` first for design, status and weak spots. Tests pass on this Mac (8/8, Python 3.13, venv at `nightwatch/.venv`). Per HANDOFF.md, not deployed and no video; **submissions lock 10 Dec 2026, 10:00 PM BDT**. `WORKLOG.md` and `nightwatch/replay.py` pushed in `393534d`. No hosting CLI (fly/railway/render) installed; Docker image builds and passes Night 0 (7/7) locally.

## Next steps

1. Nothing before judging: no commits or redeploys after 10 Dec 22:00.
2. Keep night-watch-rifa running until 12 Dec 22:00.
3. After the contest: delete the Gemini, Groq and Hugging Face keys that were pasted in chat.

## Work log

### 2026-12-10 (Claude Code)

- Checked GitHub CLI login: account `rifaro7`, write access to the repo. No pending invitations found.
- Cloned the repo into the local path (only commit at the time: `4c0ff05 Initial commit`).
- Created this file.
- Fetched from GitHub: nothing new. `origin/main` is still at `4c0ff05` and is the only remote branch.
- Pulled teammate's commit `9eadc33 Add nightwatch app` (17 files); read its HANDOFF.md and README.md.
- Ran `nightwatch` tests locally: 8 passed.
- Added `nightwatch/replay.py`. Against a local uvicorn server: 7/7 Night 0 responses match, and a second full replay (duplicates) also matches.
- Pushed `393534d` (WORKLOG.md + replay.py) to `main`.
- Built the Docker image locally and ran it: `/health` 200, Night 0 replay 7/7. Ready for Render.
- User deployed to Render: https://night-watch-1s95.onrender.com. Replay: `/health` 200, 7/7 matched, max 126 ms.
- Teammate said they pushed, but nothing arrived (remote still at `59833b2`). Opened issue #1 asking them to check and retry the push.
- Teammate confirmed there were no changes after `9eadc33`; the deployed version is complete. Closed issue #1.
- Created public repo `rifaro7/RUET-BYTECITY-HACKATHON` for submission and pushed the same history (remote `mine`). Render still deploys from the Pulseparadigm repo; code is identical.
- User deployed a second Render service from the rifaro7 repo: https://night-watch-rifa.onrender.com. Replay: 7/7 matched, max 110 ms. This is the URL to submit.
- Read both PDFs. Wrote `spec_check.py`: on the live service 98/100 passed. Failure: a boolean fact compared with another type ("the number 1") was coerced to true; the spec says it must never match.
- Wrote `tests/test_phrasings.py`: 68/80 at first. Fixed in `app/compiler.py`: kept typed values on boolean facts; masked "missing or null", "up to and including", and lists of event kinds before and/or splitting; "of at least 10000" / "of 100 or less" treated as feature filters; windowed leaves resolve to features before built-ins; lone quoted value means eq; "the bill"; event.type by plain name ("the event is a card payment").
- After fixes: 87/87 phrasings, 9/9 pytest, Night 0 7/7, spec_check 100/100 (local server). Needs Manual Deploy on Render (night-watch-rifa) to go live.
- 20:09 user redeployed night-watch-rifa (`8b39e9b`). Live: Night 0 7/7, spec_check 100/100.
- 21:08 Removed the AI fallback (reverted `69d5b54`) at the user's request; never deployed. App code is back to the deployed version.
- 21:12 Restored the AI fallback (`69d5b54` re-applied) at the user's request. Off until ANTHROPIC_API_KEY is set on Render and the service is redeployed.
- 21:12 Redeployed night-watch-rifa at `6885d91` (AI fallback code present but off: no ANTHROPIC_API_KEY, no credits). Live: Night 0 7/7, spec_check 100/100. This is the final submission state.
- 21:16 AI fallback can now use Hugging Face (free): set `HF_TOKEN` on Render (model Qwen/Qwen2.5-72B-Instruct via router.huggingface.co, override with NW_LLM_MODEL). HF_TOKEN wins over ANTHROPIC_API_KEY. 15 pytest, 87/87, Night 0 7/7, spec_check 100/100 locally (AI off). Real HF call untested.
- 21:29 AI fallback: added free providers Groq (GROQ_API_KEY, llama-3.3-70b-versatile) and Gemini (GEMINI_API_KEY, gemini-2.5-flash); first key found wins (Groq, Gemini, HF). HF free tier returned 402 for two tokens.
- 21:34 AI fallback verified for real with a Gemini key (not saved): gemini-3.5-flash-lite, ~3-4.5 s, answers correct (txn.geo_is_home, f.out_count_30m, risk score -> x.unknown). Budget raised to 6 s. Local server with AI on: AI probe ACTIVE, Night 0 7/7, spec_check 100/100. To enable live: GEMINI_API_KEY on Render + redeploy.
- 21:47 GEMINI_API_KEY set on Render; live AI probe: ACTIVE on 2nd try (1st timed out at 6 s and fell back). Live: Night 0 7/7, spec_check 100/100. FINAL. Rotate the Gemini, Groq and HF keys after the contest (they were pasted in chat).
- 21:51 SUBMITTED. URL https://night-watch-rifa.onrender.com, repo https://github.com/rifaro7/RUET-BYTECITY-HACKATHON, video https://drive.google.com/file/d/1zTMRNfj6TEFri6piAKGhHrCrS3bROK46/view. No commits or redeploys after 22:00. Keep the Render service up until 12 Dec 22:00.
