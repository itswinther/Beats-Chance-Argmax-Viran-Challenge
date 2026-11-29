# Numbers diff: rule pin-stated-date (branch feat/pin-stated-date)

**Before** = main's code at commit b7a8a46, `bash verify.sh` run in this worktree on 2026-11-29 (flags `--today 2026-11-29`).
Main's tip 68d1917 changes no code, only docs and the newly tracked `rules.json` / `cases.json`. Those two files have the same JSON as this baseline's. The baseline `flags.json` is byte-identical to the main checkout's.
**After** = this branch (rebased on 68d1917), the same run.
Every number below was read by a script from `data/derived/summary.json`, `rules.json`, `flags.json` and `cases.json`.
None was typed by hand. The script is described at the end. `*` marks a changed number.

## Rules

| | number | before | after | source |
|---|---|---|---|---|
| * | rules total | 19 | 20 | summary.n_rules |
| * | rules tested (with a backtest) | 13 | 14 | summary.n_rules_tested; rules.json backtest not null |
| * | rules with status backtested | 6 | 7 | rules.json status |
| * | rules that beat chance | 6 | 7 | summary.n_beats |
| | found by machine (reason miner + rule search) | 7 | 7 | rules.json found_by, the logic of app.js foundTag |
| * | found by hand | 12 | 13 | same |

The new rule's numbers are copied by `scripts/stated_date/lane.py` from `evidence/signal-ideas-2026-11-29/pin-stated-date.json`:

- **Held-out 2025-26:** 142 / 532 vs 83.76 at random dates, control max 104, 0/1000 draws as good. Lift 1.6953. Median lead 107 d.
- **Train 2023-24:** 119 / 509 vs 39.48, lift 3.0142.
- **PIN-date anchor (held-out):** 93 vs 83.76, 83/1000 draws as good. Not better than chance.

Its control is stricter than pin-to-cn's, so its lift cannot be compared with pin-to-cn's 2.06×.

## Dated cases

| | number | before | after | source |
|---|---|---|---|---|
| * | dated cases of proven rules | 25 | 28 | summary.n_cases |
| * | median lead of those cases (d) | 86 | 88 | summary.median_lead |
| * | dated cases, all rules | 86 | 89 | summary.n_cases_all_rules |
| * | median lead, all rules' cases (d) | 342 | 336 | summary.median_lead_all_rules (read from evidence/coverage-2026-11-29-summary.json, main vs branch) |
| * | proven cases where Viran's data holds a notice before the tender | 12 | 15 | summary.n_vs |
| | median lead vs Viran of those (d) | 0 | 0 | summary.median_vs |
| | proven cases strictly before Viran's first notice (lead_vs_viran_days > 0) | 15 | 15 | cases.json + rules.json beats_chance |
| | median lead vs Viran of those (d) | 58 | 58 | same |

All three new cases are PINs, which Viran already sees. That gives each one lead_vs_viran_days = 0, the same as pin-to-cn. So they add to n_vs but not to "before Viran's first notice".

## Forward flags

| | number | before | after | source |
|---|---|---|---|---|
| * | proven flags | 409 | 416 | summary.flags_by_tier.proven.n |
| * | proven, expected within 90 d | 373 | 334 | ….proven.n_90 |
| * | proven, expected within 12 months | 396 | 379 | ….proven.n_365 |
| * | proven, next step due within 14 d | 278 | 246 | ….proven.n_due_14 |
| * | watch flags | 1184 | 1178 | summary.flags_by_tier.watch.n |
| * | watch, within 90 d | 273 | 267 | ….watch.n_90 |
| * | watch, within 12 months | 1181 | 1175 | ….watch.n_365 |
| | watch, step within 14 d | 173 | 173 | ….watch.n_due_14 |
| * | all flags | 1593 | 1594 | summary.flags_all_tiers.n |
| * | all, within 90 d | 646 | 601 | ….n_90 |
| * | all, within 12 months | 1577 | 1554 | ….n_365 |
| * | all, step within 14 d | 451 | 419 | ….n_due_14 |
| * | pin-stated-date flags (all proven) | 0 | 71 | flags.json |
| * | pin-to-cn flags, proven | 174 | 110 | flags.json |
| * | pin-to-cn flags, watch | 80 | 74 | flags.json |

**Why the 90-day and 14-day proven counts go down.** On 70 PINs, pin-stated-date replaces the pin-to-cn flag on the same PIN. The flag's expected date is now the date the buyer stated, not the pin-to-cn median lead. Those stated dates are often later, and some fall past 12 months. The per-rule counts are in `evidence/flags-2026-11-29.json` (filter_counts):

- 157 PINs state a window that is still open or ahead.
- 44 of them state a date less than 61 d after the PIN, outside the tested signal set.
- 8 already got their call.
- 105 were flagged.
- 31 of those lost the dedupe to a search-pin rule on the same PIN.
- 74 were kept: 71 within 12 months, all proven.

## Coverage, ICT lens, uncontested

| | number | before | after | source |
|---|---|---|---|---|
| | coverage (Viran FI tenders preceded by a proven signal) | 53 of 1,169 (0.0453) | 53 of 1,169 (0.0453) | summary.coverage |
| | coverage, all rules | 99 | 99 | summary.k_covered_all_rules |
| | ICT lens: proven within 90 d | 82 | 82 | summary.segments[ict].proven_90 |
| | ICT lens: proven within 12 months | 100 | 100 | summary.segments[ict].proven_365 |
| | ICT lens: proven, step within 14 d | 49 | 49 | summary.segments[ict].proven_due_14 |
| | ICT lens: watch within 12 months | 125 | 125 | summary.segments[ict].watch_365 |
| | 'uncontested last time' flags, all tiers | 147 | 147 | flags.json edge, the logic of app.js uncontested() |
| | 'uncontested last time' flags, proven | 21 | 21 | same |

## Unchanged and worth knowing

- **summary.hero_crm_flag** is unchanged: inhouse-law-transition:reg-b523a17824.
- **The hero test's CSV step** (tests/hero.spec.mjs, "hero_crm_flag or the first proven flag") now runs on pin-stated-date:111513-2026. No assertion in the test changed.

## How the numbers were read

A one-off script in the session scratchpad, `numbers.py`, loaded both folders. The before folder is a copy of `data/derived/` made after the baseline run; the after folder is `data/derived/` after the branch's verify.sh. The script printed every row above. "Found by machine/hand" and "uncontested" re-implement the page's own tests: `foundTag` and `edgeTag` in site/app.js.
