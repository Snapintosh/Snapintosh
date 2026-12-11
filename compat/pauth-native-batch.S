// SPDX-License-Identifier: MIT
.arch_extension pauth
.text
.balign 4
.globl pauth_native_batch_user
pauth_native_batch_user:
    stp x29,x30,[sp,#-96]!
    stp x19,x20,[sp,#16]
    stp x21,x22,[sp,#32]
    stp x23,x24,[sp,#48]
    stp x25,x26,[sp,#64]
    stp x27,x28,[sp,#80]
    mov x19,x0
    mov x20,x1
    mov w0,#1
    cbz x19,.Lbatch_return
    cbz x20,.Lbatch_return
    stp xzr,xzr,[x20]
    ldr x2,[x19]                    // entries
    ldr x3,[x19,#8]                 // count
    ldr x4,[x19,#16]                // output
    cmp x3,#1
    b.lo .Lbatch_return
    cmp x3,#64
    b.hi .Lbatch_return
    cbz x2,.Lbatch_return
    cbz x4,.Lbatch_return
    mrs x9,CurrentEL
    cmp x9,#8
    b.ne .Lbatch_return
    mrs x9,hcr_el2
    tbnz x9,#34,.Lbatch_return
    mrs x22,sctlr_el2
    tbz x22,#0,.Lbatch_return
    mrs x23,tcr_el2
    ubfx x9,x23,#14,#2
    cbnz x9,.Lbatch_return
    and x9,x23,#63
    cmp x9,#17
    b.lo .Lbatch_return
    cmp x9,#24
    b.hi .Lbatch_return
    mrs x9,id_aa64isar1_el1
    ubfx x10,x9,#4,#8
    mrs x9,id_aa64isar2_el1
    ubfx x9,x9,#12,#4
    orr x9,x9,x10
    cbz x9,.Lbatch_return
    ldr x14,[x19,#56]               // tbi
    ldr x15,[x19,#64]               // tbid
    cmp x14,#1
    b.hi .Lbatch_return
    cmp x15,#1
    b.hi .Lbatch_return

    mov x28,xzr                     // signed_count
    mov x11,x23
    mov x12,#17
    bfi x11,x12,#0,#6
    bfi x11,x14,#20,#1
    bfi x11,x15,#29,#1
    mrs x21,daif
    msr daifset,#15
    dsb sy
    msr tcr_el2,x11
    isb
    tlbi alle2
    dsb sy
    isb
    mov x11,#0x2000
    movk x11,#0xc800,lsl #16
    orr x11,x22,x11
    msr sctlr_el2,x11
    isb

    mrs x24,s3_0_c2_c1_0
    mrs x25,s3_0_c2_c1_1
    mrs x26,s3_0_c2_c2_0
    mrs x27,s3_0_c2_c2_1
    ldp x11,x12,[x19,#24]
    msr s3_0_c2_c1_0,x11
    msr s3_0_c2_c1_1,x12
    ldp x11,x12,[x19,#40]
    msr s3_0_c2_c2_0,x11
    msr s3_0_c2_c2_1,x12
    isb

.Lbatch_loop:
    ldp x8,x9,[x2]
    ldr w10,[x2,#16]
    mov x11,x8
    cbz x14,.Lbatch_plain
    cmp w10,#2
    b.eq .Lbatch_tagged
    cbz x15,.Lbatch_tagged
.Lbatch_plain:
    lsr x13,x11,#47
    b .Lbatch_upper
.Lbatch_tagged:
    ubfx x13,x11,#47,#9
.Lbatch_upper:
    cbnz x13,.Lbatch_failed
    cbz w10,.Lbatch_ia
    cmp w10,#2
    b.ne .Lbatch_failed
    pacda x8,x9
    mov x12,x8
    autda x12,x9
    b .Lbatch_verified
.Lbatch_ia:
    pacia x8,x9
    mov x12,x8
    autia x12,x9
.Lbatch_verified:
    cmp x12,x11
    b.ne .Lbatch_failed
    str x8,[x4]
    add x28,x28,#1
    add x2,x2,#24
    add x4,x4,#8
    subs x3,x3,#1
    b.ne .Lbatch_loop

.Lbatch_restore:
    msr s3_0_c2_c1_0,x24
    msr s3_0_c2_c1_1,x25
    msr s3_0_c2_c2_0,x26
    msr s3_0_c2_c2_1,x27
    isb
    dsb sy
    msr tcr_el2,x23
    isb
    tlbi alle2
    dsb sy
    isb
    msr sctlr_el2,x22
    isb
    mov x12,#0
    mrs x9,s3_0_c2_c1_0
    cmp x9,x24
    cset x10,eq
    mrs x9,s3_0_c2_c1_1
    cmp x9,x25
    cset x11,eq
    bfi x12,x10,#0,#1
    bfi x12,x11,#1,#1
    mrs x9,s3_0_c2_c2_0
    cmp x9,x26
    cset x10,eq
    bfi x12,x10,#2,#1
    mrs x9,s3_0_c2_c2_1
    cmp x9,x27
    cset x10,eq
    bfi x12,x10,#3,#1
    mrs x9,tcr_el2
    cmp x9,x23
    cset x10,eq
    bfi x12,x10,#4,#1
    mrs x9,sctlr_el2
    cmp x9,x22
    cset x10,eq
    bfi x12,x10,#5,#1
    msr daif,x21
    mrs x9,daif
    cmp x9,x21
    cset x10,eq
    bfi x12,x10,#6,#1
    str x12,[x20]
    str x28,[x20,#8]
    cmp x12,#0x7f
    cset w0,ne
    ldr x9,[x19,#8]
    cmp x28,x9
    cset w1,ne
    orr w0,w0,w1
    b .Lbatch_return

.Lbatch_failed:
    b .Lbatch_restore

.Lbatch_return:
    ldp x19,x20,[sp,#16]
    ldp x21,x22,[sp,#32]
    ldp x23,x24,[sp,#48]
    ldp x25,x26,[sp,#64]
    ldp x27,x28,[sp,#80]
    ldp x29,x30,[sp],#96
    ret
