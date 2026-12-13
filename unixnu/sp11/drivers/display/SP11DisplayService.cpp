/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 DPU 9.2 (INTF_5 / CTL_0 / DP3_AUX) static XNU kernel archive.
 *
 * Opt-in only: dormant unless boot-arg `sp11-display=1` is passed.
 * Optional boot-args:
 *   sp11-hz=60|120        (seamless 5-reg INTF_5 timing switch + CTL_0 flush)
 *   sp11-bl=<0..4095>     (12-bit DPCD PWM backlight over DP3_AUX 0x721..0x723)
 */
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#include <kern/clock.h>
#include <kern/thread.h>
#include <libkern/OSKextLib.h>
#include <libkern/c++/OSBoolean.h>
#include <libkern/c++/OSData.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSSymbol.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sp11_display_core.h"
#include "sp11_hw_map.h"
}

#define DISP_LOG "SP11Display: "

static constexpr uint32_t kSp11MinNits = 2u;
static constexpr uint32_t kSp11MidNits = 180u;
static constexpr uint32_t kSp11MaxNits = 600u;
static constexpr uint32_t kSp11FadeStepMs = 16u;
static constexpr uint32_t kSp11AttachRetryMs = 250u;
static constexpr uint32_t kSp11AttachMaxTries = 40u;

class SP11DisplayController : public IOService {
    OSDeclareDefaultStructors(SP11DisplayController)

public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;
    IOReturn setProperties(OSObject *properties) override;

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
    static void onBacklightTimer(OSObject *owner, IOTimerEventSource *sender);
    static void onFadeTimer(OSObject *owner, IOTimerEventSource *sender);
    static void onAttachTimer(OSObject *owner, IOTimerEventSource *sender);
    static void onDpuWatchTimer(OSObject *owner, IOTimerEventSource *sender);
    static void loadArmPlatformThread(void *arg, wait_result_t wr);
    static uint32_t levelForNits(int32_t fixed16, uint32_t blMax, uint32_t blFloor);

    bool mapPage(uint64_t pa, IOMemoryDescriptor **desc, IOMemoryMap **map, volatile uint8_t **va);
    bool impersonateAppleARMBacklight();
    void applyHardwareBacklight(uint32_t level);
    void publishBrightness(uint32_t level);
    void publishStats();
    void publishCoreBrightnessContract(uint32_t level);
    void auditDpuPipelineAndSmmu();
    void armDpuSmmuScanout();

    static inline const OSMetaClass *gAppleBacklightClass = nullptr;
    static inline bool gImpersonating = false;

    IOMemoryDescriptor *fMdssDesc = nullptr, *fCtl0Desc = nullptr, *fIntf5Desc = nullptr, *fDp3Desc = nullptr;
    IOMemoryMap *fMdssMap = nullptr, *fCtl0Map = nullptr, *fIntf5Map = nullptr, *fDp3Map = nullptr;
    volatile uint8_t *fMdss = nullptr, *fCtl0 = nullptr, *fIntf5 = nullptr, *fDp3 = nullptr;
    IOWorkLoop *fWorkLoop = nullptr;
    IOTimerEventSource *fBlTimer = nullptr;
    IOTimerEventSource *fFadeTimer = nullptr;
    IOTimerEventSource *fAttachTimer = nullptr;
    IOTimerEventSource *fDpuWatchTimer = nullptr;
    /* Bit 63 armed, bits [31:16] 12-bit goal, bits [15:0] fade duration in ms. */
    volatile uint64_t fPendingReq = 0ULL;
    uint32_t fFadeFrom = 0u;
    uint32_t fFadeTo = 0u;
    uint64_t fFadeStart = 0ULL;
    uint64_t fFadePeriod = 0ULL;
    uint32_t fAttachTries = 0u;
    uint32_t fBlRequests = 0u;
    uint32_t fBlWrites = 0u;
    uint32_t fBlErrors = 0u;
    bool fBlReady = false;
    bool fRegistered = false;
    bool fKextLoadKicked = false;
    struct sp11_disp_state fState;
};

#if __has_feature(ptrauth_calls)
/*
 * Match AppleARMBacklight metaclass after impersonateAppleARMBacklight() so
 * IOObjectConformsTo(service, "AppleARMBacklight") succeeds on arm64e without
 * forging signed vtables. Publishing backlight-control=true without this
 * conformance deadlocks QuartzCore IOMFBServer on com.apple.libEDR.Notification
 * (UniXNU int-236).
 */
SP11DisplayController::MetaClass SP11DisplayController::gMetaClass;
const OSMetaClass *const SP11DisplayController::metaClass = &SP11DisplayController::gMetaClass;
const OSMetaClass *const SP11DisplayController::superClass = &IOService::gMetaClass;
SP11DisplayController::SP11DisplayController(const OSMetaClass *meta) : IOService(meta) {}
SP11DisplayController::~SP11DisplayController() {}
const OSMetaClass *SP11DisplayController::getMetaClass() const
{
    return __atomic_load_n(&gImpersonating, __ATOMIC_ACQUIRE) && gAppleBacklightClass
               ? gAppleBacklightClass
               : &gMetaClass;
}
OSMetaClassConstructorInit(SP11DisplayController, IOService, )
OSDefineDefaultStructors(SP11DisplayController, IOService)
#else
OSDefineMetaClassAndStructors(SP11DisplayController, IOService)
#endif

static SP11DisplayController *gSp11Display = nullptr;
static volatile uint8_t *gDpuCbVa = nullptr;

