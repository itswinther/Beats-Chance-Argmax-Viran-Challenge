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

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from redact import redact_obj  # noqa: E402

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
    "kkv_vantaa_2023_05_23": dict(
        date="2023-05-23", source_type="court_or_authority",
        source_url="https://www.verkkouutiset.fi/a/kkv-sarastia-hankinta-olisi-pitanyt-kilpailuttaa/",
        title="KKV asks the Market Court (23.5.2023) to end Vantaa-Kerava wellbeing county's in-house HR/payroll "
              "contracts with Sarastia Oy 12 months after a final ruling",
        quote="KKV esittää, että markkinaoikeus määrää hankintasopimusten sopimuskaudet päättymään 12 kuukauden "
              "kuluttua tuomioistuimen antamasta lainvoimaisesta päätöksestä.",
        date_check="23.5.2023", file="sources/kkv_proposal_vantaa_news_2023-05-23.txt"),
    "kkv_isonkyro_2022_07_01": dict(
        date="2022-07-01", source_type="court_or_authority",
        source_url="https://www.kkv.fi/uploads/sites/2/r-2021-60-1192.pdf",
        title="KKV proposal to the Market Court (1.7.2022): Isonkyrö bought school transport (EUR 1.6M) without "
              "tendering; KKV asks for ineffectiveness and a fine",
        quote="Kilpailu- ja kuluttajavirasto esittää, että markkinaoikeus määrää hankintapäätöksen perusteella tehdyn "
              "palvelusopimuksen tehottomaksi vielä täyttämättä olevien sopimusvelvoitteiden osalta ja kumoaa "
              "hankintapäätöksen",
        date_check="1.7.2022", file="sources/kkv_proposal_isonkyro_2022-07-01.txt"),
    "luhva_pmc_2025_09_12": dict(
        date="2025-09-12", source_type="ted_prior_information",
        source_url="https://ted.europa.eu/en/notice/-/detail/595914-2025",
        title="Länsi-Uusimaa wellbeing county's market consultation (TED 595914-2025): HR and payroll system and "
              "outsourced services; payroll is currently outsourced to Sarastia Oy",
        quote="Länsi-Uudenmaan hyvinvointialueen palkka- ja matka- sekä kululaskupalvelut ovat ulkoistettu tällä "
              "hetkellä Sarastia Oy:lle.",
        date_check="Sarastia Oy", ted="595914-2025"),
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
    # Buyer-specific signals (owner check 28.11: the law names no buyer, so it is context, not the signal).
    # A register row is public from max(filing date, REGISTER_PUBLIC); see register_signal().
    "register_taivassalo": dict(kind="register", buyer="Taivassalo", provider="Tiera Oy"),
    "register_sastamala": dict(kind="register", buyer="Sastamala", provider="Tiera Oy"),
    "polkka_pmc_2026_03_24": dict(
        date="2026-03-24", source_type="ted_prior_information",
        source_url="https://ted.europa.eu/en/notice/-/detail/200932-2026",
        title="Polkka's own market consultation (TED 200932-2026): finance and HR services, currently outsourced "
              "to in-house company Meita (Meidän IT ja Talous Oy)",
        quote="Polkan talous- ja henkilöstöhallinnon palvelut on ulkoistettu tällä hetkellä Meidän IT ja "
              "Talous Oy:lle.",
        date_check="Meidän IT", ted="200932-2026"),
}

# When the register's filed rows were public. The filing date is not a publication date. The register page
# (tutkihallintoa.fi) has JSON-LD datePublished 2026-06-16 and dateModified 2026-10-02, and from that version
# on says "Ilmoittamisaika päättyi 30.9.2026" above the embedded report of filed contracts. Rows may have been
# visible earlier (rolling publication), but no dated source shows it, so we use 2.10.2026, the earliest date
# a saved, dated source shows the filed register. Yrittäjät reported the totals on 8.10.2026 (sources_dated/).
REGISTER_PUBLIC = "2026-10-02"
REGISTER_PAGE = "https://www.tutkihallintoa.fi/julkiset-hankinnat/poikkeuksellisesti-jatkettavat-sidosyksikkosopimukset/"
REGISTER_DATE_SRC = dict(file="sources_dated/register_page.txt", check="dateModified: 2026-10-02T",
                         check2="Ilmoittamisaika päättyi 30.9.2026")
