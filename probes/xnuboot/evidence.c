/* SPDX-License-Identifier: MIT */
/* The opt-in evidence ring's monitor side (compat/evidence-ring.h, docs/SP11-EVIDENCE-RING.md): the cache clean, the setup that carves the ring from the end of the work area, the
 * periodic sample of vCPU 0's locked timer tick, the modelled-access tail and the final record of the report. EXPERIMENTAL, hardware NOT RUN.
 * Part of probes/xnuboot.c's translation unit, included in order; not compiled on its own. */
/* The end of the range that is the monitor's own work area, as the stage-2 map, the device-window exclusion and the guest-net page check see it. The evidence ring is carved
 * from the tail of the work area (c->work_end moves down by its size), and those ranges keep including it. */
#if SNAP_EVIDENCE_RING
#define WORK_RANGE_END(ctx) ((ctx)->work_end + EVR_RING_BYTES)
#else
#define WORK_RANGE_END(ctx) ctx->work_end
#endif
/* The two hooks in the timer's code (async.c's tick, clock_timer.c's timer_arm) sit on lines that already existed, so that no line citation of those files moves and the text the
 * record suite reads there is untouched (the record texts cite them by line). Gate off both are empty: the text the compiler sees is unchanged. Gate on each carries its own `;`. */
#if SNAP_EVIDENCE_RING
#define EVIDENCE_TICK(c, elr, frame, physical, esr_el1, elr_el1) evidence_tick(c, elr, frame, physical, esr_el1, elr_el1);
#define EVIDENCE_CAP(c, physical, delay) delay = evidence_wait(c, physical, delay);
#else
#define EVIDENCE_TICK(c, elr, frame, physical, esr_el1, elr_el1)
#define EVIDENCE_CAP(c, physical, delay)
#endif
#if SNAP_EVIDENCE_RING
static uint64_t run_deadline(struct context *c);    /* clock_timer.c */

/* DC CIVAC, not CVAC: the existing publish() of the monitor cleans this way, and the dry run's read-back of the copied chunks (OBSERVED, boot 10) went through it. Whether
 * the clean reaches DRAM, and not only a system cache, is UNKNOWN. The DSB SY waits for the clean to complete before the sampler returns. */
static void evidence_clean(const void *address, uint64_t bytes)
{
    for (uint64_t line = (uint64_t)address & ~63UL; line < (uint64_t)address + bytes; line += 64)
        __asm__ volatile("dc civac, %0" :: "r"(line) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
}

/* The ring is the last EVR_RING_BYTES of the work area, just above c->work_end (setup moved work_end down by that much, so that the table pool never hands the ring out;
 * WORK_RANGE_END gives every range check the end it had before). */
static struct evr_ring *evidence_ring_of(struct context *c)
{
    return (struct evr_ring *)c->work_end;
}

/* The ring only when evidence_setup wrote its header where it is read from. The entry code does not examine xnuboot_setup's return value, so a refused setup leaves the
 * monitor running with a work_end that is not the ring's address (zero when the refusal came before it was set): every later use must find that out before it stores. */
static struct evr_ring *evidence_live(struct context *c)
{
    struct evr_ring *r = evidence_ring_of(c);
    return c->work_end && r->header.s.head[EVR_H_MAGIC] == EVR_MAGIC && r->header.s.head[EVR_H_SELF] == c->work_end ? r : 0;
}

/* 1 when the work area is too small to give the ring up. Called once, after the TXM-native carve and before any arena page is taken from the tail. */
static int evidence_setup(struct context *c)
{
    uint64_t hz, now;
    if (c->work_end < c->work_base + EVR_RING_BYTES + 4096) return 1;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(hz));
    __asm__ volatile("isb; mrs %0, cntpct_el0" : "=r"(now) :: "memory");
    if (!hz) hz = 24000000;
    c->work_end -= EVR_RING_BYTES;
    uint64_t nonce = (now * UINT64_C(0x9e3779b97f4a7c15)) ^ (now >> 17) ^ c->work_end;
    return evr_init(evidence_ring_of(c), c->work_end, nonce, now, hz, hz / 1000 * EVR_INTERVAL_MS,
                    (uint64_t)SNAP_SP11_CPU_START_ACK, evidence_clean);
}

