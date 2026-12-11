/* SPDX-License-Identifier: MIT */
#include "sam-mt2.h"

/* Standard Magic Trackpad 2 USB HID Report Descriptor (110 bytes):
 *   Collection 1 (Generic Desktop / Mouse):      Report ID 0x02 (3 buttons + X/Y + 4 pad)
 *   Collection 2 (Digitizer / Touch Pad):        Report ID 0x3F (16 vendor bytes)
 *   Collection 3 (Vendor 0xFF00 / Usage 0x0C):   Report ID 0x44 (1387 vendor bytes)
 */
static const uint8_t kMt2ReportDesc[] = {
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x09, 0x01, 0xA1, 0x00,
    0x05, 0x09, 0x19, 0x01, 0x29, 0x03, 0x15, 0x00, 0x25, 0x01,
    0x85, 0x02, 0x95, 0x03, 0x75, 0x01, 0x81, 0x02, 0x95, 0x01,
    0x75, 0x05, 0x81, 0x01, 0x05, 0x01, 0x09, 0x30, 0x09, 0x31,
    0x15, 0x81, 0x25, 0x7F, 0x75, 0x08, 0x95, 0x02, 0x81, 0x06,
    0x95, 0x04, 0x75, 0x08, 0x81, 0x01, 0xC0, 0xC0,
    0x05, 0x0D, 0x09, 0x05, 0xA1, 0x01, 0x06, 0x00, 0xFF, 0x09,
    0x0C, 0x15, 0x00, 0x26, 0xFF, 0x00, 0x75, 0x08, 0x95, 0x10,
    0x85, 0x3F, 0x81, 0x22, 0xC0,
    0x06, 0x00, 0xFF, 0x09, 0x0C, 0xA1, 0x01, 0x06, 0x00, 0xFF,
    0x09, 0x0C, 0x15, 0x00, 0x26, 0xFF, 0x00, 0x85, 0x44, 0x75,
    0x08, 0x96, 0x6B, 0x05, 0x81, 0x00, 0xC0
};

static uint16_t rd_le16(const uint8_t *p, size_t off)
{
    return (uint16_t)((uint16_t)p[off] | ((uint16_t)p[off + 1u] << 8));
}

static void mem_zero(void *dst, size_t n)
{
    uint8_t *p = (uint8_t *)dst;
    for (size_t i = 0; i < n; i++)
        p[i] = 0;
}

static size_t copy_clamped(uint8_t *dst, size_t cap, const uint8_t *src, size_t n)
{
    size_t k = (n < cap) ? n : cap;
    for (size_t i = 0; i < k; i++)
        dst[i] = src[i];
    return k;
}

void sam_mt2_init(struct sam_mt2_state *st)
{
    if (!st)
        return;
    mem_zero(st, sizeof(*st));
}

const uint8_t *sam_mt2_report_descriptor(size_t *out_len)
{
    if (out_len)
        *out_len = sizeof(kMt2ReportDesc);
    return kMt2ReportDesc;
}

static void build_d9(uint8_t out[17])
{
    const uint32_t w = SAM_PTP_PHYS_WIDTH_001MM;
    const uint32_t h = SAM_PTP_PHYS_HEIGHT_001MM;
    out[0]  = 0xD9u;
    out[1]  = (uint8_t)(w & 0xFFu);
    out[2]  = (uint8_t)((w >> 8) & 0xFFu);
    out[3]  = (uint8_t)((w >> 16) & 0xFFu);
    out[4]  = (uint8_t)((w >> 24) & 0xFFu);
    out[5]  = (uint8_t)(h & 0xFFu);
    out[6]  = (uint8_t)((h >> 8) & 0xFFu);
    out[7]  = (uint8_t)((h >> 16) & 0xFFu);
    out[8]  = (uint8_t)((h >> 24) & 0xFFu);
    /* MT2 surface bounds calibration tail (matches standard 0x0265 sensor framing). */
    out[9]  = 0x44u; out[10] = 0xE3u; out[11] = 0x52u; out[12] = 0xFFu;
    out[13] = 0xBDu; out[14] = 0x1Eu; out[15] = 0xE4u; out[16] = 0x26u;
}

