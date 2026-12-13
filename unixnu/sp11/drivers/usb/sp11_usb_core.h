/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa X1E80100) USB-C DWC3 xHCI host core helpers.
 * Freestanding C11 (zero libc, zero heap allocation) for XNU static archives
 * and host ASan/UBSan test suites.
 *
 * Hardware facts verified from upstream Linux hamoa.dtsi & gcc-x1e80100.c:
 *   Port 0 (usb_1_ss0): 0x0A600000 (0xFC100 B), GIC_SPI 355 (INTID 387),
 *                       APPS_SMMU SID 0x1420, dma-coherent,
 *                       GCC GDSC 0x39004, MASTER 0x39018, CFG_AXI 0x3908C, AGGR_AXI 0x39090
 *   Port 1 (usb_1_ss1): 0x0A800000 (0xFC100 B), GIC_SPI 357 (INTID 389),
 *                       APPS_SMMU SID 0x1460, dma-coherent,
 *                       GCC GDSC 0xA1004, MASTER 0xA1018, CFG_AXI 0xA108C, AGGR_AXI 0xA1090
 */
#ifndef SNAP_UNIXNU_SP11_USB_CORE_H
#define SNAP_UNIXNU_SP11_USB_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_hw_map.h"

#define SP11_USB_NUM_PORTS           2u
#define SP11_USB_XHCI_WINDOW_SIZE    UINT32_C(0x00008000)
#define SP11_USB_DWC3_GLOBAL_OFF     UINT32_C(0x0000C000)
#define SP11_USB_DWC3_GLOBAL_SIZE    UINT32_C(0x00001000)

/* Verified Hamoa DWC3 GIC interrupt IDs (32 + GIC_SPI). */
#define SP11_USB_SS0_INTID           (32u + 355u)
#define SP11_USB_SS1_INTID           (32u + 357u)

/* Verified Hamoa APPS_SMMU stream IDs (hamoa.dtsi:5306, 5396). */
#define SP11_USB_SS0_SID             UINT16_C(0x1420)
#define SP11_USB_SS1_SID             UINT16_C(0x1460)

/* Verified Hamoa GCC offsets from SP11_GCC_BASE (0x00100000, gcc-x1e80100.c). */
#define SP11_GCC_USB30_PRIM_GDSC     UINT32_C(0x39004)
#define SP11_GCC_USB30_PRIM_MASTER   UINT32_C(0x39018)
#define SP11_GCC_USB30_PRIM_CFG_AXI  UINT32_C(0x3908C)
#define SP11_GCC_USB30_PRIM_AGGR_AXI UINT32_C(0x39090)

#define SP11_GCC_USB30_SEC_GDSC      UINT32_C(0xA1004)
#define SP11_GCC_USB30_SEC_MASTER    UINT32_C(0xA1018)
#define SP11_GCC_USB30_SEC_CFG_AXI   UINT32_C(0xA108C)
#define SP11_GCC_USB30_SEC_AGGR_AXI  UINT32_C(0xA1090)

/* DWC3 global register offsets relative to core_base + 0xC000. */
#define SP11_DWC3_GCTL               UINT32_C(0x110)
#define SP11_DWC3_GSNPSID            UINT32_C(0x120)
#define SP11_DWC3_GUSB2PHYCFG0       UINT32_C(0x200)
#define SP11_DWC3_GUSB3PIPECTL0      UINT32_C(0x2C0)

#define SP11_DWC3_GCTL_PRTCAP_SHIFT  12u
#define SP11_DWC3_GCTL_PRTCAP_MASK   (3u << 12)
#define SP11_DWC3_GCTL_PRTCAP_HOST   1u

/* Verified Hamoa SPMI PMIC Arbiter v7 & SMB2360 eUSB2 repeater facts
 * (hamoa.dtsi:6075-6116, hamoa-pmics.dtsi:668-697, phy-qcom-eusb2-repeater.c). */
