/* SPDX-License-Identifier: MIT */
#ifndef SNAP_EVIDENCE_RING_H
#define SNAP_EVIDENCE_RING_H
/* The opt-in monitor evidence ring (SNAP_EVIDENCE_RING; docs/SP11-EVIDENCE-RING.md). EXPERIMENTAL, hardware NOT RUN.
 *
 * Why. A run that ends by the unit restarting itself (boot 34, rung 12: about 123 s after the monitor call, no monitor stop, no report page) loses the monitor's
 * counters, its last guest PC and its event log: they exist only in RAM that the report copies into the window at a stop. This ring is written while the guest runs, so
 * that whatever reached DRAM before the restart can be read afterwards: by a later boot's UEFI Shell `dmem` of the ring's address into a file on the stick, and decoded on
 * the Mac (tools/sp11_evidence_decode.py). Whether DRAM keeps its contents across the unit's own restart is UNKNOWN: nothing here is evidence of it.
 *
 * Where. The last EVR_RING_BYTES of the monitor's work area (probes/xnuboot/setup.c), so its physical address is work_base + work_size - EVR_RING_BYTES (less the
 * TXM-native scratch when that is configured: the header carries its own address). The work area is RAM the monitor is already authorised to store to (the record's
 * `ram` class names "its work area"); nothing outside it, and nothing in REPORT.DAT, is written by this code.
 *
 * Layout (little endian, one 64 KiB region): a 4 KiB header page, then EVR_ENTRIES slots of EVR_ENTRY_BYTES. Slot (seq - 1) % EVR_ENTRIES holds sample number seq; the
 * newest EVR_ENTRIES samples survive. The first 128 bytes of the header page are the persisted header; the words after them are the writer's own state, kept in the same
 * page and dumped with it (advisory: no checksum covers them).
 *
 * Torn writes. Every entry ends with a checksum over its other fifteen words, seeded by the ring's nonce (a stale entry of an earlier run in the same RAM fails it, and so
 * does a zero-filled one). A restart in the middle of a store leaves a slot whose checksum does not match: the decoder reports it and goes on. The writer stores the body,
 * then the checksum, then cleans the slot's two cache lines to the point of coherency and issues one DSB SY (EVR_CLEAN): without the clean a dirty line would not survive a
 * restart whatever DRAM does. DC CIVAC reaching DRAM, and not only a system cache, is UNKNOWN on this unit.
 *
 * Concurrency. One writer: every function here runs on vCPU 0 under the monitor's service token (the timer tick and the MMIO trap path both hold it). Another vCPU never
 * calls it (the monitor's gate refuses vCPU 0's lock-free tick, probes/xnuboot.c); no secondary CPU is started in the M1 profile (x4 = 0). A host harness
 * (tools/test-evidence-ring.c) checks the single-writer order and the torn-write detection, not parallel writers.
 *
 * Cost, per call (INFERRED from the instruction counts of the gate-on ELF, never measured): evr_due and evr_wait are about ten instructions; evr_record about a hundred
 * instructions, two DC CIVAC and one DSB SY, once per interval; evr_note_mmio about eight instructions per modelled SEP or AIC access. No allocation, no loop beyond the
 * sixteen words of an entry, no blocking I/O. */
#include <stdint.h>

#define EVR_MAGIC UINT64_C(0x3152564550414e53)          /* "SNAPEVR1" */
#define EVR_SUMMARY_MAGIC UINT64_C(0x31304d5553525645)  /* "EVRSUM01": the report window's block */
#define EVR_VERSION 1u
#define EVR_ENTRY_WORDS 16u
#define EVR_ENTRY_BYTES 128u            /* two cache lines: the body, then the checksum in word 15 */
#define EVR_ENTRIES 480u
#define EVR_HEADER_BYTES 4096u
#define EVR_RING_BYTES 0x10000u         /* a multiple of the stage-2 granule: the work-area ranges that include it are mapped as the whole area is */
#define EVR_TAIL 2u                     /* the newest modelled SEP or AIC accesses a sample holds */
#define EVR_SUMMARY_WORDS 16u
#ifndef EVR_INTERVAL_MS
#define EVR_INTERVAL_MS 250u            /* 480 entries keep the last 120 s */
#endif

enum evr_kind { EVR_KIND_NONE, EVR_KIND_PERIODIC, EVR_KIND_FINAL };

/* The header's persisted words. Words 7 and 8 are written once, at the stop, and are outside the checksum; the decoder finds the newest entry by its sequence numbers
 * and does not rely on them. */
