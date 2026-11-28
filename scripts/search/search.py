"""Automated rule search: an LLM proposes explicit rules, the TED backtest on TRAIN scores them, the best
are fed back; the finalists are scored ONCE on the held-out TEST split.

  language   scripts/search/rulelang.py (IF <TED notice filter> THEN <same buyer's later call> WITHIN <days>)
  proposer   anthropic/claude-sonnet-5.5 via OpenRouter (pipeline/common.py openrouter_json), 8 rules/round
  reward     TRAIN = signals published 2023-2024; lift = hits / mean hits of 20 seeded random-date controls
  eligible   n >= 30, hits > control_max (all 20 draws), median lead >= 60 days (a supplier needs time)
  score      conservative lift = (hits - sqrt(hits)) / control_mean (one Poisson sigma off the hits)
  final      top <= 5 eligible rules (near-duplicates by signal overlap > 0.5 removed; at most 2 per signal
             kind, a cut fixed after the train rounds and before any test run) scored once on
             TEST = signals published 2025-2026. Survive: test lift > 1.3 and test hits > test control_max.
  budget     $2.00 for the lane; every call logged in evidence/rule-search-2026-11-28/cost.json

All thresholds above were fixed before the first round. Reference rules (already built by the rule lane)
are scored too, shown to the proposer as the bar to beat, and never become finalists.

Run:  .venv/Scripts/python.exe -I scripts/search/search.py --rounds 6      (search on TRAIN; resumable)
      .venv/Scripts/python.exe -I scripts/search/search.py --final         (test once, write lane file)
      .venv/Scripts/python.exe -I scripts/search/search.py --check         (recompute every stored number)
      .venv/Scripts/python.exe -I scripts/search/search.py --lane          (rebuild the lane file from final_test.json)
      .venv/Scripts/python.exe -I scripts/search/search.py --rescore       (measurement fix, run once 2026-11-28 ~13:30)
      .venv/Scripts/python.exe -I scripts/search/search.py --rescore-matcher  (title matcher fix, run once 2026-11-28 evening)

--rescore (advisory 12:19 and 11:55): the engine's control was fixed (contract-end rules: the whole window must
lie after the award for rule and control; 1000 seeded draws instead of 20) and "viran first" now also looks at
calls, market consultations and Viran's notices. This recomputes the stored train rows and the SAME finalists'
held-out test rows with the fixed engine. It is a measurement fix, not tuning: no rule is changed, re-selected
or added; the numbers before the fix are kept next to the new ones (train_before_fix, test_before_fix).

--rescore-matcher (judge review, Sat evening: 623279 -> 777182 matched on a shared project code only): the title
matcher (scripts/backtest/title_retender.py stems/jacc) ignores codes and IDs and needs >= 2 shared content stems.
Same finalists, same rules; the numbers before are kept as train_before_matcher_fix / test_before_matcher_fix.
Cases: a PIN signal is Viran's own first sighting, so viran_earliest_date = the PIN date and lead_vs_viran_days = 0.
"""
import argparse
import collections
import datetime as dt
import json
import math
import pathlib
import re
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rulelang as L  # noqa: E402

ROOT = L.ROOT
sys.path.insert(0, str(ROOT / "pipeline"))
from common import openrouter_json  # noqa: E402
from contract import PLAYBOOK_STEPS  # noqa: E402
from engine import METHOD_NOTE, case_record, url  # noqa: E402

EV = ROOT / "evidence/rule-search-2026-11-28"
TRIED = EV / "rules_tried.json"
COST = EV / "cost.json"
FINAL = EV / "final_test.json"
LANE = ROOT / "data/derived/lanes/search.json"
MODEL = "anthropic/claude-sonnet-5.5"
CAP_USD = 2.00
NEXT_CALL_RESERVE = 0.15   # stop if the ledger plus this reserve would pass the cap
MIN_N, MIN_LEAD, TOP_K = 30, 60, 5
MAX_PER_KIND = 2  # set after the 8 train rounds, BEFORE any test run: the search converged on PIN slices
SURVIVE_LIFT = 1.3
FEED_TOP = 6

