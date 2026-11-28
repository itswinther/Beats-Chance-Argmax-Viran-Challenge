"""Fit-out rule (Viran's example: "a new university building is going up: it will need furniture, lab
instruments, AV"):

  RULE  IF buyer B publishes a call for tenders (cn-standard) for building construction of a public
        building type (any CPV 45212* leisure/sport/culture, 45214* education/research, 45215* health/social,
        45216* emergency/law-enforcement buildings)
        THEN expect a fit-out call from B (same Y-tunnus): a CN with a CPV for furniture (391*), catering /
        kitchen equipment (3931*), AV and IT equipment (322*, 323*, 302*), laboratory / precision
        instruments (38*) or medical equipment (331*), and no construction CPV (45*)
        WITHIN 6 - 30 months (182 - 913 days) after the construction call.
  Own procurements only: signal and fit-out notices with at most 3 buyers (joint purchases of 40 towns
  would make every buyer "fit out" everything). Repeated construction calls of the same buyer within
  180 days count as one building (the first call is the signal).
  CONTROL 1  same signals, window anchored at a random date in [2021-01-01, OBS_END - 913 d], seeds 0..19.
  CONTROL 2  same buyers, random anchor dates whose window does NOT follow one of their construction calls
        (no signal of B in [q - 913, q - 182]); reported as a rate (n differs).
  BASE RATE  every FI buyer with an own CN 2021-26, random anchor date, same window.
Fixed before running (no tuning): CPV lists, 182-913 d window, <= 3 buyers, 180 d merge. Split: train =
signals 2021-22, test = 2023-24 (a 30-month window is observable only for signals up to 2024-05-28, so
2025-26 cannot be tested yet). Secondary rows: any 4521* building CPV; small buyers (< 50 own CNs);
"linked" (the fit-out title shares a distinctive word with the construction title; real titles only).

"with Hilma" rows: the target side also counts Hilma competition notices (national portal) of the same
buyer (buyer_id = Y-tunnus) from Viran's data/viran/notices.parquet, CPV from cpv_codes and lots[].cpv_codes.
That set is a sample of Hilma (about 1,200 FI competition notices 2018-09..2026-11), so it can only add hits;
the same index is used for the rule and its controls.

Inputs: data/ted/probe/{cn_2021_2022,cn_2023_2026,pin_2023_2026}.json, data/viran/notices.parquet,
        data/derived/lanes/miner.json (cross-check)
Writes evidence/backtest-fitout-2026-11-28/{summary.txt,results.json,cases.json}
Run: .venv/Scripts/python.exe -I scripts/backtest/fitout.py [--check]
"""
import argparse
import collections
import datetime as dt
import json
import pathlib
import random
import statistics
import sys

import duckdb

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from engine import control, hit_share, viran_first  # noqa: E402
from engine import (OBS_END, ROOT, Report, check_against, core_title, d, earliest_pin, load, quart,  # noqa: E402
                    stems, url, write_evidence)

EV = ROOT / "evidence/backtest-fitout-2026-11-28"
SCRIPT = "scripts/backtest/fitout.py"
DATA_START = dt.date(2021, 1, 1)
A, B = 182, 913
MAX_BUYERS = 3
MERGE_DAYS = 180
N_DRAWS = 20  # only for control 2 (a descriptive rate); the main control uses engine.control (1000 draws)
PUBLIC_BUILDING = ("45212", "45214", "45215", "45216")
ANY_BUILDING = ("4521",)
FIT = [("3931", "kitchen equipment"), ("391", "furniture"), ("322", "AV / telecom equipment"),
       ("323", "AV equipment"), ("302", "IT equipment"), ("331", "medical equipment"), ("38", "lab instruments")]
SMALL_BUYER = 50
GENERIC = {w[:6] for w in (
    "koulu koulun päiväkoti päiväkodin päiväkodi uudisrakennus uudisrakennuksen rakentaminen rakennus rakennuksen "
    "urakka kokonaisurakka urakan peruskorjaus peruskorjauksen laajennus laajennuksen hankinta hankinnat kalusteet "
    "kalusteiden kalustehankinta irtokalusteet irtokalustehankinta irtokalusteiden laitteet laitteiden laite "
    "varustelu varusteet keittiö keittiön kaupunki kaupungin kunta kunnan uusi uuden talo talon koulukeskus "
    "school building construction furniture equipment new project hanke hankkeen skola byggnad nybyggnad möbler "
    "inventaarion av-laitteet av-tekniikka tekniikka sairaala sairaalan terveysasema kampus kampuksen").split()}


