"""Forward flags: today's live signals of the backtested rules -> data/derived/flags.json.

Each flag is one public signal (an award notice with a future contract end, a failed procedure,
a prior information notice) that a backtested rule says will be followed by a call for tenders.
Shapes: pipeline/contract.py (Flag, Signal, PlaybookStep, CrmState). Brief: docs/parallax/brief.md
sections 6.2 and 10.

  expiry (retender-1m if the award's total value >= EUR 1M, else retender-title)
      signal   2023-26 FI award notice with a stated contract end E
      filter   R6 (as the rule lane's backtest): no one-off works (CPV 45* / 'urakka') unless the buyer
               had a similar call before; 'Keskeytysilmoitus' / 'Keskeytetty' titles go to rerun-failed
      window   E - 270 d .. E + 90 d (the backtested window)
      expected E + median(call date - E) over the rule's backtest hits (evidence file of the rule)
  rerun-failed
      signal   award notice with a lot closed without a winner, or a discontinuation notice, last 365 d
      window   signal + 1 .. signal + 365 d
      expected signal + median lead of the backtest hits that came later than today's elapsed days
  pin-to-cn
      signal   prior information notice of the last 365 d
      window, expected: as rerun-failed, from the pin-to-cn backtest hits

A flag is kept only while the call has not yet come (no similar call from the buyer since the window
opened) and the expected date is today or later. Playbook steps come only from contract.PLAYBOOK_STEPS,
dated by the brief's table (S = signal date, E = expected date).

Run:   .venv/Scripts/python.exe -I pipeline/flags.py [--today YYYY-MM-DD]
Writes data/derived/flags.json (flags expected within 365 days: the page's widest window) and
evidence/flags-<today>.json (counts before and after each filter, and for all horizons).
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts/backtest"))
from contract import PLAYBOOK_STEPS, CrmState, Flag, PlaybookStep, Signal  # noqa: E402

DERIVED = ROOT / "data/derived"
DAY = dt.timedelta(days=1)

REQ = "Request the current contract, award decision and comparison table"
ALERT = "Set a Hilma alert on this buyer and check its procurement plan"
PINW = "Watch for the market consultation or PIN and register when it opens"
RFI = "Answer the RFI or comment on the draft documents"
REFS = "Line up references and partners"
BID = "Bid / no-bid when the call is published"
INHOUSE = "Check this contract in the State Treasury in-house list"
COURT = "Check whether the ruling is final"
DEFAULT_STEPS = {
    "retender-1m": [REQ, ALERT, PINW, RFI, REFS, BID],
    "retender-title": [REQ, ALERT, PINW, RFI, REFS, BID],
    "rerun-failed": [REQ, ALERT, REFS, BID],
    "pin-to-cn": [PINW, RFI, REFS, BID],
}
EVID = {  # rule -> (evidence cases file, filter on its rows) for the timing medians
    "retender-1m": ("evidence/backtest-retender-variants-2026-11-28/cases.json", {"variant": "R6/>=1M/all 2023-25"}),
    "retender-title": ("evidence/backtest-retender-variants-2026-11-28/cases.json", {"variant": "R6/E/all 2023-25"}),
    "rerun-failed": ("evidence/backtest-rerun-2026-11-28/cases.json", {"row": "failed/365d/all"}),
    "pin-to-cn": ("evidence/backtest-pin-to-cn-2026-11-28/cases.json", {}),
}
WIN_EXPIRY = (-270, 90)
WIN_AFTER = (1, 365)
HORIZON_DAYS = 365


def due(step: str, s: dt.date, e: dt.date) -> dt.date:
    """Brief section 10, playbook table."""
    if step in (REQ, ALERT, INHOUSE, COURT):
        return s + 14 * DAY
    return {PINW: e - 113 * DAY, RFI: e - 60 * DAY, REFS: e - 45 * DAY, BID: e}[step]


def playbook(rule: dict | None, rule_id: str, s: dt.date, e: dt.date) -> list[dict]:
    steps = [x for x in (rule or {}).get("playbook", []) if x in PLAYBOOK_STEPS]
    if not steps:
        steps = DEFAULT_STEPS.get(rule_id, [ALERT, PINW, BID])
    out = [PlaybookStep(step=x, due=due(x, s, e).isoformat(), legal_basis=PLAYBOOK_STEPS[x]) for x in steps]
    out.sort(key=lambda p: p.due)
    return [dataclasses.asdict(p) for p in out]


def fmt_d(x: dt.date) -> str:
    return f"{x.day}.{x.month}.{x.year}"


def timing(rule_id: str) -> list[float]:
    """The rule's backtest hits from its evidence file: offsets vs E (expiry) or lead days (others)."""
    path, flt = EVID[rule_id]
    rows = json.loads((ROOT / path).read_text(encoding="utf-8"))
    rows = [r for r in rows if all(r.get(k) == v for k, v in flt.items())]
    key = "cn_minus_predicted_end_days" if rule_id.startswith("retender") else "signal_lead_days"
    return [r[key] for r in rows if r.get(key) is not None]


