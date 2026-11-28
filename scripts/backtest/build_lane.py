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
sys.path.insert(0, str(ROOT / "pipeline"))
from contract import PLAYBOOK_STEPS  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts/backtest"))
from engine import METHOD_NOTE, stems, viran_first  # noqa: E402

REQ = "Request the current contract, award decision and comparison table"
ALERT = "Set a Hilma alert on this buyer and check its procurement plan"
PINW = "Watch for the market consultation or PIN and register when it opens"
RFI = "Answer the RFI or comment on the draft documents"
REFS = "Line up references and partners"
BID = "Bid / no-bid when the call is published"
FOUND_TED = ("Hand-built from TED notices, backtested on the TED API snapshot (FI) against a random-date control "
             "(1000 seeded draws). " + METHOD_NOTE)
FORCE_CANDIDATE = {  # status set by hand, with the reason (advisory)
    "rerun-single-bid": "§ 125 duty applies only from 1.10.2026; 2023-25 shows no lift",
    "fitout-new-building": "advisory 12:19: the THEN part does not require the building's name; with that "
                           "requirement the re-test has too few signals (see evidence) - shown as candidate, no hit-rate claim",
    "fitout-small-buyer": "subgroup of fitout-new-building on small n; candidate, no hit-rate claim",
}
LANE = ROOT / "data/derived/lanes/retender.json"
LANES = {"retender": LANE, "fitout": ROOT / "data/derived/lanes/fitout.json"}
MIN_LIFT_BACKTESTED = 1.10  # below this a rule stays "candidate" (fixed before results were read)

VAR = "evidence/backtest-retender-variants-2026-11-28"
RERUN = "evidence/backtest-rerun-2026-11-28"
PIN = "evidence/backtest-pin-to-cn-2026-11-28"
TITLE = "evidence/backtest-title-2026-11-28"
FITOUT = "evidence/backtest-fitout-2026-11-28"


def _row(res, rid):
    return next(x for x in res["rows"] if x["id"] == rid)


def one_m_base(res, r):
    w = _row(res, "R6/>=1M/all 2023-25")
    t = _row(res, "R6/>=1M-noround/test 2025-26")
    return (f"{100*r['hit_rate']:.1f} % vs {100*r['control_rate']:.1f} % at a random date; draws >= hits "
            f"{r['draws_ge_hits']}/{r['control_draws_n']}. With round values kept: {w['hits']}/{w['n']} vs "
            f"{w['control_mean']} (lift {w['lift']:.2f}). Held-out 2025-26 alone: {t['hits']}/{t['n']} vs {t['control_mean']}")


def rerun_base(res, r):
    b = _row(res, "normal/365d/all")
    return (f"{100*r['hit_rate']:.1f} % of failed procedures re-run within 365 d vs {100*b['hit_rate']:.1f} % "
            f"similar calls after a normal award ({b['hits']}/{b['n']}, winner and >= 2 tenders)")


def fitout_base(res, r):
    c2 = r.get("control2_rate_not_after_construction")
    h = _row(res, r["id"] + "/with Hilma")
    lk = _row(res, "public-building/linked/with Hilma")
    return (f"{100*r['hit_rate']:.1f} % after a construction call; same buyers in windows not following a "
            f"construction call {100*(c2 or 0):.1f} %; all FI buyers at a random date "
            f"{100*res['base_rate_all_buyers']:.1f} %; with Viran's Hilma sample as extra targets "
            f"{h['hits']}/{h['n']} vs control {h['control_mean']} (lift {h['lift']:.2f}); requiring the building's "
            f"name in the fit-out title: {lk['hits']}/{lk['n']} vs {lk['control_mean']} (too few signals with real titles)")


