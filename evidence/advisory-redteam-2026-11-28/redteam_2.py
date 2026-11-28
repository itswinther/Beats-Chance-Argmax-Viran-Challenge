"""Advisory: recall of the title-match method on ground-truth PIN -> CN links (BT-125). Read-only."""
import json, pathlib, statistics, sys, collections
ROOT = pathlib.Path(sys.argv[1]); sys.path.insert(0, str(ROOT / "scripts/backtest")); sys.stdout.reconfigure(encoding="utf-8")
import engine as E
L = lambda f: json.loads((ROOT / f"data/ted/probe/{f}.json").read_text(encoding="utf-8"))
pins = {p["publication-number"]: p for p in L("pin_2023_2026")}; cns = L("cn_2023_2026")
pairs = []
for c in cns:
    for x in set(c.get("previous-planning-identifier-lot") or []):
        if x in pins: pairs.append((pins[x], c))
out = []
def o(s=""): print(s); out.append(s)
o(f"ground-truth pairs: CN cites a fetched PIN in previous-planning-identifier-lot (BT-125): {len(pairs)}")
stat = collections.Counter(); sims = []; lags = []
for p, c in pairs:
    tp, tc = E.core_title(p.get("notice-title")), E.core_title(c.get("notice-title"))
    sameb = bool(set(p.get("buyer-identifier") or []) & set(c.get("buyer-identifier") or []))
    if not tp or not tc: stat["no real title on one side"] += 1; continue
    s = E.jacc(E.stems(tp), E.stems(tc)); sims.append(s)
    lag = (E.d(c["publication-date"]) - E.d(p["publication-date"])).days; lags.append(lag)
    stat["same buyer" if sameb else "different buyer id"] += 1
    if sameb and s >= 0.5: stat["found by rule matcher (same buyer, Jaccard>=0.5)"] += 1
    if sameb and s >= 0.5 and 1 <= lag <= 365: stat["... and inside +1..+365 d"] += 1
o(str(dict(stat)))
n = len(sims)
o(f"title Jaccard on true pairs (n={n}): median {statistics.median(sims):.2f}; share >= 0.5: {sum(s>=0.5 for s in sims)/n:.1%}; >= 0.3: {sum(s>=0.3 for s in sims)/n:.1%}")
o(f"PIN -> CN lag on true pairs: median {statistics.median(lags)} d, deciles {[round(x) for x in statistics.quantiles(lags, n=10)]}")
miss = [(p, c) for p, c in pairs if E.core_title(p.get('notice-title')) and E.core_title(c.get('notice-title')) and E.jacc(E.stems(E.core_title(p['notice-title'])), E.stems(E.core_title(c['notice-title']))) < 0.5][:6]
o("examples of true pairs the matcher misses:")
for p, c in miss: o(f"  {p['publication-number']} '{E.core_title(p['notice-title'])[:55]}' -> {c['publication-number']} '{E.core_title(c['notice-title'])[:55]}'")
pathlib.Path(sys.argv[2]).write_text("\n".join(out) + "\n", encoding="utf-8")
