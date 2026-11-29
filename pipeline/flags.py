"""Forward flags: today's live signals of the backtested rules -> data/derived/flags.json.

Each flag is one public signal (an award notice with a future contract end, a failed procedure,
a prior information notice) that a backtested rule says will be followed by a call for tenders.
Shapes: pipeline/contract.py (Flag, Signal, PlaybookStep, CrmState). Brief: docs/parallax/brief.md
sections 6.2 and 10.

  expiry (retender-1m if the award's total value >= EUR 1M, else retender-title)
      signal   2023-26 FI award notice with a stated contract end E
      filter   R6 (as the rule lane's backtest): no one-off works (CPV 45* / 'urakka') unless the buyer
               had a similar call before; 'Keskeytysilmoitus' / 'Keskeytetty' titles go to rerun-failed
      window   E - 270 d .. E + 90 d (the backtested window)
      expected E + median(call date - E) over the rule's backtest hits (evidence file of the rule)
  rerun-failed
      signal   award notice with a lot closed without a winner, or a discontinuation notice, last 365 d
      window   signal + 1 .. signal + 365 d
      expected signal + median lead of the backtest hits that came later than today's elapsed days
  pin-to-cn
      signal   prior information notice of the last 365 d
      window, expected: as rerun-failed, from the pin-to-cn backtest hits
  pin-stated-date
      signal   prior information notice stating a call date S (BT-127), first per buyer + title, S >= PIN + 61 d
      window   S - 60 .. S + 60 d (the pre-registered window, scripts/stated_date/prereg.json)
      expected S, the buyer's own date; kept while the window is open. Preferred over pin-to-cn on the same PIN
               and not moved to watch by PIN age (LATE_PIN_RULES): the stated date, not the age, drives its timing.

A flag is kept only while the call has not yet come (no similar call from the buyer since the window
opened) and the expected date is today or later. Playbook steps come only from contract.PLAYBOOK_STEPS,
dated by the brief's table (S = signal date, E = expected date).

Run:   .venv/Scripts/python.exe -I pipeline/flags.py [--today YYYY-MM-DD]
Writes data/derived/flags.json (flags expected within 365 days: the page's widest window) and
evidence/flags-<today>.json (counts before and after each filter, and for all horizons).
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts/backtest"))
from contract import PLAYBOOK_STEPS, CrmState, Flag, PlaybookStep, Signal  # noqa: E402

DERIVED = ROOT / "data/derived"
DAY = dt.timedelta(days=1)

REQ = "Request the current contract, award decision and comparison table"
ALERT = "Set a Hilma alert on this buyer and check its procurement plan"
PINW = "Watch for the market consultation or PIN and register when it opens"
RFI = "Answer the RFI or comment on the draft documents"
REFS = "Line up references and partners"
BID = "Bid / no-bid when the call is published"
INHOUSE = "Check this contract in the State Treasury in-house list"
COURT = "Check whether the ruling is final"
# Steps by SIGNAL TYPE (critic finding 4): a PIN or market consultation is already open, so its first step is to
# answer it; a failed procedure is re-run within weeks, so every due date falls inside its +1..+60 d window.
STEPS_BY_KIND = {
    "award": [REQ, ALERT, PINW, RFI, REFS, BID],          # award notice with a stated contract end
    "pin": [RFI, REFS, BID],                               # PIN / market consultation: already open
    "rerun": [ALERT, REQ, REFS, BID],                      # lot closed without a winner / discontinued
    "cancellation": [ALERT, REFS, BID],                    # cancellation notice: alert = watch for the re-run call
    "register": [INHOUSE, ALERT, PINW, RFI, REFS, BID],    # State Treasury in-house register row
    "transition": [ALERT, PINW, RFI, REFS, BID],           # transition direct award after in-house ended
    "construction": [ALERT, PINW, RFI, REFS, BID],         # public building construction call (fit-out)
    "cycle": [ALERT, PINW, RFI, REFS, BID],                # the buyer's latest call of a regular cycle
}
EVID = {  # rule -> (evidence cases file, filter on its rows) for the timing medians
    "retender-1m": ("evidence/backtest-retender-variants-2026-11-28/cases.json", {"variant": "R6/>=1M-noround/all 2023-25"}),
    "retender-title": ("evidence/backtest-retender-variants-2026-11-28/cases.json", {"variant": "R6/E/all 2023-25"}),
    "rerun-failed": ("evidence/backtest-rerun-2026-11-28/cases.json", {"row": "failed/60d/all"}),
    "pin-to-cn": ("evidence/backtest-pin-to-cn-2026-11-28/cases.json", {}),
}
ROUND_VALUES = {1e6, 2e6, 5e6, 10e6}  # placeholder values the rule lane drops from retender-1m (R6 noround)
WIN_EXPIRY = (-270, 90)
WIN_AFTER = (1, 365)
WIN_RERUN = (1, 60)
HORIZON_DAYS = 365
STATED_FILE = "data/ted/probe/pin_future_2023_2026.json"  # TED future-notice (BT-127) per PIN, scripts/stated_date/fetch_future.py
STATED_EV = "evidence/signal-ideas-2026-11-29/pin-stated-date.json"
WIN_STATED = (-60, 60)
STATED_MIN_AHEAD = 61  # the backtest's signal set: S >= PIN + 61 d (scripts/stated_date/prereg.json)


CACHE = DERIVED / "cache"
_KEY = {}


def cached(name: str, fn):
    """Result of fn() pickled in data/derived/cache/<name>-<key>.pkl, the key a sha256 of every input and code file:
    flags.py and checks.py share the TED / Viran loaders (verify.sh runs both). Old files of `name` are removed."""
    # pickle is safe here: the files are written only by this function on this machine, in the gitignored
    # data/derived/cache/, never downloaded or shared.
    import pickle
    if "key" not in _KEY:
        _KEY["key"] = digest(INPUTS + CODE, "cache")[:16]
    key = _KEY["key"]
    fp = CACHE / f"{name}-{key}.pkl"
    if fp.exists():
        try:
            return pickle.loads(fp.read_bytes())
        except Exception:  # noqa: BLE001  (stale or partial file: rebuild)
            pass
    val = fn()
    CACHE.mkdir(parents=True, exist_ok=True)
    for old in CACHE.glob(f"{name}-*.pkl"):
        old.unlink()
    tmp = fp.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps(val, protocol=pickle.HIGHEST_PROTOCOL))
    tmp.replace(fp)
    return val


def load_awards():
    import retender_variants as rv  # noqa: E402
    return cached("awards", rv.load_awards)


def load_rerun_signals():
    import rerun as rr  # noqa: E402
    return cached("rerun_signals", rr.load_signals)


def load_rulelang():
    sys.path.insert(0, str(ROOT / "scripts/search"))
    import rulelang  # noqa: E402
    sys.path.pop(0)
    return rulelang, cached("rulelang", rulelang.Data)


def load_fitout():
    import fitout as fo  # noqa: E402
    return fo, cached("fitout_notices", fo.notices)


def due(step: str, s: dt.date, e: dt.date) -> dt.date:
    """Brief section 10, playbook table; every due date is kept inside [signal + 1 d, expected date]."""
    if step in (REQ, ALERT, INHOUSE, COURT):
        x = s + 14 * DAY
    else:
        x = {PINW: e - 113 * DAY, RFI: e - 60 * DAY, REFS: e - 45 * DAY, BID: e}[step]
    return min(max(x, s + DAY), e)


def playbook(kind: str, s: dt.date, e: dt.date) -> list[dict]:
    steps = [x for x in STEPS_BY_KIND[kind] if x in PLAYBOOK_STEPS]
    out, last = [], s + DAY
    for x in steps:  # keep the order of the list: a step is never due before the one listed above it
        last = max(due(x, s, e), last)
        out.append(PlaybookStep(step=x, due=last.isoformat(), legal_basis=PLAYBOOK_STEPS[x]))
    return [dataclasses.asdict(p) for p in out]


LATE_PIN_DAYS = 270
LATE_PIN_RULES = ("pin-to-cn", "search-pin-in-it-and-software-same-field", "search-pin-in-consulting-and-social")
PIN_LEADS = {}  # rule -> (lead days of its backtest hits, evidence file); search rules fill it in search_flags


EDGE_RESULTS = "evidence/backtest-rerun-2026-11-28/input_can_results.json"      # TED BT-142 / BT-759 / BT-760
EDGE_VALUES = "evidence/backtest-retender-variants-2026-11-28/input_can_values.json"  # TED BT-161 total value
PIN_RULES_EDGE = ("pin-to-cn", "search-pin-in-it-and-software-same-field", "search-pin-in-consulting-and-social")


def _eur(v) -> str:
    return f"EUR {v:,.0f}".replace(",", " ")


def edge_data():
    """Local public award data, no API calls: TED award results (bids per lot, winner chosen or not) and total values
    from the rule lane's committed TED extracts; Viran's notices.parquet awards (winner company, tenders received,
    value) for Hilma and TED award notices. Returns (facts by notice number / Viran ref, buyer -> earlier awards)."""
    import duckdb
    from engine import core_title, d, stems
    facts = {}
    res = json.loads((ROOT / EDGE_RESULTS).read_text(encoding="utf-8"))["rows"]
    val = {r["publication-number"]: r for r in json.loads((ROOT / EDGE_VALUES).read_text(encoding="utf-8"))["rows"]}
    for r in res:
        n, t = r.get("BT-759-LotResult") or [], r.get("BT-760-LotResult") or []
        if len(n) == len(t):
            bids = [int(x) for x, k in zip(n, t) if k == "tenders" and str(x).isdigit()]
        else:
            bids = [int(n[0])] if n and len(set(n)) == 1 and str(n[0]).isdigit() else []
        v = val.get(r["publication-number"]) or {}
        value = float(v["BT-161-NoticeResult"]) if v.get("BT-161-NoticeResult") and v.get(
            "BT-161-NoticeResult-Currency") == "EUR" else None
        facts[r["publication-number"]] = {"src": "TED", "date": r["publication-date"][:10], "bids": bids,
                                          "status": list(r.get("BT-142-LotResult") or []), "value": value, "winners": []}
    con = duckdb.connect()
    by_buyer = collections.defaultdict(list)
    for ref, pub, bid, title, url_, aw in con.execute(
            "select notice_ref, published_at::date, buyer_id, title, url, awards from read_parquet(?) where country = ? "
            "and notice_type = 'award' and published_at is not null",
            [(ROOT / "data/viran/notices.parquet").as_posix(), "FI"]).fetchall():
        key = ref.split(":")[-1] if ref.startswith("ted:") else ref
        win = sorted({a["company"] for a in aw or [] if a.get("company")})
        tr = [int(a["tenders_received"]) for a in aw or [] if a.get("tenders_received") is not None]
        vs = [a["value"] for a in aw or [] if a.get("value")]
        f = facts.setdefault(key, {"src": "TED" if ref.startswith("ted:") else "Hilma", "date": pub.isoformat(),
                                   "bids": [], "status": [], "value": None, "winners": []})
        f["winners"] = win
        f["bids"] = f["bids"] or tr
        f["value"] = f["value"] or (sum(vs) if vs else None)
        f.setdefault("url", url_)
        if bid and not ref.startswith("ted:"):
            by_buyer[bid].append((pub, key, title or "", stems(core_title(title) or title or ""), url_))
    for name in ("can_2023_2025", "can_2026"):
        for n in ted(name):
            t = core_title(n.get("notice-title"))
            if not t:
                continue
            for b in set(n.get("buyer-identifier") or []):
                by_buyer[b].append((d(n["publication-date"]), n["publication-number"], t, stems(t), None))
    return facts, by_buyer


def edge_of(key, f: dict | None, source: str, title: str, url_: str) -> dict | None:
    """The edge dict (contract Flag.edge) from one notice's facts; the sentence uses only these fields."""
    if not f:
        return None
    bids = f["bids"]
    nb = min(bids) if bids else None
    win = f["winners"]
    failed = source == "failed_award"
    single = bool(bids) and not failed and min(bids) == 1
    d_ = dt.date.fromisoformat(f["date"])
    parts = []
    if bids:
        lo, hi = min(bids), max(bids)
        parts.append(f"{lo} bid{'s' if lo != 1 else ''}" if lo == hi else f"{lo}-{hi} bids per lot")
    if win and not failed:
        parts.append(f"won by {win[0]}" + (f" and {len(win) - 1} other{'s' if len(win) > 2 else ''}" if len(win) > 1 else ""))
    if f["value"]:
        parts.append(_eur(f["value"]))
    head = (f"Failed procedure ({f['src']} {key}, {fmt_d(d_)}): a lot closed with no winner" if failed else
            f"Last time ({f['src']} {key}, {fmt_d(d_)})" + (": " if parts else ""))
    body = (", " + ", ".join(parts)) if failed and parts else ", ".join(parts) if not failed else ""
    if not failed and not parts:
        return None
    sent = head + body + (": uncontested." if single else ".")
    return {"source": source, "ref": key, "url": url_, "date": f["date"], "title": title,
            "winner": (win[0] if win and not failed else None), "bids": nb, "value_eur": f["value"],
            "single_bid": single, "sentence": sent}


