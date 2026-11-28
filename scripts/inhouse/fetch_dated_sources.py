"""Dated public sources that put a date on when the State Treasury register became visible.

Owner check (28.11): the 2026 law names no buyer, so a case's signal must be the first BUYER-SPECIFIC
public fact. For register rows that is max(filing date, the date the register page was public with
the filed rows). The filing date alone is not a publication date. This script saves:
  sources_dated/register_page.txt      tutkihallintoa.fi page text + its JSON-LD datePublished/dateModified
  sources_dated/yrittajat_2026-10-08.txt  news of 8.10.2026 reporting the register totals (484 buyers, >3,300)
  sources_dated/index.json             URL, fetch time and the dates found in each page
Personal names, emails and phones are redacted ([name], [email], [phone]).
Searched and not found within the 45 min time box (see README): a Valtiokonttori press release on the
publication; owner lists of Tiera / Monetra / Meita naming these buyers with a share, dated before the
tenders; Taivassalo's decision to terminate the Tiera contract. The FI filing guide PDF
(cdn.valtiokonttori.fi .../FI_Sidosyksikkosopimus-jatkoilmoitus-ohjeet.pdf) returns BlobNotFound.
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/fetch_dated_sources.py
"""
from __future__ import annotations

import datetime as dt
import html
import json
import pathlib
import re
import sys
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from redact import redact  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "evidence/inhouse-2026-11-28/sources_dated"
SOURCES = {
    "register_page": "https://www.tutkihallintoa.fi/julkiset-hankinnat/poikkeuksellisesti-jatkettavat-sidosyksikkosopimukset/",
    "yrittajat_2026-10-08": "https://www.yrittajat.fi/uutiset/lahes-500-yksikkoa-teki-poikkeusilmoituksia-inhouse-"
                            "hankintojen-jatkamisesta-arvo-yli-kaksi-miljardia-kkv-mahdollista-etta-kaikki-eivat-"
                            "tayta-lain-edellytyksia/",
}
NAMES = ["Elisa Haatainen", "Harri Jaskari", "Katja Rajala", "Haatainen", "Jaskari", "Rajala"]  # quoted people


def text_of(raw: str) -> str:
    s = re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>", " ", raw)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s).strip()


def excerpt(t: str) -> str:
    sents = re.split(r"(?<=[.!?])\s+", t)
    keep = [x for x in sents if re.search(r"484|3 300|2,1 miljard", x)]
    return "[excerpt: only the sentences cited in README.md; full article at the URL]\n" + "\n".join(dict.fromkeys(keep))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    index = {}
    for name, url in SOURCES.items():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode("utf-8", errors="replace")
        dates = {}
        for key in ("datePublished", "dateModified"):
            m = re.search(rf'"{key}"\s*:\s*"([0-9T:\-+]+)"', raw)
            dates[key] = m.group(1) if m else None
        for key in ("article:published_time", "article:modified_time"):
            m = re.search(rf'property="{key}"\s+content="([^"]+)"', raw)
            dates[key] = m.group(1) if m else None
        t = text_of(raw)
        for n in NAMES:
            t = t.replace(n, "[name]")
        t = redact(t)
        if name.startswith("yrittajat"):  # third-party news: keep only the sentences we cite, not the article
            t = excerpt(t)
        head = "\n".join(f"{k}: {v}" for k, v in dates.items())
        (OUT / f"{name}.txt").write_text(f"URL: {url}\n{head}\n\n{t}\n", encoding="utf-8")
        index[name] = {"url": url, "fetched_at": dt.datetime.now().isoformat(timespec="seconds"), **dates}
        print(name, dates)
    (OUT / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
