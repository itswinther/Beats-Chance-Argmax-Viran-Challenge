# Proof set (live TED API check 2026-11-28T12:35:11)

| # | Case | Signal X (source) | Tender Y | Lead X→Y | First notice in Viran's data | Lead before it | Live TED check |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | inhouse-taivassalo-ict | 16.6.2026 [law_or_regulation](https://valtioneuvosto.fi/-/1410877/uusi-hankintalaki-voimaan-lisaa-kilpailua-julkisiin-hankintoihin) | 2.11.2026 [ted:FI:757560-2026](https://ted.europa.eu/en/notice/-/detail/757560-2026) | 139 d | 2.11.2026 ted:FI:757560-2026 | 139 d | OK |
| 2 | inhouse-sastamala-ict | 16.6.2026 [law_or_regulation](https://valtioneuvosto.fi/-/1410877/uusi-hankintalaki-voimaan-lisaa-kilpailua-julkisiin-hankintoihin) | 6.10.2026 [ted:FI:688870-2026](https://ted.europa.eu/en/notice/-/detail/688870-2026) | 112 d | 6.10.2026 ted:FI:688870-2026 | 112 d | OK |
| 3 | inhouse-polkka-finance-hr ¹ | 5.2.2026 [law_or_regulation](https://valtioneuvosto.fi/-/1410877/hallitus-esittaa-lisaa-kilpailua-julkisiin-hankintoihin) | 29.5.2026 [ted:FI:367882-2026](https://ted.europa.eu/en/notice/-/detail/367882-2026) | 113 d | 29.5.2026 ted:FI:367882-2026 | 113 d | OK |
| 4 | inhouse-kauniainen-payroll | 23.6.2025 [other_public](https://www.inderes.fi/releases/sisapiiritieto-administer-ja-numera-palvelut-ovat-sopineet-sarastian-kunta-asiakkaiden-talous-palkka-ja-ohjelmistoliiketoiminnan-ostamisesta) | 4.6.2026 [ted:FI:385220-2026](https://ted.europa.eu/en/notice/-/detail/385220-2026) | 346 d | 30.3.2026 ted:FI:215109-2026 | 280 d | CHECK: case says 346 d before Viran; corrected 280 d |
| 5 | inhouse-vantaa-kerava-payroll | 15.3.2024 [court_or_authority](https://www.kkv.fi/uploads/sites/2/paatos-nro-154-2024.pdf) | 19.12.2024 [ted:FI:779282-2024](https://ted.europa.eu/en/notice/-/detail/779282-2024) | 279 d | 19.12.2024 ted:FI:779282-2024 | 279 d | OK |
| 6 | inhouse-siun-tyoterveys-finance-hr | 5.2.2026 [law_or_regulation](https://valtioneuvosto.fi/-/1410877/hallitus-esittaa-lisaa-kilpailua-julkisiin-hankintoihin) | 13.4.2026 [ted:FI:248174-2026](https://ted.europa.eu/en/notice/-/detail/248174-2026) | 67 d | 13.4.2026 ted:FI:248174-2026 | 67 d | CHECK: case says 119 d before Viran; corrected 67 d |
| 7 | fitout-207825-2024-210810-2025 | 9.4.2024 [ted_call_or_cancellation](https://ted.europa.eu/en/notice/-/detail/207825-2024) | 2.4.2025 [ted:210810-2025](https://ted.europa.eu/en/notice/-/detail/210810-2025) | 358 d | 2.4.2025 ted:210810-2025 | 358 d | OK |
| 8 | retender-533050-2025-267626-2026 | 14.8.2025 [ted_award_notice](https://ted.europa.eu/en/notice/-/detail/533050-2025) | 20.4.2026 [ted:267626-2026](https://ted.europa.eu/en/notice/-/detail/267626-2026) | 249 d | 20.4.2026 ted:267626-2026 | 249 d | OK |
| 9 | rerun-11255-2024-791579-2024 | 8.1.2024 [ted_award_notice](https://ted.europa.eu/en/notice/-/detail/11255-2024) | 23.12.2024 [ted:791579-2024](https://ted.europa.eu/en/notice/-/detail/791579-2024) | 350 d | 23.12.2024 ted:791579-2024 | 350 d | OK |

¹ Polkka held a market consultation first: TED 200932-2026 (type `pmc`, 24.3.2026, "Kutsu markkinavuoropuheluun: Talous- ja henkilöstöhallinnon kokonaispalveluiden hankinta"), checked live at 12:37. Lead before Viran's first notice: **47 d**, not 113. Länsi-Uusimaa likewise: market consultation TED 595914-2025 (`pmc`, 12.9.2025).

## How to read this
- Every TED notice above was re-checked against the live TED API (publication date, type, buyer ID): all agree with `data/derived/cases.json`.
- Non-TED signals were checked in their saved copies (`evidence/inhouse-2026-11-28/sources/`): quote verbatim, date in the page.
- Corrections to make in the cases: Kauniainen 280 d before Viran (PIN 215109-2026 on 30.3.2026), Siun 67 d (its first call 248174-2026 on 13.4.2026 is public on TED; Viran's set only has the re-run), Polkka 47 d (market consultation above).
- **Gap:** our TED snapshot has no `pmc` (market consultation) notices, which Viran does watch, so "days before Viran" is overstated wherever a buyer consulted the market first.

## Pitch-ready lines (numbers from this file)
- "Taivassalo's own call (TED 757560-2026, 2.11.2026) says it is tendering because the law changed; the law was confirmed on 16.6.2026: 139 days earlier." (case 1)
- "The Market Court ruled on 15.3.2024 that Vantaa-Kerava must end its in-house payroll contracts; the county's payroll tender came 279 days later (TED 779282-2024, 19.12.2024)." (case 5)
- "Kerava-Sipoo published the construction call for its sports halls on 9.4.2024; the equipment tender for the same halls came 358 days later." (case 7)
