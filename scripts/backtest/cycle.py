"""Recurring purchase cycle rule: observed re-tender dates from 8 years of TED history.

Definition fixed BEFORE the first run (no tuning after looking at results):

  NEED     Same buyer (shared Y-tunnus) and similar procedure title: title-stem Jaccard >= 0.5 (engine.T),
           after removing the stems of the buyer's own name (legacy titles often start "Buyer Oy / ...").
           Pre-eForms calls (2018 .. Sep 2023) have no real title in the TED API, so the real TITLE is read
           from the notice XML (scripts/backtest/fetch_cycle.py titles); eForms calls use the API title.
           Feasibility gate (evidence/backtest-cycle-2026-11-28/gate.txt): buyer + CPV codes alone is NOT a
           usable proxy (precision 15-36 % against titles for calls >= 180 d apart), hence titles.
  EPISODE  Calls of B for the same need within 180 days of an earlier one belong to the same episode
           (lots, re-runs, corrections); only the first call of an episode is a signal or a cycle member.
  HISTORY  At an episode call L of buyer B: walk back over B's earlier episode calls with title Jaccard >= 0.5
           to L, keeping a call if it is >= 180 d before the last kept one. H = [c1, ..., ck = L].
  RULE     IF H has >= 3 calls (L plus >= 2 prior calls of the same need: >= 2 observed intervals)
           AND every interval is within +-25 % of the median interval I
           THEN expect B's next call for that need at p = L + I,
           WITHIN p +- w, w = max(60 d, 15 % of I).
  HIT      a call of B (any era) published after L, title Jaccard >= 0.5 to L, inside [p - w, p + w].
  CONTROL  the same signals with p replaced by a random date q in [L + w + 1 d, OBS_END - w] (the whole
           window lies after L and is observable), exact hit share per signal, 1000 seeded draws
           (engine.control). Lift = hits / control mean; beats chance = lift >= 1.5 and hits > control max.
  SPLIT    train = predictions due (p) 2021-01-01 .. 2024-12-31; held-out = p 2025-01-01 .. OBS_END - w.
  LEAD     prediction made at L, so lead = hit call date - L.
  Secondary rows (reported, not the claim): 2-call histories (one interval, no regularity test);
  regular histories without the +-25 % filter.

Inputs: evidence/backtest-cycle-2026-11-28/input_cn_2018_2023.json (API list),
        evidence/backtest-cycle-2026-11-28/input_legacy_titles.json (XML titles),
        data/ted/probe/cn_2023_2026.json (eForms calls, scripts/probe/bulk_fetch.py)
Writes evidence/backtest-cycle-2026-11-28/{summary.txt,results.json,cases.json,forward.json} and
data/derived/lanes/cycle.json (contract shapes, pipeline/contract.py). Owner decision Sat 20:5x: the rule ships as
status "candidate" with beats_chance from the held-out row (it missed the strict test by one hit), and
forward.json lists its open cycles flag-ready for WATCH-tier flags.
Run: .venv/Scripts/python.exe -I scripts/backtest/cycle.py [--check]   (--check recomputes every row and
     compares it, and the lane's backtest numbers, with the stored evidence; writes nothing)
"""
import argparse
import collections
import datetime as dt
import json
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from engine import (OBS_END, ROOT, T, Report, check_against, control, core_title, d, hit_share,  # noqa: E402
                    in_window, jacc, load, quart, stems, url, write_evidence)

EV = ROOT / "evidence/backtest-cycle-2026-11-28"
SCRIPT = "scripts/backtest/cycle.py"
LIST = EV / "input_cn_2018_2023.json"
TITLES = EV / "input_legacy_titles.json"
EPISODE_DAYS = 180
MIN_CALLS = 3
REG = 0.25
TRAIN = (dt.date(2021, 1, 1), dt.date(2024, 12, 31))
TEST_START = dt.date(2025, 1, 1)
MAX_BUYERS = 3  # own procurements only (joint purchases of many buyers would link everything)
MAX_BUYER_CALLS = 300  # buyers with more own calls 2018-26 (Hansel, HUS, big cities) are left out: parallel
                       # procurements with generic titles; also keeps the XML fetch to ~8,600 notices
