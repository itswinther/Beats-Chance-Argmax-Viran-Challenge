"""Run the pre-registered pin-stated-date test (scripts/stated_date/prereg.json, commit 43ec982).
Writes evidence/signal-ideas-2026-11-29/pin-stated-date.{txt,json}"""
import datetime as dt, json, pathlib, statistics, sys
sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING; check_all reads this output as UTF-8
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/backtest")); sys.path.insert(0, str(ROOT / "scripts"))
from engine import DAY, OBS_END, core_title, d, evaluate, load, matches, stems, url  # noqa
from test_signal import verdict  # noqa
PREREG = "43ec982416bf287d34085364d56f145569632f23"
EV = ROOT / "evidence/signal-ideas-2026-11-29"
fut = {n["publication-number"]: n.get("future-notice") for n in
       json.loads((ROOT / "data/ted/probe/pin_future_2023_2026.json").read_text(encoding="utf-8"))}
rows = sorted(load("pin_2023_2026"), key=lambda n: n["publication-date"])
L = []
def out(s=""):
    print(s); L.append(s)
pins, seen = [], set()
for n in rows:
    t = core_title(n.get("notice-title"))
    if not t:
        continue
    buyers = frozenset(n.get("buyer-identifier") or [])
    key = (buyers, t.lower())
    if key in seen:
        continue
    seen.add(key)
    pub = d(n["publication-date"])
    f = fut.get(n["publication-number"])
    S = dt.date.fromisoformat(f[:10]) if f else None
    st = stems(t)
    pins.append(dict(pub=pub, S=S, buyers=buyers, st=st, title=t, pubno=n["publication-number"],
                     buyer_name=n.get("buyer-name"), year=pub.year,
                     ms=matches(buyers, st, n.get("procedure-identifier"), after=pub)))
withS = [p for p in pins if p["S"]]
res = {"prereg_commit": PREREG, "raw_pins": len(rows), "raw_with_stated": sum(1 for n in rows if fut.get(n["publication-number"])),
       "dedup_pins": len(pins), "dedup_with_stated": len(withS)}
P = json.loads((ROOT / "scripts/stated_date/prereg.json").read_text(encoding="utf-8"))
res["rule_main"], res["rule_variant"] = P["main"]["rule"], P["variant"]["rule"]
out("RULE (main)    " + P["main"]["rule"])
out("RULE (variant) " + P["variant"]["rule"])
out("TARGET " + P["target"])
out("CONTROL main: " + P["main"]["control"] + "; variant: " + P["variant"]["control"])
out("NOTE both controls draw exactly the same set of 121-day windows (all after the PIN), so main and variant share one chance baseline; only the anchor differs.")
out("NOTE " + P["note"])
out()
out(f"Pre-registration commit {PREREG} (scripts/stated_date/prereg.json)")
out(f"PINs FI 2023-01..2026-11: {len(rows)} raw, {res['raw_with_stated']} state a call date (BT-127)")
out(f"first per buyer+title with a real eForms title: {len(pins)}; of which state a date: {len(withS)}")
neg = [p for p in withS if p["S"] <= p["pub"]]
res["stated_on_or_before_pub"] = len(neg)
fwd = [p for p in withS if p["S"] > OBS_END]
res["forward_flags_stated_after_obs_end"] = len(fwd)
fwd_win = [p for p in withS if OBS_END - 60 * DAY < p["S"] <= OBS_END]
res["stated_window_crosses_obs_end"] = len(fwd_win)
out(f"stated date <= PIN date: {len(neg)}; stated date after 2026-11-27 (forward flags, unscorable): {len(fwd)}; "
    f"window S+60 crosses 2026-11-27: {len(fwd_win)}")
# stated vs actual
err = []
for p in withS:
    if p["S"] > OBS_END or not p["ms"]:
        continue
    first = min(cd for cd, *_ in p["ms"])
    err.append((first - p["S"]).days)
ae = [abs(e) for e in err]
res["stated_vs_actual"] = {"n": len(err), "median_error_days": statistics.median(err), "median_abs_error_days": statistics.median(ae),
                           "share_within_60": round(sum(a <= 60 for a in ae) / len(ae), 4),
                           "share_within_30": round(sum(a <= 30 for a in ae) / len(ae), 4),
                           "share_call_before_stated": round(sum(e < 0 for e in err) / len(err), 4)}
out(f"stated vs actual (PINs with S <= 2026-11-27 and any matching call after the PIN, first such call; n={len(err)}): "
    f"median error (call - S) {res['stated_vs_actual']['median_error_days']} d, median |error| {res['stated_vs_actual']['median_abs_error_days']} d, "
    f"within 60 d {100*res['stated_vs_actual']['share_within_60']:.1f} %, within 30 d {100*res['stated_vs_actual']['share_within_30']:.1f} %")
