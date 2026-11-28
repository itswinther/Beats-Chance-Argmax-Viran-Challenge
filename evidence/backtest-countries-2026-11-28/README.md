# Country transfer: Sweden and Spain

Do the Finnish TED rules beat chance outside Finland, with the same method? Run with
`.venv/Scripts/python.exe -I scripts/backtest/countries.py` (inputs fetched by `scripts/backtest/fetch_countries.py`
into `data/ted/probe_swe/`, `data/ted/probe_esp/`, which are local only).

## Method (same as FI)
1. TED search API, `buyer-country=SWE|ESP`, notice types can-standard, cn-standard, PIN (pin-only, pin-cfc-standard, pin-rtl, pin-buyer), pmc, published 2023-01-01 .. 2026-11-27. FI used the same query.
2. Signals and target calls need an eForms title (TED titles from about Sep 2023), so the test period is 2023-10-01 .. 2026-11-27 for FI, SE and ES alike.
3. **rerun-failed**: an award (procedure open, restricted, neg-w-call or comp-dial) where a lot closed with no winner (BT-142 clos-nw), followed by a call from the same buyer in another procedure with title-stem Jaccard >= 0.5, +1..+60 d after the award.
4. **pin-to-cn**: a PIN or pmc (first per buyer and title), followed by such a call within +1..+365 d.
5. **search-pin-\***: rulelang semantics. A PIN with a CPV starting 48/72 (or 79/80/98), followed by a call with the same 3-digit main CPV and Jaccard >= 0.3, +60..+365 d, for signals from 2025-26 (the held-out test split).
6. Control: `engine.evaluate`, which places the same signals at a random date in [start, end - window], 1,000 seeded draws. A rule beats chance when lift >= 1.5 AND hits > the best draw.
7. The FIN path of the same script reproduces the stored Finnish evidence exactly (862/2458, 917/2138, 64/189, 22/79), and the run stops if it does not.
8. Buyer identity: the TED `buyer-identifier` field (SE organisationsnummer, ES NIF/CIF plus the PLACSP/DIR3 code). It is normalised per country: SE keeps digits only (202100-6297 = 2021006297), ES keeps upper-case alphanumerics. A notice with no id falls back to its normalised buyer name.
9. Title matcher: the Finnish stems and stopwords, plus a per-language extra stopword list (function words; procurement words such as avtal/anbud and acuerdo/marco/lote/licitación). ES titles are also accent-folded. None of this applies to FI.
10. Spot-check: 20 random hits per country (10 rerun-failed, 10 pin-to-cn) in `spotcheck.json`, judged by eye: SE 20/20 the same need, ES 18/20.

## Caveats
- Spain's pin-to-cn depends on the period. The full period gives lift 1.70 (beats chance). The 2025-26 slice gives 1.27 (does not); its control alone already hits 43 %. Spanish buyers re-tender similar titles often, so the base rate is high.
- Spanish titles are sometimes generic ("Suministros (CCA…)" vs "Contrato de Suministros (CONTR…)", or "El objeto del presente Pliego…"). Those pairs match falsely. The sensitivity row `ESP/generic-stop`, which also stops suministro/servicio/obras, leaves every verdict unchanged.
- Buyer-id coverage: SE 99.2-99.6 %, ES 97.1-98.3 %. The rest use the name fallback.
- miner-rerun is not run: Viran's notices.parquet has 6 SE and 10 ES cancellation notices (< 30). The in-house rule is Finland-only by design.
- As in FI, the title matcher misses some true re-tenders, for rule and control alike, so hit rates are lower bounds.
