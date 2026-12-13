/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 PSCI v1.0 power-transition dispatch (SYSTEM_OFF / SYSTEM_RESET).
 * Freestanding C11 (no libc) for both XNU kernel archives and host ASan/UBSan tests.
 */
#ifndef SP11_POWER_CORE_H
#define SP11_POWER_CORE_H

#include <stdint.h>

/* ARM PSCI v1.0 SMC32 function IDs (ARM DEN0022D). */
#define SP11_PSCI_VERSION      UINT32_C(0x84000000)
#define SP11_PSCI_SYSTEM_OFF   UINT32_C(0x84000008)
#define SP11_PSCI_SYSTEM_RESET UINT32_C(0x84000009)
#define SP11_PSCI_FEATURES     UINT32_C(0x8400000A)

/* XNU IOPlatformExpert.h PE_halt_restart action codes (verified against xnu-12377). */
enum sp11_pe_action {
    SP11_PE_HALT_CPU                       = 0,
    SP11_PE_RESTART_CPU                    = 1,
    SP11_PE_HANG_CPU                       = 2,
    SP11_PE_UPS_DELAY_HALT_CPU             = 3,
    SP11_PE_PANIC_RESTART_CPU              = 4,
    SP11_PE_PANIC_SYNC                     = 5,
    SP11_PE_PAGING_OFF                     = 6,
    SP11_PE_PANIC_BEGIN                    = 7,
    SP11_PE_PANIC_END                      = 8,
    SP11_PE_PANIC_RESTART_CPU_NO_CALLOUTS  = 9,
    SP11_PE_PANIC_DIAGNOSTICS_DONE         = 10,
    SP11_PE_PANIC_DIAGNOSTICS_IN_PROGRESS  = 11,
};

typedef int (*sp11_psci_invoke_fn)(uint32_t fid, void *ctx);

/*
 * Dispatch a PE_halt_restart(type) request to PSCI SYSTEM_OFF or SYSTEM_RESET.
 * Returns 0 for non-transition panic/paging notifications (without invoking PSCI),
 * returns invoke()'s result for power-off/reset when available, and fails closed
 * (-1) if the requested PSCI call is unavailable or type is unrecognized.
 */
int sp11_power_dispatch(unsigned int type, int off_available, int reset_available,
                        sp11_psci_invoke_fn invoke, void *ctx);

#endif /* SP11_POWER_CORE_H */
