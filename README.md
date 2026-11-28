# Argmax · Pre-tender signals

**Viran challenge, "Win before the tender drops"** (Aaltoes Prompt Strategy Hackathon, 28–29.11.2026, solo team Argmax).

Public signals that come before a Finnish public tender, each turned into an explicit IF-THEN rule and tested against chance. The rules that pass flag upcoming tenders with a step-by-step supplier playbook. A Maritime agent re-runs them on new TED notices every morning.

Every number below links to the file it comes from. `bash verify.sh` recomputes them.

## Judge path (5 minutes)
1. **Open the page** (see Run): the Proof tab. The first screen shows one dated case (signal public on date X → tender on date Y) and the contrast that started the project: a contract end date predicts *when* the re-tender comes no better than a random date (1.06×, 388 of 1,000 random dates did as well), while a cancellation notice predicts the re-tender 3.0× better (0 of 1,000).
2. **Check a tender yourself**: paste any Finnish TED or Hilma notice number from Viran's set into the big box. You get the first public signal, its date and the buyer's own words, or the rules that were checked and found nothing. "Try one we caught" picks a tender we flagged early.
3. **Click a rule**: the full IF-THEN, what it was tested against, hits vs the 1,000 random-date draws, the held-out result, the dated cases, and what to tune for fewer false positives or fewer false negatives.
4. **Upcoming**: what a supplier sees: expected tenders, each with its signal, its rule and a playbook whose every step names its legal basis. One click pushes a flag to HubSpot as a deal (or to a Salesforce import CSV).
5. **Live agent**: the Maritime watcher's record. We replayed it on every TED publication day since 1.9.2026, each day seeing only that day's notices. The failed-procedure rule's matured flags came true 25 of 80 times (31 %), close to its backtest's 35 % (random dates: 6.3 %). Those September flags fall inside the backtest's period, so this shows the agent reproduces the backtest without look-ahead; it is not an independent test. The first new flags mature in December.

## How it maps to the criteria
| Criterion | Where | Evidence |
| --- | --- | --- |
| **Creativity: a source we haven't thought of** | In-house register rule: the 2026 procurement law forces in-house contracts to market. The State Treasury register lists 3,311 of them by buyer; 818 say they plan to tender, 585 of them in ICT (EUR 256.5M, the values the buyers filed). | `evidence/inhouse-2026-11-28/README.md`, `backtest_register.json` |
| **Creativity: ways to find them automatically** | A reason miner (LLM) reads tender documents and keeps the buyer's own stated reason, quoted word for word and checked against the source. 305 of 861 tenders state one. Recurring reasons become rules: the cancellation → re-tender rule came out of it end to end. A rule search proposed 64 more, scored on 2023-24 and tested once on held-out 2025-26. `scripts/test_signal.py <idea>` tests any new idea against chance in about 30 s. | `evidence/reasons-clusters.txt`, `evidence/rule-search-2026-11-28/`, `evidence/signal-ideas-2026-11-28/` |
| **Proof: signal on date X, tender on date Y** | 25 dated cases from the 6 rules that beat chance (median 86 days ahead), each with links to both public notices. Every rule is tested against a control: 1,000 random dates for timing rules, held-out years for searched rules, and the same buyers' past seasons for the in-house rule. Failures stay on the page. | `data/derived/cases.json`, `evidence/backtest-*-2026-11-28/` |
| **Interpretability: no black box** | Every rule is an IF-THEN on public fields. The AI only extracts quotes, which are verified character for character. Each flag traces signal → rule → backtest → playbook step with its legal basis. | rule panel, `pipeline/contract.py` (PLAYBOOK_STEPS) |
| **Bonus: how a supplier wins** | Supplier lens (e.g. ICT), playbook dated per flag (watch for the market consultation, answer the RFI, line up references, bid/no-bid), HubSpot deal with the source, rule and track record in its note. No private spec previews: every step is legal. | Upcoming tab, `site/serve.py` |

## Rules that beat chance
A rule counts as proven if it does at least 1.5× better than its control **and** beats the best of the 1,000 random draws. The in-house rule is the one exception: its control is the same buyers' last three seasons (and difference-in-differences against buyers not on the register), because its signal exists only since October 2026. Of the 6 proven rules, 3 were found by the machine (reason miner: cancellation → re-tender; rule search: two PIN sector rules) and 3 were written by hand. The current numbers are in `data/derived/rules.json`. On the page, the Proof tab shows the 6 proven rules, the 7 that were tested and not proven (including near misses), and 6 untested candidates.

## Does it travel?
The two core rules, run unchanged on Sweden and Spain with the same random-date control (`evidence/backtest-countries-2026-11-28/`): a failed procedure is re-run within 60 days at 6.4× chance in Sweden and 2.5× in Spain; a PIN leads to a call within a year at 1.9× and 1.7×. The two PIN sector rules the search found in Finland do not transfer (1.3-1.9×, not proven). The in-house rule is Finland-only by design: its signal is Finland's 2026 law and register.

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
| `data/derived/` | Pipeline outputs (rule lanes; the rest is rebuilt by `verify.sh`); `data/snapshots/` packs the large inputs |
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
- Coverage: 53 of 1,169 Finnish calls for tenders in Viran's set published from 1.1.2024 (4.5 %) had a proven signal more than 30 days ahead. We only flag what beats chance.
- Lead time varies by signal. Failed or cancelled procedures give weeks; prior information notices and the in-house register give months.
- The title matcher finds about 2 of 3 true re-tenders, for the rule and the random control alike, so lifts are fair and hit rates are lower bounds.
- Data: TED (reuse under Commission Decision 2011/833/EU), Hilma via Viran's set, State Treasury in-house register. No personal contact data is stored or published.
