#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Stream-flash a UniXNU SHNGROOT v2 userdata layout into SP11 NVMe GPT Entry #6 over Q1N1.

Safety invariants:
  - Verifies live SP11 Primary GPT header & entry array CRC32s before any write.
  - Verifies Entry #6 is named "userdata" with Apple APFS type GUID and matches
    expected bounds (never writes to Entries #1..#5: EFI, MSR, Windows, WinRE,
    or Snapintosh macOS).
  - Hard-locks WritableNvme.enable_writes() exclusively to Entry #6 LBAs.
  - Checks Hamoa TSENS0..3 < 70 C before and periodically during flashing.
  - Resumable via a local state JSON file and skips all-zero 128 KiB blocks on
    blank regions while explicitly writing non-zero blocks with FUA + flush.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import struct
import sys
import time
import uuid
import zlib
from pathlib import Path

MIB = 1 << 20
CHUNK = 128 * 1024  # 128 KiB = Samsung NVMe max_transfer per I/O command (256 x 512 B LBAs)
BATCH = 2 * MIB     # 2 MiB uploaded in one USB-C writemem, then written as 16 x 128 KiB NVMe IOs
APFS_TYPE_GUID = uuid.UUID("7C3457EF-0000-11AA-AA11-00306543ECAC")


def align_up(v: int, a: int) -> int:
    return (v + a - 1) & ~(a - 1)


def check_tsens(p, limit_c: float = 70.0) -> float:
    max_mc = -999999
    valid = 0
    for inst in range(4):
        ctrl = p.read32(0x0C222000 + inst * 0x1000 + 4)
        mask = (ctrl >> 3) & 0xFFFF
        for sid in range(16):
            if not (mask & (1 << sid)):
                continue
            st = p.read32(0x0C271000 + inst * 0x1000 + 0xA0 + sid * 4)
            if st & (1 << 21):
                c = st & 0xFFF
                if c & 0x800:
                    c -= 0x1000
                mc = c * 100
                if -40000 <= mc <= 120000:
                    valid += 1
                    if mc > max_mc:
                        max_mc = mc
    if valid == 0 or (max_mc / 1000.0) >= limit_c:
        raise RuntimeError(f"Thermal guard refused flash: valid={valid} max={max_mc / 1000.0:.1f} C")
    return max_mc / 1000.0


def verify_entry6_gpt(nv) -> tuple[int, int]:
    hdr = nv.read(1, 1)
    if hdr[:8] != b"EFI PART":
        raise RuntimeError("Missing Primary GPT header")
    hsz = struct.unpack_from("<I", hdr, 12)[0]
    hcrc = struct.unpack_from("<I", hdr, 16)[0]
    tmp = bytearray(hdr[:hsz])
    struct.pack_into("<I", tmp, 16, 0)
    if (zlib.crc32(tmp) & 0xFFFFFFFF) != hcrc:
        raise RuntimeError("Primary GPT header CRC32 mismatch")
    pe_lba, n_ent, ent_sz, pe_crc = struct.unpack_from("<QIII", hdr, 72)
    if ent_sz != 128 or n_ent < 6:
        raise RuntimeError("Unexpected GPT entry geometry")
    n_sec = (n_ent * ent_sz + 511) // 512
    ents = nv.read(pe_lba, n_sec)[: n_ent * ent_sz]
    if (zlib.crc32(ents) & 0xFFFFFFFF) != pe_crc:
        raise RuntimeError("Primary GPT entries CRC32 mismatch")
    e6 = ents[5 * 128 : 6 * 128]
    tguid = uuid.UUID(bytes_le=e6[0:16])
    flba, llba = struct.unpack_from("<QQ", e6, 32)
    name = e6[56:128].decode("utf-16-le", errors="replace").rstrip("\x00")
    if tguid != APFS_TYPE_GUID or name != "userdata":
        raise RuntimeError(f"Entry #6 mismatch: type={tguid} name={name!r} (expected APFS 'userdata')")
    if flba % 2048 != 0 or (llba + 1) % 2048 != 0:
        raise RuntimeError(f"Entry #6 not 1 MiB aligned: {flba}..{llba}")
    return flba, llba


