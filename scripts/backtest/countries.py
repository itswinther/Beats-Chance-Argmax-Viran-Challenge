"""Country transfer: do the two strongest Finnish rules also beat chance in Sweden and Spain?

Same method as scripts/backtest/rerun.py (row failed/60d/all) and scripts/backtest/pin_to_cn.py (row pin/365d/all):
  rerun-failed  award notice (can-standard, procedure open / restricted / neg-w-call / comp-dial) where a lot
                closed with no winner (BT-142 = clos-nw) -> a cn-standard of the same buyer, another procedure
                (not a previous notice of it), title-stem Jaccard >= 0.5, within +1..+60 days.
  pin-to-cn     PIN (pin-only / pin-cfc-standard / pin-rtl / pin-buyer) or market consultation (pmc), first per
                buyer + title -> such a call of the same buyer within +1..+365 days.
  CONTROL       engine.evaluate: the same signals at a random date in [period start, OBS_END - window],
                1000 seeded draws; beats chance = lift >= 1.5 AND hits > the best random draw.
Uses engine.evaluate / jacc and rerun.classify unchanged. Country-specific only: buyer-id normalisation
(SE: digits only, so 202100-6297 == 2021006297; ES: upper-case alphanumerics), a fallback to the normalised
buyer name when a notice has no buyer id, accent folding (ES only) and an extra stopword list per language
applied on top of the Finnish one. The FIN path uses none of these and must reproduce the Finnish evidence
(checked on every run: 862/2458 and 917/2138).

Inputs: data/ted/probe_{swe,esp}/*.json (scripts/backtest/fetch_countries.py); FI: data/ted/probe/*.json,
        evidence/backtest-rerun-2026-11-28/input_can_results.json, evidence/backtest-pin-to-cn-2026-11-28/input_pmc.json
Writes evidence/backtest-countries-2026-11-28/{summary.txt,results.json,cases.json,spotcheck.json}
Run: .venv/Scripts/python.exe -I scripts/backtest/countries.py
"""
import collections
import datetime as dt
import json
import pathlib
import random
import re
import statistics
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from engine import DAY, OBS_END, ROOT, Report, core_title, d, evaluate, fmt, jacc, url  # noqa: E402
from rerun import PROC_TYPES, classify  # noqa: E402
from title_retender import STOP, Stems  # noqa: E402
from title_retender import stems as fi_stems  # noqa: E402
from title_retender import load as fi_load  # noqa: E402

EV = ROOT / "evidence/backtest-countries-2026-11-28"
SCRIPT = "scripts/backtest/countries.py"
T = 0.5
WINDOW_TEXT = {"rerun-failed": "+1..+60 days after the award notice", "pin-to-cn": "+1..+365 days after the PIN",
               "search-pin-it-software": "+60..+365 days after the PIN (CPV 48/72; same 3-digit CPV, Jaccard >= 0.3; signals 2025-26)",
               "search-pin-consulting-social": "+60..+365 days after the PIN (CPV 79/80/98; same 3-digit CPV, Jaccard >= 0.3; signals 2025-26)"}
ESP_GENERIC = {"sumini", "servic", "obras", "contra"}  # suministro(s), servicio(s), obras (contra already stopped)
FI_REF = {"rerun-failed": (862, 2458), "pin-to-cn": (917, 2138), "search-pin-it-software": (64, 189),
          "search-pin-consulting-social": (22, 79)}

