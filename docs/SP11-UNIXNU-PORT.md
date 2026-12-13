<!-- SPDX-License-Identifier: MIT -->
# Surface Pro 11 (Denali / X1E80100) Experimental UniXNU 4 KiB Port

**Status: EXPERIMENTAL offline architecture & scaffold. Hardware status: NOT RUN.**

Nothing in this branch has booted on a Surface Pro 11 yet, and no live SP11 hardware,
USB-C `q1n1` proxy, or internal NVMe partition was touched. This document audits the
exact deltas between the earlier `docs/SP11-UNIXNU-STUDY.md` (2026-11-10 on
`sa3eedo12-x-elite-port-feasibility`), current upstream UniXNU + Hamoa repositories
(2026-12-11), and verified Surface Pro 11 hardware facts, and defines a clean staged
bring-up plan isolated under [`unixnu/sp11/`](../unixnu/sp11/).

The baseline ASUS Zenbook A16 Snapintosh EL2 monitor, kexts, Metal plug-in, and
`tools/cycle.py` flow are **100% untouched** by this port.

## 1. Reconciliation with `docs/SP11-UNIXNU-STUDY.md` (2026-11-10 -> 2026-12-11)

The prior feasibility study (`docs/SP11-UNIXNU-STUDY.md` and `docs/SP11-GPU-UNIXNU.md`
on branch `sa3eedo12-x-elite-port-feasibility`, pinned to `UniXNU/UniXNU@d830d23b`)
correctly observed that as of November 2026:

- **0** UniXNU catalog entries targeted Hamoa / X1E80100 / Oryon v1 laptops;
- bare-metal macOS was shown only up to Recovery/`launchd` on one SM8550 tablet;
- UniXNU's GPU stack still depended on `metal2vulkan` + Turnip (copyleft linkage);
- there was no Bluetooth GENI UART driver for WCN7850.

### What changed upstream by 2026-12-11 [VERIFIED against pinned GitHub HEADs]

| Repository | Pinned HEAD | License | Concrete change relevant to SP11 |
| --- | --- | --- | --- |
| `UniXNU/UniXNU` | `7b1237932be1c66c85b39ddb702e1473deb1cc3b` | BSD-2-Clause-Patent (XNU patches target APSL-2.0 `xnu-12377.121.6`) | `board.toml` v2 + `porting.toml` v1 schemas; `macos-27.3-26C5035r` profile (`xnu-12377.121.6` + 75 arm64e 4K patches + 67 macOS parity patches); note `ccmd16/UniXNU@6f346bb4` adds `AAPL,phandle` ADT export needed by `IODTGetICellCounts`. |
| `UniXNU/DarwinBoot` | `59fcf5d493a579d1a8a81b758a06686ff23f3910` | BSD-2-Clause-Patent | Accepts `CurrentEL == 1` natively, consumes pre-built ADT sidecar (`kernel.macho.adt`, does **not** parse ACPI/FDT for XNU), accepts BGRA8888 GOP (`BootVideo.h`), and **refuses `KextCount != 0`** (all drivers must compile as static kernel archives). |
| `UniXNU/ArmCpu` | `7620b6517dd101e13467d1bf7eb27602ea6b2d2a` | BSD-2-Clause-Patent | Supports GICv3 `redistributor-stride`, virtual timer PPI 27, PSCI conduit from `/psci`, and software-pended SPI IPIs (`armcpu-spi-ipi=1`). |
| `ccmd16/UniXNU-yoga-slim7x` | `4ded231bec36f94cf84aaa1f95eeaf047a9baa9a` | Per-file MIT / BSD-3-Clause (no top-level LICENSE) | First Hamoa (`X1E-78-100`) UniXNU board port: `hamoa-oryon-smp.patch` (12 CPUs / 3 clusters / Aff1+Aff2 / single Clutch pset), `hamoa-12-cpu.patch` (ArmCpu 12 slots + SPI IPIs 1008..1019), `macos-4k-stack-alignment.patch`, `window-auto=0` + `use_contiguous_hint=0`, optional EL2->EL1 DarwinBoot patch. **Reality check:** all 14 areas in Yoga's `porting.toml` remain `status = "planned"`; Stage 1 reached BSD root storage setup via USB BOT, while APFS mount, `launchd`, 12-core SMP, NVMe, GPU, Wi-Fi/BT, and I2C-HID remain unverified on hardware. |
| `UniXNU/NativeMetal` | `e6fc48081f8ccf01c17d11fe4aabb98128549158` | MIT (Cargo workspace; no root `LICENSE` file) | Replaces `metal2vulkan`/Turnip with zero-LLVM-runtime AIR->NIR->ir3 + Rust `metal-plan` + `pm4-a740`. Currently supports **A740 (`0x43050a01`) and A750 (`0x43051401`) only** — **no X1-85 (`0x43050c01`)** or Hamoa GMU/RSC init yet. |
| `UniXNU/QcaBluetooth` | `a47409377c4f150fa8a92e5c6199a1c9bb376e2b` | **Mixed:** core/GENI **GPL-2.0-only**, `qbt_transport.c` **APSL-2.0**, `qbt_tty.c`/headers BSD-2-Clause-Patent | Board-agnostic WCN7850 GENI UART driver loading `qca/hmtbtfw20.tlv` + `qca/hmtnv20.bin` and exposing `/dev/cu.BLTH` (`bluetooth=1`). Core files MUST remain isolated from MIT code. |
| `ccmd16/Snapintosh-X1E` | `9a2bc41726d33222a34163245d12747fb008997f` | MIT + retained upstream headers | Confirms X1-85 A7xx rendering deltas: `has_fs_tex_prefetch = false` (`num_sampler_prefetch=0`), `BUFFERS_IN_SYSMEM=3` on `GRAS_SC_BIN_CNTL`/`RB_CNTL`, shared `RB_VIEWPORT_ZCLAMP`, and why native 4 KiB XNU avoids 16->4 KiB shadow page-table overhead on Oryon v1 (no `TGran16`). |

