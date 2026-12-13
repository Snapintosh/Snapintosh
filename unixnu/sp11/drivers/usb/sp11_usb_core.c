/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa X1E80100) USB-C DWC3 xHCI host core helpers.
 * Freestanding C11 (zero libc, zero dynamic allocation).
 */
#include "sp11_usb_core.h"

static const struct sp11_usb_port_hw kSp11UsbPorts[SP11_USB_NUM_PORTS] = {
    {
        .core_base        = SP11_USB_1_SS0_BASE,
        .intid            = SP11_USB_SS0_INTID,
        .sid              = SP11_USB_SS0_SID,
        .repeater_ppid    = SP11_SMB2360_0_PPID,
        .gcc_gdsc_off     = SP11_GCC_USB30_PRIM_GDSC,
        .gcc_master_off   = SP11_GCC_USB30_PRIM_MASTER,
        .gcc_cfg_axi_off  = SP11_GCC_USB30_PRIM_CFG_AXI,
        .gcc_aggr_axi_off = SP11_GCC_USB30_PRIM_AGGR_AXI,
    },
    {
        .core_base        = SP11_USB_1_SS1_BASE,
        .intid            = SP11_USB_SS1_INTID,
        .sid              = SP11_USB_SS1_SID,
        .repeater_ppid    = SP11_SMB2360_1_PPID,
        .gcc_gdsc_off     = SP11_GCC_USB30_SEC_GDSC,
        .gcc_master_off   = SP11_GCC_USB30_SEC_MASTER,
        .gcc_cfg_axi_off  = SP11_GCC_USB30_SEC_CFG_AXI,
        .gcc_aggr_axi_off = SP11_GCC_USB30_SEC_AGGR_AXI,
    },
};

const struct sp11_usb_port_hw *sp11_usb_port_desc(uint32_t index)
{
    return (index < SP11_USB_NUM_PORTS) ? &kSp11UsbPorts[index] : NULL;
}

bool sp11_usb_gcc_ready(uint32_t gdsc, uint32_t master_cbcr)
{
    if (gdsc == 0xFFFFFFFFu || master_cbcr == 0xFFFFFFFFu)
        return false;
    /* PWR_ON (bit 31) must be set on GDSC, and CLK_OFF (bit 31) must be clear on master CBCR. */
    return ((gdsc & 0x80000000u) != 0u) && ((master_cbcr & 0x80000000u) == 0u);
}

bool sp11_usb_snpsid_valid(uint32_t gsnpsid)
{
    uint32_t hi = gsnpsid & 0xFFFF0000u;
    return hi == 0x55330000u || hi == 0x33310000u || hi == 0x33320000u;
}

bool sp11_usb_smmu_init_identity_l1(uint64_t *l1)
{
    if (!l1)
        return false;
    for (size_t i = 0u; i < 512u; i++)
        l1[i] = 0ULL;

    /* T0SZ = 28 (64 GiB IA, L1 starts at 1 GiB blocks).
     * Leave 0..2 GiB unmapped so stray NULL/MMIO DMA faults cleanly; identity-map
     * 2..64 GiB as Normal Write-Back (MAIR attr 0 = 0xFF), Inner Shareable (SH=3),
     * AF=1, AP[1]=1 (EL0/EL1 RW). */
    const uint64_t attrs = (1ULL << 10) | (3ULL << 8) | (1ULL << 6) | 1ULL;
    for (uint64_t gi = 2ULL; gi < 64ULL; gi++)
        l1[gi] = (gi << 30) | attrs;
    return true;
}

bool sp11_usb_smmu_plan(uint32_t groups, uint32_t banks,
                        const uint32_t *smrs, const uint32_t *s2crs, const uint32_t *cb_sctlrs,
                        const bool port_active[SP11_USB_NUM_PORTS],
                        struct sp11_usb_smmu_plan *out)
{
    if (!out || !smrs || !s2crs || !cb_sctlrs || !port_active)
        return false;

