"""Build the in-house lane: dated cases (signal X -> tender Y) and the explicit rules.

Every quote is checked against a text this lane saved (whitespace-normalised, case-sensitive):
  - signal quotes against evidence/inhouse-2026-11-28/sources/<name>.txt (fetch_sources.py)
  - tender-side quotes ("the buyer names the in-house provider") against Viran's documents.parquet
    or the TED notice text (fetched here and cached in ted_case_notices.json).
quote_verified is True only when the quote is found. A case is dropped if its tender-side link
quote is not found. Writes:
  evidence/inhouse-2026-11-28/cases_verification.json
  data/derived/lanes/inhouse.json   ({"rules": [...], "cases": [...]}, pipeline/contract.py shapes)
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/build_cases.py
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
import sys
import time
import urllib.request

import duckdb

ROOT = pathlib.Path(__file__).resolve().parents[2]
EV = ROOT / "evidence/inhouse-2026-11-28"
EV_REL = "evidence/inhouse-2026-11-28"
LANE = ROOT / "data/derived/lanes/inhouse.json"
NOTICES = (ROOT / "data/viran/notices.parquet").as_posix()
DOCS = (ROOT / "data/viran/documents.parquet").as_posix()
TED_API = "https://api.ted.europa.eu/v3/notices/search"
TED_URL = "https://ted.europa.eu/en/notice/-/detail/{}"
TED_FIELDS = ["publication-number", "notice-title", "buyer-name", "publication-date", "notice-type",
              "description-proc", "description-lot", "additional-information", "estimated-value-lot",
              "buyer-identifier"]

# --- signals: public sources with a date (X) -------------------------------------------------
SIGNALS = {
    "mao_154_2024": dict(
        date="2024-03-15", source_type="court_or_authority",
        source_url="https://www.kkv.fi/uploads/sites/2/paatos-nro-154-2024.pdf",
        title="Market Court MAO 154/2024 (15.3.2024): Vantaa-Kerava wellbeing county had no control over "
              "Sarastia Oy, so its in-house HR/payroll contracts must end 12 months after the ruling is final",
        quote="Markkinaoikeus määrää Vantaan ja Keravan hyvinvointialueen ja Sarastia Oy:n välillä 20.1.2023 "
              "allekirjoitetut Vantaan ja Keravan hyvinvointialueen hallituksen 14.12.2022 tekemään päätökseen "
              "§ 271 perustuvat henkilöstöhallinon tukipalveluja koskevat sopimukset päättymään 12 kuukauden "
              "kuluttua tämän markkinaoikeuden päätöksen lainvoimaiseksi tulosta.",
        date_check="15.03.2024", file="sources/mao_154_2024.txt"),
    "administer_2025_06_23": dict(
        date="2025-06-23", source_type="other_public",
        source_url="https://www.inderes.fi/releases/sisapiiritieto-administer-ja-numera-palvelut-ovat-sopineet-"
                   "sarastian-kunta-asiakkaiden-talous-palkka-ja-ohjelmistoliiketoiminnan-ostamisesta",
        title="Administer Oyj (listed, private) agrees to buy Sarastia's municipal-customer finance, payroll and "
              "software business from in-house company Numera Palvelut: its customers lose their in-house supplier",
        quote="Asiakaskuntaan lukeutuu yli 100 kaupunkia ja kuntaa, suurista pieniin.",
        date_check="23.6.2025", file="sources/administer_numera_2025-06-23.txt"),
    "he_2026_02_05": dict(
        date="2026-02-05", source_type="law_or_regulation",
        source_url="https://valtioneuvosto.fi/-/1410877/hallitus-esittaa-lisaa-kilpailua-julkisiin-hankintoihin",
        title="Government proposal (press release 5.2.2026): a buyer must own at least 10 % of an in-house "
              "company to keep buying from it without tendering",
        quote="Hallitus esittää, että hankintayksikön tulisi jatkossa omistaa vähintään 10 prosenttia "
              "yhtiömuotoisesta sidosyksiköstä, jotta hankintayksikkö voisi hyödyntää sidosyksiköitä "
              "tarvitsemiensa palvelujen ostamisessa.",
        date_check="5.2.2026", file="sources/he_press_2026-02-05.txt"),
    "law_2026_06_16": dict(
        date="2026-06-16", source_type="law_or_regulation",
        source_url="https://valtioneuvosto.fi/-/1410877/uusi-hankintalaki-voimaan-lisaa-kilpailua-julkisiin-hankintoihin",
        title="Procurement law amendment confirmed 16.6.2026 (in force 18.6.2026): existing in-house contracts "
              "below the 10 % ownership rule may run only until 30.6.2027 (exceptions to 2030)",
        quote="Olemassa olevia sidosyksiköitä voidaan hyödyntää omistusosuudesta riippumatta 30.6.2027 saakka.",
        date_check="16.6.2026", file="sources/law_press_2026-06-16.txt"),
}

# --- cases: hand-reviewed from scan_hits.jsonl (Viran) and ted_fulltext.json (TED) -----------
# link: where the buyer names the in-house provider as its current supplier (verified verbatim).
CASES = [
    dict(case_id="inhouse-vantaa-kerava-payroll", rule_id="inhouse-court-ends-inhouse", signal="mao_154_2024",
         ted="779282-2024", buyer_id="3221356-1",
         link=dict(kind="signal_text", file="sources/mao_154_2024.txt",
                   quote="Sarastia Oy on ollut ainoa tuottaja, joka on pystynyt tarjoamaan hankintayksikölle "
                         "palkanlaskentapalvelut ja niiden käyttöönottoprojektin"),
         tender_check="Palkanlaskentapalvelusta, Palkanlaskentajärjestelmästä ja HR-järjestelmäkokonaisuudesta palveluna",
         why="Same buyer, same service. The ruling says Sarastia supplied the county's payroll services and their "
             "implementation project in-house; 279 days later the county tenders exactly that (payroll service, "
             "payroll system, HR system, implementation project). The TED notice itself does not name Sarastia, "
             "so the link is by buyer + subject + timing (KKV->MAO->tender), not by the notice text."),
    dict(case_id="inhouse-luhva-payroll", rule_id="inhouse-court-ends-inhouse", signal="mao_154_2024",
         ted="633631-2025", buyer_id="3221347-3",
         link=dict(kind="ted", pub="595914-2025",
                   quote="Länsi-Uudenmaan hyvinvointialueen palkka- ja matka- sekä kululaskupalvelut ovat "
                         "ulkoistettu tällä hetkellä Sarastia Oy:lle."),
         tender_check="HR- ja palkkajärjestelmän sekä palveluiden ulkoistuksen hankinta",
         why="Spill-over of the same ruling: another wellbeing county with a small stake in the same in-house "
             "company (Sarastia) for the same service. Its market consultation (TED 595914-2025, 12.9.2025) says "
             "payroll is currently outsourced to Sarastia; the call followed on 29.9.2025."),
    dict(case_id="inhouse-kauniainen-payroll", rule_id="inhouse-provider-privatised", signal="administer_2025_06_23",
         ted="385220-2026", viran_ref="ted:FI:385220-2026",
         link=dict(kind="viran_doc", notice_ref="ted:FI:385220-2026",
                   filename="Liite 1 Hankinnan kohteen kuvaus palkanlaskentapalvelu ja HR-järjestelmä.pdf",
                   quote="Lisäksi osa palkanlaskentapalveluista ostetaan Sarastia Oy:ltä."),
         tender_check="Palkanlaskentapalveluiden ulkoistaminen",
         why="Kauniainen buys part of its payroll from Sarastia; after Sarastia's municipal payroll business was "
             "sold to a private company the in-house basis is gone, and the city tenders payroll + HR system "
             "(with transfer of staff) 346 days after the sale was announced."),
    dict(case_id="inhouse-siun-tyoterveys-finance-hr", rule_id="inhouse-law-transition", signal="he_2026_02_05",
         ted="248174-2026", viran_ref="ted:FI:384183-2026",
         link=dict(kind="viran_doc", notice_ref="ted:FI:384183-2026", filename="Lähtötilannekuvaus.docx",
                   quote="Raindance Nykyinen palveluntarjoaja, Meita Oy"),
         tender_check="Talous- ja henkilöstöhallinnon palvelut, Siun työterveys Oy",
         why="Siun työterveys Oy buys finance and HR from in-house company Meita (Meidän IT ja talous Oy); its own "
             "tender documents name Meita as the current provider. First call 13.4.2026 (TED 248174-2026), "
             "cancelled and re-tendered 4.6.2026 (TED 384183-2026, the one in Viran's set)."),
    dict(case_id="inhouse-polkka-finance-hr", rule_id="inhouse-law-transition", signal="he_2026_02_05",
         ted="367882-2026",
         link=dict(kind="ted", pub="200932-2026",
                   quote="Polkan talous- ja henkilöstöhallinnon palvelut on ulkoistettu tällä hetkellä Meidän IT ja "
                         "Talous Oy:lle."),
         tender_check="Talous- ja henkilöstöhallinnon kokonaispalveluiden hankinta",
         why="Polkka's market consultation (TED 200932-2026, 24.3.2026) says finance and HR are currently "
             "outsourced to in-house company Meita; the call followed on 29.5.2026."),
    dict(case_id="inhouse-taivassalo-ict", rule_id="inhouse-law-transition", signal="law_2026_06_16",
         ted="757560-2026", buyer_id="0139991-4",
         link=dict(kind="ted", pub="757560-2026",
                   quote="Tilaaja on jo vuosia hankkinut hankinnan kohteena olevia palveluita mm. Tiera Oy:ltä, "
                         "mutta hankintalainsäädännön muuttuessa, Taivassalon on haettava itselleen uusi "
                         "palveluntuottaja. Nykyinen palvelusopimus Tieran kanssa on irtisanottu, ja sopimus "
                         "päättyy 30.6.2027."),
         tender_check="ICT-peruspalveluiden hankinta",
         why="The buyer says it in its own call: it bought these ICT services from in-house company Tiera, the "
             "law change forces a new supplier, and the Tiera contract ends 30.6.2027 (the law's deadline)."),
    dict(case_id="inhouse-sastamala-ict", rule_id="inhouse-law-transition", signal="law_2026_06_16",
         ted="688870-2026", buyer_id="0144411-3",
         link=dict(kind="ted", pub="688870-2026",
                   quote="Hankintarenkaalla on tällä hetkellä käytössä Tiera Oy:n (entinen Kuntien Tiera) "
                         "tarjoamat käyttäjätukipalvelut"),
         tender_check="perustietotekniikkapalvelut",
         why="Sastamala-Punkalaidun buying ring currently gets service desk, server and M365 services from "
             "in-house company Tiera; it tenders the same basic ICT services 112 days after the law was confirmed."),
    dict(case_id="inhouse-provincia-ict", rule_id="inhouse-law-transition", signal="law_2026_06_16",
         ted="697831-2026", viran_ref="ted:FI:697831-2026",
         link=dict(kind="ted", pub="697831-2026",
                   quote="Yhteistyö nykyisen palveluntarjoajamme Meidän IT ja Talous Oy:n (Meita) kanssa päättyy "
                         "kesällä 2027."),
         tender_check="ICT-, asiantuntija- ja kehityspalvelut",
         why="Market consultation (PIN), not yet the call: Provincia's ICT comes from in-house company Meita and "
             "that cooperation ends in summer 2027, the law's 30.6.2027 deadline. EUR 1.6M estimated."),
]

RULES = [
    dict(rule_id="inhouse-law-transition", name="In-house contract must end by 30.6.2027",
         trigger_type="inhouse",
         upstream_source="State Treasury register of in-house contracts continued by exception "
                         "(tutkihallintoa.fi, Power BI, 3,311 contracts); buyers' own documents naming an in-house "
                         "provider; procurement law amendment (confirmed 16.6.2026, in force 18.6.2026)",
         logic="IF a buyer buys service S from an in-house company it owns less than 10 % of (it names the "
               "company as current provider in any notice or document, or it is on the State Treasury register) "
               "THEN expect a market consultation or call for tenders for S from that buyer before the contract "
               "must end: 30.6.2027, or the register's 'target date' (up to 30.6.2030) when the contract is on "
               "the exception register."),
    dict(rule_id="inhouse-provider-privatised", name="In-house supplier sold to a private company",
         trigger_type="inhouse",
         upstream_source="Stock exchange releases (e.g. Administer Oyj 23.6.2025, 16.10.2025), KKV merger "
                         "approvals; follow-up VEAT 'transition' notices on TED/Hilma",
         logic="IF an in-house company sells the business that serves public owners to a private buyer "
               "THEN every public customer of that business loses the in-house basis and must tender the "
               "service; expect a short VEAT/direct award for a transition period, then a call for tenders "
               "for S, typically within 12-18 months of the announcement."),
    dict(rule_id="inhouse-court-ends-inhouse", name="Court or KKV ends an in-house purchase",
         trigger_type="inhouse",
         upstream_source="Market Court (MAO) and KHO decisions, KKV proposals (kkv.fi)",
         logic="IF the Market Court (or KHO, on a KKV proposal) rules that a minority owner cannot buy service "
               "S from in-house company C without tendering THEN expect (a) that buyer to tender S within the "
               "end date the court sets (here 12 months), and (b) other minority owners buying S from C to "
               "follow, within 6-18 months."),
]

PLAYBOOK_COMMON = [  # wording of pipeline/contract.py PLAYBOOK_STEPS where one fits
    "Check this contract in the State Treasury in-house list",
    "Set a Hilma alert on this buyer and check its procurement plan",
    "Watch for the market consultation or PIN and register when it opens",
    "Answer the RFI or comment on the draft documents",
    "Line up references and partners",
    "Bid / no-bid when the call is published",
]
PLAYBOOK_INHOUSE = [  # in-house specific, free text
    "Prepare the staff transfer (liikkeenluovutus) terms and the data migration out of the in-house "
    "systems (e.g. Sarastia 365, Raindance, Populus): Kauniainen's call includes a staff transfer",
    "Watch for the transition VEAT (direct award to the old provider for a few months): it dates the real call",
]
PLAYBOOK = {
    "inhouse-law-transition": PLAYBOOK_COMMON + PLAYBOOK_INHOUSE,
    "inhouse-provider-privatised": PLAYBOOK_COMMON[1:] + PLAYBOOK_INHOUSE,
    "inhouse-court-ends-inhouse": ["Check whether the ruling is final"] + PLAYBOOK_COMMON[1:] + PLAYBOOK_INHOUSE,
}
FOUND_BY = {
    "inhouse-law-transition": "Hand-built from the 2026 procurement law amendment (in force 18.6.2026) and the "
                              "State Treasury register; cases found by a one-pass text scan of Viran's documents "
                              "and a TED full-text search for in-house provider names",
    "inhouse-provider-privatised": "Hand-built from Administer Oyj's 23.6.2025 release; cases and flags found by "
                                   "TED full-text search for 'Sarastia'/'Numera'",
    "inhouse-court-ends-inhouse": "Hand-built from Market Court decision 154/2024 (KKV v. Vantaa-Kerava)",
}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def ted_fetch(pubs: list[str]) -> dict:
    cache_p = EV / "ted_case_notices.json"
    cache = json.loads(cache_p.read_text(encoding="utf-8")) if cache_p.exists() else {}
    for pn in pubs:
        if pn in cache:
            continue
        body = {"query": f"publication-number={pn}", "fields": TED_FIELDS, "limit": 5}
        req = urllib.request.Request(TED_API, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.load(r)
        n = res["notices"][0]
        n.pop("links", None)
        for k, v in list(n.items()):
            if isinstance(v, dict) and ("fin" in v or "swe" in v):
                n[k] = {lang: v[lang] for lang in ("fin", "swe") if lang in v}
        cache[pn] = n
        time.sleep(1.1)
    cache_p.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return cache


def txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):
        v = v.get("fin") or v.get("swe") or ""
    if isinstance(v, list):
        return " ".join(txt(x) for x in v)
    return str(v)


def ted_text(n: dict) -> str:
    return norm(" ".join(txt(n.get(k)) for k in ("notice-title", "description-proc", "description-lot",
                                                  "additional-information")))


def main() -> int:
    con = duckdb.connect()
    pubs = sorted({c["ted"] for c in CASES} | {c["link"]["pub"] for c in CASES if c["link"]["kind"] == "ted"})
    ted = ted_fetch(pubs)
    src_text = {k: norm((EV / s["file"]).read_text(encoding="utf-8")) for k, s in SIGNALS.items()}

    verification, cases, dropped = [], [], []
    for c in CASES:
        s = SIGNALS[c["signal"]]
        n = ted[c["ted"]]
        y = n["publication-date"][:10]
        x = s["date"]
        sig_ok = norm(s["quote"]) in src_text[c["signal"]]
        date_ok = s["date_check"] in src_text[c["signal"]]
        lk = c["link"]
        if lk["kind"] == "ted":
            hay = ted_text(ted[lk["pub"]])
            where = f"TED {lk['pub']} notice text"
        elif lk["kind"] == "viran_doc":
            row = con.execute(f"SELECT string_agg(text, ' ') FROM '{DOCS}' WHERE notice_ref IN "
                              f"(SELECT notice_ref FROM '{NOTICES}' WHERE tender_id = (SELECT tender_id FROM "
                              f"'{NOTICES}' WHERE notice_ref = ? LIMIT 1)) AND filename = ?",
                              [lk["notice_ref"], lk["filename"]]).fetchone()
            if not row or row[0] is None:  # documents are keyed by tender_id; match on it directly
                row = con.execute(f"SELECT string_agg(text, ' ') FROM '{DOCS}' WHERE tender_id = (SELECT tender_id "
                                  f"FROM '{NOTICES}' WHERE notice_ref = ? LIMIT 1) AND filename = ?",
                                  [lk["notice_ref"], lk["filename"]]).fetchone()
            hay = norm(row[0] if row else "")
            where = f"Viran documents.parquet, {lk['notice_ref']} / {lk['filename']}"
        else:
            hay = norm((EV / lk["file"]).read_text(encoding="utf-8"))
            where = lk["file"]
        link_ok = norm(lk["quote"]) in hay
        tender_ok = norm(c["tender_check"]).lower() in ted_text(n).lower()

        viran_date = viran_tid = None
        ref = c.get("viran_ref") or f"ted:FI:{c['ted']}"
        r = con.execute(f"SELECT tender_id::VARCHAR, min(published_at)::DATE FROM '{NOTICES}' WHERE tender_id = "
                        f"(SELECT tender_id FROM '{NOTICES}' WHERE notice_ref = ? LIMIT 1) GROUP BY 1", [ref]).fetchone()
        if r:
            viran_tid, viran_date = r[0], r[1].isoformat()
        lead = (dt.date.fromisoformat(y) - dt.date.fromisoformat(x)).days
        v = {"case_id": c["case_id"], "signal_quote_found": sig_ok, "signal_date_found_in_source": date_ok,
             "link_quote": lk["quote"], "link_quote_where": where, "link_quote_found": link_ok,
             "tender_subject_found": tender_ok, "tender_notice_type": n.get("notice-type"),
             "viran_tender_id": viran_tid, "viran_earliest_date": viran_date}
        verification.append(v)
        if not (link_ok and tender_ok and date_ok):
            dropped.append(c["case_id"])
            continue
        val = n.get("estimated-value-lot")
        try:
            value = float(val[0]) if isinstance(val, list) and val else None
        except (TypeError, ValueError):
            value = None
        ntype = n.get("notice-type")
        title = txt(n.get("notice-title"))
        if ntype in ("pin-only", "pmc"):
            title = "[market consultation, call not yet published] " + title
        bid = c.get("buyer_id") or (n.get("buyer-identifier") or [None])[0]
        cases.append({
            "case_id": c["case_id"], "rule_id": c["rule_id"],
            "signal": {"date": x, "source_type": s["source_type"], "source_url": s["source_url"],
                       "title": s["title"], "quote": s["quote"] if sig_ok else None,
                       "quote_verified": True if sig_ok else None},
            "tender": {"date": y, "notice_ref": f"ted:FI:{c['ted']}", "url": TED_URL.format(c["ted"]),
                       "title": title, "buyer": txt(n.get("buyer-name")), "buyer_id": bid, "value_eur": value},
            "lead_days": lead,
            "viran_earliest_date": viran_date,
            "lead_vs_viran_days": ((dt.date.fromisoformat(viran_date) - dt.date.fromisoformat(x)).days
                                   if viran_date else None),
            "link_reason": f"{c['why']} Buyer's words ({where}): \"{lk['quote']}\"",
            "evidence_path": f"{EV_REL}/cases_verification.json",
        })

    bt_p = EV / "backtest_register.json"
    bt = json.loads(bt_p.read_text(encoding="utf-8")) if bt_p.exists() else None
    rules = []
    for r in RULES:
        r = dict(r)
        r["playbook"] = PLAYBOOK[r["rule_id"]]
        r["found_by"] = FOUND_BY[r["rule_id"]]
        r["beats_chance"] = None
        r["case_ids"] = [c["case_id"] for c in cases if c["rule_id"] == r["rule_id"]]
        r["status"], r["backtest"] = "candidate", None
        if r["rule_id"] == "inhouse-law-transition" and bt and bt.get("contract_backtest"):
            b = {**bt["contract_backtest"], "evidence_path": f"{EV_REL}/backtest_register.json"}
            r["backtest"] = b
            r["status"] = "backtested"
            r["beats_chance"] = bool(b["lift"] >= 1.5 and b.get("control_max") is not None
                                     and b["hits"] > b["control_max"])
        rules.append(r)

    (EV / "cases_verification.json").write_text(json.dumps(
        {"run_at": dt.datetime.now().isoformat(timespec="seconds"),
         "method": "quotes compared after collapsing whitespace; case-sensitive substring match",
         "cases": verification, "dropped": dropped}, indent=1, ensure_ascii=False), encoding="utf-8")
    LANE.parent.mkdir(parents=True, exist_ok=True)
    LANE.write_text(json.dumps({"rules": rules, "cases": cases}, indent=1, ensure_ascii=False), encoding="utf-8")
    for v in verification:
        print(v["case_id"], "sig", v["signal_quote_found"], "date", v["signal_date_found_in_source"],
              "link", v["link_quote_found"], "subject", v["tender_subject_found"], v["tender_notice_type"],
              "viran", v["viran_earliest_date"])
    print(f"{len(cases)} cases, {len(rules)} rules; dropped {dropped}")
    return 0 if cases else 1


if __name__ == "__main__":
    sys.exit(main())
