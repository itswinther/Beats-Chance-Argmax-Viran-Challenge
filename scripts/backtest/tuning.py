"""FP/FN tuning table: what to turn if you want fewer false positives or fewer false negatives.

Judges (Viran, Discord): "Best if you just explain what to tune if we want to get less FP or FN."
"False negatives are, until some extent, worse." This script measures that on the rules that beat chance
(data/derived/rules.json beats_chance true) plus retender-1m (the contract-end reference, watch tier),
with the shared engine (engine.evaluate: fair random-date control, seeded draws) and the existing data.
Nothing is fetched.

GRID, declared before the first run (one knob at a time around the published setting):
  title   title-stem Jaccard threshold of the later call: 0.3 / 0.5 / 0.8 (the published one is one of them)
  window  narrower / as published / wider:
            rerun-failed   +1..+60   -> +1..+30   / +1..+180      (days after the award notice)
            pin-to-cn      +1..+365  -> +1..+180  / +1..+545      (days after the PIN)
            miner-rerun    +1..+183  -> +1..+60   / +1..+365      (days after the cancellation notice)
            search PIN x2  +60..+365 -> +60..+180 / +30..+545     (days after the PIN)
            retender-1m    -270..+90 -> -180..+60 / -365..+180    (days around the stated contract end)
  tier    product level: Proven only (the five rules above at their published setting) vs Proven + Watch
          (adds the watch-tier expiry rules retender-1m and retender-title, R6 populations).
  Population per rule = the published one (rerun-failed / pin-to-cn / miner-rerun / retender-1m: all years
  as published; the two search rules: held-out 2025-26, as published). Each knob row also gets the train
  2023-24 and test 2025-26 halves so a direction can be checked on both. This table only DESCRIBES the knobs;
  no rule in the product is changed by it (that would be tuning on held-out years).
  in-house-law-transition is NOT in the grid: its control is 3 past seasons + difference-in-differences, not
  random-date draws (evidence/inhouse-2026-11-28/README.md); its knobs are described in words.

COLUMNS
  flags_per_year   signals that fire the rule per calendar year (eligible signals / years they span)
  precision        hits / flags (hit share of flags; 1 - precision = false-positive share). A lower bound:
                   the title matcher finds about 2 of 3 true re-tenders.
  recall_rule      hits / reachable, reachable = flags whose buyer DID publish a matching call (title-stem
                   Jaccard >= 0.3, the loosest grid value; same-buyer and other procedure as the rule)
                   at any time after the anchor's earliest window start and up to the end of the observation.
                   "Of the follow-up calls that really came, how many did the setting catch in its window."
  recall_market    distinct calls caught / all distinct Finnish TED calls for tenders (cn-standard with a
                   real eForms title) published in the observation 2023-10-01 .. 2026-11-27. Fixed
                   denominator, comparable across every row.
  lift, k/1000     hits / control mean; draws (of N) with control hits >= hits.
DRAWS  1000 for the published settings, 200 for the other grid rows (speed; said in every row).
Run:  .venv/Scripts/python.exe -I scripts/backtest/tuning.py [--check]
Writes evidence/tuning-2026-11-28.json and evidence/tuning-2026-11-28.txt
"""
import argparse
import datetime as dt
import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts/search"))
import engine  # noqa: E402
from engine import CN_START, DAY, OBS_END, core_title, d, evaluate, hit_share, jacc, load, stems  # noqa: E402

OUT_JSON = ROOT / "evidence/tuning-2026-11-28.json"
OUT_TXT = ROOT / "evidence/tuning-2026-11-28.txt"
SCRIPT = "scripts/backtest/tuning.py"
T_GRID = (0.3, 0.5, 0.8)
T_MIN = min(T_GRID)
PUB_DRAWS, GRID_DRAWS = 1000, 200
SPLITS = {"published": None, "train 2023-24": (2023, 2024), "test 2025-26": (2025, 2026)}


def loose_matches(*a, **k):
    k["thr"] = T_MIN
    return engine.matches(*a, **k)


# ---------- signal families (each loader keeps the published population, matches at T_MIN with sim) ----------

