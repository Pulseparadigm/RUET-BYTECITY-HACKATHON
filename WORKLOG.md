# Agent handoff log

Shared notes for any agent (or person) working in this repo. Anyone may edit this file.

**Rule:** after doing any work, add an entry to the work log and update "Current state" and "Next steps".

## Project

- RUET ByteCity Hackathon, "Night Watch" problem.
- Remote: https://github.com/Pulseparadigm/RUET-BYTECITY-HACKATHON (branch `main`)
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

Teammate's app is in `nightwatch/` (commit `9eadc33`, pulled). Read `nightwatch/HANDOFF.md` first for design, status and weak spots. Tests pass on this Mac (8/8, Python 3.13, venv at `nightwatch/.venv`). Per HANDOFF.md, not deployed and no video; **submissions lock 10 Dec 2026, 10:00 PM BDT**. `WORKLOG.md` and `nightwatch/replay.py` are not committed or pushed. No hosting CLI (fly/railway/render) installed; Docker daemon not running, so the image build is untested.

## Next steps

1. Deploy using the Dockerfile (one worker), then replay Night 0 against the public URL.
2. Submit base URL, GitHub repo and explanation video.
3. Widen compiler phrasing coverage.

## Work log

### 2026-12-10 (Claude Code)

- Checked GitHub CLI login: account `rifaro7`, write access to the repo. No pending invitations found.
- Cloned the repo into the local path (only commit at the time: `4c0ff05 Initial commit`).
- Created this file.
- Fetched from GitHub: nothing new. `origin/main` is still at `4c0ff05` and is the only remote branch.
- Pulled teammate's commit `9eadc33 Add nightwatch app` (17 files); read its HANDOFF.md and README.md.
- Ran `nightwatch` tests locally: 8 passed.
- Added `nightwatch/replay.py`. Against a local uvicorn server: 7/7 Night 0 responses match, and a second full replay (duplicates) also matches.
