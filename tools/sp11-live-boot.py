#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Live USB-C macOS 27 + Adreno X1-85 boot & kernel msgbuf inspector for Surface Pro 11.

Boots stock macOS 27 (26A428) + kmutil-linked AuxKC + live Adreno X1-85 GPU over
Q1N1-CDC.EFI (USB-C CDC-ACM) using probes/sp11-live-call.c, skipping the 1.86 GiB
BaseSystem APFS upload automatically when already resident in SP11 RAM.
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
Q1N1 = Path(os.environ.get('Q1N1_SP11_TREE', '/Users/saeed/Dev/q1n1-worktrees/sa3eedo12-sp11-boot'))
sys.path.insert(0, str(Q1N1 / 'tools'))
sys.path.insert(0, str(ROOT / 'probes'))
sys.path.insert(0, str(ROOT / 'tools'))

import q1n1proxy as qp        # noqa: E402
import sp11gpu                # noqa: E402
import xnuboot as xb          # noqa: E402
import adreno                 # noqa: E402
import devicemodel            # noqa: E402
import guestprofile_m1 as gm1 # noqa: E402
import sp11_stick_bundle_chunks as ch  # noqa: E402

# Verified Boot 42 EfiConventionalMemory layout (0x880000000..0x1000000000):
GUEST_BASE = 0x880000000
GUEST_SIZE = 0x180000000       # 6 GiB guest DRAM
RESERVE_SIZE = 0x19000000      # 400 MiB bootstrap reserve -> 0xa19000000
WORK_BASE = 0xa19000000
WORK_SIZE = 0x0f000000         # 240 MiB monitor resident work -> 0xa28000000
SCRATCH_BASE = 0xa29000000     # 0xa29000000: out (64K) + stack (64K) + cfg (4K)
GPU_ARENA_BASE = 0xa30000000   # 0xa30000000..0xa31000000 (16 MiB, disjoint!)

LIVE_CFG_MAGIC = 0x4556494C31315053  # "SP11LIVE"
PAYLOAD_ABI_MAGIC = 0x31594150314E3151  # "Q1N1PAY1"
LAUNCH_EXT_MAGIC = 0x3148434C31315053   # "SP11LCH1"
BOOTINFO_BASE_BYTES = 68 * 8

EVENTS = {
    1: 'monitor call', 2: 'stage-2 fault', 3: 'XNU exception', 4: 'sysreg',
    5: 'other', 6: 'watchdog: guest still running', 9: 'XNU fatal',
    12: 'SError', 13: 'IRQ/FIQ', 16: 'device access no model',
    24: 'kernel ERET', 35: 'guest AIC IRQ', 38: 'CPU monitor contract',
    40: 'user ERET', 41: 'first EL0 insn', 45: 'AuxKC leaf EL1 RX',
    46: 'trapped Adreno block', 47: 'Adreno SMMU fault/refusal',
    48: 'guest HVC to TZ', 49: 'monitor Adreno test fence',
    50: 'virtual ANS2 refusal', 51: 'guest Adreno IB',
    52: 'early stop deadline', 53: 'early stop request',
    58: 'Adreno GPU recovery', 59: 'Adreno IO-coherency self-test',
}


def find_launch_ext(p: qp.Proxy) -> tuple[int, dict]:
    info = p.bootinfo()
    ext_pa = info['bootinfo_addr'] + BOOTINFO_BASE_BYTES
    magic, ver, fn_pa, state_pa = struct.unpack('<4Q', p.readmem(ext_pa, 32))
    if magic != LAUNCH_EXT_MAGIC or ver != 1:
        raise RuntimeError(f'Q1N1-CDC launch extension missing (magic={magic:#x})')
    return fn_pa, info


def verify_conv_mem(p: qp.Proxy, info: dict, ranges: list[tuple[int, int]]) -> None:
    mm_pa, mm_sz, ds = info['memory_map'], info['memory_map_size'], info['memory_map_stride']
    raw = p.readmem(mm_pa, mm_sz)
    conv = []
    for off in range(0, mm_sz, ds):
        typ, _pad, phys, _virt, pages, _attr = struct.unpack_from('<IIQQQQ', raw, off)
        if typ == 7:
            conv.append((phys, phys + pages * 4096))
    for lo, hi in ranges:
        if not any(a <= lo and hi <= b for a, b in conv):
            raise RuntimeError(f'range {lo:#x}..{hi:#x} not inside EfiConventionalMemory')


