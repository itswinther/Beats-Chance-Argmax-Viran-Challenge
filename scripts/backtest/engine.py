"""Shared backtest engine for the rule lane (re-tender variants, re-run, PIN -> CN).

One question for every rule: a signal s (buyer B, title, date) predicts a date p.
  HIT      a call for tenders (cn-standard) from B (same Y-tunnus), another procedure, title-stem
           Jaccard >= T, published in [p + a, p + b].
  CONTROL  the same signals with p replaced by a random date in the signal's eligible range [lo, hi].
           For each signal the share of dates in [lo, hi] whose window would hit is computed exactly;
           1000 draws (one fixed seed) then sample each signal at a random date, i.e. a Bernoulli draw with
           that share, so every number recomputes exactly. Rows store the mean, min, max, the number of
           draws >= hits, and the first 20 draws (for the chance strip), not all 1000.
  FAIR     rules that count only calls AFTER the signal notice (contract-end anchors) must use
           fair_lo(): rule and control dates whose whole window lies after the notice (advisory 12:19).
  METHOD   the title matcher finds about 2 of 3 true re-tenders (advisory 12:10, PIN-linked pairs), for
           rule and control alike: hit rates are lower bounds, the lift comparison stays fair.
Helpers (title stems, end-date rule, TED URLs) come from title_retender.py so all rules use one definition.
"""
import collections
import datetime as dt
import json
import pathlib
import random
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from title_retender import (CN_START, OBS_END, PROBE, ROOT, core_title, d, jacc, load,  # noqa: E402,F401
                            predicted_end, stems, url)

N_DRAWS = 1000
SAMPLE = 20
SEED = 0
PMC_FILE = ROOT / "evidence/backtest-pin-to-cn-2026-11-28/input_pmc.json"
VIRAN_FILE = ROOT / "data/viran/notices.parquet"
METHOD_NOTE = ("Title matcher finds about 2 of 3 true re-tenders (evidence/advisory-redteam-2026-11-28/redteam_2.txt), "
               "for rule and control alike: hit rates are lower bounds.")
T = 0.5  # title similarity, fixed by the v1 rule before any variant was looked at
DAY = dt.timedelta(days=1)


def index(rows):
    """buyer id -> [(date, procedure id, stems, title, publication number)] for notices with a real title."""
    by = collections.defaultdict(list)
    for c in rows:
        t = core_title(c.get("notice-title"))
        if not t:
            continue
        rec = (d(c["publication-date"]), c.get("procedure-identifier"), stems(t), t, c["publication-number"])
        for b in set(c.get("buyer-identifier") or []):
            by[b].append(rec)
    return by


_CACHE = {}


def cn_index():
    if "cn" not in _CACHE:
        _CACHE["cn"] = index(load("cn_2023_2026"))
    return _CACHE["cn"]


def pin_index():
    if "pin" not in _CACHE:
        _CACHE["pin"] = index(load("pin_2023_2026"))
    return _CACHE["pin"]


def matches(buyers, st, pid=None, exclude=(), thr=T, after=None):
    """Similar-title CNs (date, rec, sim) of the same buyer, other procedure; optionally only after a date."""
    res, seen = [], set()
    for b in buyers:
        for rec in cn_index().get(b, []):
            cd, cpid, cst, _, pno = rec
            if pno in seen or pno in exclude or (pid and cpid == pid) or (after and cd <= after):
                continue
            s = jacc(st, cst)
            if s >= thr:
                seen.add(pno)
                res.append((cd, rec, s))
    return res


def pmc_index():
    if "pmc" not in _CACHE:
        rows = json.loads(PMC_FILE.read_text(encoding="utf-8"))["rows"] if PMC_FILE.exists() else []
        _CACHE["pmc"] = index(rows)
    return _CACHE["pmc"]


def viran_index():
    """buyer id -> [(date, stems, title, notice_ref, url, kind)] for Viran's FI calls and prior notices."""
    if "viran" not in _CACHE:
        by = collections.defaultdict(list)
        if VIRAN_FILE.exists():
            import duckdb
            rows = duckdb.connect().execute(
                "select published_at::date, buyer_id, title, notice_ref, url, notice_type from read_parquet(?) "
                "where country = ? and notice_type in (?, ?) and buyer_id is not null and published_at is not null",
                [VIRAN_FILE.as_posix(), "FI", "competition", "prior_info"]).fetchall()
            for pd, bid, t, ref, u, kind in rows:
                tt = core_title(t) or t
                if tt:
                    by[bid].append((pd, stems(tt), tt, ref, u, kind))
        _CACHE["viran"] = by
    return _CACHE["viran"]


