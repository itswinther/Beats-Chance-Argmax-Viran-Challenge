"""Shared backtest engine for the rule lane (re-tender variants, re-run, PIN -> CN).

One question for every rule: a signal s (buyer B, title, date) predicts a date p.
  HIT      a call for tenders (cn-standard) from B (same Y-tunnus), another procedure, title-stem
           Jaccard >= T, published in [p + a, p + b].
  CONTROL  the same signals with p replaced by a random date in the signal's eligible range [lo, hi]
           (fixed seeds 0..N-1, so every number recomputes exactly).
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

N_DRAWS = 20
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
    ctrl = []
    for seed in range(draws):
        rng = random.Random(seed)
        c = 0
        for s in elig:
            q = s["lo"] + dt.timedelta(days=rng.randrange((s["hi"] - s["lo"]).days + 1))
            c += bool(in_window(s["ms"], q, a, b))
        ctrl.append(c)
    cm = statistics.mean(ctrl) if ctrl else 0.0
    leads = [(h[1] - s["pub"]).days for s, h in hits if h]
    row = {"n": len(elig), "hits": k, "control_draws": ctrl, "control_mean": round(cm, 2),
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
            f" = {100*r['control_rate']:>5.1f}% [{min(r['control_draws'])}-{max(r['control_draws'])}]  lift {lift}"
            f"  median lead {lead if lead is not None else '-'}")


def case_record(s, h, **extra):
    """A dated case in the evidence format build_lane.py reads."""
    off, cd, rec, sim = h
    pin = earliest_pin(s["buyers"], rec[2], s["pub"], cd)
    c = {
        "buyer": s.get("buyer_name"), "buyer_id": sorted(s["buyers"]),
        "signal": {"notice": s["pubno"], "published": str(s["pub"]), "title": s["title"], "url": url(s["pubno"])},
        "tender": {"notice": rec[4], "published": str(cd), "title": rec[3], "url": url(rec[4])},
        "title_similarity": round(sim, 2), "offset_vs_predicted_days": off, "signal_lead_days": (cd - s["pub"]).days,
        "earliest_similar_pin": ({"notice": pin[1], "published": str(pin[0]), "title": pin[2], "url": url(pin[1])}
                                 if pin else None),
        "viran_earliest": str(pin[0]) if pin else str(cd),
        "lead_vs_viran_days": ((pin[0] if pin else cd) - s["pub"]).days,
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


def check_against(ev, results, keys=("n", "hits", "control_draws", "median_lead_days")):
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
