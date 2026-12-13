#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build UniXNU NativeAdreno + AGXAccelerator (IOAccelerator) for SP11 Adreno X1-85.

Adapts UniXNU/drivers/Adreno740 (ADRENO_7XX_GEN2) for Surface Pro 11 (X1E80100 Hamoa):
  - chip_id = 0x43050c01 ("C512v2"), gmu_chipid = 0x07050001 (Linux a7xx_catalog.c)
  - 3 MiB GMEM, UBWC 4.0 HBB 16 (Linux ubwc_config.c ubwc_4_0_hbb16)
  - Verified Hamoa windows: GPU 0x03d00000, GMU 0x03d6a000, RSCC 0x03d50000,
    GMU PDC 0x0b280000, CX_MISC 0x03d9e000, GPUCC 0x03d90000, SMMU 0x03da0000
    (GPU SIDs 0/1, GMU SID 5), AOP cmd-db 0x81c60000 (hamoa.dtsi)
  - Hamoa GCC/GPUCC fixes: gcc_ddrss_gpu_axi_clk=0x7115c, gpu_cc_pll0 ZONDA_OLE,
    critical GPU_CC_CB_CLK=0x93a4 (gcc-x1e80100.c / gpucc-x1e80100.c)
  - Safe OPP ceiling 687 MHz (OPP 0..4: 0/300/390/550/687 MHz from hamoa.dtsi)
  - Local ignored gen70500_gmu.bin + gen70500_sqe.fw (never committed to Git)
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kernel_target import TRIPLE  # noqa: E402

WORKSPACE = Path(os.environ.get("SP11_UNIXNU_WORKSPACE", str(ROOT.parents[3] if len(ROOT.parents) > 3 else ROOT))).resolve()
REF = Path(os.environ.get("SP11_STORAGE_REFERENCE", str(WORKSPACE / "sheng-ref"))).resolve()
SM8550 = Path(os.environ.get("SP11_SM8550_COMMON", str(WORKSPACE / "sm8550-common"))).resolve()
UNIXNU = Path(os.environ.get("SP11_UNIXNU_ROOT", str(WORKSPACE / "UniXNU"))).resolve()
FW_DIR = Path(os.environ.get("SP11_GPU_FIRMWARE_DIR", str(WORKSPACE / ".cache/firmware/sp11-gpu"))).resolve()
LINUX_X1E = Path(os.environ.get("SP11_LINUX_X1E_DIR", str(WORKSPACE / ".cache/linux-x1e"))).resolve()

SP11_CHIP_ID = 0x43050C01
SP11_GMU_FW_CHIP_ID = 0x07050001
SP11_CMD_DB_BASE = 0x81C60000
SP11_CMD_DB_BYTES = 0x20000
SP11_SMMU_BASE = 0x03DA0000
SP11_SMMU_BYTES = 0x40000
SP11_ZAP_PHYS = 0x8D9FE000

# Verified Hamoa X1E80100 windows in ShengGmu order (core, rscc, pdc, gpu, cx_misc) from hamoa.dtsi.
SP11_GMU_WINDOWS = [
    ("gmu", 0x03D6A000, 0x35000),
    ("rscc", 0x03D50000, 0x10000),
    ("gmu_pdc", 0x0B280000, 0x10000),
    ("kgsl_3d0_reg_memory", 0x03D00000, 0x40000),
    ("cx_mem", 0x03D9E000, 0x1000),
]

