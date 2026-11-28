# Argmax · Pre-tender signals

**Tagline:** Public signals that come before the tender, each tested against chance, with dated proof.

## The problem
By the time a public tender is published, most of it is decided: whoever talked to the buyer first shaped the spec months earlier, and one EU contract in four gets a single bid. Suppliers need to see the purchase coming while they can still act, and they need to see why a tool thinks so.

## What we built
Working today, on Finnish data, with the two core rules also tested on Sweden and Spain:
- **A source nobody sells.** The 2026 procurement law forces in-house contracts to market. The State Treasury register lists 3,311 of them by buyer; 818 say they plan to tender, 585 in ICT (EUR 256.5M, buyer-filed values).
- **A reason miner.** An LLM reads tender documents and keeps the buyer's own stated reason, quoted word for word: 305 of 861 tenders state one.
- **Explicit rules tested against chance.** 19 IF-THEN rules; 13 backtested; 6 beat chance: 3 found by the machine (the reason miner and a rule search), 3 written by hand. The failures stay on the page, including the obvious one.
- **25 dated cases** from the rules that beat chance, each linking both public notices.
- **A tender check.** Paste any notice number: you get the first public signal, its date and the buyer's words, or the rules that were checked and found nothing.
- **A supplier view.** Expected tenders by segment, each with its last competition from public award data ("1 bid last time", "never tendered") and a dated playbook whose every step names its legal basis. One click makes a HubSpot deal or an import CSV.
- **A Maritime agent** that runs the proven rules on new TED notices every morning.

## How it works (and what's AI about it)
1. Read Viran's set, TED notices and the State Treasury in-house register.
2. The LLM extracts the stated reason with a verbatim quote; the quote is checked character for character against the source, or dropped.
3. Recurring reasons become IF-THEN rules on public fields. A model also proposed 64 rules, scored on 2023-24 and tested once on held-out 2025-26.
4. Every rule is tested against a control: 1,000 random dates (or, for the in-house rule, the same buyers' past seasons). Proven means at least 1.5× better and more hits than the best random draw.
5. Proven rules flag upcoming tenders.

The AI reads text and proposes rules. The rules are IF-THEN, and every claim is a count against a control.

**The finding:** a contract end date says a re-tender will come, not when: it predicts the timing no better than a random date (1.06×; 388 of 1,000 random dates did as well). A cancellation notice predicts the re-tender 3.0× better (31 of 36 vs 10 by chance; 0 of 1,000).

**Two dated cases:**
- **Taivassalo.** Its register row ("tender") was public on 2.10.2026; the ICT call came on 2.11.2026 (TED 757560-2026), 31 days later. The call names the in-house company and the law change.
- **Velora.** It cancelled its ICT purchasing channel on 17.12.2025; the restart call came on 4.4.2026, 108 days later.

**Lead time, plainly:** cancelled or failed procedures give weeks (median 28 and 11 days): a second chance for whoever missed round one. The in-house register and prior information notices give months (PIN → call median 85 days). The PIN rules rank Viran's own signal: which PINs turn into calls.

**It travels:** run unchanged on Sweden and Spain, a failed tender is re-run within 60 days at 6.4× and 2.5× chance, and a PIN leads to a call at 1.9× and 1.7×. The PIN sector rules found in Finland did not transfer.

**Limits:** 53 of 1,169 Finnish calls for tenders since 2024 (4.5 %) had a proven signal more than 30 days ahead. We only flag what beats chance.

## What's next
- Tonight's 8 "uncontested last time" flags are open bets with dates; the agent's first new flags mature in December.
- Run the same loop on Viran's 80+ countries, and let customers test their own signal ideas: `scripts/test_signal.py` answers "beats chance", "no better" or "too few cases" in about 30 s.

## How we used Maritime
Our agent `argmax-tender-watch-v2` runs on Maritime, deployed from source (Dockerfile + watcher). A Maritime cron trigger sends it `scan` every day at 04:00 UTC: it reads the last 7 days of Finnish TED notices, applies only the rules that beat chance, and keeps every flag and its outcome under `/data`. Chat commands: `today`, `scan`, `rules`, `status`, `replay`, `replay status`. No LLM, so the same input gives the same flags. To check for look-ahead, we replayed it on Maritime for every TED day since 1.9.2026, each day seeing only that day's notices: 25 of 80 matured failed-procedure flags came true (31 %), matching the rule's backtest (35 %; random dates 6.3 %). Those flags fall inside the backtest period, so this is a reproduction; the first new flags mature in December. It never contacts anyone and never pushes to a CRM itself: it writes an import CSV for a person.

## Links
- **Repo:** https://github.com/itswinther/28.11.26-hackaton
- **Demo:** live at the judging slot; offline page `site/index.html`
