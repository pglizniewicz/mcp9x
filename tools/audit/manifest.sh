#!/bin/sh
# Prints the manifest of a frozen copy of the audit (freeze.sh): the
# SHA-256 of every file and the target of every symbolic link, except
# the two files that hold the result of the freeze.
#
#   manifest.sh SNAP
cd "$1" || exit 2
find . -xdev -type f ! -path ./MANIFEST.sha256 ! -path ./FROZEN.json -print0 |
    LC_ALL=C sort -z | xargs -0 sha256sum
find . -xdev -type l -printf '%l  %p (link)\n' | LC_ALL=C sort
