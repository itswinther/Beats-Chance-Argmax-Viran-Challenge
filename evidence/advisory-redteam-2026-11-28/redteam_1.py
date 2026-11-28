"""Advisory red-team of retender-1m and rerun-failed (read-only: imports MAIN's scripts, writes only to argv[2])."""
import collections, datetime as dt, json, pathlib, random, statistics, sys
ROOT = pathlib.Path(sys.argv[1]); OUT = pathlib.Path(sys.argv[2])
sys.path.insert(0, str(ROOT / "scripts/backtest"))
sys.stdout.reconfigure(encoding="utf-8")
import engine as E
import retender_variants as RV
import rerun as RR

lines = []
def out(s=""):
    print(s); lines.append(s)

def many_draws(sigs, a, b, draws=1000):
    elig = [s for s in sigs if s["lo"] <= s["p"] <= s["hi"]]
    k = sum(1 for s in elig if E.in_window(s["ms"], s["p"], a, b))
    ctrl = []
    for seed in range(draws):
        rng = random.Random(10_000 + seed)
        c = 0
        for s in elig:
            q = s["lo"] + dt.timedelta(days=rng.randrange((s["hi"] - s["lo"]).days + 1))
            c += bool(E.in_window(s["ms"], q, a, b))
        ctrl.append(c)
    ge = sum(1 for c in ctrl if c >= k)
    return len(elig), k, statistics.mean(ctrl), ge, ctrl, elig

# failed-procedure flags from MAIN's own results input
res = {r["publication-number"]: r for r in json.loads((ROOT / "evidence/backtest-rerun-2026-11-28/input_can_results.json").read_text(encoding="utf-8"))["rows"]}
def failed(pubno):
    r = res.get(pubno)
    return r is not None and "clos-nw" in set(r.get("BT-142-LotResult") or [])

out("== retender-1m (R5 >=1M), reproduced with 1000 random-date draws (seeds 10000+) instead of 20")
awards = RV.load_awards()
splits = {"all 2023-25": lambda a: a["year"] <= 2025, "test 2025-26": lambda a: a["year"] >= 2025, "train 2023-24": lambda a: a["year"] <= 2024}
for sp, f in splits.items():
    sigs = [RV.sig(a, a["e"]) for a in awards if f(a) and a["value_eur"] is not None and a["value_eur"] >= 1e6]
    n, k, cm, ge, ctrl, elig = many_draws(sigs, -270, 90)
    out(f"  {sp:14s} n={n} hits={k} control mean {cm:.1f}, 95th pct {sorted(ctrl)[949]}, draws >= hits: {ge}/1000 -> one-sided p ~ {(ge+1)/1001:.3f}")
    if sp == "all 2023-25":
        hits = [(s, E.in_window(s["ms"], s["p"], -270, 90)) for s in elig]
        hits = [(s, h) for s, h in hits if h]
        f_h = [s for s, h in hits if failed(s["pubno"])]
        f_all = [s for s in elig if failed(s["pubno"])]
        out(f"  leakage A, failed procedures counted as 'contract ends': {len(f_all)} of {n} signals, {len(f_h)} of {k} hits "
            f"(e.g. {', '.join(s['pubno'] for s in f_h[:4])})")
        cns = collections.Counter(h[2][4] for s, h in hits)
        dup = {c: m for c, m in cns.items() if m > 1}
        out(f"  leakage B, one call counted as the hit for several signals: {len(cns)} distinct calls for {k} hits; repeated: {dup}")
        exact = [s for s in elig if s["value_eur"] in (1e6, 2e6, 5e6, 1e7)]
        exact_h = [s for s, h in hits if s["value_eur"] in (1e6, 2e6, 5e6, 1e7)]
        out(f"  round placeholder values (exactly 1/2/5/10 MEUR): {len(exact)} of {n} signals, {len(exact_h)} of {k} hits")
        sigs2 = [s for s in sigs if s["value_eur"] not in (1e6, 2e6, 5e6, 1e7) and not failed(s["pubno"])]
        n2, k2, cm2, ge2, ctrl2, _ = many_draws(sigs2, -270, 90)
        out(f"  without round values and failed procedures: n={n2} hits={k2} control {cm2:.1f} lift {k2/cm2:.2f}, draws >= hits {ge2}/1000")
        neg = sum(1 for s, h in hits if h[1] <= s["pub"])
        out(f"  leakage C, hit call published on/before the award notice: {neg}")
        out(f"  variants tested in the same run (rows in results.json): {len(json.loads((ROOT/'evidence/backtest-retender-variants-2026-11-28/results.json').read_text(encoding='utf-8'))['rows'])}")

out()
out("== rerun-failed, reproduced with 1000 draws")
sigs = RR.load_signals()
fs = [dict(s, hi=E.OBS_END - 365 * E.DAY) for s in sigs if s["cls"] == "failed"]
n, k, cm, ge, ctrl, elig = many_draws(fs, 1, 365)
out(f"  n={n} hits={k} control mean {cm:.1f}, draws >= hits {ge}/1000")
hits = [(s, E.in_window(s["ms"], s["p"], 1, 365)) for s in elig]
hits = [(s, h) for s, h in hits if h]
leads = sorted((h[1] - s["pub"]).days for s, h in hits)
out(f"  lead (failure notice -> re-run call): <=7 d {sum(x <= 7 for x in leads)}, <=30 d {sum(x <= 30 for x in leads)}, >=60 d {sum(x >= 60 for x in leads)}, >=90 d {sum(x >= 90 for x in leads)} of {k}")
before = sum(1 for s in elig if any(-120 <= (cd - s["pub"]).days <= 0 for cd, _, _ in s["ms"]))
out(f"  re-run call already out 0-120 d BEFORE the failure notice (no warning possible): {before} of {n}")
cns = collections.Counter(h[2][4] for s, h in hits)
out(f"  one call counted for several signals: {len(cns)} distinct calls for {k} hits; max reuse {max(cns.values())}")
# the >=60 d sub-rule against its own control (window +60..+365)
n6, k6, cm6, ge6, _, _ = many_draws(fs, 60, 365)
out(f"  sub-rule 'call 60-365 d after the failure notice': n={n6} hits={k6} control {cm6:.1f} lift {k6/cm6:.2f}, draws >= hits {ge6}/1000")
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
