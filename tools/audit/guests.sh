#!/bin/sh
# Prints, for the saved state audit0 of each guest of the audit, one
# SHA-256 over the list of its files and the SHA-256 of the daemon
# program on drive C:, as lines "KEY VALUE". freeze.sh and verify.sh
# read these lines.
#
#   guests.sh [win95|win98]...
#   guests.sh --files win95|win98
#
# vmbackup.sh restores these files of a saved state: the configuration
# of the VM, the directory with its CMOS and the images of its disks, in
# $BOX86_HOME/backups (default ~/sw/86box/backups). --files prints their
# list: the output of sha256sum for them, with names relative to the
# directory of the saved states of the guest, sorted by the bytes of the
# names. The SHA-256 of a state is that of this list.
backups=${BOX86_HOME:-$HOME/sw/86box}/backups
place() { # GUEST: sets dir and image
    case $1 in
        win95) dir=$backups/win95en-rtm-thor-mcp9x image=win95.img ;;
        win98) dir=$backups/win98se-p55t2p4-mcp9x image=win98.img ;;
        *) echo "guests.sh: guest is win95 or win98" >&2; exit 2 ;;
    esac
}
files() { # GUEST
    place "$1"
    (cd "$dir" && find 86box.cfg.audit0 ./*.img.audit0 nvr.audit0 -xdev -type f -print0 |
        sed -z 's|^\./||' | LC_ALL=C sort -z | xargs -0 sha256sum)
}
if [ "$1" = --files ]; then
    files "$2"
    exit
fi
[ $# -eq 0 ] && set -- win95 win98
for guest in "$@"; do
    place "$guest"
    echo "${guest}_state $dir/*.audit0"
    echo "${guest}_state_sha256 $(files "$guest" | sha256sum | cut -d' ' -f1)"
    # The partition starts at sector 63 of the image.
    echo "${guest}_daemon_sha256 $(mcopy -i "$dir/$image.audit0@@32256" \
        '::/Program Files/MCP9X/MCP9X.EXE' - | sha256sum | cut -d' ' -f1)"
done