def single_base(res, r):
    import json as _j
    y = _j.loads((ROOT / "evidence/backtest-rerun-single-2026-2026-11-28/results.json").read_text(encoding="utf-8"))
    a, b = _row(y, "single/2026"), _row(y, "normal/2026")
    c = _row(y, "single/since 1.10.2026/TED open")
    return (f"2023-25: {100*r['hit_rate']:.1f} % vs {100*_row(res, 'normal/365d/all')['hit_rate']:.1f} % after normal "
            f"awards. 2026 so far (observed to {y['last_observed']}, median window {a['median_window_days']} d): "
            f"single-bid {a['hits']}/{a['n']} vs normal {b['hits']}/{b['n']}; since 1.10.2026 (TED open) "
            f"{c['hits']}/{c['n']}, median window {c['median_window_days']} d: too early to test § 125")


FITOUT_PLAYBOOK = [ALERT, PINW, RFI, REFS, BID]

EXPIRY_PLAYBOOK = [REQ, ALERT, PINW, RFI, REFS, BID]

RULES = [
    {
        "rule_id": "retender-1m",
        "evidence": VAR, "row": "R6/>=1M-noround/all 2023-25", "base_rate_fn": lambda res, r: one_m_base(res, r),
        "name": "Contract worth EUR 1M+ ends -> same buyer re-tenders",
        "trigger_type": "contract_expiry",
        "upstream_source": "TED award notices (eForms can-standard): contract end date or start + duration per lot, "
                           "and the notice total value (BT-161)",
        "logic": ("IF an award notice says buyer B's contract C, total value >= EUR 1M, ends on date E "
                  "THEN expect a call for tenders from B (same Y-tunnus) with a similar title (title-stem Jaccard >= 0.5) "
                  "WITHIN E - 270 days .. E + 90 days"),
        "population": ("FI eForms award notices 2023-2025 with a real title, a stated contract end and total value "
                       ">= EUR 1M (BT-161, EUR), deduplicated; without failed procedures (a lot closed with no winner), "
                       "one-off works (CPV 45* or 'urakka' in the title, unless the buyer had a similar call before), "
                       "discontinuation notices and round placeholder values (exactly EUR 1, 2, 5 or 10 M). Fair "
                       "control: rule and control dates only where the whole window lies after the award and inside the "
                       "CN observation 2023-10-01..2026-11-27. The EUR 1M cut was set before the run."),
        "playbook": EXPIRY_PLAYBOOK, "max_cases": 8, "filter": {"variant": "R6/>=1M-noround/all 2023-25"},
    },
    {
        "rule_id": "retender-title",
        "evidence": VAR, "row": "R6/E/all 2023-25", "filter": {"variant": "R6/E/all 2023-25"},
        "name": "Contract end in an award notice -> re-tender",
        "trigger_type": "contract_expiry",
        "upstream_source": "TED award notices (eForms can-standard): contract end date or start + duration, per lot",
        "logic": ("IF an award notice says buyer B's contract C ends on date E "
                  "THEN expect a call for tenders from B (same Y-tunnus) with a similar title (title-stem Jaccard >= 0.5) "
                  "WITHIN E - 270 days .. E + 90 days"),
        "population": ("FI eForms award notices 2023-2025 with a real title and a stated contract end, deduplicated, "
                       "without failed procedures, one-off works and discontinuation notices (as retender-1m), fair "
                       "control (whole window after the award, inside the CN observation 2023-10-01..2026-11-27). "
                       "The v1 number with the old, handicapped control: evidence/backtest-title-2026-11-28/results.json."),
        "playbook": EXPIRY_PLAYBOOK, "max_cases": 6,
        "extra": [(TITLE, "482872-2024", "248010-2025")],
    },
    {
        "rule_id": "rerun-failed",
        "evidence": RERUN, "row": "failed/60d/all",
        "name": "Discontinued procedure -> re-run within weeks",
        "trigger_type": "rerun_after_failed_procedure",
        "upstream_source": "TED award notices (eForms can-standard) where a lot is closed with no winner (BT-142 = clos-nw) "
                           "and the reason (BT-144: no tenders, all rejected, need changed, technical error, ...)",
        "logic": ("IF an award notice says a lot of buyer B's procedure closed with no winner "
                  "THEN expect the re-run: a call for tenders from B (same Y-tunnus, other procedure) with a similar "
                  "title (title-stem Jaccard >= 0.5) WITHIN 60 days of the award notice"),
        "population": ("FI eForms award notices 2023-10..2026-09 (open, restricted, negotiated with call, competitive "
                       "dialogue) with a real title where at least one lot closed with no winner, or titled "
                       "'Keskeytysilmoitus' / 'Keskeytetty'. The lead is weeks, not months: a warning to watch for the "
                       "re-run call, not a planning signal. The 365-day and 180-day windows are in the same evidence file."),
        "playbook": [ALERT, REQ, REFS, BID],
        "max_cases": 8, "min_lead": 14, "filter": {"rule_class": "failed", "row": "failed/60d/all"},
        "base_rate_fn": rerun_base,
    },
    {
        "rule_id": "rerun-single-bid",
        "evidence": RERUN, "row": "single-bid/365d/all",
        "name": "Single tender received -> re-run (candidate)",
        "trigger_type": "rerun_after_failed_procedure",
        "upstream_source": "TED award notices (eForms can-standard) with a winner and BT-759 received submissions = 1",
        "logic": ("IF an award notice says buyer B received only one tender (and awarded it) "
                  "THEN expect a call for tenders from B with a similar title WITHIN 365 days"),
        "population": ("FI eForms award notices 2023-10..2025-11 (open, restricted, negotiated with call, competitive "
                       "dialogue), winner chosen, a lot with one tender. This measures the regime before the "
                       "hankintalaki § 125 single-bid duty, which applies only from 1.10.2026, to EU-threshold open "
                       "procedures, once, with exceptions: no lift here. Re-test on awards after 1.10.2026."),
        "playbook": [REQ, ALERT], "base_rate_fn": single_base,
        "max_cases": 3, "filter": {"rule_class": "single-bid"},
    },
    {
        "rule_id": "pin-to-cn",
        "evidence": PIN, "row": "pin/365d/all",
        "name": "Prior information notice -> call (Viran's yardstick)",
        "trigger_type": "other",
        "upstream_source": "TED prior information notices (pin-only, pin-rtl) and market consultations (pmc)",
        "logic": ("IF buyer B publishes a prior information notice or market consultation with title t "
                  "THEN expect a call for tenders from B (same Y-tunnus) with a similar title (title-stem Jaccard >= 0.5) "
                  "WITHIN 365 days"),
        "population": ("FI PINs and market consultations (pmc) 2023-10..2025-11 with a real eForms title, first per "
                       "buyer + title. This is the signal "
                       "Viran already watches; its lead time is the yardstick the other rules are compared to."),
        "playbook": [PINW, RFI, REFS, BID],
        "max_cases": 3,
    },
    {
        "rule_id": "retender-renewals",
        "evidence": VAR, "row": "R3/E+R-own/all 2023-25",
        "name": "Contract end + renewal options -> re-tender",
        "trigger_type": "contract_expiry",
        "upstream_source": "TED award notices: contract end and renewal-maximum-lot (BT-58), '1+1 vuotta' pattern",
        "logic": ("IF an award notice says buyer B's contract ends on E with up to R renewals "
                  "THEN expect a call for tenders from B with a similar title WITHIN (E + 12 months x R) - 270 .. + 90 days"),
        "population": ("FI eForms award notices 2023-2025 with renewal-maximum-lot > 0 whose extended end E' falls in "
                       "the CN observation window: only 25 of 1,840 such awards are observable yet."),
        "playbook": [REQ, ALERT, PINW, BID],
        "max_cases": 3, "filter": {"variant": "R3/E+R-own/all 2023-25"},
    },
    {
        "rule_id": "fitout-new-building", "lane": "fitout",
        "evidence": FITOUT, "row": "public-building/all/all buyers", "base_rate_fn": fitout_base,
        "name": "Public building construction -> fit-out calls",
        "trigger_type": "new_building_or_renovation",
        "upstream_source": "TED calls for tenders with a building-construction CPV for public building types "
                           "(45212 leisure/sport/culture, 45214 education/research, 45215 health/social, 45216 emergency)",
        "logic": ("IF buyer B publishes a call for tenders for construction of a public building (CPV 45212*, 45214*, "
                  "45215*, 45216*) THEN expect a call from B (same Y-tunnus) for furniture (391*), kitchen equipment "
                  "(3931*), AV/IT equipment (322*, 323*, 302*), lab instruments (38*) or medical equipment (331*) "
                  "WITHIN 6 - 30 months"),
        "population": ("FI TED calls for tenders 2021-01..2024-05 (the 30-month window is observable only up to then), "
                       "own procurements (<= 3 buyers), repeated construction calls of a buyer within 180 d merged. "
                       "Lift 1.18 on 2021-22 and 1.20 on 2023-24 separately. TED only: fit-out calls below the EU "
                       "threshold are on Hilma and not counted, so the hit rate is a lower bound."),
        "playbook": FITOUT_PLAYBOOK, "max_cases": 4, "min_lead": 182,
        "feature": ["207825-2024", "109657-2024", "342325-2023", "45321-2022"],
    },
    {
        "rule_id": "fitout-small-buyer", "lane": "fitout",
        "evidence": FITOUT, "row": "public-building/all/small buyers", "base_rate_fn": fitout_base,
        "name": "Small buyer builds -> fit-out calls (strongest segment)",
        "trigger_type": "new_building_or_renovation",
        "upstream_source": "TED calls for tenders with a public-building construction CPV (45212, 45214, 45215, 45216) "
                           "from buyers with fewer than 50 own TED calls 2021-26",
        "logic": ("IF a buyer with fewer than 50 own TED calls publishes a call for tenders for construction of a public "
                  "building (CPV 45212*, 45214*, 45215*, 45216*) THEN expect a fit-out call from the same buyer "
                  "(CPV 391*, 3931*, 322*, 323*, 302*, 38*, 331*) WITHIN 6 - 30 months"),
        "population": ("Subset of fitout-new-building: buyers with < 50 own TED calls 2021-26 (split fixed before the "
                       "run). Small n: lift 1.82 on 2021-22 (5/12) and 1.94 on 2023-24 (6/12)."),
        "playbook": FITOUT_PLAYBOOK, "max_cases": 3, "min_lead": 182, "filter": {"small_buyer": True},
        "feature": ["623135-2021"],
    },
]