/* The counters of an entry, as the report page names them (probes/xnuboot/report.c). Plain reads: the writer holds the service token. */
static void evidence_counters(struct context *c, struct evr_input *in)
{
    const struct vcpu *v = vcpu_of(c);
    in->traps = c->traps;
#if SNAP_FAST_VCPU_TRAPS
    for (unsigned n = 0; n < GUEST_CPU_COUNT; n++) in->traps += c->perf.fast[n].sysreg;
#endif
    in->timer_irqs = v->timer_irqs;
    in->events = c->events;
    in->calls = c->calls;
    in->mmio_reads = c->mmio_reads;
    in->mmio_writes = c->mmio_writes;
    in->uart_tx = c->uart_tx;
    in->panic_calls = v->panic_calls;
    in->console_len = c->console_len;
    in->cpu = (unsigned)v->slot;
}

/* vCPU 0's timer tick, after the interrupt is acknowledged and before timer_sync re-arms (so that the re-arm sees the next due time). `physical` is CNTPCT_EL0 at the
 * entry, `esr_el1` and `elr_el1` the guest's last EL1 exception as the tick read them. Not due: one compare. */
static void evidence_tick(struct context *c, uint64_t elr, const uint64_t *frame, uint64_t physical, uint64_t esr_el1, uint64_t elr_el1)
{
    struct evr_ring *r;
    if (vcpu_of(c)->slot || !(r = evidence_live(c)) || !evr_due(r, physical)) return;
    struct evr_input in = {0};
    uint64_t spsr, sp;
    __asm__ volatile("mrs %0, spsr_el2" : "=r"(spsr));
    if (spsr & 1) __asm__ volatile("mrs %0, sp_el1" : "=r"(sp));
    else __asm__ volatile("mrs %0, sp_el0" : "=r"(sp));
    in.ticks = physical;
    in.pc = elr;
    in.spsr = spsr;
    in.elr_el1 = elr_el1;
    in.esr_el1 = esr_el1;
    in.lr = frame[30];
    in.sp = sp;
    in.remaining = (uint64_t)(int64_t)(run_deadline(c) - physical);
    in.kind = EVR_KIND_PERIODIC;
    evidence_counters(c, &in);
    evr_record(r, &in, evidence_clean);
}

/* timer_arm's wait at that point (the guest's and the devices' deadlines are folded in, the host poll and the thermal wait come after and only shorten it), shortened to the ring's
 * next due time on vCPU 0: the sample is due even when the guest has no deadline of its own, and a wedged guest is the one that matters. */
static uint64_t evidence_wait(struct context *c, uint64_t physical, uint64_t delay)
{
    struct evr_ring *r;
    return vcpu_of(c)->slot || !(r = evidence_live(c)) ? delay : evr_wait(r, physical, delay);
}

/* A modelled access that succeeded. Only the SEP mailbox and the interrupt controller are kept: the UART's polls (17,414 in boot 32) would push them out of a two-word tail. */
static void evidence_note_mmio(struct context *c, const struct device_model *model, unsigned index, uint64_t offset, unsigned size, int write, uint64_t value)
{
    struct evr_ring *r = evidence_live(c);
    if (!r || vcpu_of(c)->slot || (model->kind != DEVICE_SEP_ASC_MAILBOX_V1 && model->kind != DEVICE_AIC3_FLAT_V1)) return;
    evr_note_mmio(r, evr_pack_mmio(index, offset, size, write, value));
}

/* The stop, from xnuboot_report once every executor has quiesced: the final record (the guest's registers at the stop when the monitor captured them, else the last
 * event's pc) and the report window's summary. */
static void evidence_final(struct context *c, uint64_t *summary)
{
    struct evr_ring *r = evidence_live(c);
    struct vcpu *v = vcpu_of(c);
    struct evr_input in = {0};
    uint64_t now;
    if (!r) return;
    __asm__ volatile("isb; mrs %0, cntpct_el0" : "=r"(now) :: "memory");
    in.ticks = now;
    in.pc = c->last.pc;
    in.elr_el1 = c->last.kind;
    if (v->async_captured) {
        in.pc = v->async_regs.pc;
        in.spsr = v->async_regs.spsr;
        in.esr_el1 = v->async_regs.esr;
        in.lr = v->async_regs.x[30];
        in.sp = v->async_regs.sp_el1;
    }
    in.remaining = (uint64_t)(int64_t)(run_deadline(c) - now);
    evidence_counters(c, &in);
    evr_finish(r, &in, evidence_clean);
    evr_summary(r, summary);
}
#endif
