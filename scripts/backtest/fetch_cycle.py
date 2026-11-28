"""Fetch inputs for the recurring-purchase-cycle rule (scripts/backtest/cycle.py).

Step 1 (list): Finnish calls for tenders (cn-standard) 2018-01-01 .. 2023-12-31 from the TED search API
  (no key, ~1 request/s). Pre-eForms notices from the API carry only a generated title ("Finland-City: CPV
  label") and a sorted CPV list, so step 2 fetches the real procedure title from the notice XML.
  -> evidence/backtest-cycle-2026-11-28/input_cn_2018_2023.json
Step 2 (titles): for the legacy notices that cycle.py's candidate filter selects (cycle.candidates()),
  GET https://ted.europa.eu/en/notice/<pub>/xml and keep TITLE, CPV_MAIN, VAL_ESTIMATED_TOTAL. Resumable.
  -> evidence/backtest-cycle-2026-11-28/input_legacy_titles.json
eForms calls 2023-26 (real titles) come from data/ted/probe/cn_2023_2026.json (scripts/probe/bulk_fetch.py).
Run: .venv/Scripts/python.exe -I scripts/backtest/fetch_cycle.py list
     .venv/Scripts/python.exe -I scripts/backtest/fetch_cycle.py titles
"""
import html
import json
import pathlib
import re
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts/probe"))
sys.path.insert(0, str(ROOT / "scripts/backtest"))
EV = ROOT / "evidence/backtest-cycle-2026-11-28"
LIST = EV / "input_cn_2018_2023.json"
TITLES = EV / "input_legacy_titles.json"
FIELDS = ["publication-number", "publication-date", "notice-type", "buyer-identifier", "buyer-name",
          "classification-cpv", "notice-title", "procedure-identifier"]


def slim(n):
    t = n.get("notice-title") or {}
    n["notice-title"] = (t.get("eng") or t.get("fin") or next(iter(t.values()), None)) if isinstance(t, dict) else t
    b = n.get("buyer-name") or {}
    if isinstance(b, dict):
        n["buyer-name"] = b.get("fin") or b.get("swe") or b.get("eng") or next(iter(b.values()), [None])
    return n


def fetch_list():
    from ted import fetch
    rows = []
    for y in range(2018, 2024):
        q = f"buyer-country=FIN AND notice-type=cn-standard AND publication-date>={y}0101 AND publication-date<{y+1}0101"
        part, total = fetch(q, FIELDS, verbose=False)
        print(y, len(part), "of", total, flush=True)
        rows += [slim(r) for r in part]
        time.sleep(1.1)
    EV.mkdir(parents=True, exist_ok=True)
    LIST.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print("wrote", LIST, len(rows))


def text(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()


def fetch_titles():
    import cycle
    want = cycle.candidates()
    res = json.loads(TITLES.read_text(encoding="utf-8")) if TITLES.exists() else {}
    todo = [p for p in want if p not in res or "error" in res[p] or not res[p].get("title")]  # retry failures
    retry = any(p in res for p in todo)
    print(f"{len(want)} candidates, {len(todo)} to fetch", flush=True)
    from concurrent.futures import ThreadPoolExecutor

    def one(pn):
        try:
            with urllib.request.urlopen(f"https://ted.europa.eu/en/notice/{pn}/xml", timeout=60) as r:
                x = r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            time.sleep(3)
            return pn, {"error": str(e)[:200]}
        time.sleep(0.6)
        return pn, parse(x)

    with ThreadPoolExecutor(1 if retry else 2) as ex:  # ~2 requests/s at most; 429s are retried in a 1-worker pass
        for i, (pn, rec) in enumerate(ex.map(one, todo), 1):
            res[pn] = rec
            if i % 200 == 0:
                TITLES.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
                print(i, "of", len(todo), time.strftime("%H:%M:%S"), flush=True)
    TITLES.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print("done", len(res))


def parse(x):
    m = (re.search(r"<OBJECT_CONTRACT[^>]*>.*?<TITLE>(.*?)</TITLE>", x, re.S) or re.search(r"<TITLE>(.*?)</TITLE>", x, re.S)
         or re.search(r"<cac:ProcurementProject>.*?<cbc:Name[^>]*>(.*?)</cbc:Name>", x, re.S))  # eForms XML
    cpv = re.search(r'<CPV_MAIN>\s*<CPV_CODE CODE="(\d+)"', x)
    val = re.search(r'<VAL_ESTIMATED_TOTAL[^>]*>([\d.]+)<', x)
    return {"title": text(m.group(1)) if m else None, "cpv_main": cpv.group(1) if cpv else None,
            "value": float(val.group(1)) if val else None}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    {"list": fetch_list, "titles": fetch_titles}[sys.argv[1]]()
