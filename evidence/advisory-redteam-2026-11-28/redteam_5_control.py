"""Advisory red-team: is the random-date control handicapped for contract-end rules?

Contract-end rules count only calls published AFTER the award notice. The control draws its date q from
[award + 30 d, ...], so for q in the first months its window [q - before, q + after] reaches back before the
award, where nothing can count; the rule's own windows (anchored at the stated end, months later) rarely do.
Fair version: both the rule and the control use only dates whose whole window lies after the award
(q >= award + before days), and the same upper bound. 1000 draws.
Rules: search-open-procedure-award-of-500k-ends (finalist r?-?, from final_test.json) and retender-1m (R5 >= 1M).
Read-only; imports scripts/search/rulelang.py and scripts/backtest/*.
Run: .venv/Scripts/python.exe -I evidence/advisory-redteam-2026-11-28/redteam_5_control.py
"""
import datetime as dt, json, pathlib, random, statistics, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts/search"), str(ROOT / "scripts/backtest")]
sys.stdout.reconfigure(encoding="utf-8")
import engine as E
import rulelang as RL
import retender_variants as RV

lines = []
def o(s=""): print(s); lines.append(s)

def score(sigs, a, b, fair, draws=1000):
    """a, b: window offsets (days, a < b). fair: shift lo so the window never starts before the award."""
    out = []
    for s in sigs:
        lo = s["lo"]
        if fair:
            lo = max(lo, s["pub"] + dt.timedelta(days=max(0, -a) + 1))
        if lo <= s["p"] <= s["hi"]:
            out.append(dict(s, lo=lo))
    k = sum(1 for s in out if E.in_window(s["ms"], s["p"], a, b))
    ctrl = []
    for seed in range(draws):
        rng = random.Random(20_000 + seed); c = 0
        for s in out:
            q = s["lo"] + dt.timedelta(days=rng.randrange((s["hi"] - s["lo"]).days + 1))
            c += bool(E.in_window(s["ms"], q, a, b))
        ctrl.append(c)
    cm = statistics.mean(ctrl)
    return len(out), k, cm, sum(c >= k for c in ctrl)

fin = json.loads((ROOT / "evidence/rule-search-2026-11-28/final_test.json").read_text(encoding="utf-8"))["finalists"]
rule = next(f for f in fin if "500" in f["name"] or "500,000" in f.get("sentence", ""))
o(f"search rule: {rule['id']} {rule['name']}")
o(f"  {rule['sentence']}")
R = rule.get("rule") or rule.get("spec") or rule
data = RL.Data()
a, b = R["window"]
for split in ("train", "test"):
    row, hits, sigs = RL.run_rule(data, R, split)
    o(f"  [{split}] as published: n={row['n']} hits={row['hits']} control {row['control_mean']} lift {row['lift']}")
    for fair in (False, True):
        n, k, cm, ge = score(sigs, a, b, fair)
        o(f"     {'fair control (whole window after the award)' if fair else 'same control, 1000 draws          '}: n={n} hits={k} control {cm:.1f} lift {k/cm:.2f}  draws>=hits {ge}/1000")

o("")
o("retender-1m (R5 >= 1M, all 2023-25), window -270/+90 around the stated end")
aw = [x for x in RV.load_awards() if x["year"] <= 2025 and x["value_eur"] is not None and x["value_eur"] >= 1e6]
sigs = [RV.sig(x, x["e"]) for x in aw]
for fair in (False, True):
    n, k, cm, ge = score(sigs, -270, 90, fair)
    o(f"     {'fair control' if fair else 'as published'}: n={n} hits={k} control {cm:.1f} lift {k/cm:.2f}  draws>=hits {ge}/1000")
(pathlib.Path(__file__).with_suffix(".txt")).write_text(
    f"run_at {dt.datetime.now().isoformat(timespec='seconds')}\ncommand .venv/Scripts/python.exe -I {pathlib.Path(__file__).relative_to(ROOT).as_posix()}\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
