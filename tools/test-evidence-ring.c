/* SPDX-License-Identifier: MIT */
/* Host test of the monitor evidence ring writer (compat/evidence-ring.h): the layout and the checksum against an independent vector, the due and wait arithmetic, a wrapped
 * ring, the torn-write detection (every single-word change of an entry is caught, a zero-filled and a stale entry are not valid), the clean accounting (once per entry, after
 * its words are stored), that a record writes nothing outside its slot and the writer-state words, token-serialised writers on two threads, and a scripted dump that
 * tools/sp11_evidence_decode.py reads back (tools/test-evidence-ring.py).
 *
 *   clang -std=gnu11 -O1 -g -Wall -Wextra -Icompat tools/test-evidence-ring.c -o <out> -lpthread && <out> [--dump FILE]
 *
 * Exit status 0 when every check passed. Nothing here runs on hardware. */
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "evidence-ring.h"

static unsigned checks, failures;
#define CHECK(cond) do { checks++; if (!(cond)) { failures++; printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); } } while (0)

static struct evr_ring *ring;
static unsigned clean_calls, clean_bad_order, clean_outside;
static uint64_t clean_last_bytes;
static const void *clean_last_address;
static uint64_t cleaned_nonce;

/* The monitor cleans after its stores: by then the slot being cleaned must hold a whole entry whose checksum is right. */
static void clean_hook(const void *address, uint64_t bytes)
{
    clean_calls++;
    clean_last_address = address;
    clean_last_bytes = bytes;
    const uint8_t *p = address, *base = (const uint8_t *)ring;
    if (p < base || p + bytes > base + EVR_RING_BYTES) clean_outside++;
    if (bytes == EVR_ENTRY_BYTES && p >= base + EVR_HEADER_BYTES) {
        const uint64_t *w = address;
        if (w[EVR_E_CHECKSUM] != evr_sum(cleaned_nonce, w, EVR_E_CHECKSUM)) clean_bad_order++;
    }
}

static struct evr_input input(uint64_t ticks, uint64_t pc)
{
    struct evr_input in = {0};
    in.ticks = ticks; in.pc = pc; in.spsr = 0x3c5; in.elr_el1 = pc + 4; in.lr = pc + 8; in.sp = 0xfffffe0012345670ull;
    in.esr_el1 = 0x96000045; in.remaining = (uint64_t)(int64_t)-5; in.traps = 123456; in.timer_irqs = 777; in.events = 512; in.calls = 40;
    in.mmio_reads = 17414; in.mmio_writes = 10; in.uart_tx = 3; in.panic_calls = 1; in.console_len = 90; in.cpu = 0; in.kind = EVR_KIND_PERIODIC;
    return in;
}

static int entry_valid(const struct evr_entry *e, uint64_t nonce)
{
    return e->w[EVR_E_CHECKSUM] == evr_sum(nonce, e->w, EVR_E_CHECKSUM);
}

static void test_vectors(void)
{
    /* Independent values from the Python fold of tools/sp11_evidence_decode.py. */
    const uint64_t words[3] = {1, 2, 3}, fifteen[15] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
    CHECK(evr_sum(0x1234, words, 3) == UINT64_C(0x82b102c70b0e693b));
    CHECK(evr_sum(UINT64_C(0xfeedface12345678), fifteen, 15) == UINT64_C(0x47d80a0d2b350cfc));
    CHECK(evr_sum(0, (const uint64_t[15]){0}, 15) != 0);
    CHECK(evr_sum(UINT64_C(0x9e3779b97f4a7c15), (const uint64_t[1]){0}, 0) == 1);   /* h == 0 maps to 1 */
    CHECK(EVR_MAGIC == (uint64_t)'S' + ((uint64_t)'N' << 8) + ((uint64_t)'A' << 16) + ((uint64_t)'P' << 24) + ((uint64_t)'E' << 32) + ((uint64_t)'V' << 40) + ((uint64_t)'R' << 48) + ((uint64_t)'1' << 56));
    CHECK(EVR_SUMMARY_MAGIC == (uint64_t)'E' + ((uint64_t)'V' << 8) + ((uint64_t)'R' << 16) + ((uint64_t)'S' << 24) + ((uint64_t)'U' << 32) + ((uint64_t)'M' << 40) + ((uint64_t)'0' << 48) + ((uint64_t)'1' << 56));
    CHECK(evr_pack_mmio(5, 0x14600, 4, 1, 0xdeadbeef) == ((UINT64_C(5) << 57) | (UINT64_C(1) << 56) | (UINT64_C(2) << 54) | (UINT64_C(0x14600) << 32) | 0xdeadbeef));
    CHECK(evr_pack_mmio(200, 0x7fffffff, 8, 0, 0x1ffffffff) == ((UINT64_C(200 & 0x7f) << 57) | (UINT64_C(3) << 54) | (UINT64_C(0x3fffff) << 32) | 0xffffffff));
}

