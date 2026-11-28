"""Assemble data/derived/lanes/retender.json (contract shapes, pipeline/contract.py) from backtest evidence.

Every number is read from an evidence/backtest-*/results.json written by a backtest script; every case
from that backtest's cases.json. Only the rule wording, playbooks and which cases to show are written here.
Run: .venv/Scripts/python.exe -I scripts/backtest/build_lane.py
"""
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
LANE = ROOT / "data/derived/lanes/retender.json"
MIN_LIFT_BACKTESTED = 1.10  # below this a rule stays "candidate" (fixed before results were read)

VAR = "evidence/backtest-retender-variants-2026-11-28"
RERUN = "evidence/backtest-rerun-2026-11-28"
PIN = "evidence/backtest-pin-to-cn-2026-11-28"
TITLE = "evidence/backtest-title-2026-11-28"

EXPIRY_PLAYBOOK = [
    "Put the buyer and end date E in the pipeline the day the award notice is published (median 8+ months before the new call).",
    "Read the old award: winner, value, lots, award criteria; this is the baseline your offer must beat.",
    "Around E - 12 months, ask the buyer for a market dialogue or meeting; offer a product demo.",
    "Watch for a PIN or market consultation from the same buyer; answer it so the spec reflects your product.",
    "Prepare references and price before the call; the call comes a median 40 days before E.",
]

