# Beats Chance: pre-tender signals, tested

**Viran challenge, "Win before the tender drops"** (Aaltoes Prompt Strategy Hackathon, 28–29.11.2026, solo team Argmax).

**Live demo:** https://itswinther.github.io/pre-tender-signals/ (static copy; the CRM button exports a CSV there)

Pre-tender signals are easy to list and hard to trust. This project writes each signal as an explicit IF-THEN rule and tests it against chance on TED history. Only the rules that pass flag upcoming tenders.

## What the tests showed
- **A contract end date tells you a re-tender will come, not when.** For contracts over EUR 1M the stated end date predicts the timing no better than a random date (1.06×; 388 of 1,000 random dates did as well).
- **The in-house register beats chance.** Finland's 2026 procurement law forces contracts with in-house companies onto the market. The State Treasury lists 3,311 of them by buyer; 818 rows say the buyer plans to tender. Taivassalo's row was public on 2.10.2026 and its ICT call came on 2.11.2026 ([TED 757560-2026](https://ted.europa.eu/en/notice/-/detail/757560-2026)), 31 days later.
- **Cancellations beat chance.** A cancelled procedure is re-tendered within six months in 31 of 36 cases (86 %); random dates give 10. Median lead 28 days.
- **Failed procedures beat chance.** A lot closed with no winner is re-run within 60 days 35 % of the time, against 6 % by chance. Median lead 11 days.
- **Four of the seven proven rules are PIN rules.** They rank and time Viran's existing signal (a PIN becomes a call within a year 43 % of the time against 21 % by chance, median 85 days) and add no new source.

In all: 20 rules, 14 tested, 7 beat chance, 28 dated cases with both public notices linked. The 7 that failed stay on the page. `bash verify.sh` recomputes the numbers.

## Judge path (5 minutes)
1. **Open the page** ([live demo](https://itswinther.github.io/pre-tender-signals/), or see Run): the Proof tab. The first screen shows one dated case (signal public on date X → tender on date Y) and the contrast that started the project: contract end date 1.06×, cancellation notice 3.0×.
2. **Check a tender yourself**: paste any Finnish TED or Hilma notice number from Viran's set into the big box. You get the first public signal, its date and the buyer's own words, or the rules that were checked and found nothing. "Try one we caught" picks a tender that was flagged early.
3. **Click a rule**: the full IF-THEN, what it was tested against, hits vs the 1,000 random-date draws, the held-out result, the dated cases, and what to tune for fewer false positives or fewer false negatives.
4. **Upcoming**: what a supplier sees: expected tenders, each with its signal, its rule, its last competition from public award data and a dated playbook whose buyer-facing steps name their legal basis. One click pushes a flag to HubSpot as a deal (or to an import CSV).
5. **Live agent**: the Maritime watcher's record. It was replayed on every TED publication day since 1.9.2026, each day seeing only that day's notices. The failed-procedure rule's matured flags came true 25 of 80 times (31 %), close to its backtest's 35 % (random dates: 6.3 %). Those September flags fall inside the backtest's period, so this shows the agent reproduces the backtest without look-ahead; it is not an independent test. The first new flags mature in December.

## How it maps to the criteria
| Criterion | Where | Evidence |
| --- | --- | --- |
| **Creativity: a source of signal** | The State Treasury in-house register: 3,311 contracts by buyer; 818 plan to tender, 585 of them in ICT (EUR 256.5M, the values the buyers filed). | `evidence/inhouse-2026-11-28/README.md`, `backtest_register.json` |
| **Creativity: ways to find them automatically** | A reason miner (LLM) reads published tender documents and keeps the buyer's own stated reason, quoted word for word and checked against the source. 305 of 861 tenders state one. The reasons are hypotheses: each recurring one becomes a rule on something public earlier. The cancellation rule came out of it. A rule search proposed 64 more, scored on 2023-24 and tested once on held-out 2025-26. `scripts/test_signal.py <idea>` tests any new idea against chance in about 30 s. | `evidence/reasons-clusters.txt`, `evidence/rule-search-2026-11-28/`, `evidence/signal-ideas-2026-11-28/` |
| **Proof: signal on date X, tender on date Y** | 28 dated cases from the 7 rules that beat chance, each with links to both public notices. Lead time depends on the rule: median 11 days (failed procedure), 28 days (cancellation), 85 days (PIN). | `data/derived/cases.json`, `evidence/backtest-*-2026-11-28/` |
| **Interpretability: no black box** | Every rule is an IF-THEN on public fields. The AI extracts quotes, which are verified character for character, and proposes rules. It never decides a flag. Each flag traces signal → rule → backtest → playbook step. | rule panel, `data/derived/rules.json`, `pipeline/contract.py` |
| **Bonus: how a supplier wins** | Supplier lens (e.g. ICT), each flag's last competition ("1 bid last time", "never tendered"), a playbook dated per flag (watch for the market consultation, answer the RFI, line up references, bid/no-bid), and a HubSpot deal with the source, rule and track record in its note. No private spec previews. | Upcoming tab, `site/serve.py` |

## Rules that beat chance
A rule counts as proven if it does at least 1.5× better than its control **and** beats the best of 1,000 random draws. The in-house rule is the one exception: its control is the same buyers' last three seasons (and difference-in-differences against buyers not on the register), because its signal exists only since October 2026.

Of the 7 proven rules, 3 were found by the machine (reason miner: cancellation → re-tender; rule search: two PIN sector rules) and 4 were written by hand (in-house register, failed procedure, PIN → call, a PIN's stated call date). The current numbers are in `data/derived/rules.json`. The Proof tab shows the 7 proven rules, the 7 that were tested and not proven (including near misses), and 6 untested candidates.

**What to tune.** For fewer misses, widen a rule's window: the failed-procedure rule at 180 days instead of 60 catches 81 % of re-runs instead of 66 %, and its lift falls from 5.6× to 2.6×. For fewer false alarms, narrow it: PIN → call at 180 days instead of 365 rises from 2.0× to 3.2× and catches 66 % instead of 80 %. The full table is in `evidence/tuning-2026-11-28.txt`.

## Beyond Finland
The failed-procedure rule and the PIN → call rule were run unchanged on Sweden and Spain with the same random-date control (`evidence/backtest-countries-2026-11-28/`). Both hold: a failed procedure is re-run within 60 days at 6.4× chance in Sweden and 2.5× in Spain; a PIN leads to a call within a year at 1.9× and 1.7×. The two PIN sector rules the search found in Finland do not transfer (1.3–1.9×, not proven). The cancellation rule was not run abroad (too few cancellation notices in Viran's set for those countries), and the in-house rule is Finland-only by design.

## Repository layout
| Folder | What it holds |
| --- | --- |
| `pipeline/` | The product: the reason miner (`mine_reasons.py`), the data contract (`contract.py`), rule merging and checks, flags and tender checks |
| `scripts/backtest/` | One backtest per rule family, the fair random-date engine, the cycle rule, tuning, the Sweden + Spain run; `check_all.py` recomputes them |
| `scripts/search/` | The rule language and the automated rule search (train 2023-24, held-out 2025-26) |
| `scripts/inhouse/` | The State Treasury in-house register: fetch, cases, seasonal backtest |
| `scripts/signal_ideas/` + `scripts/test_signal.py` | Test any new signal idea against chance in about 30 s |
| `scripts/probe/` | The TED API client and the first data probes |
| `evidence/` | One folder or file per measured result, cited by every number in this README and the pitch |
| `data/derived/` | Pipeline outputs: `rules.json`, `cases.json` and the rule lanes (the rest is rebuilt by `verify.sh`); `data/snapshots/` packs the large inputs |
| `site/` | The one-page tool (`build.py` inlines the data; `serve.py` adds the HubSpot push) |
| `watcher/` + `Dockerfile` | The Maritime agent |
| `tests/` | The Edge hero test and the watcher smoke test |
| `docs/` | Pitch, write-up, how it was built |
| `scripts/archive/` | Superseded scripts, kept for the record |

## Run
```bash
uv venv .venv --python 3.12 && uv pip install --python .venv duckdb tzdata
npm ci                                            # Playwright for the hero test (uses installed Edge)
bash scripts/get_data.sh                          # unpacks data/snapshots/, downloads Viran's HF set (HF_TOKEN)
bash verify.sh                                    # 10 steps, prints PASS or FAIL
.venv/Scripts/python.exe -I site/build.py && .venv/Scripts/python.exe -I site/serve.py
# open http://127.0.0.1:8765/site/index.html
```
`site/index.html` also opens offline as a file. Without a HubSpot key, the CRM button writes a Salesforce/HubSpot import CSV instead.

Watcher on Maritime: `watcher/README.md`. Chat commands: `today`, `scan`, `rules`, `status`, `replay status`.

## Limits, stated plainly
- Coverage: 53 of 1,169 Finnish calls for tenders in Viran's set published from 1.1.2024 (4.5 %) had a proven signal more than 30 days ahead. Only rules that beat chance raise a flag.
- Lead time varies by signal. Failed or cancelled procedures give weeks; prior information notices and the in-house register give months.
- The in-house rule's control is weaker than the others' (past seasons, not random dates), and its hero case leads by 31 days. Most of that wave is still ahead: the legal deadline is 30.6.2027.
- The title matcher finds about 2 of 3 true re-tenders, for the rule and the random control alike, so lifts are fair and hit rates are lower bounds.
- Data: TED (reuse under Commission Decision 2011/833/EU), Hilma via Viran's set, State Treasury in-house register. No personal contact data is stored or published.
