/* SPDX-License-Identifier: MIT
 * Minimal EL2 trampoline for live USB-C macOS/GPU launches under Q1N1-CDC.EFI.
 *
 * Receives the Q1N1PAY1 ABI v1 payload_args pointer in x0; args->files[0].base
 * points to struct sp11_live_cfg in conventional RAM. Quarantines GICD + boot
 * CPU GICR + CPU interface, flushes I-cache, switches to cfg->stack_top, calls
 * xnuboot(out_pa, work_base, work_size, params_pa, 0), cleans the 64 KiB report
 * buffer to PoC, restores GIC cleanly, and returns to Q1N1-CDC.EFI.
 */
#include <stdint.h>

#define LIVE_CFG_MAGIC 0x4556494C31315053ULL /* "SP11LIVE" */
#define PAYLOAD_MAGIC  0x31594150314E3151ULL /* "Q1N1PAY1" */

struct sp11_payload_file {
    uint64_t base;
    uint64_t size;
    uint64_t flags;
    uint64_t role;
};

struct sp11_payload_args {
    uint64_t magic;
    uint64_t version;
    uint64_t size;
    uint64_t flags;
    uint64_t bootinfo_pa;
    uint64_t cache_pa;
    uint64_t ops_pa;
    uint64_t file_count;
    struct sp11_payload_file files[8];
};

struct sp11_live_cfg {
    uint64_t magic;       /* 0x00 LIVE_CFG_MAGIC */
    uint64_t mon_entry;   /* 0x08 executable xnuboot.bin PA */
    uint64_t out_pa;      /* 0x10 64 KiB report buffer PA */
    uint64_t work_base;   /* 0x18 monitor resident work PA */
    uint64_t work_size;   /* 0x20 monitor resident work bytes */
    uint64_t params_pa;   /* 0x28 PARAMS chunk PA */
    uint64_t stack_top;   /* 0x30 16-byte aligned top of 64 KiB stack */
    uint64_t gicd_pa;     /* 0x38 GICD base (0x17000000) */
    uint64_t gicr_sgi_pa; /* 0x40 boot CPU GICR SGI frame (0x17090000) */
    uint64_t ret;         /* 0x48 out: monitor return value */
    uint64_t ticks_call;  /* 0x50 out: CNTPCT_EL0 before call */
    uint64_t ticks_back;  /* 0x58 out: CNTPCT_EL0 after call */
    uint64_t status;      /* 0x60 out: *(uint64_t *)out_pa */
    uint64_t entered;     /* 0x68 out: *(uint64_t *)(out_pa + 8) */
    uint64_t daif_pre;    /* 0x70 out: DAIF before call */
    uint64_t gic_saved;   /* 0x78 out: GICD_CTLR | (ISENABLER0 << 32) */
    uint64_t host_cpus_pa;/* 0x80 in: optional struct secondary_config PA (0 = UP) */
};

static inline uint32_t mmio_rd32(uint64_t a) {
    uint32_t v;
    __asm__ volatile("ldr %w0, [%1]" : "=r"(v) : "r"(a) : "memory");
    return v;
}

static inline void mmio_wr32(uint64_t a, uint32_t v) {
    __asm__ volatile("str %w0, [%1]" : : "r"(v), "r"(a) : "memory");
}

static inline void mmio_wr8(uint64_t a, uint8_t v) {
    __asm__ volatile("strb %w0, [%1]" : : "r"(v), "r"(a) : "memory");
}

static inline uint8_t mmio_rd8(uint64_t a) {
    uint8_t v;
    __asm__ volatile("ldrb %w0, [%1]" : "=r"(v) : "r"(a) : "memory");
    return v;
}

static inline void wait_rwp(uint64_t ctlr_pa) {
    for (unsigned i = 0; i < 1000000; i++)
        if (!(mmio_rd32(ctlr_pa) & (1u << 31))) break;
}

static inline uint64_t rd_cntpct(void) {
    uint64_t v;
    __asm__ volatile("isb; mrs %0, cntpct_el0" : "=r"(v));
    return v;
}

