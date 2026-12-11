/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 DPU 9.2 (INTF_5 / CTL_0 / DP3_AUX) static XNU kernel archive.
 *
 * Opt-in only: dormant unless boot-arg `sp11-display=1` is passed.
 * Optional boot-args:
 *   sp11-hz=60|120        (seamless 5-reg INTF_5 timing switch + CTL_0 flush)
 *   sp11-bl=<0..4095>     (12-bit DPCD PWM backlight over DP3_AUX 0x721..0x723)
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sp11_display_core.h"
#include "sp11_hw_map.h"
}

#define DISP_LOG "SP11Display: "

class SP11DisplayController : public IOService {
    OSDeclareDefaultStructors(SP11DisplayController)

public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;

    int setRefreshHz(uint32_t hz);
    int setBacklight12Bit(uint32_t level);

private:
    static uint32_t mdssRd32(void *ctx, uint32_t off);
    static uint32_t ctl0Rd32(void *ctx, uint32_t off);
    static void ctl0Wr32(void *ctx, uint32_t off, uint32_t val);
    static uint32_t intf5Rd32(void *ctx, uint32_t off);
    static void intf5Wr32(void *ctx, uint32_t off, uint32_t val);
    static uint32_t dp3Rd32(void *ctx, uint32_t off);
    static void dp3Wr32(void *ctx, uint32_t off, uint32_t val);
    static void delayUs(void *ctx, uint32_t us);

    bool mapPage(uint64_t pa, IOMemoryDescriptor **desc, IOMemoryMap **map, volatile uint8_t **va);

    IOMemoryDescriptor *fMdssDesc = nullptr, *fCtl0Desc = nullptr, *fIntf5Desc = nullptr, *fDp3Desc = nullptr;
    IOMemoryMap *fMdssMap = nullptr, *fCtl0Map = nullptr, *fIntf5Map = nullptr, *fDp3Map = nullptr;
    volatile uint8_t *fMdss = nullptr, *fCtl0 = nullptr, *fIntf5 = nullptr, *fDp3 = nullptr;
    struct sp11_disp_state fState;
};

OSDefineMetaClassAndStructors(SP11DisplayController, IOService)

static SP11DisplayController *gSp11Display = nullptr;

bool SP11DisplayController::mapPage(uint64_t pa, IOMemoryDescriptor **desc,
                                    IOMemoryMap **map, volatile uint8_t **va)
{
    *desc = IOMemoryDescriptor::withPhysicalAddress((IOPhysicalAddress)pa, 0x1000u, kIODirectionInOut);
    if (!*desc) return false;
    *map = (*desc)->map(kIOMapInhibitCache);
    if (!*map) return false;
    *va = reinterpret_cast<volatile uint8_t *>((*map)->getVirtualAddress());
    return *va != nullptr;
}

uint32_t SP11DisplayController::mdssRd32(void *ctx, uint32_t off)
{
    auto *s = static_cast<SP11DisplayController *>(ctx);
    return (s->fMdss && off + 4u <= 0x1000u) ? *reinterpret_cast<volatile const uint32_t *>(s->fMdss + off) : 0u;
}
uint32_t SP11DisplayController::ctl0Rd32(void *ctx, uint32_t off)
{
    auto *s = static_cast<SP11DisplayController *>(ctx);
    return (s->fCtl0 && off + 4u <= 0x1000u) ? *reinterpret_cast<volatile const uint32_t *>(s->fCtl0 + off) : 0u;
}
void SP11DisplayController::ctl0Wr32(void *ctx, uint32_t off, uint32_t val)
{
    auto *s = static_cast<SP11DisplayController *>(ctx);
    if (s->fCtl0 && off + 4u <= 0x1000u) {
        *reinterpret_cast<volatile uint32_t *>(s->fCtl0 + off) = val;
        __asm__ volatile("dsb sy" ::: "memory");
    }
}
uint32_t SP11DisplayController::intf5Rd32(void *ctx, uint32_t off)
{
    auto *s = static_cast<SP11DisplayController *>(ctx);
    return (s->fIntf5 && off + 4u <= 0x1000u) ? *reinterpret_cast<volatile const uint32_t *>(s->fIntf5 + off) : 0u;
}
void SP11DisplayController::intf5Wr32(void *ctx, uint32_t off, uint32_t val)
{
    auto *s = static_cast<SP11DisplayController *>(ctx);
    if (s->fIntf5 && off + 4u <= 0x1000u) {
        *reinterpret_cast<volatile uint32_t *>(s->fIntf5 + off) = val;
        __asm__ volatile("dsb sy" ::: "memory");
    }
}
uint32_t SP11DisplayController::dp3Rd32(void *ctx, uint32_t off)
{
    auto *s = static_cast<SP11DisplayController *>(ctx);
    return (s->fDp3 && off + 4u <= 0x1000u) ? *reinterpret_cast<volatile const uint32_t *>(s->fDp3 + off) : 0u;
}
void SP11DisplayController::dp3Wr32(void *ctx, uint32_t off, uint32_t val)
{
    auto *s = static_cast<SP11DisplayController *>(ctx);
    if (s->fDp3 && off + 4u <= 0x1000u) {
        *reinterpret_cast<volatile uint32_t *>(s->fDp3 + off) = val;
        __asm__ volatile("dsb sy" ::: "memory");
    }
}
void SP11DisplayController::delayUs(void *ctx, uint32_t us) { (void)ctx; IODelay(us); }

