#!/bin/sh
# Makes the mcp9x test copy of a base VM of $BOX86_HOME/Virtual Machines
# (the layout of 86box-vm-tools; default ~/sw/86box).
#   tools/mkvm.sh BASE NEW VETH
#   tools/mkvm.sh win95en-rtm-thor-net win95en-rtm-thor-mcp9x v0
#   tools/mkvm.sh win98se-p55t2p4-net  win98se-p55t2p4-mcp9x  v1
#
# The copy is a reflink copy of BASE (the base VM must be stopped) with
# these changes to 86box.cfg:
#   - no "uuid" line, so that 86Box does not ask "moved or copied";
#   - the card on the pcap device VETH (v0 .. v3 of
#     vmnet.sh of 86box-vm-tools) instead of SLiRP; the MAC address stays,
#     and vmnet.hosts pins the IP address to it;
#   - a second hard disk scratch.img as primary slave: 96/16/63, one
#     FAT16 partition of 47 MB at sector 63, volume label SCRATCH. It is
#     D: in the guest; the sector and lock tests write only there.
# The copy is not entered in the VM manager list (vmm.ini).
set -eu

if [ $# -ne 3 ]; then
    echo "usage: $0 BASE NEW VETH" >&2
    exit 2
fi
base="$1"
new="$2"
veth="$3"
vms="${BOX86_HOME:-$HOME/sw/86box}/Virtual Machines"
here="$(cd "$(dirname "$0")" && pwd)"

if [ ! -f "$vms/$base/86box.cfg" ]; then
    echo "no VM $vms/$base" >&2
    exit 1
fi
if [ -e "$vms/$new" ]; then
    echo "$vms/$new exists; not touched" >&2
    exit 1
fi

echo "== copy $base -> $new =="
cp -a --reflink=always "$vms/$base" "$vms/$new"
cfg="$vms/$new/86box.cfg"

echo "== 86box.cfg: no uuid, pcap on $veth =="
sed -i '/^uuid = /d' "$cfg"
sed -i 's/^net_01_net_type = slirp$/net_01_net_type = pcap/' "$cfg"
sed -i "/^net_01_card = /a net_01_host_device = $veth" "$cfg"
if ! grep -qx 'net_01_net_type = pcap' "$cfg"; then
    echo "$cfg: no 'net_01_net_type = slirp' line to change" >&2
    exit 1
fi

echo "== scratch disk =="
python3 -I "$here/mkscratch.py" "$vms/$new/scratch.img"
mformat -i "$vms/$new/scratch.img@@32256" -T 96705 -h 16 -s 63 -H 63 -v SCRATCH ::
sed -i '/^hdd_01_speed = /a hdd_02_fn = scratch.img\nhdd_02_ide_channel = 0:1\nhdd_02_parameters = 63, 16, 96, 0, ide\nhdd_02_speed = 1997_5400rpm' "$cfg"
if ! grep -qx 'hdd_02_fn = scratch.img' "$cfg"; then
    echo "$cfg: no 'hdd_01_speed' line to put the second disk after" >&2
    exit 1
fi

echo "== hard disks and network of $new =="
sed -n '/^\[Hard disks\]/,/^$/p;/^\[Network\]/,/^$/p' "$cfg"
