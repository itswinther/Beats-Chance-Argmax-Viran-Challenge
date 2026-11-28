"""Q2 extras: unique PINs explicitly followed by a CN; CAN->CN linkage via procedure-identifier."""
import json, pathlib, datetime as dt, statistics
P = pathlib.Path(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'data', 'ted', 'probe'))
L = lambda f: json.loads((P/f).read_text(encoding="utf-8"))
pins, cns, cans = L("pin_2023_2026.json"), L("cn_2023_2026.json"), L("can_2023_2025.json") + L("can_2026.json")
po = {p["publication-number"]: p for p in pins if p["notice-type"] == "pin-only" and p["publication-date"][:10] <= "2025-11-27"}
linked = {i for c in cns for i in (c.get("previous-planning-identifier-lot") or []) if i in po}
print(f"pin-only published 2023-01..2025-11: {len(po)}; explicitly referenced by a later CN: {len(linked)} ({100*len(linked)/len(po):.1f}%)")
cnp = {c["procedure-identifier"]: c for c in cns if c.get("procedure-identifier")}
m = [(c, cnp[c["procedure-identifier"]]) for c in cans if c.get("procedure-identifier") in cnp]
lag = [(dt.date.fromisoformat(a["publication-date"][:10]) - dt.date.fromisoformat(b["publication-date"][:10])).days for a, b in m]
print(f"CANs (2023-2026) whose procedure-identifier matches a fetched CN: {len(m)} / {len(cans)}; median CN->CAN lag {statistics.median(lag)} d")
cnn = {c["publication-number"] for c in cns}
pv = [c for c in cans if any(x in cnn for x in (c.get("previous-notice-id-proc") or []))]
print(f"CANs whose previous-notice-id-proc is a CN publication-number: {len(pv)}")