bool SP11DisplayController::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;

    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-display", &enabled, sizeof(enabled)) || enabled != 1u)
        return false;

    if (!mapPage(SP11_MDSS_BASE, &fMdssDesc, &fMdssMap, &fMdss) ||
        !mapPage(SP11_DPU_CTL0_BASE, &fCtl0Desc, &fCtl0Map, &fCtl0) ||
        !mapPage(SP11_DPU_INTF5_BASE, &fIntf5Desc, &fIntf5Map, &fIntf5) ||
        !mapPage(SP11_MDSS_DP3_BASE, &fDp3Desc, &fDp3Map, &fDp3)) {
        IOLog(DISP_LOG "failed to map DPU 9.2 / DP3 MMIO pages\n");
        return false;
    }

    struct sp11_disp_ops ops = {this, mdssRd32, ctl0Rd32, ctl0Wr32, intf5Rd32, intf5Wr32, dp3Rd32, dp3Wr32, delayUs};
    int rc = sp11_disp_probe(&fState, &ops);
    if (rc != SP11_DISP_OK) {
        IOLog(DISP_LOG "DPU 9.2 probe refused rc=%d hw_ver=0x%08x\n", rc, fState.hw_version);
        return false;
    }
    IOLog(DISP_LOG "DPU 9.2 online (ver=0x%08x, ATNA30DW01-1 2880x1920 @ %u Hz)\n",
          fState.hw_version, fState.current_hz);

    unsigned want_hz = 0;
    if (PE_parse_boot_argn("sp11-hz", &want_hz, sizeof(want_hz)) && (want_hz == 60u || want_hz == 120u)) {
        if (want_hz != fState.current_hz) {
            int s_rc = sp11_disp_set_refresh(&fState, want_hz);
            IOLog(DISP_LOG "seamless refresh switch -> %u Hz rc=%d\n", want_hz, s_rc);
        }
    }

    if (sp11_disp_probe_backlight(&fState) == SP11_DISP_OK) {
        IOLog(DISP_LOG "DP3_AUX DPCD backlight ready (current=%u/4095)\n", fState.current_bl_12bit);
        unsigned want_bl = 0xFFFFFFFFu;
        if (PE_parse_boot_argn("sp11-bl", &want_bl, sizeof(want_bl)) && want_bl <= SP11_DPCD_BL_MAX_12BIT) {
            int b_rc = sp11_disp_set_backlight_12bit(&fState, want_bl);
            IOLog(DISP_LOG "backlight set -> %u/4095 rc=%d\n", want_bl, b_rc);
        }
    }

    gSp11Display = this;
    registerService();
    return true;
}

int SP11DisplayController::setRefreshHz(uint32_t hz) { return sp11_disp_set_refresh(&fState, hz); }
int SP11DisplayController::setBacklight12Bit(uint32_t level) { return sp11_disp_set_backlight_12bit(&fState, level); }

void SP11DisplayController::stop(IOService *provider)
{
    if (gSp11Display == this) gSp11Display = nullptr;
    IOService::stop(provider);
}

void SP11DisplayController::free()
{
    if (fDp3Map) { fDp3Map->release(); fDp3Map = nullptr; }
    if (fDp3Desc) { fDp3Desc->release(); fDp3Desc = nullptr; }
    if (fIntf5Map) { fIntf5Map->release(); fIntf5Map = nullptr; }
    if (fIntf5Desc) { fIntf5Desc->release(); fIntf5Desc = nullptr; }
    if (fCtl0Map) { fCtl0Map->release(); fCtl0Map = nullptr; }
    if (fCtl0Desc) { fCtl0Desc->release(); fCtl0Desc = nullptr; }
    if (fMdssMap) { fMdssMap->release(); fMdssMap = nullptr; }
    if (fMdssDesc) { fMdssDesc->release(); fMdssDesc = nullptr; }
    IOService::free();
}

extern "C" {
int sp11_display_service_attach(void)
{
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-display", &enabled, sizeof(enabled)) || enabled != 1u)
        return 0;
    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform) return -1;
    SP11DisplayController *d = OSTypeAlloc(SP11DisplayController);
    if (!d || !d->init() || !d->attach(platform)) {
        if (d) d->release();
        return -1;
    }
    if (!d->start(platform)) {
        d->detach(platform);
        d->release();
        return -1;
    }
    d->release();
    return 1;
}
}  // extern "C"
