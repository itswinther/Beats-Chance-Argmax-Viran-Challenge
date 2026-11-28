"""TED full-text search for Finnish notices that name an in-house provider (or the in-house word).

Viran's sample has ~1,600 Finnish tenders; TED has all of them above the EU threshold. This
pulls every FI notice since 2022 whose text mentions one of the providers below, with the
description fields, so we can read which ones name the provider as the CURRENT supplier.
Writes evidence/inhouse-2026-11-28/ted_fulltext.json. ~1 request per second (TED limit).
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/ted_fulltext.py
"""
from __future__ import annotations

import datetime
import json
import pathlib
import time
import urllib.error
import urllib.request

import sys as _sys
_sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from redact import redact_obj  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "evidence/inhouse-2026-11-28"
API = "https://api.ted.europa.eu/v3/notices/search"
FIELDS = ["publication-number", "notice-title", "buyer-name", "publication-date", "notice-type",
          "classification-cpv", "description-proc", "description-lot", "additional-information",
          "estimated-value-lot", "buyer-identifier"]
TERMS = ["Sarastia", "Numera", "Monetra", "Meita", "Meidän IT", "sidosyksikkö", "sidosyksiköltä",
         "sidosyksikön", "Istekki", "Tiera", "LapIT", "Joki ICT", "DigiFinland", "2M-IT",
         "Kuntien Hetapalvelut", "Hyvil", "Certia"]
# "Servica" is left out: TED FT~"Servica" matches ~57k notices (fuzzy match on "service").
SINCE = "20220101"


def post(body: dict, tries: int = 5) -> dict:
    data = json.dumps(body).encode()
    for i in range(tries):
        req = urllib.request.Request(API, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < tries - 1:
                time.sleep(5 * (i + 1))
                continue
            return {"error": e.code, "body": e.read()[:300].decode(errors="replace")}
    return {"error": "retries"}


def main() -> None:
    notices, per_term = {}, {}
    for term in TERMS:
        q = f'FT~"{term}" AND buyer-country=FIN AND publication-date>={SINCE} SORT BY publication-date DESC'
        token, n = None, 0
        while True:
            body = {"query": q, "fields": FIELDS, "limit": 250, "paginationMode": "ITERATION"}
            if token:
                body["iterationNextToken"] = token
            r = post(body)
            if "error" in r:
                per_term[term] = {"error": r}
                break
            for x in r.get("notices", []):
                pn = x["publication-number"]
                x.pop("links", None)
                for k, v in list(x.items()):  # keep Finnish/Swedish text only (multilingual titles triple the size)
                    if isinstance(v, dict) and ("fin" in v or "swe" in v):
                        x[k] = {lang: v[lang] for lang in ("fin", "swe") if lang in v}
                rec = notices.setdefault(pn, {**x, "terms": []})
                rec["terms"].append(term)
                n += 1
            per_term[term] = {"total": r.get("totalNoticeCount"), "fetched": n}
            token = r.get("iterationNextToken")
            time.sleep(1.1)
            if not token or not r.get("notices"):
                break
        print(term, per_term[term])
    out = {"fetched_at": datetime.datetime.now().isoformat(timespec="seconds"), "api": API,
           "query_template": f'FT~"<term>" AND buyer-country=FIN AND publication-date>={SINCE}',
           "per_term": per_term, "n_notices": len(notices), "notices": redact_obj(list(notices.values()))}
    (OUT / "ted_fulltext.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print("notices", len(notices))


if __name__ == "__main__":
    main()
