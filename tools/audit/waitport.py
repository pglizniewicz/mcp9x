"""Waits until the daemon of a guest accepts a connection. Usage: waitport.py ADDR [SECONDS]"""
import socket
import sys
import time

addr = sys.argv[1]
limit = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0
start = time.monotonic()
while True:
    try:
        socket.create_connection((addr, 9800), 2).close()
        print(f"{addr}: the daemon listens after {time.monotonic() - start:.0f} s")
        sys.exit(0)
    except OSError as exc:
        if time.monotonic() - start > limit:
            print(f"{addr}: no connection after {limit:.0f} s ({exc})")
            sys.exit(1)
        time.sleep(1)