def add_edges(flags: list, counts) -> None:
    """Owner fix Sat 23:45 ("your edge"): per flag, the public award record that shows why it is winnable.
    rerun-failed: the failed award notice itself; miner-rerun: the cancelled procedure; PIN rules: the buyer's latest
    earlier award with a similar title (title-stem Jaccard >= 0.5, before the PIN); award-signal rules (expiry,
    search award rules): the signal award itself; in-house register: the in-house provider, never tendered."""
    from engine import jacc, stems, url
    facts, by_buyer = cached("edge_data", edge_data)
    for f in flags:
        rid, key = f["rule_id"], f["flag_id"].split(":", 1)[1]
        e = None
        if rid == "rerun-failed":
            e = edge_of(key, facts.get(key), "failed_award", f["what"], url(key))
        elif rid == "miner-rerun":
            fx = facts.get(key)
            sd = dt.date.fromisoformat(f["signal"]["date"])
            e = edge_of(key, fx, "failed_award", f["what"], f["signal"]["source_url"]) if fx else {
                "source": "failed_award", "ref": key, "url": f["signal"]["source_url"], "date": f["signal"]["date"],
                "title": f["what"], "winner": None, "bids": None, "value_eur": None, "single_bid": False,
                "sentence": f"Cancelled procedure ({key}, {fmt_d(sd)}): no contract."}
        elif rid in PIN_RULES_EDGE and f.get("buyer_id"):
            st, sd = stems(f["what"] or ""), dt.date.fromisoformat(f["signal"]["date"])
            prev = sorted((a for a in by_buyer.get(f["buyer_id"], []) if a[0] < sd and jacc(st, a[3]) >= 0.5),
                          key=lambda a: a[0], reverse=True)
            for a in prev:
                e = edge_of(a[1], facts.get(a[1]), "award", a[2], a[4] or url(a[1]))
                if e:
                    break
        elif f["signal"]["source_type"] == "ted_award_notice" and f["signal"]["title"].startswith("Award notice"):
            e = edge_of(key, facts.get(key), "award", f["what"], url(key))
            if e:
                e["sentence"] = e["sentence"].replace("Last time", "Current contract", 1)
        elif f["flag_id"] in REG_META:
            m = REG_META[f["flag_id"]]
            e = {"source": "inhouse", "ref": key, "url": f["signal"]["source_url"], "date": f["signal"]["date"],
                 "title": f["what"], "winner": m["inhouse_provider"], "bids": None, "value_eur": f["value_eur"],
                 "single_bid": False,
                 "sentence": f"In-house: bought from {m['inhouse_provider']} without a tender"
                             + (f", {_eur(f['value_eur'])}" if f["value_eur"] else "") + "."}
        f["edge"] = e
        counts[f"edge: {rid}: {'found' if e else 'none'}"] += 1


def edge_counts(flags: list) -> dict:
    out = {}
    for t in ("proven", "watch"):
        fs = [f for f in flags if f["tier"] == t]
        es = [f["edge"] for f in fs if f.get("edge")]
        out[t] = {"flags": len(fs), "with_edge": len(es), "single_bid": sum(1 for e in es if e["single_bid"]),
                  "by_source": dict(collections.Counter(e["source"] for e in es)),
                  "with_bids_known": sum(1 for e in es if e["bids"] is not None),
                  "with_winner": sum(1 for e in es if e["winner"])}
    out["definition"] = " ".join(add_edges.__doc__.split())
    out["data"] = [EDGE_RESULTS, EDGE_VALUES, "data/viran/notices.parquet (awards)", "data/ted/probe/can_*.json"]
    return out


def late_pin(flags: list, today: dt.date, counts, timing_used) -> None:
    """Owner-approved fix (Sat 22:45): a proven flag of a PIN rule whose PIN is more than LATE_PIN_DAYS old moves to the
    watch tier (kept in flags.json, out of the proven headline), with the share of the rule's own past hits that came
    this late."""
    if "pin-to-cn" not in PIN_LEADS:
        PIN_LEADS["pin-to-cn"] = (timing("pin-to-cn"), EVID["pin-to-cn"][0])
    for f in flags:
        if f["rule_id"] not in LATE_PIN_RULES or f["tier"] != "proven":
            continue
        age = (today - dt.date.fromisoformat(f["signal"]["date"])).days
        if age <= LATE_PIN_DAYS:
            continue
        leads, ev = PIN_LEADS.get(f["rule_id"], ([], ""))
        if leads:
            x = sum(1 for v in leads if v > LATE_PIN_DAYS)
            why = (f"{x} of {len(leads)} past hits came after {LATE_PIN_DAYS} d, median lead "
                   f"{round(statistics.median(leads))} d; {ev}")
        else:
            why = "no backtest hits in the cache"
        f["tier"] = "watch"
        f["expected_basis"] = (f"Late in window: the PIN is {age} days old; this rule's calls rarely come this late "
                                f"({why}). " + f["expected_basis"])
        counts[f"late PIN: {f['rule_id']} proven -> watch (PIN > {LATE_PIN_DAYS} d old)"] += 1
    timing_used["late PIN: lead days of past hits per rule"] = {
        k: {"hits": len(v[0]), f"after_{LATE_PIN_DAYS}_d": sum(1 for x in v[0] if x > LATE_PIN_DAYS), "evidence": v[1]}
        for k, v in PIN_LEADS.items()}


