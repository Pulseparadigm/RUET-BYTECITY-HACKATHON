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
| `problem_set/Night_Watch_Problem_Statement.pdf` | Problem statement (not yet read) |
| `problem_set/Night_Watch_Rule_Language.pdf` | Rule language spec (not yet read) |
| `problem_set/Night_Watch_Night_0.json` | Night 0 data (not yet read) |
| `nightwatch/replay.py` | Replays Night 0 against any URL: `nightwatch/.venv/bin/python nightwatch/replay.py <base-url>` |
| `WORKLOG.md` | This log |

## Current state

**Submission URL:** https://night-watch-rifa.onrender.com (Render, deployed from `rifaro7/RUET-BYTECITY-HACKATHON`; Night 0 replay 7/7). Older service, same code: https://night-watch-1s95.onrender.com (Render, free tier, deployed from the public repo link, so it does NOT auto-deploy: after pushing, open the service and use Manual Deploy > Deploy latest commit). Night 0 replay against it: 7/7.

Teammate's app is in `nightwatch/` (commit `9eadc33`, pulled). Read `nightwatch/HANDOFF.md` first for design, status and weak spots. Tests pass on this Mac (8/8, Python 3.13, venv at `nightwatch/.venv`). Per HANDOFF.md, not deployed and no video; **submissions lock 10 Dec 2026, 10:00 PM BDT**. `WORKLOG.md` and `nightwatch/replay.py` pushed in `393534d`. No hosting CLI (fly/railway/render) installed; Docker image builds and passes Night 0 (7/7) locally.

## Next steps

1. Submit base URL, GitHub repo and explanation video.
2. Widen compiler phrasing coverage.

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
