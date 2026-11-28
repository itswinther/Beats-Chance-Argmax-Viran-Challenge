"""Miner-born rule: a discontinued procedure -> the buyer re-tenders the same need.

Where it comes from: the reason miner read the documents of 861 tenders; in 36 of them the buyer says the
previous procedure was discontinued, failed or is being re-tendered (cluster "rerun",
evidence/reasons-clusters.json). This script turns that into a forward rule on a source the TED-based
rerun-failed rule does not use: national (Hilma) cancellation notices in Viran's notices.parquet.

Definition, fixed before the first run:
  SIGNAL   a Finnish notice in data/viran/notices.parquet with notice_type = cancellation, or whose title
           starts with KESKEYTYSILMOITUS / Keskeytetty / Keskeytys; one per tender_id (the earliest);
           title cleaned of that prefix.
  HIT      a call for tenders from the same buyer (buyer_id = Y-tunnus): a Viran FI competition notice of
           ANOTHER tender_id, or a TED cn-standard from the snapshot, title-stem Jaccard >= 0.5 with the
           cleaned title, published +1..+183 days after the signal (the miner's own wording: "about 0-6 months").
           Notices of the signal's own tender (the cancelled call itself) never count.
  CONTROL  the same signals, the window anchored at a random date in [2023-10-01, 2026-11-27 - 183 d];
           1000 seeded draws (engine.control). Secondary rows: +1..+60 d; TED targets only.
  ELIGIBLE signal published 2023-10-01 .. 2026-05-28 (the whole window observable).
Also: for the 36 mined "rerun" tenders, the earlier notice of the same need (same buyer, Jaccard >= 0.5,
within 730 days before) is looked up, to give dated cases with the buyer's own quote. No personal names are
read or written (only notice titles and the verified reason quote).

Writes evidence/backtest-miner-discontinued-2026-11-28/{summary.txt,results.json,cases.json}
Run: .venv/Scripts/python.exe -I scripts/backtest/miner_discontinued.py [--check]
"""
import argparse
import collections
import datetime as dt
import json
import pathlib
import re
import statistics
import sys

import duckdb

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from engine import (CN_START, DAY, OBS_END, ROOT, Report, check_against, cn_index, control, core_title,  # noqa: E402
                    hit_share, jacc, quart, stems, url, write_evidence)

EV = ROOT / "evidence/backtest-miner-discontinued-2026-11-28"
SCRIPT = "scripts/backtest/miner_discontinued.py"
N = (ROOT / "data/viran/notices.parquet").as_posix()
PREFIX = re.compile(r"^\s*(keskeytysilmoitus|keskeytetty|keskeytys)\b[\s:_\-–]*", re.I)
T = 0.5
WINDOWS = [(1, 183), (1, 60)]
PRIMARY = (1, 183)


def clean(t):
    return PREFIX.sub("", t or "").strip()


