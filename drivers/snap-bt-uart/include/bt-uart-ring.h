/* SPDX-License-Identifier: MIT */
/* Fixed-capacity byte ring buffer and H4 HCI packet observer for SnapBTUART.
 * Header-only C shared between drivers/snap-bt-uart/src/SnapBTUART.cpp and
 * tools/test-bt-uart-ring.c. Caller holds external synchronization. */
#pragma once
#include <stddef.h>
#include <stdint.h>

#define BT_UART_RING_SIZE 16384u
#define BT_UART_RING_MASK (BT_UART_RING_SIZE - 1u)

struct bt_uart_ring {
    uint8_t buf[BT_UART_RING_SIZE];
    uint32_t head;   /* next write offset (monotonic) */
    uint32_t tail;   /* next read offset (monotonic) */
    uint64_t pushed;
    uint64_t popped;
    uint64_t dropped;
};

static inline void bt_ring_init(struct bt_uart_ring *r)
{
    r->head = r->tail = 0;
    r->pushed = r->popped = r->dropped = 0;
}

static inline uint32_t bt_ring_avail(const struct bt_uart_ring *r)
{
    return r->head - r->tail;
}

static inline uint32_t bt_ring_space(const struct bt_uart_ring *r)
{
    return BT_UART_RING_SIZE - bt_ring_avail(r);
}

static inline void bt_ring_clear(struct bt_uart_ring *r)
{
    r->tail = r->head;
}

/* Push up to len bytes; returns count stored and counts any overflow drops. */
static inline size_t bt_ring_push(struct bt_uart_ring *r, const uint8_t *src, size_t len)
{
    if (!r || !src || !len)
        return 0;
    uint32_t space = bt_ring_space(r);
    size_t take = len < space ? len : space;
    for (size_t i = 0; i < take; i++)
        r->buf[(r->head + i) & BT_UART_RING_MASK] = src[i];
    r->head += (uint32_t)take;
    r->pushed += take;
    if (len > take)
        r->dropped += (len - take);
    return take;
}

/* Pop up to len bytes into dst; returns count copied. */
static inline size_t bt_ring_pop(struct bt_uart_ring *r, uint8_t *dst, size_t len)
{
    if (!r || !dst || !len)
        return 0;
    uint32_t avail = bt_ring_avail(r);
    size_t take = len < avail ? len : avail;
    for (size_t i = 0; i < take; i++)
        dst[i] = r->buf[(r->tail + i) & BT_UART_RING_MASK];
    r->tail += (uint32_t)take;
    r->popped += take;
    return take;
}

/* Lightweight H4 stream observer for TX diagnostics (counts HCI commands/ACL/SCO
 * and records the last HCI command opcode without dynamic allocation). */
struct bt_h4_observer {
    uint8_t state;      /* 0=pkt_type, 1=hdr, 2=payload */
    uint8_t pkt_type;
    uint8_t hdr[4];
    uint8_t hdr_len;
    uint8_t hdr_pos;
    uint32_t remain;
    uint64_t cmds;
    uint64_t acls;
    uint64_t events;
    uint64_t unknown;
    uint16_t last_opcode;
    uint8_t last_event;
};

static inline void bt_h4_init(struct bt_h4_observer *o)
{
    o->state = 0;
    o->pkt_type = 0;
    o->hdr_len = o->hdr_pos = 0;
    o->remain = 0;
    o->cmds = o->acls = o->events = o->unknown = 0;
    o->last_opcode = 0;
    o->last_event = 0;
}