def load_primary(spec):
    res = json.loads((ROOT / spec["evidence"] / "results.json").read_text(encoding="utf-8"))
    if spec["row"] is None:
        raise ValueError("title_retender.py results are history only (old control); not used by the lane")
    r = next(x for x in res["rows"] if x["id"] == spec["row"])
    base = spec["base_rate_fn"](res, r) if spec.get("base_rate_fn") else None
    return {**r, "population": spec["population"], "base_rate": base}


NO_AWARD = {"no-rece": "no tenders were received", "all-rej": "all tenders were rejected",
            "tch-pr-error": "of a technical or procedural error", "other": "of another reason",
            "chan-need": "the need changed", "one-admis": "only one admissible tender came", "ins-fund": "funds ran short",
            "rev-buyer": "the buyer reviewed its decision", "rev-body": "of a review body decision",
            "no-signed": "the contract was not signed"}


def fi(d):
    d = dt.date.fromisoformat(str(d)[:10])
    return f"{d.day}.{d.month}.{d.year}"


def days(n):
    return f"{n} day" if n == 1 else f"{n} days"


def plain_reason(rule_id, c, x, y, ids, end):
    """Finding 11: one plain sentence a judge can check against the two notices."""
    s, t = c["signal"], c["tender"]
    who = f"Same buyer (Y-tunnus {', '.join(ids)})" if ids else "Same buyer"
    same = (c.get("title_similarity") or 0) >= 0.999
    titles = (f"same title '{t['title']}'" if same else f"similar title: '{s['title']}' and later '{t['title']}'")
    lead = days((y - x).days)
    if rule_id.startswith("rerun"):
        why = [NO_AWARD.get(r, r) for r in (c.get("reasons") or [])]
        what = ("a lot closed without a winner because " + " / ".join(why) if why else "a lot closed without a winner") \
            if c.get("rule_class") == "failed" else "only one tender was received"
        return f"{who}, {titles}. The award notice of {fi(x)} said {what}; the new call came {lead} later."
    if rule_id.startswith("fitout"):
        named = " Both titles name the same building." if c.get("shared_words") else ""
        return (f"{who}. The construction call '{s['title']}' ({fi(x)}) was followed by a fit-out call for {t.get('kind')} "
                f"'{t['title']}' on {fi(y)}, {lead} later.{named}")
    if rule_id == "pin-to-cn":
        return f"{who}, {titles}. The prior information notice of {fi(x)} announced it; the call came {lead} later."
    tail = f" The award notice stated the contract ends {fi(end)}." if end else ""
    return f"{who}, {titles}.{tail} The new call came on {fi(y)}, {lead} after the award notice."