def viran_first(buyers, st, after, before, thr=T):
    """Viran's earliest sighting of the need (advisory 12:10, 12:36): the earliest call, PIN or market
    consultation of the same buyer with title-stem Jaccard >= thr, published strictly between after and
    before, in the TED snapshot (cn, pin, pmc) or Viran's notices. Returns a dict or None."""
    best = None
    srcs = (("call", cn_index()), ("PIN", pin_index()), ("market consultation", pmc_index()))
    for b in buyers:
        for kind, idx in srcs:
            for pd, _, pst, pt, pno in idx.get(b, []):
                if after < pd < before and jacc(st, pst) >= thr and (best is None or pd < best["date"]):
                    best = {"date": pd, "notice": pno, "title": pt, "url": url(pno), "kind": kind}
        for pd, pst, pt, ref, u, kind in viran_index().get(b, []):
            if after < pd < before and jacc(st, pst) >= thr and (best is None or pd < best["date"]):
                best = {"date": pd, "notice": ref, "title": pt, "url": u,
                        "kind": "PIN" if kind == "prior_info" else "call"}
    return best


def fair_lo(lo, pub, a):
    """Advisory 12:19: for rules that count only calls after the notice, the whole window [q + a, q + b]
    must lie after the notice for the rule's date and every control date."""
    return max(lo, pub + (max(0, -a) + 1) * DAY)


def hit_share(ms, lo, hi, a, b):
    """Share of dates q in [lo, hi] for which some match date cd has a <= cd - q <= b."""
    iv = sorted((max(lo, cd - b * DAY), min(hi, cd - a * DAY)) for cd, *_ in ms)
    covered, cur_s, cur_e = 0, None, None
    for s, e in iv:
        if s > e:
            continue
        if cur_e is None or s > cur_e + DAY:
            if cur_e is not None:
                covered += (cur_e - cur_s).days + 1
            cur_s, cur_e = s, e
        elif e > cur_e:
            cur_e = e
    if cur_e is not None:
        covered += (cur_e - cur_s).days + 1
    return covered / ((hi - lo).days + 1)


def control(shares, k, draws=N_DRAWS, seed=SEED):
    """1000 seeded draws of the control hit count from per-signal hit shares; summary fields for a row."""
    rng = random.Random(seed)
    nz = [p for p in shares if p > 0]
    ctrl = [sum(1 for p in nz if rng.random() < p) for _ in range(draws)]
    cm = statistics.mean(ctrl) if ctrl else 0.0
    return {"control_mean": round(cm, 2), "control_expected": round(sum(shares), 2),
            "control_min": min(ctrl) if ctrl else 0, "control_max": max(ctrl) if ctrl else 0,
            "control_draws": ctrl[:SAMPLE], "control_draws_n": draws,
            "draws_ge_hits": sum(c >= k for c in ctrl)}


def earliest_pin(buyers, st, after, before, thr=T):
    """Viran's earliest sighting: first similar-title PIN of the same buyer in (after, before)."""
    best = None
    for b in buyers:
        for pd, _, pst, pt, pno in pin_index().get(b, []):
            if after < pd < before and jacc(st, pst) >= thr and (best is None or pd < best[0]):
                best = (pd, pno, pt)
    return best


def in_window(ms, p, a, b):
    """Closest match to p with offset in [a, b] days: (offset, date, rec, sim) or None."""
    best = None
    for cd, rec, s in ms:
        off = (cd - p).days
        if a <= off <= b and (best is None or abs(off) < abs(best[0])):
            best = (off, cd, rec, s)
    return best


