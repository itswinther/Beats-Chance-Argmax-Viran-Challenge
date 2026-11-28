"""Hand-review labels for the scan: which Viran tenders name an in-house provider as the CURRENT
supplier being replaced. Candidates = Finnish tenders in scan_hits.jsonl where an in-house provider
(or the word sidosyksikkö) appears and the provider is not the buyer itself (99 tenders). Everything not
labelled below was read and is a plain mention (the provider as purchasing agent, invoicing address,
co-buyer, maintenance partner, or boilerplate about the buyer's own in-house units).
Writes evidence/inhouse-2026-11-28/viran_review.json.
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/review_labels.py
"""
from __future__ import annotations

import collections
import json
import pathlib
import re

import duckdb

ROOT = pathlib.Path(__file__).resolve().parents[2]
EV = ROOT / "evidence/inhouse-2026-11-28"
NOTICES = (ROOT / "data/viran/notices.parquet").as_posix()
SKIP = {"en_in_house", "hansel", "palkeet"}

# tender_id -> (in-house provider, service, label)
CURRENT_PROVIDER_REPLACED = {
    "01a18e30-cd10-7c4b-b63c-a975033da6fb": ("Sarastia Oy", "payroll + HR system", "call 2026-06-04 (case)"),
    "01a18e30-cd10-7b95-9bae-36a915128087": ("Meita (Meidän IT ja talous Oy)", "finance + HR", "re-tender 2026-06-04 (case)"),
    "01a18e34-8e0b-7812-bae0-5dad4bf6a9b3": ("Meita (Meidän IT ja talous Oy)", "ICT services", "PIN 2026-10-09 (case)"),
    "01a18e34-6d2e-7b3c-b802-15854221cde9": ("Sarastia Oy", "finance + HR", "direct award for transition 2026-09-23; call pending (forward flag)"),
}


def main() -> None:
    con = duckdb.connect()
    hits = [json.loads(line) for line in (EV / "scan_hits.jsonl").open(encoding="utf-8")]
    patterns = json.loads((EV / "scan_counts.json").read_text(encoding="utf-8"))["patterns"]
    meta = {r[0]: r[1:] for r in con.execute(
        f"SELECT tender_id::VARCHAR, any_value(country), any_value(buyer_name) FROM '{NOTICES}' GROUP BY 1").fetchall()}
    cand = collections.defaultdict(set)
    for h in hits:
        m = meta.get(h["tender_id"])
        if h["pattern"] in SKIP or not m or m[0] != "FI":
            continue
        if h["pattern"] != "fi_sidosyksikko" and re.search(patterns[h["pattern"]], (m[1] or "").lower()):
            continue  # the provider is the buyer
        cand[h["tender_id"]].add(h["pattern"])
    missing = [t for t in CURRENT_PROVIDER_REPLACED if t not in cand]
    fi_tenders = con.execute(f"SELECT count(DISTINCT tender_id) FROM '{NOTICES}' WHERE country='FI'").fetchone()[0]
    out = {"fi_tenders_in_viran": fi_tenders, "candidates_reviewed": len(cand),
           "current_provider_replaced": len(CURRENT_PROVIDER_REPLACED),
           "labelled": {t: dict(zip(("provider", "service", "label"), v)) for t, v in CURRENT_PROVIDER_REPLACED.items()},
           "labelled_but_not_in_candidates": missing,
           "candidates": {t: sorted(p) for t, p in sorted(cand.items())}}
    (EV / "viran_review.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print({k: v for k, v in out.items() if k not in ("candidates", "labelled")})


if __name__ == "__main__":
    main()
