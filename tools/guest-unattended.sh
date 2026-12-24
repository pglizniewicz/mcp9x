#!/bin/sh
# Makes a stopped Windows 9x disk image start without questions after a
# power cut or a hard reset:
#   tools/guest-unattended.sh IMAGE
#   tools/guest-unattended.sh "$BOX86_HOME/Virtual Machines/win98se-p55t2p4-mcp9x/win98.img"
#
# In C:\MSDOS.SYS, section [Options]:
#   AutoScan=0   no ScanDisk after an unclean shutdown (Windows 95 OSR2, 98
#                and 98 SE; Windows 95 RTM has no automatic ScanDisk and
#                ignores the line; Windows Me runs ScanDisk after the
#                desktop has started, whatever the value is)
#   BootWarn=0   no "Safe mode" start menu after a start that did not finish
#   BootMenu=0   no start menu on every start
# AutoScan=0 is for the VMs of the test bench: they have saved states, and
# a series of resets is faster without ScanDisk. A target machine keeps
# the default, AutoScan=1 (PLAN.md, section 6, "Unattended recovery").
# The file keeps its read-only, system and hidden attributes and stays
# above 1024 bytes. The partition is the first one, at sector 63.
#
# The emulator must not be running: the image is written directly.
set -eu

if [ $# -ne 1 ] || [ ! -f "$1" ]; then
    echo "usage: $0 IMAGE" >&2
    exit 2
fi
img="$1@@32256"
tmp=$(mktemp -d)
trap 'rm -r "$tmp"' EXIT

echo "== read MSDOS.SYS =="
mattrib -r -s -h -i "$img" ::/MSDOS.SYS
mcopy -n -i "$img" ::/MSDOS.SYS "$tmp/MSDOS.SYS"

echo "== set AutoScan=0, BootWarn=0, BootMenu=0 in [Options] =="
python3 -I - "$tmp/MSDOS.SYS" <<'EOF'
import sys

path = sys.argv[1]
lines = open(path, "rb").read().decode("cp437").replace("\r\n", "\n").split("\n")
want = {"AutoScan": "0", "BootWarn": "0", "BootMenu": "0"}
out = []
section = ""
for line in lines:
    stripped = line.strip()
    if stripped.startswith("["):
        if section == "[options]":
            out.extend(f"{k}={v}" for k, v in want.items())
            want = {}
        section = stripped.lower()
    key = stripped.split("=", 1)[0].strip()
    if section == "[options]" and key.lower() in {k.lower() for k in want}:
        continue
    out.append(line)
if want and section == "[options]":
    out.extend(f"{k}={v}" for k, v in want.items())
elif want:
    out.append("[Options]")
    out.extend(f"{k}={v}" for k, v in want.items())
data = "\r\n".join(out).encode("cp437")
if len(data) < 1024:
    data += b"\r\n;" + b"x" * (1024 - len(data))
open(path, "wb").write(data)
EOF

echo "== write MSDOS.SYS back =="
mcopy -o -i "$img" "$tmp/MSDOS.SYS" ::/MSDOS.SYS
mattrib +r +s +h -i "$img" ::/MSDOS.SYS
mtype -i "$img" ::/MSDOS.SYS | tr -d '\r' | grep -v '^;x' | head -30
