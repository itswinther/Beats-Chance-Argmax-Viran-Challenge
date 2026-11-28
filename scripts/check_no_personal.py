"""Fail if any git-tracked text file contains a personal e-mail address (firstname.lastname@...).

Run: .venv/Scripts/python.exe -I scripts/check_no_personal.py
"""
import re, subprocess, sys
PERSONAL = re.compile(r"\b[a-zåäö]+\.[a-zåäö-]+@[a-z0-9.-]+\.[a-z]{2,}\b", re.I)
ALLOW = ("presenter@vireon.example", ".example")  # fictional case data
files = subprocess.run(["git", "ls-files"], capture_output=True, text=True).stdout.split()
bad = []
for f in files:
    if f.endswith((".pdf", ".woff2", ".png", ".parquet")):
        continue
    try:
        s = open(f, encoding="utf-8").read()
    except (UnicodeDecodeError, OSError):
        continue
    hits = [m for m in PERSONAL.findall(s) if not m.endswith(ALLOW)]
    if hits:
        bad.append(f"{f}: {len(hits)} personal e-mail(s), e.g. [redacted]; run scripts/redact_personal.py {f}")
print("\n".join(bad) if bad else "ok: no personal e-mails in tracked files")
sys.exit(1 if bad else 0)
