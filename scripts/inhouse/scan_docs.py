"""One pass over Viran's documents + notices for in-house (sidosyksikkö) providers and words.

Writes:
  evidence/inhouse-2026-11-28/scan_counts.json   counts per pattern (distinct tenders), with denominators
  evidence/inhouse-2026-11-28/scan_hits.jsonl    one row per (tender, document, pattern) with a text window
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/scan_docs.py
"""
from __future__ import annotations

import datetime
import json
import pathlib
import re
import time

import duckdb

import sys as _sys
_sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from redact import redact  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOCS = (ROOT / "data/viran/documents.parquet").as_posix()
NOTICES = (ROOT / "data/viran/notices.parquet").as_posix()
OUT = ROOT / "evidence/inhouse-2026-11-28"

# name -> lowercase regex. Finnish in-house words and known Finnish in-house companies.
# Kept deliberately specific ("tiera oy", "meita oy") to avoid matching ordinary words.
PATTERNS = {
    "fi_sidosyksikko": r"sidosyksik",
    "sv_anknuten_enhet": r"anknut(en|na) enhet",
    "en_in_house": r"in-house|in house",
    "sarastia": r"sarastia",
    "monetra": r"monetra",
    "istekki": r"istekki",
    "servica": r"servica",
    "tiera": r"kuntien tiera|tiera oy",
    "meita": r"meita oy",
    "kuntavayla": r"kuntaväylä",
    "kl_kuntahankinnat": r"kl-kuntahankinnat|kuntahankinnat oy",
    "hansel": r"hansel oy|\bhansel\b",
    "seure": r"seure henkilöstöpalvelut|\bseure oy",
    "arkea": r"arkea oy",
    "sansia": r"sansia oy",
    "kaarea": r"kaarea oy",
    "tuomi_logistiikka": r"tuomi logistiikka",
    "2m_it": r"2m-it",
    "fiare": r"fiare oy",
    "medbit": r"medbit",
    "voimia": r"voimia oy|pirkanmaan voimia",
    "eduix": r"eduix",
    "hyvil": r"hyvil oy",
    "fimlab": r"fimlab",
    "saimaan_talous": r"saimaan talous ja tieto",
    "palkeet": r"palkeet",
    "kunta_taitoa_kuntapro": r"kuntapro|kunta taitoa|kuntien taitoa",
}
WINDOW = 400  # chars each side of the match
REGISTER = OUT / "register_raw.json"  # written by fetch_register.py; adds every in-house provider it names


# register names that are ordinary words or whole cities/institutions: too noisy for a text scan
NOISY = {"varkauden kaupunki", "kuntarahoitus oyj", "kuntarahoitus", "koulutuskeskus salpaus ky",
         "koulutuskeskus salpaus", "provincia"}


def register_patterns() -> dict[str, str]:
    """One pattern per in-house provider named in the State Treasury register (full company name,
    or its distinctive core when the core is long enough to be unambiguous)."""
    if not REGISTER.exists():
        return {}
    rows = json.loads(REGISTER.read_text(encoding="utf-8"))["rows"]
    out = {}
    for name in sorted({r["Sidosyksikkö"] for r in rows if r.get("Sidosyksikkö")}):
        low = name.lower().strip()
        core = re.sub(r"^(ab|oy)\s+|\s+(oy ab|oy|oyj|ab oy|ab|ky)$", "", low).strip()
        if low in NOISY:
            continue
        pat = core if len(core) >= 8 and core not in NOISY else low
        pat = re.escape(pat).replace("\\ ", " ").replace("\\-", "-")
        out["reg:" + name] = pat
    return out


def main() -> None:
    t0 = time.time()
    PATTERNS.update({k: v for k, v in register_patterns().items() if v not in PATTERNS.values()})
    con = duckdb.connect()
    any_re = "|".join(f"({p})" for p in PATTERNS.values())
    # ONE pass: pull only documents whose lowercased text matches any pattern.
    rows = con.execute(
        f"""SELECT d.tender_id::VARCHAR, d.notice_ref, d.filename, d.text
            FROM '{DOCS}' d WHERE regexp_matches(lower(d.text), ?)""",
        [any_re],
    ).fetchall()
    n_docs_total, n_doc_tenders = con.execute(
        f"SELECT count(*), count(DISTINCT tender_id) FROM '{DOCS}'").fetchone()
    t_docs = time.time() - t0
    # notices: title + description (small)
    nrows = con.execute(
        f"""SELECT tender_id::VARCHAR, notice_ref, 'NOTICE:' || coalesce(notice_type,'?') AS filename,
                   coalesce(title,'') || ' \n ' || coalesce(description,'') AS text
            FROM '{NOTICES}' WHERE regexp_matches(lower(coalesce(title,'') || ' ' || coalesce(description,'')), ?)""",
        [any_re],
    ).fetchall()
    n_notice_tenders, n_fi_tenders = con.execute(
        f"SELECT count(DISTINCT tender_id), count(DISTINCT tender_id) FILTER (WHERE country='FI') FROM '{NOTICES}'"
    ).fetchone()

    comp = {k: re.compile(v) for k, v in PATTERNS.items()}
    hits = []
    for tid, ref, fn, text in rows + nrows:
        low = text.lower()
        for name, rx in comp.items():
            ms = list(rx.finditer(low))
            if not ms:
                continue
            m = ms[0]
            a, b = max(0, m.start() - WINDOW), min(len(text), m.end() + WINDOW)
            hits.append({"tender_id": tid, "notice_ref": ref, "filename": fn, "pattern": name,
                         "n_matches": len(ms), "window": redact(text[a:b])})
    with (OUT / "scan_hits.jsonl").open("w", encoding="utf-8") as f:
        for h in hits:
            f.write(json.dumps(h, ensure_ascii=False) + "\n")
    per = {}
    for h in hits:
        per.setdefault(h["pattern"], set()).add(h["tender_id"])
    out = {
        "run_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "command": "python -I -X utf8 scripts/inhouse/scan_docs.py",
        "inputs": ["data/viran/documents.parquet", "data/viran/notices.parquet (title+description)"],
        "denominators": {"documents": n_docs_total, "tenders_with_documents": n_doc_tenders,
                         "tenders_in_notices": n_notice_tenders, "fi_tenders_in_notices": n_fi_tenders},
        "matched_documents": len(rows), "matched_notice_rows": len(nrows),
        "patterns": PATTERNS,
        "distinct_tenders_per_pattern": {k: len(per.get(k, ())) for k in PATTERNS},
        "distinct_tenders_any": len({h["tender_id"] for h in hits}),
        "seconds_docs_pass": round(t_docs, 1),
    }
    (OUT / "scan_counts.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
