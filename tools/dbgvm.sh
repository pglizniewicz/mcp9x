#!/bin/sh
# Makes a copy of a test VM for the kernel debugger: COM2 of the copy is a
# pair of FIFOs on the host (docs/TESTING.md, "Phase 4, step 2: the kernel
# debugger").
#   tools/dbgvm.sh BASE NEW PATH
#   tools/dbgvm.sh win95en-rtm-thor-mcp9x win95en-rtm-thor-dbg /path/com2
#
# The copy is a reflink copy of BASE (the base VM must be stopped) with
# these changes to 86box.cfg:
#   - no "uuid" line, so that 86Box does not ask "moved or copied";
#   - COM2 on the device "Named Pipe (COM)" of 86Box in server mode: the
#     emulator writes to PATH.out and reads from PATH.in. In the default
#     mode it swaps the two directions when another program already
#     reads PATH.in.
# "tools/dbgserial.py serve" is the other end of the FIFOs. Start it
# before the VM and keep it running until the VM has ended: the emulator
# drops the bytes when nothing has opened PATH.out for reading, and while
# the FIFO is full it waits in a write until something reads PATH.out.
#
# The copy has the MAC address, the IP address and the veth device of
# BASE: never run both at the same time.
set -eu

if [ $# -ne 3 ]; then
    echo "usage: $0 BASE NEW PATH" >&2
    exit 2
fi
base="$1"
new="$2"
path="$3"
vms="${BOX86_HOME:-$HOME/sw/86box}/Virtual Machines"

if [ ! -f "$vms/$base/86box.cfg" ]; then
    echo "there is no VM $vms/$base" >&2
    exit 1
fi
if [ -e "$vms/$new" ]; then
    echo "$vms/$new already exists; the script has not changed it" >&2
    exit 1
fi
case "$path" in
/*) ;;
*)
    echo "PATH must be absolute: $path" >&2
    exit 2
    ;;
esac
if pgrep -f "Virtual Machines/$base " >/dev/null; then
    echo "$base is running; stop it first" >&2
    exit 1
fi
if grep -q '^serial2_\|^\[Ports (COM & LPT)\]\|^\[Named Pipe (COM)' "$vms/$base/86box.cfg"; then
    echo "$vms/$base/86box.cfg already has port settings" >&2
    exit 1
fi

echo "== copy $base -> $new =="
cp -a --reflink=always "$vms/$base" "$vms/$new"
cfg="$vms/$new/86box.cfg"
sed -i '/^uuid = /d' "$cfg"
printf '\n[Ports (COM & LPT)]\nserial2_device = pipe\n\n[Named Pipe (COM) #2]\npath = %s\nmode = 1\nreconnect = 1\n' \
    "$path" >>"$cfg"

echo "== ports of $new =="
sed -n '/^\[Ports/,$p' "$cfg"
