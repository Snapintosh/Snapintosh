/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa X1E80100) USB-C SPMI SMB2360 eUSB2 repeater helper
 * and bounded raw polled xHCI GetDeviceDescriptor self-test (sp11-usb=3).
 */
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IOLib.h>

extern "C" {
#include "sp11_usb_core.h"

extern void clean_dcache64(uint64_t addr, unsigned count, int phys);
extern void flush_dcache64(uint64_t addr, unsigned count, int phys);
}

#define USB_LOG "SP11Usb: "

static inline void usbDiagBarrier() { __asm__ volatile("dsb sy" ::: "memory"); }

struct DiagRegion {
    IOMemoryMap *map = nullptr;
    volatile uint32_t *va = nullptr;

    bool mapPhys(uint64_t pa, uint64_t bytes) {
        IODeviceMemory *d = IODeviceMemory::withRange(pa, bytes);
        map = d ? d->map(kIOMapAnywhere | kIOMapInhibitCache) : nullptr;
        OSSafeReleaseNULL(d);
        va = map ? reinterpret_cast<volatile uint32_t *>(map->getVirtualAddress()) : nullptr;
        return va != nullptr;
    }

    void release() {
        OSSafeReleaseNULL(map);
        va = nullptr;
    }
};

static bool spmiWaitDone(volatile uint32_t *base)
{
    for (uint32_t i = 0u; i < 2000u; i++) {
        uint32_t st = base[0x08u / 4u];
        if (st & 1u)
            return (st & 0x0Eu) == 0u;
        IODelay(5u);
    }
    return false;
}

static bool spmiObsRead(volatile uint32_t *obsBase, uint16_t apid, uint8_t reg, uint8_t *out)
{
    volatile uint32_t *ch = obsBase + (0x20u * static_cast<uint32_t>(apid)) / 4u;
    ch[0] = sp11_usb_spmi_v7_fmt_cmd(1u, reg); /* PMIC_ARB_OP_EXT_READL */
    usbDiagBarrier();
    if (!spmiWaitDone(ch))
        return false;
    *out = static_cast<uint8_t>(ch[0x18u / 4u] & 0xFFu);
    return true;
}

static bool spmiChWrite(volatile uint32_t *chnlBase, uint8_t reg, uint8_t val)
{
    chnlBase[0x10u / 4u] = val; /* PMIC_ARB_WDATA0 */
    usbDiagBarrier();
    chnlBase[0] = sp11_usb_spmi_v7_fmt_cmd(0u, reg); /* PMIC_ARB_OP_EXT_WRITEL */
    usbDiagBarrier();
    return spmiWaitDone(chnlBase);
}

/* Audit SMB2360 eUSB2 repeaters on Hamoa spmi_bus1 (0x7FD, 0xAFD) and, when owned by APPS
 * (EE0) and allow_write is true, force 19.2 MHz host clock (phy-qcom-eusb2-repeater.c). */
