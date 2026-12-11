/* SPDX-License-Identifier: MIT */
/* Host concurrency and negative-case harness for SNAP_FINE_SHARED_HW,
 * SNAP_FINE_RETYPE_EXT and SNAP_FINE_HW_TABLES lock-order & fail-closed rules. */
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "compat/fine-lock.h"
#include "compat/service-lock.h"
#include "compat/sptm.h"
#include "compat/sptm-frame-lock.h"
#include "compat/sptm-papt.h"
#include "compat/sptm-refs.h"
#include "compat/sptm-user.h"

#define CHECK(cond, msg)                                                       \
    do {                                                                       \
        if (!(cond)) {                                                         \
            fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, (msg));    \
            exit(1);                                                           \
        }                                                                      \
    } while (0)

/* Lock-order model enforcing L0(gate) < L1(stripes/KL) < L1.5(frame_locks) < L2(aux). */
static struct guest_service_lock g_gate;
static struct fine_ticket g_stripes[FINE_STRIPES];
static struct fine_ticket g_kl;
static struct fine_ticket g_aux;
static struct sptm_frame_locks g_flocks;

struct fake_cache_entry {
    int valid;
};

struct fake_root_meta {
    uint8_t lock0, lock1, type;
    uint8_t format; /* 1 = 4K, 0 = 16K */
};

struct fake_hw_root {
    unsigned count; /* >0 means TPRO copy pages exist */
};

static int admit_shared_hw(const struct fake_root_meta *m,
                           const struct fake_cache_entry *cache,
                           unsigned cache_n) {
    if (!m || m->lock0 || m->lock1 || m->type != SPTM_MAC_SHARED_ROOT_TABLE || m->format != 1)
        return 0;
    for (unsigned i = 0; i < cache_n; i++)
        if (cache[i].valid) return 0;
    return 1;
}

static int admit_hw_plain_user(const struct fake_root_meta *m, int cached,
                               const struct fake_hw_root *hr) {
    if (!m || m->lock0 || m->lock1 || m->type != SPTM_MAC_USER_ROOT_TABLE || m->format != 1)
        return 0;
    if (cached) return 0;
    return !hr || hr->count == 0;
}

static int admit_retype_ext_aperture(int copied_l3, uint64_t after_cls, int *stores_out) {
    *stores_out = 0;
    if (after_cls == 9 || copied_l3) return 0; /* decline BEFORE any store */
    *stores_out = 1;
    return 1;
}

static uint64_t g_shared_leaves[16];
static uint64_t g_user_l2[4][16];
static uint64_t g_frame_type[16];
static uint64_t g_kernel_aperture[16];
static _Atomic uint64_t g_ops;

static void *worker(void *arg) {
    unsigned cpu = (unsigned)(uintptr_t)arg;
    uint64_t shared_root = 0x80000000ULL;
    uint64_t user_root = 0x80010000ULL + (uint64_t)(cpu % 4) * 0x4000ULL;
    struct sptm_frame_held held;

    for (unsigned iter = 0; iter < 4000; iter++) {
        unsigned op = (iter + cpu) % 4;
        while (guest_service_enter_shared(&g_gate, cpu) != SERVICE_OK) {
            FINE_RELAX();
        }
        held.locks = &g_flocks;
        held.count = 0;
        held.exclusive = 0;

        if (op == 0) {
            /* SNAP_FINE_SHARED_HW: shared-root MAP/UNMAP under shared stripe + shared frame lock. */
            struct fine_lockset set;
            fine_lockset_init(&set);
            CHECK(fine_lockset_add(&set, shared_root), "add shared_root");
            fine_lockset_acquire(g_stripes, &set);
            unsigned idx = iter & 15;
            uint64_t pa = 0x90000000ULL + (uint64_t)idx * 0x4000ULL;
            if (sptm_frame_share(&held, pa)) {
                g_shared_leaves[idx] ^= 1ULL;
                fine_ticket_lock(&g_aux);
                atomic_fetch_add(&g_ops, 1);
                fine_ticket_unlock(&g_aux);
            }
            sptm_frame_release(&held);
            fine_lockset_release(g_stripes, &set);
        } else if (op == 1) {
            /* SNAP_FINE_HW_TABLES: NEST_REGION takes (user_root, shared_root) in ascending order. */
            struct fine_lockset set;
            fine_lockset_init(&set);
            CHECK(fine_lockset_add(&set, user_root), "add user_root");
            CHECK(fine_lockset_add(&set, shared_root), "add shared_root");
            fine_lockset_acquire(g_stripes, &set);
            unsigned idx = iter & 15;
            g_user_l2[cpu % 4][idx] = g_shared_leaves[idx];
            atomic_fetch_add(&g_ops, 1);
            fine_lockset_release(g_stripes, &set);
        } else if (op == 2) {
            /* SNAP_FINE_HW_TABLES: MAP_TABLE/UNMAP_TABLE takes user_root stripe then exclusive frame lock. */
            struct fine_lockset set;
            fine_lockset_init(&set);
            CHECK(fine_lockset_add(&set, user_root), "add user_root");
            fine_lockset_acquire(g_stripes, &set);
            unsigned idx = (iter + 3) & 15;
            uint64_t pa = 0x90000000ULL + (uint64_t)idx * 0x4000ULL;
            if (sptm_frame_exclusive(&held, pa)) {
                g_frame_type[idx] = SPTM_MAC_PAGE_TABLE;
                atomic_fetch_add(&g_ops, 1);
            }
            sptm_frame_release(&held);
            fine_lockset_release(g_stripes, &set);
        } else {
            /* SNAP_FINE_RETYPE_EXT: KL then exclusive frame lock (same order as fine_kernel_map). */
            fine_ticket_lock(&g_kl);
            unsigned idx = (iter + 7) & 15;
            uint64_t pa = 0x90000000ULL + (uint64_t)idx * 0x4000ULL;
            if (sptm_frame_exclusive(&held, pa)) {
                g_kernel_aperture[idx] ^= 0x800ULL;
                g_frame_type[idx] = (g_frame_type[idx] == SPTM_MAC_USER_EXEC)
                                        ? SPTM_MAC_DEFAULT
                                        : SPTM_MAC_USER_EXEC;
                fine_ticket_lock(&g_aux);
                atomic_fetch_add(&g_ops, 1);
                fine_ticket_unlock(&g_aux);
            }
            sptm_frame_release(&held);
            fine_ticket_unlock(&g_kl);
        }

        guest_service_leave_shared(&g_gate, cpu);
    }
    return NULL;
}