enum evr_header_word {
    EVR_H_MAGIC,        /* EVR_MAGIC */
    EVR_H_LAYOUT,       /* EVR_ENTRIES << 32 | EVR_ENTRY_BYTES << 16 | EVR_VERSION */
    EVR_H_NONCE,        /* one per monitor run: seeds every checksum */
    EVR_H_SELF,         /* the address the monitor wrote the header at (the identity map: a physical address) */
    EVR_H_SETUP_TICKS,  /* CNTPCT_EL0 at setup */
    EVR_H_HZ,           /* CNTFRQ_EL0 */
    EVR_H_INTERVAL,     /* counter ticks between two periodic samples */
    EVR_H_FINAL_SEQ,    /* sequence number of the final record, 0 until the monitor stopped and reported */
    EVR_H_FINAL_TICKS,  /* CNTPCT_EL0 of the final record */
    EVR_H_FLAGS,        /* the build's gates: bit 0 SNAP_SP11_CPU_START_ACK */
    EVR_H_RESERVED0,    /* 10 to 14: zero */
    EVR_H_CHECKSUM = 15 /* over words 0 to 6 and 9 to 14 */
};
#define EVR_H_SUMMED_FIRST 0u
#define EVR_H_SUMMED_LAST 14u

/* An entry's words. */
enum evr_entry_word {
    EVR_E_SEQ,          /* 1, 2, 3, ...; 0 is an empty slot */
    EVR_E_TICKS,        /* CNTPCT_EL0 at the sample */
    EVR_E_PC,           /* the interrupted guest PC (ELR_EL2); for a final record the pc of the last stop event */
    EVR_E_STATE,        /* SPSR_EL2 low 32 bits | kind << 32 | vCPU << 40 */
    EVR_E_ELR_EL1,      /* the guest's last EL1 exception return address; for a final record the terminal event kind */
    EVR_E_LR,           /* guest x30 */
    EVR_E_SP,           /* the guest's stack pointer (SP_EL1, or SP_EL0 from EL0) */
    EVR_E_REMAINING,    /* the stop timer: the run deadline minus CNTPCT_EL0, a signed tick count (negative: overdue) */
    EVR_E_TRAPS,        /* system-register and other traps taken */
    EVR_E_IRQ,          /* ESR_EL1 low 32 bits << 32 | the EL2 timer interrupts, low 32 bits */
    EVR_E_EVENTS_CALLS, /* events logged << 32 | monitor calls (each low 32 bits) */
    EVR_E_MMIO,         /* modelled-device reads << 32 | writes (each low 32 bits) */
    EVR_E_UART,         /* UART transmit bytes << 32 | PANIC calls << 16 | console length (each low bits) */
    EVR_E_TAIL0,        /* the newest modelled SEP or AIC access: see evr_pack_mmio */
    EVR_E_TAIL1,        /* the one before */
    EVR_E_CHECKSUM      /* over words 0 to 14, seeded by the nonce */
};

/* One modelled access in a word: model index [63:57], write [56], log2 of the width [55:54], the offset in the model's window [53:32], the low 32 bits of the value
 * read or written. An offset beyond 4 MiB (no modelled window is that large) is masked to its low 22 bits. */
static inline uint64_t evr_pack_mmio(unsigned model, uint64_t offset, unsigned size_bytes, int write, uint64_t value)
{
    unsigned log2_size = size_bytes >= 8 ? 3u : size_bytes >= 4 ? 2u : size_bytes >= 2 ? 1u : 0u;
    return ((uint64_t)(model & 0x7fu) << 57) | ((uint64_t)(write != 0) << 56) | ((uint64_t)log2_size << 54) |
           ((offset & UINT64_C(0x3fffff)) << 32) | (value & UINT64_C(0xffffffff));
}

struct evr_input {
    uint64_t ticks, pc, spsr, elr_el1, lr, sp, esr_el1, remaining, traps, timer_irqs, events, calls;
    uint64_t mmio_reads, mmio_writes, uart_tx, panic_calls, console_len;
    unsigned cpu, kind;
};

struct evr_entry { uint64_t w[EVR_ENTRY_WORDS]; };
_Static_assert(sizeof(struct evr_entry) == EVR_ENTRY_BYTES, "an entry is two cache lines");

