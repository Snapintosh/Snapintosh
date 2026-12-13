/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa X1E80100) USB-C Host Driver (AppleUSBXHCI subclass).
 *
 * Exposes UEFI-powered Hamoa DWC3 USB-C controllers (usb_1_ss0 @ 0x0A600000 SPI 355
 * SID 0x1420, and usb_1_ss1 @ 0x0A800000 SPI 357 SID 0x1460) to macOS IOUSBHostFamily
 * / AppleUSBXHCI / usbmuxd for USB hubs, storage, Ethernet, and iPhone Xcode profiling.
 *
 * Opt-in boot-args:
 *   sp11-usb=0 (default): dormant, zero MMIO access.
 *   sp11-usb=1:           read-only audit of GCC clocks, DWC3 GSNPSID/GCTL/PORTSC,
 *                         and APPS_SMMU SID 0x1420/0x1460 -> publishes SP11UsbStatus.
 *   sp11-usb=2:           full USB-C Host bring-up (coherent APPS_SMMU Stage-1 identity
 *                         bank + AppleUSBXHCI attach on every clocked Host-ready port).
 */
#include "OriginalUsbXhciABI.h"

#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IODeviceTreeSupport.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <kern/thread.h>
#include <libkern/OSKextLib.h>
#include <libkern/c++/OSArray.h>
#include <libkern/c++/OSData.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSMetaClass.h>
#include <libkern/c++/OSNumber.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sp11_usb_core.h"

extern kmod_info_t g_kernel_kmod_info;
extern int armcpu_spi_attach(uint32_t intid, bool edge, void (*handler)(void *),
                             void *arg, uint32_t *count_out, uint64_t *ts_out);
extern int armcpu_spi_mask(uint32_t intid, bool masked);
extern uintptr_t phystokv(uint64_t pa);
extern void clean_dcache64(uint64_t addr, unsigned count, int phys);
extern void flush_dcache64(uint64_t addr, unsigned count, int phys);
extern void sp11_usb_probe_smb2360_repeaters(bool allow_write,
                                             struct sp11_usb_rptr_diag out[SP11_USB_NUM_PORTS]);
extern void sp11_usb_run_raw_xhci_selftest(uint32_t port_index,
                                           volatile uint32_t *glob,
                                           volatile uint32_t *qs,
                                           char *out_buf, size_t out_cap);
extern bool sp11_usb_setup_coherent_smmu(const bool active[SP11_USB_NUM_PORTS],
                                         uint32_t *bank_out,
                                         char *diag_buf, size_t diag_cap);
extern uint32_t sp11_usb_smmu_read_fsr(void);
extern void sp11_usb_static_init(void) __asm__("__GLOBAL__sub_I_SP11UsbXhci.cpp");
}

#define USB_LOG "SP11Usb: "

static inline void usbBarrier() { __asm__ volatile("dsb sy" ::: "memory"); }
static inline bool usbValidRamRange(uint64_t pa, uint64_t len) {
    /* XNU 16 GiB linear map on SP11 (0x8_8000_0000 .. 0xC_8000_0000). */
    return pa >= 0x880000000ULL && pa < 0xC80000000ULL &&
           len <= (0xC80000000ULL - pa);
}
static inline bool usbValidRamPa(uint64_t pa) {
    return usbValidRamRange(pa, 4096ULL);
}

static uint32_t gUsbFlush = 0u;
static uint32_t gUsbKick = 1u;
static uint32_t gUsbDbg = 0u;
static uint32_t gUsbSmmuEnable = 1u;
static uint32_t gUsbReset = 0u;
static uint32_t gUsbRptr = 1u;
static char gUsbRawDiag[768] = "none";
static struct sp11_usb_rptr_diag gRptr[SP11_USB_NUM_PORTS];

struct UsbRingDiag {
    volatile uint64_t dcbaap;
    volatile uint64_t crcr;
    volatile uint64_t erstba;
    volatile uint64_t erSegPa;
    volatile uint64_t erstba1;
    volatile uint64_t er1SegPa;
    volatile uint64_t erstba2;
    volatile uint64_t er2SegPa;
    volatile uint64_t lastDevCtxPa;
    volatile uint64_t lastTrbRingPa;
    volatile uint64_t lastDataPa;
    volatile uint32_t lastDataLen;
    uint64_t epInitPa[32];
    uint64_t epCurPage[32];
    uint32_t epCurIdx[32];
    uint32_t epCurCycle[32];
    volatile uint32_t dbCmdCount;
    volatile uint32_t dbEpCount;
    volatile uint32_t kickCount;
    volatile uint32_t lastSlot;
    volatile uint32_t lastTarget;
    volatile uint32_t slotCtx[4];
    volatile uint32_t ep0Ctx[4];
    volatile uint32_t trb[3][4];
    volatile uint32_t evTrb[4];
    volatile uint32_t evSeen;
    volatile uint32_t ev1Trb[4];
    volatile uint32_t ev1Seen;
};

static UsbRingDiag gRingDiag[SP11_USB_NUM_PORTS];

struct UsbRegion {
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

static UsbRegion gUsbGicd{};

/* Qualcomm Hamoa DWC3 wires only Interrupter 0 (IMAN0) to GIC_SPI 355/357, while
 * AppleUSBXHCI routes Control/Bulk/Interrupt transfers to IMAN1 and Isoch to IMAN2.
 * Injecting GICD_ISPENDR delivers a genuine serialized SPI into AppleUSBXHCI; on a
 * level-sensitive SPI, ARM GICv3 §4.5.3 requires clearing the software-pending latch
 * via GICD_ICPENDR inside primaryIrq so real hardware level-HIGH stays intact without
 * looping. */
static inline void sp11UsbKickSpi(uint32_t intid)
{
    if (gUsbGicd.va && intid >= 32u && intid < 1020u) {
        __asm__ volatile("dsb ishst" ::: "memory");
        gUsbGicd.va[(0x200u + (intid / 32u) * 4u) / 4u] = 1u << (intid % 32u);
        __asm__ volatile("dsb sy" ::: "memory");
    }
}

static inline void sp11UsbClearSwPendingSpi(uint32_t intid)
{
    if (gUsbGicd.va && intid >= 32u && intid < 1020u) {
        gUsbGicd.va[(0x280u + (intid / 32u) * 4u) / 4u] = 1u << (intid % 32u);
        __asm__ volatile("dsb sy" ::: "memory");
    }
}

/* Per-port provider nub bridging IODeviceMemory + level-triggered GIC SPI to AppleUSBXHCI.
 * Exposes 3 interrupt sources (0=primary/IMAN0, 1=io/IMAN1, 2=isoch/IMAN2) so AppleUSBXHCI
 * registers ioFilterInterrupt/ioInterrupt and isochronousFilterInterrupt/isochronousInterrupt
 * instead of leaving IMAN1/er1 unserviced between 2.048 s MFINDEXWrap ticks. */
class SP11UsbNub : public IOService {
    OSDeclareDefaultStructors(SP11UsbNub)

public:
    static constexpr int kNumSources = 3;
    uint32_t fPortIndex = 0u;
    uint32_t fIntId = 0u;
    volatile uint32_t fIrqCount = 0u;
    volatile uint32_t fIoIrqCount = 0u;
    volatile uint32_t *fXhciVa = nullptr;
    uint32_t fRtsoff = 0x1000u;

