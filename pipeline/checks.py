"""Tender checks: for every Finnish tender, would a rule have seen it coming? -> data/derived/checks.json

Population (brief section 10):
  - every FI tender in Viran's set (data/viran/notices.parquet, country FI, one entry per tender_id)
  - every FI call for tenders in the TED snapshot (data/ted/probe/cn_2023_2026.json) not already in Viran's set

Per tender (date Y = first call for tenders), the signals before Y, earliest first:
  - case        a dated case in data/derived/cases.json whose tender is this notice (any rule)
  - expiry      retender-1m / retender-title: an earlier award notice of the same buyer (Y-tunnus) with a similar
                title (title-stem Jaccard >= 0.5), other procedure, no one-off works (R6), and Y inside its
                window E - 270 .. E + 90 days (E = stated contract end); the earliest such award
  - rerun-failed an award notice of the same buyer, similar title, with a lot closed without a winner (or a
                discontinuation notice) 1..365 days before Y
  Engine signals use only rules with status backtested/live in rules.json, and the same loaders as the rule lane's
  backtests (scripts/backtest/retender_variants.py, rerun.py). pin-to-cn is not a signal here: a PIN is the first
  notice Viran itself sees, so it is shown as viran_first instead (PARALLAX-QUESTION: brief 6.3 timeline).

viran_first: earliest prior_info or competition notice of the tender in Viran's set; for TED-only calls the
  earliest similar-title PIN of the buyer in the 365 days before the call, else the call itself.

Run:   .venv/Scripts/python.exe -I pipeline/checks.py
Writes data/derived/checks.json and evidence/coverage-<today>.json (coverage share, counts by rule).
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime as dt
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts/backtest"))
from contract import CheckSignal, TenderCheck  # noqa: E402

DERIVED = ROOT / "data/derived"
NOTICES = (ROOT / "data/viran/notices.parquet").as_posix()
HEL = ZoneInfo("Europe/Helsinki")
DAY = dt.timedelta(days=1)
TITLE_CUT = 160  # brief section 10: TED-only uncovered titles may be cut if the page gets too big
MAX_BYTES = 8_000_000


def short_ref(ref: str) -> str:
    """'ted:FI:267626-2026' or 'ted:267626-2026' -> '267626-2026'; other refs unchanged."""
    if ref.startswith("ted:"):
        return ref.split(":")[-1]
    return ref


def load_viran(con) -> list[dict]:
    """One dict per FI tender in Viran's set: dated notices oldest first."""
    rows = con.execute(
        """SELECT tender_id::VARCHAR AS tid, notice_ref, notice_type, published_at, title, buyer_name, buyer_id, url
           FROM read_parquet(?) WHERE country = ? ORDER BY tid, published_at NULLS LAST, notice_ref""",
        [NOTICES, "FI"]).fetchall()
    by = collections.OrderedDict()
    for tid, ref, kind, pub, title, bname, bid, url in rows:
        t = by.setdefault(tid, {"tender_id": tid, "notices": []})
        t["notices"].append({"ref": ref, "kind": kind, "date": pub.astimezone(HEL).date() if pub else None,
                             "title": title, "buyer": bname, "buyer_id": bid, "url": url})
    return list(by.values())


