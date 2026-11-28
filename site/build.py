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
    ev = s.get("evidence") or {}
    if not s.get("n_rules"):
        return ("No rules built yet. Run <code>python -I pipeline/merge_lanes.py</code>, "
                "then <code>python -I site/build.py</code>.")
    # Findings-2 #8: the loud number is the strong one: rules that beat chance, then how many were tested.
    nb, nr, nt = s.get("n_beats", 0), s["n_rules"], s.get("n_tested")
    tested = (f"of {num(nr)} explicit rules, {num(nt)} backtested against random dates" if nt is not None and nt != nr
              else f"of {num(nr)} tested")
    parts = [
        f'{link_num(nb, "n_beats", ev)} {plural(nb, "rule beats", "rules beat")} chance ({tested}). '
        f'{"Its" if nb == 1 else "Their"} {link_num(s["n_cases"], "n_cases", ev)} dated {plural(s["n_cases"], "case", "cases")}'
    ]
    if s.get("median_lead") is not None:
        parts[0] += (f': the signal was public a median {link_num(s["median_lead"], "median_lead", ev)} '
                     "days before the tender.")
    else:
        parts[0] += "."
    # The Viran count (MAIN) sits first on the figures line so the headline keeps to 2 lines.
    # The "expected / need a step" clause moved to the figures line so the headline keeps to
    # 2 lines at 1536 px (brief 6.0; MAIN's request).
    return " ".join(parts)


def figures(s: dict) -> str:
    ev = s.get("evidence") or {}
    sep = '<span class="sep"> · </span>'
    items = [
        # MAIN: a count, shown whatever it is: proven rules' cases public before any notice of that procedure
        # in Viran's data (lead_vs_viran_days > 0), computed in render() from cases.json.
        *([f'{link_num(s["vs_before_n"], "n_vs", ev)} of {link_num(s["vs_before_m"], "n_cases", ev)} '
           "were public before any notice of that procedure in Viran's data"] if s.get("vs_before_m") else []),
        # Finding 14: the headline already gives the rule and case counts; say only what it doesn't.
        # The headline now leads with the rules that beat chance; say here what all rules found.
        (f'{num(s["n_cases_all_rules"])} dated cases across all {num(s.get("n_rules", 0))} rules'
         if s.get("n_cases_all_rules") is not None else f'{num(s.get("n_rules", 0))} explicit rules'),
        f'covers {link_num(s.get("k_covered", 0), "k_covered", ev)} of '
        f'{link_num(s.get("n_viran_fi", 0), "n_viran_fi", ev)} Finnish tenders in Viran\'s set',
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


def page_json(d: dict) -> str:
    payload = {k: d.get(k) for k in ("rules", "cases", "flags", "checks", "checks_index", "summary")}
    payload["config"] = {"evidence_base": EVIDENCE_BASE, "act_now_days": ACT_NOW_DAYS}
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
