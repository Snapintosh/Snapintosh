/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa X1E80100) CPUCP SCMI v4 3-Cluster Dynamic CPUFreq Service.
 *
 * Opt-in boot-args:
 *   sp11-cpufreq=0 (default): dormant, zero SCMI/MMIO writes.
 *   sp11-cpufreq=1:           SCMI v4 discovery + read-only LEVEL_GET telemetry.
 *   sp11-cpufreq=2:           SCMI v4 discovery + active 25 ms fastchannel governor.
 *   sp11-cpufreq-cap=<MHz>:   optional per-cluster frequency cap (e.g. 2600).
 *
 * Publishes live SP11CpuFreqStats in IORegistry on /Root/SP11CpuFreqController.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#include <kern/clock.h>
#include <kern/thread.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSString.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sp11_cpufreq_core.h"

/* Optional XNU per-CPU recount idle helper from sp11-cpu-idle-recount.patch. */
extern uint64_t sheng_cpu_idle_mach(int cpu) __attribute__((weak));

/* Shared Hamoa TSENS0..3 live thermal max helpers exported by SP11AdrenoService.cpp. */
extern bool sp11_thermal_get_max_mc(int32_t *out_mc) __attribute__((weak));
extern int32_t sp11_adreno_sample_temp_mc(void) __attribute__((weak));
}

namespace {

constexpr uint32_t kNumCpus = 12u;
constexpr uint32_t kGovPeriodMs = 25u;
constexpr uint32_t kPubPeriodTicks = 40u; /* publish IORegistry snapshot every ~1 s */

struct MappedPage {
    IOMemoryDescriptor *desc = nullptr;
    IOMemoryMap *map = nullptr;
    uint64_t page_pa = 0;
    volatile uint8_t *va = nullptr;

    bool mapRange(uint64_t pa, uint64_t size) {
        page_pa = pa & ~0xFFFULL;
        uint64_t off = pa - page_pa;
        uint64_t len = (off + size + 0xFFFULL) & ~0xFFFULL;
        desc = IOMemoryDescriptor::withPhysicalAddress(page_pa, len, kIODirectionInOut);
        if (!desc) return false;
        map = desc->map(kIOMapInhibitCache);
        if (!map) {
            desc->release();
            desc = nullptr;
            return false;
        }
        va = reinterpret_cast<volatile uint8_t *>(map->getVirtualAddress());
        return va != nullptr;
    }

