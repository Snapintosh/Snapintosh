/* SPDX-License-Identifier: MIT */
#ifndef SNAP_SECONDARY_H
#define SNAP_SECONDARY_H
#include <stdint.h>
#include "../compat/cpu.h"
#define SECONDARY_MAGIC UINT64_C(0x31504d5350414e53) /* SNAPSMP1 */
struct secondary_config {
    uint64_t magic, size, boot_affinity, mask;
    uint64_t regime[4]; /* SCTLR, TCR, TTBR0, MAIR: host-verified EL2 mappings */
    uint64_t affinity[GUEST_CPU_COUNT], redistributor[GUEST_CPU_COUNT];
};
/* First 88 bytes are shared with secondary.S. Records occupy separate pages.
 * Immutable launch data is published before CPU_ON; each CPU owns its report. */
struct secondary {
    uint64_t regime[4], cpu, stack, affinity, redistributor;
    uint64_t vectors, callback, stop_callback;
    uint64_t phase, error, observed_affinity, observed_sp;
    uint64_t group, priority, waker, gic_saved, cleanup;
    uint64_t on_result, off_result, affinity_result;
    uint64_t prepare_result, entered, finish_result;
    uint64_t observed_regime[4], active_vncr, active_vmpidr, active_vttbr;
    uint64_t initial_cpacr, initial_cptr, final_cpacr, final_cptr;
};
_Static_assert(sizeof(struct secondary_config)==(8+2*GUEST_CPU_COUNT)*8,"secondary host ABI");
#if SNAP_PLATFORM_SP11
/* GUEST_CPU_COUNT is overridable on SP11 only (compat/cpu.h); the host fills one entry per vCPU slot. */
_Static_assert(sizeof(((struct secondary_config *)0)->affinity)==GUEST_CPU_COUNT*sizeof(uint64_t),
               "secondary_config.affinity has one entry per guest vCPU");
_Static_assert(sizeof(((struct secondary_config *)0)->redistributor)==GUEST_CPU_COUNT*sizeof(uint64_t),
               "secondary_config.redistributor has one entry per guest vCPU");
#endif
_Static_assert(sizeof(struct secondary)==37*8,"secondary report ABI");
_Static_assert(__builtin_offsetof(struct secondary,stack)==40,"secondary stack ABI");
_Static_assert(__builtin_offsetof(struct secondary,vectors)==64,"secondary vector ABI");
_Static_assert(__builtin_offsetof(struct secondary,callback)==72,"secondary callback ABI");
_Static_assert(__builtin_offsetof(struct secondary,stop_callback)==80,"secondary stop ABI");
_Static_assert(__builtin_offsetof(struct secondary,phase)==88,"secondary phase ABI");
int64_t secondary_psci(uint64_t fn, uint64_t a, uint64_t b, uint64_t c);
void secondary_entry(void);
void secondary_guest_enter(uint64_t entry, uint64_t out) __attribute__((noreturn));
int secondary_gic_start(struct secondary *s);
int secondary_gic_stop(struct secondary *s);
void secondary_power_off(struct secondary *s) __attribute__((noreturn));
#if defined(SNAP_SP11_PARK_CLUSTER1) && SNAP_SP11_PARK_CLUSTER1
/* Persistent EL2 WFE park table for SP11 Cluster 1/2 cores. Calling PSCI CPU_OFF
 * on Cluster 1 triggers a Qualcomm TZ/PMIC hard reset ~1-2 s later (observed in
 * Boot 7, Boots 194-195, and isolated 0x10000 CPU_OFF probe). Parking in a tiny
 * persistent WFE stub outside monitor RAM avoids CPU_OFF completely and lets
 * subsequent boots wake the core directly via mailbox + SEV. */
#ifndef SP11_PARK_TABLE_PA
#define SP11_PARK_TABLE_PA UINT64_C(0xfd0000400)
#endif
#define SP11_PARK_MAGIC    UINT64_C(0x5041524b31535031)
struct sp11_park_slot {
    uint64_t magic;
    uint64_t entry;
    uint64_t arg0;
    uint64_t stub_pa;
    uint64_t pad[4];
};
static inline unsigned sp11_park_index(uint64_t affinity)
{
    unsigned cluster = (unsigned)((affinity >> 16) & 0xffu);
    unsigned core = (unsigned)((affinity >> 8) & 0xffu);
    if (cluster >= 1 && cluster <= 2 && core < 4)
        return cluster * 4u + core;
    return 0;
}
#endif
#endif
