#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Boot and inspect UniXNU 4 KiB xnu-12377 on Surface Pro 11 over USB-C Q1N1-CDC.

Uses the recoverable EL2->EL1 trampoline (unixnu/sp11/q1n1/sp11_unixnu_el2.S) so
XNU runs natively at EL1 with 4 KiB hardware page tables (HCR_EL2.VM=0), while
EL2 traps PSCI SYSTEM_RESET/OFF (MACH Reboot) and arms PPI 26 as a hard timeout
watchdog — returning cleanly to Q1N1-CDC.EFI so we can walk TTBR1_EL1, read
XNU's full msgbuf, and capture the 2880x1920 OLED framebuffer over USB-C.

Safety invariants:
  - Acquires an optional exclusive flock via --usb-lock / Q1N1_USB_LOCK.
  - Verifies TSENS0..3 max temperature < 70 C before launch.
  - Verifies every physical RAM target sits inside EfiConventionalMemory.
  - Runs 1 ms trampoline pre-flight (p.call(tramp_pa, 0) == 0x1002) before boot.
  - Never writes to SP11 internal NVMe unless explicitly requested via boot-args.
"""
from __future__ import annotations

import argparse
import fcntl
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TRAMP_SRC = ROOT / "unixnu/sp11/q1n1/sp11_unixnu_el2.S"

UX_CFG_MAGIC = 0x3130585531315053  # "SP11UX01"
STOP_NAMES = {
    0: "none",
    1: "WATCHDOG_PPI26_TIMEOUT",
    2: "PSCI_SYSTEM_RESET_OR_OFF (MACH Reboot)",
    3: "EL2_SYNC_EXCEPTION",
    4: "EL2_SERROR",
}


def align_up(v: int, a: int) -> int:
    return (v + a - 1) & ~(a - 1)


def _adt_parse_node(buf: bytes, off: int):
    nprops, nchildren = struct.unpack_from("<II", buf, off)
    off += 8
    props = []
    for _ in range(nprops):
        name = buf[off:off + 32].split(b"\x00", 1)[0].decode("ascii", "replace")
        off += 32
        sz_flags = struct.unpack_from("<I", buf, off)[0]
        off += 4
        sz = sz_flags & 0x7FFFFFFF
        val = buf[off:off + sz]
        off += (sz + 3) & ~3
        props.append((name, sz_flags & 0x80000000, val))
    children = []
    for _ in range(nchildren):
        child, off = _adt_parse_node(buf, off)
        children.append(child)
    return {"props": props, "children": children}, off


def _adt_emit_node(node: dict) -> bytes:
    out = bytearray()
    props = node["props"]
    children = node["children"]
    out.extend(struct.pack("<II", len(props), len(children)))
    for name, flags, val in props:
        nb = name.encode("ascii")[:31]
        out.extend(nb + b"\x00" * (32 - len(nb)))
        out.extend(struct.pack("<I", flags | len(val)))
        out.extend(val)
        pad = (-len(val)) & 3
        if pad:
            out.extend(b"\x00" * pad)
    for child in children:
        out.extend(_adt_emit_node(child))
    return bytes(out)


def _adt_node_name(node: dict) -> str:
    for name, _fl, val in node["props"]:
        if name == "name":
            return val.split(b"\x00", 1)[0].decode("ascii", "replace")
    return ""


def _adt_set_prop(node: dict, key: str, val: bytes) -> None:
    for i, (name, fl, _old) in enumerate(node["props"]):
        if name == key:
            node["props"][i] = (key, fl, val)
            return
    node["props"].append((key, 0, val))


def patch_adt(adt_bytes: bytes, chosen_props: dict[str, bytes], memmap_props: dict[str, bytes]) -> bytes:
    """Inject /chosen and /chosen/memory-map properties into a serialized Apple Device Tree."""
    root, _end = _adt_parse_node(adt_bytes, 0)
    chosen = next((c for c in root["children"] if _adt_node_name(c) == "chosen"), None)
    if chosen is None:
        raise RuntimeError("ADT missing /chosen node")
    for k, v in chosen_props.items():
        _adt_set_prop(chosen, k, v)
    if memmap_props:
        mm = next((c for c in chosen["children"] if _adt_node_name(c) == "memory-map"), None)
        if mm is None:
            mm = {"props": [("name", 0, b"memory-map\x00")], "children": []}
            chosen["children"].append(mm)
        for k, v in memmap_props.items():
            _adt_set_prop(mm, k, v)
    return _adt_emit_node(root)


def build_trampoline_bin() -> bytes:
    """Assemble sp11_unixnu_el2.S into a flat position-independent AArch64 binary."""
    with tempfile.TemporaryDirectory(prefix="sp11-ux-tramp-") as td:
        obj = Path(td) / "tramp.o"
        elf = Path(td) / "tramp.elf"
        raw = Path(td) / "tramp.bin"
        clang = "/opt/homebrew/opt/llvm/bin/clang"
        lld = "/opt/homebrew/opt/lld/bin/ld.lld"
        objcopy = "/opt/homebrew/opt/llvm/bin/llvm-objcopy"
        if not Path(clang).is_file():
            clang = "clang"
        if not Path(objcopy).is_file():
            objcopy = "/opt/homebrew/bin/llvm-objcopy"
        ld_script = Path(td) / "tramp.ld"
        ld_script.write_text("SECTIONS { . = 0x0; .text : { *(.text.entry) *(.text*) } }\n", encoding="utf-8")
        subprocess.run(
            [clang, "-target", "aarch64-none-elf", "-c", "-o", str(obj), str(TRAMP_SRC)],
            check=True,
        )
        subprocess.run(
            [lld, "-T", str(ld_script), "-e", "_sp11_unixnu_entry", "-o", str(elf), str(obj)],
            check=True,
        )
        subprocess.run(
            [objcopy, "-O", "binary", str(elf), str(raw)],
            check=True,
        )
        blob = raw.read_bytes()
    if len(blob) < 64 or len(blob) > 0x10000:
        raise RuntimeError(f"Unexpected trampoline size: {len(blob)} bytes")
    return blob


def parse_macho_fileset(data: bytes) -> tuple[int, int, int, list[tuple[int, int, int, int]]]:
    """Parse Mach-O 64-bit segments and entry VA (handles both MH_FILESET and MH_EXECUTE)."""
    magic, cputype, _sub, filetype, ncmds, _sizeofcmds, _flags, _rsv = struct.unpack_from("<8I", data, 0)
    if magic != 0xFEEDFACF or cputype != 0x0100000C:
        raise ValueError(f"Not an ARM64 Mach-O: magic={magic:#x} cpu={cputype:#x}")

    off = 32
    segs: list[tuple[int, int, int, int]] = []  # (vmaddr, vmsize, fileoff, filesize)
    entry_va = 0
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<2I", data, off)
        if cmd == 0x19:  # LC_SEGMENT_64
            name = data[off + 8:off + 24].split(b"\x00", 1)[0]
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<4Q", data, off + 24)
            if vmsize > 0 and name != b"__PAGEZERO":
                segs.append((vmaddr, vmsize, fileoff, filesize))
        elif cmd == 0x5:  # LC_UNIXTHREAD (ARM64 thread state: PC is at flavor+count+32*8 = +16+256)
            pc = struct.unpack_from("<Q", data, off + 16 + 32 * 8)[0]
            entry_va = pc
        off += cmdsize

    if not segs or not entry_va:
        raise ValueError(f"Missing segments ({len(segs)}) or entry ({entry_va:#x})")
    base_va = min(s[0] for s in segs)
    end_va = max(s[0] + s[1] for s in segs)
    return base_va, end_va, entry_va, segs


def find_msgbuf_sym(kernel_path: Path) -> int:
    out = subprocess.check_output(["xcrun", "nm", str(kernel_path)], text=True)
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == "_msgbufp":
            return int(parts[0], 16)
    return 0


def walk_4k_pt(p, ttbr1_pa: int, va: int, tcr: int = 0) -> int | None:
    """Walk native 4 KiB ARM64 TTBR1 page tables using exact T1SZ from TCR_EL1."""
    table = ttbr1_pa & 0x0000FFFFFFFFF000
    if not table:
        return None
    t1sz = (tcr >> 16) & 0x3F
    va_bits = (64 - t1sz) if (16 <= t1sz <= 39) else 39
    start_level = 0 if va_bits > 39 else 1
    top_shift = 39 - start_level * 9
    top_mask = (1 << (va_bits - top_shift)) - 1
    cur = table
    for lvl in range(start_level, 4):
        shift = 39 - lvl * 9
        idx = (va >> shift) & (top_mask if lvl == start_level else 0x1FF)
        desc = p.read64(cur + idx * 8)
        if (desc & 1) == 0:
            return None
        if lvl < 3 and (desc & 2) == 0:
            mask = (1 << shift) - 1
            return (desc & 0x0000FFFFFFFFF000 & ~mask) | (va & mask)
        if lvl == 3:
            if (desc & 2) == 0:
                return None
            return (desc & 0x0000FFFFFFFFF000) | (va & 0xFFF)
        cur = desc & 0x0000FFFFFFFFF000
    return None


def read_va_bytes(p, ttbr1_pa: int, va: int, size: int, tcr: int = 0) -> bytes:
    out = bytearray()
    cur = va
    left = size
    while left > 0:
        pa = walk_4k_pt(p, ttbr1_pa, cur, tcr)
        if pa is None:
            break
        chunk = min(left, 4096 - (cur & 0xFFF))
        out.extend(p.readmem(pa, chunk))
        cur += chunk
        left -= chunk
    return bytes(out)


def check_tsens(p, limit_c: float = 70.0) -> float:
    max_mc = -999999
    valid = 0
    for inst in range(4):
        srot_ctrl = p.read32(0x0C222000 + inst * 0x1000 + 4)
        mask = (srot_ctrl >> 3) & 0xFFFF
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
        raise RuntimeError(f"Thermal guard refused boot: valid={valid} max={max_mc / 1000.0:.1f} C")
    return max_mc / 1000.0


def verify_conv_mem(p, info: dict, ranges: list[tuple[int, int]]) -> None:
    raw = p.readmem(info["memory_map"], info["memory_map_size"])
    ds = info["memory_map_stride"]
    conv = []
    for off in range(0, info["memory_map_size"], ds):
        typ, _pad, phys, _virt, pages, _attr = struct.unpack_from("<IIQQQQ", raw, off)
        if typ == 7:
            conv.append((phys, phys + pages * 4096))
    for lo, hi in ranges:
        if not any(a <= lo and hi <= b for a, b in conv):
            raise RuntimeError(f"Range {lo:#x}..{hi:#x} not inside EfiConventionalMemory")


def capture_fb_png(p, fb_base: int, w: int, h: int, stride_px: int, out_png: Path, scale: int = 2) -> None:
    """Read downsampled OLED framebuffer (every `scale`-th row/col) to PNG cleanly over USB-C."""
    dw, dh = w // scale, h // scale
    rows = []
    row_bytes = stride_px * 4
    for y in range(0, h, scale):
        line = p.readmem(fb_base + y * row_bytes, w * 4)
        rgb = bytearray(1 + dw * 3)
        rgb[0] = 0
        for x in range(dw):
            s = x * scale * 4
            # BGRA -> RGB
            rgb[1 + x * 3] = line[s + 2]
            rgb[1 + x * 3 + 1] = line[s + 1]
            rgb[1 + x * 3 + 2] = line[s]
        rows.append(bytes(rgb))

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", dw, dh, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
        + chunk(b"IEND", b"")
    )
    out_png.write_bytes(png)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernel", required=True, type=Path, help="Path to sealed prelinked kernel.macho")
    ap.add_argument("--adt", required=True, type=Path, help="Path to kernel.macho.adt")
    ap.add_argument("--boot-args", default="-v serial=0 vc-text=1 timebase-hz=19200000 debug=0x14e acm_fastsim=1 smp=0 armcpu-spi-ipi=1 armcpu-self-ipi=1 window-auto=0 use_contiguous_hint=0")
    ap.add_argument("--timeout", type=float, default=12.0, help="EL2 PPI 26 watchdog timeout in seconds")
    ap.add_argument("--window-gib", type=int, default=6, help="Contiguous memory window size in GiB (<= 6)")
    ap.add_argument("--allow-smp", action="store_true", help="Allow PSCI_CPU_ON forwarding (Gate G1.2)")
    ap.add_argument("--skip-upload", action="store_true", help="Reuse kernel already uploaded at 0x880004000")
    ap.add_argument("--capture-fb", type=Path, help="Save downsampled OLED PNG after return")
    ap.add_argument("--msgbuf-out", type=Path, help="Save decoded XNU msgbuf text")
    ap.add_argument("--root-policies", type=Path, help="Optional signed VROOTB01 root-policies.bin for /chosen/memory-map/RootPolicies")
    ap.add_argument("--data-ramdisk", type=Path, help="Optional packed APFS Data seed (.dbr) for /chosen/memory-map/PackedRAMDisk")
    ap.add_argument("--trust-cache", type=Path, help="Optional trust cache bundle for /chosen/memory-map/TrustCache")
    ap.add_argument("--gpu-addon", type=Path, help="Optional NGPUADD2 bundle for /chosen/memory-map/GpuAddon")
    ap.add_argument("--q1n1-tools", type=Path, default=Path(os.environ.get("Q1N1_TOOLS", "")), help="Directory containing q1n1proxy.py (or set Q1N1_TOOLS)")
    ap.add_argument("--usb-lock", type=Path, default=Path(os.environ.get("Q1N1_USB_LOCK", "")), help="Optional exclusive flock path (or set Q1N1_USB_LOCK)")
    ap.add_argument("--build-only", action="store_true", help="Only compile & verify trampoline offline")
    args = ap.parse_args()

    tramp_blob = build_trampoline_bin()
    print(f"Trampoline built: {len(tramp_blob)} bytes (entry _sp11_unixnu_entry @ +0x0)")
    if args.build_only:
        return 0

    if not str(args.q1n1_tools) or not args.q1n1_tools.is_dir():
        raise SystemExit("Pass --q1n1-tools <path-to-q1n1/tools> or set Q1N1_TOOLS")

    kbytes = args.kernel.read_bytes()
    adt_bytes = args.adt.read_bytes()
    base_va, end_va, entry_va, segs = parse_macho_fileset(kbytes)
    msgbuf_sym = find_msgbuf_sym(args.kernel)
    print(f"Kernel Mach-O: base_va={base_va:#x} end_va={end_va:#x} entry_va={entry_va:#x} ({len(segs)} segs) _msgbufp={msgbuf_sym:#x}")

    # Align PhysicalBase to match (base_va & 0x1FFFFF) == 0x4000 inside SP11 high bank 0x880000000.
    phys_base = 0x880000000 + (base_va & 0x1FFFFF)
    window_size = args.window_gib << 30
    args_pa = align_up(phys_base + (end_va - base_va), 16384)
    tree_pa = args_pa + 4096

    # Place DarwinBoot memory-map sidecars right after the ADT inside [phys_base, topOfKernelData)
    # so both phystokv() (TrustCache) and IOMemoryDescriptor (RootPolicies, PackedRAMDisk) work.
    sidecars: list[tuple[str, bytes]] = []
    if args.root_policies:
        sidecars.append(("RootPolicies", args.root_policies.read_bytes()))
    if args.data_ramdisk:
        sidecars.append(("PackedRAMDisk", args.data_ramdisk.read_bytes()))
    if args.trust_cache:
        sidecars.append(("TrustCache", args.trust_cache.read_bytes()))
    if args.gpu_addon:
        sidecars.append(("GpuAddon", args.gpu_addon.read_bytes()))

    # Reserve exact ADT size with placeholder 16-byte entries first so sidecar PAs are exact
    placeholder_mm = {key: bytes(16) for key, _ in sidecars}
    adt_probe = patch_adt(adt_bytes, {"kernel-ctrr-to-be-enabled": struct.pack("<I", 0)}, placeholder_mm)
    sidecar_cur = align_up(tree_pa + len(adt_probe), 16384)
    sidecar_plan: list[tuple[str, int, bytes]] = []
    memmap_props: dict[str, bytes] = {}
    for key, blob in sidecars:
        pa = align_up(sidecar_cur, 16384)
        sidecar_plan.append((key, pa, blob))
        memmap_props[key] = struct.pack("<QQ", pa, len(blob))
        sidecar_cur = pa + len(blob)

    adt_bytes = patch_adt(adt_bytes, {"kernel-ctrr-to-be-enabled": struct.pack("<I", 0)}, memmap_props)
    assert len(adt_bytes) == len(adt_probe), "ADT size changed after patching sidecar addresses"

    used = align_up(sidecar_cur - phys_base, 16384)
    entry_pa = phys_base + (entry_va - base_va)
    cfg_pa = 0xA29000000  # disjoint scratch inside EfiConventionalMemory

    sys.path.insert(0, str(args.q1n1_tools))
    import q1n1proxy as qp  # noqa: E402

    lock_fd = None
    if str(args.usb_lock):
        lock_fd = os.open(str(args.usb_lock), os.O_CREAT | os.O_RDWR, 0o666)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
    try:
        p = qp.connect(serial=qp.SP11_SERIAL)
        info = p.bootinfo()
        temp_c = check_tsens(p, limit_c=70.0)
        verify_conv_mem(p, info, [(phys_base, phys_base + window_size), (cfg_pa, cfg_pa + 0x10000)])
        fb_base = info["fb_base"]
        fb_w, fb_h = info["fb_width"], info["fb_height"]
        fb_stride = info.get("fb_stride", fb_w)
        print(f"SP11 Q1N1 ready: EL={info['current_el']} TSENS={temp_c:.1f}C fb={fb_base:#x} ({fb_w}x{fb_h}) stage={info['stage_base']:#x}", flush=True)

        # 1. Upload trampoline to stage_base & run 1 ms pre-flight check (0x1002)
        tramp_pa = info["stage_base"]
        p.writemem(tramp_pa, tramp_blob)
        p.request(0x308, tramp_pa, len(tramp_blob))
        p.request(0x309, tramp_pa, len(tramp_blob))
        p.request(0x300)  # P_IC_IALLUIS
        probe = p.call(tramp_pa, 0, timeout=5)
        if probe != 0x1002:
            raise RuntimeError(f"Trampoline pre-flight failed: got {probe:#x}, want 0x1002")
        print("Trampoline pre-flight PASS (0x1002)!", flush=True)

        # 2. Upload Mach-O segments into SP11 high bank (skipping zero-only regions)
        if not args.skip_upload:
            t0 = time.monotonic()
            total_sent = 0
            step = 1 << 20
            zero_span = (end_va - base_va + 0x3FFF) & ~0x3FFF
            for zoff in range(0, zero_span, 4 << 20):
                p.memset8(phys_base + zoff, 0, min(4 << 20, zero_span - zoff))
            for vmaddr, vmsize, fileoff, filesize in segs:
                if filesize == 0:
                    continue
                seg_pa = phys_base + (vmaddr - base_va)
                off = 0
                while off < filesize:
                    n = min(step, filesize - off)
                    blk = kbytes[fileoff + off:fileoff + off + n]
                    if any(blk):
                        p.writemem(seg_pa + off, blk)
                        total_sent += n
                    off += n
            dt = max(time.monotonic() - t0, 1e-3)
            print(f"Uploaded {total_sent >> 20} MiB non-zero kernel segments to {phys_base:#x} in {dt:.1f}s ({(total_sent / (1<<20))/dt:.1f} MiB/s)", flush=True)

        # 2b. Upload DarwinBoot memory-map sidecars right after ADT inside [phys_base, topOfKernelData)
        for key, pa, blob in sidecar_plan:
            t_sc = time.monotonic()
            step = 1 << 20
            for off in range(0, len(blob), step):
                p.writemem(pa + off, blob[off:off + step])
            p.request(0x308, pa, len(blob))
            print(f"Uploaded sidecar {key}: {len(blob)} B to {pa:#x} in {time.monotonic() - t_sc:.1f}s", flush=True)

        # 3. Build DARWIN_BOOT_ARGS (0x480 bytes) + upload ADT
        ba = bytearray(0x480)
        struct.pack_into("<HHI", ba, 0x00, 2, 2, 0)              # Revision=2, Version=2
        struct.pack_into("<4Q", ba, 0x08, base_va, phys_base, window_size, phys_base + used)
        struct.pack_into("<6Q", ba, 0x28, fb_base, 1, fb_stride * 4, fb_w, fb_h, 32)
        struct.pack_into("<QQ", ba, 0x58, 0, base_va + (tree_pa - phys_base))  # MachineType=0, DeviceTree VA
        struct.pack_into("<I", ba, 0x68, len(adt_bytes))
        cmd_b = args.boot_args.encode("ascii")
        if len(cmd_b) >= 1024:
            raise ValueError("boot-args exceeds 1023 bytes")
        ba[0x6C:0x6C + len(cmd_b)] = cmd_b
        struct.pack_into("<Q", ba, 0x478, window_size)           # MemorySizeActual
        p.writemem(args_pa, bytes(ba))
        p.writemem(tree_pa, adt_bytes)

        # 4. Build sp11_ux_cfg and launch!
        timeout_ticks = int(args.timeout * 19_200_000)
        flags = 1 if args.allow_smp else 0
        cfg = bytearray(0x100)
        struct.pack_into(
            "<10Q", cfg, 0,
            UX_CFG_MAGIC, entry_pa, args_pa, phys_base, used,
            fb_base, timeout_ticks, 0x17000000, 0x17090000, flags,
        )
        p.writemem(cfg_pa, bytes(cfg))
        p.request(0x308, cfg_pa, len(cfg))

        print(f"=== Launching 4 KiB UniXNU on LIVE SP11 (timeout={args.timeout}s, boot-args='{args.boot_args}') ===", flush=True)
        ret = p.call(tramp_pa, cfg_pa, timeout=max(30, int(args.timeout) + 20))
        print(f"=== Returned cleanly to Q1N1-CDC! ret={ret:#x} ===", flush=True)

        p.request(0x30A, cfg_pa, 0x100)  # P_DC_IVAC
        out = struct.unpack("<32Q", p.readmem(cfg_pa, 0x100))
        reason = out[10]
        dt_s = (out[12] - out[11]) / 19_200_000.0 if out[12] >= out[11] else 0.0
        print(f"  stop_reason = {reason} ({STOP_NAMES.get(reason, 'unknown')})  elapsed={dt_s:.3f}s")
        print(f"  irq_count   = {out[13]}  last_intid={out[30]}  smc_count={out[14]}  last_smc_x0={out[15]:#x}")
        print(f"  EL2: ELR={out[16]:#018x} ESR={out[17]:#010x} FAR={out[18]:#018x} SPSR={out[19]:#x}")
        print(f"  EL1: SCTLR={out[20]:#010x} TCR={out[21]:#018x} TTBR0={out[22]:#018x} TTBR1={out[23]:#018x}")
        print(f"       ELR={out[24]:#018x} ESR={out[25]:#010x} FAR={out[26]:#018x} VBAR={out[27]:#018x} SP={out[28]:#018x} CNTV_CTL={out[29]:#x}")

        tcr = out[21]
        ttbr1 = out[23]
        if ttbr1 and msgbuf_sym:
            ptr_raw = read_va_bytes(p, ttbr1, msgbuf_sym, 8, tcr)
            if len(ptr_raw) == 8:
                msgbuf_va = struct.unpack("<Q", ptr_raw)[0]
                print(f"  _msgbufp -> {msgbuf_va:#x}")
                if msgbuf_va:
                    hdr_raw = read_va_bytes(p, ttbr1, msgbuf_va, 24, tcr)
                    if len(hdr_raw) == 24:
                        magic, sz, bufx, bufr, bufc = struct.unpack("<IIIIQ", hdr_raw)
                        print(f"  msgbuf: magic={magic:#x} size={sz} bufx={bufx} bufc={bufc:#x}")
                        if magic == 0x63061 and bufc and 0 < bufx <= 131072:
                            txt = read_va_bytes(p, ttbr1, bufc, min(bufx, 65536), tcr).decode("utf-8", errors="replace")
                            print("=== LIVE SP11 4 KiB XNU MSGBUF ===")
                            print(txt)
                            if args.msgbuf_out:
                                args.msgbuf_out.write_text(txt, encoding="utf-8")

        if args.capture_fb:
            capture_fb_png(p, fb_base, fb_w, fb_h, fb_stride, args.capture_fb, scale=2)
            print(f"Saved OLED framebuffer capture: {args.capture_fb}")

        post_temp = check_tsens(p, limit_c=85.0)
        print(f"Post-run TSENS max={post_temp:.1f} C")
    finally:
        if lock_fd is not None:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            os.close(lock_fd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
