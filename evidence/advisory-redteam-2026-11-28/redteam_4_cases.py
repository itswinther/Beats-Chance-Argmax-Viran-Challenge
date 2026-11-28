"""Advisory red-team of data/derived/cases.json: was the same need already public before the tender?

For every case (signal date X, tender date Y, buyer Y-tunnus) list notices of the SAME buyer with a similar
title (title-stem Jaccard >= 0.5 against the tender title) published before Y, from Viran's notices.parquet
and our TED snapshot (calls, PINs, awards). A notice of the same need between X and Y means Viran's first
sighting is earlier than `viran_earliest_date`, so `lead_vs_viran_days` is overstated. Read-only.
Run: .venv/Scripts/python.exe -I evidence/advisory-redteam-2026-11-28/redteam_4_cases.py
Writes evidence/advisory-redteam-2026-11-28/redteam_4_cases.{txt,json}
"""
import datetime as dt, json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/backtest")); sys.stdout.reconfigure(encoding="utf-8")
import duckdb
import engine as E

cases = json.loads((ROOT / "data/derived/cases.json").read_text(encoding="utf-8"))["cases"]
con = duckdb.connect(); con.sql("SET enable_progress_bar=false")
viran = con.sql("SELECT notice_ref, notice_type, published_at::DATE AS d, buyer_id, title FROM "
                f"'{(ROOT / 'data/viran/notices.parquet').as_posix()}' WHERE country='FI' AND buyer_id IS NOT NULL").fetchall()
notices = [(r[0], r[1] or "?", r[2], {r[3]}, r[4] or "") for r in viran]
for f, kind in (("cn_2023_2026", "call"), ("pin_2023_2026", "PIN"), ("can_2023_2025", "award"), ("can_2026", "award")):
    for n in json.loads((ROOT / f"data/ted/probe/{f}.json").read_text(encoding="utf-8")):
        notices.append(("ted:FI:" + n["publication-number"], kind, E.d(n["publication-date"]), set(n.get("buyer-identifier") or []), n.get("notice-title") or ""))
by_buyer = {}
for ref, kind, d, bids, title in notices:
    for b in bids:
        by_buyer.setdefault(b, []).append((ref, kind, d, title))

def st(t):
    return E.stems(E.core_title(t) or t)

out, rows = [], []
def o(s=""): print(s); out.append(s)
o(f"cases: {len(cases)}")
bad = 0
for c in cases:
    X, Y = dt.date.fromisoformat(c["signal"]["date"]), dt.date.fromisoformat(c["tender"]["date"])
    tref = c["tender"]["notice_ref"].split(":")[-1]
    ts = st(c["tender"]["title"]); b = c["tender"].get("buyer_id")
    prior = []
    for ref, kind, d, title in by_buyer.get(b, []):
        if d < Y and tref not in ref and E.jacc(ts, st(title)) >= 0.5:
            prior.append((d, kind, ref, (E.core_title(title) or title)[:60]))
    prior = sorted(set(prior))
    between = [p for p in prior if X < p[0] < Y]
    claimed = c.get("viran_earliest_date")
    first_between = between[0][0] if between else None
    overstated = bool(first_between and (claimed is None or dt.date.fromisoformat(claimed) > first_between))
    bad += overstated
    rows.append({"case_id": c["case_id"], "rule_id": c["rule_id"], "X": str(X), "Y": str(Y), "claimed_viran_earliest": claimed,
                 "claimed_lead_vs_viran": c.get("lead_vs_viran_days"),
                 "same_need_between_X_and_Y": [(str(d), k, r, t) for d, k, r, t in between],
                 "same_need_before_X": [(str(d), k, r, t) for d, k, r, t in prior if d <= X][-3:],
                 "lead_vs_viran_overstated": overstated,
                 "corrected_lead_vs_viran_days": (first_between - X).days if first_between else c.get("lead_vs_viran_days")})
    flag = "OVERSTATED" if overstated else ("no buyer id" if not b else "ok")
    o(f"{flag:10s} {c['case_id'][:52]:52s} X={X} Y={Y} claimed first notice {claimed} | same need between: "
      + ("; ".join(f"{d} {k} {r}" for d, k, r, _ in between[:3]) or "-"))
o()
o(f"cases where Viran's data already shows the same need between signal and tender (lead vs Viran overstated): {bad} of {len(cases)}")
o(f"cases without a buyer id (not checkable): {sum(1 for c in cases if not c['tender'].get('buyer_id'))}")
(pathlib.Path(__file__).with_suffix(".txt")).write_text(f"run_at {dt.datetime.now().isoformat(timespec='seconds')}\n\n" + "\n".join(out) + "\n", encoding="utf-8")
(pathlib.Path(__file__).with_suffix(".json")).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
