"""Build data/derived/lanes/miner.json (the reason-miner lane, taken over by the rule lane on 2026-11-28).

Input: the lane as pipeline/cluster_reasons.py --lane wrote it, frozen at
evidence/backtest-miner-discontinued-2026-11-28/miner_lane_from_cluster_reasons.json (re-copy it there if
cluster_reasons.py is re-run), plus evidence/reasons-clusters.json and the miner-born backtest
(scripts/backtest/miner_discontinued.py).
Changes made here:
  * every miner-* rule gets found_by: "Mined from the documents of N tenders: buyers state this reason in K".
  * miner-rerun is backtested (pre-fixed definition in miner_discontinued.py) and takes its numbers from
    that evidence; its two mis-dated cases (advisory 12:10: 430718-2026 and 310248-2026) are replaced by
    the backtest's correctly dated versions.
  * playbooks use only contract.PLAYBOOK_STEPS; link_reason is plain language; the tender's verified
    quote moves to Tender.quote; "Viran's first sighting" is recomputed with engine.viran_first.
  * judge review (Sat evening): a miner-rerun case's signal must be a cancellation notice (the rule's own
    event). A call as signal is re-dated to the procedure's cancellation notice in Viran's notices, if one was
    public before the re-tender, else the case is dropped. Tender.kind comes from Viran's notice
    (competition -> call, prior_info -> PIN, direct award -> VEAT); a VEAT or other non-call tender is dropped
    from the lane (no lead claim on a direct award). A signal that is itself a Viran PIN / call of the
    need is Viran's own first sighting: viran_earliest_date = the signal date, lead_vs_viran_days = 0.
Run: .venv/Scripts/python.exe -I scripts/backtest/miner_lane.py
"""
import datetime as dt
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "pipeline"))
from contract import PLAYBOOK_STEPS  # noqa: E402
from engine import METHOD_NOTE, core_title, stems, viran_first  # noqa: E402

EV = "evidence/backtest-miner-discontinued-2026-11-28"
SRC = ROOT / EV / "miner_lane_from_cluster_reasons.json"
LANE = ROOT / "data/derived/lanes/miner.json"
CLUSTER_OF = {"miner-reorg-shared-service": "organisational_change", "miner-new-building-fitout": "new_building",
              "miner-rerun": "rerun", "miner-pin-to-call": "earlier_notice", "miner-stated-expiry": "contract_expiry"}
REQ = "Request the current contract, award decision and comparison table"
ALERT = "Set a Hilma alert on this buyer and check its procurement plan"
PINW = "Watch for the market consultation or PIN and register when it opens"
RFI = "Answer the RFI or comment on the draft documents"
REFS = "Line up references and partners"
BID = "Bid / no-bid when the call is published"
PLAYBOOK = {"miner-reorg-shared-service": [ALERT, PINW, RFI, REFS, BID],
            "miner-new-building-fitout": [ALERT, PINW, RFI, REFS, BID],
            "miner-rerun": [ALERT, REQ, REFS, BID],
            "miner-pin-to-call": [PINW, RFI, REFS, BID],
            "miner-stated-expiry": [REQ, ALERT, PINW, BID]}
DROP = {"miner-rerun-ted-fi-430718-2026", "miner-rerun-ted-fi-310248-2026"}  # advisory 12:10: mis-dated signals
KIND_WORDS = {"ted_award_notice": "award notice", "national_notice": "notice", "other_public": "public notice",
              "ted_prior_information": "prior information notice", "ted_call_or_cancellation": "notice"}


def fi(d):
    d = dt.date.fromisoformat(str(d)[:10])
    return f"{d.day}.{d.month}.{d.year}"


def days(n):
    return f"{n} day" if n == 1 else f"{n} days"


def plain_title(t):
    return (core_title(t) or t or "").strip()


def old_quote(reason):
    m = re.search(r'\(verbatim, verified\): "(.*?)"\.', reason or "")
    return m.group(1) if m else None


