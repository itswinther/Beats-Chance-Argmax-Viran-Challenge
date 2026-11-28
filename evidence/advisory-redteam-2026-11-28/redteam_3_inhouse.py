"""Advisory red-team of the in-house register backtest (scripts/inhouse/backtest_register.py). Read-only.

Tests:
  A  split the 89-day window at the filing deadline 30.9.2026 (hits before the register closed may not be predictions)
  B  seasonal control: same pairs, same calendar window (1.9-28.11) in 2023, 2024, 2025
  C  difference-in-differences: buyers NOT on the register, same CPV classes, same windows (is autumn 2026 just busy?)
Run: .venv/Scripts/python.exe -I evidence/advisory-redteam-2026-11-28/redteam_3_inhouse.py
Writes evidence/advisory-redteam-2026-11-28/redteam_3_inhouse.txt
"""
import bisect, datetime as dt, json, pathlib, random, statistics, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/inhouse")); sys.stdout.reconfigure(encoding="utf-8")
import backtest_register as B  # helpers only; main() is not called

EV = ROOT / "evidence/inhouse-2026-11-28"
reg = json.loads((EV / "register_raw.json").read_text(encoding="utf-8"))
ted = json.loads((EV / "ted_fi_calls_2023_2026.json").read_text(encoding="utf-8"))["notices"]
for n in ted:
    n["d"] = dt.date.fromisoformat(n["date"])
pairs = {}
for r in reg["rows"]:
    cls = r.get("Palvelu- tai hankintaluokka")
    if cls in B.CLASS_CPV and r.get("Hankintayksikkö"):
        pairs.setdefault((r["Hankintayksikkö"], cls), []).append(r)
tend = [k for k in pairs if any((r.get("Suunniteltu korvaava ratkaisu") or "") in ("Kilpailutus", "Konkurrensutsättning") for r in pairs[k])]
cache, reg_notice_ids = {}, set()
hits = {}
for (buyer, cls) in pairs:
    if buyer not in cache:
        cache[buyer] = [n for n in ted if B.ted_matches(B.name_keys(buyer), n["buyers"])]
        reg_notice_ids.update(id(n) for n in cache[buyer])
    pref = B.CLASS_CPV[cls]
    hits[(buyer, cls)] = sorted(n["d"] for n in cache[buyer] if any(c.startswith(pref) for c in n["cpv"]))

def count(subset, a, b):
    return sum(1 for k in subset if bisect.bisect_right(hits[k], b) > bisect.bisect_left(hits[k], a))

lines = []
def o(s=""): print(s); lines.append(s)
W0, W1, DL = dt.date(2026, 9, 1), dt.date(2026, 11, 28), dt.date(2026, 9, 30)
rng = random.Random(7)
starts = [B.CONTROL_RANGE[0] + dt.timedelta(days=rng.randrange((B.CONTROL_RANGE[1] - B.CONTROL_RANGE[0]).days)) for _ in range(30)]
for label, subset in (("all pairs", list(pairs)), ("planned tender", tend)):
    h = count(subset, W0, W1); ctrl = statistics.mean(count(subset, s, s + (W1 - W0)) for s in starts)
    o(f"[{label}] n={len(subset)} reproduce: hits {h}, control {ctrl:.1f}, lift {h/ctrl:.2f}")
    # A: split at the deadline; controls of matching length
    for a, b, nm in ((W0, DL, "1.9-30.9 (before the register closed)"), (DL + dt.timedelta(1), W1, "1.10-28.11 (after)")):
        hh = count(subset, a, b); cc = statistics.mean(count(subset, s, s + (b - a)) for s in starts)
        o(f"   A {nm}: hits {hh} vs control {cc:.1f} -> lift {hh/cc:.2f}")
    # B: same season in earlier years
    seas = [count(subset, dt.date(y, 9, 1), dt.date(y, 11, 28)) for y in (2023, 2024, 2025)]
    o(f"   B same window 1.9-28.11 in 2023/2024/2025: {seas} -> lift vs seasonal mean {h/statistics.mean(seas):.2f}")

# C: buyers not on the register, same CPV classes: notices per class in window vs controls/seasons
o("")
o("C  difference-in-differences: TED notices by buyers NOT matched to any register buyer, per CPV class used above")
others = [n for n in ted if id(n) not in reg_notice_ids]
# pair-level like the rule: (first buyer name, register class) pairs with a notice in the window
ohits = {}
for n in others:
    for cls, pref in B.CLASS_CPV.items():
        if any(c.startswith(tuple(pref)) for c in n["cpv"]):
            ohits.setdefault(((n["buyers"] or [""])[0], cls), []).append(n["d"])
for k in ohits: ohits[k].sort()
def oc(a, b): return sum(1 for v in ohits.values() if bisect.bisect_right(v, b) > bisect.bisect_left(v, a))
oh = oc(W0, W1); octrl = statistics.mean(oc(s, s + (W1 - W0)) for s in starts)
oseas = [oc(dt.date(y, 9, 1), dt.date(y, 11, 28)) for y in (2023, 2024, 2025)]
o(f"   non-register (buyer, class) pairs ({len(ohits)}): window {oh}, random-window control {octrl:.1f} (lift {oh/octrl:.2f}), same season 2023-25 {oseas} (lift {oh/statistics.mean(oseas):.2f})")
h = count(tend, W0, W1); ctrl = statistics.mean(count(tend, s, s + (W1 - W0)) for s in starts)
o(f"   planned-tender pairs: lift {h/ctrl:.2f} / non-register lift {oh/octrl:.2f} = {(h/ctrl)/(oh/octrl):.2f} (diff-in-diff vs random windows)")
seas = [count(tend, dt.date(y, 9, 1), dt.date(y, 11, 28)) for y in (2023, 2024, 2025)]
o(f"   planned-tender pairs, seasonal: lift {h/statistics.mean(seas):.2f} / non-register seasonal {oh/statistics.mean(oseas):.2f} = {(h/statistics.mean(seas))/(oh/statistics.mean(oseas)):.2f}")
(pathlib.Path(__file__).with_suffix(".txt")).write_text(
    f"run_at {dt.datetime.now().isoformat(timespec='seconds')}\ncommand .venv/Scripts/python.exe -I evidence/advisory-redteam-2026-11-28/redteam_3_inhouse.py\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