def extra_hits(live: set, rules: dict, url) -> dict:
    """TED call number -> [(rule_id, signal date, source url, title)], earliest signal per rule, for the rules whose
    hits are computed by the rule lanes' own code: search-* award rules (scripts/search/rulelang.py) and the fit-out
    rules (scripts/backtest/fitout.py). PIN-based search rules are left out for the same reason as pin-to-cn."""
    from flags import load_fitout, load_rulelang
    fo, rows = load_fitout()
    out = collections.defaultdict(dict)

    def put(no, rid, x, src, title):
        cur = out[no].get(rid)
        if cur is None or x < cur[1]:
            out[no][rid] = (rid, x, src, title)

    ev = json.loads((ROOT / "evidence/rule-search-2026-11-28/final_test.json").read_text(encoding="utf-8"))
    by_name = {r["name"][:60]: rid for rid, r in rules.items() if rid.startswith("search-") and rid in live}
    fins = [f for f in ev["finalists"] if f.get("survives") and f["rule"]["signal"]["kind"] == "award"
            and by_name.get(f["name"][:60])]
    if fins:
        rulelang, data = load_rulelang()
        for fin in fins:
            rid, rule = by_name[fin["name"][:60]], fin["rule"]
            a, b = rule["window"]
            for n in rulelang.select(data, rule):
                p = n["pub"] if rule["anchor"] == "publication" else n["end"]
                if p is None:
                    continue
                for cd, rec, _ in rulelang.target_matches(data, rule, n):
                    if n["pub"] < cd and p + a * DAY <= cd <= p + b * DAY:
                        put(rec[4], rid, n["pub"], url(n["pubno"]),
                            f"Award notice {n['pubno']}: '{n['title']}', contract ends {n['end'].isoformat()}")
    own = collections.Counter(b for r in rows for b in r["buyers"])
    fit_by = collections.defaultdict(list)
    for r in rows:
        if fo.fit_kind(r["cpv"]):
            for b in r["buyers"]:
                fit_by[b].append(r)
    last = {}
    for r in sorted((r for r in rows if any(c.startswith(fo.PUBLIC_BUILDING) for c in r["cpv"])), key=lambda r: r["date"]):
        if r["buyers"] in last and (r["date"] - last[r["buyers"]]).days <= fo.MERGE_DAYS:
            continue
        last[r["buyers"]] = r["date"]
        rid = "fitout-small-buyer" if max(own[b] for b in r["buyers"]) < fo.SMALL_BUYER else "fitout-new-building"
        if rid not in live:
            continue
        for b in r["buyers"]:
            for f in fit_by.get(b, []):
                if fo.A <= (f["date"] - r["date"]).days <= fo.B:
                    put(f["pubno"], rid, r["date"], url(r["pubno"]),
                        f"Call for tenders {r['pubno']}: building construction '{r['title']}'")
    return {k: sorted(v.values(), key=lambda t: t[1]) for k, v in out.items()}