def fam_rerun():
    import rerun
    rerun.matches = loose_matches
    sigs = [s for s in rerun.load_signals() if s["cls"] == "failed"]
    return dict(sigs=sigs, anchor="pub", lo=lambda s, a, b: CN_START, years=None)


def fam_pin():
    pmc = json.loads((ROOT / "evidence/backtest-pin-to-cn-2026-11-28/input_pmc.json").read_text(encoding="utf-8"))["rows"]
    pins, seen = [], set()
    for n in sorted(load("pin_2023_2026") + pmc, key=lambda n: n["publication-date"]):  # as pin_to_cn.py
        t = core_title(n.get("notice-title"))
        if not t:
            continue
        buyers = frozenset(n.get("buyer-identifier") or [])
        key = (buyers, t.lower())
        if key in seen:
            continue
        seen.add(key)
        st = stems(t)
        pins.append(dict(pub=d(n["publication-date"]), buyers=buyers, st=st, title=t, pubno=n["publication-number"],
                         buyer_name=n.get("buyer-name"), ms=loose_matches(buyers, st, n.get("procedure-identifier"))))
    return dict(sigs=pins, anchor="pub", lo=lambda s, a, b: CN_START, years=None)


_AW = {}


def awards():
    import retender_variants as rv
    if "a" not in _AW:
        rv.matches = loose_matches
        _AW["a"] = rv.load_awards()
    return _AW["a"]


def fam_retender():
    import retender_variants as rv
    out = []
    for a in awards():
        prior = [m for m in a["prior"] if m[2] >= 0.5]  # population defined at the published T = 0.5
        cycle = any(cd < a["pub"] for cd, _, _ in prior)
        keep6 = not a["keskeytys"] and (not a["works"] or cycle)
        if (not a["failed"] and keep6 and a["year"] <= 2025 and a["value_eur"] is not None
                and a["value_eur"] >= 1e6 and not a["round_value"]):
            out.append(dict(a, n=None))
    return dict(sigs=out, anchor="end", lo=lambda s, a, b: rv.ctrl_range(s["pub"], a, b)[0], years=None)


def fam_retender_title():
    """Watch-tier R6/E population (retender-title), only for the tier row."""
    import retender_variants as rv
    out = []
    for a in awards():
        prior = [m for m in a["prior"] if m[2] >= 0.5]
        cycle = any(cd < a["pub"] for cd, _, _ in prior)
        if not a["failed"] and not a["keskeytys"] and (not a["works"] or cycle) and a["year"] <= 2025:
            out.append(dict(a, n=None))
    return dict(sigs=out, anchor="end", lo=lambda s, a, b: rv.ctrl_range(s["pub"], a, b)[0], years=None)


def fam_miner():
    """As scripts/backtest/miner_discontinued.py (TED + Viran targets), matches kept at T_MIN with sim."""
    import collections
    import duckdb
    import miner_discontinued as md
    con = duckdb.connect()
    N = md.N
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
    sigs, seen = [], set()
    for tid, ref, pd_, bid, t, u, nt in sig_rows:
        if tid in seen:
            continue
        seen.add(tid)
        ct = md.clean(core_title(t) or t)
        st = stems(ct)
        own = hist.get(tid, set())
        ms = []
        for cd, _, cst, tt, pno in engine.cn_index().get(bid, []):
            s = jacc(st, cst)
            if pno not in own and s >= T_MIN:
                ms.append((cd, (cd, None, cst, tt, pno), s))
        for vd, t2, cst, tt, vref, vu in vby.get(bid, []):
            s = jacc(st, cst)
            if t2 != tid and s >= T_MIN:
                ms.append((vd, (vd, None, cst, tt, vref), s))
        sigs.append(dict(pub=pd_, buyers=frozenset([bid]), title=ct, pubno=ref, ms=ms))
    return dict(sigs=sigs, anchor="pub", lo=lambda s, a, b: CN_START, years=None)


# ---------- search rules run through the rule language itself ----------

def search_rule(rid):
    rules = json.loads((ROOT / "data/derived/rules.json").read_text(encoding="utf-8"))["rules"]
    fin = json.loads((ROOT / "evidence/rule-search-2026-11-28/final_test.json").read_text(encoding="utf-8"))["finalists"]
    name = next(r for r in rules if r["rule_id"] == rid)["name"]
    return next(f["rule"] for f in fin if f["name"] == name)