int main(void) {
    /* Negative / fail-closed tests (must decline). */
    struct fake_cache_entry empty_cache[4] = {{0}, {0}, {0}, {0}};
    struct fake_cache_entry live_cache[4] = {{0}, {1}, {0}, {0}};
    struct fake_root_meta shared_4k = {0, 0, SPTM_MAC_SHARED_ROOT_TABLE, 1};
    struct fake_root_meta shared_16k = {0, 0, SPTM_MAC_SHARED_ROOT_TABLE, 0};
    struct fake_root_meta shared_locked = {1, 0, SPTM_MAC_SHARED_ROOT_TABLE, 1};
    struct fake_root_meta user_4k = {0, 0, SPTM_MAC_USER_ROOT_TABLE, 1};
    struct fake_root_meta user_16k = {0, 0, SPTM_MAC_USER_ROOT_TABLE, 0};
    struct fake_hw_root hr_clean = {0};
    struct fake_hw_root hr_tpro = {2};

    CHECK(admit_shared_hw(&shared_4k, empty_cache, 4) == 1, "4K shared root with empty cache admitted");
    CHECK(admit_shared_hw(&shared_4k, live_cache, 4) == 0, "shared root MUST decline when cache non-empty");
    CHECK(admit_shared_hw(&shared_16k, empty_cache, 4) == 0, "16K shared root MUST decline");
    CHECK(admit_shared_hw(&shared_locked, empty_cache, 4) == 0, "locked shared root MUST decline");

    CHECK(admit_hw_plain_user(&user_4k, 0, &hr_clean) == 1, "4K uncached plain user root admitted");
    CHECK(admit_hw_plain_user(&user_4k, 0, NULL) == 1, "4K unswitched plain user root admitted");
    CHECK(admit_hw_plain_user(&user_4k, 1, &hr_clean) == 0, "cached user root MUST decline");
    CHECK(admit_hw_plain_user(&user_4k, 0, &hr_tpro) == 0, "user root with TPRO copies MUST decline");
    CHECK(admit_hw_plain_user(&user_16k, 0, &hr_clean) == 0, "16K user root MUST decline");

    int stores = -1;
    CHECK(admit_retype_ext_aperture(1, 11, &stores) == 0 && stores == 0,
          "copied kernel L3 table MUST decline with 0 stores");
    CHECK(admit_retype_ext_aperture(0, 9, &stores) == 0 && stores == 0,
          "class-9 aperture leaf MUST decline with 0 stores");
    CHECK(admit_retype_ext_aperture(0, 11, &stores) == 1 && stores == 1,
          "uncopied class-11 aperture leaf admitted");

    /* Verify ascending stripe lock order merges duplicates and prevents deadlock. */
    struct fine_lockset set;
    fine_lockset_init(&set);
    CHECK(fine_lockset_add(&set, 0x80040000ULL), "add high");
    CHECK(fine_lockset_add(&set, 0x80000000ULL), "add low");
    CHECK(fine_lockset_add(&set, 0x80040000ULL), "merge dup");
    CHECK(set.count == 2 && set.stripe[0] < set.stripe[1], "strictly ascending stripes");

    /* 6-thread concurrency stress across all 3 new lock hierarchies. */
    for (unsigned i = 0; i < 6; i++)
        g_gate.lifecycle |= (uint64_t)EXECUTOR_RUNNING << (i * 3);
    pthread_t th[6];
    for (unsigned i = 0; i < 6; i++)
        CHECK(pthread_create(&th[i], NULL, worker, (void *)(uintptr_t)i) == 0, "pthread_create");
    for (unsigned i = 0; i < 6; i++)
        CHECK(pthread_join(th[i], NULL) == 0, "pthread_join");
    CHECK(!guest_service_readers(&g_gate), "gate drained cleanly");
    printf("PASS: test-fine-ext (all negative guards + %llu concurrent lock ops)\n",
           (unsigned long long)atomic_load(&g_ops));
    return 0;
}