DAY = dt.timedelta(days=1)
TODAY = dt.date(2026, 11, 28)
LANE = ROOT / "data/derived/lanes/cycle.json"
RULE_ID = "cycle-recurring"
PLAYBOOK = ["Set a Hilma alert on this buyer and check its procurement plan",
            "Request the current contract, award decision and comparison table",
            "Watch for the market consultation or PIN and register when it opens",
            "Line up references and partners",
            "Bid / no-bid when the call is published"]


def _raw():
    rows, seen = [], set()
    for n in json.loads(LIST.read_text(encoding="utf-8")) + [r for r in load("cn_2023_2026")
                                                             if core_title(r.get("notice-title"))]:
        if n["publication-number"] in seen:
            continue
        seen.add(n["publication-number"])
        rows.append(n)
    return rows


def _own(rows):
    """Own procurements (<= 3 buyers) of buyers with <= MAX_BUYER_CALLS own calls 2018-26; buyer -> count."""
    rows = [n for n in rows if 0 < len(set(n.get("buyer-identifier") or [])) <= MAX_BUYERS]
    tot = collections.Counter(b for n in rows for b in set(n["buyer-identifier"]))
    return [n for n in rows if all(tot[b] <= MAX_BUYER_CALLS for b in set(n["buyer-identifier"]))], tot


def candidates():
    """Legacy calls whose XML title is worth fetching: own procurement of a buyer in scope, and the buyer has
    at least 2 other calls (any era) sharing a CPV code (8 digits) at >= 180 d distance (recall on eForms
    title pairs: 74.3 %, gate.txt). Cheap pre-filter only: the rule itself links by title.
    Ordered by buyer size (smallest first), so a partial fetch covers whole buyers."""
    rows, tot = _own(_raw())
    by = collections.defaultdict(list)
    for n in rows:
        for b in set(n["buyer-identifier"]):
            by[b].append((d(n["publication-date"]), set(n.get("classification-cpv") or []), n))
    out = {}
    for b, L in by.items():
        for dt_, cs, n in L:
            if core_title(n.get("notice-title")):
                continue
            k = sum(1 for d2, c2, n2 in L if n2 is not n and abs((d2 - dt_).days) >= EPISODE_DAYS and cs & c2)
            if k >= 2:
                out[n["publication-number"]] = max(tot[x] for x in n["buyer-identifier"])
    return sorted(out, key=lambda p: (out[p], p))


def calls():
    """All own calls with a real title: (date, buyers, title, stems, pubno, buyer name)."""
    xt = json.loads(TITLES.read_text(encoding="utf-8")) if TITLES.exists() else {}
    res = []
    for n in _own(_raw())[0]:
        buyers = frozenset(n["buyer-identifier"])
        t = core_title(n.get("notice-title")) or (xt.get(n["publication-number"]) or {}).get("title")
        if not t:
            continue
        bn = n.get("buyer-name")
        bn = bn[0] if isinstance(bn, list) and bn else bn
        name_st = stems(bn or "")
        st = stems(t) - name_st
        if not st:
            continue
        res.append({"date": d(n["publication-date"]), "buyers": buyers, "title": t, "st": st,
                    "pubno": n["publication-number"], "buyer_name": bn, "era": "eForms" if core_title(n.get("notice-title")) else "legacy"})
    res.sort(key=lambda c: (c["date"], c["pubno"]))
    return res


