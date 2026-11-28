"""Test your own signal idea: one explicit rule in, a plain-words verdict out (about 10-30 s).

Viran (Discord): "Excellent way for testing/finding signals > excellently proven 1 signal. But poor/untrustful
way for testing/finding signal < excellently proven 1 signal." So this tool does exactly what the proven rules
went through, nothing more, nothing less:
  * the rule is written in the rule language (scripts/search/rulelang.py): IF <TED notice filter> THEN <the same
    buyer's later call for tenders> WITHIN <days>; it is read back as an IF-THEN sentence;
  * it is backtested on the Finnish TED snapshot (2023-10 .. 2026-11) against the fair random-date control
    (scripts/backtest/engine.py: same signals, random date in the eligible range, 1000 seeded draws);
  * train = signals published 2023-24, held-out = 2025-26. The tool tunes NOTHING: whatever you pass is scored
    once on both halves. If you change the rule after seeing the held-out numbers, the held-out half is no longer
    held out: say so when you report it.
VERDICT (fixed before any idea was run):
  "too few cases (n < 30)"              held-out n < 30
  "beats chance on held-out data"       held-out hits > control mean and <= 50 of 1000 draws >= hits (p <= 0.05)
  "no better than chance"               otherwise
Run:  .venv/Scripts/python.exe -I scripts/test_signal.py <rule.json | inline JSON | idea name> [--save]
      .venv/Scripts/python.exe -I scripts/test_signal.py --list
Named ideas live in scripts/signal_ideas/*.json ({"rule": {...}, "question": "...", "note": "..."}).
--save writes the output to evidence/signal-ideas-2026-11-28/<name>.txt
"""
import argparse
import json
import pathlib
import statistics
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts/search"))
sys.path.insert(0, str(ROOT / "scripts/backtest"))
import rulelang as R  # noqa: E402
from engine import url  # noqa: E402

IDEAS = ROOT / "scripts/signal_ideas"
OUT = ROOT / "evidence/signal-ideas-2026-11-28"
MIN_N = 30
P_DRAWS = 50  # of 1000


def load_idea(arg):
    p = IDEAS / f"{arg}.json"
    if p.exists():
        return arg, json.loads(p.read_text(encoding="utf-8"))
    p = pathlib.Path(arg)
    if p.exists():
        obj = json.loads(p.read_text(encoding="utf-8"))
        return p.stem, obj if "rule" in obj else {"rule": obj}
    obj = json.loads(arg)
    return "inline", obj if "rule" in obj else {"rule": obj}


def verdict(test, train=None):
    if test["n"] < MIN_N:
        v = f"too few cases (n < {MIN_N}): {test['n']} held-out signals, nothing can be claimed either way"
        if train and train["n"] >= MIN_N:
            beats = train["hits"] > train["control_mean"] and train["draws_ge_hits"] <= P_DRAWS
            v += (f" (the train half, n={train['n']}, " + ("beats chance" if beats else "is no better than chance")
                  + f": {train['hits']} hits vs {train['control_mean']} by chance, {train['draws_ge_hits']}/1000)")
        return v
    if test["hits"] > test["control_mean"] and test["draws_ge_hits"] <= P_DRAWS:
        return (f"beats chance on held-out data ({test['hits']} hits vs {test['control_mean']} by chance, "
                f"{test['draws_ge_hits']}/1000 random-date draws as good)")
    return (f"no better than chance ({test['hits']} hits vs {test['control_mean']} by chance, "
            f"{test['draws_ge_hits']}/1000 random-date draws as good)")


def line(label, r):
    if not r["n"]:
        return f"  {label:<22} n=0 (no signal of this kind is eligible: its whole window must lie in 2023-10 .. 2026-11)"
    lift = f"{r['lift']:.2f}" if r["lift"] else "-"
    return (f"  {label:<22} n={r['n']:>5}  hits {r['hits']:>4} ({100*r['hit_rate']:.1f} %)  chance mean "
            f"{r['control_mean']} (max {r['control_max']} in 1000 draws)  lift {lift}  draws >= hits "
            f"{r['draws_ge_hits']}/1000  median lead {r['median_lead_days']} d")


def run(name, idea, data=None):
    t0 = time.time()
    rule = idea["rule"]
    errs = R.validate(rule)
    L = [f"signal idea: {name}" + (f"  ({rule.get('name')})" if rule.get("name") else "")]
    if idea.get("question"):
        L.append(f"question: {idea['question']}")
    if errs:
        L.append("the rule cannot be run: " + "; ".join(errs))
        return L
    L.append("rule: " + R.sentence(rule))
    data = data or R.Data()
    sel = R.select(data, rule)
    L.append(f"notices that fire the IF part (all years, before eligibility): {len(sel)}")
    out = {}
    for split, label in (("train", "train 2023-24"), ("test", "held-out 2025-26")):
        row, hits, sigs = R.run_rule(data, rule, split)
        out[split] = (row, hits, sigs)
        L.append(line(label, row))
    test_row, test_hits, _ = out["test"]
    train_hits = out["train"][1]
    allh = [(s, h) for s, h in test_hits] + [(s, h) for s, h in train_hits]
    leads = [(h[1] - s["pub"]).days for s, h in allh]
    L.append(f"median lead (signal notice -> call, all hits): {statistics.median(leads) if leads else '-'} d "
             f"over {len(leads)} hits")
    L.append("dated example hits (signal public on X -> call published on Y):")
    ex = sorted(test_hits, key=lambda x: -(x[1][1] - x[0]["pub"]).days)[:3] or \
        sorted(train_hits, key=lambda x: -(x[1][1] - x[0]["pub"]).days)[:3]
    if not ex:
        L.append("  none")
    for s, h in ex:
        off, cd, rec, sim = h
        L.append(f"  {s['pub']} {s['pubno']} -> {cd} {rec[4]} ({(cd - s['pub']).days} d, title sim {sim:.2f}) | "
                 f"{(s['buyer_name'] or [''])[0][:40]}")
        L.append(f"      signal: {s['title'][:70]}  {url(s['pubno'])}")
        L.append(f"      call:   {rec[3][:70]}  {url(rec[4])}")
    if idea.get("note"):
        L.append("note: " + idea["note"])
    L.append("VERDICT: " + verdict(test_row, out["train"][0]))
    L.append(f"(control: same signals, random date in the eligible range, 1000 seeded draws; title matcher finds about "
             f"2 of 3 true re-tenders, for rule and control alike; ran in {time.time() - t0:.0f} s)")
    return L


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("idea", nargs="?")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    if args.list or not args.idea:
        for p in sorted(IDEAS.glob("*.json")):
            print(f"{p.stem}: {json.loads(p.read_text(encoding='utf-8')).get('question', '')}")
        return 0
    name, idea = load_idea(args.idea)
    lines = run(name, idea)
    text = "\n".join(lines) + "\n"
    print(text)
    if args.save:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"{name}.txt").write_text(f"command .venv/Scripts/python.exe -I scripts/test_signal.py {args.idea}\n" + text,
                                         encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