def notices():
    seen, rows = set(), []
    for n in load("cn_2021_2022") + load("cn_2023_2026"):
        if n["publication-number"] in seen:
            continue
        seen.add(n["publication-number"])
        buyers = frozenset(n.get("buyer-identifier") or [])
        if not buyers or len(buyers) > MAX_BUYERS:
            continue
        cpv = [str(c) for c in (n.get("classification-cpv") or [])]
        t = core_title(n.get("notice-title"))
        rows.append(dict(date=d(n["publication-date"]), buyers=buyers, cpv=cpv, title=t or n.get("notice-title"),
                         real_title=t, pubno=n["publication-number"], buyer_name=n.get("buyer-name")))
    return rows


def fit_kind(cpv):
    if any(c.startswith("45") for c in cpv):
        return None
    for pre, kind in FIT:
        if any(c.startswith(pre) for c in cpv):
            return kind
    return None


def distinct(t):
    return {s for s in stems(t or "") if s not in GENERIC and len(s) >= 4} if t else set()


def run(quiet=False):
    out = Report(quiet)
    rows = notices()
    fit_by = collections.defaultdict(list)
    own_count = collections.Counter()
    for r in rows:
        for b in r["buyers"]:
            own_count[b] += 1
        k = fit_kind(r["cpv"])
        if k:
            r["kind"] = k
            for b in r["buyers"]:
                fit_by[b].append(r)
    for v in fit_by.values():
        v.sort(key=lambda r: r["date"])
    # Hilma competition notices from Viran's sample (target side only).
    con = duckdb.connect()
    hq = ("select notice_ref, published_at::date, buyer_id, title, url, "
          "list_distinct(flatten([coalesce(cpv_codes, []), "
          "coalesce(flatten(list_transform(coalesce(lots, []), lambda x: coalesce(x.cpv_codes, []))), [])])) "
          "from read_parquet(?) where source = ? and country = ? and notice_type = ? and buyer_id is not null")
    hrows = con.execute(hq, [(ROOT / "data/viran/notices.parquet").as_posix(), "hilma", "FI", "competition"]).fetchall()
    hdates = [r[1] for r in hrows if r[1]]
    fit_by_h = collections.defaultdict(list, {k: list(v) for k, v in fit_by.items()})
    n_hfit = 0
    for ref, pd_, bid, t, u, cpv in hrows:
        k = fit_kind([str(c) for c in (cpv or [])])
        if not k or not pd_:
            continue
        n_hfit += 1
        fit_by_h[bid].append(dict(date=pd_, buyers=frozenset([bid]), cpv=list(cpv), title=t, real_title=t, pubno=ref,
                                  url=u, kind=k, buyer_name=None))
    for v in fit_by_h.values():
        v.sort(key=lambda r: r["date"])
    IDX = {"cur": fit_by}

    def signals(prefixes):
        cand = sorted((r for r in rows if any(c.startswith(prefixes) for c in r["cpv"])), key=lambda r: r["date"])
        kept, last = [], {}
        for r in cand:
            key = r["buyers"]
            if key in last and (r["date"] - last[key]).days <= MERGE_DAYS:
                continue
            last[key] = r["date"]
            kept.append(r)
        return kept

    def fits_in(buyers, x, a=A, b=B, linked_to=None):
        res = []
        for bb in buyers:
            for f in IDX["cur"].get(bb, []):
                off = (f["date"] - x).days
                if a <= off <= b and (linked_to is None or (distinct(f["real_title"]) & linked_to)):
                    res.append(f)
        return sorted({f["pubno"]: f for f in res}.values(), key=lambda f: f["date"])

    hi_anchor = OBS_END - dt.timedelta(days=B)
    span = (hi_anchor - DATA_START).days

    def evaluate(sigs, linked=False):
        elig = [s for s in sigs if DATA_START <= s["date"] <= hi_anchor and (not linked or distinct(s["real_title"]))]
        lk = (lambda s: distinct(s["real_title"])) if linked else (lambda s: None)
        hits = [(s, fits_in(s["buyers"], s["date"], linked_to=lk(s))) for s in elig]
        hits = [(s, f) for s, f in hits if f]
        shares = [hit_share([(f["date"],) for f in fits_in(s["buyers"], s["date"], a=-10**5, b=10**5, linked_to=lk(s))],
                            DATA_START, hi_anchor, A, B) for s in elig]
        c = control(shares, len(hits))
        cm = c["control_mean"]
        leads = [(f[0]["date"] - s["date"]).days for s, f in hits]
        return {"n": len(elig), "hits": len(hits), **c,
                "lift": round(len(hits) / cm, 4) if cm else None,
                "hit_rate": round(len(hits) / len(elig), 4) if elig else None,
                "control_rate": round(cm / len(elig), 4) if elig else None,
                "median_lead_days": statistics.median(leads) if leads else None, "lead_iqr": quart(leads)}, hits, elig

    sig_pub, sig_any = signals(PUBLIC_BUILDING), signals(ANY_BUILDING)
    sig_dates = collections.defaultdict(list)
    for s in sig_any:
        for b in s["buyers"]:
            sig_dates[b].append(s["date"])

    def control2(elig):
        """Rate of fit-out in windows that do not follow a construction call of the same buyer."""
        got, tried = 0, 0
        for seed in range(N_DRAWS):
            rng = random.Random(1000 + seed)
            for s in elig:
                for _ in range(30):
                    q = DATA_START + dt.timedelta(days=rng.randrange(span + 1))
                    if not any(A <= (q - x).days <= B for b in s["buyers"] for x in sig_dates[b]):
                        tried += 1
                        got += bool(fits_in(s["buyers"], q))
                        break
        return round(got / tried, 4) if tried else None, tried

    # Base rate across all FI buyers with an own CN.
    buyers_all = sorted(own_count)
    base = [hit_share([(f["date"],) for f in fits_in([b], DATA_START, a=-10**5, b=10**5)], DATA_START, hi_anchor, A, B)
            for b in buyers_all]
    base_rate = round(statistics.mean(base), 4)  # exact expectation over random dates

    out(f"own CNs (<= {MAX_BUYERS} buyers) 2021-01..{OBS_END}: {len(rows)}; fit-out CNs: "
        f"{sum(len(v) for v in fit_by.values())} buyer-rows; buyers: {len(buyers_all)}")
    out(f"construction signals after merging repeats within {MERGE_DAYS} d: public building CPV {len(sig_pub)}, "
        f"any 4521* {len(sig_any)}; testable anchors {DATA_START} .. {hi_anchor} (window +{A}..+{B} d)")
    out(f"BASE RATE (all {len(buyers_all)} FI buyers, random date): {100*base_rate:.1f}% get a fit-out call in a random window")
    out()
    rows_out, hits_keep = [], {}
    splits = {"all": lambda s: True, "train 2021-22": lambda s: s["date"].year <= 2022,
              "test 2023-24": lambda s: s["date"].year >= 2023}
    for name, sigs in (("public-building", sig_pub), ("any-building", sig_any)):
        for sp, f in splits.items():
            for size, g in (("all buyers", lambda s: True),
                            ("small buyers", lambda s: max(own_count[b] for b in s["buyers"]) < SMALL_BUYER)):
                r, hits, elig = evaluate([s for s in sigs if f(s) and g(s)])
                c2, n2 = control2(elig) if (sp == "all") else (None, 0)
                rid = f"{name}/{sp}/{size}"
                row = {"id": rid, "window": f"+{A}..+{B} days after the construction call", **r,
                       "control2_rate_not_after_construction": c2, "control2_windows": n2, "base_rate_all_buyers": base_rate}
                rows_out.append(row)
                hits_keep[rid] = hits
                out(f"{rid:<40} n={r['n']:>4} hits {r['hits']:>4} = {100*(r['hit_rate'] or 0):5.1f}%  control "
                    f"{r['control_mean']:>6} = {100*(r['control_rate'] or 0):5.1f}% [{r['control_min']}-"
                    f"{r['control_max']}]  lift {r['lift']} draws>=hits {r['draws_ge_hits']}/1000  median lead {r['median_lead_days']} IQR {r['lead_iqr']}"
                    + (f"  | not-after-construction rate {100*c2:.1f}%" if c2 is not None else ""))
    # Same rows with Hilma fit-out notices added to the target side (rule and controls alike).
    out(f"with Hilma: Viran sample has {len(hrows)} FI Hilma competition notices with a buyer id, "
        f"{min(hdates)} .. {max(hdates)}, {n_hfit} of them fit-out by CPV "
        f"(per year: {dict(sorted(collections.Counter(x.year for x in hdates).items()))})")
    IDX["cur"] = fit_by_h
    for sp, f in splits.items():
        for size, g in (("all buyers", lambda s: True),
                        ("small buyers", lambda s: max(own_count[b] for b in s["buyers"]) < SMALL_BUYER)):
            r, hits, elig = evaluate([s for s in sig_pub if f(s) and g(s)])
            rid = f"public-building/{sp}/{size}/with Hilma"
            rows_out.append({"id": rid, "window": f"+{A}..+{B} days after the construction call", **r})
            out(f"{rid:<52} n={r['n']:>4} hits {r['hits']:>4} = {100*(r['hit_rate'] or 0):5.1f}%  control "
                f"{r['control_mean']:>6} [{r['control_min']}-{r['control_max']}]  lift {r['lift']} draws>=hits {r['draws_ge_hits']}/1000"
                f"  median lead {r['median_lead_days']}")
    r, hits, _ = evaluate(sig_pub, linked=True)
    rows_out.append({"id": "public-building/linked/with Hilma",
                     "window": f"+{A}..+{B} days, fit-out title shares a distinctive word", **r})
    out(f"{'public-building/linked/with Hilma':<52} n={r['n']:>4} hits {r['hits']:>4}  control {r['control_mean']}"
        f"  lift {r['lift']}  draws>=hits {r['draws_ge_hits']}/1000")
    hil_cases = []
    for s in sig_pub:
        dw = distinct(s["real_title"])
        if dw:
            for f in fits_in(s["buyers"], s["date"], linked_to=dw):
                if f["pubno"].startswith("hilma:"):
                    hil_cases.append((s, f))
                    break
    IDX["cur"] = fit_by
    out()
    r, hits, _ = evaluate(sig_pub, linked=True)
    rows_out.append({"id": "public-building/linked", "window": f"+{A}..+{B} days, fit-out title shares a distinctive word", **r})
    hits_keep["public-building/linked"] = hits
    out(f"{'public-building/linked (real titles only)':<40} n={r['n']:>4} hits {r['hits']:>4}  control {r['control_mean']}"
        f"  lift {r['lift']}  draws>=hits {r['draws_ge_hits']}/1000  median lead {r['median_lead_days']}")
    out()
    kinds = collections.Counter(f[0]["kind"] for s, f in hits_keep["public-building/all/all buyers"])
    out(f"first fit-out call by kind (public-building hits): {dict(kinds)}")

    # Dated cases: construction call with a real title -> fit-out call whose title names the same building,
    # 6-30 months later (any signal date; the window may be only partly observed for recent signals).
    cases = []
    linked_sigs = [(s, fits_in(s["buyers"], s["date"], linked_to=distinct(s["real_title"]))[:1])
                   for s in sig_pub if distinct(s["real_title"])]
    measured = [(s, f[:1]) for s, f in hits_keep["public-building/all/all buyers"]]
    done = set()
    for s, fl in linked_sigs + measured + [(s, [f]) for s, f in hil_cases]:
        dw = distinct(s["real_title"])
        for f in fl:
            if (s["pubno"], f["pubno"]) in done:
                continue
            done.add((s["pubno"], f["pubno"]))
            vf = viran_first(s["buyers"], stems(f["real_title"] or ""), s["date"], f["date"])
            cases.append({
                "buyer": s["buyer_name"], "buyer_id": sorted(s["buyers"]),
                "signal": {"notice": s["pubno"], "published": str(s["date"]), "title": s["real_title"] or s["title"], "url": url(s["pubno"]),
                           "cpv": s["cpv"]},
                "tender": {"notice": f["pubno"], "published": str(f["date"]), "title": f["real_title"] or f["title"],
                           "url": f.get("url") or url(f["pubno"]),
                           "cpv": f["cpv"], "kind": f["kind"]},
                "shared_words": sorted(dw & distinct(f["real_title"])), "title_similarity": None,
                "signal_lead_days": (f["date"] - s["date"]).days,
                "in_measured_population": DATA_START <= s["date"] <= hi_anchor,
                "linked": bool(dw & distinct(f["real_title"])),
                "target_source": "hilma" if f["pubno"].startswith("hilma:") else "ted",
                "small_buyer": max(own_count[b] for b in s["buyers"]) < SMALL_BUYER,
                "buyer_own_cns": max(own_count[b] for b in s["buyers"]),
                "earliest_similar_pin": ({"notice": vf["notice"], "published": str(vf["date"]), "title": vf["title"],
                                          "url": vf["url"], "kind": vf["kind"]} if vf else None),
                "viran_earliest": str(vf["date"]) if vf else str(f["date"]),
                "lead_vs_viran_days": ((vf["date"] if vf else f["date"]) - s["date"]).days})
    cases.sort(key=lambda c: (not c["linked"], not c["small_buyer"], c["buyer_own_cns"], -c["signal_lead_days"]))
    out(f"dated cases: {len(cases)} ({sum(c['linked'] for c in cases)} where the fit-out title names the same building; "
        f"the rest are measured hits: same buyer, 6-30 months later)")
    for c in cases[:12]:
        out(f"  {c['signal']['published']} {c['signal']['notice']:>12} -> {c['tender']['published']} {c['tender']['notice']:>12}"
            f" lead {c['signal_lead_days']:>4}d {c['tender']['kind']:<18} {c['shared_words']} own CNs {c['buyer_own_cns']}"
            f" | {str(c['buyer'])[:30]} | "
            f"{c['signal']['title'][:40]} -> {c['tender']['title'][:40]}")
    out()

    # Cross-check of the miner's fit-out cases (national Hilma notices) against TED.
    out("miner cases (data/derived/lanes/miner.json, rule miner-new-building-fitout) checked against the TED snapshot:")
    xc = []
    mp = ROOT / "data/derived/lanes/miner.json"
    miner = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {"cases": []}
    for c in miner["cases"]:
        if c["rule_id"] != "miner-new-building-fitout":
            continue
        bid = c["tender"].get("buyer_id")
        x, y = d(c["signal"]["date"]), d(c["tender"]["date"])
        ted_con = [r for r in rows if bid in r["buyers"] and any(p.startswith("45") for p in r["cpv"])
                   and abs((r["date"] - x).days) <= 60]
        ted_fit = [f for f in fit_by.get(bid, []) if abs((f["date"] - y).days) <= 60]
        verdict = ("both in TED" if ted_con and ted_fit else "construction in TED, fit-out national only" if ted_con
                   else "fit-out in TED, construction national only" if ted_fit else "neither in TED (national notices)")
        xc.append({"case_id": c["case_id"], "buyer_id": bid, "signal_date": str(x), "tender_date": str(y),
                   "ted_construction": [r["pubno"] for r in ted_con], "ted_fitout": [f["pubno"] for f in ted_fit],
                   "verdict": verdict, "in_window": A <= (y - x).days <= B})
        out(f"  {c['case_id'][:60]:<60} {x} -> {y} ({(y - x).days} d, in 6-30 mo window: {A <= (y - x).days <= B}): "
            f"{verdict} {[r['pubno'] for r in ted_con]} {[f['pubno'] for f in ted_fit]}")
    results = {"rows": rows_out, "base_rate_all_buyers": base_rate, "base_draws": base, "miner_crosscheck": xc,
               "inputs": ["data/ted/probe/cn_2021_2022.json", "data/ted/probe/cn_2023_2026.json",
                          "data/ted/probe/pin_2023_2026.json", "data/derived/lanes/miner.json"]}
    return results, out.lines, cases


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    results, lines, cases = run(quiet=args.check)
    if args.check:
        errs = check_against(EV, results)
        print("ok: fitout recomputes" if not errs else "fitout does NOT recompute:\n  " + "\n  ".join(errs))
        return 1 if errs else 0
    write_evidence(EV, SCRIPT, results, lines, cases)
    print("wrote", EV.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