RULES = [
    {
        "rule_id": "retender-1m",
        "evidence": VAR, "row": "R5/>=1M/all 2023-25",
        "name": "Contract worth EUR 1M+ ends -> same buyer re-tenders",
        "trigger_type": "contract_expiry",
        "upstream_source": "TED award notices (eForms can-standard): contract end date or start + duration per lot, "
                           "and the notice total value (BT-161)",
        "logic": ("IF an award notice says buyer B's contract C, total value >= EUR 1M, ends on date E "
                  "THEN expect a call for tenders from B (same Y-tunnus) with a similar title (title-stem Jaccard >= 0.5) "
                  "WITHIN E - 270 days .. E + 90 days"),
        "population": ("FI eForms award notices 2023-2025 with a real title, a stated contract end and total value "
                       ">= EUR 1M (BT-161, EUR), deduplicated, whose window falls inside the CN observation "
                       "2023-10-01..2026-11-27. Same lift on 2023-24 and on 2025 awards separately (see evidence). "
                       "The EUR 1M cut was set by the owner before the run, not tuned."),
        "playbook": EXPIRY_PLAYBOOK, "max_cases": 8, "filter": {"variant": "R5/>=1M/all 2023-25"},
    },
    {
        "rule_id": "retender-title",
        "evidence": TITLE, "row": None,
        "name": "Contract end in an award notice -> same buyer re-tenders (all sizes)",
        "trigger_type": "contract_expiry",
        "upstream_source": "TED award notices (eForms can-standard): contract end date or start + duration, per lot",
        "logic": ("IF an award notice says buyer B's contract C ends on date E "
                  "THEN expect a call for tenders from B (same Y-tunnus) with a similar title (title-stem Jaccard >= 0.5) "
                  "WITHIN E - 270 days .. E + 90 days"),
        "population": None,  # from results.json
        "playbook": EXPIRY_PLAYBOOK, "max_cases": 6,
    },
    {
        "rule_id": "rerun-failed",
        "evidence": RERUN, "row": "failed/365d/all",
        "name": "Procedure closed without a winner -> same buyer runs it again",
        "trigger_type": "rerun_after_failed_procedure",
        "upstream_source": "TED award notices (eForms can-standard) where a lot is closed with no winner (BT-142 = clos-nw) "
                           "and the reason (BT-144: no tenders, all rejected, need changed, technical error, ...)",
        "logic": ("IF an award notice says a lot of buyer B's procedure closed with no winner "
                  "THEN expect a call for tenders from B (same Y-tunnus, other procedure) with a similar title "
                  "(title-stem Jaccard >= 0.5) WITHIN 365 days"),
        "population": ("FI eForms award notices 2023-10..2025-11 (open, restricted, negotiated with call, competitive "
                       "dialogue) with a real title where at least one lot closed with no winner. Base rate for normal "
                       "awards (winner, >= 2 tenders) is in the same evidence file. Most re-runs come fast: median 16 d, "
                       "one in three after 30 d."),
        "playbook": [
            "Read the failed procedure's documents now: they are the draft of the re-run spec.",
            "Read the stated reason: no tenders or all rejected means the spec or price cap missed the market; "
            "tell the buyer what would make a valid bid.",
            "Prepare a compliant bid against the old documents; the re-run usually reuses them (median 16 days).",
            "If you did not bid the first time, contact the buyer before the re-run: they need bidders.",
        ],
        "max_cases": 8, "feature": ["841862-2025", "822931-2025", "229268-2024"], "min_lead": 60, "filter": {"rule_class": "failed"},
    },
    {
        "rule_id": "rerun-single-bid",
        "evidence": RERUN, "row": "single-bid/365d/all",
        "name": "Only one tender received -> same buyer runs it again (2023-25 data: no)",
        "trigger_type": "rerun_after_failed_procedure",
        "upstream_source": "TED award notices (eForms can-standard) with a winner and BT-759 received submissions = 1",
        "logic": ("IF an award notice says buyer B received only one tender (and awarded it) "
                  "THEN expect a call for tenders from B with a similar title WITHIN 365 days"),
        "population": ("FI eForms award notices 2023-10..2025-11 (open, restricted, negotiated with call, competitive "
                       "dialogue), winner chosen, a lot with one tender. Before the 2026 single-bid re-run rule, so "
                       "this measures the old regime: no lift. Re-test on 2026 awards when observable."),
        "playbook": ["Single-bid awards mark weak competition: a second supplier is welcome at the next round "
                     "(the old contract's end date, rule retender-1m)."],
        "max_cases": 3, "filter": {"rule_class": "single-bid"},
    },
    {
        "rule_id": "pin-to-cn",
        "evidence": PIN, "row": "pin/365d/all",
        "name": "Prior information notice -> call for tenders (Viran's yardstick)",
        "trigger_type": "other",
        "upstream_source": "TED prior information notices (pin-only, pin-rtl) and market consultations",
        "logic": ("IF buyer B publishes a prior information notice with title t "
                  "THEN expect a call for tenders from B (same Y-tunnus) with a similar title (title-stem Jaccard >= 0.5) "
                  "WITHIN 365 days"),
        "population": ("FI PINs 2023-10..2025-11 with a real eForms title, first per buyer + title. This is the signal "
                       "Viran already watches; its lead time is the yardstick the other rules are compared to."),
        "playbook": ["Answer the market consultation; ask for the planned schedule.",
                     "The call follows a median ~3 months after the PIN: start the bid now."],
        "max_cases": 3,
    },
    {
        "rule_id": "retender-renewals",
        "evidence": VAR, "row": "R3/E+R-own/all 2023-25",
        "name": "Contract end + all renewal options -> re-tender (too few observable)",
        "trigger_type": "contract_expiry",
        "upstream_source": "TED award notices: contract end and renewal-maximum-lot (BT-58), '1+1 vuotta' pattern",
        "logic": ("IF an award notice says buyer B's contract ends on E with up to R renewals "
                  "THEN expect a call for tenders from B with a similar title WITHIN (E + 12 months x R) - 270 .. + 90 days"),
        "population": ("FI eForms award notices 2023-2025 with renewal-maximum-lot > 0 whose extended end E' falls in "
                       "the CN observation window: only 25 of 1,840 such awards are observable yet."),
        "playbook": ["Track both dates: E (options not used) and E' (all options used); ask the buyer which applies."],
        "max_cases": 3, "filter": {"variant": "R3/E+R-own/all 2023-25"},
    },
]


def load_primary(spec):
    res = json.loads((ROOT / spec["evidence"] / "results.json").read_text(encoding="utf-8"))
    if spec["row"] is None:
        p = res["primary"]
        return {**p, "population": res["population"] + f"; n = {p['n']}"}
    r = next(x for x in res["rows"] if x["id"] == spec["row"])
    return {**r, "population": spec["population"]}


