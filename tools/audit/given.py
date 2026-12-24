"""Makes the files that the tasks of docs/AUDIT.md give the agent on the
bridge host (docs/AUDIT.md, "The conditions of a run"): a text file, a
page and a bitmap.

    python3 -I given.py OUTDIR

All three are made here, from the text and the formula below; none is a
copy of a file of another origin. OUTDIR must not exist. Prints the
SHA-256 of each file. Exit status 1 when a file is not the one that the
record of the measurement was made with (SHA256).
"""

import hashlib
import struct
import sys
from pathlib import Path

NOTE = """\
Service notes for the office PC

1. The tape drive was removed on 14 March; its controller card stays in slot 3.
2. The second parallel port (LPT2, 278h, no interrupt) feeds the label printer.
3. Backups go to D:\\BACKUP every Friday; the batch file is C:\\TOOLS\\FRIDAY.BAT.
4. Do not delete C:\\DRIVERS: the network card setup needs the files after a reinstall.

Last check: all four items confirmed.
"""
PAGE = """\
<html>
<head>
<title>Spare parts list, shelf 7421</title>
</head>
<body>
<h1>Spare parts</h1>
<p>Two fans, one floppy drive, four memory modules.</p>
</body>
</html>
"""
# The bitmap: 32 by 32 pixels, 24 bits per pixel, four colours in
# diagonal stripes of 8 pixels. Each colour is the three bytes of a pixel
# in the order of the file (blue, green, red).
SIDE = 32
COLOURS = [bytes.fromhex(c) for c in ("804000", "008080", "c0c0c0", "000080")]
SHA256 = {
    "NOTE.TXT": "c376bbdf8b7eb5cac00ac28eee745890c074568f69001d5f672aa24971c16783",
    "PAGE.HTM": "b51f17761245e0f8bc0215954a03c4c353de946638d08d7cfa433b578ff5cdd2",
    "PAPER.BMP": "a791ae8f40d308e5bbe9e33a506ed4909411cd556ca94a663ad34bfc3c8ae20c",
}


def bitmap() -> bytes:
    pixels = b"".join(
        COLOURS[(row + column) // 8 % 4] for row in range(SIDE) for column in range(SIDE)
    )
    # BITMAPFILEHEADER and BITMAPINFOHEADER; 2835 pixels per metre is 72 dpi.
    header = struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, SIDE, SIDE, 1, 24, 0, len(pixels), 2835, 2835, 0, 0)
    return header + info + pixels


def files() -> dict[str, bytes]:
    return {
        "NOTE.TXT": NOTE.replace("\n", "\r\n").encode("ascii"),
        "PAGE.HTM": PAGE.replace("\n", "\r\n").encode("ascii"),
        "PAPER.BMP": bitmap(),
    }


def main() -> int:
    out = Path(sys.argv[1])
    out.mkdir()
    bad = 0
    for name, data in files().items():
        (out / name).write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        print(f"{digest}  {name}")
        if digest != SHA256[name]:
            print(f"{name} is not the file of the record ({SHA256[name]})")
            bad = 1
    return bad


if __name__ == "__main__":
    sys.exit(main())
