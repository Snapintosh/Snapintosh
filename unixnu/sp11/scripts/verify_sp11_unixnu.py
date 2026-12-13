#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline verifier and host prerequisite checker for the SP11 UniXNU 4 KiB port.

Strictly offline: never accesses USB, q1n1, SP11 hardware, or internal NVMe.

Usage:
    python3 unixnu/sp11/scripts/verify_sp11_unixnu.py --check-all
    python3 unixnu/sp11/scripts/verify_sp11_unixnu.py --check-host-prereqs
    python3 unixnu/sp11/scripts/verify_sp11_unixnu.py --check-all --json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SP11_DIR = REPO_ROOT / "unixnu" / "sp11"
DEFAULT_PORT_DOC = REPO_ROOT / "docs" / "SP11-UNIXNU-PORT.md"

ALLOWED_PORTING_STATUSES = {
    "planned",
    "implemented",
    "host-verified",
    "device-verified",
    "not-applicable",
}
REQUIRED_PORTING_AREAS = {
    "configuration",
    "firmware",
    "cpu",
    "memory",
    "storage",
    "display",
    "input",
    "gpu",
    "network",
    "bluetooth",
    "audio",
    "power",
    "packaging",
    "diagnostics",
}
FORBIDDEN_SUFFIXES = (
    ".ipsw",
    ".dmg",
    ".im4p",
    ".img4",
    ".macho",
    ".kc",
    ".mbn",
    ".fw",
    ".tlv",
    ".pem",
    ".key",
    ".p12",
)
FORBIDDEN_PATTERNS = (
    (re.compile(r"/Users/[A-Za-z0-9._-]+"), "personal macOS home path"),
    (re.compile(r"/home/[A-Za-z0-9._-]+"), "personal Linux home path"),
    (re.compile(r'#include\s*[<"][^>"]*26A428\.h[>"]'), "reconstructed Apple 26A428 header include"),
    (re.compile(r"sp11-q1n1-usb\.lock"), "live hardware lock reference"),
)
MAX_FILE_BYTES = 50 * 1024
MAX_FILE_LINES = 1500
STAGE1_MEM_CAP_BYTES = 0x180000000  # 6 GiB 4 KiB bootstrap table pool ceiling
EXPECTED_MPIDRS = [
    0x00000, 0x00100, 0x00200, 0x00300,
    0x10000, 0x10100, 0x10200, 0x10300,
    0x20000, 0x20100, 0x20200, 0x20300,
]


class CheckResult:
    def __init__(self, name: str, status: str, detail: str = "") -> None:
        self.name = name
        self.status = status  # PASS, FAIL, SKIP
        self.detail = detail

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


def parse_hw_map_macros(hw_map_path: Path) -> dict[str, int]:
    """Extract numeric #define macros from sp11_hw_map.h."""
    text = hw_map_path.read_text(encoding="utf-8")
    macros: dict[str, int] = {}
    pat = re.compile(
        r"^\s*#define\s+(SP11_[A-Z0-9_]+)\s+(?:UINT(?:32|64)_C\()?(0x[0-9A-Fa-f]+|[0-9]+)[uUlL]*\)?",
        re.MULTILINE,
    )
    for m in pat.finditer(text):
        macros[m.group(1)] = int(m.group(2), 0)
    return macros


