"""PIN -> call for tenders: the yardstick (Viran already watches PINs and market consultations).

  RULE  IF buyer B publishes a prior information notice (pin-only / pin-rtl / pin-cfc) with title t
        THEN expect a call for tenders from B (same Y-tunnus, title-stem Jaccard >= 0.5)
        WITHIN 365 days (secondary 180 days).
  CONTROL  the same PINs, the window started at a random date in [2023-10-01, OBS_END - window], seeds 0..19.
The lead-time distribution here is what Viran's own earliest signal gives; other rules report how many
days earlier than this they are.

Market consultations (TED notice-type pmc, fetched by scripts/backtest/fetch_pmc.py) are included as
signals since the advisory (12:36): Viran watches them too.
Inputs: data/ted/probe/{pin_2023_2026,cn_2023_2026}.json, evidence/backtest-pin-to-cn-2026-11-28/input_pmc.json
Writes evidence/backtest-pin-to-cn-2026-11-28/{summary.txt,results.json,cases.json}
Run: .venv/Scripts/python.exe -I scripts/backtest/pin_to_cn.py [--check]
"""
import argparse
import collections
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from engine import (CN_START, DAY, OBS_END, ROOT, Report, check_against, core_title, d, evaluate, fmt,  # noqa: E402
                    load, matches, stems, url, write_evidence)

EV = ROOT / "evidence/backtest-pin-to-cn-2026-11-28"
SCRIPT = "scripts/backtest/pin_to_cn.py"
WINDOWS = [(1, 365), (1, 180)]


def run(quiet=False):
    out = Report(quiet)
    pins, seen = [], set()
    import json as _json
    pmc = _json.loads((EV / "input_pmc.json").read_text(encoding="utf-8"))["rows"]
    rows_in = sorted(load("pin_2023_2026") + pmc, key=lambda n: n["publication-date"])
    for n in rows_in:
        t = core_title(n.get("notice-title"))
        if not t:
            continue
        buyers = frozenset(n.get("buyer-identifier") or [])
        pub = d(n["publication-date"])
        key = (buyers, t.lower())
        if key in seen:  # several PINs for the same need: keep the first
            continue
        seen.add(key)
        st = stems(t)
        pins.append(dict(pub=pub, p=pub, lo=CN_START, buyers=buyers, st=st, title=t, pubno=n["publication-number"],
                         buyer_name=n.get("buyer-name"), year=pub.year, ntype=n["notice-type"],
                         ms=matches(buyers, st, n.get("procedure-identifier"))))
    out(f"PINs and market consultations (FI, 2023-2026; {len(pmc)} pmc): {len(rows_in)}; with a real eForms title, first per buyer+title: {len(pins)} "
        f"{dict(collections.Counter(p['ntype'] for p in pins))}")
    out(f"CN observation {CN_START} .. {OBS_END}")
    out()
    rows, hits_by = [], {}
    for w in WINDOWS:
        for sp, f in {"all": lambda s: True, "2023-24": lambda s: s["year"] <= 2024,
                      "2025-26": lambda s: s["year"] >= 2025}.items():
            sub = [dict(s, hi=OBS_END - w[1] * DAY) for s in pins if f(s)]
            r, hits = evaluate(sub, w[0], w[1])
            rid = f"pin/{w[1]}d/{sp}"
            rows.append({"id": rid, "window": f"+{w[0]}..+{w[1]} days after the PIN", **r})
            hits_by[rid] = hits
            out(fmt(rid, r))
    for kind in ("pmc",):
        sub = [dict(s, hi=OBS_END - 365 * DAY) for s in pins if s["ntype"] == kind]
        r, _ = evaluate(sub, 1, 365)
        rows.append({"id": f"{kind}-only/365d/all", "window": "+1..+365 days after the notice", **r})
        out(fmt(f"{kind}-only/365d/all", r))
    hits = hits_by["pin/365d/all"]
    lead = [(h[1] - s["pub"]).days for s, h in hits]
    q = statistics.quantiles(lead, n=10)
    out()
    out(f"PIN -> CN lead (365 d window, n={len(lead)}): median {statistics.median(lead)} d; deciles {[round(x) for x in q]}")
    cases = []
    for s, h in hits:
        off, cd, rec, sim = h
        cases.append({"buyer": s["buyer_name"], "buyer_id": sorted(s["buyers"]),
                      "signal": {"notice": s["pubno"], "published": str(s["pub"]), "title": s["title"], "url": url(s["pubno"])},
                      "tender": {"notice": rec[4], "published": str(cd), "title": rec[3], "url": url(rec[4])},
                      "title_similarity": round(sim, 2), "signal_lead_days": (cd - s["pub"]).days,
                      "viran_earliest": str(s["pub"]), "lead_vs_viran_days": 0})
    cases.sort(key=lambda c: (-c["title_similarity"], -c["signal_lead_days"]))
    results = {"rows": rows, "inputs": ["data/ted/probe/pin_2023_2026.json", "data/ted/probe/cn_2023_2026.json"],
               "lead_deciles": [round(x) for x in q]}
    return results, out.lines, cases


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    results, lines, cases = run(quiet=args.check)
    if args.check:
        errs = check_against(EV, results)
        print("ok: pin-to-cn recomputes" if not errs else "pin-to-cn does NOT recompute:\n  " + "\n  ".join(errs))
        return 1 if errs else 0
    write_evidence(EV, SCRIPT, results, lines, cases)
    print("wrote", EV.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
