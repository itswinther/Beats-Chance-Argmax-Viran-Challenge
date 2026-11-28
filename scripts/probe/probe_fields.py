import json, sys; sys.path.insert(0, '.')
from ted import post
q = "buyer-country=FIN AND notice-type=can-standard AND publication-date>=20260101"
cands = sys.argv[1:]
for f in cands:
    r = post({"query": q, "fields": ["publication-number", f], "limit": 1})
    print(f, "->", ("ERR "+str(r["error"])+" "+r["body"][:300]) if "error" in r else json.dumps(r["notices"][0], ensure_ascii=False)[:300])
