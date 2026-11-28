"""Rank backtest hits by title word overlap so the examples are the same need, not just the same buyer+CPV."""
import json, re, sys
f = sys.argv[1]; H = json.load(open(f, encoding="utf-8"))
def w(t): return {x for x in re.findall(r"\w{4,}", (t if isinstance(t, str) else str(t)).lower())}
for h in H:
    a, b = w(h.get("src_title") or h.get("award_title")), w(h.get("new_title") or h.get("cn_title"))
    h["jacc"] = len(a & b) / max(1, len(a | b))
H.sort(key=lambda h: -h["jacc"])
print("hits with title Jaccard>=0.3:", sum(h["jacc"] >= 0.3 for h in H), "of", len(H))
for h in H[:6]: print(json.dumps(h, ensure_ascii=False))
