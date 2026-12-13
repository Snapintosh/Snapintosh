/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Type Cover IOHIDDevice bridge for macOS 27.3 WindowServer.
 *
 * Exposes one IOHIDDevice with standard USB HID reports:
 *   - Report 0x05: 8-byte boot keyboard (modifiers + 6 keys, usages 0..0xA4)
 *   - Report 0x06: 2-byte consumer control keys (brightness/volume/media)
 *   - Report 0x1A: 7-byte 2-button relative pointer + vertical/horizontal scroll
 *
 * Fed live by SP11SamBus (GENI UART2 0x00B88000) via sp11_sam_register_hid_sink().
 * Compiled against public IOHIDFamily headers and bound to the prelinked macOS 27.3
 * IOHIDDevice class with exact arm64e PAC diversity verification.
 */
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOCommandGate.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOWorkLoop.h>
#include <IOKit/hid/IOHIDDevice.h>
#include <kern/clock.h>
#include <kern/thread.h>
#include <libkern/OSKextLib.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSString.h>
#include <mach/kmod.h>
#include <pexpert/pexpert.h>
#include <string.h>

extern "C" {
#include "sam-mt2.h"
}

extern "C" kmod_info_t g_kernel_kmod_info;
extern "C" void sp11_sam_hid_device_static_init(void) __asm__("__GLOBAL__sub_I_SP11SamHidDevice.cpp");

struct sp11_sam_hid_sink {
    void *ctx;
    void (*on_key)(void *ctx, uint32_t page, uint32_t usage, uint32_t down);
    void (*on_ptr)(void *ctx, int32_t dx, int32_t dy, uint32_t buttons);
    void (*on_scroll)(void *ctx, int32_t axis1_fixed, int32_t axis2_fixed);
    void *mt2_ctx;
    void (*on_ptp_raw)(void *mt2_ctx, const uint8_t *data, size_t len);
};
extern "C" void sp11_sam_register_hid_sink(const struct sp11_sam_hid_sink *sink);

namespace {

constexpr uint8_t kReportKeyboard = 0x05u;
constexpr uint8_t kReportConsumer = 0x06u;
constexpr uint8_t kReportPointer  = 0x1Au;
constexpr uint32_t kMaxReportBytes = 16u;

__attribute__((section("__DATA_CONST,__const")))
const uint8_t kSp11TypeCoverDescriptor[] = {
    /* Keyboard (Report ID 0x05): 8 modifiers, 1 reserved byte, 6 keys (0..0xA4). */
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, kReportKeyboard,
    0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    0x95, 0x01, 0x75, 0x08, 0x81, 0x03,
    0x05, 0x07, 0x19, 0x00, 0x2A, 0xA4, 0x00, 0x15, 0x00, 0x26, 0xA4, 0x00, 0x95, 0x06, 0x75, 0x08, 0x81, 0x00,
    0xC0,
    /* Consumer Control (Report ID 0x06): single 16-bit usage (0..0x2FF). */
    0x05, 0x0C, 0x09, 0x01, 0xA1, 0x01, 0x85, kReportConsumer,
    0x19, 0x00, 0x2A, 0xFF, 0x02, 0x15, 0x00, 0x26, 0xFF, 0x02, 0x75, 0x10, 0x95, 0x01, 0x81, 0x00,
    0xC0,
    /* Relative Pointer (Report ID 0x1A): 2 buttons, signed 16-bit X/Y at 828 counts/inch, signed 8-bit wheel & pan. */
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x85, kReportPointer,
    0x09, 0x01, 0xA1, 0x00,
    0x05, 0x09, 0x19, 0x01, 0x29, 0x02, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x02, 0x81, 0x02,
    0x95, 0x06, 0x81, 0x03,
    0xA4, 0x65, 0x13, 0x55, 0x0D, 0x37, 0x6B, 0x65, 0xFF, 0xFF, 0x47, 0x95, 0x9A, 0x00, 0x00,
    0x05, 0x01, 0x09, 0x30, 0x09, 0x31, 0x16, 0x01, 0x80, 0x26, 0xFF, 0x7F, 0x75, 0x10, 0x95, 0x02, 0x81, 0x06, 0xB4,
    0x05, 0x01, 0x09, 0x38, 0x15, 0x81, 0x25, 0x7F, 0x75, 0x08, 0x95, 0x01, 0x81, 0x06,
    0x05, 0x0C, 0x0A, 0x38, 0x02, 0x81, 0x06,
    0xC0, 0xC0,
};

inline int16_t clampS16(int32_t v)
{
    if (v > 32767) return 32767;
    if (v < -32768) return -32768;
    return static_cast<int16_t>(v);
}

inline int8_t clampS8(int32_t v)
{
    if (v > 127) return 127;
    if (v < -127) return -127;
    return static_cast<int8_t>(v);
}

}  // namespace

