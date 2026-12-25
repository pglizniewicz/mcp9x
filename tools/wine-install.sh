#!/bin/sh
# Wine check of /install, /stop and /uninstall of the daemon: the exit
# status of each switch, when it returns, which windows it shows, what it
# leaves in the RunServices key and whether a daemon listens afterwards.
#
# Wine does not reproduce Windows 9x (tools/wine-smoke.sh says what is
# missing); the same switches are checked on the test VMs by
# tools/install_check.py. This run is the check that a build gets on the
# host, and the one in which a control build is tried first.
#
# The four parts:
#   1. /install in a directory without MCP9X.INI
#   2. /install of a daemon that cannot listen. Its MCP9X.INI names a Bind
#      address that the machine does not have. Then PORTHOLD.EXE has its
#      port: /install without /quiet (the status window, then the box)
#      and with /quiet (no window). Then PORTHOLD.EXE has a view of the
#      memory of a daemon that /install stops. Then PORTHOLD.EXE keeps
#      the stop event of the daemon that /install started, so that
#      /install still finds a daemon 15 s after it has asked it to stop:
#      the box does not say "not running".
#   3. /install, /install again while that daemon runs (the daemon that
#      listens afterwards is a new one), /stop, a start of the program,
#      /uninstall. /install and /uninstall delete MCP9XVXD.TRY, the marker
#      of a load of the driver that did not end; /stop does not
#   4. /stop and a new start while the box of /install is still open
#
# The windows need a display: run the script through tools/headless.sh.
# The windows of MCP9X.EXE are found with xprop and captured with import
# (ImageMagick). Uses the prefix in .cache/wine, as wine-smoke.sh does,
# and the directory build/wine-install.
#
# Usage: tools/headless.sh tools/wine-install.sh [EXE [PORTHOLD]]
# The functions that is() gets as its command are called through it.
# shellcheck disable=SC2329
set -u

ROOT=$(cd "$(dirname "$0")/.." && pwd)
EXE=${1:-$ROOT/build/MCP9X.EXE}
HOLD=${2:-$ROOT/build/fixtures/PORTHOLD.EXE}
RUN="$ROOT/build/wine-install"
PORT=19811
KEY='HKLM\Software\Microsoft\Windows\CurrentVersion\RunServices'
# An address of TEST-NET-3 (RFC 5737): no interface of the host has it.
FOREIGN=203.0.113.7
export WINEPREFIX="$ROOT/.cache/wine"
export WINEDEBUG=-all
result=0

if ! command -v xprop >/dev/null 2>&1; then
    echo "wine-install: xprop not found (Fedora package xprop)" >&2
    exit 2
fi
if ! command -v import >/dev/null 2>&1; then
    echo "wine-install: import not found (Fedora package ImageMagick)" >&2
    exit 2
fi

rm -rf "$RUN"
mkdir -p "$RUN"
cp "$EXE" "$RUN/MCP9X.EXE" || exit 1
cp "$HOLD" "$RUN/PORTHOLD.EXE" || exit 1
wineserver -w

# is TEXT COMMAND...: one check
is() {
    text=$1
    shift
    if "$@"; then
        echo "  ok     $text"
    else
        echo "  FAILED $text"
        result=1
    fi
}

# Runs MCP9X.EXE with the arguments; sets $code and $took (seconds).
run() {
    began=$(date +%s)
    wine "$RUN/MCP9X.EXE" "$@"
    code=$?
    took=$(($(date +%s) - began))
    echo "  MCP9X.EXE $*: exit status $code after $took s"
}

# Writes MCP9X.INI; the arguments are further lines of it.
ini() {
    {
        printf '[mcp9x]\r\nSecret=wine-install\r\nPort=%s\r\nBridge=127.0.0.1\r\n' "$PORT"
        for line in "$@"; do
            printf '%s\r\n' "$line"
        done
    } > "$RUN/MCP9X.INI"
}

port_open() {
    python3 -I -c "import socket; socket.create_connection(('127.0.0.1', $PORT), 1)" 2>/dev/null
}

port_closed() {
    ! port_open
}

# The port opens within 10 s.
port_comes() {
    tries=0
    until port_open; do
        tries=$((tries + 1))
        if [ "$tries" -ge 40 ]; then
            return 1
        fi
        sleep 0.25
    done
}

# The daemon is a 32-bit program: in a 64-bit prefix its key is in the
# 32-bit view of the registry.
value_set() {
    wine reg query "$KEY" /v MCP9X /reg:32 2>/dev/null | grep -q 'MCP9X\.EXE'
}

no_value() {
    ! value_set
}