REFERENCE = [  # the rule lane's rules, in this language (numbers here are recomputed, not copied)
    {"name": "REF pin-to-cn (Viran's own yardstick)", "signal": {"kind": "pin"}, "anchor": "publication",
     "window": [1, 365], "target": {"title_sim_min": 0.5}},
    {"name": "REF rerun-failed (lot closed, no winner)", "signal": {"kind": "award", "outcome": "failed",
     "procedure_type": ["open", "restricted", "neg-w-call", "comp-dial"]}, "anchor": "publication",
     "window": [1, 365], "target": {"title_sim_min": 0.5}},
    {"name": "REF retender-1m (EUR 1M+ contract ends)", "signal": {"kind": "award", "value_min_eur": 1000000},
     "anchor": "contract_end", "window": [-270, 90], "target": {"title_sim_min": 0.5}},
    {"name": "REF retender-title (any contract ends)", "signal": {"kind": "award"}, "anchor": "contract_end",
     "window": [-270, 90], "target": {"title_sim_min": 0.5}},
    {"name": "REF fit-out after building works call", "signal": {"kind": "cn", "cpv_prefix": ["4521"]},
     "anchor": "publication", "window": [182, 365], "target": {"cpv_prefix": ["391", "331", "3231", "3832", "3931", "302"]}},
]


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def jload(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def jsave(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def slim(row):
    return {k: row.get(k) for k in ("n", "hits", "control_mean", "control_min", "control_max", "control_draws",
                                    "control_draws_n", "draws_ge_hits", "lift", "hit_rate", "control_rate",
                                    "median_lead_days", "lead_iqr")}


def score(r):
    t = r.get("train") or {}
    if not t or t.get("n", 0) < MIN_N or not t.get("control_mean"):
        return None
    if t["hits"] <= t["control_max"] or (t["median_lead_days"] or 0) < MIN_LEAD:
        return None
    return round((t["hits"] - math.sqrt(t["hits"])) / t["control_mean"], 4)


def why_not(r):
    t = r.get("train") or {}
    if r.get("errors"):
        return "invalid: " + "; ".join(r["errors"])
    if t.get("n", 0) < MIN_N:
        return f"n={t.get('n', 0)} < {MIN_N}"
    if t["hits"] <= (t["control_max"] or 0):
        return f"hits {t['hits']} <= control_max {t['control_max']}"
    if (t["median_lead_days"] or 0) < MIN_LEAD:
        return f"median lead {t['median_lead_days']} d < {MIN_LEAD}"
    return ""


def evaluate_train(data, rec):
    errs = L.validate(rec["rule"])
    if errs:
        rec["errors"] = errs
        return rec
    rec["sentence"] = L.sentence(rec["rule"])
    row, hits, sigs = L.run_rule(data, rec["rule"], "train")
    rec["train"] = slim(row)
    rec["train_signals"] = sorted(s["pubno"] for s in sigs)
    rec["score"] = score(rec)
    rec["why_not_eligible"] = why_not(rec)
    return rec


# ---------- proposer ----------

def facts(data):
    st = data.stats()
    cpv = {k: collections.Counter(n["main"][:2] for n in data.notices[k] if n["main"]).most_common(20)
           for k in ("award", "cn")}
    bk = collections.Counter(n["bkind"] for n in data.notices["award"])
    fails = collections.Counter(x for n in data.notices["award"] if n["failed"] for x in n["reasons"])
    return {"notices_by_kind": st, "top_cpv_divisions_main": cpv, "award_buyer_kinds": dict(bk),
            "award_failed_reason_codes": dict(fails),
            "award_with_value": sum(n["value"] is not None for n in data.notices["award"]),
            "award_with_tenders_count": sum(n["tenders"] is not None for n in data.notices["award"]),
            "award_with_contract_end": sum(bool(n["end"]) for n in data.notices["award"]),
            "cn_with_contract_end": sum(bool(n["end"]) for n in data.notices["cn"])}


SYSTEM = """You are a public-procurement analyst designing explicit, human-readable trigger rules that let a
supplier see a Finnish public purchase coming BEFORE the call for tenders is published. Each rule must be
executable in the JSON rule language below and readable by a judge as one IF ... THEN ... WITHIN sentence.
You reply with one JSON object only."""


def prompt(data, tried, round_no, batch):
    lang = L.__doc__.split("HIT ")[0]
    clusters = (ROOT / "evidence/reasons-clusters.txt").read_text(encoding="utf-8").splitlines()
    clusters = [ln for ln in clusters if re.match(r"^\d+\s", ln)]
    board = sorted([r for r in tried if r.get("train")], key=lambda r: -(r.get("score") or -1))
    lines = []
    for r in board:
        t = r["train"]
        lines.append(f"- [{r['id']}] {r['rule']['name']} | n={t['n']} hits={t['hits']} control={t['control_mean']} "
                     f"(max {t['control_max']}) lift={t['lift']} lead={t['median_lead_days']} score={r.get('score')}"
                     + (f" | not eligible: {r['why_not_eligible']}" if r.get("why_not_eligible") else ""))
    bad = [f"- {r['rule'].get('name')}: {'; '.join(r['errors'])}" for r in tried if r.get("errors")]
    top = [dict(id=r["id"], rule=r["rule"]) for r in board if r.get("score") and not r["id"].startswith("ref")][:FEED_TOP]
    return f"""RULE LANGUAGE (Python executes it exactly):
{lang}
DATA (TED API snapshots, buyers in Finland; CN observation 2023-10-01..2026-11-27):
{json.dumps(facts(data), ensure_ascii=False)}
Titles are Finnish/Swedish/English; eForms titles look like "Finland – <CPV text in English> – <buyer's own title>",
so title keywords can be English CPV words or Finnish stems (e.g. 'koulu', 'päiväkoti', 'kalust', 'peruskorja',
'uudisrakennus', 'järjestelmä', 'kuljetu', 'siivou', 'ruokapalvel', 'leasing', 'ylläpito', 'tietojärjestelm').
Value, tenders received, outcome and procedure type exist only for award notices. Modification notices are few (443).

WHAT BUYERS SAY TRIGGERS A PURCHASE (an LLM read 861 tender documents; cluster, count, where it is public):
{chr(10).join(clusters)}

REWARD: the backtest on TRAIN signals (published 2023-2024). lift = hits / hits of the same signals at random
dates (20 seeded draws). A rule is eligible only with n >= {MIN_N}, hits > the highest control draw, and
median lead (signal -> call) >= {MIN_LEAD} days. score = (hits - sqrt(hits)) / control_mean. A held-out
2025-2026 test decides at the end, so prefer rules that make procurement sense over lucky narrow filters.
Rules whose name starts with REF are already known (built by hand); beat them with NEW angles, do not copy them.
Windows must end <= 365 days (longer windows leave nothing to test). Target conditions match the buyer's
later call (another procedure); title_sim_min needs eForms titles (2023-10 onwards).

SCOREBOARD so far (round {round_no}; best first):
{chr(10).join(lines) or '(empty)'}
{('INVALID earlier proposals:' + chr(10) + chr(10).join(bad[-10:])) if bad else ''}
TOP RULES (full JSON, mutate these):
{json.dumps(top, ensure_ascii=False)}

TASK: propose {batch} NEW rules not on the scoreboard. About half: mutations of the top rules (narrow or widen a
CPV, buyer kind, value band, window, target). About half: new angles from the buyer reasons above (e.g. a
construction call -> fit-out / furniture / IT / kitchen calls; a long contract with renewals; a failed lot with
a specific reason; small buyers; a modification notice; a PIN for one thing predicting a call for another).
Return {{"rules": [{{"name": "<= 60 chars, plain words", "why": "one sentence: the procurement logic",
"trigger_type": one of {json.dumps([t for t in ("contract_expiry", "rerun_after_failed_procedure", "replacement_or_renewal",
"new_building_or_renovation", "funding_decision", "organisational_change", "end_of_life_or_capacity",
"strategy_or_programme", "other")])}, "signal": {{...}}, "anchor": "...", "window": [a, b], "target": {{...}}}}]}}"""


def log_cost(cost, entry):
    cost["calls"].append(entry)
    cost["total_usd"] = round(sum(c.get("cost_usd") or 0 for c in cost["calls"]), 6)
    jsave(COST, cost)


def search(rounds, batch):
    data = L.Data()
    tried = jload(TRIED, [])
    cost = jload(COST, {"cap_usd": CAP_USD, "model": MODEL, "calls": [], "total_usd": 0.0})
    if not any(r["id"].startswith("ref") for r in tried):
        for i, rule in enumerate(REFERENCE):
            tried.append(evaluate_train(data, {"id": f"ref{i}", "round": 0, "origin": "reference (rule lane)",
                                               "rule": rule}))
        jsave(TRIED, tried)
    done = max([r["round"] for r in tried] + [0])
    seen = {L.signature(r["rule"]) for r in tried}
    for rnd in range(done + 1, done + 1 + rounds):
        if cost["total_usd"] + NEXT_CALL_RESERVE > CAP_USD:
            print(f"budget stop: spent ${cost['total_usd']:.4f}, cap ${CAP_USD}")
            break
        user = prompt(data, tried, rnd, batch)
        try:
            out, usage = openrouter_json(SYSTEM, user, model=MODEL, max_tokens=7000)
        except RuntimeError as e:
            log_cost(cost, {"round": rnd, "at": now(), "error": str(e), "cost_usd": 0})
            print("proposer failed:", e)
            break
        log_cost(cost, {"round": rnd, "at": now(), "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"), "cost_usd": usage.get("cost")})
        (EV / "prompts").mkdir(parents=True, exist_ok=True)
        (EV / "prompts" / f"round{rnd}.txt").write_text(SYSTEM + "\n\n" + user, encoding="utf-8")
        jsave(EV / "prompts" / f"round{rnd}_reply.json", out)
        k = 0
        for rule in (out.get("rules") or [])[:batch]:
            if not isinstance(rule, dict):
                continue
            k += 1
            rec = {"id": f"r{rnd}-{k}", "round": rnd, "origin": MODEL, "why": rule.pop("why", None),
                   "trigger_type": rule.pop("trigger_type", None), "rule": rule}
            sig = L.signature(rule)
            if sig in seen:
                rec["errors"] = ["duplicate of an earlier rule"]
            else:
                seen.add(sig)
                evaluate_train(data, rec)
            tried.append(rec)
            t = rec.get("train")
            print(f"  {rec['id']:<6} {rule.get('name', '')[:55]:<55} "
                  + (f"n={t['n']:>5} hits={t['hits']:>4} ctrl={t['control_mean']:>7} max={t['control_max']} "
                     f"lift={t['lift']} lead={t['median_lead_days']} score={rec.get('score')}" if t else
                     "; ".join(rec.get("errors", []))))
        jsave(TRIED, tried)
        best = max((r for r in tried if r.get("score") and not r["id"].startswith("ref")),
                   key=lambda r: r["score"], default=None)
        print(f"round {rnd}: {k} proposed; spent ${cost['total_usd']:.4f}; best so far "
              f"{best['id'] + ' ' + best['rule']['name'] + ' score ' + str(best['score']) if best else '-'}")
    write_summary(tried, cost, jload(FINAL, None))


# ---------- final held-out test ----------

def finalists(tried):
    pool = sorted([r for r in tried if r.get("score") and not r["id"].startswith("ref")], key=lambda r: -r["score"])
    keep = []
    for r in pool:
        a = set(r["train_signals"])
        if any(len(a & set(k["train_signals"])) / len(a | set(k["train_signals"])) > 0.5 for k in keep):
            continue  # near-duplicate of a better finalist (mostly the same signals)
        if sum(k["rule"]["signal"]["kind"] == r["rule"]["signal"]["kind"] for k in keep) >= MAX_PER_KIND:
            continue  # diversity: at most MAX_PER_KIND finalists per signal kind
        keep.append(r)
        if len(keep) == TOP_K:
            break
    return keep


def test_rows(data, fins):
    rows, hits_by = [], {}
    for r in fins:
        row, hits, _ = L.run_rule(data, r["rule"], "test")
        rows.append({"id": r["id"], "name": r["rule"]["name"], "sentence": r["sentence"], "rule": r["rule"],
                     "train": {k: r["train"][k] for k in ("n", "hits", "control_mean", "control_max", "lift",
                                                           "median_lead_days")},
                     "train_score": r["score"], "test": slim(row),
                     "survives": bool(row["lift"] and row["lift"] > SURVIVE_LIFT and row["hits"] > row["control_max"])})
        hits_by[r["id"]] = hits
    return rows, hits_by


def final():
    tried = jload(TRIED, [])
    if FINAL.exists():
        print(f"{FINAL.relative_to(ROOT)} exists: the held-out test runs once. Use --check to recompute it.")
        return 1
    data = L.Data()
    fins = finalists(tried)
    rows, hits_by = test_rows(data, fins)
    n_tried = sum(1 for r in tried if not r["id"].startswith("ref"))
    res = {"run_at": now(), "rules_tried": n_tried, "rules_valid": sum(1 for r in tried if r.get("train") and not r["id"].startswith("ref")),
           "rules_eligible_on_train": sum(1 for r in tried if r.get("score") and not r["id"].startswith("ref")),
           "reference_rules": len(REFERENCE), "finalists": rows,
           "survive_if": f"test lift > {SURVIVE_LIFT} and test hits > test control_max (20 draws)"}
    cases = {}
    for row in rows:
        cs = []
        for s, h in hits_by[row["id"]]:
            cs.append(case_record(s, h, rule=row["id"], signal_kind=row["rule"]["signal"]["kind"]))
        cs.sort(key=lambda c: (c["signal_lead_days"] < 90, -c["title_similarity"], -c["signal_lead_days"]))
        cases[row["id"]] = cs
    res["cases_file"] = "evidence/rule-search-2026-11-28/final_cases.json"
    jsave(FINAL, res)
    jsave(EV / "final_cases.json", cases)
    write_lane(tried, res, cases)
    write_summary(tried, jload(COST, {}), res)
    for row in rows:
        t, s = row["train"], row["test"]
        print(f"{row['id']:<6} {row['name'][:50]:<50} train {t['hits']}/{t['n']} lift {t['lift']} | test {s['hits']}/{s['n']} "
              f"ctrl {s['control_mean']} max {s['control_max']} lift {s['lift']} -> {'SURVIVES' if row['survives'] else 'fails'}")
    return 0


SOURCE = {"award": "ted_award_notice", "pin": "ted_prior_information", "cn": "ted_call_or_cancellation",
          "modification": "other_public"}
UPSTREAM = {"award": "TED award notices (eForms can-standard) of Finnish buyers: lot results, values, contract end",
            "pin": "TED prior information notices (PIN) of Finnish buyers",
            "cn": "TED calls for tenders (cn-standard) of Finnish buyers",
            "modification": "TED contract modification notices (can-modif) of Finnish buyers"}


def playbook(rule):
    steps = ["Set a Hilma alert on this buyer and check its procurement plan"]
    if rule["signal"]["kind"] in ("award", "modification"):
        steps.insert(0, "Request the current contract, award decision and comparison table")
    steps += ["Watch for the market consultation or PIN and register when it opens",
              "Answer the RFI or comment on the draft documents", "Line up references and partners",
              "Bid / no-bid when the call is published"]
    assert all(s in PLAYBOOK_STEPS for s in steps)
    return steps


def slug(s, cap=36):
    out = ""
    for w in re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-").split("-"):
        if len(out) + len(w) + 1 > cap:
            break
        out = f"{out}-{w}" if out else w
    return out


def _fi(d):
    return f"{d.day}.{d.month}.{d.year}"


def plain_link(c, rule, x, y):
    """Finding 11: plain language, no internal rule ids or 'anchor' words."""
    who = f"Same buyer (Y-tunnus {', '.join(c['buyer_id'])})" if c["buyer_id"] else "Same buyer"
    s, t = c["signal"]["title"], c["tender"]["title"]
    titles = f"same title '{t}'" if c["title_similarity"] >= 0.999 else f"similar title: '{s}' and later '{t}'"
    n = (y - x).days
    what = {"pin": "prior information notice", "award": "award notice", "cn": "call for tenders",
            "modification": "contract modification notice"}[rule["signal"]["kind"]]
    end = f" The award notice stated the contract ends {_fi(dt.date.fromisoformat(c['predicted_end']))}." \
        if c.get("predicted_end") else ""
    return (f"{who}, {titles}. The {what} was public on {_fi(x)}; the call came on {_fi(y)}, "
            f"{n} day{'s' if n != 1 else ''} later.{end} This case is from the held-out years 2025-26.")


def write_lane(tried, res, cases):
    n_tried = res["rules_tried"]
    found_by = f"Found by automated rule search ({n_tried} rules tried, held-out 2025-26). {METHOD_NOTE}"
    rules, out_cases, used = [], [], set()
    for row in res["finalists"]:
        if not row["survives"]:
            continue
        rec = next(r for r in tried if r["id"] == row["id"])
        rid = "search-" + slug(row["name"])
        s, rule = row["test"], row["rule"]
        picked, buyers = [], set()
        for c in cases[row["id"]]:
            b = c["buyer_id"][0] if c["buyer_id"] else None
            if b in buyers or c["signal"]["published"] >= c["tender"]["published"]:
                continue
            buyers.add(b)
            picked.append(c)
            if len(picked) == 3:
                break
        cids = []
        for c in picked:
            cid = f"{rid}-{c['signal']['notice']}-{c['tender']['notice']}"
            if cid in used:
                continue
            used.add(cid)
            cids.append(cid)
            x, y = dt.date.fromisoformat(c["signal"]["published"]), dt.date.fromisoformat(c["tender"]["published"])
            # a PIN or call signal is itself a notice Viran sees: no lead over Viran (judge review)
            ve = x if rule["signal"]["kind"] in ("pin", "cn") else dt.date.fromisoformat(c["viran_earliest"])
            names = c["buyer"] or [""]
            out_cases.append({
                "case_id": cid, "rule_id": rid,
                "signal": {"date": str(x), "source_type": SOURCE[rule["signal"]["kind"]], "source_url": c["signal"]["url"],
                           "title": f"{L.KIND_WORDS[rule['signal']['kind']].replace('a TED ', 'TED ')}: '{c['signal']['title'][:120]}'",
                           "quote": None, "quote_verified": None},
                "tender": {"date": str(y), "notice_ref": f"ted:{c['tender']['notice']}", "url": c["tender"]["url"],
                           "title": c["tender"]["title"], "buyer": names[0] if isinstance(names, list) else names,
                           "buyer_id": c["buyer_id"][0] if c["buyer_id"] else None, "value_eur": None,
                           "kind": "call"},
                "lead_days": (y - x).days, "viran_earliest_date": str(ve), "lead_vs_viran_days": (ve - x).days,
                "link_reason": plain_link(c, rule, x, y),
                "evidence_path": "evidence/rule-search-2026-11-28/final_cases.json"})
        lift = round(s["hits"] / s["control_mean"], 4)
        a, b = rule["window"]
        rules.append({
            "rule_id": rid, "name": row["name"][:60], "trigger_type": rec.get("trigger_type") or "other",
            "upstream_source": UPSTREAM[rule["signal"]["kind"]], "logic": row["sentence"], "status": "backtested",
            "backtest": {"population": (f"Held-out TEST: FI TED {rule['signal']['kind']} notices published 2025-2026 "
                                        f"matching the IF part, whose window is observable (CN data to 2026-11-27). "
                                        f"Selected on TRAIN 2023-24 (n={row['train']['n']}, lift {row['train']['lift']}) "
                                        f"out of {n_tried} proposed rules; scored on TEST once."),
                         "n": s["n"], "hits": s["hits"], "control_mean": s["control_mean"], "lift": lift,
                         "window": f"{a:+d}/{b:+d} days from the {'notice' if rule['anchor'] == 'publication' else 'stated contract end'}",
                         "median_lead_days": s["median_lead_days"], "evidence_path": "evidence/rule-search-2026-11-28/final_test.json",
                         "base_rate": (f"{100 * s['control_rate']:.1f} % of the same signals hit at a random date "
                                       f"({s.get('control_draws_n') or 20} seeded draws; {s.get('draws_ge_hits')} reached the hits)"),
                         "control_max": s["control_max"], "control_draws": s.get("control_draws")},
            "playbook": playbook(rule), "case_ids": cids, "found_by": found_by,
            "beats_chance": bool(lift >= 1.5 and s["hits"] > s["control_max"])})
    jsave(LANE, {"rules": rules, "cases": out_cases})
    print(f"wrote {LANE.relative_to(ROOT)}: {len(rules)} rules, {len(out_cases)} cases")


# ---------- evidence summary ----------

def write_summary(tried, cost, res):
    lines = [f"written {now()} by .venv/Scripts/python.exe -I scripts/search/search.py",
             "Automated rule search. Language: scripts/search/rulelang.py. Inputs: " + ", ".join(L.INPUTS),
             f"TRAIN = signals published 2023-2024; TEST = 2025-2026 (scored once, for <= {TOP_K} finalists).",
             f"Eligible on train: n >= {MIN_N}, hits > control_max, median lead >= {MIN_LEAD} d. "
             f"Score = (hits - sqrt(hits)) / control_mean. Survive: test lift > {SURVIVE_LIFT} and test hits > test control_max.",
             f"Proposer {MODEL}; spent ${(cost or {}).get('total_usd', 0):.4f} of ${CAP_USD:.2f} "
             f"in {len((cost or {}).get('calls', []))} calls (evidence/rule-search-2026-11-28/cost.json).", ""]
    prop = [r for r in tried if not r["id"].startswith("ref")]
    lines.append(f"rules proposed: {len(prop)}; executable: {sum(1 for r in prop if r.get('train'))}; "
                 f"eligible on train: {sum(1 for r in prop if r.get('score'))}; reference rules: {len(REFERENCE)}")
    lines.append("")
    lines.append("ALL RULES (train numbers; sorted by round)")
    for r in tried:
        t = r.get("train")
        if t:
            lines.append(f"{r['id']:<6} n={t['n']:>5} hits={t['hits']:>4} = {100 * (t['hit_rate'] or 0):5.1f}%  control "
                         f"{t['control_mean']:>7} = {100 * (t['control_rate'] or 0):5.1f}% [{t.get('control_min', min(t['control_draws'] or [0]))}-"
                         f"{t['control_max']}]  lift {t['lift']}  lead {t['median_lead_days']}  score {r.get('score')}"
                         f"{'  (' + r['why_not_eligible'] + ')' if r.get('why_not_eligible') else ''}")
            lines.append(f"       {r['rule']['name']}: {r['sentence']}")
        else:
            lines.append(f"{r['id']:<6} {r['rule'].get('name')}: not run ({'; '.join(r.get('errors', []))})")
    if res:
        lines += ["", f"HELD-OUT TEST (run {res['run_at']}; {res['rules_tried']} rules tried, "
                      f"{res['rules_eligible_on_train']} eligible on train, {len(res['finalists'])} finalists)"]
        for row in res["finalists"]:
            t, s = row["train"], row["test"]
            lines.append(f"{row['id']:<6} {row['name']}")
            lines.append(f"       train n={t['n']} hits={t['hits']} control={t['control_mean']} max={t['control_max']} "
                         f"lift={t['lift']} lead={t['median_lead_days']}")
            lines.append(f"       TEST  n={s['n']} hits={s['hits']} control={s['control_mean']} "
                         f"[{s.get('control_min', min(s['control_draws'] or [0]))}-{s['control_max']}] lift={s['lift']} "
                         f"draws>=hits {s.get('draws_ge_hits')}/{s.get('control_draws_n') or 20} lead={s['median_lead_days']}"
                         f"  -> {'SURVIVES' if row['survives'] else 'does not survive'}")
    (EV / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def check():
    """Recompute every stored train row and the test rows from the inputs; exit 1 on any difference."""
    tried, res = jload(TRIED, []), jload(FINAL, None)
    data = L.Data()
    errs = []
    for r in tried:
        if not r.get("train"):
            continue
        row, _, _ = L.run_rule(data, r["rule"], "train")
        for k in ("n", "hits", "control_draws", "control_max", "draws_ge_hits", "median_lead_days"):
            if row.get(k) != r["train"].get(k):
                errs.append(f"{r['id']} train {k}: {row[k]} != stored {r['train'][k]}")
    if res:
        for f in res["finalists"]:
            row, _, _ = L.run_rule(data, f["rule"], "test")
            for k in ("n", "hits", "control_draws", "control_max", "draws_ge_hits", "median_lead_days"):
                if row.get(k) != f["test"].get(k):
                    errs.append(f"{f['id']} test {k}: {row[k]} != stored {f['test'][k]}")
        lane = jload(LANE, {"rules": []})
        by = {f["name"][:60]: f for f in res["finalists"]}
        for lr in lane["rules"]:
            f = by.get(lr["name"])
            if not f:
                errs.append(f"lane rule {lr['rule_id']} not among the finalists")
                continue
            for k in ("n", "hits", "control_mean", "control_max", "median_lead_days"):
                if lr["backtest"][k] != f["test"][k]:
                    errs.append(f"lane {lr['rule_id']} backtest.{k} {lr['backtest'][k]} != test {f['test'][k]}")
    print("ok: rule search recomputes" if not errs else "rule search does NOT recompute:\n  " + "\n  ".join(errs[:30]))
    return 1 if errs else 0


RESCORES = {
    "fix": ("rescored_at", "measurement fix, not tuning: fair control for contract-end anchors (whole window after "
                           "the award), 1000 draws, viran_first over calls/PINs/market consultations; same finalists"),
    "matcher_fix": ("matcher_fixed_at", "title matcher fix, not tuning: codes / IDs are not title content and two "
                                        "titles must share >= 2 content stems (623279 -> 777182); same finalists"),
}


def rescore(tag="fix"):
    """Measurement fix (see the module docstring): recompute stored rows with the fixed engine, same rules."""
    tried, res = jload(TRIED, []), jload(FINAL, None)
    mark, note = RESCORES[tag]
    if res is None or res.get(mark):
        print(f"nothing to rescore (no final test, or {tag} already applied once)")
        return 1
    data = L.Data()
    for r in tried:
        if r.get("train"):
            row, _, _ = L.run_rule(data, r["rule"], "train")
            r[f"train_before_{tag}"] = r["train"]
            r["train"] = slim(row)
    jsave(TRIED, tried)
    by_id = {r["id"]: r for r in tried}
    rows, hits_by = [], {}
    for f in res["finalists"]:
        row, hits, _ = L.run_rule(data, f["rule"], "test")
        f[f"test_before_{tag}"] = f["test"]
        f[f"survived_before_{tag}"] = f["survives"]
        f["test"] = slim(row)
        f["train"] = {k: by_id[f["id"]]["train"][k] for k in ("n", "hits", "control_mean", "control_max", "lift",
                                                               "median_lead_days")}
        f["survives"] = bool(row["lift"] and row["lift"] > SURVIVE_LIFT and row["hits"] > row["control_max"])
        hits_by[f["id"]] = hits
    res[mark] = now()
    res["rescore_note" if tag == "fix" else f"{tag}_note"] = note
    res["survive_if"] = f"test lift > {SURVIVE_LIFT} and test hits > test control_max (max over 1000 draws)"
    cases = {}
    for f in res["finalists"]:
        cs = [case_record(s, h, rule=f["id"], signal_kind=f["rule"]["signal"]["kind"]) for s, h in hits_by[f["id"]]]
        cs.sort(key=lambda c: (c["signal_lead_days"] < 90, -c["title_similarity"], -c["signal_lead_days"]))
        cases[f["id"]] = cs
    jsave(FINAL, res)
    jsave(EV / "final_cases.json", cases)
    write_lane(tried, res, cases)
    write_summary(tried, jload(COST, {}), res)
    for f in res["finalists"]:
        b, s = f[f"test_before_{tag}"], f["test"]
        print(f"{f['id']:<6} {f['name'][:46]:<46} before {b['hits']}/{b['n']} vs {b['control_mean']} lift {b['lift']}"
              f" -> after {s['hits']}/{s['n']} vs {s['control_mean']} lift {s['lift']} draws>=hits {s['draws_ge_hits']}/1000"
              f" {'SURVIVES' if f['survives'] else 'fails'}")
    return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=0)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--lane", action="store_true")
    ap.add_argument("--rescore", action="store_true")
    ap.add_argument("--rescore-matcher", action="store_true")
    a = ap.parse_args()
    if a.rescore:
        return rescore()
    if a.rescore_matcher:
        return rescore("matcher_fix")
    if a.check:
        return check()
    if a.final:
        return final()
    if a.lane:  # rebuild the lane file from the stored test result (no recomputation, no new test)
        write_lane(jload(TRIED, []), jload(FINAL, None), jload(EV / "final_cases.json", {}))
        return 0
    if a.summary:
        write_summary(jload(TRIED, []), jload(COST, {}), jload(FINAL, None))
        return 0
    search(a.rounds, a.batch)
    return 0


if __name__ == "__main__":
    sys.exit(main())
