#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build Stage 3 static kernel archives for Surface Pro 11:
  - libSP11Display.a (DPU 9.2 INTF_5 60<->120 Hz + DP3_AUX 12-bit PWM backlight)
  - libSP11Adreno.a  (Adreno X1-85 IB safety validator + TSENS thermal gate + ring)
  - libSP11BtUart.a  (Pure-MIT WCN7850 Bluetooth 5.4 GENI UART14 H4 driver)
  - libSP11Wifi.a    (WCN7850 Wi-Fi 7 PCIe4/MHI/QMI core)

Compiles every unit against XNU's exact IOPlatformExpert.cpo.json arm64e record
with -Wall -Wextra -Werror and audits every object via kernel_target.check_object().
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from kernel_target import TRIPLE, check_object

TREE_ROOT = Path(__file__).resolve().parents[1]
DEVICE_ROOT = Path(os.environ["UNIXNU_DEVICE"]).resolve()
RECIPE = TREE_ROOT / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json"
OUT_DIR = TREE_ROOT / "build/sp11-stage3"


def compile_unit(record: dict, src: Path, obj: Path, extra_includes: list[Path], is_c: bool) -> None:
    args = record["arguments"]
    cmd: list[str] = []
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == record["file"]:
            cmd.append(str(src))
        elif tok == "-o":
            cmd.extend(["-o", str(obj)])
            i += 1
        elif tok in ("-MF", "-MT"):
            i += 1
        elif tok in ("-MMD", "-MD"):
            pass
        elif is_c and tok == "-xc++":
            cmd.append("-xc")
        elif is_c and tok == "-x" and i + 1 < len(args) and args[i + 1] == "c++":
            cmd.extend(["-x", "c"])
            i += 1
        elif is_c and (tok.startswith("-std=c++") or tok.startswith("-std=gnu++") or
                       tok.startswith("-stdlib=") or tok.startswith("-fc++-") or
                       tok in ("--driver-mode=g++", "-fsized-deallocation",
                               "-fno-exceptions", "-fno-rtti", "-fapple-kext",
                               "-fstrict-vtable-pointers")):
            pass
        elif tok == "-Xclang" and i + 1 < len(args) and args[i + 1].startswith("-W"):
            i += 1
        elif not tok.startswith("-W"):
            cmd.append(tok)
        i += 1

    if is_c:
        cmd.append("-std=gnu11")
    for inc in extra_includes:
        cmd.extend(["-I", str(inc)])
    cmd.extend(["-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter"])
    if not is_c:
        cmd.extend([
            "-Wno-c99-designator",
            "-Wno-reorder-init-list",
            "-Wno-deprecated-enum-enum-conversion",
            "-Wno-deprecated-anon-enum-enum-conversion",
            "-Wno-unnecessary-virtual-specifier",
        ])

    proc = subprocess.run(
        cmd,
        cwd=record["directory"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    (OUT_DIR / f"{obj.stem}.compile.log").write_text(proc.stdout, encoding="utf-8")
    if proc.returncode != 0:
        raise SystemExit(f"Failed compiling {src.name}:\n{proc.stdout[-3500:]}")
    check_object(obj.read_bytes(), obj.stem)


def build_archive(record: dict, inc_hw: Path, subdir: str, lib_name: str, units: list[tuple[str, bool]]) -> None:
    d = DEVICE_ROOT / "drivers" / subdir
    objs: list[Path] = []
    for fname, is_c in units:
        src = (d / fname).resolve()
        obj = OUT_DIR / f"{src.stem}.o"
        incs = [inc_hw, d]
        if src.parent != d:
            incs.append(src.parent)
        compile_unit(record, src, obj, incs, is_c=is_c)
        objs.append(obj)
    archive = OUT_DIR / f"lib{lib_name}.a"
    archive.unlink(missing_ok=True)
    subprocess.run(["xcrun", "ar", "rcs", str(archive), *(str(o) for o in objs)], check=True)
    print(f"{lib_name}: built {archive} ({TRIPLE})")


def main() -> None:
    if not RECIPE.is_file():
        raise SystemExit(f"Missing XNU compile recipe: {RECIPE}")
    record = json.loads(RECIPE.read_text(encoding="utf-8").strip().rstrip(","))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    inc_hw = DEVICE_ROOT / "include"

    build_archive(record, inc_hw, "display", "SP11Display", [
        ("sp11_display_core.c", True),
        ("SP11DisplayService.cpp", False),
        ("../usb/sp11_usb_core.c", True),
    ])
    build_archive(record, inc_hw, "gpu", "SP11Adreno", [
        ("sp11_adreno_core.c", True),
        ("sp11_adreno_gmu.c", True),
        ("SP11AdrenoService.cpp", False),
        ("../cpufreq/sp11_cpufreq_core.c", True),
        ("../cpufreq/SP11CpuFreqService.cpp", False),
    ])
    build_archive(record, inc_hw, "bluetooth", "SP11BtUart", [
        ("sp11_bt_uart14.c", True),
        ("sp11_bt_tty.c", True),
        ("SP11BtService.cpp", False),
    ])
    build_archive(record, inc_hw, "wifi", "SP11Wifi", [
        ("sp11_wcn7850_core.c", True),
        ("sp11_wcn7850_mhi.c", True),
        ("SP11WifiService.cpp", False),
    ])


if __name__ == "__main__":
    main()
