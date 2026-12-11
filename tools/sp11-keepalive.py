#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Lock-coordinated USB-C keepalive for SP11 Q1N1-CDC.EFI.

Q1N1-CDC.EFI resets after 600 s of host inactivity so an unattended SP11 does
not stay wedged in UEFI forever. While analysing logs or rebuilding artifacts on
the Mac host, this helper acquires /tmp/sp11-q1n1-usb.lock (non-blocking) every
`--interval` seconds, sends a single read-only bootinfo ping to reset the 600 s
countdown, closes the serial device, and releases the lock immediately.

When sp11-live-boot.py (or any other SP11 host tool holding the same flock) is
running, the non-blocking lock attempt skips cleanly without touching the port.
"""
import argparse
import fcntl
import os
import signal
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
Q1N1_TREE = Path(os.environ.get('Q1N1_SP11_TREE', str(ROOT.parent / 'q1n1')))
sys.path.insert(0, str(Q1N1_TREE / 'tools'))

import q1n1proxy as qp  # noqa: E402

LOCK_PATH = '/tmp/sp11-q1n1-usb.lock'
_stop = False


def _on_signal(_signum, _frame):
    global _stop
    _stop = True


def ping_once(timeout: float = 2.0) -> str:
    fd = os.open(LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 'busy (lock held)'
        try:
            p = qp.connect(serial=qp.SP11_SERIAL)
            try:
                info = p.bootinfo()
                return f'ok EL={info["current_el"]} fb={info["fb_base"]:#x}'
            finally:
                tr = getattr(getattr(p, 'link', None), 'transport', None)
                if tr is not None and hasattr(tr, 'close'):
                    tr.close()
        except Exception as exc:
            return f'skip ({exc})'
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def main() -> int:
    ap = argparse.ArgumentParser(description='Keep SP11 Q1N1-CDC alive between host runs')
    ap.add_argument('--interval', type=float, default=60.0, help='seconds between keepalive pings (default 60)')
    ap.add_argument('--once', action='store_true', help='send one ping and exit')
    args = ap.parse_args()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    if args.once:
        print(f'[{time.strftime("%H:%M:%S")}] keepalive: {ping_once()}', flush=True)
        return 0

    print(f'[{time.strftime("%H:%M:%S")}] SP11 keepalive started (interval={args.interval:.0f}s, lock={LOCK_PATH})', flush=True)
    while not _stop:
        status = ping_once()
        print(f'[{time.strftime("%H:%M:%S")}] keepalive: {status}', flush=True)
        deadline = time.monotonic() + args.interval
        while not _stop and time.monotonic() < deadline:
            time.sleep(min(1.0, deadline - time.monotonic()))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
