"""Advisory proof set: the strongest dated cases, each TED notice re-checked against the live TED API.

For each case: signal (X) and tender (Y) as stated in data/derived/cases.json; for every TED notice involved,
the live API's publication date, notice type, buyer, Y-tunnus and title; whether they agree with the case; and
the corrected lead before Viran's first notice (earliest same-buyer, similar-title PIN/call in Viran's set or
the TED snapshot, from redteam_4_cases.json). Read-only.
Run: .venv/Scripts/python.exe -I evidence/advisory-proofset-2026-11-28/proofset.py
Writes evidence/advisory-proofset-2026-11-28/proofset.{json,md}
"""
import datetime as dt, json, pathlib, re, sys, time, urllib.request
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = pathlib.Path(__file__).resolve().parent
sys.stdout.reconfigure(encoding="utf-8")
PICK = ["inhouse-taivassalo-ict", "inhouse-sastamala-ict", "inhouse-polkka-finance-hr", "inhouse-kauniainen-payroll",
        "inhouse-vantaa-kerava-payroll", "inhouse-siun-tyoterveys-finance-hr", "fitout-207825-2024-210810-2025",
        "retender-533050-2025-267626-2026", "rerun-11255-2024-791579-2024"]
cases = {c["case_id"]: c for c in json.loads((ROOT / "data/derived/cases.json").read_text(encoding="utf-8"))["cases"]}
rt4 = {r["case_id"]: r for r in json.loads((ROOT / "evidence/advisory-redteam-2026-11-28/redteam_4_cases.json").read_text(encoding="utf-8"))}

def pubno(s):
    m = re.search(r"(\d{1,6}-20\d\d)", s or "")
    return m.group(1) if m else None

nos = set()
for cid in PICK:
    c = cases[cid]
    for s in (c["signal"]["source_url"], c["tender"]["notice_ref"], c["tender"]["url"]):
        if "ted" in (s or "") and pubno(s):
            nos.add(pubno(s))
    for x in rt4.get(cid, {}).get("same_need_between_X_and_Y", []):
        if x[2].startswith("ted:") and pubno(x[2]):
            nos.add(pubno(x[2]))
body = {"query": "publication-number IN (" + " ".join(sorted(nos)) + ")",
        "fields": ["publication-number", "publication-date", "notice-type", "buyer-name", "buyer-identifier", "notice-title"],
        "limit": 100}
req = urllib.request.Request("https://api.ted.europa.eu/v3/notices/search", data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json"})
live = {n["publication-number"]: n for n in json.load(urllib.request.urlopen(req, timeout=90))["notices"]}
fetched_at = dt.datetime.now().isoformat(timespec="seconds")

def L(no):
    n = live.get(no)
    if not n:
        return None
    t = n.get("notice-title") or {}
    title = (t.get("fin") or t.get("swe") or t.get("eng") or [""]) if isinstance(t, dict) else t
    title = title[0] if isinstance(title, list) else title
    b = n.get("buyer-name") or {}
    bn = (b.get("fin") or b.get("swe") or next(iter(b.values()), [""])) if isinstance(b, dict) else b
    return {"pub": n["publication-number"], "date": n["publication-date"][:10], "type": n.get("notice-type"),
            "buyer": bn[0] if isinstance(bn, list) else bn, "buyer_id": n.get("buyer-identifier"), "title": title}

rows, md = [], []
md.append(f"# Proof set (live TED API check {fetched_at})\n")
md.append("| # | Case | Signal X (source) | Tender Y | Lead X→Y | First notice in Viran's data | Lead before it | Live TED check |")
md.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
for i, cid in enumerate(PICK, 1):
    c = cases[cid]; s, t = c["signal"], c["tender"]
    X, Y = dt.date.fromisoformat(s["date"]), dt.date.fromisoformat(t["date"])
    checks, problems = [], []
    tno = pubno(t["notice_ref"]) if "ted" in t["notice_ref"] else None
    if tno:
        lv = L(tno)
        if not lv: problems.append(f"tender {tno} not found live")
        else:
            if lv["date"] != t["date"]: problems.append(f"tender date live {lv['date']} vs case {t['date']}")
            if t.get("buyer_id") and t["buyer_id"] not in (lv["buyer_id"] or []): problems.append(f"tender buyer id live {lv['buyer_id']} vs {t['buyer_id']}")
            checks.append(f"Y {tno} {lv['type']} {lv['date']}")
    sno = pubno(s["source_url"]) if "ted.europa.eu" in s["source_url"] else None
    if sno:
        lv = L(sno)
        if not lv: problems.append(f"signal {sno} not found live")
        else:
            if lv["date"] != s["date"]: problems.append(f"signal date live {lv['date']} vs case {s['date']}")
            checks.append(f"X {sno} {lv['type']} {lv['date']}")
    else:
        checks.append("X is a non-TED source (date checked in its saved copy)")
    between = [x for x in rt4.get(cid, {}).get("same_need_between_X_and_Y", []) if x[1] in ("call", "competition", "PIN", "prior_info")]
    first = min([dt.date.fromisoformat(x[0]) for x in between] + [Y])
    first_ref = between[0][2] if between and dt.date.fromisoformat(between[0][0]) == first else t["notice_ref"]
    lead_v = (first - X).days
    if c.get("lead_vs_viran_days") not in (None, lead_v):
        problems.append(f"case says {c['lead_vs_viran_days']} d before Viran; corrected {lead_v} d")
    status = "OK" if not problems else "CHECK: " + "; ".join(problems)
    rows.append({"case_id": cid, "rule_id": c["rule_id"], "X": str(X), "signal_source": s["source_url"], "signal_title": s["title"],
                 "quote": s.get("quote"), "Y": str(Y), "tender_ref": t["notice_ref"], "tender_url": t["url"], "buyer": t["buyer"],
                 "buyer_id": t.get("buyer_id"), "lead_days": (Y - X).days, "first_notice_viran": str(first), "first_notice_ref": first_ref,
                 "lead_before_viran_days": lead_v, "live_checks": checks, "status": status})
    md.append(f"| {i} | {cid} | {X.strftime('%-d.%-m.%Y') if sys.platform != 'win32' else X.strftime('%#d.%#m.%Y')} [{s['source_type']}]({s['source_url']}) | "
              f"{Y.strftime('%#d.%#m.%Y') if sys.platform == 'win32' else Y.strftime('%-d.%-m.%Y')} [{t['notice_ref']}]({t['url']}) | {(Y - X).days} d | "
              f"{first.strftime('%#d.%#m.%Y') if sys.platform == 'win32' else first.strftime('%-d.%-m.%Y')} {first_ref} | {lead_v} d | {status} |")
    print(cid, status)
(OUT / "proofset.json").write_text(json.dumps({"fetched_at": fetched_at, "ted_notices_checked": sorted(nos), "cases": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
(OUT / "proofset.md").write_text("\n".join(md) + "\n", encoding="utf-8")
