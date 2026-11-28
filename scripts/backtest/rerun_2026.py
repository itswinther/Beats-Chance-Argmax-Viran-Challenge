"""Single-bid re-run on 2026 awards (hankintalaki § 125: from 1.10.2026, EU-threshold open procedures,
once, with exceptions). A first look only: the window after each award is short.

  SIGNALS  FI award notices published 2026 in Viran's data/viran/notices.parquet (TED and Hilma) where a
           lot has awards[].tenders_received = 1 ("single"); comparison: every lot >= 2 ("normal").
           Direct awards excluded. Deduplicated per buyer + title.
  HIT      a competition notice from the same buyer (buyer_id = Y-tunnus), another tender, published after
           the award, title-stem Jaccard >= 0.5, within 365 days, truncated at the last observed date.
           Targets: TED snapshot cn_2023_2026 (complete for FI TED) + Viran's FI competition notices.
  CONTROL  the same signals, the same window length placed at a random date in [2023-10-01, end - length],
           TED snapshot targets only (Viran's sample is dense only in 2026), seeds 0..19; and the hit rate of
           "normal" 2026 awards with the same truncation.
Fixed before running. Writes evidence/backtest-rerun-single-2026-2026-11-28/. Run with --check to recompute.
"""
import argparse
import collections
import datetime as dt
import pathlib
import random
import statistics
import sys

import duckdb

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from engine import CN_START, OBS_END, ROOT, Report, check_against, core_title, jacc, stems, write_evidence  # noqa: E402
from engine import cn_index  # noqa: E402

EV = ROOT / "evidence/backtest-rerun-single-2026-2026-11-28"
SCRIPT = "scripts/backtest/rerun_2026.py"
LAW = dt.date(2026, 10, 1)
W = 365
T = 0.5
N_DRAWS = 20


def title_of(t):
    return core_title(t) or t


