/* SPDX-License-Identifier: MIT */
/* Surface Pro 11 Precision Touchpad (Report 0x81, 1..5 fingers) to native
 * Apple Magic Trackpad 2 USB HID (0x05AC:0x0265, Report 0x02) translator.
 *
 * Pure C, zero heap allocations, host-testable under ASan/UBSan.
 * Hardware descriptor facts verified from live SP11 Type Cover (0x045E:0x0C8D):
 *   Logical X:  0..2127,  Logical Y:  0..1081
 *   Physical X: 112.75 mm (11275 * 0.01 mm), Physical Y: 57.30 mm (5730 * 0.01 mm)
 *   Hybrid PTP reporting: 2 contact slots per 19-byte 0x81 report, up to 5 fingers.
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

#define SAM_PTP_LOG_MAX_X          2127u
#define SAM_PTP_LOG_MAX_Y          1081u
#define SAM_PTP_PHYS_WIDTH_001MM   11275u /* 112.75 mm in 0.01 mm units */
#define SAM_PTP_PHYS_HEIGHT_001MM  5730u  /*  57.30 mm in 0.01 mm units */

#define SAM_MT2_VENDOR_ID          0x05ACu
#define SAM_MT2_PRODUCT_ID         0x0265u /* 613: Magic Trackpad 2 USB */
#define SAM_MT2_MAX_X              8134
#define SAM_MT2_MAX_Y              5206
#define SAM_MT2_MAX_SLOTS          15u
#define SAM_MT2_MAX_CONTACTS       5u
#define SAM_MT2_HEADER_LEN         12u
#define SAM_MT2_FINGER_LEN         9u
#define SAM_MT2_MAX_REPORT_LEN     (SAM_MT2_HEADER_LEN + SAM_MT2_MAX_SLOTS * SAM_MT2_FINGER_LEN)

/* MT2 touch state values (3-bit field, matching Linux hid-magicmouse.c). */
#define SAM_MT2_STATE_INACTIVE     0u
#define SAM_MT2_STATE_START        3u /* NEAR | TRANSITION */
#define SAM_MT2_STATE_ACTIVE       4u /* CONTACT */
#define SAM_MT2_STATE_STOP         7u /* CONTACT | NEAR | TRANSITION */

/* MT2 finger type identifiers (3-bit field, matching Apple Multitouch / VoodooInput). */
#define SAM_MT2_FINGER_NONE        0u
#define SAM_MT2_FINGER_THUMB       1u
#define SAM_MT2_FINGER_INDEX       2u
#define SAM_MT2_FINGER_MIDDLE      3u
#define SAM_MT2_FINGER_RING        4u
#define SAM_MT2_FINGER_LITTLE      5u

struct sam_mt2_raw_contact {
    uint8_t  conf;
    uint8_t  tip;
    uint8_t  cid;
    uint16_t x;
    uint16_t y;
};

struct sam_mt2_slot {
    uint8_t active;
    uint8_t cid;
    int16_t last_x;
    int16_t last_y;
    uint8_t finger_type;
};

struct sam_mt2_state {
    /* Hybrid PTP multi-packet frame assembler */
    struct sam_mt2_raw_contact pending[SAM_MT2_MAX_CONTACTS];
    uint8_t  pending_count;
    uint8_t  pending_expected;
    uint8_t  pending_buttons;
    uint8_t  pad0;
    uint16_t pending_scan_time;
    uint16_t pending_force;

    /* Active MT2 touch slot map (Identifier = slot_index + 1, in 1..15) */
    struct sam_mt2_slot slots[SAM_MT2_MAX_SLOTS];
    uint8_t  was_active;
    uint8_t  prev_button;
    uint64_t min_next_ms;

    /* Feature-report query state for Report ID 0x01 length-query handshake */
    uint8_t  pending_query[8];
    uint8_t  pending_query_len;

    /* Live diagnostic counters (inspectable via IORegistry without serial log spam) */
    uint32_t stat_cc3_pkts;
    uint32_t stat_cont_matched;
    uint32_t stat_cont_dropped;
    uint32_t stat_max_raw_cc;
    uint32_t stat_max_mt2_fingers;
    uint32_t stat_last_scan_delta;
    uint32_t stat_last_force;
};

typedef void (*sam_mt2_emit_fn)(void *ctx, const uint8_t *report, size_t len);

/* Reset all assembler, touch-slot, and feature-query state. */
void sam_mt2_init(struct sam_mt2_state *st);

/* Return pointer and byte length of the standard Magic Trackpad 2 USB HID
 * report descriptor (Mouse + Touch Pad 0x3F + Vendor Multitouch 0x44). */
const uint8_t *sam_mt2_report_descriptor(size_t *out_len);

/* Handle an AppleMultitouchDriver setReport(rid=0x01) property-query write.
 * Stores the 5-byte length header to be returned by the subsequent getReport(0x01). */
void sam_mt2_handle_set_report(struct sam_mt2_state *st, uint8_t report_id,
                               const uint8_t *data, size_t len);

/* Build the response for an AppleMultitouchDriver getReport(report_id) query.
 * Writes up to `cap` bytes into `out` and returns the byte count, or 0 if unsupported. */
size_t sam_mt2_handle_get_report(const struct sam_mt2_state *st, uint8_t report_id,
                                 uint8_t *out, size_t cap);

/* Feed one 19-byte Surface Pro 11 PTP Report 0x81 into the hybrid assembler and
 * emit 0..3 Apple MT2 Report 0x02 HID input packets via `emit`.
 * `now_ms` is a monotonic millisecond timestamp since device start.
 * Returns 1 if the packet was Report 0x81 (consumed), 0 otherwise. */
int sam_mt2_feed_ptp(struct sam_mt2_state *st, const uint8_t *report, size_t len,
                     uint64_t now_ms, sam_mt2_emit_fn emit, void *ctx);

/* Release all active touches/buttons cleanly (e.g., on suspend/stop). */
void sam_mt2_release_all(struct sam_mt2_state *st, uint64_t now_ms,
                         sam_mt2_emit_fn emit, void *ctx);