extern "C" {
volatile uint32_t sp11_hid_started = 0u;
volatile uint32_t sp11_hid_reports_sent = 0u;
volatile uint32_t sp11_hid_reports_failed = 0u;
}

class SP11SamHidDevice : public IOHIDDevice {
    OSDeclareDefaultStructors(SP11SamHidDevice)

    static constexpr unsigned kReportPoolSize = 8u;
    IOWorkLoop *fLoop = nullptr;
    IOCommandGate *fGate = nullptr;
    IOBufferMemoryDescriptor *fReportPool[kReportPoolSize] = {};
    unsigned fPoolIdx = 0u;
    bool fGateAdded = false;
    bool fStopping = false;
    bool fReporting = false;

    uint8_t fMods = 0u;
    uint8_t fKeys[6] = {};
    uint8_t fButtons = 0u;
    int32_t fScrollVAcc = 0;
    int32_t fScrollHAcc = 0;

    static IOReturn submitAction(OSObject *owner, void *bytes, void *length, void *, void *)
    {
        auto *self = OSDynamicCast(SP11SamHidDevice, owner);
        if (!self || self->fStopping || self->fReporting)
            return kIOReturnNotReady;
        const uintptr_t count = reinterpret_cast<uintptr_t>(length);
        if (!count || count > kMaxReportBytes)
            return kIOReturnBadArgument;
        IOBufferMemoryDescriptor *buf = self->fReportPool[self->fPoolIdx];
        if (!buf)
            return kIOReturnNotReady;
        self->fPoolIdx = (self->fPoolIdx + 1u) % kReportPoolSize;
        self->fReporting = true;
        buf->setLength(count);
        IOReturn rc = (buf->writeBytes(0, bytes, count) == count)
                          ? self->handleReport(buf, kIOHIDReportTypeInput, 0)
                          : kIOReturnNoSpace;
        self->fReporting = false;
        if (rc == kIOReturnSuccess)
            __atomic_fetch_add(&sp11_hid_reports_sent, 1u, __ATOMIC_RELAXED);
        else
            __atomic_fetch_add(&sp11_hid_reports_failed, 1u, __ATOMIC_RELAXED);
        return rc;
    }

    void submitReport(const uint8_t *bytes, uint32_t length)
    {
        if (!fGate || fStopping || !bytes || !length || length > kMaxReportBytes)
            return;
        fGate->runAction(submitAction, const_cast<uint8_t *>(bytes),
                         reinterpret_cast<void *>(static_cast<uintptr_t>(length)));
    }

public:
    using IOHIDDevice::getReport;
    using IOHIDDevice::setReport;

    void handleSamKey(uint32_t page, uint32_t usage, uint32_t down)
    {
        if (page == 0x07u) {
            if (usage >= 0xE0u && usage <= 0xE7u) {
                uint8_t bit = static_cast<uint8_t>(1u << (usage - 0xE0u));
                if (down) fMods |= bit;
                else fMods &= static_cast<uint8_t>(~bit);
            } else if (usage > 0u && usage <= 0xA4u) {
                uint8_t code = static_cast<uint8_t>(usage);
                if (down) {
                    bool present = false;
                    for (unsigned i = 0; i < 6u; i++) {
                        if (fKeys[i] == code) { present = true; break; }
                    }
                    if (!present) {
                        for (unsigned i = 0; i < 6u; i++) {
                            if (fKeys[i] == 0u) { fKeys[i] = code; break; }
                        }
                    }
                } else {
                    for (unsigned i = 0; i < 6u; i++) {
                        if (fKeys[i] == code) fKeys[i] = 0u;
                    }
                }
            }
            uint8_t pkt[9] = {kReportKeyboard, fMods, 0u,
                              fKeys[0], fKeys[1], fKeys[2], fKeys[3], fKeys[4], fKeys[5]};
            submitReport(pkt, sizeof(pkt));
        } else if (page == 0x0Cu && usage <= 0x2FFu) {
            uint16_t u = down ? static_cast<uint16_t>(usage) : 0u;
            uint8_t pkt[3] = {kReportConsumer, static_cast<uint8_t>(u & 0xFFu),
                              static_cast<uint8_t>(u >> 8)};
            submitReport(pkt, sizeof(pkt));
        }
    }

