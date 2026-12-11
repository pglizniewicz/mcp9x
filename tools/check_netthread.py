#!/usr/bin/env python3
"""Net-thread gate: what the object files of the net thread refer to.

Usage:
    python3 -I tools/check_netthread.py --allow LIST [--dump] OBJ...

The net thread of MCP9X.EXE must keep answering while a 16-bit task holds
Win16Mutex (PLAN.md 4.1.1), so it may call only functions that were
measured to return in that state (docs/STALL.md). The gate reads the
external references (EXTDEF records) and the definitions (PUBDEF records)
of the given OMF object files. Every external name must be

  - defined by one of the given object files, or
  - listed in LIST.

It exits 1 and names the object file otherwise. The gate sees references,
not calls: a function that is referenced from a net-thread module is
treated as called by the net thread, wherever the call is.

LIST format, one entry per line, `#` starts a comment:
    kernel32!Name    a KERNEL32 function (also wsock32!Name)
    data!name        a data object defined outside the net-thread modules
    rtl!name         a helper of the compiler or of its startup code

Names are compared after removing the decoration of the stdcall
convention: a leading `__imp_`, one leading `_` and a trailing `@N`. A
helper of the compiler is listed with its full name.

--dump prints every external name with the object file that refers to it
and stops with exit 0.
"""
import argparse
import re
import sys

EXTDEF = 0x8C
PUBDEF = (0x90, 0x91)
LPUBDEF = (0xB6, 0xB7)
LNAMES = 0x96
COMDEF = 0xB0
LEXTDEF = (0xB4, 0xB5)
MODEND = (0x8A, 0x8B)


def records(data, path):
    pos = 0
    while pos + 3 <= len(data):
        rtype = data[pos]
        length = int.from_bytes(data[pos + 1:pos + 3], "little")
        body = data[pos + 3:pos + 3 + length - 1]      # without the checksum
        if len(body) != length - 1:
            sys.exit(f"{path}: truncated OMF record at offset {pos}")
        yield rtype, body
        pos += 3 + length
        if rtype in MODEND:
            return


def index(body, pos):
    """OMF index field: one byte, or two when the first has bit 7 set."""
    if body[pos] & 0x80:
        return ((body[pos] & 0x7F) << 8) | body[pos + 1], pos + 2
    return body[pos], pos + 1


def parse(path):
    """Returns (defined names, external names) of one object file."""
    with open(path, "rb") as f:
        data = f.read()
    if not data or data[0] != 0x80:
        sys.exit(f"{path}: not an OMF object file")
    defined, external = set(), set()
    for rtype, body in records(data, path):
        if rtype in (EXTDEF, *LEXTDEF):
            pos = 0
            while pos < len(body):
                n = body[pos]
                name = body[pos + 1:pos + 1 + n].decode("latin-1")
                _, pos = index(body, pos + 1 + n)
                if rtype == EXTDEF:
                    external.add(name)
        elif rtype in PUBDEF or rtype in LPUBDEF:
            wide = rtype & 1
            _group, pos = index(body, 0)
            segment, pos = index(body, pos)
            if segment == 0:
                pos += 2                                # base frame
            while pos < len(body):
                n = body[pos]
                name = body[pos + 1:pos + 1 + n].decode("latin-1")
                pos += 1 + n + (4 if wide else 2)
                _, pos = index(body, pos)
                if rtype in PUBDEF:
                    defined.add(name)
        elif rtype == COMDEF:
            # Communal variables: defined by whichever module the linker picks.
            pos = 0
            while pos < len(body):
                n = body[pos]
                name = body[pos + 1:pos + 1 + n].decode("latin-1")
                defined.add(name)
                _, pos = index(body, pos + 1 + n)
                kind = body[pos]
                pos += 1
                for _ in range(2 if kind == 0x61 else 1):
                    lead = body[pos]
                    pos += 1 + {0x81: 2, 0x84: 3, 0x88: 4}.get(lead, 0)
    return defined, external


def undecorate(name):
    name = re.sub(r"^__imp_", "", name)
    name = re.sub(r"@\d+$", "", name)
    return name.removeprefix("_")


def load_allow(path):
    allow = {}
    with open(path, encoding="ascii") as f:
        for lineno, raw in enumerate(f, 1):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            entry = line.split()[0]
            if "!" not in entry:
                sys.exit(f"{path}:{lineno}: expected kind!name, got {entry!r}")
            kind, name = entry.split("!", 1)
            if kind not in ("kernel32", "wsock32", "data", "rtl"):
                sys.exit(f"{path}:{lineno}: unknown kind {kind!r}")
            allow[name] = kind
    return allow


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--allow", required=True)
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("objs", nargs="+")
    args = ap.parse_args()

    allow = load_allow(args.allow)
    defined, refs = set(), {}
    for path in args.objs:
        d, e = parse(path)
        defined |= d
        for name in e:
            refs.setdefault(name, []).append(path)

    if args.dump:
        for name in sorted(refs):
            if name not in defined:
                print(f"{undecorate(name):32} {name:40} {' '.join(refs[name])}")
        return 0

    bad = 0
    used = set()
    for name in sorted(refs):
        if name in defined:
            continue
        plain = undecorate(name)
        # A helper of the compiler is listed with its full name.
        key = name if name in allow else plain
        if key in allow:
            used.add(key)
            continue
        bad += 1
        print(f"check_netthread: {name} is referenced by {', '.join(refs[name])} "
              f"and is not on the net-thread list", file=sys.stderr)
    if bad:
        print(f"check_netthread: FAILED, {bad} name(s). A net-thread module may call only "
              f"functions that return while Win16Mutex is held; see docs/STALL.md.",
              file=sys.stderr)
        return 1
    print(f"check_netthread: OK, {len(args.objs)} object files, "
          f"{len(used)} of {len(allow)} listed names in use")
    return 0


if __name__ == "__main__":
    sys.exit(main())
