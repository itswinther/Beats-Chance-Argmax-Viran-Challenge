"""Q3b: expiry rule on 2021-2022 Finnish contract notices (durations parsed from legacy XML by legacy_xml.py).
start = DATE_START else CN publication + 120 d (assumed award lag); predicted = DATE_END else start + max DURATION.
hit = a later cn-standard (>=180 d after the source CN) with same buyer-identifier and shared CPV prefix within +-W days. Control = same CNs, random date."""
import json, pathlib, datetime as dt, random, collections, statistics
P = pathlib.Path(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'data', 'ted', 'probe'))
L = lambda f: json.loads((P/f).read_text(encoding="utf-8"))
def d(s): return dt.date.fromisoformat(s[:10])
OBS = dt.date(2026, 11, 27)
leg = L("legacy_durations.json"); old = {n["publication-number"]: n for n in L("cn_2021_2022.json")}
cns = list(old.values()) + L("cn_2023_2026.json")
byb = collections.defaultdict(list)
for c in cns:
    for b in set(c.get("buyer-identifier") or []): byb[b].append(c)
U = {"DAY": 1, "MONTH": 30.4375, "YEAR": 365.25}
src = []; stat = collections.Counter()
for pn, x in leg.items():
    stat["fetched"] += 1
    if "error" in x: stat["error"] += 1; continue
    n = old[pn]; pub = d(n["publication-date"])
    if x["date_end"]: p = max(d(s) for s in x["date_end"]); stat["date_end"] += 1
    elif x["durations"]:
        st = min(d(s) for s in x["date_start"]) if x["date_start"] else pub + dt.timedelta(days=120)
        p = st + dt.timedelta(days=round(max(U.get(t, 0) * float(v) for t, v in x["durations"]))); stat["duration"] += 1
    else: stat["no_duration"] += 1; continue
    if x["renewal"]: stat["renewal_flag"] += 1
    src.append((n, p))
print(dict(stat))
def near(n, p, k):
    pub = d(n["publication-date"]); cp = {c[:k] for c in n.get("classification-cpv") or []}; best = None
    for b in set(n.get("buyer-identifier") or []):
        for c in byb.get(b, []):
            cd = d(c["publication-date"])
            if (cd - pub).days < 180 or not cp & {y[:k] for y in c.get("classification-cpv") or []}: continue
            g = abs((cd - p).days)
            if best is None or g < best[0]: best = (g, c)
    return best
rng = random.Random(11); el = []
for n, p in src:
    lo = d(n["publication-date"]) + dt.timedelta(days=365); hi = OBS - dt.timedelta(days=183)
    if p > hi or p < lo: continue
    el.append((n, p, lo + dt.timedelta(days=rng.randrange((hi - lo).days))))
print("eligible (prediction fully observable):", len(el), "| predicted years:", dict(sorted(collections.Counter(p.year for _, p, _ in el).items())))
hits = []
for k in (3, 5, 8):
    a = [near(n, p, k) for n, p, _ in el]; r = [near(n, q, k) for n, _, q in el]
    line = []
    for w in (90, 183):
        h = sum(1 for z in a if z and z[0] <= w); hr = sum(1 for z in r if z and z[0] <= w)
        line.append(f"+-{w}d rule {h}/{len(el)}={100*h/len(el):.1f}% vs random {100*hr/len(el):.1f}%")
    print(f"cpv{k}: " + " | ".join(line))
    if k == 5: hits = [(n, p, z[1], z[0]) for (n, p, _), z in zip(el, a) if z and z[0] <= 183]
hits.sort(key=lambda t: t[3])
json.dump([{"src_cn": n["publication-number"], "src_date": n["publication-date"][:10], "buyer": n.get("buyer-name"), "buyer_id": n.get("buyer-identifier"),
            "src_title": n.get("notice-title"), "src_cpv": (n.get("classification-cpv") or [])[:2], "duration": leg[n["publication-number"]]["durations"],
            "date_end": leg[n["publication-number"]]["date_end"], "predicted": str(p), "new_cn": c["publication-number"], "new_date": c["publication-date"][:10],
            "new_title": c.get("notice-title"), "new_cpv": (c.get("classification-cpv") or [])[:2], "gap_days": g,
            "src_url": f"https://ted.europa.eu/en/notice/-/detail/{n['publication-number']}", "new_url": f"https://ted.europa.eu/en/notice/-/detail/{c['publication-number']}"}
           for n, p, c, g in hits], open(P/"legacy_hits.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("cpv5 hits written:", len(hits))