### Key architectural correction vs common assumptions

1. **Board config is `board.toml` (`schema_version = 2`), not `porting.toml`.**
   `porting.toml` (`schema_version = 1`) is the evidence/status ledger; `unixnu.toml` is
   the runtime boot-manager file.
2. **DarwinBoot cannot inject external kexts (`KextCount != 0` returns `EFI_UNSUPPORTED`).**
   Every SP11 driver ported from Snapintosh (`SnapSAMHID`, `SnapQCC2072`, NVMe, DPU 120 Hz,
   GPU) must be linked as a **static kernel archive** into `kernel.macho` with embedded
   IOKit personalities, not an AuxKC bundle.
3. **No runtime ACPI/FDT parsing in DarwinBoot.** XNU receives a statically generated Apple
   Device Tree sidecar (`kernel.macho.adt`) compiled from `unixnu/sp11/dts/sp11_denali.dts`.
4. **Native EL1 entry is the primary Stage 0/1 path.** Stock Surface UEFI enters at EL1
   under Gunyah (Secure Boot OFF). Upstream DarwinBoot runs natively at EL1 without
   `slbounce` or `tcblaunch.exe`; the Yoga EL2->EL1 drop patch (`patch-darwinboot-el2.py`)
   is kept strictly **opt-in** as a Stage 1/2 fallback only if Gunyah blocks PAC key writes,
   PCIe SMMUv3, or GPU SECVID at EL1.

## 2. Exact Delta Matrix: Yoga Slim 7x (`X1E-78-100`) vs Surface Pro 11 (`X1E80100` Denali)

