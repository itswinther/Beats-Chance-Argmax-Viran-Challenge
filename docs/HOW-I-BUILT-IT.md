# How I built it

Solo, with coding agents in T3 Code driven by my own skills and workflows. Two rules shaped everything:
1. **Two sessions, and only one builds.** A builder session coordinates helper agents and commits. A second session never writes product code: it re-runs every number the builder posts, researches, and plays a sceptical judge.
2. **No number without a file and a control.** Every result goes to `evidence/` first. Every hit rate is shown next to the same signals given random dates. `verify.sh` recomputes the headline numbers and fails the build on personal data.

## Where the first answer was wrong, and what I did
| Sat | First answer | How it was caught | What changed (evidence) |
| --- | --- | --- | --- |
| 10:45 | My own first idea: a model that ranks signals by likelihood, plus a dashboard | Scored against Viran's notes ("no black box", "we don't judge dashboards") | Dropped it for explicit rules built from buyers' stated reasons and tested on past tenders |
| 11:00 | "Contract ends, so a re-tender comes" | Same contracts with random dates: 48.3 % vs 49.2 % | No signal. From then on every rule is reported against that control (`ted-probe-2026-11-28/backtest_eforms.txt`) |
| 11:10-11:50 | Kill check: 45 % of tenders state a reason (27/60); a keyword count said 19.9 % | Read the keyword hits (15 of 15 were boilerplate) and re-labelled the 60 | Keyword method dropped; 45 % corrected to **36.9 %** (208/564, 95 % CI 33-41), weak reasons excluded (`reasons-sample-FI_all_v2.json`) |
| 11:45 | Expiry rules beat chance (1.38×); the automated rule search found a 2.50× rule on held-out years | The second session found that the random dates were handicapped: their windows reached back before the award, where nothing could count | With a fair control: expiry **1.16×, not significant**, demoted to "watch" and pitched only as "public about 8 months earlier"; the search's best rule **failed (1.32×) and was dropped** (`advisory-redteam-2026-11-28/redteam_5_control.txt`) |
| 12:10 | 69 dated cases, a median 260 days before Viran's first notice | Re-checked every case against Viran's data and the live TED API | 7 overstated, one signal mis-attributed; the market consultations we hadn't fetched were added (616). Kauniainen: 346 → **280 days**. Headline now uses only rules that beat chance: median lead **94 days** (`advisory-proofset-2026-11-28/proofset.md`) |
| 12:22 | In-house register rule: 1.75× | Compared with the same autumn weeks in earlier years and with buyers not on the register | Real but smaller: **1.51×** (1.63-1.88× after removing the trend) (`inhouse-2026-11-28/README.md`) |
| 12:34 | Evidence and miner output ready to publish | Scanned for personal data | Nearly 200 officials' e-mail addresses in five files: redacted, raw rows kept local, history cleaned before the first push, verify step added |
| 13:15 | First full page | A separate critic agent playing a Viran data lead; 14 ranked findings | Headline numbers now come from proven rules only; "proven" and "watch" tiers; every rule's full IF/THEN shown; an escaping bug fixed (`95967fc`) |

## What held up
- **The buyer's own reason is a new signal source.** A rule the miner found, "cancellation notice → re-tender", hit 31 of 36 against 11.07 by chance (2.80×, no random draw of 1,000 reached it), but only weeks ahead (`backtest-miner-discontinued-2026-11-28/`).
- **The 2026 in-house law is the strongest new angle.** 3,311 contracts worth €2.1bn must end by 30.6.2027 or be justified. Verified dated cases include Taivassalo, whose own call cites the law (`inhouse-2026-11-28/`).
- **The demo moment changed too.** The first proposal replayed a recurring grit purchase: true, but obvious. Instead a judge can pick any Finnish tender, and the tool says "no rule covers this" when that's the honest answer (the rules that beat chance cover 55 of the 1,169 Finnish tenders in Viran's set that our data can reach, 4.7 %: `data/derived/summary.json`).