# register buyer names per case (for the register row in each case's timeline)
REGISTER_BUYERS = {
    "inhouse-taivassalo-ict": ["Taivassalo"],
    "inhouse-sastamala-ict": ["Sastamala", "Punkalaidun", "Sastamalan Ruoka- ja Puhtauspalvelut Oy"],
    "inhouse-polkka-finance-hr": ["Polkka - Pohjois-Karjalan tukipalvelut oy"],
    "inhouse-siun-tyoterveys-finance-hr": ["Siun työterveys Oy"],
    "inhouse-provincia-ict": [],
}
LAW_CONTEXT = ("Context, not the signal: the government proposal of 5.2.2026 (a buyer must own >= 10 % of an "
               "in-house company) and the law in force 18.6.2026 (contracts end by 30.6.2027, by exception 2030) "
               "name no buyer.")
# Law cases with no buyer-specific public fact before their tender. Held out of the lane (not deleted) until
# the owner decides; set HOLD = {} to restore them with the 5.2.2026 law signal.
HOLD = {
    "inhouse-siun-tyoterveys-finance-hr":
        "no buyer-specific public fact before the first call (13.4.2026): the call's TED text does not name Meita, "
        "and the register row was filed 10.9.2026, after both calls",
    "inhouse-provincia-ict":
        "no buyer-specific public fact naming Meita before the PIN (9.10.2026): Provincia Oy has no register row, "
        "and its earlier PIN 444044-2026 (29.6.2026, basic ICT) does not name Meita",
    "inhouse-sastamala-ict":
        "owner cut Sat 23:20: the register row (public by 2.10.2026) came only 4 days before the call (6.10.2026), and "
        "Viran's set already had the buyer's RFI of 20.5.2026, 135 days before our signal",
}
CLASS_EN = {"ICT-palvelut (CPV 48, 72)": "ICT services", "Taloushallinto (CPV 66, 79)": "finance services",
            "Henkilöstöhallinto (CPV 79)": "HR services", "Muu": "other services"}
PLAN_EN = {"Kilpailutus": "tender", "Muu": "other", "Omistusjärjestelyn muutos": "change of ownership",
           "Oma tuotanto": "own production"}


def fi_date(iso: str | None) -> str:
    if not iso:
        return "none"
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.day}.{d.month}.{d.year}"


def pct(v) -> str:
    """Register ownership is a fraction (Hyvil Oy, owned by 24 counties, shows 0.0417)."""
    return f"{float(v) * 100:.3g} %"


def register_rows(buyers: list[str]) -> list[dict]:
    reg = json.loads((EV / "register_raw.json").read_text(encoding="utf-8"))
    return [r for r in reg["rows"] if r.get("Hankintayksikkö") in buyers]


def register_line(r: dict) -> str:
    return (f"{r['Hankintayksikkö']}: {r['Sopimuksen nimi'].strip()!r} from {r['Sidosyksikkö']} "
            f"({CLASS_EN.get(r['Palvelu- tai hankintaluokka'], r['Palvelu- tai hankintaluokka'])}, ownership "
            f"{pct(r['Omistusosuus, (%)'])}, EUR {r.get('Sopimuksen arvo (* arvio)') or 0:,.0f}, planned: "
            f"{PLAN_EN.get(r.get('Suunniteltu korvaava ratkaisu'), r.get('Suunniteltu korvaava ratkaisu'))}, "
            f"target {fi_date(r.get('Korvaavan ratkaisun tavoiteaikataulu'))}, filed "
            f"{fi_date(r.get('Ilmoitus saapunut'))})")