void sam_mt2_handle_set_report(struct sam_mt2_state *st, uint8_t report_id,
                               const uint8_t *data, size_t len)
{
    if (!st || report_id != 0x01u || !data || len < 2u)
        return;

    uint8_t sub = data[1];
    uint8_t payload_len = 0u;
    switch (sub) {
    case 0xDBu: payload_len = 0x49u; break; /* 73B composite TLV (74B total with rid) */
    case 0xD1u: payload_len = 0x01u; break;
    case 0xD3u: payload_len = 0x0Cu; break;
    case 0xD0u: payload_len = 0x0Fu; break;
    case 0xA1u: payload_len = 0x06u; break;
    case 0xD9u: payload_len = 0x10u; break;
    case 0x7Fu: payload_len = 0x04u; break;
    case 0xC8u: payload_len = 0x01u; break;
    default:
        st->pending_query_len = 0u;
        return;
    }

    st->pending_query[0] = 0x01u;
    st->pending_query[1] = sub;
    st->pending_query[2] = 0x00u;
    st->pending_query[3] = payload_len;
    st->pending_query[4] = 0x00u;
    st->pending_query_len = 5u;
}

size_t sam_mt2_handle_get_report(const struct sam_mt2_state *st, uint8_t report_id,
                                 uint8_t *out, size_t cap)
{
    if (!out || cap == 0u)
        return 0u;

    static const uint8_t kR00[] = {0x00u, 0x01u};
    static const uint8_t kR02[] = {0x02u, 0x01u};
    static const uint8_t kRD1[] = {0xD1u, 0x81u}; /* Family ID 0x81 (MT2) */
    static const uint8_t kRD3[] = {0xD3u, 0x01u, 0x16u, 0x1Eu, 0x03u, 0x95u, 0x00u,
                                   0x14u, 0x1Eu, 0x62u, 0x05u, 0x00u, 0x00u};
    static const uint8_t kRD0[] = {0xD0u, 0x02u, 0x01u, 0x00u, 0x14u, 0x01u, 0x00u, 0x1Eu,
                                   0x00u, 0x02u, 0x14u, 0x02u, 0x01u, 0x0Eu, 0x02u, 0x00u};
    static const uint8_t kRA1[] = {0xA1u, 0x00u, 0x00u, 0x05u, 0x00u, 0xFCu, 0x01u};
    static const uint8_t kR7F[] = {0x7Fu, 0x00u, 0x00u, 0x00u, 0x00u};
    static const uint8_t kRC8[] = {0xC8u, 0x08u};

    switch (report_id) {
    case 0x00u: return copy_clamped(out, cap, kR00, sizeof(kR00));
    case 0x01u:
        if (!st || st->pending_query_len == 0u)
            return 0u;
        return copy_clamped(out, cap, st->pending_query, st->pending_query_len);
    case 0x02u: return copy_clamped(out, cap, kR02, sizeof(kR02));
    case 0xD1u: return copy_clamped(out, cap, kRD1, sizeof(kRD1));
    case 0xD3u: return copy_clamped(out, cap, kRD3, sizeof(kRD3));
    case 0xD0u: return copy_clamped(out, cap, kRD0, sizeof(kRD0));
    case 0xA1u: return copy_clamped(out, cap, kRA1, sizeof(kRA1));
    case 0x7Fu: return copy_clamped(out, cap, kR7F, sizeof(kR7F));
    case 0xC8u: return copy_clamped(out, cap, kRC8, sizeof(kRC8));
    case 0xD9u: {
        uint8_t d9[17];
        build_d9(d9);
        return copy_clamped(out, cap, d9, sizeof(d9));
    }
    case 0xDBu: {
        /* Composite sensor properties TLV: 0xDB, 0x01, then [u16 len, block...] for
         * 0xD1 (2B), 0xD3 (13B), 0xD0 (16B), 0xA1 (7B), 0xD9 (17B), 0x7F (5B). Total = 74B. */
        uint8_t db[74];
        uint8_t d9[17];
        build_d9(d9);
        size_t p = 0u;
        db[p++] = 0xDBu;
        db[p++] = 0x01u;
        const struct { const uint8_t *blk; size_t sz; } parts[] = {
            {kRD1, sizeof(kRD1)},
            {kRD3, sizeof(kRD3)},
            {kRD0, sizeof(kRD0)},
            {kRA1, sizeof(kRA1)},
            {d9,   sizeof(d9)},
            {kR7F, sizeof(kR7F)},
        };
        for (size_t i = 0; i < sizeof(parts) / sizeof(parts[0]); i++) {
            db[p++] = (uint8_t)(parts[i].sz & 0xFFu);
            db[p++] = (uint8_t)((parts[i].sz >> 8) & 0xFFu);
            for (size_t j = 0; j < parts[i].sz; j++)
                db[p++] = parts[i].blk[j];
        }
        return copy_clamped(out, cap, db, p);
    }
    default:
        return 0u;
    }
}