    bool initPort(uint32_t portIndex, uint32_t intid, volatile uint32_t *xhciVa, uint32_t rtsoff) {
        if (!IOService::init())
            return false;
        fPortIndex = portIndex;
        fIntId = intid;
        fXhciVa = xhciVa;
        fRtsoff = (rtsoff >= 0x200u && rtsoff <= 0x1E00u) ? rtsoff : 0x1000u;
        return true;
    }

    IOReturn getInterruptType(int source, int *type) override {
        if (source < 0 || source >= kNumSources || !type)
            return kIOReturnNoInterrupt;
        *type = kIOInterruptTypeLevel;
        return kIOReturnSuccess;
    }

    IOReturn registerInterrupt(int source, OSObject *owner, IOInterruptAction handler, void *context) override {
        if (source < 0 || source >= kNumSources || !handler || fIntId == 0u)
            return kIOReturnNoInterrupt;
        if (fAction[source])
            return kIOReturnNoResources;
        fTarget[source] = owner;
        fRefcon[source] = context;
        fAction[source] = handler;
        __atomic_store_n(&fEnabled[source], false, __ATOMIC_RELEASE);
        __asm__ volatile("dmb ish" ::: "memory");
        if (source == 0 && !fAttached) {
            if (armcpu_spi_attach(fIntId, false, &SP11UsbNub::primaryIrq, this, nullptr, nullptr) != kIOReturnSuccess) {
                fAction[0] = nullptr;
                return kIOReturnNoResources;
            }
            fAttached = true;
            armcpu_spi_mask(fIntId, true);
        }
        return kIOReturnSuccess;
    }

    IOReturn unregisterInterrupt(int source) override {
        if (source < 0 || source >= kNumSources)
            return kIOReturnNoInterrupt;
        __atomic_store_n(&fEnabled[source], false, __ATOMIC_RELEASE);
        if (source == 0 && fIntId) armcpu_spi_mask(fIntId, true);
        fAction[source] = nullptr;
        fTarget[source] = nullptr;
        fRefcon[source] = nullptr;
        return kIOReturnSuccess;
    }

    IOReturn enableInterrupt(int source) override {
        if (source < 0 || source >= kNumSources)
            return kIOReturnNoInterrupt;
        __atomic_store_n(&fEnabled[source], true, __ATOMIC_RELEASE);
        if (source == 0 && fIntId) armcpu_spi_mask(fIntId, false);
        return kIOReturnSuccess;
    }

    IOReturn disableInterrupt(int source) override {
        if (source < 0 || source >= kNumSources)
            return kIOReturnNoInterrupt;
        __atomic_store_n(&fEnabled[source], false, __ATOMIC_RELEASE);
        if (source == 0 && fIntId) armcpu_spi_mask(fIntId, true);
        return kIOReturnSuccess;
    }

    bool isEnabled(int source = 0) const {
        return (source >= 0 && source < kNumSources) &&
               __atomic_load_n(&fEnabled[source], __ATOMIC_ACQUIRE);
    }

private:
    static void primaryIrq(void *arg) {
        auto *self = static_cast<SP11UsbNub *>(arg);
        if (!self) return;
        sp11UsbClearSwPendingSpi(self->fIntId);
        __atomic_fetch_add(const_cast<uint32_t *>(&self->fIrqCount), 1u, __ATOMIC_RELAXED);
        if (gUsbFlush && self->fPortIndex < SP11_USB_NUM_PORTS) {
            UsbRingDiag &d = gRingDiag[self->fPortIndex];
            /* AppleUSBXHCIInterrupter allocates 16 KiB (0x4000, 1024 TRBs) per event ring. */
            uint64_t er = d.erSegPa & ~0xFFFULL;
            if (usbValidRamRange(er, 16384ULL))
                flush_dcache64(er, 16384u, 1);
            uint64_t er1 = d.er1SegPa & ~0xFFFULL;
            if (usbValidRamRange(er1, 16384ULL))
                flush_dcache64(er1, 16384u, 1);
            uint64_t er2 = d.er2SegPa & ~0xFFFULL;
            if (usbValidRamRange(er2, 16384ULL))
                flush_dcache64(er2, 16384u, 1);
            uint64_t dc = d.lastDevCtxPa & ~0xFFFULL;
            if (usbValidRamRange(dc, 4096ULL))
                flush_dcache64(dc, 4096u, 1);
        }
        const volatile uint32_t *xh = self->fXhciVa;
        const uint32_t rts = self->fRtsoff;
        const uint32_t im0 = xh ? xh[(rts + 0x20u) / 4u] : 1u;
        const uint32_t im1 = xh ? xh[(rts + 0x40u) / 4u] : 0u;
        const uint32_t im2 = xh ? xh[(rts + 0x60u) / 4u] : 0u;
        bool dispatched = false;
        if ((im0 & 1u) != 0u && self->fAction[0] && self->isEnabled(0)) {
            self->fAction[0](self->fTarget[0], self->fRefcon[0], self, 0);
            dispatched = true;
        }
        if ((im1 & 1u) != 0u && self->fAction[1] && self->isEnabled(1)) {
            __atomic_fetch_add(const_cast<uint32_t *>(&self->fIoIrqCount), 1u, __ATOMIC_RELAXED);
            self->fAction[1](self->fTarget[1], self->fRefcon[1], self, 1);
            dispatched = true;
        }
        if ((im2 & 1u) != 0u && self->fAction[2] && self->isEnabled(2)) {
            self->fAction[2](self->fTarget[2], self->fRefcon[2], self, 2);
            dispatched = true;
        }
        if (!dispatched && self->fAction[0] && self->isEnabled(0))
            self->fAction[0](self->fTarget[0], self->fRefcon[0], self, 0);
    }

    IOInterruptAction fAction[kNumSources] = {};
    OSObject *fTarget[kNumSources] = {};
    void *fRefcon[kNumSources] = {};
    bool fEnabled[kNumSources] = {};
    bool fAttached = false;
};

OSDefineMetaClassAndStructors(SP11UsbNub, IOService)

/* Native AppleUSBXHCI subclass implementing Qualcomm DWC3 host quirks. */
class SP11UsbXhci : public AppleUSBXHCI {
    OSDeclareDefaultStructors(SP11UsbXhci)

public:
    uint32_t fPortIndex = 0u;
    bool fCsz64 = true;

