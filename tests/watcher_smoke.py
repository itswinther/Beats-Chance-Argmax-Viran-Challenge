"""Smoke test for the Maritime watcher (watcher/app.py), offline: a fixed TED fixture, no network.

  1. The bundle is current: its rules are exactly the rules.json rules with beats_chance = true, with the same
     backtest numbers; its playbook steps are contract.PLAYBOOK_STEPS; the title matcher equals the backtest's.
  2. The app refuses any host but the TED API.
  3. Day 1 (2026-11-28): /health, /chat "rules", /chat "scan" (source "scheduled", as the cron trigger) on the
     fixture -> exactly the expected flags, each explainable (rule in words, TED link and date, window, track
     record vs chance, playbook from the allowed steps); the HubSpot import CSV has the product's columns.
  4. Day 2 (2026-12-04): a re-run call arrives -> the open flag becomes a live hit ("status").

Run: .venv/Scripts/python.exe -I tests/watcher_smoke.py   (exit 0 = PASS)
"""
from __future__ import annotations

import ast
import csv
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W = ROOT / "watcher"
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts/backtest"))


def fail(msg):
    print(f"FAIL watcher_smoke: {msg}")
    raise SystemExit(1)


def check(cond, msg):
    if not cond:
        fail(msg)


def notice(pubno, date, ntype, bid, bname, cpvs, title, proc=None, ptype="open", lots=None):
    n = {"publication-number": pubno, "publication-date": date + "+01:00", "notice-type": ntype,
         "buyer-identifier": [bid], "buyer-name": {"fin": [bname]}, "classification-cpv": cpvs,
         "notice-title": {"eng": title, "fin": title}, "procedure-identifier": proc or f"proc-{pubno}",
         "procedure-type": ptype}
    if lots:
        n["BT-142-LotResult"] = lots
    return n


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def chat(port, message, source="cli"):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/chat", method="POST",
                                 data=json.dumps({"message": message, "source": source}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))["response"]