# the pre-registered signal set
sub = [p for p in withS if p["S"] >= p["pub"] + 61 * DAY and p["S"] + 60 * DAY <= OBS_END and p["pub"] + 121 * DAY <= OBS_END]
res["signal_set"] = len(sub)
out(f"pre-registered signal set (S >= pub+61, S+60 <= 2026-11-27, pub+121 <= 2026-11-27): {len(sub)}")
out()
res["rows"], allhits = [], {}
for rid, mk, a, b in (("stated/121d", lambda s: dict(s, p=s["S"], lo=s["pub"] + 61 * DAY, hi=OBS_END - 60 * DAY), -60, 60),
                      ("pubanchor/121d", lambda s: dict(s, p=s["pub"], lo=s["pub"], hi=OBS_END - 121 * DAY), 1, 121)):
    for sp, f in (("2023-24", lambda s: s["year"] <= 2024), ("2025-26", lambda s: s["year"] >= 2025)):
        r, hits = evaluate([mk(s) for s in sub if f(s)], a, b)
        r = {k: v for k, v in r.items() if k != "control_draws"}
        res["rows"].append({"id": f"{rid}/{sp}", **r}); allhits[f"{rid}/{sp}"] = hits
        out(f"{rid}/{sp:<8} n={r['n']:>4} hits {r['hits']:>4} ({100*(r['hit_rate'] or 0):.1f} %) control mean {r['control_mean']} "
            f"(max {r['control_max']}) draws>=hits {r['draws_ge_hits']}/1000 lift {r['lift']} median lead PIN->call {r['median_lead_days']} d")
R = {r["id"]: r for r in res["rows"]}
res["verdict_main"] = verdict(R["stated/121d/2025-26"], R["stated/121d/2023-24"])
res["verdict_variant"] = verdict(R["pubanchor/121d/2025-26"], R["pubanchor/121d/2023-24"])
out()
out("VERDICT main (stated date):    " + res["verdict_main"])
out("VERDICT variant (pub anchor): " + res["verdict_variant"])
cases = []
for rid in ("stated/121d/2025-26", "stated/121d/2023-24"):
    for s, h in sorted(allhits[rid], key=lambda x: (-x[1][3], abs(x[1][0]))):
        off, cd, rec, sim = h
        cases.append({"buyer": s["buyer_name"], "pin": s["pubno"], "pin_published": str(s["pub"]), "stated_call_date": str(s["S"]),
                      "pin_title": s["title"], "pin_url": url(s["pubno"]), "call": rec[4], "call_published": str(cd),
                      "call_title": rec[3], "call_url": url(rec[4]), "call_minus_stated_days": off,
                      "lead_pin_to_call_days": (cd - s["pub"]).days, "title_similarity": round(sim, 2), "split": rid[-7:]})
res["cases"] = cases[:3] if len([c for c in cases if c["split"] == "2025-26"]) < 3 else [c for c in cases if c["split"] == "2025-26"][:3]
res["all_main_hits"] = len(cases)
out(); out("Dated cases (main rule hits):")
for c in res["cases"]:
    out(f"  {c['buyer']}: PIN {c['pin_published']} states {c['stated_call_date']} -> call {c['call_published']} "
        f"({c['call_minus_stated_days']:+d} d vs stated, lead {c['lead_pin_to_call_days']} d)\n    {c['pin_title']} | {c['call_title']}\n    {c['pin_url']}\n    {c['call_url']}")
if "--check" in sys.argv[1:]:  # recompute and compare with the committed evidence (scripts/backtest/check_all.py)
    old = json.loads((EV / "pin-stated-date.json").read_text(encoding="utf-8"))
    new = json.loads(json.dumps(res, ensure_ascii=False, default=str))
    errs = [f"{k}: evidence {old.get(k)!r} != recomputed {new.get(k)!r}" for k in sorted(set(old) | set(new))
            if old.get(k) != new.get(k)]
    txt = (EV / "pin-stated-date.txt").read_text(encoding="utf-8").splitlines()[3:]
    lines = "\n".join(L).splitlines()
    if txt[:len(lines)] != lines:
        errs.append("pin-stated-date.txt: printed lines differ from the recomputed ones")
    print("ok: pin-stated-date recomputes" if not errs else "pin-stated-date does NOT recompute:\n  " + "\n  ".join(errs))
    sys.exit(1 if errs else 0)
EV.mkdir(parents=True, exist_ok=True)
head = [f"run_at {dt.datetime.now().isoformat(timespec='seconds')}", "command .venv/Scripts/python.exe -I scripts/stated_date/run.py", ""]
(EV / "pin-stated-date.txt").write_text("\n".join(head + L) + "\n", encoding="utf-8")
(EV / "pin-stated-date.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