def tier_of(rule: dict | None):
    """proven: the rule beats chance (MAIN, Sat ~13:35: beats_chance only); watch: a backtest or dated cases but no
    proven timing (incl. unbacktested in-house rules); None: neither (no flags)."""
    if not rule:
        return None
    if rule.get("beats_chance") is True:
        return "proven"
    if rule.get("backtest") or rule.get("case_ids"):
        return "watch"
    return None


def next_due(f: dict, today: dt.date):
    return next((p["due"] for p in sorted(f["playbook"], key=lambda p: p["due"]) if p["due"] >= today.isoformat()), None)


def step_state(f: dict, today: dt.date) -> dict:
    """Finding 7: every step keeps its own computed date. A step whose date is before today is 'passed' (never moved
    to today); next_step = the first step, in playbook order, still ahead (due today or later)."""
    t = today.isoformat()
    passed = [i for i, p in enumerate(f["playbook"]) if p["due"] < t]
    nxt = next((i for i, p in enumerate(f["playbook"]) if p["due"] >= t), None)
    return {"n_passed_steps": len(passed), "next_step_index": nxt,
            "next_step": f["playbook"][nxt] if nxt is not None else None}


def fmt_d(x: dt.date) -> str:
    return f"{x.day}.{x.month}.{x.year}"


def timing(rule_id: str) -> list[float]:
    """The rule's backtest hits from its evidence file: offsets vs E (expiry) or lead days (others)."""
    path, flt = EVID[rule_id]
    rows = json.loads((ROOT / path).read_text(encoding="utf-8"))
    rows = [r for r in rows if all(r.get(k) == v for k, v in flt.items())]
    key = "cn_minus_predicted_end_days" if rule_id.startswith("retender") else "signal_lead_days"
    return [r[key] for r in rows if r.get(key) is not None]


def cond_median(leads: list[float], elapsed: int) -> float | None:
    """Median lead among backtest hits that came later than `elapsed` days after the signal."""
    later = [x for x in leads if x > elapsed]
    return statistics.median(later) if later else None


def first(x):
    return (x[0] if isinstance(x, list) else x) if x else None


def already_called(ms, since: dt.date, today: dt.date) -> bool:
    return any(since <= cd <= today for cd, _, _ in ms)


def build(today: dt.date, derived: Path = DERIVED):
    import retender_variants as rv  # noqa: E402  (rule lane's loaders: same definitions as the backtest)
    import rerun as rr  # noqa: E402
    from engine import core_title, d, jacc, load, matches, stems, url  # noqa: E402

    rules = {r["rule_id"]: r for r in json.loads((derived / "rules.json").read_text(encoding="utf-8"))["rules"]}
    cases = json.loads((derived / "cases.json").read_text(encoding="utf-8"))["cases"]
    live = {k for k, r in rules.items() if r.get("status") in ("backtested", "live")}
    counts = collections.Counter()
    flags = {}
    flag_cpvs = {}
    timing_used = {}
    can_cpv = {n["publication-number"]: n.get("classification-cpv") or [] for n in load("can_2023_2025") + load("can_2026")}

    def past_cases(rule_id, buyers, st):
        """Dated cases for the flag's track record (MAIN, Sat ~15:55): first the same buyer + similar need (any
        rule, newest first), then the same rule's cases with the longest lead; at most 5."""
        done = [c for c in cases if c["tender"]["date"] < today.isoformat()]
        same = sorted((c for c in done if buyers and c["tender"].get("buyer_id") in buyers
                       and jacc(st, stems(c["tender"]["title"])) >= 0.5), key=lambda c: c["tender"]["date"], reverse=True)
        rule = sorted((c for c in done if c["rule_id"] == rule_id), key=lambda c: (-c["lead_days"], c["case_id"]))
        out = []
        for c in same + rule:
            if c["case_id"] not in out:
                out.append(c["case_id"])
        return out[:5]

    def add(rule_id, pubno, buyers, buyer_name, title, sig, basis, s, e, lo, hi, value, st, buyer_id=None,
            kind="award", exp="", cpvs=(), force_tier=None, keep_past_expected=False):
        if rule_id not in rules:
            counts[f"{rule_id}: rule not in rules.json"] += 1
            return
        tier = force_tier or tier_of(rules[rule_id])
        if tier is None:
            counts[f"{rule_id}: no backtest and no cases, not flagged"] += 1
            return
        if e < today and not (keep_past_expected and hi >= today):
            counts[f"{rule_id}: expected date already passed"] += 1
            return
        if e < today:
            counts[f"{rule_id}: expected date passed, window still open (kept)"] += 1
        if tier == "watch" and not force_tier:
            exp = "Window only, no proven timing (the rule does not beat chance on when). " + exp
        fid = f"{rule_id}:{pubno}"
        if buyer_id is None and buyers:
            buyer_id = sorted(buyers)[0]
        f = Flag(flag_id=fid, rule_id=rule_id, buyer=first(buyer_name) or "", buyer_id=buyer_id or None,
                 what=title, signal=sig, basis=basis, expected_date=e.isoformat(), window_start=lo.isoformat(),
                 window_end=hi.isoformat(), value_eur=value, past_case_ids=past_cases(rule_id, buyers, st),
                 playbook=playbook(kind, s, e), crm=CrmState(), computed_at=today.isoformat(), tier=tier,
                 expected_basis=exp.strip())
        flags[fid] = f
        flag_cpvs[fid] = [str(c) for c in cpvs if c]
        counts[f"{rule_id}: flagged"] += 1

    # ---- expiry ----
    exp_offs = {rid: timing(rid) for rid in ("retender-1m", "retender-title")}
    off = {rid: statistics.median(v) for rid, v in exp_offs.items()}
    timing_used.update({f"{rid}: median call date - stated end (d)": v for rid, v in off.items()})
    seen = set()
    for a in sorted(load_awards(), key=lambda a: a["pub"], reverse=True):
        if a["pub"] > today:
            continue
        counts["expiry: awards with a stated end"] += 1
        lo, hi = a["e"] + WIN_EXPIRY[0] * DAY, a["e"] + WIN_EXPIRY[1] * DAY
        if hi < today:
            continue
        counts["expiry: window still open"] += 1
        if a["keskeytys"]:
            counts["expiry: discontinuation notice (sent to rerun-failed)"] += 1
            continue
        cycle = any(cd < a["pub"] for cd, _, _ in a["prior"])
        if a["works"] and not cycle:
            counts["expiry: one-off works dropped (R6)"] += 1
            continue
        # A similar call within 30 d of the award is a parallel procedure, not this contract's re-tender
        # (the backtest's control range also starts 30 d after the award: retender_variants.ctrl_range).
        # PARALLAX-QUESTION: Stara 546591-2026 has such a call (547205-2026, the next day).
        if already_called(a["ms"], max(lo, a["pub"] + 30 * DAY), today):
            counts["expiry: call already published"] += 1
            continue
        key = (a["buyers"], a["title"].lower())
        if key in seen:
            counts["expiry: duplicate of a newer award"] += 1
            continue
        seen.add(key)
        rid = ("retender-1m" if (a["value_eur"] or 0) >= 1_000_000 and a["value_eur"] not in ROUND_VALUES
               else "retender-title")
        e = a["e"] + round(off[rid]) * DAY
        if e < today:
            counts["expiry: expected date already passed (window open)"] += 1
            continue
        sig = Signal(date=a["pub"].isoformat(), source_type="ted_award_notice", source_url=url(a["pubno"]),
                     title=f"Award notice {a['pubno']}: contract ends {fmt_d(a['e'])}")
        basis = f"Award notice {a['pubno']}, public {fmt_d(a['pub'])}, states the contract ends {fmt_d(a['e'])}."
        if rid == "retender-1m":
            basis = basis[:-1] + f"; total value EUR {a['value_eur']:,.0f}.".replace(",", " ")
        exp = (f"≈ stated end {fmt_d(a['e'])} {round(off[rid]):+d} d: the median of the rule's "
               f"{len(exp_offs[rid])} past hits ({EVID[rid][0]}).")
        add(rid, a["pubno"], a["buyers"], a["buyer_name"], a["title"], sig, basis, a["pub"], e, lo, hi,
            a["value_eur"], a["st"], kind="award", exp=exp, cpvs=a["n"].get("classification-cpv") or [])

    # ---- rerun-failed (incl. discontinuation notices) ----
    leads = timing("rerun-failed")
    timing_used["rerun-failed: backtest hits"] = len(leads)
    for s_ in load_rerun_signals():
        if s_["cls"] != "failed":
            continue
        pub = s_["pub"]
        if pub > today or (today - pub).days >= WIN_RERUN[1]:
            continue
        counts[f"rerun-failed: failed lots, last {WIN_RERUN[1]} d"] += 1
        lo, hi = pub + WIN_RERUN[0] * DAY, pub + WIN_RERUN[1] * DAY
        if already_called(s_["ms"], lo, today):
            counts["rerun-failed: re-run already published"] += 1
            continue
        m = cond_median(leads, (today - pub).days)
        if m is None:
            continue
        e = pub + round(m) * DAY  # > today: the median of hits later than the elapsed days
        n_later = sum(1 for x in leads if x > (today - pub).days)
        exp = (f"≈ notice + {round(m)} d: the median lead of the {n_later} past re-runs (of {len(leads)}) that came "
               f"later than {(today - pub).days} d after their notice ({EVID['rerun-failed'][0]}).")
        kesk = s_["title"].lower().lstrip().startswith(("keskeytysilmoitus", "keskeytetty"))
        what = "lot closed with no winner" + (f" ({', '.join(s_['reasons'])})" if s_["reasons"] else "")
        sig = Signal(date=pub.isoformat(), source_type="ted_award_notice", source_url=url(s_["pubno"]),
                     title=(f"Discontinuation notice {s_['pubno']}" if kesk else f"Award notice {s_['pubno']}: {what}"))
        basis = (f"Notice {s_['pubno']}, public {fmt_d(pub)}, discontinues the procedure." if kesk else
                 f"Award notice {s_['pubno']}, public {fmt_d(pub)}, states a lot closed with no winner.")
        add("rerun-failed", s_["pubno"], s_["buyers"], s_["buyer_name"], s_["title"], sig, basis, pub, e, lo, hi,
            None, s_["st"], kind="rerun", exp=exp, cpvs=can_cpv.get(s_["pubno"], []))

    # ---- pin-to-cn ----
    leads = timing("pin-to-cn")
    timing_used["pin-to-cn: backtest hits"] = len(leads)
    seen = set()
    for n in sorted(load("pin_2023_2026"), key=lambda n: n["publication-date"]):
        t = core_title(n.get("notice-title"))
        pub = d(n["publication-date"])
        if not t or pub > today or (today - pub).days >= WIN_AFTER[1]:
            continue
        buyers = frozenset(n.get("buyer-identifier") or [])
        key = (buyers, t.lower())
        if key in seen:
            continue
        seen.add(key)
        counts["pin-to-cn: PINs, last 365 d"] += 1
        st = stems(t)
        lo, hi = pub + WIN_AFTER[0] * DAY, pub + WIN_AFTER[1] * DAY
        if already_called(matches(buyers, st, n.get("procedure-identifier")), lo, today):
            counts["pin-to-cn: call already published"] += 1
            continue
        m = cond_median(leads, (today - pub).days)
        if m is None:
            continue
        e = pub + round(m) * DAY  # > today: the median of hits later than the elapsed days
        n_later = sum(1 for x in leads if x > (today - pub).days)
        exp = (f"≈ PIN + {round(m)} d: the median lead of the {n_later} past PIN -> call hits (of {len(leads)}) that "
               f"came later than {(today - pub).days} d after the PIN ({EVID['pin-to-cn'][0]}).")
        sig = Signal(date=pub.isoformat(), source_type="ted_prior_information", source_url=url(n["publication-number"]),
                     title=f"Prior information notice {n['publication-number']}")
        basis = f"Prior information notice {n['publication-number']}, public {fmt_d(pub)}, announces this purchase."
        add("pin-to-cn", n["publication-number"], buyers, n.get("buyer-name"), t, sig, basis, pub, e, lo, hi, None, st,
            kind="pin", exp=exp, cpvs=n.get("classification-cpv") or [])

    # ---- pin-stated-date: the call date the PIN itself states ----
    stated_flags(today, rules, add, counts, timing_used, url, stems, matches, core_title, d, load)

    # ---- in-house: State Treasury register rows and transition (VEAT) notices ----
    inhouse_flags(today, rules, live, add, counts, timing_used, url, stems)

    # ---- search-* rules (held-out survivors of the rule search) ----
    search_flags(today, rules, add, counts, timing_used, url)

    # ---- fit-out after a public building construction call ----
    fitout_flags(today, rules, live, add, counts, timing_used, url, stems)

    # ---- cycle: the next call of a regular cycle (history lane; WATCH tier only, owner decision Sat ~21:00) ----
    cycle_flags(today, rules, add, counts, timing_used, stems)

    # ---- miner-rerun: cancellation / discontinuation notices in Viran's set ----
    cancellation_flags(today, rules, add, counts, timing_used, url, stems, jacc, core_title)

    # One flag per signal notice: when several rules fire on the same notice, keep the strongest rule.
    by_sig = collections.defaultdict(list)
    for f in flags.values():
        by_sig[f.flag_id.split(":", 1)[1]].append(f)
    kept = []
    for sig_id, fs in by_sig.items():
        fs.sort(key=lambda f: priority(rules[f.rule_id]))
        kept.append(fs[0])
        for f in fs[1:]:
            counts[f"dedupe: {f.rule_id} flag dropped, same notice as {fs[0].rule_id}"] += 1
    out = [dataclasses.asdict(f) for f in kept]
    late_pin(out, today, counts, timing_used)
    add_edges(out, counts)
    # Default order (finding 7): by expected date, not by the next step's due date (57 flags shared one due date).
    out.sort(key=lambda f: (f["expected_date"], f["flag_id"]))
    write_segments(out, flag_cpvs, cases, load)
    return out, counts, timing_used