def run(quiet=False):
    out = Report(quiet)
    con = duckdb.connect()
    sig_rows = con.execute(
        "select tender_id, notice_ref, published_at::date, buyer_id, title, url, notice_type from read_parquet(?) "
        "where country = ? and buyer_id is not null and published_at is not null and "
        "(notice_type = ? or regexp_matches(lower(title), ?)) order by published_at",
        [N, "FI", "cancellation", r"^\s*(keskeytysilmoitus|keskeytetty|keskeytys)"]).fetchall()
    hist = collections.defaultdict(set)
    for tid, ref in con.execute("select tender_id, notice_ref from read_parquet(?) where country = ?", [N, "FI"]).fetchall():
        hist[tid].add(ref.split(":")[-1] if ref.startswith("ted:") else ref)
    comp = con.execute(
        "select tender_id, notice_ref, published_at::date, buyer_id, title, url from read_parquet(?) "
        "where country = ? and notice_type = ? and buyer_id is not null and published_at is not null",
        [N, "FI", "competition"]).fetchall()
    vby = collections.defaultdict(list)
    for tid, ref, pd_, bid, t, u in comp:
        tt = core_title(t) or t
        vby[bid].append((pd_, tid, stems(tt or ""), tt, ref, u))

    def targets(bid, st, tid, ted_only=False):
        own = hist.get(tid, set())
        res = [(cd, pno, tt, url(pno), "TED") for cd, _, cst, tt, pno in cn_index().get(bid, [])
               if pno not in own and jacc(st, cst) >= T]
        if not ted_only:
            res += [(pd_, ref, tt, u, "Viran") for pd_, t2, cst, tt, ref, u in vby.get(bid, [])
                    if t2 != tid and jacc(st, cst) >= T]
        return res

    sigs, seen = [], set()
    for tid, ref, pd_, bid, t, u, nt in sig_rows:
        if tid in seen:
            continue
        seen.add(tid)
        ct = clean(core_title(t) or t)
        sigs.append(dict(tid=tid, ref=ref, pub=pd_, bid=bid, title=ct, raw_title=t, url=u, ntype=nt, st=stems(ct)))
    out(f"signals: {len(sig_rows)} Finnish cancellation / discontinuation notices in Viran's set, {len(sigs)} tenders, "
        f"{min(s['pub'] for s in sigs)} .. {max(s['pub'] for s in sigs)}")
    rows, hits_keep = [], {}
    for w in WINDOWS:
        hi = OBS_END - w[1] * DAY
        for ted_only in (False, True):
            elig = [s for s in sigs if CN_START <= s["pub"] <= hi]
            hits, shares = [], []
            for s in elig:
                ms = targets(s["bid"], s["st"], s["tid"], ted_only)
                got = sorted(x for x in ms if w[0] <= (x[0] - s["pub"]).days <= w[1])
                if got:
                    hits.append((s, got[0]))
                shares.append(hit_share([(x[0],) for x in ms], CN_START, hi, w[0], w[1]))
            c = control(shares, len(hits))
            leads = [(h[0] - s["pub"]).days for s, h in hits]
            rid = f"{w[1]}d/{'TED only' if ted_only else 'TED + Viran'}"
            row = {"id": rid, "window": f"+{w[0]}..+{w[1]} days after the cancellation notice", "n": len(elig),
                   "hits": len(hits), **c, "lift": round(len(hits) / c["control_mean"], 4) if c["control_mean"] else None,
                   "hit_rate": round(len(hits) / len(elig), 4) if elig else None,
                   "control_rate": round(c["control_mean"] / len(elig), 4) if elig else None,
                   "median_lead_days": statistics.median(leads) if leads else None, "lead_iqr": quart(leads)}
            rows.append(row)
            hits_keep[rid] = hits
            out(f"{rid:<18} n={row['n']:>3} hits {row['hits']:>3} = {100*(row['hit_rate'] or 0):5.1f}%  control "
                f"{row['control_mean']:>6} [{row['control_min']}-{row['control_max']}]  lift {row['lift']}  "
                f"draws>=hits {row['draws_ge_hits']}/1000  median lead {row['median_lead_days']}")
    out()
    # the buyer's own sentence about the earlier procedure, where the reason miner read the re-tender
    pq = {}
    for line in open(ROOT / "data/derived/reasons_FI_all_v2.jsonl", encoding="utf-8"):
        r = json.loads(line)
        pp = r.get("previous_procedure") or {}
        if pp.get("quote") and pp.get("quote_verified"):
            pq[r["notice_ref"]] = pp["quote"]
    cases = []
    for s, h in hits_keep[f"{PRIMARY[1]}d/TED + Viran"]:
        cases.append({"buyer_id": [s["bid"]], "kind": "backtest hit",
                      "signal": {"notice": s["ref"], "published": str(s["pub"]), "title": s["raw_title"], "url": s["url"]},
                      "tender": {"notice": h[1], "published": str(h[0]), "title": h[2], "url": h[3], "source": h[4],
                                 "quote": pq.get(h[1] if ":" in h[1] else f"ted:FI:{h[1]}"),
                                 "quote_verified": bool(pq.get(h[1] if ":" in h[1] else f"ted:FI:{h[1]}"))},
                      "title_similarity": round(jacc(s["st"], stems(h[2] or "")), 2), "signal_lead_days": (h[0] - s["pub"]).days})
        out(f"  hit {s['pub']} {s['ref']} -> {h[0]} {h[1]} ({(h[0] - s['pub']).days} d) | {s['title'][:45]} -> {(h[2] or '')[:45]}")

    # The miner's own rerun tenders: find the earlier notice of the same need.
    clusters = json.loads((ROOT / "evidence/reasons-clusters.json").read_text(encoding="utf-8"))["assignment"]
    rerun_ids = {k for k, v in clusters.items() if "rerun" in v.get("clusters", []) and v.get("country") == "FI"}
    mined = {}
    for line in open(ROOT / "data/derived/reasons_FI_all_v2.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r["tender_id"] in rerun_ids:
            mined[r["tender_id"]] = r
    allv = con.execute(
        "select tender_id, notice_ref, published_at::date, buyer_id, title, url, notice_type from read_parquet(?) "
        "where country = ? and buyer_id is not null and published_at is not null", [N, "FI"]).fetchall()
    allby = collections.defaultdict(list)
    for tid, ref, pd_, bid, t, u, nt in allv:
        tt = clean(core_title(t) or t)
        allby[bid].append((pd_, tid, stems(tt), t, ref, u, nt))
    found, gaps = 0, []
    for tid, r in sorted(mined.items(), key=lambda kv: kv[1]["published_at"]):
        y = dt.date.fromisoformat(r["published_at"][:10])
        st = stems(clean(core_title(r["title"]) or r["title"]))
        pp = r.get("previous_procedure") or {}
        quote = pp.get("quote") if pp.get("quote_verified") else None
        if not quote:
            for tr in r.get("triggers") or []:
                if tr.get("quote_verified") and tr.get("type") == "rerun_after_failed_procedure":
                    quote = tr.get("quote")
                    break
        cand = [x for x in allby.get(r["buyer_id"], []) if x[1] != tid and 0 < (y - x[0]).days <= 730 and jacc(st, x[2]) >= T]
        cand += [(cd, None, cst, tt, pno, url(pno), "competition (TED)") for cd, _, cst, tt, pno in cn_index().get(r["buyer_id"], [])
                 if 0 < (y - cd).days <= 730 and jacc(st, cst) >= T]
        if not cand:
            continue
        # the discontinued procedure's last notice before the re-tender: prefer a cancellation, else the latest
        canc = [x for x in cand if x[6] == "cancellation"]
        x = max(canc or cand, key=lambda x: x[0])
        found += 1
        gaps.append((y - x[0]).days)
        cases.append({"buyer_id": [r["buyer_id"]], "kind": "mined tender",
                      "signal": {"notice": x[4], "published": str(x[0]), "title": x[3], "url": x[5], "notice_type": x[6]},
                      "tender": {"notice": r["notice_ref"], "published": str(y), "title": r["title"], "url": r["url"],
                                 "quote": quote, "quote_verified": bool(quote)},
                      "title_similarity": round(jacc(st, x[2]), 2), "signal_lead_days": (y - x[0]).days})
    out(f"mined 'rerun' tenders (FI): {len(mined)}; earlier notice of the same need found for {found} "
        f"(median {statistics.median(gaps) if gaps else '-'} d before the re-tender)")
    for c in [c for c in cases if c["kind"] == "mined tender"][:10]:
        out(f"  mined {c['signal']['published']} {c['signal']['notice']} ({c['signal']['notice_type']}) -> "
            f"{c['tender']['published']} {c['tender']['notice']} ({c['signal_lead_days']} d) | {c['tender']['title'][:50]}")
    results = {"rows": rows, "primary": f"{PRIMARY[1]}d/TED + Viran", "mined_rerun_tenders": len(mined),
               "mined_with_earlier_notice": found, "mined_median_gap_days": statistics.median(gaps) if gaps else None,
               "inputs": ["data/viran/notices.parquet", "data/ted/probe/cn_2023_2026.json",
                          "evidence/reasons-clusters.json", "data/derived/reasons_FI_all_v2.jsonl (local only)"]}
    return results, out.lines, cases


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    results, lines, cases = run(quiet=args.check)
    if args.check:
        errs = check_against(EV, results)
        print("ok: miner rule recomputes" if not errs else "miner rule does NOT recompute:\n  " + "\n  ".join(errs))
        return 1 if errs else 0
    write_evidence(EV, SCRIPT, results, lines, cases)
    print("wrote", EV.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
