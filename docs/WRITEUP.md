# Beats Chance

**Tagline:** Public signals that come before the tender, each tested against chance, with dated proof.

## The problem
Pre-tender signals are easy to list and hard to trust. Contract end dates, new buildings and prior notices all sound predictive, but a list doesn't say how often each one is followed by a tender, or whether that beats chance. Without that, a supplier can't tell a lead from noise.

## What I built
A method that finds pre-tender signals, writes each one as an IF-THEN rule and tests it against chance on TED history. Built on Finland, with the two core rules re-run unchanged on Sweden and Spain. It works today. The results:

1. A contract end date tells you a re-tender will come, not when. For contracts over EUR 1M the stated end date predicts the timing no better than a random date (1.06×; 388 of 1,000 random dates did as well).

2. Three signals do beat chance.
- The in-house register. Finland's 2026 procurement law forces contracts with in-house companies onto the market. The State Treasury lists 3,311 of them by buyer; 818 rows say the buyer plans to tender, 585 in ICT (EUR 256.5M as filed). Taivassalo's row was public on 2.10.2026 and its ICT call came on 2.11.2026 (TED 757560-2026), 31 days later, naming the in-house company and the law. Register buyers now tender these services 1.5× as often as in their last three seasons, and most of the wave is still ahead: the legal deadline is 30.6.2027.
- Cancellations. When a buyer cancels a procedure, the same need is re-tendered within six months in 31 of 36 cases (86 %); random dates give 10. Median lead 28 days. Velora cancelled its ICT purchasing channel on 17.12.2025 and restarted it on 4.4.2026, 108 days later, one of the longest.
- Failed procedures. A lot closed with no winner is re-run within 60 days 35 % of the time, against 6 % by chance. Median lead 11 days.

3. A way to find more. An LLM reads published tender documents and keeps the buyer's own stated reason for buying, quoted word for word (305 of 861 tenders state one). The reasons are hypotheses: each recurring one becomes a rule on something public earlier. The cancellation rule came from it. A rule search proposed 64 more, scored on 2023-24 and tested once on held-out 2025-26. Any new idea takes one command and about 30 seconds.

The full count: 20 rules, 14 tested, 7 beat chance, 28 dated cases with both notices linked. Four of the seven are PIN rules. They rank and time Viran's existing signal (a PIN becomes a call within a year 43 % of the time against 21 % by chance, median 85 days) and add no new source. The 7 that failed stay on the page.

Beyond Finland: the failed-procedure rule and the PIN rule were run unchanged on Sweden and Spain against the same random-date control. Both hold. A failed procedure is re-run at 6.4× chance in Sweden and 2.5× in Spain, and a PIN becomes a call at 1.9× and 1.7×. The two PIN sector rules found in Finland did not transfer.

How a supplier uses it: Kangasniemi buys Microsoft 365 and secure mail from its in-house company, EUR 200,000, never tendered. The register says it will tender by 30.6.2027. The flag shows that, the rule's track record, and a dated playbook: set an alert on the buyer now, register for the market consultation by March, answer the RFI by May. Each step that involves the buyer cites the law that keeps it open to every supplier. One click makes it a HubSpot deal or a CSV row. Eight such uncontested tenders are expected within 12 months.

## How it works (and what's AI about it)
The AI does two things. It extracts quotes, each checked character for character against the source or dropped, and it proposes rules. It never decides a flag. Every rule is run on TED history, then again with 1,000 random dates in place of the real ones. Proven means at least 1.5× better and more hits than the best random draw. Every flag traces to its signal, rule, backtest and playbook step.

Limits. Re-runs give weeks of lead; only the register and PINs give months. 53 of 1,169 Finnish calls since 2024 (4.5 %) had a proven signal over 30 days ahead, because I only flag what beats chance. To tune: a wider window catches more (failed re-runs at 180 days: 81 % instead of 66 %) and a narrower one is more precise (lift falls from 5.6× to 2.6× when widened).

## What's next
The eight uncontested flags are open bets with dates on them. Then the same loop on Viran's 80+ countries.

## How I used Maritime
My agent argmax-tender-watch-v2 runs on Maritime, deployed from a Dockerfile. A cron trigger sends it "scan" daily at 04:00 UTC. It reads the last week of Finnish TED notices, applies only the proven rules, and keeps every flag and its outcome under /data. No LLM, so the same input gives the same flags. To check for look-ahead I replayed it on Maritime for every TED day since 1.9.2026, each day seeing only its own notices. 25 of 80 matured failed-procedure flags came true (31 %), close to the backtest's 35 %. Those flags fall inside the backtest period, so this is a reproduction; the first new flags mature in December.

## Links
- **Repo:** https://github.com/itswinther/Beats-Chance-Argmax-Viran-Challenge
- **Demo:** https://itswinther.github.io/pre-tender-signals/
