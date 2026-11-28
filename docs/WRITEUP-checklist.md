# Hub submission checklist (owner)

Paste from `docs/WRITEUP.md`: name, tagline, description (The problem … What's next), Maritime section. Cover photo: `docs/cover.png` (Proof tab, first screen).

Before submitting (hub deadline 14:30, hard 15:00):
- [ ] Keep **Atenos** picked: its own project uses the **main** write-up (owner built both).
- [ ] **Viran** needs its **separate** write-up (hub: per-challenge write-up for a different project; do NOT switch on "Same project for both"). Paste: title "Argmax · Pre-tender signals", tagline from WRITEUP.md, description = `docs/WRITEUP-hub.txt` (plain text, 4,749 of 5,000 characters, includes "How we used Maritime"). On Sat 23:10 the hub said Viran was judged on "NOTHING YET".
- [ ] **Maritime** is a tool opt-in on the team (already on), not a challenge: its judges read "How we used Maritime" in the Viran write-up.
- [ ] Then mark Viran (and Atenos) submitted.
- [ ] Repo link: the repo is **private**. Make it public, or delete the Repo line from Links.
- [ ] Optional: a short screen recording as the Video link.
- [ ] Name/tagline alternatives: "Argmax · Reason miner", "Argmax · Signals that beat chance"; "The buyer's own words, turned into rules that beat chance and tell a supplier what to do next."

## Every number, with its source
| Number | Source |
| --- | --- |
| 3,311 register contracts, 818 plan a tender, 585 ICT, EUR 256.5M | `evidence/inhouse-2026-11-28/README.md`, `backtest_register.json` |
| 305 of 861 state a verified reason | `data/derived/summary.json` (`stated_reason`); `evidence/reasons-sample-*.json` |
| 19 rules, 13 backtested, 6 beat chance, 3 by the machine | `data/derived/rules.json` (found_by) |
| 64 rules searched, train 2023-24 / held-out 2025-26 | `evidence/rule-search-2026-11-28/summary.txt` |
| 25 dated cases (median 86 d, blends rules) | `data/derived/summary.json` |
| Contract end 1.06×, 388/1000 | `evidence/backtest-retender-variants-2026-11-28/results.json` row `R6/>=1M-noround/all 2023-25` |
| Cancellation 3.0×, 31/36 vs 10.35, 0/1000 | `evidence/backtest-miner-discontinued-2026-11-28/summary.txt` |
| Taivassalo 2.10 → 2.11.2026, 31 d; Velora 17.12.2025 → 4.4.2026, 108 d | `data/derived/cases.json` |
| Medians: failed re-run 11 d, cancellation 28 d, PIN → call 85 d | `data/derived/rules.json` backtest.median_lead_days |
| Sweden/Spain 6.38× / 2.50×, 1.95× / 1.70× | `evidence/backtest-countries-2026-11-28/summary.txt` |
| Coverage 53 of 1,169 (4.5 %), calls since 1.1.2024, lead > 30 d | `data/derived/summary.json` coverage |
| 8 uncontested-last-time proven flags within 12 months | `data/derived/flags.json` (edge.single_bid or edge.source = inhouse; Sun build) |
| Replay 25/80 = 31 %, backtest 35.1 %, random 6.3 % | `evidence/watcher-replay-2026-11-28.txt` (Maritime deployment 7d3a7513) |
| One EU contract in four gets a single bid | Viran's brief (hub) |