def run_cached(p: qp.Proxy, pa: int, data) -> bool:
    sz = len(data)
    if sz < 16384:
        return False
    for off in (0, (sz // 3) & ~4095, (2 * sz // 3) & ~4095, (sz - 4096) & ~4095):
        want = bytes(data.read_at(off, 4096)) if hasattr(data, 'read_at') else bytes(memoryview(data).cast('B')[off:off + 4096])
        if p.readmem(pa + off, 4096) != want:
            return False
    return True


def stream_file(p: qp.Proxy, pa: int, path: Path, chunk_size: int = 1 << 20) -> None:
    sz = path.stat().st_size
    t0 = time.monotonic()
    sent = 0
    with path.open('rb') as f:
        while sent < sz:
            blk = f.read(chunk_size)
            if not blk:
                break
            p.writemem(pa + sent, blk)
            sent += len(blk)
            if sent % (64 << 20) == 0 or sent == sz:
                dt = max(time.monotonic() - t0, 1e-3)
                print(f'  ramdisk {sent >> 20}/{sz >> 20} MiB ({sent / (1 << 20) / dt:.1f} MiB/s)', flush=True)


def upload_bytes(p: qp.Proxy, pa: int, data: bytes | memoryview) -> None:
    mv = memoryview(data).cast('B')
    step = 1 << 20
    for off in range(0, len(mv), step):
        p.writemem(pa + off, bytes(mv[off:off + step]))


def walk_ttbr1(p: qp.Proxy, root_pa: int, va: int) -> int | None:
    l1 = (va >> 36) & 0x7FF
    e1 = struct.unpack('<Q', p.readmem(root_pa + 8 * l1, 8))[0]
    if (e1 & 3) != 3:
        return None
    l2_pa = e1 & 0x0000FFFFFFFFC000
    l2 = (va >> 25) & 0x7FF
    e2 = struct.unpack('<Q', p.readmem(l2_pa + 8 * l2, 8))[0]
    if (e2 & 3) == 1:
        return (e2 & 0x0000FFFFFFE00000) | (va & 0x1FFFFFF)
    if (e2 & 3) != 3:
        return None
    l3_pa = e2 & 0x0000FFFFFFFFC000
    l3 = (va >> 14) & 0x7FF
    e3 = struct.unpack('<Q', p.readmem(l3_pa + 8 * l3, 8))[0]
    if (e3 & 3) != 3:
        return None
    return (e3 & 0x0000FFFFFFFFC000) | (va & 0x3FFF)


def read_guest_va(p: qp.Proxy, root_pa: int, va: int, size: int) -> bytes:
    out = bytearray()
    cur = va
    rem = size
    while rem > 0:
        pa = walk_ttbr1(p, root_pa, cur)
        if pa is None:
            raise RuntimeError(f'unmapped guest VA {cur:#x}')
        n = min(rem, 0x4000 - (cur & 0x3FFF))
        out += p.readmem(pa, n)
        cur += n
        rem -= n
    return bytes(out)


def dump_msgbuf_and_kexts(p: qp.Proxy, root_pa: int, out_txt: Path) -> None:
    import importlib.util
    spec = importlib.util.spec_from_file_location('kcsym', ROOT / 'tools/kc-symbolicate.py')
    kcsym = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kcsym)
    sym = kcsym.Symbolicator()
    def translate(kdk_va: int) -> int:
        for name, (k0, sz) in sym.kdk_segs.items():
            if k0 <= kdk_va < k0 + sz:
                return sym.kc_segs[name][0] + (kdk_va - k0)
        raise RuntimeError(f'cannot translate {kdk_va:#x}')

    # Fast nm lookup for our 3 symbols in one call
    import subprocess
    nm_out = subprocess.check_output(
        ['nm', '/Library/Developer/KDKs/KDK_27.0_26A428.kdk/System/Library/Kernels/kernel.release.t8140.dSYM/Contents/Resources/DWARF/kernel.release.t8140'],
        text=True,
    )
    want = {'_msgbuf': None, '_msgbufp': None, '_gLoadedKextSummaries': None}
    for row in nm_out.splitlines():
        parts = row.split()
        if len(parts) >= 3 and parts[2] in want:
            want[parts[2]] = int(parts[0], 16)

    mbp_va = struct.unpack('<Q', read_guest_va(p, root_pa, translate(want['_msgbufp']), 8))[0]
    hdr = read_guest_va(p, root_pa, mbp_va, 32)
    magic, size, bufx, bufr, buf_va = struct.unpack('<IIIIQ', hdr[:24])
    print(f'MSGBUF: hdr_va={mbp_va:#x} magic={magic:#x} size={size} bufx={bufx} bufr={bufr} buf_va={buf_va:#x}')
    if magic == 0x63061 and 0 < size <= (4 << 20):
        raw = read_guest_va(p, root_pa, buf_va, size)
        ordered = raw[bufx:] + raw[:bufx]
        text = ordered.replace(b'\x00', b'').decode('utf-8', 'replace')
        out_txt.write_text(text)
        print(f'Saved {len(text)} chars of ordered msgbuf -> {out_txt}')
        interesting = [
            ln for ln in text.splitlines()
            if any(k in ln for k in ('Adreno', 'adreno', 'IOGPU', 'IOMFB', 'IOMobile', 'SNAP', 'AuxKC', 'KextLog', 'panic', 'Panic', 'disp0', 'PE_Video', 'Framebuffer'))
        ]
        print(f'--- Interesting msgbuf lines ({len(interesting)}) ---')
        for ln in interesting[:80]:
            print('  ' + ln)

    # Also list loaded kexts containing Snap/Adreno
    ks_ptr = struct.unpack('<Q', read_guest_va(p, root_pa, translate(want['_gLoadedKextSummaries']), 8))[0]
    if ks_ptr:
        k_hdr = read_guest_va(p, root_pa, ks_ptr, 16)
        ver, entry_sz, num = struct.unpack('<III', k_hdr[:12])
        print(f'Loaded kexts: version={ver} entry_size={entry_sz} count={num}')
        if 0 < num < 512 and 64 <= entry_sz <= 512:
            tbl = read_guest_va(p, root_pa, ks_ptr + 16, num * entry_sz)
            for i in range(num):
                ent = tbl[i * entry_sz:(i + 1) * entry_sz]
                name = ent[:64].split(b'\x00', 1)[0].decode('ascii', 'ignore')
                if any(k in name for k in ('snapintosh', 'Adreno', 'IOGPU', 'IOMobile')):
                    addr = struct.unpack_from('<Q', ent, 80)[0]
                    print(f'  KEXT[{i:3d}]: {name} @ {addr:#x}')


def main() -> int:
    ap = argparse.ArgumentParser(description='Live USB-C SP11 macOS + Adreno X1-85 launcher')
    ap.add_argument('--profile', default='j700ap-26A428-m1-quiet-rtc-acm-sep-xars-adreno-sp11')
    ap.add_argument('--auxkc', default=str(ROOT / 'build/auxkc-adreno-sp11/aux-adreno.kc'))
    ap.add_argument('--monitor', default=str(ROOT / 'build/sp11-adreno-mon/xnuboot.bin'))
    ap.add_argument('--trampoline', default=str(ROOT / 'build/sp11-live-call/sp11-live-call.bin'))
    ap.add_argument('--isc', default='/Users/saeed/Dev/wt-hk/build/r14/isc-three-role.apfs', help='ISC APFS image (xART/Preboot)')
    ap.add_argument('--metal-oled', action='store_true', help='enable Metal-on-OLED mode: CSR_ALLOW_UNRESTRICTED_FS, augmented trustcache, sp11-metal-isc.apfs, -s auto-script')
    ap.add_argument('--trust-additions', default='', help='JSON list of trustcache additions (cdhash/category/flags)')
    ap.add_argument('--no-cache', action='store_true', help='force full RAMDisk+ISC upload instead of spot-check cache')
    ap.add_argument('--watchdog', type=int, default=90, help='guest time box in seconds')
    ap.add_argument('--extra-boot-args', default='', help='extra words appended to boot-args')
    ap.add_argument('--no-gpu', action='store_true', help='skip sp11gpu.py up (for non-Adreno profiles)')
    ap.add_argument('--keep-gpu', action='store_true', help='do not quiesce GPU after monitor returns')
    ap.add_argument('--msgbuf-out', default='/tmp/sp11-live-msgbuf.txt')
    ap.add_argument('--adopt-out', default=str(ROOT / 'build/sp11-live-adopt.json'))
    args = ap.parse_args()

    # Coordinate exclusive USB-C proxy ownership with tools/sp11-keepalive.py.
    lock_fd = os.open('/tmp/sp11-q1n1-usb.lock', os.O_CREAT | os.O_RDWR, 0o666)
    fcntl.flock(lock_fd, fcntl.LOCK_EX)

    p = qp.connect(serial=qp.SP11_SERIAL)
    info = p.bootinfo()
    fb_pitch = info.get('fb_stride', info['fb_width']) * 4
    print(f'Connected SP11-Q1N1-EL2: EL={info["current_el"]} fb={info["fb_base"]:#x} ({info["fb_width"]}x{info["fb_height"]} pitch={fb_pitch}) stage={info["stage_base"]:#x}')
    verify_conv_mem(p, info, [
        (GUEST_BASE, WORK_BASE + WORK_SIZE),
        (SCRATCH_BASE, SCRATCH_BASE + 0x100000),
        (GPU_ARENA_BASE, GPU_ARENA_BASE + (16 << 20)),
    ])

    adopt_rec = None
    if not args.no_gpu:
        print('=== Step 1: Bringing Adreno X1-85 live (arena 0xa30000000, 16 MiB) ===', flush=True)
        sess = sp11gpu.SP11Session(p, allow_writes=True)
        up_ns = argparse.Namespace(
            fw_dir=str(ROOT / 'downloads/firmware'),
            adopt=args.adopt_out,
            arena=hex(GPU_ARENA_BASE),
            max_temp=75.0,
        )
        up_out: dict = {}
        sp11gpu.cmd_up(sess, up_out, up_ns)
        # Clear any sticky UEFI SMMU SGFSR / CB0 FSR before monitor adoption
        sess.wr32(sp11gpu.SMMU_SGFSR, 0xFFFFFFFF)
        sess.wr32(sp11gpu.SMMU_CB_BASE + sp11gpu.SMMU_CB_FSR, 0xFFFFFFFF)
        print(f'GPU LIVE: chip_id={up_out["chip_id"]} gx={up_out["gx_status"]} secvid={up_out["secvid"]} fence={up_out["fence"]} cb0={up_out["cb0_ttbr0"]}', flush=True)
        adopt_rec = json.loads(Path(args.adopt_out).read_text())

    try:
        print('=== Step 2: Building guest image via probes/xnuboot.py ===', flush=True)
        if args.profile == 'j700ap-26A428-m1-quiet-rtc-acm-sep-xars-adreno-sp11':
            from dataclasses import replace
            # Start from the Boot 42 proven SP11 M1 profile (+ dcp/dcpext withdrawn for AdrenoDisplay)
            # and attach AuxKC + Adreno X1-85 GPU (guest owns ring: ring_test=False, self_irq=False)
            # + AdrenoDisplay 2880x1920!
            xb.configure_guest('j700ap-26A428-xars-uniform-auxkc-installed-adreno-metal-display-sks-quiet-sp11')
            adreno_spec = xb.GUEST_PROFILE.adreno
            sets = tuple(gm1.XARS_MENU['j700ap-26A428-m1-quiet-rtc-acm-sep-xars']) + ('dcpext', 'dcp')
            m1_base = gm1.compose('j700ap-26A428-m1-quiet-rtc-acm-sep-xars-nodcp', sets, rtc=True, acm=True, sep=True, xars=True)
            import guestprofile as gp
            xb.GUEST_PROFILE = replace(
                gm1.bind_auxkc(m1_base),
                name=args.profile,
                adreno=adreno_spec,
                sip_lp_sip0=(1 << 1) if args.metal_oled else m1_base.sip_lp_sip0,
                trust_cache=gp.AugmentedTrustCacheSpec(m1_base.trust_cache) if args.metal_oled else m1_base.trust_cache,
            )
        else:
            xb.configure_guest(args.profile)
        xb.configure_txm_arena()
        xb.configure_adreno_va_wide(False)
        xb.HOST_TIMEBASE_HZ = 19_200_000
        xb.place(GUEST_BASE, span=GUEST_SIZE + RESERVE_SIZE, guest_span=GUEST_SIZE)
        xb.FRAMEBUFFER = (info['fb_base'], info['fb_width'], info['fb_height'], fb_pitch, 32)
        if adopt_rec is not None:
            adreno.validate_adoption(adopt_rec, False, chip_id=xb.GUEST_PROFILE.adreno.chip_id)
            xb.ADRENO_RECORD = adopt_rec

        old_cmd = xb.BOOT_CMDLINE
        # serial=3 enables BOTH dockchannel-uart (required for -s RX auto-script!) and framebuffer console
        xb.BOOT_CMDLINE = old_cmd if args.metal_oled else old_cmd.replace('serial=3', 'serial=2')
        if args.metal_oled:
            xb.BOOT_CMDLINE += ' -s'
        if args.extra_boot_args:
            xb.BOOT_CMDLINE += ' ' + args.extra_boot_args.strip()
        isc_path = str(ROOT / 'build/sp11-metal-isc.apfs') if args.metal_oled else args.isc
        ta_path = args.trust_additions or (
            '/Users/saeed/Dev/wt-sp11-sam-metal/build/sp11-metal-oled-probe/trust-additions.json' if args.metal_oled else ''
        )
        trust_add = ta_path if ta_path else None
        os.environ['SNAP_NATIVE_CALLS'] = '1'
        os.environ['SNAP_SPTM_HVC_CALLS'] = '0'
        os.environ['SNAP_SEED'] = 'sp11-live-boot43'
        try:
            built = xb.build(
                str(ROOT / 'downloads/extracted/j700ap/kernelcache.release.mac17p'),
                auxkc=args.auxkc,
                ramdisk=str(ROOT / 'downloads/extracted/j700ap/basesystem-26A428.apfs'),
                root_hash=str(ROOT / 'downloads/extracted/j700ap/basesystem-26A428.root-hash'),
                ramdisk_mode='iokit',
                isc_image=isc_path if isc_path and Path(isc_path).is_file() else None,
                trust_additions=trust_add,
            )
        finally:
            xb.BOOT_CMDLINE = old_cmd
            for k in ('SNAP_NATIVE_CALLS', 'SNAP_SPTM_HVC_CALLS', 'SNAP_SEED'):
                os.environ.pop(k, None)

        built['watchdog'] = args.watchdog
        built['let_panic'] = True
        if any(m.kind == devicemodel.SPMI_PMU_RTC_V1 for m in built.get('device_models', ())):
            built['device_models'] = devicemodel.seed_rtc_models(built['device_models'], int(time.time() * 1_000_000))
        built['chunks'][xb.PARAMS_PA] = xb.params_blob(built)
        lay = ch.layout_of(xb)
        writes = ch.gather(built, lay)
        runs = ch.flatten(writes)
        rd_range = built.get('ramdisk_range')
        ttbr1_root = xb.TABLE_PA
        print(f'Guest built: {len(runs)} runs, PARAMS={xb.PARAMS_PA:#x}, TTBR1={ttbr1_root:#x}, ramdisk={rd_range}', flush=True)

        print('=== Step 3: Uploading guest chunks & monitor over USB-C ===', flush=True)
        t_up = time.monotonic()
        step = 1 << 20
        for start, kind, data in runs:
            sz = len(data)
            if not args.no_cache and sz >= (256 << 20) and run_cached(p, start, data):
                print(f'  RAMDISK+ISC CACHE HIT at {start:#x} ({sz >> 20} MiB skipped!)', flush=True)
                continue
            off = 0
            while off < sz:
                pa = start + off
                n = min(step, sz - off)
                if hasattr(data, 'read_at'):
                    blk = bytes(data.read_at(off, n))
                else:
                    blk = bytes(memoryview(data).cast('B')[off:off + n])
                # Skip all-zero 1 MiB blocks inside the 1 GiB mostly-empty ISC disk image after zeroing? No, stream cleanly!
                p.writemem(pa, blk)
                off += n
                if sz >= (64 << 20) and (off % (128 << 20) == 0 or off == sz):
                    dt = max(time.monotonic() - t_up, 1e-3)
                    print(f'  upload {pa:#x}: {off >> 20}/{sz >> 20} MiB ({off / (1 << 20) / dt:.1f} MiB/s)', flush=True)
        print(f'Guest upload done in {time.monotonic() - t_up:.1f} s', flush=True)

        # Zero monitor report (64K) and upload monitor + trampoline into executable stage_base
        out_pa = SCRATCH_BASE
        stack_top = SCRATCH_BASE + 0x20000
        cfg_pa = SCRATCH_BASE + 0x20000
        tramp_pa = info['stage_base']
        mon_pa = info['stage_base'] + 0x10000

        tramp_blob = Path(args.trampoline).read_bytes()
        mon_blob = Path(args.monitor).read_bytes()
        p.writemem(out_pa, b'\x00' * 0x10000)
        upload_bytes(p, tramp_pa, tramp_blob)
        upload_bytes(p, mon_pa, mon_blob)
        p.request(0x308, tramp_pa, len(tramp_blob))
        p.request(0x309, tramp_pa, len(tramp_blob))
        p.request(0x308, mon_pa, len(mon_blob))
        p.request(0x309, mon_pa, len(mon_blob))
        p.request(0x300)  # P_IC_IALLUIS: mandatory before P_CALL to newly uploaded code!

        # 1 ms pre-flight proof that trampoline is I-cache coherent and returns cleanly
        probe_ret = p.call(tramp_pa, 0, timeout=5)
        if probe_ret != 0x1002:
            raise RuntimeError(f'trampoline pre-flight failed: got {probe_ret:#x}, expected 0x1002')
        print('Trampoline pre-flight PASS (0x1002)!', flush=True)

        cfg_bytes = struct.pack(
            '<16Q',
            LIVE_CFG_MAGIC, mon_pa, out_pa, WORK_BASE, WORK_SIZE, xb.PARAMS_PA,
            stack_top, 0x17000000, 0x17090000,
            0, 0, 0, 0, 0, 0, 0,
        )
        p.writemem(cfg_pa, cfg_bytes)
        p.request(0x308, cfg_pa, len(cfg_bytes))

        print(f'=== Step 4: Launching macOS 27 + Adreno X1-85 (watchdog={args.watchdog}s) ===', flush=True)
        t_run = time.monotonic()
        call_ret = p.call(tramp_pa, cfg_pa, timeout=args.watchdog + 60)
        dt_run = time.monotonic() - t_run
        print(f'Returned cleanly to Q1N1-CDC in {dt_run:.1f} s! launch_ret={call_ret:#x}', flush=True)

        p.request(0x30A, cfg_pa, 128)
        cfg_out = struct.unpack('<16Q', p.readmem(cfg_pa, 128))
        mon_ret, t0, t1, status, entered = cfg_out[9], cfg_out[10], cfg_out[11], cfg_out[12], cfg_out[13]
        print(f'Monitor: ret={mon_ret:#x} status={status:#x} entered={entered:#x} elapsed={(t1 - t0) / 19.2e6:.2f}s')

        p.request(0x30A, out_pa, 0x10000)
        rep = p.readmem(out_pa, 0x10000)
        hdr = struct.unpack_from('<16Q', rep, 0)
        print(f'Report head: w0={hdr[0]:#x} w1={hdr[1]:#x} w2={hdr[2]:#x} w3={hdr[3]:#x} w4={hdr[4]:#x} w5={hdr[5]:#x} w6={hdr[6]:#x} w7={hdr[7]:#x}')
        # Decode events (LOG_OFFSET = 80, EVENT_MAX = 512, EVENT_WORDS = 6)
        log_off = 16 + 8 * 8
        counts: dict[int, int] = {}
        adreno_events = []
        for i in range(512):
            ev = struct.unpack_from('<6Q', rep, log_off + i * 48)
            kind = ev[0]
            if not kind:
                continue
            counts[kind] = counts.get(kind, 0) + 1
            if kind in (45, 46, 47, 48, 49, 51, 58, 59, 9, 12):
                adreno_events.append((i, kind, ev[1:]))
        print('Event summary:', {EVENTS.get(k, str(k)): v for k, v in sorted(counts.items())})
        if adreno_events:
            print(f'--- GPU / AuxKC / notable events ({len(adreno_events)}) ---')
            for i, kind, vals in adreno_events[:40]:
                print(f'  [{i:3d}] {EVENTS.get(kind, str(kind))}: {[hex(x) for x in vals]}')

        # Monitor console (CONSOLE_OFFSET = log_off + 512*48)
        con_off = log_off + 512 * 48
        con = rep[con_off:con_off + 1024].split(b'\x00', 1)[0].decode('utf-8', 'replace')
        if con.strip():
            print('--- Monitor console ---')
            print(con.strip())

        print('=== Step 5: Dumping live macOS kernel msgbuf & loaded kexts ===', flush=True)
        dump_msgbuf_and_kexts(p, ttbr1_root, Path(args.msgbuf_out))
    finally:
        if not args.no_gpu and not args.keep_gpu:
            print('=== Step 6: Pre-quiesce GPU state & clean quiesce ===', flush=True)
            try:
                sess = sp11gpu.SP11Session(p, allow_writes=True)
                if sess.rd32(sp11gpu.GPU_CC_CX_GDS_HW_CTRL) & sp11gpu.GDSC_PWR_ON:
                    if (sess.rd32(sp11gpu.GMU_SPTPRAC_PWR_CLK_STATUS) & 3) == 0:
                        rbbm_st = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0210)
                        rbbm_int = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0201)
                        cp_rptr = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0806)
                        cp_wptr = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0807)
                        cp_ib1_lo = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0928)
                        cp_ib1_hi = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0929)
                        cp_ib1_rem = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x092a)
                        cp_st1 = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0825)
                        cp_hwf = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0821)
                        cp_int = sess.rd32(sp11gpu.GPU_BASE + 4 * 0x0823)
                        cb0_fsr = sess.rd32(sp11gpu.SMMU_CB_BASE + sp11gpu.SMMU_CB_FSR)
                        cb0_far = sess.rd32(sp11gpu.SMMU_CB_BASE + 0x60) | (sess.rd32(sp11gpu.SMMU_CB_BASE + 0x64) << 32)
                        print(f'GPU REGS: RBBM_STATUS={rbbm_st:#010x} RBBM_INT={rbbm_int:#x} RPTR={cp_rptr} WPTR={cp_wptr} '
                              f'IB1={(cp_ib1_lo|(cp_ib1_hi<<32)):#x} REM={cp_ib1_rem} CP_ST1={cp_st1:#x} '
                              f'CP_HWF={cp_hwf:#x} CP_INT={cp_int:#x} CB0_FSR={cb0_fsr:#x} CB0_FAR={cb0_far:#x}', flush=True)
                        # Clear RBBM_GBIF_HALT written by monitor adreno_quiesce() so PREPARE_SLUMBER succeeds
                        sess.wr32(sp11gpu.RBBM_GBIF_HALT, 0)
                q_out: dict = {}
                sp11gpu.cmd_quiesce(sess, q_out, argparse.Namespace(arena=hex(GPU_ARENA_BASE)))
                print(f'Quiesced: cx_gdscr={q_out.get("cx_gdscr_after")} steps={q_out.get("steps")}')
            except Exception as exc:
                print(f'Quiesce warning: {exc}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
