# argmax-tender-watch (Maritime agent)

A small watcher that keeps the pre-tender signals current after the laptop is closed. Every morning a Maritime cron
trigger sends it `scan`. It reads the last 7 days of Finnish TED notices (TED search API, no key, about 1 request per
second) and applies **only the rules that beat chance** in our backtests. Each new flag carries the rule in words, the
signal notice (TED link and date), the expected window and the rule's track record (hits against the random-date
control). It answers in plain text. There is no LLM and no black box: the same input always gives the same flags.

On every scan it also re-checks the open flags. When the predicted call arrives on TED (same Y-tunnus and a similar
title, as in the backtest), the flag becomes a **live hit**. When the window ends without one, the flag becomes a
**miss**. `status` reports this live record next to the backtest.

## Rules applied (from `rules_bundle.json`, made by `bundle.py` from `data/derived/rules.json`)

| Rule | Watches on TED | Track record (backtest) |
| --- | --- | --- |
| `rerun-failed` | award notice with a lot closed without a winner (BT-142 = clos-nw) | 887 / 2458 vs 157.6 by chance (5.63×), median lead 11 d |
| `miner-rerun` | notice titled Keskeytysilmoitus / Keskeytetty | 31 / 36 vs 11.07 (2.80×), median lead 28 d |
| `pin-to-cn` | PIN or market consultation | 943 / 2138 vs 457.75 (2.06×), median lead 87 d |
| `search-pin-in-it-and-software-same-field` | PIN with CPV 48 / 72 | 69 / 189 vs 32.36 (2.13×), median lead 173 d |
| `search-pin-in-consulting-and-social` | PIN with CPV 79 / 80 / 98 | 27 / 79 vs 12.82 (2.11×), median lead 106 d |
| `inhouse-law-transition` | call, PIN, consultation or VEAT by a buyer on the State Treasury in-house register (290 buyer-service pairs planning a tender, plus 7 transition notices; `inhouse_forward.csv`) in that service's CPV | 53 / 290 vs 35 (1.51×), seasonal control |

The 12 other rules are not applied. They are listed under `rules` with their lifts: they don't beat chance or have no
backtest. When one notice fires several rules, the strongest one keeps the flag, in the same order as
`pipeline/flags.py priority()`, and the other rules are listed under "Also fires". Title matching, playbook steps
and HubSpot columns are copies of the product's code. `tests/watcher_smoke.py` checks that they stay identical.

Limits, stated:
- Hilma-only cancellations are not on TED, so `miner-rerun` sees only its TED share.
- The in-house match uses the register backtest's own definition (buyer plus the service's CPV). A match shows that
  a register buyer is buying in that field. It does not prove the call replaces the in-house contract, and every
  flag says so.

## Chat (`POST /chat {"message": ...}`, plain-text reply in JSON `response`)

- `today` / `what's new`: today's new flags with the reason, links, the expected window, the next playbook step, and the predicted calls that arrived
- `scan` (or `scan 30`): read the last 7 days (at most 31) now. A slow scan finishes in the background, and the reply comes within 22 s.
- `rules`: the rules applied, each with its IF/THEN, track record, control max and evidence file
- `open`: all open flags, soonest first. `flag <TED no.>` shows one flag with its full playbook.
- `status`: the live record, per rule
- `replay [from to]` (default 2026-09-01 .. 2026-11-27): the same rules run day by day on past TED days. Each
  publication day D sees only notices published up to D (the rules read the signal notice with today = D, as in the
  daily scan). Each flag is then graded with the notices after D up to today: **hit** (the predicted call arrived:
  same buyer and a similar title or CPV, `closes()`), **missed** (the window ended without one) or **open**. TED is
  fetched once, week by week, at no more than 1 request per second, and cached under `/data/replay/cache`, so a replay
  resumes if interrupted. A full 3-month replay takes about 75 s: the reply comes back as "running", and the replay
  keeps going in the background.
- `replay status`: totals per rule: flags, hits, missed, open, hit share of closed, the unbiased share of matured flags
  (whole window observed), median lead of hits, the backtest's hit share against its random-date control, and whether
  the replay months **overlap** the rule's backtest signals or lie **outside** them (`backtest_signals` in the bundle).
  It also lists the 5 best hits (signal -> call, TED links, days). `replay json` gives the same summary as JSON.
- anything else: help

