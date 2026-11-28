"""Fetch extra Finnish TED fields for the re-tender variants (value, contract modifications).

  input_can_values.json : award notices 2023-2026, notice total value (BT-161) and per-lot result value (BT-709/BT-710)
  input_can_modif.json  : contract modification notices (can-modif) 2023-2026 with their new duration / end date
Writes into evidence/backtest-retender-variants-2026-11-28/ (the input snapshot of that backtest).
Run: .venv/Scripts/python.exe -I scripts/backtest/fetch_variants.py
"""
import datetime as dt
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts/probe"))
from ted import fetch  # noqa: E402

EV = ROOT / "evidence/backtest-retender-variants-2026-11-28"
YEARS = (("20230101", "20240101"), ("20240101", "20250101"), ("20250101", "20260101"), ("20260101", "20270101"))
JOBS = {
    "input_can_values": ("buyer-country=FIN AND notice-type=can-standard AND publication-date>={a} AND publication-date<{b}",
                         ["publication-number", "BT-161-NoticeResult", "BT-161-NoticeResult-Currency",
                          "BT-709-LotResult", "BT-709-LotResult-Currency"]),
    "input_can_modif": ("buyer-country=FIN AND notice-type=can-modif AND publication-date>={a} AND publication-date<{b}",
                        ["publication-number", "publication-date", "buyer-identifier", "procedure-identifier",
                         "notice-title", "previous-notice-id-proc", "contract-duration-end-date-lot",
                         "contract-duration-start-date-lot", "duration-period-value-lot", "duration-period-unit-lot",
                         "modification-reason-description", "change-reason-code"]),
}


def main():
    for name in (sys.argv[1:] or JOBS):
        q, fields = JOBS[name]
        rows = []
        for a, b in YEARS:
            got, total = fetch(q.format(a=a, b=b), fields, verbose=False)
            print(name, a, len(got), "of", total, flush=True)
            rows += got
            time.sleep(1.1)
        (EV / f"{name}.json").write_text(json.dumps({"fetched_at": dt.datetime.now().isoformat(timespec="seconds"),
                                                     "query": q, "fields": fields, "rows": rows}, ensure_ascii=False),
                                         encoding="utf-8")
        print("wrote", name, len(rows), flush=True)


if __name__ == "__main__":
    main()