static int16_t scale_ptp_x(uint16_t raw_x)
{
    uint32_t x = (raw_x > SAM_PTP_LOG_MAX_X) ? SAM_PTP_LOG_MAX_X : (uint32_t)raw_x;
    int32_t scaled = (int32_t)((x * (uint32_t)SAM_MT2_MAX_X) / SAM_PTP_LOG_MAX_X) - (SAM_MT2_MAX_X / 2);
    if (scaled < -4067) scaled = -4067;
    if (scaled >  4067) scaled =  4067;
    return (int16_t)scaled;
}

static int16_t scale_ptp_y(uint16_t raw_y)
{
    /* Invert Y: PTP Y=0 is top edge, MT2 +Y is top edge. */
    uint32_t y = (raw_y > SAM_PTP_LOG_MAX_Y) ? SAM_PTP_LOG_MAX_Y : (uint32_t)raw_y;
    int32_t scaled = -((int32_t)((y * (uint32_t)SAM_MT2_MAX_Y) / SAM_PTP_LOG_MAX_Y) - (SAM_MT2_MAX_Y / 2));
    if (scaled < -2603) scaled = -2603;
    if (scaled >  2603) scaled =  2603;
    return (int16_t)scaled;
}

static void write_mt2_header(uint8_t *buf, uint8_t button, uint8_t touch_active, uint64_t ts_ms)
{
    buf[0]  = 0x02u;
    buf[1]  = button ? 1u : 0u;
    buf[2]  = 0u;
    buf[3]  = 0u;
    buf[4]  = 0u;
    buf[5]  = 0u;
    buf[6]  = 0u;
    buf[7]  = touch_active;
    buf[8]  = 0x31u; /* MT2 multitouch sub-report ID */
    buf[9]  = (uint8_t)(((ts_ms << 3) & 0xF8u) | 0x04u);
    buf[10] = (uint8_t)((ts_ms >> 5) & 0xFFu);
    buf[11] = (uint8_t)((ts_ms >> 13) & 0xFFu);
}

/* Pack one 9-byte MT2 touch record using explicit shifts (no compiler bitfield ABI reliance):
 *   bits  0..12: X (s13)
 *   bits 13..25: Y (s13)
 *   bits 26..28: Finger type (u3)
 *   bits 29..31: Touch state (u3)
 *   byte 4..7:   major, minor, size, pressure
 *   byte 8:      id[3:0] | (0 << 4) | (angle[2:0] << 5)
 */
