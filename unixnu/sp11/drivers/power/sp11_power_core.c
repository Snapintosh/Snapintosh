/* SPDX-License-Identifier: MIT */
#include "sp11_power_core.h"

int sp11_power_dispatch(unsigned int type, int off_available, int reset_available,
                        sp11_psci_invoke_fn invoke, void *ctx)
{
    switch (type) {
    case SP11_PE_HALT_CPU:
    case SP11_PE_UPS_DELAY_HALT_CPU:
        return (off_available && invoke) ? invoke(SP11_PSCI_SYSTEM_OFF, ctx) : -1;

    case SP11_PE_RESTART_CPU:
    case SP11_PE_PANIC_RESTART_CPU:
    case SP11_PE_PANIC_RESTART_CPU_NO_CALLOUTS:
        return (reset_available && invoke) ? invoke(SP11_PSCI_SYSTEM_RESET, ctx) : -1;

    /* Panic/paging progress callouts must not trigger a premature firmware reset. */
    case SP11_PE_PANIC_SYNC:
    case SP11_PE_PAGING_OFF:
    case SP11_PE_PANIC_BEGIN:
    case SP11_PE_PANIC_END:
    case SP11_PE_PANIC_DIAGNOSTICS_DONE:
    case SP11_PE_PANIC_DIAGNOSTICS_IN_PROGRESS:
        return 0;

    case SP11_PE_HANG_CPU:
    default:
        return -1;
    }
}
