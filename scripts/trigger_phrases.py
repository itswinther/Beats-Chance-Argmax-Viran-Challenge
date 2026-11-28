"""Count tenders whose documents contain trigger phrases (one pass over documents.parquet).

Cheap stand-in for the reason miner's kill criterion: do tender documents state why the
purchase is happening? Writes evidence/trigger-phrases-<date>.json.
Run: .venv/Scripts/python.exe -I scripts/trigger_phrases.py
"""
import datetime
import json
import pathlib

import duckdb

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = (ROOT / "data/viran/documents.parquet").as_posix()

# name -> SQL ILIKE pattern. Finnish, Swedish, English, a few other languages.
PATTERNS = {
    "fi_sopimus_paattyy": "%sopimus päättyy%",
    "fi_sopimuskausi_paattyy": "%sopimuskausi päättyy%",
    "fi_nykyinen_sopimus": "%nykyinen sopimus%",
    "fi_voimassa_oleva_sopimus": "%voimassa oleva% sopimus%",
    "fi_uudisrakennus": "%uudisrakennu%",
    "fi_peruskorjaus": "%peruskorjau%",
    "fi_hankesuunnitelma": "%hankesuunnitelm%",
    "fi_rahoitus": "%rahoitu%",
    "fi_markkinaoikeus": "%markkinaoikeu%",
    "fi_lakimuutos": "%lakimuutok%",
    "sv_nuvarande_avtal": "%nuvarande avtal%",
    "sv_avtalet_lopar_ut": "%avtalet löper ut%",
    "sv_nybyggnad": "%nybyggnad%",
    "en_current_contract": "%current contract%",
    "en_existing_contract": "%existing contract%",
    "en_expires": "%expire%",
    "en_new_building": "%new building%",
    "en_funded_by": "%funded by%",
    "en_recovery_resilience": "%recovery and resilience%",
    "en_court": "%court ruling%",
    "de_laufender_vertrag": "%laufende% vertrag%",
    "fr_marche_actuel": "%marché actuel%",
}


def main() -> None:
    con = duckdb.connect()
    cols = ",\n".join(
        f"bool_or(text ILIKE '{p}') AS {name}" for name, p in PATTERNS.items()
    )
    any_expr = " OR ".join(f"text ILIKE '{p}'" for p in PATTERNS.values())
    sql = f"""
        WITH per_tender AS (
            SELECT tender_id, {cols}, bool_or({any_expr}) AS any_trigger
            FROM '{DOCS}' GROUP BY tender_id
        )
        SELECT count(*) AS tenders,
               {", ".join(f"sum({n}::int) AS {n}" for n in PATTERNS)},
               sum(any_trigger::int) AS any_trigger
        FROM per_tender
    """
    rel = con.sql(sql)
    names = rel.columns
    row = rel.fetchall()[0]
    result = dict(zip(names, row))
    out = {
        "run_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "command": "python -I scripts/trigger_phrases.py",
        "input": "data/viran/documents.parquet (Viran HF set, downloaded 2026-11-28)",
        "patterns": PATTERNS,
        "counts_distinct_tenders": result,
    }
    path = ROOT / f"evidence/trigger-phrases-{datetime.date.today()}.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in result.items():
        print(f"{k:28s} {v}")
    print("wrote", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