def register_signal(s: dict) -> tuple[dict, str]:
    """A signal from the buyer's own register rows with this provider: date = max(filing, REGISTER_PUBLIC)."""
    rows = [r for r in register_rows([s["buyer"]]) if r["Sidosyksikkö"] == s["provider"]]
    tend = [r for r in rows if r.get("Suunniteltu korvaava ratkaisu") == "Kilpailutus"] or rows
    filed = max(r["Ilmoitus saapunut"] for r in tend)
    top = max(tend, key=lambda r: r.get("Sopimuksen arvo (* arvio)") or 0)
    cls = CLASS_EN.get(top["Palvelu- tai hankintaluokka"], top["Palvelu- tai hankintaluokka"])
    eur = sum(r.get("Sopimuksen arvo (* arvio)") or 0 for r in tend)
    targets = sorted({r.get("Korvaavan ratkaisun tavoiteaikataulu") or "" for r in tend})
    title = (f"State Treasury register: {s['buyer']}, {cls} from {s['provider']}, ownership "
             f"{pct(top['Omistusosuus, (%)'])}, planned: tender (target {', '.join(fi_date(t) for t in targets)}); "
             f"{len(tend)} contracts, EUR {eur:,.0f}; filed {fi_date(filed)}, register public by "
             f"{fi_date(REGISTER_PUBLIC)}")
    sig = dict(date=max(filed, REGISTER_PUBLIC), source_type="inhouse_register", source_url=REGISTER_PAGE,
               title=title, quote=norm(top["Sopimuksen nimi"]), filed=filed,
               date_check=REGISTER_DATE_SRC["check"], file=REGISTER_DATE_SRC["file"])
    hay = norm(" | ".join(" ".join(str(v) for v in r.values() if v is not None) for r in rows))
    return sig, hay

