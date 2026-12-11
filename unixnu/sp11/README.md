<!-- SPDX-License-Identifier: MIT -->
# Surface Pro 11 (Denali / X1E80100) UniXNU Port Scaffold

**Status: EXPERIMENTAL offline scaffold. Hardware status: NOT RUN.**

This directory holds an isolated, opt-in **UniXNU** (patched 4 KiB open-source `xnu-12377` +
`DarwinBoot`) device repository scaffold for the **Microsoft Surface Pro 11 (Snapdragon X1E80100
Hamoa, 2880x1920 OLED, Adreno X1-85, WCN7850 Wi-Fi 7/BT 5.4, Surface SAM Type Cover)**.

It does **not** touch the baseline ASUS Zenbook A16 Snapintosh monitor, kexts, Metal plug-in, or
`tools/cycle.py` workflows. Read [docs/SP11-UNIXNU-PORT.md](../../docs/SP11-UNIXNU-PORT.md) for the
full delta audit against `docs/SP11-UNIXNU-STUDY.md` and `ccmd16/UniXNU-yoga-slim7x`, the staged
bring-up plan (Stages 0/1 -> 2 -> 3), hardware safety gates, and license boundaries.

## Layout

| Path | Role | License |
| --- | --- | --- |
| `board.toml` | UniXNU `schema_version = 2` board profile for `surface-pro-11` | MIT |
| `porting.toml` | UniXNU `schema_version = 1` per-area status & evidence ledger | MIT |
| `feeds.toml` | Pinned upstream UniXNU / Hamoa / driver reference commits | MIT |
| `configs/sp11_macos_defconfig` | Stage 1 4 KiB ARM64e macOS 27 kernel defconfig (Stage 2/3 opt-in) | MIT |
| `dts/sp11_denali.dts` | `dtc`-compilable Surface Pro 11 Device Tree (12-core Hamoa + staged peripherals) | MIT |
| `include/sp11_hw_map.h` | Freestanding C11 hardware register map & architectural `_Static_assert`s | MIT |
| `patches/manifest.json` | Machine-validated Stage 0-3 patch/component & license-boundary manifest | MIT |
| `patches/xnu/hamoa-series` | Ordered Hamoa SMP/platform patch series references | MIT |
| `patches/xnu/series` | Ordered SP11 board patch series placeholder (Stage 1) | MIT |
| `scripts/verify_sp11_unixnu.py` | Offline schema, `dtc`, cross-file register, license, and host-prereq verifier | MIT |

## Offline Host Validation (Zero Hardware Access)

Run from the repository root:

```sh
# 1. Full offline scaffold, DTS (dtc), cross-file register map, and license verification
python3 unixnu/sp11/scripts/verify_sp11_unixnu.py --check-all

# 2. Inspect local host build prerequisites (Xcode, LLVM, dtc, Rust, mtools, unifdef, UniXNU)
python3 unixnu/sp11/scripts/verify_sp11_unixnu.py --check-host-prereqs

# 3. Run the Python regression + deliberately-faulty negative mutant suite
python3 tools/test-sp11-unixnu-port.py

# 4. Run the C11 ASan+UBSan hardware register map & math invariant suite
cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
   -Iunixnu/sp11/include tools/test-sp11-unixnu-hwmap.c -o build/test-sp11-unixnu-hwmap \
   && build/test-sp11-unixnu-hwmap
```

## Local Inputs Never Committed

Consistent with `AGENTS.md` Rule 1, this tree ships **zero** Apple, Qualcomm, or Microsoft binaries,
firmware blobs, IPSW files, kernelcaches, trust caches, or reconstructed private headers. To build a
Stage 1 image outside Git using a local `UniXNU/UniXNU` checkout:

1. Obtain your own macOS 27 restore image (`IPSW`) and Xcode SDKs locally.
2. Supply local Qualcomm firmware files only when entering Stage 3 (`gen70500_sqe.fw`,
   `gen70500_gmu.bin`, `ath12k/WCN7850/hw2.0/*`, `qca/hmtbtfw20.tlv`, `qca/hmtnv20.bin`) under an
   ignored path.
3. Keep `CONFIG_XNU_OWNER_DATA_VOLUME_UUID` and any machine-specific overrides in an ignored local
   config (`unixnu.local.toml`), never in Git.
4. For Stage 0/1 supervised hardware runs, stage strictly onto an **external USB-C FAT32 ESP** with
   AC power (or >= 50% battery) and never touch the internal NVMe until Stage 2 Gate G2.1 passes.
