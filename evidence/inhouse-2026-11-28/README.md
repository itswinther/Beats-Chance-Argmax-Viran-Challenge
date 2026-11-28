# In-house (sidosyksikkö) lane, 2026-11-28

The angle: Finland's 2026 procurement reform (in force 18.6.2026) means a buyer must own at least 10 % of an in-house company to keep buying from it without a tender. Existing contracts must end by 30.6.2027 (exceptions run to 30.6.2030). Court rulings (MAO, KHO) and the sale of Sarastia's municipal business to Administer Oyj end in-house purchases too. Each of these events is a public, dated signal that a named buyer will tender a named service.

Lane output: `data/derived/lanes/inhouse.json` (3 rules, 7 cases; 2 held, see below). `bash verify.sh` PASS, `pipeline/check_cases.py` ok (run 2026-11-28).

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
| `fetch_dated_sources.py` | `sources_dated/*.txt`, `sources_dated/index.json` | Dated copies of the register page (JSON-LD dates) and the Yrittäjät news of 8.10.2026; names, emails and phones redacted |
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
  - The date each row was first *published* on the page is not available. **Register public date used: 2.10.2026** [read]: the page's JSON-LD has datePublished 2026-06-16 and dateModified 2026-10-02, and that version says "Ilmoittamisaika päättyi 30.9.2026" above the report of filed contracts (`sources_dated/register_page.txt`). Yrittäjät reported the totals (484 buyers, >3,300 contracts, EUR 2.1bn) on 8.10.2026 06:47 [read] (`sources_dated/yrittajat_2026-10-08.txt`). The filing guide said publication would start in August 2026 [search only: the PDF now returns BlobNotFound], so rows may have been visible earlier; no dated source shows it, so a row's signal date is max(filing date, 2.10.2026).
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

Owner check (28.11): the 5 law cases all used the government proposal of 5.2.2026, which names no buyer. They now use the first **buyer-specific** public fact; the law is context in link_reason. 45 min search for owner lists (Tiera, Monetra, Meita) or council decisions naming these buyers with a share before their tenders found nothing usable [search]; see `fetch_dated_sources.py`.

| case | X (signal) | Y (tender) | lead | first notice (lead vs Viran) |
|---|---|---|---|---|
| vantaa-kerava-payroll | KKV proposal, 2023-05-23 | TED 779282-2024 call, 2024-12-19 | 576 | the call (576) |
| isonkyro-school-transport | KKV proposal, 2022-07-01 | TED 515267-2022 call, 2022-09-21 | 82 | PIN 450235-2022, 2022-08-17 (47) |
| luhva-payroll | own market consultation 595914-2025, 2025-09-12 | TED 633631-2025 call, 2025-09-29 | 17 | the consultation (0) |
| kauniainen-payroll | Administer, 2025-06-23 | TED 385220-2026 call, 2026-06-04 | 346 | PIN 215109-2026, 2026-03-30 (280) |
| polkka-finance-hr | own market consultation 200932-2026 naming Meita, 2026-03-24 | TED 367882-2026 call, 2026-05-29 | 66 | the consultation (0) |
| taivassalo-ict | register row (Tiera Oy, 0.0533 %, planned: tender, target 7.1.2027), filed 30.9, public 2026-10-02 | TED 757560-2026 call, 2026-11-02 | 31 | the call (31) |
| sastamala-ict | register row (Tiera Oy, 0.077 %, planned: tender), filed 23.9, public 2026-10-02 | TED 688870-2026 call, 2026-10-06 | 4 | RFI 343340-2026, 2026-05-20 (**-135**: Viran saw the RFI first; the RFI does not name Tiera) |

**Held (not in the lane until the owner decides; `HOLD` in build_cases.py, `held` in cases_verification.json):**
- siun-tyoterveys-finance-hr: no buyer-specific public fact before the first call 13.4.2026. Its TED text does not name Meita, and its register row was filed 10.9.2026, after both calls.
- provincia-ict: Provincia Oy has no register row; its earlier PIN 444044-2026 (29.6.2026) does not name Meita. The PIN that names Meita (9.10.2026) is the tender itself.

Register ownership shares are fractions in the data (Hyvil Oy, owned by 24 counties, shows 0.0417), shown as percent. Every case's link_reason lists the buyer's register rows (its timeline); Polkka's rows (filed 18.9.2026) and Siun's come after their tenders.

For LUHVA and Polkka the tender quote is from their own market consultation for the same call. For Vantaa-Kerava it is null, because that notice does not name Sarastia. `link_reason` says which.

## Counts with denominators

- **Viran scan:**
  - 417 of 12,850 tenders match any pattern (`scan_counts.json`). 99 Finnish tenders (of 1,615) name an in-house provider that is not the buyer.
  - Reading those 99, only **4** name it as the current supplier being replaced: Kauniainen, Siun työterveys, Provincia and HSL (`viran_review.json`).
- **TED full text:** 4,061 FI notices since 2022. The cases and flags come from reading the cue-filtered ones; the filtered list was a working file and is not saved here.
- **Register backtest** (`backtest_register.json`):
  - Window: **2026-10-01..2026-11-28**, after the register's filing deadline (30.9.2026).
  - Hit: a call, PIN or market consultation by the buyer with the class's CPV, on TED, or on TED plus Hilma (Viran's notices.parquet, source='hilma', 1,383 calls and PINs).
  - Control (exact wording, also in the rule's Backtest.population and base_rate): same buyers' same service in the same calendar window of 3 past seasons (1.10-28.11 of 2023, 2024 and 2025); difference-in-differences vs non-register buyers. Not random-date draws.
  - Pairs planning a tender (n 290):

| hit set | hits | past seasons | seasonal lift | non-register buyers vs season | DiD lift |
|---|---|---|---|---|---|
| TED (**headline**, the lower lift) | 53 | 37, 30, 38 | 1.51 | 0.93 | 1.63 |
| TED + Hilma | 55 | 37, 30, 38 | 1.57 | 0.97 | 1.63 |

  Viran's Hilma sample grows steeply toward 2026, which favours the seasonal row for TED+Hilma; DiD corrects through the non-register buyers. The older random-window table below is kept for reference only.

| control | expected | lift |
|---|---|---|
| same calendar window 2023, 2024, 2025: [37, 30, 38] (**headline**, conservative) | 35 | **1.51** |
| 30 random 59-day windows 2023-01..2025-06 | 27.5 | 1.93 |
| difference-in-differences, seasonal (non-register buyers, same classes: 0.93 vs their season) | 32.6 | 1.63 |
| difference-in-differences, random windows (non-register buyers 1.03) | | 1.88 |

  The rule `inhouse-law-transition` carries the seasonal one: beats_chance = true (53 > control max 38, lift >= 1.5). Pairs with a target date in 2027 or earlier: 15 of 29 vs a seasonal mean of 5.7, lift 2.65. The advisory's 1.36-1.61x used a window from 1.9; this one starts at 1.10, after the register closed.
- **Planned tenders by register class** (`backtest_register.json` → summary.rows_by_class): 818 of 3,311 rows plan a tender (Kilpailutus/Konkurrensutsättning). ICT (CPV 48, 72): 2,434 rows (EUR 1,070M), of which **584 plan a tender (EUR 256.5M)**, +1 Swedish-label ICT row (EUR 60k). "Muu": 350 rows, 69 plan a tender (EUR 53.4M). Finance 99 (EUR 52.5M), HR 25 (EUR 54.2M), laundry 24 (EUR 29.8M), others 16. Target date 2027 or earlier: 59 rows (ICT 46, EUR 27.0M). The register has 2,438 ICT rows in all, not 2,719.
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