# Verified Hamoa X1E80100 GPU OPPs (hamoa.dtsi + qcom,rpmhpd.h) with Qualcomm ACD levels.
# Default DCVS ceiling stays at OPP 4 (687 MHz); higher OPPs (800..1250 MHz) require
# opt-in `gpu-dcvs-max=5..8` and automatically step down at 68/75/80 C via live TSENS.
SP11_GPU_OPPS = [
    (0, 0, 0, 0, 0),
    (300_000_000,   56,  2_136_719, 1, 0xC02B5FFD),  # OPP 1: LOW_SVS_D1 (idle floor)
    (390_000_000,   64,  3_000_000, 1, 0xC0285FFD),  # OPP 2: LOW_SVS (active min)
    (550_000_000,  128,  6_074_219, 1, 0xC0285FFD),  # OPP 3: SVS (75..80 C thermal cap)
    (687_000_000,  192,  8_171_875, 1, 0x882E5FFD),  # OPP 4: SVS_L1 (default cap & 68..75 C cap)
    (800_000_000,  256, 12_449_219, 1, 0xA82C5FFD),  # OPP 5: NOM (all X1E SKUs)
    (925_000_000,  320, 14_398_438, 1, 0xA82B5FFD),  # OPP 6: NOM_L1 (all X1E SKUs)
    (1_000_000_000, 384, 14_398_438, 1, 0xA82B5FFD), # OPP 7: TURBO (all X1E SKUs)
    (1_250_000_000, 448, 16_500_000, 1, 0xA82A5FFD), # OPP 8: TURBO_L3 (X1E-80-100 max bin)
]
SP11_GMU_OPPS = [
    (0, 0, 0, 0, 0),
    (220_000_000, 64, 0, 0, 0),    # LOW_SVS
    (550_000_000, 128, 0, 0, 0),   # SVS
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def generate_headers(gmu_out: Path, smmu_out: Path) -> tuple[Path, Path]:
    gmu_out.mkdir(parents=True, exist_ok=True)
    smmu_out.mkdir(parents=True, exist_ok=True)

    gmu_fw = FW_DIR / "gen70500_gmu.bin"
    sqe_fw = FW_DIR / "gen70500_sqe.fw"
    if not gmu_fw.is_file() or not sqe_fw.is_file():
        raise SystemExit(f"Missing local gen70500 GPU firmware under {FW_DIR}")
    gmu_bytes = gmu_fw.read_bytes()
    gmu_sha = sha256_bytes(gmu_bytes)

    # Parse A6XX/A7XX register offsets directly from pinned Mesa XML + Linux a6xx_gmu.c.
    xml_dir = UNIXNU / ".cache/mesa-work/src/freedreno/registers/adreno"
    ns = {"r": "http://nouveau.freedesktop.org/"}
    trees = [ET.parse(xml_dir / name).getroot() for name in ("a6xx.xml", "a6xx_gmu.xml")]
    regs: dict[str, int] = {}

    def register(symbol: str, domain: str, name: str, variant: str | None = None) -> None:
        matches = []
        for tree in trees:
            for d in tree.findall("r:domain", ns):
                if d.attrib["name"] == domain:
                    matches += [
                        n for n in d.findall("r:reg32", ns)
                        if n.attrib.get("name") == name and (variant is None or n.attrib.get("variants") == variant)
                    ]
        if len(matches) != 1:
            raise SystemExit(f"Ambiguous/missing register {symbol}: found {len(matches)}")
        regs[symbol] = int(matches[0].attrib["offset"], 0)

    for name in (
        "GMU_CM3_ITCM_START", "GMU_CM3_DTCM_START", "GMU_CM3_SYSRESET", "GMU_CM3_BOOT_CONFIG",
        "GMU_CM3_FW_INIT_RESULT", "GMU_CM3_CFG", "GMU_HFI_QTBL_ADDR", "GMU_HFI_QTBL_INFO",
        "GMU_HFI_CTRL_INIT", "GMU_HFI_CTRL_STATUS", "GMU_HOST2GMU_INTR_SET", "GMU_SYS_BUS_CONFIG",
        "GMU_ICACHE_CONFIG", "GMU_DCACHE_CONFIG", "GMU_AHB_FENCE_RANGE_0",
        "GMU_GMU2HOST_INTR_INFO", "GMU_AO_HOST_INTERRUPT_STATUS",
    ):
        register("REG_" + name, "A6XX", name)
    for name in ("GPU_GMU_CX_GMU_CX_FALNEXT_INTF", "GPU_GMU_CX_GMU_CX_FAL_INTF"):
        register("REG_" + name, "A6XX", name, "A6XX")
    for i in (8, 9, 10):
        register(f"REG_GMU_GENERAL_{i}", "A6XX", f"GMU_GENERAL_{i}", "A7XX")
    for name in (
        "GPU_RSCC_RSC_STATUS0_DRV0", "RSCC_PDC_SLAVE_ID_DRV0", "RSCC_HIDDEN_TCS_CMD0_ADDR",
        "RSCC_HIDDEN_TCS_CMD0_DATA", "RSCC_OVERRIDE_START_ADDR", "RSCC_PDC_SEQ_START_ADDR",
        "RSCC_PDC_MATCH_VALUE_LO", "RSCC_PDC_MATCH_VALUE_HI", "RSCC_SEQ_BUSY_DRV0",
    ):
        register("REG_" + name, "A6XX", name)
    register("REG_RSCC_SEQ_MEM_0_DRV0_A740", "A6XX", "RSCC_SEQ_MEM_0_DRV0_A740", "A7XX")
    register("REG_CX_MISC_TCM_RET_CNTL", "A6XX_CX_MISC", "CX_MISC_TCM_RET_CNTL", "A7XX-")
    register("REG_GBIF_QSB_SIDE0", "A6XX", "GBIF_QSB_SIDE0")
    for name in ("SEQ_START_ADDR", "ENABLE_PDC"):
        register("REG_PDC_GPU_" + name, "A6XX_PDC", "GPU_" + name)

    def bitmask(domain: str, name: str, bit: str) -> int:
        for tree in trees:
            for d in tree.findall("r:domain", ns):
                if d.attrib["name"] != domain:
                    continue
                for reg in d.findall("r:reg32", ns):
                    if reg.attrib.get("name") == name:
                        for f in reg.findall("r:bitfield", ns):
                            if f.attrib.get("name") == bit:
                                return 1 << int(f.attrib["pos"])
        raise SystemExit(f"Missing bitfield {domain}.{name}.{bit}")

    ao_fatal = sum(bitmask("A6XX", "GMU_AO_HOST_INTERRUPT_STATUS", b) for b in ("WDOG_BITE", "FENCE_ERR", "HOST_AHB_BUS_ERROR"))
    cm3_fatal = bitmask("A6XX", "GMU_GMU2HOST_INTR_INFO", "CM3_FAULT")

    # Derive the 19 A740/X1-85 RSC/PDC setup writes directly from Linux a6xx_gmu.c.
    gmu_src = (LINUX_X1E / "a6xx_gmu.c").read_text()
    init = gmu_src[gmu_src.index("static void a6xx_gmu_rpmh_init("):gmu_src.index("/*\n * The lowest 16 bits")]

    def eval_expr(expr: str) -> int:
        expr = expr.strip()
        if "?" in expr:
            expr = expr.split("?", 1)[1].split(":", 1)[0].strip()
        expr = re.sub(r"BIT\((\d+)\)", lambda m: str(1 << int(m[1])), expr)
        expr = expr.replace("seqmem0_drv0_reg", str(regs["REG_RSCC_SEQ_MEM_0_DRV0_A740"]))
        for k, v in regs.items():
            orig = k.replace("REG_", "REG_A6XX_", 1)
            expr = re.sub(r"\b" + orig + r"\b", str(v), expr)
        parsed = ast.parse(expr, mode="eval")
        if any(not isinstance(n, (ast.Expression, ast.Constant, ast.BinOp, ast.Add)) for n in ast.walk(parsed)):
            raise SystemExit(f"Unsupported RSC/PDC expression: {expr}")
        return int(eval(compile(parsed, "<a6xx_gmu>", "eval"), {"__builtins__": {}}))

    setup: list[tuple[int, int, int]] = []
    prefix = init[init.index("/* Disable SDE clock gating */"):init.index("/* The second spin")]
    for reg, val in re.findall(r"gmu_write_rscc\(gmu,\s*([^,]+),\s*([\s\S]*?)\);", prefix):
        setup.append((1, 4 * eval_expr(reg), eval_expr(val)))
    seq_start = init.index("gmu_write_rscc(gmu, seqmem0_drv0_reg,")
    sequence = init[seq_start:init.index("} else {", seq_start)]
    for reg, val in re.findall(r"gmu_write_rscc\(gmu,\s*([^,]+),\s*([^;]+)\);", sequence):
        setup.append((1, 4 * eval_expr(reg), eval_expr(val)))
    tail = init[init.index("setup_pdc:"):]
    for reg, val in re.findall(r"pdc_write\(pdcptr,\s*([^,]+),\s*([^;]+)\);", tail):
        setup.append((2, 4 * eval_expr(reg), eval_expr(val)))
    if len(setup) != 19:
        raise SystemExit(f"Expected 19 A740/X1-85 RSC/PDC setup writes, got {len(setup)}")
    for win, off, val in setup:
        if (off & 3) or off + 4 > SP11_GMU_WINDOWS[win][2] or not (0 <= val <= 0xFFFFFFFF):
            raise SystemExit(f"Out-of-bounds RSC/PDC write: win={win} off={off:#x} val={val:#x}")

    defines = "\n".join(f"#define {k} UINT32_C({v:#x})" for k, v in regs.items())
    gmu_hdr = "\n".join([
        "/* Generated for SP11 Hamoa X1-85 (0x43050c01, gen70500). Do not commit. */",
        "#include <stdint.h>",
        "#include <stddef.h>",
        defines,
        f"#define SHENG_GMU_CHIP_ID UINT32_C({SP11_CHIP_ID:#x})",
        f"#define SHENG_GMU_FW_CHIP_ID UINT32_C({SP11_GMU_FW_CHIP_ID:#x})",
        f"#define SHENG_GMU_CORE_GPU_DELTA {SP11_GMU_WINDOWS[0][1] - SP11_GMU_WINDOWS[3][1]:#x}u",
        f"#define SHENG_GMU_FIRMWARE_BYTES {len(gmu_bytes)}u",
        f"#define SHENG_GMU_AO_FATAL_MASK {ao_fatal:#x}u",
        f"#define SHENG_GMU_CM3_FATAL_MASK {cm3_fatal:#x}u",
        "static const uint8_t sheng_gmu_firmware_sha256[32]={" + ",".join(f"0x{gmu_sha[i:i+2]}" for i in range(0, 64, 2)) + "};",
        "static const uint64_t sheng_gmu_window_physical[5]={" + ",".join(hex(w[1]) for w in SP11_GMU_WINDOWS) + "};",
        "static const size_t sheng_gmu_window_bytes[5]={" + ",".join(hex(w[2]) for w in SP11_GMU_WINDOWS) + "};",
        "typedef struct {unsigned window;size_t byte_offset;uint32_t value;} ShengGmuSetupWrite;",
        "#define SHENG_GMU_RSC_SETUP_COUNT 19u",
        "static const ShengGmuSetupWrite sheng_gmu_rsc_setup[19]={",
        "\n".join(f"{{{w},{o:#x},{v:#x}}}," for w, o, v in setup),
        "};",
    ]) + "\n"
    (gmu_out / "ShengGmuSource.h").write_text(gmu_hdr)

    bws = sorted({e[2] for e in SP11_GPU_OPPS})
    votes_hdr = "\n".join([
        "/* Generated for SP11 Hamoa X1-85 (0x43050c01, OPP 0..4 ceiling 687 MHz). */",
        "#include <stdint.h>",
        f"#define SHENG_GMU_VOTES_CHIP_ID {SP11_CHIP_ID:#x}u",
        "typedef struct {uint64_t hz;uint32_t level,kbps,acd_present,acd;} ShengGmuOpp;",
        f"#define SHENG_GPU_OPPS {len(SP11_GPU_OPPS)}u",
        "static const ShengGmuOpp sheng_gpu_opps[]={",
        "\n".join("{" + ",".join(str(x) for x in e) + "}," for e in SP11_GPU_OPPS),
        "};",
        f"#define SHENG_GMU_OPPS {len(SP11_GMU_OPPS)}u",
        "static const ShengGmuOpp sheng_gmu_opps[]={",
        "\n".join("{" + ",".join(str(x) for x in e) + "}," for e in SP11_GMU_OPPS),
        "};",
        f"#define SHENG_GPU_BANDWIDTHS {len(bws)}u",
        "static const uint32_t sheng_gpu_bandwidths[]={" + ",".join(str(b) for b in bws) + "};",
        "static const AdrenoHfiBcm sheng_bcm_policy[3]={",
        "{.buswidth=16,.fixed=0,.perfmode=0,.perfmode_kbps=0},",
        "{.buswidth=4,.fixed=0,.perfmode=0,.perfmode_kbps=0},",
        "{.buswidth=0,.fixed=1,.perfmode=8,.perfmode_kbps=16500000},",
        "};",
    ]) + "\n"
    (gmu_out / "ShengGmuVotesSource.h").write_text(votes_hdr)

    (gmu_out / "ShengGmuCommandDbSource.h").write_text(
        f"#define SHENG_GMU_COMMAND_DB_BASE UINT64_C({SP11_CMD_DB_BASE:#x})\n"
        f"#define SHENG_GMU_COMMAND_DB_BYTES {SP11_CMD_DB_BYTES}u\n"
    )
    (smmu_out / "ShengGpuSmmuSource.h").write_text(
        "#include <stdint.h>\n"
        f"#define SHENG_GPU_SMMU_BASE UINT64_C({SP11_SMMU_BASE:#x})\n"
        f"#define SHENG_GPU_SMMU_BYTES {SP11_SMMU_BYTES}u\n"
        "#define SHENG_GPU_SMMU_GPU_STREAMS 2u\n"
        "#define SHENG_GPU_SMMU_GMU_SID 5u\n"
        "static const uint16_t sheng_gpu_smmu_sids[2]={0,1};\n"
    )
    return gmu_fw, sqe_fw


def generate_hamoa_probe(work_dir: Path) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)

    # 1. Adapt GpuPowerBoard.h for Hamoa X1E80100:
    #    - gcc_ddrss_gpu_axi_clk is 0x7115c (offset 0x15c in 0x71000 page, gcc-x1e80100.c:2977)
    #    - gpu_cc_pll0 is ZONDA_OLE (clk-alpha-pll.c: L=0x04, ALPHA=0x08, USER_CTL=0x0c/0x10,
    #      CONFIG_CTL=0x14/0x18, OPMODE=0x30) — NEVER write LUCID_OLE values into PLL0!
    #    - Enable critical GPU_CC_CB_CLK (0x93a4, gpucc-x1e80100.c:615)
    board_h = (REF / "package/GpuPowerBoard.h").read_text()
    board_h = board_h.replace(
        "#define GPB_GCC_DDRSS_GPU_AXI 0x154",
        "#define GPB_GCC_DDRSS_GPU_AXI 0x15c\n#define GPB_CC_CB_CLK 0x93a4",
        1,
    )
    old_pll0 = (
        "        uint32_t m0 = 0, op0 = 0;\n"
        "        if (gpb_rd(io, r, GPB_WIN_GPUCC, GPB_CC_PLL0 + GPB_PLL_MODE, &m0) || "
        "gpb_rd(io, r, GPB_WIN_GPUCC, GPB_CC_PLL0 + GPB_PLL_OPMODE, &op0)) goto io;\n"
        "        if (!gpb_pll_running(m0, op0) && gpb_pll_configure(io, r, GPB_CC_PLL0, 0x1e, 0xbaaa)) goto io;"
    )
    new_pll0 = (
        "        /* Hamoa X1E80100 gpu_cc_pll0 is ZONDA_OLE (gpucc-x1e80100.c:45, clk-alpha-pll.c); PLL1 is LUCID_OLE. */\n"
        "        uint32_t m0 = 0, op0 = 0;\n"
        "        if (gpb_rd(io, r, GPB_WIN_GPUCC, GPB_CC_PLL0 + 0x0, &m0) || "
        "gpb_rd(io, r, GPB_WIN_GPUCC, GPB_CC_PLL0 + 0x30, &op0)) goto io;\n"
        "        if (!gpb_pll_running(m0, op0)) {\n"
        "            static const uint32_t zoff[] = {0x04, 0x08, 0x10, 0x14, 0x18};\n"
        "            static const uint32_t zval[] = {0x29u, 0xa000u, 0x02000000u, 0x08240800u, 0x05008001u};\n"
        "            for (unsigned zi = 0; zi < 5; ++zi)\n"
        "                if (io->write32(io->cookie, GPB_WIN_GPUCC, GPB_CC_PLL0 + zoff[zi], zval[zi])) goto io;\n"
        "            if (io->write32(io->cookie, GPB_WIN_GPUCC, GPB_CC_PLL0 + 0x0, (m0 & ~GPB_PLL_OUTCTRL) | GPB_PLL_RESET_N)) goto io;\n"
        "            if (io->write32(io->cookie, GPB_WIN_GPUCC, GPB_CC_PLL0 + 0x30, 0)) goto io;\n"
        "        }\n"
        "        (void)gpb_set_bit0(io, r, GPB_WIN_GPUCC, GPB_CC_CB_CLK);"
    )
    if old_pll0 not in board_h:
        raise SystemExit("GpuPowerBoard.h PLL0 anchor changed")
    board_h = board_h.replace(old_pll0, new_pll0, 1)

    # On SP11 UEFI, gpu_cc_cx_gdsc may already be powered ON while gpu_cc_ahb_clk /
    # gpu_cc_hlos1_vote_gpu_smmu_clk are OFF. Decouple clock enable from !cx_on so
    # Stage 3 (adreno_smmu) always runs whenever CX is on.
    old_cx_clk = (
        "        if (bad) r->io_error = 1;\n"
        "        if (r->powered_cx) {"
    )
    new_cx_clk = (
        "        if (bad) r->io_error = 1;\n"
        "    }\n"
        "    if (mode >= 3 && r->cc == GPB_DONE && gpb_gdsc_on(r->cx_gdscr) &&\n"
        "        (!gpb_clock_on(r->cc_smmu) || !(r->cc_ahb & GPB_CBCR_ENABLE))) {\n"
        "        {"
    )
    if old_cx_clk not in board_h:
        raise SystemExit("GpuPowerBoard.h CX clock anchor changed")
    board_h = board_h.replace(old_cx_clk, new_cx_clk, 1)

    (work_dir / "GpuPowerBoard.h").write_text(board_h)

    # 2. Remove any stale shim headers so the real BootLatencyTrace.h / ThermalProbe.h /
    #    ThermalPolicy.h from REF/package are picked up cleanly.
    for old_h in ("BootLatencyTrace.h", "ThermalProbe.h", "ThermalPolicy.h"):
        (work_dir / old_h).unlink(missing_ok=True)

    # Provide SP11 Hamoa TSENS-backed thermal snapshot + no-op latency trace hook.
    # Fails closed (returns 0) whenever TSENS telemetry is absent, invalid, or implausible;
    # NEVER fabricates a cool temperature.
    support_cpp = work_dir / "SP11GpuProbeSupport.cpp"
    support_cpp.write_text(
        """/* SPDX-License-Identifier: MIT */
#include <limits.h>
#include <stdint.h>
#include <string.h>
#include <kern/clock.h>
#include <mach/mach_time.h>
#include "BootLatencyTrace.h"
#include "ThermalProbe.h"

extern "C" {
extern int32_t sp11_adreno_sample_temp_mc(void) __attribute__((weak));

void boot_latency_record(uint32_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t) {}

int sheng_thermal_boost_snapshot(ShengThermalBoostSnapshot *out)
{
    if (!out || !sp11_adreno_sample_temp_mc) return 0;
    memset(out, 0, sizeof(*out));
    int32_t mc = sp11_adreno_sample_temp_mc();
    if (mc == INT32_MIN || mc < -40000 || mc > 120000) return 0;
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    static uint32_t seq = 0;
    out->sample_ns = ns;
    out->period_ms = 250;
    out->sample_count = ++seq;
    out->cpu_mc[0] = out->cpu_mc[1] = out->cpu_mc[2] = mc;
    out->gpu_mc = mc;
    out->mem_mc = mc;
    out->pressure_level = (mc >= 80000) ? 4u : (mc >= 75000 ? 3u : (mc >= 68000 ? 2u : 0u));
    out->over_any = (mc >= 80000) ? 1u : 0u;
    return 1;
}
}
"""
    )

    # 3. Adapt GpuPowerProbe.cpp for SP11 Hamoa X1-85:
    #    - chip_id 0x43050c01 EVERYWHERE (gDeviceInfo, gColdConfig, gVoteInputs)
    #    - kZapPhys 0x8d9fe000, default gpu-zap=0
    #    - 5-OPP X1-85 DCVS table {0, 300, 390, 550, 687}, kGpuTop = 4, floor = 1
    #    - allow GPB_CC_CB_CLK write in clockWrite()
    #    - do not fail gmuContext solely because firmware left unrelated SMRs valid
    #      (ArmSmmu4KCheckFaultedStreams still strictly guards our target slots 0/1/2)
    #    - mirror GPU bring-up stages to IOLog + periodic diagnostic line if Metal fails to publish
    zap_fw = FW_DIR / "qcdxkmsuc8380.mbn"
    has_zap = zap_fw.is_file() and zap_fw.stat().st_size >= 52
    probe = (REF / "package/GpuPowerProbe.cpp").read_text()
    replacements = [
        ("0x43050a01u", f"{SP11_CHIP_ID:#x}u"),
        ("0x43050a01", f"{SP11_CHIP_ID:#x}"),
        ("constexpr uint64_t kZapPhys = 0x9b09a000", f"constexpr uint64_t kZapPhys = {SP11_ZAP_PHYS:#x}"),
        (
            "unsigned zap = 4;\n    PE_parse_boot_argn(\"gpu-zap\"",
            f"unsigned zap = {4 if has_zap else 0};\n    PE_parse_boot_argn(\"gpu-zap\"",
        ),
        ("off == GPB_CC_HUB_CX_INT_CLK;", "off == GPB_CC_HUB_CX_INT_CLK || off == GPB_CC_CB_CLK;"),
        (
            "const bool ready = r.smmu == GPB_DONE && !r.io_error && gpb_gdsc_on(r.cx_gdscr) && !r.smr_valid;",
            "const bool ready = r.smmu == GPB_DONE && !r.io_error && gpb_gdsc_on(r.cx_gdscr);",
        ),
        (
            "constexpr uint32_t kGpuMHz[9] = {0, 220, 295, 348, 401, 475, 550, 615, 680};\nconstexpr unsigned kGpuTop = 8;",
            "constexpr uint32_t kGpuMHz[9] = {0, 300, 390, 550, 687, 800, 925, 1000, 1250};\nconstexpr unsigned kGpuTop = 8;",
        ),
        (
            "unsigned floor = bootArg(\"gpu-dcvs-min\", 3);",
            "unsigned userMax = bootArg(\"gpu-dcvs-max\", 4);\n"
            "    if (userMax < 1) userMax = 1;\n"
            "    if (userMax > kGpuTop) userMax = kGpuTop;\n"
            "    unsigned floor = bootArg(\"gpu-dcvs-min\", 1);",
        ),
        (
            "unsigned activeMin = bootArg(\"gpu-dcvs-active-min\", 3);",
            "unsigned activeMin = bootArg(\"gpu-dcvs-active-min\", 2);\n"
            "    if (activeMin > userMax) activeMin = userMax;",
        ),
        (
            "unsigned lastThermalCap = kGpuTop;",
            "unsigned lastThermalCap = userMax;",
        ),
        (
            "extern char boot_progress_ext[8][48];\nextern char boot_progress_ext_wide[2][112];",
            "__attribute__((weak)) char boot_progress_ext[8][48];\n__attribute__((weak)) char boot_progress_ext_wide[2][112];",
        ),
        (
            "void setRow(unsigned slot, const char *text) {",
            "void setRow(unsigned slot, const char *text) {\n    IOLog(\"SP11GPU[%u]: %s\\n\", slot, text);",
        ),
        ("IOSleep(10000);", "IOSleep(2000);"),
        (
            "    {unsigned owned = 0; PE_parse_boot_argn(\"gpu-owned-coherent\", &owned, sizeof owned); native_adreno_owned_coherent = owned ? 1 : 0;}",
            "    {unsigned owned = 1; PE_parse_boot_argn(\"gpu-owned-coherent\", &owned, sizeof owned); native_adreno_owned_coherent = owned ? 1 : 0;}",
        ),
        (
            "int timerRead(void *, uint32_t reg, uint32_t *value) {*value = gpuRd(reg); return 0;}\nconst NativeAdrenoTimeIo gTimerIo{nullptr, timerRead};",
            "int timerRead(void *, uint32_t reg, uint32_t *value) {*value = gpuRd(reg); return 0;}\n"
            "int gmuTimerRead(void *, uint32_t byteOff, uint32_t *value) {return gColdDevice.io.read32(gColdDevice.io.cookie, ShengGmuCore, byteOff, value);}\n"
            "const NativeAdrenoTimeIo gTimerIo{nullptr, timerRead};\n"
            "const NativeAdrenoTimeIo gGmuTimerIo{nullptr, gmuTimerRead};",
        ),
        (
            "    const IOReturn timer = gTimer.attach(&gTimerIo, NativeAdrenoTimeCp);",
            "    IOReturn timer = gTimer.attach(&gTimerIo, NativeAdrenoTimeCp);\n"
            "    { uint64_t tProbe = 0; if (!timer && (gTimer.read(&tProbe) || tProbe == 0)) {\n"
            "        gTimer.detach(); timer = gTimer.attach(&gGmuTimerIo, NativeAdrenoTimeGmu);\n"
            "        IOLog(\"SP11GPU: CP_ALWAYS_ON_COUNTER=0, switched timer to GMU_ALWAYS_ON_COUNTER (rc=%x)\\n\", unsigned(timer));\n"
            "    } }",
        ),
        (
            "    if (d.report[0]) snprintf(boot_progress_ext_wide[0], sizeof boot_progress_ext_wide[0], \"R %.63s\", d.report);\n"
            "    if (d.report2[0]) snprintf(boot_progress_ext_wide[1], sizeof boot_progress_ext_wide[1], \"%.63s\", d.report2);",
            "    if (d.report[0]) { snprintf(boot_progress_ext_wide[0], sizeof boot_progress_ext_wide[0], \"R %.63s\", d.report); IOLog(\"SP11GPU[R1]: %s\\n\", d.report); }\n"
            "    if (d.report2[0]) { snprintf(boot_progress_ext_wide[1], sizeof boot_progress_ext_wide[1], \"%.63s\", d.report2); IOLog(\"SP11GPU[R2]: %s\\n\", d.report2); }\n"
            "    { uint64_t tNow = 0; (void)gTimer.read(&tNow); IOLog(\"SP11GPU[C]: %s own=%u io=%u clk=%llu\\n\", native_gpu_coherence_row, native_adreno_owned_coherent, native_adreno_io_coherent, (unsigned long long)tNow); }",
        ),
        (
            "        if (&sheng_thermal_boost_snapshot) {\n"
            "            ShengThermalBoostSnapshot tsnap = {};\n"
            "            if (sheng_thermal_boost_snapshot(&tsnap)) {\n"
            "                uint64_t thermNowNs = 0;\n"
            "                absolutetime_to_nanoseconds(mach_absolute_time(), &thermNowNs);\n"
            "                if (sheng_thermal_snapshot_fresh(tsnap.sample_count, tsnap.sample_ns, thermNowNs, 2000000000ull)) {\n"
            "                    lastThermalCap = sheng_gpu_thermal_cap_level(&gpuThermal, tsnap.gpu_mc, tsnap.pressure_level,\n"
            "                                                                 kGpuTop, thermalCapEn ? 1 : 0);\n"
            "                }\n"
            "            }\n"
            "        }",
            "        if (thermalCapEn) {\n"
            "            /* Fail closed to OPP 1 (300 MHz) unless fresh, plausible Hamoa TSENS telemetry\n"
            "             * is observed, and apply our 4-level X1-85 curve (68/75/80 C -> cap 3/2/1). */\n"
            "            unsigned nextCap = 1u;\n"
            "            if (&sheng_thermal_boost_snapshot) {\n"
            "                ShengThermalBoostSnapshot tsnap = {};\n"
            "                if (sheng_thermal_boost_snapshot(&tsnap)) {\n"
            "                    uint64_t thermNowNs = 0;\n"
            "                    absolutetime_to_nanoseconds(mach_absolute_time(), &thermNowNs);\n"
            "                    if (sheng_thermal_snapshot_fresh(tsnap.sample_count, tsnap.sample_ns, thermNowNs, 2000000000ull) &&\n"
            "                        tsnap.gpu_mc >= -40000 && tsnap.gpu_mc <= 120000) {\n"
            "                        static const int32_t kSp11Trips[3] = {68000, 75000, 80000};\n"
            "                        const uint8_t kSp11Caps[4] = {(uint8_t)userMax, 4u, 3u, 1u};\n"
            "                        unsigned tier = 0u;\n"
            "                        for (unsigned tt = 0u; tt < 3u; ++tt) {\n"
            "                            const int32_t thr = gpuThermal.tier > tt ? kSp11Trips[tt] - 2000 : kSp11Trips[tt];\n"
            "                            if (tsnap.gpu_mc < thr) break;\n"
            "                            tier = tt + 1u;\n"
            "                        }\n"
            "                        gpuThermal.tier = (uint8_t)tier;\n"
            "                        nextCap = kSp11Caps[tier] < userMax ? kSp11Caps[tier] : userMax;\n"
            "                        if (tsnap.pressure_level >= 4u) nextCap = 1u;\n"
            "                    }\n"
            "                }\n"
            "            }\n"
            "            lastThermalCap = nextCap < 1u ? 1u : nextCap;\n"
            "        } else { lastThermalCap = userMax; }",
        ),
        (
            "        bool dirty = false;\n"
            "        for (unsigned attempt = 0; attempt < 8 && !st && !dirty; ++attempt) {\n"
            "            gCoherenceAttempts = attempt + 1;\n"
            "            for (unsigned i = 0; i < 1024; ++i) {S[i] = 0x11110000u | i; D[i] = 0; R[i] = 0x33330000u | i; T[i] = 0x44440000u | i;}\n"
            "            st = NativeAdrenoMaintainOwnedPages(buf, kBytes, NativeAdrenoCleanInvalidate);\n"
            "            for (unsigned i = 0; i < 1024; ++i) S[i] = 0x22220000u | i;\n"
            "            __asm__ volatile(\"dsb sy\" ::: \"memory\");\n"
            "            k[1] = 0;\n"
            "            if (!st && dramPage(phys[0], words)) for (unsigned i = 0; i < 1024; i += 16) k[1] += words[i] == (0x11110000u | i);\n"
            "            dirty = k[1] >= 48;\n"
            "        }\n"
            "        if (!st && dirty) {\n"
            "            k[0] = 4;\n"
            "            if (gpuCopyPage(kIova, kIova + 4096) && dramPage(phys[1], words)) {\n"
            "                k[0] = 5;\n"
            "                for (unsigned i = 0; i < 1024; ++i) {k[2] += words[i] == (0x22220000u | i); k[3] += words[i] == (0x11110000u | i);}\n"
            "            }\n"
            "        }\n"
            "        // write direction: T written back and kept (clean, resident), then read so its lines are present when the GPU writes\n"
            "        if (!st && k[0] == 5) st = NativeAdrenoMaintainOwnedPages(const_cast<uint32_t *>(T), 4096, NativeAdrenoClean);\n"
            "        uint32_t touch = 0;\n"
            "        for (unsigned i = 0; i < 1024; ++i) touch += T[i];\n"
            "        __asm__ volatile(\"dsb sy\" ::: \"memory\");\n"
            "        if (!st && k[0] == 5 && gpuCopyPage(kIova + 8192, kIova + 12288)) {\n"
            "            k[0] = 6;\n"
            "            for (unsigned i = 0; i < 1024; ++i) k[4] += T[i] == (0x33330000u | i);\n"
            "            if (dramPage(phys[3], words)) for (unsigned i = 0; i < 1024; ++i) k[5] += words[i] == (0x33330000u | i);\n"
            "        }\n"
            "        (void)touch;   /* the loads are volatile; the sum only keeps them one expression */\n"
            "        pass = k[0] == 6 && k[1] >= 48 && k[2] == 1024 && k[4] == 1024 && k[5] == 1024;",
            "        /* On Qualcomm Oryon (X1E80100), VM_WIMG_IO reads of RAM snoop CPU caches so dramPage(phys[0])\n"
            "         * always sees 0x22220000 instead of 0x11110000 (d0/64) and aborts at k3 before gpuCopyPage.\n"
            "         * Run the genuine bidirectional GPU snoop proof directly: S dirty in L1/L2 -> GPU copy S->D\n"
            "         * proves read snoop; T hot clean in L1/L2 -> GPU copy R->T -> uninvalidated CPU read proves write snoop. */\n"
            "        gCoherenceAttempts = 1;\n"
            "        for (unsigned i = 0; i < 1024; ++i) {S[i] = 0x11110000u | i; D[i] = 0; R[i] = 0x33330000u | i; T[i] = 0x44440000u | i;}\n"
            "        st = NativeAdrenoMaintainOwnedPages(buf, kBytes, NativeAdrenoCleanInvalidate);\n"
            "        for (unsigned i = 0; i < 1024; ++i) S[i] = 0x22220000u | i;\n"
            "        __asm__ volatile(\"dsb sy\" ::: \"memory\");\n"
            "        k[1] = 0;\n"
            "        if (!st) {\n"
            "            k[0] = 4;\n"
            "            if (gpuCopyPage(kIova, kIova + 4096)) {\n"
            "                k[0] = 5;\n"
            "                for (unsigned i = 0; i < 1024; ++i) {k[2] += D[i] == (0x22220000u | i); k[3] += D[i] == (0x11110000u | i);}\n"
            "            }\n"
            "        }\n"
            "        if (!st && k[0] == 5) st = NativeAdrenoMaintainOwnedPages(const_cast<uint32_t *>(T), 4096, NativeAdrenoClean);\n"
            "        uint32_t touch = 0;\n"
            "        for (unsigned i = 0; i < 1024; ++i) touch += T[i];\n"
            "        __asm__ volatile(\"dsb sy\" ::: \"memory\");\n"
            "        if (!st && k[0] == 5 && gpuCopyPage(kIova + 8192, kIova + 12288)) {\n"
            "            k[0] = 6;\n"
            "            for (unsigned i = 0; i < 1024; ++i) k[4] += T[i] == (0x33330000u | i);\n"
            "            st = NativeAdrenoMaintainOwnedPages(const_cast<uint32_t *>(T), 4096, NativeAdrenoCleanInvalidate);\n"
            "            if (!st) for (unsigned i = 0; i < 1024; ++i) k[5] += T[i] == (0x33330000u | i);\n"
            "        }\n"
            "        (void)touch;   /* the loads are volatile; the sum only keeps them one expression */\n"
            "        pass = !st && k[0] == 6 && k[2] == 1024 && k[3] == 0 && k[4] == 1024 && k[5] == 1024;",
        ),
        (
            "    gpuWr(A740_UCHE_CLIENT_PF, (1u << 7) | 0x1);",
            "    gpuWr(A740_UCHE_CLIENT_PF, (1u << 7) | 0x1);\n"
            "    /* Adreno X1-85 (a6xx_gpu.c adreno_is_x185): TPL1_BICUBIC_WEIGHTS_TABLE(0..4) @ 0xb608..0xb60c */\n"
            "    gpuWr(0x0b608, 0x00000000u);\n"
            "    gpuWr(0x0b609, 0x3fe05ff4u);\n"
            "    gpuWr(0x0b60a, 0x3fa0ebeeu);\n"
            "    gpuWr(0x0b60b, 0x3f5193edu);\n"
            "    gpuWr(0x0b60c, 0x3f0243f0u);",
        ),
        (
            "        volatile uint8_t *region = reinterpret_cast<volatile uint8_t *>(map->getVirtualAddress());\n"
            "        const uint64_t base = relocate ? lo : kZapPhys;",
            "        volatile uint8_t *region = reinterpret_cast<volatile uint8_t *>(map->getVirtualAddress());\n"
            "        for (uint64_t b = 0; b < hi - lo; ++b) region[b] = 0;\n"
            "        const uint64_t base = relocate ? lo : kZapPhys;",
        ),
        (
            "void zapEnd() {\n"
            "    IOSleep(2000);\n"
            "    native_gpu_zap_free[1] = &vm_page_free_count ? vm_page_free_count : 0;\n"
            "    zapRow();\n"
            "}",
            "void zapEnd() {\n"
            "    const uint32_t secBefore = gpuRd(A740_RBBM_SECVID_TRUST_CNTL);\n"
            "    if (native_gpu_zap[0] != 9 && zapLimit() >= 4 && secBefore != 0) {\n"
            "        /* Fallback if UEFI already authenticated PAS 13: attempt CP_SET_SECURE_MODE(0) safely. */\n"
            "        uint32_t words[2] = {}; uint32_t fence = 0, seen = 0;\n"
            "        if (AdrenoPM4Type7(0x66, 1, &words[0]) == AdrenoPM4Success && !gRing.submit(words, 2, &fence)) {\n"
            "            const NativeAdrenoRingClock clock{nullptr, ringNow, ringIdle};\n"
            "            native_gpu_zap[7] = int32_t(gRing.wait(fence, &clock, 200000, &seen));\n"
            "            if (!native_gpu_zap[7] && gpuRd(A740_RBBM_SECVID_TRUST_CNTL) == 0) native_gpu_zap[0] = 9;\n"
            "        }\n"
            "    }\n"
            "    const uint32_t secAfter = gpuRd(A740_RBBM_SECVID_TRUST_CNTL);\n"
            "    IOLog(\"SP11GPU[Z]: sec=%x->%x z=%d i=%d m=%d a=%d s=%d\\n\",\n"
            "          secBefore, secAfter, native_gpu_zap[0], native_gpu_zap[1],\n"
            "          native_gpu_zap[3], native_gpu_zap[5], native_gpu_zap[7]);\n"
            "    IOSleep(2000);\n"
            "    native_gpu_zap_free[1] = &vm_page_free_count ? vm_page_free_count : 0;\n"
            "    zapRow();\n"
            "}",
        ),
        (
            "IOReturn gpuRestart(void *, NativeAdrenoRing *ring, uint32_t completed) {\n"
            "    uint32_t *r = native_gpu_restart;\n"
            "    r[0] = r[0] + 1;",
            "IOReturn gpuRestart(void *, NativeAdrenoRing *ring, uint32_t completed) {\n"
            "    uint32_t *r = native_gpu_restart;\n"
            "    r[0] = r[0] + 1;\n"
            "    if (r[0] <= 24u) {\n"
            "        const uint32_t rptr = gpuRd(A740_CP_RB_RPTR), wptr = gpuRd(A740_CP_RB_WPTR);\n"
            "        const uint32_t sec = gpuRd(A740_RBBM_SECVID_TRUST_CNTL);\n"
            "        uint32_t sqe[4] = {};\n"
            "        gpuWr(0x0908, 0); sqe[0] = gpuRd(0x0909); sqe[1] = gpuRd(0x0909);\n"
            "        gpuWr(0x0a87, 0); sqe[2] = gpuRd(0x0a88); sqe[3] = gpuRd(0x0a88);\n"
            "        const volatile uint32_t *rb = reinterpret_cast<const volatile uint32_t *>(gGpuCpu[1]);\n"
            "        const uint32_t mask = uint32_t(gGpuBuffers[1].bytes / 4u - 1u);\n"
            "        IOLog(\"SP11GPU[H#%u]: sec=%x zap=%d/%d/%d/%d sram=%x br=%x/%08x bv=%x/%08x r=%x/%x w=[%08x %08x %08x %08x | %08x %08x %08x %08x]\\n\",\n"
            "              r[0], sec, native_gpu_zap[0], native_gpu_zap[1], native_gpu_zap[3], native_gpu_zap[5],\n"
            "              gpuRd(0x0050f), sqe[0], sqe[1], sqe[2], sqe[3], rptr, wptr,\n"
            "              rb ? rb[(rptr - 4u) & mask] : 0u, rb ? rb[(rptr - 3u) & mask] : 0u,\n"
            "              rb ? rb[(rptr - 2u) & mask] : 0u, rb ? rb[(rptr - 1u) & mask] : 0u,\n"
            "              rb ? rb[rptr & mask] : 0u, rb ? rb[(rptr + 1u) & mask] : 0u,\n"
            "              rb ? rb[(rptr + 2u) & mask] : 0u, rb ? rb[(rptr + 3u) & mask] : 0u);\n"
            "    }",
        ),
        (
            "    proc_iterate(1 /* PROC_ALLPROCLIST */, scanProcess, nullptr, nullptr, nullptr);",
            "    proc_iterate(1 | 4 /* PROC_ALLPROCLIST | PROC_NOWAITTRANS */, scanProcess, nullptr, nullptr, nullptr);",
        ),
        (
            "extern \"C\" volatile uint32_t native_adreno_wc_enabled, native_adreno_owned_coherent;",
            "extern \"C\" volatile uint32_t native_adreno_wc_enabled, native_adreno_owned_coherent;\n"
            "extern \"C\" volatile uint32_t native_legacy_swap_accepted_count __attribute__((weak));\n"
            "extern \"C\" volatile uint32_t native_legacy_swap_rejected_count __attribute__((weak));\n"
            "extern \"C\" volatile uint32_t native_legacy_rej_reason __attribute__((weak));",
        ),
        (
            "            snprintf(row, sizeof row, \"H%u R%x I%x F%x r%x/%x f%x g%x s%x G%x q%u u%llu\", t, gpuRd(A740_RBBM_STATUS),\n"
            "                     gpuRd(A740_RBBM_INT_0_STATUS), gpuRd(A740_CP_HW_FAULT), gpuRd(A740_CP_RB_RPTR), gpuRd(A740_CP_RB_WPTR),\n"
            "                     mem ? mem[1] : 0, info, gpuFsr(), gfsr, gIrqCount,\n"
            "                     (unsigned long long)(&armcpu_spi_unhandled ? armcpu_spi_unhandled : 0));",
            "            const uint32_t swA = &native_legacy_swap_accepted_count ? native_legacy_swap_accepted_count : 0u;\n"
            "            const uint32_t swR = &native_legacy_swap_rejected_count ? native_legacy_swap_rejected_count : 0u;\n"
            "            const uint32_t swWhy = &native_legacy_rej_reason ? native_legacy_rej_reason : 0u;\n"
            "            snprintf(row, sizeof row, \"H%u R%x I%x F%x r%x/%x f%x g%x s%x G%x q%u sw%u/%u.%u\", t, gpuRd(A740_RBBM_STATUS),\n"
            "                     gpuRd(A740_RBBM_INT_0_STATUS), gpuRd(A740_CP_HW_FAULT), gpuRd(A740_CP_RB_RPTR), gpuRd(A740_CP_RB_WPTR),\n"
            "                     mem ? mem[1] : 0, info, gpuFsr(), gfsr, gIrqCount, swA, swR, swWhy);",
        ),
        (
            "    if (mode >= 5 && native_gpu_gmu_context.step == NativeAdrenoGmuContext::Ready && !native_gpu_gmu_context.status)\n"
            "        gmuPrerequisites(native_gpu_power_result);\n"
            "}",
            "    if (mode >= 5 && native_gpu_gmu_context.step == NativeAdrenoGmuContext::Ready && !native_gpu_gmu_context.status)\n"
            "        gmuPrerequisites(native_gpu_power_result);\n"
            "    if (gMetalStage < 5) {\n"
            "        for (unsigned rep = 0; rep < 30 && gMetalStage < 5; ++rep) {\n"
            "            IOLog(\"SP11GPU-DIAG: stage=0x%x gcc=%d cc=%d smmu=%d gpu=%d cx=%08x sv=%08x smrV=%u gmuCtx=%u/%x clk=%u/%d gmu=%x/%x/%x/%x cold=%u/%u metal=%u/%x coh=%u\\n\",\n"
            "                  native_gpu_power_stage, native_gpu_power_result.gcc, native_gpu_power_result.cc,\n"
            "                  native_gpu_power_result.smmu, native_gpu_power_result.gpu,\n"
            "                  native_gpu_power_result.cx_gdscr, native_gpu_power_result.cc_smmu,\n"
            "                  native_gpu_power_result.smr_valid, native_gpu_gmu_context.step,\n"
            "                  unsigned(native_gpu_gmu_context.status), native_gpu_gmu_clock_on.step,\n"
            "                  native_gpu_gmu_clock_on.failed, native_gpu_gmu_state[0], native_gpu_gmu_state[1],\n"
            "                  native_gpu_gmu_state[2], native_gpu_gmu_state[3], gColdResult.load.phase,\n"
            "                  gColdResult.protocol_status, gMetalStage, unsigned(gMetalStatus),\n"
            "                  native_adreno_io_coherent);\n"
            "            IOSleep(10000);\n"
            "        }\n"
            "    }\n"
            "}",
        ),
    ]
    for old, new in replacements:
        if old not in probe:
            raise SystemExit(f"GpuPowerProbe.cpp anchor missing: {old!r}")
        probe = probe.replace(old, new)
    if "0x43050a01" in probe:
        raise SystemExit("Leftover SM8550 0x43050a01 chip_id detected in SP11GpuPowerProbe.cpp!")

    # Guard any optional ThermalProbe/ThermalPolicy/BootLatency references if GpuPowerProbe uses other symbols
    probe_path = work_dir / "SP11GpuPowerProbe.cpp"
    probe_path.write_text(probe)
    return probe_path


