"""Page data for site/build.py (logic lane): load, validate, merge CRM state, compute summary.json.

  load(src) -> {"rules", "cases", "flags", "checks", "checks_index", "summary"}

  - Validates src with pipeline/check_cases.py --dir src; raises SystemExit with its reasons if invalid
    (the page is never built from invalid data, brief 6.0 Error state).
  - Merges src/crm_log.json (written by site/serve.py) into flags[].crm: the latest push result per flag.
  - Splits checks for the 8 MB page: full TenderCheck objects for every tender in Viran's set, every covered
    tender and every tender with an earlier PIN; the TED-only calls that no rule covers and that have no
    earlier PIN go to `checks_index` (compact rows, same meaning):
        {"fields": ["ref", "tender_date", "buyer", "title", "reason"], "buyers": [[buyer, buyer_id], ...],
         "reasons": [str], "rows": [[ref, tender_date, buyer_index, title, reason_index], ...]}
    Each row is the TenderCheck {ref, aliases: [], tender_date, buyer, buyer_id (from buyers[buyer_index]), title,
    url: https://ted.europa.eu/en/notice/-/detail/<ref>, in_viran_set: false, viran_first: null, signals: [],
    covered: false, reason_if_not: reasons[reason_index], lead_vs_viran_days: null}.
  - Writes src/summary.json (first-screen numbers, brief 6) and, for data/derived, the evidence file
    evidence/coverage-<today>-summary.json that the headline numbers link to.

Run alone: .venv/Scripts/python.exe -I site/data.py [--mock | --dir DIR]  (prints the summary)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import subprocess
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
DERIVED = ROOT / "data/derived"
ACT_NOW_DAYS = 14
HERO_KAUNIAINEN = "385220-2026"
HERO_STARA = "267626-2026"
TED_URL = "https://ted.europa.eu/en/notice/-/detail/"


def _read(src: Path, name: str, key: str) -> list:
    p = src / name
    return json.loads(p.read_text(encoding="utf-8")).get(key, []) if p.exists() else []


def validate(src: Path) -> None:
    r = subprocess.run([sys.executable, "-I", str(ROOT / "pipeline/check_cases.py"), "--dir", str(src)],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise SystemExit("data does not pass pipeline/check_cases.py, page not written:\n" + r.stdout + r.stderr)


def crm_states(src: Path) -> dict:
    """flag_id -> CrmState dict from the latest pushed/failed/queued entry of src/crm_log.json."""
    p = src / "crm_log.json"
    if not p.exists():
        return {}
    out = {}
    for e in json.loads(p.read_text(encoding="utf-8")).get("entries", []):
        if e.get("result") in ("pushed", "failed", "queued"):
            out[e["flag_id"]] = {"status": e["result"], "stage": e.get("stage"), "deal_url": e.get("deal_url"),
                                 "error": e.get("error"), "pushed_at": e.get("time")}
    return out


def split_checks(checks: list[dict]):
    full, rows, reasons, ri, buyers, bi = [], [], [], {}, [], {}
    for c in checks:
        compact = (not c["in_viran_set"] and not c["covered"] and c["viran_first"] is None and not c["aliases"]
                   and c["url"] == TED_URL + c["ref"] and c["lead_vs_viran_days"] is None)
        if not compact:
            full.append(c)
            continue
        r, b = c["reason_if_not"], (c["buyer"], c["buyer_id"])
        if r not in ri:
            ri[r] = len(reasons)
            reasons.append(r)
        if b not in bi:
            bi[b] = len(buyers)
            buyers.append(list(b))
        rows.append([c["ref"], c["tender_date"], bi[b], c["title"], ri[r]])
    return full, {"fields": ["ref", "tender_date", "buyer", "title", "reason"],
                  "buyers": buyers, "reasons": reasons, "rows": rows}


def next_due(flag: dict, today: dt.date):
    dues = sorted(s["due"] for s in flag.get("playbook", []) if s["due"] >= today.isoformat())
    return dt.date.fromisoformat(dues[0]) if dues else None


def med(xs):
    return round(statistics.median(xs)) if xs else None


def summarize(rules, cases, flags, checks, today: dt.date, src: Path) -> dict:
    leads = [c["lead_days"] for c in cases]
    vs = [c["lead_vs_viran_days"] for c in cases if c.get("lead_vs_viran_days") is not None]

    def within(f, days):
        e, end = dt.date.fromisoformat(f["expected_date"]), dt.date.fromisoformat(f["window_end"])
        return end >= today and today <= e <= today + dt.timedelta(days=days)

    viran = [k for k in checks if k.get("in_viran_set")]
    # Headline honesty (MAIN, Sat ~12:30): the top band counts flags only from rules that beat chance (search-*
    # rules are held-out survivors) plus the in-house rules. All flags stay in Upcoming.
    head_rules = sorted(r["rule_id"] for r in rules if r.get("beats_chance") is True or r["rule_id"].startswith("inhouse"))
    hs_ = set(head_rules)
    hflags = [f for f in flags if f["rule_id"] in hs_]
    due = [next_due(f, today) for f in hflags]
    due_all = [next_due(f, today) for f in flags]
    meta = ROOT / "data/ted/meta.json"
    pq = ROOT / "data/viran/notices.parquet"
    by_ref = {k["ref"]: k for k in checks}
    kau = by_ref.get(HERO_KAUNIAINEN)
    kau_ok = bool(kau and any(s["date"] < kau["tender_date"] and s["source_url"] and s.get("quote_verified") is True
                              for s in kau["signals"]))
    computed = sorted({f.get("computed_at") for f in flags if f.get("computed_at")})
    s = {
        "today": today.isoformat(),
        "n_rules": len(rules),
        "n_beats": sum(1 for r in rules if r.get("beats_chance") is True),
        "n_cases": len(cases),
        "median_lead": med(leads),
        "n_vs": len(vs),
        "median_vs": med(vs),
        "n_flags_90": sum(1 for f in hflags if within(f, 90)),
        "n_due_14": sum(1 for d in due if d and (d - today).days <= ACT_NOW_DAYS),
        "n_flags_365": sum(1 for f in hflags if within(f, 365)),
        "headline_rules": head_rules,
        "headline_rule_definition": "beats_chance true (lift >= 1.5 and hits > control_max) or an in-house rule",
        "n_flags_90_all_rules": sum(1 for f in flags if within(f, 90)),
        "n_due_14_all_rules": sum(1 for d in due_all if d and (d - today).days <= ACT_NOW_DAYS),
        "n_flags_365_all_rules": sum(1 for f in flags if within(f, 365)),
        "n_flags_all_rules": len(flags),
        "k_covered": sum(1 for k in viran if k.get("covered")),
        "n_viran_fi": len(viran),
        "ted_as_of": json.loads(meta.read_text(encoding="utf-8"))["fetched_at"][:10] if meta.exists() else None,
        "viran_as_of": dt.date.fromtimestamp(pq.stat().st_mtime).isoformat() if pq.exists() else None,
        "flags_computed_at": computed[-1] if computed else None,
        # Brief 8: Kauniainen only if its check has a dated signal with a source URL and a verified quote.
        # PARALLAX-QUESTION: Kauniainen's rule (inhouse-provider-privatised) is a candidate, not backtested.
        "hero_seed": HERO_KAUNIAINEN if kau_ok else HERO_STARA,
        "hero_seed_guaranteed": HERO_STARA,
        "beats_chance_rules": [r["rule_id"] for r in rules if r.get("beats_chance") is True],
        "rules_by_status": {st: sum(1 for r in rules if r.get("status") == st) for st in ("backtested", "live", "candidate")},
    }
    ev = {}
    if src.resolve() == DERIVED.resolve():
        sp = f"evidence/coverage-{today.isoformat()}-summary.json"
        for k in ("n_rules", "n_beats", "n_cases", "median_lead", "n_vs", "median_vs"):
            ev[k] = sp
        fp = f"evidence/flags-{(computed[-1] if computed else today.isoformat())}.json"
        if (ROOT / fp).exists():
            for k in ("n_flags_90", "n_due_14", "n_flags_365"):
                ev[k] = fp
        cp = f"evidence/coverage-{(computed[-1] if computed else today.isoformat())}.json"
        for k in ("k_covered", "n_viran_fi"):
            ev[k] = cp if (ROOT / cp).exists() else sp
        s["evidence"] = ev
        detail = {"run_at": dt.datetime.now().isoformat(timespec="seconds"),
                  "command": ".venv/Scripts/python.exe -I site/data.py (called by site/build.py)",
                  "inputs": ["data/derived/rules.json", "data/derived/cases.json", "data/derived/flags.json",
                             "data/derived/checks.json"],
                  "summary": {k: v for k, v in s.items() if k != "evidence"},
                  "definitions": {
                      "median_lead": "median cases[].lead_days (tender date - signal date)",
                      "n_vs / median_vs": "cases with lead_vs_viran_days; median of it",
                      "n_flags_90 / n_flags_365": "headline-rule flags with window_end >= today and today <= expected_date <= today + 90 / 365 d",
                      "n_due_14": f"headline-rule flags whose first playbook step due today or later is due within {ACT_NOW_DAYS} d",
                      "headline rules": "beats_chance true or an in-house rule; *_all_rules counts every flag",
                      "k_covered / n_viran_fi": "checks with in_viran_set and covered / checks with in_viran_set",
                      "n_beats": "rules with beats_chance = true (lift >= 1.5 and hits > control_max)"},
                  "rules": [{"rule_id": r["rule_id"], "status": r.get("status"), "beats_chance": r.get("beats_chance"),
                             "evidence_path": (r.get("backtest") or {}).get("evidence_path")} for r in rules],
                  "cases": [{"case_id": c["case_id"], "rule_id": c["rule_id"], "lead_days": c["lead_days"],
                             "lead_vs_viran_days": c.get("lead_vs_viran_days"), "evidence_path": c["evidence_path"]}
                            for c in cases],
                  "flag_evidence": fp}
        (ROOT / sp).write_text(json.dumps(detail, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        s["evidence"] = {}
    return s


def load(src: Path, today: dt.date | None = None) -> dict:
    src = Path(src)
    validate(src)
    rules, cases = _read(src, "rules.json", "rules"), _read(src, "cases.json", "cases")
    flags, checks = _read(src, "flags.json", "flags"), _read(src, "checks.json", "checks")
    if today is None:
        today = dt.date.today()
    crm = crm_states(src)
    for f in flags:
        if f["flag_id"] in crm:
            f["crm"] = crm[f["flag_id"]]
    summary = summarize(rules, cases, flags, checks, today, src)
    (src / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    full, index = split_checks(checks)
    return {"rules": rules, "cases": cases, "flags": flags, "checks": full, "checks_index": index, "summary": summary}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--dir", default=None)
    a = ap.parse_args()
    src = Path(a.dir).resolve() if a.dir else (SITE / "mock" if a.mock else DERIVED)
    d = load(src)
    sizes = {k: len(json.dumps(d[k], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
             for k in ("rules", "cases", "flags", "checks", "checks_index")}
    print(json.dumps({"summary": d["summary"], "bytes": sizes}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