bool SP11DisplayController::impersonateAppleARMBacklight()
{
#if __has_feature(ptrauth_calls)
    const OSSymbol *name = OSSymbol::withCString("AppleARMBacklight");
    gAppleBacklightClass = name ? OSMetaClass::getMetaClassWithName(name) : nullptr;
    OSSafeReleaseNULL(name);
    if (!gAppleBacklightClass)
        return false;
    __atomic_store_n(&gImpersonating, true, __ATOMIC_RELEASE);
    return true;
#else
    return false;
#endif
}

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

    unsigned dpu_audit = 0u;
    if (PE_parse_boot_argn("sp11-dpu-audit", &dpu_audit, sizeof(dpu_audit)) && dpu_audit == 1u)
        auditDpuPipelineAndSmmu();

    unsigned dpu_scanout = 0u;
    if (PE_parse_boot_argn("dpu-scanout", &dpu_scanout, sizeof(dpu_scanout)) && dpu_scanout >= 1u)
        armDpuSmmuScanout();

    unsigned want_hz = 120u;
    PE_parse_boot_argn("sp11-hz", &want_hz, sizeof(want_hz));
    if ((want_hz == 60u || want_hz == 120u) && want_hz != fState.current_hz) {
        int s_rc = sp11_disp_set_refresh(&fState, want_hz);
        IOLog(DISP_LOG "seamless refresh switch -> %u Hz rc=%d\n", want_hz, s_rc);
    }

    unsigned force_mode = 0u;
    PE_parse_boot_argn("backlight-force-mode", &force_mode, sizeof(force_mode));
    fState.bl_allow_mode_switch = (force_mode == 1u);

    int bl_rc = sp11_disp_probe_backlight(&fState);
    if (bl_rc == SP11_DISP_OK) {
        fBlReady = true;
        IOLog(DISP_LOG "DP3_AUX DPCD backlight ready (%u-bit, cur=%u/%u floor=%u mode=0x%02x cap00d=0x%02x c700=0x%08x r721=0x%08x r734=0x%08x)\n",
              fState.bl_bits, fState.current_bl_12bit, fState.bl_max, fState.bl_floor,
              fState.bl_mode_orig, fState.bl_cap00d, fState.bl_caps700, fState.bl_regs721_lo, fState.bl_regs734);
        unsigned want_bl = 0xFFFFFFFFu;
        if (PE_parse_boot_argn("sp11-bl", &want_bl, sizeof(want_bl)) && want_bl <= fState.bl_max) {
            int b_rc = sp11_disp_set_backlight_12bit(&fState, want_bl);
            IOLog(DISP_LOG "backlight set -> %u/%u rc=%d\n", want_bl, fState.bl_max, b_rc);
        }
        const bool mode_ok = ((fState.bl_mode_orig & SP11_DPCD_BL_MODE_MASK) == SP11_DPCD_BL_MODE_DPCD) ||
                             fState.bl_allow_mode_switch;
        unsigned bl_ctl = 0u;
        PE_parse_boot_argn("backlight-control", &bl_ctl, sizeof(bl_ctl));
        if (bl_ctl == 1u && mode_ok) {
            fWorkLoop = IOWorkLoop::workLoop();
            fBlTimer = fWorkLoop ? IOTimerEventSource::timerEventSource(this, &SP11DisplayController::onBacklightTimer) : nullptr;
            fFadeTimer = fWorkLoop ? IOTimerEventSource::timerEventSource(this, &SP11DisplayController::onFadeTimer) : nullptr;
            fAttachTimer = fWorkLoop ? IOTimerEventSource::timerEventSource(this, &SP11DisplayController::onAttachTimer) : nullptr;
            if (fWorkLoop && fBlTimer && fFadeTimer && fAttachTimer &&
                fWorkLoop->addEventSource(fBlTimer) == kIOReturnSuccess &&
                fWorkLoop->addEventSource(fFadeTimer) == kIOReturnSuccess &&
                fWorkLoop->addEventSource(fAttachTimer) == kIOReturnSuccess) {
                if (gDpuCbVa) {
                    fDpuWatchTimer = IOTimerEventSource::timerEventSource(this, &SP11DisplayController::onDpuWatchTimer);
                    if (fDpuWatchTimer && fWorkLoop->addEventSource(fDpuWatchTimer) == kIOReturnSuccess)
                        fDpuWatchTimer->setTimeoutMS(2000u);
                }
                if (impersonateAppleARMBacklight()) {
                    publishCoreBrightnessContract(fState.current_bl_12bit);
                    publishStats();
                    gSp11Display = this;
                    fRegistered = true;
                    registerService();
                    IOLog(DISP_LOG "CoreBrightness contract published as AppleARMBacklight\n");
                    return true;
                }
                /* AppleARMPlatform may not have registered AppleARMBacklight yet during
                 * early sheng_pmgr_run(); retry on fWorkLoop before registerService() so
                 * backlight-control=true is never published without conformance (int-236). */
                gSp11Display = this;
                fAttachTimer->setTimeoutMS(kSp11AttachRetryMs);
                IOLog(DISP_LOG "deferring AppleARMBacklight registration until AppleARMPlatform loads\n");
                return true;
            }
            IOLog(DISP_LOG "backlight-control=1 workloop setup failed; registering without backlight contract\n");
        }
    } else {
        IOLog(DISP_LOG "DP3_AUX DPCD backlight probe failed rc=%d intr=0x%08x\n",
              bl_rc, fState.bl_last_intr);
    }

    publishStats();
    gSp11Display = this;
    fRegistered = true;
    registerService();
    return true;
}

