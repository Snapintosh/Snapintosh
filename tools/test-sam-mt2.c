/* SPDX-License-Identifier: MIT */
/* Host ASan+UBSan regression suite for drivers/snap-sam-hid/src/sam-mt2.c */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "sam-mt2.h"

struct captured_pkt {
    uint8_t data[SAM_MT2_MAX_REPORT_LEN];
    size_t  len;
};

struct capture_buf {
    struct captured_pkt pkts[32];
    size_t count;
};

static void on_emit(void *ctx, const uint8_t *report, size_t len)
{
    struct capture_buf *cb = (struct capture_buf *)ctx;
    assert(cb->count < 32u);
    assert(len <= SAM_MT2_MAX_REPORT_LEN);
    memcpy(cb->pkts[cb->count].data, report, len);
    cb->pkts[cb->count].len = len;
    cb->count++;
}

static void mk_ptp(uint8_t out[19], uint16_t scan_time, uint8_t cc, uint8_t btn, uint16_t force,
                   uint8_t c0, uint8_t t0, uint8_t id0, uint16_t x0, uint16_t y0,
                   uint8_t c1, uint8_t t1, uint8_t id1, uint16_t x1, uint16_t y1)
{
    memset(out, 0, 19);
    out[0] = 0x81u;
    out[1] = (uint8_t)((c0 & 1u) | ((t0 & 1u) << 1) | ((id0 & 0x3Fu) << 2));
    out[2] = (uint8_t)(x0 & 0xFFu); out[3] = (uint8_t)(x0 >> 8);
    out[4] = (uint8_t)(y0 & 0xFFu); out[5] = (uint8_t)(y0 >> 8);
    out[6] = (uint8_t)((c1 & 1u) | ((t1 & 1u) << 1) | ((id1 & 0x3Fu) << 2));
    out[7] = (uint8_t)(x1 & 0xFFu); out[8] = (uint8_t)(x1 >> 8);
    out[9] = (uint8_t)(y1 & 0xFFu); out[10] = (uint8_t)(y1 >> 8);
    out[11] = (uint8_t)(scan_time & 0xFFu); out[12] = (uint8_t)(scan_time >> 8);
    out[13] = cc;
    out[14] = btn;
    out[15] = (uint8_t)(force & 0xFFu); out[16] = (uint8_t)(force >> 8);
}

/* Independent Linux hid-magicmouse.c bit decoder to verify packing bit-for-bit. */
static void decode_mt2_finger(const uint8_t f[9], int *x, int *y, unsigned *finger,
                              unsigned *state, unsigned *maj, unsigned *min,
                              unsigned *sz, unsigned *pres, unsigned *id, unsigned *ang)
{
    uint32_t w0 = (uint32_t)f[0] | ((uint32_t)f[1] << 8) | ((uint32_t)f[2] << 16) | ((uint32_t)f[3] << 24);
    int32_t sx = (int32_t)(w0 << 19) >> 19;
    int32_t sy = (int32_t)((w0 >> 13) << 19) >> 19;
    *x = sx;
    *y = sy;
    *finger = (w0 >> 26) & 7u;
    *state = (w0 >> 29) & 7u;
    *maj = f[4];
    *min = f[5];
    *sz = f[6];
    *pres = f[7];
    *id = f[8] & 0x0Fu;
    *ang = (f[8] >> 5) & 7u;
}

static uint32_t decode_mt2_ts(const uint8_t hdr[12])
{
    return ((uint32_t)(hdr[9] >> 3)) | ((uint32_t)hdr[10] << 5) | ((uint32_t)hdr[11] << 13);
}