def build(derived: Path = DERIVED, con=None):
    import retender_variants as rv  # noqa: E402
    import rerun as rr  # noqa: E402
    from engine import core_title, d, earliest_pin, jacc, load, stems, url  # noqa: E402

    if con is None:
        sys.path.insert(0, str(HERE))
        from common import db
        con = db()
    rules = {r["rule_id"]: r for r in json.loads((derived / "rules.json").read_text(encoding="utf-8"))["rules"]}
    cases = json.loads((derived / "cases.json").read_text(encoding="utf-8"))["cases"]
    live = {k for k, r in rules.items() if r.get("status") in ("backtested", "live")}

    case_by_ref = collections.defaultdict(list)
    for c in cases:
        case_by_ref[short_ref(c["tender"]["notice_ref"])].append(c)

    awards_by = collections.defaultdict(list)
    from flags import load_awards, load_rerun_signals
    for a in load_awards():
        cycle = any(cd < a["pub"] for cd, _, _ in a["prior"])
        if a["keskeytys"] or (a["works"] and not cycle):
            continue
        for b in a["buyers"]:
            awards_by[b].append(a)
    failed_by = collections.defaultdict(list)
    for s in load_rerun_signals():
        if s["cls"] == "failed":
            for b in s["buyers"]:
                failed_by[b].append(s)

    hit_by_ref = extra_hits(live, rules, url)

    def signals_for(refs, buyers, st, pid, y):
        sig, near = {}, None
        for r in refs:
            for rid, x, src, title in hit_by_ref.get(short_ref(r), []):
                if x < y and not any(k[1] == src for k in sig):
                    sig[(rid, src)] = CheckSignal(rule_id=rid, date=x.isoformat(), source_url=src, title=title,
                                                  quote=None, quote_verified=None, lead_days=(y - x).days)
            for c in case_by_ref.get(short_ref(r), []):
                x = dt.date.fromisoformat(c["signal"]["date"])
                if x < y:
                    s = c["signal"]
                    sig.setdefault((c["rule_id"], s["source_url"]), CheckSignal(
                        rule_id=c["rule_id"], date=s["date"], source_url=s["source_url"], title=s["title"],
                        quote=s.get("quote") if s.get("quote_verified") is True else None,
                        quote_verified=s.get("quote_verified") if s.get("quote_verified") is True else None,
                        lead_days=(y - x).days, case_id=c["case_id"]))
        if st:
            best = {}
            for b in buyers:
                for a in awards_by.get(b, []):
                    if a["pub"] >= y or (pid and a["pid"] == pid) or jacc(st, a["st"]) < 0.5:
                        continue
                    if not (a["e"] - 270 * DAY <= y <= a["e"] + 90 * DAY):
                        if near is None or a["pub"] > near["pub"]:
                            near = a
                        continue
                    rid = "retender-1m" if (a["value_eur"] or 0) >= 1_000_000 else "retender-title"
                    if rid in live and (rid not in best or a["pub"] < best[rid][0]):
                        best[rid] = (a["pub"], a["pubno"],
                                     f"Award notice {a['pubno']}: '{a['title']}', contract ends {a['e'].isoformat()}")
                for s in failed_by.get(b, []):
                    if not (s["pub"] < y <= s["pub"] + 365 * DAY) or jacc(st, s["st"]) < 0.5:
                        continue
                    if "rerun-failed" in live and ("rerun-failed" not in best or s["pub"] < best["rerun-failed"][0]):
                        best["rerun-failed"] = (s["pub"], s["pubno"],
                                                f"Award notice {s['pubno']}: '{s['title']}', a lot closed with no winner")
            for rid, (x, pno, title) in best.items():
                key = (rid, url(pno))
                if key not in sig and not any(k[1] == url(pno) for k in sig):
                    sig[key] = CheckSignal(rule_id=rid, date=x.isoformat(), source_url=url(pno), title=title,
                                           quote=None, quote_verified=None, lead_days=(y - x).days)
        return sorted(sig.values(), key=lambda s: (s.date, s.rule_id)), near

    def reason(buyers, st, near, sigs):
        if sigs:
            return ""
        if not buyers:
            return "The notice has no buyer Y-tunnus, so no rule can link earlier notices of this buyer."
        if not st:
            return "The notice has no procedure title (pre-eForms TED notice), so no rule can match earlier notices."
        if near:
            return (f"This buyer's award notice {near['pubno']} has a similar title, but its contract end "
                    f"{near['e'].isoformat()} puts this call outside the window E - 270 .. E + 90 days.")
        return "No earlier award or failed procedure of this buyer with a similar title (TED 2023-2026)."

    cn = load("cn_2023_2026")
    cn_by_no = {n["publication-number"]: n for n in cn}
    checks, stats = [], collections.Counter()
    seen_ted = set()

    for t in load_viran(con):
        ns = [n for n in t["notices"] if n["date"]]
        stats["viran FI tenders"] += 1
        if not ns:
            stats["viran: no dated notice (skipped)"] += 1
            continue
        calls = [n for n in ns if n["kind"] == "competition"]
        firsts = [n for n in ns if n["kind"] in ("prior_info", "competition")]
        main = calls[0] if calls else next((n for n in ns if n["kind"] != "prior_info"), ns[0])
        refs = [n["ref"] for n in t["notices"]]
        for r in refs:
            if r.startswith("ted:"):
                seen_ted.add(short_ref(r))
        y = main["date"]
        bid = main["buyer_id"] or next((n["buyer_id"] for n in ns if n["buyer_id"]), None)
        buyers = frozenset([bid]) if bid else frozenset()
        raw_title = main["title"] or next((n["title"] for n in ns if n["title"]), "") or ""
        title = core_title(raw_title) or raw_title
        tedno = short_ref(main["ref"]) if main["ref"].startswith("ted:") else None
        pid = cn_by_no.get(tedno, {}).get("procedure-identifier") if tedno else None
        st = stems(title) if title else set()
        vf = None
        if firsts:
            f = firsts[0]
            vf = {"date": f["date"].isoformat(), "notice_ref": f["ref"],
                  "kind": "PIN" if f["kind"] == "prior_info" else "call"}
        if calls:
            sigs, near = signals_for(refs, buyers, st, pid, y)
            why = reason(buyers, st, near, sigs)
        else:
            stats["viran: no call for tenders in the set"] += 1
            sigs, why = [], ("Viran's set has no call for tenders for this tender (only "
                             + ", ".join(sorted({n["kind"] or "other" for n in ns})) + " notices), so there is "
                             "no tender date to check a signal against.")
        aliases = sorted(set(refs) | {short_ref(r) for r in refs if r.startswith("ted:")})
        checks.append(TenderCheck(
            ref=tedno or main["ref"], aliases=aliases, tender_date=y.isoformat(), buyer=main["buyer"] or "",
            buyer_id=bid, title=title, url=main["url"] or "", in_viran_set=True, viran_first=vf, signals=sigs,
            covered=bool(sigs), reason_if_not=why,
            lead_vs_viran_days=((dt.date.fromisoformat(vf["date"]) - dt.date.fromisoformat(sigs[0].date)).days
                                if vf and sigs and vf["date"] < y.isoformat() else None)))

    for n in sorted(cn, key=lambda n: n["publication-date"]):
        pno = n["publication-number"]
        if pno in seen_ted:
            continue
        seen_ted.add(pno)
        stats["TED-only FI calls"] += 1
        y = d(n["publication-date"])
        buyers = frozenset(n.get("buyer-identifier") or [])
        ct = core_title(n.get("notice-title"))
        st = stems(ct) if ct else set()
        sigs, near = signals_for([pno], buyers, st, n.get("procedure-identifier"), y)
        pin = earliest_pin(buyers, st, y - 365 * DAY, y) if st else None
        vf = ({"date": pin[0].isoformat(), "notice_ref": f"ted:FI:{pin[1]}", "kind": "PIN"} if pin else
              {"date": y.isoformat(), "notice_ref": f"ted:FI:{pno}", "kind": "call"})
        # Size (brief section 10, 8 MB page): TED-only entries carry no aliases (the page matches ref and
        # ted:FI:<ref>), and an uncovered one without an earlier PIN carries no viran_first (it would only repeat
        # the call). PARALLAX-QUESTION: the UI must treat viran_first = null as "no notice before the call".
        if not sigs and not pin:
            vf = None
        checks.append(TenderCheck(
            ref=pno, aliases=[], tender_date=y.isoformat(),
            buyer=(n.get("buyer-name") or [""])[0], buyer_id=sorted(buyers)[0] if buyers else None,
            title=ct or n.get("notice-title") or "", url=url(pno), in_viran_set=False, viran_first=vf,
            signals=sigs, covered=bool(sigs), reason_if_not=reason(buyers, st, near, sigs),
            lead_vs_viran_days=((dt.date.fromisoformat(vf["date"]) - dt.date.fromisoformat(sigs[0].date)).days
                                if sigs and vf and vf["date"] < y.isoformat() else None)))
    out = [dataclasses.asdict(c) for c in checks]
    apply_cases(out, cases, con, stats)
    return out, stats


