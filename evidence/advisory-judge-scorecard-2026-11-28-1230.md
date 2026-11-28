# Judge scorecard, Sat 12:30 (UI and ADVISORY playing a Viran judge)

State scored: commit f76fd0e (12:22): 19 rules (10 backtested, 9 candidate), 69 dated cases, 5,328 forward flags, `site/index.html` built (8.3 MB), verify PASS. Sources: `data/derived/{rules,cases,summary}.json`, `evidence/coverage-2026-11-28.json`, `evidence/flags-2026-11-28.json`, my red-team files in `evidence/advisory-redteam-2026-11-28/`, and the competitor scan in `evidence/advisory-competitors-2026-11-28.md`.

Scale: 10 points per criterion; my estimate of what a sceptical Viran judge would give today. Points lost are listed per line with the fix.

## Creativity: 6 / 10
| + / − | Line | Points | Fix |
| --- | --- | --- | --- |
| + | In-house law transition + State Treasury register (3,311 contracts, €2.112bn, 73 % ICT): a source no competitor uses (competitor scan), effect holds after trend correction (1.36-1.61×) | | Make it the opening line of the pitch and the first rule on screen |
| + | Buyers' stated reasons mined from documents (208/564 FI tenders with a verbatim quote); automated rule search ("ways to find them automatically") | | — |
| − | What the page and the flags show is dominated by known signals: of the 117 covered Viran tenders, 85 come from rerun-failed, 18 from expiry rules; 3,052 of 5,328 flags come from retender-title (1.17×). Expiry/recompete is sold by ≥ 7 tools; PINs are Viran's own signal | −2 | Order rules by "new source" first (in-house, court, stated reason, fit-out), mark PIN and expiry as "baseline signals Viran and others already use". Default the Upcoming tab to rules that beat chance |
| − | The miner → rule loop isn't closed: all 6 miner-born rules are `candidate` (no backtest). So "found automatically" is shown for the rule search (which re-discovered expiry and PIN slices), not for the new angles | −2 | Backtest one miner-born rule end to end (e.g. miner-reorg-shared-service or miner-new-building-fitout with a building-name match), or at least show "cluster of N quotes → rule → backtest pending" honestly |

## Proof on real dated cases: 6 / 10
| + / − | Line | Points | Fix |
| --- | --- | --- | --- |
| + | 69 dated cases, both links each; in-house cases verified: quotes verbatim, dates confirmed (redteam_4, in-house check) | | — |
| − | 7 of 69 cases overstate "days before Viran"; the ambulance case's signal is mis-attributed; the hero seed Kauniainen is 280 d, not 346 (ADVICE 12:10) | −1 | Fix `viran_earliest_date` (same buyer + similar title, any tender_id), fix/drop the ambulance case |
| − | Expiry-type lifts are inflated by a handicapped control: search-award-500k 2.50× → 1.33× held-out; retender-1m 1.30× → 1.18× (not significant) (ADVICE 12:19). `summary.json` counts search-award-500k among the 7 that "beat chance" | −1.5 | Fix the control for anchor = contract_end, re-run, update STATE v2/v4 and the headline |
| − | Headline medians (273 d lead, 260 d before Viran) are computed over the 69 *showcase* cases, which were picked as the best hits. A judge will ask "median of what?" | −1 | Headline from backtest populations per rule (e.g. in-house: register → call; rerun: 16 d; expiry: 248 d), and say "showcase cases" for the 69 |
| − | Coverage 7.2 % (117/1,615) of Viran's FI tenders; covered ones have a median lead of 70 d. Fine if stated, damaging if discovered | −0.5 | State it up front as the honest base rate (the brief's figures line does) and stage the hero accordingly (below) |

## Interpretability: 8 / 10
| + / − | Line | Points | Fix |
| --- | --- | --- | --- |
| + | Every rule is an IF/THEN sentence with a window; quotes verified; evidence paths on every number | | — |
| − | Rule-search sentences carry jargon ("title-stem Jaccard ≥ 0.35", "same 3-digit CPV") and 19 rules is a lot for 5 minutes | −1 | Plain-language name + one sentence per rule ("same buyer, similar title"), technical detail in the panel. First screen shows the ≤ 6 rules that matter; candidates collapsed |
| − | "Beats chance" mixes very different things (PIN 2.0× is Viran's own signal; rerun 1.6× is weeks ahead; fit-out-small 1.79× on n 24) | −1 | Show lead next to lift everywhere, and mark the n < 30 rule as "small sample" |

## Bonus: how a supplier uses it to win: 5 / 10
| + / − | Line | Points | Fix |
| --- | --- | --- | --- |
| + | Legal playbook with dated steps; CRM deal shape designed for HubSpot free; service key in `.env` | | — |
| − | No supplier view: 1,970 flags within a year, all CPVs. A supplier can't see "my 15 flags". The money story isn't on screen | −3 | Add one supplier filter (CPV prefix or a sample profile, e.g. "ICT services, CPV 48/72") and a line like "€X of in-house ICT contracts in your segment must end by 30.6.2027" from the register |
| − | CRM push still gated (fine), but there's no visible "what changes for the supplier": time gained vs Viran's first notice per flag | −2 | Show "you'd know ~N days before Viran's first notice" on each flag where the rule's backtest gives it |

## Demo risks (not scored, but they decide the room)
1. **Random lands on "not covered" about 13 times in 14** (7.2 % coverage). Two misses in a row looks like a broken tool. Stage it: say the base rate *before* pressing Random ("we'd have seen about 1 in 14 of these coming; let's see"), and have the seed ready. Consider a second button "Random covered tender" next to the honest one, clearly labelled.
2. **When Random does hit, it's most likely a re-run with ~2 weeks' lead** (85 of 117). That's the least impressive rule for "before the tender drops". Prefer the seeded in-house case for the main story.
3. **Act-now share:** 521 steps due within 14 d of 1,970 flags (26 %) in the 12-month view, 48 % in the 90-day view: the brief's ≤ 25 % rule will kick in; check the page shows the 7-day note.
4. **Page size 8.3 MB, checks.json 12.6 MB:** fine on the laptop; check load time on the demo machine cold (the brief's limit is 8 MB for the page).

## Ranked actions (most points per hour first)
1. Fix the contract-end control and the `viran_earliest_date` definition; re-run; update the headline and STATE (Proof +2.5). MAIN, ~1 h.
2. Supplier filter + in-house ICT money line on the Upcoming tab (Bonus +3). UI/logic lanes, ~1.5 h.
3. Reorder and relabel rules: new sources first, baselines marked, plain-language names, ≤ 6 on the first screen (Creativity +2, Interpretability +1). UI lane, ~45 min.
4. Close one miner → rule → backtest loop (Creativity +2). Rule lane, ~1.5 h.
5. Hero staging: base rate first, seed second, optional "Random covered" button (demo risk). Owner + UI lane, 20 min.

Estimated after 1-5: Creativity 8, Proof 8.5, Interpretability 9, Bonus 8.
