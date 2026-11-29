"""Regenerate the watcher's bundled files from the repo's measured results.

  watcher/rules_bundle.json   only the rules that beat chance (rules.json: beats_chance is True), each with its
                              backtest, the TED watch definition the agent applies, and the lead times of the
                              rule's backtest hits (for the expected date, the same way pipeline/flags.py does it)
  watcher/inhouse_forward.csv the State Treasury in-house register's (buyer, service) pairs planning a tender
                              (the inhouse-law-transition backtest population) plus the 7 transition notices,
                              with Y-tunnus resolved from the TED snapshot where the name is unambiguous

Run from the repo root:  .venv/Scripts/python.exe -I watcher/bundle.py
Reads data/derived/rules.json, pipeline/contract.py, evidence/ (backtest hit files, in-house register) and
data/ted/probe/*.json (buyer names -> Y-tunnus). Nothing else; no network.
"""
from __future__ import annotations

import collections
import csv
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "pipeline"))
from contract import PLAYBOOK_STEPS  # noqa: E402

INHOUSE_EV = ROOT / "evidence/inhouse-2026-11-28"
REGISTER_URL = "https://www.tutkihallintoa.fi/julkiset-hankinnat/poikkeuksellisesti-jatkettavat-sidosyksikkosopimukset/"
# Same map as scripts/inhouse/backtest_register.py CLASS_CPV (the rule's backtest).
CLASS_CPV = {
    "ICT-palvelut (CPV 48, 72)": ("48", "72"), "ICT-tjänster (CPV 48, 72)": ("48", "72"),
    "Taloushallinto (CPV 66, 79)": ("792", "4844", "4845"), "Ekonomiförvaltning (CPV 66, 79)": ("792", "4844", "4845"),
    "Henkilöstöhallinto (CPV 79)": ("79211", "7963", "4845"), "Personalförvaltning (CPV 79)": ("79211", "7963", "4845"),
    "Jätehuolto (CPV 90)": ("905",), "Avfallshantering (CPV 90)": ("905",), "Ruokapalvelut (CPV 55)": ("55", "158"),
    "Pesulapalvelut (CPV 98)": ("9831",), "Kiinteistö- ja toimitilapalvelut (CPV 70, 71)": ("70", "5070", "5071"),
    "Siivous- ja puhtauspalvelut (CPV 90)": ("909",), "Logistiikka ja kuljetus (CPV 60, 63)": ("60", "63"),
    "Laboratorio- ja kuvantamispalvelut (CPV 71, 85)": ("851", "7190"),
}
TENDER = ("Kilpailutus", "Konkurrensutsättning")
CALL_TYPES = ["cn-standard", "cn-social"]
PIN_TYPES = ["pin-only", "pin-cfc-standard", "pin-rtl", "pin-buyer"]  # data/ted/probe pin_2023_2026 query
RERUN_PROC = ["open", "restricted", "neg-w-call", "comp-dial"]          # scripts/backtest/rerun.py PROC_TYPES
KESK = ["keskeytysilmoitus", "keskeytetty", "keskeytys"]


def rd(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def leads_rerun():
    rows = rd(ROOT / "evidence/backtest-rerun-2026-11-28/cases.json")
    return [r["signal_lead_days"] for r in rows if r.get("row") == "failed/60d/all" and r.get("signal_lead_days") is not None]


def leads_pin():
    return [r["signal_lead_days"] for r in rd(ROOT / "evidence/backtest-pin-to-cn-2026-11-28/cases.json")
            if r.get("signal_lead_days") is not None]


def leads_miner():
    return [r["signal_lead_days"] for r in rd(ROOT / "evidence/backtest-miner-discontinued-2026-11-28/cases.json")
            if r.get("kind") == "backtest hit" and r.get("signal_lead_days") is not None]


def watch_specs(rules: dict) -> dict:
    """rule_id -> what the agent looks for in new TED notices. Mirrors the backtest definitions named in `defined_in`."""
    specs = {
        "rerun-failed": {
            "signal": {"notice_types": ["can-standard"], "procedure_types": RERUN_PROC, "lot_result": "clos-nw",
                       "or_title_starts": KESK[:2]},
            "window": [1, 60], "anchor": "publication",
            "target": {"notice_types": CALL_TYPES, "title_sim_min": 0.5, "other_procedure": True},
            "leads": leads_rerun(), "kind": "rerun",
            "backtest_signals": ["2023-10-01", "2026-09-30", "population: FI eForms award notices 2023-10..2026-09"],
            "defined_in": "scripts/backtest/rerun.py (classify, load_signals); pipeline/flags.py rerun-failed",
            "in_words": "a TED award notice where a lot closed with no winner (BT-142 = clos-nw), or titled "
                        "'Keskeytysilmoitus' / 'Keskeytetty'",
        },
        "miner-rerun": {
            "signal": {"notice_types": "any", "title_starts": KESK},
            "window": [1, 183], "anchor": "publication",
            "target": {"notice_types": CALL_TYPES, "title_sim_min": 0.5, "other_procedure": True},
            "leads": leads_miner(), "kind": "cancellation",
            "backtest_signals": ["2023-10-01", "2026-05-28", "population: cancellation notices published 2023-10-01..2026-05-28"],
            "defined_in": "scripts/backtest/miner_discontinued.py; pipeline/flags.py cancellation_flags",
            "in_words": "a TED notice titled 'Keskeytysilmoitus' / 'Keskeytetty' / 'Keskeytys' (cancellation). "
                        "Hilma cancellations are not on TED, so the agent sees only the TED share of this rule",
        },
        "pin-to-cn": {
            "signal": {"notice_types": PIN_TYPES + ["pmc"]},
            "window": [1, 365], "anchor": "publication",
            "target": {"notice_types": CALL_TYPES, "title_sim_min": 0.5, "other_procedure": False},
            "leads": leads_pin(), "kind": "pin",
            "backtest_signals": ["2023-10-01", "2025-11-30", "population: FI PINs and market consultations 2023-10..2025-11"],
            "defined_in": "scripts/backtest/pin_to_cn.py; pipeline/flags.py pin-to-cn",
            "in_words": "a TED prior information notice or market consultation (pin-only, pin-rtl, pmc, ...)",
        },
        "pin-stated-date": {
            "signal": {"notice_types": PIN_TYPES, "stated_min_ahead": 61},
            "window": [-60, 60], "anchor": "stated date",
            "target": {"notice_types": CALL_TYPES, "title_sim_min": 0.5, "other_procedure": True},
            "leads": [], "kind": "pin",
            "backtest_signals": ["2023-01-01", "2026-11-27", "population: FI PINs 2023-01..2026-11 stating a call date "
                                 "S >= PIN + 61 d with S + 60 d <= 2026-11-27 (held-out = 2025-26)"],
            "defined_in": "scripts/stated_date/prereg.json, scripts/stated_date/run.py; pipeline/flags.py stated_flags",
            "in_words": "a TED prior information notice that states an estimated call date (BT-127, future-notice) "
                        "at least 61 days after the PIN",
        },
        "inhouse-law-transition": {
            "signal": {"notice_types": CALL_TYPES + PIN_TYPES + ["pmc", "veat"], "buyer_list": "inhouse_forward.csv"},
            "window": None, "anchor": "register target date (law: 30.6.2027 at the latest unless on the register)",
            "target": {"notice_types": CALL_TYPES, "cpv_prefix": "the pair's service class"},
            "leads": [], "kind": "register",
            "backtest_signals": ["2026-10-01", "2026-11-28", "window: TED call/PIN 2026-10-01..2026-11-28 (register filed 2026-06..09)"],
            "defined_in": "scripts/inhouse/backtest_register.py (name_keys, CLASS_CPV); pipeline/flags.py inhouse_flags",
            "in_words": "a new TED call, PIN, market consultation or VEAT by a buyer on the State Treasury in-house "
                        "register (planning a tender) in that service's CPV",
        },
    }
    ft = rd(ROOT / "evidence/rule-search-2026-11-28/final_test.json")
    fc = rd(ROOT / "evidence/rule-search-2026-11-28/final_cases.json")
    by_name = {r["name"][:60]: rid for rid, r in rules.items() if rid.startswith("search-")}
    for fin in ft["finalists"]:
        rid = by_name.get(fin["name"][:60])
        if not rid or not fin.get("survives"):
            continue
        rule = fin["rule"]
        assert rule["signal"]["kind"] == "pin" and rule["anchor"] == "publication", rid
        specs[rid] = {
            "signal": {"notice_types": PIN_TYPES, "cpv_prefix": rule["signal"]["cpv_prefix"]},
            "window": rule["window"], "anchor": "publication",
            "target": {"notice_types": CALL_TYPES, "title_sim_min": rule["target"]["title_sim_min"],
                       "same_cpv_digits": rule["target"]["same_cpv_digits"], "other_procedure": False},
            "leads": [h["offset_vs_predicted_days"] for h in fc.get(fin["id"], [])], "kind": "pin",
            "backtest_signals": ["2025-01-01", "2025-11-27", "held-out test: PINs 2025-26 whose +365 d window is "
                                 "observable (calls to 2026-11-27)"],
            "defined_in": f"evidence/rule-search-2026-11-28/final_test.json ({fin['id']}); scripts/search/rulelang.py",
            "in_words": "a TED prior information notice with any CPV starting " + "/".join(rule["signal"]["cpv_prefix"]),
        }
    return specs


def build_rules():
    rules = {r["rule_id"]: r for r in rd(ROOT / "data/derived/rules.json")["rules"]}
    specs = watch_specs(rules)
    keep = [r for r in rules.values() if r.get("beats_chance") is True]
    out = []
    for r in keep:
        b = r.get("backtest") or {}
        out.append({
            "rule_id": r["rule_id"], "name": r["name"], "logic": r["logic"], "upstream_source": r["upstream_source"],
            "found_by": r.get("found_by", ""), "playbook": r.get("playbook", []), "case_ids": r.get("case_ids", []),
            "backtest": {k: b.get(k) for k in ("population", "n", "hits", "control_mean", "control_max", "lift", "window",
                                               "median_lead_days", "evidence_path", "base_rate")},
            "watch": specs.get(r["rule_id"]),
        })
    not_applied = sorted(({"rule_id": r["rule_id"], "name": r["name"],
                           "lift": (r.get("backtest") or {}).get("lift"),
                           "why": "no backtest yet" if not r.get("backtest") else "does not beat chance"}
                          for r in rules.values() if r.get("beats_chance") is not True), key=lambda x: x["rule_id"])
    return out, not_applied


# ---- in-house register: same name matching as scripts/inhouse/backtest_register.py ----

def name_keys(name: str):
    n = re.sub(r"[^\wåäö\- ]", " ", name.lower()).split()
    if len(n) == 1:
        b = n[0]
        forms = {b, b + "n"}
        if b.endswith("nen"):
            forms |= {b[:-3] + "sten", b[:-3] + "sen"}
        if b.endswith("e"):
            forms.add(b + "en")
        if b.endswith("i"):
            forms.add(b[:-1] + "en")
        return "token", forms
    full = re.sub(r"\s+(oy|oyj|ab|oy ab|ky)$", "", " ".join(n))
    return "full", {full}


def norm_name(t: str) -> str:
    return " ".join(re.sub(r"[^\wåäö\- ]", " ", (t or "").lower()).split())


def exact_forms(name: str) -> set[str]:
    """Strict names for the Y-tunnus lookup: '<municipality> kaupunki/kunta', or the full name (with/without Oy)."""
    kind, forms = name_keys(name)
    if kind == "token":
        out = set()
        for f in forms:
            out |= {f, f"{f} kaupunki", f"{f} kunta", f"{f} stad", f"{f} kommun"}
        return out
    f = next(iter(forms))
    return {f, f + " oy", f + " oyj", f + " ab", f + " oy ab", f + " ky"}


def ted_name_ids() -> dict[str, collections.Counter]:
    ids = collections.defaultdict(collections.Counter)
    for name in ("cn_2023_2026", "pin_2023_2026", "can_2026", "can_2023_2025"):
        p = ROOT / f"data/ted/probe/{name}.json"
        if not p.exists():
            continue
        for n in rd(p):
            names = n.get("buyer-name") or []
            names = names if isinstance(names, list) else [names]
            bids = n.get("buyer-identifier") or []
            if len(names) == 1 and len(bids) == 1:  # one buyer: name and id belong together
                ids[norm_name(names[0])][bids[0]] += 1
    return ids


def build_inhouse():
    reg = rd(INHOUSE_EV / "register_raw.json")
    called = {}
    for r in csv.DictReader((INHOUSE_EV / "forward_list_all.csv").open(encoding="utf-8")):
        if r["ted_calls_since_2026-06-18"].strip():
            called[(r["buyer"], r["service_class"])] = r["ted_calls_since_2026-06-18"].strip()
    pairs = collections.defaultdict(list)
    for r in reg["rows"]:
        cls = r.get("Palvelu- tai hankintaluokka")
        if cls in CLASS_CPV and r.get("Hankintayksikkö"):
            pairs[(r["Hankintayksikkö"], cls)].append(r)
    tend = {k: v for k, v in pairs.items() if any((x.get("Suunniteltu korvaava ratkaisu") or "") in TENDER for x in v)}
    idx = ted_name_ids()

    def resolve(buyer: str) -> str:
        c = collections.Counter()
        for f in exact_forms(buyer):
            c.update(idx.get(f, {}))
        if not c:
            return ""
        top = c.most_common()
        # unambiguous only: one id, or one id with >= 80 % of the notices
        if len(top) == 1 or top[0][1] >= 0.8 * sum(n for _, n in top):
            return top[0][0]
        return ""

    rows = []
    for (buyer, cls), rs in sorted(tend.items()):
        tr = [x for x in rs if (x.get("Suunniteltu korvaava ratkaisu") or "") in TENDER]
        targets = sorted(x.get("Korvaavan ratkaisun tavoiteaikataulu") or "" for x in tr if x.get("Korvaavan ratkaisun tavoiteaikataulu"))
        vals = [x.get("Sopimuksen arvo (* arvio)") for x in tr]
        rows.append({
            "source": "register", "buyer": buyer, "buyer_id": resolve(buyer), "service_class": cls,
            "cpv_prefixes": ";".join(CLASS_CPV[cls]), "target_date": targets[0][:10] if targets else "",
            "value_eur": f"{sum(float(v) for v in vals if isinstance(v, (int, float))):.0f}",
            "providers": ";".join(sorted({x.get("Sidosyksikkö") or "" for x in tr})), "contracts": len(tr),
            "signal_date": max((x.get("Ilmoitus saapunut") or "")[:10] for x in tr), "signal_url": REGISTER_URL,
            "signal_ref": "", "trigger": "on the in-house register, planned replacement: tender",
            "already_called": called.get((buyer, cls), ""),
        })
    ft = rd(INHOUSE_EV / "ted_fulltext.json")["notices"]
    veat_cpv = {n.get("publication-number"): n.get("classification-cpv") or [] for n in ft}
    veat_bid = {n.get("publication-number"): (n.get("buyer-identifier") or [""])[0] for n in ft}
    for r in csv.DictReader((INHOUSE_EV / "forward_veat_flags.csv").open(encoding="utf-8")):
        # 5-digit CPV prefixes of the transition notice itself (3 digits matched any ICT call: too loose)
        pref = sorted({c[:5] for c in veat_cpv.get(r["ted"], []) if c})
        rows.append({
            "source": "transition", "buyer": r["buyer"], "buyer_id": veat_bid.get(r["ted"]) or resolve(r["buyer"]),
            "service_class": "as the transition notice", "cpv_prefixes": ";".join(pref), "target_date": "2027-06-30",
            "value_eur": "", "providers": "", "contracts": 1, "signal_date": r["published"], "signal_url": r["url"],
            "signal_ref": r["ted"], "trigger": r["trigger"], "already_called": "",
        })
    return rows, len(tend)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    rules, not_applied = build_rules()
    srcs = [ROOT / "data/derived/rules.json", ROOT / "pipeline/contract.py",
            ROOT / "evidence/backtest-rerun-2026-11-28/cases.json", ROOT / "evidence/backtest-pin-to-cn-2026-11-28/cases.json",
            ROOT / "evidence/backtest-miner-discontinued-2026-11-28/cases.json",
            ROOT / "evidence/rule-search-2026-11-28/final_test.json", ROOT / "evidence/rule-search-2026-11-28/final_cases.json"]
    bundle = {
        "bundled_at": dt.datetime.now().isoformat(timespec="seconds"),
        "note": "Generated by watcher/bundle.py. Only rules with beats_chance = true (lift >= 1.5 and hits above the "
                "highest random-date draw). Do not edit by hand.",
        "sources": {str(p.relative_to(ROOT)).replace("\\", "/"): sha(p) for p in srcs},
        "playbook_steps": PLAYBOOK_STEPS,
        "rules": rules,
        "not_applied": not_applied,
    }
    (HERE / "rules_bundle.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=1), encoding="utf-8")
    rows, n_pairs = build_inhouse()
    cols = list(rows[0].keys())
    with (HERE / "inhouse_forward.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    for rid, path, get in (
            ("rerun-failed", "evidence/backtest-rerun-2026-11-28/cases.json", lambda r: r["signal"]["published"]),
            ("pin-to-cn", "evidence/backtest-pin-to-cn-2026-11-28/cases.json", lambda r: r["signal"]["published"])):
        ds = [get(r) for r in rd(ROOT / path) if isinstance(r.get("signal"), dict)]
        a, b = next(r["watch"]["backtest_signals"] for r in rules if r["rule_id"] == rid)[:2]
        assert a <= min(ds) and max(ds) <= b, (rid, min(ds), max(ds), a, b)
        print(f"{rid}: backtest hit signals {min(ds)}..{max(ds)} inside the stated period {a}..{b}")
    unwatched = [r["rule_id"] for r in rules if not r["watch"]]
    print(f"rules_bundle.json: {len(rules)} rules that beat chance ({', '.join(r['rule_id'] for r in rules)}); "
          f"{len(not_applied)} not applied; without a TED watch: {unwatched or 'none'}")
    reg = [r for r in rows if r["source"] == "register"]
    print(f"inhouse_forward.csv: {len(reg)} register pairs planning a tender (backtest population {n_pairs}), "
          f"{sum(1 for r in reg if r['buyer_id'])} with a Y-tunnus; {len(rows) - len(reg)} transition notices")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
