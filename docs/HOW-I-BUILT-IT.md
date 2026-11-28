# How I built it

Solo, from Saturday morning to the code freeze at Sunday 00:58. I ran one main Claude Code session as orchestrator and builder, with parallel subagents in fenced lanes: data and rules, UI, rule search, in-house register, history, the countries test. A second session never wrote product code: it re-ran the numbers and played a sceptical judge. My part was the decisions: the idea, the principles, every cut, the UI direction, and every outward action (pushes, HubSpot, Maritime).

Three rules held throughout:
1. **No number without a file and a control.** Results go to `evidence/` first, and every hit rate sits next to the same signals on random dates.
2. **One check.** `bash verify.sh` recomputes the published numbers and blocks personal data; a fresh clone passes it.
3. **Nothing is cut silently.** Failures stay on the page; the owner approves every cut.

## Where the first answer was wrong
| First answer | How it was caught | What it became |
| --- | --- | --- |
| A model that ranks signals, plus a dashboard | Viran's notes: "no black box", "we don't judge dashboards" | Explicit IF-THEN rules from buyers' stated reasons, each backtested |
| "A contract ends, so the re-tender comes then" (first 1.38×) | The random-date control was handicapped: its windows reached back before the award | Fair control: **1.06×, 388 of 1,000 random dates as good**. Demoted, and it became the pitch hook |
| A keyword count: 19.9 % of tenders state a reason | Read the hits: boilerplate | LLM extraction with verbatim quotes checked character by character: **36.9 %** (208/564 FI) |
| The rule search's best rule: 2.50× on training years | Tested once on held-out years | **1.32×, dropped**. Two search rules survived |
| In-house cases dated from the 2026 law: 270 days ahead | An outside review: the law names no buyer | Re-dated to the register's publication: Taivassalo **31 days**. Three cases without a buyer-specific signal were cut |
| "The machine found the in-house angle"; "the agent grades itself" | An attack pass on wording, not numbers | "3 of 6 proven rules found by the machine"; the replay is "a reproduction, not an independent test" |
| Evidence ready to publish | A personal-data scan | About 200 officials' e-mail addresses redacted, history cleaned before the first push, check added to `verify.sh` |
| A crowded first page | The owner: "too much on one screen" | Four parallel style mockups, owner picked one, layers. Two reviewers (cold and informed), two rounds |

## What held up
- **Signals that beat chance** (1,000 random draws, none as good): failed procedure → re-run **5.6×** in Finland, **6.4×** Sweden, **2.5×** Spain; prior notice → call **2.1× / 1.9× / 1.7×**; cancellation → re-tender, found by the reason miner, **31 of 36 vs 10.35 (3.0×)** (`evidence/backtest-*`, `backtest-countries-2026-11-28/`).
- **A source nobody sells:** the State Treasury register of in-house contracts. 818 of 3,311 plan a tender, 585 in ICT (EUR 256.5M); **1.51×** against the same buyers' past seasons (`inhouse-2026-11-28/`).
- **25 dated cases** with both public notices linked; 15 were public before any notice of that procedure in Viran's data.
- **A supplier view:** each flag shows its last competition ("1 bid last time", "never tendered") and a dated playbook with each step's legal basis; a live HubSpot push.
- **A Maritime agent** scans TED every morning with only the proven rules. Its replay on Maritime reproduces the backtest without look-ahead (25 of 80, 31 %, vs 6.3 % by chance).
- **Limits stated plainly:** 4.5 % coverage; weeks of lead from re-runs, months from the register and PINs.

## What I'd do differently
- Build the fair control and subject-specific dates in from the first backtest, not after a review.
- Settle the UI style with parallel mockups early, instead of tuning the live page.