static void pack_mt2_finger(uint8_t out[SAM_MT2_FINGER_LEN],
                            int16_t x, int16_t y, uint8_t finger, uint8_t state,
                            uint8_t major, uint8_t minor, uint8_t size,
                            uint8_t pressure, uint8_t identifier, uint8_t angle)
{
    uint32_t w0 = ((uint32_t)(uint16_t)x & 0x1FFFu)
                | (((uint32_t)(uint16_t)y & 0x1FFFu) << 13)
                | (((uint32_t)finger & 0x07u) << 26)
                | (((uint32_t)state & 0x07u) << 29);
    out[0] = (uint8_t)(w0 & 0xFFu);
    out[1] = (uint8_t)((w0 >> 8) & 0xFFu);
    out[2] = (uint8_t)((w0 >> 16) & 0xFFu);
    out[3] = (uint8_t)((w0 >> 24) & 0xFFu);
    out[4] = major;
    out[5] = minor;
    out[6] = size;
    out[7] = pressure;
    out[8] = (uint8_t)((identifier & 0x0Fu) | ((angle & 0x07u) << 5));
}

static int find_slot_by_cid(const struct sam_mt2_state *st, uint8_t cid)
{
    for (int i = 0; i < (int)SAM_MT2_MAX_SLOTS; i++) {
        if (st->slots[i].active && st->slots[i].cid == cid)
            return i;
    }
    return -1;
}

static uint8_t alloc_finger_type(const struct sam_mt2_state *st)
{
    static const uint8_t kOrder[5] = {
        SAM_MT2_FINGER_INDEX,
        SAM_MT2_FINGER_MIDDLE,
        SAM_MT2_FINGER_RING,
        SAM_MT2_FINGER_LITTLE,
        SAM_MT2_FINGER_THUMB,
    };
    for (size_t k = 0; k < sizeof(kOrder); k++) {
        int used = 0;
        for (int i = 0; i < (int)SAM_MT2_MAX_SLOTS; i++) {
            if (st->slots[i].active && st->slots[i].finger_type == kOrder[k]) {
                used = 1;
                break;
            }
        }
        if (!used)
            return kOrder[k];
    }
    return SAM_MT2_FINGER_INDEX;
}

static int alloc_slot(struct sam_mt2_state *st, uint8_t cid)
{
    for (int i = 0; i < (int)SAM_MT2_MAX_SLOTS; i++) {
        if (!st->slots[i].active) {
            uint8_t ftype = alloc_finger_type(st);
            st->slots[i].active = 1u;
            st->slots[i].cid = cid;
            st->slots[i].finger_type = ftype;
            return i;
        }
    }
    return -1;
}

