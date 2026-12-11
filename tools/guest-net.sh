#!/bin/sh
# Runs the bridge, or another command, where the test VMs are reachable:
# in the network namespace of vmnet.sh of 86box-vm-tools, which the
# script expects in $BOX86_HOME/tools (default ~/sw/86box/tools;
# docs/TESTING.md).
#
# Usage:
#   tools/guest-net.sh bridge win98|win95   the MCP server (stdio) for that VM
#   tools/guest-net.sh exec COMMAND...      any command in the namespace
#
# The bridge reads tests/guest/bridge-<vm>.toml. An MCP client starts it
# with the first form, for example:
#   claude mcp add -s local mcp9x-win98 -- /path/to/tools/guest-net.sh bridge win98
set -u

ROOT=$(cd "$(dirname "$0")/.." && pwd)
VMNET="${BOX86_HOME:-$HOME/sw/86box}/tools/vmnet.sh"

if [ ! -x "$VMNET" ]; then
    echo "guest-net: $VMNET not found" >&2
    exit 2
fi

case "${1:-}" in
bridge)
    config="$ROOT/tests/guest/bridge-${2:-}.toml"
    if [ ! -f "$config" ]; then
        echo "guest-net: no configuration $config" >&2
        exit 2
    fi
    exec "$VMNET" exec uv run --quiet --project "$ROOT/bridge" mcp9x-bridge --config "$config"
    ;;
exec)
    shift
    exec "$VMNET" exec "$@"
    ;;
*)
    echo "usage: $0 bridge win98|win95 | exec COMMAND..." >&2
    exit 2
    ;;
esac
