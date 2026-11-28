"""Reason miner: why is this public purchase happening, in the buyer's own words?

For tenders with documents, build a compact text (notice description, the start of the main
tender documents, and windows around background/trigger words in several languages), ask a
cheap LLM for the stated trigger with a verbatim quote, and keep a trigger as verified only if
its quote is found in the original document text (whitespace and case normalised). The LLM
extracts; it never scores or predicts.

v2 (Sat 11:45): main-spec documents ranked first and boilerplate documents skipped (v1 sorted
by length ascending, so it often sent price forms and short annexes); tables of contents and
page markers stripped; windows ranked by keyword strength across all documents; quotes
verified against the original document text (not the excerpt); explicit fields for a cancelled
previous procedure, a market consultation and an in-house incumbent; parameter-bound SQL;
resumable append-only output with a cost cap.

Run:
  .venv/Scripts/python.exe -I -X utf8 pipeline/mine_reasons.py --country FI --limit 60 --seed 7 --tag FI_60_s7_v2
  .venv/Scripts/python.exe -I -X utf8 pipeline/mine_reasons.py --country FI --limit 0 --tag FI_all_v2 --max-cost 1.5
  .venv/Scripts/python.exe -I -X utf8 pipeline/mine_reasons.py --country SE,NO,DE --per-country 27 --tag INTL_v2
Outputs: data/derived/reasons_<tag>.jsonl (one row per tender, appended as they finish; rerun
         skips tender_ids already present without error) and evidence/reasons-sample-<tag>.json
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import datetime
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DERIVED, DOCS, EVIDENCE, MINER_MODEL, NOTICES, ROOT, db, openrouter_json  # noqa: E402

TRIGGER_TYPES = [
    "contract_expiry",          # the current/previous contract ends
    "rerun_after_failed_procedure",  # earlier procedure cancelled, interrupted, no/one bid, annulled
    "replacement_or_renewal",   # replace or renew an existing system, asset, licence or service
    "new_building_or_renovation",
    "funding_decision",         # grant, EU fund, budget allocation, loan
    "legal_or_court",           # court/authority ruling, complaint
    "law_or_regulation",        # new law, directive, compliance deadline
    "organisational_change",    # merger, reform, new unit, outsourcing/insourcing
    "end_of_life_or_capacity",  # equipment/system worn out, unsupported, capacity short, growth
    "strategy_or_programme",    # council/board strategy, plan, programme decision
    "other",
]

# Words that introduce the background of a purchase, several languages. Weight 3 = section
# headings or explicit trigger words, 2 = strong context words, 1 = weak context words.
KEYWORDS = [
    (3, r"nykytila|hankinnan tausta|taustaa|tausta\b|hankinnan tarkoitus|hankinnan tavoit|hankinnan valmistelu|"
        r"keskeytt|keskeyty|keskeytet|hylättiin kaikki|ei saatu yhtään|uudelleenkilpailut|sidosyksik|in-house|"
        r"sarastia|monetra|istekki|servica|tiera|kuntarekry|markkinavuoropuhel|markkinakartoit|"
        r"nuläge|bakgrund|avbröts|avbruten|avbryta upphandling|bakgrunn|dagens situasjon|avlyst|"
        r"ausgangslage|ist-zustand|hintergrund|aufgehoben|aufhebung|contexte|situation actuelle|infructueu|sans suite|"
        r"antecedentes|situación actual|desiert|premessa|situazione attuale|andata deserta|aanleiding|huidige situatie|"
        r"uzasadnienie|unieważni|enquadramento|baggrund|nuværende situation|annuller|background|current situation|"
        r"was cancelled|been cancelled|unsuccessful|no tenders were received|discontinued"),
    (2, r"tällä hetkellä|nykyinen|nykyis|nykyään|voimassa oleva sopimus|sopimus päättyy|päättyy|päättymä|"
        r"korvaa|korvata|uudisrakennu|peruskorja|rahoitu|avustus|eu-rahoit|elpymis|valtuusto|hallitus on päättänyt|"
        r"vanhentu|elinkaar|tuki päättyy|käyttöönot|idag|befintlig|nuvarande|löper ut|ersätta|ersätter|nybyggnad|"
        r"ombyggnad|finansier|bidrag|dagens|eksisterende|nåværende|utløper|erstatte|nybygg|tilskudd|derzeit|"
        r"bestehend|läuft aus|ersetzen|ersatz|neubau|sanierung|gefördert|förder|actuellement|existant|échéance|"
        r"remplac|construction neuve|réhabilitation|financé|subvention|actualmente|existente|vence|finaliza|"
        r"sustitu|obra nueva|financiad|feder|next generation|prtr|attualmente|scadenza|sostituzion|pnrr|"
        r"momenteel|bestaande|loopt af|vervang|nieuwbouw|renovatie|subsidie|obecnie|istniejąc|wymian|dofinansow|"
        r"atualmente|substitui|financiado|prr\b|udløber|currently|existing|expires|replace|new building|funded|grant"),
]
KW = [(w, re.compile(p, re.IGNORECASE)) for w, p in KEYWORDS]
# Known Finnish in-house companies (sidosyksiköt); the model sometimes labels them private.
INHOUSE_NAMES = re.compile(r"sarastia|monetra|istekki|servica|kuntarekry|tiera|sidosyksik|in-house", re.IGNORECASE)

MAIN_DOC = re.compile(
    r"(kohteen kuvaus|hankinnan kohde|palvelukuvaus|palvelun kuvaus|määrittel|vaatimusmäärittel|tarjouspyyntö|"
    r"tarjouspyynto(?!raportti)|hankintailmoitus|kuvaus|specification|invitation to tender|tender doc|"
    r"terms of reference|statement of work|scope|description|anbudsförfrågan|förfrågningsunderlag|"
    r"upphandlingsdokument|kravspec|uppdragsbeskrivning|beskrivning|konkurransegrunnlag|beskrivelse|"
    r"kravspesifikasjon|leistungsbeschreibung|leistungsverzeichnis|beschreibung|cahier des charges|cctp|"
    r"\bccap\b|\brc\b|règlement de consultation|pliego|prescripciones técnicas|memoria|capitolato|"
    r"disciplinare|bestek|programma van eisen|opis przedmiotu|\bswz\b|\bopz\b|caderno de encargos|"
    r"udbudsbetingelser|kravspecifikation|hankedokument|tehniline kirjeldus)",
    re.IGNORECASE,
)
SYSTEM_DOC = re.compile(r"(tarjouspyyntoraportti|hilmailmoitus)", re.IGNORECASE)
SKIP_DOC = re.compile(
    r"(jyse|\byse\b|yleiset sopimusehdot|sopimusehdot|general terms|valitusosoitus|oikaisuvaatimus|hinta|"
    r"price form|pricing|espd|eespd|dume|\bdeuc\b|jedz|lomake|kaavake|referenssi|reference form|"
    r"yhteystieto|alihankkija|tietosuoja|henkilötie|käsittelyn ehdot|turvallisuusasiakirja|vakuutus|"
    r"allmänna villkor|anbudsformulär|prisbilaga|prisskjema|tilbudsskjema|\bagb\b|vergabeunterlagen formblatt|"
    r"conditions générales|ccag|bordereau|\bdpgf\b|\bbpu\b|declaración responsable|modelo de oferta|"
    r"formulario|modulo offerta|dgue|inschrijvingsformulier|formularz|oświadczenie|kosztorys|"
    r"declaração|tilbudsliste|data processing agreement|dpa\b)",
    re.IGNORECASE,
)
HEAD_START = re.compile(
    r"^\s*(hankinnan kuvaus|hankinnan kohde|hankinnan tausta|tausta|nykytila|kort beskrivning|beskrivning|"
    r"bakgrund|bakgrunn|beskrivelse|description|background|hintergrund|beschreibung|objet|contexte|"
    r"objeto|antecedentes|oggetto|omschrijving|opis|descrição)\b",
    re.IGNORECASE | re.MULTILINE,
)
TOC_LINE = re.compile(r"^.*\.{6,}.*$|^\s*--- page \d+ ---\s*$|^\s*(sivu|page|seite|sida|side)\s*\d+\s*(/|of|av)\s*\d+\s*$",
                      re.IGNORECASE | re.MULTILINE)

SYSTEM = f"""You analyse public procurement documents (any EU language). Your only job: find what
the buyer itself says about WHY this purchase is happening now, what earlier public event led
to it, and what the current situation is (who or what provides it today).