def parse_dts_node_regs(dts_text: str) -> dict[str, list[tuple[int, int]]]:
    """Parse 2-cell (addr, size) reg tuples per leaf node in sp11_denali.dts."""
    nodes: dict[str, list[tuple[int, int]]] = {}
    node_pat = re.compile(r"(?:[A-Za-z0-9_]+:\s*)?([A-Za-z0-9_,-]+@[0-9A-Fa-f]+)\s*\{([^{}]*)\}", re.DOTALL)
    reg_pat = re.compile(r"\breg\s*=\s*([^;]+);")
    pair_pat = re.compile(r"<\s*(0x[0-9A-Fa-f]+|[0-9]+)\s+(0x[0-9A-Fa-f]+|[0-9]+)"
                          r"(?:\s+(0x[0-9A-Fa-f]+|[0-9]+)\s+(0x[0-9A-Fa-f]+|[0-9]+))?\s*>")
    for m in node_pat.finditer(dts_text):
        name, body = m.group(1), m.group(2)
        rm = reg_pat.search(body)
        if not rm:
            continue
        tuples: list[tuple[int, int]] = []
        for pm in pair_pat.finditer(rm.group(1)):
            a_hi, a_lo = int(pm.group(1), 0), int(pm.group(2), 0)
            addr = (a_hi << 32) | a_lo
            if pm.group(3) is not None and pm.group(4) is not None:
                s_hi, s_lo = int(pm.group(3), 0), int(pm.group(4), 0)
                size = (s_hi << 32) | s_lo
            else:
                size = 0
            tuples.append((addr, size))
        nodes[name] = tuples
    return nodes


