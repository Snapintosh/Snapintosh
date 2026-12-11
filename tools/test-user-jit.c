/* SPDX-License-Identifier: MIT */
/* Host unit tests for opt-in SNAP_USER_JIT (SPRR class 5 / MAP_JIT,
 * SPTM type 16 XNU_USER_JIT, 4-variant native selection & hardware walk).
 *
 * Build & run:
 *   cc -O2 -Wall -Wextra -Werror -fsanitize=address,undefined \
 *      -DSNAP_USER_JIT=1 -DSNAP_USER_HW_WALK=1 -Icompat -Ishadow \
 *      tools/test-user-jit.c compat/sptm.c compat/sptm-user.c \
 *      compat/sptm-refs.c compat/sptm-root.c compat/sptm-unmap.c \
 *      compat/sptm-update.c compat/sptm-papt.c shadow/mmu.c shadow/shadow.c \
 *      -o /tmp/test-user-jit && /tmp/test-user-jit
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if !SNAP_USER_JIT || !SNAP_USER_HW_WALK
#error "build with -DSNAP_USER_JIT=1 -DSNAP_USER_HW_WALK=1"
#endif

static uint64_t g_last_ttbr0;
#define NATIVE_WRITE_TTBR0(v) do { g_last_ttbr0 = (v); } while (0)
#define NATIVE_WRITE_TTBR1(v) do { (void)(v); } while (0)

#include "sprr.h"
#include "native-select.h"
#include "sptm.h"
#include "sptm-user.h"
#include "user-hw-walk.h"

static unsigned g_checks, g_fails;
#define EXPECT(cond) do { \
    g_checks++; \
    if (!(cond)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
        g_fails++; \
    } \
} while (0)

static int accept_change(void *ctx, uint64_t v) { *(uint64_t *)ctx = v; return 1; }
static int reject_change(void *ctx, uint64_t v) { (void)ctx; (void)v; return 0; }

static void test_sprr_jit(void)
{
    struct sprr_state s = {0};
    uint64_t regs[31] = {0}, changed = 0;

    /* Root with neither TPRO nor JIT: must reject JIT write (0x2010002030300000). */
    sprr_root_reset(&s, 0);
    EXPECT(sprr_fixed_state_valid(&s));
    regs[0] = SPRR_UPERM_INITIAL | SPRR_UPERM_JIT_WRITE;
    EXPECT(regs[0] == UINT64_C(0x2010002030300000));
    EXPECT(sprr_user_write(&s, 0xd51ef1a0u, regs, accept_change, &changed) == SPRR_WRITE_UNIMPLEMENTED);
    EXPECT(s.uperm == SPRR_UPERM_INITIAL);

    /* Root with UMPRR11 (JIT) only: accept JIT toggle, reject TPRO toggle. */
    sprr_root_reset(&s, SPTM_MAC_ROOT_FLAG_UMPRR11);
    EXPECT(s.umprr == 0x800u);
    regs[2] = SPRR_UPERM_INITIAL | SPRR_UPERM_JIT_WRITE;
    EXPECT(sprr_user_write(&s, 0xd51ef1a2u, regs, accept_change, &changed) == SPRR_OK);
    EXPECT(s.uperm == regs[2] && changed == regs[2]);
    EXPECT(sprr_fixed_state_valid(&s));

    /* TPRO bit must still be rejected on a JIT-only root. */
    regs[2] = SPRR_UPERM_INITIAL | SPRR_UPERM_TPRO_WRITE;
    EXPECT(sprr_user_write(&s, 0xd51ef1a2u, regs, accept_change, &changed) == SPRR_WRITE_UNIMPLEMENTED);

    /* Unmodeled bit must be rejected (both setting bit 22 and clearing bit 20). */
    regs[2] = SPRR_UPERM_INITIAL | (UINT64_C(1) << 22);
    EXPECT(sprr_user_write(&s, 0xd51ef1a2u, regs, accept_change, &changed) == SPRR_WRITE_UNIMPLEMENTED);
    regs[2] = SPRR_UPERM_INITIAL ^ (UINT64_C(1) << 20);
    EXPECT(sprr_user_write(&s, 0xd51ef1a2u, regs, accept_change, &changed) == SPRR_WRITE_UNIMPLEMENTED);

    /* Return to RX (initial). */
    regs[2] = SPRR_UPERM_INITIAL;
    EXPECT(sprr_user_write(&s, 0xd51ef1a2u, regs, accept_change, &changed) == SPRR_OK);
    EXPECT(s.uperm == SPRR_UPERM_INITIAL);

    /* Failed view update must leave s.uperm unchanged. */
    regs[0] = SPRR_UPERM_INITIAL | SPRR_UPERM_JIT_WRITE;
    EXPECT(sprr_user_write(&s, 0xd51ef1a0u, regs, reject_change, &changed) == SPRR_VIEW_FAILED);
    EXPECT(s.uperm == SPRR_UPERM_INITIAL);

    /* Combined TPRO + JIT root: all 4 combinations accepted. */
    sprr_root_reset(&s, SPTM_MAC_ROOT_FLAG_UMPRR18 | SPTM_MAC_ROOT_FLAG_UMPRR11);
    EXPECT(s.umprr == 0x40800u);
    for (unsigned m = 0; m < 4; m++) {
        regs[0] = SPRR_UPERM_INITIAL |
                  ((m & 1) ? SPRR_UPERM_TPRO_WRITE : 0) |
                  ((m & 2) ? SPRR_UPERM_JIT_WRITE : 0);
        EXPECT(sprr_user_write(&s, 0xd51ef1a0u, regs, accept_change, &changed) == SPRR_OK);
        EXPECT(s.uperm == regs[0] && sprr_fixed_state_valid(&s));
    }
}

