/* SPDX-License-Identifier: MIT */
/* Host regression tests for Surface Pro 11 SAM PTP touchpad decoder (sam_ptp_decode).
 * Build & run:
 *   clang -Wall -Wextra -Werror -fsanitize=address,undefined -I drivers/snap-sam-hid/src \
 *     tools/test-sam-ptp.c drivers/snap-sam-hid/src/sam-hid-parse.c -o /tmp/test-sam-ptp && /tmp/test-sam-ptp
 */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "sam-hid-parse.h"

struct rec {
    int ptr_calls;
    int32_t last_dx, last_dy;
    uint32_t last_btn;
    int scroll_calls;
    int32_t last_v, last_h;
};

static void on_ptr(void *ctx, int32_t dx, int32_t dy, uint32_t btn)
{
    struct rec *r = (struct rec *)ctx;
    r->ptr_calls++;
    r->last_dx = dx;
    r->last_dy = dy;
    r->last_btn = btn;
}

static void on_scroll(void *ctx, int32_t v, int32_t h)
{
    struct rec *r = (struct rec *)ctx;
    r->scroll_calls++;
    r->last_v = v;
    r->last_h = h;
}

static void make_ptp(uint8_t out[19], uint8_t cc, uint16_t scan, uint8_t btn,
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
    out[11] = (uint8_t)(scan & 0xFFu); out[12] = (uint8_t)(scan >> 8);
    out[13] = cc;
    out[14] = btn;
}

int main(void)
{
    struct sam_ptp_state st;
    struct rec r;
    uint8_t pkt[19];

    /* 1. Stale slot 1 when contact_count == 1 must NOT lock 2-finger mode. */
    memset(&st, 0, sizeof(st));
    memset(&r, 0, sizeof(r));
    make_ptp(pkt, 2, 100, 0, 1, 1, 1, 500, 500, 1, 1, 2, 700, 500);
    assert(sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r) == 1);
    assert(st.mode == 2u);
    /* Finger 2 lifts; controller sends contact_count=1 with stale slot-1 tip1=1, conf1=1. */
    make_ptp(pkt, 1, 104, 0, 1, 1, 1, 520, 500, 1, 1, 2, 700, 500);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 1u && r.scroll_calls == 0);
    make_ptp(pkt, 1, 108, 0, 1, 1, 1, 540, 500, 1, 1, 2, 700, 500);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 1u && r.ptr_calls == 1 && r.last_dx == 25 && r.scroll_calls == 0);

    /* 2. Non-continuation contact_count == 0 with stale tips must reset mode = 0 and release buttons. */
    make_ptp(pkt, 2, 112, 1, 1, 1, 1, 540, 500, 1, 1, 2, 700, 500);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 2u && st.prev_buttons == 2u);
    make_ptp(pkt, 0, 116, 0, 1, 1, 1, 540, 500, 1, 1, 2, 700, 500);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 0u && st.prev_buttons == 0u);

    /* 3. Real 3-finger hybrid continuation packet (matching scan_time after contact_count == 3) is skipped. */
    make_ptp(pkt, 3, 200, 0, 1, 1, 1, 500, 500, 1, 1, 2, 700, 500);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 2u && st.expect_cont == 1u);
    make_ptp(pkt, 0, 200, 0, 1, 1, 3, 900, 500, 0, 0, 0, 0, 0);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 2u && st.expect_cont == 0u);

    /* 4. Duplicate contact ID (id0 == id1) or (0,0) phantom slot 1 must stay 1-finger mode. */
    memset(&st, 0, sizeof(st));
    memset(&r, 0, sizeof(r));
    make_ptp(pkt, 2, 300, 0, 1, 1, 4, 600, 600, 1, 1, 4, 610, 600);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 1u);
    make_ptp(pkt, 2, 304, 0, 1, 1, 4, 620, 600, 1, 1, 5, 0, 0);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 1u && r.ptr_calls == 1 && r.last_dx == 25);

    /* 5. Active 1-finger click-drag with second resting finger stays left-button drag, never right-click/scroll. */
    memset(&st, 0, sizeof(st));
    memset(&r, 0, sizeof(r));
    make_ptp(pkt, 1, 400, 1, 1, 1, 7, 500, 500, 0, 0, 0, 0, 0);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 1u && st.prev_buttons == 1u);
    make_ptp(pkt, 2, 404, 1, 1, 1, 7, 520, 500, 1, 1, 8, 200, 900);
    sam_ptp_decode(&st, pkt, sizeof(pkt), on_ptr, on_scroll, &r);
    assert(st.mode == 1u && st.prev_buttons == 1u && r.last_btn == 1u && r.last_dx == 25 && r.scroll_calls == 0);

    printf("PASS: test-sam-ptp (stale slot1, non-cont cc=0, 3-finger cont, dup-id/zero-xy, click-drag thumb rest)\n");
    return 0;
}