def priority(rule: dict):
    """Which rule a notice's flag belongs to: in-house, then held-out search rules, then rules that beat chance,
    then the rest; higher lift first. pin-stated-date goes before pin-to-cn on the same PIN whatever the lift: its
    timing (the stated date) is the tested one, and the two lifts use different controls (not comparable)."""
    rid = rule["rule_id"]
    lift = (rule.get("backtest") or {}).get("lift") or 0
    tier = 0 if rid.startswith("inhouse") else 1 if rid.startswith("search-") and rule.get("beats_chance") else \
        2 if rule.get("beats_chance") else 3
    first_in_tier = 0 if rid == "pin-stated-date" and rule.get("beats_chance") else 1
    return (tier, first_in_tier, -lift, rid)


def headline_rule(rule: dict) -> bool:
    """MAIN's decision (Sat ~13:35): the top band counts flags only from rules that beat chance."""
    return tier_of(rule) == "proven"


def cond_expected(p: dt.date, offsets: list, today: dt.date, lo: dt.date, hi: dt.date):
    """anchor + median offset of the rule's backtest hits that fall after today; clipped to the window."""
    later = [x for x in offsets if p + round(x) * DAY >= today]
    if not later:
        return None
    e = p + round(statistics.median(later)) * DAY
    return min(max(e, lo), hi)  # never moved to today: a step or date that has passed stays passed


INHOUSE_EV = "evidence/inhouse-2026-11-28"
SLIM = f"{INHOUSE_EV}/ted_fulltext_slim.json"
SLIM_FIELDS = ("publication-number", "publication-date", "notice-type", "buyer-identifier", "buyer-name",
               "notice-title", "classification-cpv")


def write_slim() -> int:
    """One-off: write the public extract of the in-house lane's private TED full-text file (ted_fulltext.json, raw
    notice text that can name officials) with only SLIM_FIELDS, for the notices forward_veat_flags.csv names."""
    import csv
    priv = ROOT / INHOUSE_EV / "ted_fulltext.json"
    want = {r["ted"] for r in csv.DictReader((ROOT / INHOUSE_EV / "forward_veat_flags.csv").open(encoding="utf-8"))}
    src = json.loads(priv.read_text(encoding="utf-8"))
    rows = [{k: n.get(k) for k in SLIM_FIELDS} for n in src["notices"] if n.get("publication-number") in want]
    out = {"source": "evidence/inhouse-2026-11-28/ted_fulltext.json (private, not published): only these fields",
           "fields": list(SLIM_FIELDS), "fetched_at": src.get("fetched_at"), "notices": rows}
    (ROOT / SLIM).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {SLIM}: {len(rows)} of {len(want)} notices")
    return 0
FITOUT_CPV = ("391", "3931", "322", "323", "302", "331", "38")  # the fit-out rule's target CPVs (scripts/backtest/fitout.py)
CLASS_CPV = {  # register service class -> CPV prefixes (scripts/inhouse/backtest_register.py CLASS_CPV)
    "ICT-palvelut (CPV 48, 72)": ("48", "72"), "ICT-tjänster (CPV 48, 72)": ("48", "72"),
    "Taloushallinto (CPV 66, 79)": ("792", "4844", "4845"), "Ekonomiförvaltning (CPV 66, 79)": ("792", "4844", "4845"),
    "Henkilöstöhallinto (CPV 79)": ("79211", "7963", "4845"), "Personalförvaltning (CPV 79)": ("79211", "7963", "4845"),
    "Jätehuolto (CPV 90)": ("905",), "Avfallshantering (CPV 90)": ("905",), "Ruokapalvelut (CPV 55)": ("55", "158"),
    "Pesulapalvelut (CPV 98)": ("9831",), "Kiinteistö- ja toimitilapalvelut (CPV 70, 71)": ("70", "5070", "5071"),
    "Fastighets- och lokaltjänster (CPV 70, 71)": ("70", "5070", "5071"),
    "Siivous- ja puhtauspalvelut (CPV 90)": ("909",), "Logistiikka ja kuljetus (CPV 60, 63)": ("60", "63"),
    "Laboratorio- ja kuvantamispalvelut (CPV 71, 85)": ("851", "7190"),
}
# Supplier lens (owner approved, MAIN Sat ~13:35): fixed segments by CPV prefix.
SEGMENTS = [
    {"id": "ict", "name": "ICT services & software", "cpv": ["48", "72"]},
    {"id": "construction", "name": "Construction works", "cpv": ["45"]},
    {"id": "health", "name": "Health & medical", "cpv": ["33"]},
    {"id": "consulting", "name": "Consulting & business services", "cpv": ["79"]},
    {"id": "transport", "name": "Transport", "cpv": ["60"]},
    {"id": "cleaning", "name": "Cleaning & facility", "cpv": ["90"]},
    {"id": "energy", "name": "Energy", "cpv": ["09", "65"]},
    {"id": "furniture", "name": "Furniture & fit-out", "cpv": ["39"]},
]


