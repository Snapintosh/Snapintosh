/* SPDX-License-Identifier: MIT */
/*
 * Pure-MIT Qualcomm WCN7850 Bluetooth 5.4 GENI UART14 H4 core implementation.
 * Freestanding C11 (zero libc, zero dynamic allocation).
 */
#include "sp11_bt_uart14.h"

static void copy_u8(uint8_t *dst, const uint8_t *src, size_t n)
{
    for (size_t i = 0u; i < n; i++)
        dst[i] = src[i];
}

int sp11_bt_check_hw_ready(const struct sp11_bt_hw_check *hw)
{
    if (!hw)
        return SP11_BT_ERR_ARG;

    uint32_t proto = (hw->geni_fw_rev >> 8) & 0xFFu;
    if (proto != 2u)
        return SP11_BT_ERR_PROTO;

    /* QUP1 SE6 clock vote bit 28 must be set and branch halt bit 31 must be clear. */
    if (!(hw->gcc_vote_reg & (1u << SP11_BT_GCC_VOTE_BIT)) || (hw->gcc_halt_reg & (1u << 31)))
        return SP11_BT_ERR_CLOCK;

    /* TLMM GPIO_IN_OUT bit 0 (IN) or bit 1 (OUT) must show BT_EN (116) and WCN_SW_EN (214) high. */
    if (((hw->bt_en_gpio_io & 0x3u) == 0u) || ((hw->wcn_sw_en_gpio_io & 0x3u) == 0u))
        return SP11_BT_ERR_GPIO;

    return SP11_BT_OK;
}

int sp11_bt_select_baud(uint32_t target_baud, uint32_t source_clk_hz, struct sp11_bt_baud_plan *out)
{
    if (!out)
        return SP11_BT_ERR_ARG;

    uint8_t code = 0u;
    if (target_baud == SP11_BT_BOOT_BAUD)
        code = SP11_BT_BAUD_CODE_115200;
    else if (target_baud == SP11_BT_FAST_BAUD_3M0)
        code = SP11_BT_BAUD_CODE_3M0;
    else if (target_baud == SP11_BT_FAST_BAUD_3M2)
        code = SP11_BT_BAUD_CODE_3M2;
    else
        return SP11_BT_ERR_BAUD;

    uint32_t div = 0u;
    if (!sp11_geni_baud_within_1pct(source_clk_hz, SP11_BT_UART_OVERSAMPLE, target_baud, &div))
        return SP11_BT_ERR_BAUD;

    out->target_baud = target_baud;
    out->source_clk_hz = source_clk_hz;
    out->oversampling = SP11_BT_UART_OVERSAMPLE;
    out->geni_div = div;
    out->qca_baud_code = code;
    return SP11_BT_OK;
}

int sp11_bt_build_set_baud_cmd(uint8_t *out, size_t cap, uint8_t qca_baud_code, size_t *written)
{
    if (!out || !written)
        return SP11_BT_ERR_ARG;
    *written = 0u;
    if (cap < 5u)
        return SP11_BT_ERR_NOSPACE;
    out[0] = SP11_BT_H4_CMD;
    out[1] = (uint8_t)(SP11_BT_HCI_OP_SET_BAUD & 0xFFu);
    out[2] = (uint8_t)(SP11_BT_HCI_OP_SET_BAUD >> 8);
    out[3] = 1u;
    out[4] = qca_baud_code;
    *written = 5u;
    return SP11_BT_OK;
}

int sp11_bt_build_get_version_cmd(uint8_t *out, size_t cap, size_t *written)
{
    if (!out || !written)
        return SP11_BT_ERR_ARG;
    *written = 0u;
    if (cap < 5u)
        return SP11_BT_ERR_NOSPACE;
    out[0] = SP11_BT_H4_CMD;
    out[1] = (uint8_t)(SP11_BT_HCI_OP_EDL & 0xFFu);
    out[2] = (uint8_t)(SP11_BT_HCI_OP_EDL >> 8);
    out[3] = 1u;
    out[4] = SP11_BT_EDL_GET_VERSION;
    *written = 5u;
    return SP11_BT_OK;
}

