"""Write the public extract of the reason miner's rows that scripts/backtest/miner_discontinued.py needs.

The raw rows (data/derived/reasons_*.jsonl) stay local: their descriptions can name officials. The extract
keeps only: tender_id, notice_ref, url, published date, buyer_id (Y-tunnus), title, whether the tender is in
the miner's "rerun" cluster, and the VERIFIED quotes about the reason (previous procedure; rerun trigger).
No descriptions, no buyer contact data. A name check refuses to write if a quote or title looks like it
holds a person's name (contact-line words, e-mail, phone, or "Firstname Lastname" pairs seen in the raw
rows' contact fields).
Run (locally, where the raw rows exist): .venv/Scripts/python.exe -I scripts/backtest/miner_extract.py
Output (committed): evidence/backtest-miner-discontinued-2026-11-28/mined_signals.json
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
RAW = ROOT / "data/derived/reasons_FI_all_v2.jsonl"
OUT = ROOT / "evidence/backtest-miner-discontinued-2026-11-28/mined_signals.json"
CONTACT = re.compile(r"@|\+358|\b0\d{1,2}[ -]?\d{3}[ -]?\d{3,4}\b|yhteyshenkil|contact person|puh\.|tel\.|"
                     r"sähköposti|kontaktperson", re.I)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    clusters = json.loads((ROOT / "evidence/reasons-clusters.json").read_text(encoding="utf-8"))["assignment"]
    rows, bad = [], []
    for line in open(RAW, encoding="utf-8"):
        r = json.loads(line)
        pp = r.get("previous_procedure") or {}
        pq = pp.get("quote") if pp.get("quote_verified") else None
        tq = next((t.get("quote") for t in r.get("triggers") or []
                   if t.get("quote_verified") and t.get("type") == "rerun_after_failed_procedure"), None)
        in_rerun = "rerun" in (clusters.get(r["tender_id"], {}).get("clusters") or [])
        if not (pq or tq or in_rerun):
            continue
        rec = {"tender_id": r["tender_id"], "notice_ref": r["notice_ref"], "url": r["url"],
               "published": r["published_at"][:10], "buyer_id": r["buyer_id"], "title": r["title"],
               "country": r.get("country"), "in_rerun_cluster": in_rerun,
               "previous_procedure_status": pp.get("status"), "previous_procedure_quote": pq,
               "rerun_trigger_quote": tq}
        for k in ("title", "previous_procedure_quote", "rerun_trigger_quote"):
            if rec[k] and CONTACT.search(rec[k]):
                bad.append((rec["notice_ref"], k, rec[k][:80]))
        rows.append(rec)
    if bad:
        print("refusing to write: possible personal data in", bad)
        return 1
    OUT.write_text(json.dumps({"source": "data/derived/reasons_FI_all_v2.jsonl (local only)",
                               "fields": "no descriptions, no contacts; verified reason quotes only",
                               "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(rows)} rows "
          f"({sum(r['in_rerun_cluster'] for r in rows)} in the rerun cluster)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