def cond_median(leads: list[float], elapsed: int) -> float | None:
    """Median lead among backtest hits that came later than `elapsed` days after the signal."""
    later = [x for x in leads if x > elapsed]
    return statistics.median(later) if later else None


def first(x):
    return (x[0] if isinstance(x, list) else x) if x else None


def already_called(ms, since: dt.date, today: dt.date) -> bool:
    return any(since <= cd <= today for cd, _, _ in ms)


def build(today: dt.date, derived: Path = DERIVED):
    import retender_variants as rv  # noqa: E402  (rule lane's loaders: same definitions as the backtest)
    import rerun as rr  # noqa: E402
    from engine import core_title, d, jacc, load, matches, stems, url  # noqa: E402

    rules = {r["rule_id"]: r for r in json.loads((derived / "rules.json").read_text(encoding="utf-8"))["rules"]}
    cases = json.loads((derived / "cases.json").read_text(encoding="utf-8"))["cases"]
    live = {k for k, r in rules.items() if r.get("status") in ("backtested", "live")}
    counts = collections.Counter()
    flags = {}
    timing_used = {}

    def past_cases(buyers, st):
        out = []
        for c in cases:
            t = c["tender"]
            if t.get("buyer_id") in buyers and jacc(st, stems(t["title"])) >= 0.5 and t["date"] < today.isoformat():
                out.append((t["date"], c["case_id"]))
        return [cid for _, cid in sorted(out)]

    def add(rule_id, pubno, buyers, buyer_name, title, sig, basis, s, e, lo, hi, value, st):
        if rule_id not in rules:
            counts[f"{rule_id}: rule not in rules.json"] += 1
            return
        fid = f"{rule_id}:{pubno}"
        f = Flag(flag_id=fid, rule_id=rule_id, buyer=first(buyer_name) or "", buyer_id=sorted(buyers)[0] if buyers else None,
                 what=title, signal=sig, basis=basis, expected_date=e.isoformat(), window_start=lo.isoformat(),
                 window_end=hi.isoformat(), value_eur=value, past_case_ids=past_cases(buyers, st),
                 playbook=playbook(rules.get(rule_id), rule_id, s, e), crm=CrmState(), computed_at=today.isoformat())
        flags[fid] = f
        counts[f"{rule_id}: flagged"] += 1

    # ---- expiry ----
    off = {rid: statistics.median(timing(rid)) for rid in ("retender-1m", "retender-title")}
    timing_used.update({f"{rid}: median call date - stated end (d)": v for rid, v in off.items()})
    seen = set()
    for a in sorted(rv.load_awards(), key=lambda a: a["pub"], reverse=True):
        if a["pub"] > today:
            continue
        counts["expiry: awards with a stated end"] += 1
        lo, hi = a["e"] + WIN_EXPIRY[0] * DAY, a["e"] + WIN_EXPIRY[1] * DAY
        if hi < today:
            continue
        counts["expiry: window still open"] += 1
        if a["keskeytys"]:
            counts["expiry: discontinuation notice (sent to rerun-failed)"] += 1
            continue
        cycle = any(cd < a["pub"] for cd, _, _ in a["prior"])
        if a["works"] and not cycle:
            counts["expiry: one-off works dropped (R6)"] += 1
            continue
        # A similar call within 30 d of the award is a parallel procedure, not this contract's re-tender
        # (the backtest's control range also starts 30 d after the award: retender_variants.ctrl_range).
        # PARALLAX-QUESTION: Stara 546591-2026 has such a call (547205-2026, the next day).
        if already_called(a["ms"], max(lo, a["pub"] + 30 * DAY), today):
            counts["expiry: call already published"] += 1
            continue
        key = (a["buyers"], a["title"].lower())
        if key in seen:
            counts["expiry: duplicate of a newer award"] += 1
            continue
        seen.add(key)
        rid = "retender-1m" if (a["value_eur"] or 0) >= 1_000_000 else "retender-title"
        e = a["e"] + round(off[rid]) * DAY
        if e < today:
            counts["expiry: expected date already passed (window open)"] += 1
            continue
        if rid not in live:
            continue
        sig = Signal(date=a["pub"].isoformat(), source_type="ted_award_notice", source_url=url(a["pubno"]),
                     title=f"Award notice {a['pubno']}: contract ends {fmt_d(a['e'])}")
        basis = f"Award notice {a['pubno']}, public {fmt_d(a['pub'])}, states the contract ends {fmt_d(a['e'])}."
        if rid == "retender-1m":
            basis = basis[:-1] + f"; total value EUR {a['value_eur']:,.0f}.".replace(",", " ")
        add(rid, a["pubno"], a["buyers"], a["buyer_name"], a["title"], sig, basis, a["pub"], e, lo, hi,
            a["value_eur"], a["st"])

    # ---- rerun-failed (incl. discontinuation notices) ----
    leads = timing("rerun-failed")
    timing_used["rerun-failed: backtest hits"] = len(leads)
    for s_ in rr.load_signals():
        if s_["cls"] != "failed":
            continue
        pub = s_["pub"]
        if pub > today or (today - pub).days >= WIN_AFTER[1]:
            continue
        counts["rerun-failed: failed lots, last 365 d"] += 1
        lo, hi = pub + WIN_AFTER[0] * DAY, pub + WIN_AFTER[1] * DAY
        if already_called(s_["ms"], lo, today):
            counts["rerun-failed: re-run already published"] += 1
            continue
        m = cond_median(leads, (today - pub).days)
        if m is None:
            continue
        e = pub + round(m) * DAY
        kesk = s_["title"].lower().lstrip().startswith(("keskeytysilmoitus", "keskeytetty"))
        what = "lot closed with no winner" + (f" ({', '.join(s_['reasons'])})" if s_["reasons"] else "")
        sig = Signal(date=pub.isoformat(), source_type="ted_award_notice", source_url=url(s_["pubno"]),
                     title=(f"Discontinuation notice {s_['pubno']}" if kesk else f"Award notice {s_['pubno']}: {what}"))
        basis = (f"Notice {s_['pubno']}, public {fmt_d(pub)}, discontinues the procedure." if kesk else
                 f"Award notice {s_['pubno']}, public {fmt_d(pub)}, states a lot closed with no winner.")
        add("rerun-failed", s_["pubno"], s_["buyers"], s_["buyer_name"], s_["title"], sig, basis, pub, e, lo, hi,
            None, s_["st"])

    # ---- pin-to-cn ----
    leads = timing("pin-to-cn")
    timing_used["pin-to-cn: backtest hits"] = len(leads)
    seen = set()
    for n in sorted(load("pin_2023_2026"), key=lambda n: n["publication-date"]):
        t = core_title(n.get("notice-title"))
        pub = d(n["publication-date"])
        if not t or pub > today or (today - pub).days >= WIN_AFTER[1]:
            continue
        buyers = frozenset(n.get("buyer-identifier") or [])
        key = (buyers, t.lower())
        if key in seen:
            continue
        seen.add(key)
        counts["pin-to-cn: PINs, last 365 d"] += 1
        st = stems(t)
        lo, hi = pub + WIN_AFTER[0] * DAY, pub + WIN_AFTER[1] * DAY
        if already_called(matches(buyers, st, n.get("procedure-identifier")), lo, today):
            counts["pin-to-cn: call already published"] += 1
            continue
        m = cond_median(leads, (today - pub).days)
        if m is None:
            continue
        e = pub + round(m) * DAY
        sig = Signal(date=pub.isoformat(), source_type="ted_prior_information", source_url=url(n["publication-number"]),
                     title=f"Prior information notice {n['publication-number']}")
        basis = f"Prior information notice {n['publication-number']}, public {fmt_d(pub)}, announces this purchase."
        add("pin-to-cn", n["publication-number"], buyers, n.get("buyer-name"), t, sig, basis, pub, e, lo, hi, None, st)

    out = sorted(flags.values(), key=lambda f: (f.expected_date, f.flag_id))
    return [dataclasses.asdict(f) for f in out], counts, timing_used


