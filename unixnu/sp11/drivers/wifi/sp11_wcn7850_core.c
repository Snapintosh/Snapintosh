/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 WCN7850 Wi-Fi 7 PCIe4/MHI/QMI freestanding core.
 */
#include "sp11_wcn7850_core.h"

int sp11_wcn7850_check_gates(const struct sp11_wifi_gates *g)
{
    if (!g)
        return SP11_WIFI_ERR_ARG;

    bool gdsc_on = ((g->pcie4_gdsc >> 31) & 1u) && ((g->phy_gdsc >> 31) & 1u);
    bool clks_on = !((g->cfg_ahb_clk >> 31) & 1u) && !((g->slv_axi_clk >> 31) & 1u);
    if (!gdsc_on || !clks_on)
        return SP11_WIFI_ERR_GATES;

    /* PARF_LTSSM bits [5:0] report link training state; 0x11 = L0 active. */
    if ((g->parf_ltssm & 0x3Fu) != SP11_WIFI_PARF_LTSSM_L0)
        return SP11_WIFI_ERR_LINK;

    return SP11_WIFI_OK;
}

int sp11_wcn7850_validate_bhi(uint32_t id_word, uint64_t bar0_phys,
                              uint32_t bhi_off, uint32_t exec_env,
                              struct sp11_wifi_bhi_info *out)
{
    if (!out)
        return SP11_WIFI_ERR_ARG;

    uint16_t vid = (uint16_t)(id_word & 0xFFFFu);
    uint16_t did = (uint16_t)(id_word >> 16);
    if (vid != SP11_WIFI_VID || did != SP11_WIFI_DID)
        return SP11_WIFI_ERR_ECAM;

    if (bar0_phys == 0u || (bar0_phys & (SP11_PAGE_SIZE_4K - 1u)) != 0u)
        return SP11_WIFI_ERR_BAR;

    if (bhi_off == 0u || bhi_off >= 0x1000u || (bhi_off & 3u) != 0u || exec_env > SP11_WIFI_EE_AMSS)
        return SP11_WIFI_ERR_BHI;

    out->vid = vid;
    out->did = did;
    out->bar0_phys = bar0_phys;
    out->bhi_off = bhi_off;
    out->exec_env = exec_env;
    return SP11_WIFI_OK;
}

int sp11_qmi_tlv_encode(uint8_t *out, size_t cap, uint8_t tag,
                        const void *val, uint16_t len, size_t *written)
{
    if (!out || !written || (len > 0u && !val))
        return SP11_WIFI_ERR_ARG;
    *written = 0u;
    size_t need = 3u + (size_t)len;
    if (cap < need)
        return SP11_WIFI_ERR_NOSPACE;

    out[0] = tag;
    out[1] = (uint8_t)(len & 0xFFu);
    out[2] = (uint8_t)(len >> 8);
    const uint8_t *src = (const uint8_t *)val;
    for (uint16_t i = 0u; i < len; i++)
        out[3u + i] = src[i];
    *written = need;
    return SP11_WIFI_OK;
}

int sp11_qmi_tlv_next(const uint8_t *buf, size_t len, size_t *cursor, struct sp11_qmi_tlv *out)
{
    if (!buf || !cursor || !out)
        return SP11_WIFI_ERR_ARG;
    if (*cursor == len)
        return 0; /* end of stream */
    if (*cursor > len || (len - *cursor) < 3u)
        return SP11_WIFI_ERR_TLV;

    uint8_t tag = buf[*cursor];
    uint16_t tlen = (uint16_t)buf[*cursor + 1u] | ((uint16_t)buf[*cursor + 2u] << 8);
    if ((size_t)tlen > (len - *cursor - 3u))
        return SP11_WIFI_ERR_TLV;

    out->tag = tag;
    out->len = tlen;
    out->val = buf + *cursor + 3u;
    *cursor += 3u + (size_t)tlen;
    return 1;
}