    /* Keep controller powered on (kPowerStateOn = 3) so idle USB-C ports detect hotplugs
     * without an Apple Type-C port-manager transport wake notification. */
    uint32_t XHCI_DESIRED_POWER() override { return 3u; }

    /* Synopsys DWC3 write-64-hi-lo quirk: split 64-bit MMIO accesses into two 32-bit halves. */
    uint64_t XHCI_READ64(void *base, uint32_t offset) override {
        volatile uint32_t *at = reinterpret_cast<volatile uint32_t *>(static_cast<uint8_t *>(base) + offset);
        const uint64_t lo = at[0];
        return lo | (static_cast<uint64_t>(at[1]) << 32);
    }

    void XHCI_WRITE32(void *base, uint32_t offset, uint32_t value) override {
        const void *opBase = *reinterpret_cast<void * const *>(reinterpret_cast<const uint8_t *>(this) + 0x658u);
        const void *dbBase = *reinterpret_cast<void * const *>(reinterpret_cast<const uint8_t *>(this) + 0x668u);
        /* hamoa.dtsi snps,dis-u1-entry-quirk + snps,dis-u2-entry-quirk: keep USB3 U1/U2 LPM timeouts 0. */
        if (base == opBase && offset == 0x414u)
            value &= ~0xFFFFu;
        if (base == dbBase && fPortIndex < SP11_USB_NUM_PORTS) {
            UsbRingDiag &d = gRingDiag[fPortIndex];
            const uint32_t slot = offset >> 2;
            const uint32_t target = value & 0xFFu;
            if (slot == 0u) {
                d.dbCmdCount = d.dbCmdCount + 1u;
                if (gUsbFlush) {
                    uint64_t cr = d.crcr;
                    if (usbValidRamPa(cr)) {
                        clean_dcache64(cr & ~0xFFFULL, 4096u, 1);
                        const auto *trbs = reinterpret_cast<const uint32_t *>(phystokv(cr & ~0xFFFULL));
                        for (uint32_t idx = 0u; trbs && idx < 64u; idx++) {
                            const uint32_t type = (trbs[idx * 4u + 3u] >> 10) & 0x3Fu;
                            if (type == 11u || type == 12u || type == 13u) { /* Address/Config/EvalCtx */
                                uint64_t inPa = (static_cast<uint64_t>(trbs[idx * 4u + 1u]) << 32) | trbs[idx * 4u];
                                if (usbValidRamPa(inPa))
                                    clean_dcache64(inPa & ~0xFFFULL, 4096u, 1);
                            }
                            if (type == 10u || type == 11u || type == 12u || type == 16u) {
                                /* Slot/EP ring topology may change; reset shadow consumer state. */
                                for (uint32_t e = 0u; e < 32u; e++) d.epInitPa[e] = 0ULL;
                            }
                        }
                    }
                    uint64_t dc = d.dcbaap;
                    if (usbValidRamPa(dc))
                        clean_dcache64(dc & ~0xFFFULL, 4096u, 1);
                }
            } else if (slot <= 32u) {
                d.dbEpCount = d.dbEpCount + 1u;
                d.lastSlot = slot;
                d.lastTarget = target;
                uint64_t dc = d.dcbaap;
                const uint32_t dci = (target >= 1u && target <= 31u) ? target : 1u;
                if (usbValidRamPa(dc)) {
                    if (gUsbFlush)
                        clean_dcache64(dc & ~0xFFFULL, 4096u, 1);
                    const auto *dcbaa = reinterpret_cast<const uint64_t *>(phystokv(dc));
                    uint64_t devPa = dcbaa ? dcbaa[slot] : 0ULL;
                    if (usbValidRamPa(devPa)) {
                        d.lastDevCtxPa = devPa;
                        if (gUsbFlush)
                            flush_dcache64(devPa & ~0xFFFULL, 4096u, 1);
                        const auto *ctx = reinterpret_cast<const uint32_t *>(phystokv(devPa));
                        const uint32_t stride = fCsz64 ? 16u : 8u; /* 64-byte vs 32-byte contexts */
                        const uint32_t epOff = dci * stride;
                        if (ctx) {
                            for (uint32_t k = 0u; k < 4u; k++) {
                                d.slotCtx[k] = ctx[k];
                                if (dci == 1u)
                                    d.ep0Ctx[k] = ctx[epOff + k];
                            }
                            const uint64_t rawDeq = (static_cast<uint64_t>(ctx[epOff + 3u]) << 32) | ctx[epOff + 2u];
                            const uint64_t ringPa = rawDeq & ~0xFULL;
                            if (usbValidRamPa(ringPa)) {
                                if (dci == 1u)
                                    d.lastTrbRingPa = ringPa;
                                if (d.epInitPa[dci] != rawDeq) {
                                    d.epInitPa[dci] = rawDeq;
                                    d.epCurPage[dci] = ringPa & ~0xFFFULL;
                                    d.epCurIdx[dci] = static_cast<uint32_t>((ringPa & 0xFFFULL) >> 4);
                                    d.epCurCycle[dci] = static_cast<uint32_t>(rawDeq & 1ULL);
                                }
                                if (gUsbFlush) {
                                    uint64_t curPage = d.epCurPage[dci];
                                    uint32_t curIdx = d.epCurIdx[dci];
                                    uint32_t curCyc = d.epCurCycle[dci];
                                    uint64_t cleanedPage = 0ULL;
                                    for (uint32_t step = 0u; step < 64u && usbValidRamPa(curPage); step++) {
                                        if (curPage != cleanedPage) {
                                            clean_dcache64(curPage, 4096u, 1);
                                            cleanedPage = curPage;
                                        }
                                        const auto *pg = reinterpret_cast<const uint32_t *>(phystokv(curPage));
                                        if (!pg || curIdx >= 256u) break;
                                        const uint32_t w0 = pg[curIdx * 4u + 0u];
                                        const uint32_t w1 = pg[curIdx * 4u + 1u];
                                        const uint32_t w2 = pg[curIdx * 4u + 2u];
                                        const uint32_t w3 = pg[curIdx * 4u + 3u];
                                        if ((w3 & 1u) != curCyc || (w3 & 0xFC00u) == 0u) break;
                                        if (dci == 1u && step < 3u) {
                                            d.trb[step][0] = w0; d.trb[step][1] = w1;
                                            d.trb[step][2] = w2; d.trb[step][3] = w3;
                                        }
                                        const uint32_t ttype = (w3 >> 10) & 0x3Fu;
                                        if (ttype == 6u) { /* Link TRB */
                                            uint64_t nxt = ((static_cast<uint64_t>(w1) << 32) | w0) & ~0xFULL;
                                            if (w3 & 2u) curCyc ^= 1u; /* Toggle Cycle */
                                            if (!usbValidRamPa(nxt)) break;
                                            curPage = nxt & ~0xFFFULL;
                                            curIdx = static_cast<uint32_t>((nxt & 0xFFFULL) >> 4);
                                            continue;
                                        }
                                        if ((ttype == 1u || ttype == 3u) && (w3 & (1u << 6)) == 0u) {
                                            uint64_t bufPa = (static_cast<uint64_t>(w1) << 32) | w0;
                                            uint32_t bufLen = w2 & 0x1FFFFu;
                                            uint64_t alignedPa = bufPa & ~0x3FULL;
                                            uint64_t alignedLen = ((bufLen + (bufPa & 0x3Fu) + 63u) & ~63u);
                                            if (bufLen > 0u && bufLen <= 65536u &&
                                                usbValidRamRange(alignedPa, alignedLen)) {
                                                d.lastDataPa = bufPa;
                                                d.lastDataLen = bufLen;
                                                flush_dcache64(alignedPa, static_cast<unsigned>(alignedLen), 1);
                                            }
                                        }
                                        curIdx++;
                                        if (curIdx >= 256u) break;
                                    }
                                    d.epCurPage[dci] = curPage;
                                    d.epCurIdx[dci] = curIdx;
                                    d.epCurCycle[dci] = curCyc;
                                }
                            }
                        }
                    }
                }
            }
            usbBarrier();
        }
        volatile uint32_t *at = reinterpret_cast<volatile uint32_t *>(static_cast<uint8_t *>(base) + offset);
        at[0] = value;
        usbBarrier();
    }

