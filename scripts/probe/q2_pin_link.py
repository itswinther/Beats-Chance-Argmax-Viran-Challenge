"""Q2: PIN -> CN linkage. (a) explicit eForms link previous-planning-identifier-lot (BT-125(i)) in CNs;
(b) heuristic same buyer-identifier + CPV prefix, first CN within 1..365 days after the PIN; control = same rule looking 365 days BEFORE the PIN."""
import json, pathlib, datetime as dt, statistics, collections
P = pathlib.Path(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'data', 'ted', 'probe'))
def d(s): return dt.date.fromisoformat(s[:10])
L = lambda f: json.loads((P/f).read_text(encoding="utf-8"))
pins, cns = L("pin_2023_2026.json"), L("cn_2023_2026.json")
print("PIN notice types:", dict(collections.Counter(p["notice-type"] for p in pins)), "CNs:", len(cns))
pinby = {p["publication-number"]: p for p in pins}
lk = [c for c in cns if c.get("previous-planning-identifier-lot")]
res = [(c, pinby.get(i)) for c in lk for i in set(c["previous-planning-identifier-lot"])]
ok = [(c, p) for c, p in res if p]
lags = [(d(c["publication-date"]) - d(p["publication-date"])).days for c, p in ok]
print(f"(a) CNs 2023-2026 with previous-planning-identifier-lot: {len(lk)} / {len(cns)} ({100*len(lk)/len(cns):.1f}%); "
      f"ids resolving to a fetched PIN by publication-number: {len(ok)} / {len(res)}; median lag {statistics.median(lags) if lags else None} d, IQR {statistics.quantiles(lags, n=4) if len(lags)>3 else None}")
fmt = collections.Counter("pubno" if i.count("-")==1 else "uuid" for c in lk for i in set(c["previous-planning-identifier-lot"])); print("    id formats:", dict(fmt))
byb = collections.defaultdict(list)
for c in cns:
    for b in set(c.get("buyer-identifier") or []): byb[b].append(c)
OBS = dt.date(2026, 11, 27)
for k in (3, 5):
    for direction in (1, -1):
        samp = hit = 0; lag = []
        for p in pins:
            if p["notice-type"] != "pin-only": continue
            pd = d(p["publication-date"])
            if pd + dt.timedelta(days=365) > OBS or pd - dt.timedelta(days=365) < dt.date(2023, 1, 1): continue
            samp += 1; cp = {x[:k] for x in p.get("classification-cpv") or []}; best = None
            for b in set(p.get("buyer-identifier") or []):
                for c in byb.get(b, []):
                    g = (d(c["publication-date"]) - pd).days * direction
                    if 1 <= g <= 365 and cp & {x[:k] for x in c.get("classification-cpv") or []}:
                        best = g if best is None else min(best, g)
            if best is not None: hit += 1; lag.append(best)
        print(f"(b) pin-only {'AFTER' if direction==1 else 'BEFORE(control)'} cpv{k}: sample={samp} with CN within 365d={hit} ({100*hit/samp:.1f}%) median gap={statistics.median(lag)}d")