| Subsystem | Yoga Slim 7x (`UniXNU-yoga-slim7x`) | Surface Pro 11 (Denali, live-verified on unit) | Porting Impact |
| --- | --- | --- | --- |
| **SoC & CPU topology** | `X1E-78-100`, 12 Oryon v1 cores, 3x4 clusters (`0x00000..0x20300`), `MIDR 0x512F0011` | `X1E80100`, 12 Oryon v1 cores, identical 3x4 clusters & MPIDRs (`0x00000..0x20300`), plus CPUCP SCMI v4 perf (`0x13`), 3 domains `PDP0..2`, `LEVEL_GET` at `0x17430118/120/128`, 13 OPPs (`0.806..3.42 GHz`) [OBSERVED on SP11] | Reuse Hamoa 12-core SMP & ArmCpu patches directly; add SP11 CPUCP SCMI telemetry node. |
| **GICv3, Timer & PSCI** | GICD `0x17000000`, GICR `0x17080000` stride `0x40000`, 19.2 MHz counter (5/4 -> 24 MHz), PPI 27 virtual timer, PSCI SMC, SPI IPIs `1008..1019` | Identical GICD/GICR/stride, 19.2 MHz counter, PPI 27, PSCI SMC; ITS (`0x17040000`) broken under Gunyah at EL1 [VERIFIED Linux `x1-el2.dtso`] | Identical Stage 1 GIC/timer/PSCI config; keep ITS disabled in DTS, enable `armcpu-spi-ipi=1`. |
| **Memory map** | 32 GiB RAM; 6 GiB Stage 1 window (`owned_memory_size = 0x180000000`, `window-auto=0`, `use_contiguous_hint=0`) | Verified Boot 42 `EfiConventionalMemory` high bank `0x880000000..0x1000000000` [OBSERVED on SP11] | Same 6 GiB Stage 1 window inside `0x880000000` for 16-page 4 KiB bootstrap table pool; adopt outside ranges later. |
| **Console / Debug** | `uart21` debug UART + left USB-C DWC3 CDC (0 bytes captured) + GOP `vc-text=1` | **No exposed debug UART** (`uart2` = Surface SAM EC, `uart14` = WCN7850 BT) | Must rely on **2880x1920 GOP BGRA console (`vc-text=1`, `serial=0`) + persistent USB ESP log** (+ optional USB-C `usb_1_ss0/ss1` CDC). |
| **Display & 120 Hz** | 2944x1840 OLED GOP only; no DPU/backlight driver | `ATNA30DW01-1` **2880x1920 OLED** on `mdss_dp3` (`0x0aea0000`), DPU 9.2 `INTF_5` (`0x0ae3a000`), `CTL_0` (`0x0ae16000`, `MERGE_3D_ACTIVE=1`), 4-lane HBR3 at `712.091 MHz`, GOP `FMT=1` BGRA8888; seamless **60 Hz (`Vtotal=3904`) <-> 120 Hz (`Vtotal=1952, Vstart=24`)** via 5 timing regs + `CTL_0` `INTF_5` flush (`0x20` / `0x80000000`); DPCD 12-bit PWM backlight on `DP3_AUX` (`0x0aea0200`, `0x721..0x723`) [OBSERVED on SP11] | Stage 1 GOP works immediately (`FMT=1` matches `BootVideo.h`); Stage 3 ports our verified 5-reg 60/120 Hz toggle and DPCD backlight. |
| **Storage** | External right-port USB BOT (`ShengUfs`/`RamBlock` adaptation); no NVMe | **Samsung NVMe (`144d:a80b`)** on PCIe6a (seg 6, ECAM `0x70000000`, RP `17cb:0111`, PCIe SMMUv3 `0x15400000`, StreamID `0x60000`); existing macOS 27 APFS on **GPT Entry #5** [OBSERVED on SP11] | Stage 1 uses external USB / `RamBlock` with **zero internal NVMe writes**; Stage 2 qualifies PCIe6a DMA/MSI at EL1 and enforces GPT partition fence protecting entries 1..4. |
| **Input & Battery** | Standard I2C-HID keyboard + touchpad (not started) | **Surface Type Cover + Battery via Surface Serial Hub (SSH)** over **GENI UART2** (`0x00B88000`, QUP0 SE2, SPI 584, 64 MHz / 4 Mbaud, GPIOs 8..11 + wake 91); existing MIT driver `drivers/snap-sam-hid/` + `compat/sam-frame.{c,h}` [OBSERVED on SP11] | Major divergence from Yoga: compile `SnapSAMHID` + `sam-frame` as a Stage 2 static archive matching `/arm-io/sam-uart-hid`. |
| **GPU** | Adreno X1-85 (`0x43050c01`, gen70500); not started in Yoga UniXNU | Verified live on SP11: **OPP 4 (`687 MHz`) rock-solid at 44-49 C**; requires `num_sampler_prefetch=0`, `BUFFERS_IN_SYSMEM=3`, shared `RB_VIEWPORT_ZCLAMP`, single `CP_MEMCPY <= 1 MiB` [OBSERVED on SP11 / Snapintosh-X1E] | Stage 3 chooses between Path 3A (extend `NativeMetal` + `Adreno740` for `0x43050c01`) and Path 3B (port Snapintosh `AdrenoX2` + `AdrenoMetal` + `air2ir3` to EL1 static archive). |
| **Wi-Fi 7** | WCN7850 PCIe (not started) | Verified live on SP11: **WCN7850 (`17cb:1107`)** on PCIe4 (`ECAM 0x7C000000`, `BAR0 0x7C400000`, `GCC_PCIE_4_GDSC 0x0016B004`, `PARF_LTSSM 0x01C081B0`, GPIOs 214/117/146/147/148); existing `drivers/snap-qcc2072/` [OBSERVED on SP11] | Stage 3 ports verified `SnapQCC2072` (or evaluates `Ath12kWifi`) once Stage 2 PCIe/SMMUv3/MSI is proven at EL1. |
| **Bluetooth 5.4** | WCN7850 on `uart14` (`0x00A98000`, SPI 806, GPIOs 56..59, `BT_EN=116`) — identical pinout to SP11 [VERIFIED Linux] | Verified live on SP11: **WCN7850 (`SoC ID 0x40170200` v2.0, `Board ID 0x0000`)** on GENI UART14 (`0x00A98000`, QUP1 SE6, SPI 806 / INTID 838, `GCC+0x52008` vote `0x103C0000`, `cmd_rcgr=0x18770`, `BT_EN=116`, `WLAN_EN=117`, `WCN_SW_EN=214` HIGH from UEFI); `115200 -> 0xFC48 0x11 -> 3.2 Mbaud (51.2 MHz / 16)` + `hmtbtfw20.tlv`/`hmtnv20.bin`; stock `bluetoothd` H4 `/dev/cu.BLTH` via `bt-transport-override=1` [OBSERVED on SP11] | **Baud-rate catch:** mainline Linux `gcc-x1e80100.c` S6 table lists 48 MHz (exact 3.0 Mbaud @ 16x) but omits 51.2 MHz; model both `3.2 Mbaud @ 51.2 MHz` and `3.0 Mbaud @ 48 MHz` fallback. Keep GPL-2.0-only `QcaBluetooth` strictly opt-in and isolated from MIT files! |
| **Thermal Guard** | Not implemented | Hamoa `TSENS0..3` read-only windows (`SROT 0x0c222000`, `TM 0x0c271000`, stride `0x1000`, 4x16 sensors) [VERIFIED Linux / Snapintosh] | Enforce read-only TSENS monitoring + AC power / >= 50% battery before any Stage 1-3 hardware run. |