Return a JSON object:
{{"has_stated_reason": true|false,
  "triggers": [{{
     "type": one of {TRIGGER_TYPES},
     "quote": "one contiguous span copied character for character from the TEXT, 20-300 chars, no '...'",
     "doc": "the [DOC ...] name the quote is from, or NOTICE DESCRIPTION",
     "upstream_event": "the earlier event in plain English, e.g. 'previous cleaning contract with X ends 31.3.2027'",
     "upstream_date": "YYYY-MM-DD, YYYY-MM or YYYY only if the TEXT states the date of that event, else null",
     "where_public": "where a supplier could have seen this event before the tender, e.g. 'previous award notice', 'city council decision', 'funding decision', 'building permit', 'earlier cancelled tender notice'"
  }}],
 "current_situation": {{
     "incumbent": "who provides this today (company name, in-house company, own staff) or null",
     "incumbent_kind": "private_company|inhouse_company|own_staff|other_public|null",
     "incumbent_is_inhouse_company": true|false|null,
     "current_system_or_asset": "the system/equipment/building/service being replaced or extended, or null",
     "in_use_since": "YYYY if stated, else null",
     "contract_end": "YYYY-MM-DD, YYYY-MM or YYYY if the current arrangement's end is stated, else null",
     "quote": "exact span supporting the above, max 300 chars, or null"
 }},
 "previous_procedure": {{
     "status": "cancelled|interrupted|no_bids|single_bid|annulled_by_court|preceded_by_earlier_procedure|null",
     "date": "YYYY-MM-DD, YYYY-MM or YYYY if stated, else null",
     "quote": "exact span, or null"
 }},
 "market_consultation": {{
     "held": true|false,
     "date": "YYYY-MM-DD, YYYY-MM or YYYY if stated, else null",
     "quote": "exact span, or null"
 }}}}

