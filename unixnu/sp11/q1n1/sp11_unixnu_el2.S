/* SPDX-License-Identifier: MIT
 * Recoverable EL2 -> EL1 UniXNU 4 KiB XNU trampoline for Surface Pro 11 Q1N1-CDC.
 *
 * Runs at EL2 inside Q1N1's stage_base (identity-mapped RWX, 4 KiB aligned).
 * Saves full Q1N1 EL2 + GICv3 state, drops cleanly to EL1 (native 4 KiB MMU,
 * HCR_EL2.VM=0, API=1, APK=1) matching DarwinBoot Entry.S, intercepts PSCI
 * SYSTEM_RESET/OFF (so MACH Reboot never cold-reboots the SP11) and arms EL2
 * physical timer PPI 26 as a hard watchdog, forwarding GICv3 PPI 27/SPIs via
 * ICH_LR0..3_EL2 (HW=1, EOImode=1). On timeout, PSCI reset, or EL2 fault,
 * cleans up GICv3 active LRs, records all EL1/EL2 guest registers into cfg,
 * restores Q1N1, and returns cleanly to Q1N1-CDC.EFI.
 *
 * Pre-flight contract: calling with x0 == 0 returns 0x1002 immediately.
 */

/* GICv3 system register encodings */
#define ICC_PMR_EL1     S3_0_C4_C6_0
#define ICC_IAR1_EL1    S3_0_C12_C12_0
#define ICC_EOIR1_EL1   S3_0_C12_C12_1
#define ICC_BPR1_EL1    S3_0_C12_C12_3
#define ICC_CTLR_EL1    S3_0_C12_C12_4
#define ICC_IGRPEN1_EL1 S3_0_C12_C12_7
#define ICC_DIR_EL1     S3_0_C12_C11_1
#define ICC_SRE_EL2     S3_4_C12_C9_5
#define ICH_HCR_EL2     S3_4_C12_C11_0
#define ICH_VMCR_EL2    S3_4_C12_C11_7
#define ICH_LR0_EL2     S3_4_C12_C12_0
#define ICH_LR1_EL2     S3_4_C12_C12_1
#define ICH_LR2_EL2     S3_4_C12_C12_2
#define ICH_LR3_EL2     S3_4_C12_C12_3

    .section .text.entry, "ax"
    .global _sp11_unixnu_entry
    .align 4