def to_case(rule_id, c, evidence_path):
    s, t = c["signal"], c["tender"]
    x, y = dt.date.fromisoformat(s["published"]), dt.date.fromisoformat(t["published"])
    buyer = ", ".join(c["buyer"]) if isinstance(c["buyer"], list) else str(c["buyer"])
    ids = c.get("buyer_id") or []
    end = s.get("predicted_end") or c.get("predicted_end")
    if rule_id.startswith("rerun"):
        why = ", ".join(c.get("reasons") or []) or f"tenders received per lot: {', '.join(c.get('bids') or [])}"
        sig_title = f"Award notice: '{s['title']}' " + ("had a lot closed without a winner (" + why + ")"
                                                         if c.get("rule_class") == "failed" else "had a single tender")
        src = "ted_award_notice"
    elif rule_id == "pin-to-cn":
        sig_title, src = f"Prior information notice: '{s['title']}'", "ted_prior_information"
    else:
        val = f", value EUR {c['value_eur']:,.0f}" if c.get("value_eur") else ""
        sig_title, src = f"Award notice: '{s['title']}', contract ends {end}{val}", "ted_award_notice"
    reason = f"same buyer Y-tunnus {', '.join(ids)}; title-stem similarity {c['title_similarity']:.2f}"
    off = c.get("cn_minus_predicted_end_days")
    if off is not None:
        reason += f"; call published {off:+d} days from the stated contract end {end}"
    if c.get("earliest_similar_pin"):
        reason += f"; Viran's first sighting: PIN {c['earliest_similar_pin']['notice']}"
    viran = c.get("viran_earliest")
    return {
        "case_id": f"{rule_id.split('-')[0]}-{s['notice']}-{t['notice']}",
        "rule_id": rule_id,
        "signal": {"date": str(x), "source_type": src, "source_url": s["url"], "title": sig_title,
                   "quote": None, "quote_verified": None},
        "tender": {"date": str(y), "notice_ref": f"ted:{t['notice']}", "url": t["url"], "title": t["title"],
                   "buyer": buyer, "buyer_id": ids[0] if ids else None, "value_eur": None},
        "lead_days": (y - x).days,
        "viran_earliest_date": viran,
        "lead_vs_viran_days": (dt.date.fromisoformat(viran) - x).days if viran else None,
        "link_reason": reason,
        "evidence_path": evidence_path,
    }


def pick(cases, spec):
    """Featured cases first, then the backtest's own order; one per buyer; optional minimum lead."""
    flt = spec.get("filter") or {}
    cases = [c for c in cases if all(c.get(k) == v for k, v in flt.items())]
    if spec["rule_id"].startswith("retender"):
        # a failed procedure re-run is shown under rerun-failed, not as an expiry case
        failed = {c["signal"]["notice"] for c in json.loads((ROOT / RERUN / "cases.json").read_text(encoding="utf-8"))
                  if c.get("rule_class") == "failed"}
        cases = [c for c in cases if c["signal"]["notice"] not in failed]
    feat = [c for f in spec.get("feature", []) for c in cases if c["signal"]["notice"] == f]
    rest = [c for c in cases if c["signal_lead_days"] >= spec.get("min_lead", 1)]
    out, seen, notices = [], set(), set()
    for c in feat + rest:
        b = tuple(c.get("buyer_id") or [])
        if b in seen or c["signal"]["notice"] in notices:
            continue
        seen.add(b)
        notices.add(c["signal"]["notice"])
        out.append(c)
        if len(out) >= spec["max_cases"]:
            break
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rules, cases, used = [], [], set()
    for spec in RULES:
        p = load_primary(spec)
        all_cases = json.loads((ROOT / spec["evidence"] / "cases.json").read_text(encoding="utf-8"))
        rc = []
        for c in pick(all_cases, spec):
            case = to_case(spec["rule_id"], c, f"{spec['evidence']}/cases.json")
            if case["case_id"] in used:  # same pair proven by two rules: show it once
                continue
            used.add(case["case_id"])
            rc.append(case)
        cases += rc
        lift = round(p["hits"] / p["control_mean"], 4)
        status = "backtested" if lift >= MIN_LIFT_BACKTESTED and p["hits"] >= 10 else "candidate"
        rules.append({
            "rule_id": spec["rule_id"], "name": spec["name"], "trigger_type": spec["trigger_type"],
            "upstream_source": spec["upstream_source"], "logic": spec["logic"], "status": status,
            "backtest": {"population": p["population"], "n": p["n"], "hits": p["hits"],
                         "control_mean": p["control_mean"], "lift": lift,
                         "window": p["window"], "median_lead_days": p["median_lead_days"],
                         "evidence_path": f"{spec['evidence']}/results.json"},
            "playbook": spec["playbook"], "case_ids": [c["case_id"] for c in rc],
        })
    LANE.parent.mkdir(parents=True, exist_ok=True)
    LANE.write_text(json.dumps({"rules": rules, "cases": cases}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {LANE.relative_to(ROOT)}: {len(rules)} rules, {len(cases)} cases")
    for r in rules:
        b = r["backtest"]
        print(f"  {r['rule_id']:<18} {r['status']:<10} {b['hits']}/{b['n']} vs {b['control_mean']} lift {b['lift']:.2f} "
              f"median lead {b['median_lead_days']}  cases {len(r['case_ids'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