extern "C" void sp11_usb_probe_smb2360_repeaters(bool allow_write,
                                                 struct sp11_usb_rptr_diag out[SP11_USB_NUM_PORTS])
{
    if (!out)
        return;
    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        out[p].apid = -1;
        out[p].owner = 0xFFu;
        out[p].status = 0u;
        out[p].en_ctl = 0u;
        out[p].force_en = 0u;
        out[p].force_val = 0u;
        out[p].wrote = false;
    }

    DiagRegion core{}, cnfg{};
    if (!core.mapPhys(SP11_SPMI_CORE_BASE, SP11_SPMI_CORE_SIZE) ||
        !cnfg.mapPhys(SP11_SPMI_BUS1_CNFG_BASE, SP11_SPMI_BUS1_CNFG_SIZE)) {
        core.release();
        cnfg.release();
        return;
    }

    const uint32_t bus0Count = core.va[0x0004u / 4u] & 0x7FFu;
    const uint32_t bus1Count = core.va[0x0008u / 4u] & 0x7FFu;
    if (bus1Count == 0u || bus0Count + bus1Count > 1024u) {
        core.release();
        cnfg.release();
        return;
    }

    static uint32_t mapWords[1024];
    static uint32_t ownWords[1024];
    for (uint32_t i = 0u; i < bus0Count + bus1Count; i++)
        mapWords[i] = core.va[(0x2000u + 4u * i) / 4u];
    for (uint32_t i = 0u; i < bus1Count; i++)
        ownWords[i] = cnfg.va[i];
    core.release();
    cnfg.release();

    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        const struct sp11_usb_port_hw *hw = sp11_usb_port_desc(p);
        struct sp11_spmi_v7_apid info{};
        if (!sp11_usb_spmi_v7_find_apid(bus0Count, bus1Count, mapWords, 1024u,
                                        ownWords, 1024u, hw->repeater_ppid, &info)) {
            continue;
        }
        out[p].apid = info.apid;
        out[p].owner = info.owner_ee;

        DiagRegion obs{};
        const uint64_t obsSpan = (0x20ULL * (static_cast<uint64_t>(info.apid) + 1ULL) + 0xFFFULL) & ~0xFFFULL;
        if (obs.mapPhys(SP11_SPMI_OBSRVR_BASE, obsSpan)) {
            (void)spmiObsRead(obs.va, info.apid, SP11_EUSB2_RPTR_STATUS, &out[p].status);
            (void)spmiObsRead(obs.va, info.apid, SP11_EUSB2_EN_CTL1, &out[p].en_ctl);
            (void)spmiObsRead(obs.va, info.apid, SP11_EUSB2_FORCE_EN_5, &out[p].force_en);
            (void)spmiObsRead(obs.va, info.apid, SP11_EUSB2_FORCE_VAL_5, &out[p].force_val);

            if (allow_write && info.owner_ee == 0u &&
                ((out[p].force_en & SP11_EUSB2_CLK_19P2M_EN) == 0u ||
                 (out[p].force_val & SP11_EUSB2_CLK_19P2M_EN) == 0u)) {
                DiagRegion ch{};
                const uint64_t chOff = 0x1000ULL * static_cast<uint64_t>(info.apid);
                if (ch.mapPhys(SP11_SPMI_CHNLS_BASE + chOff, 0x1000u)) {
                    bool ok = spmiChWrite(ch.va, SP11_EUSB2_FORCE_EN_5, SP11_EUSB2_CLK_19P2M_EN) &&
                              spmiChWrite(ch.va, SP11_EUSB2_FORCE_VAL_5, SP11_EUSB2_CLK_19P2M_EN);
                    out[p].wrote = ok;
                    ch.release();
                    if (ok) {
                        (void)spmiObsRead(obs.va, info.apid, SP11_EUSB2_FORCE_EN_5, &out[p].force_en);
                        (void)spmiObsRead(obs.va, info.apid, SP11_EUSB2_FORCE_VAL_5, &out[p].force_val);
                    }
                }
            }
            obs.release();
        }
    }
}

/* Bounded raw polled xHCI GetDeviceDescriptor self-test (sp11-usb=3, zero AppleUSBXHCI)
 * to separate DWC3 hardware/clock/QSCRATCH state from AppleUSBXHCI ring/interrupter state. */
