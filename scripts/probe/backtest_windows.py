"""Q3a-2: does the expiry date carry signal beyond 'this buyer tenders this CPV often'?
Compare hit rate of the expiry prediction vs a random date (same awards) for several windows, all buyers and 'rare' buyer+CPV pairs."""
import sys, collections, random, datetime as dt
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import backtest_eforms as B
cans, cns = B.load("can_2023_2025"), B.load("cn_2023_2026")
src = [(n, *B.predicted(n)) for n in cans]; src = [(n, p, h) for n, p, h in src if p and p > B.d(n["publication-date"])]
pair = collections.Counter((b, c) for x in cns for b in set(x.get("buyer-identifier") or []) for c in {y[:8] for y in x.get("classification-cpv") or []})
byb = collections.defaultdict(list)
for c in cns:
    for b in set(c.get("buyer-identifier") or []): byb[b].append(c)
def nearest(n, p, k):
    pub = B.d(n["publication-date"]); cp = B.key(n, k); best = None
    for b in set(n.get("buyer-identifier") or []):
        for c in byb.get(b, []):
            cd = B.d(c["publication-date"])
            if cd <= pub or c.get("procedure-identifier") == n.get("procedure-identifier") or not (cp & B.key(c, k)): continue
            g = abs((cd - p).days)
            if best is None or g < best[0]: best = (g, c)
    return best
rng = random.Random(5)
elig = []
for n, p, h in src:
    lo = B.d(n["publication-date"]) + dt.timedelta(days=183); hi = B.OBS_END - dt.timedelta(days=183)
    if p > hi or lo >= hi: continue
    rare = all(pair[(b, c)] <= 3 for b in set(n.get("buyer-identifier") or []) for c in {y[:8] for y in n.get("classification-cpv") or []})
    elig.append((n, p, lo + dt.timedelta(days=rng.randrange((hi - lo).days)), rare))
print("eligible awards:", len(elig), "rare buyer+CPV8 pairs (<=3 CNs 2023-2026):", sum(r for *_, r in elig))
for k in (5, 8):
    for subset in ("all", "rare"):
        S = [e for e in elig if subset == "all" or e[3]]
        np = [nearest(n, p, k) for n, p, _, _ in S]; nr = [nearest(n, r, k) for n, _, r, _ in S]
        row = []
        for w in (30, 60, 90, 183):
            a = sum(1 for x in np if x and x[0] <= w); b = sum(1 for x in nr if x and x[0] <= w)
            row.append(f"+-{w}d rule {a}/{len(S)}={100*a/len(S):.0f}% vs random {100*b/len(S):.0f}%")
        print(f"cpv{k} {subset:4s}: " + " | ".join(row))
