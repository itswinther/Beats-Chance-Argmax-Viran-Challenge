"""Write the mock data set in site/mock/ (brief section 10, "Mock data plan"). Deterministic: no randomness.

  3 rules   pin-to-cn (beats chance), retender-title (weak), inhouse-provider-privatised (not backtested),
            copied from data/derived/rules.json
  12 cases  8 expiry cases from evidence/backtest-title-2026-11-28/cases.json (incl. Stara 533050-2025 -> 267626-2026
            and 482872-2024 -> 248010-2025), the 3 pin-to-cn cases and Kauniainen payroll from data/derived/cases.json
  40 flags  from data/derived/flags.json (pipeline/flags.py): retender-title:546591-2026 + 29 expiry + 10 pin-to-cn,
            past_case_ids recomputed against the mock cases
  60 checks 50 covered (every mock case + 38 more expiry hits from the title backtest), 10 uncovered from
            data/derived/checks.json (Viran's set; 5 of them with a PIN before the call)
All records are real notices with real dates; only the selection is fixed.
Run: .venv/Scripts/python.exe -I site/mock/make_mock.py   then   .venv/Scripts/python.exe -I pipeline/check_cases.py --dir site/mock
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
DER = ROOT / "data/derived"
TITLE_EV = "evidence/backtest-title-2026-11-28/cases.json"
STARA = {"533050-2025", "482872-2024"}
MOCK_RULES = ["pin-to-cn", "retender-title", "inhouse-provider-privatised"]
TODAY = "2026-11-28"


def stems(t):
    words = re.findall(r"[^\W\d_]+", t.lower())
    stop = {"hankin", "puitej", "kilpai", "sopimu", "osa", "lot", "ja", "och", "and", "the", "for", "of",
            "upphan", "ramavt", "procur", "framew", "dps", "dynaam", "hankki", "tarjou", "ilmoit"}
    return {w[:6] for w in words if len(w) >= 3 and w[:6] not in stop}


def jacc(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def load(p):
    return json.loads((ROOT / p).read_text(encoding="utf-8"))


def stride(xs, k):
    if len(xs) <= k:
        return list(xs)
    step = len(xs) / k
    return [xs[int(i * step)] for i in range(k)]


def title_case(e):
    s, t = e["signal"], e["tender"]
    x, y = dt.date.fromisoformat(s["published"]), dt.date.fromisoformat(t["published"])
    return {
        "case_id": f"retender-{s['notice']}-{t['notice']}", "rule_id": "retender-title",
        "signal": {"date": s["published"], "source_type": "ted_award_notice", "source_url": s["url"],
                   "title": f"Award notice: '{s['title']}', contract ends {s['predicted_end']}",
                   "quote": None, "quote_verified": None},
        "tender": {"date": t["published"], "notice_ref": f"ted:{t['notice']}", "url": t["url"], "title": t["title"],
                   "buyer": e["buyer"][0], "buyer_id": e["buyer_id"][0], "value_eur": None},
        "lead_days": (y - x).days, "viran_earliest_date": e["viran_earliest"],
        "lead_vs_viran_days": e["lead_vs_viran_days"],
        "link_reason": (f"same buyer Y-tunnus {e['buyer_id'][0]}; title-stem similarity {e['title_similarity']:.2f}; "
                        f"call published {e['cn_minus_predicted_end_days']} days from the stated contract end "
                        f"{s['predicted_end']}"),
        "evidence_path": TITLE_EV,
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    real_rules = {r["rule_id"]: r for r in load("data/derived/rules.json")["rules"]}
    real_cases = {c["case_id"]: c for c in load("data/derived/cases.json")["cases"]}
    title_ev = sorted(load(TITLE_EV), key=lambda e: (-e["signal_lead_days"], e["signal"]["notice"]))
    real_checks = {c["ref"]: c for c in load("data/derived/checks.json")["checks"]}

    # cases
    stara = [e for e in title_ev if e["signal"]["notice"] in STARA]
    others = [e for e in title_ev if e["signal"]["notice"] not in STARA]
    picked = stara + stride(others, 6)
    cases = [title_case(e) for e in picked]
    cases += [real_cases[k] for k in ("pin-1255-2025-819062-2025", "pin-596201-2023-520453-2024",
                                      "pin-204124-2024-139099-2025", "inhouse-kauniainen-payroll")]
    case_ids = {c["case_id"] for c in cases}

    # rules
    rules = []
    for rid in MOCK_RULES:
        r = dict(real_rules[rid])
        b = r.get("backtest")
        r["beats_chance"] = (bool(b["lift"] >= 1.5 and b.get("control_max") is not None and b["hits"] > b["control_max"])
                             if b else None)
        r["case_ids"] = [c["case_id"] for c in cases if c["rule_id"] == rid]
        rules.append(r)
    assert all(c["rule_id"] in MOCK_RULES for c in cases), "mock case outside the 3 mock rules"

    # flags
    flags = load("data/derived/flags.json")["flags"]
    hero = [f for f in flags if f["flag_id"] == "retender-title:546591-2026"]
    exp = [f for f in flags if f["rule_id"] == "retender-title" and f not in hero and f["expected_date"] <= "2027-11-28"]
    pin = [f for f in flags if f["rule_id"] == "pin-to-cn"]
    mflags = hero + stride(exp, 29) + stride(pin, 10)
    for f in mflags:
        st = stems(f["what"])
        f["past_case_ids"] = [c["case_id"] for c in sorted(cases, key=lambda c: c["tender"]["date"])
                              if c["tender"].get("buyer_id") == f["buyer_id"] and jacc(st, stems(c["tender"]["title"])) >= 0.5
                              and c["tender"]["date"] < TODAY]
        f["computed_at"] = TODAY
    mflags.sort(key=lambda f: (f["expected_date"], f["flag_id"]))

    # checks
    def check_from(ref, tender_date, buyer, buyer_id, title, url, signals):
        rc = real_checks.get(ref)
        y = dt.date.fromisoformat(tender_date)
        vf = rc["viran_first"] if rc and rc["viran_first"] else {"date": tender_date, "notice_ref": f"ted:FI:{ref}", "kind": "call"}
        sigs = sorted(signals, key=lambda s: s["date"])
        return {"ref": ref, "aliases": rc["aliases"] if rc else [f"ted:FI:{ref}"],
                "tender_date": rc["tender_date"] if rc else tender_date,
                "buyer": buyer, "buyer_id": buyer_id, "title": title, "url": url,
                "in_viran_set": bool(rc and rc["in_viran_set"]), "viran_first": vf, "signals": sigs, "covered": True,
                "reason_if_not": "",
                "lead_vs_viran_days": (dt.date.fromisoformat(vf["date"]) - dt.date.fromisoformat(sigs[0]["date"])).days}

    checks, done = [], set()
    for c in cases:
        ref = c["tender"]["notice_ref"].split(":")[-1]
        rc = real_checks.get(ref)
        y = rc["tender_date"] if rc else c["tender"]["date"]
        x = c["signal"]["date"]
        s = {"rule_id": c["rule_id"], "date": x, "source_url": c["signal"]["source_url"], "title": c["signal"]["title"],
             "quote": c["signal"].get("quote") if c["signal"].get("quote_verified") else None,
             "quote_verified": True if c["signal"].get("quote_verified") else None,
             "lead_days": (dt.date.fromisoformat(y) - dt.date.fromisoformat(x)).days, "case_id": c["case_id"]}
        checks.append(check_from(ref, y, c["tender"]["buyer"], c["tender"]["buyer_id"], c["tender"]["title"],
                                 c["tender"]["url"], [s]))
        done.add(ref)
    for e in stride([e for e in title_ev if e["tender"]["notice"] not in done], 50 - len(checks)):
        ref, s = e["tender"]["notice"], e["signal"]
        rc = real_checks.get(ref)
        y = rc["tender_date"] if rc else e["tender"]["published"]
        sig = {"rule_id": "retender-title", "date": s["published"], "source_url": s["url"],
               "title": f"Award notice {s['notice']}: '{s['title']}', contract ends {s['predicted_end']}",
               "quote": None, "quote_verified": None,
               "lead_days": (dt.date.fromisoformat(y) - dt.date.fromisoformat(s["published"])).days, "case_id": None}
        checks.append(check_from(ref, y, e["buyer"][0], e["buyer_id"][0], e["tender"]["title"], e["tender"]["url"], [sig]))
        done.add(ref)
    unc = sorted((c for c in real_checks.values() if c["in_viran_set"] and not c["covered"]
                  and not c["reason_if_not"].startswith("Viran's set has no call")), key=lambda c: c["ref"])
    with_pin = [c for c in unc if c["viran_first"] and c["viran_first"]["kind"] == "PIN"
                and c["viran_first"]["date"] < c["tender_date"]]
    no_pin = [c for c in unc if c not in with_pin]
    checks += stride(with_pin, 5) + stride(no_pin, 5)
    checks.sort(key=lambda c: c["ref"])

    real_seg = load("data/derived/segments.json")
    seg = {"segments": real_seg["segments"],
           "flags": {f["flag_id"]: real_seg["flags"].get(f["flag_id"], []) for f in mflags},
           "cases": {c["case_id"]: real_seg["cases"].get(c["case_id"], []) for c in cases}}
    (HERE / "segments.json").write_text(json.dumps(seg, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, key, val in (("rules", "rules", rules), ("cases", "cases", cases), ("flags", "flags", mflags),
                           ("checks", "checks", checks)):
        (HERE / f"{name}.json").write_text(json.dumps({key: val}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"mock: {len(rules)} rules, {len(cases)} cases, {len(mflags)} flags, {len(checks)} checks "
          f"({sum(not c['covered'] for c in checks)} uncovered, "
          f"{sum(1 for c in checks if c['viran_first'] and c['viran_first']['date'] < c['tender_date'])} with viran_first before the call)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