_KIND = {}


def tender_kind(ref):
    """Tender.kind from Viran's notice of the tender: direct award -> VEAT, prior_info -> PIN, else a call
    (the TED cn-standard snapshot holds calls only). Non-calls are not shown as cases (no lead claim)."""
    if not _KIND:
        import duckdb
        for r, nt, pt in duckdb.connect().execute(
                "select notice_ref, notice_type, procedure_type from read_parquet(?) where country = ?",
                [(ROOT / "data/viran/notices.parquet").as_posix(), "FI"]).fetchall():
            _KIND[r] = "VEAT" if pt == "direct_award" else {"competition": "call", "prior_info": "PIN"}.get(nt, nt)
    return _KIND.get(ref if ":" in ref else f"ted:FI:{ref}") or "call"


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
    elif rule_id.startswith("fitout"):
        sig_title = f"Call for tenders, building construction: '{s['title']}' (CPV {', '.join(s.get('cpv', [])[:3])})"
        src = "ted_call_or_cancellation"
    elif rule_id == "pin-to-cn":
        sig_title, src = f"Prior information notice: '{s['title']}'", "ted_prior_information"
    else:
        val = f", value EUR {c['value_eur']:,.0f}" if c.get("value_eur") else ""
        sig_title, src = f"Award notice: '{s['title']}', contract ends {end}{val}", "ted_award_notice"
    reason = plain_reason(rule_id, c, x, y, ids, end)
    # Viran's first sighting (advisory 12:10/12:36): earliest call, PIN or market consultation of the same buyer
    # with a similar title between X and Y, in the TED snapshot or Viran's notices; else the tender itself.
    vf = None if rule_id == "pin-to-cn" else viran_first(frozenset(ids), stems(t["title"] or ""), x, y)
    if vf:
        reason += f" Viran's first sighting of this need: a {vf['kind']} on {fi(vf['date'])}."
    viran = str(vf["date"]) if vf else str(x if rule_id == "pin-to-cn" else y)  # a PIN is itself Viran's sighting
    return {
        "case_id": f"{rule_id.split('-')[0]}-{s['notice']}-{t['notice']}".replace(':', '-'),
        "rule_id": rule_id,
        "signal": {"date": str(x), "source_type": src, "source_url": s["url"], "title": sig_title,
                   "quote": None, "quote_verified": None},
        "tender": {"date": str(y), "notice_ref": t["notice"] if ":" in t["notice"] else f"ted:{t['notice']}", "url": t["url"], "title": t["title"],
                   "buyer": buyer, "buyer_id": ids[0] if ids else None, "value_eur": None,
                   "kind": tender_kind(t["notice"])},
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
    by_lane = {k: ([], []) for k in LANES}
    used = set()
    for spec in RULES:
        rules, cases = by_lane[spec.get("lane", "retender")]
        p = load_primary(spec)
        all_cases = json.loads((ROOT / spec["evidence"] / "cases.json").read_text(encoding="utf-8"))
        rc = []
        pre = spec["rule_id"].split("-")[0]
        all_cases = [c for c in all_cases if f"{pre}-{c['signal']['notice']}-{c['tender']['notice']}".replace(':', '-') not in used]
        extra = []
        for ev, sno, tno in spec.get("extra", []):
            extra += [c for c in json.loads((ROOT / ev / "cases.json").read_text(encoding="utf-8"))
                      if c["signal"]["notice"] == sno and c["tender"]["notice"] == tno]
        for c in extra + pick(all_cases, spec):
            case = to_case(spec["rule_id"], c, f"{spec['evidence']}/cases.json")
            if case["case_id"] in used:  # same pair proven by two rules: show it once
                continue
            if case["tender"]["kind"] != "call":
                print(f"  drop {case['case_id']}: tender is a {case['tender']['kind']}, not a call")
                continue
            used.add(case["case_id"])
            rc.append(case)
        cases += rc
        lift = round(p["hits"] / p["control_mean"], 4)
        status = "backtested" if lift >= MIN_LIFT_BACKTESTED and p["hits"] >= 10 else "candidate"
        if spec["rule_id"] in FORCE_CANDIDATE:
            status = "candidate"
        bad = [s for s in spec["playbook"] if s not in PLAYBOOK_STEPS]
        assert not bad, f"{spec['rule_id']}: playbook steps not in contract.PLAYBOOK_STEPS: {bad}"
        assert len(spec["name"]) <= 60, f"{spec['rule_id']}: name over 60 chars"
        rules.append({
            "rule_id": spec["rule_id"], "name": spec["name"], "trigger_type": spec["trigger_type"],
            "upstream_source": spec["upstream_source"], "logic": spec["logic"], "status": status,
            "backtest": {"population": p["population"], "n": p["n"], "hits": p["hits"],
                         "control_mean": p["control_mean"], "lift": lift,
                         "window": p["window"], "median_lead_days": p["median_lead_days"],
                         "evidence_path": f"{spec['evidence']}/results.json", "base_rate": p.get("base_rate"),
                         "control_max": p["control_max"], "control_draws": p.get("control_draws")},
            "playbook": spec["playbook"], "case_ids": [c["case_id"] for c in rc],
            "found_by": spec.get("found_by", FOUND_TED) + (f" Status: {FORCE_CANDIDATE[spec['rule_id']]}."
                                                           if spec["rule_id"] in FORCE_CANDIDATE else ""),
            "beats_chance": (bool(lift >= 1.5 and p["hits"] > p["control_max"]) if status == "backtested" else None),
        })
    for lane, (rules, cases) in by_lane.items():
        path = LANES[lane]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"rules": rules, "cases": cases}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}: {len(rules)} rules, {len(cases)} cases")
        for r in rules:
            b = r["backtest"]
            cs = [c["lead_vs_viran_days"] for c in cases if c["rule_id"] == r["rule_id"]]
            cs.sort()
            print(f"  {r['rule_id']:<20} {r['status']:<10} {b['hits']}/{b['n']} vs {b['control_mean']} lift {b['lift']:.2f} "
                  f"max {b['control_max']} beats {r['beats_chance']} median lead {b['median_lead_days']}  cases {len(r['case_ids'])}"
                  f" lead-vs-viran median {cs[len(cs) // 2] if cs else None}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