struct evr_ring {
    union {
        struct {
            uint64_t head[16];          /* the persisted header, EVR_H_* */
            uint64_t next_seq;          /* writer state: the sequence number of the next sample */
            uint64_t slot;              /* ...and the slot it goes to */
            uint64_t last_ticks;        /* CNTPCT_EL0 of the last sample: the next is due an interval after it */
            uint64_t samples;           /* entries stored, final included */
            uint64_t tail[EVR_TAIL];    /* newest modelled SEP or AIC access first */
            uint64_t mmio_noted;        /* modelled SEP or AIC accesses seen */
            uint64_t last_pc, last_lr;  /* the last stored sample's */
        } s;
        uint8_t page[EVR_HEADER_BYTES];
    } header;
    struct evr_entry entry[EVR_ENTRIES];
};
_Static_assert(sizeof(struct evr_ring) == EVR_RING_BYTES, "the region is the header page and the entries, nothing more");
_Static_assert(EVR_HEADER_BYTES + EVR_ENTRIES * EVR_ENTRY_BYTES == EVR_RING_BYTES && EVR_RING_BYTES % 16384 == 0, "a whole number of 16 KiB granules");
_Static_assert(sizeof(((struct evr_ring *)0)->header.s) <= 256, "the writer state sits in the header page's first 256 bytes");

/* Cleans [address, address + bytes) to the point of coherency and waits for it (the monitor: DC CIVAC per line, DSB SY). */
typedef void (*evr_clean_fn)(const void *address, uint64_t bytes);

/* The checksum of `count` words: a multiplicative fold seeded by the nonce. Never zero, so that an all-zero entry is not valid under any nonce. */
static inline uint64_t evr_sum(uint64_t nonce, const uint64_t *word, unsigned count)
{
    uint64_t h = nonce ^ UINT64_C(0x9e3779b97f4a7c15);
    for (unsigned n = 0; n < count; n++) {
        h = (h ^ word[n]) * UINT64_C(0x100000001b3);
        h ^= h >> 29;
    }
    return h ? h : 1;
}

static inline uint64_t evr_header_sum(const uint64_t *head)
{
    uint64_t seeded[13];
    unsigned n = 0;
    for (unsigned i = 0; i <= 6; i++) seeded[n++] = head[i];
    for (unsigned i = 9; i <= 14; i++) seeded[n++] = head[i];
    return evr_sum(0, seeded, n);
}

/* 0 on success, 1 when the region is not cache-line aligned or the interval is zero. Zeroes the whole region (a stale ring of an earlier run must not be taken for this
 * one), writes the header and cleans all of it: setup is not a hot path. `self` is the region's address, `flags` the build's gates. */
static inline int evr_init(struct evr_ring *r, uint64_t self, uint64_t nonce, uint64_t ticks, uint64_t hz, uint64_t interval, uint64_t flags, evr_clean_fn clean)
{
    if ((self & 127u) || !interval) return 1;
    for (unsigned n = 0; n < EVR_RING_BYTES / 8; n++) ((volatile uint64_t *)(void *)r)[n] = 0;
    uint64_t *head = r->header.s.head;
    head[EVR_H_MAGIC] = EVR_MAGIC;
    head[EVR_H_LAYOUT] = (uint64_t)EVR_ENTRIES << 32 | (uint64_t)EVR_ENTRY_BYTES << 16 | EVR_VERSION;
    head[EVR_H_NONCE] = nonce;
    head[EVR_H_SELF] = self;
    head[EVR_H_SETUP_TICKS] = ticks;
    head[EVR_H_HZ] = hz;
    head[EVR_H_INTERVAL] = interval;
    head[EVR_H_FLAGS] = flags;
    head[EVR_H_CHECKSUM] = evr_header_sum(head);
    r->header.s.next_seq = 1;
    r->header.s.last_ticks = ticks - interval;      /* the first tick is due at once */
    clean(r, EVR_RING_BYTES);
    return 0;
}

/* Whether a periodic sample is due. */
static inline int evr_due(const struct evr_ring *r, uint64_t now)
{
    return now - r->header.s.last_ticks >= r->header.s.head[EVR_H_INTERVAL];
}

/* `delay` (counter ticks) shortened to the next sample's due time, so that the EL2 timer ticks at least once an interval even when the guest has no deadline of its own
 * and a wedged guest still gets sampled. Zero when it is due now: the tick that follows samples and moves the due time on. */
static inline uint64_t evr_wait(const struct evr_ring *r, uint64_t now, uint64_t delay)
{
    uint64_t due = r->header.s.last_ticks + r->header.s.head[EVR_H_INTERVAL];
    int64_t left = (int64_t)(due - now);
    uint64_t wait = left > 0 ? (uint64_t)left : 0;
    return wait < delay ? wait : delay;
}

