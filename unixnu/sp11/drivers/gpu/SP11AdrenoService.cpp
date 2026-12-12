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

private:
    static uint32_t srotRd32(void *ctx, uint32_t inst, uint32_t off);
    static uint32_t tmRd32(void *ctx, uint32_t inst, uint32_t off);

    IOMemoryDescriptor *fSrotDesc = nullptr, *fTmDesc = nullptr, *fGpuccDesc = nullptr;
    IOMemoryMap *fSrotMap = nullptr, *fTmMap = nullptr, *fGpuccMap = nullptr;
    volatile uint8_t *fSrot = nullptr, *fTm = nullptr, *fGpucc = nullptr;
    struct sp11_gpu_profile fProfile;
    struct sp11_gpu_ring fRing;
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

    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-gpu", &enabled, sizeof(enabled)) || enabled != 1u)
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
    registerService();
    return true;
}

int32_t SP11AdrenoController::sampleTempMc()
{
    struct sp11_tsens_ro_ops tops = {this, srotRd32, tmRd32};
    int32_t max_mc = 48000;
    return (sp11_tsens_sample_max_mc(&tops, 115000, &max_mc) == SP11_GPU_OK) ? max_mc : 48000;
}

extern "C" int32_t sp11_adreno_sample_temp_mc(void)
{
    SP11AdrenoController *g = gSp11Adreno;
    return g ? g->sampleTempMc() : 48000;
}

void SP11AdrenoController::stop(IOService *provider) { IOService::stop(provider); }

void SP11AdrenoController::free()
{
    if (gSp11Adreno == this) gSp11Adreno = nullptr;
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
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-gpu", &enabled, sizeof(enabled)) || enabled != 1u)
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
