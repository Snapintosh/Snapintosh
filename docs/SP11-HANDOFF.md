# Surface Pro 11 Carry-Over Guide (Milestone: Boot 493)

This document records the verified Surface Pro 11 (Snapdragon X1E80100 Hamoa,
Adreno X1-85, 2880x1920 ATNA30DW01-1 OLED, WCN7850 Wi-Fi 7/BT 5.4, Type Cover
SAM) desktop milestone on stock macOS 27 (`26A428`, 12-core `T6041` / `mac16j`),
the exact commands to rebuild and launch it, and the recommended next tracks.

## 1. Verified Hardware Status (Boot 493)

| Subsystem | Status | Evidence / Notes |
| --- | --- | --- |
| Stock macOS 27 desktop (`26A428`) | VERIFIED | 12 physical Oryon v1 cores (`--t6041-12c --smp-cores 12 --guest-ram-gb 26`), 4K user pmaps (`--user-4k`), native PAC batch, fine SPTM locks, writable NVMe ANS2 window |
| 120 Hz OLED + Metal A7XX | VERIFIED | `120.00 Hz` (`CVDisplayLink` median `8.33 ms`), `adreno_coherent=1` (`maintained=0 MiB`), direct-source BGRA8888 scanout (`~1.9–3.2 ms`/frame copy), 100% 120 Hz timer-mode relatch |
| Thermals & CPU DVFS | VERIFIED | Dynamic 3-cluster CPUCP SCMI DVFS (`0.81–3.44 GHz`, 0 refusals, 54–61 °C die across 20–30 min runs), EC remains fan/chassis owner |
| Wi-Fi 7 (WCN7850) | VERIFIED | `SnapintoshQCC2072.kext` (`wcn7850-rocksolid`), full DHCP/HTTPS/SSH across 25+ min boots, clean reset back to PBL (`EE=0x0`) on exit |
| Native Bluetooth 5.4 (WCN7850) | VERIFIED | `SnapBTUART.kext` (`/dev/cu.BLTH`, 3.2 Mbaud GENI SE6), atomic H4 RX framing, `0xFE37/0xFE29` -> `0x2041/0x2042`, `0xFE3B` stats; stock `bluetoothd` stays `State: On` (`0.0%` idle CPU, live BLE + Classic discovery) |
| Native Trackpad + Keyboard + Battery | VERIFIED | `SnapSAMHID.kext`: `SnapSAMTrackpadDevice` (`IOHIDDevice`, `0x05AC:0x0265`) binds natively to stock `AppleMultitouchTrackpadHIDEventDriver` + `AppleMultitouchDevice` (`112.75x57.30 mm`, `2127x1081`, System Settings -> Trackpad, `1427/1427` 3-4 finger continuations matched, `0` dropped; `sam_legacy_mouse=1` boot-arg fallback) |
| Dynamic GPU DVFS (`--gpu-dvfs`) | EXPERIMENTAL | Static `--gpu-opp 4` (`687 MHz`) is rock-solid and cleanly collapses GX on exit (`prepare_slumber`). Dynamic HFI voting up to `OPP 6` (`800 MHz`) hit a GMU error (`F2H_ERROR` -> `CM3_FAULT`) on vote #19 during Boot 491, latching `GX_GDSCR` until a full power-off cycle. Keep `--gpu-opp 4` static for daily boots until fixed |

## 2. Repository & Branch Map

The SP11 desktop build spans this repository, `q1n1`, and three submodule kexts:

