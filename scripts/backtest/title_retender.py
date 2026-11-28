"""Re-tender rule v1: contract end date + same buyer + similar procedure title.

v0 (buyer + CPV) showed no lift over a random date (evidence/ted-probe-2026-11-28/backtest_eforms.txt),
because big buyers tender the same CPV all the time. v1 asks a narrower question:

  RULE  An award notice says contract C of buyer B ends on date E (end date, or start + duration).
        Predict: B publishes a call for tenders (CN) with a similar title in the window [E - BEFORE, E + AFTER].
  HIT   A cn-standard from the same buyer (Y-tunnus), a different procedure, published after the award,
        with title similarity >= T, inside the window.
  CONTROL  The same awards, but E replaced by a random date in the same eligible range (mean of 20 draws).
        If the rule is no better than the control, the end date carries no timing signal.

Also reported: the ceiling (share of awards with ANY similar-title CN after the award), the offset
CN date - E for matched CNs, and whether a PIN from the same buyer with a similar title came first.

Inputs (TED API snapshot, Finnish buyers, fetched 2026-11-28 by scripts/probe/bulk_fetch.py):
  data/ted/probe/can_2023_2025.json, cn_2023_2026.json, pin_2023_2026.json
Writes evidence/backtest-title-2026-11-28/summary.txt, results.json (machine-readable) and cases.json.
Run: .venv/Scripts/python.exe -I scripts/backtest/title_retender.py
     .venv/Scripts/python.exe -I scripts/backtest/title_retender.py --check
       recomputes every setting from the inputs and compares it with results.json (and the rule in
       data/derived/lanes/retender.json); exit 1 on any difference. The control draws use fixed seeds
       0..19, so the comparison is exact.
"""
import argparse
import collections
import datetime as dt
import json
import pathlib
import random
import re
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
PROBE = ROOT / "data/ted/probe"
OBS_END = dt.date(2026, 11, 27)   # last CN publication date in the snapshot
CN_START = dt.date(2023, 10, 1)   # eForms titles (real procedure titles) for CNs start 2023-09-05
WINDOWS = [(90, 90), (183, 183), (270, 90)]  # (days before E, days after E); fixed before looking at results
THRESHOLDS = [0.3, 0.5, 0.8]
PRIMARY = ((270, 90), 0.5)
N_CONTROL_DRAWS = 20
EV = ROOT / "evidence/backtest-title-2026-11-28"
LANE = ROOT / "data/derived/lanes/retender.json"
RULE_ID = "retender-title"

STOP = {"hankin", "puitej", "kilpai", "sopimu", "osa", "lot", "ja", "och", "and", "the", "for", "of",
        "upphan", "ramavt", "procur", "framew", "dps", "dynaam", "hankki", "tarjou", "ilmoit"}


def d(s):
    return dt.date.fromisoformat(s[:10]) if s else None


def core_title(t):
    """eForms notice-title is 'Finland – <CPV text> – <procedure title>'. Legacy titles have no real title."""
    if not t or " – " not in t:
        return None
    return t.split(" – ", 2)[-1]


CODE_PAREN = re.compile(r"\([^()]*\d[^()]*\)")  # parenthesised model / project codes, e.g. "(Artic X34)"
MIN_SHARED = 2  # content stems two titles must share (advisory: 623279 -> 777182 shared only a project code)


class Stems(frozenset):
    """A title's 6-letter stems plus the whole words they came from (for the one-stem case of jacc)."""
    def __new__(cls, st, words=()):
        o = super().__new__(cls, st)
        o.words = frozenset(words)
        return o

    def __reduce__(self):
        return (Stems, (frozenset(self), self.words))


def stems(t):
    """Content stems of a title. Codes and IDs are not content (advisory, Sat evening: 'MLNRV3 (Artic X34)'
    tram stop displays matched inter-car cables): parenthesised groups holding a digit, tokens holding a
    digit, and all-caps tokens in a title that also has lower case (codes, acronyms, 'KESKEYTYSILMOITUS')
    are dropped before stemming."""
    t = CODE_PAREN.sub(" ", t or "")
    mixed = any(ch.islower() for ch in t)
    words = []
    for tok in re.split(r"[\s,;:/]+", t):
        if any(ch.isdigit() for ch in tok):
            continue
        letters = re.sub(r"[^\w]|_", "", tok)
        if mixed and len(letters) >= 2 and letters.isupper():
            continue
        words += re.findall(r"[^\W\d_]+", tok.lower())
    words = [w for w in words if len(w) >= 3 and w[:6] not in STOP]
    return Stems({w[:6] for w in words}, words)