# Extra stop stems (first 6 letters) per language, on top of the Finnish STOP list: function words of >= 3
# letters and procurement words that say nothing about the need (the analogue of hankin/puitej/upphan/ramavt).
EXTRA = {
    "SWE": {"för", "med", "till", "inom", "samt", "som", "vid", "från", "avseen", "avtal", "anbud", "delomr",
            "inkl", "det", "den", "ett", "upphandl", "avrop", "ramavt"},
    "ESP": {"del", "los", "las", "para", "por", "con", "una", "uno", "que", "sus", "segun", "median", "contra",
            "acuerd", "marco", "lote", "lotes", "licita", "expedi", "proced", "destin", "sobre", "entre", "desde",
            "mas", "cada", "dicho", "objeto", "pliego", "tramit", "ppt", "pcap", "sujeto", "regula", "harmon",
            "armoni", "ambito"},
}
EXTRA = {k: {w[:6] for w in v} for k, v in EXTRA.items()}
CFG = {
    "SWE": {"dir": "probe_swe", "start": dt.date(2023, 10, 1), "period": "signals and calls 2023-10-01 .. 2026-11-27 "
            "(eForms titles from late 2023; FI period)", "slice": None},
    "ESP": {"dir": "probe_esp", "start": dt.date(2023, 10, 1), "period": "signals and calls 2023-10-01 .. 2026-11-27 "
            "(eForms titles from late 2023; FI period)", "slice": None},
}


def fold(t):
    return "".join(ch for ch in unicodedata.normalize("NFKD", t) if not unicodedata.combining(ch))


def make_stems(cc, extra_add=()):
    if cc == "FIN":
        return fi_stems
    extra = EXTRA[cc] | set(extra_add)

    def st(t):
        if cc == "ESP":
            t = fold(t)
        s = fi_stems(t)
        return Stems({x for x in s if x not in extra}, [w for w in s.words if w[:6] not in extra])
    return st


def norm_id(cc, x):
    if cc == "FIN":
        return x
    x = str(x).upper()
    return re.sub(r"[^0-9]", "", x) if cc == "SWE" else re.sub(r"[^0-9A-Z]", "", x)


def norm_name(n):
    n = n.get("buyer-name")
    if isinstance(n, list):
        n = n[0] if n else None
    if not n:
        return None
    return "name:" + re.sub(r"[^0-9a-z]+", " ", fold(str(n)).lower()).strip()


def buyers_of(cc, n, stat):
    ids = {norm_id(cc, x) for x in (n.get("buyer-identifier") or [])} - {""}
    stat["notices"] += 1
    if ids:
        stat["with_id"] += 1
        return frozenset(ids)
    if cc == "FIN":
        return frozenset()
    nm = norm_name(n)
    if nm:
        stat["name_fallback"] += 1
        return frozenset({nm})
    return frozenset()


def load_country(cc, min_year=2023):
    if cc == "FIN":
        res = {r["publication-number"]: r for r in json.loads(
            (ROOT / "evidence/backtest-rerun-2026-11-28/input_can_results.json").read_text(encoding="utf-8"))["rows"]}
        cans = []
        for n in fi_load("can_2023_2025") + fi_load("can_2026"):
            r = res.get(n["publication-number"])
            if r:
                cans.append({**n, **{k: r.get(k) for k in ("procedure-type", "BT-759-LotResult", "BT-142-LotResult",
                                                           "BT-144-LotResult")}})
        pmc = json.loads((ROOT / "evidence/backtest-pin-to-cn-2026-11-28/input_pmc.json").read_text(encoding="utf-8"))["rows"]
        return {"can": cans, "cn": fi_load("cn_2023_2026"), "pin": fi_load("pin_2023_2026") + pmc}
    out = collections.defaultdict(list)
    for f in sorted((ROOT / "data/ted" / CFG[cc]["dir"]).glob("*.json")):
        typ, year = f.stem.split("_")
        if int(year) < min_year:
            continue
        out["pin" if typ == "pmc" else typ] += json.loads(f.read_text(encoding="utf-8"))["rows"]
    return out


