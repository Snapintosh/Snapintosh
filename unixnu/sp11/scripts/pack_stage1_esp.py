#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Assemble and verify a Stage 1 Surface Pro 11 UniXNU ESP directory (offline).

Produces a standalone FAT32-ready ESP tree containing:
  EFI/BOOT/BOOTAA64.EFI                 (UniXNU.efi boot manager)
  EFI/UniXNU/unixnu.toml                (Stage 1 menu: SP11 XNU + safe Reset)
  EFI/UniXNU/Payloads/DarwinBoot.efi    (DarwinBoot UEFI loader)
  EFI/UniXNU/Payloads/kernel.macho      (sealed 4 KiB ARM64e xnu-12377 fileset)
  EFI/UniXNU/Payloads/kernel.macho.adt  (Apple Device Tree from dts/sp11_denali.dts)
  manifest.json                         (SHA-256 inventory of every staged file)

Strictly offline: never writes to SP11 internal storage or accesses USB/q1n1.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

MH_MAGIC_64 = 0xFEEDFACF
CPU_TYPE_ARM64 = 0x0100000C
MH_EXECUTE = 2
MH_FILESET = 12


def verify_macho_header(kernel_path: Path) -> str:
    with kernel_path.open("rb") as f:
        magic, cpu_type, _sub, file_type = struct.unpack("<4I", f.read(16))
    if magic != MH_MAGIC_64 or cpu_type != CPU_TYPE_ARM64:
        raise SystemExit(f"Unsupported Mach-O header in {kernel_path}: magic={magic:#x} cpu={cpu_type:#x}")
    if file_type == MH_FILESET:
        return "MH_FILESET"
    if file_type == MH_EXECUTE:
        return "MH_EXECUTE"
    raise SystemExit(f"Unexpected Mach-O filetype {file_type} in {kernel_path}")


