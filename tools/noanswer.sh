#!/bin/bash
# Saves the state of the network of a Windows 98 or Me guest that does not
# answer over TCP after a start or a reset, before anything restarts it
# (PLAN.md section 10, item 26).
#
#   tools/noanswer.sh VM ADDRESS IMAGE OUTDIR
#
# IMAGE is the file with drive C: in the directory of the VM. The VM runs,
# and its desktop is on the screen. The script
#
#   1. saves the log and the leases of the DHCP server of vmnet.sh, the
#      neighbours, the bridge and the counters of the interfaces, and
#      starts a capture of all frames of the segment; before and after the
#      commands it also saves the interrupt line of the card, as the
#      emulator holds it (picstate.py; "lost" in its last line means the
#      defect of 86Box that PLAN.md section 10, item 26 describes);
#   2. types commands at Start > Run, which write to D: of the guest:
#      netstat -an, ping 127.0.0.1, the list of C:\MCP9X, ipconfig /all
#      and winipcfg /all, arp -a, ipconfig /renew_all, the two programs for
#      the configuration again, and ping -n 2 10.0.9.1. On the Polish
#      Windows 98 SE of the bench ipconfig /all prints only its options;
#   3. tries the port of the daemon again, shuts Windows down, stops the
#      VM, copies the files of D: and MCP9X.LOG out of the images, and
#      checks the file system of C: with fsck.vfat -n.
#
# The images of the VM stay as they are after the shutdown; the caller
# restores them. A guest without the desktop gets no commands: then the
# VM is stopped without a shutdown, and only the files of the host, the
# pictures, MCP9X.LOG and the result of fsck.vfat are saved.
set -u

if [ $# -ne 4 ]; then
    echo "usage: $0 VM ADDRESS IMAGE OUTDIR" >&2
    exit 2
fi
vm=$1 addr=$2 image=$3 out=$(realpath -m "$4")
here=$(cd "$(dirname "$0")" && pwd)
base=${BOX86_HOME:-$HOME/sw/86box}
run=${XDG_RUNTIME_DIR:-/tmp}
dir="$base/Virtual Machines/$vm"
offset=32256                    # the first partition of an image

net() { "$base/tools/vmnet.sh" exec "$@"; }
ctl() { python3 -I "$here/vmctl.py" "$vm" "$@"; }
running() { pgrep -f "Virtual Machines/$vm " >/dev/null; }
say() { echo "$(date +%T) $*"; }
# The state of the segment, as the host sees it.
host_state() {
    cp "$run/86box-vmnet.log" "$out/$1.vmnet.log"
    cp "$run/86box-vmnet.leases" "$out/$1.vmnet.leases"
    {
        date '+%F %T'
        net ip neigh
        net ip -s link
        net bridge link
        net bridge fdb show br br0
    } >"$out/$1.host.txt" 2>&1
    python3 -I "$here/picstate.py" "$vm" >"$out/$1.picstate.txt" 2>&1
    say "network card $1 the commands: $(tail -n 1 "$out/$1.picstate.txt")"
}
# guest SECONDS COMMAND: types the command at Start > Run and waits.
guest() {
    local seconds=$1

    shift
    say "Start > Run: $*"
    ctl run "$@"
    sleep "$seconds"
}

mkdir -p "$out" || exit 2
if ! running; then
    echo "$vm does not run" >&2
    exit 2
fi
{
    say "$vm does not answer at $addr"
    host_state before
    ctl shot "$out/before.png"
    # vmnet.sh replaces itself with the command, so $! is tcpdump. Without
    # -Z it changes to a user that the namespace does not have.
    "$base/tools/vmnet.sh" exec tcpdump -Z root -i br0 -n -U -w "$out/capture.pcap" &
    capture=$!
    # A key press ends a screen saver.
    ctl keys shift
    sleep 3
    words=$(ctl screen)
    say "screen: $words"
    case $words in
    *desktop*)
        guest 7 'command /c netstat -an > D:\NETSTAT.TXT'
        guest 8 'command /c ping -n 2 127.0.0.1 > D:\LOOP.TXT'
        guest 5 'command /c dir C:\MCP9X > D:\DIR.TXT'
        guest 7 'command /c ipconfig /all > D:\IPALL1.TXT'
        guest 7 'winipcfg /all /batch D:\IPCFG1.TXT'
        guest 5 'command /c arp -a > D:\ARP.TXT'
        ctl shot "$out/commands.png"
        guest 75 'command /c ipconfig /renew_all > D:\RENEW.TXT'
        ctl shot "$out/renew.png"
        guest 7 'command /c ipconfig /all > D:\IPALL2.TXT'
        guest 7 'winipcfg /all /batch D:\IPCFG2.TXT'
        guest 15 'command /c ping -n 2 10.0.9.1 > D:\PING.TXT'
        net python3 -I "$here/audit/waitport.py" "$addr" 5
        ctl shot "$out/after.png"
        host_state after
        ctl shutdown
        ;;
    *)
        say "no desktop, no commands are typed"
        ;;
    esac
    kill "$capture"
    wait "$capture"
    running && "$base/tools/stop-auto.sh" "$vm"
    n=0
    while running && [ "$n" -lt 30 ]; do
        sleep 1
        n=$((n + 1))
    done
    for name in NETSTAT LOOP DIR IPALL1 IPCFG1 ARP RENEW IPALL2 IPCFG2 PING; do
        mcopy -n -o -i "$dir/scratch.img@@$offset" "::/$name.TXT" "$out/$name.TXT"
    done
    mtype -i "$dir/$image@@$offset" ::/MCP9X/MCP9X.LOG >"$out/MCP9X.LOG"
    # fsck.vfat takes no offset, so it gets a copy of the partition.
    dd if="$dir/$image" of="$out/c.img" bs="$offset" skip=1 conv=sparse status=none
    fsck.vfat -n "$out/c.img" >"$out/fsck.txt" 2>&1
    rm -f "$out/c.img"
    say "end"
} >"$out/noanswer.txt" 2>&1
grep -h 'listens\|no connection\|network card' "$out/noanswer.txt"
echo "the state of the network of $vm is in $out"
