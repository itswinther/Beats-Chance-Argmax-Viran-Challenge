# In-house (sidosyksikkö) lane, 2026-11-28

The angle: Finland's 2026 procurement reform (in force 18.6.2026) means a buyer must own at least 10 % of an in-house company to keep buying from it without a tender. Existing contracts must end by 30.6.2027 (exceptions run to 30.6.2030). Court rulings (MAO, KHO) and the sale of Sarastia's municipal business to Administer Oyj end in-house purchases too. Each of these events is a public, dated signal that a named buyer will tender a named service.

Lane output: `data/derived/lanes/inhouse.json` (3 rules, 9 cases). `bash verify.sh` PASS, `pipeline/check_cases.py` ok (run 2026-11-28).

## What was run, in order

| Script (`scripts/inhouse/`) | Output here | What it does |
|---|---|---|
| `fetch_register.py --layout`, `--query` | `register_layout.json`, `register_querydata_page0.json`, `register_raw.json` | State Treasury register snapshot (see below) |
| `scan_docs.py` | `scan_counts.json`, `scan_hits.jsonl` | One pass over Viran's documents.parquet (55,393 docs) and the notices' title and description. It uses 27 fixed patterns plus the 121 in-house company names taken from the register. The pass took 81 s. |
| `review_labels.py` | `viran_review.json` | Hand-review labels: which Viran tenders name an in-house provider as the current supplier |
| `ted_fulltext.py` | `ted_fulltext.json` | TED full-text search (`FT~"<name>"`, FI, since 2022) for 17 in-house names. It returned 4,061 notices. |
| `fetch_sources.py` | `sources/*.txt`, `sources/index.json` | Plain text of each signal source, used for the verbatim quote checks |
| `fetch_ted_fi_calls.py` | `ted_fi_calls_2023_2026.json` | Every Finnish TED call, PIN and market consultation from 2023-01 to 2026-11. It holds 31,331 notices (TED reports 31,333), fetched month by month in page mode. |
| `redact.py` | (in place) | Replaces emails and phone numbers with [email]/[phone] in the stored texts |
| `backtest_register.py` | `backtest_register.json`, `forward_list_2027.csv`, `forward_list_all.csv` | Register backtest and the forward list |
| `forward_veat.py` | `forward_veat_flags.csv` | 7 TED transition notices: the old in-house deal has ended and the call is still to come |
| `build_cases.py` | `cases_verification.json`, `ted_case_notices.json`, `../../data/derived/lanes/inhouse.json` | Cases and rules. Every quote is checked here. |

Run with `.venv/Scripts/python.exe -I -X utf8 scripts/inhouse/<script>.py`. Run `fetch_sources.py` from Git Bash, because it needs `pdftotext`.

## State Treasury register

- Page [read]: https://www.tutkihallintoa.fi/julkiset-hankinnat/poikkeuksellisesti-jatkettavat-sidosyksikkosopimukset/. The register is an embedded **Power BI report**, not a file. There is no CSV or XLSX on the page, and the open-data API portal (avoindata.tutkihallintoa.fi) has no in-house dataset [read].
- How it was extracted: the page's own REST endpoint hands out a public embed token, the same call a browser makes. With that token, the script replays the report's table visual through Power BI's `querydata` API and decodes the compressed result.
- Result: **3,311 contracts, 482 buyers, 124 in-house companies, EUR 2,112,117,239** (`register_raw.json`, `backtest_register.json` → summary). This matches the published "484 buyers, >3,300 contracts, EUR 2.1bn". The register shows 482 distinct buyer names, so the difference is likely name merges.
- Dates:
  - Dataset last refreshed **2026-11-23T11:30 UTC** (`register_layout.json` → models[0].LastRefreshTime).
  - Filing deadline was 30.9.2026. Rows are "received" 2026-06 to 2026-09, and 3,295 of the 3,311 were received in September.
  - Corrections are dated 2026-09-29 to 2026-11-02.
  - The date each row was first *published* on the page is not available.
