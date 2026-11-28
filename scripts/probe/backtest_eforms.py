"""Q3a: expiry-rule backtest on eForms award notices (2023-2025) from the TED API.
predicted re-tender date = contract end (contract-duration-end-date-lot, else start/conclusion/publication + duration).
hit = a cn-standard from same buyer-identifier with a shared CPV prefix, published within +-183 days of the prediction."""
import json, pathlib, datetime as dt, random, statistics, collections, sys
P = pathlib.Path(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'data', 'ted', 'probe'))
OBS_END = dt.date(2026, 11, 27); W = 183
def d(s): return dt.date.fromisoformat(s[:10]) if s else None
def add(start, v, u):
    v = float(v)
    days = {"DAY": 1, "WEEK": 7, "MONTH": 30.4375, "YEAR": 365.25}[u] * v
    return start + dt.timedelta(days=round(days))
def predicted(n):
    pub = d(n["publication-date"])
    ends = [d(x) for x in (n.get("contract-duration-end-date-lot") or []) if x]
    if ends: return max(ends), "end-date"
    vals, units = n.get("duration-period-value-lot") or [], n.get("duration-period-unit-lot") or []
    if vals and len(vals) == len(units):
        starts = [d(x) for x in (n.get("contract-duration-start-date-lot") or []) if x]
        concl = [d(x) for x in (n.get("contract-conclusion-date") or []) if x]
        start = min(starts) if starts else (min(concl) if concl else pub)
        return max(add(start, v, u) for v, u in zip(vals, units)), "start+duration"
    return None, None
def key(n, k): return {c[:k] for c in (n.get("classification-cpv") or [])}
def load(name): return json.loads((P/f"{name}.json").read_text(encoding="utf-8"))
def run(src, cns, k=3, shift=0, rng=None, label=""):
    byb = collections.defaultdict(list)
    for c in cns:
        for b in set(c.get("buyer-identifier") or []): byb[b].append(c)
    samp, hits, examples, lags = 0, 0, [], []
    for n, pred, how in src:
        p = pred + dt.timedelta(days=shift)
        if p + dt.timedelta(days=W) > OBS_END or p - dt.timedelta(days=W) < dt.date(2023, 1, 1): continue
        samp += 1; pub = d(n["publication-date"]); cp = key(n, k)
        best = None
        for b in set(n.get("buyer-identifier") or []):
            for c in byb.get(b, []):
                cd = d(c["publication-date"])
                if cd <= pub or c.get("procedure-identifier") == n.get("procedure-identifier"): continue
                if abs((cd - p).days) <= W and cp & key(c, k):
                    if best is None or abs((cd-p).days) < abs((d(best["publication-date"])-p).days): best = c
        if best:
            hits += 1; lags.append((d(best["publication-date"]) - p).days)
            examples.append((n, pred, how, best))
    print(f"{label:38s} k={k} shift={shift:+5d}: sample={samp} hits={hits} rate={100*hits/max(samp,1):.1f}%" + (f" median(CN-pred)={statistics.median(lags)}d" if lags else ""))
    return examples
if __name__ == "__main__":
    cans = load("can_2023_2025"); cns = load("cn_2023_2026")
    src = []
    hows = collections.Counter()
    for n in cans:
        pr, how = predicted(n)
        if pr and pr > d(n["publication-date"]): src.append((n, pr, how)); hows[how] += 1
    print("award notices 2023-2025:", len(cans), "with usable predicted end:", len(src), dict(hows))
    print("predicted-end year distribution:", dict(sorted(collections.Counter(p.year for _, p, _ in src).items())))
    ex = run(src, cns, 3, 0, label="expiry rule")
    run(src, cns, 5, 0, label="expiry rule")
    for s in (-365, 365, -730): run(src, cns, 3, s, label="control: window shifted")
    rng = random.Random(1); preds = [p for _, p, _ in src]; rng.shuffle(preds)
    run([(n, p, h) for (n, _, h), p in zip(src, preds)], cns, 3, 0, label="control: shuffled predictions")
    json.dump([{"award": n["publication-number"], "award_date": n["publication-date"][:10], "buyer": n.get("buyer-name"), "buyer_id": n.get("buyer-identifier"),
                "award_title": n.get("notice-title"), "award_cpv": (n.get("classification-cpv") or [])[:3], "predicted": str(p), "how": h,
                "cn": c["publication-number"], "cn_date": c["publication-date"][:10], "cn_title": c.get("notice-title"), "cn_cpv": (c.get("classification-cpv") or [])[:3],
                "award_url": f"https://ted.europa.eu/en/notice/-/detail/{n['publication-number']}", "cn_url": f"https://ted.europa.eu/en/notice/-/detail/{c['publication-number']}"}
               for n, p, h, c in ex], open(P/"eforms_hits.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def same_sample_random_control(src, cns, k, seed=3):
    """Same eligible awards, but the prediction is replaced by a random date between award+183d and OBS_END-183d."""
    rng = random.Random(seed); out = []
    for n, p, h in src:
        if p + dt.timedelta(days=W) > OBS_END or p - dt.timedelta(days=W) < dt.date(2023, 1, 1): continue
        lo = d(n["publication-date"]) + dt.timedelta(days=W); hi = OBS_END - dt.timedelta(days=W)
        if lo >= hi: continue
        out.append((n, lo + dt.timedelta(days=rng.randrange((hi - lo).days)), h))
    return out
if __name__ == "__main__":
    print("--- same-sample controls (random prediction date) and stricter CPV ---")
    for k in (3, 5, 8):
        run(src, cns, k, 0, label="expiry rule")
        run(same_sample_random_control(src, cns, k), cns, k, 0, label="control: same awards, random date")