void SP11DisplayController::auditDpuPipelineAndSmmu()
{
    /* Strictly read-only hardware inventory of Hamoa DPU 9.2 active SSPP pipes
     * (VIG0..3, DMA0..5) + CTL_0 + APPS_SMMU (0x15000000) SID 0x1c00/0x1c02 so
     * zero-copy scanout (dpu-scanout=2) can be engineered from observed hardware. */
    constexpr uint64_t kMdpBase = 0x0AE01000ULL;
    constexpr uint64_t kMdpSpan = 0x00040000ULL;
    if (IOMemoryDescriptor *d = IOMemoryDescriptor::withPhysicalAddress(kMdpBase, kMdpSpan, kIODirectionIn)) {
        if (IOMemoryMap *m = d->map(kIOMapInhibitCache)) {
            auto *va = reinterpret_cast<volatile const uint32_t *>(m->getVirtualAddress());
            auto rd = [va](uint32_t off) -> uint32_t {
                uint32_t v = va[off >> 2];
                __asm__ volatile("dmb ld" ::: "memory");
                return v;
            };
            static const struct { const char *name; uint32_t off; } kPipes[] = {
                {"VIG0", 0x04000u}, {"VIG1", 0x06000u}, {"VIG2", 0x08000u}, {"VIG3", 0x0A000u},
                {"DMA0", 0x24000u}, {"DMA1", 0x26000u}, {"DMA2", 0x28000u}, {"DMA3", 0x2A000u},
                {"DMA4", 0x2C000u}, {"DMA5", 0x2E000u},
            };
            char pbuf[768];
            size_t pos = static_cast<size_t>(snprintf(
                pbuf, sizeof(pbuf),
                "ctl0:l0=%08x,l1=%08x,fl=%08x,ia=%08x,m3d=%08x,fp=%08x,pa=%08x",
                rd(0x15000u), rd(0x15004u), rd(0x15018u), rd(0x150F4u),
                rd(0x150E4u), rd(0x150FCu), rd(0x1512Cu)));
            for (const auto &p : kPipes) {
                uint32_t srcSz = rd(p.off + 0x00u);
                uint32_t outSz = rd(p.off + 0x08u);
                uint32_t addr0 = rd(p.off + 0x14u);
                uint32_t stride = rd(p.off + 0x24u);
                uint32_t fmt = rd(p.off + 0x30u);
                if (srcSz != 0u || outSz != 0u || addr0 != 0u) {
                    int w = snprintf(pbuf + pos, sizeof(pbuf) - pos,
                                     " | %s@%x:sz=%08x,out=%08x,a0=%08x,st=%08x,fmt=%08x",
                                     p.name, p.off, srcSz, outSz, addr0, stride, fmt);
                    if (w > 0)
                        pos += (static_cast<size_t>(w) < sizeof(pbuf) - pos) ? static_cast<size_t>(w) : (sizeof(pbuf) - pos - 1u);
                }
            }
            setProperty("SP11DpuPipes", pbuf);
            IOLog(DISP_LOG "DPU audit: %s\n", pbuf);
            m->release();
        }
        d->release();
    }

    constexpr uint64_t kSmmuBase = SP11_APPS_SMMU_BASE;
    constexpr uint64_t kSmmuSpan = 0x00100000ULL;
    if (IOMemoryDescriptor *d = IOMemoryDescriptor::withPhysicalAddress(kSmmuBase, kSmmuSpan, kIODirectionIn)) {
        if (IOMemoryMap *m = d->map(kIOMapInhibitCache)) {
            auto *va = reinterpret_cast<volatile const uint32_t *>(m->getVirtualAddress());
            auto rd = [va](uint32_t off) -> uint32_t {
                uint32_t v = va[off >> 2];
                __asm__ volatile("dmb ld" ::: "memory");
                return v;
            };
            uint32_t cr0 = rd(0x000u);
            uint32_t idr0 = rd(0x020u);
            uint32_t idr1 = rd(0x024u);
            uint32_t numSmrg = idr0 & 0xFFu;
            uint32_t numCb = idr1 & 0xFFu;
            uint32_t pgShift = (idr1 & (1u << 31)) ? 16u : 12u;
            uint32_t numPages = 1u << (((idr1 >> 28) & 7u) + 1u);
            uint32_t cbBase = numPages << pgShift;
            char sbuf[768];
            size_t pos = static_cast<size_t>(snprintf(
                sbuf, sizeof(sbuf),
                "cr0=%08x idr0=%08x idr1=%08x smrg=%u cb=%u cbBase=%x",
                cr0, idr0, idr1, numSmrg, numCb, cbBase));
            for (uint32_t i = 0u; i < numSmrg && i < 128u; i++) {
                uint32_t smr = rd(0x800u + i * 4u);
                if (!(smr & (1u << 31)))
                    continue;
                uint32_t id = smr & 0x7FFFu;
                uint32_t mask = (smr >> 16) & 0x7FFFu;
                bool match1c00 = ((0x1c00u & ~mask) == (id & ~mask));
                bool match1c02 = ((0x1c02u & ~mask) == (id & ~mask));
                if (!match1c00 && !match1c02)
                    continue;
                uint32_t s2cr = rd(0xC00u + i * 4u);
                uint32_t type = (s2cr >> 16) & 3u;
                uint32_t cb = s2cr & 0xFFu;
                uint32_t cbar = (cb < numCb) ? rd(0x1000u + cb * 4u) : 0u;
                uint32_t sctlr = 0u, ttbr0Lo = 0u, ttbr0Hi = 0u, tcr = 0u, fsr = 0u;
                uint32_t cbOff = cbBase + (cb << pgShift);
                if (cb < numCb && cbOff + 0x100u <= kSmmuSpan) {
                    sctlr = rd(cbOff + 0x00u);
                    ttbr0Lo = rd(cbOff + 0x20u);
                    ttbr0Hi = rd(cbOff + 0x24u);
                    tcr = rd(cbOff + 0x30u);
                    fsr = rd(cbOff + 0x58u);
                }
                int w = snprintf(sbuf + pos, sizeof(sbuf) - pos,
                                 " | smr[%u]=%08x(id=%x,m=%x) s2cr=%08x(t=%u,cb=%u) cbar=%08x sctlr=%08x ttbr0=%08x_%08x tcr=%08x fsr=%08x",
                                 i, smr, id, mask, s2cr, type, cb, cbar, sctlr, ttbr0Hi, ttbr0Lo, tcr, fsr);
                if (w > 0)
                    pos += (static_cast<size_t>(w) < sizeof(sbuf) - pos) ? static_cast<size_t>(w) : (sizeof(sbuf) - pos - 1u);
            }
            setProperty("SP11DpuSmmu", sbuf);
            IOLog(DISP_LOG "SMMU audit: %s\n", sbuf);
            m->release();
        }
        d->release();
    }
}

/* Hamoa APPS_SMMU CB2 zero-copy DPU scanout translation state consumed by NativeLegacyDisplay. */
extern "C" {
volatile uint32_t sp11_dpu_smmu_state = 0u;
}