# --- cases: hand-reviewed from scan_hits.jsonl (Viran) and ted_fulltext.json (TED) -----------
# link: where the buyer names the in-house provider as its current supplier (verified verbatim).
CASES = [
    dict(case_id="inhouse-vantaa-kerava-payroll", rule_id="inhouse-court-ends-inhouse", signal="kkv_vantaa_2023_05_23",
         ted="779282-2024", buyer_id="3221356-1", tender_quote=False,
         link=dict(kind="signal_text", file="sources/mao_154_2024.txt",
                   quote="Sarastia Oy on ollut ainoa tuottaja, joka on pystynyt tarjoamaan hankintayksikölle "
                         "palkanlaskentapalvelut ja niiden käyttöönottoprojektin"),
         tender_check="Palkanlaskentapalvelusta, Palkanlaskentajärjestelmästä ja HR-järjestelmäkokonaisuudesta palveluna",
         why="Same buyer, same service. KKV's proposal (23.5.2023) asked the Market Court to end the county's in-house "
             "HR/payroll contracts with Sarastia; the Market Court agreed on 15.3.2024 (MAO 154/2024, context), and its "
             "decision says Sarastia supplied the county's payroll services and their implementation project. The county "
             "then tenders exactly that (payroll service, payroll system, HR system, implementation project). The TED "
             "notice itself does not name Sarastia, so the link is buyer + subject + timing, not the notice text."),
    dict(case_id="inhouse-luhva-payroll", rule_id="inhouse-court-ends-inhouse", signal="luhva_pmc_2025_09_12",
         ted="633631-2025", buyer_id="3221347-3", quote_in="TED 595914-2025, the buyer's market consultation for this call",
         link=dict(kind="ted", pub="595914-2025",
                   quote="Länsi-Uudenmaan hyvinvointialueen palkka- ja matka- sekä kululaskupalvelut ovat "
                         "ulkoistettu tällä hetkellä Sarastia Oy:lle."),
         tender_check="HR- ja palkkajärjestelmän sekä palveluiden ulkoistuksen hankinta",
         why="The documented first notice is the county's own market consultation (TED 595914-2025, 12.9.2025), "
             "which says payroll is currently outsourced to Sarastia; the call followed on 29.9.2025. Context only: "
             "the Market Court had ruled on 15.3.2024 (MAO 154/2024) that another wellbeing county with a tiny stake "
             "in Sarastia had no control over it, the same position LUHVA was in."),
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
         quote_in="Viran documents of the re-tender TED 384183-2026, whose notice says its documents are unchanged from the first call",
         link=dict(kind="viran_doc", notice_ref="ted:FI:384183-2026", filename="Lähtötilannekuvaus.docx",
                   quote="Raindance Nykyinen palveluntarjoaja, Meita Oy"),
         tender_check="Talous- ja henkilöstöhallinnon palvelut, Siun työterveys Oy",
         why="Siun työterveys Oy buys finance and HR from in-house company Meita (Meidän IT ja talous Oy); its own "
             "tender documents name Meita as the current provider. First call 13.4.2026 (TED 248174-2026), "
             "cancelled and re-tendered 4.6.2026 (TED 384183-2026, the one in Viran's set)."),
    dict(case_id="inhouse-polkka-finance-hr", rule_id="inhouse-law-transition", signal="polkka_pmc_2026_03_24",
         ted="367882-2026", quote_in="TED 200932-2026, the buyer's market consultation for this call",
         link=dict(kind="ted", pub="200932-2026",
                   quote="Polkan talous- ja henkilöstöhallinnon palvelut on ulkoistettu tällä hetkellä Meidän IT ja "
                         "Talous Oy:lle."),
         tender_check="Talous- ja henkilöstöhallinnon kokonaispalveluiden hankinta",
         why="Polkka's own market consultation (TED 200932-2026, 24.3.2026) is the first buyer-specific public "
             "fact: it says finance and HR are currently outsourced to in-house company Meita; the call followed on "
             "29.5.2026. It is also the first notice Viran could see, so the lead over Viran is 0."),
    dict(case_id="inhouse-taivassalo-ict", rule_id="inhouse-law-transition", signal="register_taivassalo",
         ted="757560-2026", buyer_id="0139991-4",
         link=dict(kind="ted", pub="757560-2026",
                   quote="Tilaaja on jo vuosia hankkinut hankinnan kohteena olevia palveluita mm. Tiera Oy:ltä, "
                         "mutta hankintalainsäädännön muuttuessa, Taivassalon on haettava itselleen uusi "
                         "palveluntuottaja. Nykyinen palvelusopimus Tieran kanssa on irtisanottu, ja sopimus "
                         "päättyy 30.6.2027."),
         tender_check="ICT-peruspalveluiden hankinta",
         why="The first buyer-specific public fact is Taivassalo's own register row: filed 30.9.2026 and public "
             "on the State Treasury register page by 2.10.2026. The call (2.11.2026) then says it: it bought these "
             "ICT services from in-house company Tiera, the law change forces a new supplier, and the Tiera "
             "contract ends 30.6.2027."),
    dict(case_id="inhouse-sastamala-ict", rule_id="inhouse-law-transition", signal="register_sastamala",
         ted="688870-2026", buyer_id="0144411-3",
         link=dict(kind="ted", pub="688870-2026",
                   quote="Hankintarenkaalla on tällä hetkellä käytössä Tiera Oy:n (entinen Kuntien Tiera) "
                         "tarjoamat käyttäjätukipalvelut"),
         tender_check="perustietotekniikkapalvelut",
         why="Sastamala-Punkalaidun buying ring currently gets service desk, server and M365 services from "
             "in-house company Tiera. Its own request for information (TED 343340-2026, 20.5.2026) came first but does "
             "not name Tiera; the first public fact naming Sastamala as a Tiera customer is its register row (filed "
             "23.9.2026, public by 2.10.2026), 4 days before the call. Viran saw the RFI 135 days before that, so "
             "this case shows no lead over Viran."),
    dict(case_id="inhouse-provincia-ict", rule_id="inhouse-law-transition", signal="he_2026_02_05",
         ted="697831-2026", viran_ref="ted:FI:697831-2026",
         link=dict(kind="ted", pub="697831-2026",
                   quote="Yhteistyö nykyisen palveluntarjoajamme Meidän IT ja Talous Oy:n (Meita) kanssa päättyy "
                         "kesällä 2027."),
         tender_check="ICT-, asiantuntija- ja kehityspalvelut",
         why="Market consultation (PIN), not yet the call: Provincia's ICT comes from in-house company Meita and "
             "that cooperation ends in summer 2027, the law's 30.6.2027 deadline. EUR 1.6M estimated."),
]

