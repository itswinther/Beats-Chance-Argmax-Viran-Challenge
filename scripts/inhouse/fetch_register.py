"""Snapshot the State Treasury register of in-house contracts continued by exception.

The page https://www.tutkihallintoa.fi/julkiset-hankinnat/poikkeuksellisesti-jatkettavat-sidosyksikkosopimukset/
embeds a public Power BI report. The site hands out a public embed token at its own REST
endpoint (the same call the page makes in a browser). With it we read the report layout
(modelsAndExploration) and replay its table visuals' queries (querydata) to get the rows.

Step 1 (this script, --layout): save the report layout + model schema to evidence (no token saved).
Step 2 (--query): replay the table visual(s) and write register_raw.json.
Run: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/fetch_register.py --layout
"""
from __future__ import annotations

import argparse
import gzip
import json
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "evidence/inhouse-2026-11-28"
PAGE = "https://www.tutkihallintoa.fi/julkiset-hankinnat/poikkeuksellisesti-jatkettavat-sidosyksikkosopimukset/"
GROUP = "60aed8b2-ec4c-4202-86e1-9531ef389f47"
REPORT = "b4633140-ab6f-453d-bf4a-53e81866fa6f"
TOKEN_URL = ("https://www.tutkihallintoa.fi/wp-json/wp/v2/powerbi/ext/getReportToken"
             f"?embed_type=report&group_id={GROUP}&id={REPORT}&dashboard_id=")
CLUSTER = "https://wabi-north-europe-q-primary-redirect.analysis.windows.net"
UA = {"User-Agent": "Mozilla/5.0"}


def http(url: str, token: str | None = None, body: dict | None = None):
    h = dict(UA)
    if token:
        h["Authorization"] = f"EmbedToken {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json;charset=UTF-8"
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8-sig"))


def token() -> str:
    return http(TOKEN_URL)["token"]


def layout() -> dict:
    tok = token()
    m = http(f"{CLUSTER}/explore/reports/{REPORT}/modelsAndExploration?preferReadOnlySession=true", tok)
    (OUT / "register_layout.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    return m


def query(body: dict) -> dict:
    tok = token()
    return http(f"{CLUSTER}/explore/querydata?synchronous=true", tok, body)


def table_fields(m: dict) -> list[dict]:
    d = json.loads(m["exploration"]["explorationContent"]["explorationDocument"])
    for p in d["pages"]["pages"]:
        for vc in p["visualContainers"]:
            v = vc["content"].get("visual", {})
            if v.get("visualType") == "tableEx":
                return v["query"]["queryState"]["Values"]["projections"]
    raise SystemExit("no table visual in report")


def build_body(m: dict, projections: list[dict], count: int, restart=None) -> dict:
    model = m["models"][0]
    ent = "JatkettavatSidosyksikkösopimukset"
    select = []
    for pr in projections:
        f = json.loads(json.dumps(pr["field"]))
        kind = next(iter(f))
        f[kind]["Expression"] = {"SourceRef": {"Source": "j"}}
        select.append({**f, "Name": pr["queryRef"]})
    q = {"Version": 2,
         "From": [{"Name": "j", "Entity": ent, "Type": 0}, {"Name": "k", "Entity": "Kieli", "Type": 0}],
         "Select": select,
         "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "k"}},
                                                                    "Property": "Kieli"}}],
                                         "Values": [[{"Literal": {"Value": "'Suomi'"}}]]}}}]}
    window = {"Count": count}
    if restart:
        window["RestartTokens"] = restart
    binding = {"Primary": {"Groupings": [{"Projections": list(range(len(select)))}]},
               "DataReduction": {"DataVolume": 3, "Primary": {"Window": window}}, "Version": 1}
    return {"version": "1.0.0", "queries": [{"Query": {"Commands": [{"SemanticQueryDataShapeCommand": {
        "Query": q, "Binding": binding}}]}, "QueryId": "",
        "ApplicationContext": {"DatasetId": model["dbName"], "Sources": [{"ReportId": REPORT}]}}],
        "cancelQueries": [], "modelId": model["id"]}


def decode_dsr(resp: dict, projections: list[dict]):
    """Decode Power BI's compressed DSR table: R = 'repeat previous' bitmask, Ø = null bitmask.

    Columns are mapped by the schema names (G0.., M0..) through the descriptor to the visual's
    display names; T=7 values are epoch milliseconds and become ISO dates.
    """
    import datetime as _dt
    data = resp["results"][0]["result"]["data"]
    calc_to_ref = {s["Value"]: s["Name"] for s in data["descriptor"]["Select"]}
    ref_to_name = {p["queryRef"]: (p.get("displayName") or p["queryRef"]) for p in projections}
    ds = data["dsr"]["DS"][0]
    dicts = ds.get("ValueDicts", {})
    rows_raw = ds["PH"][0].get("DM0", [])
    schema = rows_raw[0]["S"] if rows_raw else []
    out, prev = [], [None] * len(schema)
    for r in rows_raw:
        vals = list(r.get("C", []))
        rep, nul = r.get("R", 0), r.get("Ø", 0)
        row = []
        for i, col in enumerate(schema):
            if rep >> i & 1:
                v = prev[i]
            elif nul >> i & 1:
                v = None
            else:
                v = vals.pop(0) if vals else None
                if col.get("DN") and isinstance(v, int):
                    v = dicts[col["DN"]][v]
                elif col.get("T") == 7 and isinstance(v, (int, float)):
                    v = _dt.datetime.fromtimestamp(v / 1000, _dt.timezone.utc).date().isoformat()
            row.append(v)
        prev = row
        rec = {}
        for col, v in zip(schema, row):
            ref = calc_to_ref.get(col["N"])
            if ref is None:   # dynamic format string columns (M1, M3): not data
                continue
            rec[ref_to_name.get(ref, ref)] = v
        out.append(rec)
    return out, ds.get("RT")


def fetch_rows(m: dict) -> tuple[list[dict], list[dict]]:
    projections = table_fields(m)
    names = [p.get("displayName") or p["queryRef"] for p in projections]
    rows, restart, pages = [], None, 0
    while True:
        resp = query(build_body(m, projections, 5000, restart))
        (OUT / f"register_querydata_page{pages}.json").write_text(json.dumps(resp, ensure_ascii=False), encoding="utf-8")
        got, restart = decode_dsr(resp, projections)
        rows += got
        pages += 1
        if not restart or not got or pages > 10:
            break
    return rows, projections


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", action="store_true")
    ap.add_argument("--query", action="store_true")
    a = ap.parse_args()
    if a.layout:
        m = layout()
        print(list(m.keys()))
    if a.query:
        m = json.loads((OUT / "register_layout.json").read_text(encoding="utf-8"))
        rows, projections = fetch_rows(m)
        model = m["models"][0]
        out = {"source_page": PAGE, "powerbi_report_id": REPORT,
               "dataset_last_refresh_utc": model.get("LastRefreshTime"),
               "fetched_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
               "language_filter": "Kieli = 'Suomi' (the report's own locked filter)",
               "columns": [p.get("displayName") for p in projections], "n_rows": len(rows), "rows": rows}
        (OUT / "register_raw.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(len(rows), "rows; last refresh", model.get("LastRefreshTime"))
        for r in rows[:3]:
            print(r)
