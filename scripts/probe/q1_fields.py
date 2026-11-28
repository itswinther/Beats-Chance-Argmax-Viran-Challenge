"""Q1: share of Finnish 2026 can-standard notices with duration / end-date / renewal fields."""
import json, collections, pathlib
P = pathlib.Path(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'data', 'ted', 'probe'))
for name in ["can_2026", "can_2023_2025", "cn_2023_2026"]:
    f = P/f"{name}.json"
    if not f.exists(): continue
    rows = json.loads(f.read_text(encoding="utf-8")); N = len(rows)
    print(f"== {name}: {N} notices")
    def has(n, k): 
        v = n.get(k); return bool(v) and v != ["none"]
    for k in ["duration-period-value-lot","contract-duration-start-date-lot","contract-duration-end-date-lot","contract-duration-period-oth-lot",
              "contract-conclusion-date","winner-decision-date","renewal-maximum-lot","renewal-description-lot","option-description-lot",
              "previous-notice-id-proc","previous-planning-identifier-lot","procedure-identifier","buyer-identifier","buyer-profile","document-url-lot"]:
        c = sum(has(n,k) for n in rows); print(f"  {k:40s} {c:6d} {100*c/N:5.1f}%")
    fa = sum(any(x not in ("none",) for x in (n.get("framework-agreement-lot") or [])) for n in rows)
    print(f"  {'framework-agreement-lot != none':40s} {fa:6d} {100*fa/N:5.1f}%")
    comp = sum(has(n,"contract-duration-end-date-lot") or (has(n,"duration-period-value-lot") and (has(n,"contract-duration-start-date-lot") or has(n,"contract-conclusion-date") or True)) for n in rows)
    print(f"  computable end (end-date OR duration)   {comp:6d} {100*comp/N:5.1f}%")
    units = collections.Counter(u for n in rows for u in set(n.get("duration-period-unit-lot") or [])); print("  units:", dict(units))
    oth = collections.Counter(u for n in rows for u in set(n.get("contract-duration-period-oth-lot") or [])); print("  oth:", dict(oth))
    fav = collections.Counter(u for n in rows for u in set(n.get("framework-agreement-lot") or [])); print("  framework values:", dict(fav))
    # alignment check: per-lot arrays of different lengths
    mis = sum(1 for n in rows if n.get("duration-period-value-lot") and len(n["duration-period-value-lot"]) != len(n.get("duration-period-unit-lot") or []))
    mis2 = sum(1 for n in rows if n.get("duration-period-value-lot") and n.get("classification-cpv") and len(n["duration-period-value-lot"]) != len(n["classification-cpv"]))
    mis3 = sum(1 for n in rows if n.get("contract-duration-end-date-lot") and n.get("contract-duration-start-date-lot") and len(n["contract-duration-end-date-lot"]) != len(n["contract-duration-start-date-lot"]))
    print(f"  misaligned value/unit lengths: {mis}; duration vs cpv lengths differ: {mis2}; start vs end lengths differ: {mis3}")
    ex = [n for n in rows if n.get("buyer-profile")][:1]
    if ex: print("  buyer-profile example:", ex[0]["publication-number"], ex[0]["buyer-profile"][:2] if isinstance(ex[0]["buyer-profile"], list) else ex[0]["buyer-profile"])
    ex = [n for n in rows if n.get("document-url-lot")][:1]
    if ex: print("  document-url example:", ex[0]["publication-number"], ex[0]["document-url-lot"][:1])
    ex = [n for n in rows if n.get("renewal-maximum-lot")][:1]
    if ex: print("  renewal example:", ex[0]["publication-number"], ex[0]["renewal-maximum-lot"][:3], str(ex[0].get("renewal-description-lot"))[:200])
