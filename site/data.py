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
HERO_SEED = "757560-2026"      # owner-confirmed demo (docs/PITCH.md): Taivassalo, in-house law, 270 d
HERO_VS_VIRAN = "688870-2026"  # Sastamala: the signal came before the first notice in Viran's data
WATCHER = DERIVED / "watcher_status.json"
REPLAY = "evidence/watcher-replay-2026-11-28.json"  # the watcher's replay of 1.9-27.11.2026 on Maritime (committed)
HERO_STARA = "267626-2026"
HERO_CRM_FLAG = None  # the owner's demo flag for the CRM push; None -> the first proven flag
COVERAGE_FROM = "2024-01-01"
MIN_COVER_LEAD = 30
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


def proven_rule(r: dict) -> bool:
    """Same tiers as pipeline/flags.py tier_of: proven = beats chance only (MAIN, Sat ~13:35)."""
    return r.get("beats_chance") is True


REGISTER = ROOT / "evidence/inhouse-2026-11-28/register_raw.json"


def supplier_segments(src, flags, cases, pset, today, tier, within, next_due, ev_path=None):
    """Supplier lens (owner approved): per CPV segment, the proven and watch flags, their EUR value where known, the
    State Treasury in-house register contracts of that segment and the segment's past dated cases. Reads
    src/segments.json (pipeline/flags.py; site/mock/make_mock.py for mock data). Returns (segments, flag_segments)."""
    sp = src / "segments.json"
    if not sp.exists():
        return None
    sys.path.insert(0, str(ROOT / "pipeline"))
    from flags import CLASS_CPV, segments_of  # noqa: E402
    seg = json.loads(sp.read_text(encoding="utf-8"))
    fseg, cseg = seg["flags"], seg["cases"]
    reg = json.loads(REGISTER.read_text(encoding="utf-8"))["rows"] if REGISTER.exists() else []
    reg_seg = [(r, segments_of(CLASS_CPV.get(r.get("Palvelu- tai hankintaluokka"), ()))) for r in reg]
    out = []
    for sg in seg["segments"]:
        fs = [f for f in flags if sg["id"] in fseg.get(f["flag_id"], [])]
        pr = [f for f in fs if tier(f) == "proven"]
        wa = [f for f in fs if tier(f) == "watch"]
        due = [next_due(f, today) for f in pr]
        rows = [r for r, ss in reg_seg if sg["id"] in ss]
        ahead = sorted(r.get("Korvaavan ratkaisun tavoiteaikataulu") for r in rows
                       if (r.get("Korvaavan ratkaisun tavoiteaikataulu") or "") >= today.isoformat())
        cs = [c for c in cases if sg["id"] in cseg.get(c["case_id"], [])]
        out.append({
            "id": sg["id"], "name": sg["name"], "cpv": sg["cpv"],
            "proven_90": sum(1 for f in pr if within(f, 90)), "proven_365": sum(1 for f in pr if within(f, 365)),
            "proven_due_14": sum(1 for d in due if d and (d - today).days <= ACT_NOW_DAYS),
            "watch_365": sum(1 for f in wa if within(f, 365)),
            "value_eur_proven": round(sum(f["value_eur"] or 0 for f in pr)),
            "value_eur_watch": round(sum(f["value_eur"] or 0 for f in wa)),
            "flags_with_value": sum(1 for f in fs if f.get("value_eur")),
            "inhouse_register": {
                "contracts": len(rows), "value_eur": round(sum(r.get("Sopimuksen arvo (* arvio)") or 0 for r in rows)),
                "planned_tender": sum(1 for r in rows if r.get("Suunniteltu korvaava ratkaisu") in ("Kilpailutus", "Konkurrensutsättning")),
                "nearest_deadline": ahead[0] if ahead else None,
                "source": "evidence/inhouse-2026-11-28/register_raw.json"},
            "cases_proven": [c["case_id"] for c in cs if c["rule_id"] in pset],
            "cases_all": len(cs),
            # shape the UI's supplier-lens picker reads (MAIN, Sat ~15:40)
            "flag_ids": [f["flag_id"] for f in fs],
            "case_ids": [c["case_id"] for c in cs],
            "inhouse_contracts": len(rows),
            "inhouse_value_eur": round(sum(r.get("Sopimuksen arvo (* arvio)") or 0 for r in rows)),
            "inhouse_deadline": ahead[0] if ahead else None,
            "inhouse_evidence": "evidence/inhouse-2026-11-28/register_raw.json",
            "evidence_path": ev_path,
        })
    ids = {f["flag_id"] for f in flags}
    return out, {k: v for k, v in fseg.items() if v and k in ids}