static void test_init_and_header(void)
{
    ring = aligned_alloc(65536, EVR_RING_BYTES);
    memset(ring, 0xA5, EVR_RING_BYTES);                 /* the host does not clear the work area: stale bytes */
    clean_calls = 0;
    CHECK(!evr_init(ring, (uint64_t)(uintptr_t)ring, 0xfeedface12345678ull, 1000000, 19200000, 4800000, 1, clean_hook));
    CHECK(clean_calls == 1 && clean_last_bytes == EVR_RING_BYTES && clean_last_address == ring && !clean_outside);
    const uint64_t *h = ring->header.s.head;
    CHECK(h[EVR_H_MAGIC] == EVR_MAGIC && h[EVR_H_LAYOUT] == ((uint64_t)EVR_ENTRIES << 32 | 128u << 16 | 1u));
    CHECK(h[EVR_H_SELF] == (uint64_t)(uintptr_t)ring && h[EVR_H_HZ] == 19200000 && h[EVR_H_INTERVAL] == 4800000 && h[EVR_H_FINAL_SEQ] == 0 && h[EVR_H_FLAGS] == 1);
    CHECK(h[EVR_H_CHECKSUM] == evr_header_sum(h));
    for (unsigned n = 10; n <= 14; n++) CHECK(h[n] == 0);
    for (unsigned s = 0; s < EVR_ENTRIES; s++) CHECK(!ring->entry[s].w[0] && !ring->entry[s].w[15]);   /* stale bytes are gone */
    CHECK(ring->header.s.next_seq == 1 && ring->header.s.slot == 0);
    CHECK(evr_init(ring, (uint64_t)(uintptr_t)ring + 64, 1, 1, 1, 1, 0, clean_hook) == 1);             /* not 128-byte aligned */
    CHECK(evr_init(ring, (uint64_t)(uintptr_t)ring, 1, 1, 1, 0, 0, clean_hook) == 1);                  /* no interval */
    CHECK(!evr_init(ring, (uint64_t)(uintptr_t)ring, 0xfeedface12345678ull, 1000000, 19200000, 4800000, 1, clean_hook));
    cleaned_nonce = 0xfeedface12345678ull;
}

static void test_due_and_wait(void)
{
    CHECK(evr_due(ring, 1000000));                                      /* the first tick is due at once */
    CHECK(evr_wait(ring, 1000000, UINT64_MAX) == 0);
    struct evr_input in = input(1000000, 0xfffffe0010000000ull);
    evr_record(ring, &in, clean_hook);
    CHECK(!evr_due(ring, 1000000) && !evr_due(ring, 1000000 + 4799999) && evr_due(ring, 1000000 + 4800000));
    CHECK(evr_wait(ring, 1000000, UINT64_MAX) == 4800000);
    CHECK(evr_wait(ring, 1000000 + 4800000 - 3, UINT64_MAX) == 3);
    CHECK(evr_wait(ring, 1000000 + 4800000 + 9, UINT64_MAX) == 0);      /* overdue: tick now, never a negative wait */
    CHECK(evr_wait(ring, 1000000, 1234) == 1234);                       /* the guest's own deadline is sooner */
    CHECK(evr_wait(ring, 1000000, 0) == 0);
}