| Component | Repository / Path | Branch |
| --- | --- | --- |
| Main EL2 monitor, SAM HID, BT UART, launcher, tests | `Snapintosh` (this repo) | `sa3eedo12-x-elite-port-feasibility` |
| Q1N1 host tools (`sp11gpu.py`, `q1n1proxy.py`) | `$Q1N1_SP11_TREE` (`q1n1` fork) | `sa3eedo12-sp11-boot` |
| IOGPU + 120 Hz `AdrenoDisplay` kext | `gpu/adreno-kext/kext` (`SnapAdreno`) | local branch `sa3eedo12-sp11-120hz` |
| A7XX Metal userspace plug-in | `gpu/adreno-kext/plugin` (`SnapMetal`) | local branch `sa3eedo12-sp11-a7xx-metal` |
| WCN7850 Wi-Fi 7 kext | `drivers/snap-qcc2072` (`SnapQCC2072`) | local branch `sa3eedo12-sp11-wcn7850` |

> **Submodule note:** Always keep `Q1N1_SP11_TREE` pointed at the `sa3eedo12-sp11-boot`
> checkout (which has verified `GPU_CC_PLL1` offsets and `sp11gpu.py` OPPs).
> Locally generated private Apple headers (`*26A428.h`), firmware (`downloads/firmware/`),
> and kernelcaches (`downloads/extracted/j616cap/kernelcache.release.mac16j`)
> are never committed; rebuild them locally per `AGENTS.md` and `docs/BUILDING.md`.

## 3. Rebuilding Components & Linking the 4-Bundle `mac16j` AuxKC

### Host unit tests (run before hardware boots)

```sh
clang -std=gnu11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
  -Idrivers/snap-sam-hid/src tools/test-sam-mt2.c drivers/snap-sam-hid/src/sam-mt2.c -o build/test-sam-mt2 && build/test-sam-mt2
clang -std=gnu11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
  -Idrivers/snap-sam-hid/src tools/test-sam-ptp.c drivers/snap-sam-hid/src/sam-hid-parse.c -o build/test-sam-ptp && build/test-sam-ptp
clang -std=gnu11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
  -Idrivers/snap-bt-uart/include tools/test-bt-uart-ring.c -o build/test-bt-uart-ring && build/test-bt-uart-ring
```

### Build kexts & link `mac16j` autoload AuxKC

```sh
sh drivers/snap-sam-hid/build.sh
sh drivers/snap-bt-uart/build.sh
# Build AdrenoX2.kext (ADRENO_DISPLAY_REFRESH_OPTIN=1) and SnapintoshQCC2072.kext in their worktrees.

mkdir -p build/auxkc-sp11-mac16j
sudo build/kmutil-auxkc.sh \
  --boot downloads/extracted/j616cap/kernelcache.release.mac16j \
  build/auxkc-sp11-mac16j/aux-adreno-sam-wifi-bt.kc \
  "$ADRENO_KEXT" \
  build/snap-sam-hid/SnapSAMHID.kext \
  "$QCC2072_KEXT" \
  build/snap-bt-uart/SnapBTUART.kext

SHA=$(shasum -a 256 build/auxkc-sp11-mac16j/aux-adreno-sam-wifi-bt.kc | awk '{print $1}')
rm -f build/auxkc-sp11-mac16j/aux-adreno-sam-wifi-bt-autoload.kc \
      build/auxkc-sp11-mac16j/autoload-record.json
python3 tools/auxkc-autoload.py \
  --expected-sha256 "$SHA" \
  --bundle org.snapintosh.driver.AdrenoX2 \
  --bundle org.snapintosh.driver.SnapSAMHID \
  --bundle org.snapintosh.driver.SnapintoshQCC2072 \
  --bundle org.snapintosh.driver.SnapBTUART \
  --record build/auxkc-sp11-mac16j/autoload-record.json \
  build/auxkc-sp11-mac16j/aux-adreno-sam-wifi-bt.kc \
  build/auxkc-sp11-mac16j/aux-adreno-sam-wifi-bt-autoload.kc
```

## 4. Launching on Surface Pro 11

### Cold-boot CPUCP prerequisite

