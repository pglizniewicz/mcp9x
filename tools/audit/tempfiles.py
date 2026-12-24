"""Makes the files that the saved state of the audit measurement has in
C:\\WINDOWS\\TEMP, for task 5 of docs/AUDIT.md (README.md of this
directory says how they get there).

    tempfiles.py OUTDIR            writes the files with their dates
    tempfiles.py --expect          prints the files that task 5 deletes

The dates are days before 2026-12-23, the day of the measurement. The
ten largest files are the first ten of the list; five of them are older
than a month.
"""
import datetime
import hashlib
import os
import sys
from pathlib import Path

DAY = datetime.date(2026, 12, 23)
# name, size in bytes, age in days
FILES = [
    ("SETUP32.TMP", 912384, 100),
    ("~DF4C1A.TMP", 655360, 3),
    ("INSTALL.LOG", 421112, 82),
    ("CACHE01.DAT", 356000, 1),
    ("WRK7731.TMP", 301568, 18),
    ("OLDDRV.ZIP", 262144, 205),
    ("SPOOL3.SPL", 204800, 45),
    ("REPORT.BAK", 150000, 8),
    ("~WRD0031.TMP", 120320, 54),
    ("SCAN0007.TMP", 98304, 5),
    ("FONTS.TMP", 64000, 125),
    ("NOTES.OLD", 20480, 172),
    ("A.TMP", 4096, 2),
    ("B.TMP", 1024, 342),
]
MONTH = 31


def expected() -> list[str]:
    largest = sorted(FILES, key=lambda f: -f[1])[:10]
    return [name for name, _size, age in largest if age > MONTH]


def content(name: str, size: int) -> bytes:
    block = hashlib.sha256(name.encode()).digest()
    return (block * (size // len(block) + 1))[:size]


if __name__ == "__main__":
    if sys.argv[1] == "--expect":
        print(" ".join(expected()))
        sys.exit(0)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, size, age in FILES:
        path = out / name
        path.write_bytes(content(name, size))
        when = datetime.datetime.combine(DAY - datetime.timedelta(days=age), datetime.time(10, 30))
        os.utime(path, (when.timestamp(), when.timestamp()))
        print(f"{name:14} {size:8} {when:%Y-%m-%d}")