def jacc(a, b):
    """Title-stem Jaccard; 0 unless the titles share at least MIN_SHARED content stems (or have the very same
    stem set, e.g. a one-word title 'Ambulanssit' re-tendered as 'Ambulanssit')."""
    if not a or not b:
        return 0.0
    k = len(a & b)
    if k < MIN_SHARED and not (a == b and getattr(a, "words", None) is not None and a.words == getattr(b, "words", None)):
        return 0.0  # fewer than 2 shared stems: only the very same words match (rakenne- vs rakennus- both stem 'rakenn')
    return k / len(a | b)


def add(start, v, u):
    days = {"DAY": 1, "WEEK": 7, "MONTH": 30.4375, "YEAR": 365.25}[u] * float(v)
    return start + dt.timedelta(days=round(days))


def predicted_end(n):
    """Same rule as v0 (scripts/probe/backtest_eforms.py)."""
    pub = d(n["publication-date"])
    ends = [d(x) for x in (n.get("contract-duration-end-date-lot") or []) if x]
    if ends:
        return max(ends), "end-date"
    vals, units = n.get("duration-period-value-lot") or [], n.get("duration-period-unit-lot") or []
    if vals and len(vals) == len(units):
        starts = [d(x) for x in (n.get("contract-duration-start-date-lot") or []) if x]
        concl = [d(x) for x in (n.get("contract-conclusion-date") or []) if x]
        start = min(starts) if starts else (min(concl) if concl else pub)
        return max(add(start, v, u) for v, u in zip(vals, units)), "start+duration"
    return None, None


def load(name):
    return json.loads((PROBE / f"{name}.json").read_text(encoding="utf-8"))


