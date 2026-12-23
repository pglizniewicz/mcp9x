#!/usr/bin/env python3
"""Drives an 86Box test VM through its automation socket.

Usage:
    python3 -I tools/vmctl.py VM COMMAND [ARG...]

VM is the name given to start-auto.sh of 86box-vm-tools; the socket is
$XDG_RUNTIME_DIR/86box-VM.sock. The socket takes one client at a time, so
this fails while the 86box MCP server is attached to the same VM.

Commands:
    status                 state of the emulator, as JSON
    shot FILE.png          screenshot of the emulated screen
    keys COMBO...          key presses, e.g. enter, ctrl+esc, alt+f4, 0x15b+r
    type TEXT              text on the US keyboard layout; \\n is Enter
    run COMMAND LINE       Windows key + R, the command line, Enter
    reset [hard|cad]       power cycle (default) or Ctrl+Alt+Del
    cd IMAGE | cd --eject  change the disc of the first CD-ROM drive
    screen                 what the screen shows, as words: "safe" (It's now
                           safe to turn off your computer), "desktop" (the
                           taskbar), "titlebar" (an active window title),
                           "black", "text" (a text mode), or "other"
    wait WORD [SECONDS]    poll "screen" until it has WORD (default 120 s);
                           exit code 1 when the time is over
    shutdown               Start > Shut Down > Enter, then wait for "safe";
                           the desktop must have the focus (no open menu
                           or dialog)
    quit                   power the machine off and end the emulator

"screen" and "wait" need Pillow (python3-pillow).

The key names are those of box86mcp/keys.py of 86box-mcp. BOX86MCP_DIR
names the "server" directory of an 86box-mcp checkout (default
$BOX86_HOME/src/86box-mcp/server, where BOX86_HOME defaults to
~/sw/86box); only its protocol.py and keys.py are used, and both need
nothing beyond the standard library.
"""
import argparse
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.expanduser(os.environ.get(
    "BOX86MCP_DIR",
    os.path.join(os.environ.get("BOX86_HOME") or "~/sw/86box",
                 "src/86box-mcp/server"))))
try:
    from box86mcp import keys as K
    from box86mcp.protocol import Automation, AutomationError
except ImportError as exc:
    sys.exit(f"vmctl: 86box-mcp not found ({exc}); set BOX86MCP_DIR")

WIN_KEY = "0x15b"       # left Windows key, scancode E0 5B


def press(auto, combos, hold=0.08, gap=0.12):
    for combo in combos:
        codes = K.parse_combo(combo)
        auto.keys(True, codes)
        time.sleep(hold)
        auto.keys(False, list(reversed(codes)))
        time.sleep(gap)


def type_text(auto, text, per_key=0.06):
    shift = K.scancode("shift")
    for ch in text:
        code, shifted = K.char_keys(ch)
        if shifted:
            auto.keys(True, [shift])
        auto.keys(True, [code])
        time.sleep(per_key / 2)
        auto.keys(False, [code])
        if shifted:
            auto.keys(False, [shift])
        time.sleep(per_key / 2)


def taskbar_colour(r, g, b):
    """Whether a pixel has the face colour of the taskbar.

    Windows 95 and 98 draw it in the grey 192, which a 6-bit palette
    gives as 194. Windows Me draws it in (212, 208, 200); a screen of
    16-bit colour gave (213, 205, 197).
    """
    if r == g == b:
        return 186 <= r <= 198
    return 208 <= r <= 216 and 202 <= g <= 210 and 194 <= b <= 202


