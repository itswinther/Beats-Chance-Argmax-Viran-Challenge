"""Reason miner: why is this public purchase happening, in the buyer's own words?

For a sample of tenders with documents, build a compact text (notice description, the start
of the main tender documents, and windows around background/trigger words), ask a cheap LLM
for the stated trigger with a verbatim quote, and keep only triggers whose quote is found
verbatim in the text we sent. The LLM extracts; it never scores or predicts.

Run: .venv/Scripts/python.exe -I pipeline/mine_reasons.py --country FI --limit 60
Outputs: data/derived/reasons_<country>_<limit>_s<seed>.jsonl and
         evidence/reasons-sample-<country>-<limit>-s<seed>.json
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import datetime
import json
import re
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from common import DERIVED, DOCS, EVIDENCE, MINER_MODEL, NOTICES, db, openrouter_json  # noqa: E402

TRIGGER_TYPES = [
    "contract_expiry",          # the current/previous contract ends
    "new_building_or_renovation",
    "funding_decision",         # grant, EU fund, budget allocation, loan
    "legal_or_court",           # court/authority ruling, complaint, cancelled earlier tender
    "law_or_regulation",        # new law, directive, compliance deadline
    "organisational_change",    # merger, reform, new unit, outsourcing/insourcing
    "end_of_life_or_capacity",  # equipment/system worn out, unsupported, capacity short
    "strategy_or_programme",    # council/board strategy, plan, programme decision
    "other",
]

# Words that tend to introduce the background of a purchase, several languages.
BACKGROUND = re.compile(
    r"(tausta|nykytila|nykyinen|nykyis|nuläge|current situation|ist-zustand|voimassa oleva|päättyy|uudisrakennu|peruskorja|rahoitu|"
    r"background|current contract|existing contract|expire|new building|renovat|funded by|"
    r"bakgrund|nuvarande|löper ut|nybyggnad|hintergrund|laufende|contexte|marché actuel|"
    r"antecedentes|contexto|kontekst|bakgrunn|nåværende)",
    re.IGNORECASE,
)
MAIN_DOC = re.compile(
    r"(tarjouspyyn|hankintailmoitu|kuvaus|määrittel|specification|invitation|tender doc|"
    r"anbudsförfrågan|förfrågningsunderlag|kravspec|leistungsbeschreibung|cahier|pliego|"
    r"konkurransegrunnlag|description)",
    re.IGNORECASE,
)
SKIP_DOC = re.compile(r"(jyse|yleiset sopimusehdot|general terms|valitusosoitus|hinta|price form)",
                      re.IGNORECASE)

SYSTEM = f"""You analyse public procurement documents. Your only job: find what the buyer itself
says about WHY this purchase is happening now, and what earlier public event led to it.

Return a JSON object:
{{"has_stated_reason": true|false,
  "triggers": [{{
     "type": one of {TRIGGER_TYPES},
     "quote": "an exact span copied character for character from the TEXT, max 300 chars",
     "doc": "the [DOC ...] name the quote is from",
     "upstream_event": "the earlier event in plain English, e.g. 'previous cleaning contract with X ends 31.3.2027'",
     "upstream_date": "YYYY-MM-DD, YYYY-MM or YYYY if the text states it, else null",
     "where_public": "where a supplier could have seen this event before the tender, e.g. 'previous award notice', 'city council decision', 'funding decision', 'building permit'"
  }}],
 "current_situation": {{
     "incumbent": "who provides this today (company, in-house company, own staff) or null",
     "incumbent_is_inhouse_company": true|false|null,
     "current_system_or_asset": "the system/equipment/building being replaced or extended, or null",
     "in_use_since": "YYYY if stated, else null",
     "contract_end": "YYYY-MM-DD, YYYY-MM or YYYY if the current arrangement's end is stated, else null",
     "quote": "exact span supporting the above, max 300 chars, or null"
 }}}}

Rules:
- Sections describing the current state (e.g. 'nykytila', 'current situation', 'nuläge',
  'Ist-Zustand') count as background: use them for current_situation and, when they explain
  the purchase, for triggers.
- Only reasons for THIS procurement. Ignore standard contract terms (termination clauses,
  general terms such as JYSE), appeal instructions, submission deadlines and the contract
  period being procured now.