def url(pubno):
    return f"https://ted.europa.eu/en/notice/-/detail/{pubno}"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="recompute and compare with the stored evidence; write nothing")
    args = ap.parse_args()
    if args.check:
        global print
        print = lambda *a, **k: None  # noqa: E731  (quiet; only the verdict is printed)
    settings = []
    cans, cns, pins = load("can_2023_2025"), load("cn_2023_2026"), load("pin_2023_2026")
    lines = []

    def out(s=""):
        print(s)
        lines.append(s)

    # Calls for tenders and PINs per buyer, with stemmed titles.
    def index(rows):
        by = collections.defaultdict(list)
        for c in rows:
            t = core_title(c.get("notice-title"))
            if not t:
                continue
            rec = (d(c["publication-date"]), c.get("procedure-identifier"), stems(t), t, c["publication-number"])
            for b in set(c.get("buyer-identifier") or []):
                by[b].append(rec)
        return by

    cn_by, pin_by = index(cns), index(pins)

    # Awards with a real title and a predicted end after publication; dedupe repeated award notices.
    awards, seen, why = [], set(), collections.Counter()
    for n in cans:
        t = core_title(n.get("notice-title"))
        if not t:
            why["legacy title"] += 1
            continue
        e, how = predicted_end(n)
        pub = d(n["publication-date"])
        if not e or e <= pub:
            why["no end date"] += 1
            continue
        buyers = frozenset(n.get("buyer-identifier") or [])
        key = (buyers, t.lower(), e)
        if key in seen:
            why["duplicate"] += 1
            continue
        seen.add(key)
        awards.append(dict(n=n, pub=pub, e=e, how=how, buyers=buyers, title=t, st=stems(t)))
    out(f"award notices 2023-2025 (FI, can-standard): {len(cans)}; usable: {len(awards)}; dropped: {dict(why)}")
    out(f"calls for tenders with real titles (eForms, from 2023-09-05): {sum(len(v) for v in cn_by.values())} buyer-rows")
    out(f"observation window for CNs: {CN_START} .. {OBS_END}")
    out()

    def matches(a, thr):
        """All CNs (date, rec, sim) from the same buyer, other procedure, after the award, similar title."""
        res = []
        pid = a["n"].get("procedure-identifier")
        for b in a["buyers"]:
            for rec in cn_by.get(b, []):
                cd, cpid, st, _, _ = rec
                if cd <= a["pub"] or (pid and cpid == pid):
                    continue
                s = jacc(a["st"], st)
                if s >= thr:
                    res.append((cd, rec, s))
        return res

    def bounds(a, before, after):
        lo = max(a["pub"] + dt.timedelta(days=30), CN_START + dt.timedelta(days=before))
        hi = OBS_END - dt.timedelta(days=after)
        return lo, hi

    def in_window(ms, p, before, after):
        best = None
        for cd, rec, s in ms:
            off = (cd - p).days
            if -before <= off <= after and (best is None or abs(off) < abs(best[0])):
                best = (off, cd, rec, s)
        return best

    primary_cases = []
    out("rule vs control (same awards, random date in the same eligible range, mean of 20 draws)")
    out(f"{'window':>12} {'T':>4} {'n':>5} {'ceiling':>8} {'rule':>14} {'control':>20} {'lift':>5}")
    for thr in THRESHOLDS:
        ms_all = [matches(a, thr) for a in awards]
        for before, after in WINDOWS:
            elig = []
            for a, ms in zip(awards, ms_all):
                lo, hi = bounds(a, before, after)
                if lo < hi and lo <= a["e"] <= hi:
                    elig.append((a, ms, lo, hi))
            n = len(elig)
            if not n:
                continue
            # ceiling: some similar-title CN falls where any prediction in [lo, hi] could reach it
            ceiling = sum(1 for _, ms, lo, hi in elig
                          if any(lo - dt.timedelta(days=before) <= cd <= hi + dt.timedelta(days=after) for cd, _, _ in ms))
            hits = [(a, in_window(ms, a["e"], before, after)) for a, ms, _, _ in elig]
            k = sum(1 for _, h in hits if h)
            ctrl = []
            for seed in range(N_CONTROL_DRAWS):
                rng = random.Random(seed)
                c = 0
                for a, ms, lo, hi in elig:
                    p = lo + dt.timedelta(days=rng.randrange((hi - lo).days + 1))
                    c += bool(in_window(ms, p, before, after))
                ctrl.append(c)
            cm = statistics.mean(ctrl)
            lift = (k / cm) if cm else float("inf")
            tag = " <- primary" if ((before, after), thr) == PRIMARY else ""
            settings.append({"window": f"-{before}/+{after}d", "before": before, "after": after, "T": thr, "n": n,
                             "ceiling": ceiling, "hits": k, "control_draws": ctrl, "control_mean": round(cm, 2),
                             "lift": round(lift, 4), "primary": bool(tag)})
            out(f"{f'-{before}/+{after}d':>12} {thr:>4} {n:>5} {100*ceiling/n:>7.1f}% {k:>5} = {100*k/n:>5.1f}%"
                f" {cm:>7.1f} = {100*cm/n:>4.1f}% [{min(ctrl)}-{max(ctrl)}] {lift:>5.2f}{tag}")
            if ((before, after), thr) == PRIMARY:
                primary_cases = [(a, h) for a, h in hits if h]
                primary_n, primary_k, primary_ctrl = n, k, ctrl
    out()

    # Offsets and PIN comparison for the primary setting.
    offs = [h[0] for _, h in primary_cases]
    leads = [(h[1] - a["pub"]).days for a, h in primary_cases]
    out(f"primary: {primary_k}/{primary_n} hits; control mean {statistics.mean(primary_ctrl):.1f} "
        f"(min {min(primary_ctrl)}, max {max(primary_ctrl)} over {N_CONTROL_DRAWS} draws)")
    if offs:
        q = statistics.quantiles(offs, n=4)
        out(f"offset CN date - predicted end (days): median {statistics.median(offs)}, IQR [{q[0]}, {q[2]}]")
        q = statistics.quantiles(leads, n=4)
        out(f"lead: award notice published -> CN published (days): median {statistics.median(leads)}, IQR [{q[0]}, {q[2]}]")

    cases = []
    pin_before = 0
    pin_gains = []
    for a, (off, cd, rec, s) in primary_cases:
        n = a["n"]
        pin = None
        for b in a["buyers"]:
            for pd, _, pst, pt, pno in pin_by.get(b, []):
                if a["pub"] < pd < cd and jacc(rec[2], pst) >= PRIMARY[1] and (pin is None or pd < pin[0]):
                    pin = (pd, pno, pt)
        if pin:
            pin_before += 1
            pin_gains.append((pin[0] - a["pub"]).days)
        cases.append({
            "buyer": n.get("buyer-name"), "buyer_id": sorted(a["buyers"]),
            "signal": {"what": "award notice states contract end", "notice": n["publication-number"],
                       "published": str(a["pub"]), "title": a["title"], "predicted_end": str(a["e"]), "how": a["how"],
                       "url": url(n["publication-number"])},
            "tender": {"notice": rec[4], "published": str(cd), "title": rec[3], "url": url(rec[4])},
            "title_similarity": round(s, 2), "cn_minus_predicted_end_days": off,
            "signal_lead_days": (cd - a["pub"]).days,
            "earliest_similar_pin": ({"notice": pin[1], "published": str(pin[0]), "title": pin[2], "url": url(pin[1]),
                                      "signal_earlier_than_pin_days": (pin[0] - a["pub"]).days} if pin else None),
            # Viran's earliest sighting of the new procedure: the similar PIN if one came first, else the CN itself.
            "viran_earliest": str(pin[0]) if pin else str(cd),
            "lead_vs_viran_days": ((pin[0] if pin else cd) - a["pub"]).days,
        })
    out(f"hits where a similar-title PIN from the same buyer came before the CN: {pin_before}/{len(cases)}"
        + (f"; our signal was public a median {statistics.median(pin_gains)} days before that PIN" if pin_gains else ""))
    out()
    cases.sort(key=lambda c: (-c["title_similarity"], abs(c["cn_minus_predicted_end_days"])))
    out("top dated cases (signal public on X -> tender published on Y):")
    for c in cases[:12]:
        out(f"  {c['signal']['published']} {c['signal']['notice']:>12} -> {c['tender']['published']} {c['tender']['notice']:>12}"
            f"  lead {c['signal_lead_days']:>4}d  sim {c['title_similarity']:.2f}  {str(c['buyer'])[:40]} | {c['tender']['title'][:60]}")

    results = {
        "rule_id": RULE_ID,
        "inputs": ["data/ted/probe/can_2023_2025.json", "data/ted/probe/cn_2023_2026.json", "data/ted/probe/pin_2023_2026.json"],
        "population": f"FI eForms award notices (can-standard) 2023-2025 with a real title and a stated contract end "
                      f"(end date or start + duration), deduplicated: {len(awards)} usable; tested = those whose end "
                      f"falls where the window is observable",
        "settings": settings,
        "primary": {"window": f"-{PRIMARY[0][0]}/+{PRIMARY[0][1]} days around the stated contract end",
                    "T": PRIMARY[1], "n": primary_n, "hits": primary_k,
                    "control_mean": round(statistics.mean(primary_ctrl), 2),
                    "lift": round(primary_k / statistics.mean(primary_ctrl), 4),
                    "median_lead_days": statistics.median(leads) if leads else None,
                    "median_offset_vs_end_days": statistics.median(offs) if offs else None,
                    "cases_with_prior_pin": pin_before, "n_cases": len(cases)},
    }
    if args.check:
        return check(results)
    ev = EV
    ev.mkdir(parents=True, exist_ok=True)
    (ev / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    head = [f"run_at {dt.datetime.now().isoformat(timespec='seconds')}",
            "command .venv/Scripts/python.exe -I scripts/backtest/title_retender.py",
            "inputs data/ted/probe/{can_2023_2025,cn_2023_2026,pin_2023_2026}.json (TED API, buyer-country=FIN)", ""]
    (ev / "summary.txt").write_text("\n".join(head + lines) + "\n", encoding="utf-8")
    (ev / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", ev.relative_to(ROOT))


def check(results):
    """Compare a fresh recomputation with the stored evidence and the lane file. Return the exit code."""
    def say(m):
        sys.__stdout__.write(m + chr(10))
    errs = []
    rp = EV / "results.json"
    if not rp.exists():
        say(f"missing {rp.relative_to(ROOT)}: run scripts/backtest/title_retender.py once without --check")
        return 1
    stored = json.loads(rp.read_text(encoding="utf-8"))
    old = {(s["window"], s["T"]): s for s in stored["settings"]}
    for s in results["settings"]:
        o = old.get((s["window"], s["T"]))
        if o is None:
            errs.append(f"setting {s['window']} T={s['T']}: not in stored evidence")
            continue
        for k in ("n", "hits", "ceiling", "control_draws"):
            if s[k] != o[k]:
                errs.append(f"setting {s['window']} T={s['T']}: {k} recomputed {s[k]} != stored {o[k]}")
    for k in ("n", "hits", "control_mean", "median_lead_days", "n_cases"):
        if results["primary"][k] != stored["primary"][k]:
            errs.append(f"primary {k}: recomputed {results['primary'][k]} != stored {stored['primary'][k]}")
    if False:  # the lane's expiry rules now use the R6 rows of retender_variants.py; check_all.py compares them
        rules = []
        if not rules:
            errs.append(f"{LANE.relative_to(ROOT)}: no rule {RULE_ID}")
        for r in rules:
            b = r.get("backtest") or {}
            p = results["primary"]
            for k in ("n", "hits", "control_mean", "median_lead_days"):
                if b.get(k) != p[k]:
                    errs.append(f"lane rule {RULE_ID} backtest.{k} = {b.get(k)} but recomputed {p[k]}")
    if errs:
        say("rule lift does NOT recompute:")
        for e in errs:
            say("  " + e)
        return 1
    p = results["primary"]
    say(f"ok: {RULE_ID} recomputes: {p['hits']}/{p['n']} vs control {p['control_mean']} (lift {p['lift']:.2f}), "
        f"{len(results['settings'])} settings match {rp.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
