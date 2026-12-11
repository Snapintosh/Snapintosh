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
Q1N1 = Path(os.environ.get('Q1N1_SP11_TREE', str(ROOT.parent / 'q1n1')))
sys.path.insert(0, str(Q1N1 / 'tools'))
sys.path.insert(0, str(ROOT / 'probes'))
sys.path.insert(0, str(ROOT / 'tools'))

import q1n1proxy as qp        # noqa: E402
import sp11_cpucp_preflight as cpucp_preflight
import sp11gpu                # noqa: E402
import xnuboot as xb          # noqa: E402
import adreno                 # noqa: E402
import displaytiming          # noqa: E402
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


def empty_syscfg_v2_blob() -> bytes:
    """Return a minimal 24-byte empty Apple SysCfg v2 header ('SCfg' LE, 0 entries).

    libMobileGestalt reads IODeviceTree:/chosen/syscfg-v2-data first; when absent it blocks every
    AppKit launch for 5.0 s waiting on AppleDiagnosticDataAccessReadOnly.
    """
    return struct.pack('<6I', 0x53436667, 24, 24, 0x00020000, 0, 0)


def capture_panel(p: qp.Proxy, info: dict, output: Path) -> dict[str, int | str]:
    from PIL import Image

    width = info['fb_width']
    height = info['fb_height']
    stride_pixels = info.get('fb_stride', width)
    pixel_format = info.get('fb_format', 0)
    if pixel_format not in (0, 1):
        raise RuntimeError(f'unsupported framebuffer format {pixel_format}')
    if width <= 0 or height <= 0 or stride_pixels < width:
        raise RuntimeError(
            f'invalid framebuffer geometry {width}x{height}, stride={stride_pixels}'
        )
    stride = stride_pixels * 4
    size = stride * height
    chunks = []
    for offset in range(0, size, 65536):
        count = min(65536, size - offset)
        data = p.readmem(info['fb_base'] + offset, count)
        if len(data) != count:
            raise RuntimeError(f'short framebuffer read at {offset:#x}: {len(data)}')
        chunks.append(data)
    pixels = b''.join(chunks)
    image = Image.frombytes(
        'RGB',
        (width, height),
        pixels,
        'raw',
        'RGBX' if pixel_format == 0 else 'BGRX',
        stride,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)
    return {
        'path': str(output.resolve()),
        'width': width,
        'height': height,
        'stride': stride,
        'bytes': size,
    }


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
    if sz < (512 << 20):
        return False
    # Check read-only BaseSystem APFS payload pages inside partition 1 (past the 6 MiB SEP preload
    # which AppleSEPManager frees on boot, and before the 1 GiB writable ISC partition).
    offsets = [0x10000000, 0x20000000, 0x30000000, 0x40000000]
    for off in offsets:
        if off + 4096 > sz:
            continue
        want = bytes(data.read_at(off, 4096)) if hasattr(data, 'read_at') else bytes(memoryview(data).cast('B')[off:off + 4096])
        got = p.readmem(pa + off, 4096)
        if got != want:
            print(f'  cache miss at off={off:#x} (pa={pa+off:#x})', flush=True)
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


