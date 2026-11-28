"""Pack and unpack the large data snapshots that verify.sh needs, so the repo stays small.

pack   : gzip every file in data/ted/probe/ and every evidence file over 1 MB into data/snapshots/,
         redacting e-mail addresses first, and write data/snapshots/manifest.json (path, sha256 of the
         redacted original, size). The originals stay gitignored (listed in data/snapshots/.gitignore-list).
unpack : restore every manifest entry to its path and check its sha256. Used by scripts/get_data.sh.

Run: .venv/Scripts/python.exe -I scripts/snapshots.py pack|unpack
TED notices are reused under the European Commission's reuse policy (Decision 2011/833/EU).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAP = ROOT / "data" / "snapshots"
MANIFEST = SNAP / "manifest.json"
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BIG = 1_000_000
# Raw tender / press text that can name officials: never packed or published (owner decision Sat 12:59).
PRIVATE = ("evidence/inhouse-2026-11-28/ted_fulltext.json", "evidence/inhouse-2026-11-28/scan_hits.jsonl",
           "evidence/inhouse-2026-11-28/ted_case_notices.json", "evidence/inhouse-2026-11-28/sources/")


def targets() -> list[Path]:
    files = sorted((ROOT / "data" / "ted" / "probe").glob("*.json"))
    files += sorted(p for p in (ROOT / "evidence").rglob("*") if p.is_file() and p.stat().st_size > BIG)
    return [p for p in files if not p.relative_to(ROOT).as_posix().startswith(PRIVATE)]


def pack() -> int:
    SNAP.mkdir(parents=True, exist_ok=True)
    entries = []
    for p in targets():
        raw = EMAIL.sub(b"[email]", p.read_bytes())
        if raw != p.read_bytes():
            p.write_bytes(raw)  # keep the working copy identical to what is published
        rel = p.relative_to(ROOT).as_posix()
        gz = SNAP / (rel.replace("/", "__") + ".gz")
        gz.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
        entries.append({"path": rel, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "gz": gz.name})
    MANIFEST.write_text(json.dumps({"files": entries}, indent=1), encoding="utf-8")
    (SNAP / ".gitignore-list").write_text("\n".join(e["path"] for e in entries) + "\n", encoding="utf-8")
    total = sum(g.stat().st_size for g in SNAP.glob("*.gz"))
    print(f"packed {len(entries)} files, {sum(e['bytes'] for e in entries)/1e6:.1f} MB -> {total/1e6:.1f} MB gz")
    return 0


def unpack() -> int:
    if not MANIFEST.exists():
        print("no data/snapshots/manifest.json: nothing to unpack")
        return 1
    bad = 0
    for e in json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]:
        raw = gzip.decompress((SNAP / e["gz"]).read_bytes())
        if hashlib.sha256(raw).hexdigest() != e["sha256"]:
            print(f"hash mismatch: {e['path']}")
            bad += 1
            continue
        out = ROOT / e["path"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(raw)
    print(f"unpacked {len(json.loads(MANIFEST.read_text(encoding='utf-8'))['files']) - bad} files" + (f", {bad} bad" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit({"pack": pack, "unpack": unpack}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: (print(__doc__), 2)[1])())