def run(quiet=False):
    out = Report(quiet)
    con = duckdb.connect()
    path = (ROOT / "data/viran/notices.parquet").as_posix()
    awards = con.execute(
        "select tender_id, notice_ref, published_at::date, buyer_id, title, url, source, procedure_type, "
        "list_transform(awards, lambda a: a.tenders_received) from read_parquet(?) "
        "where country = ? and notice_type = ? and published_at >= ?::timestamptz and buyer_id is not null "
        "and coalesce(procedure_type, '') <> ?", [path, "FI", "award", "2026-01-01", "direct_award"]).fetchall()
    comp = con.execute(
        "select tender_id, notice_ref, published_at::date, buyer_id, title, url from read_parquet(?) "
        "where country = ? and notice_type = ? and buyer_id is not null", [path, "FI", "competition"]).fetchall()
    last = max([r[2] for r in comp] + [OBS_END])
    viran_by = collections.defaultdict(list)
    for tid, ref, pd_, bid, t, u in comp:
        viran_by[bid].append((pd_, tid, stems(title_of(t) or ""), title_of(t), ref, u))
    sigs, seen = [], set()
    for tid, ref, pd_, bid, t, u, src, ptype, tr in awards:
        tr = [x for x in (tr or []) if x is not None]
        if not tr:
            continue
        cls = "single" if min(tr) == 1 else "normal" if min(tr) >= 2 else None
        tt = title_of(t)
        key = (bid, (tt or "").lower(), cls)
        if not cls or not tt or key in seen:
            continue
        seen.add(key)
        sigs.append(dict(tid=tid, ref=ref, pub=pd_, bid=bid, title=tt, st=stems(tt), url=u, src=src, ptype=ptype,
                         cls=cls, length=min(W, (last - pd_).days)))
    out(f"Viran FI award notices 2026 (no direct awards) with tenders_received: {len(awards)}; "
        f"signals after dedupe: {dict(collections.Counter(s['cls'] for s in sigs))}; last observed date {last}")

    def targets(s, viran=True):
        res = [(cd, pno, tt, f"https://ted.europa.eu/en/notice/-/detail/{pno}")
               for cd, _, st, tt, pno in cn_index().get(s["bid"], []) if jacc(s["st"], st) >= T]
        if viran:
            res += [(pd_, ref, tt, u) for pd_, tid, st, tt, ref, u in viran_by.get(s["bid"], [])
                    if tid != s["tid"] and jacc(s["st"], st) >= T]
        return res

    def hit(s, q, viran=True):
        got = [x for x in targets(s, viran) if 1 <= (x[0] - q).days <= s["length"]]
        return min(got) if got else None

    rows, cases = [], []
    groups = {"single/2026": lambda s: s["cls"] == "single",
              "single/since 1.10.2026/TED open": lambda s: s["cls"] == "single" and s["pub"] >= LAW
              and s["src"] == "ted" and s["ptype"] == "open",
              "normal/2026": lambda s: s["cls"] == "normal",
              "normal/since 1.10.2026/TED open": lambda s: s["cls"] == "normal" and s["pub"] >= LAW
              and s["src"] == "ted" and s["ptype"] == "open"}
    for gid, f in groups.items():
        sub = [s for s in sigs if f(s)]
        hv = [(s, hit(s, s["pub"])) for s in sub]
        ht = sum(1 for s in sub if hit(s, s["pub"], viran=False))
        ctrl = []
        for seed in range(N_DRAWS):
            rng = random.Random(seed)
            c = 0
            for s in sub:
                span = (last - dt.timedelta(days=s["length"]) - CN_START).days
                c += bool(hit(s, CN_START + dt.timedelta(days=rng.randrange(max(span, 0) + 1)), viran=False))
            ctrl.append(c)
        cm = statistics.mean(ctrl) if ctrl else 0
        k = sum(1 for _, h in hv if h)
        lens = [s["length"] for s in sub]
        row = {"id": gid, "n": len(sub), "hits": k, "hits_ted_only": ht, "control_draws": ctrl,
               "control_mean": round(cm, 2), "lift_ted_only": round(ht / cm, 4) if cm else None,
               "median_window_days": statistics.median(lens) if lens else None,
               "median_lead_days": statistics.median([(h[0] - s["pub"]).days for s, h in hv if h]) if k else None}
        rows.append(row)
        out(f"{gid:<36} n={len(sub):>4}  hits {k:>3} (TED-only {ht})  control (TED-only) {cm:.2f} "
            f"[{min(ctrl) if ctrl else 0}-{max(ctrl) if ctrl else 0}]  lift {row['lift_ted_only']}  "
            f"observable window median {row['median_window_days']} d")
        if gid.startswith("single"):
            for s, h in hv:
                if h and s["ref"] not in {c["signal"]["notice"] for c in cases}:
                    cases.append({"buyer_id": [s["bid"]], "signal": {"notice": s["ref"], "published": str(s["pub"]),
                                                                     "title": s["title"], "url": s["url"]},
                                  "tender": {"notice": h[1], "published": str(h[0]), "title": h[2], "url": h[3]},
                                  "signal_lead_days": (h[0] - s["pub"]).days, "group": gid})
    for c in cases:
        out(f"  {c['signal']['published']} {c['signal']['notice']} -> {c['tender']['published']} {c['tender']['notice']}"
            f" lead {c['signal_lead_days']} d | {c['signal']['title'][:50]} -> {c['tender']['title'][:50]}")
    return {"rows": rows, "last_observed": str(last), "inputs": ["data/viran/notices.parquet",
                                                                 "data/ted/probe/cn_2023_2026.json"]}, out.lines, cases


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    results, lines, cases = run(quiet=args.check)
    if args.check:
        errs = check_against(EV, results, keys=("n", "hits", "hits_ted_only", "control_draws"))
        print("ok: rerun 2026 recomputes" if not errs else "rerun 2026 does NOT recompute:\n  " + "\n  ".join(errs))
        return 1 if errs else 0
    write_evidence(EV, SCRIPT, results, lines, cases)
    print("wrote", EV.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