- The quote must be copied exactly; do not translate or fix it.
- If the text states no reason, return {{"has_stated_reason": false, "triggers": []}}.
- At most 3 triggers. Answer with JSON only."""


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def build_text(desc: str, docs: list[tuple[str, str]], budget: int = 9000) -> str:
    parts = [f"[NOTICE DESCRIPTION]\n{(desc or '')[:1500]}"]
    used = len(parts[0])
    ranked = sorted(
        (d for d in docs if not SKIP_DOC.search(d[0] or "")),
        key=lambda d: (not MAIN_DOC.search(d[0] or ""), len(d[1] or "")),
    )
    for name, text in ranked[:4]:
        text = text or ""
        chunks = [text[:2000]]
        for m in BACKGROUND.finditer(text[2000:200000]):
            s = 2000 + m.start()
            chunks.append(text[max(0, s - 350): s + 450])
            if sum(map(len, chunks)) > 4000:
                break
        block = f"\n[DOC {name}]\n" + "\n...\n".join(chunks)
        if used + len(block) > budget:
            block = block[: max(0, budget - used)]
        parts.append(block)
        used += len(block)
        if used >= budget:
            break
    return "\n".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--country", default="FI")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    con = db()
    con.sql(f"SELECT setseed({(args.seed % 1000) / 1000})")
    sample = con.sql(f"""
        WITH calls AS (
            SELECT tender_id, notice_ref, url, published_at, title, description, buyer_name,
                   buyer_id, cpv_codes,
                   row_number() OVER (PARTITION BY tender_id ORDER BY published_at) rn
            FROM '{NOTICES}'
            WHERE notice_type = 'competition' AND country = '{args.country}'
        ),
        with_docs AS (SELECT DISTINCT tender_id FROM '{DOCS}')
        SELECT c.* EXCLUDE (rn) FROM calls c JOIN with_docs USING (tender_id)
        WHERE rn = 1 ORDER BY hash(c.tender_id::VARCHAR || '{args.seed}') LIMIT {args.limit}
    """).fetchall()
    cols = ["tender_id", "notice_ref", "url", "published_at", "title", "description",
            "buyer_name", "buyer_id", "cpv_codes"]
    tenders = [dict(zip(cols, r)) for r in sample]
    ids = ", ".join(f"'{t['tender_id']}'" for t in tenders)
    docs_by = collections.defaultdict(list)
    for tid, name, text in con.sql(
            f"SELECT tender_id, filename, text FROM '{DOCS}' WHERE tender_id IN ({ids})").fetchall():
        docs_by[str(tid)].append((name, text))

    def work(t: dict) -> dict:
        text = build_text(t["description"], docs_by[str(t["tender_id"])])
        user = (f"TENDER: {t['title']}\nBUYER: {t['buyer_name']}\n"
                f"PUBLISHED: {t['published_at']:%Y-%m-%d}\n\nTEXT:\n{text}")
        try:
            out, usage = openrouter_json(SYSTEM, user)
        except RuntimeError as exc:
            return {**t, "error": str(exc)}
        ntext = norm(text)
        kept = []
        for tr in out.get("triggers", [])[:3]:
            tr["quote_verified"] = bool(tr.get("quote")) and norm(tr["quote"]) in ntext
            kept.append(tr)
        cur = out.get("current_situation") or {}
        if isinstance(cur, dict) and cur.get("quote"):
            cur["quote_verified"] = norm(cur["quote"]) in ntext
        return {**t, "has_stated_reason": bool(out.get("has_stated_reason")),
                "triggers": kept, "current_situation": cur,
                "usage": usage, "chars_sent": len(text)}

    results = []
    with cf.ThreadPoolExecutor(args.workers) as ex:
        for i, r in enumerate(ex.map(work, tenders), 1):
            results.append(r)
            if i % 10 == 0:
                print(f"{i}/{len(tenders)}", flush=True)

    DERIVED.mkdir(parents=True, exist_ok=True)
    tag = f"{args.country}_{args.limit}_s{args.seed}"
    out_path = DERIVED / f"reasons_{tag}.jsonl"
    with out_path.open("w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, default=str, ensure_ascii=False) + "\n")

    ok = [r for r in results if "error" not in r]
    verified = [r for r in ok if any(t["quote_verified"] for t in r["triggers"])]
    types = collections.Counter(t["type"] for r in ok for t in r["triggers"] if t["quote_verified"])
    dated = sum(1 for r in ok for t in r["triggers"] if t["quote_verified"] and t.get("upstream_date"))
    cost = sum((r.get("usage") or {}).get("cost", 0) or 0 for r in ok)
    summary = {
        "run_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "command": f"python -I pipeline/mine_reasons.py --country {args.country} --limit {args.limit} --seed {args.seed}",
        "model": MINER_MODEL,
        "tenders": len(results),
        "errors": len(results) - len(ok),
        "with_verified_stated_reason": len(verified),
        "share_with_verified_reason": round(len(verified) / max(1, len(ok)), 3),
        "llm_said_reason_but_quote_not_verified": sum(
            1 for r in ok if r["has_stated_reason"] and r not in verified),
        "verified_triggers_by_type": dict(types.most_common()),
        "verified_triggers_with_upstream_date": dated,
        "with_verified_incumbent_or_current_state": sum(
            1 for r in ok if (r.get("current_situation") or {}).get("quote_verified")),
        "with_reason_or_current_state": sum(
            1 for r in ok if r in verified or (r.get("current_situation") or {}).get("quote_verified")),
        "inhouse_incumbents": sum(
            1 for r in ok if (r.get("current_situation") or {}).get("incumbent_is_inhouse_company")),
        "cost_usd": round(cost, 4),
        "output": out_path.relative_to(DERIVED.parent.parent).as_posix(),
    }
    ev = EVIDENCE / f"reasons-sample-{tag}.json"
    ev.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