static void test_record_and_wrap(void)
{
    ring->header.s.next_seq = 1; ring->header.s.slot = 0; ring->header.s.last_ticks = 0;
    for (unsigned n = 0; n < EVR_ENTRIES * 2 + 7; n++) {
        struct evr_input in = input(100000ull * (n + 1), 0xfffffe0010000000ull + 4ull * n);
        evr_note_mmio(ring, evr_pack_mmio(n % 100, n, 4, n & 1, n));
        uint64_t seq = evr_record(ring, &in, clean_hook);
        CHECK(seq == n + 1);
    }
    CHECK(!clean_bad_order && !clean_outside);
    unsigned valid = 0, newest = 0;
    uint64_t seen_min = UINT64_MAX, seen_max = 0;
    for (unsigned s = 0; s < EVR_ENTRIES; s++) {
        const struct evr_entry *e = &ring->entry[s];
        if (entry_valid(e, cleaned_nonce) && e->w[0] && (e->w[0] - 1) % EVR_ENTRIES == s) valid++;
        if (e->w[0] < seen_min) seen_min = e->w[0];
        if (e->w[0] > seen_max) { seen_max = e->w[0]; newest = s; }
    }
    CHECK(valid == EVR_ENTRIES);                                        /* a wrapped ring is whole */
    CHECK(seen_max == EVR_ENTRIES * 2 + 7 && seen_min == seen_max - EVR_ENTRIES + 1);    /* the newest EVR_ENTRIES survive, in order */
    CHECK(newest == (seen_max - 1) % EVR_ENTRIES);
    const uint64_t *w = ring->entry[newest].w;
    CHECK(w[EVR_E_STATE] == (0x3c5u | (uint64_t)EVR_KIND_PERIODIC << 32));
    CHECK(w[EVR_E_IRQ] == ((uint64_t)0x96000045 << 32 | 777) && w[EVR_E_EVENTS_CALLS] == ((uint64_t)512 << 32 | 40) && w[EVR_E_MMIO] == ((uint64_t)17414 << 32 | 10));
    CHECK(w[EVR_E_UART] == ((uint64_t)3 << 32 | 1 << 16 | 90) && (int64_t)w[EVR_E_REMAINING] == -5);
    CHECK(w[EVR_E_TAIL0] == ring->header.s.tail[0] && w[EVR_E_TAIL1] == ring->header.s.tail[1] && ring->header.s.mmio_noted == EVR_ENTRIES * 2 + 7);
}

static void test_torn_and_foreign(void)
{
    struct evr_input in = input(777, 0xfffffe0011112222ull);
    uint64_t seq = evr_record(ring, &in, clean_hook);
    unsigned slot = (seq - 1) % EVR_ENTRIES;
    struct evr_entry saved = ring->entry[slot];
    CHECK(entry_valid(&saved, cleaned_nonce));
    for (unsigned word = 0; word < EVR_ENTRY_WORDS; word++) {
        for (unsigned bit = 0; bit < 64; bit += 21) {                 /* one bit of every word, three positions */
            ring->entry[slot] = saved;
            ring->entry[slot].w[word] ^= UINT64_C(1) << bit;
            CHECK(!entry_valid(&ring->entry[slot], cleaned_nonce));
        }
    }
    ring->entry[slot] = saved;
    CHECK(!entry_valid(&saved, cleaned_nonce ^ 1));                     /* an earlier run's entry under this run's nonce */
    struct evr_entry zero; memset(&zero, 0, sizeof zero);
    for (uint64_t nonce = 0; nonce < 64; nonce++) CHECK(!entry_valid(&zero, nonce * UINT64_C(0x9e3779b97f4a7c15)));
    struct evr_entry half = saved; memset(&half.w[8], 0, 64);          /* a restart between the two cache lines' write-back */
    CHECK(!entry_valid(&half, cleaned_nonce));
}

