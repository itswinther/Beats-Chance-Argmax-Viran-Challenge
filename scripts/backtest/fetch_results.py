"""Fetch lot-result fields for Finnish award notices (TED API, no key, ~1 req/s).

Adds what data/ted/probe/can_*.json lacks for the re-run rule: number of received submissions
(BT-759), winner chosen or not (BT-142), reason no winner (BT-144), procedure type.
Writes evidence/backtest-rerun-2026-11-28/input_can_results.json (the input snapshot of that backtest).
Run: .venv/Scripts/python.exe -I scripts/backtest/fetch_results.py
"""
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts/probe"))
from ted import fetch  # noqa: E402

OUT = ROOT / "evidence/backtest-rerun-2026-11-28/input_can_results.json"
FIELDS = ["publication-number", "publication-date", "procedure-type", "BT-759-LotResult", "BT-760-LotResult",
          "BT-142-LotResult", "BT-144-LotResult"]
Q = "buyer-country=FIN AND notice-type=can-standard AND publication-date>={a} AND publication-date<{b}"


def main():
    rows = []
    for a, b in (("20230101", "20240101"), ("20240101", "20250101"), ("20250101", "20260101"), ("20260101", "20270101")):
        got, total = fetch(Q.format(a=a, b=b), FIELDS, verbose=False)
        print(a, b, len(got), "of", total, flush=True)
        rows += got
    OUT.write_text(json.dumps({"fetched_at": dt.datetime.now().isoformat(timespec="seconds"),
                               "query": Q, "fields": FIELDS, "rows": rows}, ensure_ascii=False), encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT), len(rows))


if __name__ == "__main__":
    main()