def reason_text(c, sig_title, quote=None):
    t = c["tender"]
    lead = (dt.date.fromisoformat(t["date"]) - dt.date.fromisoformat(c["signal"]["date"])).days
    kind = KIND_WORDS.get(c["signal"]["source_type"], "notice")
    who = f"Same buyer (Y-tunnus {t['buyer_id']})" if t.get("buyer_id") else "Same organisation"
    s = (f"{who}. The {kind} '{sig_title[:110]}' was public on {fi(c['signal']['date'])}; the tender "
         f"'{plain_title(t['title'])[:110]}' followed on {fi(t['date'])}, {days(lead)} later.")
    if quote:
        s += f' The tender\'s own documents say: "{quote[:220]}"'
    return s


CANCEL_TITLE = re.compile(r"^\s*(keskeytysilmoitus|keskeytetty|keskeytys)", re.I)
_V = {}


def viran():
    """Viran's FI notices by notice_ref and by tender_id (no personal names read)."""
    if not _V:
        import duckdb
        rows = duckdb.connect().execute(
            "select notice_ref, tender_id, notice_type, procedure_type, published_at::date, title, url "
            "from read_parquet(?) where country = ? and notice_ref is not null",
            [(ROOT / "data/viran/notices.parquet").as_posix(), "FI"]).fetchall()
        _V["ref"] = {r[0]: r for r in rows}
        _V["tid"] = {}
        for r in rows:
            _V["tid"].setdefault(r[1], []).append(r)
    return _V


def is_cancel(n):
    return bool(n) and (n[2] == "cancellation" or bool(CANCEL_TITLE.match(n[5] or "")))


def signal_ref(c):
    m = re.search(r"notice ((?:ted|hilma):FI:[^:\s]+):", c["signal"]["title"])
    return m.group(1) if m else None


def tender_kind(c):
    n = viran()["ref"].get(c["tender"]["notice_ref"])
    if not n:
        return "call"  # TED cn-standard snapshot: calls only
    if n[3] == "direct_award":
        return "VEAT"
    return {"competition": "call", "prior_info": "PIN"}.get(n[2], n[2] or "call")


def redate_rerun(c, log):
    """The signal of a miner-rerun case must be a cancellation notice public before the re-tender."""
    v = viran()
    ref = signal_ref(c)
    n = v["ref"].get(ref)
    if is_cancel(n):
        return c
    y = dt.date.fromisoformat(c["tender"]["date"])
    canc = [m for m in v["tid"].get(n[1], []) if is_cancel(m) and m[4] and m[4] < y] if n else []
    if not canc:
        same_day = [m[0] for m in v["tid"].get(n[1], []) if is_cancel(m)] if n else []
        log.append(f"drop {c['case_id']}: signal {ref} is a {n[2] if n else 'notice'}, not a cancellation; "
                   + (f"the cancellation {same_day[0]} is not before the re-tender" if same_day
                      else "no cancellation notice of that procedure in Viran's notices or TED"))
        return None
    m = max(canc, key=lambda m: m[4])
    log.append(f"re-date {c['case_id']}: signal {ref} ({n[2]}) -> cancellation {m[0]} of {m[4]}")
    c["signal"].update({"date": str(m[4]), "source_type": "ted_call_or_cancellation", "source_url": m[6],
                        "title": f"cancellation notice {m[0]}: {m[5]}", "quote": None, "quote_verified": None})
    c["lead_days"] = (y - m[4]).days
    return c


def own_sighting(c):
    """Is the signal itself a notice Viran sees of this need (PIN, market consultation, call)?"""
    if c["rule_id"] == "miner-pin-to-call" or c["signal"]["source_type"] == "ted_prior_information":
        return True
    n = viran()["ref"].get(signal_ref(c) or "")
    return bool(n) and n[2] == "prior_info"


