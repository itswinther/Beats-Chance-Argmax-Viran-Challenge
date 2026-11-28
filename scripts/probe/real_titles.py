"""Fetch Finnish procedure titles (title-proc / notice-title fin) for hit pairs and re-rank by title overlap. Writes out/<name>_ranked.json."""
import sys, json, re, time, pathlib; sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from ted import post
P = pathlib.Path(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'data', 'ted', 'probe'))
name = sys.argv[1]; H = json.load(open(P/f"{name}.json", encoding="utf-8"))
a_key, b_key = ("src_cn", "new_cn") if "src_cn" in H[0] else ("award", "cn")
ids = sorted({h[a_key] for h in H} | {h[b_key] for h in H}); T = {}
for i in range(0, len(ids), 50):
    r = post({"query": "publication-number IN (" + " ".join(ids[i:i+50]) + ")", "fields": ["publication-number", "title-proc", "notice-title"], "limit": 100})
    if "error" in r: print(r); break
    for n in r["notices"]:
        t = n.get("title-proc") or {}; t = t if isinstance(t, dict) else {}
        T[n["publication-number"]] = (t.get("fin") or t.get("swe") or t.get("eng") or [""])[0] if isinstance(t.get("fin") or t.get("swe") or t.get("eng") or [""], list) else str(t)
    time.sleep(1.1)
def w(t): return set(re.findall(r"\w{4,}", t.lower()))
for h in H:
    h["src_title_fi"], h["new_title_fi"] = T.get(h[a_key], ""), T.get(h[b_key], "")
    a, b = w(h["src_title_fi"]), w(h["new_title_fi"]); h["jacc_fi"] = round(len(a & b) / max(1, len(a | b)), 2)
H.sort(key=lambda h: (-h["jacc_fi"], h.get("gap_days", 0)))
json.dump(H, open(P/f"{name}_ranked.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("titles fetched", len(T), "of", len(ids), "| pairs with Finnish-title Jaccard>=0.3:", sum(h["jacc_fi"] >= 0.3 for h in H), "of", len(H))