def _ev(path):
    p = ROOT / path
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def funnel(rules: list[dict]) -> dict:
    """Method funnel (docs/PITCH.md 0:20): every number read from an evidence file named next to it."""
    fi_p, intl_p = "evidence/reasons-sample-FI_all_v2.json", "evidence/reasons-sample-INTL11x27_v2.json"
    cl_p, se_p = "evidence/reasons-clusters.json", "evidence/rule-search-2026-11-28/final_test.json"
    var_p = "evidence/backtest-retender-variants-2026-11-28/results.json"
    fi, intl, cl, se, var = _ev(fi_p), _ev(intl_p), _ev(cl_p), _ev(se_p), _ev(var_p)
    out = {"steps": []}
    if fi and intl:
        n, k = fi["tenders"] + intl["tenders"], fi["with_verified_stated_reason"] + intl["with_verified_stated_reason"]
        out["steps"].append({"id": "mined", "label": "tenders whose documents the miner read", "n": n,
                             "fi": fi["tenders"], "intl": intl["tenders"], "evidence": [fi_p, intl_p]})
        out["steps"].append({"id": "stated_reason", "label": "with a verified stated reason (quote found verbatim)",
                             "n": k, "share": round(k / n, 3), "fi": fi["with_verified_stated_reason"],
                             "fi_share": fi["share_with_verified_reason"], "fi_ci95": fi["share_95ci_normal_approx"],
                             "evidence": [fi_p, intl_p]})
    if cl:
        top = sorted(cl["clusters"], key=lambda c: -c["tenders"])[:5]
        out["steps"].append({"id": "clusters", "label": "reason clusters", "n": len(cl["clusters"]),
                             "top": [{"cluster": c["cluster"], "label": c["label"], "tenders": c["tenders"]} for c in top],
                             "evidence": [cl_p]})
    miner = [r for r in rules if r["rule_id"].startswith("miner-")]
    out["steps"].append({"id": "miner_rules", "label": "candidate rules from the miner", "n": len(miner),
                         "backtested": [r["rule_id"] for r in miner if r.get("backtest")],
                         "evidence": ["data/derived/lanes/miner.json"]})
    if se:
        out["steps"].append({"id": "search", "label": "rules proposed by the rule search", "n": se["rules_tried"],
                             "executable": se["rules_valid"], "eligible_on_train": se["rules_eligible_on_train"],
                             "finalists": len(se["finalists"]),
                             "survived_held_out": [f["name"] for f in se["finalists"] if f.get("survives")],
                             "survive_if": se["survive_if"], "evidence": [se_p]})
    bt = [r for r in rules if r.get("backtest")]
    out["steps"].append({"id": "backtested", "label": "rules in the catalogue with a backtest", "n": len(bt),
                         "plus_search_tried": se["rules_tried"] if se else None,
                         "evidence": ["data/derived/rules.json"]})
    beat = [r for r in rules if r.get("beats_chance") is True]
    out["steps"].append({"id": "beat_chance", "label": "rules that beat chance (lift >= 1.5, hits > every draw)",
                         "n": len(beat), "rules": [{"rule_id": r["rule_id"], "name": r["name"],
                                                    "lift": r["backtest"]["lift"],
                                                    "evidence": r["backtest"]["evidence_path"]} for r in beat]})
    fails = []
    if var:
        x = next((y for y in var["rows"] if y["id"] == "R6/>=1M-noround/all 2023-25"), None)
        if x:
            fails.append({"rule_id": "retender-1m", "what": "EUR 1M+ contract ends -> re-tender", "lift": x["lift"],
                          "hits": x["hits"], "n": x["n"], "control_mean": x["control_mean"],
                          "draws_ge_hits": x.get("draws_ge_hits"), "draws": 1000, "evidence": var_p})
    if se:
        for f in se["finalists"]:
            if not f.get("survives") and f["test"].get("lift"):
                fails.append({"rule_id": f["id"], "what": f["name"], "lift": f["test"]["lift"], "hits": f["test"]["hits"],
                              "n": f["test"]["n"], "control_mean": f["test"]["control_mean"],
                              "draws_ge_hits": f["test"].get("draws_ge_hits"), "draws": 1000, "held_out": True,
                              "evidence": se_p})
    out["notable_failures"] = fails
    return out


