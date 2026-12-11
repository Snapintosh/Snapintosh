/* SPDX-License-Identifier: MIT */
/* Host ASan+UBSan unit test for drivers/snap-bt-uart/include/bt-uart-ring.h. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "drivers/snap-bt-uart/include/bt-uart-ring.h"

static void test_ring_wrap_and_overflow(void)
{
    struct bt_uart_ring r;
    bt_ring_init(&r);
    assert(bt_ring_avail(&r) == 0);
    assert(bt_ring_space(&r) == BT_UART_RING_SIZE);

    uint8_t chunk[1000], out[1000];
    for (size_t i = 0; i < sizeof(chunk); i++)
        chunk[i] = (uint8_t)(i * 37u + 11u);

    /* Wrap across BT_UART_RING_SIZE boundary multiple times. */
    for (int round = 0; round < 32; round++) {
        size_t n = bt_ring_push(&r, chunk, sizeof(chunk));
        assert(n == sizeof(chunk));
        assert(bt_ring_avail(&r) == sizeof(chunk));
        size_t m = bt_ring_pop(&r, out, sizeof(out));
        assert(m == sizeof(chunk));
        assert(memcmp(chunk, out, sizeof(chunk)) == 0);
        assert(bt_ring_avail(&r) == 0);
    }
    assert(r.dropped == 0);

    /* Overflow must drop excess cleanly without corrupting queued bytes. */
    uint8_t big[BT_UART_RING_SIZE + 512];
    for (size_t i = 0; i < sizeof(big); i++)
        big[i] = (uint8_t)(i & 0xFFu);
    size_t stored = bt_ring_push(&r, big, sizeof(big));
    assert(stored == BT_UART_RING_SIZE);
    assert(r.dropped == 512);
    assert(bt_ring_space(&r) == 0);

    uint8_t verify[BT_UART_RING_SIZE];
    assert(bt_ring_pop(&r, verify, sizeof(verify)) == BT_UART_RING_SIZE);
    assert(memcmp(verify, big, BT_UART_RING_SIZE) == 0);

    /* Clear drops unread bytes cleanly. */
    assert(bt_ring_push(&r, chunk, 128) == 128);
    bt_ring_clear(&r);
    assert(bt_ring_avail(&r) == 0);
}

static void test_h4_observer(void)
{
    struct bt_h4_observer obs;
    bt_h4_init(&obs);

    /* HCI_RESET (0x0C03, 0 params) + QCA EDL_GET_APP_VER (0xFC00, 1 param) split across chunks. */
    const uint8_t tx1[] = {0x01, 0x03};
    const uint8_t tx2[] = {0x0C, 0x00, 0x01, 0x00, 0xFC, 0x01, 0x19};
    bt_h4_feed(&obs, tx1, sizeof(tx1));
    assert(obs.cmds == 0);
    bt_h4_feed(&obs, tx2, sizeof(tx2));
    assert(obs.cmds == 2);
    assert(obs.last_opcode == 0xFC00);
    assert(obs.unknown == 0);

    /* HCI Command Complete event (0x0E) + ACL data packet + 1 unknown IBS byte (0xFD). */
    const uint8_t rx[] = {0xFD, 0x04, 0x0E, 0x04, 0x01, 0x03, 0x0C, 0x00, 0x02, 0x01, 0x20, 0x02, 0x00, 0xAA, 0xBB};
    bt_h4_feed(&obs, rx, sizeof(rx));
    assert(obs.events == 1);
    assert(obs.last_event == 0x0E);
    assert(obs.acls == 1);
    assert(obs.unknown == 1);
}

static void test_h4_rx_filter(void)
{
    struct bt_h4_rx_filter f;
    bt_h4_rx_filter_init(&f);

    /* Interleaved IBS wake/sleep, QCA 0x2EDC diag ACL packet, and real HCI Command Complete
     * carrying 0xFC inside its payload (must NOT be stripped!). */
    const uint8_t wire[] = {
        0xFD, 0xFE,
        0x02, 0xDC, 0x2E, 0x03, 0x00, 0xAA, 0xBB, 0xCC,
        0xFD,
        0x04, 0x0E, 0x04, 0x01, 0x00, 0xFC, 0x00,
        0xFC
    };
    const uint8_t want[] = { 0x04, 0x0E, 0x04, 0x01, 0x00, 0xFC, 0x00 };
    uint8_t out[64];
    int need_ack = 0;
    size_t n = bt_h4_rx_filter_push(&f, wire, sizeof(wire), out, sizeof(out), &need_ack);
    assert(need_ack == 1);
    assert(f.ibs_wakes == 2);
    assert(f.ibs_sleeps == 1);
    assert(f.diag_dropped == 1);
    assert(n == sizeof(want));
    assert(memcmp(out, want, sizeof(want)) == 0);
}