static inline void bt_h4_feed(struct bt_h4_observer *o, const uint8_t *data, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        uint8_t b = data[i];
        if (o->state == 0) {
            o->pkt_type = b;
            o->hdr_pos = 0;
            if (b == 0x01) { o->hdr_len = 3; o->state = 1; }      /* HCI Command */
            else if (b == 0x02) { o->hdr_len = 4; o->state = 1; } /* ACL Data */
            else if (b == 0x03) { o->hdr_len = 3; o->state = 1; } /* SCO Data */
            else if (b == 0x04) { o->hdr_len = 2; o->state = 1; } /* HCI Event */
            else if (b == 0x05) { o->hdr_len = 4; o->state = 1; } /* ISO Data */
            else { o->unknown++; }
        } else if (o->state == 1) {
            o->hdr[o->hdr_pos++] = b;
            if (o->hdr_pos >= o->hdr_len) {
                if (o->pkt_type == 0x01) {
                    o->last_opcode = (uint16_t)((uint16_t)o->hdr[0] | ((uint16_t)o->hdr[1] << 8));
                    o->remain = o->hdr[2];
                    o->cmds++;
                } else if (o->pkt_type == 0x02) {
                    o->remain = (uint32_t)o->hdr[2] | ((uint32_t)o->hdr[3] << 8);
                    o->acls++;
                } else if (o->pkt_type == 0x03) {
                    o->remain = o->hdr[2];
                } else if (o->pkt_type == 0x04) {
                    o->last_event = o->hdr[0];
                    o->remain = o->hdr[1];
                    o->events++;
                } else {
                    o->remain = (uint32_t)o->hdr[2] | (((uint32_t)o->hdr[3] & 0x3Fu) << 8);
                }
                o->state = o->remain ? 2 : 0;
            }
        } else {
            if (--o->remain == 0)
                o->state = 0;
        }
    }
}

/* Packet-boundary-aware RX filter for Qualcomm WCN7850 UART H4 + IBS:
 *  - Buffers every H4 packet completely (up to 2048 B) before emitting so
 *    pollRx() NEVER pushes partial H4 frames into the shared RX ring where
 *    a concurrent synthetic VSC reply from handleWrite() could splice mid-packet.
 *  - Between H4 packets (state == 0): strips IBS_WAKE_IND (0xFD, sets
 *    *need_wake_ack = 1), IBS_SLEEP_IND (0xFE), and IBS_WAKE_ACK (0xFC).
 *  - Drops Qualcomm SoC diagnostic ACL packets (handle 0x2EDC: 02 DC 2E ...).
 *  - Rewrites translated Command Complete opcodes (e.g. 0x2041->0xFE37,
 *    0x2042->0xFE29) atomically on complete 0x0E events, patches 0x1002 byte 18
 *    bit 3 for 0x0C5B support, and records the last non-zero HCI status. */
struct bt_h4_rx_filter {
    uint8_t state;      /* 0=pkt_type, 1=hdr, 2=payload */
    uint8_t pkt_type;
    uint8_t hdr[4];
    uint8_t hdr_len;
    uint8_t hdr_pos;
    uint8_t drop_pkt;
    uint8_t overflow_pkt;
    uint32_t remain;
    uint8_t pkt_buf[2048];
    uint32_t pkt_len;
    /* Small FIFO of translated command opcodes (wire_op -> host_op) so Command Complete matches bluetoothd. */
    uint16_t rw_wire[8];
    uint16_t rw_host[8];
    uint8_t rw_head;
    uint8_t rw_tail;
    uint16_t last_err_op;
    uint8_t last_err_status;
    uint64_t ibs_wakes;
    uint64_t ibs_sleeps;
    uint64_t diag_dropped;
};

static inline void bt_h4_rx_filter_init(struct bt_h4_rx_filter *f)
{
    memset(f, 0, sizeof(*f));
}

static inline void bt_h4_rx_expect_rewrite(struct bt_h4_rx_filter *f, uint16_t wire_op, uint16_t host_op)
{
    uint8_t next = (uint8_t)((f->rw_tail + 1u) & 7u);
    if (next == f->rw_head)
        f->rw_head = (uint8_t)((f->rw_head + 1u) & 7u);
    f->rw_wire[f->rw_tail] = wire_op;
    f->rw_host[f->rw_tail] = host_op;
    f->rw_tail = next;
}

static inline void bt_h4_rx_reset_rewrites(struct bt_h4_rx_filter *f)
{
    if (!f)
        return;
    f->rw_head = 0;
    f->rw_tail = 0;
}

