"""Re-tender rule variants: can we beat plain "contract end E" (v1, lift 1.15)?

Every variant is the v1 question (same buyer, other procedure, title-stem Jaccard >= 0.5, CN after the
award) with a different predicted date or population, each against its own random-date control
(same signals, random date in the same eligible range, seeds 0..19).

Leakage rule, fixed before any variant was run: anything learned (the calibrated window) is learned on
awards published 2023-2024 ("train") and the number we report is on awards published 2025-2026 ("test").
Variants with nothing learned are reported on both halves and pooled.

  R0  plain E, window E-270 .. E+90                           (v1; the "all 2023-25" row must equal 95/634)
  R1  conditional timing: among awards that DO get a similar CN later, |first CN - E| vs |first CN - random|
  R2  calibrated window: centre E + m, m = median offset (closest similar CN within E +- 365 d) on train;
      half-width 60 d (primary) and 90 d
  R3  end + renewals: E' = E + 12 months x renewal-maximum-lot ("1+1 vuotta" is the common pattern);
      R3b E + 12 months (first option only). Same signals as plain E, both windows observable.
  R3m contract modification (can-modif, same procedure id) that moves the end later: E_mod vs E
  R4  rare needs: no similar-title CN from the buyer in the 730 days before the award (data from 2023-10)
  R5  size: notice total value (BT-161, EUR) >= 1M vs < 1M

Inputs: data/ted/probe/{can_2023_2025,can_2026,cn_2023_2026,pin_2023_2026}.json,
        evidence/backtest-retender-variants-2026-11-28/{input_can_values,input_can_modif}.json
Writes evidence/backtest-retender-variants-2026-11-28/{summary.txt,results.json,cases.json}
Fixes after the advisory red team (12:19, 11:55), applied to every row:
  * FAIR control: rule and control dates must have their whole window after the award notice
    (engine.fair_lo); before this, control dates in the first months lost part of their window.
  * 1000 control draws (engine.control), "draws >= hits" reported.
  * failed procedures (a lot BT-142 = clos-nw, from evidence/backtest-rerun-2026-11-28/input_can_results.json)
    are excluded from every row: they are re-runs (rule rerun-failed), not expiries. Row REPRO keeps them,
    to reproduce the advisory's fair-control number for the old retender-1m population.
  * R6/>=1M-noround drops round placeholder values (exactly EUR 1, 2, 5 or 10 M).
Run: .venv/Scripts/python.exe -I scripts/backtest/retender_variants.py [--check]
"""
import argparse
import collections
import datetime as dt
import json
import pathlib
import random
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from engine import fair_lo  # noqa: E402
from engine import (CN_START, DAY, N_DRAWS, OBS_END, ROOT, Report, case_record, check_against,  # noqa: E402
                    core_title, d, evaluate, fmt, load, matches, predicted_end, stems, write_evidence)

EV = ROOT / "evidence/backtest-retender-variants-2026-11-28"
SCRIPT = "scripts/backtest/retender_variants.py"
BASE_W = (-270, 90)


def ctrl_range(pub, a, b, gap=30):
    return fair_lo(max(pub + gap * DAY, CN_START - a * DAY), pub, a), OBS_END - b * DAY


ROUND_VALUES = {1e6, 2e6, 5e6, 1e7}


def failed_awards():
    p = ROOT / "evidence/backtest-rerun-2026-11-28/input_can_results.json"
    return {r["publication-number"] for r in json.loads(p.read_text(encoding="utf-8"))["rows"]
            if "clos-nw" in (r.get("BT-142-LotResult") or [])}