static void test_h4_tx_filter_vsc(void)
{
    struct bt_h4_tx_filter t;
    struct bt_h4_rx_filter rf;
    bt_h4_tx_filter_init(&t);
    bt_h4_rx_filter_init(&rf);
    uint8_t wire[64], evt[64];
    size_t wn = 0, en = 0;

    /* Split-write 0xFC79 (2 bytes + 2 bytes) -> intercepted into 13-byte Command Complete, 0 wire bytes. */
    const uint8_t fc79_a[] = { 0x01, 0x79 };
    const uint8_t fc79_b[] = { 0xFC, 0x00 };
    bt_h4_tx_filter_push(&t, fc79_a, sizeof(fc79_a), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 0 && en == 0);
    bt_h4_tx_filter_push(&t, fc79_b, sizeof(fc79_b), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 0 && en == 13);
    assert(evt[0] == 0x04 && evt[1] == 0x0E && evt[2] == 0x0A && evt[4] == 0x79 && evt[5] == 0xFC && evt[6] == 0x00);
    assert(t.vsc_intercepted == 1 && t.vsc_ops[0] == 0xFC79u);

    /* Standard HCI_RESET (0x0C03) passes straight to wire unmodified! */
    const uint8_t rst[] = { 0x01, 0x03, 0x0C, 0x00 };
    bt_h4_tx_filter_push(&t, rst, sizeof(rst), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 4 && en == 0 && memcmp(wire, rst, 4) == 0);

    /* 0x0C5B (Write Default Erroneous Data Reporting) and 0xFE2A (WipeDupList) intercepted with status=0x00. */
    const uint8_t c5b[] = { 0x01, 0x5B, 0x0C, 0x01, 0x01 };
    bt_h4_tx_filter_push(&t, c5b, sizeof(c5b), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 0 && en == 7 && evt[4] == 0x5B && evt[5] == 0x0C && evt[6] == 0x00);
    const uint8_t fe2a[] = { 0x01, 0x2A, 0xFE, 0x01, 0x01 };
    bt_h4_tx_filter_push(&t, fe2a, sizeof(fe2a), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 0 && en == 7 && evt[4] == 0x2A && evt[5] == 0xFE && evt[6] == 0x00);

    /* Unknown Broadcom VSC (e.g. 0xFD3C) intercepted cleanly with status=0x01 (Unknown HCI Command). */
    const uint8_t fd3c[] = { 0x01, 0x3C, 0xFD, 0x00 };
    bt_h4_tx_filter_push(&t, fd3c, sizeof(fd3c), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 0 && en == 7 && evt[4] == 0x3C && evt[5] == 0xFD && evt[6] == 0x01);

    /* 0xFE37 Olympic Scan Params translates to 0x2041 + rewrites RX Command Complete 0x2041 -> 0xFE37. */
    const uint8_t fe37[] = { 0x01, 0x37, 0xFE, 0x0C, 0x01, 0x00, 0x01, 0x00, 0x01, 0x00, 0xE0, 0x01, 0x30, 0x00, 0x00, 0x00 };
    bt_h4_tx_filter_push(&t, fe37, sizeof(fe37), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 12 && en == 0 && wire[1] == 0x41 && wire[2] == 0x20 && wire[4] == 0x01 && wire[8] == 0xE0 && wire[10] == 0x30);
    const uint8_t rsp2041[] = { 0x04, 0x0E, 0x04, 0x01, 0x41, 0x20, 0x00 };
    uint8_t out_rw[32]; int ack = 0;
    size_t nrw = bt_h4_rx_filter_push(&rf, rsp2041, sizeof(rsp2041), out_rw, sizeof(out_rw), &ack);
    assert(nrw == 7 && out_rw[4] == 0x37 && out_rw[5] == 0xFE && out_rw[6] == 0x00);

    /* 0xFE29 Olympic Scan Enable translates to 0x2042 + rewrites RX Command Complete 0x2042 -> 0xFE29. */
    const uint8_t fe29[] = { 0x01, 0x29, 0xFE, 0x09, 0x01, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00 };
    bt_h4_tx_filter_push(&t, fe29, sizeof(fe29), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 10 && en == 0 && wire[1] == 0x42 && wire[2] == 0x20 && wire[4] == 0x01 && wire[5] == 0x01);
    const uint8_t rsp2042[] = { 0x04, 0x0E, 0x04, 0x01, 0x42, 0x20, 0x00 };
    nrw = bt_h4_rx_filter_push(&rf, rsp2042, sizeof(rsp2042), out_rw, sizeof(out_rw), &ack);
    assert(nrw == 7 && out_rw[4] == 0x29 && out_rw[5] == 0xFE && out_rw[6] == 0x00);

    /* Split-read 0x1002 (Read Local Supported Commands): buffered atomically until complete,
     * then emitted whole with byte 18 bit 3 (0x08) set so concurrent synthetic VSC replies
     * can never splice into the middle of an incomplete H4 packet. */
    uint8_t supp[71] = {0};
    supp[0] = 0x04; supp[1] = 0x0E; supp[2] = 0x44;
    supp[3] = 0x01; supp[4] = 0x02; supp[5] = 0x10; supp[6] = 0x00;
    supp[7 + 18] = 0x83;
    uint8_t out_a[128], out_b[128];
    size_t na = bt_h4_rx_filter_push(&rf, supp, 17, out_a, sizeof(out_a), &ack);
    size_t nb = bt_h4_rx_filter_push(&rf, supp + 17, sizeof(supp) - 17, out_b, sizeof(out_b), &ack);
    assert(na == 0 && nb == sizeof(supp));
    assert(out_b[7 + 18] == 0x8B);

    /* Mid-packet interleave regression test: 40-byte 0x3E LE Extended Adv Report split across
     * two UART polls with a concurrent synthetic 0xFE3B EnhancedProfilingStats (47-byte) Command
     * Complete in between must NOT splice 0xFE3B into the middle of 0x3E. */
    struct bt_uart_ring ring;
    bt_ring_init(&ring);
    uint8_t adv[40];
    adv[0] = 0x04; adv[1] = 0x3E; adv[2] = 37; adv[3] = 0x0D;
    for (size_t i = 4; i < sizeof(adv); i++) adv[i] = (uint8_t)(0xA0 + i);
    na = bt_h4_rx_filter_push(&rf, adv, 15, out_a, sizeof(out_a), &ack);
    assert(na == 0);
    const uint8_t fe3b[] = { 0x01, 0x3B, 0xFE, 0x01, 0x00 };
    bt_h4_tx_filter_push(&t, fe3b, sizeof(fe3b), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == 0 && en == 47 && evt[2] == 0x2C && evt[4] == 0x3B && evt[5] == 0xFE && evt[6] == 0x00);
    bt_ring_push(&ring, evt, en);
    nb = bt_h4_rx_filter_push(&rf, adv + 15, sizeof(adv) - 15, out_b, sizeof(out_b), &ack);
    assert(nb == sizeof(adv));
    bt_ring_push(&ring, out_b, nb);
    uint8_t combined[128];
    size_t got = bt_ring_pop(&ring, combined, sizeof(combined));
    assert(got == 47 + sizeof(adv));
    assert(memcmp(combined, evt, 47) == 0);
    assert(memcmp(combined + 47, adv, sizeof(adv)) == 0);
    struct bt_h4_observer obs;
    bt_h4_init(&obs);
    bt_h4_feed(&obs, combined, got);
    assert(obs.events == 2 && obs.last_event == 0x3E && obs.state == 0);

    /* Non-zero HCI status recorded on complete Command Complete event. */
    const uint8_t err_cc[] = { 0x04, 0x0E, 0x04, 0x01, 0x42, 0x20, 0x0C };
    nb = bt_h4_rx_filter_push(&rf, err_cc, sizeof(err_cc), out_b, sizeof(out_b), &ack);
    assert(nb == 7 && rf.last_err_op == 0x2042u && rf.last_err_status == 0x0Cu);

    /* ACL packet containing 0x01 0x79 0xFC 0x00 inside payload MUST pass straight to wire untouched! */
    const uint8_t acl[] = { 0x02, 0x01, 0x20, 0x04, 0x00, 0x01, 0x79, 0xFC, 0x00 };
    bt_h4_tx_filter_push(&t, acl, sizeof(acl), wire, sizeof(wire), &wn, evt, sizeof(evt), &en, &rf);
    assert(wn == sizeof(acl) && en == 0 && memcmp(wire, acl, sizeof(acl)) == 0);
}

int main(void)
{
    test_ring_wrap_and_overflow();
    test_h4_observer();
    test_h4_rx_filter();
    test_h4_tx_filter_vsc();
    printf("PASS: test-bt-uart-ring (wrap, overflow, clear, H4 RX IBS/diag + TX VSC filter)\n");
    return 0;
}
