#!/usr/bin/env python3
"""Client of src/fixtures/netprobe.c: measures whether a Windows 9x guest
keeps answering on TCP while a test stalls it.

Usage:
    python3 -I tools/netprobe_client.py HOST [options]

Every --interval seconds the client sends "p" on one connection and waits
for the answer; the time to the answer is the round trip of that ping.
--probes is a schedule of NETPROBE probes, "LETTERS@SECONDS" items
separated by spaces, for example "uK@3 rwfFtcdUTLaMW@30 k@45": the
letters of an item are sent when that many seconds have passed. Every
--status-every seconds the client asks for the probe states and prints
the ones that changed. Every --fresh-every seconds it also opens a new
connection for one ping (the accept path) and connects to --closed-port,
where nothing listens (a refusal shows that the TCP stack of the guest
answers).

A command without an answer within --timeout counts as lost; the client
then opens a new connection, so that a late answer cannot be taken for
the answer to a later command.

The summary names the longest round trip, the longest gap between two
passes of the select() loop that NETPROBE saw, and the last probe states.
The exit code is 1 when a ping was lost.
"""
import argparse
import socket
import sys
import time

STATES = {"0": "not run", "1": "RUNNING", "2": "done"}


class Link:
    """One line-oriented connection to NETPROBE."""

    def __init__(self, host, port, timeout):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.buf = b""

    def ask(self, command, timeout):
        """Sends one command, returns (answer, seconds); answer None on timeout."""
        start = time.monotonic()
        self.sock.settimeout(timeout)
        try:
            self.sock.sendall(command.encode("ascii") + b"\n")
            while b"\n" not in self.buf:
                chunk = self.sock.recv(4096)
                if not chunk:
                    return None, time.monotonic() - start
                self.buf += chunk
        except (TimeoutError, OSError):
            return None, time.monotonic() - start
        line, _, self.buf = self.buf.partition(b"\n")
        return line.decode("ascii", "replace").strip(), time.monotonic() - start

    def close(self):
        self.sock.close()


def fresh_ping(host, port, timeout):
    """A ping on a connection of its own: 'ok', 'refused', 'timeout' or 'error'."""
    start = time.monotonic()
    try:
        link = Link(host, port, timeout)
    except ConnectionRefusedError:
        return "refused", time.monotonic() - start
    except TimeoutError:
        return "timeout", time.monotonic() - start
    except OSError as exc:
        return f"error {exc.errno}", time.monotonic() - start
    answer, _ = link.ask("p", timeout)
    link.close()
    return ("ok" if answer else "silent"), time.monotonic() - start


def closed_port(host, port, timeout):
    """Connects to a port without a listener: 'refused', 'timeout', ..."""
    start = time.monotonic()
    try:
        socket.create_connection((host, port), timeout=timeout).close()
    except ConnectionRefusedError:
        return "refused", time.monotonic() - start
    except TimeoutError:
        return "timeout", time.monotonic() - start
    except OSError as exc:
        return f"error {exc.errno}", time.monotonic() - start
    return "accepted", time.monotonic() - start


def parse_schedule(text):
    """'uK@3 rw@30' -> [(3.0, 'u'), (3.0, 'K'), (30.0, 'r'), (30.0, 'w')]"""
    plan = []
    for item in text.replace(",", " ").split():
        letters, _, at = item.partition("@")
        if not letters or not at:
            raise ValueError(f"bad schedule item {item!r}; write LETTERS@SECONDS")
        plan.extend((float(at), key) for key in letters)
    return sorted(plan, key=lambda entry: entry[0])


def parse_status(line):
    """'s reg=2,10,0,5 ...' -> {'reg': ('2', '10', '0', '5'), ...}"""
    out = {}
    for item in line.split()[1:]:
        name, _, rest = item.partition("=")
        fields = tuple(rest.split(","))
        if len(fields) == 4:
            out[name] = fields
    return out


