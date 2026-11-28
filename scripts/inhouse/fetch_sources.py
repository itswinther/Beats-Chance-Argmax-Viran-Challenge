"""Download the public signal sources and keep their plain text, so quotes can be checked verbatim.

Writes evidence/inhouse-2026-11-28/sources/<name>.txt (+ sources/index.json with URL, fetch time,
and the publication date found in the page). PDFs go through `pdftotext` (Git Bash ships it).
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/fetch_sources.py
"""
from __future__ import annotations

import datetime
import html
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import urllib.request

import sys as _sys
_sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from redact import redact  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "evidence/inhouse-2026-11-28/sources"
SOURCES = {
    "he_press_2026-02-05": "https://valtioneuvosto.fi/-/1410877/hallitus-esittaa-lisaa-kilpailua-julkisiin-hankintoihin",
    "law_press_2026-06-16": "https://valtioneuvosto.fi/-/1410877/uusi-hankintalaki-voimaan-lisaa-kilpailua-julkisiin-hankintoihin",
    "administer_numera_2025-06-23": "https://www.inderes.fi/releases/sisapiiritieto-administer-ja-numera-palvelut-ovat-sopineet-sarastian-kunta-asiakkaiden-talous-palkka-ja-ohjelmistoliiketoiminnan-ostamisesta",
    "mao_154_2024": "https://www.kkv.fi/uploads/sites/2/paatos-nro-154-2024.pdf",
    "kkv_proposal_vantaa_news_2023-05-23": "https://www.verkkouutiset.fi/a/kkv-sarastia-hankinta-olisi-pitanyt-kilpailuttaa/",
    "kkv_proposal_isonkyro_2022-07-01": "https://www.kkv.fi/uploads/sites/2/r-2021-60-1192.pdf",
    "kkv_report_2023": "https://www.kkv.fi/uploads/sites/2/julkisten-hankintojen-valvonnan-tulosten-raportointi-2023.pdf",
    "kkv_report_2025": "https://www.kkv.fi/uploads/sites/2/julkisten-hankintojen-valvonnan-tulosten-raportointi-2025.pdf",
    "register_page": "https://www.tutkihallintoa.fi/julkiset-hankinnat/poikkeuksellisesti-jatkettavat-sidosyksikkosopimukset/",
}


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def html_text(raw: bytes) -> tuple[str, str | None]:
    s = raw.decode("utf-8", errors="replace")
    pub = None
    m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', s) or re.search(r'article:published_time"\s+content="([^"]+)"', s)
    if m:
        pub = m.group(1)
    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip(), pub


def pdf_text(raw: bytes) -> str:
    exe = shutil.which("pdftotext")
    if not exe:
        raise SystemExit("pdftotext not found (run from Git Bash)")
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d) / "a.pdf"
        p.write_bytes(raw)
        subprocess.run([exe, "-q", "-enc", "UTF-8", str(p), str(p.with_suffix(".txt"))], check=True)
        t = p.with_suffix(".txt").read_text(encoding="utf-8", errors="replace")
    return re.sub(r"\s+", " ", t).strip()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    index = {}
    for name, url in SOURCES.items():
        raw = get(url)
        if url.lower().endswith(".pdf"):
            text, pub = pdf_text(raw), None
        else:
            text, pub = html_text(raw)
        text = redact(text)
        (OUT / f"{name}.txt").write_text(text, encoding="utf-8")
        index[name] = {"url": url, "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
                       "date_published_in_page": pub, "chars": len(text)}
        print(name, len(text), pub)
    (OUT / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
