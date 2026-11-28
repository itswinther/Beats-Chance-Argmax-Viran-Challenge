import sys, json; sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from ted import post
F = ["publication-number","publication-date","notice-type","form-type","buyer-identifier","organisation-identifier-buyer","buyer-name","classification-cpv",
 "duration-period-value-lot","duration-period-unit-lot","contract-duration-start-date-lot","contract-duration-end-date-lot","contract-duration-period-lot",
 "contract-conclusion-date","winner-decision-date","renewal-maximum-lot","renewal-description-lot","option-description-lot","framework-agreement-lot",
 "procedure-identifier","previous-planning-identifier-lot","previous-notice-id-proc","buyer-profile","document-url-lot","internal-identifier-proc"]
q = sys.argv[1]
r = post({"query": q, "fields": [f for f in F if f in open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), 'all_fields.txt')).read().split()], "limit": int(sys.argv[2]) if len(sys.argv)>2 else 2})
if "error" in r: print(r); sys.exit()
print("total", r.get("totalNoticeCount"))
for n in r["notices"]:
    n.pop("links", None); print(json.dumps(n, ensure_ascii=False)[:2500]); print('---')
