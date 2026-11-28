"""Replace e-mail addresses and phone numbers with [email] / [phone] in the given files, in place.

Run: .venv/Scripts/python.exe -I scripts/redact_personal.py FILE...
Phone numbers: +358-prefixed, or written in groups like "040 123 4567" / "09 310 1234".
Business IDs (Y-tunnus, e.g. 0201256-6), CPV codes and dates are never touched.
"""
import re
import sys

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(
    r"\+358[ -]?\(?0?\)?\d{1,3}[ -]?\d{3,4}[ -]?\d{2,4}"   # +358 40 1234567, +358 (0)9 310 1234
    r"|(?<![\d-])0\d{1,2} \d{3} ?\d{3,4}(?![\d-])"          # 040 123 4567, 09 310 1234
)


def main() -> None:
    for p in sys.argv[1:]:
        s = open(p, encoding="utf-8").read()
        s2, ne = EMAIL.subn("[email]", s)
        s3, nph = PHONE.subn("[phone]", s2)
        if s3 != s:
            open(p, "w", encoding="utf-8").write(s3)
        print(f"{p}: {ne} emails, {nph} phones redacted")


if __name__ == "__main__":
    main()
