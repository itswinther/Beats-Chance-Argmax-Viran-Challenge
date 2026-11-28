"""Snapshot of the live Maritime agent (argmax-tender-watch-v2) -> data/derived/watcher_status.json.

Runs `maritime chat argmax-tender-watch-v2 "status"` and `"today"` (the CLI must be installed and logged in; this
script never reads, prints or stores the CLI's token) and parses the plain-text replies into:
  pulled_at, record_since, last_scan {time, ok, notices, new_flags}, flags_total, outcome counts,
  rules [{rule_id, flags, calls_arrived, windows_closed, track_record}],
  hits [{buyer, rule_id, signal_date, signal_notice, signal_url, call_notice, call_date, call_url, lead_days}],
  top_flags [{buyer, buyer_id, what, rule_id, rule, why, signal_url, signal_date, expect, next_step}]
A hit's signal notice number is not in the agent's reply, so it is looked up in the local TED snapshot
(an award / PIN / call of that buyer published on the signal date); left null when none or several match.
If the CLI or the network fails, the previous file is kept and the script exits 0 with a warning (offline demo).

Run: .venv/Scripts/python.exe -I scripts/watcher_pull.py
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/derived/watcher_status.json"
AGENT = "argmax-tender-watch-v2"
TED = "https://ted.europa.eu/en/notice/-/detail/"
NO = r"\d{1,6}-\d{4}"


def ask(msg: str, timeout: int = 180) -> str | None:
    exe = shutil.which("maritime") or shutil.which("maritime.cmd")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "chat", AGENT, msg], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 and r.stdout.strip() else None


def fi_date(s: str) -> str | None:
    m = re.match(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s or "")
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None


def parse_status(t: str) -> dict:
    out = {"rules": []}
    m = re.search(r"Live record since (\S+?):\s*(\d+) flags;([^\n]*)", t)
    if m:
        out["record_since"], out["flags_total"] = m.group(1), int(m.group(2))
        out["outcomes"] = {k: int(v) for k, v in re.findall(r"(\w+) (\d+)", m.group(3))}
    for rid, rest in re.findall(r"^- ([\w-]+): (.+)$", t, re.M):
        g = lambda pat: (lambda x: int(x.group(1)) if x else None)(re.search(pat, rest))  # noqa: E731
        tr = re.search(r"backtest (.+)$", rest)
        out["rules"].append({"rule_id": rid, "flags": g(r"(\d+) flags"), "calls_arrived": g(r"(\d+) predicted calls arrived"),
                             "windows_closed": g(r"(\d+) windows closed"), "track_record": tr.group(1) if tr else None})
    m = re.search(r"Last scan (\S+?):\s*(\w+), (\d+) notices, (\d+) new flags", t)
    if m:
        out["last_scan"] = {"time": m.group(1), "status": m.group(2), "notices": int(m.group(3)),
                            "new_flags": int(m.group(4))}
    return out


def parse_today(t: str) -> dict:
    out = {"top_flags": [], "hits": []}
    m = re.search(r"New flags ([\d.]+): (\d+)", t)
    if m:
        out["today"] = {"date": fi_date(m.group(1)), "new_flags": int(m.group(2))}
    for block in re.split(r"\n(?=\d+\. )", "\n" + t.split("Predicted calls that arrived")[0]):
        head = re.match(r"\s*(\d+)\. (.+?) \(([\d-]+)\): (.+)", block)
        if not head:
            continue
        f = {"rank": int(head.group(1)), "buyer": head.group(2), "buyer_id": head.group(3), "what": head.group(4).strip()}
        for key, label in (("rule", "Rule"), ("why", "Why"), ("signal", "Signal"), ("expect", "Expect the call"),
                           ("next_step", "Next step"), ("also_fires", "Also fires")):
            mm = re.search(rf"^\s*{label}: (.+)$", block, re.M)
            f[key] = mm.group(1).strip() if mm else None
        rr = re.search(r"\[([\w-]+)\]", f["rule"] or "")
        f["rule_id"] = rr.group(1) if rr else None
        ss = re.match(r"(\S+) \(([\d.]+)\)", f.pop("signal") or "")
        f["signal_url"], f["signal_date"] = (ss.group(1), fi_date(ss.group(2))) if ss else (None, None)
        out["top_flags"].append(f)
    tail = t.split("Predicted calls that arrived", 1)
    if len(tail) == 2:
        n = re.match(r":\s*(\d+)", tail[1])
        out["hits_total"] = int(n.group(1)) if n else None
        for buyer, rid, sd, cno, cd, lead, u in re.findall(
                rf"^\s*- (.+?): ([\w-]+) signal ([\d.]+) -> call ({NO}) \(([\d.]+), (\d+) d\) (\S+)", tail[1], re.M):
            out["hits"].append({"buyer": buyer, "rule_id": rid, "signal_date": fi_date(sd), "signal_notice": None,
                                "signal_url": None, "call_notice": cno, "call_date": fi_date(cd),
                                "call_url": u, "lead_days": int(lead)})
    return out


def resolve_signals(hits: list[dict]) -> None:
    """Find each hit's signal notice in the local TED snapshot: same buyer name, published on the signal date."""
    rows = []
    for name in ("can_2026", "pin_2023_2026", "cn_2023_2026"):
        p = ROOT / f"data/ted/probe/{name}.json"
        if p.exists():
            rows += json.loads(p.read_text(encoding="utf-8"))
    for h in hits:
        cand = {n["publication-number"] for n in rows if (n.get("publication-date") or "")[:10] == h["signal_date"]
                and h["buyer"] in (n.get("buyer-name") or []) and n["publication-number"] != h["call_notice"]}
        if len(cand) == 1:
            h["signal_notice"] = cand.pop()
            h["signal_url"] = TED + h["signal_notice"]
            h["signal_resolved_from"] = "local TED snapshot (buyer + publication date)"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    status, today = ask("status"), ask("today")
    if not status or not today:
        print(f"warning: the Maritime agent did not answer; kept {OUT.relative_to(ROOT)}"
              + ("" if OUT.exists() else " (no previous snapshot)"))
        return 0
    snap = {"pulled_at": dt.datetime.now(ZoneInfo("Europe/Helsinki")).isoformat(timespec="seconds"),
            "agent": AGENT, "source": f'maritime chat {AGENT} "status" / "today"'}
    snap.update(parse_status(status))
    snap.update(parse_today(today))
    resolve_signals(snap["hits"])
    if not snap.get("last_scan") and not snap.get("top_flags"):
        print("warning: could not parse the agent's replies; kept the previous snapshot")
        return 0
    OUT.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    ls = snap.get("last_scan") or {}
    print(f"wrote {OUT.relative_to(ROOT)}: last scan {ls.get('time')} ({ls.get('notices')} notices), "
          f"{snap.get('flags_total')} flags, {len(snap['hits'])} hits, {len(snap['top_flags'])} top flags")
    return 0


if __name__ == "__main__":
    sys.exit(main())
