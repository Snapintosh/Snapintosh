#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build Stage 2 static kernel archives for Surface Pro 11 (libSP11Nvme.a, libSP11SamHid.a).

Compiles freestanding C11 cores and IOKit C++ wrappers using XNU's exact
IOPlatformExpert.cpo.json arm64e compile record (-Wall -Wextra -Werror) and
audits every resulting Mach-O object via UniXNU's kernel_target.check_object().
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
OUT_DIR = TREE_ROOT / "build/sp11-stage2"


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


def make_archive(archive: Path, objs: list[Path]) -> None:
    archive.unlink(missing_ok=True)
    subprocess.run(["xcrun", "ar", "rcs", str(archive), *(str(o) for o in objs)], check=True)


def main() -> None:
    if not RECIPE.is_file():
        raise SystemExit(f"Missing XNU compile recipe: {RECIPE}")
    record = json.loads(RECIPE.read_text(encoding="utf-8").strip().rstrip(","))
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    inc_hw = DEVICE_ROOT / "include"
    nvme_dir = DEVICE_ROOT / "drivers" / "nvme"
    sam_dir = DEVICE_ROOT / "drivers" / "sam-hid"

    # 1. Build libSP11Nvme.a
    nvme_core_o = OUT_DIR / "sp11_nvme_core.o"
    nvme_svc_o = OUT_DIR / "SP11NvmeService.o"
    compile_unit(record, nvme_dir / "sp11_nvme_core.c", nvme_core_o, [inc_hw, nvme_dir], is_c=True)
    compile_unit(record, nvme_dir / "SP11NvmeService.cpp", nvme_svc_o, [inc_hw, nvme_dir], is_c=False)
    nvme_a = OUT_DIR / "libSP11Nvme.a"
    make_archive(nvme_a, [nvme_core_o, nvme_svc_o])
    print(f"SP11Nvme: built {nvme_a} ({TRIPLE})")

    # 2. Build libSP11SamHid.a
    sam_frame_o = OUT_DIR / "sam-frame.o"
    sam_parse_o = OUT_DIR / "sam-hid-parse.o"
    sam_mt2_o = OUT_DIR / "sam-mt2.o"
    sam_bus_o = OUT_DIR / "SP11SamBus.o"
    compile_unit(record, sam_dir / "sam-frame.c", sam_frame_o, [inc_hw, sam_dir], is_c=True)
    compile_unit(record, sam_dir / "sam-hid-parse.c", sam_parse_o, [inc_hw, sam_dir], is_c=True)
    compile_unit(record, sam_dir / "sam-mt2.c", sam_mt2_o, [inc_hw, sam_dir], is_c=True)
    compile_unit(record, sam_dir / "SP11SamBus.cpp", sam_bus_o, [inc_hw, sam_dir], is_c=False)
    sam_a = OUT_DIR / "libSP11SamHid.a"
    make_archive(sam_a, [sam_frame_o, sam_parse_o, sam_mt2_o, sam_bus_o])
    print(f"SP11SamHid: built {sam_a} ({TRIPLE})")


if __name__ == "__main__":
    main()
