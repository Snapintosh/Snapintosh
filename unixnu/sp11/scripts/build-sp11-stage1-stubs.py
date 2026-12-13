#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build minimal Stage 1 kernel link stubs for Surface Pro 11 (libSP11Stage1Stubs.a).

Provides the two platform hook symbols referenced by ArmCpu (when sleep=1) and
UniXNU's macos-27 parity patch during Stage 1 bring-up before power-management
sleep hooks are implemented:
  - arm64_platform_sleep_hook
  - native_exit_trace
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from kernel_target import TRIPLE, check_object

TREE_ROOT = Path(__file__).resolve().parents[1]
DEVICE_ROOT = Path(os.environ.get("UNIXNU_DEVICE", Path(__file__).resolve().parents[1])).resolve()
RECIPE = TREE_ROOT / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json"
OUT_DIR = TREE_ROOT / "build/sp11-stage1-stubs"

STUB_CPP = """/* SPDX-License-Identifier: MIT */
#include <stdint.h>

extern "C" {

/* ArmCpu writes &armcpuPlatformSleep when sleep=1; Stage 1 leaves hook NULL. */
void (*arm64_platform_sleep_hook)(int boot_cpu) = 0;

/* Referenced by UniXNU macOS 27 parity exit-trace hook. */
void native_exit_trace(int pid, const char *name, int status)
{
    (void)pid;
    (void)name;
    (void)status;
}

/* Fail-closed defaults for macos-owner-root-authenticated-open.patch when
 * CONFIG_XNU_OWNER_ROOT_TRUST=n (Stage 1A). Weak so bsd_init.o overrides when enabled. */
__attribute__((weak)) volatile int native_owner_root_accepted = 0;
__attribute__((weak)) volatile int32_t native_owner_root_mount_device = -1; /* NODEV */

}
"""

PMGR_HOOK_CPP = """/* SPDX-License-Identifier: MIT */
extern "C" {

/* Stage 2 & 3 opt-in attach entrypoints (dormant unless matching boot-args are passed). */
extern int sp11_power_install_platform(void) __attribute__((weak));
extern int sp11_nvme_service_attach(void) __attribute__((weak));
extern int sp11_sam_service_attach(void) __attribute__((weak));
extern int sp11_display_service_attach(void) __attribute__((weak));
extern int sp11_adreno_service_attach(void) __attribute__((weak));
extern int sp11_cpufreq_service_attach(void) __attribute__((weak));
extern int sp11_usb_service_attach(void) __attribute__((weak));
extern int sp11_bt_service_attach(void) __attribute__((weak));
extern int sp11_wifi_service_attach(void) __attribute__((weak));

void sheng_pmgr_run(void)
{
    if (sp11_power_install_platform) (void)sp11_power_install_platform();
    if (sp11_nvme_service_attach)    (void)sp11_nvme_service_attach();
    if (sp11_sam_service_attach)     (void)sp11_sam_service_attach();
    if (sp11_display_service_attach) (void)sp11_display_service_attach();
    if (sp11_adreno_service_attach)  (void)sp11_adreno_service_attach();
    if (sp11_cpufreq_service_attach) (void)sp11_cpufreq_service_attach();
    if (sp11_usb_service_attach)     (void)sp11_usb_service_attach();
    if (sp11_bt_service_attach)      (void)sp11_bt_service_attach();
    if (sp11_wifi_service_attach)    (void)sp11_wifi_service_attach();
}

}
"""


def build_compile_cmd(
    record: dict,
    src: Path,
    obj: Path,
    *,
    is_c: bool = False,
    extra_includes: list[Path] | None = None,
) -> list[str]:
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
    for inc in extra_includes or []:
        cmd.extend(["-I", str(inc)])
    cmd.extend(["-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter"])
    return cmd


def main() -> None:
    if not RECIPE.is_file():
        raise SystemExit(f"Missing XNU compile recipe: {RECIPE}")
    record = json.loads(RECIPE.read_text(encoding="utf-8").strip().rstrip(","))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    src = OUT_DIR / "sp11_stage1_stubs.cpp"
    obj = OUT_DIR / "sp11_stage1_stubs.o"
    src.write_text(STUB_CPP, encoding="utf-8")

    cmd = build_compile_cmd(record, src, obj)
    (OUT_DIR / "compile-command.json").write_text(json.dumps(cmd, indent=2) + "\n", encoding="utf-8")
    proc = subprocess.run(
        cmd,
        cwd=record["directory"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    (OUT_DIR / "compile.log").write_text(proc.stdout, encoding="utf-8")
    if proc.returncode != 0:
        raise SystemExit(proc.stdout[-3500:])

    check_object(obj.read_bytes(), "SP11Stage1Stubs")
    archive_objs = [obj]

    power_dir = DEVICE_ROOT / "drivers/power"
    for cname in ("sp11_power_core.c", "sp11_power_psci.c"):
        psrc = power_dir / cname
        if not psrc.is_file():
            raise SystemExit(f"Missing SP11 power source: {psrc}")
        pobj = OUT_DIR / f"{psrc.stem}.o"
        pcmd = build_compile_cmd(record, psrc, pobj, is_c=True, extra_includes=[power_dir])
        pproc = subprocess.run(
            pcmd,
            cwd=record["directory"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        (OUT_DIR / f"{psrc.stem}.compile.log").write_text(pproc.stdout, encoding="utf-8")
        if pproc.returncode != 0:
            raise SystemExit(f"Failed compiling {cname}:\n{pproc.stdout[-3500:]}")
        check_object(pobj.read_bytes(), psrc.stem)
        archive_objs.append(pobj)

    archive = OUT_DIR / "libSP11Stage1Stubs.a"
    archive.unlink(missing_ok=True)
    subprocess.run(["xcrun", "ar", "rcs", str(archive), *(str(o) for o in archive_objs)], check=True)
    subprocess.run(["xcrun", "nm", "-g", str(archive)], check=True)
    print(f"SP11Stage1Stubs: built {archive} ({TRIPLE})")

    # Build libShengPlatformPower.a at the path expected by XNU_SHENG_PMGR for Stage 2 opt-in attach.
    pmgr_dir = TREE_ROOT / "build/sheng-platform-power"
    pmgr_dir.mkdir(parents=True, exist_ok=True)
    pmgr_src = pmgr_dir / "sp11_pmgr_hook.cpp"
    pmgr_obj = pmgr_dir / "sp11_pmgr_hook.o"
    pmgr_src.write_text(PMGR_HOOK_CPP, encoding="utf-8")
    pmgr_cmd = build_compile_cmd(record, pmgr_src, pmgr_obj)
    p2 = subprocess.run(
        pmgr_cmd,
        cwd=record["directory"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    if p2.returncode != 0:
        raise SystemExit(p2.stdout[-3500:])
    check_object(pmgr_obj.read_bytes(), "SP11PmgrHook")
    pmgr_a = pmgr_dir / "libShengPlatformPower.a"
    pmgr_a.unlink(missing_ok=True)
    subprocess.run(["xcrun", "ar", "rcs", str(pmgr_a), str(pmgr_obj)], check=True)
    print(f"SP11PmgrHook: built {pmgr_a} ({TRIPLE})")


if __name__ == "__main__":
    main()