# MCP9X.LOG has that many lines of a worker that started, within 10 s:
# a daemon that runs writes a line to the file some time after it made it.
starts() {
    tries=0
    until [ "$(grep -c 'worker: start' "$RUN/MCP9X.LOG" 2>/dev/null)" = "$1" ]; do
        tries=$((tries + 1))
        if [ "$tries" -ge 40 ]; then
            return 1
        fi
        sleep 0.25
    done
}

# MCP9X.LOG has one line of a worker that started, 5 s after the call. The
# supervisor of a daemon that is left running starts a worker 1 s after
# the worker that could not listen has ended.
one_start_later() {
    sleep 5
    [ "$(grep -c 'worker: start' "$RUN/MCP9X.LOG" 2>/dev/null)" = 1 ]
}

# Prints the number of processes of MCP9X.EXE that Wine has: a daemon is
# two, a supervisor and a worker.
daemons() {
    wine tasklist 2>/dev/null | tr -d '\r' | grep -ci '^MCP9X\.EXE'
}

# Prints the ids of the X windows with the name MCP9X: the status window
# and the boxes of MCP9X.EXE.
windows() {
    for id in $(xprop -root _NET_CLIENT_LIST 2>/dev/null | grep -o '0x[0-9a-f]*'); do
        if xprop -id "$id" WM_NAME 2>/dev/null | grep -q '"MCP9X"'; then
            echo "$id"
        fi
    done
}

# The window is a topmost window: Wine gives such a window this state.
topmost() {
    [ "$(echo "$1" | grep -c 0x)" -eq 1 ] || return 1
    xprop -id "$1" _NET_WM_STATE 2>/dev/null | grep -q '_NET_WM_STATE_ABOVE'
}

# capture ID NAME: the pixels of the window, without the data of a file
# format that changes from capture to capture. Without one window id
# nothing is captured: import without a window waits for a click.
capture() {
    [ "$(echo "$1" | grep -c 0x)" -eq 1 ] || return 1
    timeout 20 import -window "$1" "$RUN/$2.ppm" 2>/dev/null
}

# The two captures exist and differ.
differ() {
    [ -s "$RUN/$1.ppm" ] && [ -s "$RUN/$2.ppm" ] && ! cmp -s "$RUN/$1.ppm" "$RUN/$2.ppm"
}

# Ends every program of the prefix and waits until its wineserver has
# ended: a program that Wine starts while the wineserver ends is ended
# with it. A part that goes on after this call removes the RunServices
# value first: a wineserver that starts runs the program that the value
# names.
end_all() {
    wineserver -k
    wineserver -w
    wait
}

# Starts PORTHOLD.EXE with the arguments and waits 2 s: Wine has started
# the program by then. Sets $holder.
hold() {
    wine "$RUN/PORTHOLD.EXE" "$@" &
    holder=$!
    sleep 2
}

# PORTHOLD.EXE /box writes the text of the open window of MCP9X.EXE to
# BOX.TXT and ends with 4. When it did not end with 4, the file is empty.
box_text() {
    : > "$RUN/BOX.TXT"
    wine "$RUN/PORTHOLD.EXE" 0 0 /box
    [ "$?" -eq 4 ]
}

# BOX.TXT contains the text.
box_says() {
    grep -qF -- "$1" "$RUN/BOX.TXT"
}

# BOX.TXT is not empty and does not contain the text.
box_lacks() {
    [ -s "$RUN/BOX.TXT" ] && ! box_says "$1"
}

echo "wine-install: stopping a daemon left from an earlier run"
wine "$RUN/MCP9X.EXE" /uninstall /quiet

echo "wine-install: 1. /install without MCP9X.INI"
run /install /quiet
is "exit status 1" [ "$code" -eq 1 ]
is "no RunServices value" no_value
is "nothing listens" port_closed

echo "wine-install: 2. /install of a daemon that cannot listen"
echo "  a Bind address that the machine does not have"
ini "Bind=$FOREIGN" "Log=1"
run /install /quiet
is "exit status 4" [ "$code" -eq 4 ]
is "/install returned in less than 10 s" [ "$took" -lt 10 ]
is "no process of MCP9X.EXE runs when /install has returned" [ "$(daemons)" -eq 0 ]
is "the RunServices value is written" value_set
is "nothing listens" port_closed
# The worker of such a daemon goes on trying for its address, and
# /install stops it: the log has the line of a worker that waits, not the
# line of one that gave up.
is "MCP9X.LOG names the error" grep -q 'net: cannot listen yet, Winsock error 10049' "$RUN/MCP9X.LOG"
is "the worker did not give up by itself: MCP9X.LOG has the stop that /install asked for" \
    grep -q 'net: stop requested' "$RUN/MCP9X.LOG"