CASES.append(
    dict(case_id="inhouse-isonkyro-school-transport", rule_id="inhouse-court-ends-inhouse", signal="kkv_isonkyro_2022_07_01",
         ted="515267-2022",
         link=dict(kind="ted_xml", pub="515267-2022",
                   quote="Isonkyrön kunnan sivistyspalvelut pyytää tarjouksia esi- ja perusopetuksen sekä lukion "
                         "oppilaiden koulukuljetuksista kunnan tarpeisiin."),
         tender_check="Koulukuljetukset, Isonkyrön kunta",
         context=dict(file="sources/kkv_report_2023.txt",
                      quote="Isonkyrön kunta päätti kuitenkin markkinaoikeusprosessin aikana itse päättää "
                            "ostopalvelusopimuksen jo joulukuussa 2022 ja kilpailuttaa koulukuljetukset"),
         why="KKV's proposal says Isonkyrö bought school transport (EUR 1.6M) without a tender; the municipality "
             "published a PIN on 17.8.2022 (TED 450235-2022) and the call on 21.9.2022, and KKV's 2023 report "
             "confirms it ended the old contract and tendered the school transport during the court case."))

RULES = [
    dict(rule_id="inhouse-law-transition", name="Register lists in-house contract to go to tender",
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
    dict(rule_id="inhouse-court-ends-inhouse", name="KKV proposal to the Market Court, then a re-tender",
         trigger_type="inhouse",
         upstream_source="KKV proposals to the Market Court (kkv.fi news and decision PDFs), Market Court and KHO "
                         "decisions; KKV's yearly procurement oversight report",
         logic="IF KKV asks the Market Court to end a direct award or in-house purchase of service S (or the court "
               "rules so) THEN expect the buyer to tender S itself, often before the ruling. Live status: no live "
               "flags, because KKV filed no proposals in 2025 (KKV 2025 report: 'KKV ei tehnyt vuonna 2025 yhtään "
               "hankintalain 141 §:n mukaista esitystä markkinaoikeudelle seuraamusten määräämiseksi.')."),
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
    "inhouse-court-ends-inhouse": "Hand-built from KKV's proposals (Vantaa-Kerava 23.5.2023, Isonkyrö 1.7.2022) and "
                                  "Market Court decision 154/2024; Puolanka (MAO 183/21) not used: proposal date not found",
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
        cache[pn] = redact_obj(n)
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


KIND = {"cn-standard": "call", "cn-social": "call", "cn-desg": "call", "pin-only": "PIN", "pin-rtl": "PIN",
        "pin-cfc-standard": "PIN", "pin-cfc-social": "PIN", "pmc": "market consultation", "veat": "VEAT",
        "competition": "call", "prior_info": "PIN"}
FIRST_TYPES = "(pin-only pin-rtl pin-cfc-standard pin-cfc-social pmc cn-standard cn-social cn-desg)"
STOP = {"suomi", "sekä", "hankinta", "hankinnat", "hankintaan", "the", "and", "for",
        # notice-kind words that differ between a PIN / consultation and its call
        "hankin", "kutsu", "markki", "tietop", "osallistumispyyntö"[:6], "uudell", "kilpai", "ennakk", "ilmoit"}


def stems(title: str) -> set[str]:
    t = (title or "").lower()
    if " – " in t:          # "Suomi – <CPV label> – <title>": keep the buyer's own title
        t = t.split(" – ")[-1]
    toks = re.findall(r"[a-zåäö0-9]+", t)
    return {w[:6] for w in toks if len(w) >= 4 and w[:6] not in STOP and not w.startswith("oy")}


def jaccard(a: str, b: str) -> float:
    x, y = stems(a), stems(b)
    if len(x & y) < 2:  # one shared 6-letter stem (e.g. "palvel") is not the same purchase
        return 0.0
    return len(x & y) / len(x | y)


def ted_xml_text(pub: str, cache: dict) -> str:
    key = f"xml:{pub}"
    if key not in cache:
        req = urllib.request.Request(f"https://ted.europa.eu/en/notice/{pub}/xml", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode("utf-8", errors="replace")
        cache[key] = redact_obj(norm(re.sub(r"(?s)<[^>]+>", " ", raw)))
        time.sleep(1.1)
    return cache[key]


def ted_buyer_notices(bid: str, y: str, cache: dict) -> list[dict]:
    """TED calls/PINs/market consultations naming buyer id `bid`, two years up to the tender date."""
    key = f"buyer:{bid}:{y}"
    if key not in cache:
        y0 = (dt.date.fromisoformat(y) - dt.timedelta(days=730)).strftime("%Y%m%d")
        q = (f'buyer-identifier="{bid}" AND notice-type IN {FIRST_TYPES} AND publication-date>={y0} '
             f'AND publication-date<={y.replace("-", "")}')
        out, page = [], 1
        while page <= 8:
            body = {"query": q, "fields": ["publication-number", "notice-title", "publication-date", "notice-type"],
                    "limit": 250, "page": page}
            req = urllib.request.Request(TED_API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                res = json.load(r)
            for n in res.get("notices", []):
                out.append({"pub": n["publication-number"], "date": n["publication-date"][:10],
                            "type": n.get("notice-type"), "title": txt(n.get("notice-title"))})
            time.sleep(1.1)
            if len(out) >= (res.get("totalNoticeCount") or 0) or not res.get("notices"):
                break
            page += 1
        cache[key] = out
    return cache[key]


def first_notice(con, c: dict, n: dict, y: str, cache: dict) -> tuple[dict, list[dict]]:
    """Earliest call / PIN / market consultation of the same buyer with title-stem Jaccard >= 0.5 to the
    tender, in Viran's notices.parquet or on TED (the tender itself counts)."""
    title = txt(n.get("notice-title"))
    ids = [i for i in ([c.get("buyer_id")] + list(n.get("buyer-identifier") or [])) if i]
    ids = list(dict.fromkeys(ids))[:2]
    cands = [{"source": "TED", "ref": f"ted:FI:{c['ted']}", "date": y, "kind": KIND.get(n.get("notice-type")),
              "title": title, "jaccard": 1.0}]
    for bid in ids:
        for t in ted_buyer_notices(bid, y, cache):
            j = jaccard(t["title"], title)
            if j >= 0.5 and t["date"] <= y:
                cands.append({"source": "TED", "ref": f"ted:FI:{t['pub']}", "date": t["date"],
                              "kind": KIND.get(t["type"]), "title": t["title"], "jaccard": round(j, 3)})
        rows = con.execute(f"SELECT notice_ref, published_at::DATE, notice_type, title FROM '{NOTICES}' WHERE buyer_id = ? "
                           f"AND notice_type IN ('prior_info', 'competition') AND published_at::DATE <= ?",
                           [bid, dt.date.fromisoformat(y)]).fetchall()
        for ref, d, nt, t in rows:
            j = jaccard(t, title)
            if j >= 0.5:
                cands.append({"source": "Viran", "ref": ref, "date": d.isoformat(), "kind": KIND.get(nt),
                              "title": t, "jaccard": round(j, 3)})
    cands.sort(key=lambda x: (x["date"], x["source"] != "Viran"))
    return cands[0], cands


def main() -> int:
    con = duckdb.connect()
    pubs = sorted({c["ted"] for c in CASES} | {c["link"]["pub"] for c in CASES if c["link"]["kind"] == "ted"}
                  | {s["ted"] for s in SIGNALS.values() if s.get("ted")})
    ted = ted_fetch(pubs)
    cache_p = EV / "ted_case_notices.json"
    cache = json.loads(cache_p.read_text(encoding="utf-8"))
    src_text, date_text = {}, {}
    for k, s in list(SIGNALS.items()):
        if s.get("kind") == "register":
            sig, hay = register_signal(s)
            SIGNALS[k] = {**s, **sig}
            src_text[k] = hay  # quote (the contract name) is checked against the buyer's register rows
            date_text[k] = norm((EV / sig["file"]).read_text(encoding="utf-8"))
            continue
        src_text[k] = ted_text(ted[s["ted"]]) if s.get("ted") else norm((EV / s["file"]).read_text(encoding="utf-8"))
        date_text[k] = src_text[k]
    reg_page = norm((EV / REGISTER_DATE_SRC["file"]).read_text(encoding="utf-8"))
    reg_page_ok = REGISTER_DATE_SRC["check"] in reg_page and REGISTER_DATE_SRC["check2"] in reg_page

    verification, cases, dropped = [], [], []
    for c in CASES:
        s = SIGNALS[c["signal"]]
        n = ted[c["ted"]]
        y = n["publication-date"][:10]
        x = s["date"]
        sig_ok = norm(s["quote"]) in src_text[c["signal"]]
        date_ok = s["date_check"] in date_text[c["signal"]]
        lk = c["link"]
        if lk["kind"] == "ted":
            hay = ted_text(ted[lk["pub"]])
            where = f"TED {lk['pub']} notice text"
        elif lk["kind"] == "ted_xml":
            hay = ted_xml_text(lk["pub"], cache)
            where = f"TED {lk['pub']} notice XML"
        elif lk["kind"] == "viran_doc":
            row = con.execute(f"SELECT string_agg(text, ' ') FROM '{DOCS}' WHERE tender_id = (SELECT tender_id "
                              f"FROM '{NOTICES}' WHERE notice_ref = ? LIMIT 1) AND filename = ?",
                              [lk["notice_ref"], lk["filename"]]).fetchone()
            hay = norm(row[0] if row and row[0] else "")
            where = f"Viran documents.parquet, {lk['notice_ref']} / {lk['filename']}"
        else:
            hay = norm((EV / lk["file"]).read_text(encoding="utf-8"))
            where = lk["file"]
        link_ok = norm(lk["quote"]) in hay
        tender_hay = ted_text(n) + " " + (ted_xml_text(c["ted"], cache) if lk["kind"] == "ted_xml" else "")
        tender_ok = norm(c["tender_check"]).lower() in tender_hay.lower()
        ctx = c.get("context")
        ctx_ok = (norm(ctx["quote"]) in norm((EV / ctx["file"]).read_text(encoding="utf-8"))) if ctx else None

        first, cands = first_notice(con, c, n, y, cache)
        lead = (dt.date.fromisoformat(y) - dt.date.fromisoformat(x)).days
        v = {"case_id": c["case_id"], "signal_quote_found": sig_ok, "signal_date_found_in_source": date_ok,
             "link_quote": lk["quote"], "link_quote_where": where, "link_quote_found": link_ok,
             "tender_subject_found": tender_ok, "context_quote_found": ctx_ok,
             "tender_notice_type": n.get("notice-type"),
             "first_notice": first, "first_notice_candidates": cands,
             "first_notice_method": "same buyer id, call/PIN/market consultation, title-stem Jaccard >= 0.5 and >= 2 shared stems, "
                                    "Viran notices.parquet or TED (2 years up to the tender)"}
        reg_rows = register_rows(REGISTER_BUYERS.get(c["case_id"], []))
        v["signal"] = {"key": c["signal"], "date": x, "title": s["title"], "source_type": s["source_type"]}
        if s.get("kind") == "register":
            v["signal"].update({"filed": s["filed"], "register_public": REGISTER_PUBLIC,
                                "register_public_source": f"{EV_REL}/{REGISTER_DATE_SRC['file']}",
                                "register_public_found": reg_page_ok, "rule": "date = max(filing date, register public)"})
            date_ok = date_ok and reg_page_ok
        v["timeline_register_rows"] = [register_line(r) for r in reg_rows]
        if c["rule_id"] == "inhouse-law-transition" and not REGISTER_BUYERS.get(c["case_id"]) and c["case_id"] in REGISTER_BUYERS:
            v["timeline_register_rows"] = ["no row for this buyer in the register snapshot"]
        verification.append(v)
        if c["case_id"] in HOLD:
            v["held"] = HOLD[c["case_id"]]
            continue
        if not (link_ok and tender_ok and date_ok and ctx_ok is not False):
            dropped.append(c["case_id"])
            continue
        val = n.get("estimated-value-lot")
        try:
            value = float(val[0]) if isinstance(val, list) and val else None
        except (TypeError, ValueError):
            value = None
        bid = c.get("buyer_id") or (n.get("buyer-identifier") or [None])[0]
        use_quote = c.get("tender_quote", True)
        quote_where = c.get("quote_in") or where
        reason = f"{c['why']} Buyer's words ({quote_where}): \"{lk['quote']}\""
        if ctx:
            reason += f" Context ({ctx['file']}): \"{ctx['quote']}\""
        reason += (f" First notice Viran could see: {first['kind']} {first['ref']} on {first['date']}"
                   f" ({first['source']}).")
        if c["case_id"] in REGISTER_BUYERS:
            shown = [r for r in reg_rows if r["Sidosyksikkö"] in ("Tiera Oy", "Meidän IT ja talous Oy")] or reg_rows
            if shown:
                reason += (f" Register timeline (State Treasury, {len(reg_rows)} rows for this buyer, public by "
                           f"{fi_date(max(max(r['Ilmoitus saapunut'] for r in shown), REGISTER_PUBLIC))}): "
                           + "; ".join(register_line(r) for r in shown[:4]) + ".")
            else:
                reason += " Register timeline: no row for this buyer in the State Treasury register."
        if c["rule_id"] == "inhouse-law-transition":
            reason += " " + LAW_CONTEXT
        cases.append({
            "case_id": c["case_id"], "rule_id": c["rule_id"],
            "signal": {"date": x, "source_type": s["source_type"], "source_url": s["source_url"],
                       "title": s["title"], "quote": s["quote"] if sig_ok else None,
                       "quote_verified": True if sig_ok else None},
            "tender": {"date": y, "notice_ref": f"ted:FI:{c['ted']}", "url": TED_URL.format(c["ted"]),
                       "title": txt(n.get("notice-title")), "buyer": txt(n.get("buyer-name")), "buyer_id": bid,
                       "value_eur": value, "kind": KIND.get(n.get("notice-type")),
                       "quote": lk["quote"] if use_quote else None,
                       "quote_verified": True if use_quote else None},
            "lead_days": lead,
            "viran_earliest_date": first["date"],
            "lead_vs_viran_days": (dt.date.fromisoformat(first["date"]) - dt.date.fromisoformat(x)).days,
            "link_reason": reason,
            "evidence_path": f"{EV_REL}/cases_verification.json",
        })
    cache_p.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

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
         "register_public": {"date": REGISTER_PUBLIC, "source": f"{EV_REL}/{REGISTER_DATE_SRC['file']}",
                             "found": reg_page_ok, "news": f"{EV_REL}/sources_dated/yrittajat_2026-10-08.txt"},
         "cases": verification, "dropped": dropped, "held": HOLD}, indent=1, ensure_ascii=False), encoding="utf-8")
    LANE.parent.mkdir(parents=True, exist_ok=True)
    LANE.write_text(json.dumps({"rules": rules, "cases": cases}, indent=1, ensure_ascii=False), encoding="utf-8")
    for v in verification:
        print(v["case_id"], "sig", v["signal_quote_found"], "date", v["signal_date_found_in_source"],
              "link", v["link_quote_found"], "subject", v["tender_subject_found"], "ctx", v["context_quote_found"],
              v["tender_notice_type"], "first", v["first_notice"]["date"], v["first_notice"]["ref"])
    print(f"{len(cases)} cases, {len(rules)} rules; dropped {dropped}; held {sorted(HOLD)}")
    for k in cases:
        print(" ", k["case_id"], k["signal"]["date"], "->", k["tender"]["date"], "lead", k["lead_days"],
              "vs Viran", k["lead_vs_viran_days"])
    return 0 if cases else 1


if __name__ == "__main__":
    sys.exit(main())
