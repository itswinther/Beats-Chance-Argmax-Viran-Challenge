# Hub write-up (DRAFT, not submitted)

Draft for the hackathon hub submission. Every number is listed with its source at the end. Re-check them after the freeze (`bash verify.sh` first). Nothing here has been posted.

## 1. Project name and tagline

**Name (pick one)**
1. Argmax · Pre-tender signals (the README title; recommended)
2. Argmax · Reason miner
3. Argmax · Signals that beat chance

**Tagline (≤ 100 characters, pick one)**
1. See the Finnish public tender coming, and know why: explicit rules, tested against chance. (91)
2. The buyer's own words, turned into rules that beat chance and tell a supplier what to do next. (95)
3. Pre-tender signals with dated proof: public on date X, tender on date Y. (73)

## 2. Description

### The problem
By the time a public tender is published, most of it is decided. Whoever talked to the buyer first shaped the spec months earlier. Suppliers need to see the purchase coming while they can still act, and they need to see why a tool thinks so.

### What we built
Working today, on Finnish data:
- **A reason miner.** An LLM reads tender documents and keeps the buyer's own stated reason, quoted word for word. 305 of 861 tenders state one.
- **A source nobody sells.** The 2026 procurement law forces in-house contracts to market. The State Treasury register lists 3,311 of them by buyer; 818 say they plan to tender, 585 in ICT (EUR 256.5M, buyer-filed values).
- **Explicit rules tested against chance.** 13 IF-THEN rules have been backtested and 6 beat chance: 3 found by the machine (the reason miner and a rule search), 3 written by hand. The failures stay on the page.
- **25 dated cases** from the rules that beat chance (median 86 days ahead), each linking both public notices.
- **A tender check.** Paste a notice number to get its first public signal and the buyer's words, or the rules that found nothing.
- **A supplier view.** Expected tenders by segment (for example ICT), each with a playbook whose every step names its legal basis. One click makes a HubSpot deal or a Salesforce import CSV.
- **A Maritime agent** that runs the proven rules on new TED notices every morning and grades its own flags.

### How it works (and what's AI about it)
1. Read Viran's set, Finnish TED notices and the State Treasury in-house register.
2. The LLM extracts the stated reason with a verbatim quote. The quote is checked character for character against the source, and if it isn't there, it is dropped.
3. Recurring reasons become IF-THEN rules on public fields. A model also proposed 64 rules, scored on 2023-24 and tested once on held-out 2025-26.
4. Each rule is backtested against a control: 1,000 random dates, held-out years, or the same buyers' past seasons. A rule counts as proven if it does at least 1.5× better than the control and beats the best random draw.
5. Proven rules flag upcoming tenders.

The AI reads text and proposes rules. The rules are IF-THEN, and every claim is a count against a control.

The headline: a contract end date predicts when the re-tender comes no better than a random date (1.06×, and 388 of 1,000 random dates did as well). A cancellation notice does 3.0× better (31 of 36 vs 10.35 by chance, 0 of 1,000).

Two dated cases:
- **Taivassalo.** Its in-house register row ("tender") was public on 2.10.2026. The ICT call came on 2.11.2026 (TED 757560-2026), 31 days later. The call names the in-house company and the law change.
- **Velora.** It cancelled its ICT purchasing channel on Hilma on 17.12.2025. The restart call came on 4.4.2026, 108 days later.

Limits: only 53 of 1,169 Finnish calls for tenders in Viran's set since 2024 (4.5 %) had a proven signal more than 30 days ahead. Failed or cancelled procedures give weeks of lead. Prior information notices and the in-house register give months.

### What's next
- Run the same loop on Viran's 80+ countries. A first step is done: the two core rules beat chance unchanged in Sweden (6.4× and 1.9×) and Spain (2.5× and 1.7×); the PIN sector rules found in Finland did not transfer.
- Let customers test their own signal ideas. `scripts/test_signal.py` does it in about 30 s today.

## 3. Maritime note (how we used Maritime)