static void test_descriptor_and_features(void)
{
    size_t dlen = 0;
    const uint8_t *desc = sam_mt2_report_descriptor(&dlen);
    assert(desc && dlen == 110u);
    assert(desc[0] == 0x05u && desc[1] == 0x01u && desc[2] == 0x09u && desc[3] == 0x02u);

    struct sam_mt2_state st;
    sam_mt2_init(&st);

    const uint8_t subs[] = {0xDBu, 0xD1u, 0xD3u, 0xD0u, 0xA1u, 0xD9u, 0x7Fu, 0xC8u};
    for (size_t i = 0; i < sizeof(subs); i++) {
        uint8_t setbuf[2] = {0x01u, subs[i]};
        sam_mt2_handle_set_report(&st, 0x01u, setbuf, sizeof(setbuf));

        uint8_t qout[16];
        size_t qn = sam_mt2_handle_get_report(&st, 0x01u, qout, sizeof(qout));
        assert(qn == 5u);
        assert(qout[0] == 0x01u && qout[1] == subs[i] && qout[2] == 0x00u);
        uint16_t promised_payload = (uint16_t)qout[3] | ((uint16_t)qout[4] << 8);

        uint8_t gout[96];
        size_t gn = sam_mt2_handle_get_report(&st, subs[i], gout, sizeof(gout));
        assert(gn > 1u && gout[0] == subs[i]);
        assert(gn - 1u == promised_payload);
    }

    /* Validate 0xDB composite TLV structure end-to-end. */
    uint8_t db[96];
    size_t dbn = sam_mt2_handle_get_report(&st, 0xDBu, db, sizeof(db));
    assert(dbn == 74u && db[0] == 0xDBu && db[1] == 0x01u);
    const uint8_t expected_rids[6] = {0xD1u, 0xD3u, 0xD0u, 0xA1u, 0xD9u, 0x7Fu};
    size_t off = 2u;
    for (int i = 0; i < 6; i++) {
        uint16_t blen = (uint16_t)db[off] | ((uint16_t)db[off + 1u] << 8);
        off += 2u;
        assert(off + blen <= dbn);
        assert(db[off] == expected_rids[i]);
        if (expected_rids[i] == 0xD9u) {
            uint32_t w = (uint32_t)db[off + 1] | ((uint32_t)db[off + 2] << 8);
            uint32_t h = (uint32_t)db[off + 5] | ((uint32_t)db[off + 6] << 8);
            assert(w == SAM_PTP_PHYS_WIDTH_001MM);
            assert(h == SAM_PTP_PHYS_HEIGHT_001MM);
        }
        off += blen;
    }
    assert(off == dbn);

    /* Unsupported report fails closed. */
    uint8_t dummy[8];
    assert(sam_mt2_handle_get_report(&st, 0xEEu, dummy, sizeof(dummy)) == 0u);
}

static void test_one_finger_lifecycle_and_coords(void)
{
    struct sam_mt2_state st;
    struct capture_buf cb;
    sam_mt2_init(&st);
    memset(&cb, 0, sizeof(cb));

    /* Top-left (0, 0) touchdown -> X = -4067, Y = +2603, State = START (3). */
    uint8_t r[19];
    mk_ptp(r, 100, 1, 0, 50, 1, 1, 5, 0, 0,   1, 1, 9, 999, 999); /* stale slot1 must be ignored */
    assert(sam_mt2_feed_ptp(&st, r, sizeof(r), 1000, on_emit, &cb) == 1);
    assert(cb.count == 1u);
    assert(cb.pkts[0].len == SAM_MT2_HEADER_LEN + SAM_MT2_FINGER_LEN);
    assert(cb.pkts[0].data[0] == 0x02u && cb.pkts[0].data[1] == 0u && cb.pkts[0].data[7] == 0x03u && cb.pkts[0].data[8] == 0x31u);
    assert(decode_mt2_ts(cb.pkts[0].data) == 1000u);

    int x, y; unsigned fg, state, maj, min, sz, pres, id, ang;
    decode_mt2_finger(cb.pkts[0].data + 12, &x, &y, &fg, &state, &maj, &min, &sz, &pres, &id, &ang);
    assert(x == -4067 && y == 2603 && state == SAM_MT2_STATE_START && id == 1u && fg == SAM_MT2_FINGER_INDEX && pres == 5u && ang == 4u);

    /* Bottom-right (2127, 1081) clickpad down -> X = +4067, Y = -2603, State = ACTIVE (4), Button=1, pres=120. */
    cb.count = 0;
    mk_ptp(r, 110, 1, 1, 500, 1, 1, 5, 2127, 1081, 0, 0, 0, 0, 0);
    assert(sam_mt2_feed_ptp(&st, r, sizeof(r), 1008, on_emit, &cb) == 1);
    assert(cb.count == 1u && cb.pkts[0].data[1] == 1u);
    decode_mt2_finger(cb.pkts[0].data + 12, &x, &y, &fg, &state, &maj, &min, &sz, &pres, &id, &ang);
    assert(x == 4067 && y == -2603 && state == SAM_MT2_STATE_ACTIVE && id == 1u && pres == 120u);

    /* Lift off (cc=0, btn=0) -> emits STOP (7), INACTIVE (0) +10ms, empty 12B +20ms. */
    cb.count = 0;
    mk_ptp(r, 120, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);
    assert(sam_mt2_feed_ptp(&st, r, sizeof(r), 1016, on_emit, &cb) == 1);
    assert(cb.count == 3u);
    assert(cb.pkts[0].len == 21u && cb.pkts[0].data[7] == 0x02u && cb.pkts[0].data[1] == 0u);
    decode_mt2_finger(cb.pkts[0].data + 12, &x, &y, &fg, &state, &maj, &min, &sz, &pres, &id, &ang);
    assert(state == SAM_MT2_STATE_STOP && maj == 0 && min == 0 && sz == 0 && pres == 0 && id == 1u);

    assert(cb.pkts[1].len == 21u && decode_mt2_ts(cb.pkts[1].data) == 1026u);
    decode_mt2_finger(cb.pkts[1].data + 12, &x, &y, &fg, &state, &maj, &min, &sz, &pres, &id, &ang);
    assert(state == SAM_MT2_STATE_INACTIVE && fg == SAM_MT2_FINGER_NONE && id == 1u);

    assert(cb.pkts[2].len == 12u && decode_mt2_ts(cb.pkts[2].data) == 1036u);

    /* Next touch 4ms later in wall clock (1020ms) must stay strictly monotonic (>= 1037ms). */
    cb.count = 0;
    mk_ptp(r, 130, 1, 0, 0, 1, 1, 6, 1063, 540, 0, 0, 0, 0, 0);
    assert(sam_mt2_feed_ptp(&st, r, sizeof(r), 1020, on_emit, &cb) == 1);
    assert(cb.count == 1u && decode_mt2_ts(cb.pkts[0].data) == 1037u);
}