    void handleSamPtr(int32_t dx, int32_t dy, uint32_t buttons)
    {
        fScrollVAcc = 0;
        fScrollHAcc = 0;
        fButtons = static_cast<uint8_t>(buttons & 0x03u);
        int16_t sx = clampS16(dx);
        int16_t sy = clampS16(dy);
        uint8_t pkt[8] = {
            kReportPointer,
            fButtons,
            static_cast<uint8_t>(sx & 0xFF), static_cast<uint8_t>((sx >> 8) & 0xFF),
            static_cast<uint8_t>(sy & 0xFF), static_cast<uint8_t>((sy >> 8) & 0xFF),
            0u, 0u,
        };
        submitReport(pkt, sizeof(pkt));
    }

    void handleSamScroll(int32_t axis1_fixed, int32_t axis2_fixed)
    {
        /* Accumulate 16.16 fixed-point detents so gentle two-finger scrolls emit +/-1 steps cleanly. */
        fScrollVAcc += axis1_fixed;
        fScrollHAcc += axis2_fixed;
        int32_t v_steps = fScrollVAcc / 65536;
        int32_t h_steps = fScrollHAcc / 65536;
        fScrollVAcc -= v_steps * 65536;
        fScrollHAcc -= h_steps * 65536;
        int8_t wheel = clampS8(v_steps);
        int8_t pan = clampS8(h_steps);
        if (wheel == 0 && pan == 0)
            return;
        uint8_t pkt[8] = {
            kReportPointer, fButtons, 0u, 0u, 0u, 0u,
            static_cast<uint8_t>(wheel), static_cast<uint8_t>(pan),
        };
        submitReport(pkt, sizeof(pkt));
    }

    IOWorkLoop *getWorkLoop() const override { return fLoop; }

    IOReturn getReport(IOMemoryDescriptor *, IOHIDReportType, IOOptionBits) override
    {
        return kIOReturnUnsupported;
    }

    IOReturn setReport(IOMemoryDescriptor *, IOHIDReportType, IOOptionBits) override
    {
        return kIOReturnUnsupported;
    }

    IOReturn newReportDescriptor(IOMemoryDescriptor **descriptor) const override
    {
        if (!descriptor) return kIOReturnBadArgument;
        *descriptor = IOBufferMemoryDescriptor::withBytes(
            kSp11TypeCoverDescriptor, sizeof(kSp11TypeCoverDescriptor), kIODirectionNone);
        return *descriptor ? kIOReturnSuccess : kIOReturnNoMemory;
    }

    OSString *newTransportString() const override { return OSString::withCString("Serial"); }
    OSString *newManufacturerString() const override { return OSString::withCString("Microsoft"); }
    OSString *newProductString() const override { return OSString::withCString("Surface Pro 11 Type Cover"); }
    OSNumber *newVendorIDNumber() const override { return OSNumber::withNumber(0x045Eu, 32); }
    OSNumber *newProductIDNumber() const override { return OSNumber::withNumber(0x09C0u, 32); }

    bool start(IOService *provider) override
    {
        fLoop = IOWorkLoop::workLoop();
        if (!fLoop) return false;
        fGate = IOCommandGate::commandGate(this);
        if (!fGate || fLoop->addEventSource(fGate) != kIOReturnSuccess)
            return false;
        fGateAdded = true;
        for (unsigned i = 0; i < kReportPoolSize; i++) {
            fReportPool[i] = IOBufferMemoryDescriptor::withCapacity(kMaxReportBytes, kIODirectionNone);
            if (!fReportPool[i]) return false;
        }
        if (!setProperty("HIDDefaultBehavior", true)) return false;
        if (!IOHIDDevice::start(provider)) return false;
        __atomic_store_n(&sp11_hid_started, 1u, __ATOMIC_RELEASE);
        return true;
    }