Immediately after a fresh cold power-on into Q1N1, CPU Clusters 1 and 2 have
not yet been woken, so `LEVEL_GET` reads `[1, 0, 0]`. Wake cores `0x10000`
(slot 4) and `0x20000` (slot 8) via `PSCI_CPU_ON (0xC4000003)` into
`sp11-live-boot.py`'s WFE park stub (`0x5041524B31535031` at
`0xfd0000400 + slot * 64`) before running `sp11-live-boot.py`; CPUCP then
publishes `[1, 1, 1]`.

### Verified Boot 493 launch command

```sh
SNAP_TXM_ASPACE_WIDE=1 \
Q1N1_SP11_TREE="$Q1N1_SP11_TREE" \
python3 -u tools/sp11-live-boot.py \
  --monitor build/sp11-installed-mon-dvfs7-fine-all/xnuboot.bin \
  --auxkc build/auxkc-adreno-sam-wifi-bt-sp11-mac16j-mt2/aux-adreno-sam-wifi-bt-autoload.kc \
  --trust-additions build/arm64e-compiler/lenient-a7xx-bgra-pipe-icons-nocopy/trust-additions.json \
  --nvme-window build/sp11-nvme/window-installed.json --nvme-installed --nvme-writable \
  --txm-native-image build/sp11-installed-mon/txm-native-sp11.bin --txm-reduced-security \
  --wdt-no-pmu --hide-amx --t6041-12c --smp-cores 12 --guest-ram-gb 26 \
  --user-4k --sysreg-zero --refmod-skip --dt-syscfg-empty \
  --cpu-dvfs-preflight --gpu-opp 4 --gpu-va-wide --present-beam --refresh 120 \
  --sam-input --wifi-wcn7850 --bt-wcn7850 \
  --extra-boot-args "adreno_coherent=1" \
  --report-out build/sp11-report.bin \
  --watchdog 1800
```

Cleanly returning to Q1N1 from macOS: click **Apple menu -> Restart** inside
macOS. APFS flushes cleanly, the EL2 monitor traps `EV_DEVICE_RESET`, and
`sp11-live-boot.py` runs `PREPARE_SLUMBER` + `cx_collapsed` + WCN7850 reset.

### Hardware Safety Invariants

- Never submit a single `CP_MEMCPY` larger than 1 MiB.
- Never read reserved/write-only `IPCC` offsets (`0x00408000 + 0x04 / +0x0C`).
- Without AOSS+GMU ACD enabled, do **not** run `--gpu-opp > 6` or dynamic
  `--gpu-dvfs` until the GMU `F2H_ERROR` on OPP transitions is resolved (a GMU
  `CM3_FAULT` latches `GX_GDSCR` on until a full hardware power-off cycle).
- Never invoke `/usr/bin/python3` on the guest over SSH (it triggers the macOS
  Command Line Tools installer).
- Use `/usr/bin/log` rather than bare `log` on the guest.

## 5. Next Engineering Tracks to Carry Over

1. **Q1N1 EL2 GPU polish (fastest impact on Spotlight/window animations):**
   - Diagnose why dynamic GPU DVFS (`compat/gpu-dvfs.h` + `sp11gpu.py`) triggered
     `F2H_ERROR` on vote #19 (`OPP 5/6`) during Boot 491, then add AOSS+GMU ACD
     support so the X1-85 safely scales across `300–1,100 MHz`.
   - Replace the remaining ~2 ms/frame CPU dirty-row scanout copy in
     `AdrenoDisplay` with GPU-side blit or direct scanout targeting.
2. **Bare-metal 4K XNU exploration (separate branch, see `docs/SP11-UNIXNU-STUDY.md`):**
   - Start with a bounded UEFI -> EL1 4K XNU boot-to-serial proof of concept on
     a separate branch while keeping this Q1N1 desktop branch intact.
   - Key Hamoa drivers required before desktop parity: GICv3/timer/PSCI,
     PCIe + SMMUv3 + NVMe, DPU/eDP, GENI UART (SAM + BT), WCN7850, and an EL1
     Adreno GMU/SMMU stack.