def with_viran(c):
    t = c["tender"]
    x, y = dt.date.fromisoformat(c["signal"]["date"]), dt.date.fromisoformat(t["date"])
    if own_sighting(c):
        c["viran_earliest_date"], c["lead_vs_viran_days"] = str(x), 0
        c["link_reason"] += " The signal is itself a notice in Viran's set, so this case shows no lead over Viran."
        return c
    vf = viran_first(frozenset([t["buyer_id"]]) if t.get("buyer_id") else frozenset(), stems(plain_title(t["title"])), x, y)
    c["viran_earliest_date"] = str(vf["date"]) if vf else str(y)
    c["lead_vs_viran_days"] = ((vf["date"] if vf else y) - x).days
    if vf:
        c["link_reason"] += f" Viran's first sighting: a {vf['kind']} on {fi(vf['date'])}."
    return c


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    src = json.loads(SRC.read_text(encoding="utf-8"))
    clusters = json.loads((ROOT / "evidence/reasons-clusters.json").read_text(encoding="utf-8"))
    k_of = {c["cluster"]: c["tenders"] for c in clusters["clusters"]}
    n_mined = clusters["tenders_mined"]
    res = json.loads((ROOT / EV / "results.json").read_text(encoding="utf-8"))
    row = next(r for r in res["rows"] if r["id"] == res["primary"])
    alt = {r["id"]: r for r in res["rows"]}
    ev_cases = json.loads((ROOT / EV / "cases.json").read_text(encoding="utf-8"))

    cases, log = [], []
    for c in src["cases"]:
        if c["case_id"] in DROP:
            continue
        c = json.loads(json.dumps(c))
        if c["rule_id"] == "miner-rerun" and not (c := redate_rerun(c, log)):
            continue
        c["tender"]["kind"] = tender_kind(c)
        if c["tender"]["kind"] != "call":
            log.append(f"drop {c['case_id']}: tender {c['tender']['notice_ref']} is a {c['tender']['kind']}, not a call")
            continue
        q = old_quote(c["link_reason"])
        if q and not c["tender"].get("quote"):
            c["tender"]["quote"], c["tender"]["quote_verified"] = q, True
        sig_title = c["signal"].get("quote") or c["signal"]["title"]
        sig_title = re.sub(r"^(competition|award|prior_info|cancellation) notice [^:]+: ", "", sig_title)
        c["link_reason"] = reason_text(c, plain_title(sig_title), c["tender"].get("quote"))
        cases.append(with_viran(c))

    # backtest hits of the miner-born re-run rule: one per buyer, quoted ones and longer leads first
    hits = [c for c in ev_cases if c["kind"] == "backtest hit"]
    hits.sort(key=lambda c: (not c["tender"].get("quote"), c["signal_lead_days"] < 14, -c["signal_lead_days"]))
    picked, buyers = [], set()
    for h in hits:
        b = h["buyer_id"][0]
        if b in buyers:
            continue
        buyers.add(b)
        picked.append(h)
        if len(picked) == 6:
            break
    new_ids = []
    for h in picked:
        tn = h["tender"]["notice"]
        ref = tn if ":" in tn else f"ted:FI:{tn}"
        cid = f"miner-rerun-{h['signal']['notice']}-{tn}".replace(":", "-").replace("_", "-").lower()
        c = {"case_id": cid, "rule_id": "miner-rerun",
             "signal": {"date": h["signal"]["published"], "source_type": "ted_call_or_cancellation",
                        "source_url": h["signal"]["url"], "title": f"Cancellation notice: '{plain_title(h['signal']['title'])[:120]}'",
                        "quote": None, "quote_verified": None},
             "tender": {"date": h["tender"]["published"], "notice_ref": ref, "url": h["tender"]["url"],
                        "title": h["tender"]["title"], "buyer": "", "buyer_id": b if (b := h["buyer_id"][0]) else None,
                        "value_eur": None, "kind": "call", "quote": h["tender"].get("quote"),
                        "quote_verified": True if h["tender"].get("quote") else None},
             "lead_days": h["signal_lead_days"], "evidence_path": f"{EV}/cases.json"}
        c["link_reason"] = ("Same buyer (Y-tunnus %s). The buyer published a cancellation notice for '%s' on %s; a call "
                            "with the same or a similar title followed on %s, %s later."
                            % (b, plain_title(h["signal"]["title"])[:110], fi(c["signal"]["date"]), fi(c["tender"]["date"]),
                               days(c["lead_days"])))
        if c["tender"]["quote"]:
            c["link_reason"] += f' The new call\'s documents say: "{c["tender"]["quote"][:220]}"'
        c["tender"]["kind"] = tender_kind(c)
        if c["tender"]["kind"] != "call":
            log.append(f"drop {cid}: tender {ref} is a {c['tender']['kind']}, not a call")
            continue
        cases.append(with_viran(c))
        new_ids.append(cid)
    # buyer (organisation) names for the new cases from Viran's notices; no persons
    import duckdb
    names = dict(duckdb.connect().execute(
        "select buyer_id, any_value(buyer_name) from read_parquet(?) where country = ? and buyer_id is not null group by 1",
        [(ROOT / "data/viran/notices.parquet").as_posix(), "FI"]).fetchall())
    for c in cases:
        if not c["tender"].get("buyer"):
            c["tender"]["buyer"] = names.get(c["tender"]["buyer_id"]) or f"Y-tunnus {c['tender']['buyer_id']}"

    rules = []
    for r in src["rules"]:
        r = json.loads(json.dumps(r))
        cl = CLUSTER_OF.get(r["rule_id"])
        r["found_by"] = (f"Mined from the documents of {n_mined} tenders (reason miner, evidence/reasons-clusters.json): "
                         f"buyers state this reason in {k_of.get(cl, 0)} of {n_mined} mined tenders (cluster '{cl}').")
        r["playbook"] = PLAYBOOK[r["rule_id"]]
        assert all(s in PLAYBOOK_STEPS for s in r["playbook"]), r["rule_id"]
        r["case_ids"] = [c["case_id"] for c in cases if c["rule_id"] == r["rule_id"]]
        if r["rule_id"] == "miner-rerun":
            lift = round(row["hits"] / row["control_mean"], 4)
            r.update({
                "name": "Cancellation notice -> re-tender of the same need",
                "upstream_source": "Cancellation (keskeytys) notices on Hilma and TED, as collected in Viran's notices",
                "logic": ("IF buyer B publishes a cancellation notice (or a notice titled 'Keskeytysilmoitus' / "
                          "'Keskeytetty') THEN expect a call for tenders from B (same Y-tunnus, another procedure) with a "
                          "similar title (title-stem Jaccard >= 0.5) WITHIN 183 days"),
                "status": "backtested" if lift >= 1.10 and row["hits"] >= 10 else "candidate",
                "backtest": {
                    "population": ("Finnish cancellation / discontinuation notices in Viran's notices.parquet "
                                   "(Hilma and TED), one per procedure, published 2023-10-01..2026-05-28 so the whole "
                                   "window is observable; targets: Viran's Finnish calls of other procedures and the "
                                   "TED call snapshot. Definition fixed before the run (scripts/backtest/miner_discontinued.py)."),
                    "n": row["n"], "hits": row["hits"], "control_mean": row["control_mean"], "lift": lift,
                    "window": row["window"], "median_lead_days": row["median_lead_days"],
                    "evidence_path": f"{EV}/results.json",
                    "base_rate": (f"{100*row['hit_rate']:.1f} % vs {100*row['control_rate']:.1f} % at a random date "
                                  f"(draws >= hits {row['draws_ge_hits']}/{row['control_draws_n']}); TED calls only: "
                                  f"{alt['183d/TED only']['hits']}/{alt['183d/TED only']['n']} vs "
                                  f"{alt['183d/TED only']['control_mean']}; within 60 d: {alt['60d/TED + Viran']['hits']}/"
                                  f"{alt['60d/TED + Viran']['n']} vs {alt['60d/TED + Viran']['control_mean']}"),
                    "control_max": row["control_max"], "control_draws": row["control_draws"]},
                "found_by": (f"Mined from the documents of {n_mined} tenders: buyers state that the previous procedure "
                             f"was discontinued or failed in {k_of.get('rerun', 0)} of {n_mined} mined tenders (cluster "
                             f"'rerun', evidence/reasons-clusters.json); turned into this rule and backtested on "
                             f"cancellation notices with a random-date control (1000 draws). {METHOD_NOTE}"),
            })
            r["beats_chance"] = bool(lift >= 1.5 and row["hits"] > row["control_max"]) if r["status"] == "backtested" else None
        rules.append(r)
    lane = {k: v for k, v in src.items() if k not in ("rules", "cases")}
    lane.update({"rules": rules, "cases": cases})
    LANE.write_text(json.dumps(lane, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {LANE.relative_to(ROOT)}: {len(rules)} rules, {len(cases)} cases")
    for x in log:
        print("  " + x)
    for r in rules:
        b = r.get("backtest") or {}
        print(f"  {r['rule_id']:<28} {r['status']:<10} {b.get('hits')}/{b.get('n')} vs {b.get('control_mean')} "
              f"beats {r.get('beats_chance')} | {r['found_by'][:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
