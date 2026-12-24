#!/bin/sh
# Prints what a session of the audit uses outside the frozen copy, as
# lines "KEY VALUE" (freeze.sh and verify.sh): the client program, uv,
# the Python interpreter of the environment of the bridge, the emulator
# and the scripts that start, stop and restore the VMs, both in
# $BOX86_HOME (default ~/sw/86box).
#
#   host.sh SNAP CLIENT
snap=$1 client=$2
box=${BOX86_HOME:-$HOME/sw/86box}
tools=$box/tools
echo "client_sha256 $(sha256sum "$client" | cut -d' ' -f1)"
echo "uv $(uv --version | cut -d' ' -f2)"
echo "uv_sha256 $(sha256sum "$(readlink -f "$(command -v uv)")" | cut -d' ' -f1)"
echo "python $("$snap/bridge/.venv/bin/python" -B -c 'import sys; print(sys.version.split()[0])')"
echo "python_sha256 $(sha256sum "$(readlink -f "$snap/bridge/.venv/bin/python")" | cut -d' ' -f1)"
echo "emulator_sha256 $(sha256sum "$box/86Box-auto/86Box" | cut -d' ' -f1)"
echo "vm_tools_sha256 $(sha256sum "$tools/vmnet.sh" "$tools/start-auto.sh" \
    "$tools/stop-auto.sh" "$tools/vmbackup.sh" | sha256sum | cut -d' ' -f1)"
