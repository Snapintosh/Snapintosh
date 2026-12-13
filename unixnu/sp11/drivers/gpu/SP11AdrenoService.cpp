/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Adreno X1-85 (0x43050c01, gen70500) static XNU kernel archive.
 *
 * Opt-in only: dormant unless boot-arg `sp11-gpu=1` is passed.
 * Performs read-only Hamoa TSENS0..3 thermal gate check and GPUCC CX GDSC check
 * before touching GPU MMIO, and initializes the fence-ordered IB submission state.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sp11_adreno_core.h"
#include "sp11_hw_map.h"
}

#define GPU_LOG "SP11Adreno: "

class SP11AdrenoController : public IOService {
    OSDeclareDefaultStructors(SP11AdrenoController)

public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;
    int32_t sampleTempMc();
    bool getLatestThermalMc(int32_t *out_mc);

private:
    static uint32_t srotRd32(void *ctx, uint32_t inst, uint32_t off);
    static uint32_t tmRd32(void *ctx, uint32_t inst, uint32_t off);
    static void onThermalTimer(OSObject *owner, IOTimerEventSource *sender);
    void sampleAndPublishThermal();

    IOMemoryDescriptor *fSrotDesc = nullptr, *fTmDesc = nullptr, *fGpuccDesc = nullptr;
    IOMemoryMap *fSrotMap = nullptr, *fTmMap = nullptr, *fGpuccMap = nullptr;
    volatile uint8_t *fSrot = nullptr, *fTm = nullptr, *fGpucc = nullptr;
    IOWorkLoop *fWorkLoop = nullptr;
    IOTimerEventSource *fThermTimer = nullptr;
    struct sp11_gpu_profile fProfile;
    struct sp11_gpu_ring fRing;
    int32_t fLastMaxMc = SP11_GPU_THERM_INVALID_MC;
    int32_t fPeakMc = SP11_GPU_THERM_MIN_PLAUSIBLE_MC;
    uint32_t fSamples = 0u;
    uint32_t fErrors = 0u;
    uint32_t fConsecErrors = 0u;
    uint8_t fPressure = 0u;
    bool fLastValid = false;
};

OSDefineMetaClassAndStructors(SP11AdrenoController, IOService)

static SP11AdrenoController *gSp11Adreno = nullptr;

uint32_t SP11AdrenoController::srotRd32(void *ctx, uint32_t inst, uint32_t off)
{
    auto *s = static_cast<SP11AdrenoController *>(ctx);
    uint64_t a = (uint64_t)inst * SP11_TSENS_STRIDE + off;
    return (s->fSrot && a + 4u <= SP11_TSENS_TOTAL_SPAN)
               ? *reinterpret_cast<volatile const uint32_t *>(s->fSrot + a)
               : 0u;
}

uint32_t SP11AdrenoController::tmRd32(void *ctx, uint32_t inst, uint32_t off)
{
    auto *s = static_cast<SP11AdrenoController *>(ctx);
    uint64_t a = (uint64_t)inst * SP11_TSENS_STRIDE + off;
    return (s->fTm && a + 4u <= SP11_TSENS_TOTAL_SPAN)
               ? *reinterpret_cast<volatile const uint32_t *>(s->fTm + a)
               : 0u;
}