def evaluate(sigs, a, b, draws=N_DRAWS):
    """sigs: dicts with p (predicted date), lo, hi (control range), ms (matches). Only signals with
    lo <= p <= hi are tested. Returns a result row plus the hit list."""
    elig = [s for s in sigs if s["lo"] <= s["p"] <= s["hi"]]
    hits = [(s, in_window(s["ms"], s["p"], a, b)) for s in elig]
    k = sum(1 for _, h in hits if h)
    c = control([hit_share(s["ms"], s["lo"], s["hi"], a, b) for s in elig], k, draws)
    cm = c["control_mean"]
    leads = [(h[1] - s["pub"]).days for s, h in hits if h]
    row = {"n": len(elig), "hits": k, **c,
           "lift": round(k / cm, 4) if cm else None,
           "hit_rate": round(k / len(elig), 4) if elig else None,
           "control_rate": round(cm / len(elig), 4) if elig else None,
           "median_lead_days": statistics.median(leads) if leads else None,
           "lead_iqr": quart(leads)}
    return row, [(s, h) for s, h in hits if h]


def quart(xs):
    if len(xs) < 4:
        return None
    q = statistics.quantiles(xs, n=4)
    return [q[0], q[2]]


def fmt(name, r):
    if not r["n"]:
        return f"{name:<46} n=0"
    lift = f"{r['lift']:.2f}" if r["lift"] else "  - "
    lead = r["median_lead_days"]
    return (f"{name:<46} n={r['n']:>5}  hits {r['hits']:>4} = {100*r['hit_rate']:>5.1f}%  control {r['control_mean']:>7.1f}"
            f" = {100*r['control_rate']:>5.1f}% [{r['control_min']}-{r['control_max']}]  lift {lift}"
            f"  draws>=hits {r['draws_ge_hits']}/{r['control_draws_n']}  median lead {lead if lead is not None else '-'}")


def case_record(s, h, **extra):
    """A dated case in the evidence format build_lane.py reads."""
    off, cd, rec, sim = h
    vf = viran_first(s["buyers"], rec[2], s["pub"], cd)
    c = {
        "buyer": s.get("buyer_name"), "buyer_id": sorted(s["buyers"]),
        "signal": {"notice": s["pubno"], "published": str(s["pub"]), "title": s["title"], "url": url(s["pubno"])},
        "tender": {"notice": rec[4], "published": str(cd), "title": rec[3], "url": url(rec[4])},
        "title_similarity": round(sim, 2), "offset_vs_predicted_days": off, "signal_lead_days": (cd - s["pub"]).days,
        "earliest_similar_pin": ({"notice": vf["notice"], "published": str(vf["date"]), "title": vf["title"],
                                  "url": vf["url"], "kind": vf["kind"]} if vf else None),
        "viran_earliest": str(vf["date"]) if vf else str(cd),
        "lead_vs_viran_days": ((vf["date"] if vf else cd) - s["pub"]).days,
    }
    c.update(extra)
    return c


class Report:
    def __init__(self, quiet=False):
        self.lines, self.quiet = [], quiet

    def __call__(self, s=""):
        if not self.quiet:
            print(s)
        self.lines.append(s)


def write_evidence(ev, script, results, lines, cases):
    ev.mkdir(parents=True, exist_ok=True)
    head = [f"run_at {dt.datetime.now().isoformat(timespec='seconds')}",
            f"command .venv/Scripts/python.exe -I {script}", ""]
    (ev / "summary.txt").write_text("\n".join(head + lines) + "\n", encoding="utf-8")
    (ev / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    (ev / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")


def check_against(ev, results, keys=("n", "hits", "control_mean", "control_max", "draws_ge_hits", "median_lead_days")):
    """Compare every row of a fresh run with ev/results.json. Return a list of differences."""
    rp = ev / "results.json"
    if not rp.exists():
        return [f"missing {rp.relative_to(ROOT)}: run the script once without --check"]
    stored = json.loads(rp.read_text(encoding="utf-8"))
    old = {r["id"]: r for r in stored["rows"]}
    errs = []
    for r in results["rows"]:
        o = old.get(r["id"])
        if o is None:
            errs.append(f"row {r['id']}: not in stored evidence")
            continue
        for k in keys:
            if r.get(k) != o.get(k):
                errs.append(f"row {r['id']}: {k} recomputed {r.get(k)} != stored {o.get(k)}")
    if set(old) - {r["id"] for r in results["rows"]}:
        errs.append(f"stored rows not recomputed: {sorted(set(old) - {r['id'] for r in results['rows']})}")
    return errs
