"""Redact personal contact data (emails, phone numbers) from text this lane stores in evidence/.

Notices and releases carry procurement officers' and press contacts' emails and phones; Viran's data
terms forbid using them for outreach and we do not need them. `redact(text)` replaces them with
[email] / [phone]. Y-tunnus business ids (1234567-8) are not touched.
Run on the stored files: .venv/Scripts/python.exe -I -X utf8 scripts/inhouse/redact.py
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
EV = ROOT / "evidence/inhouse-2026-11-28"
FILES = ["ted_fulltext.json", "scan_hits.jsonl", "ted_case_notices.json", "sources/administer_numera_2025-06-23.txt"]

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
# +358 ..., or a Finnish number starting with 0 that has a separator after the area code
# (040 702 7433, 044 3515220, 0206 399 400, 02 2628 401); bare digit runs like 0203026-2 are left alone
PHONE = re.compile(r"\+358[\s\-]?\(?0?\)?\d{1,3}(?:[\s\-]?\d{2,4}){1,3}"
                   r"|(?<![\d\w.,/])(?<!\d )0[1-9]\d{0,2}[\s\-]\d{3,4}(?:[\s\-]?\d{2,4})?(?![\d\w/-])")


def _phone(m: re.Match) -> str:
    digits = sum(ch.isdigit() for ch in m.group(0))
    return "[phone]" if 7 <= digits <= 13 else m.group(0)  # 7-10 national digits, +358 adds 3


def redact(text: str) -> str:
    return PHONE.sub(_phone, EMAIL.sub("[email]", text))


def redact_obj(o):
    """Redact every string inside decoded JSON (never the raw JSON text: that can break escapes)."""
    if isinstance(o, str):
        return redact(o)
    if isinstance(o, list):
        return [redact_obj(x) for x in o]
    if isinstance(o, dict):
        return {k: redact_obj(v) for k, v in o.items()}
    return o


def main() -> None:
    import json
    for name in FILES:
        p = EV / name
        raw = p.read_text(encoding="utf-8")
        if name.endswith(".jsonl"):
            out = "".join(json.dumps(redact_obj(json.loads(line)), ensure_ascii=False) + "\n"
                          for line in raw.splitlines() if line.strip())
        elif name.endswith(".json"):
            out = json.dumps(redact_obj(json.loads(raw)), ensure_ascii=False,
                             indent=1 if raw.startswith("{\n") else None)
        else:
            out = redact(raw)
        p.write_text(out, encoding="utf-8")
        print(name, "emails", len(EMAIL.findall(raw)), "phones", out.count("[phone]") - raw.count("[phone]"))


if __name__ == "__main__":
    main()