static inline void bt_h4_rx_emit_complete(struct bt_h4_rx_filter *f, uint8_t *out, size_t out_cap, size_t *out_n)
{
    if (!f->drop_pkt && !f->overflow_pkt && f->pkt_len > 0) {
        if (f->pkt_type == 0x04 && f->pkt_len >= 7 && f->pkt_buf[1] == 0x0E) {
            uint16_t op = (uint16_t)((uint16_t)f->pkt_buf[4] | ((uint16_t)f->pkt_buf[5] << 8));
            if (f->pkt_buf[6] != 0) {
                f->last_err_op = op;
                f->last_err_status = f->pkt_buf[6];
            }
            if (f->rw_head != f->rw_tail && f->rw_wire[f->rw_head] == op) {
                uint16_t host_op = f->rw_host[f->rw_head];
                f->pkt_buf[4] = (uint8_t)(host_op & 0xFFu);
                f->pkt_buf[5] = (uint8_t)(host_op >> 8);
                f->rw_head = (uint8_t)((f->rw_head + 1u) & 7u);
            } else if (op == 0x1002u && f->pkt_buf[2] == 0x44u && f->pkt_len >= 26u) {
                /* Advertise 0x0C5B (Write Default Erroneous Data Reporting) for macOS bluetoothd. */
                f->pkt_buf[25] |= 0x08u;
            }
        }
        if (*out_n + f->pkt_len <= out_cap) {
            memcpy(out + *out_n, f->pkt_buf, f->pkt_len);
            *out_n += f->pkt_len;
        }
    }
    f->state = 0;
    f->drop_pkt = 0;
    f->overflow_pkt = 0;
    f->pkt_len = 0;
}

static inline size_t bt_h4_rx_filter_push(struct bt_h4_rx_filter *f, const uint8_t *in, size_t in_len,
                                          uint8_t *out, size_t out_cap, int *need_wake_ack)
{
    size_t out_n = 0;
    if (need_wake_ack)
        *need_wake_ack = 0;
    for (size_t i = 0; i < in_len; i++) {
        uint8_t b = in[i];
        if (f->state == 0) {
            if (b == 0xFD) {
                f->ibs_wakes++;
                if (need_wake_ack)
                    *need_wake_ack = 1;
                continue;
            }
            if (b == 0xFE || b == 0xFC) {
                if (b == 0xFE)
                    f->ibs_sleeps++;
                continue;
            }
            f->pkt_type = b;
            f->hdr_pos = 0;
            f->drop_pkt = 0;
            f->overflow_pkt = 0;
            f->pkt_len = 0;
            if (b == 0x04) { f->hdr_len = 2; f->state = 1; }
            else if (b == 0x02) { f->hdr_len = 4; f->state = 1; }
            else if (b == 0x03) { f->hdr_len = 3; f->state = 1; }
            else if (b == 0x05) { f->hdr_len = 4; f->state = 1; }
            else if (b == 0x01) { f->hdr_len = 3; f->state = 1; }
            else { continue; }
            f->pkt_buf[f->pkt_len++] = b;
        } else if (f->state == 1) {
            f->hdr[f->hdr_pos++] = b;
            if (f->pkt_len < sizeof(f->pkt_buf))
                f->pkt_buf[f->pkt_len++] = b;
            if (f->hdr_pos >= f->hdr_len) {
                if (f->pkt_type == 0x04) {
                    f->remain = f->hdr[1];
                } else if (f->pkt_type == 0x02) {
                    uint16_t handle = (uint16_t)((uint16_t)f->hdr[0] | ((uint16_t)f->hdr[1] << 8));
                    f->remain = (uint32_t)f->hdr[2] | ((uint32_t)f->hdr[3] << 8);
                    if (handle == 0x2EDCu) {
                        f->drop_pkt = 1;
                        f->diag_dropped++;
                    }
                } else if (f->pkt_type == 0x03 || f->pkt_type == 0x01) {
                    f->remain = f->hdr[2];
                } else {
                    f->remain = (uint32_t)f->hdr[2] | (((uint32_t)f->hdr[3] & 0x3Fu) << 8);
                }
                if (f->pkt_len + f->remain > sizeof(f->pkt_buf))
                    f->overflow_pkt = 1;
                if (f->remain == 0)
                    bt_h4_rx_emit_complete(f, out, out_cap, &out_n);
                else
                    f->state = 2;
            }
        } else {
            if (!f->drop_pkt && !f->overflow_pkt && f->pkt_len < sizeof(f->pkt_buf))
                f->pkt_buf[f->pkt_len++] = b;
            if (--f->remain == 0)
                bt_h4_rx_emit_complete(f, out, out_cap, &out_n);
        }
    }
    return out_n;
}