def classify(path):
    """Words for what a screenshot of a Windows 9x guest shows."""
    from PIL import Image

    im = Image.open(path).convert("RGB")
    w, h = im.size
    px = im.load()
    step = 4
    total = black = orange = 0
    for y in range(0, h, step):
        for x in range(0, w, step):
            r, g, b = px[x, y]
            total += 1
            if r < 16 and g < 16 and b < 16:
                black += 1
            elif r > 180 and 60 < g < 170 and b < 90:
                orange += 1
    words = []
    if black == total:
        words.append("black")
    elif black > total * 0.9 and orange > total * 0.003 and h < 480:
        words.append("safe")
    if h >= 480:
        row = [px[x, h - 12] for x in range(0, w, 2)]
        if sum(1 for r, g, b in row if taskbar_colour(r, g, b)) > len(row) * 0.5:
            words.append("desktop")
        for y in range(h - 30):
            run = sum(1 for x in range(0, w, 2)
                      if px[x, y][0] < 40 and px[x, y][2] > 110
                      and px[x, y][2] - px[x, y][1] > 40)
            if run >= 60:
                words.append("titlebar")
                break
    elif "safe" not in words and "black" not in words and w in (640, 720) and h in (350, 400):
        words.append("text")
    return words or ["other"]


def screen_words(auto):
    with tempfile.TemporaryDirectory(prefix="vmctl-") as tmp:
        path = os.path.join(tmp, "screen.png")
        try:
            auto.screenshot(path)
        except AutomationError as exc:
            if "no frame" in str(exc):      # the emulator has just started
                return ["black"]
            raise
        return classify(path)


def main():
    ap = argparse.ArgumentParser(usage="vmctl.py VM COMMAND [ARG...]")
    ap.add_argument("vm")
    ap.add_argument("command", choices=["status", "shot", "keys", "type", "run",
                                        "reset", "cd", "screen", "wait", "shutdown",
                                        "quit"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--eject", action="store_true")
    a = ap.parse_args()

    run_dir = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
    sock = os.path.join(run_dir, f"86box-{a.vm}.sock")
    auto = Automation("unix:" + sock, timeout=60.0)
    try:
        auto.connect(wait=5.0)
        if a.command == "status":
            print(json.dumps(auto.status()))
        elif a.command == "shot":
            if len(a.args) != 1:
                ap.error("shot needs FILE.png")
            path = os.path.abspath(a.args[0])
            auto.screenshot(path)
            print(path)
        elif a.command == "keys":
            press(auto, a.args)
        elif a.command == "type":
            type_text(auto, " ".join(a.args).replace("\\n", "\n"))
        elif a.command == "run":
            press(auto, [WIN_KEY + "+r"])
            time.sleep(2.0)
            type_text(auto, " ".join(a.args))
            time.sleep(0.3)
            press(auto, ["enter"])
        elif a.command == "reset":
            kind = a.args[0] if a.args else "hard"
            if kind not in ("hard", "cad"):
                ap.error("reset takes hard or cad")
            auto.call(f"reset {kind}")
        elif a.command == "cd":
            if a.eject:
                auto.call("cd eject 0")
            elif len(a.args) == 1:
                auto.call(f"cd load 0 {os.path.abspath(a.args[0])}")
            else:
                ap.error("cd needs IMAGE or --eject")
        elif a.command == "screen":
            print(" ".join(screen_words(auto)))
        elif a.command == "wait":
            if not a.args:
                ap.error("wait needs a word of 'screen'")
            limit = time.monotonic() + (float(a.args[1]) if len(a.args) > 1 else 120.0)
            while True:
                words = screen_words(auto)
                if a.args[0] in words:
                    print(" ".join(words))
                    break
                if time.monotonic() >= limit:
                    print(" ".join(words))
                    return 1
                time.sleep(2.0)
        elif a.command == "shutdown":
            press(auto, ["ctrl+esc"])
            time.sleep(1.0)
            press(auto, ["up"])
            time.sleep(0.5)
            press(auto, ["enter"])
            time.sleep(3.0)
            press(auto, ["enter"])
            limit = time.monotonic() + 180.0
            while "safe" not in screen_words(auto):
                if time.monotonic() >= limit:
                    sys.exit(f"vmctl: {a.vm}: no 'safe to turn off' screen after 180 s")
                time.sleep(2.0)
        elif a.command == "quit":
            try:
                auto.call("quit")
            except AutomationError:
                pass
    except (AutomationError, OSError) as exc:
        sys.exit(f"vmctl: {a.vm}: {exc}")
    finally:
        auto.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