static void test_hybrid_3_4_5_finger_assembly(void)
{
    struct sam_mt2_state st;
    struct capture_buf cb;
    sam_mt2_init(&st);
    memset(&cb, 0, sizeof(cb));

    uint8_t r[19];
    /* 3-finger frame with slight +3 tick scan_time drift on continuation -> still assembles 3 fingers! */
    mk_ptp(r, 500, 3, 0, 1200,  1,1,0, 400,500,  1,1,1, 800,500);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 2000, on_emit, &cb);
    assert(cb.count == 0u); /* waiting for continuation */
    mk_ptp(r, 503, 0, 0, 1200,  1,1,2, 1200,500, 1,1,9, 1999,999); /* slot1 ignored for 3-finger */
    sam_mt2_feed_ptp(&st, r, sizeof(r), 2001, on_emit, &cb);
    assert(cb.count == 1u);
    assert(cb.pkts[0].len == 12u + 3u * 9u);
    assert(st.stat_cont_matched == 1u && st.stat_last_scan_delta == 3u);

    /* 5-finger frame: primary (cc=5, scan=510) + cont1 + cont2 -> 1 report with 5 distinct fingerTypes! */
    cb.count = 0;
    mk_ptp(r, 510, 5, 0, 1800,  1,1,0, 200,500,  1,1,1, 600,500);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 2010, on_emit, &cb);
    assert(cb.count == 0u);
    mk_ptp(r, 511, 0, 0, 1800,  1,1,2, 1000,500, 1,1,3, 1400,500);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 2010, on_emit, &cb);
    assert(cb.count == 0u);
    mk_ptp(r, 512, 0, 0, 1800,  1,1,4, 1800,500, 0,0,0, 0,0);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 2011, on_emit, &cb);
    assert(cb.count == 1u);
    assert(cb.pkts[0].len == 12u + 5u * 9u);
    assert(st.stat_max_raw_cc == 5u && st.stat_max_mt2_fingers == 5u);

    /* Verify fingers 0..2 are ACTIVE, 3..4 are START, IDs 1..5 unique, fingerTypes 1..5 unique, pressure stays 5. */
    unsigned seen_mask = 0, ftype_mask = 0;
    for (int i = 0; i < 5; i++) {
        int x, y; unsigned fg, state, maj, min, sz, pres, id, ang;
        decode_mt2_finger(cb.pkts[0].data + 12 + (size_t)i * 9u, &x, &y, &fg, &state, &maj, &min, &sz, &pres, &id, &ang);
        assert(id >= 1u && id <= 5u);
        assert(fg >= 1u && fg <= 5u);
        assert(pres == 5u); /* high raw force without physical button must not trigger Force Touch */
        seen_mask |= (1u << id);
        ftype_mask |= (1u << fg);
        if (i < 3) assert(state == SAM_MT2_STATE_ACTIVE);
        else       assert(state == SAM_MT2_STATE_START);
    }
    assert(seen_mask == 0x3Eu);
    assert(ftype_mask == 0x3Eu);

    /* Dropped continuation packet recovery: 4-finger primary (scan=520) interrupted by 1-finger (scan=530). */
    cb.count = 0;
    mk_ptp(r, 520, 4, 0, 0,  1,1,0, 210,500,  1,1,1, 610,500);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 2020, on_emit, &cb);
    assert(cb.count == 0u);
    mk_ptp(r, 530, 1, 0, 0,  1,1,0, 220,500,  0,0,0, 0,0);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 2028, on_emit, &cb);
    assert(cb.count == 2u); /* flushed pending + processed new 1-finger frame */
}