def run_country(cc, out, extra_add=(), tag="", start=None, min_year=2023):
    start = start or (dt.date(2023, 10, 1) if cc == "FIN" else CFG[cc]["start"])
    st = make_stems(cc, extra_add)
    data = load_country(cc, min_year)
    stat = {k: collections.Counter() for k in ("can", "cn", "pin")}
    by = collections.defaultdict(list)
    titled = collections.Counter()
    for c in data["cn"]:
        b = buyers_of(cc, c, stat["cn"])
        t = core_title(c.get("notice-title"))
        if not t:
            continue
        titled["cn"] += 1
        rec = (d(c["publication-date"]), c.get("procedure-identifier"), st(t), t, c["publication-number"])
        for x in b:
            by[x].append(rec)

    def matches(buyers, s, pid=None, exclude=()):
        res, seen = [], set()
        for b in buyers:
            for rec in by.get(b, []):
                cd, cpid, cst, _, pno = rec
                if pno in seen or pno in exclude or (pid and cpid == pid):
                    continue
                j = jacc(s, cst)
                if j >= T:
                    seen.add(pno)
                    res.append((cd, rec, j))
        return res

    # rerun-failed
    sigs, seen = [], set()
    for n in data["can"]:
        buyers = buyers_of(cc, n, stat["can"])
        t = core_title(n.get("notice-title"))
        if not t or n.get("procedure-type") not in PROC_TYPES:
            continue
        cls = classify(n)
        if cc == "FIN" and t.lower().lstrip().startswith(("keskeytysilmoitus", "keskeytetty")):
            cls = "failed"
        if not cls:
            continue
        key = (buyers, t.lower(), cls)
        if key in seen:
            continue
        seen.add(key)
        if cls != "failed":
            continue
        s = st(t)
        pub = d(n["publication-date"])
        sigs.append(dict(pub=pub, p=pub, lo=start, hi=OBS_END - 60 * DAY, buyers=buyers, st=s, title=t,
                         pubno=n["publication-number"], buyer_name=n.get("buyer-name"),
                         ms=matches(buyers, s, n.get("procedure-identifier"), exclude=set(n.get("previous-notice-id-proc") or []))))
    r1, h1 = evaluate(sigs, 1, 60)
    # pin-to-cn
    pins, seen = [], set()
    for n in sorted(data["pin"], key=lambda n: n["publication-date"]):
        buyers = buyers_of(cc, n, stat["pin"])
        t = core_title(n.get("notice-title"))
        if not t:
            continue
        key = (buyers, t.lower())
        if key in seen:
            continue
        seen.add(key)
        s = st(t)
        pub = d(n["publication-date"])
        pins.append(dict(pub=pub, p=pub, lo=start, hi=OBS_END - 365 * DAY, buyers=buyers, st=s, title=t,
                         pubno=n["publication-number"], buyer_name=n.get("buyer-name"), ntype=n.get("notice-type"),
                         ms=matches(buyers, s, n.get("procedure-identifier"))))
    r2, h2 = evaluate(pins, 1, 365)
    # Rule-search PIN rules (scripts/search/rulelang.py semantics, held-out TEST split = signals 2025-2026):
    # PIN (not pmc) with any CPV starting with the prefixes -> cn of the same buyer, other procedure, same
    # 3-digit main CPV, title-stem Jaccard >= 0.3, +60..+365 d. rulelang keeps the first notice per
    # (buyer, procedure) for calls and per (buyer, title) for PINs, and calls in [start, OBS_END] only.
    scratch = collections.Counter()
    cseen, cn_by = set(), collections.defaultdict(list)
    for c in data["cn"]:
        b = buyers_of(cc, c, scratch)
        if not b:
            continue
        t = core_title(c.get("notice-title"))
        full = c.get("notice-title") or ""
        pid = c.get("procedure-identifier")
        key = (b, pid) if pid else (b, (t or full).lower())
        if key in cseen:
            continue
        cseen.add(key)
        pub = d(c["publication-date"])
        if not start <= pub <= OBS_END:
            continue
        cpvs = [x for x in (c.get("classification-cpv") or []) if x]
        rec = dict(pub=pub, pid=pid, st=st(t) if t else set(), title=t or full, pubno=c["publication-number"],
                   main=cpvs[0] if cpvs else "", real=bool(t))
        for x in b:
            cn_by[x].append(rec)
    sp_rows = []
    for rule, prefixes in (("search-pin-it-software", ("48", "72")), ("search-pin-consulting-social", ("79", "80", "98"))):
        psigs, pseen = [], set()
        for n in data["pin"]:
            if n.get("notice-type") == "pmc":
                continue
            b = buyers_of(cc, n, scratch)
            if not b:
                continue
            t = core_title(n.get("notice-title"))
            full = n.get("notice-title") or ""
            key = (b, (t or full).lower())
            if key in pseen:
                continue
            pseen.add(key)
            cpvs = [x for x in (n.get("classification-cpv") or []) if x]
            pub = d(n["publication-date"])
            if not any(x.startswith(prefixes) for x in cpvs) or pub.year < 2025:
                continue
            s = st(t) if t else set()
            main, pid, prev = (cpvs[0] if cpvs else ""), n.get("procedure-identifier"), set(n.get("previous-notice-id-proc") or [])
            ms, mseen = [], set()
            if t:
                for x in b:
                    for c in cn_by.get(x, ()):
                        if c["pubno"] in mseen or c["pubno"] == n["publication-number"] or c["pubno"] in prev:
                            continue
                        if (pid and c["pid"] == pid) or not main or c["main"][:3] != main[:3] or not c["real"]:
                            continue
                        j = jacc(s, c["st"])
                        if j < 0.3:
                            continue
                        mseen.add(c["pubno"])
                        ms.append((c["pub"], (c["pub"], c["pid"], c["st"], c["title"], c["pubno"]), round(j, 4)))
            psigs.append(dict(pub=pub, p=pub, lo=start - 60 * DAY, hi=OBS_END - 365 * DAY, buyers=b, st=s, title=t or full,
                              pubno=n["publication-number"], buyer_name=n.get("buyer-name"), ms=ms))
        r, h = evaluate(psigs, 60, 365)
        sp_rows.append((rule, r, h))
    period = "FI reference (scripts/backtest/rerun.py, pin_to_cn.py)" if cc == "FIN" else CFG[cc]["period"]
    rows = []
    for rule, r, hits in [("rerun-failed", r1, h1), ("pin-to-cn", r2, h2)] + sp_rows:
        beats = bool(r["lift"] and r["lift"] >= 1.5 and r["hits"] > r["control_max"])
        rows.append({"id": f"{cc}{tag}/{rule}", "country": cc, "rule": rule, "variant": tag.strip("/") or "primary",
                     "window": WINDOW_TEXT[rule],
                     "period": period, "slice": CFG.get(cc, {}).get("slice"), **r, "beats_chance": beats})
        out(fmt(f"{cc}{tag}/{rule}", r) + f"  beats chance: {'yes' if beats else 'no'}")
    cov = {k: {"notices": v["notices"], "with_buyer_id": v["with_id"], "name_fallback": v["name_fallback"],
               "pct_with_id": round(100 * v["with_id"] / v["notices"], 1) if v["notices"] else None}
           for k, v in stat.items()}
    out(f"  data period: {period if not tag.startswith('/slice') else 'signals and calls 2025-01-01 .. 2026-11-27 (slice)'}"
        "; search-pin rows: signals 2025-26 (held-out split)")
    out(f"  buyer-id coverage: " + "; ".join(f"{k} {c['pct_with_id']}% of {c['notices']} (name fallback {c['name_fallback']})"
                                             for k, c in cov.items()))
    out(f"  signals: {len(sigs)} failed awards, {len(pins)} PIN/pmc (first per buyer+title); calls with a real title {titled['cn']}")

    def case(s, h, rule):
        off, cd, rec, sim = h
        return {"country": cc, "rule": rule, "buyer": s["buyer_name"], "buyer_id": sorted(s["buyers"]),
                "signal": {"notice": s["pubno"], "published": str(s["pub"]), "title": s["title"], "url": url(s["pubno"])},
                "tender": {"notice": rec[4], "published": str(cd), "title": rec[3], "url": url(rec[4])},
                "title_similarity": round(sim, 2), "lead_days": (cd - s["pub"]).days}
    cases, spot = [], []
    for rule, _, hits in [("rerun-failed", r1, h1), ("pin-to-cn", r2, h2)] + sp_rows:
        allc = [case(s, h, rule) for s, h in hits]
        picked, bseen = [], set()
        for c in sorted(allc, key=lambda c: (-c["title_similarity"], -c["lead_days"], c["signal"]["notice"])):
            key = c["buyer_id"][0] if c["buyer_id"] else c["buyer"]
            if key in bseen or c["lead_days"] < 7:
                continue
            bseen.add(key)
            picked.append(c)
            if len(picked) == 5:
                break
        cases += picked
        if rule in ("rerun-failed", "pin-to-cn"):
            rng = random.Random(1)
            spot += rng.sample(allc, min(10, len(allc)))
    return rows, cov, cases, spot


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    out = Report()
    out("Country transfer of rerun-failed (failed/60d/all) and pin-to-cn (pin/365d/all); same engine, same control")
    out()
    allrows, covs, allcases, spots = [], {}, [], {}
    for cc in ["FIN"] + [c for c in ("SWE", "ESP") if (ROOT / "data/ted" / CFG[c]["dir"]).exists()]:
        rows, cov, cases, spot = run_country(cc, out)
        out()
        if cc == "FIN":
            ref = {r["rule"]: (r["hits"], r["n"]) for r in rows}
            if ref != FI_REF:
                raise SystemExit(f"FIN path does not reproduce the Finnish evidence: {ref}")
            out(f"FIN path reproduces the Finnish evidence (hits, n): {FI_REF}")
            out()
        allrows += rows
        covs[cc] = cov
        if cc != "FIN":
            allcases += cases
            spots[cc] = spot
        if cc == "ESP":  # sensitivity, added after the spot-check (one-word generic titles 'Suministro(s)' matched)
            out(f"ESP sensitivity: contract-type words {sorted(ESP_GENERIC)} also treated as stopwords")
            r2 = run_country(cc, out, ESP_GENERIC, "/generic-stop")[0]
            out()
            allrows += r2
            out("ESP sensitivity: period sliced to 2025-01-01 .. 2026-11-27 (signals, calls and control dates)")
            r3 = run_country(cc, out, (), "/slice-2025-26", dt.date(2025, 1, 1), 2025)[0]
            out()
            allrows += r3
    # miner-rerun needs cancellation notices; Viran's set is the only source the Finnish rule uses.
    import duckdb
    nv = dict(duckdb.connect().execute(
        "select country, count(*) from read_parquet(?) where notice_type = ? and country in (?, ?) group by 1",
        [(ROOT / "data/viran/notices.parquet").as_posix(), "cancellation", "SE", "ES"]).fetchall())
    not_run = [{"rule": "miner-rerun", "country": cc, "status": "not run",
                "why": f"data/viran/notices.parquet has {nv.get(cc, 0)} cancellation notices for {cc} (< 30 needed); "
                       "no title-prefix equivalent of KESKEYTYSILMOITUS found either"} for cc in ("SE", "ES")]
    not_run.append({"rule": "inhouse", "country": "SE, ES", "status": "not applicable",
                    "why": "Finland-only by design (Finnish in-house register / hankintalaki)"})
    for x in not_run:
        out(f"{x['country']}/{x['rule']}: {x['status']}: {x['why']}")
    EV.mkdir(parents=True, exist_ok=True)
    head = [f"run_at {dt.datetime.now().isoformat(timespec='seconds')}", f"command .venv/Scripts/python.exe -I {SCRIPT}", ""]
    (EV / "summary.txt").write_text("\n".join(head + out.lines) + "\n", encoding="utf-8")
    (EV / "results.json").write_text(json.dumps({"rows": allrows, "buyer_id_coverage": covs, "not_run": not_run,
                                                 "extra_stopwords": {k: sorted(v) for k, v in EXTRA.items()},
                                                 "inputs": ["data/ted/probe_swe/*.json", "data/ted/probe_esp/*.json"]},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    (EV / "cases.json").write_text(json.dumps(allcases, ensure_ascii=False, indent=1), encoding="utf-8")
    sp = {cc: [{"rule": c["rule"], "signal": c["signal"]["title"], "tender": c["tender"]["title"],
                "sim": c["title_similarity"], "signal_url": c["signal"]["url"], "tender_url": c["tender"]["url"]}
               for c in v] for cc, v in spots.items()}
    (EV / "spotcheck.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", EV.relative_to(ROOT))


if __name__ == "__main__":
    main()