def replay() -> dict | None:
    """summary.watcher.replay from the committed replay file (MAIN, Sat ~16:30)."""
    d = _ev(REPLAY)
    if not d:
        return None
    sm = d["summary"]
    no = lambda u: (u or "").rstrip("/").split("/")[-1] or None  # noqa: E731
    rules = []
    for rid, r in sm.get("rules", {}).items():
        rules.append({"rule_id": rid, "name": r.get("name"), "flags": r.get("flags"), "hits": r.get("hits"),
                      "missed": r.get("missed"), "open": r.get("open"),
                      "median_lead_days_of_hits": r.get("median_lead_days_of_hits"),
                      "matured": r.get("matured"), "matured_hits": r.get("matured_hits"),
                      "hit_share_of_matured": r.get("hit_share_of_matured"),
                      "hit_share_of_closed": r.get("hit_share_of_closed"),
                      "backtest_hit_share": r.get("backtest_hit_share"),
                      "backtest_chance_share": r.get("backtest_chance_share"),
                      "window": r.get("window"), "overlap": r.get("overlap"),
                      "register_calls": r.get("register_calls")})
    best = [{**h, "signal_notice": no(h.get("signal")), "call_notice": no(h.get("call"))} for h in sm.get("best_hits", [])]
    return {"period": {"from": sm.get("from"), "to": sm.get("to"), "horizon": sm.get("horizon")},
            "publication_days": sm.get("publication_days"), "notices": sm.get("notices"), "flags": sm.get("flags"),
            "rules": rules, "best_hits": best, "source": d.get("source"), "evidence_path": REPLAY}


def guaranteed_seed(pcases, by_ref):
    """Longest-lead proven-rule case whose check is covered, leaving out PIN signals (a PIN is the notice Viran itself
    already sees) and cases that were no earlier than Viran's first notice."""
    for c in sorted(pcases, key=lambda c: (-c["lead_days"], c["case_id"])):
        if c["signal"]["source_type"] == "ted_prior_information" or not (c.get("lead_vs_viran_days") or 0) > 0:
            continue
        ref = c["tender"]["notice_ref"]
        key = ref.split(":")[-1] if ref.startswith("ted:") else ref
        k = by_ref.get(key)
        if k and k["covered"] and any(x.get("case_id") == c["case_id"] for x in k["signals"]):
            return key
    return None