static void test_adversarial_and_faulty_inputs(void)
{
    struct sam_mt2_state st;
    struct capture_buf cb;
    sam_mt2_init(&st);
    memset(&cb, 0, sizeof(cb));

    /* Truncated / wrong report ID must fail closed. */
    uint8_t bad[4] = {0x02u, 0, 5, 5};
    assert(sam_mt2_feed_ptp(&st, bad, sizeof(bad), 10, on_emit, &cb) == 0);
    uint8_t short81[14]; memset(short81, 0, sizeof(short81)); short81[0] = 0x81u;
    assert(sam_mt2_feed_ptp(&st, short81, sizeof(short81), 10, on_emit, &cb) == 0);
    assert(cb.count == 0u);

    /* Duplicate IDs, out-of-range coords, and phantom (0,0) slot1. */
    uint8_t r[19];
    mk_ptp(r, 10, 2, 0, 0,  1,1,3, 65535, 65535,  1,1,3, 100, 100);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 100, on_emit, &cb);
    assert(cb.count == 1u && cb.pkts[0].len == 21u); /* deduplicated to 1 finger */
    int x, y; unsigned fg, state, maj, min, sz, pres, id, ang;
    decode_mt2_finger(cb.pkts[0].data + 12, &x, &y, &fg, &state, &maj, &min, &sz, &pres, &id, &ang);
    assert(x == 4067 && y == -2603);

    /* Palm rejection (conf=0) on previously active contact triggers clean STOP. */
    cb.count = 0;
    mk_ptp(r, 20, 1, 0, 0,  0,1,3, 1000, 500,  0,0,0, 0,0);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 110, on_emit, &cb);
    assert(cb.count == 3u);
    decode_mt2_finger(cb.pkts[0].data + 12, &x, &y, &fg, &state, &maj, &min, &sz, &pres, &id, &ang);
    assert(state == SAM_MT2_STATE_STOP);

    /* Phantom (0,0) second slot must be ignored when not already active. */
    cb.count = 0;
    mk_ptp(r, 30, 2, 0, 0,  1,1,7, 500, 500,  1,1,8, 0, 0);
    sam_mt2_feed_ptp(&st, r, sizeof(r), 200, on_emit, &cb);
    assert(cb.count == 1u && cb.pkts[0].len == 21u); /* only slot 0 */

    /* release_all cleanly drops all fingers. */
    cb.count = 0;
    sam_mt2_release_all(&st, 210, on_emit, &cb);
    assert(cb.count == 3u && cb.pkts[2].len == 12u);
}

int main(void)
{
    test_descriptor_and_features();
    test_one_finger_lifecycle_and_coords();
    test_hybrid_3_4_5_finger_assembly();
    test_adversarial_and_faulty_inputs();
    printf("PASS: test-sam-mt2 (descriptor, 0xDB/0xD9 TLV, 1..5f hybrid assembly, bitfields, adversarial)\n");
    return 0;
}