def build_unixnu_toml(title: str, kernel_args: str, single_core_args: str,
                      stage2_ro_args: str, include_parallel_menu: bool = False,
                      timeout: int = 3) -> str:
    lines = [
        "version = 1",
        "[boot]",
        f"timeout = {timeout}",
        'default = "sp11-stage1-1c"',
        "[kits]",
        "autoload = false",
        "[[driver]]",
        'path = "Payloads/DarwinBoot.efi"',
        "[[entry]]",
        'id = "sp11-stage1-1c"',
        f"title = {json.dumps(title + ' (Gate G1.1: 1-core)')}",
        'type = "xnu"',
        'path = "Payloads/kernel.macho"',
        f"args = {json.dumps(single_core_args)}",
        "[[entry]]",
        'id = "sp11-stage1-12c"',
        f"title = {json.dumps(title + ' (Gate G1.2: 12-core SMP)')}",
        'type = "xnu"',
        'path = "Payloads/kernel.macho"',
        f"args = {json.dumps(kernel_args)}",
        "[[entry]]",
        'id = "sp11-stage2-ro"',
        f"title = {json.dumps(title + ' (Stage 2: NVMe RO + SAM HID)')}",
        'type = "xnu"',
        'path = "Payloads/kernel.macho"',
        f"args = {json.dumps(stage2_ro_args)}",
        "[[entry]]",
        'id = "sp11-stage3-probe"',
        f"title = {json.dumps(title + ' (Stage 3: +120Hz/GPU/WiFi/BT /dev/cu.BLTH)')}",
        'type = "xnu"',
        'path = "Payloads/kernel.macho"',
        f"args = {json.dumps(stage2_ro_args + ' sp11-display=1 sp11-gpu=1 sp11-wifi=1 sp11-bt=1 bt-transport-override=1')}",
    ]
    if include_parallel_menu:
        lines.extend([
            "[[entry]]",
            'id = "q1n1-el2"',
            'title = "Q1N1 / Snapintosh EL2 (Stock macOS 27)"',
            'type = "efi"',
            'path = "\\\\EFI\\\\Q1N1\\\\slbounce.efi"',
            "[[entry]]",
            'id = "windows-11"',
            'title = "Windows 11"',
            'type = "efi"',
            'path = "\\\\EFI\\\\Microsoft\\\\Boot\\\\bootmgfw.efi"',
        ])
    lines.extend([
        "[[entry]]",
        'id = "reset"',
        'title = "Restart"',
        'type = "action"',
        'action = "reset"',
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unixnu-root", required=True, type=Path)
    parser.add_argument("--device-root", required=True, type=Path)
    parser.add_argument("--unixnu-out", required=True, type=Path)
    parser.add_argument("--unixnu-efi", required=True, type=Path)
    parser.add_argument("--darwinboot-efi", required=True, type=Path)
    parser.add_argument("--kernel", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--unique-chip-id", default="0x5350313158314530")
    parser.add_argument("--seal", action="store_true", help="Seal source-crypto kernel with boot-args")
    parser.add_argument("--include-parallel-menu", action="store_true",
                        help="Include parallel Q1N1 EL2 and Windows 11 UEFI boot entries")
    args = parser.parse_args(argv)

    unixnu_root = args.unixnu_root.resolve()
    device_root = args.device_root.resolve()
    out_dir = args.output_dir.resolve()
    esp_dir = out_dir / "esp"
    if esp_dir.exists():
        shutil.rmtree(esp_dir)

    boot_dir = esp_dir / "EFI" / "BOOT"
    payloads_dir = esp_dir / "EFI" / "UniXNU" / "Payloads"
    boot_dir.mkdir(parents=True, exist_ok=True)
    payloads_dir.mkdir(parents=True, exist_ok=True)

    macho_kind = verify_macho_header(args.kernel)

    # 1. Compile SP11 Denali DTS -> DTB using dtc with zero warnings.
    dts_path = device_root / "dts" / "sp11_denali.dts"
    dtb_path = out_dir / "sp11_denali.dtb"
    proc = subprocess.run(
        ["dtc", "-I", "dts", "-O", "dtb", "-i", str(dts_path.parent), "-o", str(dtb_path), str(dts_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or proc.stderr.strip():
        raise SystemExit(f"dtc failed or warned on {dts_path}: {proc.stderr.strip()}")

    # 2. Query resolved UniXNU board config and generate Apple Device Tree (ADT).
    status_raw = subprocess.check_output(
        [
            sys.executable,
            str(unixnu_root / "unixnu"),
            "status",
            "-D",
            str(device_root),
            "--out",
            str(args.unixnu_out.resolve()),
            "--json",
        ],
        text=True,
    )
    board_cfg = json.loads(status_raw)["board"]

    sys.path.insert(0, str(unixnu_root / "scripts"))
    from unixnu import devicetree  # noqa: E402

    adt_bytes = devicetree.generate(
        dtb_path,
        board_cfg,
        unique_chip_id=args.unique_chip_id,
        root_policies=False,
        data=False,
    )
    if not adt_bytes or len(adt_bytes) < 256:
        raise SystemExit(f"Generated ADT unexpectedly small: {len(adt_bytes)} bytes")

    # 3. Stage EFI binaries, kernel, and ADT sidecar.
    shutil.copy2(args.unixnu_efi, boot_dir / "BOOTAA64.EFI")
    shutil.copy2(args.darwinboot_efi, payloads_dir / "DarwinBoot.efi")
    kernel_dst = payloads_dir / "kernel.macho"
    shutil.copy2(args.kernel, kernel_dst)
    (payloads_dir / "kernel.macho.adt").write_bytes(adt_bytes)

    payload_cfg = board_cfg.get("payload", {})
    raw_args = [str(x) for x in payload_cfg.get("kernel_args", [])]
    smp_args = " ".join(raw_args)
    # Gate G1.1 single-core entry forces smp=0 while keeping all other Stage 1 flags identical.
    one_core_args = " ".join(("smp=0" if tok == "smp=1" else tok) for tok in raw_args)
    # Stage 2 opt-in entry enables read-only PCIe6a NVMe GPT verify + SAM UART2 HID/battery.
    stage2_ro_args = f"{smp_args} sp11-nvme=1 sp11-sam-hid=1"

    if args.seal:
        seal_script = unixnu_root / "scripts" / "seal-source-crypto-kernel.py"
        seal_env = dict(
            os.environ,
            UNIXNU_XNU_ARCH="arm64e",
            UNIXNU_IOS_VERSION=str(board_cfg.get("os", {}).get("ios_version", "27.0")),
        )
        subprocess.run(
            [sys.executable, str(seal_script), str(kernel_dst), "--kernel-args", one_core_args],
            env=seal_env,
            check=True,
        )

    title = payload_cfg.get("title", "UniXNU macOS 27 (Surface Pro 11 - Stage 1)")
    unixnu_toml = build_unixnu_toml(
        title=title,
        kernel_args=smp_args,
        single_core_args=one_core_args,
        stage2_ro_args=stage2_ro_args,
        include_parallel_menu=args.include_parallel_menu,
    )
    (esp_dir / "EFI" / "UniXNU" / "unixnu.toml").write_text(unixnu_toml, encoding="utf-8")

    # 4. Write deterministic SHA-256 manifest of all staged files.
    files = sorted(p for p in esp_dir.rglob("*") if p.is_file())
    hashes: dict[str, str] = {}
    sizes: dict[str, int] = {}
    for p in files:
        rel = p.relative_to(out_dir).as_posix()
        sizes[rel] = p.stat().st_size
        with p.open("rb") as f:
            hashes[rel] = hashlib.file_digest(f, "sha256").hexdigest()

    manifest = {
        "board": "surface-pro-11",
        "soc": "X1E80100",
        "hardware_status": "NOT RUN",
        "macho_kind": macho_kind,
        "sealed": bool(args.seal),
        "unique_chip_id": args.unique_chip_id,
        "boot_args_g1_1c": one_core_args,
        "boot_args_g1_12c": smp_args,
        "adt_bytes": len(adt_bytes),
        "files": sizes,
        "sha256": hashes,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Staged {len(files)} files into {esp_dir} (kernel={macho_kind}, ADT={len(adt_bytes)} bytes)")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