def summarize(rules, cases, flags, checks, today: dt.date, src: Path) -> dict:
    """First-screen numbers (brief 6). Headline = proven rules only (critic findings 1, 2, 3, 5); the all-rules
    numbers are kept as *_all_rules. Upcoming's chips count with the same `within` and `next_due` definitions."""
    proven = sorted(r["rule_id"] for r in rules if proven_rule(r))
    pset = set(proven)
    pcases = [c for c in cases if c["rule_id"] in pset]
    # "vs Viran" only where Viran's data holds a notice earlier than the tender (finding 2)
    vs_cases = [c for c in pcases if c.get("lead_vs_viran_days") is not None and c.get("viran_earliest_date")
                and c["viran_earliest_date"] < c["tender"]["date"]]

    def within(f, days):
        e, end = dt.date.fromisoformat(f["expected_date"]), dt.date.fromisoformat(f["window_end"])
        return end >= today and today <= e <= today + dt.timedelta(days=days)

    def counts(fs):
        due = [next_due(f, today) for f in fs]
        return {"n": len(fs), "n_90": sum(1 for f in fs if within(f, 90)),
                "n_365": sum(1 for f in fs if within(f, 365)),
                "n_due_14": sum(1 for d in due if d and (d - today).days <= ACT_NOW_DAYS)}

    tier = lambda f: f.get("tier") or ("proven" if f["rule_id"] in pset else "watch")  # noqa: E731
    by_tier = {t: counts([f for f in flags if tier(f) == t]) for t in ("proven", "watch")}
    allc = counts(flags)

    # Coverage (finding 5): Viran-set tenders from 2024 on, covered by a proven rule with lead > 30 d.
    viran = [k for k in checks if k.get("in_viran_set")]
    v24 = [k for k in viran if k["tender_date"] >= COVERAGE_FROM]
    cov = [k for k in v24 if any(x["rule_id"] in pset and x["lead_days"] > MIN_COVER_LEAD for x in k["signals"])]

    meta = ROOT / "data/ted/meta.json"
    pq = ROOT / "data/viran/notices.parquet"
    by_ref = {k["ref"]: k for k in checks}
    kau = by_ref.get(HERO_KAUNIAINEN)
    kau_ok = bool(kau and any(x["date"] < kau["tender_date"] and x["source_url"] and x.get("quote_verified") is True
                              for x in kau["signals"]))
    computed = sorted({f.get("computed_at") for f in flags if f.get("computed_at")})
    first_proven = next((f["flag_id"] for f in flags if tier(f) == "proven"), None)
    s = {
        "today": today.isoformat(),
        "n_rules": len(rules),
        "n_beats": sum(1 for r in rules if r.get("beats_chance") is True),
        "proven_rules": proven,
        "proven_rule_definition": "beats_chance true (lift >= 1.5 and hits > control_max)",
        "n_cases": len(pcases),
        "median_lead": med([c["lead_days"] for c in pcases]),
        "n_vs": len(vs_cases),
        "median_vs": med([c["lead_vs_viran_days"] for c in vs_cases]),
        "n_cases_all_rules": len(cases),
        "median_lead_all_rules": med([c["lead_days"] for c in cases]),
        "n_flags_90": by_tier["proven"]["n_90"],
        "n_due_14": by_tier["proven"]["n_due_14"],
        "n_flags_365": by_tier["proven"]["n_365"],
        "flags_by_tier": by_tier,
        "flags_all_tiers": allc,
        "k_covered": len(cov),
        "n_viran_fi": len(v24),
        "coverage_definition": (f"Viran-set Finnish tenders with a call from {COVERAGE_FROM} on, with a signal of a "
                                f"proven rule more than {MIN_COVER_LEAD} days before the call"),
        "coverage_from": COVERAGE_FROM,
        "k_covered_all_rules": sum(1 for k in viran if k.get("covered")),
        "n_viran_fi_all": len(viran),
        "ted_as_of": json.loads(meta.read_text(encoding="utf-8"))["fetched_at"][:10] if meta.exists() else None,
        "viran_as_of": dt.date.fromtimestamp(pq.stat().st_mtime).isoformat() if pq.exists() else None,
        "flags_computed_at": computed[-1] if computed else None,
        # Brief 8: Kauniainen only if its check has a dated signal with a source URL and a verified quote.
        "hero_seed": HERO_SEED if HERO_SEED in by_ref and by_ref[HERO_SEED]["covered"] else (
            HERO_KAUNIAINEN if kau_ok else HERO_STARA),
        "hero_vs_viran": HERO_VS_VIRAN if (by_ref.get(HERO_VS_VIRAN) or {}).get("lead_vs_viran_days") else None,
        # Fallback seed (MAIN, Sat ~15:55): the proven-rule case with the longest lead whose check is covered.
        "hero_seed_guaranteed": guaranteed_seed(pcases, by_ref) or HERO_STARA,
        # The flag the demo pushes to the CRM: the owner sets HERO_CRM_FLAG; null -> the first proven flag.
        "hero_crm_flag": HERO_CRM_FLAG or first_proven,
        "beats_chance_rules": [r["rule_id"] for r in rules if r.get("beats_chance") is True],
        "rules_by_status": {st: sum(1 for r in rules if r.get("status") == st) for st in ("backtested", "live", "candidate")},
    }
    s["funnel"] = funnel(rules)
    if src.resolve() == DERIVED.resolve():
        w = None
        if WATCHER.exists():
            try:
                w = json.loads(WATCHER.read_text(encoding="utf-8"))
            except ValueError:
                w = None
        rp = replay()
        if rp:
            w = {**(w or {}), "replay": rp}
        s["watcher"] = w
    seg = supplier_segments(src, flags, cases, pset, today, tier, within, next_due,
                            f"evidence/coverage-{today.isoformat()}-summary.json" if src.resolve() == DERIVED.resolve() else None)
    if seg:
        s["segments"], s["flag_segments"] = seg
    if src.resolve() == DERIVED.resolve():
        # A8: every headline number links to this file, rewritten on every build, so page and evidence agree.
        sp = f"evidence/coverage-{today.isoformat()}-summary.json"
        s["evidence"] = {k: sp for k in ("n_rules", "n_beats", "n_cases", "median_lead", "n_vs", "median_vs",
                                         "n_flags_90", "n_due_14", "n_flags_365", "k_covered", "n_viran_fi")}
        detail = {"run_at": dt.datetime.now().isoformat(timespec="seconds"),
                  "command": ".venv/Scripts/python.exe -I site/data.py (called by site/build.py on every build)",
                  "inputs": ["data/derived/rules.json", "data/derived/cases.json", "data/derived/flags.json",
                             "data/derived/checks.json"],
                  "summary": {k: v for k, v in s.items() if k != "evidence"},
                  "definitions": {
                      "proven rules": s["proven_rule_definition"],
                      "n_cases / median_lead": "dated cases of proven rules; median of their lead_days",
                      "n_vs / median_vs": ("proven-rule cases where Viran's data holds a notice earlier than the "
                                           "tender (viran_earliest_date < tender.date); median lead_vs_viran_days"),
                      "n_flags_90 / n_flags_365": ("proven-tier flags with window_end >= today and today <= "
                                                   "expected_date <= today + 90 / 365 d (Upcoming's chips count the same)"),
                      "n_due_14": f"proven-tier flags whose first playbook step due today or later is due within {ACT_NOW_DAYS} d",
                      "k_covered / n_viran_fi": s["coverage_definition"],
                      "n_beats": "rules with beats_chance = true (lift >= 1.5 and hits > control_max)",
                      "segments": ("CPV prefix segments (pipeline/flags.py SEGMENTS); a flag belongs to every segment "
                                   "whose prefix one of its signal notice's CPV codes starts with; register rows via "
                                   "their service class; value = sum of value_eur where the notice states it")},
                  "rules": [{"rule_id": r["rule_id"], "status": r.get("status"), "beats_chance": r.get("beats_chance"),
                             "proven": r["rule_id"] in pset,
                             "evidence_path": (r.get("backtest") or {}).get("evidence_path")} for r in rules],
                  "cases_counted": [{"case_id": c["case_id"], "rule_id": c["rule_id"], "lead_days": c["lead_days"],
                                     "lead_vs_viran_days": c.get("lead_vs_viran_days"),
                                     "viran_earliest_date": c.get("viran_earliest_date"),
                                     "counted_vs_viran": c in vs_cases, "evidence_path": c["evidence_path"]}
                                    for c in pcases],
                  "covered_tenders": [{"ref": k["ref"], "tender_date": k["tender_date"],
                                       "signal": next(x for x in k["signals"] if x["rule_id"] in pset
                                                      and x["lead_days"] > MIN_COVER_LEAD)} for k in cov],
                  "flag_files": ["data/derived/flags.json", f"evidence/flags-{computed[-1] if computed else today}.json"]}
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