static inline void dc_cvac_range(uint64_t base, uint64_t len) {
    uint64_t p = base & ~63ULL, end = base + len;
    for (; p < end; p += 64)
        __asm__ volatile("dc cvac, %0" : : "r"(p) : "memory");
    __asm__ volatile("dsb sy" : : : "memory");
}

static uint64_t call_on_stack(uint64_t fn, uint64_t x0, uint64_t x1,
                              uint64_t x2, uint64_t x3, uint64_t x4, uint64_t sp_top) {
    register uint64_t r0 __asm__("x0") = x0;
    register uint64_t r1 __asm__("x1") = x1;
    register uint64_t r2 __asm__("x2") = x2;
    register uint64_t r3 __asm__("x3") = x3;
    register uint64_t r4 __asm__("x4") = x4;
    register uint64_t r5 __asm__("x5") = fn;
    register uint64_t r6 __asm__("x6") = sp_top;
    __asm__ volatile(
        "mov x19, sp\n"
        "mov sp, x6\n"
        "blr x5\n"
        "mov sp, x19\n"
        : "+r"(r0), "+r"(r1), "+r"(r2), "+r"(r3), "+r"(r4)
        : "r"(r5), "r"(r6)
        : "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15",
          "x16", "x17", "x18", "x19", "x20", "x21", "x22", "x23", "x24",
          "x25", "x26", "x27", "x28", "x30", "cc", "memory");
    return r0;
}