def load_awards():
    failed = failed_awards()
    vals = {r["publication-number"]: r for r in json.loads((EV / "input_can_values.json").read_text(encoding="utf-8"))["rows"]}
    mods = collections.defaultdict(list)
    for m in json.loads((EV / "input_can_modif.json").read_text(encoding="utf-8"))["rows"]:
        if m.get("procedure-identifier"):
            mods[m["procedure-identifier"]].append(m)
    awards, seen = [], set()
    for n in load("can_2023_2025") + load("can_2026"):
        t = core_title(n.get("notice-title"))
        if not t:
            continue
        e, how = predicted_end(n)
        pub = d(n["publication-date"])
        if not e or e <= pub:
            continue
        buyers = frozenset(n.get("buyer-identifier") or [])
        key = (buyers, t.lower(), e)
        if key in seen:
            continue
        seen.add(key)
        ren = [int(x) for x in (n.get("renewal-maximum-lot") or []) if str(x).isdigit()]
        v = vals.get(n["publication-number"], {})
        val, cur = v.get("BT-161-NoticeResult"), v.get("BT-161-NoticeResult-Currency")
        val = float(val[0] if isinstance(val, list) else val) if val else None
        cur = (cur[0] if isinstance(cur, list) else cur) if cur else None
        pid = n.get("procedure-identifier")
        mod_end, mod_pub = None, None
        for m in mods.get(pid, []) if pid else []:
            mp = d(m["publication-date"])
            me, _ = predicted_end(m)
            if mp > pub and me and me > e and (mod_end is None or me > mod_end):
                mod_end, mod_pub, mod_no = me, mp, m["publication-number"]
        st = stems(t)
        awards.append(dict(
            n=n, pub=pub, e=e, how=how, buyers=buyers, st=st, pid=pid, title=t, pubno=n["publication-number"],
            buyer_name=n.get("buyer-name"), year=pub.year, renewals=max(ren) if ren else 0,
            value_eur=val if cur == "EUR" else None, mod_end=mod_end, mod_pub=mod_pub,
            mod_no=mod_no if mod_end else None,
            ms=matches(buyers, st, pid, after=pub),
            prior=matches(buyers, st, pid),  # for R4 (all similar CNs, any date)
            works=any(str(c).startswith("45") for c in (n.get("classification-cpv") or [])) or "urakka" in t.lower(),
            keskeytys=t.lower().lstrip().startswith(("keskeytysilmoitus", "keskeytetty")),
            failed=n["publication-number"] in failed,
            round_value=(val if cur == "EUR" else None) in ROUND_VALUES,
        ))
    return awards


def sig(a, p, w=BASE_W, gap=30, pub=None):
    lo, hi = ctrl_range(pub or a["pub"], w[0], w[1], gap)
    return {**a, "p": p, "lo": lo, "hi": hi}


