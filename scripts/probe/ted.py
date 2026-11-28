import json, time, urllib.request, urllib.error, sys
API = "https://api.ted.europa.eu/v3/notices/search"
def post(body, tries=5):
    data = json.dumps(body).encode()
    for i in range(tries):
        req = urllib.request.Request(API, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < tries - 1:
                time.sleep(5*(i+1)); continue
            return {"error": e.code, "body": e.read()[:3000].decode("utf-8","replace")}
def fetch(query, fields, cap=100000, verbose=True):
    out, token = [], None
    while True:
        body = {"query": query, "fields": fields, "limit": 250, "paginationMode": "ITERATION"}
        if token: body["iterationNextToken"] = token
        res = post(body)
        if "error" in res: raise SystemExit(res)
        for n in res.get("notices", []):
            n.pop("links", None); out.append(n)
        token = res.get("iterationNextToken")
        if verbose: print(f"  {len(out)} / {res.get('totalNoticeCount')}", file=sys.stderr)
        if not token or not res.get("notices") or len(out) >= cap: return out, res.get("totalNoticeCount")
        time.sleep(1.1)