def summary_counts(flags: list[dict], today: dt.date) -> dict:
    c = collections.Counter()
    for f in flags:
        e = dt.date.fromisoformat(f["expected_date"])
        c["all"] += 1
        c[f"rule {f['rule_id']}"] += 1
        if e <= today + 90 * DAY:
            c["expected within 90 d"] += 1
        if e <= today + 365 * DAY:
            c["expected within 365 d"] += 1
        nxt = next((p for p in f["playbook"] if p["due"] >= today.isoformat()), None)
        if nxt and nxt["due"] <= (today + 14 * DAY).isoformat():
            c["next step due within 14 d"] += 1
    return dict(sorted(c.items()))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default=dt.date.today().isoformat())
    args = ap.parse_args()
    today = dt.date.fromisoformat(args.today)
    flags, counts, timing_used = build(today)
    all_counts = summary_counts(flags, today)
    # The page's widest window is 12 months (brief 6.2); later flags stay counted in evidence, not written.
    horizon = (today + HORIZON_DAYS * DAY).isoformat()
    flags = [f for f in flags if f["expected_date"] <= horizon]
    (DERIVED / "flags.json").write_text(json.dumps({"flags": flags}, ensure_ascii=False, separators=(",", ":")),
                                        encoding="utf-8")
    ev = {"run_at": dt.datetime.now().isoformat(timespec="seconds"), "today": today.isoformat(),
          "command": f".venv/Scripts/python.exe -I pipeline/flags.py --today {today}",
          "inputs": ["data/derived/rules.json", "data/derived/cases.json", "data/ted/probe/can_2023_2025.json",
                     "data/ted/probe/can_2026.json", "data/ted/probe/cn_2023_2026.json", "data/ted/probe/pin_2023_2026.json",
                     "evidence/backtest-retender-variants-2026-11-28/input_can_values.json",
                     "evidence/backtest-rerun-2026-11-28/input_can_results.json"] + sorted({p for p, _ in EVID.values()}),
          "timing_from_evidence": timing_used, "filter_counts": dict(sorted(counts.items())),
          "forward_flags_all_horizons": all_counts,
          "written_to_flags_json": f"expected_date <= {horizon} (today + {HORIZON_DAYS} d)",
          "forward_flags": summary_counts(flags, today)}
    (ROOT / f"evidence/flags-{today}.json").write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(ev["forward_flags"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