static void test_native_select_jit(void)
{
    struct native_cpu n = {0};
    uint64_t ttbr0[4][2];
    for (unsigned w = 0; w < 4; w++)
        for (unsigned k = 0; k < 2; k++)
            ttbr0[w][k] = (UINT64_C(0x100000) + 0x1000UL * (w * 2 + k)) | ((uint64_t)(0x400 + w) << 48);

    /* Install in EL1: even though PPERM_INITIAL has bit 21 = 1 (0xa RO),
     * EL1 must select w=0 (NEVER jit_w=1!). */
    EXPECT((SPRR_PPERM_INITIAL & SPRR_UPERM_JIT_WRITE) != 0);
    EXPECT(native_variant_w(SPRR_UPERM_INITIAL, SPRR_PPERM_INITIAL, 0) == 0);
    EXPECT(native_variant_w(SPRR_UPERM_INITIAL | SPRR_UPERM_JIT_WRITE, SPRR_PPERM_INITIAL, 0) == 0);
    EXPECT(native_variant_w(SPRR_UPERM_INITIAL | SPRR_UPERM_JIT_WRITE, SPRR_PPERM_INITIAL, 1) == 2);
    EXPECT(native_variant_w(SPRR_UPERM_INITIAL | SPRR_UPERM_TPRO_WRITE | SPRR_UPERM_JIT_WRITE,
                            SPRR_PPERM_INITIAL, 1) == 3);

    uint64_t t = native_install(&n, ttbr0, 0, SPRR_UPERM_INITIAL, SPRR_PPERM_INITIAL, 0);
    EXPECT(t == ttbr0[0][0] && n.w == 0);

    /* Enter EL0, flip JIT write on -> ttbr0[2][0], flip TPRO on -> ttbr0[3][0]. */
    EXPECT(native_select(&n, 1) && n.w == 0);
    EXPECT(native_set_uperm(&n, SPRR_UPERM_INITIAL | SPRR_UPERM_JIT_WRITE, 1));
    EXPECT(n.w == 2 && g_last_ttbr0 == ttbr0[2][0]);
    EXPECT(native_set_uperm(&n, SPRR_UPERM_INITIAL | SPRR_UPERM_JIT_WRITE | SPRR_UPERM_TPRO_WRITE, 1));
    EXPECT(n.w == 3 && g_last_ttbr0 == ttbr0[3][0]);

    /* Return to EL1: jit_w must immediately drop to 0 (tpro_w follows PPERM=0 -> w=0). */
    EXPECT(native_select(&n, 0));
    EXPECT(n.w == 0 && g_last_ttbr0 == ttbr0[0][0]);
}

/* Minimal RAM backing for hw_walk tests. */
#define MOCK_PAGES 256
static uint8_t g_ram[MOCK_PAGES * 4096];
static uint8_t g_used[MOCK_PAGES];
static uint64_t g_tlbi_calls;