    void stop(IOService *provider) override
    {
        sp11_sam_register_hid_sink(nullptr);
        if (fGateAdded) {
            fGate->runAction([](OSObject *owner, void *, void *, void *, void *) -> IOReturn {
                static_cast<SP11SamHidDevice *>(owner)->fStopping = true;
                return kIOReturnSuccess;
            });
        }
        IOHIDDevice::stop(provider);
    }

    void free() override
    {
        if (fGateAdded && fLoop && fGate)
            fLoop->removeEventSource(fGate);
        for (unsigned i = 0; i < kReportPoolSize; i++)
            OSSafeReleaseNULL(fReportPool[i]);
        OSSafeReleaseNULL(fGate);
        OSSafeReleaseNULL(fLoop);
        IOHIDDevice::free();
    }
};

OSDefineMetaClassAndStructors(SP11SamHidDevice, IOHIDDevice)

/* Native Apple Magic Trackpad 2 (0x05AC:0x0265, Built-In=true) IOHIDDevice so macOS's
 * prelinked AppleMultitouchDriver binds directly for System Settings -> Trackpad, MacBook
 * acceleration, tap-to-click, inertial scrolling, pinch-to-zoom, and 3/4-finger gestures. */
class SP11SamTrackpadDevice : public IOHIDDevice {
    OSDeclareDefaultStructors(SP11SamTrackpadDevice)

    static constexpr unsigned kMt2PoolSize = 8u;
    IOWorkLoop *fLoop = nullptr;
    IOCommandGate *fGate = nullptr;
    IOLock *fQueryLock = nullptr;
    IOBufferMemoryDescriptor *fReportPool[kMt2PoolSize] = {};
    unsigned fPoolIdx = 0u;
    struct sam_mt2_state fMt2 = {};
    uint64_t fStartUptime = 0u;
    uint32_t fPtpReports = 0u;
    uint32_t fMt2Reports = 0u;
    uint32_t fGetLogs = 0u;
    uint32_t fSetLogs = 0u;
    bool fGateAdded = false;
    bool fStopping = false;
    bool fReporting = false;

    static IOReturn submitMt2Action(OSObject *owner, void *bytes, void *length, void *, void *)
    {
        auto *self = OSDynamicCast(SP11SamTrackpadDevice, owner);
        if (!self || self->fStopping || self->fReporting)
            return kIOReturnNotReady;
        const uintptr_t count = reinterpret_cast<uintptr_t>(length);
        if (!count || count > SAM_MT2_MAX_REPORT_LEN)
            return kIOReturnBadArgument;
        IOBufferMemoryDescriptor *buf = self->fReportPool[self->fPoolIdx];
        if (!buf)
            return kIOReturnNotReady;
        self->fPoolIdx = (self->fPoolIdx + 1u) % kMt2PoolSize;
        self->fReporting = true;
        buf->setLength(count);
        IOReturn rc = (buf->writeBytes(0, bytes, count) == count)
                          ? self->handleReport(buf, kIOHIDReportTypeInput, 0)
                          : kIOReturnNoSpace;
        self->fReporting = false;
        if (rc == kIOReturnSuccess)
            self->fMt2Reports++;
        return rc;
    }

    static void emitMt2(void *ctx, const uint8_t *pkt, size_t len)
    {
        auto *self = static_cast<SP11SamTrackpadDevice *>(ctx);
        if (!self || !self->fGate || self->fStopping || !pkt || !len || len > SAM_MT2_MAX_REPORT_LEN)
            return;
        uint8_t copy[SAM_MT2_MAX_REPORT_LEN];
        memcpy(copy, pkt, len);
        self->fGate->runAction(submitMt2Action, copy, reinterpret_cast<void *>(static_cast<uintptr_t>(len)));
    }