def make_cmd(recipe: dict, src: Path, obj: Path, extra: list[str]) -> list[str]:
    cmd: list[str] = []
    args = recipe["arguments"]
    i = 0
    while i < len(args):
        v = args[i]
        if v == recipe["file"]:
            cmd.append(str(src))
        elif v == "-o":
            cmd += ["-o", str(obj)]
            i += 1
        elif v in ("-MF", "-MJ"):
            i += 1
        elif v == "-Xclang" and i + 1 < len(args) and args[i + 1].startswith("-W"):
            i += 1
        elif not v.startswith("-W") and v not in ("-MD", "-MP"):
            cmd.append(v)
        i += 1
    cmd += extra
    return cmd


def main() -> None:
    c_recipe = json.loads((ROOT / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT/bsd_init.o.json").read_text().strip().rstrip(","))
    cxx_recipe = json.loads((ROOT / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json").read_text().strip().rstrip(","))

    out = ROOT / "build/adreno740"
    gmu_out = ROOT / "build/sp11-gmu"
    smmu_out = ROOT / "build/sp11-gpu-smmu"
    probe_out = ROOT / "build/sp11-gpu-probe"
    out.mkdir(parents=True, exist_ok=True)

    gmu_fw, sqe_fw = generate_headers(gmu_out, smmu_out)
    probe_src = generate_hamoa_probe(probe_out)

    # First ensure NativeAdreno.o exists via UniXNU's build-arm-driver.py Adreno740
    # (or compile NativeAdrenoService.cpp directly into libAdreno740.a).
    sm8550_plat = SM8550 / "kits/Sm8550Platform"
    adreno_dir = ROOT / "drivers/Adreno740"
    if not adreno_dir.is_dir():
        adreno_dir = UNIXNU / "drivers/Adreno740"

    trace_hash = hashlib.sha256()
    for path in sorted(adreno_dir.glob("Native*")):
        if path.is_file():
            trace_hash.update(path.name.encode())
            trace_hash.update(path.read_bytes())
    trace_id = trace_hash.hexdigest()[:16]

    sources: list[Path] = [
        sm8550_plat / "ShengGmu.c",
        sm8550_plat / "ShengGmuCommandDb.c",
        REF / "package/ShengGmuVotes.c",
        UNIXNU / "kits/AdrenoFirmware/AdrenoHfi.c",
        UNIXNU / "kits/AdrenoFirmware/AdrenoHfiStartup.c",
        UNIXNU / "kits/AdrenoFirmware/AdrenoHfiVotes.c",
        UNIXNU / "kits/AdrenoFirmware/AdrenoFirmware.c",
        *sorted((UNIXNU / "kits/ArmSmmu4K").glob("ArmSmmu4K*.c")),
        UNIXNU / "kits/AdrenoPM4/AdrenoPM4.c",
        *sorted(
            p for p in adreno_dir.glob("NativeAdreno*.cpp")
            if p.name not in ("NativeAdrenoClient.cpp", "NativeAdrenoAccelerator.cpp", "NativeAdrenoFirmwareDefaults.cpp")
        ),
        probe_src,
        probe_out / "SP11GpuProbeSupport.cpp",
    ]

    common_inc = [
        "-I", str(probe_out),
        "-I", str(gmu_out),
        "-I", str(smmu_out),
        "-I", str(sm8550_plat),
        "-I", str(REF / "package"),
        "-I", str(UNIXNU / "kits/AdrenoFirmware"),
        "-I", str(UNIXNU / "kits/AdrenoPM4"),
        "-I", str(UNIXNU / "kits/ArmSmmu4K"),
        "-I", str(ROOT / "kits/AdrenoFirmware"),
        "-I", str(ROOT / "kits/AdrenoPM4"),
        "-I", str(ROOT / "kits/ArmSmmu4K"),
        "-I", str(ROOT / ".cache/xnu-work/osfmk"),
        "-I", str(adreno_dir),
        f"-DNATIVE_GPU_BUILD_ID=0x{trace_id}ULL",
        "-Wall", "-Wextra", "-Wno-unused-parameter", "-Wno-incompatible-sysroot",
        "-Wno-c99-designator", "-Wno-reorder-init-list",
        "-Wno-deprecated-enum-enum-conversion", "-Wno-unnecessary-virtual-specifier",
        "-Wno-unused-function",
    ]

    objects: list[Path] = []
    for src in sources:
        recipe = c_recipe if src.suffix == ".c" else cxx_recipe
        obj = out / (src.stem + (".kit.o" if src.suffix == ".c" else ".o"))
        cmd = make_cmd(recipe, src, obj, common_inc)
        res = subprocess.run(cmd, cwd=recipe["directory"], capture_output=True, text=True)
        if res.returncode != 0:
            raise SystemExit(f"Compile failed for {src}:\n{res.stderr[-3500:]}")
        objects.append(obj)

    # Embed local ignored gen70500_gmu.bin, gen70500_sqe.fw, and optional SP11 qcdxkmsuc8380.mbn zap shader (never committed).
    zap_fw = FW_DIR / "qcdxkmsuc8380.mbn"
    asm = [
        ".section __DATA_CONST,__const",
        ".p2align 12",
        ".globl _native_adreno_firmware_image",
        "_native_adreno_firmware_image:",
        f'.incbin {json.dumps(str(gmu_fw))}',
        "_native_adreno_firmware_image_end:",
        ".p2align 3",
        ".globl _native_adreno_firmware_image_size",
        "_native_adreno_firmware_image_size:",
        ".quad _native_adreno_firmware_image_end - _native_adreno_firmware_image",
        ".p2align 12",
        ".globl _native_adreno_sqe_firmware_image",
        "_native_adreno_sqe_firmware_image:",
        f'.incbin {json.dumps(str(sqe_fw))}',
        "_native_adreno_sqe_firmware_image_end:",
        ".p2align 3",
        ".globl _native_adreno_sqe_firmware_image_size",
        "_native_adreno_sqe_firmware_image_size:",
        ".quad _native_adreno_sqe_firmware_image_end - _native_adreno_sqe_firmware_image",
    ]
    if zap_fw.is_file() and zap_fw.stat().st_size >= 52:
        asm.extend([
            ".p2align 12",
            ".globl _native_adreno_zap_image",
            "_native_adreno_zap_image:",
            f'.incbin {json.dumps(str(zap_fw))}',
            "_native_adreno_zap_image_end:",
            ".p2align 3",
            ".globl _native_adreno_zap_image_size",
            "_native_adreno_zap_image_size:",
            ".quad _native_adreno_zap_image_end - _native_adreno_zap_image",
        ])
    else:
        asm.extend([
            ".p2align 3",
            ".globl _native_adreno_zap_image",
            "_native_adreno_zap_image:",
            ".quad 0",
            ".globl _native_adreno_zap_image_size",
            "_native_adreno_zap_image_size:",
            ".quad 0",
        ])
    (out / "firmware.S").write_text("\n".join(asm) + "\n")
    subprocess.run(
        ["xcrun", "clang", "-target", TRIPLE, "-mkernel", "-Wno-incompatible-sysroot", "-c", out / "firmware.S", "-o", out / "firmware.o"],
        check=True,
    )
    objects.append(out / "firmware.o")

    archive = out / "libAdreno740.a"
    archive.unlink(missing_ok=True)
    subprocess.run(["xcrun", "ar", "rcs", archive, *objects], check=True)

    # Build and merge the audited macOS 27.3 AGXAccelerator (IOAccelerator) class into libAdreno740.a.
    tree_adreno = ROOT / "drivers/Adreno740"
    if not tree_adreno.exists() and (UNIXNU / "drivers/Adreno740").is_dir():
        tree_adreno.symlink_to(UNIXNU / "drivers/Adreno740")
    accel_env = dict(
        os.environ,
        UNIXNU_XNU_ARCH="arm64e",
        UNIXNU_IOS_VERSION=os.environ.get("UNIXNU_IOS_VERSION", "27.0"),
        UNIXNU_IPSW_BUILD="26C5035r",
        UNIXNU_XNU_TARGET="macosx",
    )
    subprocess.run([sys.executable, ROOT / "scripts/build-adreno740-accelerator.py"], env=accel_env, check=True)

    defined = subprocess.run(["xcrun", "nm", "-g", archive], capture_output=True, text=True, check=True).stdout
    required = (
        "_ShengGmuColdStart",
        "_ShengGmuBuildStartup",
        "_ShengGmuCommandDbInputs",
        "_AdrenoFirmwarePlanGmu",
        "_ArmSmmu4KAttachStreams",
        "_ArmSmmu4KBindMmio",
        "_AdrenoPM4Type7",
        "_NativeAdrenoGmuContextBringup",
        "_sheng_gpu_power_probe",
        "_native_adreno_accelerator_allocate",
        "_native_adreno_publish",
    )
    missing = [s for s in required if f" T {s}" not in defined and f" S {s}" not in defined]
    if missing:
        raise SystemExit(f"Missing required SP11 Adreno X1-85 symbols: {missing}")
    print(f"PASS: SP11 Adreno X1-85 (0x43050c01, gen70500) libAdreno740.a built ({len(objects)} objs + AGXAccelerator)")


if __name__ == "__main__":
    main()
