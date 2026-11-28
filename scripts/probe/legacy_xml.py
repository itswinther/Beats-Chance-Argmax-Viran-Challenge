"""Q3b: legacy (pre-eForms) 2021-2022 Finnish contract notices: TED API has no duration fields, so fetch notice XML
and parse <DURATION TYPE=..>, <DATE_START>, <DATE_END>, <RENEWAL>. Random sample; writes out/legacy_durations.json."""
import json, pathlib, random, re, time, urllib.request, sys
P = pathlib.Path(__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 400
rows = json.loads((P/"out/cn_2021_2022.json").read_text(encoding="utf-8"))
random.Random(7).shuffle(rows)
out_f = P/"out/legacy_durations.json"
res = json.loads(out_f.read_text(encoding="utf-8")) if out_f.exists() else {}
for n in rows[:N]:
    pn = n["publication-number"]
    if pn in res: continue
    try:
        with urllib.request.urlopen(f"https://ted.europa.eu/en/notice/{pn}/xml", timeout=60) as r: x = r.read().decode("utf-8", "replace")
    except Exception as e:
        res[pn] = {"error": str(e)}; time.sleep(2); continue
    res[pn] = {"durations": re.findall(r'<DURATION TYPE="(\w+)">\s*(\d+(?:\.\d+)?)', x),
               "date_start": re.findall(r'<DATE_START>([\d-]+)', x), "date_end": re.findall(r'<DATE_END>([\d-]+)', x),
               "renewal": "<RENEWAL/>" in x or "<RENEWAL>" in x, "url_buyer": re.findall(r'<URL_BUYER>([^<]+)', x)[:1],
               "url_document": re.findall(r'<URL_DOCUMENT>([^<]+)', x)[:1], "bytes": len(x)}
    if len(res) % 50 == 0:
        out_f.write_text(json.dumps(res), encoding="utf-8"); print(len(res), flush=True)
    time.sleep(0.4)
out_f.write_text(json.dumps(res), encoding="utf-8"); print("done", len(res))
