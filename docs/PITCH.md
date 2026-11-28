# Pitch (5 min demo + Q&A) · DRAFT Sat 16:10, revised Sat 17:30 after an independent judge review (owner) — TODO lines wait for the in-house re-dating and case cleaning — numbers are re-checked at the freeze

Structure agreed with the owner (Sat 16:05): **finding → machine → angle → win → live agent**. Each beat answers one Viran criterion. About 150 words per minute; the screen shows, the presenter tells. Every number below has its evidence file in the table further down; re-check them all after the freeze (`bash verify.sh` first).

| Time | Criterion | On screen | Say |
| --- | --- | --- | --- |
| 0:00 | Proof (hook) | Proof tab, the expiry rule's chance strip: mark inside the random ticks | "Everyone tracks contract end dates, you included. We tested how well the stated end date predicts WHEN the re-tender comes: no better than a random date: 1.06 times, and 388 of 1,000 random dates did as well. So we built a machine that finds signals that do beat chance, and proves every one." |
| 0:20 | Creativity: "ways to find them automatically" | Method funnel line at the top of Proof, then the rules table | "An AI reads tender documents and keeps only the buyer's own stated reason, quoted word for word: 37 % of Finnish tenders with documents say why they buy. Reasons become explicit IF-THEN rules; a search proposed 64 more. Every rule is tested against a control: random dates for timing rules, held-out years for the search, past seasons for the in-house rule. Failures stay on the page." |
| 0:50 | Interpretability | Chance strips: miner-rerun (3.0×) next to expiry (1.06×) | "Here is one the machine found by itself: when a buyer cancels a procedure, it re-tenders the same need 31 times out of 36; chance gives 10. And here is the obvious one that fails. You can see both on one line: the bold mark is us, the ticks are a thousand random dates." |
| 1:35 | Creativity + Proof | In-house rule: forward list, then Taivassalo `#check/757560-2026` | "The angle it found that nobody sells: the 2026 procurement law forces in-house contracts to market. The State Treasury register, public since 2 October, lists 3,311 of them by buyer, and 818 say they plan to tender: 584 in ICT, EUR 256.5 million. It beats chance 1.51 times against the same buyers' last three seasons. 59 rows have a target date in 2027 or earlier. Taivassalo: its register row says 'tender', the call came 31 days later." |
| 2:15 | Proof vs Viran | Velora `#check/` (Hilma 45455, owner pick Sat 20:40), track to scale | "Would you have seen it anyway? Velora cancelled its ICT purchasing channel on 17 December. The clue was in your own data that day; nobody linked it. The restart call came on 4 April: 108 days later. The rule, cancellation then re-run, beats chance 3 times." (TODO MAIN: re-check 3.0x after the final rebuild) |
| 2:40 | Bonus: "how would a supplier use it to win?" | Supplier lens → ICT; Upcoming; Loppi flag; playbook; "Add to HubSpot" | "I'm an ICT supplier. TODO numbers: N register rows that plan a tender (not 2,719 contracts). TODO example: Loppi is class 'Muu', 12.1.2027 is its TARGET DATE TO TENDER, contract runs to 31.12.2027: pick an ICT-class row with an open target date, or say it exactly that way. The playbook says what to do and when, each step with its legal basis: no private spec previews. One click and it's a deal in HubSpot, with the quote, the sources and the track record in the note." |
| 3:40 | Creativity + Proof, Maritime | Live agent view (watcher record) or `maritime chat argmax-tender-watch-v2 "status"` | "This keeps working after we close the laptop. Our agent on Maritime scans new Finnish notices every morning with only the rules that beat chance, and grades itself: every flag becomes a hit or a miss. We replayed it on Maritime for every morning since 1 September, each day seeing only that day's notices: 689 flags. For the re-run rule, whose windows have closed, 25 of 80 came true: 31 %, against 6.3 % by chance, close to its backtest's 35 %. And live, it has already called one: a lot closed with no winner on 26 November, the re-run came out the next day. This week it flagged Salo: on the in-house register, and it just opened a market consultation." |
| 4:30 | What's next | Proof tab | "Plug Viran's 80 countries into the same loop and it finds each country's angles, and tells you which ones are real." |