def _first_notice_refs() -> dict:
    """case_id -> {"ref", "date", "kind"} of the first notice Viran could see, where the in-house lane recorded it."""
    p = ROOT / "evidence/inhouse-2026-11-28/cases_verification.json"
    if not p.exists():
        return {}
    out = {}
    for v in json.loads(p.read_text(encoding="utf-8")).get("cases", []):
        fn = v.get("first_notice") or {}
        if fn.get("date"):
            out[v["case_id"]] = {"date": fn["date"], "notice_ref": fn.get("ref"), "kind": fn.get("kind") or "call"}
    return out


def apply_cases(checks: list[dict], cases: list[dict], con, stats) -> None:
    """Every tender that is a case's tender is covered by that case's signal, with the case's lead and Viran-first
    values (MAIN, Sat ~15:55); in_viran_set from Viran's notices by notice_ref or TED number. A case tender that is in
    no check gets a check built from the case. Then assert_cases_agree() fails the build on any disagreement."""
    from engine import url
    viran_refs = set()
    for (ref,) in con.execute("SELECT notice_ref FROM read_parquet(?) WHERE country = ?", [NOTICES, "FI"]).fetchall():
        viran_refs.add(ref)
        if ref.startswith("ted:"):
            viran_refs.add(short_ref(ref))
    by_ref = {}
    for c in checks:
        for r in [c["ref"], *c["aliases"]]:
            by_ref.setdefault(short_ref(r), c)
    first = _first_notice_refs()
    for case in sorted(cases, key=lambda c: c["signal"]["date"]):
        t = case["tender"]
        key = short_ref(t["notice_ref"])
        chk = by_ref.get(key)
        if chk is None:
            chk = {"ref": key, "aliases": [t["notice_ref"]] if t["notice_ref"] != key else [], "tender_date": t["date"],
                   "buyer": t["buyer"], "buyer_id": t.get("buyer_id"), "title": t["title"], "url": t["url"],
                   "in_viran_set": t["notice_ref"] in viran_refs or key in viran_refs, "viran_first": None,
                   "signals": [], "covered": False, "reason_if_not": "", "lead_vs_viran_days": None}
            checks.append(chk)
            by_ref[key] = chk
            stats["checks built from a case tender"] += 1
        stats["case tenders applied"] += 1
        chk["in_viran_set"] = chk["in_viran_set"] or t["notice_ref"] in viran_refs or key in viran_refs
        chk["tender_date"] = t["date"]  # the case is the dated proof: its tender date wins
        y = dt.date.fromisoformat(t["date"])
        sg = case["signal"]
        sigs = [x for x in chk["signals"] if (x.get("case_id") or x["source_url"] != sg["source_url"])
                and x.get("case_id") != case["case_id"] and dt.date.fromisoformat(x["date"]) < y]
        for x in sigs:
            x["lead_days"] = (y - dt.date.fromisoformat(x["date"])).days
        qv = sg.get("quote_verified") is True
        sigs.append({"rule_id": case["rule_id"], "date": sg["date"], "source_url": sg["source_url"], "title": sg["title"],
                     "quote": sg.get("quote") if qv else None, "quote_verified": True if qv else None,
                     "lead_days": case["lead_days"], "case_id": case["case_id"]})
        chk["signals"] = sorted(sigs, key=lambda x: (x["date"], x["rule_id"]))
        chk["covered"], chk["reason_if_not"] = True, ""
        if case.get("viran_earliest_date"):
            vf = first.get(case["case_id"])
            if vf is None:
                same = case["viran_earliest_date"] == t["date"]
                vf = {"date": case["viran_earliest_date"], "notice_ref": t["notice_ref"] if same else None,
                      "kind": (t.get("kind") or "call") if same else "earlier notice"}
            old = chk.get("viran_first")
            if not old or old["date"] > vf["date"] or old["date"] >= t["date"]:
                chk["viran_first"] = vf
        earliest = chk["signals"][0]
        if earliest.get("case_id") == case["case_id"]:
            chk["lead_vs_viran_days"] = case.get("lead_vs_viran_days")
        elif chk["viran_first"]:
            chk["lead_vs_viran_days"] = (dt.date.fromisoformat(chk["viran_first"]["date"])
                                         - dt.date.fromisoformat(earliest["date"])).days
    assert_cases_agree(checks, cases)