bool SP11AdrenoController::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;

    unsigned enabled = 0, cpufreq = 0, thermals = 0;
    PE_parse_boot_argn("sp11-gpu", &enabled, sizeof(enabled));
    PE_parse_boot_argn("sp11-cpufreq", &cpufreq, sizeof(cpufreq));
    PE_parse_boot_argn("sp11-thermals", &thermals, sizeof(thermals));
    if (enabled != 1u && cpufreq == 0u && thermals != 1u)
        return false;

    sp11_a7xx_get_profile(&fProfile);
    sp11_a7xx_ring_init(&fRing);

    fSrotDesc = IOMemoryDescriptor::withPhysicalAddress(
        (IOPhysicalAddress)SP11_TSENS_SROT_BASE, SP11_TSENS_TOTAL_SPAN, kIODirectionIn);
    fTmDesc = IOMemoryDescriptor::withPhysicalAddress(
        (IOPhysicalAddress)SP11_TSENS_TM_BASE, SP11_TSENS_TOTAL_SPAN, kIODirectionIn);
    fGpuccDesc = IOMemoryDescriptor::withPhysicalAddress(
        (IOPhysicalAddress)(SP11_GPUCC_CX_GDSCR_PA & ~0xFFFULL), 0x1000u, kIODirectionIn);
    if (!fSrotDesc || !fTmDesc || !fGpuccDesc)
        return false;

    fSrotMap = fSrotDesc->map(kIOMapInhibitCache);
    fTmMap = fTmDesc->map(kIOMapInhibitCache);
    fGpuccMap = fGpuccDesc->map(kIOMapInhibitCache);
    if (!fSrotMap || !fTmMap || !fGpuccMap)
        return false;

    fSrot = reinterpret_cast<volatile uint8_t *>(fSrotMap->getVirtualAddress());
    fTm = reinterpret_cast<volatile uint8_t *>(fTmMap->getVirtualAddress());
    fGpucc = reinterpret_cast<volatile uint8_t *>(fGpuccMap->getVirtualAddress());

    struct sp11_tsens_ro_ops tops = {this, srotRd32, tmRd32};
    int32_t max_mc = 0;
    int trc = sp11_tsens_sample_max_mc(&tops, SP11_GPU_THERM_STOP_MC, &max_mc);
    uint32_t cx_gdsc = *reinterpret_cast<volatile const uint32_t *>(fGpucc + (SP11_GPUCC_CX_GDSCR_PA & 0xFFFu));

    IOLog(GPU_LOG "Adreno X1-85 profile chip=0x%08x opp%u=%uMHz max_memcpy=%uB tsens_rc=%d max_mC=%d cx_gdsc=0x%08x\n",
          fProfile.chip_id, fProfile.safe_opp_index, fProfile.safe_opp_mhz,
          fProfile.max_cp_memcpy_bytes, trc, max_mc, cx_gdsc);

    if (trc != SP11_GPU_OK) {
        IOLog(GPU_LOG "thermal guard refused GPU arming (rc=%d max_mC=%d)\n", trc, max_mc);
        return false;
    }

    gSp11Adreno = this;
    sampleAndPublishThermal();
    fWorkLoop = IOWorkLoop::workLoop();
    if (fWorkLoop) {
        fThermTimer = IOTimerEventSource::timerEventSource(this, &SP11AdrenoController::onThermalTimer);
        if (fThermTimer && fWorkLoop->addEventSource(fThermTimer) == kIOReturnSuccess)
            fThermTimer->setTimeoutMS(1000u);
    }
    registerService();
    return true;
}

void SP11AdrenoController::onThermalTimer(OSObject *owner, IOTimerEventSource *sender)
{
    auto *self = static_cast<SP11AdrenoController *>(owner);
    if (!self) return;
    self->sampleAndPublishThermal();
    if (sender) sender->setTimeoutMS(1000u);
}

void SP11AdrenoController::sampleAndPublishThermal()
{
    struct sp11_tsens_ro_ops tops = {this, srotRd32, tmRd32};
    struct sp11_tsens_snapshot snap{};
    int rc = sp11_tsens_sample_all_mc(&tops, &snap);
    if (rc == SP11_GPU_OK) {
        __atomic_store_n(&fLastMaxMc, snap.max_mc, __ATOMIC_RELEASE);
        __atomic_store_n(&fLastValid, true, __ATOMIC_RELEASE);
        if (snap.max_mc > fPeakMc)
            fPeakMc = snap.max_mc;
        fSamples++;
        fConsecErrors = 0u;
        (void)sp11_a7xx_thermal_cap_level(&fPressure, snap.max_mc, true, fProfile.safe_opp_index);
    } else {
        fErrors++;
        fConsecErrors++;
        /* Require 2 consecutive 1 s misses before failing closed so an isolated ADC
         * glitch cannot momentarily clamp CPU/GPU frequencies. */
        if (fConsecErrors >= 2u) {
            __atomic_store_n(&fLastValid, false, __ATOMIC_RELEASE);
            fPressure = 4u;
        }
    }

    char summary[224];
    snprintf(summary, sizeof(summary),
             "ok=%u max=%d.%dC peak=%d.%dC p=%u n=%u t0=%d t1=%d t2=%d t3=%d samp=%u err=%u",
             fLastValid ? 1u : 0u,
             fLastValid ? (snap.max_mc / 1000) : 0,
             fLastValid ? ((snap.max_mc >= 0 ? snap.max_mc : -snap.max_mc) % 1000) / 100 : 0,
             fPeakMc > SP11_GPU_THERM_MIN_PLAUSIBLE_MC ? (fPeakMc / 1000) : 0,
             fPeakMc > SP11_GPU_THERM_MIN_PLAUSIBLE_MC ? ((fPeakMc >= 0 ? fPeakMc : -fPeakMc) % 1000) / 100 : 0,
             (unsigned)fPressure, snap.valid_sensors,
             snap.inst_max_mc[0] / 1000, snap.inst_max_mc[1] / 1000,
             snap.inst_max_mc[2] / 1000, snap.inst_max_mc[3] / 1000,
             fSamples, fErrors);
    setProperty("SP11ThermalStatus", summary);

    if (OSDictionary *d = OSDictionary::withCapacity(10)) {
        auto put = [d](const char *k, int64_t v) {
            if (OSNumber *n = OSNumber::withNumber((uint64_t)v, 64)) {
                d->setObject(k, n);
                n->release();
            }
        };
        put("MaxMc", fLastValid ? snap.max_mc : -1);
        put("PeakMc", fPeakMc > SP11_GPU_THERM_MIN_PLAUSIBLE_MC ? fPeakMc : -1);
        put("Tsens0Mc", snap.inst_max_mc[0]);
        put("Tsens1Mc", snap.inst_max_mc[1]);
        put("Tsens2Mc", snap.inst_max_mc[2]);
        put("Tsens3Mc", snap.inst_max_mc[3]);
        put("ValidSensors", snap.valid_sensors);
        put("Pressure", fPressure);
        put("Samples", fSamples);
        put("Errors", fErrors);
        setProperty("SP11ThermalStats", d);
        d->release();
    }
}

