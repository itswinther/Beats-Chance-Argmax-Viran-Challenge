"""Check every rule of the rule lane: each backtest recomputes from its inputs, and every rule in
data/derived/lanes/retender.json carries exactly the numbers of its evidence file.

Runs the backtests' --check modes in parallel (about 35 s). Exit 1 with readable reasons on any difference.
Run: .venv/Scripts/python.exe -I scripts/backtest/check_all.py
"""
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_lane  # noqa: E402

SCRIPTS = ["title_retender.py", "retender_variants.py", "rerun.py", "pin_to_cn.py", "fitout.py", "rerun_2026.py",
           "miner_discontinued.py", "tuning.py", "cycle.py", "../stated_date/run.py"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    procs = [(s, subprocess.Popen([sys.executable, "-I", str(HERE / s), "--check"], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8")) for s in SCRIPTS]
    bad = 0
    for s, p in procs:
        out = p.communicate()[0].strip()
        print(f"{s}: {out.splitlines()[-1] if out else ''}" if p.returncode == 0 else f"{s} FAILED:\n{out}")
        bad += p.returncode != 0
    rules = {}
    for path in build_lane.LANES.values():
        if path.exists():
            rules.update({r["rule_id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["rules"]})
    for spec in build_lane.RULES:
        r = rules.get(spec["rule_id"])
        if not r:
            print(f"lane: rule {spec['rule_id']} missing (run scripts/backtest/build_lane.py)")
            bad += 1
            continue
        p = build_lane.load_primary(spec)
        for k in ("n", "hits", "control_mean", "median_lead_days", "base_rate", "control_max", "control_draws"):
            if r["backtest"].get(k) != p.get(k):
                print(f"lane: {spec['rule_id']} backtest.{k} = {r['backtest'][k]} but evidence says {p[k]}")
                bad += 1
    # the miner lane's backtested rule (scripts/backtest/miner_lane.py) against its evidence
    mp = build_lane.ROOT / "data/derived/lanes/miner.json"
    mev = build_lane.ROOT / "evidence/backtest-miner-discontinued-2026-11-28/results.json"
    if mp.exists() and mev.exists():
        res = json.loads(mev.read_text(encoding="utf-8"))
        row = next(r for r in res["rows"] if r["id"] == res["primary"])
        for r in json.loads(mp.read_text(encoding="utf-8"))["rules"]:
            if r.get("status") == "backtested":
                for k in ("n", "hits", "control_mean", "control_max", "median_lead_days", "control_draws"):
                    if r["backtest"].get(k) != row.get(k):
                        print(f"miner lane: {r['rule_id']} backtest.{k} = {r['backtest'].get(k)} but evidence says {row.get(k)}")
                        bad += 1
    # the stated-date lane (scripts/stated_date/lane.py) against its evidence
    sp = build_lane.ROOT / "data/derived/lanes/statedate.json"
    sys.path.insert(0, str(build_lane.ROOT / "scripts/stated_date"))
    import lane as sd_lane  # noqa: E402
    want = sd_lane.rule_and_cases()[0]
    got = next((r for r in json.loads(sp.read_text(encoding="utf-8"))["rules"] if r["rule_id"] == want["rule_id"]), None)         if sp.exists() else None
    if got is None:
        print(f"statedate lane: rule {want['rule_id']} missing (run scripts/stated_date/lane.py)")
        bad += 1
    else:
        for k in ("n", "hits", "control_mean", "lift", "control_max", "median_lead_days", "control_draws"):
            if got["backtest"].get(k) != want["backtest"].get(k):
                print(f"statedate lane: backtest.{k} = {got['backtest'].get(k)} but evidence says {want['backtest'].get(k)}")
                bad += 1
        if got.get("beats_chance") != want["beats_chance"]:
            print(f"statedate lane: beats_chance = {got.get('beats_chance')} but evidence says {want['beats_chance']}")
            bad += 1
    if not bad:
        print(f"ok: {len(SCRIPTS)} backtests recompute; {len(build_lane.RULES)} lane rules match their evidence")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
