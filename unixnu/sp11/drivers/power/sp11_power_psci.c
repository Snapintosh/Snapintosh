/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 PSCI v1.0 platform restart/power-off handler (PE_halt_restart).
 *
 * Opt-in only: dormant unless boot-arg `sp11-psci-power=1` is passed.
 * Probes PSCI_VERSION and PSCI_FEATURES(SYSTEM_OFF / SYSTEM_RESET) over SMC
 * (Hamoa's verified PSCI conduit) before atomically installing PE_halt_restart.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOPlatformExpert.h>
#include <pexpert/pexpert.h>
#include <stdint.h>

#include "sp11_power_core.h"

_Static_assert((unsigned)kPEHaltCPU == SP11_PE_HALT_CPU, "kPEHaltCPU mismatch");
_Static_assert((unsigned)kPERestartCPU == SP11_PE_RESTART_CPU, "kPERestartCPU mismatch");
_Static_assert((unsigned)kPEHangCPU == SP11_PE_HANG_CPU, "kPEHangCPU mismatch");
_Static_assert((unsigned)kPEUPSDelayHaltCPU == SP11_PE_UPS_DELAY_HALT_CPU, "kPEUPSDelayHaltCPU mismatch");
_Static_assert((unsigned)kPEPanicRestartCPU == SP11_PE_PANIC_RESTART_CPU, "kPEPanicRestartCPU mismatch");
_Static_assert((unsigned)kPEPanicSync == SP11_PE_PANIC_SYNC, "kPEPanicSync mismatch");
_Static_assert((unsigned)kPEPagingOff == SP11_PE_PAGING_OFF, "kPEPagingOff mismatch");
_Static_assert((unsigned)kPEPanicBegin == SP11_PE_PANIC_BEGIN, "kPEPanicBegin mismatch");
_Static_assert((unsigned)kPEPanicEnd == SP11_PE_PANIC_END, "kPEPanicEnd mismatch");
_Static_assert((unsigned)kPEPanicRestartCPUNoCallouts == SP11_PE_PANIC_RESTART_CPU_NO_CALLOUTS,
               "kPEPanicRestartCPUNoCallouts mismatch");
_Static_assert((unsigned)kPEPanicDiagnosticsDone == SP11_PE_PANIC_DIAGNOSTICS_DONE,
               "kPEPanicDiagnosticsDone mismatch");
_Static_assert((unsigned)kPEPanicDiagnosticsInProgress == SP11_PE_PANIC_DIAGNOSTICS_IN_PROGRESS,
               "kPEPanicDiagnosticsInProgress mismatch");

static int gSp11PsciOffAvailable = 0;
static int gSp11PsciResetAvailable = 0;

static uint64_t sp11_psci_smc(uint32_t fid, uint64_t arg1)
{
    register uint64_t x0 __asm__("x0") = (uint64_t)fid;
    register uint64_t x1 __asm__("x1") = arg1;
    register uint64_t x2 __asm__("x2") = 0;
    register uint64_t x3 __asm__("x3") = 0;
    __asm__ volatile(
        "smc #0"
        : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3)
        :
        : "memory", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11",
          "x12", "x13", "x14", "x15", "x16", "x17");
    return x0;
}

static int sp11_psci_invoke(uint32_t fid, void *ctx)
{
    (void)ctx;
    int64_t rc = (int64_t)sp11_psci_smc(fid, 0);
    /* A completed PSCI SYSTEM_OFF/SYSTEM_RESET does not return to EL1. */
    IOLog("SP11Power: PSCI fid=0x%08x returned %lld\n", fid, (long long)rc);
    return -1;
}

static int sp11_platform_halt_restart(unsigned int type)
{
    if (type == kPEHaltCPU || type == kPEUPSDelayHaltCPU ||
        type == kPERestartCPU || type == kPEPanicRestartCPU ||
        type == kPEPanicRestartCPUNoCallouts) {
        IOLog("SP11Power: halt_restart type=%u off=%d reset=%d\n",
              type, gSp11PsciOffAvailable, gSp11PsciResetAvailable);
    }
    return sp11_power_dispatch(type, gSp11PsciOffAvailable, gSp11PsciResetAvailable,
                               sp11_psci_invoke, NULL);
}

int sp11_power_install_platform(void)
{
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-psci-power", &enabled, sizeof(enabled)) || enabled != 1u)
        return 0;

    uint32_t ver = (uint32_t)sp11_psci_smc(SP11_PSCI_VERSION, 0);
    int32_t off_rc = (int32_t)sp11_psci_smc(SP11_PSCI_FEATURES, SP11_PSCI_SYSTEM_OFF);
    int32_t rst_rc = (int32_t)sp11_psci_smc(SP11_PSCI_FEATURES, SP11_PSCI_SYSTEM_RESET);

    gSp11PsciOffAvailable = (off_rc >= 0) ? 1 : 0;
    gSp11PsciResetAvailable = (rst_rc >= 0) ? 1 : 0;

    int (*expected)(unsigned int) = NULL;
    int installed = __atomic_compare_exchange_n(
        &PE_halt_restart, &expected, sp11_platform_halt_restart,
        0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);

    IOLog("SP11Power: PSCI v%u.%u PE_halt_restart %s (off=%d reset=%d)\n",
          (ver >> 16) & 0xFFFFu, ver & 0xFFFFu,
          installed ? "installed" : "retained",
          gSp11PsciOffAvailable, gSp11PsciResetAvailable);
    return installed ? 1 : 0;
}