- Columns:
  - buyer, in-house company, ownership share and contract name;
  - value, service class, start date and the date the contract is continued until;
  - the legal grounds and the public justification;
  - **planned replacement** (Kilpailutus = tender: 818 rows) and **target date**.

## Signals used [read = opened and text saved under `sources/`]

- KKV proposal to the Market Court on Vantaa-Kerava / Sarastia, public 23.5.2023 [read]: https://www.verkkouutiset.fi/a/kkv-sarastia-hankinta-olisi-pitanyt-kilpailuttaa/ (datePublished 2023-05-23)
- KKV proposal on Isonkyrö school transport, dated 1.7.2022, public version [read]: https://www.kkv.fi/uploads/sites/2/r-2021-60-1192.pdf. KKV 2023 report (Isonkyrö ended the contract and re-tendered) [read]. KKV 2025 report: no proposals in 2025 [read].
- Market Court decision 154/2024, 15.03.2024, KKV vs Vantaa-Kerava (Sarastia) [read]: https://www.kkv.fi/uploads/sites/2/paatos-nro-154-2024.pdf. Used as context only.
- Administer Oyj and Numera Palvelut agree on the sale of Sarastia's municipal-customer business, 23.6.2025 08:30 [read]: inderes.fi release (`sources/index.json`).
- Government proposal press release, 5.2.2026 [read]. Law confirmed 16.6.2026, in force 18.6.2026 [read]; context only.
- Searched only: KHO upheld the Sarastia ruling (ECLI:FI:KHO:2025:T2250) [search]. Puolanka (MAO 183/21): TED social and health call 470117-2020 found [search], but the KKV proposal date was not found, so there is no case.
- Contact details: emails and phone numbers are replaced by [email]/[phone] in every stored text (`redact.py`, also applied at write time by the fetch scripts).

## Cases (9). All quotes verified (`cases_verification.json`)

"First notice" = the earliest call, PIN or market consultation of the same buyer id with title-stem Jaccard >= 0.5 (and at least 2 shared stems) in Viran's notices.parquet or on TED, up to the tender. It is what Viran could have seen first; every candidate is listed in `cases_verification.json`.

| case | X (signal) | Y (tender) | lead | first notice (lead vs Viran) |
|---|---|---|---|---|
| vantaa-kerava-payroll | KKV proposal, 2023-05-23 | TED 779282-2024 call, 2024-12-19 | 576 | the call (576) |
| isonkyro-school-transport | KKV proposal, 2022-07-01 | TED 515267-2022 call, 2022-09-21 | 82 | PIN 450235-2022, 2022-08-17 (47) |
| luhva-payroll | own market consultation 595914-2025, 2025-09-12 | TED 633631-2025 call, 2025-09-29 | 17 | the consultation (0) |
| kauniainen-payroll | Administer, 2025-06-23 | TED 385220-2026 call, 2026-06-04 | 346 | PIN 215109-2026, 2026-03-30 (280) |
| siun-tyoterveys-finance-hr | Government proposal, 2026-02-05 | TED 248174-2026 call, 2026-04-13 | 67 | the call (67) |
| polkka-finance-hr | Government proposal, 2026-02-05 | TED 367882-2026 call, 2026-05-29 | 113 | consultation 200932-2026, 2026-03-24 (47) |
| taivassalo-ict | Government proposal, 2026-02-05 | TED 757560-2026 call, 2026-11-02 | 270 | the call (270) |
| sastamala-ict | Government proposal, 2026-02-05 | TED 688870-2026 call, 2026-10-06 | 243 | PIN 343340-2026, 2026-05-20 (104) |
| provincia-ict | Government proposal, 2026-02-05 | TED 697831-2026 PIN, 2026-10-09 | 246 | the PIN (246) |