is "no daemon is left running: one start of a worker in MCP9X.LOG 5 s later" one_start_later
run /uninstall /quiet
is "/uninstall: exit status 0" [ "$code" -eq 0 ]
is "no RunServices value" no_value

# The worker tries for 30 s to bind a port that is in use. The status
# window names the port in use after the first 3 s of that time and
# counts the seconds that are left; the box opens when the worker has
# given up.
echo "  the port in use, /install without /quiet"
ini "Log=1"
rm -f "$RUN/MCP9X.LOG"
hold "$PORT" 60
is "PORTHOLD.EXE has the port" port_open
began=$(date +%s)
wine "$RUN/MCP9X.EXE" /install &
sleep 2
status=$(windows)
is "2 s after the start one window with the name MCP9X is open: the status window" \
    [ "$(echo "$status" | grep -c 0x)" -eq 1 ]
is "the status window is a topmost window" topmost "$status"
capture "$status" status-2
sleep 8
capture "$status" status-10
is "8 s later the status window shows another text" differ status-2 status-10
sleep 2.5
capture "$status" status-12
is "the status window shows yet another text 2.5 s later (it is expected to count the seconds)" \
    differ status-10 status-12
tries=0
box=$(windows)
while [ "$box" = "$status" ] && [ "$tries" -lt 120 ]; do
    tries=$((tries + 1))
    sleep 0.25
    box=$(windows)
done
opened=$(($(date +%s) - began))
echo "  the window of /install changed $opened s after the start"
# The list changes twice, when the status window closes and when the box
# opens; a look between the two finds no window.
sleep 1
box=$(windows)
echo "  1 s later the windows with the name MCP9X are: $(echo "$box" | tr '\n' ' ')"
is "the box opened 28 s or more after the start" [ "$opened" -ge 28 ]
is "one window with the name MCP9X is open then: the status window is closed" \
    [ "$(echo "$box" | grep -c 0x)" -eq 1 ]
is "it is another window than the status window" [ "$box" != "$status" ]
is "the box is a topmost window" topmost "$box"
is "PORTHOLD.EXE /box reads the text of the box" box_text
is "the box says that MCP9X is not running, with the port and the Winsock error" \
    box_says "MCP9X is installed, but it is not running: another program uses port $PORT (Winsock error 10048)."
is "it says that MCP9X is set to start with Windows, and names /uninstall" \
    box_says "To undo that, run MCP9X.EXE /uninstall."
is "MCP9X.LOG names the error when the box is open" \
    grep -q 'net: cannot listen, Winsock error 10048' "$RUN/MCP9X.LOG"
run /uninstall /quiet
is "/uninstall while the box is open: exit status 0" [ "$code" -eq 0 ]
is "no RunServices value" no_value
# Ends the /install process, whose box nobody closes, and PORTHOLD.EXE.
end_all

echo "  the port in use, /install /quiet"
rm -f "$RUN/MCP9X.LOG"
hold "$PORT" 60
is "PORTHOLD.EXE has the port" port_open
(
    sleep 6
    windows > "$RUN/quiet-windows.txt"
) &
run /install /quiet
is "exit status 5" [ "$code" -eq 5 ]
is "/install returned after 28 s or more" [ "$took" -ge 28 ]
is "no process of MCP9X.EXE runs when /install has returned" [ "$(daemons)" -eq 0 ]
is "no window with the name MCP9X 6 s after the start of /install /quiet" \
    [ ! -s "$RUN/quiet-windows.txt" ]
is "MCP9X.LOG names the error when /install returns" \
    grep -q 'net: cannot listen, Winsock error 10048' "$RUN/MCP9X.LOG"
is "no daemon is left running: one start of a worker in MCP9X.LOG 5 s later" one_start_later
run /uninstall /quiet
is "/uninstall: exit status 0" [ "$code" -eq 0 ]
end_all

# The memory of a daemon exists for as long as a process has a view of
# it; under Wine its name exists for as long as a process has a handle of
# it. PORTHOLD.EXE has a view and a handle while /install stops the daemon
# that listens; the daemon that /install starts then cannot listen.
echo "  the memory of the stopped daemon in the view of another process"
ini "Log=1"
run /install /quiet
is "exit status 0: a daemon listens" [ "$code" -eq 0 ]
hold 0 20 /view
ini "Bind=$FOREIGN" "Log=1"
run /install /quiet
is "exit status 4" [ "$code" -eq 4 ]
is "nothing listens" port_closed
wait "$holder"
is "PORTHOLD.EXE had its view: exit status 0" [ "$?" -eq 0 ]
run /uninstall /quiet
is "/uninstall: exit status 0" [ "$code" -eq 0 ]

