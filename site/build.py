"""Render site/index.html (brief docs/parallax/brief.md sections 6-8). UI lane.

Run:  .venv/Scripts/python.exe -I site/build.py            # data/derived/
      .venv/Scripts/python.exe -I site/build.py --mock     # site/mock/
      .venv/Scripts/python.exe -I site/build.py --dir PATH # any folder in the contract shapes

Loading, validation and summary.json belong to site/data.py (logic lane). This file only
renders: it inlines style.css, app.js and the page data into template.html, and writes the
headline and figures line from the summary numbers. If the data fails validation the page is
not written (exit 1, reasons printed).
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
MAX_BYTES = 8 * 1024 * 1024
EVIDENCE_BASE = "../"  # the page lives in site/, evidence/ is at the repo root
ACT_NOW_DAYS = 14


# ---------------------------------------------------------------- loading (site/data.py)

def load_page_data(src: Path) -> dict:
    """The one call into the logic lane: site/data.py load(src) validates (pipeline/check_cases.py),
    merges CRM state, writes summary.json and returns {rules, cases, flags, checks, checks_index, summary}.
    Raises SystemExit with the reasons when the data is invalid."""
    sys.path.insert(0, str(SITE))
    import data  # site/data.py, logic lane

    return data.load(src)


# ---------------------------------------------------------------- rendering

def num(n) -> str:
    """Integer with a (non-breaking) space as thousands separator."""
    return f"{int(n):,}".replace(",", " ")


def plural(n, one, many) -> str:
    return one if n == 1 else many


def link_num(value, key: str, ev: dict) -> str:
    text = html.escape(num(value))
    path = ev.get(key)
    if not path:
        return f'<span class="n">{text}</span>'
    return f'<a class="n" href="{html.escape(EVIDENCE_BASE + path)}" target="_blank" rel="noopener">{text}</a>'


def headline(s: dict) -> str:
    """Calm Proof page (owner decision Sat ~22:12): one honest line; the numbers sit in the sub-line,
    the hero and the rule rows (app.js), each from the data."""
    if not s.get("n_rules"):
        return ("No rules built yet. Run <code>python -I pipeline/merge_lanes.py</code>, "
                "then <code>python -I site/build.py</code>.")
    return "Public signals that come before the tender, each tested against chance."


def figures(s: dict) -> str:
    ev = s.get("evidence") or {}
    sep = '<span class="sep"> · </span>'
    # Upcoming tab (the coverage and Viran lines moved to the Proof page's quiet coverage line).
    items = [
        f'{link_num(s.get("n_flags_90", 0), "n_flags_90", ev)} expected within 90 days, '
        f'{link_num(s.get("n_flags_365", 0), "n_flags_365", ev)} within 12 months',
        f'{link_num(s.get("n_due_14", 0), "n_due_14", ev)} need a step within 14 days'
        + (" (proven rules)" if s.get("headline_rules") else ""),
    ]
    return sep.join(items)


def control_draws(bt: dict):
    """The random-date control draws behind a backtest, for the chance strip (6.1).

    Prefers Backtest.control_draws if the contract has it. Otherwise looks in the backtest's
    evidence file for a list of numbers whose mean and max equal control_mean and control_max, so a
    list is used only when it provably is this rule's control. None when not found (the page then
    draws the mean-to-max band).
    PARALLAX-QUESTION: reading evidence/ here is a stopgap until Backtest.control_draws exists.
    """
    if bt.get("control_draws"):
        return bt["control_draws"]
    path, mean, top = bt.get("evidence_path"), bt.get("control_mean"), bt.get("control_max")
    if not path or mean is None or top is None or not (ROOT / path).exists():
        return None
    try:
        doc = json.loads((ROOT / path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    found = []

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            if 5 <= len(o) <= 5000 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in o):
                if abs(sum(o) / len(o) - mean) < 0.006 and abs(max(o) - top) < 1e-9:
                    found.append(o)
            else:
                for v in o:
                    walk(v)

    walk(doc)
    return found[0] if found and all(sorted(f) == sorted(found[0]) for f in found) else None


# ---------------------------------------------------------------- calm Proof page (owner decision Sat ~22:12)

TUNING_TXT = ROOT / "evidence" / "tuning-2026-11-28.txt"
IDEAS_DIR = ROOT / "evidence" / "signal-ideas-2026-11-28"
# The two rotating hero cases (docs/parallax/mockups/BUILD.md): picked by tender ref, every value read from
# cases.json. The gloss is a plain translation of the buyer's Finnish words, not a data value.
HERO_REFS = ["ted:FI:757560-2026", "hilma:FI:45455_20260404"]
GLOSS = {"ted:FI:757560-2026": "For years the buyer has bought these services from Tiera Oy, but as the "
                                 "procurement law changes, Taivassalo must find a new provider. The current "
                                 "contract with Tiera has been terminated and ends 30.6.2027."}


def rule_extras(rules: list) -> dict:
    """Per rule: draws as good as the rule (draws_ge / draws_n), held-out (train / test lift) and the FP/FN
    knob sentence, read from the backtest text and evidence/tuning-2026-11-28.txt."""
    import re
    out = {}
    tune = TUNING_TXT.read_text(encoding="utf-8") if TUNING_TXT.exists() else ""
    knobs = {m.group(1): m.group(2).strip() for m in re.finditer(r"^- ([\w-]+)(?: \([^)]*\))?: (.+)$", tune, re.M)}
    block = None
    pub = {}
    for line in tune.splitlines():
        m = re.match(r"^([\w-]+) \(published:", line)
        if m:
            block = m.group(1)
            continue
        if block and line.strip().startswith("published ") and "common signals" not in line:
            dm = re.search(r"draws>=hits (\d+)/(\d+)", line)
            tm = re.search(r"train lift ([\d.]+) test lift ([\d.]+|None)", line)
            pub[block] = {"draws": dm and (int(dm.group(1)), int(dm.group(2))),
                          "train": tm and float(tm.group(1)), "test": tm and tm.group(2) != "None" and float(tm.group(2))}
            block = None
    for r in rules or []:
        rid, bt = r["rule_id"], r.get("backtest") or {}
        e = {}
        txt = bt.get("base_rate") or ""
        m = re.search(r"draws >= hits (\d+)/(\d+)", txt) or re.search(r"(\d+) seeded draws; (\d+) reached", txt)
        if m and "seeded" in m.group(0):
            e["draws_ge"], e["draws_n"] = int(m.group(2)), int(m.group(1))
        elif m:
            e["draws_ge"], e["draws_n"] = int(m.group(1)), int(m.group(2))
        elif pub.get(rid, {}).get("draws"):
            e["draws_ge"], e["draws_n"] = pub[rid]["draws"]
        if pub.get(rid, {}).get("train"):
            e["train_lift"], e["test_lift"] = pub[rid]["train"], pub[rid]["test"] or None
        if rid in knobs:
            e["knobs"] = knobs[rid]
            e["knobs_evidence"] = "evidence/tuning-2026-11-28.txt"
        out[rid] = e
    return out


def signal_ideas() -> list:
    """The 'test a signal idea' layer: each evidence/signal-ideas-2026-11-28/*.txt, its key lines verbatim."""
    out = []
    for f in sorted(IDEAS_DIR.glob("*.txt")) if IDEAS_DIR.exists() else []:
        lines = f.read_text(encoding="utf-8").splitlines()
        get = lambda pre: next((l[len(pre):].strip() for l in lines if l.startswith(pre)), "")
        out.append({"id": f.stem, "title": get("signal idea:"), "command": get("command"), "question": get("question:"),
                    "rule": get("rule:"), "held_out": next((l.strip() for l in lines if l.strip().startswith("held-out")), ""),
                    "verdict": get("VERDICT:"), "evidence": f"evidence/signal-ideas-2026-11-28/{f.name}"})
    return out


def page_json(d: dict) -> str:
    payload = {k: d.get(k) for k in ("rules", "cases", "flags", "checks", "checks_index", "summary")}
    payload["config"] = {"evidence_base": EVIDENCE_BASE, "act_now_days": ACT_NOW_DAYS}
    payload["rule_extras"] = rule_extras(payload["rules"])
    payload["signal_ideas"] = signal_ideas()
    payload["hero"] = [{"ref": ref, "gloss": GLOSS.get(ref, "")} for ref in HERO_REFS]
    # Chance strip data: control draws per rule (not part of the rules themselves).
    payload["control_draws"] = {r["rule_id"]: control_draws(r["backtest"]) for r in payload["rules"] or []
                                if r.get("backtest")}
    # Page size: each playbook step repeats its text and legal basis on every flag. Send each pair
    # once and refer to it by index; app.js expands it back to PlaybookStep on load.
    steps, index, flags = [], {}, []
    for f in payload["flags"] or []:
        pb = []
        for st in f.get("playbook", []):
            key = (st["step"], st["legal_basis"])
            if key not in index:
                index[key] = len(steps)
                steps.append(list(key))
            pb.append([index[key], st["due"]])
        # Page size: the page shows only these Flag.edge keys (serve.py and the CRM read the full flags.json).
        if f.get("edge"):
            f = {**f, "edge": {k: f["edge"].get(k) for k in ("source", "ref", "url", "date", "winner", "single_bid", "sentence")}}
        flags.append({**f, "playbook": pb})
    payload["flags"], payload["playbook_steps"] = flags, steps
    s = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return s.replace("</", "<\\/").replace("<!--", "<\\!--")


def render(d: dict) -> str:
    tpl = (SITE / "template.html").read_text(encoding="utf-8")
    s = dict(d["summary"])
    proven = set(s.get("proven_rules") or s.get("beats_chance_rules") or
                 [r["rule_id"] for r in d.get("rules") or [] if r.get("beats_chance") is True])
    pc = [c for c in d.get("cases") or [] if c.get("rule_id") in proven]
    s["vs_before_m"] = len(pc)
    s["vs_before_n"] = sum(1 for c in pc if (c.get("lead_vs_viran_days") or 0) > 0)
    if s.get("n_tested") is None and d.get("rules") is not None:
        s["n_tested"] = sum(1 for r in d["rules"] if r.get("backtest"))
    out = tpl
    for key, val in (("{{STYLE}}", (SITE / "style.css").read_text(encoding="utf-8")),
                     ("{{HEADLINE}}", headline(s)),
                     ("{{FIGURES}}", figures(s) if s.get("n_rules") else ""),
                     ("{{DATA}}", page_json(d)),
                     ("{{APP}}", (SITE / "app.js").read_text(encoding="utf-8").replace("</script", "<\\/script"))):
        out = out.replace(key, val)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="read site/mock/ instead of data/derived/")
    ap.add_argument("--dir", default=None, help="read this folder instead")
    ap.add_argument("--out", default=str(SITE / "index.html"))
    a = ap.parse_args()
    src = Path(a.dir).resolve() if a.dir else (SITE / "mock" if a.mock else ROOT / "data" / "derived")
    try:
        d = load_page_data(src)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 1
    page = render(d)
    size = len(page.encode("utf-8"))
    if size > MAX_BYTES:
        print(f"page is {size} bytes, over the 8 MB limit: not written", file=sys.stderr)
        return 1
    Path(a.out).write_text(page, encoding="utf-8")
    s = d["summary"]
    print(f"wrote {a.out} ({size // 1024} KB): {s.get('n_rules')} rules, {s.get('n_cases')} cases, "
          f"{len(d['flags'])} flags, {len(d['checks'])} checks from {src}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
