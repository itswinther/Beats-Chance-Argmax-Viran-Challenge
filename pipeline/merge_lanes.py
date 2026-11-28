"""Merge each lane's output into data/derived/rules.json and cases.json.

Each lane writes only its own file data/derived/lanes/<lane>.json with
{"rules": [Rule...], "cases": [Case...]} in the shapes of pipeline/contract.py.
Duplicate rule_id or case_id across lanes is an error (lanes must use their own prefixes).
Run: .venv/Scripts/python.exe -I pipeline/merge_lanes.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DERIVED  # noqa: E402


def main() -> int:
    lanes = sorted((DERIVED / "lanes").glob("*.json"))
    rules, cases, seen = [], [], {}
    for p in lanes:
        d = json.loads(p.read_text(encoding="utf-8"))
        for kind, key, out in (("rules", "rule_id", rules), ("cases", "case_id", cases)):
            for item in d.get(kind, []):
                k = (kind, item.get(key))
                if k in seen:
                    print(f"duplicate {key} {item.get(key)!r} in {p.name} and {seen[k]}")
                    return 1
                seen[k] = p.name
                out.append(item)
    (DERIVED / "rules.json").write_text(json.dumps({"rules": rules}, indent=1, ensure_ascii=False), encoding="utf-8")
    (DERIVED / "cases.json").write_text(json.dumps({"cases": cases}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"merged {len(lanes)} lane files: {len(rules)} rules, {len(cases)} cases")
    return 0 if lanes else 1


if __name__ == "__main__":
    sys.exit(main())
