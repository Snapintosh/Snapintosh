/* SPDX-License-Identifier: MIT */
#pragma once
#include <stdint.h>
#include "cpu.h"

#define SPTM_PANIC_PAGE_SIZE 0x4000UL
#define SPTM_PANIC_HANDOFF_OFFSET 0x198UL
#define SPTM_PANIC_NO_OWNER 0x8000UL
/* Access is serialized by the monitor's global service token. The owner is
 * the logical guest CPU, not MPIDR affinity or the CPU making a later call. */
struct sptm_panic_state {
    uint64_t triggered, owner, phase, entries, rejected;
    uint64_t cpu_entries[GUEST_CPU_COUNT];
};
_Static_assert(sizeof(struct sptm_panic_state)==(5+GUEST_CPU_COUNT)*sizeof(uint64_t),"panic-state audit layout");
#if SNAP_PLATFORM_SP11
/* GUEST_CPU_COUNT is overridable on SP11 only (compat/cpu.h); sptm_panic_enter indexes cpu_entries by vCPU slot. */
_Static_assert(sizeof(((struct sptm_panic_state *)0)->cpu_entries)==GUEST_CPU_COUNT*sizeof(uint64_t),
               "panic state keeps one entry per guest vCPU");
#endif
void sptm_panic_init(struct sptm_panic_state *);
int sptm_panic_enter(struct sptm_panic_state *, unsigned cpu);
/* The panic-only dispatch/diagnostic return protocol is not implemented yet.
 * Refuse it explicitly instead of processing ordinary services after panic.
 * Repeated exact PANIC_ENTRY remains admitted, as in the native dispatcher. */
int sptm_panic_dispatch(struct sptm_panic_state *, unsigned cpu, uint64_t x16);
