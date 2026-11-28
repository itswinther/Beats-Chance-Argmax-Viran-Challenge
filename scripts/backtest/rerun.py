"""Re-run rule: a failed or single-bid procedure -> the same buyer runs it again.

  RULE  IF an award notice (can-standard) of buyer B says a lot closed with no winner (BT-142 = clos-nw:
        no tenders, all rejected, need changed, ...)  ["failed"]
        or the winner was the only tender received (BT-759 = 1, winner chosen)  ["single-bid"]
        THEN expect a call for tenders from B (same Y-tunnus, other procedure, title-stem Jaccard >= 0.5)
        WITHIN 365 days of the award notice.
  CONTROL  the same signals, the 365-day window started at a random date in [2023-10-01, 2025-11-27]
        (any similar CN of the buyer counts, not only later ones), seeds 0..19.
  COMPARISON  the same rule on "normal" awards (winner chosen, >= 2 tenders in every lot): the base
        rate of a similar call within a year when nothing failed.

All thresholds (classes, 365 d primary and 180 d secondary window, Jaccard 0.5, procedure types) fixed
before running. Nothing is tuned; rows are also split by award year (2023-24 / 2025) for stability.
Procedure types tested: open, restricted, neg-w-call, comp-dial (direct awards excluded).

Inputs: data/ted/probe/{can_2023_2025,can_2026,cn_2023_2026,pin_2023_2026}.json,
        evidence/backtest-rerun-2026-11-28/input_can_results.json (scripts/backtest/fetch_results.py)
Writes evidence/backtest-rerun-2026-11-28/{summary.txt,results.json,cases.json}
Run: .venv/Scripts/python.exe -I scripts/backtest/rerun.py [--check]
"""
import argparse
import collections
import json
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from engine import (CN_START, DAY, OBS_END, ROOT, Report, case_record, check_against, core_title, d,  # noqa: E402
                    evaluate, fmt, load, matches, stems, write_evidence)

EV = ROOT / "evidence/backtest-rerun-2026-11-28"
SCRIPT = "scripts/backtest/rerun.py"
PROC_TYPES = {"open", "restricted", "neg-w-call", "comp-dial"}
WINDOWS = [(1, 365), (1, 180), (1, 60)]  # +1..+60 added after the advisory (11:55): the lift lives in weeks
PRIMARY = (1, 365)


def classify(r):
    status = set(r.get("BT-142-LotResult") or [])
    counts = [int(x) for x in (r.get("BT-759-LotResult") or []) if str(x).isdigit()]
    if "clos-nw" in status:
        return "failed"
    if status == {"selec-w"} and counts and min(counts) == 1:
        return "single-bid"
    if status == {"selec-w"} and counts and min(counts) >= 2:
        return "normal"
    return None


def load_signals():
    res = {r["publication-number"]: r for r in json.loads((EV / "input_can_results.json").read_text(encoding="utf-8"))["rows"]}
    sigs, seen = [], set()
    for n in load("can_2023_2025") + load("can_2026"):
        t = core_title(n.get("notice-title"))
        r = res.get(n["publication-number"])
        if not t or not r or r.get("procedure-type") not in PROC_TYPES:
            continue
        cls = classify(r)
        if t.lower().lstrip().startswith(("keskeytysilmoitus", "keskeytetty")):
            cls = "failed"  # a discontinuation notice is a failed procedure whatever the lot fields say
        if not cls:
            continue
        pub = d(n["publication-date"])
        buyers = frozenset(n.get("buyer-identifier") or [])
        key = (buyers, t.lower(), cls)
        if key in seen:  # repeated award notices of the same procedure
            continue
        seen.add(key)
        st = stems(t)
        prev = set(n.get("previous-notice-id-proc") or [])
        reasons = sorted(set(r.get("BT-144-LotResult") or []))
        sigs.append(dict(pub=pub, p=pub, lo=CN_START, buyers=buyers, st=st, title=t, pubno=n["publication-number"],
                         buyer_name=n.get("buyer-name"), cls=cls, reasons=reasons, year=pub.year,
                         bids=sorted(set(r.get("BT-759-LotResult") or [])),
                         ms=matches(buyers, st, n.get("procedure-identifier"), exclude=prev)))
    return sigs


