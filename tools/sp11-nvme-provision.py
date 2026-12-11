#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""SP11 pcie6a Samsung NVMe window provisioner & monitor adopter (opt-in, strictly bounds-checked).

Implements the Surface Pro 11 NVMe bring-up sequence discovered on live silicon:
  1. Map PCIe SMMUv3 (0x15400000..0x1543FFFF) in EL2 TTBR0_EL2 (UEFI leaves it unmapped).
  2. Clear SMMU_GBPA.ABORT (bit 20) via UPDATE (bit 31) so disabled SMMUv3 bypasses DMA.
  3. Enable Root Port 00:00.0 (ECAM 0x70000000) Bus Master Enable (CMD bit 2 = 0x0007).
  4. Drive Samsung NVMe (01:00.0, BAR0 0x70300000) with a strict LBA write whitelist:
     - `add-gpt-entry`: adds ONLY GPT entry #5 from a validated snapmac-partition-plan.py
       plan.json (private Snapintosh type af494c0f-7849-4186-8d2c-9b05cf6ab8b8, 1 MiB guards
       on both sides), leaving every existing Windows/ESP/MSR/WinRE partition untouched and
       verifying primary & backup GPT CRCs on read-back.
     - `write-window`: writes ISC + APFS container + SNAPWIN1 header strictly inside GPT
       entry #5 [first_lba, last_lba], skipping all-zero chunks in the sparse ISC image, and
       writing the 4 KiB SNAPWIN1 header at +512 KiB last.
     - `adopt`: leaves NVMe I/O queues running in the monitor's ANS_WINDOW_DMA reservation
       and writes the adopt JSON consumed by sp11-live-boot.py (--nvme-window).

Safety invariants:
  - Every NVMe Write (opcode 0x01) is gated by an explicit LBA range whitelist and refuses
    any write overlapping a protected partition or guard band before touching SQ/doorbell.
  - Never issues Format NVM, Sanitize, Firmware Commit, or NSSR (NSSR drops SP11 pcie6a link).
  - Requires explicit `--write` for any NVMe write mutation.
