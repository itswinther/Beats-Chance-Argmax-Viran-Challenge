"""Backtest + forward list from the State Treasury in-house register.

Question: do buyers on the register (contracts continued by exception) tender the registered service
on TED more often in the window after the register closed than in random windows before the reform?
  population : distinct (buyer, service class) pairs on the register, class mappable to CPV
  hit        : a TED call / PIN / market consultation by that buyer with a CPV of that class in the window;
               reported twice: TED only, and TED + Hilma (Viran's notices.parquet, source='hilma')
  window     : 2026-10-01 .. 2026-11-28 (59 days, after the register's filing deadline 30.9.2026)
  controls   : (1) the same pairs, 30 random 59-day windows starting 2023-01-01 .. 2025-06-01 (seed 7)
               (2) seasonal: the same calendar window 1.10-28.11 in 2023, 2024, 2025
               (3) difference-in-differences: (buyer, class) pairs of TED buyers NOT on the register,
                   same classes. Headline (contract) lift = the seasonal one, the most conservative;
                   the others are reported in base_rate
Buyer names are matched to TED buyer names by Finnish name forms (Vantaa ~ Vantaan, Kauniainen ~
Kauniaisten) or exact name for organisations: an approximation, documented in the README.
Writes evidence/inhouse-2026-11-28/backtest_register.json, forward_list_2027.csv, forward_list_all.csv.
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/backtest_register.py
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import json
import pathlib
import random
import re
import statistics

ROOT = pathlib.Path(__file__).resolve().parents[2]
EV = ROOT / "evidence/inhouse-2026-11-28"
WINDOW = (dt.date(2026, 10, 1), dt.date(2026, 11, 28))  # starts after the register closed (filing deadline 30.9.2026)
SEASON_YEARS = (2023, 2024, 2025)  # same calendar window in earlier years (autumn is busy)
CONTROL_RANGE = (dt.date(2023, 1, 1), dt.date(2025, 6, 1))
N_CONTROL, SEED = 30, 7
REFORM = dt.date(2026, 6, 18)
CONTROL_WORDING = ("same buyers' same service in the same calendar window of 3 past seasons (1.10-28.11 of "
                   "2023, 2024 and 2025); difference-in-differences vs non-register buyers")
NOTICES = (ROOT / "data/viran/notices.parquet").as_posix()

# register service class -> CPV prefixes (from the class labels' own CPV hints, narrowed where the
# division is very broad, e.g. 79 -> accounting 792 / payroll 79211, 7963 / HR software 4845)
CLASS_CPV = {
    "ICT-palvelut (CPV 48, 72)": ("48", "72"),
    "ICT-tjänster (CPV 48, 72)": ("48", "72"),
    "Taloushallinto (CPV 66, 79)": ("792", "4844", "4845"),
    "Ekonomiförvaltning (CPV 66, 79)": ("792", "4844", "4845"),
    "Henkilöstöhallinto (CPV 79)": ("79211", "7963", "4845"),
    "Personalförvaltning (CPV 79)": ("79211", "7963", "4845"),
    "Jätehuolto (CPV 90)": ("905",),
    "Avfallshantering (CPV 90)": ("905",),
    "Ruokapalvelut (CPV 55)": ("55", "158"),
    "Pesulapalvelut (CPV 98)": ("9831",),
    "Kiinteistö- ja toimitilapalvelut (CPV 70, 71)": ("70", "5070", "5071"),
    "Siivous- ja puhtauspalvelut (CPV 90)": ("909",),
    "Logistiikka ja kuljetus (CPV 60, 63)": ("60", "63"),
    "Laboratorio- ja kuvantamispalvelut (CPV 71, 85)": ("851", "7190"),
}


def name_keys(name: str) -> tuple[str, set[str]]:
    """('token', forms) for a one-word municipality name, or ('full', {normalised name})."""
    n = re.sub(r"[^\wåäö\- ]", " ", name.lower()).split()
    if len(n) == 1:
        b = n[0]
        forms = {b, b + "n"}
        if b.endswith("nen"):
            forms.add(b[:-3] + "sten")
            forms.add(b[:-3] + "sen")
        if b.endswith("e"):
            forms.add(b + "en")
        if b.endswith("i"):
            forms.add(b[:-1] + "en")
        return "token", forms
    full = " ".join(n)
    full = re.sub(r"\s+(oy|oyj|ab|oy ab|ky)$", "", full)
    return "full", {full}


def ted_matches(keys, ted_names: list[str]) -> bool:
    kind, forms = keys
    for t in ted_names:
        tl = " ".join(re.sub(r"[^\wåäö\- ]", " ", (t or "").lower()).split())
        if kind == "token":
            if tl.split()[:1] and tl.split()[0] in forms:
                return True
        else:
            f = next(iter(forms))
            if tl == f or tl.startswith(f + " ") or tl.startswith(f):
                return True
    return False


def run(reg: dict, ted: list[dict]) -> dict:
    """The backtest on one notice set (TED only, or TED + Hilma)."""
    for n in ted:
        n["d"] = dt.date.fromisoformat(n["date"])

    pairs = {}
    for r in reg["rows"]:
        cls = r.get("Palvelu- tai hankintaluokka")
        if cls not in CLASS_CPV or not r.get("Hankintayksikkö"):
            continue
        pairs.setdefault((r["Hankintayksikkö"], cls), []).append(r)

    # index TED notices per pair once (buyer + CPV), then count by window
    pair_hits, pair_other = {}, {}
    buyer_cache = {}
    for (buyer, cls) in pairs:
        keys = name_keys(buyer)
        if buyer not in buyer_cache:
            buyer_cache[buyer] = [n for n in ted if ted_matches(keys, n["buyers"])]
        pref = CLASS_CPV[cls]
        pair_hits[(buyer, cls)] = [n for n in buyer_cache[buyer] if any(c.startswith(pref) for c in n["cpv"])]
        # volume baseline: the same buyer's calls for OTHER services (TED volume grew ~40 % 2023->2026)
        pair_other[(buyer, cls)] = [n for n in buyer_cache[buyer] if not any(c.startswith(pref) for c in n["cpv"])]
    matched_buyers = sum(1 for b, v in buyer_cache.items() if v)
    # non-register buyers: notices not matched to any register buyer, pair = (first buyer name, class)
    reg_ids = {id(n) for v in buyer_cache.values() for n in v}
    nonreg = {}
    for n in ted:
        if id(n) in reg_ids:
            continue
        for cls, pref in CLASS_CPV.items():
            if any(c.startswith(pref) for c in n["cpv"]):
                nonreg.setdefault(((n["buyers"] or [""])[0], cls), []).append(n["d"])
    for v in nonreg.values():
        v.sort()

    dates_hit = {k: sorted(n["d"] for n in v) for k, v in pair_hits.items()}
    dates_other = {k: sorted(n["d"] for n in v) for k, v in pair_other.items()}

    def hits_in(a: dt.date, b: dt.date, subset, src=None) -> int:
        src = dates_hit if src is None else dates_other
        return sum(1 for k in subset if bisect.bisect_right(src[k], b) > bisect.bisect_left(src[k], a))

    span = (WINDOW[1] - WINDOW[0]).days
    rng = random.Random(SEED)
    starts = [CONTROL_RANGE[0] + dt.timedelta(days=rng.randrange((CONTROL_RANGE[1] - CONTROL_RANGE[0]).days))
              for _ in range(N_CONTROL)]

    def season(y: int) -> tuple[dt.date, dt.date]:
        return WINDOW[0].replace(year=y), WINDOW[1].replace(year=y)

    def nonreg_in(a, b):
        return sum(1 for v in nonreg.values() if bisect.bisect_right(v, b) > bisect.bisect_left(v, a))

    nr_h = nonreg_in(*WINDOW)
    nr_seas = [nonreg_in(*season(y)) for y in SEASON_YEARS]
    nr_ctrl = statistics.mean(nonreg_in(s, s + dt.timedelta(days=span)) for s in starts)
    nonreg_res = {"pairs": len(nonreg), "window_hits": nr_h, "seasonal_hits": dict(zip(SEASON_YEARS, nr_seas)),
                  "seasonal_lift": round(nr_h / statistics.mean(nr_seas), 3),
                  "random_control_mean": round(nr_ctrl, 3), "random_lift": round(nr_h / nr_ctrl, 3)}

    def measure(subset, label):
        h = hits_in(*WINDOW, subset)
        seas = [hits_in(*season(y), subset) for y in SEASON_YEARS]
        seas_mean = statistics.mean(seas)
        ratio = nonreg_res["seasonal_lift"]
        did_cm = round(seas_mean * ratio, 3)
        ctrl = [hits_in(s, s + dt.timedelta(days=span), subset) for s in starts]
        cm = round(statistics.mean(ctrl), 3)
        ho = hits_in(*WINDOW, subset, pair_other)
        cmo = round(statistics.mean(hits_in(s, s + dt.timedelta(days=span), subset, pair_other) for s in starts), 3)
        lift = round(h / cm, 3) if cm > 0 else None
        lift_o = round(ho / cmo, 3) if cmo > 0 else None
        return {"population": label, "n": len(subset), "hits": h, "control_mean": cm, "lift": lift,
                "control_hits": ctrl,
                "volume_baseline_other_services": {"hits": ho, "control_mean": cmo, "lift": lift_o},
                "lift_over_volume_baseline": round(lift / lift_o, 3) if lift and lift_o else None,
                "seasonal": {"hits_by_year": dict(zip(SEASON_YEARS, seas)), "mean": round(seas_mean, 3),
                             "lift": round(h / seas_mean, 3) if seas_mean else None},
                "did_seasonal": {"expected": did_cm, "lift": round(h / did_cm, 3) if did_cm else None,
                                 "expected_max": round(max(seas) * ratio, 3)},
                "did_random": {"lift": round((h / cm) / nonreg_res["random_lift"], 3) if cm and nonreg_res.get("random_lift") else None}}

    allp = list(pairs)
    tend = [k for k in allp if any((r.get("Suunniteltu korvaava ratkaisu") or "") in ("Kilpailutus", "Konkurrensutsättning")
                                   for r in pairs[k])]
    soon = [k for k in tend if any((r.get("Korvaavan ratkaisun tavoiteaikataulu") or "9999") <= "2027-12-31"
                                   for r in pairs[k])]
    res = {"all_pairs": measure(allp, "register (buyer, service) pairs, CPV-mappable class"),
           "planned_tender": measure(tend, "pairs whose planned replacement is 'Kilpailutus' (tender)"),
           "planned_tender_by_2027": measure(soon, "pairs planning a tender with target date <= 2027-12-31")}

    return {"pairs": pairs, "pair_hits": pair_hits, "allp": allp, "res": res, "non_register": nonreg_res,
            "matched_buyers": matched_buyers,
            "notices": {"total": len(ted), "in_window": sum(1 for n in ted if WINDOW[0] <= n["d"] <= WINDOW[1]),
                        "by_season": {y: sum(1 for n in ted if season(y)[0] <= n["d"] <= season(y)[1])
                                      for y in SEASON_YEARS}}}


def contract_row(reg: dict, r: dict, label: str) -> dict:
    main_bt = r["res"]["planned_tender"]
    d, se, nr = main_bt["did_seasonal"], main_bt["seasonal"], r["non_register"]
    return {"population": f"State Treasury in-house register, (buyer, service) pairs planning a tender "
                          f"(register snapshot {reg['dataset_last_refresh_utc'][:10]}); hit = {label} call/PIN by "
                          f"the buyer with the service's CPV in {WINDOW[0]}..{WINDOW[1]}; control = {CONTROL_WORDING}",
            "n": main_bt["n"], "hits": main_bt["hits"], "control_mean": se["mean"], "lift": se["lift"],
            "window": f"{label} call/PIN by the buyer with the service's CPV, {WINDOW[0]}..{WINDOW[1]} "
                      f"(after the register closed 30.9.2026) vs the same calendar window in "
                      f"{', '.join(map(str, SEASON_YEARS))}",
            "median_lead_days": None,
            "control_max": float(max(se["hits_by_year"].values())),
            "base_rate": (f"Control: {CONTROL_WORDING}. Same buyers' same service in past seasons "
                          f"{list(se['hits_by_year'].values())} (mean {se['mean']}); non-register buyers moved "
                          f"{nr['seasonal_lift']}x against their own seasons, so difference-in-differences expects "
                          f"{d['expected']} hits: lift {d['lift']}. Not random-date draws.")}


def class_counts(rows) -> dict:
    """Register rows by service class: all rows and rows planning a tender, with EUR."""
    out = {}
    for r in rows:
        c = out.setdefault(r.get("Palvelu- tai hankintaluokka") or "(none)",
                           {"rows": 0, "eur": 0, "rows_planned_tender": 0, "eur_planned_tender": 0,
                            "rows_planned_tender_by_2027": 0, "eur_planned_tender_by_2027": 0})
        v = r.get("Sopimuksen arvo (* arvio)") or 0
        c["rows"] += 1
        c["eur"] += v
        if (r.get("Suunniteltu korvaava ratkaisu") or "") in ("Kilpailutus", "Konkurrensutsättning"):
            c["rows_planned_tender"] += 1
            c["eur_planned_tender"] += v
            if (r.get("Korvaavan ratkaisun tavoiteaikataulu") or "9999") <= "2027-12-31":
                c["rows_planned_tender_by_2027"] += 1
                c["eur_planned_tender_by_2027"] += v
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["rows"]))


def load_hilma() -> list[dict]:
    """Hilma (national) calls and PINs in Viran's notices.parquet, in the TED snapshot's shape."""
    import duckdb
    rows = duckdb.connect().execute(
        f"SELECT notice_ref, published_at::DATE, notice_type, buyer_name, buyer_id, cpv_codes FROM '{NOTICES}' "
        f"WHERE source = 'hilma' AND notice_type IN ('competition', 'prior_info') AND published_at IS NOT NULL"
    ).fetchall()
    return [{"pub": ref, "date": d.isoformat(), "type": f"hilma-{nt}", "buyers": [bn or ""], "buyer_id": bid,
             "cpv": list(cpv or []), "src": "hilma"} for ref, d, nt, bn, bid, cpv in rows]


def main() -> None:
    reg = json.loads((EV / "register_raw.json").read_text(encoding="utf-8"))
    ted_only = json.loads((EV / "ted_fi_calls_2023_2026.json").read_text(encoding="utf-8"))["notices"]
    hilma = load_hilma()
    r_ted = run(reg, [dict(n) for n in ted_only])
    r_all = run(reg, [dict(n) for n in ted_only] + hilma)
    # forward list and pair index use TED + Hilma; the old "results" block stays TED-only for comparability
    pairs, pair_hits, allp, res = r_all["pairs"], r_all["pair_hits"], r_all["allp"], r_ted["res"]
    nonreg_res, matched_buyers = r_ted["non_register"], r_ted["matched_buyers"]
    contract_ted = contract_row(reg, r_ted, "TED")
    contract_all = contract_row(reg, r_all, "TED or Hilma")
    # headline: the lower of the two seasonal lifts (Viran's Hilma sample grows ~10x 2023->2026, see hilma_note)
    contract_bt = min((contract_ted, contract_all), key=lambda c: c["lift"])

    # forward list: every register row, with any TED or Hilma call for that pair since the reform
    def since_reform(k):
        return sorted({f"{n['pub']} ({n['date']}, {n['type']})" for n in pair_hits.get(k, []) if n["d"] >= REFORM})

    cols = ["target_date", "buyer", "inhouse_provider", "contract", "service_class", "planned_replacement",
            "value_eur", "contract_start", "extended_until", "filed", "ownership_share", "ted_calls_since_2026-06-18"]
    out_rows = []
    for r in reg["rows"]:
        k = (r.get("Hankintayksikkö"), r.get("Palvelu- tai hankintaluokka"))
        out_rows.append({
            "target_date": r.get("Korvaavan ratkaisun tavoiteaikataulu") or "",
            "buyer": r.get("Hankintayksikkö"), "inhouse_provider": r.get("Sidosyksikkö"),
            "contract": norm(r.get("Sopimuksen nimi")), "service_class": r.get("Palvelu- tai hankintaluokka"),
            "planned_replacement": r.get("Suunniteltu korvaava ratkaisu") or "",
            "value_eur": r.get("Sopimuksen arvo (* arvio)"), "contract_start": r.get("Sopimuksen alkupäivä") or "",
            "extended_until": r.get("Hyödyntämispäivä") or "", "filed": r.get("Ilmoitus saapunut") or "",
            "ownership_share": r.get("Omistusosuus, (%)"),
            "ted_calls_since_2026-06-18": "; ".join(since_reform(k)) if k in pairs else ""})
    out_rows.sort(key=lambda x: (x["target_date"] or "9999", -(x["value_eur"] or 0)))
    with (EV / "forward_list_all.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(out_rows)
    fwd = [x for x in out_rows if x["planned_replacement"] in ("Kilpailutus", "Konkurrensutsättning")
           and x["target_date"] and x["target_date"] <= "2027-12-31"]
    with (EV / "forward_list_2027.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(fwd)

    rows = reg["rows"]
    summary = {
        "register_rows": len(rows), "buyers": len({r["Hankintayksikkö"] for r in rows}),
        "inhouse_providers": len({r["Sidosyksikkö"] for r in rows}),
        "value_eur_sum": round(sum(r.get("Sopimuksen arvo (* arvio)") or 0 for r in rows)),
        "rows_planned_tender": sum(1 for r in rows if r.get("Suunniteltu korvaava ratkaisu") in ("Kilpailutus", "Konkurrensutsättning")),
        "rows_planned_tender_target_by_2027": len(fwd),
        "value_eur_planned_tender_target_by_2027": round(sum(x["value_eur"] or 0 for x in fwd)),
        "pairs_cpv_mappable": len(allp), "buyers_matched_to_any_ted_notice": matched_buyers,
        "buyers_in_pairs": len({b for b, _ in allp}),
        "rows_by_class": class_counts(rows),
    }
    out = {"run_at": dt.datetime.now().isoformat(timespec="seconds"),
           "inputs": ["register_raw.json", "ted_fi_calls_2023_2026.json", "data/viran/notices.parquet (source=hilma)"],
           "register_dataset_last_refresh_utc": reg["dataset_last_refresh_utc"],
           "window": [str(WINDOW[0]), str(WINDOW[1])], "control_range": [str(c) for c in CONTROL_RANGE],
           "n_control_windows": N_CONTROL, "seed": SEED, "class_cpv": CLASS_CPV,
           "summary": summary, "results": res, "non_register": nonreg_res,
           "control_wording": CONTROL_WORDING,
           "rows_ted_vs_ted_hilma": {
               "TED": {"contract": contract_ted, "results": r_ted["res"], "non_register": r_ted["non_register"],
                       "notices": r_ted["notices"]},
               "TED+Hilma": {"contract": contract_all, "results": r_all["res"], "non_register": r_all["non_register"],
                             "notices": r_all["notices"], "hilma_notices_added": len(hilma)}},
           "hilma_note": ("Hilma notices come from Viran's notices.parquet (source='hilma', calls and PINs), a sample "
                          "that grows steeply over time, so past seasons have far fewer Hilma notices than 2026 "
                          "(see notices.by_season). The seasonal control is therefore biased toward a higher lift "
                          "for TED+Hilma; the difference-in-differences row corrects for this through the "
                          "non-register buyers, who see the same sample growth."),
           "contract_backtest": contract_bt}
    (EV / "backtest_register.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"summary": summary, **{k: {kk: vv for kk, vv in v.items() if kk != 'control_hits'}
                                             for k, v in res.items()}}, indent=1, ensure_ascii=False))


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


if __name__ == "__main__":
    main()
