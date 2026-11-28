"""Bulk-fetch Finnish TED notices for the probe. Writes out/<name>.json."""
import sys, json, time, pathlib; sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from ted import fetch
OUT = pathlib.Path(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'data', 'ted', 'probe'))
BASE = ["publication-number","publication-date","notice-type","buyer-identifier","buyer-name","classification-cpv","notice-title","procedure-identifier"]
DUR = ["duration-period-value-lot","duration-period-unit-lot","contract-duration-start-date-lot","contract-duration-end-date-lot",
       "contract-duration-period-oth-lot","contract-conclusion-date","winner-decision-date","renewal-maximum-lot","renewal-description-lot",
       "option-description-lot","framework-agreement-lot","previous-notice-id-proc","previous-planning-identifier-lot","buyer-profile","document-url-lot","dispatch-date"]
def slim(n):
    t = n.get("notice-title") or {}
    n["notice-title"] = t.get("eng") or t.get("fin") or next(iter(t.values()), None) if isinstance(t, dict) else t
    b = n.get("buyer-name") or {}
    if isinstance(b, dict): n["buyer-name"] = (b.get("fin") or b.get("eng") or next(iter(b.values()), [None]))
    return n
JOBS = {
 "can_2026": ("buyer-country=FIN AND notice-type=can-standard AND publication-date>=20260101", BASE+DUR),
 "can_2023_2025": ("buyer-country=FIN AND notice-type=can-standard AND publication-date>=20230101 AND publication-date<20260101", BASE+DUR),
 "cn_2023_2026": ("buyer-country=FIN AND notice-type=cn-standard AND publication-date>=20230101", BASE+DUR),
 "cn_2021_2022": ("buyer-country=FIN AND notice-type=cn-standard AND publication-date>=20210101 AND publication-date<20230101", BASE),
 "pin_2023_2026": ("buyer-country=FIN AND notice-type IN (pin-only pin-cfc-standard pin-rtl pin-buyer) AND publication-date>=20230101", BASE+["previous-planning-identifier-lot"]),
}
for name in (sys.argv[1:] or JOBS):
    q, f = JOBS[name]
    if (OUT/f"{name}.json").exists(): print("skip", name); continue
    print(name, file=sys.stderr)
    rows, total = fetch(q, f, verbose=False)
    rows = [slim(r) for r in rows]
    (OUT/f"{name}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(name, len(rows), "of", total, flush=True); time.sleep(1.1)