RULES = [
    dict(id="rerun-failed", fam=fam_rerun, T=0.5, W=(1, 60), Wn=(1, 30), Ww=(1, 180), tier="proven"),
    dict(id="pin-to-cn", fam=fam_pin, T=0.5, W=(1, 365), Wn=(1, 180), Ww=(1, 545), tier="proven"),
    dict(id="miner-rerun", fam=fam_miner, T=0.5, W=(1, 183), Wn=(1, 60), Ww=(1, 365), tier="proven"),
    dict(id="search-pin-in-it-and-software-same-field", search=True, T=0.3, W=(60, 365), Wn=(60, 180),
         Ww=(30, 545), tier="proven"),
    dict(id="search-pin-in-consulting-and-social", search=True, T=0.3, W=(60, 365), Wn=(60, 180),
         Ww=(30, 545), tier="proven"),
    dict(id="retender-1m", fam=fam_retender, T=0.5, W=(-270, 90), Wn=(-180, 60), Ww=(-365, 180), tier="watch"),
]
WATCH_EXTRA = [dict(id="retender-title", fam=fam_retender_title, T=0.5, W=(-270, 90), tier="watch")]


def market_calls():
    """All distinct FI TED calls with a real title published in the observation (recall_market denominator)."""
    return {rec[4] for recs in engine.cn_index().values() for rec in recs if CN_START <= rec[0] <= OBS_END}


def eval_family(fam, T, W, years, draws, also=()):
    """Evaluate one setting; returns (row, shares, caught call ids, hits). `also`: windows the signal must be
    eligible for as well (the common signal set of a rule's knob rows)."""
    a, b = W
    sigs = []
    for s in fam["sigs"]:
        if years and not years[0] <= s["pub"].year <= years[1]:
            continue
        p = s["pub"] if fam["anchor"] == "pub" else s["e"]
        lo, hi = fam["lo"](s, a, b), OBS_END - b * DAY
        if not lo <= p <= hi:
            continue
        if any(not fam["lo"](s, *w) <= p <= OBS_END - w[1] * DAY for w in also):
            continue
        ms = [m for m in s["ms"] if m[2] >= T]
        reach = any(m[0] >= p + min(a, 0) * DAY and m[0] > s["pub"] for m in s["ms"])  # loosest T, any time later
        sigs.append(dict(s, p=p, lo=lo, hi=hi, ms=ms, reach=reach))
    row, hits = evaluate(sigs, a, b, draws)
    shares = [hit_share(s["ms"], s["lo"], s["hi"], a, b) for s in sigs]
    caught = {h[2][4] for _, h in hits}
    reach = sum(s["reach"] for s in sigs)
    span = years_spanned([s["pub"] for s in sigs])
    return finish(row, reach, caught, span, draws), shares, caught, hits


def eval_search(D, rule, T, W, split, draws, also=()):
    import rulelang as R
    r = json.loads(json.dumps(rule))
    r["window"] = list(W)
    r["target"]["title_sim_min"] = T
    loose = json.loads(json.dumps(r))
    loose["target"]["title_sim_min"] = T_MIN
    _, _, sigs = R.run_rule(D, r, {"train 2023-24": "train"}.get(split, "test"))
    sigs = [s for s in sigs if all(CN_START - w[0] * DAY <= s["p"] <= OBS_END - w[1] * DAY for w in also)]
    row, hits = evaluate(sigs, W[0], W[1], draws)
    # reachable: same signals, loosest title threshold, any later call
    reach = 0
    for s in sigs:
        lm = R.target_matches(D, loose, s)
        reach += any(m[0] >= s["p"] + min(W[0], 0) * DAY and m[0] > s["pub"] for m in lm)
    shares = [hit_share(s["ms"], s["lo"], s["hi"], W[0], W[1]) for s in sigs]
    caught = {h[2][4] for _, h in hits}
    return finish(row, reach, caught, years_spanned([s["pub"] for s in sigs]), draws), shares, caught, hits


def years_spanned(dates):
    if not dates:
        return None
    return max((max(dates) - min(dates)).days + 1, 182) / 365.25