/* The newest first; the counter is for the decoder and the summary. */
static inline void evr_note_mmio(struct evr_ring *r, uint64_t word)
{
    r->header.s.tail[1] = r->header.s.tail[0];
    r->header.s.tail[0] = word;
    r->header.s.mmio_noted++;
}

/* Stores one entry in the next slot, cleans its two lines, and moves the writer on. Returns the sequence number it stored. */
static inline uint64_t evr_record(struct evr_ring *r, const struct evr_input *in, evr_clean_fn clean)
{
    uint64_t seq = r->header.s.next_seq, w[EVR_ENTRY_WORDS];
    /* The slot is derived from the sequence number, never read back from the header page: a damaged writer-state word must not become an EL2 store outside the ring. */
    struct evr_entry *e = &r->entry[(seq - 1) % EVR_ENTRIES];
    w[EVR_E_SEQ] = seq;
    w[EVR_E_TICKS] = in->ticks;
    w[EVR_E_PC] = in->pc;
    w[EVR_E_STATE] = (in->spsr & 0xffffffffu) | (uint64_t)(in->kind & 0xffu) << 32 | (uint64_t)(in->cpu & 0xffu) << 40;
    w[EVR_E_ELR_EL1] = in->elr_el1;
    w[EVR_E_LR] = in->lr;
    w[EVR_E_SP] = in->sp;
    w[EVR_E_REMAINING] = in->remaining;
    w[EVR_E_TRAPS] = in->traps;
    w[EVR_E_IRQ] = (in->esr_el1 & 0xffffffffu) << 32 | (in->timer_irqs & 0xffffffffu);
    w[EVR_E_EVENTS_CALLS] = (in->events & 0xffffffffu) << 32 | (in->calls & 0xffffffffu);
    w[EVR_E_MMIO] = (in->mmio_reads & 0xffffffffu) << 32 | (in->mmio_writes & 0xffffffffu);
    w[EVR_E_UART] = (in->uart_tx & 0xffffffffu) << 32 | (in->panic_calls & 0xffffu) << 16 | (in->console_len & 0xffffu);
    w[EVR_E_TAIL0] = r->header.s.tail[0];
    w[EVR_E_TAIL1] = r->header.s.tail[1];
    w[EVR_E_CHECKSUM] = evr_sum(r->header.s.head[EVR_H_NONCE], w, EVR_E_CHECKSUM);
    for (unsigned n = 1; n < EVR_ENTRY_WORDS; n++) ((volatile uint64_t *)e->w)[n] = w[n];
    ((volatile uint64_t *)e->w)[0] = w[0];
    clean(e, EVR_ENTRY_BYTES);
    r->header.s.slot = seq % EVR_ENTRIES;
    r->header.s.next_seq = seq + 1;
    r->header.s.last_ticks = in->ticks;
    r->header.s.samples++;
    r->header.s.last_pc = in->pc;
    r->header.s.last_lr = in->lr;
    return seq;
}

/* The stop: the final record, then the two header words that name it, cleaned. */
static inline void evr_finish(struct evr_ring *r, const struct evr_input *in, evr_clean_fn clean)
{
    struct evr_input last = *in;
    last.kind = EVR_KIND_FINAL;
    uint64_t seq = evr_record(r, &last, clean);
    r->header.s.head[EVR_H_FINAL_SEQ] = seq;
    r->header.s.head[EVR_H_FINAL_TICKS] = in->ticks;
    clean(r->header.s.head, 128);       /* words 7 and 8 are in different 64-byte lines */
}

/* The report window's block (probes/xnuboot/report_layout.c OUT_EVIDENCE): what the page says in one line. */
static inline void evr_summary(const struct evr_ring *r, uint64_t out[EVR_SUMMARY_WORDS])
{
    const uint64_t *head = r->header.s.head;
    for (unsigned n = 0; n < EVR_SUMMARY_WORDS; n++) out[n] = 0;
    out[0] = EVR_SUMMARY_MAGIC;
    out[1] = (uint64_t)(EVR_SUMMARY_WORDS * 8) << 32 | EVR_VERSION;
    out[2] = head[EVR_H_SELF];
    out[3] = EVR_RING_BYTES;
    out[4] = EVR_ENTRIES;
    out[5] = head[EVR_H_INTERVAL];
    out[6] = r->header.s.samples;
    out[7] = head[EVR_H_FINAL_SEQ];
    out[8] = r->header.s.last_ticks;
    out[9] = r->header.s.last_pc;
    out[10] = r->header.s.last_lr;
    out[11] = head[EVR_H_NONCE];
    out[12] = r->header.s.mmio_noted;
    out[13] = r->header.s.next_seq - 1;
}
#endif