static void emit_assembled_frame(struct sam_mt2_state *st,
                                 const struct sam_mt2_raw_contact *contacts,
                                 uint8_t ncontacts, uint8_t buttons, uint16_t force,
                                 uint64_t now_ms, sam_mt2_emit_fn emit, void *ctx)
{
    uint64_t ts = (now_ms >= st->min_next_ms) ? now_ms : st->min_next_ms;
    uint8_t phys_btn = (buttons & 1u) ? 1u : 0u;

    uint8_t seen_slot[SAM_MT2_MAX_SLOTS];
    mem_zero(seen_slot, sizeof(seen_slot));

    uint8_t pkt[SAM_MT2_MAX_REPORT_LEN];
    uint8_t stop_pkt[SAM_MT2_MAX_REPORT_LEN];
    mem_zero(stop_pkt, sizeof(stop_pkt));
    size_t nfingers = 0u;
    size_t active_fingers = 0u;

    /* Keep light constant touch pressure unless the physical clickpad button is down:
     * SP11's raw force sensor climbs with 3-4 resting fingers and can cross Apple's
     * Force Touch click threshold, suppressing 3/4-finger swipe gestures. */
    st->stat_last_force = force;
    uint8_t pressure = phys_btn ? 120u : 5u;

    for (uint8_t i = 0u; i < ncontacts && nfingers < SAM_MT2_MAX_SLOTS; i++) {
        const struct sam_mt2_raw_contact *c = &contacts[i];
        if (!c->tip || !c->conf)
            continue;

        /* Skip duplicate contact_id in the same assembled frame. */
        int dup = 0;
        for (uint8_t j = 0u; j < i; j++) {
            if (contacts[j].tip && contacts[j].conf && contacts[j].cid == c->cid) {
                dup = 1;
                break;
            }
        }
        if (dup)
            continue;

        int slot = find_slot_by_cid(st, c->cid);
        /* Reject uninitialized phantom (0,0) non-primary slot entries. */
        if (slot < 0 && i > 0u && c->x == 0u && c->y == 0u)
            continue;

        uint8_t state;
        if (slot >= 0) {
            state = SAM_MT2_STATE_ACTIVE;
        } else {
            slot = alloc_slot(st, c->cid);
            if (slot < 0)
                continue;
            state = SAM_MT2_STATE_START;
        }

        int16_t mx = scale_ptp_x(c->x);
        int16_t my = scale_ptp_y(c->y);
        st->slots[slot].last_x = mx;
        st->slots[slot].last_y = my;
        seen_slot[slot] = 1u;

        pack_mt2_finger(pkt + SAM_MT2_HEADER_LEN + nfingers * SAM_MT2_FINGER_LEN,
                        mx, my, st->slots[slot].finger_type, state,
                        20u, 20u, 10u, pressure,
                        (uint8_t)(slot + 1), 4u);
        nfingers++;
        active_fingers++;
    }

    /* Emit STOP transitions for any previously active contact that lifted or lost confidence. */
    for (int s = 0; s < (int)SAM_MT2_MAX_SLOTS && nfingers < SAM_MT2_MAX_SLOTS; s++) {
        if (st->slots[s].active && !seen_slot[s]) {
            pack_mt2_finger(pkt + SAM_MT2_HEADER_LEN + nfingers * SAM_MT2_FINGER_LEN,
                            st->slots[s].last_x, st->slots[s].last_y,
                            st->slots[s].finger_type, SAM_MT2_STATE_STOP,
                            0u, 0u, 0u, 0u,
                            (uint8_t)(s + 1), 4u);
            /* Prepare inactive trailer entry at same index for full liftoff sequence. */
            pack_mt2_finger(stop_pkt + SAM_MT2_HEADER_LEN + nfingers * SAM_MT2_FINGER_LEN,
                            st->slots[s].last_x, st->slots[s].last_y,
                            SAM_MT2_FINGER_NONE, SAM_MT2_STATE_INACTIVE,
                            0u, 0u, 0u, 0u,
                            (uint8_t)(s + 1), 4u);
            st->slots[s].active = 0u;
            nfingers++;
        }
    }

    if (active_fingers > st->stat_max_mt2_fingers)
        st->stat_max_mt2_fingers = (uint32_t)active_fingers;

    uint8_t input_active = (active_fingers > 0u || phys_btn) ? 1u : 0u;
    if (nfingers == 0u && phys_btn == st->prev_button && !st->was_active)
        return;

    size_t total_len = SAM_MT2_HEADER_LEN + nfingers * SAM_MT2_FINGER_LEN;
    write_mt2_header(pkt, phys_btn, input_active ? 0x03u : 0x02u, ts);
    if (emit)
        emit(ctx, pkt, total_len);

    /* When transitioning to all-fingers-up and button-up, emit the MT2 liftoff
     * trailer (INACTIVE finger frame + empty 12B frame) so macOS immediately fires
     * tap-to-click, scroll momentum, and multi-finger swipe completion. */
    if (!input_active && nfingers > 0u) {
        ts += 10u;
        write_mt2_header(stop_pkt, 0u, 0x02u, ts);
        if (emit)
            emit(ctx, stop_pkt, total_len);
        ts += 10u;
        uint8_t empty[SAM_MT2_HEADER_LEN];
        write_mt2_header(empty, 0u, 0x02u, ts);
        if (emit)
            emit(ctx, empty, sizeof(empty));
        st->min_next_ms = ts + 1u;
    } else {
        st->min_next_ms = ts;
    }

    st->was_active = input_active;
    st->prev_button = phys_btn;
}