def show(name, fields):
    state, ms, err, detail = fields
    return f"{name}: {STATES.get(state, state)}, {ms} ms, error {err}, detail {detail}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("host")
    ap.add_argument("--port", type=int, default=9801)
    ap.add_argument("--interval", type=float, default=0.25)
    ap.add_argument("--duration", type=float, default=90.0)
    ap.add_argument("--probes", default="",
                    help="schedule, e.g. 'uK@3 rwfFtcdUTLaMW@30 k@45'")
    ap.add_argument("--status-every", type=float, default=2.0)
    ap.add_argument("--fresh-every", type=float, default=0.0)
    ap.add_argument("--closed-port", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=5.0,
                    help="seconds to wait for one answer")
    ap.add_argument("--slow", type=float, default=1.0,
                    help="round trips above this many seconds are listed")
    a = ap.parse_args()
    try:
        plan = parse_schedule(a.probes)
    except ValueError as exc:
        ap.error(str(exc))

    def log(text):
        print(f"{time.monotonic() - t0:7.2f}  {text}", flush=True)

    t0 = time.monotonic()
    try:
        link = Link(a.host, a.port, a.timeout)
    except OSError as exc:
        sys.exit(f"cannot connect to {a.host}:{a.port}: {exc}")
    answer, _ = link.ask("v", a.timeout)
    log(f"version: {answer}")

    pings = lost = reconnects = 0
    worst = 0.0
    worst_gap = 0
    next_status = a.status_every
    next_fresh = a.fresh_every if a.fresh_every else None
    status = {}
    fresh_results = {}
    closed_results = {}

    def ask(command):
        """One command on the main connection; a new connection after a loss."""
        nonlocal link, reconnects
        if link is None:
            try:
                link = Link(a.host, a.port, a.timeout)
                reconnects += 1
                log("connected again")
            except OSError as exc:
                log(f"connect: {exc}")
                return None, 0.0
        answer, took = link.ask(command, a.timeout)
        if answer is None:
            link.close()
            link = None
        return answer, took

    def read_status():
        answer, _ = ask("s")
        if answer is None:
            log("status: no answer")
            return
        for name, fields in parse_status(answer).items():
            if status.get(name) != fields and fields[0] != "1":
                log("  " + show(name, fields))
            elif fields[0] == "1" and status.get(name, ("",))[0] != "1":
                log(f"  {name}: started")
            status[name] = fields

    while True:
        now = time.monotonic() - t0
        if now >= a.duration:
            break

        answer, rtt = ask("p")
        pings += 1
        if answer is None:
            lost += 1
            log(f"ping: no answer after {rtt:.2f} s")
        else:
            worst = max(worst, rtt)
            fields = answer.split()
            if len(fields) == 5:
                worst_gap = max(worst_gap, int(fields[3]))
                if int(fields[3]) > 1000:
                    log(f"ping: the loop of NETPROBE stood for {fields[3]} ms")
            if rtt > a.slow:
                log(f"ping: slow, {rtt * 1000:.0f} ms ({answer})")

        now = time.monotonic() - t0
        while plan and now >= plan[0][0]:
            _, key = plan.pop(0)
            answer, took = ask(key)
            log(f"probe {key}: {answer} ({took * 1000:.0f} ms)")
        if now >= next_status:
            next_status = now + a.status_every
            read_status()
        if next_fresh is not None and now >= next_fresh:
            next_fresh = now + a.fresh_every
            result, took = fresh_ping(a.host, a.port, a.timeout)
            fresh_results[result] = fresh_results.get(result, 0) + 1
            if result != "ok" or took > 0.05:
                log(f"new connection: {result} in {took * 1000:.0f} ms")
            if a.closed_port:
                result, took = closed_port(a.host, a.closed_port, a.timeout)
                closed_results[result] = closed_results.get(result, 0) + 1
                if result != "refused" or took > 0.05:
                    log(f"closed port {a.closed_port}: {result} in {took * 1000:.0f} ms")

        time.sleep(a.interval)

    read_status()
    if link is not None:
        link.close()

    print()
    print(f"pings: {pings}, without answer: {lost}, reconnects: {reconnects}")
    print(f"longest round trip: {worst * 1000:.0f} ms")
    print(f"longest loop gap seen by NETPROBE: {worst_gap} ms")
    if fresh_results:
        print(f"new connections: {fresh_results}")
    if closed_results:
        print(f"closed port: {closed_results}")
    if status:
        print("probes at the end:")
        for name, fields in status.items():
            if fields[0] != "0":
                print("  " + show(name, fields))
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
