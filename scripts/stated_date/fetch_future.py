"""Re-fetch the Finnish PINs (same query as scripts/probe/bulk_fetch.py pin_2023_2026) with BT-127 future-notice.
Only publication-number, publication-date, notice-type, future-notice: joined to the existing file by number.
1 request per 2 s, back off on 429. Writes data/ted/probe/pin_future_2023_2026.json"""
import json, pathlib, time, urllib.request, urllib.error
API = "https://api.ted.europa.eu/v3/notices/search"
Q = "buyer-country=FIN AND notice-type IN (pin-only pin-cfc-standard pin-rtl pin-buyer) AND publication-date>=20230101"
F = ["publication-number", "publication-date", "notice-type", "future-notice"]
OUT = pathlib.Path(__file__).resolve().parents[2] / "data/ted/probe/pin_future_2023_2026.json"
def post(body):
    for i in range(8):
        req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(10 * (i + 1)); continue
            raise SystemExit(f"HTTP {e.code}: {e.read()[:400]!r}")
    raise SystemExit("too many 429")
out, tok = [], None
while True:
    b = {"query": Q, "fields": F, "limit": 250, "paginationMode": "ITERATION"}
    if tok: b["iterationNextToken"] = tok
    res = post(b)
    for n in res.get("notices", []):
        n.pop("links", None); out.append(n)
    tok = res.get("iterationNextToken")
    print(len(out), "/", res.get("totalNoticeCount"), flush=True)
    if not tok or not res.get("notices"): break
    time.sleep(2.0)
OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print("wrote", OUT, len(out))