extern "C" void sp11_usb_run_raw_xhci_selftest(uint32_t port_index,
                                               volatile uint32_t *glob,
                                               volatile uint32_t *qs,
                                               char *out_buf, size_t out_cap)
{
    if (!out_buf || out_cap == 0u)
        return;
    const struct sp11_usb_port_hw *hw = sp11_usb_port_desc(port_index);
    if (!hw) {
        snprintf(out_buf, out_cap, "bad-port");
        return;
    }

    DiagRegion xh{};
    if (!xh.mapPhys(hw->core_base, SP11_USB_XHCI_WINDOW_SIZE)) {
        snprintf(out_buf, out_cap, "p%u map-fail", port_index);
        return;
    }

    const uint32_t ltssm0 = glob ? glob[0x164u / 4u] : 0u;
    const uint32_t qcfg   = qs ? qs[0x08u / 4u] : 0xFFFFFFFFu;
    const uint32_t qhs    = qs ? qs[0x10u / 4u] : 0xFFFFFFFFu;
    const uint32_t qss    = qs ? qs[0x30u / 4u] : 0xFFFFFFFFu;

    IOBufferMemoryDescriptor *arena = IOBufferMemoryDescriptor::withOptions(
        static_cast<IOOptionBits>(kIODirectionInOut) |
        static_cast<IOOptionBits>(kIOMemoryPhysicallyContiguous), 8u * 4096u, 4096u);
    if (!arena || arena->prepare() != kIOReturnSuccess) {
        OSSafeReleaseNULL(arena);
        xh.release();
        snprintf(out_buf, out_cap, "p%u alloc-fail", port_index);
        return;
    }

    auto *baseVa = static_cast<uint8_t *>(arena->getBytesNoCopy());
    const uint64_t basePa = arena->getPhysicalSegment(0, nullptr, 0);
    bzero(baseVa, 8u * 4096u);

    auto wr64 = [&](volatile uint32_t *r, uint32_t off, uint64_t val) {
        r[(off + 4u) / 4u] = static_cast<uint32_t>(val >> 32);
        usbDiagBarrier();
        r[off / 4u] = static_cast<uint32_t>(val);
        usbDiagBarrier();
    };

    const uint32_t capLen = xh.va[0] & 0xFFu;
    const uint32_t hcc1   = xh.va[4];
    const uint32_t dboff  = xh.va[5] & ~3u;
    const uint32_t rtsoff = xh.va[6] & ~0x1Fu;
    const uint32_t csz    = (hcc1 & (1u << 2)) ? 64u : 32u;
    volatile uint32_t *op = xh.va + (capLen / 4u);
    volatile uint32_t *rt = xh.va + (rtsoff / 4u);
    volatile uint32_t *db = xh.va + (dboff / 4u);

    op[0] &= ~1u;
    usbDiagBarrier();
    for (uint32_t i = 0u; i < 200u && !(op[1] & 1u); i++) IOSleep(1);
    op[0] = 2u; /* HCRST */
    usbDiagBarrier();
    for (uint32_t i = 0u; i < 500u && ((op[0] & 2u) || (op[1] & (1u << 11))); i++) IOSleep(1);

    if (glob) {
        uint32_t gctl = glob[SP11_DWC3_GCTL / 4u];
        glob[SP11_DWC3_GCTL / 4u] = (gctl & ~(SP11_DWC3_GCTL_PRTCAP_MASK | (1u << 2))) |
                                    (SP11_DWC3_GCTL_PRTCAP_HOST << SP11_DWC3_GCTL_PRTCAP_SHIFT);
        glob[SP11_DWC3_GUSB2PHYCFG0 / 4u] &= ~((1u << 6) | (1u << 8));
        glob[SP11_DWC3_GUSB3PIPECTL0 / 4u] &= ~(1u << 17);
        usbDiagBarrier();
    }

    auto *dcbaa  = reinterpret_cast<uint64_t *>(baseVa + 0u * 4096u);
    auto *cmd    = reinterpret_cast<uint32_t *>(baseVa + 1u * 4096u);
    auto *ev     = reinterpret_cast<uint32_t *>(baseVa + 2u * 4096u);
    auto *erst   = reinterpret_cast<uint64_t *>(baseVa + 2u * 4096u + 0x800u);
    auto *inCtx  = reinterpret_cast<uint32_t *>(baseVa + 3u * 4096u);
    auto *outCtx = reinterpret_cast<uint32_t *>(baseVa + 3u * 4096u + 0x800u);
    auto *ep0    = reinterpret_cast<uint32_t *>(baseVa + 4u * 4096u);
    auto *buf    = baseVa + 4u * 4096u + 0x800u;
    auto *scArr  = reinterpret_cast<uint64_t *>(baseVa + 5u * 4096u);

    scArr[0] = basePa + 6u * 4096u;
    scArr[1] = basePa + 7u * 4096u;
    dcbaa[0] = basePa + 5u * 4096u;
    erst[0]  = basePa + 2u * 4096u;
    erst[1]  = 64ULL;
    clean_dcache64(basePa, 8u * 4096u, 1);

    op[0x38u / 4u] = 0x40u;
    wr64(op, 0x30u, basePa + 0u * 4096u);
    wr64(op, 0x18u, (basePa + 1u * 4096u) | 1u);
    rt[0x28u / 4u] = 1u;
    wr64(rt, 0x38u, basePa + 2u * 4096u);
    wr64(rt, 0x30u, basePa + 2u * 4096u + 0x800u);
    rt[0x20u / 4u] = 2u;
    op[0] = 1u;
    usbDiagBarrier();
    IOSleep(20);

    uint32_t ps0 = op[0x400u / 4u];
    uint32_t ps1 = op[0x410u / 4u];
    uint32_t portNum = (ps1 & 1u) ? 2u : ((ps0 & 1u) ? 1u : 0u);
    uint32_t ps = (portNum == 2u) ? ps1 : ps0;
    if (portNum == 1u && (ps & 2u) == 0u) {
        op[0x400u / 4u] = (ps & 0x0E000200u) | (1u << 4) | (1u << 9);
        usbDiagBarrier();
        IOSleep(80);
        ps = op[0x400u / 4u];
    }
    const uint32_t speed = (ps >> 10) & 0xFu;
    const uint32_t mps = (speed >= 4u) ? 512u : ((speed == 3u) ? 64u : 8u);

    uint32_t evIdx = 0u, cmdIdx = 0u;
    auto pollEvent = [&](uint32_t wantType, uint32_t outTrb[4]) -> bool {
        for (uint32_t ms = 0u; ms < 500u; ms++) {
            flush_dcache64(basePa + 2u * 4096u, 4096u, 1);
            while ((ev[evIdx * 4u + 3u] & 1u) == 1u) {
                uint32_t t = (ev[evIdx * 4u + 3u] >> 10) & 0x3Fu;
                uint32_t snap[4] = {ev[evIdx * 4u], ev[evIdx * 4u + 1u], ev[evIdx * 4u + 2u], ev[evIdx * 4u + 3u]};
                evIdx = (evIdx + 1u) & 63u;
                wr64(rt, 0x38u, (basePa + 2u * 4096u + evIdx * 16u) | (1u << 3));
                if (t == wantType) {
                    for (uint32_t k = 0u; k < 4u; k++) outTrb[k] = snap[k];
                    return true;
                }
            }
            IOSleep(1);
        }
        return false;
    };

    auto sendCmd = [&](uint32_t d0, uint32_t d1, uint32_t d2, uint32_t d3, uint32_t res[4]) -> bool {
        cmd[cmdIdx * 4u + 0u] = d0;
        cmd[cmdIdx * 4u + 1u] = d1;
        cmd[cmdIdx * 4u + 2u] = d2;
        cmd[cmdIdx * 4u + 3u] = d3 | 1u;
        cmdIdx++;
        clean_dcache64(basePa + 1u * 4096u, 4096u, 1);
        usbDiagBarrier();
        db[0] = 0u;
        usbDiagBarrier();
        return pollEvent(33u, res);
    };

    uint32_t rEn[4] = {}, rAd0[4] = {}, rTx[4] = {};
    bool okEn = false, okAd = false, okTx = false;
    uint32_t slotId = 0u;
    if (portNum != 0u) {
        okEn = sendCmd(0u, 0u, 0u, (9u << 10), rEn);
        slotId = (rEn[3] >> 24) & 0xFFu;
        if (okEn && ((rEn[2] >> 24) == 1u) && slotId >= 1u && slotId <= 64u) {
            dcbaa[slotId] = basePa + 3u * 4096u + 0x800u;
            inCtx[0] = 0u;
            inCtx[1] = 3u;
            uint32_t *sc = inCtx + (csz / 4u);
            sc[0] = (1u << 27) | (speed << 20);
            sc[1] = (portNum << 16);
            uint32_t *ec = inCtx + (2u * csz / 4u);
            ec[1] = (mps << 16) | (4u << 3) | (3u << 1);
            uint64_t ep0Pa = basePa + 4u * 4096u;
            ec[2] = static_cast<uint32_t>(ep0Pa) | 1u;
            ec[3] = static_cast<uint32_t>(ep0Pa >> 32);
            ec[4] = 8u;
            clean_dcache64(basePa, 4u * 4096u, 1);
            uint64_t inPa = basePa + 3u * 4096u;
            okAd = sendCmd(static_cast<uint32_t>(inPa), static_cast<uint32_t>(inPa >> 32), 0u,
                           (11u << 10) | (slotId << 24), rAd0);
            if (okAd && ((rAd0[2] >> 24) == 1u)) {
                IOSleep(15);
                uint64_t bufPa = basePa + 4u * 4096u + 0x800u;
                ep0[0]  = 0x01000680u; ep0[1]  = 0x00120000u; ep0[2]  = 8u;  ep0[3]  = (3u << 16) | (2u << 10) | (1u << 6) | 1u;
                ep0[4]  = static_cast<uint32_t>(bufPa); ep0[5] = static_cast<uint32_t>(bufPa >> 32);
                ep0[6]  = 18u;         ep0[7]  = (1u << 16) | (3u << 10) | (1u << 2) | 1u;
                ep0[8]  = 0u;          ep0[9]  = 0u;          ep0[10] = 0u;  ep0[11] = (4u << 10) | (1u << 5) | 1u;
                clean_dcache64(basePa + 4u * 4096u, 4096u, 1);
                usbDiagBarrier();
                db[slotId] = 1u;
                usbDiagBarrier();
                okTx = pollEvent(32u, rTx);
                flush_dcache64(basePa + 4u * 4096u, 4096u, 1);
                flush_dcache64(basePa + 3u * 4096u + 0x800u, 4096u, 1);
            }
        }
    }

    const uint32_t ltssm1 = glob ? glob[0x164u / 4u] : 0u;
    op[0] &= ~1u;
    usbDiagBarrier();

    snprintf(out_buf, out_cap,
             "p%u(port=%u spd=%u ps=%08x csz=%u lt=%08x->%08x q=%08x/%08x/%08x) "
             "en=%u(sl=%u,cc=%u) ad=%u(cc=%u,s3=%08x) tx=%u(cc=%u,res=%u,trb=%08x) "
             "desc=%02x%02x%02x%02x.%02x%02x%02x%02x.%02x%02x%02x%02x",
             port_index, portNum, speed, ps, csz, ltssm0, ltssm1, qcfg, qhs, qss,
             okEn ? 1u : 0u, slotId, rEn[2] >> 24,
             okAd ? 1u : 0u, rAd0[2] >> 24, outCtx[3],
             okTx ? 1u : 0u, rTx[2] >> 24, rTx[2] & 0xFFFFFFu, rTx[0],
             buf[0], buf[1], buf[2], buf[3], buf[4], buf[5], buf[6], buf[7],
             buf[8], buf[9], buf[10], buf[11]);
    IOLog(USB_LOG "RAW %s\n", out_buf);
    arena->complete();
    arena->release();
    xh.release();
}