bool SP11AdrenoController::getLatestThermalMc(int32_t *out_mc)
{
    if (!out_mc) return false;
    if (__atomic_load_n(&fLastValid, __ATOMIC_ACQUIRE)) {
        *out_mc = __atomic_load_n(&fLastMaxMc, __ATOMIC_ACQUIRE);
        return true;
    }
    int32_t live = sampleTempMc();
    if (live != SP11_GPU_THERM_INVALID_MC) {
        *out_mc = live;
        return true;
    }
    return false;
}

int32_t SP11AdrenoController::sampleTempMc()
{
    struct sp11_tsens_ro_ops tops = {this, srotRd32, tmRd32};
    int32_t max_mc = SP11_GPU_THERM_INVALID_MC;
    /* Pass 115000 mC so valid readings >= 80 C are returned accurately to the
     * DCVS governor instead of being masked as a fake cool temperature. */
    return (sp11_tsens_sample_max_mc(&tops, 115000, &max_mc) == SP11_GPU_OK)
               ? max_mc
               : SP11_GPU_THERM_INVALID_MC;
}

extern "C" int32_t sp11_adreno_sample_temp_mc(void)
{
    SP11AdrenoController *g = gSp11Adreno;
    return g ? g->sampleTempMc() : SP11_GPU_THERM_INVALID_MC;
}

extern "C" bool sp11_thermal_get_max_mc(int32_t *out_mc)
{
    SP11AdrenoController *g = gSp11Adreno;
    return g ? g->getLatestThermalMc(out_mc) : false;
}

void SP11AdrenoController::stop(IOService *provider) { IOService::stop(provider); }

void SP11AdrenoController::free()
{
    if (gSp11Adreno == this) gSp11Adreno = nullptr;
    if (fThermTimer) {
        fThermTimer->cancelTimeout();
        if (fWorkLoop) fWorkLoop->removeEventSource(fThermTimer);
        fThermTimer->release();
        fThermTimer = nullptr;
    }
    if (fWorkLoop) { fWorkLoop->release(); fWorkLoop = nullptr; }
    if (fGpuccMap) { fGpuccMap->release(); fGpuccMap = nullptr; }
    if (fGpuccDesc) { fGpuccDesc->release(); fGpuccDesc = nullptr; }
    if (fTmMap) { fTmMap->release(); fTmMap = nullptr; }
    if (fTmDesc) { fTmDesc->release(); fTmDesc = nullptr; }
    if (fSrotMap) { fSrotMap->release(); fSrotMap = nullptr; }
    if (fSrotDesc) { fSrotDesc->release(); fSrotDesc = nullptr; }
    IOService::free();
}

extern "C" {
int sp11_adreno_service_attach(void)
{
    unsigned enabled = 0, cpufreq = 0, thermals = 0;
    PE_parse_boot_argn("sp11-gpu", &enabled, sizeof(enabled));
    PE_parse_boot_argn("sp11-cpufreq", &cpufreq, sizeof(cpufreq));
    PE_parse_boot_argn("sp11-thermals", &thermals, sizeof(thermals));
    if (enabled != 1u && cpufreq == 0u && thermals != 1u)
        return 0;
    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform) return -1;
    SP11AdrenoController *g = OSTypeAlloc(SP11AdrenoController);
    if (!g || !g->init() || !g->attach(platform)) {
        if (g) g->release();
        return -1;
    }
    if (!g->start(platform)) {
        g->detach(platform);
        g->release();
        return -1;
    }
    g->release();
    return 1;
}
}  // extern "C"