def dump_msgbuf_and_kexts(p: qp.Proxy, root_pa: int, out_txt: Path, *, t6041: bool = False) -> None:
    if t6041:
        import t6041_12c
        mbp_addr = t6041_12c.J616C_MSGBUFP_VA
        kext_addr = t6041_12c.J616C_KEXT_SUMMARIES_VA
    else:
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
        mbp_addr = translate(want['_msgbufp'])
        kext_addr = translate(want['_gLoadedKextSummaries'])

    mbp_va = struct.unpack('<Q', read_guest_va(p, root_pa, mbp_addr, 8))[0]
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
            if any(k in ln for k in ('Adreno', 'adreno', 'IOGPU', 'IOMFB', 'IOMobile', 'SNAP', 'AuxKC', 'KextLog', 'panic', 'Panic', 'disp0', 'PE_Video', 'Framebuffer', 'QCC2072', 'WCN7850', 'IO80211', 'airport', 'Skywalk', 'en0', 'SnapSAMHID'))
        ]
        print(f'--- Interesting msgbuf lines ({len(interesting)}) ---')
        for ln in interesting[:80]:
            print('  ' + ln)

    # Also list loaded kexts containing Snap/Adreno
    ks_ptr = struct.unpack('<Q', read_guest_va(p, root_pa, kext_addr, 8))[0]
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
    ap.add_argument('--isc', default=str(ROOT / 'build/isc-three-role.apfs'), help='ISC APFS image (xART/Preboot)')
    ap.add_argument('--metal-oled', action='store_true', help='enable Metal-on-OLED mode: CSR_ALLOW_UNRESTRICTED_FS, augmented trustcache, sp11-metal-isc.apfs, -s auto-script')
    ap.add_argument('--nvme-window', default='', help='path to sp11-nvme-provision.py window.json; boots from internal SP11 NVMe via virtual ANS2 instead of RAMDisk')
    ap.add_argument('--nvme-installed', action='store_true', help='boot full installed macOS 27 (os-26A428.trustcache + system-26A428.root-hash + sealed SystemVolume) from --nvme-window')
    ap.add_argument('--txm-native-image', default='', help='path to SP11-relocated txm-native Image4 helper binary (loaded at 0xccc00000 for Cryptex1 trustcache authentication)')
    ap.add_argument('--txm-reduced-security', action='store_true', help='set /chosen/asmb/lp-smb0=1 (Reduced Security) so TXM verifies Cryptex1 under Cryptex1|SplatGlobal')
    ap.add_argument('--wdt-no-pmu', action='store_true', help='set /arm-io/wdt/no-pmu=1 so AppleARMWatchdogTimer skips waitForService(IOPMU) and registers IOWatchdog immediately')
    ap.add_argument('--wdt-no-allcpu-wait', action='store_true', help='1-core SP11 opt-in: skip AppleARMWatchdogTimer::start waitForMatchingService(IOAllCPUInitialized) so IOWatchdog registers without SMP')
    ap.add_argument('--hide-amx', action='store_true', help='set SNAP_HIDE_AMX=1 so XNU hides Apple AMX capability bits from EL0 userspace')
    ap.add_argument('--nvme-attach-only', action='store_true', help='attach --nvme-window as secondary ANS2 disk while still booting root from RAMDisk')
    ap.add_argument('--nvme-root-uuid', default='', help='override APFS root volume UUID when booting --nvme-window')
    ap.add_argument('--nvme-vg-uuid', default='', help='override APFS volume group UUID when booting --nvme-installed')
    ap.add_argument('--nvme-root-snapshot', default='', help='override APFS root-snapshot-name when booting --nvme-window')
    ap.add_argument('--nvme-unsealed', action='store_true', help='omit system-volume-auth-blob so apfs.kext uses volume root-to-snapshot or /chosen/root-snapshot-name with ARV disabled')
    ap.add_argument('--nvme-writable', action='store_true', help='enable read/write inside GPT entry #5 (strictly clamped by nvmeh_sp11_adopt)')
    ap.add_argument('--sam-input', action='store_true', help='enable SP11 Type Cover SAM UART2 (0x00B88000, 64 MHz / 4 Mbaud) passthrough for SnapSAMHID.kext')
    ap.add_argument('--smp-cores', type=int, default=0, help='enable real SP11 PSCI SMP with N physical Oryon v1 cores (2..12; 0 = single-core default)')
    ap.add_argument('--t6041-12c', action='store_true', help='boot opt-in 12-core T6041 (J616cAP / mac16j) kernelcache + 3x4 DT for 12 Oryon v1 cores')
    ap.add_argument('--guest-ram-gb', type=int, default=6, help='guest DRAM size in GiB (6..27; default 6)')
    ap.add_argument('--user-4k', action='store_true', help='patch XNU for 4 KiB user pmaps (pairs with SNAP_USER_HW_WALK=1 monitor)')
    ap.add_argument('--sysreg-zero', action='store_true', help='patch redundant zeroed kernel sysreg traps')
    ap.add_argument('--refmod-skip', action='store_true', help='patch NOFLUSH reference-clear SPTM calls to NOP')
    ap.add_argument('--park-table', default='0xfd0000400', help='Cluster-1 EL2 WFE park table PA (default 0xfd0000400)')
    ap.add_argument('--trust-additions', default='', help='JSON list of trustcache additions (cdhash/category/flags)')
    ap.add_argument('--dt-syscfg-empty', action='store_true',
                    help='publish an empty 24-byte SCfg header at DT /chosen/syscfg-v2-data so libMobileGestalt does not stall 5s waiting for AppleDiagnosticDataAccessReadOnly')
    ap.add_argument('--no-cache', action='store_true', help='force full RAMDisk+ISC upload instead of spot-check cache')
    ap.add_argument('--watchdog', type=int, default=90, help='guest time box in seconds')
    ap.add_argument('--early-stop-delay', type=int, metavar='SECONDS',
                    help='stop this run after the first successful AdrenoDisplay present plus SECONDS')
    ap.add_argument('--capture-panel', type=Path, metavar='PNG',
                    help='capture the live GOP framebuffer after the monitor stops')
    ap.add_argument('--extra-boot-args', default='', help='extra words appended to boot-args')
    ap.add_argument('--gpu-opp', type=int, default=1, help='Adreno X1-85 GPU OPP index (1=300MHz default, 2=390MHz, 3=550MHz, 4=687MHz)')
    ap.add_argument('--cpu-dvfs-preflight', action='store_true',
                    help='require CPUCP SCMI discovery and park NCC0..2 at OPP 1 (806.4 MHz) before launch')
    ap.add_argument('--gpu-dvfs', action='store_true', help='opt-in EL2 SNAP_GPU_DVFS: leave GMU at OPP 1 (300 MHz) with 1..--gpu-opp table & host record')
    ap.add_argument('--gpu-va-wide', action='store_true', help='enable 16 GiB CB0 T0SZ=30 GPU VA window (pairs with ADRENO_VA_WIDE=1 / SNAP_ADRENO_COHERENT=1)')
    ap.add_argument('--present-beam', action='store_true', help='expose read-only DPU INTF_5 page (0x0AE3A000) for ADRENO_BEAM=1 / ADRENO_PRESENT_EARLY_DONE=1')
    ap.add_argument('--refresh', type=int, choices=(60, 120), default=60, help='panel refresh rate (default 60; 120 switches INTF_5+DP3 to EDID preferred Vtotal=1952 and always reverts to 60 on exit)')
    ap.add_argument('--wifi-wcn7850', action='store_true', help='enable opt-in SP11 WCN7850 (17cb:1107) Wi-Fi 7 passthrough for SnapintoshQCC2072.kext')
    ap.add_argument('--bt-wcn7850', action='store_true', help='enable opt-in SP11 WCN7850 Bluetooth @ 3.2 Mbaud on UART14 (0x00A98000) for SnapBTUART.kext (/dev/cu.BLTH)')
    ap.add_argument('--bt-fw-dir', default=str(ROOT / 'build/sp11-bt-fw'), help='local directory containing hmtbtfw20.tlv and hmtnv20.bin')
    ap.add_argument('--stop-on-panic', action='store_true', help='set let_panic=False so monitor captures OUT_PANIC_REGS on first panic')
    ap.add_argument('--no-gpu', action='store_true', help='skip sp11gpu.py up (for non-Adreno profiles)')
    ap.add_argument('--keep-gpu', action='store_true', help='do not quiesce GPU after monitor returns')
    ap.add_argument('--msgbuf-out', default='/tmp/sp11-live-msgbuf.txt')
    ap.add_argument('--adopt-out', default=str(ROOT / 'build/sp11-live-adopt.json'))
    ap.add_argument('--report-out', type=Path, default=None,
                    help='optional path to save the raw 64 KiB EL2 monitor report (for dvfs_report.py)')
    args = ap.parse_args()

    if not (6 <= args.guest_ram_gb <= 27):
        raise ValueError('--guest-ram-gb must be between 6 and 27')
    guest_size = args.guest_ram_gb << 30
    reserve_size = RESERVE_SIZE if args.guest_ram_gb == 6 else max(RESERVE_SIZE, xb.bootstrap_reserve(guest_size))
    work_base = (GUEST_BASE + guest_size + reserve_size + 0xFFFF) & ~0xFFFF
    # 12-core T6041 + 26 GiB guest + SNAP_USER_JIT 4-variant HW_WALK copies need
    # >240 MiB to keep arena_available well above SNAP_ARENA_RESERVE_PAGES (2048)
    # so FINE_LOCKS stays engaged across all 12 cores.
    work_size = 0x1e000000 if (args.t6041_12c and args.guest_ram_gb <= 26) else WORK_SIZE
    # When --gpu-va-wide is enabled, reserve ~32 MiB after ANS2 for xb.gpu_pool_reservation().
    extra_pool_gap = 0x03000000 if args.gpu_va_wide else 0
    scratch_base = SCRATCH_BASE if (args.guest_ram_gb == 6 and not args.gpu_va_wide) else ((work_base + work_size + 0x01000000 + extra_pool_gap + 0xFFFFF) & ~0xFFFFF)
    gpu_arena_base = GPU_ARENA_BASE if (args.guest_ram_gb == 6 and not args.gpu_va_wide) else ((scratch_base + 0x01000000 + 0xFFFFF) & ~0xFFFFF)
    park_table_pa = int(args.park_table, 0)

    # Coordinate exclusive USB-C proxy ownership with tools/sp11-keepalive.py.
    lock_fd = os.open('/tmp/sp11-q1n1-usb.lock', os.O_CREAT | os.O_RDWR, 0o666)
    fcntl.flock(lock_fd, fcntl.LOCK_EX)

    p = qp.connect(serial=qp.SP11_SERIAL)
    info = p.bootinfo()
    fb_pitch = info.get('fb_stride', info['fb_width']) * 4
    print(f'Connected SP11-Q1N1-EL2: EL={info["current_el"]} fb={info["fb_base"]:#x} ({info["fb_width"]}x{info["fb_height"]} pitch={fb_pitch}) stage={info["stage_base"]:#x}')
    print(f'Memory layout ({args.guest_ram_gb} GiB guest): guest={GUEST_BASE:#x}..{GUEST_BASE+guest_size:#x} work={work_base:#x} scratch={scratch_base:#x} gpu={gpu_arena_base:#x} park={park_table_pa:#x}', flush=True)
    gpu_arena_size = (32 << 20) if args.gpu_va_wide else (16 << 20)
    verify_conv_mem(p, info, [
        (GUEST_BASE, scratch_base + 0x100000),
        (gpu_arena_base, gpu_arena_base + gpu_arena_size),
        (park_table_pa & ~0xFFF, (park_table_pa & ~0xFFF) + 0x1000),
    ])

    if args.cpu_dvfs_preflight or cpucp_preflight.monitor_requires_preflight(args.monitor):
        print('=== Step 0: CPUCP SCMI preflight (read protocol, park NCC0..2 at 806.4 MHz, verify LEVEL_GET) ===',
              flush=True)
        cpucp = cpucp_preflight.preflight(p, ROOT)
        print(f'CPUCP preflight PASS: {cpucp["vendor"]} {cpucp["perf_version"]} '
              f'LEVEL_GET={cpucp["published_level"]} doorbell_writes={len(cpucp["mmio_writes"])}',
              flush=True)

    adopt_rec = None
    if not args.no_gpu:
        print(f'=== Step 1: Bringing Adreno X1-85 live (arena {gpu_arena_base:#x}, {gpu_arena_size >> 20} MiB{", VA_WIDE" if args.gpu_va_wide else ""}) ===', flush=True)
        sess = sp11gpu.SP11Session(p, allow_writes=True)
        up_ns = argparse.Namespace(
            fw_dir=str(ROOT / 'downloads/firmware'),
            adopt=args.adopt_out,
            arena=hex(gpu_arena_base),
            max_temp=75.0,
            gpu_opp=args.gpu_opp,
            gpu_dvfs=args.gpu_dvfs,
            va_wide=args.gpu_va_wide,
        )
        up_out: dict = {}
        sp11gpu.cmd_up(sess, up_out, up_ns)
        # Clear any sticky UEFI SMMU SGFSR / CB0 FSR before monitor adoption
        sess.wr32(sp11gpu.SMMU_SGFSR, 0xFFFFFFFF)
        sess.wr32(sp11gpu.SMMU_CB_BASE + sp11gpu.SMMU_CB_FSR, 0xFFFFFFFF)
        opp_mhz = sp11gpu.X1E_GPU_OPPS[args.gpu_opp - 1][0] // 1_000_000
        gpu_temp = max(sp11gpu.read_tsens3_gpu(sess))
        mode_tag = f'DVFS 300..{opp_mhz} MHz, ceiling OPP {args.gpu_opp}' if args.gpu_dvfs else f'{opp_mhz} MHz, OPP {args.gpu_opp}'
        print(f'GPU LIVE ({mode_tag}, {gpu_temp:.1f}C): chip_id={up_out["chip_id"]} gx={up_out["gx_status"]} secvid={up_out["secvid"]} fence={up_out["fence"]} cb0={up_out["cb0_ttbr0"]}', flush=True)
        adopt_rec = json.loads(Path(args.adopt_out).read_text())

    win_rec = json.loads(Path(args.nvme_window).read_text()) if args.nvme_window else None
    ans_base = None
    sam_saved = None
    wifi_saved = None
    bt_saved = None
    refresh_saved = None
    if args.sam_input:
        # Vote GCC_QUPV3_WRAP0_S2_CLK ON and program plain RCG to 64 MHz (4,000,000 baud for SAM UART2)
        G = 0x00100000
        RCG_CMD, RCG_CFG, RCG_M, RCG_N, RCG_D = G + 0x42288, G + 0x4228C, G + 0x42290, G + 0x42294, G + 0x42298
        CBCR, VOTE = G + 0x42274, G + 0x52020
        s_cfg, s_m, s_n, s_d = p.read32(RCG_CFG), p.read32(RCG_M), p.read32(RCG_N), p.read32(RCG_D)
        vote0 = p.read32(VOTE)
        voted_here = not bool(vote0 & (1 << 12))
        if voted_here:
            p.write32(VOTE, vote0 | (1 << 12))
        for _ in range(50):
            if (p.read32(CBCR) & (1 << 31)) == 0:
                break
            time.sleep(0.0002)
        p.write32(RCG_M, 0x0010)
        p.write32(RCG_N, 0xFFC4)
        p.write32(RCG_D, 0xFFB4)
        p.write32(RCG_CFG, (s_cfg & ~0x10371F) | 0x2601)
        p.write32(RCG_CMD, 1)
        for _ in range(50):
            if (p.read32(RCG_CMD) & 1) == 0:
                break
            time.sleep(0.0001)
        sam_saved = (voted_here, s_cfg, s_m, s_n, s_d)
        print(f'SAM UART2 clock LIVE: CBCR={p.read32(CBCR):#010x} RCG_CFG={p.read32(RCG_CFG):#010x} (64 MHz / 4 Mbaud)', flush=True)
    try:
        if args.wifi_wcn7850:
            import secrets, qcc2072wifi
            qcc2072wifi.configure_wcn7850()
            verify_conv_mem(p, info, [qcc2072wifi.RESERVATION])
            RP_ECAM = 0x7C000000
            EP_ECAM = qcc2072wifi.ECAM_PA
            BAR0 = qcc2072wifi.BAR0_PA
            vid_did = p.read32(EP_ECAM)
            subsys = p.read32(EP_ECAM + 0x2C)
            smmu_cr0 = p.read32(qcc2072wifi.SMMU + 0x20)
            if vid_did != qcc2072wifi.PCI_ID or subsys != qcc2072wifi.PCI_SUBSYSTEM:
                raise RuntimeError(f'WCN7850 ID mismatch: vid_did={vid_did:#x} subsys={subsys:#x}')
            if smmu_cr0 & 1:
                raise RuntimeError(f'PCIe SMMU not in bypass (CR0={smmu_cr0:#x})')
            rp_cmd_orig = p.read32(RP_ECAM + 4) & 0xFFFF
            ep_cmd_orig = p.read32(EP_ECAM + 4) & 0xFFFF
            wifi_saved = (RP_ECAM, EP_ECAM, BAR0, rp_cmd_orig, ep_cmd_orig)
            p.write32(RP_ECAM + 4, (p.read32(RP_ECAM + 4) & 0xFFFF0000) | ((rp_cmd_orig | 0x6) & 0xFFFF))
            p.write32(EP_ECAM + 4, (p.read32(EP_ECAM + 4) & 0xFFFF0000) | 0x2)
            bhioff = p.read32(BAR0 + 0x28)
            ee = p.read32(BAR0 + bhioff + 0x28) if 0 < bhioff < 0x1000 else 0xFFFFFFFF
            if ee != 0:
                print(f'WCN7850 not in PBL (EE={ee:#x}), running SoC global reset...', flush=True)
                p.write32(BAR0 + 0x3008, 1)
                time.sleep(0.05)
                p.write32(BAR0 + 0x38, 2)
                time.sleep(0.15)
                bhioff = p.read32(BAR0 + 0x28)
                ee = p.read32(BAR0 + bhioff + 0x28) if 0 < bhioff < 0x1000 else 0xFFFFFFFF
                if ee != 0:
                    raise RuntimeError(f'WCN7850 reset did not reach PBL (EE={ee:#x})')
            wcn_inputs = qcc2072wifi.load_inputs(ROOT / 'build/fw-wcn7850')
            wcn_spec = qcc2072wifi.Spec(1, secrets.randbits(63) | 1, GUEST_BASE, guest_size + reserve_size)
            wcn_grant = qcc2072wifi.grant(wcn_spec, wcn_inputs)
            xb.QCC2072_WIFI = wcn_grant
            offs = qcc2072wifi.offsets(wcn_inputs)
            prefix = bytearray(offs['allocate'] + 0x10000)
            for name, key in zip(qcc2072wifi.INPUTS, ('firmware', 'board', 'regdb')):
                at, ln = offs[key]
                prefix[at:at + ln] = wcn_inputs[name]
            t_w0 = time.monotonic()
            for chunk_off in range(0, len(prefix), 0x100000):
                blk = bytes(prefix[chunk_off:chunk_off + 0x100000])
                p.writemem(qcc2072wifi.DMA_PA + chunk_off, blk)
                p.request(0x308, qcc2072wifi.DMA_PA + chunk_off, len(blk))
            ctrl_page = qcc2072wifi.control_payload(wcn_grant.record)
            p.writemem(qcc2072wifi.CONTROL_PA, ctrl_page)
            p.request(0x308, qcc2072wifi.CONTROL_PA, len(ctrl_page))
            bar2_zero = bytes(0x4000)
            p.writemem(qcc2072wifi.BAR2_PA, bar2_zero)
            p.request(0x308, qcc2072wifi.BAR2_PA, len(bar2_zero))
            print(f'WCN7850 Wi-Fi 7 LIVE (PBL EE=0, BAR0={BAR0:#x}, DMA={qcc2072wifi.DMA_PA:#x} +{len(prefix)>>20} MiB staged in {time.monotonic()-t_w0:.1f}s)', flush=True)
        else:
            xb.QCC2072_WIFI = None
        print('=== Step 2: Building guest image via probes/xnuboot.py ===', flush=True)
        if args.t6041_12c:
            from dataclasses import replace
            import t6041_12c
            prof = t6041_12c.activate(xb)
            if win_rec is not None and args.nvme_installed:
                inst_root = prof.installed_root
                vol_uuid = args.nvme_root_uuid or win_rec.get('root_volume_uuid') or inst_root.system_uuid
                vg_uuid = args.nvme_vg_uuid or win_rec.get('volume_group_uuid') or inst_root.volume_group_uuid
                snap_name = args.nvme_root_snapshot or win_rec.get('root_snapshot_name') or inst_root.root_snapshot_name
                ans_spec = replace(
                    prof.ans_boot,
                    disk_sha256='',
                    disk_bytes=win_rec['bytes'],
                    window=True,
                    window_guid=win_rec['partition_guid'],
                    window_gpt=(
                        '3b87a001-5b11-4a01-9c01-000000000001',
                        '3b87a001-5b11-4a01-9c01-000000000002',
                        '3b87a001-5b11-4a01-9c01-000000000003',
                    ),
                )
                prof = replace(
                    prof,
                    ans_boot=ans_spec,
                    installed_root=replace(
                        inst_root,
                        system_uuid=vol_uuid,
                        volume_group_uuid=vg_uuid,
                        root_snapshot_name=snap_name,
                    ),
                )
            if args.sam_input or args.bt_wcn7850:
                import i2cinput
                prof = replace(prof, i2c_input=i2cinput.I2CInputSpec(
                    keyboard=bool(args.sam_input), touchpad=False, poll_us=4000,
                    sam_sp11=bool(args.sam_input), bt_uart_sp11=bool(args.bt_wcn7850)))
            xb.GUEST_PROFILE = prof
        elif args.profile == 'j700ap-26A428-m1-quiet-rtc-acm-sep-xars-adreno-sp11':
            from dataclasses import replace
            import guestprofile as gp
            if win_rec is not None and args.nvme_installed:
                inst_prof = gp.PROFILES['j700ap-26A428-xars-uniform-auxkc-installed-adreno-metal-display-sks-quiet-sp11']
                inst_root = inst_prof.installed_root
                vol_uuid = args.nvme_root_uuid or win_rec.get('root_volume_uuid') or inst_root.system_uuid
                vg_uuid = args.nvme_vg_uuid or win_rec.get('volume_group_uuid') or inst_root.volume_group_uuid
                snap_name = args.nvme_root_snapshot or win_rec.get('root_snapshot_name') or inst_root.root_snapshot_name
                ans_spec = replace(
                    inst_prof.ans_boot,
                    disk_sha256='',
                    disk_bytes=win_rec['bytes'],
                    window=True,
                    window_guid=win_rec['partition_guid'],
                    window_gpt=(
                        '3b87a001-5b11-4a01-9c01-000000000001',
                        '3b87a001-5b11-4a01-9c01-000000000002',
                        '3b87a001-5b11-4a01-9c01-000000000003',
                    ),
                )
                prof = replace(
                    inst_prof,
                    ans_boot=ans_spec,
                    installed_root=replace(
                        inst_root,
                        system_uuid=vol_uuid,
                        volume_group_uuid=vg_uuid,
                        root_snapshot_name=snap_name,
                    ),
                )
                if args.sam_input:
                    import i2cinput
                    prof = replace(prof, i2c_input=i2cinput.I2CInputSpec(keyboard=True, touchpad=False, poll_us=4000, sam_sp11=True))
                xb.GUEST_PROFILE = prof
            else:
                # Start from the Boot 42 proven SP11 M1 profile (+ dcp/dcpext withdrawn for AdrenoDisplay)
                # and attach AuxKC + Adreno X1-85 GPU (guest owns ring: ring_test=False, self_irq=False)
                # + AdrenoDisplay 2880x1920!
                xb.configure_guest('j700ap-26A428-xars-uniform-auxkc-installed-adreno-metal-display-sks-quiet-sp11')
                adreno_spec = xb.GUEST_PROFILE.adreno
                sets = tuple(gm1.XARS_MENU['j700ap-26A428-m1-quiet-rtc-acm-sep-xars']) + ('dcpext', 'dcp')
                m1_base = gm1.compose('j700ap-26A428-m1-quiet-rtc-acm-sep-xars-nodcp', sets, rtc=True, acm=True, sep=True, xars=True)
                prof = replace(
                    gm1.bind_auxkc(m1_base),
                    name=args.profile,
                    adreno=adreno_spec,
                    sip_lp_sip0=(1 << 1) if args.metal_oled else m1_base.sip_lp_sip0,
                    trust_cache=gp.AugmentedTrustCacheSpec(m1_base.trust_cache) if args.metal_oled else m1_base.trust_cache,
                )
                if win_rec is not None:
                    inst_ans = gp.J700_26A428_XARS_UNIFORM_AUXKC_INSTALLED.ans_boot
                    ans_spec = replace(
                        inst_ans,
                        disk_sha256='',
                        disk_bytes=win_rec['bytes'],
                        window=True,
                        window_guid=win_rec['partition_guid'],
                        window_gpt=(
                            '3b87a001-5b11-4a01-9c01-000000000001',
                            '3b87a001-5b11-4a01-9c01-000000000002',
                            '3b87a001-5b11-4a01-9c01-000000000003',
                        ),
                    )
                    if args.nvme_attach_only:
                        prof = replace(
                            prof,
                            sip_lp_sip0=(1 << 1) | (1 << 11),
                            ans_boot=ans_spec,
                        )
                    else:
                        rh_bytes = (ROOT / 'downloads/extracted/j700ap/basesystem-26A428.root-hash').read_bytes()
                        rh_sha = hashlib.sha256(rh_bytes).hexdigest()
                        vol_uuid = args.nvme_root_uuid or win_rec.get('root_volume_uuid') or 'A9037730-2821-4F3A-90DC-91BA521BB080'
                        snap_name = args.nvme_root_snapshot or win_rec.get('root_snapshot_name') or ''
                        prof = replace(
                            prof,
                            sip_lp_sip0=(1 << 1) | (1 << 11),
                            root_hash=None,
                            apfs_without_sep=True,
                            ans_boot=ans_spec,
                            installed_root=gp.InstalledRootSpec(
                                payload_sha256=rh_sha,
                                payload_bytes=len(rh_bytes),
                                component='BaseSystem',
                                component_sha256='',
                                property_name='' if (snap_name or args.nvme_unsealed) else 'system-volume-auth-blob',
                                system_uuid=vol_uuid,
                                volume_group_uuid=vol_uuid,
                                no_protected_data_recipe='/device-tree/osenvironments/darwinos-ramdisk-environment/no-protected-data-access',
                                no_sep_firmware_recipe='/device-tree/osenvironments/darwinos-ramdisk-environment/no-sepfw-load-at-boot',
                                root_snapshot_name=snap_name,
                            ),
                        )
                if args.sam_input:
                    import i2cinput
                    prof = replace(prof, i2c_input=i2cinput.I2CInputSpec(keyboard=True, touchpad=False, poll_us=4000, sam_sp11=True))
                xb.GUEST_PROFILE = prof
        else:
            xb.configure_guest(args.profile)
        if work_size != WORK_SIZE:
            import monitor_work
            monitor_work.WORK_SIZE = work_size
            monitor_work.WORK_PAGES = work_size >> 12
        early_words = None
        if args.early_stop_delay is not None:
            import early_stop as early_stop_tool
            if not 0 <= args.early_stop_delay <= early_stop_tool.DELAY_LIMIT:
                raise ValueError(
                    f'--early-stop-delay outside 0..{early_stop_tool.DELAY_LIMIT}'
                )
            early = early_stop_tool.Settings(
                early_stop_tool.F_GUEST,
                args.early_stop_delay,
                args.early_stop_delay,
                early_stop_tool.DEFAULT_POLL_MS,
                0,
            )
            xb.EARLY_STOP = early
            early_words = early.params_words()
        else:
            xb.EARLY_STOP = None
        xb.configure_txm_arena()
        xb.configure_adreno_va_wide(args.gpu_va_wide)
        xb.DISPLAY_TIMING = displaytiming.SPEC if args.present_beam else None
        xb.HOST_TIMEBASE_HZ = 19_200_000
        xb.place(GUEST_BASE, span=guest_size + reserve_size, guest_span=guest_size)
        xb.FRAMEBUFFER = (info['fb_base'], info['fb_width'], info['fb_height'], fb_pitch, 32)
        if adopt_rec is not None:
            adreno.validate_adoption(adopt_rec, args.gpu_va_wide, chip_id=xb.GUEST_PROFILE.adreno.chip_id)
            xb.ADRENO_RECORD = adopt_rec

        old_cmd = xb.BOOT_CMDLINE
        # serial=3 enables BOTH dockchannel-uart (required for -s RX auto-script!) and framebuffer console
        xb.BOOT_CMDLINE = old_cmd if args.metal_oled else old_cmd.replace('serial=3', 'serial=2')
        if args.metal_oled and (win_rec is None or args.nvme_attach_only):
            xb.BOOT_CMDLINE += ' -s'
        if args.extra_boot_args:
            xb.BOOT_CMDLINE += ' ' + args.extra_boot_args.strip()
        if args.bt_wcn7850:
            import sp11_bt_wcn7850
            bt_saved = sp11_bt_wcn7850.bring_up_wcn7850_bt(p, info, Path(args.bt_fw_dir))
            if 'bt-transport-override=' not in xb.BOOT_CMDLINE:
                xb.BOOT_CMDLINE += ' bt-transport-override=3'
        if args.refresh == 120:
            INTF5, DP3, CTL0 = 0x0AE3A000, 0x0AEA0400, 0x0AE16000
            # Exact DisplayID 2.0 Type VII preferred timing #1 from ATNA30DW01-1 EDID
            # (2880x1920 @ 120.0002 Hz, same 712.091 MHz pixel clock & 4-lane HBR3 link).
            targets = [
                (INTF5 + 0x00C, 0x005A8C00, 0x002D4600),
                (INTF5 + 0x01C, 0x002E0450, 0x0000BE50),
                (INTF5 + 0x024, 0x005A8BFF, 0x002D45FF),
                (DP3 + 0x01C,   0x0F400BE0, 0x07A00BE0),
                (DP3 + 0x020,   0x07B80080, 0x00180080),
            ]
            captured = [(addr, p.read32(addr), want_old, want_new) for addr, want_old, want_new in targets]
            if any(cur != want_old for _, cur, want_old, _ in captured):
                raise RuntimeError(f'120 Hz precheck failed: unexpected 60 Hz timing registers {[(hex(a), hex(c), hex(o)) for a, c, o, _ in captured]}')
            refresh_saved = [(addr, cur) for addr, cur, _, _ in captured]
            for addr, _, _, newv in captured:
                p.write32(addr, newv)
            p.write32(CTL0 + 0x110, 0x20)
            p.write32(CTL0 + 0x018, 0x80000000)
            time.sleep(0.08)
            t0 = time.monotonic()
            fc0 = p.read32(INTF5 + 0x0AC)
            time.sleep(0.25)
            fc1 = p.read32(INTF5 + 0x0AC)
            hz = ((fc1 - fc0) & 0xFFFFFFFF) / max(time.monotonic() - t0, 1e-6)
            undr = p.read32(INTF5 + 0x0BC)
            if not (115.0 <= hz <= 125.0) or undr != 0:
                raise RuntimeError(f'120 Hz verification failed: hz={hz:.2f} undr={undr:#x}')
            print(f'Display 120 Hz LIVE: {hz:.2f} Hz (Vtotal=1952, Vstart=24, UNDR=0x0, zero link retrain)', flush=True)
            if 'adreno_refresh_hz=' not in xb.BOOT_CMDLINE:
                xb.BOOT_CMDLINE += ' adreno_refresh_hz=120'
        default_isc = str(ROOT / 'build/isc-three-role.apfs')
        isc_path = (
            args.isc if args.isc != default_isc
            else (str(ROOT / 'build/sp11-metal-isc.apfs') if args.metal_oled else args.isc)
        )
        ta_path = args.trust_additions or (
            str(ROOT / 'build/sp11-metal-oled-probe/trust-additions.json') if args.metal_oled else ''
        )
        trust_add = ta_path if ta_path else None
        os.environ['SNAP_NATIVE_CALLS'] = '1'
        os.environ['SNAP_SPTM_HVC_CALLS'] = '0'
        os.environ['SNAP_SEED'] = 'sp11-live-boot43'
        if args.hide_amx:
            os.environ['SNAP_HIDE_AMX'] = '1'
        try:
            kc_path = str(xb.DEFAULT_KERNELCACHE) if args.t6041_12c else str(ROOT / 'downloads/extracted/j700ap/kernelcache.release.mac17p')
            if win_rec is not None and not args.nvme_attach_only:
                rh_path = str(ROOT / ('downloads/extracted/j700ap/system-26A428.root-hash' if args.nvme_installed else 'downloads/extracted/j700ap/basesystem-26A428.root-hash'))
                built = xb.build(
                    kc_path,
                    auxkc=args.auxkc,
                    ramdisk=None,
                    root_hash=rh_path,
                    ramdisk_mode='md0',
                    isc_image=None,
                    trust_additions=trust_add,
                    sysreg_zero=True if args.sysreg_zero else None,
                    refmod_skip=True if args.refmod_skip else None,
                    user_4k=True if args.user_4k else None,
                )
            else:
                built = xb.build(
                    kc_path,
                    auxkc=args.auxkc,
                    ramdisk=str(ROOT / 'downloads/extracted/j700ap/basesystem-26A428.apfs'),
                    root_hash=str(ROOT / 'downloads/extracted/j700ap/basesystem-26A428.root-hash'),
                    ramdisk_mode='iokit',
                    isc_image=isc_path if isc_path and Path(isc_path).is_file() else None,
                    trust_additions=trust_add,
                    sysreg_zero=True if args.sysreg_zero else None,
                    refmod_skip=True if args.refmod_skip else None,
                    user_4k=True if args.user_4k else None,
                )
        finally:
            xb.BOOT_CMDLINE = old_cmd
            for k in ('SNAP_NATIVE_CALLS', 'SNAP_SPTM_HVC_CALLS', 'SNAP_SEED', 'SNAP_HIDE_AMX'):
                os.environ.pop(k, None)

        if win_rec is not None:
            import importlib.util, uuid as _uuid
            import answindow, nvmesp11
            spec_p = importlib.util.spec_from_file_location('sp11_nvme_provision', ROOT / 'tools/sp11-nvme-provision.py')
            nvp = importlib.util.module_from_spec(spec_p); spec_p.loader.exec_module(nvp)
            ans_base, ans_span = xb.ans_reservation()
            verify_conv_mem(p, info, [(ans_base, ans_base + ans_span)])
            print(f'=== Step 2b: Adopting SP11 Samsung NVMe into ANS window ({ans_base:#x}, writable={args.nvme_writable}) ===', flush=True)
            nv_sess = sp11gpu.SP11Session(p, allow_writes=True)
            nv_adopt = nvp.adopt_for_boot(p, nv_sess, win_rec, ans_base + answindow.WINDOW_DMA,
                                          generation=1, writable=args.nvme_writable)
            desc = answindow.layout(win_rec['bytes'], win_rec['isc_offset'], win_rec['isc_region'], win_rec['container_offset'])
            ov_head, ov_tail = answindow.overlays(desc, *(_uuid.UUID(g) for g in xb.GUEST_PROFILE.ans_boot.window_gpt))
            nv_params = answindow.nvmeh_params(nv_adopt, ans_base, xb.HOST_TIMEBASE_HZ, writable=args.nvme_writable)
            eui_u64 = int(win_rec['eui64'], 16)
            tgt = nvmesp11.pack_target({
                'abi': nvmesp11.ABI, 'known': nvmesp11.K_ALL, 'segment': 6,
                'ecam_base': 0x70000000, 'start_bus': 0, 'end_bus': 1, 'bdf': 0x0100,
                'smmu_base': 0x15400000, 'stream_base': 0x60000, 'rid_base': 0, 'rid_count': 0x10000,
                'eui64': eui_u64, 'generation': 1, 'reserved0': 0, 'reserved1': 0, 'reserved2': 0,
            })
            prot = [(pt['first_lba'], pt['last_lba']) for pt in win_rec['protected']]
            rflags = nvmesp11.R_CLEAN | nvmesp11.R_DMA_PROVEN | (nvmesp11.R_WRITE_AUTH if args.nvme_writable else 0)
            rec_blk = nvmesp11.pack_record({
                'abi': nvmesp11.ABI, 'flags': rflags, 'generation': 1, 'segment': 6, 'bdf': 0x0100,
                'ecam_base': 0x70000000, 'cfg_pa': 0x70100000, 'class_code': nvmesp11.NVME_CLASS,
                'smmu_base': 0x15400000, 'smmu_mode': nvmesp11.SMMU_BYPASS, 'stream_id': 0x60100,
                'eui64': eui_u64, 'lba_bytes': 512, 'metadata_bytes': 0, 'nsze': win_rec['nsze'],
                'first_usable': 34, 'last_usable': win_rec['nsze'] - 34, 'protected_count': len(prot),
            }, prot)
            res_payload = bytearray(answindow.WINDOW_DMA)
            res_payload[answindow.WINDOW_HEAD:answindow.WINDOW_HEAD + len(ov_head)] = ov_head
            res_payload[answindow.WINDOW_TAIL:answindow.WINDOW_TAIL + len(ov_tail)] = ov_tail
            res_payload[answindow.WINDOW_NVMEH:answindow.WINDOW_NVMEH + len(nv_params)] = nv_params
            res_payload[nvmesp11.TARGET_OFFSET:nvmesp11.TARGET_OFFSET + len(tgt)] = tgt
            res_payload[nvmesp11.RECORD_OFFSET:nvmesp11.RECORD_OFFSET + len(rec_blk)] = rec_blk
            # Upload only non-zero 64 KiB chunks (head+tail GPT + params/target/record = ~0.2 MiB!)
            for off in range(0, len(res_payload), 0x10000):
                blk = bytes(res_payload[off:off + 0x10000])
                if any(blk):
                    p.writemem(ans_base + off, blk)
                    nv_sess.dc_cvac(ans_base + off, len(blk))
                elif off < answindow.WINDOW_HEAD or off == answindow.WINDOW_NVMEH:
                    p.writemem(ans_base + off, blk)
                    nv_sess.dc_cvac(ans_base + off, len(blk))
            print(f'  NVMe ANS2 window armed at {ans_base:#x} (DMA queues at {ans_base+answindow.WINDOW_DMA:#x}, protected={len(prot)} extents)', flush=True)

        built['watchdog'] = args.watchdog
        if early_words is not None:
            built['early_stop'] = early_words
            print(
                f'  early stop: first successful AdrenoDisplay present + '
                f'{args.early_stop_delay}s',
                flush=True,
            )
        built['let_panic'] = not args.stop_on_panic
        if any(m.kind == devicemodel.SPMI_PMU_RTC_V1 for m in built.get('device_models', ())):
            built['device_models'] = devicemodel.seed_rtc_models(built['device_models'], int(time.time() * 1_000_000))
        if args.wdt_no_allcpu_wait:
            # AppleARMWatchdogTimer::start (26A428, 0xfffffe0008ba6fe0): skip waitForMatchingService(gIOAllCPUInitializedKey, -1)
            # straight to 0xfffffe0008ba7044 (IOWatchdog::start) on single-core SP11 boots. Witness-checked.
            witness = struct.pack('<4I', 0xb0ff9ca8, 0xf9433908, 0xf9400100, 0xd2800001)
            patched = 0
            for c_pa, c_buf in list(built['chunks'].items()):
                if not isinstance(c_buf, (bytes, bytearray)) or len(c_buf) < 0x100000:
                    continue
                idx = c_buf.find(witness)
                if idx >= 0:
                    assert c_buf.find(witness, idx + 4) < 0, 'ambiguous AppleARMWatchdogTimer witness'
                    mv = bytearray(c_buf)
                    struct.pack_into('<I', mv, idx, 0x14000019)  # b +0x64 -> 0xfffffe0008ba7044
                    built['chunks'][c_pa] = bytes(mv)
                    patched += 1
                    print(f'  wdt-no-allcpu-wait: patched AppleARMWatchdogTimer at PA {c_pa + idx:#x} (b +0x64 -> IOWatchdog::start)', flush=True)
            assert patched == 1, f'wdt-no-allcpu-wait expected 1 site, found {patched}'
        if args.txm_reduced_security or args.wdt_no_pmu or args.dt_syscfg_empty:
            import appledt
            dt_obj = appledt.DeviceTree(bytes(built['chunks'][xb.DEVICETREE_PA]))
            old_dt_len = len(built['chunks'][xb.DEVICETREE_PA])
            edits = []
            if args.txm_reduced_security:
                dt_obj.put('/device-tree/chosen/asmb', 'lp-smb0', struct.pack('<I', 1))
                edits.append('/chosen/asmb/lp-smb0=1')
            if args.wdt_no_pmu and '/device-tree/arm-io/wdt' in dt_obj.nodes:
                dt_obj.put('/device-tree/arm-io/wdt', 'no-pmu', struct.pack('<I', 1))
                edits.append('/arm-io/wdt/no-pmu=1')
            if args.dt_syscfg_empty:
                dt_obj.put('/device-tree/chosen', 'syscfg-v2-data', empty_syscfg_v2_blob())
                edits.append('/chosen/syscfg-v2-data=empty(24B)')
            new_dt_bytes = dt_obj.serialize()
            assert xb.DEVICETREE_PA + len(new_dt_bytes) <= xb.HANDOFF_PA + xb.HANDOFF_SPAN
            ba_chunk = bytearray(built['chunks'][xb.HANDOFF_PA + 0x1000])
            assert struct.unpack_from('<I', ba_chunk, 0x68)[0] == old_dt_len
            struct.pack_into('<I', ba_chunk, 0x68, len(new_dt_bytes))
            built['chunks'][xb.HANDOFF_PA + 0x1000] = bytes(ba_chunk)
            built['chunks'][xb.DEVICETREE_PA] = new_dt_bytes
            print(f'  DT {", ".join(edits)} (DT {old_dt_len} -> {len(new_dt_bytes)} B)', flush=True)
        if args.txm_native_image:
            txm_path = Path(args.txm_native_image)
            txm_work = work_base + work_size - 0x300000
            tree_bytes = built['chunks'][xb.DEVICETREE_PA]
            # Place TXM native helper inside the live UEFI stage window (above monitor + trampoline).
            # If the prebuilt binary was linked at 0xccc00000 and 0xccc00000 fits in stage_base, use it
            # directly; otherwise relocate live from downloads/extracted/j700ap/txm.macosx.release.
            txm_img = txm_path.read_bytes()
            txm_base = 0xccc00000
            if not (info['stage_base'] <= txm_base and txm_base + len(txm_img) <= info['stage_base'] + info['stage_size']):
                import txmnative
                txm_base = (info['stage_base'] + 0x100000 + 0xffff) & ~0xffff
                raw_txm = (ROOT / 'downloads/extracted/j700ap/txm.macosx.release').read_bytes()
                bridge_bytes = txm_img[0x100000:]
                txm_img, _, _ = txmnative.relocate(raw_txm, base=txm_base, bridge=bridge_bytes)
                print(f'  TXM native Image4 helper dynamically relocated to {txm_base:#x} (inside stage {info["stage_base"]:#x})', flush=True)
            assert info['stage_base'] <= txm_base and txm_base + len(txm_img) <= info['stage_base'] + info['stage_size']
            assert 0 < len(tree_bytes) <= 0x100000
            upload_bytes(p, txm_base, txm_img)
            p.request(0x308, txm_base, len(txm_img))
            p.request(0x309, txm_base, len(txm_img))
            # Zero 2 MiB crypto workspace + copy actual guest device tree at +0x200000
            zero1m = bytes(1 << 20)
            p.writemem(txm_work, zero1m)
            p.writemem(txm_work + (1 << 20), zero1m)
            p.writemem(txm_work + 0x200000, tree_bytes + bytes(0x100000 - len(tree_bytes)))
            p.request(0x308, txm_work, 0x300000)
            built['txm_native'] = (txm_base, txm_work, 0x300000, len(tree_bytes))
            print(f'  TXM native Image4 helper uploaded at {txm_base:#x} ({len(txm_img)} B), workspace {txm_work:#x}, DT {len(tree_bytes)} B', flush=True)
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
            if not args.no_cache and sz >= (512 << 20) and run_cached(p, start, data):
                # Re-upload only the leading 6 MiB SEP preload (freed by AppleSEPManager on boot),
                # keeping the 2.8 GiB BaseSystem RAMDisk cached in RAM!
                sep_refresh = min(0x600000, sz)
                for roff in range(0, sep_refresh, step):
                    n = min(step, sep_refresh - roff)
                    blk = bytes(data.read_at(roff, n)) if hasattr(data, 'read_at') else bytes(memoryview(data).cast('B')[roff:roff + n])
                    p.writemem(start + roff, blk)
                print(f'  RAMDISK+ISC CACHE HIT at {start:#x} (refreshed 6 MiB SEP, {(sz - sep_refresh) >> 20} MiB skipped!)', flush=True)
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
        out_pa = scratch_base
        stack_top = scratch_base + 0x20000
        cfg_pa = scratch_base + 0x20000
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

        host_cpus_pa = 0
        if args.smp_cores:
            if not (2 <= args.smp_cores <= 12):
                raise ValueError('--smp-cores must be between 2 and 12')
            n_slots = 12 if (args.smp_cores > 6 or args.t6041_12c) else 6
            # Verified live from SP11 GICR_TYPER (0x17080000, stride 0x40000): 3 clusters x 4 cores
            sp11_aff = [
                0x00000, 0x00100, 0x00200, 0x00300,
                0x10000, 0x10100, 0x10200, 0x10300,
                0x20000, 0x20100, 0x20200, 0x20300,
            ][:n_slots]
            sp11_gicr = [0x17080000 + i * 0x40000 for i in range(n_slots)]
            smp_mask = ((1 << args.smp_cores) - 1) & ~1
            host_cpus_pa = cfg_pa + 0x100
            hc_size = (8 + 2 * n_slots) * 8
            hc_bytes = struct.pack(
                f'<8Q{n_slots}Q{n_slots}Q',
                0x31504d5350414e53, hc_size, 0, smp_mask,
                0, 0, 0, 0,
                *sp11_aff, *sp11_gicr,
            )
            p.writemem(host_cpus_pa, hc_bytes)
            p.request(0x308, host_cpus_pa, len(hc_bytes))
            if args.smp_cores > 4:
                # Install persistent EL2 WFE park stub at stage_base + 0x3E4000 (above monitor + TXM)
                # and populate park table at park_table_pa (default 0xfd0000400, above 27 GiB RAM).
                park_stub_pa = (info['stage_base'] + 0x3E4000) & ~0xFFF
                park_code = struct.pack(
                    '<11I',
                    0xAA0003F3,  # mov x19, x0
                    0xD503205F,  # wfe
                    0xD50B7E33,  # dc civac, x19
                    0xD5033F9F,  # dsb sy
                    0xF9400661,  # ldr x1, [x19, #8]  (entry)
                    0xB4FFFF81,  # cbz x1, -16 (wfe)
                    0xF9400A60,  # ldr x0, [x19, #16] (arg0)
                    0xF900067F,  # str xzr, [x19, #8]
                    0xD50B7A33,  # dc cvac, x19
                    0xD5033F9F,  # dsb sy
                    0xD61F0020,  # br x1
                )
                p.writemem(park_stub_pa, park_code)
                p.flush_code(park_stub_pa, len(park_code))
                # If Cluster-1 cores are still parked in legacy 0xa2b000400 from an earlier 6 GiB boot,
                # migrate them seamlessly into park_table_pa before guest RAM is used!
                old_park_pa = 0xA2B000400
                sev_pa = (info['stage_base'] + 0x3E5000) & ~0xFFF
                migrated = []
                if park_table_pa != old_park_pa:
                    p.writemem(sev_pa, struct.pack('<2I', 0xD503209F, 0xD65F03C0))
                    p.flush_code(sev_pa, 8)
                for slot_idx in range(4, 12):
                    slot_pa = park_table_pa + slot_idx * 64
                    p.request(0x30A, slot_pa, 64)
                    cur_magic = struct.unpack('<Q', p.readmem(slot_pa, 8))[0]
                    if cur_magic != 0x5041524B31535031:
                        p.writemem(slot_pa, struct.pack('<8Q', 0, 0, 0, park_stub_pa, 0, 0, 0, 0))
                    else:
                        p.writemem(slot_pa + 24, struct.pack('<Q', park_stub_pa))
                    p.request(0x308, slot_pa, 64)
                    if park_table_pa != old_park_pa and cur_magic != 0x5041524B31535031:
                        old_slot_pa = old_park_pa + slot_idx * 64
                        p.request(0x30A, old_slot_pa, 64)
                        if struct.unpack('<Q', p.readmem(old_slot_pa, 8))[0] == 0x5041524B31535031:
                            p.writemem(slot_pa, struct.pack('<8Q', 0x5041524B31535031, 0, 0, park_stub_pa, 0, 0, 0, 0))
                            p.request(0x308, slot_pa, 64)
                            p.writemem(old_slot_pa + 16, struct.pack('<Q', slot_pa))
                            p.request(0x308, old_slot_pa, 64)
                            p.writemem(old_slot_pa, struct.pack('<2Q', 0, park_stub_pa))
                            p.request(0x308, old_slot_pa, 64)
                            p.call(sev_pa, 0, timeout=5)
                            time.sleep(0.02)
                            migrated.append(slot_idx)
                mig_msg = f' (migrated slots {migrated} from 0xa2b000400)' if migrated else ''
                print(f'Cluster-1 WFE park armed: stub={park_stub_pa:#x} table={park_table_pa:#x}{mig_msg}', flush=True)
            print(f'SMP armed: {args.smp_cores} physical Oryon v1 cores (mask={smp_mask:#x}, host_cpus={host_cpus_pa:#x})', flush=True)

        cfg_bytes = struct.pack(
            '<17Q',
            LIVE_CFG_MAGIC, mon_pa, out_pa, work_base, work_size, xb.PARAMS_PA,
            stack_top, 0x17000000, 0x17090000,
            0, 0, 0, 0, 0, 0, 0, host_cpus_pa,
        )
        p.writemem(cfg_pa, cfg_bytes)
        p.request(0x308, cfg_pa, len(cfg_bytes))

        print(f'=== Step 4: Launching macOS 27 + Adreno X1-85 (watchdog={args.watchdog}s) ===', flush=True)
        t_run = time.monotonic()
        call_ret = p.call(tramp_pa, cfg_pa, timeout=args.watchdog + 60)
        dt_run = time.monotonic() - t_run
        print(f'Returned cleanly to Q1N1-CDC in {dt_run:.1f} s! launch_ret={call_ret:#x}', flush=True)

        p.request(0x30A, cfg_pa, 136)
        cfg_out = struct.unpack('<17Q', p.readmem(cfg_pa, 136))
        mon_ret, t0, t1, status, entered = cfg_out[9], cfg_out[10], cfg_out[11], cfg_out[12], cfg_out[13]
        print(f'Monitor: ret={mon_ret:#x} status={status:#x} entered={entered:#x} elapsed={(t1 - t0) / 19.2e6:.2f}s')

        p.request(0x30A, out_pa, 0x10000)
        rep = p.readmem(out_pa, 0x10000)
        if args.report_out is not None:
            args.report_out.parent.mkdir(parents=True, exist_ok=True)
            args.report_out.write_bytes(rep)
            print(f'Monitor report saved: {args.report_out} ({len(rep)} B)')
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
            if kind in (45, 46, 47, 48, 49, 51, 52, 53, 57, 58, 59, 9, 12) or (args.smp_cores and kind in (5, 7, 10)):
                adreno_events.append((i, kind, ev[1:]))
        print('Event summary:', {EVENTS.get(k, str(k)): v for k, v in sorted(counts.items())})
        if adreno_events:
            print(f'--- GPU / AuxKC / notable events ({len(adreno_events)}) ---')
            for i, kind, vals in adreno_events[:40]:
                print(f'  [{i:3d}] {EVENTS.get(kind, str(kind))}: {[hex(x) for x in vals]}')
        if args.smp_cores:
            # CONTEXT_SECONDARY_BASE = 1802088 (static_assert in probes/xnuboot/context.c)
            p.request(0x30A, work_base + 1802088, 64)
            sec_base = struct.unpack('<Q', p.readmem(work_base + 1802088, 8))[0]
            print(f'--- SMP secondary records (secondary_base={sec_base:#x}) ---', flush=True)
            if sec_base:
                for sl in range(1, args.smp_cores):
                    s_pa = sec_base + sl * 4096
                    p.request(0x30A, s_pa, 37 * 8)
                    sw = struct.unpack('<37Q', p.readmem(s_pa, 37 * 8))
                    # struct secondary: regime[4], cpu, stack, aff, gicr, vec, cb, stop_cb,
                    # [11]phase, [12]error, [13]obs_aff, [14]obs_sp, [15]grp, [16]prio, [17]waker,
                    # [18]gic_saved, [19]cleanup, [20]on_res, [21]off_res, [22]aff_res,
                    # [23]prep_res, [24]entered, [25]fin_res
                    print(
                        f'  CPU[{sl}] aff={sw[6]:#x} phase={sw[11]} err={sw[12]:#x} '
                        f'on={sw[20]:#x} off={sw[21]:#x} aff_res={sw[22]:#x} '
                        f'prep={sw[23]:#x} entered={sw[24]} fin={sw[25]:#x} '
                        f'obs_aff={sw[13]:#x} gic_saved={sw[18]} cleanup={sw[19]}',
                        flush=True,
                    )

        # Monitor console (CONSOLE_OFFSET = log_off + 512*48)
        con_off = log_off + 512 * 48
        con = rep[con_off:con_off + 1024].split(b'\x00', 1)[0].decode('utf-8', 'replace')
        if con.strip():
            print('--- Monitor console ---')
            print(con.strip())

        if args.capture_panel is not None:
            print('=== Step 4b: Capturing stopped framebuffer for visual qualification ===',
                  flush=True)
            capture = capture_panel(p, info, args.capture_panel)
            print(
                f'Framebuffer capture: {capture["path"]} '
                f'({capture["width"]}x{capture["height"]}, {capture["bytes"]} bytes)',
                flush=True,
            )

        if ans_base is not None:
            import answindow
            p.request(0x30A, ans_base + answindow.WINDOW_NVMEH, 0x120)
            nv_dec = answindow.decode_nvmeh(p.readmem(ans_base + answindow.WINDOW_NVMEH, 0x120))
            st = nv_dec['state']
            print(f'NVMe ANS2 state: status={st["status"]} prepare={st["prepare"] if st["prepare"] < (1<<63) else st["prepare"]-(1<<64)} '
                  f'reads={st["reads"]} read_bytes={st["read_bytes"]} writes={st["writes"]} write_bytes={st["write_bytes"]} '
                  f'flushes={st["flushes"]} errors={st["errors"]} refused={st["refused"]} csts={st["csts"]:#x}', flush=True)

        print('=== Step 5: Dumping live macOS kernel msgbuf & loaded kexts ===', flush=True)
        dump_msgbuf_and_kexts(p, ttbr1_root, Path(args.msgbuf_out), t6041=args.t6041_12c)
    finally:
        if bt_saved is not None:
            try:
                import sp11_bt_wcn7850
                sp11_bt_wcn7850.restore_wcn7850_bt(p, bt_saved)
                print('WCN7850 BT UART14 GPIOs & clocks restored cleanly', flush=True)
            except Exception as e:
                print(f'WCN7850 BT cleanup warning: {e}', flush=True)
        if refresh_saved is not None:
            try:
                CTL0, INTF5 = 0x0AE16000, 0x0AE3A000
                for addr, oldv in refresh_saved:
                    p.write32(addr, oldv)
                p.write32(CTL0 + 0x110, 0x20)
                p.write32(CTL0 + 0x018, 0x80000000)
                time.sleep(0.08)
                ok = all(p.read32(addr) == oldv for addr, oldv in refresh_saved)
                t0 = time.monotonic()
                fc0 = p.read32(INTF5 + 0x0AC)
                time.sleep(0.20)
                fc1 = p.read32(INTF5 + 0x0AC)
                hz = ((fc1 - fc0) & 0xFFFFFFFF) / max(time.monotonic() - t0, 1e-6)
                print(f'Display reverted to 60 Hz: {hz:.2f} Hz exact={ok}', flush=True)
            except Exception as e:
                print(f'Display 60 Hz revert warning: {e}', flush=True)
        if wifi_saved is not None:
            try:
                RP_ECAM, EP_ECAM, BAR0, rp_cmd_orig, ep_cmd_orig = wifi_saved
                ep_cmd_now = p.read32(EP_ECAM + 4) & 0xFFFF
                bhioff_pre = p.read32(BAR0 + 0x28)
                ee_pre = p.read32(BAR0 + bhioff_pre + 0x28) if 0 < bhioff_pre < 0x1000 else 0xFFFFFFFF
                mhistat_pre = p.read32(BAR0 + 0x48)
                err_pre = p.read32(BAR0 + bhioff_pre + 0x30) if 0 < bhioff_pre < 0x1000 else 0xFFFFFFFF
                d1_pre = p.read32(BAR0 + bhioff_pre + 0x34) if 0 < bhioff_pre < 0x1000 else 0xFFFFFFFF
                d2_pre = p.read32(BAR0 + bhioff_pre + 0x38) if 0 < bhioff_pre < 0x1000 else 0xFFFFFFFF
                d3_pre = p.read32(BAR0 + bhioff_pre + 0x3c) if 0 < bhioff_pre < 0x1000 else 0xFFFFFFFF
                print(f'WCN7850 pre-reset state: EP_CMD={ep_cmd_now:#x} MHISTATUS={mhistat_pre:#x} BHI_EXECENV={ee_pre:#x} ERR={err_pre:#x} DBG=[{d1_pre:#x},{d2_pre:#x},{d3_pre:#x}]', flush=True)
                # Quiesce bus mastering first, then reset WCN7850 cleanly back to PBL (EE=0).
                p.write32(EP_ECAM + 4, (p.read32(EP_ECAM + 4) & 0xFFFF0000) | 0x2)
                time.sleep(0.02)
                p.write32(BAR0 + 0x3008, 1)
                time.sleep(0.05)
                p.write32(BAR0 + 0x38, 2)
                time.sleep(0.15)
                bhioff = p.read32(BAR0 + 0x28)
                ee_post = p.read32(BAR0 + bhioff + 0x28) if 0 < bhioff < 0x1000 else 0xFFFFFFFF
                p.write32(EP_ECAM + 4, (p.read32(EP_ECAM + 4) & 0xFFFF0000) | ep_cmd_orig)
                p.write32(RP_ECAM + 4, (p.read32(RP_ECAM + 4) & 0xFFFF0000) | rp_cmd_orig)
                print(f'WCN7850 quiesced & reset back to PBL (EE={ee_post:#x})', flush=True)
            except Exception as e:
                print(f'WCN7850 cleanup warning: {e}', flush=True)
        if sam_saved is not None:
            try:
                voted_here, s_cfg, s_m, s_n, s_d = sam_saved
                G = 0x00100000
                p.write32(G + 0x42290, s_m); p.write32(G + 0x42294, s_n); p.write32(G + 0x42298, s_d)
                p.write32(G + 0x4228C, s_cfg); p.write32(G + 0x42288, 1)
                for _ in range(50):
                    if (p.read32(G + 0x42288) & 1) == 0: break
                    time.sleep(0.0001)
                if voted_here:
                    p.write32(G + 0x52020, p.read32(G + 0x52020) & ~(1 << 12))
            except Exception as e:
                print(f'SAM clock restore warning: {e}', flush=True)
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
                sp11gpu.cmd_quiesce(sess, q_out, argparse.Namespace(arena=hex(gpu_arena_base)))
                print(f'Quiesced: cx_gdscr={q_out.get("cx_gdscr_after")} steps={q_out.get("steps")}')
            except Exception as exc:
                print(f'Quiesce warning: {exc}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