"""
from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import time
import uuid
import zlib
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
Q1N1_TREE = Path(os.environ.get('Q1N1_SP11_TREE', str(ROOT.parent / 'q1n1')))
for _d in (str(Q1N1_TREE / 'tools'), str(ROOT / 'probes'), str(ROOT / 'tools')):
    if _d not in sys.path:
        sys.path.insert(0, _d)

MIB = 1 << 20
LBA_BYTES = 512
HEADER_OFF = 512 << 10
ISC_OFF = MIB
SNAPWIN_MAGIC = b'SNAPWIN1'
SNAPWIN_TYPE = uuid.UUID('af494c0f-7849-4186-8d2c-9b05cf6ab8b8')

# SP11 Hamoa pcie6a hardware map (verified live on SP11)
SP11_SEG = 6
SP11_ECAM = 0x70000000
SP11_RP_CFG = 0x70000000
SP11_EP_CFG = 0x70100000
SP11_BAR0 = 0x70300000
SP11_SMMU = 0x15400000
SP11_SID = 0x60100

LOCK_PATH = '/tmp/sp11-q1n1-usb.lock'


class Refused(RuntimeError):
    """Safety or invariant refusal."""


def check_lba_allowed(lba: int, count: int, allowed: list[tuple[int, int]], protected: list[tuple[int, int]]) -> None:
    """Fail-closed LBA write guard: [lba, lba+count-1] must lie inside one allowed range and miss all protected ranges."""
    if count <= 0 or lba < 0:
        raise Refused(f'invalid write range lba={lba} count={count}')
    end = lba + count - 1
    for p0, p1 in protected:
        if lba <= p1 and p0 <= end:
            raise Refused(f'REFUSED: write [{lba}..{end}] overlaps protected extent [{p0}..{p1}]')
    if not any(a0 <= lba and end <= a1 for a0, a1 in allowed):
        raise Refused(f'REFUSED: write [{lba}..{end}] outside allowed ranges {allowed}')


def build_gpt_with_entry5(
    primary_hdr: bytes,
    primary_entries: bytes,
    plan: dict[str, Any],
    part_guid: uuid.UUID,
) -> tuple[bytes, bytes, bytes, bytes]:
    """Pure computation: add GPT entry #5 from `plan` into primary & backup GPT headers/arrays.

    Verifies existing protected entries match `plan['protected']` verbatim and that slot 4 is empty.
    Returns (new_primary_hdr, new_entries, new_backup_entries, new_backup_hdr).
    """
    if len(primary_hdr) != LBA_BYTES or primary_hdr[:8] != b'EFI PART':
        raise Refused('invalid primary GPT header')
    sig, rev, hsz, old_crc, _, my_lba, alt_lba, first_u, last_u = struct.unpack_from('<8sIIIIQQQQ', primary_hdr, 0)
    disk_guid = uuid.UUID(bytes_le=primary_hdr[56:72])
    entries_lba, num_entries, ent_sz, old_acrc = struct.unpack_from('<QIII', primary_hdr, 72)
    if str(disk_guid) != plan['disk']['gpt_guid']:
        raise Refused(f'disk GUID mismatch: {disk_guid} != {plan["disk"]["gpt_guid"]}')
    if (ent_sz, num_entries) != (128, 128) or len(primary_entries) != num_entries * ent_sz:
        raise Refused(f'unexpected GPT array geometry count={num_entries} ent_sz={ent_sz}')
    if (zlib.crc32(primary_entries) & 0xFFFFFFFF) != old_acrc:
        raise Refused('primary GPT entry array CRC mismatch before edit')

    # Verify every protected partition in plan matches on-disk slot verbatim
    for p in plan['protected']:
        idx = p['index']
        e = primary_entries[idx * ent_sz:(idx + 1) * ent_sz]
        tguid = str(uuid.UUID(bytes_le=e[0:16]))
        uguid = str(uuid.UUID(bytes_le=e[16:32]))
        flba, llba, attrs = struct.unpack_from('<QQQ', e, 32)
        if (tguid, uguid, flba, llba, attrs) != (p['type'], p['guid'], p['first_lba'], p['last_lba'], p['attributes']):
            raise Refused(f'protected slot {idx} mismatch against plan')

    new = plan['new']
    slot = new['expected_index']
    if slot < 0 or slot >= num_entries:
        raise Refused(f'invalid slot {slot}')
    cur_slot = primary_entries[slot * ent_sz:(slot + 1) * ent_sz]
    if any(b != 0 for b in cur_slot):
        # Allow idempotent re-run ONLY if exact same Snapintosh entry already exists
        tguid = str(uuid.UUID(bytes_le=cur_slot[0:16]))
        flba, llba = struct.unpack_from('<QQ', cur_slot, 32)
        if tguid != new['type'] or flba != new['first_lba'] or llba != new['last_lba']:
            raise Refused(f'slot {slot} already occupied by non-matching entry (type={tguid}, {flba}..{llba})')

    # Verify new range does not touch any protected partition + 1 MiB guard
    n0, n1 = new['first_lba'], new['last_lba']
    guard = new['guard_bytes'] // LBA_BYTES
    for p in plan['protected']:
        p0, p1 = p['first_lba'], p['last_lba']
        if n0 <= p1 + guard and p0 <= n1 + guard:
            raise Refused(f'new partition [{n0}..{n1}] violates guard against protected [{p0}..{p1}]')

    entries = bytearray(primary_entries)
    name_utf16 = new['name'].encode('utf-16le')
    if len(name_utf16) > 72:
        raise Refused('partition name > 36 UTF-16 code units')
    struct.pack_into(
        '<16s16sQQQ72s',
        entries,
        slot * ent_sz,
        uuid.UUID(new['type']).bytes_le,
        part_guid.bytes_le,
        n0,
        n1,
        0,
        name_utf16,
    )
    new_acrc = zlib.crc32(entries) & 0xFFFFFFFF

    p_hdr = bytearray(primary_hdr)
    struct.pack_into('<I', p_hdr, 88, new_acrc)
    struct.pack_into('<I', p_hdr, 16, 0)
    struct.pack_into('<I', p_hdr, 16, zlib.crc32(p_hdr[:hsz]) & 0xFFFFFFFF)

    b_entries_lba = alt_lba - (len(entries) // LBA_BYTES)
    b_hdr = bytearray(p_hdr)
    struct.pack_into('<QQ', b_hdr, 24, alt_lba, my_lba)
    struct.pack_into('<Q', b_hdr, 72, b_entries_lba)
    struct.pack_into('<I', b_hdr, 16, 0)
    struct.pack_into('<I', b_hdr, 16, zlib.crc32(b_hdr[:hsz]) & 0xFFFFFFFF)
    return bytes(p_hdr), bytes(entries), bytes(entries), bytes(b_hdr)


def build_snapwin_header(
    part_guid: uuid.UUID,
    first_lba: int,
    last_lba: int,
    isc_region: int,
    isc_bytes: int,
    isc_sha256: str,
    container_bytes: int,
    container_sha256: str,
    manifest_sha256: str,
    stamp: str | None = None,
) -> bytes:
    """Build the 4096-byte SNAPWIN1 header matching tools/snapmac-window-header.py."""
    part_bytes = (last_lba - first_lba + 1) * LBA_BYTES
    con_off = ISC_OFF + isc_region
    con_region = part_bytes - MIB - con_off
    if isc_bytes > isc_region or isc_bytes % 4096:
        raise Refused(f'ISC size {isc_bytes} does not fit {isc_region} or not 4K-aligned')
    if container_bytes > con_region or container_bytes % 4096:
        raise Refused(f'container size {container_bytes} does not fit {con_region} or not 4K-aligned')
    if stamp is None:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    body = struct.pack(
        '<8sII16sQQII6Q32s32s32s32s',
        SNAPWIN_MAGIC, 1, 4096, part_guid.bytes_le, first_lba, last_lba, 4096, 1,
        ISC_OFF, isc_region, isc_bytes, con_off, con_region, container_bytes,
        bytes.fromhex(isc_sha256), bytes.fromhex(container_sha256),
        bytes.fromhex(manifest_sha256), stamp.encode('ascii'),
    )
    hdr = body + bytes(4092 - len(body))
    hdr += struct.pack('<I', zlib.crc32(hdr) & 0xFFFFFFFF)
    assert len(hdr) == 4096
    return hdr


def enable_sp11_pcie6a_dma(p: Any, s: Any) -> dict[str, Any]:
    """Map PCIe SMMUv3 (0x15400000), clear GBPA.ABORT, and enable Root Port 00:00.0 BME."""
    info = p.bootinfo()
    code_pa = info['stage_base'] + 0x3F0000
    out_pa = info['stage_base'] + 0x3F1000
    insns_rd = [0xD53C2001, 0xF9000001, 0xD53C2041, 0xF9000401, 0xD2800000, 0xD65F03C0]
    p.writemem(code_pa, struct.pack(f'<{len(insns_rd)}I', *insns_rd))
    p.flush_code(code_pa, len(insns_rd) * 4)
    p.call(code_pa, out_pa)
    ttbr0, _tcr = struct.unpack('<2Q', p.readmem(out_pa, 16))
    tbl = ttbr0 & 0x0000FFFFFFFFF000
    for sh in (39, 30, 21):
        idx = (SP11_SMMU >> sh) & 0x1FF
        e = struct.unpack('<Q', p.readmem(tbl + idx * 8, 8))[0]
        if (e & 3) != 3:
            raise Refused(f'EL2 TTBR0 walk for {SP11_SMMU:#x} expected table at sh={sh}, got {e:#x}')
        tbl = e & 0x0000FFFFFFFFF000
    # Only map if page 0 is currently unmapped
    if struct.unpack('<Q', p.readmem(tbl, 8))[0] == 0:
        ptes = [0x0060000000000403 | (SP11_SMMU + i * 0x1000) for i in range(64)]
        p.writemem(tbl, struct.pack('<64Q', *ptes))
        s.dc_cvac(tbl, 64 * 8)
        insns_tlbi = [0xD5033A9F, 0xD50C831F, 0xD5033B9F, 0xD5033FDF, 0xD2800000, 0xD65F03C0]
        p.writemem(code_pa, struct.pack(f'<{len(insns_tlbi)}I', *insns_tlbi))
        p.flush_code(code_pa, len(insns_tlbi) * 4)
        p.call(code_pa, 0)

    cr0 = p.read32(SP11_SMMU + 0x20)
    gbpa0 = p.read32(SP11_SMMU + 0x44)
    if (cr0 & 1) == 0 and (gbpa0 & (1 << 20)):
        p.write32(SP11_SMMU + 0x44, (gbpa0 & ~(1 << 20)) | (1 << 31))
        for _ in range(100):
            if (p.read32(SP11_SMMU + 0x44) & (1 << 31)) == 0:
                break
            time.sleep(0.001)
    gbpa1 = p.read32(SP11_SMMU + 0x44)
    if (cr0 & 1) == 0 and (gbpa1 & (1 << 20)):
        raise Refused(f'SMMU_GBPA.ABORT remained set ({gbpa1:#010x})')

    rp_cmd = p.read16(SP11_RP_CFG + 0x04)
    if (rp_cmd & 0x0007) != 0x0007:
        p.write16(SP11_RP_CFG + 0x04, rp_cmd | 0x0007)
    ep_cmd = p.read16(SP11_EP_CFG + 0x04)
    if (ep_cmd & 0x0006) != 0x0006:
        p.write16(SP11_EP_CFG + 0x04, ep_cmd | 0x0006)
    return {
        'smmu_cr0': f'{cr0:#010x}',
        'smmu_gbpa_before': f'{gbpa0:#010x}',
        'smmu_gbpa_after': f'{gbpa1:#010x}',
        'rp_cmd': f'{p.read16(SP11_RP_CFG + 4):#06x}',
        'ep_cmd': f'{p.read16(SP11_EP_CFG + 4):#06x}',
    }


class BoundedSP11Nvme:
    """Thin NVMe Read/Write driver over nvme_m3.Nvme with fail-closed LBA write clamping."""

    def __init__(self, nv: Any, s: Any, allowed_writes: list[tuple[int, int]], protected: list[tuple[int, int]]):
        self.nv = nv
        self.s = s
        self.allowed_writes = list(allowed_writes)
        self.protected = list(protected)
        self.writes_lbas = 0
        self.write_cmds = 0

    def read_lbas(self, lba: int, count: int) -> bytes:
        return self.nv.read(lba, count)

    def _submit_io(self, opcode: int, prp1: int, prp2: int, cdw: tuple[int, ...]) -> None:
        q = self.nv.io
        cid = q.next_cid
        q.next_cid = q.next_cid % 0xFFFF + 1
        words = list(cdw) + [0] * (6 - len(cdw))
        entry = struct.pack('<IIQQQQ6I', opcode | (cid << 16), 1, 0, 0, prp1, prp2, *words)
        slot_pa = q.sq + q.tail * 64
        self.nv.hw.write(slot_pa, entry)
        self.nv.hw.civac(slot_pa, 64)
        q.tail = (q.tail + 1) % q.entries
        q.outstanding[cid] = (opcode, time.monotonic())
        self.nv._ring(q)
        self.nv._reap(q, [cid], 10.0)

    def write_lbas(self, lba: int, data: bytes) -> None:
        if len(data) == 0 or len(data) % LBA_BYTES != 0:
            raise Refused(f'write size {len(data)} not a positive multiple of {LBA_BYTES}')
        total_lbas = len(data) // LBA_BYTES
        check_lba_allowed(lba, total_lbas, self.allowed_writes, self.protected)
        per = self.nv.max_transfer // LBA_BYTES
        off = 0
        cur = lba
        while off < len(data):
            n_lbas = min(per, total_lbas - (cur - lba))
            n_bytes = n_lbas * LBA_BYTES
            chunk = data[off:off + n_bytes]
            buf_pa = self.nv.w + self.nv.l.data
            self.nv.hw.write(buf_pa, chunk)
            self.nv.hw.civac(buf_pa, n_bytes)
            pages = (n_bytes + 4095) // 4096
            prp2 = 0
            if pages == 2:
                prp2 = buf_pa + 4096
            elif pages > 2:
                lst = self.nv.w + self.nv.l.prp
                self.nv.hw.write(lst, struct.pack(f'<{pages - 1}Q', *(buf_pa + 4096 * i for i in range(1, pages))))
                self.nv.hw.civac(lst, 8 * (pages - 1))
                prp2 = lst
            self._submit_io(0x01, buf_pa, prp2, (cur & 0xFFFFFFFF, (cur >> 32) & 0xFFFFFFFF, n_lbas - 1))
            self.writes_lbas += n_lbas
            self.write_cmds += 1
            off += n_bytes
            cur += n_lbas

    def flush(self) -> None:
        self._submit_io(0x00, 0, 0, ())


def _open_nvme(p: Any, s: Any, win_pa: int, layout: Any) -> tuple[Any, dict[str, Any]]:
    import nvme_m3  # noqa: E402
    dma_info = enable_sp11_pcie6a_dma(p, s)
    p.writemem(win_pa, b'\x00' * 0x10000)
    s.dc_cvac(win_pa, 0x10000)
    hw = nvme_m3.Hw(p)
    rec: dict[str, Any] = {'dma_setup': dma_info}
    nv = nvme_m3.Nvme(hw, SP11_BAR0, win_pa, rec, layout=layout)
    nv.takeover(rec)
    nv.admin_cmd(0x06, nsid=0, prp1=nv.w + nv.l.ident, cdw=(1,))
    c_raw = nv.fetch(nv.l.ident, 4096)
    mdts = c_raw[77]
    mn = c_raw[24:64].decode('ascii', 'ignore').strip()
    fr = c_raw[64:72].decode('ascii', 'ignore').strip()
    nv.admin_cmd(0x06, nsid=1, prp1=nv.w + nv.l.ident, cdw=(0,))
    n_raw = nv.fetch(nv.l.ident, 4096)
    nsze = struct.unpack_from('<Q', n_raw, 0)[0]
    flbas = n_raw[26] & 0xF
    lba_bytes = 1 << n_raw[128 + flbas * 4 + 2]
    eui64 = n_raw[120:128].hex().upper()
    if lba_bytes != LBA_BYTES:
        raise Refused(f'unexpected lba_bytes={lba_bytes}')
    nv.nsze = nsze
    nv.lba_bytes = lba_bytes
    nv.max_transfer = min(nv.l.chunk, (4096 << mdts) if mdts else nv.l.chunk)
    nv.io_queues(rec)
    rec.update({'model': mn, 'fw': fr, 'nsze': nsze, 'lba_bytes': lba_bytes, 'mdts': mdts, 'eui64': eui64})
    return nv, rec


def cmd_add_gpt_entry(args: argparse.Namespace) -> int:
    if not args.write:
        raise Refused('add-gpt-entry requires --write')
    import nvme_m3, q1n1proxy as qp, sp11gpu  # noqa: E402
    plan = json.loads(Path(args.plan).read_text())
    part_guid = uuid.UUID(args.partition_guid) if args.partition_guid else uuid.uuid4()
    protected = [(p['first_lba'], p['last_lba']) for p in plan['protected']]

    fd = os.open(LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o666)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        p = qp.connect(serial=qp.SP11_SERIAL)
        s = sp11gpu.SP11Session(p, allow_writes=True)
        nv, rec = _open_nvme(p, s, 0x9F0000000, nvme_m3.M3_LAYOUT)
        try:
            nsze = rec['nsze']
            if nsze * LBA_BYTES != plan['disk']['bytes']:
                raise Refused(f'disk bytes mismatch: {nsze * LBA_BYTES} != {plan["disk"]["bytes"]}')
            p_hdr = nv.read(1, 1)
            p_ent = nv.read(2, 32)
            new_p_hdr, new_p_ent, new_b_ent, new_b_hdr = build_gpt_with_entry5(p_hdr, p_ent, plan, part_guid)
            # Only allow writes to Primary GPT (1..33) and Backup GPT (nsze-33..nsze-1)!
            allowed = [(1, 33), (nsze - 33, nsze - 1)]
            bw = BoundedSP11Nvme(nv, s, allowed, protected)
            # Write backup first, then primary, then flush!
            bw.write_lbas(nsze - 33, new_b_ent)
            bw.write_lbas(nsze - 1, new_b_hdr)
            bw.write_lbas(2, new_p_ent)
            bw.write_lbas(1, new_p_hdr)
            bw.flush()
            # Read-back verify full GPT (read_gpt sorts partitions by first_lba, so look up by slot index)!
            decoded = nvme_m3.read_gpt(nv, nsze - 1)
            if len(decoded['partitions']) != len(plan['protected']) + 1:
                raise Refused(f'expected {len(plan["protected"])+1} partitions, got {len(decoded["partitions"])}')
            p4 = next((x for x in decoded['partitions'] if x['index'] == plan['new']['expected_index']), None)
            if p4 is None or (p4['guid'], p4['type'], p4['first_lba'], p4['last_lba']) != (
                str(part_guid), plan['new']['type'], plan['new']['first_lba'], plan['new']['last_lba']
            ):
                raise Refused(f'read-back GPT slot 4 mismatch: {p4}')
            out = {
                'action': 'add-gpt-entry',
                'partition_guid': str(part_guid),
                'slot': plan['new']['expected_index'],
                'first_lba': plan['new']['first_lba'],
                'last_lba': plan['new']['last_lba'],
                'bytes': plan['new']['bytes'],
                'eui64': rec['eui64'],
                'nsze': nsze,
                'protected': plan['protected'],
                'gpt_verified': True,
            }
            if args.out:
                Path(args.out).write_text(json.dumps(out, indent=2) + '\n')
            print(json.dumps(out, indent=2))
        finally:
            try:
                nv.delete_io_queues()
            finally:
                nv.shutdown(rec)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    return 0


def _stream_file_to_nvme(bw: BoundedSP11Nvme, start_lba: int, path: Path, region_bytes: int, label: str, skip_zero: bool = True) -> tuple[int, str]:
    """Stream a 4K-aligned image file to NVMe with progress, returning (file_bytes, sha256_hex)."""
    sz = path.stat().st_size
    if sz > region_bytes or sz % 4096 != 0:
        raise Refused(f'{label}: size {sz} invalid for region {region_bytes}')
    chunk_sz = 128 * 1024  # matches MDTS=5 (128 KiB)
    zero_blk = b'\x00' * chunk_sz
    h = hashlib.sha256()
    t0 = time.monotonic()
    written = 0
    skipped = 0
    with path.open('rb') as f:
        off = 0
        while off < sz:
            blk = f.read(min(chunk_sz, sz - off))
            if not blk:
                break
            h.update(blk)
            is_zero = skip_zero and (blk == zero_blk[:len(blk)])
            if is_zero and off >= (1 << 20):  # always write first 1 MiB (APFS superblock/nx_sb)
                skipped += len(blk)
            else:
                bw.write_lbas(start_lba + off // LBA_BYTES, blk)
                written += len(blk)
            off += len(blk)
            if off % (64 * MIB) == 0 or off == sz:
                dt = max(time.monotonic() - t0, 1e-3)
                print(f'  [{label}] {off // MIB}/{sz // MIB} MiB (written={written // MIB} MiB, skipped_zero={skipped // MIB} MiB, {off / MIB / dt:.1f} MiB/s)', flush=True)
    return sz, h.hexdigest()


def cmd_write_window(args: argparse.Namespace) -> int:
    if not args.write:
        raise Refused('write-window requires --write')
    import nvme_m3, q1n1proxy as qp, sp11gpu  # noqa: E402
    part_rec = json.loads(Path(args.partition).read_text())
    first_lba = part_rec['first_lba']
    last_lba = part_rec['last_lba']
    part_guid = uuid.UUID(part_rec['partition_guid'])
    protected = [(p['first_lba'], p['last_lba']) for p in part_rec['protected']]
    isc_path = Path(args.isc)
    con_path = Path(args.container)
    isc_region = args.isc_region_mib * MIB
    if isc_path.stat().st_size > isc_region:
        raise Refused(f'ISC {isc_path.stat().st_size} > isc_region {isc_region}')

    fd = os.open(LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o666)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        p = qp.connect(serial=qp.SP11_SERIAL)
        s = sp11gpu.SP11Session(p, allow_writes=True)
        nv, rec = _open_nvme(p, s, 0x9F0000000, nvme_m3.M3_LAYOUT)
        try:
            # Verify GPT entry #5 is still exact before writing a single sector!
            decoded = nvme_m3.read_gpt(nv, rec['nsze'] - 1)
            p4 = next((x for x in decoded['partitions'] if x['index'] == part_rec['slot']), None)
            if p4 is None or (p4['guid'], p4['first_lba'], p4['last_lba']) != (str(part_guid), first_lba, last_lba):
                raise Refused(f'GPT entry mismatch before write: {p4}')
            # Whitelist STRICTLY [first_lba, last_lba]!
            bw = BoundedSP11Nvme(nv, s, [(first_lba, last_lba)], protected)
            # 1. Write ISC at +1 MiB (skip_zero=True after first 1 MiB, since unallocated APFS tail is unused;
            #    Wait: for exact SHA-256 verification on first write we can skip_zero only if --fast-zero!)
            skip_z = bool(args.skip_zero)
            isc_sz, isc_sha = _stream_file_to_nvme(bw, first_lba + ISC_OFF // LBA_BYTES, isc_path, isc_region, 'ISC', skip_zero=skip_z)
            con_off = ISC_OFF + isc_region
            con_region = (last_lba - first_lba + 1) * LBA_BYTES - MIB - con_off
            con_sz, con_sha = _stream_file_to_nvme(bw, first_lba + con_off // LBA_BYTES, con_path, con_region, 'CONTAINER', skip_zero=skip_z)
            bw.flush()

            # Spot-verify first 64 KiB of ISC and CONTAINER on media!
            if nv.read(first_lba + ISC_OFF // LBA_BYTES, 128) != isc_path.read_bytes()[:65536]:
                raise Refused('ISC first 64 KiB readback mismatch')
            if nv.read(first_lba + con_off // LBA_BYTES, 128) != con_path.read_bytes()[:65536]:
                raise Refused('CONTAINER first 64 KiB readback mismatch')

            # 2. Write 4 KiB SNAPWIN1 header at +512 KiB LAST!
            manifest = {'isc_file': isc_path.name, 'isc_bytes': isc_sz, 'isc_sha256': isc_sha,
                        'container_file': con_path.name, 'container_bytes': con_sz, 'container_sha256': con_sha}
            m_sha = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
            hdr = build_snapwin_header(part_guid, first_lba, last_lba, isc_region, isc_sz, isc_sha, con_sz, con_sha, m_sha)
            bw.write_lbas(first_lba + HEADER_OFF // LBA_BYTES, hdr)
            bw.flush()
            if nv.read(first_lba + HEADER_OFF // LBA_BYTES, 8) != hdr:
                raise Refused('SNAPWIN1 header readback mismatch')

            out = {
                'action': 'write-window',
                'partition_guid': str(part_guid),
                'slot': part_rec['slot'],
                'first_lba': first_lba,
                'last_lba': last_lba,
                'bytes': (last_lba - first_lba + 1) * LBA_BYTES,
                'eui64': rec['eui64'],
                'nsze': rec['nsze'],
                'isc_offset': ISC_OFF,
                'isc_region': isc_region,
                'isc_bytes': isc_sz,
                'isc_sha256': isc_sha,
                'container_offset': con_off,
                'container_region': con_region,
                'container_bytes': con_sz,
                'container_sha256': con_sha,
                'protected': part_rec['protected'],
                'writes_lbas': bw.writes_lbas,
                'header_verified': True,
            }
            if args.out:
                Path(args.out).write_text(json.dumps(out, indent=2) + '\n')
            print(json.dumps(out, indent=2))
        finally:
            try:
                nv.delete_io_queues()
            finally:
                nv.shutdown(rec)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    return 0


def adopt_for_boot(p: Any, s: Any, win_rec: dict[str, Any], dma_pa: int, *, generation: int = 1, writable: bool = False) -> dict[str, Any]:
    """Leave SP11 Samsung NVMe queues running at `dma_pa` and return adopt metadata for nvmeh_sp11_adopt."""
    import nvme_m3  # noqa: E402
    nv, rec = _open_nvme(p, s, dma_pa, nvme_m3.ADOPT_LAYOUT)
    # Read-only verify SNAPWIN1 header at +512 KiB!
    first_lba, last_lba = win_rec['first_lba'], win_rec['last_lba']
    hdr = nv.read(first_lba + HEADER_OFF // LBA_BYTES, 8)
    if hdr[:8] != SNAPWIN_MAGIC or (zlib.crc32(hdr[:4092]) & 0xFFFFFFFF) != struct.unpack_from('<I', hdr, 4092)[0]:
        raise Refused('SNAPWIN1 header missing or CRC invalid on NVMe')
    # Leave controller & I/O queue 1 running for EL2 monitor nvmeh_sp11_adopt!
    return {
        'adopt': {
            'bar': hex(SP11_BAR0),
            'stride': nv.stride,
            'sid': hex(SP11_SID),
            'smmu': 'bypass',
            'dma_base': hex(dma_pa),
            'layout': nv.l.json(),
            'left_running': True,
            'lba_bytes': nv.lba_bytes,
            'nsze': nv.nsze,
            'eui64': rec['eui64'],
            'max_transfer': nv.max_transfer,
            'io': {'tail': nv.io.tail, 'head': nv.io.head, 'phase': nv.io.phase, 'next_cid': nv.io.next_cid},
            'window': {'first_lba': first_lba, 'last_lba': last_lba, 'partition_guid': win_rec['partition_guid']},
            'generation': generation,
            'writable': writable,
        },
        'stopped': None,
        'exit_code': 0,
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description='SP11 Samsung NVMe SNAPWIN1 provisioner & adopter')
    sub = ap.add_subparsers(dest='command', required=True)

    p_gpt = sub.add_parser('add-gpt-entry', help='add GPT entry #5 from validated plan.json')
    p_gpt.add_argument('--plan', required=True)
    p_gpt.add_argument('--partition-guid', default='')
    p_gpt.add_argument('--write', action='store_true')
    p_gpt.add_argument('--out', default='')

    p_win = sub.add_parser('write-window', help='write ISC + APFS container + SNAPWIN1 header into GPT entry #5')
    p_win.add_argument('--partition', required=True)
    p_win.add_argument('--isc', required=True)
    p_win.add_argument('--container', required=True)
    p_win.add_argument('--isc-region-mib', type=int, default=1025)
    p_win.add_argument('--skip-zero', action='store_true')
    p_win.add_argument('--write', action='store_true')
    p_win.add_argument('--out', default='')
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == 'add-gpt-entry':
        return cmd_add_gpt_entry(args)
    if args.command == 'write-window':
        return cmd_write_window(args)
    raise Refused(f'unknown command {args.command}')


if __name__ == '__main__':
    raise SystemExit(main())