    uint64_t nowMs() const
    {
        uint64_t now = 0u, ns = 0u;
        clock_get_uptime(&now);
        uint64_t delta = (now >= fStartUptime) ? (now - fStartUptime) : 0ULL;
        absolutetime_to_nanoseconds(delta, &ns);
        return ns / 1000000ULL;
    }

public:
    using IOHIDDevice::getReport;
    using IOHIDDevice::setReport;

    IOWorkLoop *getWorkLoop() const override { return fLoop; }

    IOReturn newReportDescriptor(IOMemoryDescriptor **descriptor) const override
    {
        if (!descriptor) return kIOReturnBadArgument;
        size_t len = 0u;
        const uint8_t *desc = sam_mt2_report_descriptor(&len);
        *descriptor = IOBufferMemoryDescriptor::withBytes(desc, len, kIODirectionNone);
        return *descriptor ? kIOReturnSuccess : kIOReturnNoMemory;
    }

    IOReturn setReport(IOMemoryDescriptor *report, IOHIDReportType reportType, IOOptionBits options) override
    {
        const uint8_t rid = static_cast<uint8_t>(options & 0xFFu);
        uint8_t tmp[64];
        size_t n = 0u;
        if (report) {
            n = report->getLength();
            if (n > sizeof(tmp)) n = sizeof(tmp);
            if (n > 0u) report->readBytes(0, tmp, n);
        }
        if (fQueryLock) {
            IOLockLock(fQueryLock);
            sam_mt2_handle_set_report(&fMt2, rid, tmp, n);
            IOLockUnlock(fQueryLock);
        }
        if (fSetLogs < 16u) {
            fSetLogs++;
            IOLog("SP11SamTrackpad: MT2 setReport type=%u rid=0x%02x len=%u\n",
                  static_cast<unsigned>(reportType), static_cast<unsigned>(rid), static_cast<unsigned>(n));
        }
        return kIOReturnSuccess;
    }

    IOReturn getReport(IOMemoryDescriptor *report, IOHIDReportType reportType, IOOptionBits options) override
    {
        if (!report || !fQueryLock) return kIOReturnBadArgument;
        const uint8_t rid = static_cast<uint8_t>(options & 0xFFu);
        uint8_t buf[80];
        IOLockLock(fQueryLock);
        size_t n = sam_mt2_handle_get_report(&fMt2, rid, buf, sizeof(buf));
        IOLockUnlock(fQueryLock);
        if (fGetLogs < 16u) {
            fGetLogs++;
            IOLog("SP11SamTrackpad: MT2 getReport type=%u rid=0x%02x -> %u bytes\n",
                  static_cast<unsigned>(reportType), static_cast<unsigned>(rid), static_cast<unsigned>(n));
        }
        if (n == 0u) return kIOReturnUnsupported;
        const size_t cap = report->getLength();
        const size_t wlen = (n < cap) ? n : cap;
        return (report->writeBytes(0, buf, wlen) == wlen) ? kIOReturnSuccess : kIOReturnNoSpace;
    }

    OSString *newTransportString() const override { return OSString::withCString("USB"); }
    OSString *newManufacturerString() const override { return OSString::withCString("Apple Inc."); }
    OSString *newProductString() const override { return OSString::withCString("Magic Trackpad 2"); }
    OSString *newSerialNumberString() const override { return OSString::withCString("SNAP-SP11-MT2"); }
    OSNumber *newVendorIDNumber() const override { return OSNumber::withNumber(SAM_MT2_VENDOR_ID, 32); }
    OSNumber *newProductIDNumber() const override { return OSNumber::withNumber(SAM_MT2_PRODUCT_ID, 32); }
    OSNumber *newVersionNumber() const override { return OSNumber::withNumber(0x0804u, 32); }
    OSNumber *newLocationIDNumber() const override { return OSNumber::withNumber(0x53414D03u, 32); }
    OSNumber *newPrimaryUsagePageNumber() const override { return OSNumber::withNumber(0x01u, 32); }
    OSNumber *newPrimaryUsageNumber() const override { return OSNumber::withNumber(0x02u, 32); }