__attribute__((section(".text.entry")))
uint64_t sp11_live_entry(struct sp11_live_cfg *cfg) {
    uint64_t el, hcr, daif;
    if (!cfg || cfg->magic != LIVE_CFG_MAGIC || !cfg->mon_entry || !cfg->stack_top)
        return 0x1002;

    __asm__ volatile("mrs %0, CurrentEL" : "=r"(el));
    if (((el >> 2) & 3) != 2) return 0x1003;
    __asm__ volatile("mrs %0, hcr_el2" : "=r"(hcr));
    if (hcr & (1ULL << 34)) return 0x1004; /* E2H must be clear */

    __asm__ volatile("mrs %0, daif" : "=r"(daif));
    cfg->daif_pre = daif;
    __asm__ volatile("msr daifset, #0xf; isb" : : : "memory");

    /* Save and arm GIC identically to probes/sp11-stick-gic.c sw_gic_arm:
     * quarantine all foreign PPIs/SGIs, enable GICD Group 1 NS, arm PPI 26
     * (level, prio 0x80, Group 1), and open ICC_PMR=0xF0 / ICC_IGRPEN1=1 so
     * the monitor's EL2 physical timer (PPI 26) drives guest timers + watchdog. */
    uint64_t gicd = cfg->gicd_pa;
    uint64_t sgi  = cfg->gicr_sgi_pa;
    uint64_t rd   = sgi - 0x10000ULL;
    const uint32_t ppi26 = 1u << 26;
    uint32_t gicd_ctlr  = mmio_rd32(gicd + 0x000);
    uint32_t igroupr0   = mmio_rd32(sgi + 0x080);
    uint32_t isenabler0 = mmio_rd32(sgi + 0x100);
    uint8_t  iprio26    = mmio_rd8(sgi + 0x400 + 26);
    uint32_t icfgr1     = mmio_rd32(sgi + 0xC04);
    uint64_t pmr, bpr1, igrpen1;
    __asm__ volatile("mrs %0, S3_0_C4_C6_0"  : "=r"(pmr));
    __asm__ volatile("mrs %0, S3_0_C12_C12_3" : "=r"(bpr1));
    __asm__ volatile("mrs %0, S3_0_C12_C12_7" : "=r"(igrpen1));
    cfg->gic_saved = (uint64_t)gicd_ctlr | ((uint64_t)isenabler0 << 32);

    /* 1. Quarantine every enabled SGI/PPI except PPI 26. */
    mmio_wr32(sgi + 0x180, isenabler0 & ~ppi26);
    wait_rwp(rd + 0x000);
    /* 2. Enable GICD Group 1 NS (bit 1) + ARE_NS (bit 4). */
    mmio_wr32(gicd + 0x000, gicd_ctlr | 0x12u);
    wait_rwp(gicd + 0x000);
    /* 3. Configure & enable PPI 26: Group 1, priority 0x80, level-triggered. */
    mmio_wr32(sgi + 0x080, igroupr0 | ppi26);
    mmio_wr8(sgi + 0x400 + 26, 0x80u);
    mmio_wr32(sgi + 0xC04, icfgr1 & ~(3u << 20));
    mmio_wr32(sgi + 0x100, ppi26);
    wait_rwp(rd + 0x000);
    /* 4. Open CPU interface for Group 1 interrupts. */
    uint64_t v_pmr = 0xF0, v_bpr = 0, v_en = 1;
    __asm__ volatile("msr S3_0_C4_C6_0, %0"  : : "r"(v_pmr));
    __asm__ volatile("msr S3_0_C12_C12_3, %0" : : "r"(v_bpr));
    __asm__ volatile("msr S3_0_C12_C12_7, %0" : : "r"(v_en));
    __asm__ volatile("dsb sy; ic ialluis; dsb sy; isb" : : : "memory");

    if (cfg->host_cpus_pa) {
        volatile uint64_t *hc = (volatile uint64_t *)(uintptr_t)cfg->host_cpus_pa;
        uint64_t mpidr, sctlr, tcr, ttbr0, mair;
        __asm__ volatile("mrs %0, mpidr_el1" : "=r"(mpidr));
        __asm__ volatile("mrs %0, sctlr_el2" : "=r"(sctlr));
        __asm__ volatile("mrs %0, tcr_el2"   : "=r"(tcr));
        __asm__ volatile("mrs %0, ttbr0_el2" : "=r"(ttbr0));
        __asm__ volatile("mrs %0, mair_el2"  : "=r"(mair));
        hc[2] = mpidr & 0xff00ffffffULL;
        hc[4] = sctlr;
        hc[5] = tcr;
        hc[6] = ttbr0;
        hc[7] = mair;
        dc_cvac_range(cfg->host_cpus_pa, 160);
    }

    cfg->ticks_call = rd_cntpct();
    uint64_t ret = call_on_stack(cfg->mon_entry, cfg->out_pa, cfg->work_base,
                                 cfg->work_size, cfg->params_pa, cfg->host_cpus_pa, cfg->stack_top);
    cfg->ticks_back = rd_cntpct();
    cfg->ret = ret;

    /* Restore CPU interface, GICR, and GICD cleanly for Q1N1-CDC return. */
    __asm__ volatile("msr S3_0_C12_C12_7, %0" : : "r"(igrpen1));
    __asm__ volatile("msr S3_0_C12_C12_3, %0" : : "r"(bpr1));
    __asm__ volatile("msr S3_0_C4_C6_0, %0"  : : "r"(pmr));
    mmio_wr32(sgi + 0x180, ppi26);
    wait_rwp(rd + 0x000);
    mmio_wr32(sgi + 0x080, igroupr0);
    mmio_wr8(sgi + 0x400 + 26, iprio26);
    mmio_wr32(sgi + 0xC04, icfgr1);
    mmio_wr32(gicd + 0x000, gicd_ctlr);
    wait_rwp(gicd + 0x000);
    mmio_wr32(sgi + 0x100, isenabler0);
    wait_rwp(rd + 0x000);
    __asm__ volatile("dsb sy; isb" : : : "memory");
    __asm__ volatile("msr daif, %0; isb" : : "r"(daif) : "memory");

    const volatile uint64_t *out = (const volatile uint64_t *)(uintptr_t)cfg->out_pa;
    cfg->status = out[0];
    cfg->entered = out[1];
    dc_cvac_range(cfg->out_pa, 0x10000);
    dc_cvac_range((uint64_t)(uintptr_t)cfg, sizeof(*cfg));
    return 0;
}
