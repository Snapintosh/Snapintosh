/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Qualcomm WCN7850 Wi-Fi 7 (17cb:1107 on PCIe4) freestanding
 * EL1 probe, power/clock/LTSSM gate validator, MHI/BHI state helper, and QMI
 * TLV codec for UniXNU Stage 3.
 *
 * Register offsets verified from tools/sp11-wifi-probe.py and live SP11 runs.
 */
#ifndef SNAP_UNIXNU_SP11_WCN7850_CORE_H
#define SNAP_UNIXNU_SP11_WCN7850_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_hw_map.h"

#define SP11_WIFI_GCC_CFG_AHB_CLK   UINT64_C(0x0016B034)
#define SP11_WIFI_GCC_SLV_AXI_CLK   UINT64_C(0x0016B01C)
#define SP11_WIFI_PARF_LTSSM_L0     0x11u
#define SP11_WIFI_WINDOW_REG        0x310Cu
#define SP11_WIFI_SOC_GLOBAL_RESET  0x3008u
#define SP11_WIFI_MHI_BHIOFF        0x0028u
#define SP11_WIFI_MHI_CTRL          0x0038u
#define SP11_WIFI_MHI_CTRL_RESET    (1u << 1)
#define SP11_WIFI_BHI_EXECENV_OFF   0x0028u

/* Standard MHI BHI execution environments. */
#define SP11_WIFI_EE_PBL            0x0u
#define SP11_WIFI_EE_SBL            0x1u
#define SP11_WIFI_EE_AMSS           0x2u

enum sp11_wifi_err {
    SP11_WIFI_OK            =  0,
    SP11_WIFI_ERR_ARG       = -1,
    SP11_WIFI_ERR_GATES     = -2,
    SP11_WIFI_ERR_LINK      = -3,
    SP11_WIFI_ERR_ECAM      = -4,
    SP11_WIFI_ERR_BAR       = -5,
    SP11_WIFI_ERR_BHI       = -6,
    SP11_WIFI_ERR_TLV       = -7,
    SP11_WIFI_ERR_NOSPACE   = -8,
};

struct sp11_wifi_gates {
    uint32_t pcie4_gdsc;
    uint32_t phy_gdsc;
    uint32_t cfg_ahb_clk;
    uint32_t slv_axi_clk;
    uint32_t parf_ltssm;
};

struct sp11_wifi_bhi_info {
    uint16_t vid, did;
    uint64_t bar0_phys;
    uint32_t bhi_off;
    uint32_t exec_env;
};

struct sp11_qmi_tlv {
    uint8_t        tag;
    uint16_t       len;
    const uint8_t *val;
};

/* Verify GCC PCIE_4/PHY GDSCs ON (bit 31=1), AHB/AXI clocks running (bit 31=0), and LTSSM L0 (0x11). */
int sp11_wcn7850_check_gates(const struct sp11_wifi_gates *g);

/* Validate WCN7850 ECAM endpoint (17cb:1107), 4 KiB-aligned BAR0, and MHI BHI_OFF/EXECENV. */
int sp11_wcn7850_validate_bhi(uint32_t id_word, uint64_t bar0_phys,
                              uint32_t bhi_off, uint32_t exec_env,
                              struct sp11_wifi_bhi_info *out);

/* Bounds-checked QMI TLV encode/decode helpers (tag:u8, len:le16, val[len]). */
int sp11_qmi_tlv_encode(uint8_t *out, size_t cap, uint8_t tag,
                        const void *val, uint16_t len, size_t *written);
int sp11_qmi_tlv_next(const uint8_t *buf, size_t len, size_t *cursor, struct sp11_qmi_tlv *out);

#endif /* SNAP_UNIXNU_SP11_WCN7850_CORE_H */