def assert_cases_agree(checks: list[dict], cases: list[dict]) -> None:
    """Fail the build if a case tender's check disagrees with cases.json (covered, the case's signal date and lead,
    and lead_vs_viran_days when the case's signal is the check's earliest)."""
    by_ref = {}
    for c in checks:
        for r in [c["ref"], *c["aliases"]]:
            by_ref.setdefault(short_ref(r), c)
    errs = []
    for case in cases:
        k = by_ref.get(short_ref(case["tender"]["notice_ref"]))
        if k is None:
            errs.append(f"{case['case_id']}: no check for tender {case['tender']['notice_ref']}")
            continue
        sg = next((x for x in k["signals"] if x.get("case_id") == case["case_id"]), None)
        if not k["covered"] or sg is None:
            errs.append(f"{case['case_id']}: check {k['ref']} not covered by the case")
        elif sg["date"] != case["signal"]["date"] or sg["lead_days"] != case["lead_days"] \
                or k["tender_date"] != case["tender"]["date"]:
            errs.append(f"{case['case_id']}: check {k['ref']} signal/lead/tender date differ from the case")
        elif k["signals"][0] is sg and k["lead_vs_viran_days"] != case.get("lead_vs_viran_days"):
            errs.append(f"{case['case_id']}: check {k['ref']} lead_vs_viran_days {k['lead_vs_viran_days']} "
                        f"!= case {case.get('lead_vs_viran_days')}")
    if errs:
        raise SystemExit("checks.json disagrees with cases.json:\n" + "\n".join(errs[:20]))


def dumps(checks: list[dict]) -> str:
    return json.dumps({"checks": checks}, ensure_ascii=False, separators=(",", ":"))


COVERAGE_FROM = "2024-01-01"
MIN_COVER_LEAD = 30


def headline_coverage(checks: list[dict], proven: set) -> dict:
    """THE coverage number (finding 12: one value everywhere; site/data.py and the pitch read this definition)."""
    v24 = [k for k in checks if k.get("in_viran_set") and k["tender_date"] >= COVERAGE_FROM]
    cov = [k for k in v24 if any(x["rule_id"] in proven and x["lead_days"] > MIN_COVER_LEAD for x in k["signals"])]
    return {"k": len(cov), "n": len(v24), "share": round(len(cov) / len(v24), 4) if v24 else None,
            "definition": (f"Viran-set Finnish tenders with a call from {COVERAGE_FROM} on, with a signal of a proven "
                           f"rule (beats_chance true) more than {MIN_COVER_LEAD} days before the call"),
            "covered_refs": sorted(k["ref"] for k in cov)}