/* Build a synthetic HCI Command Complete event for a Broadcom VSC (OGF == 0x3F)
 * so macOS bluetoothd never sends Broadcom 0xFCxx commands onto Qualcomm's 0xFCxx
 * wire namespace. Returns event length (>0) when intercepted, or 0 to pass through. */
static inline size_t bt_h4_intercept_vsc(const uint8_t *pkt, size_t len, uint8_t *evt_out, size_t evt_cap)
{
    if (!pkt || len < 4 || pkt[0] != 0x01)
        return 0;
    uint16_t opcode = (uint16_t)((uint16_t)pkt[1] | ((uint16_t)pkt[2] << 8));
    /* Intercept Broadcom VSCs (OGF=0x3F) AND 0x0C5B (Write Default Erroneous Data Reporting,
     * which macOS bluetoothd requires unconditionally during init but WCN7850 does not implement). */
    if ((opcode >> 10) != 0x3Fu && opcode != 0x0C5Bu)
        return 0;

    /* 0xFC79: BCM_ReadVerboseConfigVersionInfo -> status(0) + 6 bytes (chip_id=0x3F -> chipset 2 BCM_4350,
     * which passes HardwareManager::setMacOSChipsetID and uses standard Bluetooth SIG LE/Classic HCI
     * rather than Broadcom-proprietary Scan Enhancement VSCs). */
    if (opcode == 0xFC79u) {
        if (evt_cap < 13)
            return 0;
        static const uint8_t kRsp79[13] = {
            0x04, 0x0E, 0x0A, 0x01, 0x79, 0xFC,
            0x00, 0x3F, 0x00, 0x01, 0x00, 0x01, 0x00
        };
        memcpy(evt_out, kRsp79, sizeof(kRsp79));
        return sizeof(kRsp79);
    }

    /* 0x0C5B (Write Default Erroneous Data Reporting) and 0xFE2A (_BCM_LEMetaAdvMatchingRuleWipeDuplicateList,
     * 0-byte status-only parser 0x1001b1b0c called immediately after 0xFE29 scan enable) -> status=0x00. */
    if (opcode == 0x0C5Bu || opcode == 0xFE2Au) {
        if (evt_cap < 7)
            return 0;
        evt_out[0] = 0x04; evt_out[1] = 0x0E; evt_out[2] = 0x04;
        evt_out[3] = 0x01; evt_out[4] = pkt[1]; evt_out[5] = pkt[2]; evt_out[6] = 0x00;
        return 7;
    }

    /* 0xFE6E: _BCM_SCOBufferSizeControl -> status(0) + 4 bytes (subop, size_lo, size_hi, count). */
    if (opcode == 0xFE6Eu) {
        if (evt_cap < 11)
            return 0;
        static const uint8_t kRsp6E[11] = {
            0x04, 0x0E, 0x08, 0x01, 0x6E, 0xFE,
            0x00, 0x00, 0x00, 0x00, 0x00
        };
        memcpy(evt_out, kRsp6E, sizeof(kRsp6E));
        return sizeof(kRsp6E);
    }

    /* 0xFE3B / 0xFE47: _BCM_LEMetaGetLPCoreStatistics (EnhancedProfilingStats) -> status(0) +
     * 40 zero bytes (10 uint32 stats). Parser 0x1001b50f0 checks remaining <= 1 after 0x28 bytes
     * and jumps directly to clean OI_OK completion at 0x1001b57d0; returning 0x01 caused
     * "Scan stopped improperly with result 701 -- restart". */
    if (opcode == 0xFE3Bu || opcode == 0xFE47u) {
        if (evt_cap < 47)
            return 0;
        memset(evt_out, 0, 47);
        evt_out[0] = 0x04; evt_out[1] = 0x0E; evt_out[2] = 0x2C;
        evt_out[3] = 0x01; evt_out[4] = pkt[1]; evt_out[5] = pkt[2]; evt_out[6] = 0x00;
        return 47;
    }

    /* All other Broadcom 0xFCxx..0xFFFF VSCs: reply 0x01 (Unknown HCI Command) locally without
     * touching the Qualcomm WCN7850 wire; bcm_vsc.c parsers skip ByteStream reads on status != 0. */
    if (evt_cap < 7)
        return 0;
    evt_out[0] = 0x04;
    evt_out[1] = 0x0E;
    evt_out[2] = 0x04;
    evt_out[3] = 0x01;
    evt_out[4] = pkt[1];
    evt_out[5] = pkt[2];
    evt_out[6] = 0x01;
    return 7;
}