#define SP11_SPMI_CORE_BASE          UINT64_C(0x0C400000)
#define SP11_SPMI_CORE_SIZE          UINT32_C(0x00003000)
#define SP11_SPMI_BUS1_CNFG_BASE     UINT64_C(0x0C432000)
#define SP11_SPMI_BUS1_CNFG_SIZE     UINT32_C(0x00004000)
#define SP11_SPMI_OBSRVR_BASE        UINT64_C(0x0C440000)
#define SP11_SPMI_CHNLS_BASE         UINT64_C(0x0C500000)
#define SP11_SMB2360_0_PPID          UINT16_C(0x07FD) /* usb_1_ss0 (bottom port) */
#define SP11_SMB2360_1_PPID          UINT16_C(0x0AFD) /* usb_1_ss1 (top port) */
#define SP11_EUSB2_RPTR_STATUS       UINT8_C(0x08)
#define SP11_EUSB2_EN_CTL1           UINT8_C(0x46)
#define SP11_EUSB2_FORCE_EN_5        UINT8_C(0xE8)
#define SP11_EUSB2_FORCE_VAL_5       UINT8_C(0xED)
#define SP11_EUSB2_CLK_19P2M_EN      UINT8_C(0x40)

struct sp11_usb_port_hw {
    uint64_t core_base;
    uint32_t intid;
    uint16_t sid;
    uint16_t repeater_ppid;
    uint32_t gcc_gdsc_off;
    uint32_t gcc_master_off;
    uint32_t gcc_cfg_axi_off;
    uint32_t gcc_aggr_axi_off;
};

struct sp11_spmi_v7_apid {
    bool     found;
    uint16_t apid;
    uint8_t  owner_ee;
};

struct sp11_usb_rptr_diag {
    int32_t apid;
    uint8_t owner;
    uint8_t status;
    uint8_t en_ctl;
    uint8_t force_en;
    uint8_t force_val;
    bool    wrote;
};

struct sp11_usb_smmu_plan {
    bool     ok;
    uint32_t bank;
    uint32_t slot[SP11_USB_NUM_PORTS];
    bool     reused[SP11_USB_NUM_PORTS];
};

/* Return static verified hardware descriptor for Hamoa USB-C port 0 or 1. */
const struct sp11_usb_port_hw *sp11_usb_port_desc(uint32_t index);

/* Fail-closed GCC power/clock readiness check: GDSC PWR_ON (bit 31) = 1 and MASTER CLK_OFF (bit 31) = 0. */
bool sp11_usb_gcc_ready(uint32_t gdsc, uint32_t master_cbcr);

/* Validate Synopsys DWC3 / DWC31 / DWC32 GSNPSID magic before touching xHCI registers. */
bool sp11_usb_snpsid_valid(uint32_t gsnpsid);

/* Build 4 KiB Stage-1 L1 identity page table covering DRAM 2..64 GiB in 1 GiB Normal
 * Write-Back Inner-Shareable blocks so AppleUSBXHCI DMA is hardware-coherent. */
bool sp11_usb_smmu_init_identity_l1(uint64_t *l1);

/* Plan one free unused APPS_SMMU context bank (< banks-1) and SMR slots for active USB ports.
 * Never claims an already Stage-1-enabled bank (protects display CB2 and NVMe). */
bool sp11_usb_smmu_plan(uint32_t groups, uint32_t banks,
                        const uint32_t *smrs, const uint32_t *s2crs, const uint32_t *cb_sctlrs,
                        const bool port_active[SP11_USB_NUM_PORTS],
                        struct sp11_usb_smmu_plan *out);

/* Locate a peripheral PPID on SPMI PMIC Arbiter v7 bus 1 and extract its APID + EE owner. */
bool sp11_usb_spmi_v7_find_apid(uint32_t bus0_count, uint32_t bus1_count,
                                const uint32_t *apid_map_words, size_t map_len,
                                const uint32_t *bus1_owner_words, size_t owner_len,
                                uint16_t want_ppid, struct sp11_spmi_v7_apid *out);

/* Encode a 1-byte SPMI PMIC Arbiter v2/v7 command word (opc=0 write, opc=1 read). */
uint32_t sp11_usb_spmi_v7_fmt_cmd(uint8_t opc, uint8_t reg_addr);

#endif /* SNAP_UNIXNU_SP11_USB_CORE_H */