static int mock_read(void *ctx, uint64_t pa, uint64_t *out)
{
    (void)ctx;
    if ((pa & 7) || pa < 0x100000 || pa + 8 > 0x100000 + sizeof(g_ram)) return -1;
    memcpy(out, g_ram + (pa - 0x100000), 8);
    return 0;
}
static int mock_write(void *ctx, uint64_t pa, uint64_t v)
{
    (void)ctx;
    if ((pa & 7) || pa < 0x100000 || pa + 8 > 0x100000 + sizeof(g_ram)) return -1;
    memcpy(g_ram + (pa - 0x100000), &v, 8);
    return 0;
}
static uint64_t mock_alloc(void *ctx)
{
    (void)ctx;
    for (unsigned i = 16; i < MOCK_PAGES; i++) {
        if (!g_used[i]) {
            g_used[i] = 1;
            memset(g_ram + i * 4096, 0, 4096);
            return 0x100000 + i * 4096UL;
        }
    }
    return 0;
}
static void mock_release(void *ctx, uint64_t pa)
{
    (void)ctx;
    unsigned i = (unsigned)((pa - 0x100000) / 4096);
    EXPECT(i >= 16 && i < MOCK_PAGES && g_used[i]);
    g_used[i] = 0;
}
static int mock_type(void *ctx, uint64_t table) { (void)ctx; (void)table; return SPTM_MAC_PAGE_TABLE; }
static void mock_tlbi(void *ctx, uint64_t va, uint64_t sz) { (void)ctx; (void)va; (void)sz; g_tlbi_calls++; }

static void test_hw_walk_jit(void)
{
    memset(g_ram, 0, sizeof(g_ram));
    memset(g_used, 0, sizeof(g_used));
    struct hw_walk_state *st = calloc(1, sizeof(*st));
    EXPECT(st != NULL);
    struct hw_walk_ops ops = {mock_read, mock_write, mock_alloc, mock_release, mock_type, 0};
    struct hw_walk_tlb tlb = {mock_tlbi, 0};

    /* Guest 4K root at 0x100000 (16K aligned), L1=0x104000, L2=0x105000, L3=0x106000. */
    uint64_t l0 = 0x100000, l1 = 0x104000, l2 = 0x105000, l3 = 0x106000;
    mock_write(0, l0 + 0, l1 | 3);
    mock_write(0, l1 + 0, l2 | 3);
    mock_write(0, l2 + 0, l3 | 3);

    /* Attach root with UMPRR18 | UMPRR11. */
    struct hw_walk_root *r = hw_walk_attach(st, &ops, l0, 7,
        SPTM_MAC_ROOT_FLAG_UMPRR18 | SPTM_MAC_ROOT_FLAG_UMPRR11);
    EXPECT(r != NULL && r->count == 1);
    EXPECT(hw_walk_asid(r, 0) == HW_WALK_ASID_BASE + 0);
    EXPECT(hw_walk_asid(r, 3) == HW_WALK_ASID_BASE + 3);

    /* Map class 9 (TPRO) at VA 0x0 and class 5 (MAP_JIT) at VA 0x1000. */
    uint64_t pte_tpro = 0x200000000UL | 0x0020000000000f83UL; /* class 9 */
    uint64_t pte_jit  = 0x200004000UL | 0x0020000000000f43UL; /* class 5 */
    EXPECT(sprr_pte_class(pte_tpro) == 9);
    EXPECT(sprr_pte_class(pte_jit) == 5);
    EXPECT(sprr_dynamic_user_class(pte_jit));
    EXPECT(!hw_walk_fine_prepare_leaf(r, 12, pte_jit)); /* must decline to token path */

    EXPECT(hw_walk_before_tpro(&ops, r, 0x0, 4096, &tlb, &st->stats));
    mock_write(0, l3 + 0, pte_tpro);
    EXPECT(hw_walk_after_add(&ops, r, 0x0, 4096, &st->stats));

    EXPECT(hw_walk_before_tpro(&ops, r, 0x1000, 4096, &tlb, &st->stats));
    mock_write(0, l3 + 8, pte_jit);
    EXPECT(hw_walk_after_add(&ops, r, 0x1000, 4096, &st->stats));

    unsigned tables = 0;
    EXPECT(hw_walk_verify(&ops, r, 1, &tables));

    /* Verify strict W^X on class 5 AND orthogonal TPRO on class 9 across all 4 variants! */
    int l3_idx = hw_walk_copied(r, l3);
    EXPECT(l3_idx >= 0);
    for (unsigned w = 0; w < 4; w++) {
        uint64_t d_tpro = 0, d_jit = 0;
        EXPECT(mock_read(0, r->t[l3_idx].copy[w] + 0, &d_tpro) == 0);
        EXPECT(mock_read(0, r->t[l3_idx].copy[w] + 8, &d_jit) == 0);
        /* TPRO: always PXN|UXN, AP=0b01 when w&1 else 0b11. */
        EXPECT((d_tpro & (PT_PXN | PT_UXN)) == (PT_PXN | PT_UXN));
        EXPECT(((d_tpro >> 6) & 3) == ((w & 1) ? 1u : 3u));
        /* MAP_JIT: strict W^X! w&2 -> RW+NX (AP=0b01, PXN=1, UXN=1); else -> RX (AP=0b11, PXN=1, UXN=0). */
        if (w & 2) {
            EXPECT((d_jit & (PT_PXN | PT_UXN)) == (PT_PXN | PT_UXN));
            EXPECT(((d_jit >> 6) & 3) == 1u);
        } else {
            EXPECT((d_jit & (PT_PXN | PT_UXN)) == PT_PXN);
            EXPECT(((d_jit >> 6) & 3) == 3u);
        }
    }

    /* Faulty case: root WITHOUT UMPRR11 containing a class 5 leaf must be refused! */
    struct hw_walk_root *bad = hw_walk_attach(st, &ops, l0 + 0x4000, 8, SPTM_MAC_ROOT_FLAG_UMPRR18);
    (void)bad;
    uint64_t l0_bad = 0x108000;
    mock_write(0, l0_bad + 0, l1 | 3);
    EXPECT(hw_walk_attach(st, &ops, l0_bad, 9, SPTM_MAC_ROOT_FLAG_UMPRR18) == NULL);

    /* Unlink L2 entry -> must prune and release all 4 copies cleanly. */
    mock_write(0, l2 + 0, 0);
    EXPECT(hw_walk_after_unlink(&ops, r, 0, 4096 * 512, &tlb, &st->stats));
    EXPECT(r->count == 3);
    hw_walk_detach(st, &ops, r);
    for (unsigned i = 16; i < MOCK_PAGES; i++) EXPECT(!g_used[i]);
    free(st);
}