def run_app(data_dir, fixture, today):
    port = free_port()
    env = {**os.environ, "PORT": str(port), "DATA_DIR": str(data_dir), "WATCHER_FIXTURE": str(fixture),
           "WATCHER_TODAY": today, "PYTHONIOENCODING": "utf-8"}
    p = subprocess.Popen([sys.executable, "-I", str(W / "app.py")], env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                if r.status == 200 and r.read() == b"ok":
                    return p, port
        except OSError:
            time.sleep(0.1)
    p.kill()
    fail("app did not answer /health: " + p.stdout.read().decode("utf-8", "replace")[-800:])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    # ---- 1. bundle is current
    bundle = json.loads((W / "rules_bundle.json").read_text(encoding="utf-8"))
    rules = {r["rule_id"]: r for r in json.loads((ROOT / "data/derived/rules.json").read_text(encoding="utf-8"))["rules"]}
    want = {k for k, r in rules.items() if r.get("beats_chance") is True}
    got = {r["rule_id"] for r in bundle["rules"]}
    check(got == want, f"bundle rules {sorted(got)} != beats_chance rules {sorted(want)}: run watcher/bundle.py")
    for r in bundle["rules"]:
        b, rb = r["backtest"], rules[r["rule_id"]]["backtest"]
        for k in ("n", "hits", "control_mean", "control_max", "lift"):
            check(b[k] == rb.get(k), f"{r['rule_id']} backtest {k} {b[k]} != rules.json {rb.get(k)}: run watcher/bundle.py")
        check(r["logic"] == rules[r["rule_id"]]["logic"], f"{r['rule_id']}: logic differs from rules.json")
        check(r.get("watch"), f"{r['rule_id']}: no TED watch definition")
    from contract import PLAYBOOK_STEPS
    check(bundle["playbook_steps"] == PLAYBOOK_STEPS, "playbook steps differ from contract.PLAYBOOK_STEPS")

    os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="watcher-import-")
    spec = importlib.util.spec_from_file_location("watcher_app", W / "app.py")
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    import title_retender as tr
    check(app.STOP == tr.STOP, "title stop words differ from scripts/backtest/title_retender.py")
    for t in ("Finland – Software – Potilastietojärjestelmän hankinta 2027, osa 2", "Suomi – x – Siivouspalvelut Oy:lle"):
        check(app.core_title(t) == tr.core_title(t) and app.stems(app.core_title(t)) == tr.stems(tr.core_title(t)),
              f"title matcher differs on {t!r}")
    serve = ast.parse((ROOT / "site/serve.py").read_text(encoding="utf-8"))
    custom = next(ast.literal_eval(n.value) for n in serve.body if isinstance(n, ast.Assign)
                  and getattr(n.targets[0], "id", "") == "CUSTOM")
    hub_cols = ["Deal name", "Deal stage", "Close date", "Amount", "Description", "Next step"] + [c[0] for c in custom]
    check(app.HUB_COLS == hub_cols, "HubSpot CSV columns differ from site/serve.py HUB_COLS")

    # ---- 2. no host but TED
    try:
        app.http_post_json("https://example.com/x", {})
        fail("app posted to a host other than the TED API")
    except PermissionError:
        pass

    # ---- fixture
    reg = next(r for r in csv.DictReader((W / "inhouse_forward.csv").open(encoding="utf-8"))
               if r["source"] == "register" and r["buyer_id"] and r["cpv_prefixes"] == "48;72")
    day1 = [
        notice("900001-2026", "2026-11-25", "can-standard", "1111111-1", "Testikaupunki", ["48000000"],
               "Finland – Software package – Potilastietojärjestelmän hankinta 2027", proc="p-a", lots=["clos-nw"]),
        notice("900002-2026", "2026-11-24", "pin-only", "2222222-2", "Testikunta", ["72000000"],
               "Finland – IT services – Toiminnanohjausjärjestelmän uudistus"),
        notice("900003-2026", "2026-11-23", "pmc", reg["buyer_id"], reg["buyer"], ["48000000", "79200000"],
               "Finland – Business services – Markkinavuoropuhelu: talous- ja henkilöstöhallinnon järjestelmä"),
        notice("900004-2026", "2026-11-26", "cn-standard", "3333333-3", "Muu Oy", ["45000000"],
               "Finland – Construction work – Koulun peruskorjaus"),
        notice("900005-2026", "2026-11-26", "can-standard", "4444444-4", "Testiyhtymä", ["90910000"],
               "Finland – Cleaning services – Keskeytysilmoitus: siivouspalvelut", ptype="neg-wo-call"),
        notice("900006-2026", "2026-11-26", "pin-only", "5555555-5", "Legacy", ["72000000"], "Finland-Espoo: IT services"),
        notice("900007-2026", "2026-10-01", "pin-only", "6666666-6", "Vanha", ["72000000"],
               "Finland – IT services – Liian vanha ennakkoilmoitus"),  # outside the 7-day scan
    ]
    expected = {"rerun-failed:900001-2026", "search-pin-in-it-and-software-same-field:900002-2026",
                "inhouse-law-transition:900003-2026", "miner-rerun:900005-2026"}
    tmp = Path(tempfile.mkdtemp(prefix="watcher-smoke-"))
    data, fx = tmp / "data", tmp / "fixture.json"
    fx.write_text(json.dumps(day1, ensure_ascii=False), encoding="utf-8")

    # ---- 3. day 1
    p, port = run_app(data, fx, "2026-11-28")
    try:
        r = chat(port, "rules")
        for rid in want:
            check(rid in r, f"'rules' reply lacks {rid}")
        check("by chance" in r and "Not applied" in r, "'rules' reply lacks track records or the not-applied list")
        r = chat(port, "scan", source="scheduled")
        check("New flags: 4" in r, f"scan should give 4 new flags, got: {r[:300]}")
        st = json.loads((data / "state.json").read_text(encoding="utf-8"))
        check(set(st["flags"]) == expected, f"flags {sorted(st['flags'])} != {sorted(expected)}")
        for f in st["flags"].values():
            check(f["signal"]["source_url"].startswith("https://ted.europa.eu/en/notice/-/detail/"), f"{f['flag_id']}: url")
            check(f["rule_in_words"].startswith("IF ") and "THEN" in f["rule_in_words"], f"{f['flag_id']}: rule in words")
            check("by chance" in f["track_record"], f"{f['flag_id']}: no track record vs chance")
            check(f["window_start"] <= f["expected_date"] <= f["window_end"], f"{f['flag_id']}: expected date outside window")
            check(f["signal"]["date"] < f["window_start"] or f["status"] != "open", f"{f['flag_id']}: window before signal")
            check(f["expected_basis"] and f["basis"], f"{f['flag_id']}: no basis")
            check(f["playbook"] and all(s["step"] in PLAYBOOK_STEPS for s in f["playbook"]), f"{f['flag_id']}: playbook")
            check(f["crm"]["status"] == "none", f"{f['flag_id']}: CRM must not be pushed by the agent")
        ih = st["flags"]["inhouse-law-transition:900003-2026"]
        check("pin-to-cn" in ih["also_fires"] and ih["register"][0]["buyer"] == reg["buyer"], "in-house flag details")
        check("pin-to-cn" in st["flags"]["search-pin-in-it-and-software-same-field:900002-2026"]["also_fires"],
              "search rule should outrank pin-to-cn")
        r = chat(port, "what's new")
        check("900001-2026" in r and "Nothing was sent to anyone" in r, "'today' digest")
        check("Potilastieto" in chat(port, "flag 900001-2026"), "'flag' detail")
        check("today" in chat(port, "hello").lower(), "help text")
        with (data / "hubspot" / "new_flags_2026-11-28.csv").open(encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh))
        check(rows[0] == hub_cols and len(rows) == 5, f"HubSpot CSV: header or {len(rows) - 1} rows")
        check((data / "flags" / "2026-11-28.json").exists(), "day file not written")
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/export/hubspot.csv?date=2026-11-28", timeout=5) as resp:
            check(resp.status == 200 and b"Deal name" in resp.read(), "CSV export endpoint")
    finally:
        p.kill()

    # ---- 4. day 2: the re-run call arrives
    day2 = day1 + [notice("900010-2026", "2026-12-03", "cn-standard", "1111111-1", "Testikaupunki", ["48000000"],
                          "Finland – Software package – Potilastietojärjestelmän hankinta 2027", proc="p-b")]
    fx.write_text(json.dumps(day2, ensure_ascii=False), encoding="utf-8")
    p, port = run_app(data, fx, "2026-12-04")
    try:
        r = chat(port, "scan")
        check("predicted calls arrived: 1" in r, f"day 2 scan should close one flag: {r[:300]}")
        st = json.loads((data / "state.json").read_text(encoding="utf-8"))
        f = st["flags"]["rerun-failed:900001-2026"]
        check(f["status"] == "call_arrived" and f["outcome"]["call"] == "900010-2026" and f["outcome"]["lead_days"] == 8,
              f"re-run outcome: {f['status']} {f.get('outcome')}")
        check("1 predicted calls arrived" in chat(port, "status"), "'status' live record")
    finally:
        p.kill()
    print(f"PASS watcher_smoke: bundle current ({len(want)} rules), 4 fixture flags explainable, CSV ok, live hit recorded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
