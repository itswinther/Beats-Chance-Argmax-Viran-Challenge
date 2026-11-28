"""Backtest + forward list from the State Treasury in-house register.

Question: do buyers on the register (contracts continued by exception) tender the registered service
on TED more often in the window after the register closed than in random windows before the reform?
  population : distinct (buyer, service class) pairs on the register, class mappable to CPV
  hit        : a TED call / PIN / market consultation by that buyer with a CPV of that class in the window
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


def main() -> None:
    reg = json.loads((EV / "register_raw.json").read_text(encoding="utf-8"))
    ted = json.loads((EV / "ted_fi_calls_2023_2026.json").read_text(encoding="utf-8"))["notices"]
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

    main_bt = res["planned_tender"]
    d = main_bt["did_seasonal"]
    se = main_bt["seasonal"]
    contract_bt = None
    if se["lift"] is not None:
        # headline = the conservative one: the same pairs in the same calendar window of 2023, 2024 and 2025
        # (autumn is busy). Difference-in-differences and random windows are reported in base_rate.
        contract_bt = {"population": f"State Treasury in-house register, (buyer, service) pairs planning a tender "
                                     f"(register snapshot {reg['dataset_last_refresh_utc'][:10]})",
                       "n": main_bt["n"], "hits": main_bt["hits"], "control_mean": se["mean"], "lift": se["lift"],
                       "window": f"TED call/PIN by the buyer with the service's CPV, {WINDOW[0]}..{WINDOW[1]} "
                                 f"(after the register closed 30.9.2026) vs the same calendar window in "
                                 f"{', '.join(map(str, SEASON_YEARS))}",
                       "median_lead_days": None,
                       "control_max": float(max(se["hits_by_year"].values())),
                       "base_rate": (f"seasonal control {list(se['hits_by_year'].values())}; buyers not on the register, "
                                     f"same classes: {nonreg_res['seasonal_lift']} vs season, "
                                     f"{nonreg_res['random_lift']} vs random windows; difference-in-differences "
                                     f"{d['lift']} (seasonal) to {main_bt['did_random']['lift']} (random windows); "
                                     f"plain random-window lift {main_bt['lift']}")}

    # forward list: every register row, with any TED call for that pair since the reform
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
    }
    out = {"run_at": dt.datetime.now().isoformat(timespec="seconds"),
           "inputs": ["register_raw.json", "ted_fi_calls_2023_2026.json"],
           "register_dataset_last_refresh_utc": reg["dataset_last_refresh_utc"],
           "window": [str(WINDOW[0]), str(WINDOW[1])], "control_range": [str(c) for c in CONTROL_RANGE],
           "n_control_windows": N_CONTROL, "seed": SEED, "class_cpv": CLASS_CPV,
           "summary": summary, "results": res, "non_register": nonreg_res, "contract_backtest": contract_bt}
    (EV / "backtest_register.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"summary": summary, **{k: {kk: vv for kk, vv in v.items() if kk != 'control_hits'}
                                             for k, v in res.items()}}, indent=1, ensure_ascii=False))


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


if __name__ == "__main__":
    main()