Our agent `argmax-tender-watch-v2` runs on Maritime. The repo is private, so we deployed it from source: a folder with the Dockerfile and the watcher only. A Maritime cron trigger sends it `scan` every day at 04:00 UTC. It reads the last 7 days of Finnish TED notices, applies only the rules that beat chance, and saves every flag and its outcome under `/data`. Chat commands: `today`, `scan`, `rules`, `open`, `flag <no.>`, `status`, `replay`, `replay status`. It uses no LLM, so the same input always gives the same flags. We replayed it on Maritime for every TED day since 1.9.2026, each day seeing only that day's notices: 25 of 80 matured failed-procedure flags came true (31 %), close to the rule's backtest (35 %; random dates 6.3 %). Those flags fall inside the backtest period, so this shows the agent reproduces the backtest without look-ahead; its first new flags mature in December. Its only outbound host is the TED API. It never contacts anyone and never pushes to a CRM by itself. It writes an import CSV for a person.

## 4. Links

- **Repo:** https://github.com/itswinther/28.11.26-hackaton. It is currently **PRIVATE** (`gh repo view`, Sat). Make it public before submitting, or leave this link out.
- **Demo:** offline page `site/index.html` (opens as a file; hosted link TBD). Video: TBD, to record after the freeze.
- **Maritime agent:** `argmax-tender-watch-v2` (`maritime chat argmax-tender-watch-v2 "status"`).

## 5. Cover photo suggestion

Use the Proof tab's first screen at about 1440 px wide. It has the "Tested against chance" contrast strips (contract end 1.06× inside the grey random-date ticks, cancellation 3.0× clear of them) above the Taivassalo dated-case card. In one image it shows the finding, the control and a real dated case. Second choice: the Upcoming tab with the Kangasniemi flag open, showing the playbook with its legal basis and the "Add to HubSpot" button.

## 6. Numbers used, with sources

| Number | Source |
| --- | --- |
| 305 of 861 tenders state a verified reason | `data/derived/summary.json` (`stated_reason`), from `evidence/reasons-sample-FI_all_v2.json` + `evidence/reasons-sample-INTL11x27_v2.json` |
| 13 rules backtested, 6 beat chance | `docs/STATE.md` v9 row; `README.md` "Rules that beat chance"; `data/derived/rules.json` |
| 64 rules proposed by the search, 2023-24 train / 2025-26 held-out | `evidence/rule-search-2026-11-28/summary.txt`, `final_test.json` |
| 25 dated cases, median 86 d (after the owner cut Sastamala, Sat 23:20) | `data/derived/summary.json`; `data/derived/cases.json` |
| Proven = ≥ 1.5× control and beats best of 1,000 random draws | `README.md` "Rules that beat chance" |
| Contract end 1.06×, 388 of 1,000 random dates as good | `evidence/backtest-retender-variants-2026-11-28/results.json` row `R6/>=1M-noround/all 2023-25` |
| Cancellation 3.0×, 31 of 36 vs 10.35, 0 of 1,000 | `evidence/backtest-miner-discontinued-2026-11-28/summary.txt` (line `183d/TED + Viran`, lift 2.9952) |
| Taivassalo: 2.10.2026 → 2.11.2026, TED 757560-2026, 31 d | `data/derived/cases.json` (`inhouse-taivassalo-ict`), `evidence/inhouse-2026-11-28/cases_verification.json` |
| Velora: 17.12.2025 → 4.4.2026, 108 d | `data/derived/cases.json` (`miner-rerun-hilma-fi-35975-…-45455-20260404`), `evidence/backtest-miner-discontinued-2026-11-28/cases.json` |
| Coverage 53 of 1,169 (4.5 %), lead > 30 d | `README.md` Limits; `evidence/coverage-2026-11-28-summary.json` |
| Weeks vs months of lead | `README.md` Limits; medians in `watcher/README.md` table (re-run 11 d, cancellation 28 d, PIN → call 87 d) |
| `test_signal.py` about 30 s | `README.md` criteria table; `docs/PITCH.md` hardest questions |
| Maritime: agent name, deploy from source, cron 04:00 UTC, last 7 days, `/data`, chat commands, TED-only host, CSV not CRM push | `watcher/README.md`; `docs/STATE.md` v8 row |
| Replay since 1.9.2026: 25 of 80 matured re-run flags vs 6.3 % chance | `evidence/watcher-replay-2026-11-28.txt` (Maritime run, deployment 7d3a7513). Note: 6.3 % is the rule's random-date control from its backtest. |

Notes for the owner:
- `docs/PITCH.md` closes with "Viran's 80 countries". The brief in `docs/INPUTS.md` says the starter set covers 32 countries, so this draft says "the other countries in Viran's set". Pick one wording and keep the pitch and the write-up the same.
- The description is under 500 words. If the hub needs it shorter, cut the "What's next" bullets first.