def run(quiet=False):
    out = Report(quiet)
    awards_all = load_awards()
    awards = [a for a in awards_all if not a["failed"]]
    rows, cases = [], []
    splits = {"all 2023-25": lambda a: a["year"] <= 2025, "train 2023-24": lambda a: a["year"] <= 2024,
              "test 2025-26": lambda a: a["year"] >= 2025}
    out(f"failed procedures (a lot closed with no winner) excluded from every row below except REPRO: "
        f"{len(awards_all) - len(awards)} of {len(awards_all)}")
    out(f"usable awards (real title, stated end after publication, deduplicated): {len(awards)} "
        f"(2023-24: {sum(a['year'] <= 2024 for a in awards)}, 2025-26: {sum(a['year'] >= 2025 for a in awards)})")
    out(f"CN observation {CN_START} .. {OBS_END}; title-stem Jaccard >= 0.5; control = random date, {N_DRAWS} draws")
    out()

    def row(rid, label, sigs, w, **extra):
        r, hits = evaluate(sigs, w[0], w[1])
        r = {"id": rid, "label": label, "window": f"{w[0]:+d}/{w[1]:+d} days around predicted date", **extra, **r}
        rows.append(r)
        out(fmt(f"{rid} {label}", r))
        return r, hits

    # R0 plain E
    out("R0 plain end date E, window E-270..E+90")
    r0 = {}
    for sp, f in splits.items():
        r0[sp] = row(f"R0/{sp}", f"plain E ({sp})", [sig(a, a["e"]) for a in awards if f(a)], BASE_W)
    out()

    # R1 conditional timing
    out("R1 conditional timing: awards (eligible as in R0) that get a similar CN later; error = first such CN - date")
    for sp, f in splits.items():
        cond = [s for s in (sig(a, a["e"]) for a in awards if f(a)) if s["lo"] <= s["p"] <= s["hi"] and s["ms"]]
        er = [(min(cd for cd, _, _ in s["ms"]) - s["e"]).days for s in cond]
        ec = []
        for seed in range(N_DRAWS):
            rng = random.Random(seed)
            for s in cond:
                q = s["lo"] + dt.timedelta(days=rng.randrange((s["hi"] - s["lo"]).days + 1))
                ec.append((min(cd for cd, _, _ in s["ms"]) - q).days)

        def stats(xs):
            ab = [abs(x) for x in xs]
            return {"median_abs_error_days": statistics.median(ab) if ab else None,
                    "share_within_60d": round(sum(x <= 60 for x in ab) / len(ab), 4) if ab else None,
                    "share_within_90d": round(sum(x <= 90 for x in ab) / len(ab), 4) if ab else None,
                    "median_signed_days": statistics.median(xs) if xs else None}
        sr, sc = stats(er), stats(ec)
        rows.append({"id": f"R1/{sp}", "label": f"conditional timing ({sp})", "n": len(cond),
                     "rule": sr, "control": sc, "hits": None, "control_draws": None, "median_lead_days": None})
        out(f"R1/{sp:<14} n={len(cond):>4}  rule: median |err| {sr['median_abs_error_days']} d, within 60 d "
            f"{100*(sr['share_within_60d'] or 0):.1f}%, within 90 d {100*(sr['share_within_90d'] or 0):.1f}%, signed median "
            f"{sr['median_signed_days']}  | control: median |err| {sc['median_abs_error_days']} d, within 60 d "
            f"{100*(sc['share_within_60d'] or 0):.1f}%, within 90 d {100*(sc['share_within_90d'] or 0):.1f}%")
    out()

    # R2 calibrated window, learned on train only
    train = [s for s in (sig(a, a["e"]) for a in awards if a["year"] <= 2024) if s["lo"] <= s["p"] <= s["hi"]]
    offs = []
    for s in train:
        near = [(cd - s["e"]).days for cd, _, _ in s["ms"] if abs((cd - s["e"]).days) <= 365]
        if near:
            offs.append(min(near, key=abs))
    m = round(statistics.median(offs))
    out(f"R2 calibrated window: learned on train 2023-24 only: m = median offset of the closest similar CN within "
        f"E+-365 d = {m} d (from {len(offs)} awards)")
    r2 = {}
    for h in (60, 90):
        w = (m - h, m + h)
        for sp in ("train 2023-24", "test 2025-26"):
            f = splits[sp]
            r2[(h, sp)] = row(f"R2/h{h}/{sp}", f"E{m:+d} +-{h} d ({sp}{', in-sample' if 'train' in sp else ''})",
                              [sig(a, a["e"], w) for a in awards if f(a)], w, learned_m=m, half_width=h)
    out()

    # R3 renewals: same signals, both windows observable
    out("R3 end + renewals (renewal-maximum-lot > 0); tested = awards where E and E' windows are both observable")
    for sp, f in splits.items():
        sub = [a for a in awards if f(a) and a["renewals"] > 0]
        both = []
        for a in sub:
            e2 = a["e"] + dt.timedelta(days=round(365.25 * a["renewals"]))
            s1, s2 = sig(a, a["e"]), sig(a, e2)
            if s1["lo"] <= s1["p"] <= s1["hi"] and s2["lo"] <= s2["p"] <= s2["hi"]:
                both.append(a)
        row(f"R3/E/{sp}", f"plain E, awards with renewals ({sp})", [sig(a, a["e"]) for a in both], BASE_W)
        row(f"R3/E+R/{sp}", f"E + 12 mo x max renewals ({sp})",
            [sig(a, a["e"] + dt.timedelta(days=round(365.25 * a["renewals"]))) for a in both], BASE_W)
        row(f"R3/E+1/{sp}", f"E + 12 mo, first option ({sp})",
            [sig(a, a["e"] + dt.timedelta(days=365)) for a in both], BASE_W)
    out("  each on its own eligible subset (not the same awards, so compare lifts, not hit rates):")
    for sp in ("all 2023-25",):
        f = splits[sp]
        sub = [a for a in awards if f(a) and a["renewals"] > 0]
        row(f"R3/E-own/{sp}", f"plain E, renewals>0, own subset ({sp})", [sig(a, a["e"]) for a in sub], BASE_W)
        r3own = row(f"R3/E+R-own/{sp}", f"E+12mo x renewals, own subset ({sp})",
            [sig(a, a["e"] + dt.timedelta(days=round(365.25 * a["renewals"]))) for a in sub], BASE_W)
        sub0 = [a for a in awards if f(a) and a["renewals"] == 0]
        row(f"R3/E-norenew/{sp}", f"plain E, no renewals ({sp})", [sig(a, a["e"]) for a in sub0], BASE_W)
    out(f"  awards with renewal-maximum-lot > 0: {sum(a['renewals'] > 0 for a in awards)}")
    out()

    out("R3m contract modification moves the end later (can-modif, same procedure id)")
    modded = [a for a in awards if a["mod_end"]]
    mods = json.loads((EV / "input_can_modif.json").read_text(encoding="utf-8"))["rows"]
    pids = {a["pid"] for a in awards if a["pid"]}
    out(f"  FI can-modif notices 2023-26: {len(mods)}; linked by procedure id to a usable award: "
        f"{sum(m.get('procedure-identifier') in pids for m in mods)}; that move its end later: {len(modded)}")
    for sp, f in splits.items():
        both = [a for a in modded if f(a)]
        both = [a for a in both if (lambda s1, s2: s1["lo"] <= s1["p"] <= s1["hi"] and s2["lo"] <= s2["p"] <= s2["hi"])(
            sig(a, a["e"]), sig(a, a["mod_end"], pub=a["mod_pub"]))]
        row(f"R3m/E/{sp}", f"plain E, modified awards ({sp})", [sig(a, a["e"]) for a in both], BASE_W)
        row(f"R3m/Emod/{sp}", f"E from the modification ({sp})",
            [sig(a, a["mod_end"], pub=a["mod_pub"]) for a in both], BASE_W)
    out()

    # R4 rare needs
    out("R4 one-off needs: no similar-title CN from the buyer in the 730 d before the award (lookback starts 2023-10)")
    for sp, f in splits.items():
        for kind, keep in (("one-off", True), ("recurring", False)):
            sub = [a for a in awards if f(a) and
                   (not any(a["pub"] - 730 * DAY <= cd < a["pub"] for cd, _, _ in a["prior"])) == keep]
            row(f"R4/{kind}/{sp}", f"{kind} needs ({sp})", [sig(a, a["e"]) for a in sub], BASE_W)
    out()

    # R5 value
    out("R5 size: notice total value BT-161 in EUR")
    r5 = {}
    for sp, f in splits.items():
        for kind, keep in ((">=1M", lambda v: v is not None and v >= 1e6), ("<1M", lambda v: v is not None and v < 1e6),
                           ("unknown", lambda v: v is None)):
            r5[(kind, sp)] = row(f"R5/{kind}/{sp}", f"value {kind} ({sp})",
                                 [sig(a, a["e"]) for a in awards if f(a) and keep(a["value_eur"])], BASE_W)
    out()

    # REPRO: the advisory's fair-control check of the old retender-1m population (failed procedures kept).
    row("REPRO/R5>=1M incl failed", "old retender-1m population, fair control (all 2023-25)",
        [sig(a, a["e"]) for a in awards_all if a["year"] <= 2025 and a["value_eur"] is not None
         and a["value_eur"] >= 1e6], BASE_W)
    out()

    # R6 (advisory, applied to the expiry rules): drop one-off works (CPV 45* or 'urakka' in the title)
    # unless the buyer already had a similar-title call before this award (a cycle), and drop
    # 'Keskeytysilmoitus' / 'Keskeytetty' notices (they belong to the re-run rule).
    def keep6(a):
        cycle = any(cd < a["pub"] for cd, _, _ in a["prior"])
        return not a["keskeytys"] and (not a["works"] or cycle)
    out("R6 expiry rules without one-off works and discontinuation notices")
    for sp, f in splits.items():
        base = [a for a in awards if f(a)]
        out(f"  {sp}: awards {len(base)} -> {sum(keep6(a) for a in base)} "
            f"(works without a prior cycle dropped: {sum(1 for a in base if a['works'] and not keep6(a) and not a['keskeytys'])}, "
            f"discontinuation notices dropped: {sum(a['keskeytys'] for a in base)})")
    r6 = {}
    for sp, f in splits.items():
        r6[("E", sp)] = row(f"R6/E/{sp}", f"plain E, no one-off works ({sp})",
                            [sig(a, a["e"]) for a in awards if f(a) and keep6(a)], BASE_W)
        r6[(">=1M", sp)] = row(f"R6/>=1M/{sp}", f"value >=1M, no one-off works ({sp})",
                               [sig(a, a["e"]) for a in awards if f(a) and keep6(a) and a["value_eur"] is not None
                                and a["value_eur"] >= 1e6], BASE_W)
        r6[(">=1M-noround", sp)] = row(f"R6/>=1M-noround/{sp}", f"value >=1M, no round values ({sp})",
                                       [sig(a, a["e"]) for a in awards if f(a) and keep6(a) and a["value_eur"] is not None
                                        and a["value_eur"] >= 1e6 and not a["round_value"]], BASE_W)
    out()

    # cases: hits of the lane's expiry rules (R6 >= EUR 1M and R6 plain E, all 2023-25), strongest first
    for s, h in r6[("E", "all 2023-25")][1]:
        cases.append(case_record(s, h, predicted_end=str(s["e"]), how=s["how"], value_eur=s["value_eur"],
                                 variant="R6/E/all 2023-25", cn_minus_predicted_end_days=(h[1] - s["e"]).days))
    for tag in (">=1M", ">=1M-noround"):
        for s, h in r6[(tag, "all 2023-25")][1]:
            cases.append(case_record(s, h, predicted_end=str(s["e"]), how=s["how"], value_eur=s["value_eur"],
                                     variant=f"R6/{tag}/all 2023-25", cn_minus_predicted_end_days=(h[1] - s["e"]).days))
    _, hits = r5[(">=1M", "all 2023-25")]
    for s, h in hits:
        cases.append(case_record(s, h, predicted_end=str(s["e"]), how=s["how"], value_eur=s["value_eur"],
                                 variant="R5/>=1M/all 2023-25", cn_minus_predicted_end_days=(h[1] - s["e"]).days))
    cases.sort(key=lambda c: (-c["title_similarity"], abs(c["cn_minus_predicted_end_days"])))
    for s, h in r3own[1]:
        e2 = s["p"]
        cases.append(case_record(s, h, predicted_end=str(e2), stated_end=str(s["e"]), renewals=s["renewals"],
                                 variant="R3/E+R-own/all 2023-25", cn_minus_predicted_end_days=(h[1] - e2).days))
    lv = [c["lead_vs_viran_days"] for c in cases if c["variant"].startswith("R5")]
    out(f"R5 >=1M hits: {len(cases)}; similar PIN first in {sum(1 for c in cases if c['earliest_similar_pin'])}; "
        f"signal earlier than Viran's first notice: median {statistics.median(lv) if lv else '-'} d")
    out("top dated cases (R5 >=1M):")
    for c in [c for c in cases if c["variant"].startswith("R5")][:10]:
        out(f"  {c['signal']['published']} {c['signal']['notice']:>12} -> {c['tender']['published']} {c['tender']['notice']:>12}"
            f" lead {c['signal_lead_days']:>4}d sim {c['title_similarity']:.2f} EUR {c['value_eur']:,.0f} | "
            f"{str(c['buyer'])[:35]} | {c['tender']['title'][:50]}")
    results = {"rows": rows, "learned_m": m, "n_awards": len(awards),
               "inputs": ["data/ted/probe/can_2023_2025.json", "data/ted/probe/can_2026.json",
                          "data/ted/probe/cn_2023_2026.json", "data/ted/probe/pin_2023_2026.json",
                          "evidence/backtest-retender-variants-2026-11-28/input_can_values.json",
                          "evidence/backtest-retender-variants-2026-11-28/input_can_modif.json"]}
    return results, out.lines, cases


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    results, lines, cases = run(quiet=args.check)
    if args.check:
        errs = check_against(EV, results)
        print("ok: retender variants recompute" if not errs else "variants do NOT recompute:\n  " + "\n  ".join(errs))
        return 1 if errs else 0
    write_evidence(EV, SCRIPT, results, lines, cases)
    print("wrote", EV.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