def signals(cs):
    by = collections.defaultdict(list)
    for c in cs:
        for b in c["buyers"]:
            by[b].append(c)
    # episodes: a call is an episode start if no similar call of a shared buyer in the previous 180 d
    start = {}
    for c in cs:
        start[c["pubno"]] = not any(
            0 < (c["date"] - o["date"]).days < EPISODE_DAYS or ((c["date"] == o["date"]) and o["pubno"] < c["pubno"])
            for b in c["buyers"] for o in by[b]
            if o["pubno"] != c["pubno"] and o["date"] <= c["date"] and jacc(c["st"], o["st"]) >= T)
    sigs = []
    for c in cs:
        if not start[c["pubno"]]:
            continue
        prior = sorted({o["pubno"]: o for b in c["buyers"] for o in by[b]
                        if start[o["pubno"]] and o["date"] < c["date"] and jacc(c["st"], o["st"]) >= T}.values(),
                       key=lambda o: o["date"], reverse=True)
        hist, last = [c], c["date"]
        for o in prior:
            if (last - o["date"]).days >= EPISODE_DAYS:
                hist.append(o)
                last = o["date"]
        hist.reverse()
        if len(hist) < 2:
            continue
        iv = [(b["date"] - a["date"]).days for a, b in zip(hist, hist[1:])]
        med = statistics.median(iv)
        w = max(60, round(0.15 * med))
        p = c["date"] + round(med) * DAY
        later = {o["pubno"]: o for b in c["buyers"] for o in by[b]
                 if o["date"] > c["date"] and jacc(c["st"], o["st"]) >= T}
        ms = [(o["date"], o, jacc(c["st"], o["st"])) for o in later.values()]
        sigs.append({"pub": c["date"], "pubno": c["pubno"], "title": c["title"], "buyers": c["buyers"],
                     "buyer_name": c["buyer_name"], "hist": hist, "iv": iv, "I": med, "w": w, "p": p,
                     "regular": all(abs(x - med) <= REG * med for x in iv),
                     "lo": c["date"] + (w + 1) * DAY, "hi": OBS_END - w * DAY, "ms": ms})
    return sigs


def evaluate(sigs):
    elig = [s for s in sigs if s["lo"] <= s["p"] <= s["hi"]]
    hits = [(s, in_window(s["ms"], s["p"], -s["w"], s["w"])) for s in elig]
    k = sum(1 for _, h in hits if h)
    c = control([hit_share(s["ms"], s["lo"], s["hi"], -s["w"], s["w"]) for s in elig], k)
    cm = c["control_mean"]
    leads = [(h[1] - s["pub"]).days for s, h in hits if h]
    row = {"n": len(elig), "hits": k, **c, "lift": round(k / cm, 4) if cm else None,
           "hit_rate": round(k / len(elig), 4) if elig else None,
           "control_rate": round(cm / len(elig), 4) if elig else None,
           "median_lead_days": statistics.median(leads) if leads else None, "lead_iqr": quart(leads),
           "median_interval_days": statistics.median([s["I"] for s in elig]) if elig else None}
    row["beats_chance"] = bool(row["lift"] and row["lift"] >= 1.5 and k > c["control_max"])
    return row, [(s, h) for s, h in hits if h]


def fmt(name, r):
    if not r["n"]:
        return f"{name:<44} n=0"
    return (f"{name:<44} n={r['n']:>5}  hits {r['hits']:>4} = {100*r['hit_rate']:>5.1f}%  control {r['control_mean']:>7.2f}"
            f" [{r['control_min']}-{r['control_max']}]  lift {r['lift'] if r['lift'] else '-'}"
            f"  draws>=hits {r['draws_ge_hits']}/{r['control_draws_n']}  median lead {r['median_lead_days']}"
            f"  median interval {r['median_interval_days']}  beats_chance {r['beats_chance']}")