    void XHCI_WRITE64(void *base, uint32_t offset, uint64_t value) override {
        if (fPortIndex < SP11_USB_NUM_PORTS) {
            UsbRingDiag &d = gRingDiag[fPortIndex];
            const uintptr_t pageOff = reinterpret_cast<uintptr_t>(base) & 0xFFFu;
            if (pageOff == 0x20u && offset == 0x30u && usbValidRamPa(value)) {
                d.dcbaap = value;
                if (gUsbFlush) clean_dcache64(value & ~0xFFFULL, 4096u, 1);
            } else if (pageOff == 0x20u && offset == 0x18u && usbValidRamPa(value & ~0x3FULL)) {
                d.crcr = value & ~0x3FULL;
                if (gUsbFlush) clean_dcache64(d.crcr & ~0xFFFULL, 4096u, 1);
            } else if (pageOff == 0x00u && offset == 0x30u && usbValidRamPa(value & ~0x3FULL)) {
                d.erstba = value & ~0x3FULL;
                if (gUsbFlush) clean_dcache64(d.erstba & ~0xFFFULL, 4096u, 1);
                const auto *erst = reinterpret_cast<const uint64_t *>(phystokv(d.erstba));
                if (erst && usbValidRamRange(erst[0] & ~0xFFFULL, 16384ULL)) {
                    d.erSegPa = erst[0];
                    if (gUsbFlush) flush_dcache64(d.erSegPa & ~0xFFFULL, 16384u, 1);
                }
            } else if (pageOff == 0x00u && offset == 0x50u && usbValidRamPa(value & ~0x3FULL)) {
                d.erstba1 = value & ~0x3FULL;
                if (gUsbFlush) clean_dcache64(d.erstba1 & ~0xFFFULL, 4096u, 1);
                const auto *erst = reinterpret_cast<const uint64_t *>(phystokv(d.erstba1));
                if (erst && usbValidRamRange(erst[0] & ~0xFFFULL, 16384ULL)) {
                    d.er1SegPa = erst[0];
                    if (gUsbFlush) flush_dcache64(d.er1SegPa & ~0xFFFULL, 16384u, 1);
                }
            } else if (pageOff == 0x00u && offset == 0x70u && usbValidRamPa(value & ~0x3FULL)) {
                d.erstba2 = value & ~0x3FULL;
                if (gUsbFlush) clean_dcache64(d.erstba2 & ~0xFFFULL, 4096u, 1);
                const auto *erst = reinterpret_cast<const uint64_t *>(phystokv(d.erstba2));
                if (erst && usbValidRamRange(erst[0] & ~0xFFFULL, 16384ULL)) {
                    d.er2SegPa = erst[0];
                    if (gUsbFlush) flush_dcache64(d.er2SegPa & ~0xFFFULL, 16384u, 1);
                }
            }
        }
        volatile uint32_t *at = reinterpret_cast<volatile uint32_t *>(static_cast<uint8_t *>(base) + offset);
        at[1] = static_cast<uint32_t>(value >> 32);
        usbBarrier();
        at[0] = static_cast<uint32_t>(value);
        usbBarrier();
    }
};

OSDefineMetaClassAndStructors(SP11UsbXhci, AppleUSBXHCI)

namespace {

struct PortState {
    uint32_t gdsc = 0u;
    uint32_t master = 0u;
    uint32_t cfgAxi = 0u;
    uint32_t aggrAxi = 0u;
    uint32_t gsnpsid = 0u;
    uint32_t gctl = 0u;
    uint32_t gusb2 = 0u;
    uint32_t gusb3 = 0u;
    uint32_t gsbus0 = 0u;
    uint32_t gsbus1 = 0u;
    uint32_t guctl = 0u;
    uint32_t guctl1 = 0u;
    uint32_t gfladj = 0u;
    uint32_t qhs = 0u;
    uint32_t hcsparams1 = 0u;
    uint32_t hcsparams2 = 0u;
    uint32_t hccparams1 = 0u;
    uint32_t dboff = 0u;
    uint32_t rtsoff = 0u;
    uint32_t usbcmd = 0u;
    uint32_t usbsts = 0u;
    uint32_t iman = 0u;
    uint32_t iman1 = 0u;
    uint32_t dcbaapLo = 0u;
    uint32_t portsc0 = 0u;
    uint32_t portsc1 = 0u;
    uint32_t portpmsc1 = 0u;
    uint32_t quirkReapply = 0u;
    bool gccReady = false;
    bool snpsOk = false;
    bool started = false;
    UsbRegion xhciReg{};
    UsbRegion globReg{};
    UsbRegion qscratchReg{};
    SP11UsbNub *nub = nullptr;
    SP11UsbXhci *host = nullptr;
};

static PortState gPorts[SP11_USB_NUM_PORTS];
static uint32_t gUsbSmmuBank = 0xFFFFFFFFu;
static uint32_t gUsbKextRc = 0u;
static uint32_t gUsbMode = 0u;
static uint32_t gUsbSmmuOk = 0u;
static char gUsbSmmuDiag[256] = "none";

static void publishUsbStatus(const char *phase, uint32_t devCount, uint32_t lastVidPid)
{
    IORegistryEntry *chosen = IORegistryEntry::fromPath("/chosen", gIODTPlane);
    if (!chosen) return;

    const uint32_t fsr = sp11_usb_smmu_read_fsr();

    char buf[768];
    snprintf(buf, sizeof(buf),
             "mode=%u phase=%s kext=%x smmu=%u(cb=%u,fsr=%08x) devs=%u last=%04x:%04x | "
             "p0(up=%u,irq=%u,id=%08x,gctl=%08x,u2=%08x,fl=%08x,qhs=%08x,q=%u,cmd=%08x,st=%08x,ps=%08x/%08x) | "
             "p1(up=%u,irq=%u,id=%08x,gctl=%08x,u2=%08x,fl=%08x,qhs=%08x,q=%u,cmd=%08x,st=%08x,ps=%08x/%08x)",
             gUsbMode, phase, gUsbKextRc, gUsbSmmuOk,
             (gUsbSmmuBank < 128u) ? gUsbSmmuBank : 999u, fsr,
             devCount, lastVidPid >> 16, lastVidPid & 0xFFFFu,
             gPorts[0].started ? 1u : 0u, gPorts[0].nub ? gPorts[0].nub->fIrqCount : 0u,
             gPorts[0].gsnpsid, gPorts[0].gctl, gPorts[0].gusb2, gPorts[0].gfladj, gPorts[0].qhs,
             gPorts[0].quirkReapply, gPorts[0].usbcmd, gPorts[0].usbsts, gPorts[0].portsc0, gPorts[0].portsc1,
             gPorts[1].started ? 1u : 0u, gPorts[1].nub ? gPorts[1].nub->fIrqCount : 0u,
             gPorts[1].gsnpsid, gPorts[1].gctl, gPorts[1].gusb2, gPorts[1].gfladj, gPorts[1].qhs,
             gPorts[1].quirkReapply, gPorts[1].usbcmd, gPorts[1].usbsts, gPorts[1].portsc0, gPorts[1].portsc1);
    chosen->setProperty("SP11UsbStatus", buf);

    char diag[896];
    snprintf(diag, sizeof(diag),
             "smmu[%s] | "
             "r0(ap=%d ow=%u st=%02x en=%02x fe=%02x fv=%02x w=%u) "
             "r1(ap=%d ow=%u st=%02x en=%02x fe=%02x fv=%02x w=%u) | "
             "p0(h1=%08x h2=%08x hcc=%08x im=%08x/%08x pm1=%08x gu=%08x/%08x u3=%08x) | "
             "p1(h1=%08x h2=%08x hcc=%08x im=%08x/%08x pm1=%08x gu=%08x/%08x u3=%08x)",
             gUsbSmmuDiag,
             gRptr[0].apid, gRptr[0].owner, gRptr[0].status, gRptr[0].en_ctl,
             gRptr[0].force_en, gRptr[0].force_val, gRptr[0].wrote ? 1u : 0u,
             gRptr[1].apid, gRptr[1].owner, gRptr[1].status, gRptr[1].en_ctl,
             gRptr[1].force_en, gRptr[1].force_val, gRptr[1].wrote ? 1u : 0u,
             gPorts[0].hcsparams1, gPorts[0].hcsparams2, gPorts[0].hccparams1,
             gPorts[0].iman, gPorts[0].iman1, gPorts[0].portpmsc1,
             gPorts[0].guctl, gPorts[0].guctl1, gPorts[0].gusb3,
             gPorts[1].hcsparams1, gPorts[1].hcsparams2, gPorts[1].hccparams1,
             gPorts[1].iman, gPorts[1].iman1, gPorts[1].portpmsc1,
             gPorts[1].guctl, gPorts[1].guctl1, gPorts[1].gusb3);
    chosen->setProperty("SP11UsbDiag", diag);

    char trbBuf[896];
    const UsbRingDiag &d0 = gRingDiag[0];
    const UsbRingDiag &d1 = gRingDiag[1];
    snprintf(trbBuf, sizeof(trbBuf),
             "fl=%u dbg=%u sm=%u rst=%u | "
             "p0(cmd=%u ep=%u k=%u io=%u er1=%llx) | "
             "p1(cmd=%u ep=%u k=%u io=%u dev=%llx ring=%llx data=%llx/%u er=%llx er1=%llx "
             "sctx=%08x/%08x/%08x ep0=%08x/%08x/%08x/%08x "
             "t0=%08x.%08x.%08x.%08x t1=%08x.%08x.%08x.%08x "
             "ev0=%08x.%08x.%08x.%08x ev1=%08x.%08x.%08x.%08x)",
             gUsbFlush, gUsbDbg, gUsbSmmuEnable, gUsbReset,
             d0.dbCmdCount, d0.dbEpCount, d0.kickCount,
             gPorts[0].nub ? gPorts[0].nub->fIoIrqCount : 0u,
             static_cast<unsigned long long>(d0.er1SegPa),
             d1.dbCmdCount, d1.dbEpCount, d1.kickCount,
             gPorts[1].nub ? gPorts[1].nub->fIoIrqCount : 0u,
             static_cast<unsigned long long>(d1.lastDevCtxPa),
             static_cast<unsigned long long>(d1.lastTrbRingPa),
             static_cast<unsigned long long>(d1.lastDataPa), d1.lastDataLen,
             static_cast<unsigned long long>(d1.erSegPa),
             static_cast<unsigned long long>(d1.er1SegPa),
             d1.slotCtx[0], d1.slotCtx[1], d1.slotCtx[3],
             d1.ep0Ctx[0], d1.ep0Ctx[1], d1.ep0Ctx[2], d1.ep0Ctx[3],
             d1.trb[0][0], d1.trb[0][1], d1.trb[0][2], d1.trb[0][3],
             d1.trb[1][0], d1.trb[1][1], d1.trb[1][2], d1.trb[1][3],
             d1.evTrb[0], d1.evTrb[1], d1.evTrb[2], d1.evTrb[3],
             d1.ev1Trb[0], d1.ev1Trb[1], d1.ev1Trb[2], d1.ev1Trb[3]);
    chosen->setProperty("SP11UsbTrb", trbBuf);
    if (gUsbMode == 3u)
        chosen->setProperty("SP11UsbRaw", gUsbRawDiag);
    chosen->release();
}

/* Re-apply Hamoa DWC3 host quirks (hamoa.dtsi: dis_u2_susphy, dis_enblslpm, no U3 suspend,
 * no DWC3 global hibernation, host-mode QSCRATCH VBUS override off) after AppleUSBXHCI HCRST. */
static void applyDwc3HostQuirks(uint32_t p, bool force)
{
    if (p >= SP11_USB_NUM_PORTS || !gPorts[p].globReg.va)
        return;
    volatile uint32_t *glob = gPorts[p].globReg.va;
    uint32_t gctl = glob[SP11_DWC3_GCTL / 4u];
    uint32_t u2   = glob[SP11_DWC3_GUSB2PHYCFG0 / 4u];
    uint32_t u3   = glob[SP11_DWC3_GUSB3PIPECTL0 / 4u];
    const uint32_t u2BadMask = (1u << 6) | (1u << 8); /* hamoa.dtsi: dis_u2_susphy_quirk | dis_enblslpm_quirk */
    const uint32_t curMode = (gctl & SP11_DWC3_GCTL_PRTCAP_MASK) >> SP11_DWC3_GCTL_PRTCAP_SHIFT;
    bool changed = false;

    /* Ensure PRTCAPDIR=Host and clear GBLHIBERNATIONEN (bit 2, unsupported by AppleUSBXHCI). */
    if (curMode != SP11_DWC3_GCTL_PRTCAP_HOST || (gctl & (1u << 2)) != 0u) {
        glob[SP11_DWC3_GCTL / 4u] = ((gctl & ~(SP11_DWC3_GCTL_PRTCAP_MASK | (1u << 2))) |
                                     (SP11_DWC3_GCTL_PRTCAP_HOST << SP11_DWC3_GCTL_PRTCAP_SHIFT));
        changed = true;
    }
    if (force || (u2 & u2BadMask) != 0u) {
        glob[SP11_DWC3_GUSB2PHYCFG0 / 4u] = u2 & ~u2BadMask;
        changed = true;
    }
    if (force || (u3 & (1u << 17)) != 0u) {
        glob[SP11_DWC3_GUSB3PIPECTL0 / 4u] = u3 & ~(1u << 17);
        changed = true;
    }
    if (gPorts[p].qscratchReg.va) {
        /* Clear device-mode VBUS override bits in QSCRATCH (matches dwc3-qcom host mode). */
        uint32_t qhs = gPorts[p].qscratchReg.va[0x10u / 4u];
        uint32_t qss = gPorts[p].qscratchReg.va[0x30u / 4u];
        if (force || (qhs & ((1u << 20) | (1u << 28))) != 0u) {
            gPorts[p].qscratchReg.va[0x10u / 4u] = qhs & ~((1u << 20) | (1u << 28));
            changed = true;
        }
        if (force || (qss & (1u << 24)) != 0u) {
            gPorts[p].qscratchReg.va[0x30u / 4u] = qss & ~(1u << 24);
            changed = true;
        }
        gPorts[p].qhs = gPorts[p].qscratchReg.va[0x10u / 4u];
    }
    if (changed) {
        usbBarrier();
        gPorts[p].quirkReapply++;
    }
    gPorts[p].gctl   = glob[SP11_DWC3_GCTL / 4u];
    gPorts[p].gusb2  = glob[SP11_DWC3_GUSB2PHYCFG0 / 4u];
    gPorts[p].gusb3  = glob[SP11_DWC3_GUSB3PIPECTL0 / 4u];
    gPorts[p].gsbus0 = glob[0x100u / 4u];
    gPorts[p].gsbus1 = glob[0x104u / 4u];
    gPorts[p].guctl1 = glob[0x11Cu / 4u];
    gPorts[p].guctl  = glob[0x12Cu / 4u];
    gPorts[p].gfladj = glob[0x630u / 4u];
}

static bool setupCoherentSmmu(const bool active[SP11_USB_NUM_PORTS])
{
    if (!sp11_usb_setup_coherent_smmu(active, &gUsbSmmuBank, gUsbSmmuDiag, sizeof(gUsbSmmuDiag)))
        return false;
    gUsbSmmuOk = 1u;
    return true;
}

static void refreshHostStats(uint32_t *devCountOut, uint32_t *lastVidPidOut)
{
    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        if (!gPorts[p].xhciReg.va) continue;
        const uint32_t cap = gPorts[p].xhciReg.va[0];
        const uint32_t capLen = cap & 0xFFu;
        gPorts[p].hcsparams1 = gPorts[p].xhciReg.va[1];
        gPorts[p].hcsparams2 = gPorts[p].xhciReg.va[2];
        gPorts[p].hccparams1 = gPorts[p].xhciReg.va[4];
        gPorts[p].dboff      = gPorts[p].xhciReg.va[5];
        gPorts[p].rtsoff     = gPorts[p].xhciReg.va[6];
        if (capLen >= 0x20u && capLen <= 0x100u) {
            volatile uint32_t *op = gPorts[p].xhciReg.va + (capLen / 4u);
            gPorts[p].usbcmd    = op[0];
            gPorts[p].usbsts    = op[1];
            gPorts[p].dcbaapLo  = op[0x30u / 4u];
            gPorts[p].portsc0   = op[0x400u / 4u];
            gPorts[p].portsc1   = op[0x410u / 4u];
            gPorts[p].portpmsc1 = op[0x414u / 4u];
        }
        if (gPorts[p].rtsoff >= 0x200u && gPorts[p].rtsoff <= 0x1E00u) {
            gPorts[p].iman  = gPorts[p].xhciReg.va[(gPorts[p].rtsoff + 0x20u) / 4u];
            gPorts[p].iman1 = gPorts[p].xhciReg.va[(gPorts[p].rtsoff + 0x40u) / 4u];
        }
    }
    uint32_t count = 0u, lastVp = 0u;
    OSDictionary *match = IOService::serviceMatching("IOUSBHostDevice");
    OSIterator *it = match ? IOService::getMatchingServices(match) : nullptr;
    while (OSObject *obj = it ? it->getNextObject() : nullptr) {
        count++;
        IORegistryEntry *e = OSDynamicCast(IORegistryEntry, obj);
        OSNumber *vid = e ? OSDynamicCast(OSNumber, e->getProperty("idVendor")) : nullptr;
        OSNumber *pid = e ? OSDynamicCast(OSNumber, e->getProperty("idProduct")) : nullptr;
        if (vid && pid)
            lastVp = (vid->unsigned32BitValue() << 16) | (pid->unsigned32BitValue() & 0xFFFFu);
    }
    OSSafeReleaseNULL(it);
    OSSafeReleaseNULL(match);
    if (devCountOut) *devCountOut = count;
    if (lastVidPidOut) *lastVidPidOut = lastVp;
}

/* Bridge DWC3 Interrupter 1 (Control/Bulk/Intr) and Interrupter 2 (Isoch) events onto the
 * controller's wired GIC SPI via GICD_ISPENDR. Adaptive 1 ms cadence while transfers are active,
 * relaxing to 20 ms when idle, with a stuck-IP backoff guard so an unacknowledged interrupter
 * can never trigger an IRQ storm. */
static void usbImanBridge(void *, wait_result_t)
{
    thread_set_thread_name(current_thread(), "sp11-usb-irq");
    uint32_t lastEp[SP11_USB_NUM_PORTS] = {0u, 0u};
    uint32_t stuck[SP11_USB_NUM_PORTS] = {0u, 0u};
    uint32_t activeTicks = 250u;
    for (;;) {
        bool kicked = false;
        bool throttled = false;
        for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
            if (!gPorts[p].started || !gPorts[p].xhciReg.va || !gPorts[p].nub)
                continue;
            const uint32_t epNow = gRingDiag[p].dbEpCount;
            if (epNow != lastEp[p]) {
                lastEp[p] = epNow;
                stuck[p] = 0u;
                activeTicks = 500u;
            }
            if (!gPorts[p].nub->isEnabled(0))
                continue;
            const uint32_t rts = gPorts[p].rtsoff;
            if (rts < 0x200u || rts > 0x1E00u)
                continue;
            const uint32_t im1 = gPorts[p].xhciReg.va[(rts + 0x40u) / 4u];
            const uint32_t im2 = gPorts[p].xhciReg.va[(rts + 0x60u) / 4u];
            const bool want1 = ((im1 & 3u) == 3u) && gPorts[p].nub->isEnabled(1);
            const bool want2 = ((im2 & 3u) == 3u) && gPorts[p].nub->isEnabled(2);
            if (want1 || want2) {
                if (stuck[p] < 8u) {
                    stuck[p]++;
                    gRingDiag[p].kickCount = gRingDiag[p].kickCount + 1u;
                    sp11UsbKickSpi(gPorts[p].nub->fIntId);
                    kicked = true;
                    activeTicks = 500u;
                } else {
                    throttled = true;
                }
            } else {
                stuck[p] = 0u;
            }
        }
        if (throttled) {
            IOSleep(50);
            for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) stuck[p] = 0u;
        } else if (kicked || activeTicks > 0u) {
            if (activeTicks > 0u) activeTicks--;
            IOSleep(1);
        } else {
            IOSleep(20);
        }
    }
}

