"""Fetch TED notices for the country-transfer test (Sweden, Spain): the same notice types the Finnish
re-run and PIN -> CN backtests use, with the fields those two rules read.

  SWE  2023-01-01 .. 2026-11-27 (same period as FI)
  ESP  2023-01-01 .. 2026-11-27 (same period as FI)
Fields: the probe BASE fields + previous-notice-id-proc + the lot-result fields of fetch_results.py, in one
pass (FI fetched them in two passes; same TED fields). The contract-duration fields are not used by these
two rules and are not fetched. Sleeps >= 1.5 s between requests (shared ~1 req/s budget).
Writes data/ted/probe_<cc>/<type>_<year>.json (skips files that exist).
Run: .venv/Scripts/python.exe -I scripts/backtest/fetch_countries.py [SWE|ESP ...]
"""
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts/probe"))
from ted import post  # noqa: E402

FIELDS = ["publication-number", "publication-date", "notice-type", "buyer-identifier", "buyer-name",
          "classification-cpv", "notice-title", "procedure-identifier", "previous-notice-id-proc",
          "procedure-type", "BT-759-LotResult", "BT-142-LotResult", "BT-144-LotResult"]
TYPES = {"can": "notice-type=can-standard", "cn": "notice-type=cn-standard",
         "pin": "notice-type IN (pin-only pin-cfc-standard pin-rtl pin-buyer)", "pmc": "notice-type=pmc"}
YEARS = {"SWE": [2023, 2024, 2025, 2026], "ESP": [2023, 2024, 2025, 2026]}
NATIVE = {"SWE": "swe", "ESP": "spa"}
END = "20261128"  # FI OBS_END 2026-11-27 inclusive


def slim(n, lang):
    n.pop("links", None)
    t = n.get("notice-title") or {}
    if isinstance(t, dict):
        n["notice-title"] = t.get("eng") or t.get(lang) or next(iter(t.values()), None)
    b = n.get("buyer-name") or {}
    if isinstance(b, dict):
        n["buyer-name"] = b.get(lang) or b.get("eng") or next(iter(b.values()), [None])
    return n


def fetch(query, lang):
    out, token = [], None
    while True:
        body = {"query": query, "fields": FIELDS, "limit": 250, "paginationMode": "ITERATION"}
        if token:
            body["iterationNextToken"] = token
        res = post(body)
        if "error" in res:
            raise SystemExit(res)
        out += [slim(n, lang) for n in res.get("notices", [])]
        token = res.get("iterationNextToken")
        time.sleep(1.6)
        if not token or not res.get("notices"):
            return out, res.get("totalNoticeCount")


def main():
    for cc in sys.argv[1:] or ["SWE", "ESP"]:
        out = ROOT / f"data/ted/probe_{cc.lower()}"
        out.mkdir(parents=True, exist_ok=True)
        for typ in ("cn", "can", "pin", "pmc"):
            for y in YEARS[cc]:
                f = out / f"{typ}_{y}.json"
                if f.exists():
                    continue
                b = f"{y + 1}0101" if y < 2026 else END
                q = f"buyer-country={cc} AND {TYPES[typ]} AND publication-date>={y}0101 AND publication-date<{b}"
                rows, total = fetch(q, NATIVE[cc])
                f.write_text(json.dumps({"query": q, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                         "rows": rows}, ensure_ascii=False), encoding="utf-8")
                print(cc, typ, y, len(rows), "of", total, time.strftime("%H:%M:%S"), flush=True)


if __name__ == "__main__":
    main()