static void test_sptm_jit_policy(void)
{
    struct sptm_user_geometry g = {0};
    EXPECT(sptm_mac_user_geometry(1, SPTM_MAC_ROOT_FLAG_UMPRR11, &g));
    EXPECT(sptm_mac_retype_supported(SPTM_MAC_DEFAULT, SPTM_MAC_USER_JIT));
    EXPECT(sptm_mac_retype_supported(SPTM_MAC_USER_JIT, SPTM_MAC_DEFAULT));
    EXPECT(!sptm_mac_retype_supported(SPTM_MAC_USER_JIT, SPTM_MAC_USER_TPRO));

    uint64_t pte_jit = 0x200000000UL | 0x0020000000000f43UL; /* class 5 */
    uint64_t pte_ro  = 0x200000000UL | 0x0060000000000fc3UL; /* class 15 */
    uint64_t pte_rw  = 0x200000000UL | 0x0060000000000f43UL; /* class 7 (forbidden on type 16) */
    EXPECT(sptm_mac_user_leaf_policy(SPTM_MAC_ROOT_FLAG_UMPRR11, SPTM_MAC_PAGE_TABLE,
                                     SPTM_MAC_USER_JIT, 0x10000, pte_jit, &g) == SPTM_OK);
    EXPECT(sptm_mac_user_leaf_policy(0, SPTM_MAC_PAGE_TABLE,
                                     SPTM_MAC_USER_JIT, 0x10000, pte_jit, &g) == SPTM_UNSUPPORTED_OPTIONS);
    EXPECT(sptm_mac_user_leaf_policy(SPTM_MAC_ROOT_FLAG_UMPRR11, SPTM_MAC_PAGE_TABLE,
                                     SPTM_MAC_USER_JIT, 0x10000, pte_ro, &g) == SPTM_OK);
    EXPECT(sptm_mac_user_leaf_policy(SPTM_MAC_ROOT_FLAG_UMPRR11, SPTM_MAC_PAGE_TABLE,
                                     SPTM_MAC_USER_JIT, 0x10000, pte_rw, &g) == SPTM_UNSUPPORTED_OPTIONS);
}

int main(void)
{
    test_sprr_jit();
    test_native_select_jit();
    test_hw_walk_jit();
    test_sptm_jit_policy();
    printf("SNAP_USER_JIT host tests: %u checks, %u failures\n", g_checks, g_fails);
    return g_fails ? 1 : 0;
}
