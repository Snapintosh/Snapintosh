/* SPDX-License-Identifier: MIT */
/*
 * Pure-MIT Qualcomm WCN7850 Bluetooth 5.4 (SoC ID 0x40170200 v2.0) freestanding
 * GENI UART14 (0x00A98000, QUP1 SE6, SPI 806) H4 transport and QCA ROM/TLV
 * protocol engine for Surface Pro 11 UniXNU Stage 3.
 *
 * Written cleanly from verified SP11 live protocol facts and public HCI/H4
 * specifications so zero GPL-2.0-only or APSL-2.0 code enters MIT kernel files.
 */
#ifndef SNAP_UNIXNU_SP11_BT_UART14_H
#define SNAP_UNIXNU_SP11_BT_UART14_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_hw_map.h"

/* Standard Bluetooth H4 UART packet indicator bytes (Bluetooth Core Spec Vol 4 Part A). */
#define SP11_BT_H4_CMD              0x01u
#define SP11_BT_H4_ACL              0x02u
#define SP11_BT_H4_SCO              0x03u
#define SP11_BT_H4_EVT              0x04u

/* Verified QCA WCN7850 vendor HCI opcodes & baud-rate codes. */
#define SP11_BT_HCI_OP_EDL          0xFC00u
#define SP11_BT_EDL_PATCH_TLV_REQ   0x1Eu
#define SP11_BT_EDL_GET_BUILD_INFO  0x20u
#define SP11_BT_EDL_GET_VERSION     0x19u
#define SP11_BT_BAUD_CODE_115200    0x00u
#define SP11_BT_BAUD_CODE_3M0       0x0Fu
/* SP11_BT_BAUD_CODE_3M2 (0x11u) is defined in sp11_hw_map.h. */
#define SP11_BT_TLV_CHUNK_MAX       245u  /* 255 max HCI param - 2 EDL hdr bytes, rounded safe */
#define SP11_BT_H4_MAX_PACKET       1032u

/* GENI UART14 register offsets (within 0x00A98000..0x00A9BFFF). */
#define SP11_BT_GENI_STATUS         0x040u
#define SP11_BT_GENI_M_CLK_CFG      0x048u
#define SP11_BT_GENI_S_CLK_CFG      0x04Cu
#define SP11_BT_GENI_FW_REV_RO      0x068u
#define SP11_BT_GENI_TX_TRANS_LEN   0x270u
#define SP11_BT_GENI_M_CMD0         0x600u
#define SP11_BT_GENI_M_IRQ_STATUS   0x610u
#define SP11_BT_GENI_M_IRQ_CLEAR    0x618u
#define SP11_BT_GENI_S_CMD0         0x630u
#define SP11_BT_GENI_TX_FIFO        0x700u
#define SP11_BT_GENI_RX_FIFO        0x780u
#define SP11_BT_GENI_RX_FIFO_STATUS 0x804u

enum sp11_bt_err {
    SP11_BT_OK              =  0,
    SP11_BT_NEED_MORE       =  1,
    SP11_BT_ERR_ARG         = -1,
    SP11_BT_ERR_PROTO       = -2,
    SP11_BT_ERR_CLOCK       = -3,
    SP11_BT_ERR_GPIO        = -4,
    SP11_BT_ERR_BAUD        = -5,
    SP11_BT_ERR_SOC_ID      = -6,
    SP11_BT_ERR_NOSPACE     = -7,
    SP11_BT_ERR_H4_TYPE     = -8,
    SP11_BT_ERR_H4_LEN      = -9,
};

struct sp11_bt_hw_check {
    uint32_t geni_fw_rev;
    uint32_t gcc_vote_reg;
    uint32_t gcc_halt_reg;
    uint32_t bt_en_gpio_io;
    uint32_t wcn_sw_en_gpio_io;
};

struct sp11_bt_baud_plan {
    uint32_t target_baud;
    uint32_t source_clk_hz;
    uint32_t oversampling;
    uint32_t geni_div;
    uint8_t  qca_baud_code;
};

struct sp11_bt_h4_parser {
    uint8_t  buf[SP11_BT_H4_MAX_PACKET];
    size_t   fill;
    uint64_t packets_ok;
    uint64_t errors;
};

/* Validate SP11 GENI UART14 hardware readiness (proto==2, GCC bit 28 on & unhalted, BT_EN+WCN_SW_EN high). */
int sp11_bt_check_hw_ready(const struct sp11_bt_hw_check *hw);

/* Select and validate baud-rate divider within 1% tolerance (primary 3.2 Mbaud @ 51.2 MHz,
 * fallback 3.0 Mbaud @ 48 MHz, or 115200 boot baud). */
int sp11_bt_select_baud(uint32_t target_baud, uint32_t source_clk_hz, struct sp11_bt_baud_plan *out);

/* Build complete H4 HCI command packets for QCA WCN7850 bring-up. */
int sp11_bt_build_set_baud_cmd(uint8_t *out, size_t cap, uint8_t qca_baud_code, size_t *written);
int sp11_bt_build_get_version_cmd(uint8_t *out, size_t cap, size_t *written);
int sp11_bt_build_tlv_chunk_cmd(uint8_t *out, size_t cap, const uint8_t *chunk, size_t chunk_len, size_t *written);

/* Decode WCN7850 EDL_GET_VERSION response payload and verify SoC ID == 0x40170200 (v2.0). */
int sp11_bt_verify_soc_version(const uint8_t *evt_payload, size_t len, uint32_t *soc_id_out);

/* Streaming H4 UART packet parser (returns SP11_BT_OK with full packet, SP11_BT_NEED_MORE, or negative error). */
void sp11_bt_h4_init(struct sp11_bt_h4_parser *p);
int sp11_bt_h4_feed(struct sp11_bt_h4_parser *p, uint8_t byte,
                    uint8_t *pkt_out, size_t pkt_cap, size_t *pkt_len_out);

#endif /* SNAP_UNIXNU_SP11_BT_UART14_H */