static void test_clean_and_footprint(void)
{
    struct evr_input in = input(999, 0xfffffe0012345678ull);
    uint8_t before[EVR_RING_BYTES];
    memcpy(before, ring, EVR_RING_BYTES);
    clean_calls = 0;
    uint64_t seq = evr_record(ring, &in, clean_hook);
    unsigned slot = (seq - 1) % EVR_ENTRIES;
    CHECK(clean_calls == 1 && clean_last_bytes == EVR_ENTRY_BYTES && clean_last_address == &ring->entry[slot]);
    unsigned changed_outside = 0;
    for (unsigned n = 0; n < EVR_RING_BYTES; n++) {
        int in_slot = n >= EVR_HEADER_BYTES + slot * EVR_ENTRY_BYTES && n < EVR_HEADER_BYTES + (slot + 1) * EVR_ENTRY_BYTES;
        int in_state = n >= 128 && n < 256;
        if (((const uint8_t *)ring)[n] != before[n] && !in_slot && !in_state) changed_outside++;
    }
    CHECK(changed_outside == 0);                                        /* a sample writes its slot and the writer's state words, nothing else */
    clean_calls = 0;
    evr_finish(ring, &in, clean_hook);
    CHECK(clean_calls == 2 && clean_last_bytes == 128 && clean_last_address == ring->header.s.head);   /* words 7 and 8 straddle two lines */
    CHECK(ring->header.s.head[EVR_H_FINAL_SEQ] == seq + 1 && ring->header.s.head[EVR_H_FINAL_TICKS] == 999);
    CHECK(ring->header.s.head[EVR_H_CHECKSUM] == evr_header_sum(ring->header.s.head));          /* the final words are outside the header's checksum */
    CHECK((ring->entry[seq % EVR_ENTRIES].w[EVR_E_STATE] >> 32 & 0xff) == EVR_KIND_FINAL);
    uint64_t summary[EVR_SUMMARY_WORDS];
    evr_summary(ring, summary);
    CHECK(summary[0] == EVR_SUMMARY_MAGIC && summary[1] == ((uint64_t)128 << 32 | 1) && summary[2] == (uint64_t)(uintptr_t)ring && summary[3] == EVR_RING_BYTES);
    CHECK(summary[4] == EVR_ENTRIES && summary[7] == seq + 1 && summary[9] == in.pc && summary[10] == in.lr && summary[13] == seq + 1 && summary[14] == 0 && summary[15] == 0);
}

/* A damaged writer-state word (the header page is plain RAM the guest's DMA could reach) must not move the store outside the ring: the slot follows the sequence number. */
static void test_damaged_writer_state(void)
{
    CHECK(!evr_init(ring, (uint64_t)(uintptr_t)ring, 0x55, 1, 19200000, 4800000, 0, clean_hook));
    cleaned_nonce = 0x55;
    struct evr_input in = input(99, 0xfffffe0010000000ull);
    ring->header.s.slot = UINT64_MAX;
    ring->header.s.next_seq = 481;
    uint64_t seq = evr_record(ring, &in, clean_hook);
    CHECK(seq == 481 && ring->entry[0].w[0] == 481 && entry_valid(&ring->entry[0], cleaned_nonce) && ring->header.s.slot == 1);
    ring->header.s.next_seq = 0;                                        /* a zeroed counter is still inside the ring */
    seq = evr_record(ring, &in, clean_hook);
    CHECK(seq == 0 && !clean_outside);
    cleaned_nonce = 0xfeedface12345678ull;
}

static pthread_mutex_t token = PTHREAD_MUTEX_INITIALIZER;
static void *writer(void *arg)
{
    for (unsigned n = 0; n < 4000; n++) {
        struct evr_input in = input(1000ull * n, (uint64_t)(uintptr_t)arg * 0x1000 + n);
        pthread_mutex_lock(&token);                                     /* the monitor's service token */
        evr_note_mmio(ring, evr_pack_mmio(1, n, 4, 0, n));
        evr_record(ring, &in, clean_hook);
        pthread_mutex_unlock(&token);
    }
    return NULL;
}

static void test_serialised_writers(void)
{
    CHECK(!evr_init(ring, (uint64_t)(uintptr_t)ring, 0xfeedface12345678ull, 1, 19200000, 1, 0, clean_hook));
    pthread_t a, b;
    pthread_create(&a, NULL, writer, (void *)1);
    pthread_create(&b, NULL, writer, (void *)2);
    pthread_join(a, NULL); pthread_join(b, NULL);
    unsigned valid = 0; uint64_t max = 0;
    for (unsigned s = 0; s < EVR_ENTRIES; s++) {
        if (entry_valid(&ring->entry[s], cleaned_nonce) && (ring->entry[s].w[0] - 1) % EVR_ENTRIES == s) valid++;
        if (ring->entry[s].w[0] > max) max = ring->entry[s].w[0];
    }
    CHECK(valid == EVR_ENTRIES && max == 8000 && ring->header.s.samples == 8000);   /* every sequence number once, all entries whole */
}