def verify_board_toml(sp11_dir: Path) -> CheckResult:
    path = sp11_dir / "board.toml"
    if not path.is_file():
        return CheckResult("board_toml", "FAIL", f"missing {path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return CheckResult("board_toml", "FAIL", f"TOML parse error: {exc}")

    errors: list[str] = []
    if data.get("schema_version") != 2:
        errors.append(f"schema_version must be 2, got {data.get('schema_version')!r}")

    board = data.get("board", {})
    if board.get("name") != "surface-pro-11":
        errors.append(f"board.name must be 'surface-pro-11', got {board.get('name')!r}")
    if board.get("soc") != "X1E80100":
        errors.append(f"board.soc must be 'X1E80100', got {board.get('soc')!r}")

    payload = data.get("payload", {})
    kargs = payload.get("kernel_args", [])
    required_args = {
        "timebase-hz=19200000",
        "vc-text=1",
        "window-auto=0",
        "use_contiguous_hint=0",
        "armcpu-spi-ipi=1",
    }
    missing = sorted(required_args - set(kargs))
    if missing:
        errors.append(f"missing required Stage 1 kernel_args: {missing}")

    # Verify boot-args fit DarwinBoot's 1000-byte ASCII CommandLine ceiling.
    joined_args = " ".join(kargs)
    if len(joined_args.encode("ascii", errors="strict")) > 1000:
        errors.append(f"kernel_args length {len(joined_args)} exceeds DarwinBoot 1000-byte cap")

    adt = payload.get("adt", {})
    mem_raw = adt.get("owned_memory_size")
    try:
        mem_bytes = int(mem_raw, 0) if isinstance(mem_raw, str) else int(mem_raw)
    except Exception:
        errors.append(f"invalid owned_memory_size: {mem_raw!r}")
        mem_bytes = -1
    if mem_bytes <= 0 or mem_bytes > STAGE1_MEM_CAP_BYTES or (mem_bytes % (2 << 20)) != 0:
        errors.append(
            f"owned_memory_size {mem_raw!r} must be a 2 MiB multiple in (0, 6 GiB] for 4 KiB bootstrap tables"
        )
    if adt.get("psci_method") != "smc":
        errors.append(f"payload.adt.psci_method must be 'smc', got {adt.get('psci_method')!r}")

    if errors:
        return CheckResult("board_toml", "FAIL", "; ".join(errors))
    return CheckResult("board_toml", "PASS", f"schema v2 valid, mem={mem_bytes:#x}, {len(kargs)} kernel_args")


def verify_porting_toml(sp11_dir: Path) -> CheckResult:
    path = sp11_dir / "porting.toml"
    if not path.is_file():
        return CheckResult("porting_toml", "FAIL", f"missing {path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return CheckResult("porting_toml", "FAIL", f"TOML parse error: {exc}")

    errors: list[str] = []
    if data.get("schema_version") != 1:
        errors.append(f"schema_version must be 1, got {data.get('schema_version')!r}")

    areas = data.get("area", [])
    seen: set[str] = set()
    hex40 = re.compile(r"^[0-9a-f]{40}$")
    for area in areas:
        aid = area.get("id")
        if aid in seen:
            errors.append(f"duplicate area id {aid!r}")
        seen.add(aid)
        status = area.get("status")
        if status not in ALLOWED_PORTING_STATUSES:
            errors.append(f"area {aid!r} invalid status {status!r}")
        evidence = area.get("evidence", [])
        if status in {"host-verified", "device-verified"} and not evidence:
            errors.append(f"area {aid!r} claims {status!r} with empty evidence[]")
        for ev in evidence:
            rev = ev.get("revision")
            if rev is not None and not hex40.match(str(rev)):
                errors.append(f"area {aid!r} evidence revision {rev!r} is not 40-char lowercase hex")

    missing_areas = sorted(REQUIRED_PORTING_AREAS - seen)
    if missing_areas:
        errors.append(f"missing porting.toml areas: {missing_areas}")

    if errors:
        return CheckResult("porting_toml", "FAIL", "; ".join(errors))
    return CheckResult("porting_toml", "PASS", f"schema v1 valid, {len(areas)} areas, evidence discipline intact")


def verify_feeds_and_defconfig(sp11_dir: Path) -> CheckResult:
    errors: list[str] = []
    feeds_path = sp11_dir / "feeds.toml"
    defcfg_path = sp11_dir / "configs" / "sp11_macos_defconfig"
    if not feeds_path.is_file():
        errors.append(f"missing {feeds_path}")
    else:
        try:
            feeds = tomllib.loads(feeds_path.read_text(encoding="utf-8"))
            sources = feeds.get("source", [])
            hex40 = re.compile(r"^[0-9a-f]{40}$")
            if not sources:
                errors.append("feeds.toml has no [[source]] entries")
            for src in sources:
                commit = src.get("commit", "")
                if not hex40.match(commit):
                    errors.append(f"feed {src.get('name')!r} commit {commit!r} must be 40-char hex")
        except Exception as exc:
            errors.append(f"feeds.toml parse error: {exc}")

    if not defcfg_path.is_file():
        errors.append(f"missing {defcfg_path}")
    else:
        cfg_lines = defcfg_path.read_text(encoding="utf-8").splitlines()
        kv: dict[str, str] = {}
        for line in cfg_lines:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if "=" in s:
                k, v = s.split("=", 1)
                kv[k.strip()] = v.strip()
        for must_y in ("CONFIG_XNU_ARM_DT_PLATFORM", "CONFIG_XNU_ARMCPU", "CONFIG_XNU_SOURCE_CORECRYPTO14"):
            if kv.get(must_y) != "y":
                errors.append(f"defconfig {must_y} must be 'y', got {kv.get(must_y)!r}")
        for must_n in (
            "CONFIG_XNU_NATIVE_ADRENO",
            "CONFIG_SP11_NVME_PCIE6A",
            "CONFIG_SP11_SAM_UART2_HID",
            "CONFIG_SP11_WCN7850_WIFI",
            "CONFIG_SP11_WCN7850_BT",
            "CONFIG_SP11_QCA_BLUETOOTH_GPL",
        ):
            if kv.get(must_n) != "n":
                errors.append(f"defconfig Stage 2/3 opt-in {must_n} must default to 'n', got {kv.get(must_n)!r}")
        uuid_val = kv.get("CONFIG_XNU_OWNER_DATA_VOLUME_UUID", "").strip('"')
        if uuid_val != "00000000-0000-0000-0000-000000000000":
            errors.append("defconfig CONFIG_XNU_OWNER_DATA_VOLUME_UUID must stay zeroed placeholder in Git")

    if errors:
        return CheckResult("feeds_and_defconfig", "FAIL", "; ".join(errors))
    return CheckResult("feeds_and_defconfig", "PASS", "feeds pinned at 40-hex commits; Stage 2/3 flags default-off")


def verify_manifest_and_licenses(sp11_dir: Path) -> CheckResult:
    path = sp11_dir / "patches" / "manifest.json"
    if not path.is_file():
        return CheckResult("manifest_licenses", "FAIL", f"missing {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return CheckResult("manifest_licenses", "FAIL", f"JSON parse error: {exc}")

    errors: list[str] = []
    if data.get("schema_version") != 1:
        errors.append(f"manifest schema_version must be 1, got {data.get('schema_version')!r}")
    items = data.get("items", [])
    if not items:
        errors.append("manifest has no items")

    ids: set[str] = set()
    stages_seen: set[int] = set()
    for item in items:
        iid = item.get("id", "<missing>")
        if iid in ids:
            errors.append(f"duplicate manifest item id {iid!r}")
        ids.add(iid)
        stage = item.get("stage")
        if stage not in (0, 1, 2, 3):
            errors.append(f"item {iid}: invalid stage {stage!r}")
        else:
            stages_seen.add(stage)

        lic = str(item.get("license", ""))
        boundary = str(item.get("license_boundary", ""))
        gate = str(item.get("gate", ""))

        # Strict license isolation: GPL items must never be default-on or permissive-classified.
        if "GPL" in lic.upper():
            if boundary != "gpl-isolated-opt-in":
                errors.append(f"item {iid}: GPL license {lic!r} must use boundary 'gpl-isolated-opt-in', got {boundary!r}")
            if not gate.startswith("opt-in:"):
                errors.append(f"item {iid}: GPL license {lic!r} must be opt-in, got gate {gate!r}")

        # APSL kernel patches must use apsl-kernel-patch boundary.
        if "APSL" in lic.upper() and boundary != "apsl-kernel-patch":
            errors.append(f"item {iid}: APSL item must use boundary 'apsl-kernel-patch', got {boundary!r}")

        # Stage 2/3 items must be opt-in by default so Stage 1 stays clean.
        if stage in (2, 3) and not gate.startswith("opt-in:"):
            errors.append(f"item {iid}: Stage {stage} item must be opt-in, got gate {gate!r}")

    for req_stage in (1, 2, 3):
        if req_stage not in stages_seen:
            errors.append(f"manifest missing entries for Stage {req_stage}")

    if errors:
        return CheckResult("manifest_licenses", "FAIL", "; ".join(errors))
    return CheckResult("manifest_licenses", "PASS", f"{len(items)} items verified across Stages 1-3; GPL/APSL boundaries clean")


def verify_dts_and_hw_map(sp11_dir: Path) -> CheckResult:
    dts_path = sp11_dir / "dts" / "sp11_denali.dts"
    hw_path = sp11_dir / "include" / "sp11_hw_map.h"
    board_path = sp11_dir / "board.toml"
    for p in (dts_path, hw_path, board_path):
        if not p.is_file():
            return CheckResult("dts_hw_map", "FAIL", f"missing {p}")

    dts_text = dts_path.read_text(encoding="utf-8")
    macros = parse_hw_map_macros(hw_path)
    nodes = parse_dts_node_regs(dts_text)
    board = tomllib.loads(board_path.read_text(encoding="utf-8"))

    errors: list[str] = []

    # 1. Verify all 12 Hamoa Oryon v1 CPU MPIDRs.
    cpu_mpidrs = []
    for name, regs in nodes.items():
        if name.startswith("cpu@"):
            cpu_mpidrs.append(regs[0][0])
    if sorted(cpu_mpidrs) != EXPECTED_MPIDRS:
        errors.append(f"DTS CPU MPIDRs {sorted(hex(x) for x in cpu_mpidrs)} != expected 12-core Hamoa set")

    # 2. Verify timebase, PSCI, and unixnu,adt-name = "intc".
    if f"timebase-frequency = <{macros.get('SP11_CNTFRQ_HZ')}>;" not in dts_text:
        errors.append("DTS timebase-frequency does not match SP11_CNTFRQ_HZ (19200000)")
    if 'unixnu,adt-name = "intc";' not in dts_text:
        errors.append('DTS intc node missing unixnu,adt-name = "intc"')
    if 'method = "smc";' not in dts_text:
        errors.append('DTS psci node missing method = "smc"')
    if "redistributor-stride = <0x0 0x40000>;" not in dts_text:
        errors.append("DTS intc node missing redistributor-stride = <0x0 0x40000>")

    # 3. Cross-check every key peripheral base address between DTS and sp11_hw_map.h.
    expected_node_addrs = {
        "memory@880000000": [(macros.get("SP11_DRAM_HIGH_BASE"), int(board["payload"]["adt"]["owned_memory_size"], 0))],
        "interrupt-controller@17000000": [
            (macros.get("SP11_GICD_BASE"), macros.get("SP11_GICD_SIZE")),
            (macros.get("SP11_GICR_BASE"), 0x300000),
        ],
        "msi-controller@17040000": [(macros.get("SP11_GIC_ITS_BASE"), macros.get("SP11_GIC_ITS_SIZE"))],
        "thermal-sensor@c222000": [(macros.get("SP11_TSENS_SROT_BASE"), 0x4000), (macros.get("SP11_TSENS_TM_BASE"), 0x4000)],
        "cpucp-perf@17430000": [(macros.get("SP11_CPUCP_SCMI_PAGE_BASE"), macros.get("SP11_CPUCP_SCMI_PAGE_SIZE"))],
        "iommu@15000000": [(macros.get("SP11_APPS_SMMU_BASE"), macros.get("SP11_APPS_SMMU_SIZE"))],
        "iommu@15400000": [(macros.get("SP11_PCIE_SMMU_BASE"), macros.get("SP11_PCIE_SMMU_SIZE"))],
        "usb@a600000": [(macros.get("SP11_USB_1_SS0_BASE"), macros.get("SP11_USB_1_SS0_SIZE"))],
        "usb@a800000": [(macros.get("SP11_USB_1_SS1_BASE"), macros.get("SP11_USB_1_SS1_SIZE"))],
        "pcie-ecam@70000000": [(macros.get("SP11_NVME_ECAM_BASE"), macros.get("SP11_NVME_ECAM_SIZE"))],
        "sam-uart-hid@b88000": [(macros.get("SP11_SAM_UART2_BASE"), macros.get("SP11_SAM_UART2_SIZE"))],
        "gpu@3d00000": [
            (macros.get("SP11_GPU_BASE"), macros.get("SP11_GPU_SIZE")),
            (macros.get("SP11_GPU_RSCC_BASE"), macros.get("SP11_GPU_RSCC_SIZE")),
            (macros.get("SP11_GPU_GMU_BASE"), macros.get("SP11_GPU_GMU_SIZE")),
            (macros.get("SP11_GPU_CX_MISC_BASE"), macros.get("SP11_GPU_CX_MISC_SIZE")),
        ],
        "iommu@3da0000": [(macros.get("SP11_GPU_SMMU_BASE"), macros.get("SP11_GPU_SMMU_SIZE"))],
        "display-subsystem@ae00000": [
            (macros.get("SP11_MDSS_BASE"), 0x1000),
            (macros.get("SP11_DPU_CTL0_BASE"), 0x1000),
            (macros.get("SP11_DPU_INTF5_BASE"), 0x1000),
            (macros.get("SP11_MDSS_DP3_BASE"), 0x1000),
        ],
        "pcie-ecam@7c000000": [(macros.get("SP11_WIFI_ECAM_BASE"), macros.get("SP11_WIFI_ECAM_SIZE"))],
        "serial@a98000": [(macros.get("SP11_BT_UART14_BASE"), macros.get("SP11_BT_UART14_SIZE"))],
    }
    for node_name, want_regs in expected_node_addrs.items():
        got = nodes.get(node_name)
        if got != want_regs:
            errors.append(f"node {node_name}: DTS reg={got} != hw_map={want_regs}")

    # 4. Verify hardware safety & display/GPU invariants in sp11_hw_map.h.
    if macros.get("SP11_GPU_MAX_CP_MEMCPY", 0) > (1 << 20):
        errors.append("SP11_GPU_MAX_CP_MEMCPY exceeds 1 MiB hardware safety limit")
    vtot60 = macros.get("SP11_DISP_60HZ_VTOTAL", 0)
    vtot120 = macros.get("SP11_DISP_120HZ_VTOTAL", 0)
    vstart120 = macros.get("SP11_DISP_120HZ_VSTART", 0)
    height = macros.get("SP11_DISP_HEIGHT", 0)
    if vtot60 != 2 * vtot120 or vtot120 <= 0 or (vstart120 + height) > vtot120:
        errors.append(f"invalid 60/120 Hz display timing macros: 60={vtot60}, 120={vtot120}, vstart={vstart120}, h={height}")
    if macros.get("SP11_GPU_CHIP_ID") != 0x43050C01:
        errors.append(f"unexpected SP11_GPU_CHIP_ID: {macros.get('SP11_GPU_CHIP_ID')!r}")

    if errors:
        return CheckResult("dts_hw_map", "FAIL", "; ".join(errors))
    return CheckResult("dts_hw_map", "PASS", f"12 CPUs + {len(expected_node_addrs)} MMIO/memory nodes match sp11_hw_map.h")


def verify_dtc_compile(sp11_dir: Path) -> CheckResult:
    dts_path = sp11_dir / "dts" / "sp11_denali.dts"
    if not dts_path.is_file():
        return CheckResult("dtc_compile", "FAIL", f"missing {dts_path}")
    dtc = shutil.which("dtc")
    if not dtc:
        return CheckResult("dtc_compile", "SKIP", "dtc not installed on host")
    with tempfile.NamedTemporaryFile(suffix=".dtb", delete=True) as tmp:
        proc = subprocess.run(
            [dtc, "-I", "dts", "-O", "dtb", "-@", "-o", tmp.name, str(dts_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return CheckResult("dtc_compile", "FAIL", proc.stderr.strip() or f"dtc exited {proc.returncode}")
        if proc.stderr.strip():
            return CheckResult("dtc_compile", "FAIL", f"dtc emitted warnings: {proc.stderr.strip()}")
        dtb_size = Path(tmp.name).stat().st_size
    return CheckResult("dtc_compile", "PASS", f"compiled clean DTB ({dtb_size} bytes, 0 warnings)")


def verify_hygiene_and_provenance(sp11_dir: Path, port_doc: Path | None = None) -> CheckResult:
    errors: list[str] = []
    files = sorted(
        p for p in sp11_dir.rglob("*")
        if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
    )
    if port_doc is not None and port_doc.is_file():
        files.append(port_doc)

    for path in files:
        if path.name.endswith(FORBIDDEN_SUFFIXES) or path.name.endswith("26A428.h") or path.name.startswith("kernelcache"):
            errors.append(f"forbidden binary/vendor file present: {path.name}")
            continue
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"{path.name} exceeds 50 KiB limit ({size} bytes)")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"non-UTF-8 file in scaffold: {path.name}")
            continue
        lines = text.splitlines()
        if len(lines) > MAX_FILE_LINES:
            errors.append(f"{path.name} exceeds 1500 line limit ({len(lines)} lines)")
        if "SPDX-License-Identifier: MIT" not in "\n".join(lines[:5]):
            errors.append(f"{path.name} missing SPDX-License-Identifier: MIT header")
        for pat, desc in FORBIDDEN_PATTERNS:
            if pat.search(text):
                errors.append(f"{path.name} contains forbidden {desc}")

    if errors:
        return CheckResult("hygiene_provenance", "FAIL", "; ".join(errors))
    return CheckResult("hygiene_provenance", "PASS", f"{len(files)} files clean (MIT SPDX, <=50 KiB, zero forbidden inputs)")


def check_host_prereqs() -> list[dict[str, str]]:
    """Read-only inspection of host build prerequisites for UniXNU macOS builds."""
    checks: list[tuple[str, bool, str, bool]] = []  # name, ok, detail, required

    py_ok = sys.version_info >= (3, 11)
    checks.append(("python3>=3.11", py_ok, f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}", True))

    for tool, required in (
        ("clang", True),
        ("xcrun", True),
        ("dtc", True),
        ("git", True),
        ("make", True),
        ("cmake", False),
        ("ninja", False),
        ("unifdef", True),
        ("mtools", False),
        ("cargo", False),
        ("rustc", False),
    ):
        found = shutil.which(tool)
        checks.append((tool, bool(found), found or "not found", required))

    lld_path = (
        shutil.which("lld-link")
        or shutil.which("ld.lld")
        or (str(Path("/opt/homebrew/opt/lld/bin/lld-link")) if Path("/opt/homebrew/opt/lld/bin/lld-link").is_file() else "")
        or (str(Path("/opt/homebrew/opt/llvm/bin/ld.lld")) if Path("/opt/homebrew/opt/llvm/bin/ld.lld").is_file() else "")
    )
    checks.append(("homebrew-llvm-lld", bool(lld_path), lld_path or "not found", True))

    iphoneos_sdk = subprocess.run(
        ["xcrun", "--sdk", "iphoneos", "--show-sdk-path"], capture_output=True, text=True, check=False
    )
    checks.append((
        "xcode-iphoneos-sdk",
        iphoneos_sdk.returncode == 0,
        iphoneos_sdk.stdout.strip() if iphoneos_sdk.returncode == 0 else "not installed",
        True,
    ))
    macosx_sdk = subprocess.run(
        ["xcrun", "--sdk", "macosx", "--show-sdk-path"], capture_output=True, text=True, check=False
    )
    checks.append((
        "xcode-macosx-sdk",
        macosx_sdk.returncode == 0,
        macosx_sdk.stdout.strip() if macosx_sdk.returncode == 0 else "not installed",
        True,
    ))

    unixnu_env = os.environ.get("UNIXNU_TREE")
    unixnu_ok = bool(unixnu_env and (Path(unixnu_env) / "unixnu").is_file())
    checks.append(("UNIXNU_TREE", unixnu_ok, unixnu_env or "unset (external checkout needed for Stage 1 build)", False))

    results: list[dict[str, str]] = []
    for name, ok, detail, required in checks:
        status = "PASS" if ok else ("MISSING_REQUIRED" if required else "MISSING_OPTIONAL")
        results.append({"name": name, "status": status, "detail": detail})
    return results


def run_all_checks(sp11_dir: Path, port_doc: Path | None = None) -> list[CheckResult]:
    return [
        verify_board_toml(sp11_dir),
        verify_porting_toml(sp11_dir),
        verify_feeds_and_defconfig(sp11_dir),
        verify_manifest_and_licenses(sp11_dir),
        verify_dts_and_hw_map(sp11_dir),
        verify_dtc_compile(sp11_dir),
        verify_hygiene_and_provenance(sp11_dir, port_doc),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify SP11 UniXNU offline scaffold and host prerequisites.")
    parser.add_argument("--sp11-dir", type=Path, default=DEFAULT_SP11_DIR)
    parser.add_argument("--port-doc", type=Path, default=DEFAULT_PORT_DOC)
    parser.add_argument("--check-all", action="store_true", help="Run all offline scaffold, DTS, and license checks")
    parser.add_argument("--check-host-prereqs", action="store_true", help="Inspect local host build tools (read-only)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if not args.check_all and not args.check_host_prereqs:
        args.check_all = True

    out: dict[str, Any] = {"hardware_status": "NOT RUN"}
    exit_code = 0

    if args.check_all:
        results = run_all_checks(args.sp11_dir, args.port_doc if args.port_doc.exists() else None)
        out["checks"] = [r.to_dict() for r in results]
        if any(r.status == "FAIL" for r in results):
            exit_code = 1

    if args.check_host_prereqs:
        out["host_prereqs"] = check_host_prereqs()

    if args.json:
        print(json.dumps(out, indent=2))
    else:
        if "checks" in out:
            for item in out["checks"]:
                print(f"[{item['status']:4s}] {item['name']}: {item['detail']}")
        if "host_prereqs" in out:
            print("--- Host Prerequisites (read-only) ---")
            for item in out["host_prereqs"]:
                print(f"[{item['status']:16s}] {item['name']}: {item['detail']}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
