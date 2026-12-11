#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build UniXNU verified source storage runtime backed by SP11 Samsung NVMe Entry #6.

Adapts UniXNU's pinned ShengUfs + NativeRamBlock + VerifiedRoot + SourceStorage
stack to route all 4 KiB root/store I/O through SP11NvmeRootTransport (PCIe6a
Samsung NVMe, hard-fenced exclusively to GPT Entry #6 'userdata' so Entries #1..#5
Windows and Snapintosh macOS stay strictly unwritable).
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

TREE = Path(__file__).resolve().parents[1]
DEVICE = Path(os.environ["UNIXNU_DEVICE"])
REFERENCE = Path(os.environ["SP11_STORAGE_REFERENCE"])
OUTPUT = TREE / "build/sp11-nvme-storage-sources"
POLICY_LIMIT = 144 * 1024 * 1024


def replace(source: str, old: str, new: str) -> str:
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one upstream anchor {old!r}")
    return source.replace(old, new, 1)


def body(source: str, signature: str, implementation: str) -> str:
    pattern = rf"(?m)^({re.escape(signature)}[^\n]*\n)\{{\n.*?^\}}"
    result, count = re.subn(
        pattern,
        lambda m: m[1] + "{\n" + implementation + "\n}",
        source,
        flags=re.S,
    )
    if count != 1:
        raise ValueError(f"Expected exactly one definition of {signature!r}")
    return result


def adapt_transport() -> None:
    upstream = TREE / "drivers/ShengUfs"
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for path in upstream.glob("*.h"):
        shutil.copyfile(path, OUTPUT / path.name)

    native = (upstream / "NativeUfs.cpp").read_text(encoding="utf-8")
    native = '#include "SP11NvmeRootTransport.h"\n' + native
    native = body(
        native,
        "static bool hostBringUp (",
        "  if (!sp11NvmeRootStart (why)) return false;\n  gHost.ready = true;\n  return true;",
    )
    native = body(
        native,
        'extern "C" unsigned native_ufs_store_gpt_check (',
        "  return sp11NvmeRootGptCheck ();",
    )
    native = body(
        native,
        "bool NativeUfs::start (",
        """  unsigned enabled = 0;
  if (!PE_parse_boot_argn ("sp11-nvme-root", &enabled, sizeof (enabled)) || enabled != 1 ||
      !OSDynamicCast (IOPlatformExpertDevice, provider) || !IOService::start (provider)) return false;
  return startRoot (provider);""",
    )
    (OUTPUT / "NativeUfs.cpp").write_text(native, encoding="utf-8")

    commands = (upstream / "RootCommands.h").read_text(encoding="utf-8")
    commands = body(
        commands,
        "static IOReturn hostRead4k (",
        "  return sp11NvmeRootRead4k (lun, lba, blocks, dst);",
    )
    commands = body(
        commands,
        "static IOReturn hostWrite4k (",
        "  if (!gHost.ready || !hostInWindow (lba, blocks)) return kIOReturnNotWritable;\n"
        "  return sp11NvmeRootWrite4k (lun, lba, blocks, src, fua);",
    )
    commands = body(
        commands,
        "static IOReturn hostSyncCache (",
        "  return sp11NvmeRootSyncCache ();",
    )
    (OUTPUT / "RootCommands.h").write_text(commands, encoding="utf-8")

    layout = (upstream / "RootLayout.h").read_text(encoding="utf-8")
    start = layout.index('  gRootDiagnostic.stage = "GPT header";')
    end = layout.index("  gRootDiagnostic.first = layout->userdataFirst;", start)
    layout = (
        layout[:start]
        + """  bzero (layout, sizeof (*layout));
  if (!sp11NvmeRootRange (&layout->userdataFirst, &layout->userdataLast, why)) return false;
"""
        + layout[end:]
    )
    (OUTPUT / "RootLayout.h").write_text(layout, encoding="utf-8")


def adapt_runtime() -> None:
    runtime = (REFERENCE / "package/SourceStorage.cpp").read_text(encoding="utf-8")
    start = runtime.index("// Starts the log writer")
    end = runtime.index("static const OSMetaClass *storageParent;", start)
    runtime = runtime[:start] + runtime[end:]
    runtime = runtime[: runtime.index("    // The UFS log area exists from here on")] + "}\n"
    runtime = runtime.replace('"SourceStorage: UFS ', '"SourceStorage: SP11 NVMe ')
    runtime = runtime.replace("startup_probe_start();", "")
    runtime = re.sub(r'startup_mark\("[^"]*"\);', "", runtime)
    runtime = runtime.replace("boot_reset_install_platform();", "")
    (OUTPUT / "SourceStorage.cpp").write_text(runtime, encoding="utf-8")

    policy = (REFERENCE / "package/SourceRootPolicies.cpp").read_text(encoding="utf-8")
    policy = replace(policy, "128ULL * 1024 * 1024", f"{POLICY_LIMIT}ULL")
    (OUTPUT / "SourceRootPolicies.cpp").write_text(policy, encoding="utf-8")


def main() -> None:
    adapt_transport()
    adapt_runtime()
    reference_builder = TREE / "scripts/build-sheng-source-storage.py"
    script = reference_builder.read_text(encoding="utf-8")
    script = replace(
        script,
        "    boot_log_defaults = out / 'BootLogDefaults.c'\n"
        "    boot_log_defaults.write_text(weak_defaults(device_source('BootLog.c')))\n",
        "",
    )
    first = script.index("    sources = [base,")
    last = script.index("    if args.check_inputs:", first)
    script = (
        script[:first]
        + """    nvme_dir = device / 'drivers/nvme'
    inc_dir = device / 'include'
    adapted = tree / 'build/sp11-nvme-storage-sources'
    reference = Path(os.environ['SP11_STORAGE_REFERENCE']) / 'package'
    includes += ['-I', str(nvme_dir), '-I', str(inc_dir), '-I', str(adapted), '-I', str(reference)]
    sources = [
        base,
        adapted / 'NativeUfs.cpp',
        ROOT / 'drivers/RamBlock/NativeRamBlock.cpp',
        adapted / 'SourceStorage.cpp',
        adapted / 'SourceRootPolicies.cpp',
        reference / 'SourceRootBinding.cpp',
        nvme_dir / 'SP11NvmeRootTransport.cpp',
        ROOT / 'kits/VerifiedRoot/src/verified_root.c',
        ROOT / 'kits/VerifiedRoot/adapters/xnu_crypto.c',
        anchor,
    ]
    latency = None
"""
        + script[last:]
    )
    script = replace(
        script,
        "        if source == base:\n",
        "        if source in (base, adapted / 'NativeUfs.cpp'):\n",
    )
    script = replace(
        script,
        "    (out / 'root-policies.bin').write_bytes(bundle)",
        f"    if len(bundle) > {POLICY_LIMIT}:\n"
        "        parser.error('Signed bundle exceeds SP11 handoff limit')\n"
        "    (out / 'root-policies.bin').write_bytes(bundle)",
    )
    sys.argv = [
        str(reference_builder),
        "--device",
        str(DEVICE),
        "--policy-dir",
        os.environ["SP11_ROOT_POLICIES"],
    ]
    exec(
        compile(script, str(reference_builder), "exec"),
        {"__name__": "__main__", "__file__": str(reference_builder)},
    )


if __name__ == "__main__":
    main()