    out->ok = false;
    out->bank = 0xFFFFFFFFu;
    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        out->slot[p] = 0xFFFFFFFFu;
        out->reused[p] = false;
    }

    if (groups == 0u || groups > 128u || banks < 2u || banks > 128u)
        return false;

    bool any_active = false;
    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        if (port_active[p])
            any_active = true;
    }
    if (!any_active)
        return false;

    uint64_t used_banks[2] = {0ULL, 0ULL};
    bool slot_taken[128];
    for (uint32_t i = 0u; i < groups; i++)
        slot_taken[i] = false;

    for (uint32_t i = 0u; i < groups; i++) {
        uint32_t smr = smrs[i];
        if ((smr & 0x80000000u) == 0u)
            continue;
        slot_taken[i] = true;
        uint32_t s2cr = s2crs[i];
        if (((s2cr >> 16) & 3u) == 0u) {
            uint32_t cb = s2cr & 0x7Fu;
            if (cb < banks)
                used_banks[cb / 64u] |= (1ULL << (cb % 64u));
        }

        /* Check if firmware already installed an exact/matching SMR for an active USB SID. */
        uint32_t id = smr & 0x7FFFu;
        uint32_t mask = (smr >> 16) & 0x7FFFu;
        for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
            if (!port_active[p] || out->slot[p] != 0xFFFFFFFFu)
                continue;
            uint32_t sid = kSp11UsbPorts[p].sid;
            if (((id ^ sid) & 0x7FFFu & ~mask) == 0u) {
                /* Only reuse exact single-SID SMRs (mask == 0) so we never hijack a shared group. */
                if (mask != 0u)
                    return false;
                /* Never hijack an already Stage-1-enabled bank (e.g., if firmware installed a live table). */
                uint32_t s2type = (s2cr >> 16) & 3u;
                uint32_t cb = s2cr & 0x7Fu;
                if (s2type == 0u && cb < banks && (cb_sctlrs[cb] & 1u) != 0u)
                    return false;
                out->slot[p] = i;
                out->reused[p] = true;
            }
        }
    }

    /* Allocate fresh SMR slots for active ports not already present. */
    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        if (!port_active[p] || out->slot[p] != 0xFFFFFFFFu)
            continue;
        for (uint32_t i = 0u; i < groups; i++) {
            if (!slot_taken[i]) {
                slot_taken[i] = true;
                out->slot[p] = i;
                break;
            }
        }
        if (out->slot[p] == 0xFFFFFFFFu)
            return false;
    }

    /* Pick highest unused, disabled bank below the last bank (reserved for shared bypass). */
    for (uint32_t b = banks - 1u; b > 0u;) {
        b--;
        if ((used_banks[b / 64u] >> (b % 64u)) & 1ULL)
            continue;
        if ((cb_sctlrs[b] & 1u) != 0u)
            continue;
        out->bank = b;
        break;
    }
    if (out->bank == 0xFFFFFFFFu)
        return false;

    out->ok = true;
    return true;
}

bool sp11_usb_spmi_v7_find_apid(uint32_t bus0_count, uint32_t bus1_count,
                                const uint32_t *apid_map_words, size_t map_len,
                                const uint32_t *bus1_owner_words, size_t owner_len,
                                uint16_t want_ppid, struct sp11_spmi_v7_apid *out)
{
    if (!out || !apid_map_words || !bus1_owner_words)
        return false;
    out->found = false;
    out->apid = 0xFFFFu;
    out->owner_ee = 0xFFu;

    if (bus1_count == 0u || bus0_count > 1024u || bus1_count > 1024u ||
        (size_t)(bus0_count + bus1_count) > map_len || (size_t)bus1_count > owner_len) {
        return false;
    }

    for (uint32_t idx = 0u; idx < bus1_count; idx++) {
        uint32_t apid = bus0_count + idx;
        uint32_t word = apid_map_words[apid];
        if (word == 0u)
            continue;
        uint16_t ppid = (uint16_t)((word >> 8) & 0xFFFu);
        if (ppid == want_ppid) {
            out->found = true;
            out->apid = (uint16_t)apid;
            out->owner_ee = (uint8_t)(bus1_owner_words[idx] & 0x7u);
            return true;
        }
    }
    return false;
}

uint32_t sp11_usb_spmi_v7_fmt_cmd(uint8_t opc, uint8_t reg_addr)
{
    return ((uint32_t)(opc & 0x1Fu) << 27) | ((uint32_t)reg_addr << 4);
}