    void release() {
        if (map) { map->release(); map = nullptr; }
        if (desc) { desc->release(); desc = nullptr; }
        va = nullptr;
        page_pa = 0;
    }
};

struct MmioCtx {
    volatile uint8_t *shm_va = nullptr;
    uint32_t shm_off = 0;
    volatile uint8_t *tx_va = nullptr;
    volatile uint8_t *rx_va = nullptr;
};

static uint32_t mmio_shm_rd32(void *c, uint32_t off)
{
    auto *m = static_cast<MmioCtx *>(c);
    uint32_t v = *reinterpret_cast<volatile uint32_t *>(m->shm_va + m->shm_off + off);
    __asm__ volatile("dmb ld" ::: "memory");
    return v;
}

static void mmio_shm_wr32(void *c, uint32_t off, uint32_t val)
{
    auto *m = static_cast<MmioCtx *>(c);
    *reinterpret_cast<volatile uint32_t *>(m->shm_va + m->shm_off + off) = val;
    __asm__ volatile("dsb st" ::: "memory");
}

static void mmio_tx_wr32(void *c, uint32_t off, uint32_t val)
{
    auto *m = static_cast<MmioCtx *>(c);
    __asm__ volatile("dsb sy" ::: "memory");
    *reinterpret_cast<volatile uint32_t *>(m->tx_va + off) = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

static uint64_t mmio_rx_rd64(void *c, uint32_t off)
{
    auto *m = static_cast<MmioCtx *>(c);
    uint64_t v = *reinterpret_cast<volatile uint64_t *>(m->rx_va + off);
    __asm__ volatile("dmb ld" ::: "memory");
    return v;
}

static void mmio_rx_wr64(void *c, uint32_t off, uint64_t val)
{
    auto *m = static_cast<MmioCtx *>(c);
    *reinterpret_cast<volatile uint64_t *>(m->rx_va + off) = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

static void mmio_delay_us(void *, uint32_t us)
{
    IODelay(us);
}

static uint32_t rd32_pa(const MappedPage &mp, uint64_t pa)
{
    uint32_t v = *reinterpret_cast<volatile uint32_t *>(mp.va + (pa - mp.page_pa));
    __asm__ volatile("dmb ld" ::: "memory");
    return v;
}

static void wr32_pa(const MappedPage &mp, uint64_t pa, uint32_t val)
{
    *reinterpret_cast<volatile uint32_t *>(mp.va + (pa - mp.page_pa)) = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

static void ring_fc_doorbell(const MappedPage &mp, const sp11_cpufreq_fc &fc)
{
    if (!fc.has_doorbell || !mp.va)
        return;
    volatile uint8_t *p = mp.va + (fc.db_addr - mp.page_pa);
    if (fc.db_width == 8u) {
        volatile uint64_t *r = reinterpret_cast<volatile uint64_t *>(p);
        uint64_t v = (*r & fc.db_preserve) | fc.db_set;
        *r = v;
    } else if (fc.db_width == 4u) {
        volatile uint32_t *r = reinterpret_cast<volatile uint32_t *>(p);
        uint32_t v = (*r & static_cast<uint32_t>(fc.db_preserve)) |
                     static_cast<uint32_t>(fc.db_set);
        *r = v;
    } else if (fc.db_width == 2u) {
        volatile uint16_t *r = reinterpret_cast<volatile uint16_t *>(p);
        uint16_t v = (*r & static_cast<uint16_t>(fc.db_preserve)) |
                     static_cast<uint16_t>(fc.db_set);
        *r = v;
    } else {
        volatile uint8_t *r = p;
        uint8_t v = (*r & static_cast<uint8_t>(fc.db_preserve)) |
                    static_cast<uint8_t>(fc.db_set);
        *r = v;
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

} /* namespace */

class SP11CpuFreqController : public IOService {
    OSDeclareDefaultStructors(SP11CpuFreqController);

public:
    bool start(IOService *provider) override;
    void runInitThread();
    void onTick();

private:
    uint32_t mode_ = 0;
    int discoverRc_ = 0;
    uint32_t tickCount_ = 0;
    uint32_t writes_ = 0;
    int32_t lastDieMc_ = 0;
    uint32_t lastCapPct_ = 100;
    bool lastThermValid_ = false;
    bool idleHelperOk_ = false;

    MappedPage shmPage_{};
    MappedPage txPage_{};
    MappedPage rxPage_{};
    MappedPage fcGetPage_[SP11_CPUFREQ_MAX_DOMAINS]{};
    MappedPage fcSetPage_[SP11_CPUFREQ_MAX_DOMAINS]{};
    MappedPage fcDbPage_[SP11_CPUFREQ_MAX_DOMAINS]{};

    sp11_cpufreq_state state_{};
    uint64_t prevWall_ = 0;
    uint64_t prevIdle_[kNumCpus]{};

    IOWorkLoop *wl_ = nullptr;
    IOTimerEventSource *timer_ = nullptr;

    void writeDomainLevel(uint32_t d, uint32_t opp_idx);
    uint32_t readDomainLevel(uint32_t d);
    void publishStats();
};

OSDefineMetaClassAndStructors(SP11CpuFreqController, IOService);

static SP11CpuFreqController *gCpuFreq = nullptr;

static void initThreadEntry(void *param, wait_result_t)
{
    auto *self = static_cast<SP11CpuFreqController *>(param);
    if (self)
        self->runInitThread();
}

static void tickAction(OSObject *owner, IOTimerEventSource *)
{
    auto *self = static_cast<SP11CpuFreqController *>(owner);
    if (self)
        self->onTick();
}

bool SP11CpuFreqController::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;

    uint32_t mode = 0;
    PE_parse_boot_argn("sp11-cpufreq", &mode, sizeof(mode));
    mode_ = mode;

    uint32_t capMhz = 0;
    if (PE_parse_boot_argn("sp11-cpufreq-cap", &capMhz, sizeof(capMhz)) &&
        capMhz >= 800u && capMhz <= 4000u) {
        state_.cap_khz = capMhz * 1000u;
    }

    idleHelperOk_ = (sheng_cpu_idle_mach != nullptr);
    setName("SP11CpuFreqController");
    publishStats();
    registerService();

    if (mode_ == 0u)
        return true;

    thread_t th = nullptr;
    if (kernel_thread_start(initThreadEntry, this, &th) == KERN_SUCCESS && th) {
        thread_deallocate(th);
    } else {
        IOLog("SP11CpuFreq: failed to spawn discovery thread\n");
    }
    return true;
}

void SP11CpuFreqController::runInitThread()
{
    /* Wait 1.5 s so secondary clusters PDP1/PDP2 finish SMP bring-up before SCMI probe. */
    IOSleep(1500);

    if (!shmPage_.mapRange(SP11_CPUCP_SHMEM_BASE, SP11_CPUCP_SHMEM_SIZE) ||
        !txPage_.mapRange(SP11_CPUCP_TX_MBOX_BASE, SP11_CPUCP_TX_MBOX_SIZE) ||
        !rxPage_.mapRange(SP11_CPUCP_RX_MBOX_BASE, SP11_CPUCP_RX_MBOX_SIZE)) {
        discoverRc_ = -100;
        IOLog("SP11CpuFreq: MMIO map failed\n");
        publishStats();
        return;
    }

    MmioCtx mctx{};
    mctx.shm_va = shmPage_.va;
    mctx.shm_off = static_cast<uint32_t>(SP11_CPUCP_SHMEM_BASE - shmPage_.page_pa);
    mctx.tx_va = txPage_.va;
    mctx.rx_va = rxPage_.va;

    sp11_scmi_ops ops{};
    ops.ctx = &mctx;
    ops.shm_rd32 = mmio_shm_rd32;
    ops.shm_wr32 = mmio_shm_wr32;
    ops.tx_wr32 = mmio_tx_wr32;
    ops.rx_rd64 = mmio_rx_rd64;
    ops.rx_wr64 = mmio_rx_wr64;
    ops.delay_us = mmio_delay_us;

    discoverRc_ = sp11_cpufreq_discover(&state_, &ops);
    if (discoverRc_ != SP11_CPUFREQ_OK) {
        IOLog("SP11CpuFreq: SCMI discover failed rc=%d\n", discoverRc_);
        publishStats();
        return;
    }

    /* Map discovered fastchannels per cluster. */
    for (uint32_t d = 0u; d < SP11_CPUFREQ_MAX_DOMAINS; d++) {
        const auto &dom = state_.dom[d];
        if (dom.has_get_fc)
            fcGetPage_[d].mapRange(dom.get_fc.addr, dom.get_fc.size);
        if (dom.has_set_fc) {
            fcSetPage_[d].mapRange(dom.set_fc.addr, dom.set_fc.size);
            if (dom.set_fc.has_doorbell)
                fcDbPage_[d].mapRange(dom.set_fc.db_addr, dom.set_fc.db_width);
        }
        uint32_t cur = readDomainLevel(d);
        state_.dom[d].last_hw_level = cur;
        state_.dom[d].last_hw_khz = sp11_cpufreq_level_to_khz(&state_.dom[d], cur);
        /* Align governor cur_idx to observed firmware frequency. */
        uint32_t best = 0u;
        for (uint32_t i = 0u; i < dom.opp_count; i++) {
            if (dom.opps[i].freq_khz <= state_.dom[d].last_hw_khz)
                best = i;
        }
        state_.dom[d].cur_idx = best;
        IOLog("SP11CpuFreq: PDP%u '%s' opps=%u (%u..%u MHz) get_fc=0x%llx set_fc=0x%llx db=%u cur=%u MHz\n",
              d, dom.name, dom.opp_count,
              dom.opps[0].freq_khz / 1000u,
              dom.opps[dom.opp_count - 1u].freq_khz / 1000u,
              (unsigned long long)dom.get_fc.addr,
              (unsigned long long)dom.set_fc.addr,
              dom.set_fc.has_doorbell ? 1u : 0u,
              state_.dom[d].last_hw_khz / 1000u);
    }

    prevWall_ = mach_absolute_time();
    if (idleHelperOk_) {
        for (uint32_t c = 0u; c < kNumCpus; c++)
            prevIdle_[c] = sheng_cpu_idle_mach(static_cast<int>(c));
    }

    publishStats();

    wl_ = IOWorkLoop::workLoop();
    if (wl_) {
        timer_ = IOTimerEventSource::timerEventSource(this, tickAction);
        if (timer_ && wl_->addEventSource(timer_) == kIOReturnSuccess)
            timer_->setTimeoutMS(kGovPeriodMs);
    }
}

uint32_t SP11CpuFreqController::readDomainLevel(uint32_t d)
{
    if (d >= SP11_CPUFREQ_MAX_DOMAINS || !state_.dom[d].has_get_fc || !fcGetPage_[d].va)
        return 0u;
    return rd32_pa(fcGetPage_[d], state_.dom[d].get_fc.addr);
}

void SP11CpuFreqController::writeDomainLevel(uint32_t d, uint32_t opp_idx)
{
    if (mode_ < 2u || d >= SP11_CPUFREQ_MAX_DOMAINS)
        return;
    const auto &dom = state_.dom[d];
    if (!dom.has_set_fc || !fcSetPage_[d].va || opp_idx >= dom.opp_count)
        return;
    uint32_t val = dom.opps[opp_idx].perf_val;
    if (val == 0u || val == 255u)
        return;
    wr32_pa(fcSetPage_[d], dom.set_fc.addr, val);
    if (dom.set_fc.has_doorbell && fcDbPage_[d].va)
        ring_fc_doorbell(fcDbPage_[d], dom.set_fc);
    writes_++;
}

void SP11CpuFreqController::onTick()
{
    uint64_t now = mach_absolute_time();
    uint64_t dt = now - prevWall_;
    prevWall_ = now;

    uint32_t busyDom[SP11_CPUFREQ_MAX_DOMAINS] = {0, 0, 0};
    if (idleHelperOk_ && dt > 0ULL) {
        for (uint32_t c = 0u; c < kNumCpus; c++) {
            uint64_t idleNow = sheng_cpu_idle_mach(static_cast<int>(c));
            uint64_t dIdle = (idleNow >= prevIdle_[c]) ? (idleNow - prevIdle_[c]) : dt;
            prevIdle_[c] = idleNow;
            if (dIdle > dt) dIdle = dt;
            uint32_t busyPm = static_cast<uint32_t>(((dt - dIdle) * 1000ULL) / dt);
            uint32_t dom = c / SP11_CPUFREQ_CORES_PER_DOM;
            if (busyPm > busyDom[dom])
                busyDom[dom] = busyPm;
        }
    }

    int32_t dieMc = 0;
    bool thermValid = false;
    if (sp11_thermal_get_max_mc != nullptr) {
        thermValid = sp11_thermal_get_max_mc(&dieMc);
    } else if (sp11_adreno_sample_temp_mc != nullptr) {
        int32_t t = sp11_adreno_sample_temp_mc();
        if (t >= -40000 && t <= 120000) {
            dieMc = t;
            thermValid = true;
        }
    }
    lastDieMc_ = dieMc;
    lastThermValid_ = thermValid;
    lastCapPct_ = sp11_cpufreq_thermal_cap_pct(&state_.thermal_tier, dieMc, thermValid);

    for (uint32_t d = 0u; d < SP11_CPUFREQ_MAX_DOMAINS; d++) {
        uint32_t hw = readDomainLevel(d);
        state_.dom[d].last_hw_level = hw;
        state_.dom[d].last_hw_khz = sp11_cpufreq_level_to_khz(&state_.dom[d], hw);

        if (mode_ >= 2u && idleHelperOk_) {
            uint32_t oldIdx = state_.dom[d].cur_idx;
            uint32_t newIdx = sp11_cpufreq_step_domain(
                &state_.dom[d], busyDom[d], false, lastCapPct_, state_.cap_khz);
            if (newIdx != oldIdx || tickCount_ == 0u)
                writeDomainLevel(d, newIdx);
        } else {
            state_.dom[d].last_busy_pm = busyDom[d];
        }
    }

    tickCount_++;
    if ((tickCount_ % kPubPeriodTicks) == 0u || tickCount_ == 1u)
        publishStats();

    if (timer_)
        timer_->setTimeoutMS(kGovPeriodMs);
}

void SP11CpuFreqController::publishStats()
{
    char buf[384];
    if (!state_.discovered) {
        snprintf(buf, sizeof(buf),
                 "mode=%u disc=0 rc=%d idle_helper=%u cap_mhz=%u",
                 mode_, discoverRc_, idleHelperOk_ ? 1u : 0u, state_.cap_khz / 1000u);
    } else {
        const auto &d0 = state_.dom[0];
        const auto &d1 = state_.dom[1];
        const auto &d2 = state_.dom[2];
        snprintf(buf, sizeof(buf),
                 "mode=%u disc=1 ver=%x/%x idle=%u therm=%d.%dC(v=%u,cap=%u%%) wr=%u "
                 "pdp0=%u/%uMHz(b=%u,n=%u,chg=%u,fc=%u/%u) "
                 "pdp1=%u/%uMHz(b=%u,n=%u,chg=%u,fc=%u/%u) "
                 "pdp2=%u/%uMHz(b=%u,n=%u,chg=%u,fc=%u/%u)",
                 mode_, state_.base_version, state_.perf_version,
                 idleHelperOk_ ? 1u : 0u,
                 lastDieMc_ / 1000, (lastDieMc_ >= 0 ? (lastDieMc_ % 1000) / 100 : 0),
                 lastThermValid_ ? 1u : 0u, lastCapPct_, writes_,
                 d0.last_hw_khz / 1000u, d0.opps[d0.cur_idx].freq_khz / 1000u,
                 d0.last_busy_pm / 10u, d0.opp_count, d0.changes,
                 d0.has_get_fc ? 1u : 0u, d0.has_set_fc ? 1u : 0u,
                 d1.last_hw_khz / 1000u, d1.opps[d1.cur_idx].freq_khz / 1000u,
                 d1.last_busy_pm / 10u, d1.opp_count, d1.changes,
                 d1.has_get_fc ? 1u : 0u, d1.has_set_fc ? 1u : 0u,
                 d2.last_hw_khz / 1000u, d2.opps[d2.cur_idx].freq_khz / 1000u,
                 d2.last_busy_pm / 10u, d2.opp_count, d2.changes,
                 d2.has_get_fc ? 1u : 0u, d2.has_set_fc ? 1u : 0u);
    }
    setProperty("SP11CpuFreqStatus", buf);

    OSDictionary *dict = OSDictionary::withCapacity(16);
    if (dict) {
        auto setNum = [dict](const char *k, uint64_t v) {
            if (OSNumber *n = OSNumber::withNumber(v, 64)) {
                dict->setObject(k, n);
                n->release();
            }
        };
        setNum("Mode", mode_);
        setNum("Discovered", state_.discovered ? 1 : 0);
        setNum("DiscoverRc", static_cast<uint64_t>(static_cast<int64_t>(discoverRc_)));
        setNum("IdleHelper", idleHelperOk_ ? 1 : 0);
        setNum("ThermCapPct", lastCapPct_);
        setNum("DieMc", static_cast<uint64_t>(static_cast<int64_t>(lastDieMc_)));
        setNum("FastchannelWrites", writes_);
        if (state_.discovered) {
            setNum("Pdp0CurKHz", state_.dom[0].last_hw_khz);
            setNum("Pdp1CurKHz", state_.dom[1].last_hw_khz);
            setNum("Pdp2CurKHz", state_.dom[2].last_hw_khz);
            setNum("Pdp0SetFcPa", state_.dom[0].set_fc.addr);
            setNum("Pdp1SetFcPa", state_.dom[1].set_fc.addr);
            setNum("Pdp2SetFcPa", state_.dom[2].set_fc.addr);
            setNum("Pdp0Opps", state_.dom[0].opp_count);
            setNum("Pdp1Opps", state_.dom[1].opp_count);
            setNum("Pdp2Opps", state_.dom[2].opp_count);
        }
        setProperty("SP11CpuFreqStats", dict);
        dict->release();
    }
}

extern "C" int sp11_cpufreq_service_attach(void)
{
    unsigned mode = 0;
    if (!PE_parse_boot_argn("sp11-cpufreq", &mode, sizeof(mode)) || mode == 0u)
        return 0;
    if (gCpuFreq)
        return 1;
    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform)
        return -1;
    SP11CpuFreqController *ctl = OSTypeAlloc(SP11CpuFreqController);
    if (!ctl || !ctl->init() || !ctl->attach(platform)) {
        if (ctl) ctl->release();
        return -1;
    }
    if (!ctl->start(platform)) {
        ctl->detach(platform);
        ctl->release();
        return -1;
    }
    gCpuFreq = ctl;
    ctl->release();
    return 1;
}