    void publishStats()
    {
        OSDictionary *d = OSDictionary::withCapacity(6);
        if (!d) return;
        auto put = [d](const char *key, uint64_t val) {
            if (OSNumber *n = OSNumber::withNumber(val, 32)) {
                d->setObject(key, n);
                n->release();
            }
        };
        put("PtpReports", fPtpReports);
        put("Mt2Reports", fMt2Reports);
        put("MaxFingers", fMt2.stat_max_mt2_fingers);
        put("Cc3Packets", fMt2.stat_cc3_pkts);
        put("GetReports", fGetLogs);
        put("SetReports", fSetLogs);
        setProperty("SP11TrackpadStats", d);
        d->release();
    }

    void handlePtpReport(const uint8_t *data, size_t len)
    {
        if (fStopping || !data || len < 15u) return;
        fPtpReports++;
        sam_mt2_feed_ptp(&fMt2, data, len, nowMs(), emitMt2, this);
        if (fPtpReports == 1u || (fPtpReports % 200u) == 0u) {
            publishStats();
            IOLog("SP11SamTrackpad: MT2 ptp=%u mt2_out=%u max_f=%u\n",
                  fPtpReports, fMt2Reports, fMt2.stat_max_mt2_fingers);
        }
    }

    bool start(IOService *provider) override
    {
        sam_mt2_init(&fMt2);
        clock_get_uptime(&fStartUptime);
        fLoop = IOWorkLoop::workLoop();
        if (!fLoop) return false;
        fGate = IOCommandGate::commandGate(this);
        if (!fGate || fLoop->addEventSource(fGate) != kIOReturnSuccess)
            return false;
        fGateAdded = true;
        fQueryLock = IOLockAlloc();
        if (!fQueryLock) return false;
        for (unsigned i = 0; i < kMt2PoolSize; i++) {
            fReportPool[i] = IOBufferMemoryDescriptor::withCapacity(SAM_MT2_MAX_REPORT_LEN, kIODirectionNone);
            if (!fReportPool[i]) return false;
        }
        /* Mark as built-in so macOS treats it like a MacBook internal trackpad in System Settings.
         * Do not set HIDDefaultBehavior here — it lets generic AppleUserHIDEventDriver pre-empt
         * AppleMultitouchTrackpadHIDEventDriver (matched via AppleTopCaseDriverV2 for 0x05AC:0x0265). */
        if (!setProperty("Built-In", kOSBooleanTrue)) return false;
        if (!IOHIDDevice::start(provider)) return false;
        publishStats();
        return true;
    }

    void stop(IOService *provider) override
    {
        fStopping = true;
        if (fGateAdded) {
            fGate->runAction([](OSObject *owner, void *, void *, void *, void *) -> IOReturn {
                static_cast<SP11SamTrackpadDevice *>(owner)->fStopping = true;
                return kIOReturnSuccess;
            });
        }
        IOHIDDevice::stop(provider);
    }

    void free() override
    {
        if (fGateAdded && fLoop && fGate)
            fLoop->removeEventSource(fGate);
        if (fQueryLock) { IOLockFree(fQueryLock); fQueryLock = nullptr; }
        for (unsigned i = 0; i < kMt2PoolSize; i++)
            OSSafeReleaseNULL(fReportPool[i]);
        OSSafeReleaseNULL(fGate);
        OSSafeReleaseNULL(fLoop);
        IOHIDDevice::free();
    }
};

OSDefineMetaClassAndStructors(SP11SamTrackpadDevice, IOHIDDevice)