static void usbWorker(void *, wait_result_t)
{
    thread_set_thread_name(current_thread(), "sp11-usb");
    /* Wait briefly for platform + prelinked kext catalog to finish early init. */
    IOSleep(2500);

    UsbRegion gcc{};
    if (!gcc.mapPhys(SP11_GCC_BASE, 0x110000ULL)) {
        publishUsbStatus("gcc-map-fail", 0u, 0u);
        thread_terminate(current_thread());
        return;
    }

    bool ready[SP11_USB_NUM_PORTS] = {false, false};
    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        const struct sp11_usb_port_hw *hw = sp11_usb_port_desc(p);
        gPorts[p].gdsc    = gcc.va[hw->gcc_gdsc_off / 4u];
        gPorts[p].master  = gcc.va[hw->gcc_master_off / 4u];
        gPorts[p].cfgAxi  = gcc.va[hw->gcc_cfg_axi_off / 4u];
        gPorts[p].aggrAxi = gcc.va[hw->gcc_aggr_axi_off / 4u];
        gPorts[p].gccReady = sp11_usb_gcc_ready(gPorts[p].gdsc, gPorts[p].master);
        if (!gPorts[p].gccReady) {
            IOLog(USB_LOG "port%u GCC gate off (gdsc=0x%08x master=0x%08x) - skipping\n",
                  p, gPorts[p].gdsc, gPorts[p].master);
            continue;
        }

        if (!gPorts[p].globReg.mapPhys(hw->core_base + SP11_USB_DWC3_GLOBAL_OFF, SP11_USB_DWC3_GLOBAL_SIZE))
            continue;
        (void)gPorts[p].qscratchReg.mapPhys(hw->core_base + 0xF8800ULL, 0x1000u);
        gPorts[p].gsnpsid = gPorts[p].globReg.va[SP11_DWC3_GSNPSID / 4u];
        gPorts[p].gctl    = gPorts[p].globReg.va[SP11_DWC3_GCTL / 4u];
        gPorts[p].gusb2   = gPorts[p].globReg.va[SP11_DWC3_GUSB2PHYCFG0 / 4u];
        gPorts[p].gsbus0  = gPorts[p].globReg.va[0x100u / 4u];
        gPorts[p].gfladj  = gPorts[p].globReg.va[0x630u / 4u];
        if (gPorts[p].qscratchReg.va)
            gPorts[p].qhs = gPorts[p].qscratchReg.va[0x10u / 4u];
        gPorts[p].snpsOk  = sp11_usb_snpsid_valid(gPorts[p].gsnpsid);

        if (gPorts[p].snpsOk && gPorts[p].xhciReg.mapPhys(hw->core_base, 0x2000u)) {
            ready[p] = true;
            if (gUsbMode >= 2u) {
                if (gUsbReset) {
                    /* Optional DWC3 core soft reset (matches dwc3_set_mode / QcomDwc3) + disable SS/HS park mode. */
                    volatile uint32_t *gctl = gPorts[p].globReg.va + (SP11_DWC3_GCTL / 4u);
                    *gctl = *gctl | (1u << 11);
                    usbBarrier();
                    IOSleep(100);
                    *gctl = *gctl & ~(1u << 11);
                    usbBarrier();
                    gPorts[p].globReg.va[0x11Cu / 4u] |= (1u << 17) | (1u << 16); /* GUCTL1: PARKMODE_DISABLE_SS|HS */
                    usbBarrier();
                    /* Issue USB 3.0 Warm Port Reset if a SuperSpeed device was left configured by UEFI. */
                    const uint32_t capLen = gPorts[p].xhciReg.va[0] & 0xFFu;
                    if (capLen >= 0x20u && capLen <= 0x100u) {
                        volatile uint32_t *op = gPorts[p].xhciReg.va + (capLen / 4u);
                        uint32_t ps1 = op[0x410u / 4u];
                        if (ps1 & 1u) {
                            op[0x410u / 4u] = (ps1 & 0x0E000200u) | (1u << 31) | (1u << 9); /* WPR | PP */
                            usbBarrier();
                            IOSleep(120);
                        }
                    }
                }
                applyDwc3HostQuirks(p, true);
            }
        } else {
            gPorts[p].globReg.release();
            gPorts[p].qscratchReg.release();
        }
        IOLog(USB_LOG "port%u probe gdsc=0x%08x master=0x%08x snps=0x%08x gctl=0x%08x u2=0x%08x fl=0x%08x ready=%u\n",
              p, gPorts[p].gdsc, gPorts[p].master, gPorts[p].gsnpsid, gPorts[p].gctl,
              gPorts[p].gusb2, gPorts[p].gfladj, ready[p] ? 1u : 0u);
    }
    gcc.release();
    sp11_usb_probe_smb2360_repeaters(gUsbMode >= 2u && gUsbRptr != 0u, gRptr);

    uint32_t devCount = 0u, lastVp = 0u;
    refreshHostStats(&devCount, &lastVp);
    if (gUsbMode < 2u) {
        publishUsbStatus("ro-ok", devCount, lastVp);
        thread_terminate(current_thread());
        return;
    }

    if (!ready[0] && !ready[1]) {
        publishUsbStatus("no-ports", 0u, 0u);
        thread_terminate(current_thread());
        return;
    }

    if (gUsbMode == 3u) {
        if (gUsbSmmuEnable)
            (void)setupCoherentSmmu(ready);
        uint32_t rp = ready[1] ? 1u : 0u;
        sp11_usb_run_raw_xhci_selftest(rp, gPorts[rp].globReg.va, gPorts[rp].qscratchReg.va,
                                       gUsbRawDiag, sizeof(gUsbRawDiag));
        refreshHostStats(&devCount, &lastVp);
        publishUsbStatus("raw-done", devCount, lastVp);
        thread_terminate(current_thread());
        return;
    }

    if (gUsbSmmuEnable) {
        if (!setupCoherentSmmu(ready)) {
            publishUsbStatus("smmu-fail", 0u, 0u);
            thread_terminate(current_thread());
            return;
        }
    } else {
        snprintf(gUsbSmmuDiag, sizeof(gUsbSmmuDiag), "bypass-uefi-cb3");
        gUsbSmmuOk = 2u;
    }

    /* Load Apple's prelinked AppleUSBXHCI & IOUSBHostFamily before registering SP11UsbXhci. */
    const OSReturn kextRc = OSKextLoadKextWithIdentifier("com.apple.driver.usb.AppleUSBXHCI");
    gUsbKextRc = static_cast<uint32_t>(kextRc);
    if (kextRc != kOSReturnSuccess && kextRc != kOSKextReturnStartStopError) {
        publishUsbStatus("kext-fail", 0u, 0u);
        thread_terminate(current_thread());
        return;
    }

    void *modHandle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
    if (!modHandle) {
        publishUsbStatus("premod-fail", 0u, 0u);
        thread_terminate(current_thread());
        return;
    }
    sp11_usb_static_init();
    if (OSMetaClass::postModLoad(modHandle)) {
        publishUsbStatus("postmod-fail", 0u, 0u);
        thread_terminate(current_thread());
        return;
    }

    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform) {
        publishUsbStatus("no-platform", 0u, 0u);
        thread_terminate(current_thread());
        return;
    }

    uint32_t startedAny = 0u;
    for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
        if (!ready[p]) continue;
        const struct sp11_usb_port_hw *hw = sp11_usb_port_desc(p);

        SP11UsbNub *nub = OSTypeAlloc(SP11UsbNub);
        IODeviceMemory *range = IODeviceMemory::withRange(hw->core_base, SP11_USB_XHCI_WINDOW_SIZE);
        const OSObject *rangeObj = range;
        OSArray *ranges = rangeObj ? OSArray::withObjects(&rangeObj, 1u) : nullptr;
        uint32_t busNum = p;
        OSData *busProp = OSData::withBytes(&busNum, sizeof(busNum));

        bool ok = false;
        if (nub && nub->initPort(p, hw->intid, gPorts[p].xhciReg.va, gPorts[p].rtsoff) && ranges && busProp) {
            char name[16];
            snprintf(name, sizeof(name), "usb-host%u", p);
            nub->setDeviceMemory(ranges);
            nub->setName(name);
            nub->setProperty("bus-number", busProp);
            if (nub->attach(platform)) {
                nub->registerService();
                SP11UsbXhci *host = OSTypeAlloc(SP11UsbXhci);
                if (host && host->init() && host->attach(nub)) {
                    host->fPortIndex = p;
                    host->fCsz64 = ((gPorts[p].hccparams1 >> 2) & 1u) != 0u;
                    if (gUsbDbg)
                        *reinterpret_cast<uint32_t *>(reinterpret_cast<uint8_t *>(host) + 0x534u) |= 0x00000004u; /* command/doorbell only; avoid primaryInterrupt vc-text flood */
                    ok = host->start(nub);
                    if (!ok) {
                        host->detach(nub);
                    } else {
                        /* Re-apply DWC3 eUSB2 non-suspend quirks right after AppleUSBXHCI's HCRST. */
                        applyDwc3HostQuirks(p, true);
                        gPorts[p].host = host;
                        gPorts[p].nub = nub;
                        gPorts[p].started = true;
                        startedAny++;
                    }
                }
                OSSafeReleaseNULL(host);
            }
        }
        OSSafeReleaseNULL(busProp);
        OSSafeReleaseNULL(ranges);
        OSSafeReleaseNULL(range);
        if (!ok && nub) {
            nub->terminate(kIOServiceSynchronous);
            nub->release();
        }
        IOLog(USB_LOG "port%u AppleUSBXHCI start=%u (base=0x%llx spi=%u)\n",
              p, ok ? 1u : 0u, static_cast<unsigned long long>(hw->core_base), hw->intid - 32u);
    }

    publishUsbStatus(startedAny ? "running" : "start-fail", 0u, 0u);
    if (!startedAny) {
        thread_terminate(current_thread());
        return;
    }

    if (gUsbKick && gUsbGicd.mapPhys(SP11_GICD_BASE, 0x1000ULL)) {
        thread_t irqTh = nullptr;
        if (kernel_thread_start(usbImanBridge, nullptr, &irqTh) == KERN_SUCCESS && irqTh)
            thread_deallocate(irqTh);
    }

    for (uint32_t tick = 0u;; tick++) {
        IOSleep(100);
        for (uint32_t p = 0u; p < SP11_USB_NUM_PORTS; p++) {
            if (gPorts[p].started)
                applyDwc3HostQuirks(p, false);
        }
        if ((tick % 20u) == 0u) {
            refreshHostStats(&devCount, &lastVp);
            publishUsbStatus("running", devCount, lastVp);
        }
    }
}

} /* namespace */

