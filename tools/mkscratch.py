"""mkscratch.py IMAGE: writes a 96/16/63 hard disk image (47 MB) with one
FAT16 partition (type 06h) that starts at sector 63, with CHS fields for
the 16-head geometry that 86Box reports. tools/mkvm.sh makes the file
system afterwards with mformat at offset 32256."""
import struct
import sys

CYLS, HEADS, SPT = 96, 16, 63
START = SPT                       # first sector of the partition
TOTAL = CYLS * HEADS * SPT
SIZE = TOTAL - START


def chs(lba):
    c, rest = divmod(lba, HEADS * SPT)
    h, s = divmod(rest, SPT)
    return bytes([h, ((c >> 2) & 0xC0) | (s + 1), c & 0xFF])


entry = (b"\x00" + chs(START) + b"\x06" + chs(TOTAL - 1)
         + struct.pack("<II", START, SIZE))
mbr = bytearray(512)
mbr[446:462] = entry
mbr[510:512] = b"\x55\xaa"
with open(sys.argv[1], "wb") as f:
    f.write(mbr)
    f.truncate(TOTAL * 512)
print(f"{sys.argv[1]}: {TOTAL} sectors, partition {START}+{SIZE}")