static struct sam_mt2_raw_contact decode_slot(const uint8_t *report, size_t off)
{
    struct sam_mt2_raw_contact c;
    uint8_t fl = report[off];
    c.conf = fl & 1u;
    c.tip  = (fl >> 1) & 1u;
    c.cid  = (fl >> 2) & 0x3Fu;
    c.x    = rd_le16(report, off + 1u);
    c.y    = rd_le16(report, off + 3u);
    return c;
}

static void flush_pending(struct sam_mt2_state *st, uint64_t now_ms,
                          sam_mt2_emit_fn emit, void *ctx)
{
    if (st->pending_expected == 0u)
        return;
    emit_assembled_frame(st, st->pending, st->pending_count,
                         st->pending_buttons, st->pending_force,
                         now_ms, emit, ctx);
    st->pending_count = 0u;
    st->pending_expected = 0u;
}

int sam_mt2_feed_ptp(struct sam_mt2_state *st, const uint8_t *report, size_t len,
                     uint64_t now_ms, sam_mt2_emit_fn emit, void *ctx)
{
    if (!st || !report || len < 15u || report[0] != 0x81u)
        return 0;

    uint16_t scan_time = rd_le16(report, 11u);
    uint8_t contact_count = report[13] & 0x7Fu;
    uint8_t buttons = report[14] & 0x07u;
    uint16_t force = (len >= 17u) ? rd_le16(report, 15u) : 0u;

    struct sam_mt2_raw_contact s0 = decode_slot(report, 1u);
    struct sam_mt2_raw_contact s1 = decode_slot(report, 6u);

    if (contact_count > st->stat_max_raw_cc)
        st->stat_max_raw_cc = contact_count;

    if (contact_count == 0u) {
        if (st->pending_expected > 0u) {
            uint16_t dt = (uint16_t)(scan_time - st->pending_scan_time);
            st->stat_last_scan_delta = dt;
            /* Windows PTP hybrid continuation packets have contact_count == 0 and
             * carry contacts 3..5. Allow small firmware scan_time drift (<= 20 ms =
             * 200 * 100 us ticks) as long as slot 0 carries a real contact, matching
             * Linux hid-multitouch / VoodooI2C while still separating genuine 0-finger
             * liftoffs. */
            if (dt <= 200u && (s0.conf || s0.tip || s0.x != 0u || s0.y != 0u)) {
                st->stat_cont_matched++;
                if (st->pending_count < st->pending_expected)
                    st->pending[st->pending_count++] = s0;
                if (st->pending_count < st->pending_expected)
                    st->pending[st->pending_count++] = s1;
                if (st->pending_count >= st->pending_expected)
                    flush_pending(st, now_ms, emit, ctx);
                return 1;
            }
            st->stat_cont_dropped++;
            flush_pending(st, now_ms, emit, ctx);
        }
        emit_assembled_frame(st, NULL, 0u, buttons, force, now_ms, emit, ctx);
        return 1;
    }

    /* New primary packet (contact_count >= 1). Flush any incomplete prior frame first. */
    if (st->pending_expected > 0u) {
        st->stat_cont_dropped++;
        flush_pending(st, now_ms, emit, ctx);
    }

    if (contact_count >= 3u)
        st->stat_cc3_pkts++;

    uint8_t want = (contact_count > SAM_MT2_MAX_CONTACTS) ? SAM_MT2_MAX_CONTACTS : contact_count;
    st->pending_count = 0u;
    st->pending_expected = want;
    st->pending_scan_time = scan_time;
    st->pending_buttons = buttons;
    st->pending_force = force;

    if (st->pending_count < want)
        st->pending[st->pending_count++] = s0;
    if (st->pending_count < want)
        st->pending[st->pending_count++] = s1;

    if (st->pending_count >= want)
        flush_pending(st, now_ms, emit, ctx);

    return 1;
}

void sam_mt2_release_all(struct sam_mt2_state *st, uint64_t now_ms,
                         sam_mt2_emit_fn emit, void *ctx)
{
    if (!st)
        return;
    st->pending_count = 0u;
    st->pending_expected = 0u;
    emit_assembled_frame(st, NULL, 0u, 0u, 0u, now_ms, emit, ctx);
}
