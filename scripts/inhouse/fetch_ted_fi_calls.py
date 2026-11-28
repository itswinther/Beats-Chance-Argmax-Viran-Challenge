"""Snapshot every Finnish call for tenders / market consultation on TED, 2023-01-01 .. today.

Used by backtest_register.py (did register buyers tender the registered service after filing,
against random-date windows). Only buyer, date, type and CPV are kept.
Writes evidence/inhouse-2026-11-28/ted_fi_calls_2023_2026.json. ~1 req/s.
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/fetch_ted_fi_calls.py
"""
from __future__ import annotations

import datetime
import json
import pathlib
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "evidence/inhouse-2026-11-28/ted_fi_calls_2023_2026.json"
API = "https://api.ted.europa.eu/v3/notices/search"
FIELDS = ["publication-number", "buyer-name", "publication-date", "notice-type", "classification-cpv"]
TYPES = "(cn-standard cn-social pin-only pmc pin-cfc-standard pin-cfc-social pin-rtl)"


def post(body: dict, tries: int = 6) -> dict:
    data = json.dumps(body).encode()
    for i in range(tries):
        req = urllib.request.Request(API, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < tries - 1:
                time.sleep(5 * (i + 1))
                continue
            raise SystemExit(f"TED HTTP {e.code}: {e.read()[:300]!r}")
    raise SystemExit("TED retries exhausted")


def buyers(v) -> list[str]:
    if isinstance(v, dict):
        v = v.get("fin") or v.get("swe") or next(iter(v.values()), [])
    return v if isinstance(v, list) else [v]


def months():
    d = datetime.date(2023, 1, 1)
    today = datetime.date.today()
    while d <= today:
        nxt = (d.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
        yield d, nxt - datetime.timedelta(days=1)
        d = nxt


def main() -> None:
    # one query per month, page mode: TED's ITERATION mode silently dropped ~6 % of notices here
    # (a per-year query returned 7,572 of 8,213 for 2026); page mode returns all. Totals are recorded.
    rows, totals = {}, {}
    for a, b in months():
        q = (f"buyer-country=FIN AND notice-type IN {TYPES} AND publication-date>={a:%Y%m%d} "
             f"AND publication-date<={b:%Y%m%d} SORT BY publication-date DESC")
        page, got = 1, 0
        while True:
            body = {"query": q, "fields": FIELDS, "limit": 250, "page": page}
            r = post(body)
            for n in r.get("notices", []):
                rows[n["publication-number"]] = {
                    "pub": n["publication-number"], "date": n["publication-date"][:10], "type": n.get("notice-type"),
                    "buyers": buyers(n.get("buyer-name")), "cpv": sorted(set(n.get("classification-cpv") or []))}
                got += 1
            totals[f"{a:%Y-%m}"] = {"total": r.get("totalNoticeCount"), "fetched": got}
            page += 1
            time.sleep(1.1)
            if not r.get("notices") or got >= (r.get("totalNoticeCount") or 0):
                break
        print(a, totals[f"{a:%Y-%m}"])
    OUT.write_text(json.dumps({"fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
                               "query": f"buyer-country=FIN AND notice-type IN {TYPES}, one query per month 2023-01..today",
                               "per_month": totals, "n": len(rows), "notices": list(rows.values())},
                              ensure_ascii=False), encoding="utf-8")
    print("wrote", OUT, len(rows))


if __name__ == "__main__":
    main()