## 3. Staged Bring-Up Plan & Qualification Gates

Every stage uses an **external USB-C FAT32 ESP** until Stage 2 explicitly qualifies
bounded internal NVMe access. Never touch the internal Windows/EFI partitions (GPT
Entries #1-#4).

### Stage 0: Offline Validation & Read-Only EL1 Firmware Probe (No Internal Disk)

- **Objective:** Verify every config, DTS, C register map, and patch manifest offline on
  the Mac host, then boot a read-only external USB EFI probe on SP11 (Secure Boot OFF,
  AC power or >= 50% battery) to capture EL1 handoff facts.
- **Host Exit Criteria (verified in this branch):**
  - `python3 unixnu/sp11/scripts/verify_sp11_unixnu.py --check-all` -> `PASS`
  - `python3 tools/test-sp11-unixnu-port.py` -> `PASS` (including all negative mutants)
  - `build/test-sp11-unixnu-hwmap` (ASan+UBSan) -> `PASS`
- **Hardware Gate G0 (supervised, NOT RUN):** Record `CurrentEL` (expected `1`), `MIDR_EL1`
  (`0x512F0011`), `CNTFRQ_EL0` (`19200000`), GOP mode (`2880x1920` BGRA8888), `GetMemoryMap()`
  high bank (`0x880000000`), and whether EL1 can write PAC keys (`APIAKey*`) without trapping.

### Stage 1: DarwinBoot + 4 KiB `xnu-12377` + Hamoa 12-Core SMP + GOP Console

- **Objective:** Reach XNU `PE_init_platform` -> 12-core PSCI SMP -> BSD `RamBlock`/USB root
  with readable `vc-text=1` GOP output and persistent USB ESP logs.
- **Configuration:** `unixnu/sp11/board.toml`, `configs/sp11_macos_defconfig`,
  `dts/sp11_denali.dts` (Stage 1 nodes enabled, Stage 2/3 nodes `disabled`), `AAPL,phandle`
  ADT patch, `hamoa-oryon-smp.patch`, `hamoa-12-cpu.patch`, `macos-4k-stack-alignment.patch`.
- **Gate G1.1 (Single-core entry):** Boot with `smp=0` first; confirm DarwinBoot green
  marker, 4 KiB MMU enable, `use_contiguous_hint=0` early lockdown, virtual timer PPI 27
  ticks, and readable `vc-text=1` console on 2880x1920 OLED.
- **Gate G1.2 (12-core SMP + Watchdog):** Enable `smp=1 armcpu-spi-ipi=1 armcpu-self-ipi=1`;
  confirm `ArmCpu: 12/12 cores running after PSCI startup calls`, zero Gunyah watchdog resets
  over a 5-minute soak, and clean read-only `TSENS0..3` readings.
- **Fallback trigger (Decision D-EL2):** If G0/G1 discovers Gunyah traps PAC key writes or
  blocks required system/MMIO access at EL1, enable opt-in `SP11_DARWINBOOT_EL2_DROP`
  (`slbounce` -> DarwinBoot EL2->EL1 drop) rather than hacking around EL1 traps.

### Stage 2: NVMe (PCIe6a) + APFS + Surface SAM HID (UART2)

- **Objective:** Boot macOS 27 userspace (`launchd`) from APFS with working Type Cover
  keyboard, precision touchpad, and battery telemetry.
- **Gate G2.1 (PCIe6a SMMUv3 & Non-ITS MSI Qualification):** Read-only PCIe6a ECAM
  (`0x70000000`) probe verifying RP `17cb:0111` + EP `144d:a80b`, DMA coherence through
  PCIe SMMUv3 (`0x15400000`, StreamID `0x60000`), and non-ITS MSI delivery via PCIe
  controller receiver (since Gunyah ITS `0x17040000` is broken at EL1). If Gunyah blocks
  PCIe SMMUv3 DMA at EL1, trigger Decision D-EL2.
- **Gate G2.2 (Read-Only -> Bounded APFS):** Validate read-only NVMe Identify + GPT header
  parse first. Enforce `sp11_nvme_gpt_write_allowed()` (refuse GPT entries 1..4) before
  mounting an isolated APFS test volume or existing macOS 27 APFS container on GPT Entry #5.
- **Gate G2.3 (Surface SAM HID Static Archive):** Enable `sam-uart-hid@b88000` in DTS and
  build Snapintosh's MIT `SnapSAMHID` + `compat/sam-frame.{c,h}` as a static kernel archive
  (`CONFIG_SP11_SAM_UART2_HID=y`) matching `/arm-io/sam-uart-hid`. Verify keyboard (`iid=1`),
  PTP touchpad (`iid=3`), and battery (`TC=0x02`) at 4 Mbaud.

### Stage 3: Adreno X1-85 Metal + 120 Hz OLED + WCN7850 Wi-Fi 7 & Bluetooth 5.4

- **Objective:** Hardware-accelerated Metal desktop at 60/120 Hz with native wireless.
- **Gate G3.1 (Adreno X1-85 GPU):** Choose one clean path (no parallel proliferation):
  - *Path 3A (UniXNU-native):* Extend MIT `UniXNU/NativeMetal` (`air_to_nir_cabi.h`, `pm4-a740`)
    and `UniXNU/Adreno740` for `chip_id=0x43050c01` (`gen70500_gmu.bin`/`gen70500_sqe.fw`),
    Hamoa 19-write RSC/PDC + IFPC quirk, OPP 4 (`687 MHz`) initial ceiling, `has_fs_tex_prefetch=false`,
    `BUFFERS_IN_SYSMEM=3`, shared `RB_VIEWPORT_ZCLAMP`, and `CP_MEMCPY <= 1 MiB`.
  - *Path 3B (Snapintosh-proven):* Port our SP11-verified `AdrenoX2` + `AdrenoMetal.bundle` +
    `air2ir3` to an EL1 static kernel archive (replacing EL2 monitor calls with direct EL1 ring
    + GPU SMMU calls while keeping GPL-2.0-only `adreno-a7xx-protect-tables.h` strictly separated).
- **Gate G3.2 (120 Hz OLED + Backlight):** Enable `display-subsystem@ae00000` (`CONFIG_SP11_DPU_120HZ=y`),
  port the verified 5-register `Vtotal=3904 (60 Hz) <-> Vtotal=1952, Vstart=24 (120 Hz)` toggle
  with `CTL_0` `INTF_5` flush (`0x20` / `0x80000000`) and DPCD 12-bit PWM backlight (`0x721..0x723`).
- **Gate G3.3 (WCN7850 Wi-Fi 7 & Bluetooth 5.4):**
  - *Wi-Fi 7:* Enable `pcie4_wifi` (`0x7C000000` / `BAR0 0x7C400000`, `CONFIG_SP11_WCN7850_WIFI=y`)
    and adapt our verified SP11 `drivers/snap-qcc2072` (or UniXNU `Ath12kWifi`) as a static archive.
  - *Bluetooth 5.4:* Enable `bt_uart14` (`0x00A98000`, SPI 806, GPIOs 56..59, `BT_EN=116`).
    Verify 115200 -> `0xFC48 0x11` -> `3.2 Mbaud (51.2 MHz / 16)` (with `3.0 Mbaud @ 48 MHz`
    fallback per mainline `gcc-x1e80100.c`) -> `hmtbtfw20.tlv` + `hmtnv20.bin` -> `/dev/cu.BLTH`
    with `bt-transport-override=1` (stock `bluetoothd`) / `bluetooth=1`.

## 4. License Boundaries & Provenance Discipline

Per `AGENTS.md` Rules 1 and 4:

- **MIT (`SPDX-License-Identifier: MIT`):** All files under `unixnu/sp11/`, `docs/SP11-UNIXNU-PORT.md`,
  `tools/test-sp11-unixnu-port.py`, and `tools/test-sp11-unixnu-hwmap.c`.
- **BSD-2-Clause-Patent:** Upstream `UniXNU/UniXNU`, `DarwinBoot`, `ArmCpu`, `ArmDTPlatform`,
  `GopFramebuffer`, `XnuPrelink`, and `QcaBluetooth` tty/header files. Referenced by commit pin
  in `feeds.toml` and `patches/manifest.json`; no code copied.
- **APSL-2.0 (`xnu-12377` and its patch series):** Referenced upstream in `patches/manifest.json`
  and `patches/xnu/*series`; never mixed into MIT source files.
- **GPL-2.0-only (`UniXNU/QcaBluetooth` core/GENI, Linux `CP_PROTECT` tables):** Strictly isolated
  behind opt-in flags (`CONFIG_SP11_QCA_BLUETOOTH_GPL=n` by default) and explicitly tagged
  `gpl-isolated-opt-in` in `patches/manifest.json`. The offline verifier fails if any GPL item is
  marked `default-on` or placed in a permissive boundary.
- **Never committed:** macOS IPSWs, kernelcaches, KDK files, reconstructed private Apple
  class-layout headers (`*26A428.h`), trust caches, `gen70500_*`, `ath12k/WCN7850/*`,
  `hmtbtfw20.tlv`, `hmtnv20.bin`, or personal UUIDs/paths/SSIDs.