namespace {
void sinkKey(void *ctx, uint32_t page, uint32_t usage, uint32_t down)
{
    static_cast<SP11SamHidDevice *>(ctx)->handleSamKey(page, usage, down);
}
void sinkPtr(void *ctx, int32_t dx, int32_t dy, uint32_t buttons)
{
    static_cast<SP11SamHidDevice *>(ctx)->handleSamPtr(dx, dy, buttons);
}
void sinkScroll(void *ctx, int32_t a1, int32_t a2)
{
    static_cast<SP11SamHidDevice *>(ctx)->handleSamScroll(a1, a2);
}
void sinkPtpRaw(void *mt2_ctx, const uint8_t *data, size_t len)
{
    static_cast<SP11SamTrackpadDevice *>(mt2_ctx)->handlePtpReport(data, len);
}
bool gRegistered = false;
bool gProbeLaunched = false;
SP11SamHidDevice *gDevice = nullptr;
SP11SamTrackpadDevice *gTrackpad = nullptr;

void samHidStartThread(void *, wait_result_t)
{
    thread_set_thread_name(current_thread(), "sp11-sam-hid");
    OSReturn st = OSKextLoadKextWithIdentifier("com.apple.iokit.IOHIDFamily");
    if (st != kOSReturnSuccess) {
        IOLog("SP11SamHidDevice: IOHIDFamily load failed 0x%x\n", st);
        thread_terminate(current_thread());
        return;
    }
    (void)OSKextLoadKextWithIdentifier("com.apple.driver.AppleMultitouchDriver");
    if (!gRegistered) {
        void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
        if (!handle) {
            thread_terminate(current_thread());
            return;
        }
        sp11_sam_hid_device_static_init();
        st = OSMetaClass::postModLoad(handle);
        if (st != kOSReturnSuccess) {
            IOLog("SP11SamHidDevice: metaclass register failed 0x%x\n", st);
            thread_terminate(current_thread());
            return;
        }
        gRegistered = true;
    }
    OSDictionary *match = IOService::serviceMatching("IOResources");
    IOService *provider = match ? IOService::waitForMatchingService(match, 30000000000ULL) : nullptr;
    OSSafeReleaseNULL(match);
    if (!provider)
        provider = IOService::getPlatform();
    if (!provider) {
        IOLog("SP11SamHidDevice: no provider available\n");
        thread_terminate(current_thread());
        return;
    }
    SP11SamHidDevice *dev = new SP11SamHidDevice;
    bool attached = false, started = false;
    if (dev && dev->init()) {
        attached = dev->attach(provider);
        started = attached && dev->start(provider);
    }
    if (!started) {
        if (dev) {
            if (attached) dev->detach(provider);
            dev->release();
        }
        if (provider != IOService::getPlatform())
            provider->release();
        IOLog("SP11SamHidDevice: start failed\n");
        thread_terminate(current_thread());
        return;
    }
    gDevice = dev;

    unsigned legacyMouse = 0u;
    PE_parse_boot_argn("sam-legacy-mouse", &legacyMouse, sizeof(legacyMouse));
    SP11SamTrackpadDevice *tp = nullptr;
    if (legacyMouse != 1u) {
        tp = new SP11SamTrackpadDevice;
        bool tpAttached = false, tpStarted = false;
        if (tp && tp->init()) {
            tpAttached = tp->attach(provider);
            tpStarted = tpAttached && tp->start(provider);
        }
        if (tpStarted) {
            gTrackpad = tp;
            IOLog("SP11SamTrackpad: native Apple MT2 trackpad online (0x%04x:0x%04x, Built-In)\n",
                  SAM_MT2_VENDOR_ID, SAM_MT2_PRODUCT_ID);
        } else {
            if (tp) {
                if (tpAttached) tp->detach(provider);
                tp->release();
            }
            tp = nullptr;
            IOLog("SP11SamTrackpad: MT2 start failed; falling back to relative pointer\n");
        }
    }

    struct sp11_sam_hid_sink sink = {
        dev, sinkKey, sinkPtr, sinkScroll,
        tp, tp ? sinkPtpRaw : nullptr,
    };
    sp11_sam_register_hid_sink(&sink);
    if (provider != IOService::getPlatform())
        provider->release();
    IOLog("SP11SamHidDevice: Surface Pro 11 Type Cover IOHIDDevice online (keyboard + %s)\n",
          tp ? "Apple MT2 trackpad" : "relative pointer");
    thread_terminate(current_thread());
}
}  // namespace

extern "C" void sp11_sam_hid_device_probe(void)
{
    unsigned enabled = 0u;
    if (!PE_parse_boot_argn("sp11-sam-hid", &enabled, sizeof(enabled)) || enabled != 1u)
        return;
    if (gProbeLaunched || gDevice)
        return;
    gProbeLaunched = true;
    thread_t t = nullptr;
    if (kernel_thread_start(samHidStartThread, nullptr, &t) == KERN_SUCCESS)
        thread_deallocate(t);
    else
        gProbeLaunched = false;
}
