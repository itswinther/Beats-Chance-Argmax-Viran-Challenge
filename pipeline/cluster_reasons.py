"""Cluster verified stated reasons into recurring trigger types with a watchable upstream source.

Deterministic: each verified trigger goes to the FIRST cluster in CLUSTERS whose rule matches
(trigger type set and/or a keyword regex over upstream_event + where_public + quote). The rules
are printed with the table, so every assignment can be followed by hand. A tender with a
verified failed/earlier previous procedure joins "rerun" even without a trigger, and a tender
whose verified current situation names an in-house provider is flagged "inhouse" (overlay).

Run: .venv/Scripts/python.exe -I -X utf8 pipeline/cluster_reasons.py
     [--inputs data/derived/reasons_FI_all_v2.jsonl data/derived/reasons_INTL11x27_v2.jsonl]
Outputs: evidence/reasons-clusters.json (table + per-tender assignments) and
         evidence/reasons-clusters.txt (the printed table and rules)
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DERIVED, EVIDENCE, NOTICES, ROOT, db  # noqa: E402

# (cluster_id, label, trigger types, keyword regex, upstream source to watch, datable source?)
# Pass 1: the first cluster whose type set contains the trigger's type wins; for the EU cluster
# the regex must hit too (it splits funding_decision into EU/grant vs own budget).
# Pass 2 (type matched no cluster, e.g. "other"): the first cluster whose regex hits wins.
# Regexes run over upstream_event + quote (not where_public, which is the model's guess).
CLUSTERS = [
    ("rerun", "Earlier procedure cancelled, failed or re-tendered",
     {"rerun_after_failed_procedure"},
     r"keskeyt|hylät|uudelleenkilpailu|uudelleen kilpailu|re-?tender|re-?run|cancel|annul|no (valid )?(bids|tenders)|"
     r"single (bid|tender)|unsuccessful|aiemp\w* hankin|previous (procurement|procedure|tender)|earlier (procurement|procedure|tender)|"
     r"avbr|avlys|aufgehoben|infructueu|desiert|unieważn|deserta",
     "TED/national notice of the earlier procedure (cancellation or 'not awarded' result) and the buyer's procurement decision",
     True),
    ("earlier_notice", "Prior information notice, market dialogue or earlier notice of the same purchase",
     set(),
     r"ennakkoilmoitu|prior information|\bpin\b|markkinavuoropuhel|markkinakartoit|market (dialogue|consultation|survey)|"
     r"\brfi\b|tietopyyn|förhandsannons|marknadsdialog|markedsdialog|veiledende kunngjøring|vorinformation|"
     r"markterkundung|avis de préinformation|sourcing|anuncio previo|consulta preliminar|replaces? (the )?(earlier|previous) notice|korvaa .*aiemman",
     "TED prior information notices and market consultation notices (Viran already tracks these; here as the buyer's own words)",
     True),
    ("contract_expiry", "Current contract ends",
     {"contract_expiry"},
     r"contract (ends|expires|expiring|end)|current contract|existing contract|framework (agreement )?(ends|expires)|"
     r"sopimus päätty|sopimuskausi päätty|löper ut|utløper|läuft aus|arrive à échéance|vence el contrato",
     "previous award notice (TED/Hilma) with contract duration or end date",
     True),
    ("new_building", "New building, extension or renovation",
     {"new_building_or_renovation"},
     r"new (building|school|hospital|daycare|campus|wing)|construction of|renovation|refurbish|extension of the|"
     r"uudisrakennu|peruskorja|laajennu|nybygg|ombygg|neubau|sanierung|construction neuve|réhabilitation|obra nueva|nieuwbouw",
     "municipal investment decision, building permit, or the construction contract award notice",
     True),
    ("eu_or_grant_funding", "EU fund or grant decision",
     {"funding_decision"},
     r"\beu\b|european|erdf|efre|feder|esf|jtf|just transition|rrf|recovery and resilience|next ?generation|"
     r"pnrr|\bprr\b|\bkpo\b|interreg|horizon|\bcef\b|ccei|cohesion|structural fund|grant|subsid|avustus|tilskud|bidrag|förder|"
     r"business finland|leader|maaseuturahasto|rahasto",
     "funding decision registers (kohesio.ec.europa.eu, national EU-fund portals, Business Finland, ministry grant decisions)",
     True),
    ("budget_or_investment_programme", "Budget or investment programme line",
     {"funding_decision"},
     r"budget|investment (programme|program|plan)|investointi|talousarvio|capital plan",
     "council/board budget and investment programme (minutes, published annually)",
     True),
    ("law_or_reform", "New law, regulation, ruling or public-sector reform",
     {"law_or_regulation", "legal_or_court"},
     r"\blaw\b|\bact\b|directive|regulation|decree|legislat|\breform|ruling|\bcourt\b|\blaki|\blain\b|asetus|\blag\b|gesetz|\bloi\b|\bley\b|nis2|gdpr",
     "legislation and rulings (Finlex, EUR-Lex, government bills, Market Court / KKV decisions)",
     True),
    ("organisational_change", "Merger, new unit, reorganisation",
     {"organisational_change"},
     r"merger|merge|reorganis|new (unit|organisation|authority|agency)|wellbeing services county|hyvinvointialue|yhdisty|fusion",
     "council or government decisions on the reorganisation",
     True),
    ("replacement_end_of_life", "Replace or renew an existing system, asset or licence",
     {"replacement_or_renewal", "end_of_life_or_capacity"},
     r"replac|renew|end of (life|support)|obsolete|outdated|worn|decommission|korva|vanhen|ersätt|erstatt|ersetz|remplac|sustitu",
     "the award notice for the current system (its year) and vendor end-of-support dates",
     False),
    ("strategy_or_programme", "Strategy, digital programme or project plan",
     {"strategy_or_programme"},
     r"strateg|programme|program|roadmap|tiekartta|agenda|project|hanke",
     "published strategies, programme decisions, project plans (council minutes)",
     False),
    ("other", "Other stated reason", set(), r".", "none identified", False),
]
RX = {cid: re.compile(rx, re.IGNORECASE) for cid, _, _, rx, _, _ in CLUSTERS}
INHOUSE = re.compile(r"sarastia|monetra|istekki|servica|tiera|kuntarekry|sidosyksik|in-house|inhouse|hansel|"
                     r"seutukeittiö|palvelukeskus|own (staff|personnel)", re.IGNORECASE)
DEFAULT_INPUTS = ["data/derived/reasons_FI_all_v2.jsonl", "data/derived/reasons_INTL11x27_v2.jsonl"]


NEEDS_REGEX = {"eu_or_grant_funding"}
FAILED = {"cancelled", "interrupted", "no_bids", "single_bid", "annulled_by_court"}


def assign(tr: dict) -> str:
    text = " ".join(str(tr.get(k) or "") for k in ("upstream_event", "quote"))
    for cid, _, types, _, _, _ in CLUSTERS:
        if tr.get("type") in types and (cid not in NEEDS_REGEX or RX[cid].search(text)):
            return cid
    for cid, _, _, _, _, _ in CLUSTERS:
        if RX[cid].search(text):
            return cid
    return "other"


def tender_link(r: dict) -> str:
    return r.get("url") or ""


# ---------------------------------------------------------------------------------------------
# Lane output: link a mined tender to an earlier public notice of the same buyer (Viran's
# notices.parquet), deterministic rules below, and write data/derived/lanes/miner.json.
# ---------------------------------------------------------------------------------------------
GENERIC = re.compile(r"^(uudelleen|kilpailu|hankin|urakka|urakan|palvel|tarjou|suomi|sverig|norge|deutsc|france|"
                     r"puitej|sopimu|toimit|järjes|ohjelm|tekniset|lisäosa|osaamis|planun|liefer|leistu|suminis|servic|inventa|achat|fourni|compra)")
CONSTRUCTION = re.compile(r"uudisrakennu|rakennusurak|kokonaisurak|kvr|allianssi|projektinjohtourak|jaettu urakka|"
                          r"rakentaminen|perusparannu|peruskorjau|laajennu|nybyggnad|byggentrepren|totalentrepren|"
                          r"nybygg|neubau|construction|works", re.IGNORECASE)
RERUN_WORDS = re.compile(r"\(?\b(uudelleenkilpailutus|uusintakilpailutus|genudbud|re-?tender|ny upphandling)\b\)?", re.IGNORECASE)
MIN_LEAD = {"new_building": 30, "rerun": 14, "earlier_notice": 14, "contract_expiry": 30}
MAX_LEAD = 3 * 365  # an older notice is too far back to count as the same need
RULE_OF = {"new_building": "miner-new-building-fitout", "rerun": "miner-rerun",
           "earlier_notice": "miner-pin-to-call", "contract_expiry": "miner-stated-expiry"}


# Upstream sources found by hand (web search) for mined tenders whose documents name the event.
# Each: the mined tender's notice_ref -> the public source and its own publication date.
HAND_LINKS = {
    "ted:FI:305322-2026": ("miner-reorg-shared-service", "2025-08-21", "other_public",
                           "https://valtioneuvosto.fi/-/hanke-valtioneuvoston-ja-sen-ministerioiden-viestinnan-kokoamisesta-valtioneuvoston-kansliaan-asetettu",
                           "Prime Minister's Office press release 21.8.2025: project set up to gather the communications of the "
                           "Government and its ministries into the Prime Minister's Office"),
    "ted:FI:328169-2026": ("miner-reorg-shared-service", "2025-08-21", "other_public",
                           "https://valtioneuvosto.fi/-/hanke-valtioneuvoston-ja-sen-ministerioiden-viestinnan-kokoamisesta-valtioneuvoston-kansliaan-asetettu",
                           "Prime Minister's Office press release 21.8.2025: project set up to gather the communications of the "
                           "Government and its ministries into the Prime Minister's Office"),
}


def stems(title: str) -> set[str]:
    t = RERUN_WORDS.sub(" ", (title or "").split(" – ")[-1].lower())
    return {w[:6] for w in re.findall(r"[a-zåäöüéèæøß0-9-]{4,}", t) if not GENERIC.match(w)}


def first_stems(title: str, k: int) -> set[str]:
    t = RERUN_WORDS.sub(" ", (title or "").split(" – ")[-1].lower())
    return {w[:6] for w in re.findall(r"[a-zåäöüéèæøß0-9-]{4,}", t) if not GENERIC.match(w)}.intersection(
        [w[:6] for w in re.findall(r"[a-zåäöüéèæøß0-9-]{4,}", t) if not GENERIC.match(w)][:k])


def source_type(ref: str, ntype: str) -> str:
    if ref.startswith("ted:"):
        return {"prior_info": "ted_prior_information", "award": "ted_award_notice"}.get(ntype, "other_public")
    return "national_notice"


def write_lane(ok: list[dict], members: dict, inhouse: list[dict] | None = None) -> None:
    con = db()
    notices = con.execute(
        "SELECT tender_id::VARCHAR, notice_ref, notice_type, published_at::DATE::VARCHAR, title, buyer_id, "
        "buyer_name, url, cpv_codes FROM read_parquet(?) WHERE published_at IS NOT NULL", [NOTICES]).fetchall()
    df = collections.Counter()
    by_buyer = collections.defaultdict(list)
    for n in notices:
        st = stems(n[4])
        df.update(st)
        by_buyer[n[5] or n[6]].append((n, st))
    # stems that only name the buyer: in the buyer's name, or in > 25 % of a big buyer's titles
    buyer_noise = {}
    for b, lst in by_buyer.items():
        per_tender = {n[0]: st for n, st in lst}
        c = collections.Counter(w for st in per_tender.values() for w in st)
        noise = stems(lst[0][0][6] or "")
        if len(per_tender) >= 20:
            noise |= {w for w, k in c.items() if k > 0.25 * len(per_tender)}
        buyer_noise[b] = noise
    earliest = collections.defaultdict(lambda: "9999")
    for n in notices:
        earliest[n[0]] = min(earliest[n[0]], n[3])

    cases, seen = [], set()
    for cid, rule_id in RULE_OF.items():
        for r, tr in members.get(cid, []):
            if (rule_id, r["tender_id"]) in seen:
                continue
            ydate = str(r.get("published_at"))[:10]
            if cid == "rerun" and not RX["rerun"].search(str(tr.get("quote") or "")):
                continue  # a re-run case needs the buyer's own words about the earlier procedure
            bkey = r.get("buyer_id") or r.get("buyer_name")
            noise = buyer_noise.get(bkey, set())
            mine = stems(r["title"]) - noise
            if cid == "new_building" and (CONSTRUCTION.search(r["title"] or "") or re.search(r"urakka|päätoteutta", r["title"] or "", re.I)
                                          or any(str(c).startswith("45") for c in (r.get("cpv_codes") or []))):
                continue  # the mined tender must be the fit-out, not the building contract itself
            best = None
            for n, st in by_buyer.get(bkey, []):
                st = st - noise
                lead = (datetime.date.fromisoformat(ydate) - datetime.date.fromisoformat(n[3])).days
                if n[0] == str(r["tender_id"]) or not MIN_LEAD[cid] <= lead <= MAX_LEAD or not st:
                    continue
                shared = mine & st
                jac = len(shared) / len(mine | st) if mine | st else 0
                if cid == "new_building":
                    rare = {w for w in shared if df[w] <= 30 and len(w) >= 5}
                    lead_words = first_stems(r["title"], 1)
                    ok_ = (len(rare) >= 2 or bool(rare & lead_words)) and bool(CONSTRUCTION.search(n[4] or ""))
                    score = (len(rare), n[3])
                elif cid == "rerun":
                    ok_ = jac >= 0.5 and n[2] in ("competition", "cancellation", "award")
                    score = (n[2] in ("cancellation", "award"), jac, n[3])
                elif cid == "earlier_notice":
                    ok_ = jac >= 0.4 and n[2] == "prior_info"
                    score = (jac, n[3])
                else:  # stated expiry -> the earlier award of the same need
                    ok_ = jac >= 0.4 and n[2] == "award"
                    score = (jac, n[3])
                if ok_ and (best is None or score > best[0]):
                    best = (score, n, sorted(shared))
            if not best:
                continue
            _, n, shared = best
            x = datetime.date.fromisoformat(n[3])
            y = datetime.date.fromisoformat(ydate)
            if not x < y:
                continue
            seen.add((rule_id, r["tender_id"]))
            ve = earliest[str(r["tender_id"])]
            ve = ve if ve != "9999" else ydate
            cases.append({
                "case_id": f"{rule_id}-{re.sub(r'[^A-Za-z0-9]+', '-', r['notice_ref']).strip('-').lower()}",
                "rule_id": rule_id,
                "signal": {"date": n[3], "source_type": source_type(n[1], n[2]), "source_url": n[7],
                           "title": f"{n[2]} notice {n[1]}: {n[4]}"[:300],
                           "quote": n[4], "quote_verified": True},
                "tender": {"date": ydate, "notice_ref": r["notice_ref"], "url": r["url"], "title": r["title"],
                           "buyer": r.get("buyer_name"), "buyer_id": r.get("buyer_id")},
                "lead_days": (y - x).days,
                "viran_earliest_date": ve,
                "lead_vs_viran_days": (datetime.date.fromisoformat(ve) - x).days,
                "link_reason": (f"Same buyer ({r.get('buyer_id') or r.get('buyer_name')}); shared title stems {shared}. "
                                f"The tender's own documents state the reason (verbatim, verified): "
                                f"\"{(tr.get('quote') or '')[:250]}\". Signal quote is the notice title as stored in "
                                f"Viran's notices.parquet."),
                "evidence_path": "evidence/reasons-clusters.json",
            })
    by_ref = {r["notice_ref"]: r for r in ok}
    for ref, (rule_id, xdate, stype, url, title) in HAND_LINKS.items():
        r = by_ref.get(ref)
        trs = [t for t in (r or {}).get("triggers", []) if t.get("quote_verified")]
        if not r or not trs:
            continue
        ydate = str(r.get("published_at"))[:10]
        x, y = datetime.date.fromisoformat(xdate), datetime.date.fromisoformat(ydate)
        ve = earliest[str(r["tender_id"])]
        ve = ve if ve != "9999" else ydate
        cases.append({
            "case_id": f"{rule_id}-{re.sub(r'[^A-Za-z0-9]+', '-', ref).strip('-').lower()}", "rule_id": rule_id,
            "signal": {"date": xdate, "source_type": stype, "source_url": url, "title": title,
                       "quote": None, "quote_verified": None},
            "tender": {"date": ydate, "notice_ref": ref, "url": r["url"], "title": r["title"],
                       "buyer": r.get("buyer_name"), "buyer_id": r.get("buyer_id")},
            "lead_days": (y - x).days, "viran_earliest_date": ve,
            "lead_vs_viran_days": (datetime.date.fromisoformat(ve) - x).days,
            "link_reason": (f"Same organisation. The tender's own documents state the reason (verbatim, verified): "
                            f"\"{trs[0]['quote'][:250]}\". Signal found by web search; its date is the page's publication date."),
            "evidence_path": "evidence/reasons-clusters.json"})
    rules = [
        {"rule_id": "miner-reorg-shared-service", "name": "Units merged into a shared service -> its tools are tendered",
         "trigger_type": "organisational_change",
         "upstream_source": "Government and council decisions or press releases that set up a merger or a new shared unit "
                            "with a start date (valtioneuvosto.fi, council minutes)",
         "logic": "IF a public decision merges units into a new shared service with a start date THEN expect the new "
                  "unit's shared tools and services (licences, monitoring, systems) to be tendered BEFORE the start date "
                  "(case: press release 21.8.2025 -> two tool tenders May 2026, unit starts 1.7.2026)",
         "status": "candidate",
         "playbook": ["Watch decisions that set up shared units (communications, ICT, payroll, procurement)",
                      "List which tools each merged unit uses today: the merger forces one choice",
                      "Contact the project set up by the decision during preparation, before the tender",
                      "Offer migration from the several current tools to one"]},
        {"rule_id": "miner-new-building-fitout", "name": "New building -> fit-out tenders",
         "trigger_type": "new_building_or_renovation",
         "upstream_source": "Construction tender and award notices (Hilma/TED, CPV 45*, 'uudisrakennus', 'KVR-urakka'), "
                            "building permits, council investment decisions",
         "logic": "IF a public buyer publishes a construction notice for a named new building or extension "
                  "THEN expect tenders for its fit-out (loose furniture, AV, security, monitoring systems, equipment) "
                  "from the same buyer naming the same building, BEFORE the stated completion date "
                  "(cases: 6-14 months after the construction notice)",
         "status": "candidate",
         "playbook": ["Watch construction notices for new public buildings; note building name and completion date",
                      "Ask the buyer's project manager which fit-out packages will be tendered separately and when",
                      "Offer input to the fit-out specification (furniture/AV/security) during design",
                      "Reference similar buildings delivered; bid when the fit-out tender drops"]},
        {"rule_id": "miner-rerun", "name": "Failed or cancelled procedure -> re-tender",
         "trigger_type": "rerun",
         "upstream_source": "Cancellation notices and 'not awarded' results on TED/Hilma, procurement decisions "
                            "('hankinta keskeytetään'), Market Court annulments",
         "logic": "IF a buyer cancels or ends a procedure without award (no or one valid bid, all bids rejected, "
                  "annulled) THEN expect a re-tender of the same item by the same buyer, usually with a near-identical "
                  "title and often marked 'uudelleenkilpailutus', WITHIN about 0-6 months",
         "status": "candidate",
         "playbook": ["Watch cancellation notices and procurement decisions in your CPV codes",
                      "Read the cancellation reason: price over budget, no compliant bids, too strict requirements",
                      "Contact the buyer before the re-run: which requirement blocked bidders",
                      "Bid on the re-run with the blocking issue solved"]},
        {"rule_id": "miner-pin-to-call", "name": "Prior information or market dialogue -> call",
         "trigger_type": "other",
         "upstream_source": "TED prior information notices and market consultation notices (the buyer's own text "
                            "says 'ennakkoilmoitus' / 'markkinavuoropuhelu' was held)",
         "logic": "IF a buyer publishes a prior information notice or holds a market dialogue for an item "
                  "THEN expect the call for tenders for the same item WITHIN about 1-6 months",
         "status": "candidate",
         "playbook": ["Answer the market dialogue; shape the specification", "Prepare references before the call"]},
        {"rule_id": "miner-stated-expiry", "name": "Buyer says the current contract ends -> new call",
         "trigger_type": "contract_expiry",
         "upstream_source": "The earlier award notice for the same item (contract duration or end date)",
         "logic": "IF the earlier award notice of the same buyer and item states a contract end THEN expect the new "
                  "call before that end (see rule lane's re-tender backtest for the timing)",
         "status": "candidate",
         "playbook": ["Track award notices of competitors' contracts", "Engage the buyer 6-9 months before the end"]},
    ]
    used = {c["rule_id"] for c in cases}
    for ru in rules:
        ru["case_ids"] = [c["case_id"] for c in cases if c["rule_id"] == ru["rule_id"]][:10]
    cases = [c for c in cases if c["case_id"] in {i for ru in rules for i in ru["case_ids"]}]
    lane = {"lane": "miner", "generated_by": "python -I -X utf8 pipeline/cluster_reasons.py --lane",
            "rules": [ru for ru in rules if ru["rule_id"] in used or ru["rule_id"] in ("miner-rerun",)],
            "cases": cases,
            "leads": {
                "note": "Not cases: pointers for other lanes. Each quote is verified against the tender's documents.",
                "inhouse_incumbent_for_proof_lane": [
                    {"notice_ref": v["notice_ref"], "url": v["url"], "incumbent": v["incumbent"]} for v in (inhouse or [])],
                "rerun_stated_in_documents": [
                    {"notice_ref": r["notice_ref"], "url": r["url"], "published": str(r.get("published_at"))[:10],
                     "quote": (t.get("quote") or "")[:200]}
                    for r, t in members.get("rerun", []) if RX["rerun"].search(str(t.get("quote") or ""))]}}
    (DERIVED / "lanes").mkdir(parents=True, exist_ok=True)
    (DERIVED / "lanes" / "miner.json").write_text(json.dumps(lane, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nlane: {len(lane['rules'])} rules, {len(cases)} cases -> data/derived/lanes/miner.json")
    for c in cases:
        print(f"  {c['case_id']}: {c['signal']['date']} -> {c['tender']['date']} ({c['lead_days']} d, "
              f"vs Viran {c['lead_vs_viran_days']} d) {(c['signal']['quote'] or c['signal']['title'])[:70]} || {c['tender']['title'][:60]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", nargs="*", default=DEFAULT_INPUTS)
    ap.add_argument("--lane", action="store_true", help="also link upstream notices and write data/derived/lanes/miner.json")
    args = ap.parse_args()

    rows = []
    for p in args.inputs:
        f = ROOT / p
        if not f.exists():
            print(f"skip missing {p}")
            continue
        rows += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines()]
    seen, ok = set(), []
    for r in rows:
        if "error" in r or r["tender_id"] in seen:
            continue
        seen.add(r["tender_id"])
        r.setdefault("country", "FI")
        ok.append(r)

    members = collections.defaultdict(list)   # cluster -> [(row, trigger)]
    per_tender = {}
    for r in ok:
        cl = []
        for tr in r.get("triggers", []):
            if tr.get("quote_verified"):
                c = assign(tr)
                cl.append(c)
                members[c].append((r, tr))
        pp = r.get("previous_procedure") or {}
        status = str(pp.get("status"))
        q = str(pp.get("quote") or "")
        pc = ("rerun" if status in FAILED or (RX["rerun"].search(q) and not RX["earlier_notice"].search(q))
              else "earlier_notice")
        if pp.get("quote_verified") and status not in ("None", "null") and pc not in cl:
            cl.append(pc)
            members[pc].append((r, {"type": "previous_procedure:" + str(pp.get("status")),
                                         "quote": pp.get("quote"), "upstream_date": pp.get("date"),
                                         "upstream_event": f"previous procedure {pp.get('status')}",
                                         "where_public": "earlier notice"}))
        cs = r.get("current_situation") or {}
        inh = bool(cs.get("quote_verified") and (cs.get("incumbent_is_inhouse_company") or cs.get("incumbent_kind") == "inhouse_company"
                                                 or INHOUSE.search(str(cs.get("incumbent") or ""))))
        mc = r.get("market_consultation") or {}
        per_tender[r["tender_id"]] = {"notice_ref": r["notice_ref"], "country": r["country"], "url": r.get("url"),
                                      "clusters": sorted(set(cl)), "inhouse_incumbent": inh,
                                      "incumbent": cs.get("incumbent") if inh else None,
                                      "market_consultation": bool(mc.get("quote_verified") and mc.get("held"))}

    n = len(ok)
    n_fi = sum(1 for r in ok if r["country"] == "FI")
    table = []
    for cid, label, types, rx, source, datable in CLUSTERS:
        mem = members.get(cid, [])
        tenders = {r["tender_id"] for r, _ in mem}
        if not tenders:
            continue
        fi = {r["tender_id"] for r, _ in mem if r["country"] == "FI"}
        dated = [(r, t) for r, t in mem if t.get("upstream_date")]
        ex = sorted(mem, key=lambda m: (not m[1].get("upstream_date"), m[0]["country"] != "FI", m[0]["notice_ref"]))
        exs, used = [], set()
        for r, t in ex:
            if r["tender_id"] in used:
                continue
            used.add(r["tender_id"])
            exs.append({"notice_ref": r["notice_ref"], "country": r["country"], "url": tender_link(r),
                        "published": str(r.get("published_at"))[:10], "buyer": r.get("buyer_name"),
                        "quote": (t.get("quote") or "")[:300], "upstream_event": t.get("upstream_event"),
                        "upstream_date": t.get("upstream_date")})
            if len(exs) == 3:
                break
        table.append({"cluster": cid, "label": label, "tenders": len(tenders),
                      "share_of_mined": round(len(tenders) / n, 3),
                      "tenders_fi": len(fi), "tenders_other": len(tenders) - len(fi),
                      "triggers": len(mem), "with_stated_upstream_date": len({r["tender_id"] for r, _ in dated}),
                      "upstream_source_to_watch": source, "source_carries_date": datable,
                      "rule": {"types": sorted(types), "regex": rx}, "examples": exs})
    table.sort(key=lambda x: (x["cluster"] == "other", -x["tenders"]))
    inh = [{"tender_id": k, **v} for k, v in per_tender.items() if v["inhouse_incumbent"]]
    any_reason = sum(1 for v in per_tender.values() if v["clusters"])
    out = {"run_at": datetime.datetime.now().isoformat(timespec="seconds"),
           "command": "python -I -X utf8 pipeline/cluster_reasons.py " + " ".join(args.inputs),
           "inputs": args.inputs, "tenders_mined": n, "tenders_fi": n_fi, "tenders_other": n - n_fi,
           "tenders_with_verified_reason_or_failed_previous_procedure": any_reason,
           "market_consultation_verified": sum(1 for v in per_tender.values() if v["market_consultation"]),
           "inhouse_incumbents": inh, "clusters": table, "assignment": per_tender}
    (EVIDENCE / "reasons-clusters.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")

    lines = [f"Trigger clusters from {n} mined tenders ({n_fi} FI, {n - n_fi} other); "
             f"{any_reason} with a verified reason or failed previous procedure. Share = tenders in cluster / mined.",
             f"{'rank':<4} {'cluster':<31} {'n':>4} {'share':>6} {'FI':>4} {'oth':>4} {'dated':>5}  datable source to watch"]
    for i, t in enumerate(table, 1):
        lines.append(f"{i:<4} {t['cluster']:<31} {t['tenders']:>4} {t['share_of_mined']:>6.1%} {t['tenders_fi']:>4} "
                     f"{t['tenders_other']:>4} {t['with_stated_upstream_date']:>5}  {'yes' if t['source_carries_date'] else 'no '} {t['upstream_source_to_watch']}")
        for e in t["examples"][:2]:
            lines.append(f"       - {e['notice_ref']} ({e['published']}) \"{e['quote'][:140]}\" {e['url']}")
    lines.append(f"\nIn-house incumbents (verified quote): {len(inh)}")
    for v in inh:
        lines.append(f"  {v['notice_ref']} {v['incumbent']} {v['url']}")
    lines.append("\nAssignment rules (pass 1: first cluster whose types contain the trigger type, the EU cluster also "
                 "needs its regex; pass 2: first regex hit over upstream_event + quote):")
    for cid, label, types, rx, _, _ in CLUSTERS:
        lines.append(f"  {cid}: types={sorted(types)} regex={rx}")
    txt = "\n".join(lines)
    (EVIDENCE / "reasons-clusters.txt").write_text(txt, encoding="utf-8")
    print(txt)
    if args.lane:
        write_lane(ok, members, inh)


if __name__ == "__main__":
    main()