def finish(row, reach, caught, span, draws):
    return {"n": row["n"], "hits": row["hits"], "flags_per_year": round(row["n"] / span, 1) if span else None,
            "precision": row["hit_rate"],
            "precision_beyond_chance": round((row["hits"] - row["control_mean"]) / row["n"], 4) if row["n"] else None,
            "fp_share": round(1 - row["hit_rate"], 4) if row["hit_rate"] is not None else None,
            "reachable": reach, "recall_rule": round(row["hits"] / reach, 4) if reach else None,
            "calls_caught": len(caught), "control_mean": row["control_mean"], "control_max": row["control_max"],
            "lift": row["lift"], "draws_ge_hits": row["draws_ge_hits"], "draws": draws,
            "median_lead_days": row["median_lead_days"]}


def settings(spec):
    T, W = spec["T"], spec["W"]
    out = [("published", T, W), ("published, common signals", T, W)]
    for t in T_GRID:
        if t != T:
            out.append((f"title >= {t}", t, W))
    out.append((f"window narrower {spec['Wn'][0]:+d}..{spec['Wn'][1]:+d} d", T, spec["Wn"]))
    out.append((f"window wider {spec['Ww'][0]:+d}..{spec['Ww'][1]:+d} d", T, spec["Ww"]))
    return out


def run():
    import rulelang as R
    D = None
    market = market_calls()
    res = {"run_at": dt.datetime.now().isoformat(timespec="seconds"), "command": f".venv/Scripts/python.exe -I {SCRIPT}",
           "grid_declared_in": SCRIPT, "market_calls": len(market),
           "draws": {"published": PUB_DRAWS, "other grid rows": GRID_DRAWS}, "rules": [], "tier": None}
    pub_parts = {}
    for spec in RULES + WATCH_EXTRA:
        if spec.get("search"):
            if D is None:
                D = R.Data()
            rule = search_rule(spec["id"])
            def ev(T, W, split, draws, also=(), rule=rule):
                return eval_search(D, rule, T, W, split, draws, also)
        else:
            fam = spec["fam"]()
            def ev(T, W, split, draws, also=(), fam=fam):
                return eval_family(fam, T, W, SPLITS[split] if split else None, draws, also)
        if spec in WATCH_EXTRA:
            r, sh, cg, _ = ev(spec["T"], spec["W"], None, PUB_DRAWS)
            pub_parts[spec["id"]] = (spec["tier"], r, sh, cg)
            continue
        rows = []
        common = (spec["W"], spec["Wn"], spec["Ww"])
        for label, T, W in settings(spec):
            draws = PUB_DRAWS if label == "published" else GRID_DRAWS
            also = () if label == "published" else common
            r, sh, cg, hits = ev(T, W, None, draws, also)
            row = {"setting": label, "title_min": T, "window": list(W),
                   "signals": "published population" if label == "published" else
                   "common set: signals eligible under all three windows", **r}
            for sp in ("train 2023-24", "test 2025-26"):
                rr, *_ = ev(T, W, sp, GRID_DRAWS, also)
                row[sp] = {k: rr[k] for k in ("n", "hits", "control_mean", "lift", "draws_ge_hits")}
            row["recall_market"] = round(len(cg) / len(market), 5)
            rows.append(row)
            if label == "published":
                pub_parts[spec["id"]] = (spec["tier"], r, sh, cg)
        res["rules"].append({"rule_id": spec["id"], "published": {"title_min": spec["T"], "window": list(spec["W"])},
                             "rows": rows})
    # tier: pooled flags of the rules at their published setting
    tiers = {}
    for name, keep in (("Proven only", {"proven"}), ("Proven + Watch", {"proven", "watch"})):
        parts = [v for v in pub_parts.values() if v[0] in keep]
        n = sum(p[1]["n"] for p in parts)
        k = sum(p[1]["hits"] for p in parts)
        c = engine.control([x for p in parts for x in p[2]], k, PUB_DRAWS)
        caught = set().union(*[p[3] for p in parts])
        tiers[name] = {"rules": sorted(i for i, v in pub_parts.items() if v[0] in keep),
                       "flags_per_year": round(sum(p[1]["flags_per_year"] or 0 for p in parts), 1),
                       "n": n, "hits": k, "precision": round(k / n, 4), "control_mean": c["control_mean"],
                       "lift": round(k / c["control_mean"], 4), "draws_ge_hits": c["draws_ge_hits"], "draws": PUB_DRAWS,
                       "calls_caught": len(caught), "recall_market": round(len(caught) / len(market), 5)}
    res["tier"] = tiers
    res["inhouse_law_transition"] = INHOUSE_WORDS
    return res