GET: `/health`, `/flags/today.json`, `/export/hubspot.csv[?date=YYYY-MM-DD]`, and `/schedules` (always `[]`: the
schedule is the platform cron trigger, never an in-process timer).

## What it never does
- It contacts no one. The only outbound host is `api.ted.europa.eu` (`ALLOWED_HOSTS`, enforced in code and tested).
- It never pushes to HubSpot or any other CRM. It writes `/data/hubspot/new_flags_<date>.csv` and
  `/data/hubspot/open_flags.csv` in the product's HubSpot import columns (`site/serve.py HUB_COLS`), and a person
  imports them. It refuses a CSV row that looks like an e-mail address.

## Files under `/data`
`state.json` (every flag with its status and outcome, plus the last 60 scans), `flags/<date>.json` (that day's new
flags, the calls that arrived, and the scan log), and `hubspot/*.csv`.

## Local test (no Docker needed)
```bash
.venv/Scripts/python.exe -I watcher/bundle.py            # regenerate the bundle after rules.json changes
.venv/Scripts/python.exe -I tests/watcher_smoke.py       # offline fixture test: prints PASS / FAIL
PORT=8090 DATA_DIR=/tmp/wdata .venv/Scripts/python.exe -I watcher/app.py
curl -s localhost:8090/health
curl -s -X POST localhost:8090/chat -d '{"message":"scan"}'
```
Suggested `verify.sh` step for MAIN: `.venv/Scripts/python.exe -I tests/watcher_smoke.py` (about 4 s). It also fails when
the bundle is stale against `data/derived/rules.json`.

## Deploy (MAIN, after the owner's OK; needs the GitHub push and the owner's Maritime login)
The image is built from the repo-root `Dockerfile` and contains `watcher/app.py`, `rules_bundle.json` and
`inhouse_forward.csv` only (`.dockerignore` excludes everything else). It needs no secrets.
```bash
# 0. push main so that Dockerfile, .dockerignore and watcher/ are on GitHub (git push origin main, never --all)
npm install -g maritime-cli && maritime login && maritime whoami --json
# 1. create from the repo (custom framework; the app reads $PORT, which Maritime injects)
maritime create argmax-tender-watch --repo https://github.com/itswinther/Beats-Chance-Argmax-Viran-Challenge --branch main --framework custom --json
#    for a public read-only URL to /export/hubspot.csv as well, add: --public --port 8080
maritime status argmax-tender-watch --json                 # wait until it is running
# 2. optional settings (not secret)
maritime env set argmax-tender-watch SCAN_DAYS=7 --no-secret
# 3. the daily scan: 04:00 UTC = 06:00 Helsinki in winter (the CLI docs don't name the cron timezone; check with
#    `maritime triggers list` and the first fire in `maritime logs`)
maritime triggers create argmax-tender-watch --type cron --cron "0 4 * * *" --prompt "scan" --json
# 4. first run and checks
maritime chat argmax-tender-watch "scan"
maritime chat argmax-tender-watch "today"
maritime chat argmax-tender-watch "rules"
maritime chat argmax-tender-watch "status"
maritime logs argmax-tender-watch -n 50
```
After a rules change: run `bundle.py`, run the smoke test, commit, push, then `maritime deploy argmax-tender-watch --wait`.

### What was actually done (the repo is private, so the GitHub build failed)
Deployed from a local directory that holds the `Dockerfile`, `.dockerignore` and `watcher/` only:
```bash
mkdir -p deploy/watcher && cp Dockerfile .dockerignore deploy/ && cp watcher/{app.py,rules_bundle.json,inhouse_forward.csv,README.md} deploy/watcher/
maritime agents create --name argmax-tender-watch-v2 --from-dir deploy        # first time (MAIN)
# in-place redeploy of the same agent (keeps /data, the triggers and the live record):
maritime agents upload-source deploy --json                                    # -> data.s3Key
maritime deployments create --body-json '{"agentId":"<agent id>","source":"zip","uploadS3Key":"<s3Key>"}' --json
maritime deployments get <deployment id> --json --select status,errorMessage
```
`maritime agents list --json --select id,name,status` gives the agent id.

Not built: phrasing the digest with an LLM through `OPENROUTER_API_KEY`. It was optional, and the deterministic text is
easier to audit. It can be added later behind an env check, with the facts still coming from the rules.