def case(s, h):
    off, cd, o, sim = h
    return {"buyer": s["buyer_name"], "buyer_id": sorted(s["buyers"]),
            "history": [{"notice": c["pubno"], "published": str(c["date"]), "title": c["title"], "url": url(c["pubno"]),
                         "era": c["era"]} for c in s["hist"]],
            "intervals_days": s["iv"], "median_interval_days": s["I"], "predicted": str(s["p"]),
            "window": [str(s["p"] - s["w"] * DAY), str(s["p"] + s["w"] * DAY)],
            "tender": {"notice": o["pubno"], "published": str(cd), "title": o["title"], "url": url(o["pubno"])},
            "title_similarity": round(sim, 2), "offset_vs_predicted_days": off, "lead_days": (cd - s["pub"]).days}


def gate():
    """Feasibility gate: is buyer + CPV codes a usable 'same need' proxy for pre-eForms calls (which lack real
    titles)? Measured on eForms calls 2023-26 (real titles): for each call, the latest earlier call of the
    same buyer(s) >= 180 d before it that matches the proxy; precision = share of those pairs whose titles
    are similar (stem Jaccard >= 0.5; >= 0.3 in brackets). Note: classification-cpv is a sorted list, so its
    first element is the most generic code, not the main CPV."""
    rows, seen = [], set()
    for r in load("cn_2023_2026"):
        t = core_title(r.get("notice-title"))
        pid = r.get("procedure-identifier") or r["publication-number"]
        if not t or pid in seen or not r.get("buyer-identifier") or not r.get("classification-cpv"):
            continue
        seen.add(pid)
        cp = r["classification-cpv"]
        rows.append({"b": tuple(sorted(set(r["buyer-identifier"]))), "date": d(r["publication-date"]),
                     "first": cp[0], "set": frozenset(cp), "st": stems(t)})
    by = collections.defaultdict(list)
    for r in rows:
        by[r["b"]].append(r)
    nb = {b: len(v) for b, v in by.items()}
    P = [("first CPV8 equal", lambda a, b: a["first"] == b["first"]),
         ("CPV8 set equal", lambda a, b: a["set"] == b["set"]),
         ("CPV8 set equal, first code not xx000000", lambda a, b: a["set"] == b["set"] and a["first"][2:] != "000000"),
         ("CPV8 set equal, size >= 2, not xxx00000", lambda a, b: a["set"] == b["set"] and len(a["set"]) >= 2 and a["first"][3:] != "00000"),
         ("CPV8 set equal, size >= 3", lambda a, b: a["set"] == b["set"] and len(a["set"]) >= 3)]
    print(gate.__doc__)
    print(f"eForms procedures with title, buyer and CPV: {len(rows)}")
    for small in (None, 20):
        print(f"\nbuyers: {'all' if small is None else f'<= {small} procedures 2023-26'}")
        for name, f in P:
            n = h5 = h3 = 0
            for b, L in by.items():
                if small and nb[b] > small:
                    continue
                L.sort(key=lambda r: r["date"])
                for i, cur in enumerate(L):
                    prev = next((p for p in reversed(L[:i]) if (cur["date"] - p["date"]).days >= EPISODE_DAYS and f(p, cur)), None)
                    if prev:
                        j = jacc(prev["st"], cur["st"])
                        n, h5, h3 = n + 1, h5 + (j >= 0.5), h3 + (j >= 0.3)
            print(f"  {name:<42} pairs {n:>5}  precision {100*h5/max(n,1):5.1f} % ({100*h3/max(n,1):5.1f} %)")
    n = c8 = 0
    for L in by.values():
        for i, cur in enumerate(L):
            for p in L[:i]:
                if (cur["date"] - p["date"]).days >= EPISODE_DAYS and jacc(p["st"], cur["st"]) >= 0.5:
                    n, c8 = n + 1, c8 + bool(p["set"] & cur["set"])
    print(f"\nrecall of the XML pre-filter (>= 1 shared CPV8 code) on title pairs >= 180 d apart: {c8}/{n} = {100*c8/n:.1f} %")
    print("verdict: no CPV proxy reaches 70 % precision except tiny slices (n ~ 30); use real titles from the notice XML"
          " for pre-eForms calls (1 request per notice, only for pre-filtered candidates).")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--gate", action="store_true", help="print the feasibility gate (CPV proxy precision)")
    args = ap.parse_args()
    if args.gate:
        return gate()
    out = Report(quiet=args.check)
    cs = calls()
    era = collections.Counter(c["era"] for c in cs)
    out(f"calls with a real title (own procurements, <= {MAX_BUYERS} buyers): {len(cs)} ({dict(era)}); "
        f"{min(c['date'] for c in cs)} .. {max(c['date'] for c in cs)}")
    sigs = signals(cs)
    out(f"episode calls with >= 2 same-need calls in history: {len(sigs)}")
    tr = lambda s: TRAIN[0] <= s["p"] <= TRAIN[1]  # noqa: E731
    te = lambda s: s["p"] >= TEST_START  # noqa: E731
    specs = [
        ("cycle-regular-all", "PRIMARY >=3 calls, regular +-25 %, all due dates", lambda s: len(s["hist"]) >= MIN_CALLS and s["regular"]),
        ("cycle-regular-train", "PRIMARY train (due 2021-24)", lambda s: len(s["hist"]) >= MIN_CALLS and s["regular"] and tr(s)),
        ("cycle-regular-test", "PRIMARY held-out (due 2025-26)", lambda s: len(s["hist"]) >= MIN_CALLS and s["regular"] and te(s)),
        ("cycle-any3-test", ">=3 calls, no regularity filter, held-out", lambda s: len(s["hist"]) >= MIN_CALLS and te(s)),
        ("cycle-any3-train", ">=3 calls, no regularity filter, train", lambda s: len(s["hist"]) >= MIN_CALLS and tr(s)),
        ("cycle-two-test", "2 calls (one interval), held-out", lambda s: len(s["hist"]) == 2 and te(s)),
        ("cycle-two-train", "2 calls (one interval), train", lambda s: len(s["hist"]) == 2 and tr(s)),
    ]
    rows, allhits = [], {}
    out()
    for rid, name, f in specs:
        r, hs = evaluate([s for s in sigs if f(s)])
        rows.append({"id": rid, "name": name, **r})
        allhits[rid] = hs
        out(fmt(name, r))
    # dated cases: held-out hits first, then train; prefer distinct buyers
    cases, seenb = [], set()
    for rid in ("cycle-regular-test", "cycle-regular-train"):
        for s, h in sorted(allhits[rid], key=lambda x: -(x[1][1] - x[0]["pub"]).days):
            b = tuple(sorted(s["buyers"]))
            if b in seenb:
                continue
            seenb.add(b)
            cases.append({"split": rid, **case(s, h)})
    out()
    out(f"dated cases: {len(cases)} (one per buyer); first 5:")
    for c in cases[:5]:
        hist = " -> ".join(f"{x['published']} {x['notice']}" for x in c["history"])
        out(f"  {c['buyer']}: {hist} => predicted {c['predicted']} => call {c['tender']['published']} "
            f"{c['tender']['notice']} '{c['tender']['title'][:70]}' (lead {c['lead_days']} d)")
    # forward: regular cycles whose window is still open today (the live list)
    fwd = []
    for s_ in sigs:
        if (len(s_["hist"]) >= MIN_CALLS and s_["regular"] and s_["p"] + s_["w"] * DAY >= TODAY
                and not any(cd > s_["pub"] for cd, *_ in s_["ms"])):
            ids = sorted(s_["buyers"])
            fwd.append({"flag_id": f"{RULE_ID}:{s_['pubno']}", "rule_id": RULE_ID, "tier": "watch",
                        "buyer": s_["buyer_name"] or "", "buyer_id": ids[0], "buyer_ids": ids, "what": s_["title"],
                        "signal": {"date": str(s_["pub"]), "source_type": "ted_call_or_cancellation",
                                   "source_url": url(s_["pubno"]),
                                   "title": f"Call {s_['pubno']} of {fi(s_['pub'])}, the latest of {len(s_['hist'])} "
                                            f"calls for this need (every ~{round(s_['I'])} d)",
                                   "quote": s_["title"], "quote_verified": True},
                        "basis": (f"Calls for this need on {', '.join(fi(c['date']) for c in s_['hist'])}: intervals "
                                  f"{', '.join(str(i) for i in s_['iv'])} d, median {round(s_['I'])} d; next call "
                                  f"expected {fi(s_['p'])} +- {s_['w']} d"),
                        "expected_date": str(s_["p"]), "window_start": str(s_["p"] - s_["w"] * DAY),
                        "window_end": str(s_["p"] + s_["w"] * DAY),
                        "expected_basis": "last call + median interval of this buyer's past calls for the need",
                        "history": [{"notice": c["pubno"], "published": str(c["date"]), "title": c["title"],
                                     "url": url(c["pubno"])} for c in s_["hist"]],
                        "intervals_days": s_["iv"], "median_interval_days": s_["I"], "past_case_ids": []})
    fwd.sort(key=lambda f: (f["expected_date"], f["flag_id"]))
    out(f"forward (regular cycles, window open on {TODAY}, no similar call yet): {len(fwd)}; "
        f"expected within 90 d: {sum(f['expected_date'] <= str(TODAY + 90 * DAY) for f in fwd)}")
    results = {"rule": "cycle", "definition": __doc__.split("Inputs:")[0].strip(), "primary": "cycle-regular-test",
               "rows": rows}
    prim = next(r for r in rows if r["id"] == results["primary"])
    if args.check:
        errs = check_against(EV, results)
        if LANE.exists():
            lr = json.loads(LANE.read_text(encoding="utf-8"))["rules"][0]["backtest"]
            errs += [f"lane {LANE.name}: backtest.{k} = {lr.get(k)} but recomputed {prim.get(k)}"
                     for k in ("n", "hits", "control_mean", "control_max", "median_lead_days", "control_draws")
                     if lr.get(k) != prim.get(k)]
        else:
            errs.append(f"{LANE.name} is missing: run without --check")
        print("\n".join(errs) if errs else f"ok: {len(rows)} rows recompute" + (", lane matches" if LANE.exists() else ""))
        return 1 if errs else 0
    write_evidence(EV, SCRIPT, results, out.lines, cases)
    case_ids = write_lane(prim, cases)
    for f in fwd:  # past cases of the same buyer
        f["past_case_ids"] = [cid for cid, ids in case_ids if set(ids) & set(f["buyer_ids"])]
    (EV / "forward.json").write_text(json.dumps({"as_of": str(TODAY), "rule_id": RULE_ID, "tier": "watch",
                                                 "flags": fwd}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {LANE.relative_to(ROOT)} (status {'backtested' if prim['beats_chance'] else 'candidate'}) and forward.json")
    return 0


def fi(x):
    y, m, dd = str(x).split("-")
    return f"{int(dd)}.{int(m)}.{y}"


def write_lane(prim, cases):
    from engine import viran_first
    lane_cases = []
    for c in cases:
        L, t = c["history"][-1], c["tender"]
        x, y = dt.date.fromisoformat(L["published"]), dt.date.fromisoformat(t["published"])
        vf = viran_first(set(c["buyer_id"]), stems(t["title"]), x, y)
        ve = vf["date"] if vf else y
        hist = ", ".join(f"{fi(h['published'])} ({h['notice']})" for h in c["history"])
        lane_cases.append({
            "case_id": f"cycle-ted-fi-{t['notice']}", "rule_id": RULE_ID,
            "signal": {"date": str(x), "source_type": "ted_call_or_cancellation", "source_url": L["url"],
                       "title": f"Call {L['notice']} of {fi(x)}, the latest of {len(c['history'])} calls for this need "
                                f"(every ~{round(c['median_interval_days'])} d)",
                       "quote": L["title"], "quote_verified": True},
            "tender": {"date": str(y), "notice_ref": f"ted:FI:{t['notice']}", "url": t["url"], "title": t["title"],
                       "buyer": c["buyer"] or "", "buyer_id": c["buyer_id"][0], "kind": "call"},
            "lead_days": (y - x).days, "viran_earliest_date": str(ve), "lead_vs_viran_days": (ve - x).days,
            "link_reason": (f"Same buyer (Y-tunnus {', '.join(c['buyer_id'])}) and similar titles (stem Jaccard >= 0.5). "
                            f"Calls for this need on {hist}: intervals {', '.join(str(i) for i in c['intervals_days'])} d, "
                            f"median {round(c['median_interval_days'])} d, so the next call was expected on "
                            f"{fi(c['predicted'])} (window {fi(c['window'][0])}-{fi(c['window'][1])}). It came on {fi(y)} "
                            f"({c['offset_vs_predicted_days']:+d} d vs predicted): '{t['title']}'."),
            "evidence_path": "evidence/backtest-cycle-2026-11-28/cases.json"})
        lane_cases[-1]["_ids"] = c["buyer_id"]
    rule = {
        "rule_id": RULE_ID, "name": "Recurring purchase cycle: last call + usual interval",
        "trigger_type": "recurring_cycle",
        "upstream_source": "The buyer's own past calls for tenders on TED (2018-2026; titles from the notice XML before eForms)",
        "logic": ("IF buyer B has published calls for the same need (same Y-tunnus, title-stem Jaccard >= 0.5, "
                  "calls >= 180 d apart) at least 3 times, and every interval is within +-25 % of the median interval I, "
                  "THEN expect B's next call for that need at last call + I, WITHIN +-max(60 d, 15 % of I)"),
        "status": "backtested" if prim["beats_chance"] else "candidate",
        "backtest": {
            "population": ("Finnish own calls for tenders (<= 3 buyers; buyers with <= 300 own calls 2018-26) on TED "
                           "2018-2026, held-out split: predictions due 2025-01-01 or later with the whole window observable "
                           "by 27.11.2026. Definition fixed before the run (scripts/backtest/cycle.py)."),
            "n": prim["n"], "hits": prim["hits"], "control_mean": prim["control_mean"], "lift": prim["lift"],
            "window": "predicted date +- max(60 d, 15 % of the median interval)",
            "median_lead_days": prim["median_lead_days"],
            "evidence_path": "evidence/backtest-cycle-2026-11-28/results.json",
            "base_rate": (f"{100*prim['hit_rate']:.1f} % vs {100*prim['control_rate']:.1f} % at a random date after the "
                          f"last call (draws >= hits {prim['draws_ge_hits']}/1000); median interval "
                          f"{prim['median_interval_days']} d"),
            "control_max": prim["control_max"], "control_draws": prim["control_draws"]},
        "playbook": PLAYBOOK, "case_ids": [c["case_id"] for c in lane_cases],
        "found_by": ("History lane: hand-built from 8 years of TED history (2018-2026). "
                     + ("" if prim["beats_chance"] else
                        f"Candidate: missed the strict held-out test by one hit ({prim['hits']} vs best random draw "
                        f"{prim['control_max']}, draws >= hits {prim['draws_ge_hits']}/1000); train 2021-24 beats chance.")),
        "beats_chance": prim["beats_chance"]}
    ids = [(c["case_id"], c.pop("_ids")) for c in lane_cases]
    LANE.write_text(json.dumps({"lane": "cycle", "generated_by": SCRIPT, "rules": [rule], "cases": lane_cases},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    return ids


if __name__ == "__main__":
    sys.exit(main())
