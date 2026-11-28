"""Forward flags from TED transition notices: buyers who say in a VEAT / direct-award notice that their
in-house basis has ended (Sarastia sale, court rulings, the 2026 law) and buy a transition period.
Each one is a call for tenders that has not been published yet. Quotes are checked verbatim
(whitespace-normalised) against ted_fulltext.json. Writes evidence/inhouse-2026-11-28/forward_veat_flags.csv.
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/forward_veat.py
"""
from __future__ import annotations

import csv
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
EV = ROOT / "evidence/inhouse-2026-11-28"
FLAGS = [
    ("656353-2026", "privatised (Sarastia -> Administer)", "Tämän vuoksi HSL:lle on syntynyt velvollisuus kilpailuttaa palvelukokonaisuus."),
    ("249441-2026", "court rulings (MAO, KHO) + privatised", "Porin kaupungin (hankintayksikkö) käyttämät talous-, palkka- ja ohjelmistopalvelut sekä pääosin näihin liittyvät järjestelmät on tähän saakka tuotettu Numera Palvelut Oy:n (ent. Sarastia Oy:n) toimesta"),
    ("245048-2026", "privatised (Sarastia -> Administer)", "Kilpailu- ja kuluttajavirasto on hyväksynyt 15.12.2025 yrityskaupan, jossa Administer Oyj hankkii Numera Palvelut Oy:n talous- ja palkkahallinnon palveluiden liiketoiminnan."),
    ("740280-2026", "law + KHO 2250/2025", "Hankintalain uudistamisen myötä sidosyksikköasema on päättynyt."),
    ("439202-2026", "law (Meita)", "Hankintalain uudistuksen myötä sidosyksikköasema lakkaa."),
    ("190760-2026", "privatised (Sarastia 365 HR)", "Espoon kaupunki hankkii henkilöstö- ja palkkahallinnon järjestelmän (Sarastia 365 HR- järjestelmä) toimittamisen ja ylläpitopalvelut Sarastia Oy:ltä."),
    ("678402-2026", "privatised (Sarastia365 Talous)", "Alkuperäinen hankinta on tehty sidosyksikköhankintana Sarastia Oy:ltä"),
]


def txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):
        v = v.get("fin") or v.get("swe") or ""
    if isinstance(v, list):
        return " ".join(txt(x) for x in v)
    return str(v)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def main() -> None:
    d = json.loads((EV / "ted_fulltext.json").read_text(encoding="utf-8"))
    by = {n["publication-number"]: n for n in d["notices"]}
    rows = []
    for pn, why, quote in FLAGS:
        n = by[pn]
        text = norm(" ".join(txt(n.get(k)) for k in ("description-proc", "description-lot", "additional-information")))
        rows.append({"published": n["publication-date"][:10], "ted": pn,
                     "url": f"https://ted.europa.eu/en/notice/-/detail/{pn}", "notice_type": n.get("notice-type"),
                     "buyer": txt(n.get("buyer-name")), "title": txt(n.get("notice-title")), "trigger": why,
                     "quote": quote, "quote_verified": norm(quote) in text,
                     "expected": "call for tenders for the same service before the transition contract ends"})
    with (EV / "forward_veat_flags.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(r["published"], r["ted"], r["quote_verified"], r["buyer"][:40])


if __name__ == "__main__":
    main()
