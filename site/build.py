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
    parts = [
        f'{link_num(s["n_rules"], "n_rules", ev)} explicit {plural(s["n_rules"], "rule", "rules")}, '
        f'{link_num(s["n_cases"], "n_cases", ev)} dated {plural(s["n_cases"], "case", "cases")}'
    ]
    if s.get("median_lead") is not None:
        parts[0] += (f': the signal was public a median {link_num(s["median_lead"], "median_lead", ev)} '
                     "days before the tender.")
    else:
        parts[0] += "."
    if s.get("n_vs"):
        parts.append(f'On {link_num(s["n_vs"], "n_vs", ev)} of them that was a median '
                     f'{link_num(s["median_vs"], "median_vs", ev)} days before the first notice Viran\'s data shows.')
    parts.append(f'{link_num(s["n_flags_90"], "n_flags_90", ev)} '
                 f'{plural(s["n_flags_90"], "tender", "tenders")} expected in the next 90 days, '
                 f'{link_num(s["n_due_14"], "n_due_14", ev)} need a step in the next 14 days.')
    return " ".join(parts)


def figures(s: dict) -> str:
    ev = s.get("evidence") or {}
    sep = '<span class="sep"> · </span>'
    items = [
        f'{link_num(s.get("n_rules", 0), "n_rules", ev)} {plural(s.get("n_rules", 0), "rule", "rules")}',
        f'{link_num(s.get("n_beats", 0), "n_beats", ev)} beat chance',
        f'{link_num(s.get("n_cases", 0), "n_cases", ev)} dated {plural(s.get("n_cases", 0), "case", "cases")}',
        f'covers {link_num(s.get("k_covered", 0), "k_covered", ev)} of '
        f'{link_num(s.get("n_viran_fi", 0), "n_viran_fi", ev)} Finnish tenders in Viran\'s set',
        f'{link_num(s.get("n_flags_365", 0), "n_flags_365", ev)} expected within 12 months',
    ]
    return sep.join(items)


def page_json(d: dict) -> str:
    payload = {k: d.get(k) for k in ("rules", "cases", "flags", "checks", "checks_index", "summary")}
    payload["config"] = {"evidence_base": EVIDENCE_BASE, "act_now_days": ACT_NOW_DAYS}
    s = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return s.replace("</", "<\\/").replace("<!--", "<\\!--")


def render(d: dict) -> str:
    tpl = (SITE / "template.html").read_text(encoding="utf-8")
    s = d["summary"]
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
