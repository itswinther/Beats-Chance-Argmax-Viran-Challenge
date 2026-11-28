import sys, json, time; sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from ted import post
for q in sys.argv[1:]:
    r = post({"query": q, "fields": ["publication-number"], "limit": 1})
    print(r.get("totalNoticeCount") if "error" not in r else r["body"][:300], "|", q); time.sleep(1.1)