static constexpr uint32_t kDpuSmmuFaultMask = 0xC00001FEu;
static IOMemoryDescriptor *gDpuSmmuDesc = nullptr;
static IOMemoryMap *gDpuSmmuMap = nullptr;
static IOBufferMemoryDescriptor *gDpuTableDesc = nullptr;
static uint64_t *gDpuTables = nullptr;
static IOLock *gDpuSmmuLock = nullptr;
static volatile uint32_t gDpuMapCalls = 0u;
static volatile uint32_t gDpuMapFails = 0u;
static volatile uint32_t gDpuLastCount = 0u;
static volatile uint64_t gDpuLastPa0 = 0ULL;
static volatile uint32_t gDpuLastFsr = 0u;
static volatile uint32_t gDpuLastFar = 0u;
static volatile uint32_t gDpuLastFsynr = 0u;

static inline uint32_t smmuRd32(volatile uint8_t *base, uint32_t off)
{
    uint32_t v = *reinterpret_cast<volatile const uint32_t *>(base + off);
    __asm__ volatile("dmb ld" ::: "memory");
    return v;
}

static inline void smmuWr32(volatile uint8_t *base, uint32_t off, uint32_t val)
{
    *reinterpret_cast<volatile uint32_t *>(base + off) = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

static void smmuCleanRange(const void *start, size_t len)
{
    for (size_t off = 0u; off < len; off += 64u)
        __asm__ volatile("dc civac, %0" :: "r"(static_cast<const uint8_t *>(start) + off) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
}

static bool smmuTlbFlush(volatile uint8_t *cb)
{
    smmuWr32(cb, 0x618u, 0u); /* TLBIALL */
    smmuWr32(cb, 0x7F0u, 0u); /* TLBSYNC */
    for (uint32_t spin = 0u; spin < 100000u; spin++) {
        if ((smmuRd32(cb, 0x7F4u) & 1u) == 0u)
            return true;
    }
    return false;
}

void SP11DisplayController::armDpuSmmuScanout()
{
    if (gDpuTables)
        return;

    constexpr uint64_t kSmmuSpan = 0x00100000ULL;
    IOMemoryDescriptor *sdesc = IOMemoryDescriptor::withPhysicalAddress(
        SP11_APPS_SMMU_BASE, kSmmuSpan, kIODirectionInOut);
    IOMemoryMap *smap = sdesc ? sdesc->map(kIOMapInhibitCache) : nullptr;
    if (!sdesc || !smap) {
        if (smap) smap->release();
        if (sdesc) sdesc->release();
        sp11_dpu_smmu_state = 0xDEAD0001u;
        setProperty("SP11DpuSmmuScanout", "fail=map");
        return;
    }
    auto *smmu = reinterpret_cast<volatile uint8_t *>(smap->getVirtualAddress());

    uint32_t idr0 = smmuRd32(smmu, 0x020u);
    uint32_t idr1 = smmuRd32(smmu, 0x024u);
    uint32_t numSmrg = idr0 & 0xFFu;
    uint32_t numCb = idr1 & 0xFFu;
    uint32_t pgShift = (idr1 & (1u << 31)) ? 16u : 12u;
    uint32_t numPages = 1u << (((idr1 >> 28) & 7u) + 1u);
    uint32_t cbBase = numPages << pgShift;

    uint32_t bank = 0xFFFFFFFFu;
    for (uint32_t i = 0u; i < numSmrg && i < 128u; i++) {
        uint32_t smr = smmuRd32(smmu, 0x800u + i * 4u);
        if (!(smr & (1u << 31))) continue;
        uint32_t id = smr & 0x7FFFu;
        uint32_t mask = (smr >> 16) & 0x7FFFu;
        if ((0x1C00u & ~mask) != (id & ~mask)) continue;
        uint32_t s2cr = smmuRd32(smmu, 0xC00u + i * 4u);
        if (((s2cr >> 16) & 3u) == 0u) {
            bank = s2cr & 0xFFu;
            break;
        }
    }

    uint32_t cbOff = (bank < numCb) ? (cbBase + (bank << pgShift)) : 0u;
    if (bank >= numCb || cbOff + 0x1000u > kSmmuSpan) {
        smap->release(); sdesc->release();
        sp11_dpu_smmu_state = 0xDEAD0001u;
        setProperty("SP11DpuSmmuScanout", "fail=nobank");
        return;
    }

    uint32_t cbar = smmuRd32(smmu, 0x1000u + bank * 4u);
    uint32_t oldCba2r = smmuRd32(smmu, 0x1800u + bank * 4u);
    volatile uint8_t *cb = smmu + cbOff;
    uint32_t oldSctlr = smmuRd32(cb, 0x000u);
    if (((cbar >> 16) & 3u) != 1u || (oldSctlr & 1u) != 0u) {
        char msg[128];
        snprintf(msg, sizeof(msg), "fail=precond bank=%u cbar=%08x sctlr=%08x cba2r=%08x",
                 bank, cbar, oldSctlr, oldCba2r);
        setProperty("SP11DpuSmmuScanout", msg);
        smap->release(); sdesc->release();
        sp11_dpu_smmu_state = 0xDEAD0001u;
        return;
    }

    IOBufferMemoryDescriptor *tdesc = IOBufferMemoryDescriptor::inTaskWithOptions(
        kernel_task,
        static_cast<IOOptionBits>(kIODirectionInOut) |
        static_cast<IOOptionBits>(kIOMemoryPhysicallyContiguous) |
        static_cast<IOOptionBits>(kIOMemoryMapperNone),
        SP11_DPU_SMMU_TABLE_BYTES, 4096u);
    IOLock *lock = IOLockAlloc();
    if (!tdesc || !lock) {
        if (tdesc) tdesc->release();
        if (lock) IOLockFree(lock);
        smap->release(); sdesc->release();
        sp11_dpu_smmu_state = 0xDEAD0002u;
        setProperty("SP11DpuSmmuScanout", "fail=alloc");
        return;
    }

    auto *l1 = static_cast<uint64_t *>(tdesc->getBytesNoCopy());
    uint64_t tablePa = tdesc->getPhysicalSegment(0, nullptr, kIOMemoryMapperNone);
    if (!sp11_dpu_smmu_init_l1(l1, tablePa)) {
        tdesc->release(); IOLockFree(lock);
        smap->release(); sdesc->release();
        sp11_dpu_smmu_state = 0xDEAD0002u;
        setProperty("SP11DpuSmmuScanout", "fail=init");
        return;
    }
    smmuCleanRange(l1, SP11_DPU_SMMU_TABLE_BYTES);

    uint32_t oldTtbr0Lo = smmuRd32(cb, 0x020u);
    uint32_t oldTtbr0Hi = smmuRd32(cb, 0x024u);
    uint32_t oldTcr2    = smmuRd32(cb, 0x010u);
    uint32_t oldTcr     = smmuRd32(cb, 0x030u);
    uint32_t oldMair0   = smmuRd32(cb, 0x038u);

    /* Ensure AArch64 4 KiB translation format (CBA2R.VA64 = 1) when clear. */
    if ((oldCba2r & 1u) == 0u)
        smmuWr32(smmu, 0x1800u + bank * 4u, oldCba2r | 1u);
    uint32_t curCba2r = smmuRd32(smmu, 0x1800u + bank * 4u);

    smmuWr32(cb, 0x020u, static_cast<uint32_t>(tablePa));
    smmuWr32(cb, 0x024u, static_cast<uint32_t>(tablePa >> 32));
    /* TCR2: 48-bit PA (5) + SEP=7 so addresses with bit 31 set (0xE4800000) stay in TTBR0. */
    smmuWr32(cb, 0x010u, 5u | (7u << 15));
    /* TCR: T0SZ=32, EPD1=1 (no TTBR1), 4 KiB granule, non-cacheable walks. */
    smmuWr32(cb, 0x030u, 32u | (1u << 23));
    smmuWr32(cb, 0x038u, 0x44u);

    auto rollback = [&](uint32_t why, const char *reason, uint32_t fsr, uint32_t farLo, uint32_t fsynr) {
        smmuWr32(cb, 0x000u, oldSctlr);
        __asm__ volatile("dsb sy; isb" ::: "memory");
        smmuWr32(cb, 0x020u, oldTtbr0Lo);
        smmuWr32(cb, 0x024u, oldTtbr0Hi);
        smmuWr32(cb, 0x010u, oldTcr2);
        smmuWr32(cb, 0x030u, oldTcr);
        smmuWr32(cb, 0x038u, oldMair0);
        if ((oldCba2r & 1u) == 0u)
            smmuWr32(smmu, 0x1800u + bank * 4u, oldCba2r);
        uint32_t f = smmuRd32(cb, 0x058u);
        if (f & (1u << 30)) smmuWr32(cb, 0x008u, 1u); /* RESUME terminate */
        if (f & kDpuSmmuFaultMask) smmuWr32(cb, 0x058u, f);
        (void)smmuTlbFlush(cb);
        char msg[224];
        snprintf(msg, sizeof(msg),
                 "rollback=%s bank=%u cba2r=%08x->%08x fsr=%08x far=%08x fsynr=%08x",
                 reason, bank, oldCba2r, curCba2r, fsr, farLo, fsynr);
        setProperty("SP11DpuSmmuScanout", msg);
        IOLog(DISP_LOG "DPU SMMU %s\n", msg);
        tdesc->release(); IOLockFree(lock);
        smap->release(); sdesc->release();
        sp11_dpu_smmu_state = why;
    };

    uint32_t rbTtbr = smmuRd32(cb, 0x020u);
    uint32_t rbTcr  = smmuRd32(cb, 0x030u);
    if (rbTtbr != static_cast<uint32_t>(tablePa) || rbTcr != (32u | (1u << 23))) {
        rollback(0xDEAD0003u, "ro_bank", rbTtbr, rbTcr, curCba2r);
        return;
    }
    if (!smmuTlbFlush(cb)) {
        rollback(0xDEAD0004u, "tlbsync", 0u, 0u, 0u);
        return;
    }

    /* Clear any stale pre-existing fault bits before enabling Stage-1 M=1 (CFRE/CFIE, no stall). */
    uint32_t preFsr = smmuRd32(cb, 0x058u);
    if (preFsr & kDpuSmmuFaultMask)
        smmuWr32(cb, 0x058u, preFsr);
    smmuWr32(cb, 0x000u, 1u | (1u << 5) | (1u << 6));
    __asm__ volatile("dsb sy; isb" ::: "memory");

    /* Watch live 120 Hz UEFI GOP fetches for 50 ms (~6 frames); roll back on first fault. */
    uint32_t fsr = 0u;
    for (uint32_t us = 0u; us < 50000u; us += 500u) {
        fsr = smmuRd32(cb, 0x058u);
        if (fsr & kDpuSmmuFaultMask) {
            rollback(0xDEAD0005u, "fault", fsr, smmuRd32(cb, 0x060u), smmuRd32(cb, 0x068u));
            return;
        }
        IODelay(500u);
    }

    gDpuSmmuDesc = sdesc;
    gDpuSmmuMap = smap;
    gDpuTableDesc = tdesc;
    gDpuTables = l1;
    gDpuCbVa = cb;
    gDpuSmmuLock = lock;
    __atomic_store_n(&sp11_dpu_smmu_state, 0x80000000u | bank, __ATOMIC_RELEASE);

    char msg[192];
    snprintf(msg, sizeof(msg),
             "armed bank=%u pa=0x%llx cba2r=%08x->%08x fsr=%08x",
             bank, static_cast<unsigned long long>(tablePa), oldCba2r, curCba2r, fsr);
    setProperty("SP11DpuSmmuScanout", msg);
    IOLog(DISP_LOG "DPU SMMU %s\n", msg);
}

extern "C" uint32_t sp11_dpu_smmu_map(unsigned slot, const uint64_t *pages, unsigned count)
{
    if (!gDpuTables || !gDpuCbVa || !gDpuSmmuLock) {
        __atomic_fetch_add(const_cast<uint32_t *>(&gDpuMapFails), 1u, __ATOMIC_RELAXED);
        return 0u;
    }
    IOLockLock(gDpuSmmuLock);
    uint32_t iova = sp11_dpu_smmu_map_slot(gDpuTables, slot, pages, count);
    bool synced = false;
    if (iova != 0u) {
        uint64_t *l3 = gDpuTables + 1024u + static_cast<size_t>(slot) * SP11_DPU_SMMU_SLOT_TABLES * 512u;
        smmuCleanRange(l3, SP11_DPU_SMMU_SLOT_TABLES * 4096u);
        synced = smmuTlbFlush(gDpuCbVa);
    }
    uint32_t fsr = smmuRd32(gDpuCbVa, 0x058u);
    uint32_t farLo = smmuRd32(gDpuCbVa, 0x060u);
    uint32_t fsynr = smmuRd32(gDpuCbVa, 0x068u);
    IOLockUnlock(gDpuSmmuLock);

    uint32_t calls = __atomic_fetch_add(const_cast<uint32_t *>(&gDpuMapCalls), 1u, __ATOMIC_RELAXED) + 1u;
    if (!synced)
        __atomic_fetch_add(const_cast<uint32_t *>(&gDpuMapFails), 1u, __ATOMIC_RELAXED);
    gDpuLastCount = count;
    gDpuLastPa0 = (pages && count > 0u) ? pages[0] : 0ULL;
    gDpuLastFsr = fsr;
    gDpuLastFar = farLo;
    gDpuLastFsynr = fsynr;
    if (gSp11Display && (calls <= 8u || (fsr & kDpuSmmuFaultMask) != 0u || (calls & 31u) == 0u)) {
        char mbuf[224];
        snprintf(mbuf, sizeof(mbuf),
                 "calls=%u fails=%u slot=%u cnt=%u pa0=0x%llx iova=0x%x fsr=%08x far=%08x fsynr=%08x",
                 calls, gDpuMapFails, slot, count,
                 static_cast<unsigned long long>(gDpuLastPa0), synced ? iova : 0u,
                 fsr, farLo, fsynr);
        gSp11Display->setProperty("SP11DpuSmmuLive", mbuf);
    }
    return synced ? iova : 0u;
}

void SP11DisplayController::onDpuWatchTimer(OSObject *owner, IOTimerEventSource *sender)
{
    auto *self = static_cast<SP11DisplayController *>(owner);
    if (!self || !gDpuCbVa) return;
    uint32_t fsr = smmuRd32(gDpuCbVa, 0x058u);
    uint32_t farLo = smmuRd32(gDpuCbVa, 0x060u);
    uint32_t fsynr = smmuRd32(gDpuCbVa, 0x068u);
    uint32_t ctlFl = self->fCtl0 ? *reinterpret_cast<volatile const uint32_t *>(self->fCtl0 + 0x18u) : 0xFFFFFFFFu;
    uint32_t vig0A0 = 0u, vig1A0 = 0u, vig0St = 0u;
    if (IOMemoryDescriptor *d = IOMemoryDescriptor::withPhysicalAddress(0x0AE05000ULL, 0x3000ULL, kIODirectionIn)) {
        if (IOMemoryMap *m = d->map(kIOMapInhibitCache)) {
            auto *v = reinterpret_cast<volatile const uint32_t *>(m->getVirtualAddress());
            vig0A0 = v[0x0014u >> 2];
            vig0St = v[0x0024u >> 2];
            vig1A0 = v[0x2014u >> 2];
            m->release();
        }
        d->release();
    }
    char wbuf[256];
    snprintf(wbuf, sizeof(wbuf),
             "calls=%u fails=%u cnt=%u pa0=0x%llx fsr=%08x far=%08x fsynr=%08x vig0=%08x/%04x vig1=%08x ctlfl=%08x",
             gDpuMapCalls, gDpuMapFails, gDpuLastCount,
             static_cast<unsigned long long>(gDpuLastPa0),
             fsr, farLo, fsynr, vig0A0, vig0St & 0xFFFFu, vig1A0, ctlFl);
    self->setProperty("SP11DpuSmmuLive", wbuf);
    if (sender) sender->setTimeoutMS(2000u);
}

void SP11DisplayController::loadArmPlatformThread(void *, wait_result_t)
{
    thread_set_thread_name(current_thread(), "sp11-bl-load");
    (void)OSKextLoadKextWithIdentifier("com.apple.driver.AppleARMPlatform");
    thread_terminate(current_thread());
}

void SP11DisplayController::onAttachTimer(OSObject *owner, IOTimerEventSource *sender)
{
    auto *self = static_cast<SP11DisplayController *>(owner);
    if (!self || self->fRegistered)
        return;
    self->fAttachTries++;
    if (self->impersonateAppleARMBacklight()) {
        self->publishCoreBrightnessContract(self->fState.current_bl_12bit);
        self->publishStats();
        self->fRegistered = true;
        self->registerService();
        IOLog(DISP_LOG "CoreBrightness contract published as AppleARMBacklight (try=%u)\n",
              self->fAttachTries);
        return;
    }
    if (self->fAttachTries == 4u && !self->fKextLoadKicked) {
        self->fKextLoadKicked = true;
        thread_t t = nullptr;
        if (kernel_thread_start(loadArmPlatformThread, nullptr, &t) == KERN_SUCCESS)
            thread_deallocate(t);
    }
    if (self->fAttachTries < kSp11AttachMaxTries) {
        sender->setTimeoutMS(kSp11AttachRetryMs);
        return;
    }
    IOLog(DISP_LOG "AppleARMBacklight metaclass unavailable after %u tries; registering without backlight contract\n",
          self->fAttachTries);
    self->publishStats();
    self->fRegistered = true;
    self->registerService();
}

void SP11DisplayController::publishStats()
{
    OSDictionary *d = OSDictionary::withCapacity(20);
    if (!d)
        return;
    auto put = [d](const char *key, uint64_t val) {
        if (OSNumber *n = OSNumber::withNumber(val, 32)) {
            d->setObject(key, n);
            n->release();
        }
    };
    put("DpuVersion", fState.hw_version);
    put("RefreshHz", fState.current_hz);
    put("BlReady", fBlReady ? 1u : 0u);
    put("BlProbeRc", (uint32_t)fState.bl_probe_rc);
    put("BlBits", fState.bl_bits);
    put("BlMax", fState.bl_max);
    put("BlFloor", fState.bl_floor);
    put("BlModeReg", fState.bl_mode_orig);
    put("BlCap00D", fState.bl_cap00d);
    put("BlCaps700", fState.bl_caps700);
    put("BlRegs721Lo", fState.bl_regs721_lo);
    put("BlRegs725Hi", fState.bl_regs725_hi);
    put("BlRegs734", fState.bl_regs734);
    put("BlLastIntr", fState.bl_last_intr);
    put("BlLevel", fState.current_bl_12bit);
    put("BlImpersonated", __atomic_load_n(&gImpersonating, __ATOMIC_ACQUIRE) ? 1u : 0u);
    put("BlRequests", fBlRequests);
    put("BlWrites", fBlWrites);
    put("BlErrors", fBlErrors);
    setProperty("SP11DisplayStats", d);
    d->release();
}

uint32_t SP11DisplayController::levelForNits(int32_t fixed16, uint32_t blMax, uint32_t blFloor)
{
    if (blMax == 0u) return 0u;
    uint32_t lo = blFloor ? blFloor : 1u;
    /* Never write 0 to the OLED panel on a low/zero-nit init request; clamp to the 2% floor. */
    if (fixed16 <= 0) return lo;
    uint64_t scale = (uint64_t)kSp11MaxNits << 16;
    uint64_t scaled = ((uint64_t)(uint32_t)fixed16 * blMax + scale / 2u) / scale;
    if (scaled < lo) return lo;
    return scaled > blMax ? blMax : (uint32_t)scaled;
}

void SP11DisplayController::publishBrightness(uint32_t level)
{
    uint32_t blMax = fState.bl_max ? fState.bl_max : SP11_DPCD_BL_MAX_12BIT;
    if (level > blMax) level = blMax;
    OSDictionary *brightness = OSDictionary::withCapacity(3);
    OSDictionary *milliNits = OSDictionary::withCapacity(3);
    OSDictionary *params = OSDictionary::withCapacity(2);
    OSNumber *nMin = OSNumber::withNumber(0ULL, 32);
    OSNumber *nMax = OSNumber::withNumber((uint64_t)blMax, 32);
    OSNumber *nCur = OSNumber::withNumber((uint64_t)level, 32);
    OSNumber *mMin = OSNumber::withNumber((uint64_t)kSp11MinNits * 1000ULL, 32);
    OSNumber *mMax = OSNumber::withNumber((uint64_t)kSp11MaxNits * 1000ULL, 32);
    OSNumber *mCur = OSNumber::withNumber((uint64_t)level * kSp11MaxNits * 1000ULL / blMax, 32);
    if (brightness && milliNits && params && nMin && nMax && nCur && mMin && mMax && mCur) {
        brightness->setObject("min", nMin);
        brightness->setObject("max", nMax);
        brightness->setObject("value", nCur);
        milliNits->setObject("min", mMin);
        milliNits->setObject("max", mMax);
        milliNits->setObject("value", mCur);
        params->setObject("brightness", brightness);
        params->setObject("BrightnessMilliNits", milliNits);
        setProperty("IODisplayParameters", params);
    }
    OSSafeReleaseNULL(nMin); OSSafeReleaseNULL(nMax); OSSafeReleaseNULL(nCur);
    OSSafeReleaseNULL(mMin); OSSafeReleaseNULL(mMax); OSSafeReleaseNULL(mCur);
    OSSafeReleaseNULL(brightness); OSSafeReleaseNULL(milliNits); OSSafeReleaseNULL(params);
}

void SP11DisplayController::publishCoreBrightnessContract(uint32_t level)
{
    setProperty("NativeSandboxGrantProcess", "backboardd,WindowServer,corebrightnessd");
    setProperty("backlight-control", kOSBooleanTrue);
    const uint8_t force = 1u;
    if (OSData *d = OSData::withBytes(&force, sizeof(force))) {
        setProperty("force-brightness-control", d);
        d->release();
    }
    const int32_t table[3] = {(int32_t)(kSp11MinNits << 16), (int32_t)(kSp11MidNits << 16), (int32_t)(kSp11MaxNits << 16)};
    if (OSData *mt = OSData::withBytes(table, sizeof(table))) {
        setProperty("backlight-marketing-table", mt);
        mt->release();
    }
    if (OSData *lmax = OSData::withBytes(&table[2], sizeof(table[2]))) {
        setProperty("LmaxProduct", lmax);
        lmax->release();
    }
    setProperty("LminProduct", kSp11MinNits, 32);
    setProperty("LmidProduct", kSp11MidNits, 32);
    if (OSDictionary *cal = OSDictionary::withCapacity(6)) {
        const struct { const char *k; uint32_t v; } f[6] = {
            {"lMinProduct", kSp11MinNits}, {"lMidProduct", kSp11MidNits}, {"lMaxProduct", kSp11MaxNits},
            {"lMinPanel", kSp11MinNits},   {"lMidPanel", kSp11MidNits},   {"lMaxPanel", kSp11MaxNits},
        };
        for (const auto &it : f) {
            if (OSNumber *n = OSNumber::withNumber((uint64_t)it.v << 16, 32)) {
                cal->setObject(it.k, n);
                n->release();
            }
        }
        setProperty("backlight-calibration-parameters", cal);
        cal->release();
    }
    publishBrightness(level);
}

void SP11DisplayController::applyHardwareBacklight(uint32_t level)
{
    if (!fBlReady || fState.bl_max == 0u)
        return;
    if (level > fState.bl_max)
        level = fState.bl_max;
    if (level == fState.current_bl_12bit)
        return;
    int rc = sp11_disp_set_backlight_12bit(&fState, level);
    if (rc == SP11_DISP_OK) {
        fBlWrites++;
    } else {
        fBlErrors++;
        IOLog("SP11Display: DPCD backlight write failed (req=%u/%u rc=%d); resyncing hardware state\n",
              level, fState.bl_max, rc);
        (void)sp11_disp_probe_backlight(&fState);
        publishBrightness(fState.current_bl_12bit);
    }
    publishStats();
}

void SP11DisplayController::onFadeTimer(OSObject *owner, IOTimerEventSource *sender)
{
    auto *self = static_cast<SP11DisplayController *>(owner);
    if (!self || !self->fBlReady)
        return;
    uint64_t now = mach_absolute_time();
    uint64_t elapsed = (now >= self->fFadeStart) ? (now - self->fFadeStart) : 0ULL;
    uint32_t next = self->fFadeTo;
    if (self->fFadePeriod > 0ULL && elapsed < self->fFadePeriod) {
        int64_t delta = (int64_t)self->fFadeTo - (int64_t)self->fFadeFrom;
        next = (uint32_t)((int64_t)self->fFadeFrom + (delta * (int64_t)elapsed) / (int64_t)self->fFadePeriod);
    }
    self->applyHardwareBacklight(next);
    if (next != self->fFadeTo)
        sender->setTimeoutMS(kSp11FadeStepMs);
}

void SP11DisplayController::onBacklightTimer(OSObject *owner, IOTimerEventSource *)
{
    auto *self = static_cast<SP11DisplayController *>(owner);
    if (!self || !self->fBlReady || self->fState.bl_max == 0u)
        return;
    uint64_t req = __atomic_exchange_n(&self->fPendingReq, 0ULL, __ATOMIC_ACQ_REL);
    if (!(req >> 63))
        return;
    uint32_t goal = (uint32_t)((req >> 16) & 0xFFFFu);
    uint32_t fadeMs = (uint32_t)(req & 0xFFFFu);
    if (goal > self->fState.bl_max)
        goal = self->fState.bl_max;
    if (self->fFadeTimer)
        self->fFadeTimer->cancelTimeout();
    if (fadeMs == 0u || !self->fFadeTimer) {
        self->applyHardwareBacklight(goal);
        return;
    }
    self->fFadeFrom = self->fState.current_bl_12bit;
    self->fFadeTo = goal;
    self->fFadeStart = mach_absolute_time();
    self->fFadePeriod = 0ULL;
    nanoseconds_to_absolutetime((uint64_t)fadeMs * NSEC_PER_MSEC, &self->fFadePeriod);
    onFadeTimer(self, self->fFadeTimer);
}

IOReturn SP11DisplayController::setProperties(OSObject *properties)
{
    OSDictionary *dict = OSDynamicCast(OSDictionary, properties);
    if (!dict)
        return kIOReturnBadArgument;
    if (!fBlReady || fState.bl_max == 0u)
        return kIOReturnSuccess;
    uint32_t goal = fState.current_bl_12bit;
    uint32_t fadeMs = 0u;
    bool have = false;
    if (OSNumber *nits = OSDynamicCast(OSNumber, dict->getObject("brightness-nits"))) {
        goal = levelForNits((int32_t)nits->unsigned32BitValue(), fState.bl_max, fState.bl_floor);
        have = true;
    } else if (OSNumber *brt = OSDynamicCast(OSNumber, dict->getObject("brightness"))) {
        int32_t v = (int32_t)brt->unsigned32BitValue();
        uint32_t u = (v <= 0) ? fState.bl_floor : (uint32_t)v;
        if (u < fState.bl_floor) u = fState.bl_floor;
        if (u > fState.bl_max) u = fState.bl_max;
        goal = u;
        if (OSNumber *fp = OSDynamicCast(OSNumber, dict->getObject("FadePeriod"))) {
            uint64_t ms = ((uint64_t)fp->unsigned32BitValue() * 1000ULL) >> 16;
            if (ms > 5000ULL) ms = 5000ULL;
            fadeMs = (uint32_t)ms;
        }
        have = true;
    }
    if (!have)
        return kIOReturnSuccess;
    fBlRequests++;
    __atomic_store_n(&fPendingReq,
                     (1ULL << 63) | ((uint64_t)(goal & 0xFFFFu) << 16) | (uint64_t)(fadeMs & 0xFFFFu),
                     __ATOMIC_RELEASE);
    if (fBlTimer)
        fBlTimer->setTimeoutUS(1);
    /* Mirror requested level immediately so CoreBrightness slider reads back cleanly without lag. */
    publishBrightness(goal);
    return kIOReturnSuccess;
}

int SP11DisplayController::setRefreshHz(uint32_t hz) { return sp11_disp_set_refresh(&fState, hz); }
int SP11DisplayController::setBacklight12Bit(uint32_t level) { return sp11_disp_set_backlight_12bit(&fState, level); }

void SP11DisplayController::stop(IOService *provider)
{
    if (fDpuWatchTimer) fDpuWatchTimer->cancelTimeout();
    if (fAttachTimer) fAttachTimer->cancelTimeout();
    if (fFadeTimer) fFadeTimer->cancelTimeout();
    if (fBlTimer) fBlTimer->cancelTimeout();
    if (gSp11Display == this) gSp11Display = nullptr;
    IOService::stop(provider);
}

void SP11DisplayController::free()
{
    if (fDpuWatchTimer && fWorkLoop) fWorkLoop->removeEventSource(fDpuWatchTimer);
    if (fAttachTimer && fWorkLoop) fWorkLoop->removeEventSource(fAttachTimer);
    if (fFadeTimer && fWorkLoop) fWorkLoop->removeEventSource(fFadeTimer);
    if (fBlTimer && fWorkLoop) fWorkLoop->removeEventSource(fBlTimer);
    OSSafeReleaseNULL(fDpuWatchTimer);
    OSSafeReleaseNULL(fAttachTimer);
    OSSafeReleaseNULL(fFadeTimer);
    OSSafeReleaseNULL(fBlTimer);
    OSSafeReleaseNULL(fWorkLoop);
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