def run(quiet=False):
    out = Report(quiet)
    sigs = load_signals()
    out(f"signals (FI award notices 2023-2026, real title, procedure {sorted(PROC_TYPES)}): "
        f"{dict(collections.Counter(s['cls'] for s in sigs))}")
    out(f"CN observation {CN_START} .. {OBS_END}; hit = similar CN (Jaccard >= 0.5) from the same buyer, other procedure")
    out()
    rows, cases, hits_by = [], [], {}
    splits = {"all": lambda s: True, "2023-24": lambda s: s["year"] <= 2024, "2025-26": lambda s: s["year"] >= 2025}
    for w in WINDOWS:
        out(f"window +{w[0]}..+{w[1]} days after the award notice" + ("  (primary)" if w == PRIMARY else ""))
        for cls in ("failed", "single-bid", "failed+single", "normal"):
            for sp, f in splits.items():
                sub = [dict(s, hi=OBS_END - w[1] * DAY) for s in sigs if f(s) and
                       (s["cls"] == cls or (cls == "failed+single" and s["cls"] in ("failed", "single-bid")))]
                r, hits = evaluate(sub, w[0], w[1])
                rid = f"{cls}/{w[1]}d/{sp}"
                r = {"id": rid, "class": cls, "split": sp, "window": f"+{w[0]}..+{w[1]} days after the award notice", **r}
                rows.append(r)
                hits_by[rid] = hits
                out(fmt(rid, r))
        out()
    # Comparison with the base rate on normal awards (same window): "relative risk".
    for cls in ("failed", "single-bid", "failed+single"):
        a = next(r for r in rows if r["id"] == f"{cls}/365d/all")
        b = next(r for r in rows if r["id"] == "normal/365d/all")
        out(f"{cls}: hit rate {100*a['hit_rate']:.1f}% vs normal awards {100*b['hit_rate']:.1f}% "
            f"-> {a['hit_rate']/b['hit_rate']:.2f}x the base rate")
    for cls in ("failed", "single-bid"):
        got = set()
        for rid in (f"{cls}/60d/all", f"{cls}/365d/all", f"{cls}/180d/all"):  # 60 d first: the lane rule
            for s, h in hits_by[rid]:
                if s["pubno"] in got:
                    continue
                got.add(s["pubno"])
                cases.append(case_record(s, h, rule_class=cls, reasons=s["reasons"], bids=s["bids"], row=rid))
    reasons = collections.Counter(x for s, h in hits_by["failed/365d/all"] for x in s["reasons"])
    out(f"failed hits by stated reason (BT-144): {dict(reasons)}")
    # Lead-time distribution (descriptive, nothing tuned on it).
    fl = [(h[1] - s["pub"]).days for s, h in hits_by["failed/365d/all"]]
    q = statistics.quantiles(fl, n=10)
    out(f"failed/365d lead (failure notice -> re-run CN): deciles {[round(x) for x in q]}; "
        f">= 30 d: {sum(x >= 30 for x in fl)}, >= 60 d: {sum(x >= 60 for x in fl)}, >= 90 d: {sum(x >= 90 for x in fl)} of {len(fl)}")
    by_r = collections.defaultdict(list)
    for s, h in hits_by["failed/365d/all"]:
        for x in s["reasons"] or ["(none)"]:
            by_r[x].append((h[1] - s["pub"]).days)
    out("  median lead by reason: " + ", ".join(f"{k} {statistics.median(v)} d (n={len(v)})"
                                               for k, v in sorted(by_r.items(), key=lambda kv: -len(kv[1]))))
    # How often was the re-run already published before the failure notice (so the notice is no warning)?
    elig = [s for s in sigs if s["cls"] == "failed" and CN_START <= s["pub"] <= OBS_END - 365 * DAY]
    before = sum(1 for s in elig if any(-120 <= (cd - s["pub"]).days <= 0 for cd, _, _ in s["ms"]))
    out(f"failed signals whose similar CN came 0-120 d BEFORE the failure notice: {before}/{len(elig)}")
    for cls in ("failed", "single-bid"):
        cs = [c for c in cases if c["rule_class"] == cls and c["row"].endswith("60d/all")]
        if cs:
            lv = [c["lead_vs_viran_days"] for c in cs]
            pins = sum(1 for c in cs if c["earliest_similar_pin"])
            out(f"{cls} (+1..+60 d window): {len(cs)} hits; a similar earlier notice came first in {pins}; signal earlier than Viran's first "
                f"notice of the re-run: median {statistics.median(lv)} d")
    cases.sort(key=lambda c: (c["rule_class"] != "failed", c["signal_lead_days"] < 60, -c["title_similarity"], -c["signal_lead_days"]))
    out()
    out("top dated cases (signal public on X -> tender published on Y):")
    for c in cases[:15]:
        out(f"  {c['rule_class']:<10} {c['signal']['published']} {c['signal']['notice']:>12} -> {c['tender']['published']}"
            f" {c['tender']['notice']:>12} lead {c['signal_lead_days']:>4}d sim {c['title_similarity']:.2f} "
            f"{','.join(c['reasons']) or 'bids=' + ','.join(c['bids'])} | {str(c['buyer'])[:35]} | {c['tender']['title'][:50]}")
    results = {"rows": rows, "primary_window": f"+{PRIMARY[0]}..+{PRIMARY[1]} days",
               "inputs": ["data/ted/probe/can_2023_2025.json", "data/ted/probe/can_2026.json",
                          "data/ted/probe/cn_2023_2026.json", "data/ted/probe/pin_2023_2026.json",
                          "evidence/backtest-rerun-2026-11-28/input_can_results.json"]}
    return results, out.lines, cases


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    results, lines, cases = run(quiet=args.check)
    if args.check:
        errs = check_against(EV, results)
        print("ok: rerun recomputes" if not errs else "rerun does NOT recompute:\n  " + "\n  ".join(errs))
        return 1 if errs else 0
    write_evidence(EV, SCRIPT, results, lines, cases)
    print("wrote", EV.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