Rules:
- A reason says WHY now: a contract ending, a cancelled earlier procedure being re-run, a
  system, server or asset worn out, being decommissioned or no longer supported, a system being
  replaced, a new building, a funding decision, a law, a reform or change in the buyer's
  operating environment, a merger, a strategy decision, growth in demand, an earlier
  procurement that preceded this one. Describing WHAT is bought, its scope, the contract
  period, options or volumes is NOT a reason. Quote the sentence that states the reason.
- Sections describing the background or current state (e.g. 'tausta', 'nykytila', 'hankinnan
  valmistelu', 'tällä hetkellä', 'bakgrund', 'nuläge', 'Ausgangslage', 'contexte',
  'antecedentes') count: use them for current_situation and, when they explain the purchase,
  for triggers.
- Ignore boilerplate: standard contract terms (termination or cancellation clauses, the
  buyer's general right to cancel the procedure, JYSE/YSE), appeal instructions, submission
  deadlines, ESPD questions. 'The buyer may cancel this procedure' is boilerplate; 'the
  previous procedure was cancelled on 3.2.2026 because...' is a reason (type
  rerun_after_failed_procedure).
- incumbent_is_inhouse_company is true only if the text says today's provider is an in-house
  entity owned by the buyer (sidosyksikkö, in-house company, e.g. Sarastia, Monetra, Istekki).
- Quotes must be copied exactly in the original language; do not translate, fix or shorten
  them. Write upstream_event in English.
- If the text states no reason, return {{"has_stated_reason": false, "triggers": []}} plus
  whatever current_situation, previous_procedure and market_consultation it states.