## Where the numbers come from
- **Expiry 1.06×, 18/104 vs 16.96, 388/1000 (after the matcher fix Sat 20:50):** `evidence/backtest-retender-variants-2026-11-28/results.json` row `R6/>=1M-noround/all 2023-25` (retender-1m, fair control, 1000 draws)
- **37 % state a reason (208/564 FI, CI 32.9-40.9 %):** `evidence/reasons-sample-FI_all_v2.json`; 861 tenders incl. 297 from 11 countries: `evidence/reasons-sample-INTL11x27_v2.json`
- **64 rules tried, held-out 2025-26:** `evidence/rule-search-2026-11-28/summary.txt`, `final_test.json`
- **Cancellation → re-tender 31/36 vs 10.35 (3.0×, 0/1000; TED only 26/36 vs 9.31, 2.79×):** `evidence/backtest-miner-discontinued-2026-11-28/`
- **Register 3,311 contracts, 818 plan a tender; ICT 584 of 2,434 rows plan a tender, EUR 256.5M; 59 rows (28 buyers, EUR 30.5M) target 2027 or earlier; public 2.10.2026:** `evidence/inhouse-2026-11-28/README.md`, `backtest_register.json` (summary.rows_by_class), `forward_list_2027.csv`, `sources_dated/`
- **In-house 1.51× vs 3 past seasons (TED only, 53/290 vs 35.0; 37, 30, 38); TED+Hilma 1.57×; diff-in-diff 1.63×:** `evidence/inhouse-2026-11-28/backtest_register.json`, README table
- **Taivassalo 31 d (register 2.10 → call 2.11.2026); Velora 108 d (Hilma cancellation 17.12.2025 → restart 4.4.2026):** `data/derived/cases.json`, `evidence/inhouse-2026-11-28/cases_verification.json`; Siun and Provincia held out (no buyer-specific signal; owner cut Sat 20:40)
- **Watcher replay 1.9-27.11.2026: 689 flags; rerun-failed matured 25/80 = 31.2 % vs backtest 35.1 % vs 6.3 % chance (local replay with the fixed matcher, Sat 20:46; Maritime redeploy pending); 31 PIN predictions already arrived (windows still open):** `evidence/watcher-replay-2026-11-28.txt`, `.json`
- **Watcher first scan 361 notices, 58 flags, 1 hit (821957-2026 → 827570-2026):** Maritime agent `argmax-tender-watch-v2`, `maritime chat ... "status"`; snapshot to be saved in `data/derived/watcher_status.json`

## Hardest questions (prepared answers)
- **"Your rules cover only ~5 % of Finnish tenders."** Yes: 55 of 1,169 tenders from 2024 had a proven signal more than 30 days ahead. We'd rather show 5 % that is real than 50 % that is chance; expiry would add coverage but we showed it doesn't beat random dates.
- **"The law is a one-off."** The wave runs to 30.6.2027 and 30.6.2030, EUR 2.1bn. The durable part is the machine: it found the law angle from the buyers' own words, and it will find the next one.
- **"How do you match the same need across notices?"** Same buyer (Y-tunnus) and title similarity; it finds about 2 of 3 true re-tenders (checked against 573 explicit PIN links), for the rule and the random control alike, so lifts are fair and hit rates are lower bounds.
- **"Is the AI a black box?"** The AI only extracts quotes, checked character for character against the source. Every rule is IF-THEN and every claim is a count against random dates.
- **"Single-bid re-runs under the new law?"** Too early: 15 eligible awards since 1.10.2026. It stays a candidate; that's in the rules table.

## Notes
- TED publishes no notices at weekends (FI counts: Fri 27.11 = 77, Sat/Sun = 0; TED API, Sat 16:10), so the Sunday 06:00 scan finds nothing new. The watcher's track record for the pitch comes from its replay of 1.9.-27.11.2026 (evidence/watcher-replay-2026-11-28.txt, being built), labelled per rule "overlaps backtest" / "outside backtest".
- HubSpot: two deals on the owner's account: Stara (test, watch tier) and Loppi (in-house, the demo flag), pushed Sat 16:08 with the owner's OK.

## Fallbacks
- Offline page: `site/index.html` (file://, CSV mode for the CRM button)
- Watcher: saved status snapshot if Maritime or the Wi-Fi is down
- Recorded video: to record after the freeze