/* Packet-boundary-aware TX filter: assembles H4 HCI Commands (type 0x01) across
 * arbitrary split write() boundaries, intercepts Broadcom OGF=0x3F VSCs into
 * synthetic HCI Command Complete events, swallows 1-byte H4BC sleep control bytes
 * (0x30..0x32) at packet boundaries, and forwards all standard HCI/ACL/SCO/ISO
 * packets untouched to the WCN7850 UART. */
struct bt_h4_tx_filter {
    uint8_t state;       /* 0=idle, 1=cmd_hdr/pay, 2=pass_hdr, 3=pass_pay */
    uint8_t pkt_type;
    uint8_t cmd_buf[264];
    uint16_t cmd_len;
    uint16_t cmd_want;
    uint8_t hdr[4];
    uint8_t hdr_len;
    uint8_t hdr_pos;
    uint32_t remain;
    uint64_t vsc_intercepted;
    uint64_t h4bc_ctrl_dropped;
    uint16_t vsc_ops[16];
    uint32_t vsc_ops_count;
    uint8_t scan_enabled;
    uint16_t last_rw_wire;
    uint16_t last_rw_host;
};

static inline void bt_h4_tx_filter_init(struct bt_h4_tx_filter *t)
{
    memset(t, 0, sizeof(*t));
}