_sp11_unixnu_entry:
    /* Pre-flight check: x0 == 0 or bad magic -> return 0x1002 */
    cbz     x0, .Lbad_cfg
    ldr     x1, [x0, #0x00]
    movz    x2, #0x5053
    movk    x2, #0x3131, lsl #16
    movk    x2, #0x5855, lsl #32
    movk    x2, #0x3130, lsl #48
    cmp     x1, x2
    b.ne    .Lbad_cfg

    mrs     x1, CurrentEL
    ubfx    x1, x1, #2, #2
    cmp     x1, #2
    b.ne    .Lnot_el2

    /* Save Q1N1 callee-saved registers & SP into our PC-relative save frame */
    adr     x9, .Lsave_frame
    stp     x19, x20, [x9, #0x00]
    stp     x21, x22, [x9, #0x10]
    stp     x23, x24, [x9, #0x20]
    stp     x25, x26, [x9, #0x30]
    stp     x27, x28, [x9, #0x40]
    stp     x29, x30, [x9, #0x50]
    mov     x10, sp
    str     x10, [x9, #0x60]
    str     x0,  [x9, #0x68]       /* saved cfg pointer */

    mrs     x10, daif
    msr     daifset, #0xf
    isb
    str     x10, [x9, #0x70]

    /* Save EL2 / EL1 / GIC system registers */
    mrs     x10, vbar_el2
    mrs     x11, hcr_el2
    stp     x10, x11, [x9, #0x78]
    mrs     x10, cnthctl_el2
    mrs     x11, cntvoff_el2
    stp     x10, x11, [x9, #0x88]
    mrs     x10, cptr_el2
    mrs     x11, ICC_SRE_EL2
    stp     x10, x11, [x9, #0x98]
    mrs     x10, ICC_CTLR_EL1
    mrs     x11, ICC_PMR_EL1
    stp     x10, x11, [x9, #0xA8]
    mrs     x10, ICC_BPR1_EL1
    mrs     x11, ICC_IGRPEN1_EL1
    stp     x10, x11, [x9, #0xB8]
    mrs     x10, ICH_HCR_EL2
    mrs     x11, ICH_VMCR_EL2
    stp     x10, x11, [x9, #0xC8]
    mrs     x10, sctlr_el1
    mrs     x11, tcr_el1
    stp     x10, x11, [x9, #0xD8]
    mrs     x10, ttbr0_el1
    mrs     x11, ttbr1_el1
    stp     x10, x11, [x9, #0xE8]
    mrs     x10, mair_el1
    mrs     x11, vbar_el1
    stp     x10, x11, [x9, #0xF8]

    /* Keep cfg in x19 during setup; switch to dedicated 4 KiB EL2 stack */
    mov     x19, x0
    adr     x10, .Lel2_stack_top
    mov     sp, x10

    /* Clear output counters */
    str     xzr, [x19, #0x50]
    str     xzr, [x19, #0x68]
    str     xzr, [x19, #0x70]
    str     xzr, [x19, #0x78]
    str     xzr, [x19, #0xF0]

    /* Save GICD + GICD_ISENABLER[1..31] + boot-CPU GICR, then quiesce UEFI IRQs */
    ldr     x20, [x19, #0x38]      /* gicd_pa */
    ldr     x21, [x19, #0x40]      /* gicr_sgi_pa */
    sub     x22, x21, #0x10000     /* gicr_rd_pa */

    ldr     w10, [x20, #0x000]     /* GICD_CTLR */
    ldr     w11, [x21, #0x080]     /* IGROUPR0 */
    ldr     w12, [x21, #0x100]     /* ISENABLER0 */
    ldrb    w13, [x21, #0x41A]     /* IPRIORITYR[26] */
    ldrb    w14, [x21, #0x41B]     /* IPRIORITYR[27] */
    ldr     w15, [x21, #0xC04]     /* ICFGR1 */
    stp     x10, x11, [x9, #0x108]
    stp     x12, x13, [x9, #0x118]
    stp     x14, x15, [x9, #0x128]

    /* Save and disable all UEFI SPIs in GICD_ISENABLER[1..31] */
    add     x16, x9, #0x180
    mov     w17, #1
    mov     w18, #0xFFFFFFFF
.Lsave_spis:
    ldr     w8, [x20, #0x100]      /* dummy barrier */
    add     x8, x20, x17, lsl #2
    ldr     w10, [x8, #0x100]
    str     w10, [x16], #4
    str     w18, [x8, #0x180]      /* GICD_ICENABLER[i] = 0xFFFFFFFF */
    add     w17, w17, #1
    cmp     w17, #32
    b.lo    .Lsave_spis
    bl      .Lwait_rwp_d

    /* Disable all UEFI SGIs/PPIs (including PPI 27 until ArmCpu registers its handler!), enable ONLY PPI 26 watchdog */
    mov     w16, #0x04000000       /* bit 26 ONLY */
    mov     w17, #0xFFFFFFFF
    bic     w17, w17, w16
    str     w17, [x21, #0x180]     /* ICENABLER0: clear everything except PPI 26 */
    str     w17, [x21, #0x280]     /* ICPENDR0: clear any stale pending SGIs/PPIs */
    bl      .Lwait_rwp_rd

    ldr     w10, [x9, #0x108]      /* reload GICD_CTLR */
    orr     w17, w10, #0x10        /* ARE_NS */
    orr     w17, w17, #0x02        /* EnableGrp1NS */
    str     w17, [x20, #0x000]
    bl      .Lwait_rwp_d

    orr     w17, w11, w16
    str     w17, [x21, #0x080]     /* IGROUPR0 |= PPI 26 */
    mov     w17, #0x80
    strb    w17, [x21, #0x41A]     /* prio 26 = 0x80 */
    bic     w17, w15, #(0x3 << 20) /* level-triggered for PPI 26 */
    str     w17, [x21, #0xC04]
    str     w16, [x21, #0x100]     /* ISENABLER0 = PPI 26 ONLY */
    bl      .Lwait_rwp_rd

    /* Configure GICv3 physical + clean cold-boot virtual CPU interface (VENG1=0 until ArmCpu enables it!) */
    mov     x10, #0xF
    msr     ICC_SRE_EL2, x10
    isb
    mrs     x10, ICC_CTLR_EL1
    orr     x10, x10, #2           /* EOImode = 1 */
    msr     ICC_CTLR_EL1, x10
    mov     x10, #0xF0
    msr     ICC_PMR_EL1, x10
    msr     ICC_BPR1_EL1, xzr
    mov     x10, #1
    msr     ICC_IGRPEN1_EL1, x10
    msr     ICH_LR0_EL2, xzr
    msr     ICH_LR1_EL2, xzr
    msr     ICH_LR2_EL2, xzr
    msr     ICH_LR3_EL2, xzr
    msr     ICH_VMCR_EL2, xzr      /* VENG1=0, VPMR=0: clean reset state until ArmCpu::enableGic() */
    mov     x10, #1
    msr     ICH_HCR_EL2, x10
    isb

    /* Paint DarwinBoot-style 24x24 bright green square at bottom-right of GOP (if fb_base != 0) */
    ldr     x4, [x19, #0x28]       /* fb_base */
    cbz     x4, .Lskip_fb
    ldr     x0, [x19, #0x10]       /* boot_args_pa */
    ldr     x5, [x0, #0x38]        /* rowBytes */
    ldr     x6, [x0, #0x40]        /* width */
    ldr     x7, [x0, #0x48]        /* height */
    subs    x6, x6, #120
    b.lo    .Lskip_fb
    subs    x7, x7, #48
    b.lo    .Lskip_fb
    madd    x7, x7, x5, x4
    add     x7, x7, x6, lsl #2
    movz    w8, #0xFF00
    movk    w8, #0xFF00, lsl #16   /* BGRA 0xFF00FF00 */
    mov     x6, #24
.Lfb_row:
    mov     x10, #96
.Lfb_col:
    subs    x10, x10, #4
    str     w8, [x7, x10]
    b.ne    .Lfb_col
    add     x7, x7, x5
    subs    x6, x6, #1
    b.ne    .Lfb_row
    dsb     sy
.Lskip_fb:

    /* Clean uploaded guest head [window_base, window_base + window_head_size) to PoC */
    ldr     x4, [x19, #0x18]
    ldr     x5, [x19, #0x20]
    cbz     x5, .Lskip_clean
    add     x5, x4, x5
    bic     x4, x4, #63
.Lclean_loop:
    dc      civac, x4
    add     x4, x4, #64
    cmp     x4, x5
    b.lo    .Lclean_loop
    dsb     sy
.Lskip_clean:

    /* Configure EL2 hypervisor controls for native 4 KiB EL1 XNU */
    adr     x10, .Lel2_vectors
    msr     vbar_el2, x10
    /* HCR_EL2: RW(31) | IMO(4) | TWI(13) | TSC(19) | APK(40) | API(41) */
    movz    x10, #0x2010           /* bit 4 IMO | bit 13 TWI */
    movk    x10, #0x8008, lsl #16  /* bit 19 TSC | bit 31 RW */
    movk    x10, #0x0300, lsl #32  /* bit 40 APK | bit 41 API */
    msr     hcr_el2, x10
    mov     x10, #3
    msr     cnthctl_el2, x10
    msr     cntvoff_el2, xzr
    mov     x10, #0x33FF
    msr     cptr_el2, x10
    mrs     x10, midr_el1
    msr     vpidr_el2, x10
    mrs     x10, mpidr_el1
    msr     vmpidr_el2, x10

    /* Reset EL1 MMU/caches cleanly (DarwinBoot Entry.S contract) */
    movz    x10, #0x0800
    movk    x10, #0x30D0, lsl #16
    msr     sctlr_el1, x10
    msr     cntv_ctl_el0, xzr
    tlbi    vmalle1
    ic      ialluis
    dsb     sy
    isb

    /* Record start counter, save deadline_ticks, and arm EL2 physical timer (PPI 26) watchdog */
    mrs     x10, cntpct_el0
    str     x10, [x19, #0x58]
    ldr     x11, [x19, #0x30]      /* timeout_ticks */
    cbz     x11, .Lno_wdt
    add     x12, x10, x11
    str     x12, [x9, #0x138]      /* deadline_ticks */
    msr     cnthp_cval_el2, x12
    mov     x10, #1
    msr     cnthp_ctl_el2, x10
    b       .Lwdt_done
.Lno_wdt:
    str     xzr, [x9, #0x138]
.Lwdt_done:
    isb

    /* Enter XNU at EL1h (DAIF masked, x0 = boot_args_pa, ELR_EL2 = entry_pa) */
    ldr     x0, [x19, #0x10]
    ldr     x1, [x19, #0x08]
    msr     elr_el2, x1
    mov     x2, #0x3C5
    msr     spsr_el2, x2
    mov     x1, #0
    mov     x2, #0
    mov     x3, #0
    mov     x4, #0
    mov     x5, #0
    mov     x6, #0
    mov     x7, #0
    mov     x8, #0
    mov     x9, #0
    mov     x10, #0
    mov     x11, #0
    mov     x12, #0
    mov     x13, #0
    mov     x14, #0
    mov     x15, #0
    mov     x16, #0
    mov     x17, #0
    mov     x18, #0
    mov     x19, #0
    mov     x20, #0
    mov     x21, #0
    mov     x22, #0
    mov     x23, #0
    mov     x24, #0
    mov     x25, #0
    mov     x26, #0
    mov     x27, #0
    mov     x28, #0
    mov     x29, #0
    mov     x30, #0
    eret

.Lbad_cfg:
    mov     x0, #0x1002
    ret
.Lnot_el2:
    mov     x0, #0x1003
    ret

.Lwait_rwp_d:
    mov     w18, #0x100000
1:  ldr     w8, [x20, #0x000]
    tbz     w8, #31, 2f
    subs    w18, w18, #1
    b.ne    1b
2:  ret

.Lwait_rwp_rd:
    mov     w18, #0x100000
1:  ldr     w8, [x22, #0x000]
    tbz     w8, #31, 2f
    subs    w18, w18, #1
    b.ne    1b
2:  ret

/* =========================================================================
 * EL2 Vector Table (2 KiB aligned relative to entry)
 * ========================================================================= */
    .balign 2048
.Lel2_vectors:
    /* Current EL with SP0 */
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #4
    b       .Lel2_stop_guest

    /* Current EL with SPx */
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #4
    b       .Lel2_stop_guest

    /* Lower EL using AArch64 (EL1 XNU) */
    .balign 128
    b       .Llower64_sync
    .balign 128
    b       .Llower64_irq
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #4
    b       .Lel2_stop_guest

    /* Lower EL using AArch32 */
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #3
    b       .Lel2_stop_guest
    .balign 128
    mov     x0, #4
    b       .Lel2_stop_guest

/* ---- Lower EL64 Sync handler: handle WFI (TWI) + intercept PSCI SMC reset/off ---- */
.Llower64_sync:
    stp     x8,  x9,  [sp, #-16]!
    stp     x10, x11, [sp, #-16]!
    stp     x12, x13, [sp, #-16]!
    stp     x14, x15, [sp, #-16]!
    stp     x16, x17, [sp, #-16]!
    mrs     x8, esr_el2
    ubfx    x9, x8, #26, #6
    cmp     x9, #0x01              /* EC_WFI_WFE (HCR_EL2.TWI) */
    b.eq    .Lsync_wfi
    cmp     x9, #0x17              /* EC_SMC64 */
    b.ne    .Lsync_fatal

    adr     x9, .Lsave_frame
    ldr     x10, [x9, #0x138]      /* deadline_ticks */
    cbz     x10, 1f
    mrs     x11, cntpct_el0
    cmp     x11, x10
    b.hs    .Lsync_timeout
1:  ldr     x9, [x9, #0x68]        /* cfg */
    ldr     x10, [x9, #0x70]
    add     x10, x10, #1
    str     x10, [x9, #0x70]       /* smc_count++ */
    str     x0,  [x9, #0x78]       /* last_smc_x0 */

    /* Intercept PSCI SYSTEM_OFF (0x84000008), SYSTEM_RESET (0x84000009), SYSTEM_RESET2 */
    movz    x10, #0x0008
    movk    x10, #0x8400, lsl #16
    cmp     x0, x10
    b.eq    .Lsync_psci_stop
    movz    x10, #0x0009
    movk    x10, #0x8400, lsl #16
    cmp     x0, x10
    b.eq    .Lsync_psci_stop
    movz    x10, #0x0012
    movk    x10, #0x8400, lsl #16
    cmp     x0, x10
    b.eq    .Lsync_psci_stop
    movz    x10, #0x0012
    movk    x10, #0xC400, lsl #16
    cmp     x0, x10
    b.eq    .Lsync_psci_stop

    /* Refuse PSCI_CPU_ON unless cfg->flags bit 0 is set */
    movz    x10, #0x0003
    movk    x10, #0xC400, lsl #16
    cmp     x0, x10
    b.eq    .Lcheck_cpu_on
    movz    x10, #0x0003
    movk    x10, #0x8400, lsl #16
    cmp     x0, x10
    b.ne    .Lforward_smc

.Lcheck_cpu_on:
    ldr     x11, [x9, #0x48]
    tbnz    x11, #0, .Lforward_smc
    mov     x0, #-1                /* PSCI_NOT_SUPPORTED */
    b       .Lsmc_done

.Lforward_smc:
    smc     #0

.Lsmc_done:
    mrs     x10, elr_el2
    add     x10, x10, #4
    msr     elr_el2, x10
    ldp     x16, x17, [sp], #16
    ldp     x14, x15, [sp], #16
    ldp     x12, x13, [sp], #16
    ldp     x10, x11, [sp], #16
    ldp     x8,  x9,  [sp], #16
    eret

.Lsync_wfi:
    /* Re-arm PPI 26 in case ArmCpu::wakeRedistributor wrote GICR_ICENABLER0 = 0xFFFFFFFF */
    adr     x9, .Lsave_frame
    ldr     x10, [x9, #0x68]       /* cfg */
    ldr     x11, [x10, #0x40]      /* gicr_sgi_pa */
    mov     w12, #0x04000000       /* bit 26 */
    ldr     w13, [x11, #0x080]
    orr     w13, w13, w12
    str     w13, [x11, #0x080]     /* IGROUPR0 |= PPI 26 */
    mov     w13, #0x80
    strb    w13, [x11, #0x41A]     /* prio 26 = 0x80 */
    str     w12, [x11, #0x100]     /* ISENABLER0 = PPI 26 */
    dsb     sy

    /* Check watchdog deadline before sleeping */
    ldr     x10, [x9, #0x138]
    cbz     x10, 2f
    mrs     x11, cntpct_el0
    cmp     x11, x10
    b.hs    .Lsync_timeout
2:
    /* Advance past EL1 WFI and wait if no virtual LR is already pending */
    mrs     x10, elr_el2
    add     x10, x10, #4
    msr     elr_el2, x10
    mrs     x11, ICH_LR0_EL2
    tst     x11, #(3 << 62)
    b.ne    3f
    mrs     x11, ICH_LR1_EL2
    tst     x11, #(3 << 62)
    b.ne    3f
    wfi
    ldr     x10, [x9, #0x138]
    cbz     x10, 3f
    mrs     x11, cntpct_el0
    cmp     x11, x10
    b.hs    .Lsync_timeout
3:  ldp     x16, x17, [sp], #16
    ldp     x14, x15, [sp], #16
    ldp     x12, x13, [sp], #16
    ldp     x10, x11, [sp], #16
    ldp     x8,  x9,  [sp], #16
    eret

.Lsync_timeout:
    ldp     x16, x17, [sp], #16
    ldp     x14, x15, [sp], #16
    ldp     x12, x13, [sp], #16
    ldp     x10, x11, [sp], #16
    ldp     x8,  x9,  [sp], #16
    mov     x0, #1                 /* STOP_TIMEOUT_PPI26 */
    b       .Lel2_stop_guest

.Lsync_psci_stop:
    ldp     x16, x17, [sp], #16
    ldp     x14, x15, [sp], #16
    ldp     x12, x13, [sp], #16
    ldp     x10, x11, [sp], #16
    ldp     x8,  x9,  [sp], #16
    mov     x0, #2                 /* STOP_PSCI_RESET */
    b       .Lel2_stop_guest

.Lsync_fatal:
    ldp     x16, x17, [sp], #16
    ldp     x14, x15, [sp], #16
    ldp     x12, x13, [sp], #16
    ldp     x10, x11, [sp], #16
    ldp     x8,  x9,  [sp], #16
    mov     x0, #3                 /* STOP_EL2_SYNC */
    b       .Lel2_stop_guest

/* ---- Lower EL64 IRQ handler: PPI 26 -> watchdog return; others -> HW=1 ICH_LR ---- */
.Llower64_irq:
    stp     x0, x1, [sp, #-16]!
    stp     x2, x3, [sp, #-16]!
    mrs     x0, ICC_IAR1_EL1
    cmp     x0, #1020
    b.hs    .Lirq_done

    adr     x3, .Lsave_frame
    ldr     x1, [x3, #0x68]        /* cfg */
    ldr     x2, [x1, #0x68]
    add     x2, x2, #1
    str     x2, [x1, #0x68]        /* irq_count++ */
    str     x0, [x1, #0xF0]        /* last_intid */

    cmp     x0, #26                /* EL2 physical timer watchdog */
    b.eq    .Lirq_wdt_stop

    /* Re-arm PPI 26 watchdog in GICR0 (survives ArmCpu writing GICR_ICENABLER0 = 0xFFFFFFFF) */
    ldr     x2, [x1, #0x40]        /* gicr_sgi_pa */
    mov     w1, #0x04000000        /* bit 26 */
    str     w1, [x2, #0x100]       /* ISENABLER0 = PPI 26 */

    /* Check software deadline in case PPI 26 was briefly masked during ArmCpu init */
    ldr     x2, [x3, #0x138]
    cbz     x2, .Lirq_forward
    mrs     x1, cntpct_el0
    cmp     x1, x2
    b.lo    .Lirq_forward

.Lirq_wdt_stop:
    msr     ICC_EOIR1_EL1, x0
    msr     ICC_DIR_EL1, x0
    msr     cnthp_ctl_el2, xzr
    isb
    ldp     x2, x3, [sp], #16
    ldp     x0, x1, [sp], #16
    mov     x0, #1                 /* STOP_TIMEOUT_PPI26 */
    b       .Lel2_stop_guest

.Lirq_forward:
    msr     ICC_EOIR1_EL1, x0
    movz    x2, #0x7080, lsl #48   /* Pending|HW|Grp1|prio=0x80 */
    orr     x2, x2, x0
    orr     x2, x2, x0, lsl #32

    mrs     x3, ICH_LR0_EL2
    tst     x3, #(3 << 62)
    b.ne    1f
    msr     ICH_LR0_EL2, x2
    b       .Lirq_done
1:  mrs     x3, ICH_LR1_EL2
    tst     x3, #(3 << 62)
    b.ne    2f
    msr     ICH_LR1_EL2, x2
    b       .Lirq_done
2:  mrs     x3, ICH_LR2_EL2
    tst     x3, #(3 << 62)
    b.ne    3f
    msr     ICH_LR2_EL2, x2
    b       .Lirq_done
3:  mrs     x3, ICH_LR3_EL2
    tst     x3, #(3 << 62)
    b.ne    4f
    msr     ICH_LR3_EL2, x2
    b       .Lirq_done
4:  msr     ICC_DIR_EL1, x0

.Lirq_done:
    isb
    ldp     x2, x3, [sp], #16
    ldp     x0, x1, [sp], #16
    eret

/* =========================================================================
 * Clean return to Q1N1-CDC.EFI (x0 = stop_reason)
 * ========================================================================= */
.Lel2_stop_guest:
    msr     daifset, #0xf
    msr     cnthp_ctl_el2, xzr
    isb

    adr     x9, .Lsave_frame
    ldr     x19, [x9, #0x68]       /* cfg */
    str     x0, [x19, #0x50]       /* stop_reason */

    mrs     x10, cntpct_el0
    str     x10, [x19, #0x60]      /* ticks_end */
    mrs     x10, elr_el2
    mrs     x11, esr_el2
    stp     x10, x11, [x19, #0x80]
    mrs     x10, far_el2
    mrs     x11, spsr_el2
    stp     x10, x11, [x19, #0x90]
    mrs     x10, sctlr_el1
    mrs     x11, tcr_el1
    stp     x10, x11, [x19, #0xA0]
    mrs     x10, ttbr0_el1
    mrs     x11, ttbr1_el1
    stp     x10, x11, [x19, #0xB0]
    mrs     x10, elr_el1
    mrs     x11, esr_el1
    stp     x10, x11, [x19, #0xC0]
    mrs     x10, far_el1
    mrs     x11, vbar_el1
    stp     x10, x11, [x19, #0xD0]
    mrs     x10, sp_el1
    mrs     x11, cntv_ctl_el0
    stp     x10, x11, [x19, #0xE0]

    /* Deactivate any pending/active HW=1 LRs so physical GICv3 returns spotless */
    msr     ICH_HCR_EL2, xzr
    mrs     x10, ICH_LR0_EL2
    bl      .Ldrain_lr
    msr     ICH_LR0_EL2, xzr
    mrs     x10, ICH_LR1_EL2
    bl      .Ldrain_lr
    msr     ICH_LR1_EL2, xzr
    mrs     x10, ICH_LR2_EL2
    bl      .Ldrain_lr
    msr     ICH_LR2_EL2, xzr
    mrs     x10, ICH_LR3_EL2
    bl      .Ldrain_lr
    msr     ICH_LR3_EL2, xzr
    isb

    /* Restore GICv3 CPU interface, GICR, and GICD */
    ldr     x20, [x19, #0x38]
    ldr     x21, [x19, #0x40]
    sub     x22, x21, #0x10000

    ldp     x10, x11, [x9, #0xC8]
    msr     ICH_HCR_EL2, x10
    msr     ICH_VMCR_EL2, x11
    ldp     x10, x11, [x9, #0xB8]
    msr     ICC_BPR1_EL1, x10
    msr     ICC_IGRPEN1_EL1, x11
    ldp     x10, x11, [x9, #0xA8]
    msr     ICC_CTLR_EL1, x10
    msr     ICC_PMR_EL1, x11

    mov     w16, #0xFFFFFFFF
    str     w16, [x21, #0x180]     /* disable all SGIs/PPIs before restoring */
    bl      .Lwait_rwp_rd

    /* Restore saved UEFI SPIs in GICD_ISENABLER[1..31] */
    add     x16, x9, #0x180
    mov     w17, #1
    mov     w18, #0xFFFFFFFF
.Lrestore_spis:
    add     x8, x20, x17, lsl #2
    str     w18, [x8, #0x180]      /* clear any guest-enabled SPIs */
    ldr     w10, [x16], #4
    cbz     w10, 1f
    str     w10, [x8, #0x100]      /* restore UEFI SPIs */
1:  add     w17, w17, #1
    cmp     w17, #32
    b.lo    .Lrestore_spis
    bl      .Lwait_rwp_d

    ldp     x10, x11, [x9, #0x108] /* GICD_CTLR, IGROUPR0 */
    ldp     x12, x13, [x9, #0x118] /* ISENABLER0, iprio26 */
    ldp     x14, x15, [x9, #0x128] /* iprio27, ICFGR1 */
    str     w11, [x21, #0x080]
    strb    w13, [x21, #0x41A]
    strb    w14, [x21, #0x41B]
    str     w15, [x21, #0xC04]
    str     w10, [x20, #0x000]
    bl      .Lwait_rwp_d
    str     w12, [x21, #0x100]
    bl      .Lwait_rwp_rd

    /* Restore EL1 and EL2 system registers */
    ldp     x10, x11, [x9, #0xF8]
    msr     mair_el1, x10
    msr     vbar_el1, x11
    ldp     x10, x11, [x9, #0xE8]
    msr     ttbr0_el1, x10
    msr     ttbr1_el1, x11
    ldp     x10, x11, [x9, #0xD8]
    msr     sctlr_el1, x10
    msr     tcr_el1, x11
    ldp     x10, x11, [x9, #0x98]
    msr     cptr_el2, x10
    msr     ICC_SRE_EL2, x11
    ldp     x10, x11, [x9, #0x88]
    msr     cnthctl_el2, x10
    msr     cntvoff_el2, x11
    ldp     x10, x11, [x9, #0x78]
    msr     vbar_el2, x10
    msr     hcr_el2, x11
    dsb     sy
    isb

    /* Clean cfg (256 bytes) to PoC for Q1N1 host readback */
    mov     x10, x19
    dc      cvac, x10
    add     x10, x10, #64
    dc      cvac, x10
    add     x10, x10, #64
    dc      cvac, x10
    add     x10, x10, #64
    dc      cvac, x10
    dsb     sy

    ldr     x10, [x9, #0x70]
    msr     daif, x10
    isb

    /* Restore Q1N1 stack and callee-saved registers, return 0 */
    ldr     x10, [x9, #0x60]
    mov     sp, x10
    ldp     x19, x20, [x9, #0x00]
    ldp     x21, x22, [x9, #0x10]
    ldp     x23, x24, [x9, #0x20]
    ldp     x25, x26, [x9, #0x30]
    ldp     x27, x28, [x9, #0x40]
    ldp     x29, x30, [x9, #0x50]
    mov     x0, #0
    ret

.Ldrain_lr:
    tst     x10, #(3 << 62)        /* State != Invalid? */
    b.eq    1f
    tbz     x10, #61, 1f           /* HW == 1? */
    ubfx    x11, x10, #32, #10     /* pINTID */
    msr     ICC_DIR_EL1, x11
1:  ret

    .balign 64
.Lsave_frame:
    .space 0x240
    .balign 16
.Lel2_stack:
    .space 0x1000
.Lel2_stack_top:
