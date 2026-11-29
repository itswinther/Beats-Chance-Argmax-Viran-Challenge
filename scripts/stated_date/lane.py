"""Assemble data/derived/lanes/statedate.json (contract shapes, pipeline/contract.py) for rule pin-stated-date.

Every number is read from evidence/signal-ideas-2026-11-29/pin-stated-date.json (written by scripts/stated_date/run.py,
pre-registered in scripts/stated_date/prereg.json); every case is one of that file's dated cases. Only the rule wording
and the playbook are written here. scripts/backtest/check_all.py checks the lane against the evidence.
Run: .venv/Scripts/python.exe -I scripts/stated_date/lane.py
"""
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/backtest"))
import build_lane  # noqa: E402
from build_lane import BID, REFS, RFI, fi  # noqa: E402
from engine import load  # noqa: E402

EV = "evidence/signal-ideas-2026-11-29/pin-stated-date.json"
LANE = ROOT / "data/derived/lanes/statedate.json"
RULE_ID = "pin-stated-date"
PRIMARY, TRAIN, VARIANT = "stated/121d/2025-26", "stated/121d/2023-24", "pubanchor/121d/2025-26"
FOUND_BY = ("Hand-built: idea from another Viran team's public repo (Foretender), tested under our pre-registered "
            "method (scripts/stated_date/prereg.json, commit 43ec982); stricter control than pin-to-cn (windows only "
            "after the PIN), so lifts are not comparable. Independent review (Sun 13:41): no look-ahead found; against a like-for-like placebo that keeps each PIN "
            "and shuffles only the stated-date offset, 142 vs 113.9 on held-out 2025-26 (1.25x, 0/300 draws), train 1.27x: the stated date "
            "adds real timing on top of the PIN, less than 1.70x suggests. evidence/signal-ideas-2026-11-29/pin-stated-date-review.txt")


def rows(res):
    return {r["id"]: r for r in res["rows"]}


def rule_and_cases():
    res = json.loads((ROOT / EV).read_text(encoding="utf-8"))
    R = rows(res)
    p, t, v = R[PRIMARY], R[TRAIN], R[VARIANT]
    ids = {n["publication-number"]: sorted(n.get("buyer-identifier") or []) for n in load("pin_2023_2026")}
    cases = []
    for c in res["cases"]:
        x, y = dt.date.fromisoformat(c["pin_published"]), dt.date.fromisoformat(c["call_published"])
        bid = ids.get(c["pin"]) or []
        buyer = ", ".join(c["buyer"]) if isinstance(c["buyer"], list) else str(c["buyer"])
        who = f"Same buyer (Y-tunnus {', '.join(bid)})" if bid else "Same buyer"
        same = c["title_similarity"] >= 0.999
        titles = f"same title '{c['call_title']}'" if same else f"similar title: '{c['pin_title']}' and later '{c['call_title']}'"
        reason = (f"{who}, {titles}. The prior information notice of {fi(x)} stated the call would come about "
                  f"{fi(c['stated_call_date'])}; it came on {fi(y)}, {c['call_minus_stated_days']:+d} days from the "
                  f"stated date and {(y - x).days} days after the PIN.")
        case = {
            "case_id": f"statedate-{c['pin']}-{c['call']}",
            "rule_id": RULE_ID,
            "signal": {"date": str(x), "source_type": "ted_prior_information", "source_url": c["pin_url"],
                       "title": f"Prior information notice: '{c['pin_title']}', call expected {fi(c['stated_call_date'])}",
                       "quote": None, "quote_verified": None},
            "tender": {"date": str(y), "notice_ref": f"ted:{c['call']}", "url": c["call_url"], "title": c["call_title"],
                       "buyer": buyer, "buyer_id": bid[0] if bid else None, "value_eur": None,
                       "kind": build_lane.tender_kind(c["call"])},
            "lead_days": (y - x).days,
            "viran_earliest_date": str(x),  # a PIN is itself Viran's sighting (as pin-to-cn)
            "lead_vs_viran_days": 0,
            "link_reason": reason,
            "evidence_path": EV,
        }
        if case["tender"]["kind"] != "call":
            print(f"  drop {case['case_id']}: tender is a {case['tender']['kind']}, not a call")
            continue
        cases.append(case)
    lift = round(p["hits"] / p["control_mean"], 4)
    base = (f"Train 2023-24: {t['hits']}/{t['n']} vs {t['control_mean']} by chance (lift {t['lift']}, max {t['control_max']}, "
            f"{t['draws_ge_hits']}/1000 draws as good). Anchored at the PIN date instead (same signals, same 121-day "
            f"window): held-out {v['hits']}/{v['n']} vs {v['control_mean']}, {v['draws_ge_hits']}/1000 draws as good: "
            f"no better than chance. The timing is in the stated date.")
    rule = {
        "rule_id": RULE_ID, "name": "PIN states a call date -> call near that date",
        "trigger_type": "other",
        "upstream_source": "TED prior information notices (eForms BT-127 'estimated date of publication of a contract "
                           "notice', TED field future-notice)",
        "logic": ("IF a buyer's prior information notice states an estimated call date S (BT-127) "
                  "THEN expect its call for tenders from the same buyer (same Y-tunnus, another procedure, title-stem "
                  "Jaccard >= 0.5, published after the PIN) WITHIN S - 60 .. S + 60 days"),
        "status": "backtested",
        "backtest": {"population": (f"FI TED PINs 2023-01..2026-11 with a real eForms title, first per buyer + title, "
                                    f"stating a call date S with S >= PIN + 61 d and S + 60 d <= 27.11.2026: "
                                    f"{res['signal_set']} signals. Held-out = PINs of 2025-26 (shown); train = 2023-24. "
                                    f"Control: the same PINs, the window centred on a random date after the PIN "
                                    f"(1000 seeded draws)."),
                     "n": p["n"], "hits": p["hits"], "control_mean": p["control_mean"], "lift": lift,
                     "window": "S - 60 .. S + 60 days around the call date the PIN states",
                     "median_lead_days": p["median_lead_days"], "evidence_path": EV, "base_rate": base,
                     "control_max": p["control_max"], "control_draws": p.get("control_draws")},
        "playbook": [RFI, REFS, BID],
        "case_ids": [c["case_id"] for c in cases],
        "found_by": FOUND_BY,
        "beats_chance": bool(lift >= 1.5 and p["hits"] > p["control_max"]),
    }
    return rule, cases


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rule, cases = rule_and_cases()
    LANE.write_text(json.dumps({"rules": [rule], "cases": cases}, ensure_ascii=False, indent=1), encoding="utf-8")
    b = rule["backtest"]
    print(f"wrote {LANE.relative_to(ROOT)}: 1 rule, {len(cases)} cases; {b['hits']}/{b['n']} vs {b['control_mean']} "
          f"lift {b['lift']} max {b['control_max']} beats {rule['beats_chance']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