def segments_of(cpvs) -> list[str]:
    """Segments whose CPV prefix matches a code (or a coarser class prefix such as '905' matching '90')."""
    out = []
    for sg in SEGMENTS:
        if any(str(c).startswith(tuple(sg["cpv"])) or any(px.startswith(str(c)) and len(str(c)) >= 2 for px in sg["cpv"])
               for c in cpvs if c):
            out.append(sg["id"])
    return out


def write_segments(flags, flag_cpvs, cases, load):
    """data/derived/segments.json: segment definitions, flag_id -> segments, case_id -> segments (tender CPV)."""
    cn_cpv = {n["publication-number"]: n.get("classification-cpv") or [] for n in load("cn_2021_2022") + load("cn_2023_2026")}
    import duckdb
    con = duckdb.connect()
    v_cpv = {r[0]: list(r[1] or []) for r in con.execute(
        "select notice_ref, cpv_codes from read_parquet(?) where country = ?",
        [(ROOT / "data/viran/notices.parquet").as_posix(), "FI"]).fetchall()}
    case_seg = {}
    for c in cases:
        ref = c["tender"]["notice_ref"]
        cp = cn_cpv.get(ref.split(":")[-1]) if ref.startswith("ted:") else None
        cp = cp or v_cpv.get(ref) or v_cpv.get(f"ted:FI:{ref.split(':')[-1]}") or []
        case_seg[c["case_id"]] = segments_of(cp)
    out = {"segments": SEGMENTS, "flags": {f["flag_id"]: segments_of(flag_cpvs.get(f["flag_id"], [])) for f in flags},
           "cases": case_seg}
    (DERIVED / "segments.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def stated_flags(today, rules, add, counts, timing_used, url, stems, matches, core_title, d, load):
    """pin-stated-date (scripts/stated_date/run.py, lane scripts/stated_date/lane.py): a PIN that states an estimated
    call date S -> the call within S - 60 .. S + 60 d. The backtest's signals: first PIN per buyer + title (all PINs
    2023-26, as run.py), S >= PIN + 61 d. Flagged while S + 60 d is today or later and no matching call (same buyer,
    another procedure, title-stem Jaccard >= 0.5) has come since the PIN. Expected = S."""
    rid = "pin-stated-date"
    fp = ROOT / STATED_FILE
    if rid not in rules or not fp.exists():
        counts[f"{rid}: rule or {STATED_FILE} missing"] += 1
        return
    b = rules[rid]["backtest"]
    timing_used[f"{rid}: expected = the stated date S; window"] = {"days_around_S": list(WIN_STATED),
                                                                   "evidence": STATED_EV}
    fut = {n["publication-number"]: n.get("future-notice") for n in json.loads(fp.read_text(encoding="utf-8"))}
    seen = set()
    for n in sorted(load("pin_2023_2026"), key=lambda n: n["publication-date"]):
        t = core_title(n.get("notice-title"))
        if not t:
            continue
        buyers = frozenset(n.get("buyer-identifier") or [])
        key = (buyers, t.lower())
        if key in seen:  # several PINs for the same need: keep the first (as the backtest)
            continue
        seen.add(key)
        pub, f = d(n["publication-date"]), fut.get(n["publication-number"])
        if pub > today or not f:
            continue
        s_ = dt.date.fromisoformat(f[:10])
        lo, hi = s_ + WIN_STATED[0] * DAY, s_ + WIN_STATED[1] * DAY
        if hi < today:
            continue
        counts[f"{rid}: stated window open or ahead"] += 1
        if s_ < pub + STATED_MIN_AHEAD * DAY:
            counts[f"{rid}: stated date < PIN + {STATED_MIN_AHEAD} d (not the tested signal set)"] += 1
            continue
        st = stems(t)
        if already_called(matches(buyers, st, n.get("procedure-identifier"), after=pub), pub + DAY, today):
            counts[f"{rid}: call already published"] += 1
            continue
        pno = n["publication-number"]
        sig = Signal(date=pub.isoformat(), source_type="ted_prior_information", source_url=url(pno),
                     title=f"Prior information notice {pno}: call expected {fmt_d(s_)}")
        basis = (f"Prior information notice {pno}, public {fmt_d(pub)}, states the call for tenders is expected on "
                 f"{fmt_d(s_)} (BT-127).")
        exp = (f"= the call date the PIN states, {fmt_d(s_)}; tested window ±60 d around it (held-out: {b['hits']} of "
               f"{b['n']} PINs vs {b['control_mean']} at random dates; {STATED_EV}).")
        add(rid, pno, buyers, n.get("buyer-name"), t, sig, basis, pub, s_, lo, hi, None, st,
            kind="pin", exp=exp, cpvs=n.get("classification-cpv") or [], keep_past_expected=True)


CYCLE_FORWARD = "evidence/backtest-cycle-2026-11-28/forward.json"
CYCLE_BASIS = "regular cycle, rule missed the strict held-out test by one hit (1.92×)"  # MAIN, Sat ~21:00


def cycle_flags(today, rules, add, counts, timing_used, stems):
    """Open regular cycles from the history lane's flag-ready list (scripts/backtest/cycle.py forward.json): always
    WATCH tier (never in the headline), whatever the rule's backtest says."""
    fp = ROOT / CYCLE_FORWARD
    if not fp.exists():
        counts["cycle: forward.json missing"] += 1
        return
    d = json.loads(fp.read_text(encoding="utf-8"))
    rid = d.get("rule_id") or "cycle-recurring"
    timing_used[f"{rid}: open cycles in forward.json"] = len(d.get("flags", []))
    for f in d.get("flags", []):
        if "signal" not in f:  # older list without the flag-ready fields
            counts["cycle: row without a signal (old forward.json format)"] += 1
            continue
        counts["cycle: open cycles"] += 1
        sg = f["signal"]
        sig = Signal(date=sg["date"], source_type=sg["source_type"], source_url=sg["source_url"], title=sg["title"],
                     quote=sg.get("quote"), quote_verified=sg.get("quote_verified"))
        s = dt.date.fromisoformat(sg["date"])
        e, lo, hi = (dt.date.fromisoformat(f[k]) for k in ("expected_date", "window_start", "window_end"))
        ids = f.get("buyer_ids") or ([f["buyer_id"]] if isinstance(f.get("buyer_id"), str) else f.get("buyer_id") or [])
        exp = f"{CYCLE_BASIS[0].upper()}{CYCLE_BASIS[1:]}: {f.get('expected_basis', '')} ({CYCLE_FORWARD})."
        pubno = f["flag_id"].split(":", 1)[1]
        add(rid, pubno, frozenset(ids), [f.get("buyer") or ""], f["what"], sig, f["basis"].rstrip(".") + ".", s, e,
            lo, hi, None, stems(f["what"] or ""), buyer_id=(ids[0] if ids else None), kind="cycle", exp=exp,
            force_tier="watch", keep_past_expected=True)  # MAIN Sat ~20:55: filter on window_end


def cancellation_flags(today, rules, add, counts, timing_used, url, stems, jacc, core_title):
    """miner-rerun: a Finnish cancellation notice (or a 'Keskeytysilmoitus' / 'Keskeytetty' title) in Viran's set;
    one per tender, the earliest; expect a call from the same buyer with a similar title within +1..+183 d. Same
    definition as scripts/backtest/miner_discontinued.py; a similar call already published since closes the flag."""
    import re
    import duckdb
    from engine import cn_index
    rid = "miner-rerun"
    if rid not in rules:
        return
    prefix = re.compile(r"^\s*(keskeytysilmoitus|keskeytetty|keskeytys)\b[\s:_\-–]*", re.I)
    n_ = (ROOT / "data/viran/notices.parquet").as_posix()
    con = duckdb.connect()
    sig_rows = con.execute(
        "select tender_id, notice_ref, published_at::date, buyer_id, buyer_name, title, url, cpv_codes from read_parquet(?) "
        "where country = ? and buyer_id is not null and published_at is not null and "
        "(notice_type = ? or regexp_matches(lower(title), ?)) order by published_at",
        [n_, "FI", "cancellation", r"^\s*(keskeytysilmoitus|keskeytetty|keskeytys)"]).fetchall()
    hist = collections.defaultdict(set)
    for tid, ref in con.execute("select tender_id, notice_ref from read_parquet(?) where country = ?", [n_, "FI"]).fetchall():
        hist[tid].add(ref.split(":")[-1] if ref.startswith("ted:") else ref)
    comp = collections.defaultdict(list)
    for tid, pd_, bid, t in con.execute(
            "select tender_id, published_at::date, buyer_id, title from read_parquet(?) where country = ? and "
            "notice_type = ? and buyer_id is not null and published_at is not null", [n_, "FI", "competition"]).fetchall():
        comp[bid].append((pd_, tid, stems(core_title(t) or t or "")))
    ev = json.loads((ROOT / "evidence/backtest-miner-discontinued-2026-11-28/cases.json").read_text(encoding="utf-8"))
    leads = [c["signal_lead_days"] for c in ev if c.get("kind") == "backtest hit"]
    timing_used[f"{rid}: backtest hits for the timing"] = len(leads)
    seen = set()
    for tid, ref, pub, bid, bname, t, u, cpv in sig_rows:
        if tid in seen:
            continue
        seen.add(tid)
        if pub > today or (today - pub).days >= 183:
            continue
        counts[f"{rid}: cancellation notices, last 183 d"] += 1
        title = prefix.sub("", core_title(t) or t or "").strip()
        st = stems(title)
        own = hist.get(tid, set())
        lo, hi = pub + DAY, pub + 183 * DAY
        done = any(lo <= cd <= today and pno not in own and jacc(st, cst) >= 0.5 for cd, _, cst, _, pno in cn_index().get(bid, [])) \
            or any(lo <= cd <= today and t2 != tid and jacc(st, cst) >= 0.5 for cd, t2, cst in comp.get(bid, []))
        if done:
            counts[f"{rid}: re-tender already published"] += 1
            continue
        elapsed = (today - pub).days
        later = [x for x in leads if x > elapsed]
        if not later:
            counts[f"{rid}: no past hit came this late"] += 1
            continue
        m = statistics.median(later)
        e = pub + round(m) * DAY  # > today: the median of hits later than the elapsed days
        exp = (f"≈ notice + {round(m)} d: the median lead of the {len(later)} past re-tenders (of {len(leads)}) that "
               f"came later than {elapsed} d after their cancellation notice "
               "(evidence/backtest-miner-discontinued-2026-11-28/cases.json).")
        sig = Signal(date=pub.isoformat(), source_type="national_notice" if ref.startswith("hilma") else "ted_call_or_cancellation",
                     source_url=u or "", title=f"Cancellation notice {ref}: '{title}'")
        basis = f"Cancellation notice {ref}, public {fmt_d(pub)}, ends the procedure '{title}' without a contract."
        if not sig.source_url.startswith("http"):
            continue
        add(rid, ref, frozenset([bid]), [bname or ""], title, sig, basis, pub, e, lo, hi, None, st,
            kind="cancellation", exp=exp, cpvs=list(cpv or []))
# Register publication: the page version of 2.10.2026 lists the filed contracts (evidence/inhouse-2026-11-28/sources_dated/).
REGISTER_PUBLIC = dt.date(2026, 10, 2)
REGISTER_URL = "https://www.tutkihallintoa.fi/julkiset-hankinnat/poikkeuksellisesti-jatkettavat-sidosyksikkosopimukset/"
LAW_END = dt.date(2027, 6, 30)
REFORM = dt.date(2026, 6, 18)  # the in-house reform in force (scripts/inhouse/backtest_register.py REFORM)
REG_META = {}  # register flag_id -> the register row's fields (CRM demo pick, finding 6)
ICT_CLASSES = ("ICT-palvelut (CPV 48, 72)", "ICT-tjänster (CPV 48, 72)")
ORG_SUFFIX = ("kunta", "kaupunki", "kuntayhtymä", "kommun", "stad")


_TED = {}


def ted(name: str) -> list:
    """A TED snapshot file, read once per run."""
    if name not in _TED:
        from engine import load
        _TED[name] = load(name)
    return _TED[name]


def _norm_name(s: str) -> list[str]:
    import re
    return re.sub(r"[^\wåäö\- ]", " ", (s or "").lower()).split()


def buyer_index():
    """Buyer name (normalised) -> Counter of Y-tunnus over the TED snapshots and Viran's notices: the register has no
    Y-tunnus, so register flags take it from the buyer's own notices."""
    import duckdb
    m = collections.defaultdict(collections.Counter)
    for name in ("can_2023_2025", "can_2026", "cn_2021_2022", "cn_2023_2026", "pin_2023_2026"):
        for n in ted(name):
            names, ids = n.get("buyer-name") or [], n.get("buyer-identifier") or []
            for nm, i in zip(names if isinstance(names, list) else [names], ids):
                if nm and i:
                    m[" ".join(_norm_name(nm))][i] += 1
    for nm, i, k in duckdb.connect().execute(
            "select buyer_name, buyer_id, count(*) from read_parquet(?) where country = ? and buyer_id is not null "
            "group by 1, 2", [(ROOT / "data/viran/notices.parquet").as_posix(), "FI"]).fetchall():
        if nm:
            m[" ".join(_norm_name(nm))][i] += k
    return m


def register_buyer_id(name: str, idx) -> tuple[str | None, str]:
    """(Y-tunnus, how) for a register buyer name. One word (a municipality: 'Kangasniemi') matches a notice name whose
    first word is a genitive form of it followed by kunta / kaupunki / kuntayhtymä ('Kangasniemen kunta'), the same
    forms as scripts/inhouse/backtest_register.py name_keys; longer names match the normalised name exactly (company
    suffix dropped). Kept only when one Y-tunnus holds >= 80 % of the matched notices."""
    import re
    w = _norm_name(name)
    if not w:
        return None, "no name"
    c = collections.Counter()
    if len(w) == 1:
        b = w[0]
        forms = {b, b + "n"} | ({b[:-1] + "en"} if b.endswith("i") else set()) | (
            {b + "en"} if b.endswith("e") else set()) | ({b[:-3] + "sen", b[:-3] + "sten"} if b.endswith("nen") else set())
        hit = [k for k in idx if k.split()[0] in forms and (len(k.split()) == 1 or k.split()[1] in ORG_SUFFIX)]
    else:
        full = re.sub(r"\s+(oy|oyj|ab|oy ab|ky|rf)$", "", " ".join(w))
        hit = [k for k in idx if re.sub(r"\s+(oy|oyj|ab|oy ab|ky|rf)$", "", k) == full]
    for k in hit:
        c.update(idx[k])
    if not c:
        return None, "no notice with this buyer name"
    bid, k = c.most_common(1)[0]
    if k < 0.8 * sum(c.values()):
        return None, f"ambiguous: {dict(c.most_common(3))}"
    return bid, f"from {k} notices named {', '.join(sorted(hit)[:3])}"


def buyer_service_notices(bid: str, prefixes: tuple, since: dt.date, today: dt.date) -> list[str]:
    """TED calls / PINs and Hilma calls / PINs (Viran's set) of this Y-tunnus with a CPV starting with `prefixes`,
    published in [since, today]."""
    from engine import d
    import duckdb
    out = []
    for name in ("cn_2023_2026", "pin_2023_2026"):
        for n in ted(name):
            if bid in (n.get("buyer-identifier") or []) and since <= d(n["publication-date"]) <= today and any(
                    str(c).startswith(prefixes) for c in n.get("classification-cpv") or []):
                out.append(f"ted:{n['publication-number']}")
    for ref, cpv in duckdb.connect().execute(
            "select notice_ref, cpv_codes from read_parquet(?) where country = ? and buyer_id = ? and "
            "notice_type in ('competition', 'prior_info') and published_at::date between ? and ?",
            [(ROOT / "data/viran/notices.parquet").as_posix(), "FI", bid, since, today]).fetchall():
        if any(str(c).startswith(prefixes) for c in cpv or []):
            out.append(ref)
    return sorted(set(out))


def crm_candidates(flags: list[dict], today: dt.date) -> dict:
    """Finding 6 (owner approved): the CRM demo flag. Among proven in-house-law-transition register flags: an ICT-class
    row, a known Y-tunnus, no TED / Hilma call or PIN of that buyer with CPV 48 / 72 since the reform, target date still
    ahead. Ranked: target date 3-12 months ahead first, then the larger contract value, then the earlier target."""
    rows = []
    for f in flags:
        m = REG_META.get(f["flag_id"])
        if not m or f["tier"] != "proven" or f["rule_id"] != "inhouse-law-transition":
            continue
        if m["service_class"] not in ICT_CLASSES or not f.get("buyer_id"):
            continue
        e = dt.date.fromisoformat(f["expected_date"])
        if e < today:
            continue
        seen = buyer_service_notices(f["buyer_id"], ("48", "72"), REFORM, today)
        if seen:
            continue
        months = (e - today).days
        rows.append({"flag_id": f["flag_id"], "buyer": f["buyer"], "buyer_id": f["buyer_id"],
                     "buyer_id_from": m["buyer_id_from"], "service": f["what"],
                     "inhouse_company": m["inhouse_provider"], "ownership_pct": m["ownership_pct"],
                     "value_eur": f["value_eur"], "service_class": m["service_class"],
                     "target_date": f["expected_date"], "register_filed": m["filed"],
                     "extended_until": m["extended_until"], "days_to_target": months,
                     "in_3_to_12_months": 90 <= months <= 365,
                     "ted_hilma_ict_notices_since_reform": seen,
                     "n_passed_steps": step_state(f, today)["n_passed_steps"]})
    rows.sort(key=lambda r: (not r["in_3_to_12_months"], -(r["value_eur"] or 0), r["target_date"], r["flag_id"]))
    return {"definition": " ".join(crm_candidates.__doc__.split()), "checked_notices":
            "TED cn_2023_2026 + pin_2023_2026 snapshots and Viran notices.parquet (Hilma + TED), "
            f"{REFORM.isoformat()}..{today.isoformat()}", "n_candidates": len(rows), "top": rows[:3],
            "all": [r["flag_id"] for r in rows]}


def inhouse_flags(today, rules, live, add, counts, timing_used, url, stems):
    import csv
    import hashlib
    # Register rows: planned replacement "Kilpailutus" (tender), target date by 2027-12-31 (in-house lane).
    # The rule's own hit (a call or market consultation by the buyer with the service's CPV since the reform,
    # column ted_calls_since_2026-06-18) means the purchase is already out: those rows are not flagged.
    rid = "inhouse-law-transition"
    path = ROOT / INHOUSE_EV / "forward_list_2027.csv"
    # The public slim extract (committed), never the private raw TED text: local runs and a fresh clone match.
    ft = json.loads((ROOT / SLIM).read_text(encoding="utf-8"))["notices"]
    veat_cpv = {n["publication-number"]: n.get("classification-cpv") or [] for n in ft}
    bidx = None
    for r in csv.DictReader(path.open(encoding="utf-8")):
        counts["inhouse register: rows planned tender, target by 2027"] += 1
        if r["ted_calls_since_2026-06-18"].strip():
            counts["inhouse register: call or consultation already published"] += 1
            continue
        e, filed = dt.date.fromisoformat(r["target_date"]), dt.date.fromisoformat(r["filed"])
        s = max(filed, REGISTER_PUBLIC)  # a row is public signal only once the register is published
        if e < today:
            continue
        key = hashlib.sha1(f"{r['buyer']}|{r['inhouse_provider']}|{r['contract']}|{r['target_date']}".encode()).hexdigest()[:10]
        v = float(r["value_eur"]) if r["value_eur"] not in ("", "0") else None
        sig = Signal(date=s.isoformat(), source_type="inhouse_register", source_url=REGISTER_URL,
                     title=f"In-house register: {r['contract']} ({r['inhouse_provider']}), target date {fmt_d(e)}")
        basis = (f"The State Treasury in-house register (filed {fmt_d(filed)}, public by {fmt_d(s)}) lists {r['buyer']}'s contract with "
                 f"{r['inhouse_provider']}, ownership {float(r['ownership_share'] or 0) * 100:.3f} %, with planned "
                 f"replacement 'Kilpailutus' (tender) by {fmt_d(e)}.")
        # PARALLAX-QUESTION: the register shows when a row was filed, not when it was first published; the dataset
        # was refreshed 2026-11-23. The register has no Y-tunnus: buyer_id comes from the buyer's own TED / Viran
        # notices by name (register_buyer_id), empty when no single Y-tunnus matches.
        if bidx is None:
            bidx = cached("buyer_index", buyer_index)
        bid, how = register_buyer_id(r["buyer"], bidx)
        counts["inhouse register: Y-tunnus found by buyer name" if bid else "inhouse register: no Y-tunnus"] += 1
        fid = f"{rid}:reg-{key}"
        REG_META[fid] = {"service_class": r["service_class"], "inhouse_provider": r["inhouse_provider"],
                         "ownership_pct": round(float(r["ownership_share"] or 0) * 100, 4), "filed": r["filed"],
                         "extended_until": r.get("extended_until"), "buyer_id_from": how}
        add(rid, f"reg-{key}", frozenset([bid]) if bid else frozenset(), [r["buyer"]], r["contract"], sig, basis, s, e,
            s, e, v, set(), buyer_id=bid or "", cpvs=CLASS_CPV.get(r["service_class"], ()),
            kind="register", exp=(f"The register's target date for the replacement ({fmt_d(e)}): the call must come "
                                  "before it."))
    # Transition notices (VEAT / award): the in-house deal has ended, the call is still to come.
    for r in csv.DictReader((ROOT / INHOUSE_EV / "forward_veat_flags.csv").open(encoding="utf-8")):
        counts["inhouse transition notices"] += 1
        s = dt.date.fromisoformat(r["published"])
        priv = "privatised" in r["trigger"]
        rid = "inhouse-provider-privatised" if priv else "inhouse-law-transition"
        # Rule texts: privatised -> a call within 12-18 months; law -> before 30.6.2027. The notices state no end
        # of the transition ("toistaiseksi", until tendered), so the window is counted from the notice.
        # PARALLAX-QUESTION: the privatised rule counts 12-18 months from the announcement; here from the notice.
        lo, hi = s + DAY, (s + 548 * DAY if priv else LAW_END)
        e = s + 365 * DAY if priv else LAW_END
        if hi < today:
            continue
        title = r["title"].split(" – ")[-1]
        q = r["quote"] if r["quote_verified"] == "True" else None
        sig = Signal(date=s.isoformat(), source_type="ted_call_or_cancellation" if r["notice_type"] == "veat"
                     else "ted_award_notice", source_url=r["url"],
                     title=f"Transition notice {r['ted']} ({r['notice_type']}): {r['trigger']}", quote=q,
                     quote_verified=True if q else None)
        basis = (f"Notice {r['ted']}, public {fmt_d(s)}, buys the service as a transition after the in-house basis "
                 f"ended ({r['trigger']}); the call for tenders is still to come.")
        exp = ("Rule text: a call within 12-18 months; the notice states no end of the transition, so ≈ 12 months "
               "after the notice." if priv else "The law ends in-house purchases of this kind by 30.6.2027.")
        add(rid, r["ted"], frozenset(), [r["buyer"]], title, sig, basis, s, e, lo, hi, None, set(), buyer_id="",
            cpvs=veat_cpv.get(r["ted"], []),
            kind="transition", exp=exp)


def search_flags(today, rules, add, counts, timing_used, url):
    ev = json.loads((ROOT / "evidence/rule-search-2026-11-28/final_test.json").read_text(encoding="utf-8"))
    hits = json.loads((ROOT / "evidence/rule-search-2026-11-28/final_cases.json").read_text(encoding="utf-8"))
    by_name = {r["name"][:60]: rid for rid, r in rules.items() if rid.startswith("search-")}
    data = None
    for fin in ev["finalists"]:
        rid = by_name.get(fin["name"][:60])
        if not rid or not fin.get("survives"):
            continue
        if data is None:
            rulelang, data = load_rulelang()  # the search lane's rule language: same IF/THEN as the backtest
        rule = fin["rule"]
        a, b = rule["window"]
        offs = [h["offset_vs_predicted_days"] for h in hits.get(fin["id"], [])]
        if rule["anchor"] == "publication":
            PIN_LEADS[rid] = (offs, "evidence/rule-search-2026-11-28/final_cases.json")  # anchor = the PIN: offset = lead
        timing_used[f"{rid}: backtest hits for the timing"] = len(offs)
        for n in rulelang.select(data, rule):
            p = n["pub"] if rule["anchor"] == "publication" else n["end"]
            if n["pub"] > today or p is None:
                continue
            lo, hi = p + a * DAY, p + b * DAY
            if rule["anchor"] == "contract_end" and lo < n["pub"] + 30 * DAY:
                lo = n["pub"] + 30 * DAY
            if hi < today or lo > hi:
                continue
            counts[f"{rid}: signals with the window still open"] += 1
            if any(lo <= cd <= today for cd, _, _ in rulelang.target_matches(data, rule, n)):
                counts[f"{rid}: call already published"] += 1
                continue
            e = cond_expected(p, offs, today, lo, hi)
            if e is None:
                continue
            n_later = sum(1 for x in offs if p + round(x) * DAY >= today)
            exp = (f"≈ the median of the rule's {n_later} held-out hits (of {len(offs)}) that would still lie ahead, "
                   f"counted from the {'notice' if rule['anchor'] == 'publication' else 'stated contract end'} "
                   "(evidence/rule-search-2026-11-28/final_cases.json).")
            kind = rule["signal"]["kind"]
            if kind == "award":
                sig = Signal(date=n["pub"].isoformat(), source_type="ted_award_notice", source_url=url(n["pubno"]),
                             title=f"Award notice {n['pubno']}: contract ends {fmt_d(n['end'])}")
                basis = (f"Award notice {n['pubno']}, public {fmt_d(n['pub'])}, open procedure, total value EUR "
                         f"{n['value']:,.0f}, states the contract ends {fmt_d(n['end'])}.").replace(",", " ")
            else:
                sig = Signal(date=n["pub"].isoformat(), source_type="ted_prior_information", source_url=url(n["pubno"]),
                             title=f"Prior information notice {n['pubno']} (CPV {n['main']})")
                basis = f"Prior information notice {n['pubno']}, public {fmt_d(n['pub'])}, CPV {n['main']}."
            add(rid, n["pubno"], n["buyers"], n["buyer_name"], n["title"], sig, basis, n["pub"], e, lo, hi,
                n.get("value"), n["st"], kind="pin" if kind == "pin" else "award", exp=exp, cpvs=n["cpvs"])


def fitout_flags(today, rules, live, add, counts, timing_used, url, stems):
    fo, rows = load_fitout()  # rule lane's fit-out definitions
    own = collections.Counter(b for r in rows for b in r["buyers"])
    fit_by = collections.defaultdict(list)
    for r in rows:
        if fo.fit_kind(r["cpv"]):
            for b in r["buyers"]:
                fit_by[b].append(r["date"])
    ev = json.loads((ROOT / "evidence/backtest-fitout-2026-11-28/cases.json").read_text(encoding="utf-8"))
    offs = {"fitout-small-buyer": [c["signal_lead_days"] for c in ev if c.get("small_buyer")],
            "fitout-new-building": [c["signal_lead_days"] for c in ev]}
    timing_used.update({f"{k}: evidence cases for the timing": len(v) for k, v in offs.items()})
    cand = sorted((r for r in rows if any(c.startswith(fo.PUBLIC_BUILDING) for c in r["cpv"])), key=lambda r: r["date"])
    last = {}
    for r in cand:
        if r["buyers"] in last and (r["date"] - last[r["buyers"]]).days <= fo.MERGE_DAYS:
            continue
        last[r["buyers"]] = r["date"]
        x = r["date"]
        lo, hi = x + fo.A * DAY, x + fo.B * DAY
        if x > today or hi < today:
            continue
        counts["fitout: public building calls with the window still open"] += 1
        if any(lo <= dd <= today for b in r["buyers"] for dd in fit_by.get(b, [])):
            counts["fitout: fit-out call already published"] += 1
            continue
        small = max(own[b] for b in r["buyers"]) < fo.SMALL_BUYER
        rid = "fitout-small-buyer" if small else "fitout-new-building"
        e = cond_expected(x, offs[rid], today, lo, hi)
        if e is None:
            continue
        sig = Signal(date=x.isoformat(), source_type="ted_call_or_cancellation", source_url=url(r["pubno"]),
                     title=f"Call for tenders {r['pubno']}: building construction (CPV {', '.join(sorted(set(r['cpv']))[:3])})")
        basis = (f"Call for tenders {r['pubno']}, public {fmt_d(x)}, builds a public building"
                 + (f" (buyer has {max(own[b] for b in r['buyers'])} own TED calls 2021-26)" if small else "") + ".")
        add(rid, r["pubno"], r["buyers"], r["buyer_name"], f"Fit-out for: {r['title']}", sig, basis, x, e, lo, hi,
            None, stems(r["real_title"] or ""), kind="construction", cpvs=FITOUT_CPV,
            exp=(f"≈ the median lead of the rule's {len(offs[rid])} dated cases still ahead "
                 "(evidence/backtest-fitout-2026-11-28/cases.json)."))


def summary_counts(flags: list[dict], today: dt.date, only=None, tier=None) -> dict:
    c = collections.Counter()
    for f in flags:
        if only is not None and f["rule_id"] not in only:
            continue
        if tier is not None and f["tier"] != tier:
            continue
        e = dt.date.fromisoformat(f["expected_date"])
        c["all"] += 1
        c[f"rule {f['rule_id']}"] += 1
        c[f"tier {f['tier']}"] += 1
        if e <= today + 90 * DAY:
            c["expected within 90 d"] += 1
        if e <= today + 365 * DAY:
            c["expected within 365 d"] += 1
        nxt = next((p for p in f["playbook"] if p["due"] >= today.isoformat()), None)
        if nxt and nxt["due"] <= (today + 14 * DAY).isoformat():
            c["next step due within 14 d"] += 1
    return dict(sorted(c.items()))


def step_counts(flags: list[dict], today: dt.date) -> dict:
    """Finding 7: per tier, flags with at least one passed step (computed date before today), flags with no step ahead,
    flags whose next step falls today. Steps are never moved to today."""
    out = {}
    for t in ("proven", "watch"):
        fs = [f for f in flags if f["tier"] == t]
        st = [step_state(f, today) for f in fs]
        out[t] = {"flags": len(fs), "with_passed_steps": sum(1 for s in st if s["n_passed_steps"]),
                  "passed_steps": sum(s["n_passed_steps"] for s in st),
                  "no_step_ahead": sum(1 for s in st if s["next_step"] is None),
                  "next_step_due_today": sum(1 for s in st if s["next_step"] and s["next_step"]["due"] == today.isoformat())}
    out["definition"] = " ".join(step_state.__doc__.split())
    return out


CODE = ["pipeline/flags.py", "pipeline/checks.py", "pipeline/contract.py", "scripts/backtest/engine.py",
        "scripts/backtest/title_retender.py", "scripts/backtest/retender_variants.py", "scripts/backtest/rerun.py",
        "scripts/backtest/fitout.py", "scripts/search/rulelang.py"]
INPUTS = ["data/derived/rules.json", "data/derived/cases.json", "data/ted/probe/can_2023_2025.json",
          "data/ted/probe/can_2026.json", "data/ted/probe/cn_2021_2022.json", "data/ted/probe/cn_2023_2026.json",
          "data/ted/probe/pin_2023_2026.json", "data/viran/notices.parquet",
          "evidence/backtest-retender-variants-2026-11-28/input_can_values.json",
          "evidence/backtest-retender-variants-2026-11-28/input_can_modif.json",
          "evidence/backtest-rerun-2026-11-28/input_can_results.json",
          "evidence/backtest-fitout-2026-11-28/cases.json", "evidence/rule-search-2026-11-28/final_test.json",
          "evidence/rule-search-2026-11-28/final_cases.json", "evidence/inhouse-2026-11-28/forward_list_2027.csv",
          "evidence/inhouse-2026-11-28/forward_veat_flags.csv", "evidence/inhouse-2026-11-28/ted_fulltext_slim.json",
          "evidence/backtest-miner-discontinued-2026-11-28/cases.json", CYCLE_FORWARD, STATED_FILE, STATED_EV] + sorted({p for p, _ in EVID.values()})


def digest(paths: list[str], extra: str = "") -> str:
    """sha256 over every input and code file (path + bytes) and `extra`: the skip-if-unchanged key."""
    import hashlib
    h = hashlib.sha256(extra.encode())
    for rel in sorted(set(paths)):
        fp = ROOT / rel
        h.update(rel.encode())
        h.update(fp.read_bytes() if fp.exists() else b"<missing>")
    return h.hexdigest()


def up_to_date(ev_path: Path, outputs: list[Path], dg: str) -> bool:
    if not ev_path.exists() or not all(o.exists() for o in outputs):
        return False
    try:
        return json.loads(ev_path.read_text(encoding="utf-8")).get("inputs_sha256") == dg
    except ValueError:
        return False


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default=dt.date.today().isoformat())
    ap.add_argument("--force", action="store_true", help="recompute even if no input changed")
    ap.add_argument("--write-slim", action="store_true", help="write the public in-house TED extract and stop")
    args = ap.parse_args()
    if args.write_slim:
        return write_slim()
    today = dt.date.fromisoformat(args.today)
    dg = digest(INPUTS + CODE, f"flags {today}")
    evp = ROOT / f"evidence/flags-{today}.json"
    if not args.force and up_to_date(evp, [DERIVED / "flags.json", DERIVED / "segments.json"], dg):
        print(f"flags.json up to date (inputs unchanged, sha256 {dg[:12]}); --force recomputes")
        return 0
    flags, counts, timing_used = build(today)
    late = [f for f in flags if f["expected_basis"].startswith("Late in window")]
    all_counts = summary_counts(flags, today)
    # The page's widest window is 12 months (brief 6.2); later flags stay counted in evidence, not written.
    horizon = (today + HORIZON_DAYS * DAY).isoformat()
    # In-house flags: expected = the legal or register deadline (up to 31.12.2027), kept whatever the horizon.
    flags = [f for f in flags if f["expected_date"] <= horizon or f["rule_id"].startswith("inhouse")]
    late_ids = {f["flag_id"] for f in late}
    undo = [{**f, "tier": "proven"} if f["flag_id"] in late_ids else f for f in flags]
    pin_proven_before = [f for f in undo if f["rule_id"] in LATE_PIN_RULES and f["tier"] == "proven"]
    late_pin_counts = {
        "definition": " ".join(late_pin.__doc__.split()),
        "pin_rule_proven_flags_before": len(pin_proven_before),
        "moved_to_watch": sum(1 for f in flags if f["flag_id"] in late_ids),
        "moved_by_rule": dict(collections.Counter(f["rule_id"] for f in flags if f["flag_id"] in late_ids)),
        "proven_before": summary_counts(undo, today, tier="proven"),
        "proven_after": summary_counts(flags, today, tier="proven")}
    rules = {r["rule_id"]: r for r in json.loads((DERIVED / "rules.json").read_text(encoding="utf-8"))["rules"]}
    head = sorted(k for k, r in rules.items() if headline_rule(r))
    (DERIVED / "flags.json").write_text(json.dumps({"flags": flags}, ensure_ascii=False, separators=(",", ":")),
                                        encoding="utf-8")
    ev = {"run_at": dt.datetime.now().isoformat(timespec="seconds"), "today": today.isoformat(),
          "command": f".venv/Scripts/python.exe -I pipeline/flags.py --today {today}",
          "inputs": INPUTS, "code": CODE, "inputs_sha256": dg,
          "timing_from_evidence": timing_used, "filter_counts": dict(sorted(counts.items())),
          "forward_flags_all_horizons": all_counts,
          "written_to_flags_json": f"expected_date <= {horizon} (today + {HORIZON_DAYS} d)",
          "forward_flags": summary_counts(flags, today),
          "headline_rules": head,
          "headline_rule_definition": "beats_chance true (lift >= 1.5 and hits > control_max); MAIN, Sat ~13:35",
          "headline_before": summary_counts(flags, today),
          "headline_after": summary_counts(flags, today, only=set(head), tier="proven"),
          "late_pin": late_pin_counts,
          "edge": edge_counts(flags),
          "steps": step_counts(flags, today),
          "default_order": "expected_date, then flag_id (finding 7: not the next step's due date)",
          "crm_demo_candidates": crm_candidates(flags, today)}
    evp.write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"all": ev["forward_flags"], "headline_after": ev["headline_after"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