extern "C" int sp11_usb_service_attach(void)
{
    unsigned mode = 0u;
    if (!PE_parse_boot_argn("sp11-usb", &mode, sizeof(mode)) || mode == 0u)
        return 0;
    gUsbMode = mode;
    unsigned fl = 0u;
    PE_parse_boot_argn("sp11-usb-flush", &fl, sizeof(fl));
    gUsbFlush = fl;
    unsigned kick = 1u;
    PE_parse_boot_argn("sp11-usb-kick", &kick, sizeof(kick));
    gUsbKick = kick;
    unsigned dbg = 0u;
    PE_parse_boot_argn("sp11-usb-dbg", &dbg, sizeof(dbg));
    gUsbDbg = dbg;
    unsigned sm = 1u;
    PE_parse_boot_argn("sp11-usb-smmu", &sm, sizeof(sm));
    gUsbSmmuEnable = sm;
    unsigned rst = 0u;
    PE_parse_boot_argn("sp11-usb-reset", &rst, sizeof(rst));
    gUsbReset = rst;
    unsigned rptr = 1u;
    PE_parse_boot_argn("sp11-usb-rptr", &rptr, sizeof(rptr));
    gUsbRptr = rptr;
    thread_t th = nullptr;
    if (kernel_thread_start(usbWorker, nullptr, &th) == KERN_SUCCESS && th) {
        thread_deallocate(th);
        return 1;
    }
    return -1;
}