- At most 3 triggers, most specific first. Answer with JSON only."""


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def dehyph(s: str) -> str:
    """Join words broken across PDF lines ('sopimus- kausi' -> 'sopimuskausi'), drop quote marks."""
    s = re.sub(r"(\w)[-­] (\w)", r"\1\2", s)
    return re.sub(r"[\"'“”‘’«»]", "", s)


def clean(text: str) -> str:
    text = TOC_LINE.sub("", text or "")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text)


def rank_docs(docs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    usable = [d for d in docs if (d[1] or "").strip() and not SKIP_DOC.search(d[0] or "")]

    def key(d):
        name = d[0] or ""
        tier = 0 if MAIN_DOC.search(name) and not SYSTEM_DOC.search(name) else 1 if SYSTEM_DOC.search(name) else 2
        return (tier, -min(len(d[1]), 60000))
    return sorted(usable, key=key)


def build_text(desc: str, docs: list[tuple[str, str]], budget: int = 12000) -> tuple[str, list[str]]:
    """Return (text sent to the LLM, names of the documents used)."""
    parts = [f"[NOTICE DESCRIPTION]\n{(desc or '')[:1500]}"]
    used = len(parts[0])
    ranked = rank_docs(docs)[:6]
    names = [n for n, _ in ranked]
    cleaned = {n: clean(t) for n, t in ranked}
    # 1) heads of the top 3 documents, starting at a description/background heading if one exists
    heads = {}
    for name, _ in ranked[:3]:
        t = cleaned[name]
        m = HEAD_START.search(t[:30000])
        s = m.start() if m else 0
        heads[name] = (s, min(len(t), s + 1300))
    # 2) keyword windows across the top 6 documents, strongest first, no overlaps
    cands = []
    for di, (name, _) in enumerate(ranked):
        t = cleaned[name]
        for w, rx in KW:
            for m in rx.finditer(t[:250000]):
                cands.append((-w, di, m.start(), name))
    cands.sort()
    spans = collections.defaultdict(list)
    for name, (s, e) in heads.items():
        spans[name].append((s, e))
        used += e - s + 20
    for negw, di, pos, name in cands:
        if used > budget - 300:
            break
        s, e = max(0, pos - 300), pos + 500
        if any(s < e2 and e > s2 for s2, e2 in spans[name]):
            continue
        spans[name].append((s, min(e, len(cleaned[name]))))
        used += e - s + 10
    for name, _ in ranked:
        if not spans[name]:
            continue
        t = cleaned[name]
        chunks = [t[s:e] for s, e in sorted(spans[name])]
        parts.append(f"\n[DOC {name}]\n" + "\n...\n".join(chunks))
    return "\n".join(parts)[: budget + 1500], names


def verify(quote: str | None, src_norm: str, src_dehyph: str) -> str | None:
    """'exact' or 'dehyphenated' if the quote is in the original source text, else None."""
    if not quote or len(norm(quote)) < 12:
        return None
    q = norm(quote)
    if q in src_norm:
        return "exact"
    if dehyph(q) in src_dehyph:
        return "dehyphenated"
    return None


def sample_tenders(con, countries: list[str], limit: int, per_country: int, seed: int) -> list[dict]:
    cols = ["tender_id", "notice_ref", "url", "published_at", "title", "description",
            "buyer_name", "buyer_id", "cpv_codes", "country"]
    out = []
    for c in countries:
        n = per_country or limit or 1_000_000
        rows = con.execute("""
            WITH calls AS (
                SELECT tender_id, notice_ref, url, published_at, title, description, buyer_name,
                       buyer_id, cpv_codes, country,
                       row_number() OVER (PARTITION BY tender_id ORDER BY published_at) rn
                FROM read_parquet(?)
                WHERE notice_type = 'competition' AND country = ?
            ),
            with_docs AS (SELECT DISTINCT tender_id FROM read_parquet(?))
            SELECT c.* EXCLUDE (rn) FROM calls c JOIN with_docs USING (tender_id)
            WHERE rn = 1 ORDER BY hash(c.tender_id::VARCHAR || ?) LIMIT ?
        """, [NOTICES, c, DOCS, str(seed), n]).fetchall()
        out += [dict(zip(cols, r)) for r in rows]
    return out


def load_docs(con, ids: list[str]) -> dict[str, list[tuple[str, str]]]:
    by = collections.defaultdict(list)
    for tid, name, text in con.execute(
            "SELECT tender_id::VARCHAR, filename, text FROM read_parquet(?) "
            "WHERE tender_id::VARCHAR IN (SELECT unnest(?))", [DOCS, ids]).fetchall():
        by[tid].append((name or "", text or ""))
    return by


def call_llm(user: str) -> tuple[dict, dict]:
    """openrouter_json with a longer backoff on top (429s, timeouts)."""
    for attempt in range(3):
        try:
            return openrouter_json(SYSTEM, user, max_tokens=1800)
        except (RuntimeError, AttributeError, TypeError, IndexError):  # empty content, 429s, timeouts
            if attempt == 2:
                raise
            time.sleep(15 * (attempt + 1))
    raise RuntimeError("unreachable")


def mine_one(t: dict, docs: list[tuple[str, str]]) -> dict:
    text, used_docs = build_text(t["description"], docs)
    user = (f"TENDER: {t['title']}\nBUYER: {t['buyer_name']}\n"
            f"PUBLISHED: {t['published_at']:%Y-%m-%d}\n\nTEXT:\n{text}")
    try:
        out, usage = call_llm(user)
    except Exception as exc:  # noqa: BLE001 - keep the run going; the row is retried on resume
        return {**t, "error": f"{type(exc).__name__}: {exc}"[:300]}
    src = norm((t.get("description") or "") + "\n" + "\n".join(x for _, x in docs))
    src_d = dehyph(src)
    kept = []
    for tr in (out.get("triggers") or [])[:3]:
        if not isinstance(tr, dict):
            continue
        if tr.get("type") not in TRIGGER_TYPES:
            tr["type_raw"], tr["type"] = tr.get("type"), "other"
        match = verify(tr.get("quote"), src, src_d)
        tr["quote_verified"] = match is not None
        tr["quote_match"] = match
        kept.append(tr)
    for k in ("current_situation", "previous_procedure", "market_consultation"):
        obj = out.get(k)
        if isinstance(obj, dict) and obj.get("quote"):
            obj["quote_verified"] = verify(obj["quote"], src, src_d) is not None
    return {**t, "has_stated_reason": bool(out.get("has_stated_reason")),
            "triggers": kept,
            "current_situation": out.get("current_situation") or {},
            "previous_procedure": out.get("previous_procedure") or {},
            "market_consultation": out.get("market_consultation") or {},
            "docs_used": used_docs, "n_docs": len(docs),
            "usage": usage, "chars_sent": len(text), "miner_version": "v2"}


def summarise(rows: list[dict], tag: str, command: str) -> dict:
    ok = [r for r in rows if "error" not in r]
    ver = [r for r in ok if any(t.get("quote_verified") for t in r["triggers"])]
    vt = [t for r in ok for t in r["triggers"] if t.get("quote_verified")]
    cs_ok = lambda r: bool((r.get("current_situation") or {}).get("quote_verified"))  # noqa: E731
    pp_any = [r for r in ok if (r.get("previous_procedure") or {}).get("quote_verified")
              and (r.get("previous_procedure") or {}).get("status") not in (None, "null")]
    pp = [r for r in pp_any if r["previous_procedure"].get("status") in
          ("cancelled", "interrupted", "no_bids", "single_bid", "annulled_by_court")]
    mc = [r for r in ok if (r.get("market_consultation") or {}).get("quote_verified")
          and (r.get("market_consultation") or {}).get("held")]
    inh = [r for r in ok if cs_ok(r) and (r["current_situation"].get("incumbent_is_inhouse_company")
                                          or r["current_situation"].get("incumbent_kind") == "inhouse_company"
                                          or INHOUSE_NAMES.search(str(r["current_situation"].get("incumbent") or "")))]
    by_country = collections.defaultdict(lambda: [0, 0])
    for r in ok:
        by_country[r.get("country") or "FI"][0] += 1
        by_country[r.get("country") or "FI"][1] += r in ver
    n = max(1, len(ok))
    p = len(ver) / n
    se = (p * (1 - p) / n) ** 0.5
    return {
        "run_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "command": command,
        "model": MINER_MODEL,
        "miner_version": "v2",
        "tenders": len(rows),
        "errors": len(rows) - len(ok),
        "with_verified_stated_reason": len(ver),
        "share_with_verified_reason": round(p, 3),
        "share_95ci_normal_approx": [round(max(0, p - 1.96 * se), 3), round(min(1, p + 1.96 * se), 3)],
        "llm_said_reason_but_quote_not_verified": sum(1 for r in ok if r["has_stated_reason"] and r not in ver),
        "triggers_returned": sum(len(r["triggers"]) for r in ok),
        "triggers_quote_verified": len(vt),
        "verified_triggers_by_type": dict(collections.Counter(t.get("type") for t in vt).most_common()),
        "verified_triggers_with_upstream_date": sum(1 for t in vt if t.get("upstream_date")),
        "with_verified_incumbent_or_current_state": sum(1 for r in ok if cs_ok(r)),
        "with_reason_or_current_state": sum(1 for r in ok if r in ver or cs_ok(r)),
        "inhouse_incumbents_verified": len(inh),
        "inhouse_incumbent_refs": [r["notice_ref"] for r in inh],
        "previous_procedure_any_verified": len(pp_any),
        "previous_procedure_failed_verified": len(pp),
        "previous_procedure_refs": [r["notice_ref"] for r in pp],
        "market_consultation_verified": len(mc),
        "by_country_tenders_verified": {k: v for k, v in sorted(by_country.items())},
        "mean_chars_sent": round(sum(r.get("chars_sent", 0) for r in ok) / n),
        "cost_usd": round(sum((r.get("usage") or {}).get("cost", 0) or 0 for r in ok), 4),
        "output": f"data/derived/reasons_{tag}.jsonl",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--country", default="FI", help="one code or a comma list")
    ap.add_argument("--limit", type=int, default=60, help="per run; 0 = all")
    ap.add_argument("--per-country", type=int, default=0, help="stratified: this many per country")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--max-cost", type=float, default=1.0, help="USD cap for this output file")
    ap.add_argument("--reuse", nargs="*", default=[], help="other reasons_*.jsonl (v2) to copy matching rows from")
    ap.add_argument("--summary-only", action="store_true")
    args = ap.parse_args()

    countries = [c.strip().upper() for c in args.country.split(",") if c.strip()]
    tag = args.tag or f"{'-'.join(countries)}_{args.limit}_s{args.seed}"
    out_path = DERIVED / f"reasons_{tag}.jsonl"
    command = " ".join(["python -I -X utf8 pipeline/mine_reasons.py"] + [a for a in sys.argv[1:] if a != "--summary-only"])
    DERIVED.mkdir(parents=True, exist_ok=True)

    con = db()
    tenders = sample_tenders(con, countries, args.limit, args.per_country, args.seed)
    want = {str(t["tender_id"]) for t in tenders}

    done: dict[str, dict] = {}
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if "error" not in r:
                done[str(r["tender_id"])] = r
    reused = 0
    for p in args.reuse:
        for line in (ROOT / p).read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            tid = str(r["tender_id"])
            if tid in want and tid not in done and "error" not in r and r.get("miner_version") == "v2":
                r.setdefault("country", countries[0] if len(countries) == 1 else None)
                done[tid] = r
                reused += 1
    # rewrite the file with only good rows (drops earlier errors so they are retried)
    with out_path.open("w", encoding="utf-8") as f:
        for r in done.values():
            f.write(json.dumps(r, default=str, ensure_ascii=False) + "\n")
    spent = sum((r.get("usage") or {}).get("cost", 0) or 0 for r in done.values() if r.get("miner_version") == "v2")
    todo = [t for t in tenders if str(t["tender_id"]) not in done]
    print(f"{len(tenders)} sampled, {len(done)} already done ({reused} reused), {len(todo)} to mine, "
          f"spent so far ${spent:.4f}, cap ${args.max_cost}", flush=True)

    stopped = None
    if not args.summary_only:
        new_cost, new_n = 0.0, 0
        batch = 80
        with cf.ThreadPoolExecutor(args.workers) as ex, out_path.open("a", encoding="utf-8") as f:
            for b in range(0, len(todo), batch):
                chunk = todo[b:b + batch]
                docs = load_docs(con, [str(t["tender_id"]) for t in chunk])
                futs = [ex.submit(mine_one, t, docs[str(t["tender_id"])]) for t in chunk]
                for fut in cf.as_completed(futs):
                    r = fut.result()
                    f.write(json.dumps(r, default=str, ensure_ascii=False) + "\n")
                    f.flush()
                    c = (r.get("usage") or {}).get("cost", 0) or 0
                    new_cost += c
                    new_n += 1
                    done[str(r["tender_id"])] = r
                    if new_n % 20 == 0:
                        print(f"  {new_n}/{len(todo)} mined, run cost ${new_cost:.4f}", flush=True)
                projected = spent + new_cost / max(1, new_n) * len(todo)
                if new_n >= 100 and projected > args.max_cost and stopped is None:
                    stopped = f"projected ${projected:.3f} > cap ${args.max_cost} after {new_n}"
                if spent + new_cost > args.max_cost:
                    stopped = f"spent ${spent + new_cost:.3f} > cap ${args.max_cost}"
                if stopped:
                    print("STOP:", stopped, flush=True)
                    for fu in futs:
                        fu.cancel()
                    break

    rows = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines()]
    summary = summarise(rows, tag, command)
    summary["stopped_early"] = stopped
    ev = EVIDENCE / f"reasons-sample-{tag}.json"
    ev.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
