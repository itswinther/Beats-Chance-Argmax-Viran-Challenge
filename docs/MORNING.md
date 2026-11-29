# Sunday morning card (code frozen at f906dca, Sun 00:58)

## Before 12:30 (pitch only from then)
1. `cd` to the repo, `bash verify.sh` → PASS. Then `.venv/Scripts/python.exe -I site/serve.py` and open http://127.0.0.1:8765/site/index.html (HubSpot mode). Keep `site/index.html` open as a file in a second tab (offline fallback, CSV mode).
2. `.venv/Scripts/python.exe -I scripts/watcher_pull.py` once after 06:00 to refresh the Live tab snapshot (the 04:00 UTC scan finds nothing new on a Sunday: TED publishes no notices at weekends; that is expected, say so if asked).
3. Two timed run-throughs of `docs/PITCH.md` (target 5:00; the script is ~760 words: trim 1:35 and 2:40 while speaking, not on paper).
4. Practise the hand-over: the judge types a tender into the check band; if it's "no signal", show the honest answer, then click "Try one we caught".
5. Have a terminal ready for two live moments: `maritime chat argmax-tender-watch-v2 "status"` and `.venv/Scripts/python.exe -I scripts/test_signal.py wellbeing-pin-medical` (~30 s).
6. Optional: a 2-3 min screen recording as the Video link and as a fallback if the projector or Wi-Fi fails.

## Hub (by 14:30, hard 15:00): `docs/WRITEUP-checklist.md`
- Atenos keeps the main write-up. Viran: separate write-up, paste `docs/WRITEUP-hub.txt`, cover `docs/cover.png`. Maritime is a tool opt-in (on). Repo private: make public or no repo link. Then mark both submitted.

## Numbers to have in your head
| Say | Number |
| --- | --- |
| Contract end date vs random dates | 1.06×, 388 of 1,000 random dates as good |
| Cancellation → re-tender (found by the miner) | 31 of 36 vs 10 by chance, 3.0× |
| Failed procedure → re-run | 5.6× in Finland, 6.4× Sweden, 2.5× Spain |
| PIN → call | 2.1× Finland, 1.9× Sweden, 1.7× Spain |
| Proven rules | 7 of 20 (14 tested); 3 found by the machine, 4 by hand |
| Dated cases | 28, each with both public notices |
| PIN stated call date (new) | 142 of 532 vs 84 at random dates, 1.7×; vs a placebo that shuffles only the date, 1.25×; median lead 107 d. Say both numbers together |
| Lead time | weeks: cancellation 28 d, failed re-run 11 d · months: PIN 85 d, IT PINs 169 d, register |
| In-house register | 3,311 contracts; 818 plan a tender; 585 ICT, EUR 256.5M; 1.5× vs past seasons (2.6× for 2027 targets) |
| Hero cases | Taivassalo 2.10 → 2.11.2026, 31 d · Velora 17.12.2025 → 4.4.2026, 108 d (second longest of 31, longest 125; median 28) |
| Supplier edge | 8 uncontested-last-time tenders in 12 months (6 never tendered, 2 single bid); Kangasniemi M365, EUR 200,000, target 30.6.2027 |
| Maritime replay | 25 of 80 = 31 % vs backtest 35 %, random 6.3 %; a reproduction (September flags), new flags mature in December |
| Coverage | 53 of 1,169 Finnish calls since 2024 (4.5 %) |

## Three lines to keep honest under pressure
- "Weeks from re-runs, months from the register and PINs."
- "The PIN rules rank your own signal; the new sources are the register and cancellations."
- "Failures stay on the page: 7 tested and not proven, including the obvious one."