static DiagRegion gDiagSmmu{};
static IOBufferMemoryDescriptor *gDiagSmmuTable = nullptr;
static uint32_t gDiagSmmuBank = 0xFFFFFFFFu;
static uint32_t gDiagSmmuPages = 0u;

extern "C" uint32_t sp11_usb_smmu_read_fsr(void)
{
    if (gDiagSmmu.va && gDiagSmmuBank < 128u)
        return gDiagSmmu.va[(gDiagSmmuPages + gDiagSmmuBank) * 1024u + (0x58u / 4u)];
    return 0u;
}

extern "C" bool sp11_usb_setup_coherent_smmu(const bool active[SP11_USB_NUM_PORTS],
                                             uint32_t *bank_out,
                                             char *diag_buf, size_t diag_cap)
{
    constexpr uint64_t kSmmuSpan = 0x00100000ULL;
    if (!gDiagSmmu.mapPhys(SP11_APPS_SMMU_BASE, kSmmuSpan))
        return false;

    const uint32_t idr0 = gDiagSmmu.va[0x20u / 4u];
    const uint32_t idr1 = gDiagSmmu.va[0x24u / 4u];
    uint32_t groups = idr0 & 0xFFu;
    if (groups > 128u) groups = 128u;
    const uint32_t banks = idr1 & 0xFFu;
    const uint32_t pages = 1u << (((idr1 >> 28) & 7u) + 1u);
    if ((idr1 >> 31) != 0u || groups == 0u || banks < 2u || banks > 128u ||
        (pages + banks) * 4096u > kSmmuSpan) {
        return false;
    }

    uint32_t smrs[128] = {};
    uint32_t s2crs[128] = {};
    uint32_t sctlrs[128] = {};
    for (uint32_t i = 0u; i < groups; i++) {
        smrs[i] = gDiagSmmu.va[(0x800u + 4u * i) / 4u];
        s2crs[i] = gDiagSmmu.va[(0xC00u + 4u * i) / 4u];
    }
    for (uint32_t b = 0u; b < banks; b++)
        sctlrs[b] = gDiagSmmu.va[(pages + b) * 1024u];

    struct sp11_usb_smmu_plan plan{};
    if (!sp11_usb_smmu_plan(groups, banks, smrs, s2crs, sctlrs, active, &plan))
        return false;

    gDiagSmmuTable = IOBufferMemoryDescriptor::withOptions(
        static_cast<IOOptionBits>(kIODirectionInOut) |
        static_cast<IOOptionBits>(kIOMemoryPhysicallyContiguous), 4096u, 4096u);
    if (!gDiagSmmuTable || gDiagSmmuTable->prepare() != kIOReturnSuccess)
        return false;

    auto *l1 = static_cast<uint64_t *>(gDiagSmmuTable->getBytesNoCopy());
    if (!sp11_usb_smmu_init_identity_l1(l1))
        return false;
    for (uintptr_t at = reinterpret_cast<uintptr_t>(l1); at < reinterpret_cast<uintptr_t>(l1) + 4096u; at += 64u)
        __asm__ volatile("dc civac, %0" :: "r"(at) : "memory");
    usbDiagBarrier();

    const uint64_t tablePa = gDiagSmmuTable->getPhysicalSegment(0, nullptr, 0);
    const uint32_t wantCbar = (1u << 16) | (0xFu << 12) | (3u << 8);
    const uint32_t wantTcr2 = 5u | (7u << 15);
    const uint32_t wantTcr  = 28u | (1u << 8) | (1u << 10) | (3u << 12) | (1u << 23);
    const uint32_t wantSctlr = 1u | (1u << 1) | (1u << 2) | (1u << 5) | (1u << 12);

    uint64_t usedBanks[2] = {0ULL, 0ULL};
    for (uint32_t i = 0u; i < groups; i++) {
        if ((smrs[i] & 0x80000000u) != 0u && ((s2crs[i] >> 16) & 3u) == 0u) {
            uint32_t cbIdx = s2crs[i] & 0x7Fu;
            if (cbIdx < banks)
                usedBanks[cbIdx / 64u] |= (1ULL << (cbIdx % 64u));
        }
    }

    uint32_t bank = 0xFFFFFFFFu;
    uint32_t rbCba2r = 0u, rbCbar = 0u, rbTtbr = 0u, rbTcr = 0u, rbTcr2 = 0u, rbMair = 0u, rbSctlr = 0u;
    for (int b = static_cast<int>(plan.bank); b >= 1; b--) {
        uint32_t cand = static_cast<uint32_t>(b);
        if ((usedBanks[cand / 64u] >> (cand % 64u)) & 1ULL) continue;
        if ((sctlrs[cand] & 1u) != 0u) continue;
        volatile uint32_t *cb = gDiagSmmu.va + (pages + cand) * 1024u;

        gDiagSmmu.va[(0x1800u + 4u * cand) / 4u] = 1u;
        gDiagSmmu.va[(0x1000u + 4u * cand) / 4u] = wantCbar;
        cb[0x10u / 4u] = wantTcr2;
        cb[0x30u / 4u] = wantTcr;
        cb[0x20u / 4u] = static_cast<uint32_t>(tablePa);
        cb[0x24u / 4u] = static_cast<uint32_t>(tablePa >> 32);
        cb[0x28u / 4u] = 0u;
        cb[0x2Cu / 4u] = 0u;
        cb[0x38u / 4u] = 0xFFu;
        cb[0x3Cu / 4u] = 0u;
        usbDiagBarrier();

        rbCba2r = gDiagSmmu.va[(0x1800u + 4u * cand) / 4u];
        rbCbar  = gDiagSmmu.va[(0x1000u + 4u * cand) / 4u];
        rbTtbr  = cb[0x20u / 4u];
        rbTcr   = cb[0x30u / 4u];
        rbTcr2  = cb[0x10u / 4u];
        rbMair  = cb[0x38u / 4u];
        if ((rbCba2r & 1u) == 0u || ((rbCbar >> 16) & 3u) != 1u ||
            rbTtbr != static_cast<uint32_t>(tablePa) || rbTcr != wantTcr || (rbMair & 0xFFu) != 0xFFu) {
            continue;
        }

        cb[0x610u / 4u] = 0u;
        cb[0x7F0u / 4u] = 0u;
        usbDiagBarrier();
        for (uint32_t i = 0u; i < 1000u && (cb[0x7F4u / 4u] & 1u); i++)
            IODelay(10u);
        cb[0x58u / 4u] = cb[0x58u / 4u];
        cb[0x00u / 4u] = wantSctlr;
        usbDiagBarrier();
        rbSctlr = cb[0x00u / 4u];
        if ((rbSctlr & 1u) != 0u) {
            bank = cand;
            break;
        }
    }
    if (bank == 0xFFFFFFFFu) {
        snprintf(diag_buf, diag_cap,
                 "no-rw-bank last(a2=%08x cb=%08x tt=%08x tc=%08x ma=%08x sc=%08x)",
                 rbCba2r, rbCbar, rbTtbr, rbTcr, rbMair, rbSctlr);
        return false;
    }

    auto smmuGlobalTlbSync = [&]() {
        gDiagSmmu.va[0x068u / 4u] = 0u;
        gDiagSmmu.va[0x070u / 4u] = 0u;
        usbDiagBarrier();
        for (uint32_t i = 0u; i < 1000u && (gDiagSmmu.va[0x074u / 4u] & 1u); i++)
            IODelay(10u);
    };

    uint32_t oldS2cr[2] = {0u, 0u}, newS2cr[2] = {0u, 0u};
    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        if (!active[p]) continue;
        const struct sp11_usb_port_hw *hw = sp11_usb_port_desc(p);
        uint32_t slot = plan.slot[p];
        oldS2cr[p] = gDiagSmmu.va[(0xC00u + 4u * slot) / 4u];
        gDiagSmmu.va[(0x800u + 4u * slot) / 4u] = 0u;
        usbDiagBarrier();
        smmuGlobalTlbSync();
        gDiagSmmu.va[(0xC00u + 4u * slot) / 4u] = bank;
        usbDiagBarrier();
        gDiagSmmu.va[(0x800u + 4u * slot) / 4u] = 0x80000000u | hw->sid;
        usbDiagBarrier();
        smmuGlobalTlbSync();
        newS2cr[p] = gDiagSmmu.va[(0xC00u + 4u * slot) / 4u];
        if ((newS2cr[p] & 0xFFu) != bank ||
            gDiagSmmu.va[(0x800u + 4u * slot) / 4u] != (0x80000000u | hw->sid)) {
            return false;
        }
    }

    uint32_t cr0 = gDiagSmmu.va[0x000u / 4u];
    uint32_t gfsr = gDiagSmmu.va[0x048u / 4u];
    snprintf(diag_buf, diag_cap,
             "cr0=%08x gfsr=%08x b=%u a2=%08x cb=%08x tt=%08x tc=%08x/%08x ma=%08x sc=%08x s2=%08x->%08x/%08x->%08x",
             cr0, gfsr, bank, rbCba2r, rbCbar, rbTtbr, rbTcr, rbTcr2, rbMair, rbSctlr,
             oldS2cr[0], newS2cr[0], oldS2cr[1], newS2cr[1]);

    gDiagSmmuBank = bank;
    gDiagSmmuPages = pages;
    if (bank_out) *bank_out = bank;
    IOLog(USB_LOG "APPS_SMMU coherent identity %s (s0=%u/%u s1=%u/%u)\n",
          diag_buf, plan.slot[0], plan.reused[0] ? 1u : 0u, plan.slot[1], plan.reused[1] ? 1u : 0u);
    return true;
}