int sp11_bt_build_tlv_chunk_cmd(uint8_t *out, size_t cap, const uint8_t *chunk,
                                size_t chunk_len, size_t *written)
{
    if (!out || !chunk || !written || chunk_len == 0u || chunk_len > SP11_BT_TLV_CHUNK_MAX)
        return SP11_BT_ERR_ARG;
    *written = 0u;
    size_t total = 6u + chunk_len;
    if (cap < total)
        return SP11_BT_ERR_NOSPACE;

    out[0] = SP11_BT_H4_CMD;
    out[1] = (uint8_t)(SP11_BT_HCI_OP_EDL & 0xFFu);
    out[2] = (uint8_t)(SP11_BT_HCI_OP_EDL >> 8);
    out[3] = (uint8_t)(2u + chunk_len);
    out[4] = SP11_BT_EDL_PATCH_TLV_REQ;
    out[5] = (uint8_t)chunk_len;
    copy_u8(out + 6u, chunk, chunk_len);
    *written = total;
    return SP11_BT_OK;
}

int sp11_bt_verify_soc_version(const uint8_t *evt_payload, size_t len, uint32_t *soc_id_out)
{
    /* Expected QCA EDL version response: [0]=0x00/0x02 sub-event, [1..4]=product_id, [5..8]=rom_ver,
     * [9..12]=soc_id (little-endian 0x40170200 for WCN7850 v2.0). */
    if (!evt_payload || len < 13u || !soc_id_out)
        return SP11_BT_ERR_ARG;

    uint32_t soc_id = (uint32_t)evt_payload[9] |
                      ((uint32_t)evt_payload[10] << 8) |
                      ((uint32_t)evt_payload[11] << 16) |
                      ((uint32_t)evt_payload[12] << 24);
    *soc_id_out = soc_id;
    return (soc_id == SP11_BT_SOC_ID) ? SP11_BT_OK : SP11_BT_ERR_SOC_ID;
}

void sp11_bt_h4_init(struct sp11_bt_h4_parser *p)
{
    if (!p)
        return;
    p->fill = 0u;
    p->packets_ok = 0u;
    p->errors = 0u;
}

static int h4_expected_len(const uint8_t *buf, size_t fill, size_t *out_total)
{
    if (fill == 0u)
        return SP11_BT_NEED_MORE;
    uint8_t type = buf[0];
    if (type == SP11_BT_H4_EVT) {
        if (fill < 3u) return SP11_BT_NEED_MORE;
        *out_total = 3u + (size_t)buf[2];
        return SP11_BT_OK;
    }
    if (type == SP11_BT_H4_CMD || type == SP11_BT_H4_SCO) {
        if (fill < 4u) return SP11_BT_NEED_MORE;
        *out_total = 4u + (size_t)buf[3];
        return SP11_BT_OK;
    }
    if (type == SP11_BT_H4_ACL) {
        if (fill < 5u) return SP11_BT_NEED_MORE;
        size_t dlen = (size_t)buf[3] | ((size_t)buf[4] << 8);
        *out_total = 5u + dlen;
        return SP11_BT_OK;
    }
    return SP11_BT_ERR_H4_TYPE;
}

int sp11_bt_h4_feed(struct sp11_bt_h4_parser *p, uint8_t byte,
                    uint8_t *pkt_out, size_t pkt_cap, size_t *pkt_len_out)
{
    if (!p || !pkt_out || !pkt_len_out)
        return SP11_BT_ERR_ARG;

    if (p->fill == 0u && byte != SP11_BT_H4_CMD && byte != SP11_BT_H4_ACL &&
        byte != SP11_BT_H4_SCO && byte != SP11_BT_H4_EVT) {
        p->errors++;
        return SP11_BT_ERR_H4_TYPE;
    }
    if (p->fill >= sizeof(p->buf)) {
        p->fill = 0u;
        p->errors++;
        return SP11_BT_ERR_H4_LEN;
    }
    p->buf[p->fill++] = byte;

    size_t want = 0u;
    int rc = h4_expected_len(p->buf, p->fill, &want);
    if (rc == SP11_BT_NEED_MORE)
        return SP11_BT_NEED_MORE;
    if (rc != SP11_BT_OK || want > sizeof(p->buf)) {
        p->fill = 0u;
        p->errors++;
        return (rc == SP11_BT_OK) ? SP11_BT_ERR_H4_LEN : rc;
    }
    if (p->fill < want)
        return SP11_BT_NEED_MORE;
    if (want > pkt_cap) {
        p->fill = 0u;
        p->errors++;
        return SP11_BT_ERR_NOSPACE;
    }

    copy_u8(pkt_out, p->buf, want);
    *pkt_len_out = want;
    p->fill = 0u;
    p->packets_ok++;
    return SP11_BT_OK;
}