static inline void bt_h4_tx_filter_push(struct bt_h4_tx_filter *t, const uint8_t *in, size_t in_len,
                                        uint8_t *wire_out, size_t wire_cap, size_t *wire_n,
                                        uint8_t *evt_out, size_t evt_cap, size_t *evt_n,
                                        struct bt_h4_rx_filter *rx_for_rewrite)
{
    size_t wn = 0, en = 0;
    for (size_t i = 0; i < in_len; i++) {
        uint8_t b = in[i];
        if (t->state == 0) {
            if (b == 0x01) {
                t->cmd_buf[0] = 0x01;
                t->cmd_len = 1;
                t->cmd_want = 4;
                t->state = 1;
            } else if (b == 0x30 || b == 0x31 || b == 0x32) {
                /* H4BC (Broadcom LPM sleep/wake) 1-byte control frame: ack 0x30->0x31 locally, drop off QCA wire. */
                t->h4bc_ctrl_dropped++;
                if (b == 0x30 && en < evt_cap)
                    evt_out[en++] = 0x31;
            } else if (b == 0x02 || b == 0x03 || b == 0x05) {
                t->pkt_type = b;
                t->hdr_pos = 0;
                t->hdr_len = (b == 0x03) ? 3 : 4;
                t->state = 2;
                if (wn < wire_cap)
                    wire_out[wn++] = b;
            } else {
                if (wn < wire_cap)
                    wire_out[wn++] = b;
            }
        } else if (t->state == 1) {
            if (t->cmd_len < sizeof(t->cmd_buf))
                t->cmd_buf[t->cmd_len++] = b;
            if (t->cmd_len == 4)
                t->cmd_want = (uint16_t)(4u + t->cmd_buf[3]);
            if (t->cmd_len >= t->cmd_want) {
                uint16_t op = (uint16_t)((uint16_t)t->cmd_buf[1] | ((uint16_t)t->cmd_buf[2] << 8));
                /* Translate Broadcom Olympic Scan VSCs directly into standard Bluetooth 5.0 Extended Scan
                 * (0x2041 / 0x2042) on WCN7850 so macOS bluetoothd runs live over-the-air BLE discovery! */
                if (op == 0xFE37u) {
                    t->vsc_intercepted++;
                    if (t->vsc_ops_count < 16) t->vsc_ops[t->vsc_ops_count++] = op;
                    uint16_t interval = (t->cmd_len >= 14) ? (uint16_t)(t->cmd_buf[10] | ((uint16_t)t->cmd_buf[11] << 8)) : 0;
                    uint16_t window   = (t->cmd_len >= 14) ? (uint16_t)(t->cmd_buf[12] | ((uint16_t)t->cmd_buf[13] << 8)) : 0;
                    if (!t->scan_enabled && interval >= 4 && window >= 4 && window <= interval && wn + 12 <= wire_cap) {
                        uint8_t own_addr = t->cmd_buf[4] & 3u;
                        uint8_t filter_p = t->cmd_buf[5] & 3u;
                        uint8_t scan_typ = t->cmd_buf[9] & 1u;
                        uint8_t extp[12] = {
                            0x01, 0x41, 0x20, 0x08,
                            own_addr, filter_p, 0x01, scan_typ,
                            (uint8_t)(interval & 0xFFu), (uint8_t)(interval >> 8),
                            (uint8_t)(window & 0xFFu), (uint8_t)(window >> 8)
                        };
                        memcpy(wire_out + wn, extp, sizeof(extp));
                        wn += sizeof(extp);
                        if (rx_for_rewrite)
                            bt_h4_rx_expect_rewrite(rx_for_rewrite, 0x2041u, 0xFE37u);
                    } else if (en + 7 <= evt_cap) {
                        static const uint8_t kOk37[7] = { 0x04, 0x0E, 0x04, 0x01, 0x37, 0xFE, 0x00 };
                        memcpy(evt_out + en, kOk37, sizeof(kOk37));
                        en += sizeof(kOk37);
                    }
                } else if (op == 0xFE29u) {
                    t->vsc_intercepted++;
                    if (t->vsc_ops_count < 16) t->vsc_ops[t->vsc_ops_count++] = op;
                    uint8_t enable = (t->cmd_len >= 5 && t->cmd_buf[4] != 0) ? 1u : 0u;
                    uint8_t fdup   = (t->cmd_len >= 7 && t->cmd_buf[6] != 0) ? 1u : 0u;
                    t->scan_enabled = enable;
                    if (wn + 10 <= wire_cap) {
                        uint8_t exte[10] = {
                            0x01, 0x42, 0x20, 0x06,
                            enable, fdup, 0x00, 0x00, 0x00, 0x00
                        };
                        memcpy(wire_out + wn, exte, sizeof(exte));
                        wn += sizeof(exte);
                        if (rx_for_rewrite)
                            bt_h4_rx_expect_rewrite(rx_for_rewrite, 0x2042u, 0xFE29u);
                    }
                } else {
                    uint8_t synth[64];
                    size_t slen = bt_h4_intercept_vsc(t->cmd_buf, t->cmd_len, synth, sizeof(synth));
                    if (slen > 0) {
                        t->vsc_intercepted++;
                        if (t->vsc_ops_count < 16)
                            t->vsc_ops[t->vsc_ops_count++] = op;
                        if (en + slen <= evt_cap) {
                            memcpy(evt_out + en, synth, slen);
                            en += slen;
                        }
                    } else if (wn + t->cmd_len <= wire_cap) {
                        if (op == 0x0C03u) {
                            t->scan_enabled = 0;
                            bt_h4_rx_reset_rewrites(rx_for_rewrite);
                        } else if (op == 0x2042u && t->cmd_len >= 5) {
                            t->scan_enabled = t->cmd_buf[4] ? 1u : 0u;
                        }
                        memcpy(wire_out + wn, t->cmd_buf, t->cmd_len);
                        wn += t->cmd_len;
                    }
                }
                t->state = 0;
                t->cmd_len = 0;
            }
        } else if (t->state == 2) {
            t->hdr[t->hdr_pos++] = b;
            if (wn < wire_cap)
                wire_out[wn++] = b;
            if (t->hdr_pos >= t->hdr_len) {
                if (t->pkt_type == 0x02)
                    t->remain = (uint32_t)t->hdr[2] | ((uint32_t)t->hdr[3] << 8);
                else if (t->pkt_type == 0x03)
                    t->remain = t->hdr[2];
                else
                    t->remain = (uint32_t)t->hdr[2] | (((uint32_t)t->hdr[3] & 0x3Fu) << 8);
                t->state = t->remain ? 3 : 0;
            }
        } else {
            if (wn < wire_cap)
                wire_out[wn++] = b;
            if (--t->remain == 0)
                t->state = 0;
        }
    }
    if (wire_n) *wire_n = wn;
    if (evt_n) *evt_n = en;
}