/* The EL2 timer model of timer_arm + the tick: the next tick comes at the earlier of the guest's own deadline and the ring's due time (evr_wait), and a tick samples only when due.
 * A guest with a 1 ms deadline is sampled once an interval, not once a tick; a guest with no deadline at all (UINT64_MAX) or a 60 s one is still sampled once an interval, and a due
 * time never makes ticks run faster than the guest's own deadlines or the interval (no tight loop). */
static void test_cadence(void)
{
    const uint64_t interval = 4800000, hz = 19200000;
    static const uint64_t guest_delay[3] = {19200, 60 * 19200000ull, UINT64_MAX};
    for (unsigned mode = 0; mode < 3; mode++) {
        CHECK(!evr_init(ring, 0x7509400000ull, 0x77, 1000, hz, interval, 0, clean_hook));
        cleaned_nonce = 0x77;
        uint64_t now = 1000, ticks = 0, samples = 0, last = 0, min_gap = UINT64_MAX, max_gap = 0;
        while (now < 1000 + 300 * hz) {
            now += evr_wait(ring, now, guest_delay[mode]);
            ticks++;
            if (evr_due(ring, now)) {
                struct evr_input in = input(now, 0xfffffe0010000000ull);
                evr_record(ring, &in, clean_hook);
                if (samples) { if (now - last < min_gap) min_gap = now - last; if (now - last > max_gap) max_gap = now - last; }
                last = now;
                samples++;
            }
            if (ticks > 1000000) break;
        }
        CHECK(ticks <= 1000000);
        CHECK(samples >= 300 * 4 - 1 && samples <= 300 * 4 + 1);                    /* four a second for 300 s: the first one is at once */
        CHECK(min_gap >= interval && max_gap <= interval + 19200);                  /* never early; never later than one guest deadline of 1 ms */
        if (mode) CHECK(ticks <= samples + 2);                                       /* nothing but the ring's own ticks: no tight loop */
    }
}

static void test_dump(const char *path)
{
    CHECK(!evr_init(ring, 0x7509400000ull, 0x0123456789abcdefull, 5000000, 19200000, 4800000, 1, clean_hook));
    cleaned_nonce = 0x0123456789abcdefull;
    for (unsigned n = 0; n < 700; n++) {
        struct evr_input in = input(5000000 + 4800000ull * n, 0xfffffe000b86eae8ull + 4ull * n);
        in.traps = 1000 + n; in.timer_irqs = 10 + n; in.remaining = (uint64_t)(int64_t)(5760000000ll - 4800000ll * n);
        if (n == 500) evr_note_mmio(ring, evr_pack_mmio(7, 0x1c, 4, 1, 0x1234));
        if (n == 600) evr_note_mmio(ring, evr_pack_mmio(3, 0x14600, 4, 0, 0xffff0000));
        evr_record(ring, &in, clean_hook);
    }
    struct evr_input last = input(5000000 + 4800000ull * 700 + 77, 0xfffffe000b8716a8ull);
    last.elr_el1 = 12;
    evr_finish(ring, &last, clean_hook);
    FILE *f = fopen(path, "wb");
    CHECK(f && fwrite(ring, 1, EVR_RING_BYTES, f) == EVR_RING_BYTES);
    if (f) fclose(f);
}

int main(int argc, char **argv)
{
    test_vectors();
    test_init_and_header();
    test_due_and_wait();
    test_record_and_wrap();
    test_torn_and_foreign();
    test_clean_and_footprint();
    test_damaged_writer_state();
    test_serialised_writers();
    test_cadence();
    test_dump(argc == 3 && !strcmp(argv[1], "--dump") ? argv[2] : "/dev/null");
    printf("%s: %u checks, %u failed\n", failures ? "FAIL" : "PASS", checks, failures);
    return failures ? 1 : 0;
}