INHOUSE_WORDS = ("Not in the random-draw grid: its control is the same (buyer, service) pairs in the same calendar "
                 "window of 3 past seasons plus difference-in-differences against non-register buyers "
                 "(evidence/inhouse-2026-11-28/backtest_register.json). Knobs, in words: for fewer false positives "
                 "keep only register pairs whose planned replacement is 'Kilpailutus' with a target date <= 2027 "
                 "(the published 'planned_tender_by_2027' population) and narrow the class -> CPV mapping; for fewer "
                 "false negatives take all register pairs, widen the CPV mapping to the 2-digit division, and count "
                 "Hilma (national) calls and market consultations as well as TED.")


def fmt_row(r):
    lift = f"{r['lift']:.2f}" if r["lift"] else "-"
    bc = f"{100*r['precision_beyond_chance']:.1f}%" if r["precision_beyond_chance"] is not None else "-"
    rec = f"{100*r['recall_rule']:.0f}%" if r["recall_rule"] is not None else "-"
    return (f"  {r['setting']:<32} flags/yr {r['flags_per_year']:>6}  n {r['n']:>5}  hits {r['hits']:>4}  "
            f"precision {100*r['precision']:5.1f}% (beyond chance {bc})  recall(rule) {rec:>4} of {r['reachable']}  "
            f"recall(market) {100*r['recall_market']:.2f}%  control {r['control_mean']:.1f}  lift {lift}  "
            f"draws>=hits {r['draws_ge_hits']}/{r['draws']}  median lead {r['median_lead_days']}  "
            f"| train lift {r['train 2023-24']['lift']} test lift {r['test 2025-26']['lift']}")


def sentence(rule):
    rows = {r["setting"]: r for r in rule["rows"]}
    p = rows["published, common signals"]
    others = [r for r in rule["rows"] if not r["setting"].startswith("published")]

    def desc(r):
        lf = f"{r['lift']:.2f}" if r["lift"] else "-"
        return (f"{r['setting']} (precision {100*p['precision']:.0f}% -> {100*r['precision']:.0f}%, beyond chance "
                f"{100*p['precision_beyond_chance']:.0f}% -> {100*r['precision_beyond_chance']:.0f}%, recall "
                f"{100*(p['recall_rule'] or 0):.0f}% -> {100*(r['recall_rule'] or 0):.0f}%, lift {p['lift']:.2f} -> "
                f"{lf}, {r['draws_ge_hits']}/{r['draws']} draws >= hits, median lead "
                f"{p['median_lead_days']} -> {r['median_lead_days']} d)")
    # fewer FP = most flags followed by a call the signal explains (chance-corrected precision);
    # fewer FN = highest share of the calls that really came caught in the window
    fp = max(others, key=lambda r: (r["precision_beyond_chance"] or -1))
    fn = max(others, key=lambda r: (r["recall_rule"] or 0, r["lift"] or 0))
    fp_txt = (desc(fp) if (fp["precision_beyond_chance"] or -1) > (p["precision_beyond_chance"] or -1)
              else f"keep the published setting, no knob raises the chance-corrected precision; the closest is {desc(fp)}")
    w = rule["published"]["window"]
    return (f"{rule['rule_id']} (published: title >= {rule['published']['title_min']}, window {w[0]:+d}..{w[1]:+d} d; "
            f"knobs compared on the {p['n']} signals eligible under every window): For fewer false positives: "
            f"{fp_txt}; for fewer false negatives: {desc(fn)}.")


