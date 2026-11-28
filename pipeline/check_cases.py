"""Validate data/derived/rules.json and cases.json against pipeline/contract.py.

Exit 0 and print a one-line summary if valid; exit 1 with readable reasons if not.
Run: .venv/Scripts/python.exe -I pipeline/check_cases.py [--min-cases N]
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DERIVED, ROOT  # noqa: E402
from contract import Backtest, Case, Rule, Signal, Tender  # noqa: E402


def build(cls, d: dict, where: str, errors: list[str]):
    names = {f.name for f in dataclasses.fields(cls)}
    required = {f.name for f in dataclasses.fields(cls)
                if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING}
    missing = required - d.keys()
    extra = d.keys() - names
    if missing:
        errors.append(f"{where}: missing {sorted(missing)}")
        return None
    if extra:
        errors.append(f"{where}: unknown fields {sorted(extra)} (contract is pipeline/contract.py)")
        return None
    return cls(**d)


def date(s: str, where: str, errors: list[str]):
    try:
        return dt.date.fromisoformat(s)
    except (TypeError, ValueError):
        errors.append(f"{where}: bad date {s!r}, want YYYY-MM-DD")
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-cases", type=int, default=1)
    args = ap.parse_args()
    errors: list[str] = []
    rp, cp = DERIVED / "rules.json", DERIVED / "cases.json"
    for p in (rp, cp):
        if not p.exists():
            print(f"missing {p.relative_to(ROOT)}: the rule lane writes it")
            return 1
    rules_raw = json.loads(rp.read_text(encoding="utf-8")).get("rules", [])
    cases_raw = json.loads(cp.read_text(encoding="utf-8")).get("cases", [])

    rules = {}
    for i, r in enumerate(rules_raw):
        bt = r.get("backtest")
        if bt is not None:
            r = {**r, "backtest": build(Backtest, bt, f"rule[{i}].backtest", errors)}
        rule = build(Rule, r, f"rule[{i}]", errors)
        if not rule:
            continue
        rules[rule.rule_id] = rule
        if rule.status in ("backtested", "live"):
            b = rule.backtest
            if b is None:
                errors.append(f"rule {rule.rule_id}: status {rule.status} needs a backtest")
            else:
                if b.control_mean <= 0 or abs(b.hits / b.control_mean - b.lift) > 0.01:
                    errors.append(f"rule {rule.rule_id}: lift {b.lift} != hits/control_mean")
                if not b.evidence_path or not (ROOT / b.evidence_path).exists():
                    errors.append(f"rule {rule.rule_id}: backtest evidence_path {b.evidence_path!r} not found")

    n_ok = 0
    for i, c in enumerate(cases_raw):
        c = dict(c)
        c["signal"] = build(Signal, c.get("signal", {}), f"case[{i}].signal", errors)
        c["tender"] = build(Tender, c.get("tender", {}), f"case[{i}].tender", errors)
        case = build(Case, c, f"case[{i}]", errors)
        if not case or not case.signal or not case.tender:
            continue
        w = f"case {case.case_id}"
        x, y = date(case.signal.date, w, errors), date(case.tender.date, w, errors)
        if case.rule_id not in rules:
            errors.append(f"{w}: rule_id {case.rule_id!r} not in rules.json")
        for u, nm in ((case.signal.source_url, "signal.source_url"), (case.tender.url, "tender.url")):
            if not str(u).startswith(("http://", "https://")):
                errors.append(f"{w}: {nm} is not a public URL: {u!r}")
        if x and y:
            if not x < y:
                errors.append(f"{w}: signal {x} is not before tender {y}")
            elif case.lead_days != (y - x).days:
                errors.append(f"{w}: lead_days {case.lead_days} != {(y - x).days}")
        if case.signal.quote and case.signal.quote_verified is not True:
            errors.append(f"{w}: has a quote that is not verified against its source")
        if not case.evidence_path or not (ROOT / case.evidence_path).exists():
            errors.append(f"{w}: evidence_path {case.evidence_path!r} not found")
        if not errors:
            n_ok += 1

    if len(cases_raw) < args.min_cases:
        errors.append(f"only {len(cases_raw)} cases, need at least {args.min_cases}")
    if errors:
        print("\n".join(errors[:30]))
        return 1
    print(f"ok: {len(rules)} rules, {len(cases_raw)} cases valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