def coverage(checks: list[dict], rules: dict) -> dict:
    def share(xs):
        k = sum(1 for c in xs if c["covered"])
        return {"covered": k, "n": len(xs), "share": round(k / len(xs), 4) if xs else None}
    viran = [c for c in checks if c["in_viran_set"]]
    viran_call = [c for c in viran if not c["reason_if_not"].startswith("Viran's set has no call")]
    ted = [c for c in checks if not c["in_viran_set"]]
    live = {k for k, r in rules.items() if r.get("status") in ("backtested", "live")}
    by_rule = collections.Counter(s["rule_id"] for c in viran for s in c["signals"][:1])
    by_rule_all = collections.Counter(s["rule_id"] for c in checks for s in c["signals"][:1])
    bt_only = sum(1 for c in viran if any(s["rule_id"] in live for s in c["signals"]))
    vf = [c for c in viran if c["covered"] and c["lead_vs_viran_days"] is not None]
    leads = sorted(c["signals"][0]["lead_days"] for c in viran if c["covered"])
    vs = sorted(c["lead_vs_viran_days"] for c in vf)
    med = lambda xs: (xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2) if xs else None  # noqa: E731
    proven = {k for k, r in rules.items() if r.get("beats_chance") is True}
    return {
        "headline": headline_coverage(checks, proven),
        "viran_fi": share(viran),
        "viran_fi_with_a_call": share(viran_call),
        "viran_fi_covered_by_backtested_rules": bt_only,
        "ted_only_fi_calls": share(ted),
        "all": share(checks),
        "viran_first_kind": dict(collections.Counter((c["viran_first"] or {}).get("kind") for c in viran)),
        "viran_covered_median_lead_days": med(leads),
        "viran_covered_median_lead_vs_viran_days": med(vs),
        "viran_covered_lead_vs_viran_positive": sum(1 for x in vs if x > 0),
        "earliest_signal_rule_viran": dict(by_rule),
        "earliest_signal_rule_all": dict(by_rule_all),
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default=dt.date.today().isoformat())
    ap.add_argument("--force", action="store_true", help="recompute even if no input changed")
    args = ap.parse_args()
    from flags import CODE, INPUTS, digest, up_to_date
    dg = digest(INPUTS + CODE, "checks")
    evp = ROOT / f"evidence/coverage-{args.today}.json"
    if not args.force and up_to_date(evp, [DERIVED / "checks.json"], dg):
        print(f"checks.json up to date (inputs unchanged, sha256 {dg[:12]}); --force recomputes")
        return 0
    checks, stats = build()
    rules = {r["rule_id"]: r for r in json.loads((DERIVED / "rules.json").read_text(encoding="utf-8"))["rules"]}
    text = dumps(checks)
    cut = 0
    if True:  # brief section 10: TED-only uncovered titles cut to 160 chars (checks.json alone is > 8 MB otherwise)
        for c in checks:
            if not c["in_viran_set"] and not c["covered"] and len(c["title"]) > TITLE_CUT:
                c["title"] = c["title"][:TITLE_CUT - 1] + "…"
                cut += 1
        text = dumps(checks)
    (DERIVED / "checks.json").write_text(text, encoding="utf-8")
    cov = coverage(checks, rules)
    hero = next((c for c in checks if c["ref"] == "267626-2026"), None)
    ev = {"run_at": dt.datetime.now().isoformat(timespec="seconds"),
          "command": ".venv/Scripts/python.exe -I pipeline/checks.py",
          "inputs": INPUTS, "code": CODE, "inputs_sha256": dg,
          "population": dict(stats), "titles_cut_to_160": cut, "checks_json_bytes": len(text.encode("utf-8")),
          "coverage": cov,
          "hero_267626_2026": ({"covered": hero["covered"], "signals": hero["signals"],
                                "viran_first": hero["viran_first"]} if hero else None)}
    evp.write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"population": ev["population"], "coverage": {k: cov[k] for k in
                      ("viran_fi", "viran_fi_with_a_call", "ted_only_fi_calls")}, "bytes": ev["checks_json_bytes"]},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