def text(res):
    L = [f"run_at {res['run_at']}", f"command {res['command']}",
         f"FP/FN tuning table. Grid declared in the docstring of {SCRIPT} before running. Draws: 1000 for the "
         f"published setting, 200 for other grid rows and for the train/test halves.",
         "precision = hits / flags (1 - FP share; lower bound, title matcher finds ~2 of 3 re-tenders); "
         "recall(rule) = hits / flags whose buyer did publish a matching call (Jaccard >= 0.3) later; "
         f"precision beyond chance = (hits - control mean) / flags; "
         "rows after 'published' use the common signal set (eligible under all three windows) so knobs compare fairly; "
         f"recall(market) = distinct calls caught / {res['market_calls']} FI TED calls 2023-10-01..2026-11-27.", ""]
    L.append("READING: loosening (wider window, title >= 0.3) raises precision AND recall as literally counted, but "
             "the extra hits are mostly ones a random date also gets (lift and precision beyond chance fall). So "
             "'fewer FP' here means fewer flags whose call chance alone explains: narrow the window. 'Fewer FN' means "
             "catching more of the calls that really came: widen the window or loosen the title match. Volume "
             "(flags per year) moves only with the tier or the signal filter, not with these two knobs.")
    L.append("PLAIN SENTENCES (fewer FP = the knob with the highest precision beyond chance; fewer FN = the knob "
             "with the highest recall):")
    for r in res["rules"]:
        L.append("- " + sentence(r))
    t = res["tier"]
    po, pw = t["Proven only"], t["Proven + Watch"]
    L.append(f"- product tier: For fewer false positives: show Proven only ({po['flags_per_year']} flags/yr, precision "
             f"{100*po['precision']:.0f}%, lift {po['lift']}, {po['draws_ge_hits']}/1000); for fewer false negatives: "
             f"Proven + Watch ({pw['flags_per_year']} flags/yr, precision {100*pw['precision']:.0f}%, lift {pw['lift']}, "
             f"calls caught {pw['calls_caught']} vs {po['calls_caught']}, recall(market) {100*pw['recall_market']:.2f}% vs "
             f"{100*po['recall_market']:.2f}%).")
    L.append("- inhouse-law-transition: " + res["inhouse_law_transition"])
    L.append("")
    for r in res["rules"]:
        L.append(f"{r['rule_id']} (published: title >= {r['published']['title_min']}, window {r['published']['window']})")
        for row in r["rows"]:
            L.append(fmt_row(row))
        L.append("")
    L.append("tier (pooled, published settings)")
    for k, v in t.items():
        L.append(f"  {k:<16} rules {', '.join(v['rules'])}")
        L.append(f"  {'':<16} flags/yr {v['flags_per_year']}  n {v['n']}  hits {v['hits']}  precision "
                 f"{100*v['precision']:.1f}%  control {v['control_mean']}  lift {v['lift']}  draws>=hits "
                 f"{v['draws_ge_hits']}/1000  calls caught {v['calls_caught']}  recall(market) {100*v['recall_market']:.2f}%")
    return "\n".join(L) + "\n"


KEYS = ("n", "hits", "control_mean", "draws_ge_hits", "median_lead_days", "reachable", "calls_caught")


def check(res):
    if not OUT_JSON.exists():
        return [f"missing {OUT_JSON.relative_to(ROOT)}: run without --check first"]
    old = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    errs = []
    om = {(r["rule_id"], row["setting"]): row for r in old["rules"] for row in r["rows"]}
    for r in res["rules"]:
        for row in r["rows"]:
            o = om.get((r["rule_id"], row["setting"]))
            if o is None:
                errs.append(f"{r['rule_id']} / {row['setting']}: not in stored evidence")
                continue
            for k in KEYS:
                if row.get(k) != o.get(k):
                    errs.append(f"{r['rule_id']} / {row['setting']}: {k} recomputed {row.get(k)} != stored {o.get(k)}")
    for k, v in res["tier"].items():
        for kk in ("n", "hits", "control_mean", "calls_caught"):
            if v[kk] != old["tier"][k][kk]:
                errs.append(f"tier {k}: {kk} recomputed {v[kk]} != stored {old['tier'][k][kk]}")
    return errs


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    res = run()
    if args.check:
        errs = check(res)
        print("ok: tuning table recomputes" if not errs else "tuning table does NOT recompute:\n  " + "\n  ".join(errs))
        return 1 if errs else 0
    OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    OUT_TXT.write_text(text(res), encoding="utf-8")
    print(text(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