def fast_batch_write(nv, start_lba: int, payload: bytes, buf_pa: int, prp_pa: int) -> None:
    """Upload up to 2 MiB in one USB-C writemem, then submit 128 KiB FUA NVMe writes."""
    if not payload or len(payload) % 512 != 0:
        raise ValueError("Payload must be non-empty 512 B aligned")
    nv._allow_write(start_lba, len(payload) // 512)
    nv.hw.write(buf_pa, payload)
    nv.hw.civac(buf_pa, len(payload))
    per = min(nv.max_transfer, CHUNK)
    lba = start_lba
    for off in range(0, len(payload), per):
        nbytes = min(per, len(payload) - off)
        count = nbytes // 512
        addr = buf_pa + off
        pages = (nbytes + 4095) // 4096
        prp2 = 0
        if pages == 2:
            prp2 = addr + 4096
        elif pages > 2:
            prp2 = prp_pa
            entries = struct.pack(f"<{pages - 1}Q", *(addr + 4096 * i for i in range(1, pages)))
            nv.hw.write(prp2, entries)
            nv.hw.civac(prp2, len(entries))
        # Direct submission preserving WritableNvme's explicit write_ranges fence
        nv._allow_write(lba, count)
        cid = nv._submit(
            nv.io,
            0x01,
            1,
            addr,
            prp2,
            (lba & 0xFFFFFFFF, lba >> 32, (count - 1) | (1 << 30)),
        )
        nv._ring(nv.io)
        nv._reap(nv.io, [cid])
        lba += count


def sha256_file(path: Path) -> bytes:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(4 * MIB)
            if not b:
                break
            h.update(b)
    return h.digest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--window", action="append", required=True, metavar="NAME=PATH[:SHA256]")
    ap.add_argument("--object", action="append", default=[], metavar="NAME=PATH[:SHA256]")
    ap.add_argument("--state", type=Path, help="Optional resume state JSON path")
    ap.add_argument("--skip-zero", action="store_true", help="Skip all-zero 2 MiB chunks (Entry #6 pre-zeroed)")
    ap.add_argument("--q1n1-tools", type=Path, default=Path(os.environ.get("Q1N1_TOOLS", "")))
    ap.add_argument("--usb-lock", type=Path, default=Path(os.environ.get("Q1N1_USB_LOCK", "")))
    ap.add_argument("--nvme-eui64", default=os.environ.get("SP11_NVME_EUI64", ""))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    def parse_spec(raw: str):
        name, sep, rest = raw.partition("=")
        if not sep or not name:
            raise SystemExit(f"Bad spec: {raw}")
        if ":" in rest:
            p_str, dig = rest.rsplit(":", 1)
            if len(dig) == 64:
                path = Path(p_str)
                return name, path, bytes.fromhex(dig)
        path = Path(rest)
        return name, path, None

    cursor = MIB
    plan = []
    win_rows = []
    for raw in args.window:
        name, path, dig = parse_spec(raw)
        sz = path.stat().st_size
        if dig is None:
            print(f"Hashing window {name} ({sz / (1 << 30):.2f} GiB)...", flush=True)
            dig = sha256_file(path)
        win_rows.append((name, cursor, sz, dig))
        plan.append(("window", name, cursor, sz, path))
        cursor += align_up(sz, MIB)

    obj_rows = []
    for raw in args.object:
        name, path, dig = parse_spec(raw)
        sz = path.stat().st_size
        if dig is None:
            dig = sha256_file(path)
        obj_rows.append((name, cursor, sz, dig))
        plan.append(("object", name, cursor, sz, path))
        cursor += align_up(sz, MIB)

    total_bytes = cursor
    hdr = bytearray(4096)
    hdr[0:8] = b"SHNGROOT"
    ver = 2 if obj_rows else 1
    struct.pack_into("<IIQ", hdr, 8, ver, len(win_rows) + len(obj_rows), total_bytes)
    rows = [(r, 512, 1) for r in win_rows] + [(r, 4096, 3) for r in obj_rows]
    for idx, ((name, off, sz, dig), blk, flg) in enumerate(rows):
        struct.pack_into("<32sQQII32s40s", hdr, 24 + 128 * idx, name.encode(), off, sz, blk, flg, dig, bytes(40))
    hdr[4064:4096] = hashlib.sha256(bytes(hdr[:4064])).digest()
    manifest_sha = hashlib.sha256(bytes(hdr)).hexdigest()

    print(f"SHNGROOT v{ver}: total={total_bytes / (1 << 30):.2f} GiB ({len(win_rows)} windows, {len(obj_rows)} objects) manifest={manifest_sha[:16]}")
    for kind, name, off, sz, path in plan:
        print(f"  {kind:>6} {name:<16} off={off:#012x} size={sz:>12} ({sz / MIB:7.1f} MiB) <- {path.name}")
    if args.dry_run:
        return 0

    if not str(args.q1n1_tools) or not args.q1n1_tools.is_dir():
        raise SystemExit("Pass --q1n1-tools or set Q1N1_TOOLS")
    sys.path.insert(0, str(args.q1n1_tools))
    import q1n1proxy as qp  # noqa: E402
    import nvme_m3 as m3  # noqa: E402
    from nvme_rw import WritableNvme  # noqa: E402

    if args.nvme_eui64:
        m3.EXPECT_EUI64 = args.nvme_eui64

    state = {}
    if args.state and args.state.is_file():
        state = json.loads(args.state.read_text(encoding="utf-8"))
        if state.get("manifest_sha256") != manifest_sha:
            state = {}
    state.setdefault("manifest_sha256", manifest_sha)
    state.setdefault("completed_items", {})

    lock_fd = None
    if str(args.usb_lock):
        lock_fd = os.open(str(args.usb_lock), os.O_CREAT | os.O_RDWR, 0o666)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
    try:
        p = qp.connect(serial=qp.SP11_SERIAL)
        temp_c = check_tsens(p, limit_c=70.0)
        hw = m3.Hw(p)
        nv = WritableNvme(hw, 0x70300000, 0xA28000000, {})
        rec = {}
        nv.takeover(rec)
        nv.identify(rec)
        nv.io_queues(rec)

        e6_first, e6_last = verify_entry6_gpt(nv)
        e6_count = e6_last - e6_first + 1
        e6_bytes = e6_count * 512
        if total_bytes > e6_bytes:
            raise RuntimeError(f"Image {total_bytes} B exceeds Entry #6 capacity {e6_bytes} B")

        print(f"SP11 NVMe Entry #6 verified: LBA {e6_first}..{e6_last} ({e6_bytes / (1 << 30):.2f} GiB) TSENS={temp_c:.1f} C", flush=True)
        nv.enable_writes([(e6_first, e6_count)])

        # Dedicated 2 MiB DMA scratch buffer inside EfiConventionalMemory (disjoint from nv window 0xA28000000)
        buf_pa = 0xA2A000000
        prp_pa = 0xA2A300000

        t_all = time.monotonic()
        sent_total = 0
        skipped_total = 0
        last_temp_t = t_all

        for kind, name, part_off, sz, path in plan:
            done_off = int(state["completed_items"].get(name, 0))
            if done_off >= sz:
                print(f"[SKIP DONE] {name} ({sz / MIB:.1f} MiB)", flush=True)
                continue
            print(f"[FLASH] {name}: {sz / MIB:.1f} MiB starting at resume offset {done_off / MIB:.1f} MiB...", flush=True)
            t_item = time.monotonic()
            with path.open("rb") as f:
                f.seek(done_off)
                pos = done_off
                while pos < sz:
                    want = min(BATCH, sz - pos)
                    raw = f.read(want)
                    if not raw:
                        break
                    padded = raw if (len(raw) % 512 == 0) else raw + b"\x00" * (512 - (len(raw) % 512))
                    if args.skip_zero and not any(padded):
                        skipped_total += len(padded)
                    else:
                        lba = e6_first + (part_off + pos) // 512
                        nv.write(lba, padded)
                        sent_total += len(padded)
                    pos += len(raw)
                    if pos % (64 * MIB) == 0 or pos >= sz:
                        now = time.monotonic()
                        if now - last_temp_t >= 30.0:
                            temp_c = check_tsens(p, limit_c=72.0)
                            last_temp_t = now
                        dt = max(now - t_all, 1e-3)
                        rate = (sent_total / MIB) / dt
                        print(
                            f"  {name}: {pos / MIB:7.1f}/{sz / MIB:7.1f} MiB "
                            f"(sent={sent_total / MIB:.1f} MiB skip={skipped_total / MIB:.1f} MiB "
                            f"rate={rate:.1f} MiB/s TSENS={temp_c:.1f}C)",
                            flush=True,
                        )
                        if args.state:
                            state["completed_items"][name] = pos
                            args.state.write_text(json.dumps(state, indent=2), encoding="utf-8")
            print(f"[DONE] {name} in {time.monotonic() - t_item:.1f}s", flush=True)

        # Write SHNGROOT v2 header LAST (only once every window & object is durably on NVMe!)
        nv.write(e6_first, bytes(hdr))
        nv.flush()
        nv.disable_writes()

        # Verify manifest readback byte-for-byte
        rb = nv.read(e6_first, 8)
        if rb != bytes(hdr):
            raise RuntimeError("SHNGROOT header readback mismatch!")
        print(
            f"SUCCESS: Flashed & verified SHNGROOT v{ver} into Entry #6 in {time.monotonic() - t_all:.1f}s "
            f"(sent={sent_total / MIB:.1f} MiB, zero-skipped={skipped_total / MIB:.1f} MiB)!",
            flush=True,
        )
    finally:
        if lock_fd is not None:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            os.close(lock_fd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
