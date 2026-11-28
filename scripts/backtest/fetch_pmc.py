"""Fetch Finnish TED market-consultation notices (notice-type pmc) 2023-2026; Viran watches these.

Writes evidence/backtest-pin-to-cn-2026-11-28/input_pmc.json (the input snapshot).
Run: .venv/Scripts/python.exe -I scripts/backtest/fetch_pmc.py
"""
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts/probe"))
from ted import fetch  # noqa: E402

OUT = ROOT / "evidence/backtest-pin-to-cn-2026-11-28/input_pmc.json"
Q = "buyer-country=FIN AND notice-type=pmc AND publication-date>=20230101"
FIELDS = ["publication-number", "publication-date", "notice-type", "buyer-identifier", "buyer-name",
          "classification-cpv", "notice-title", "procedure-identifier"]


def slim(n):
    t = n.get("notice-title") or {}
    if isinstance(t, dict):
        n["notice-title"] = t.get("eng") or t.get("fin") or next(iter(t.values()), None)
    b = n.get("buyer-name") or {}
    if isinstance(b, dict):
        n["buyer-name"] = b.get("fin") or b.get("eng") or next(iter(b.values()), [None])
    return n


def main():
    rows, total = fetch(Q, FIELDS, verbose=False)
    rows = [slim(r) for r in rows]
    OUT.write_text(json.dumps({"fetched_at": dt.datetime.now().isoformat(timespec="seconds"), "query": Q,
                               "fields": FIELDS, "rows": rows}, ensure_ascii=False), encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT), len(rows), "of", total)


if __name__ == "__main__":
    main()