The law cases moved from the 16.6.2026 law to the 5.2.2026 government proposal: Sastamala's first notice (20.5.2026) came before the law was confirmed. Tender.quote holds the buyer's sentence naming the in-house provider. It is null for Vantaa-Kerava, whose notice does not name Sarastia. For LUHVA and Polkka the quote is from their own market consultation for the same call, and for Siun it is from the re-tender documents (unchanged from the first call). `link_reason` says which.

## Counts with denominators

- **Viran scan:**
  - 417 of 12,850 tenders match any pattern (`scan_counts.json`). 99 Finnish tenders (of 1,615) name an in-house provider that is not the buyer.
  - Reading those 99, only **4** name it as the current supplier being replaced: Kauniainen, Siun työterveys, Provincia and HSL (`viran_review.json`).
- **TED full text:** 4,061 FI notices since 2022. The cases and flags come from reading the cue-filtered ones; the filtered list was a working file and is not saved here.
- **Register backtest** (`backtest_register.json`):
  - Window: **2026-10-01..2026-11-28**, after the register's filing deadline (30.9.2026).
  - Hit: a TED call, PIN or market consultation by the buyer with the class's CPV.
  - Pairs planning a tender (n 290): **53 hits**.

| control | expected | lift |
|---|---|---|
| same calendar window 2023, 2024, 2025: [37, 30, 38] (**headline**, conservative) | 35 | **1.51** |
| 30 random 59-day windows 2023-01..2025-06 | 27.5 | 1.93 |
| difference-in-differences, seasonal (non-register buyers, same classes: 0.93 vs their season) | 32.6 | 1.63 |
| difference-in-differences, random windows (non-register buyers 1.03) | | 1.88 |

  The rule `inhouse-law-transition` carries the seasonal one: beats_chance = true (53 > control max 38, lift >= 1.5). Pairs with a target date in 2027 or earlier: 15 of 29 vs a seasonal mean of 5.7, lift 2.65. The advisory's 1.36-1.61x used a window from 1.9; this one starts at 1.10, after the register closed.
- **Forward coverage:**
  - 59 register rows (28 buyers, EUR 30.5M) plan a tender with a target date of 2027 or earlier (`forward_list_2027.csv`).
  - 16 of the 28 buyers already have a TED call or PIN in the matching CPV since 18.6.2026.
  - 12 buyers have none yet: Kemi, Loppi, Kaskinen, Kangasniemi, Hollola, Loimaa, Kuopio, Länsirannikon Työterveys, Järviseudun Työterveys, Hirvensalmi, Tampere (laundry) and Ähtäri. These are the 2027 forward list.
  - `forward_list_all.csv` holds all 3,311 rows sorted by target date.
- **Transition notices (`forward_veat_flags.csv`):** 7 buyers say on TED that the in-house basis has ended and buy only a transition period, with all 7 quotes verified. They are HSL, Pori, Kerava, Kouvola, Päijät-Häme wellbeing county, Espoo and Satakunta wellbeing county. Their calls are still to come.

## Weak or unverified

- **Vantaa-Kerava:** the TED notice does not name Sarastia; the link is buyer + service + KKV/MAO text.
- **Isonkyrö:** the KKV proposal PDF is dated 1.7.2022, but when it was first posted is not shown. The tender's link to the case is the buyer, the subject and the value (EUR 1.6M in both); the notice does not cite KKV.
- **LUHVA:** its signal is its own market consultation, so it gives no lead over Viran (0 days). The court ruling is context only.
- **Rule `inhouse-court-ends-inhouse`:** no live flags, because KKV filed no proposals in 2025.
- **Causality:** Kauniainen, Siun, Polkka and Sastamala name the in-house provider but do not cite the law or the sale. Taivassalo and Provincia do.
- **Backtest:**
  - Buyer-name matching is approximate (371 of 451 buyers matched to a TED notice).
  - The CPV classes are broad (ICT = 48/72), and the window is 59 days.
- **TED full-text search** (ITERATION mode) drops a few notices; the call snapshot uses page mode and is complete (31,331 of 31,333).
- **Register extraction** uses Power BI's internal query API.