# /install stops the daemon that it started and waits 15 s for the mutex
# and the stop event of that daemon to disappear. PORTHOLD.EXE /event opens
# the stop event as soon as the daemon has created it and keeps the handle, so
# the name of the event is still there after the 15 s. The box then does
# not say that MCP9X is not running.
echo "  a daemon that is still found 15 s after /install has asked it to stop"
ini "Bind=$FOREIGN" "Log=1"
hold 0 30 /event
began=$(date +%s)
wine "$RUN/MCP9X.EXE" /install &
sleep 3
status=$(windows)
is "3 s after the start one window with the name MCP9X is open: the status window" \
    [ "$(echo "$status" | grep -c 0x)" -eq 1 ]
tries=0
box=$status
while [ "$box" = "$status" ] && [ "$tries" -lt 120 ]; do
    tries=$((tries + 1))
    sleep 0.25
    box=$(windows)
done
opened=$(($(date +%s) - began))
echo "  the window of /install changed $opened s after the start"
sleep 1
is "the box opened 13 s or more after the start: /install waited for the daemon to end" \
    [ "$opened" -ge 13 ]
is "PORTHOLD.EXE /box reads the text of the box" box_text
is "the box says that MCP9X does not work, with the Bind address and the Winsock error" \
    box_says "MCP9X is installed, but it does not work: $FOREIGN, the Bind address of MCP9X.INI, is not an address of this machine (Winsock error 10049). The MCP9X that /install started has not stopped yet."
is "the box does not say that MCP9X is not running" box_lacks "is not running"
wait "$holder"
is "PORTHOLD.EXE had the stop event: exit status 0" [ "$?" -eq 0 ]
run /uninstall /quiet
is "/uninstall: exit status 0" [ "$code" -eq 0 ]
# Ends the /install process, whose box nobody closes.
end_all

echo "wine-install: 3. /install, /install again, /stop, a start, /uninstall"
ini "Log=1"
rm -f "$RUN/MCP9X.LOG"
echo "left by a test" > "$RUN/MCP9XVXD.TRY"
run /install /quiet
is "exit status 0" [ "$code" -eq 0 ]
is "/install has deleted MCP9XVXD.TRY" [ ! -e "$RUN/MCP9XVXD.TRY" ]
is "the RunServices value is written" value_set
is "the daemon listens when /install returns" port_open
is "two processes of MCP9X.EXE run: the supervisor and the worker" [ "$(daemons)" -eq 2 ]
is "MCP9X.LOG has one start of a worker" starts 1
run /install /quiet
is "the second /install: exit status 0" [ "$code" -eq 0 ]
is "the daemon listens when the second /install returns" port_open
is "the second /install started a daemon: MCP9X.LOG has two starts of a worker" starts 2
sleep 3
is "the daemon still listens 3 s later" port_open
echo "left by a test" > "$RUN/MCP9XVXD.TRY"
run /stop
is "/stop has not deleted MCP9XVXD.TRY" [ -e "$RUN/MCP9XVXD.TRY" ]
is "/stop: exit status 0" [ "$code" -eq 0 ]
is "nothing listens when /stop returns" port_closed
is "the RunServices value is still there" value_set
wine "$RUN/MCP9X.EXE" &
is "the program started again listens" port_comes
run /uninstall /quiet
is "/uninstall: exit status 0" [ "$code" -eq 0 ]
is "/uninstall has deleted MCP9XVXD.TRY" [ ! -e "$RUN/MCP9XVXD.TRY" ]
is "no RunServices value" no_value
is "nothing listens when /uninstall returns" port_closed
wait

echo "wine-install: 4. /stop and a start while the box of /install is open"
wine "$RUN/MCP9X.EXE" /install &
box=$!
is "the daemon listens" port_comes
sleep 3
is "the /install process has not ended: its box is open" kill -0 "$box"
is "one window with the name MCP9X is open: the status window is closed" \
    [ "$(windows | grep -c 0x)" -eq 1 ]
run /stop
is "/stop: exit status 0" [ "$code" -eq 0 ]
is "/stop returned in less than 10 s" [ "$took" -lt 10 ]
is "nothing listens when /stop returns" port_closed
wine "$RUN/MCP9X.EXE" &
is "the program started again listens" port_comes
run /uninstall /quiet
is "/uninstall: exit status 0" [ "$code" -eq 0 ]
is "no RunServices value" no_value
is "nothing listens when /uninstall returns" port_closed

# Ends the /install process, whose box nobody closes.
end_all

if [ "$result" -eq 0 ]; then
    echo "wine-install: OK"
else
    echo "wine-install: FAILED"
fi
exit "$result"
