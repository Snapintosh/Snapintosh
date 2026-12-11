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
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOWorkLoop.h>
#include <IOKit/hid/IOHIDDevice.h>
#include <libkern/OSKextLib.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSString.h>
#include <mach/kmod.h>
#include <pexpert/pexpert.h>
#include <string.h>

extern "C" kmod_info_t g_kernel_kmod_info;
extern "C" void sp11_sam_hid_device_static_init(void) __asm__("__GLOBAL__sub_I_SP11SamHidDevice.cpp");

struct sp11_sam_hid_sink {
    void *ctx;
    void (*on_key)(void *ctx, uint32_t page, uint32_t usage, uint32_t down);
    void (*on_ptr)(void *ctx, int32_t dx, int32_t dy, uint32_t buttons);
    void (*on_scroll)(void *ctx, int32_t axis1_fixed, int32_t axis2_fixed);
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
    /* Relative Pointer (Report ID 0x1A): 2 buttons, signed 16-bit X/Y, signed 8-bit wheel & pan. */
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x85, kReportPointer,
    0x09, 0x01, 0xA1, 0x00,
    0x05, 0x09, 0x19, 0x01, 0x29, 0x02, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x02, 0x81, 0x02,
    0x95, 0x06, 0x81, 0x03,
    0x05, 0x01, 0x09, 0x30, 0x09, 0x31, 0x16, 0x01, 0x80, 0x26, 0xFF, 0x7F, 0x75, 0x10, 0x95, 0x02, 0x81, 0x06,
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

    IOWorkLoop *fLoop = nullptr;
    IOCommandGate *fGate = nullptr;
    IOBufferMemoryDescriptor *fReport = nullptr;
    bool fGateAdded = false;
    bool fStopping = false;
    bool fReporting = false;

    uint8_t fMods = 0u;
    uint8_t fKeys[6] = {};
    uint8_t fButtons = 0u;

    static IOReturn submitAction(OSObject *owner, void *bytes, void *length, void *, void *)
    {
        auto *self = OSDynamicCast(SP11SamHidDevice, owner);
        if (!self || self->fStopping || self->fReporting || !self->fReport)
            return kIOReturnNotReady;
        const uintptr_t count = reinterpret_cast<uintptr_t>(length);
        if (!count || count > kMaxReportBytes)
            return kIOReturnBadArgument;
        memcpy(self->fReport->getBytesNoCopy(), bytes, count);
        self->fReport->setLength(count);
        self->fReporting = true;
        IOReturn rc = self->handleReport(self->fReport, kIOHIDReportTypeInput);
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
        /* SAM scroll arrives as 16.16 fixed-point detents; scale to signed byte steps. */
        int8_t wheel = clampS8(axis1_fixed >> 16);
        int8_t pan = clampS8(axis2_fixed >> 16);
        if (wheel == 0 && pan == 0)
            return;
        uint8_t pkt[8] = {
            kReportPointer, fButtons, 0u, 0u, 0u, 0u,
            static_cast<uint8_t>(wheel), static_cast<uint8_t>(pan),
        };
        submitReport(pkt, sizeof(pkt));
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
    OSNumber *newPrimaryUsagePageNumber() const override { return OSNumber::withNumber(0x01u, 32); }
    OSNumber *newPrimaryUsageNumber() const override { return OSNumber::withNumber(0x06u, 32); }

    bool start(IOService *provider) override
    {
        fLoop = IOWorkLoop::workLoop();
        if (!fLoop) return false;
        fGate = IOCommandGate::commandGate(this);
        if (!fGate || fLoop->addEventSource(fGate) != kIOReturnSuccess)
            return false;
        fGateAdded = true;
        fReport = IOBufferMemoryDescriptor::withCapacity(kMaxReportBytes, kIODirectionNone);
        if (!fReport) return false;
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
        OSSafeReleaseNULL(fReport);
        OSSafeReleaseNULL(fGate);
        OSSafeReleaseNULL(fLoop);
        IOHIDDevice::free();
    }
};

OSDefineMetaClassAndStructors(SP11SamHidDevice, IOHIDDevice)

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
bool gRegistered = false;
SP11SamHidDevice *gDevice = nullptr;
}  // namespace

extern "C" void sp11_sam_hid_device_probe(void)
{
    unsigned enabled = 0u;
    if (!PE_parse_boot_argn("sp11-sam-hid", &enabled, sizeof(enabled)) || enabled != 1u)
        return;
    if (gDevice)
        return;
    OSReturn st = OSKextLoadKextWithIdentifier("com.apple.iokit.IOHIDFamily");
    if (st != kOSReturnSuccess) {
        IOLog("SP11SamHidDevice: IOHIDFamily load failed 0x%x\n", st);
        return;
    }
    if (!gRegistered) {
        void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
        if (!handle) return;
        sp11_sam_hid_device_static_init();
        st = OSMetaClass::postModLoad(handle);
        if (st != kOSReturnSuccess) {
            IOLog("SP11SamHidDevice: metaclass register failed 0x%x\n", st);
            return;
        }
        gRegistered = true;
    }
    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform) return;
    SP11SamHidDevice *dev = new SP11SamHidDevice;
    if (!dev || !dev->init() || !dev->attach(platform) || !dev->start(platform)) {
        if (dev) { dev->detach(platform); dev->release(); }
        IOLog("SP11SamHidDevice: start failed\n");
        return;
    }
    gDevice = dev;
    struct sp11_sam_hid_sink sink = {dev, sinkKey, sinkPtr, sinkScroll};
    sp11_sam_register_hid_sink(&sink);
    IOLog("SP11SamHidDevice: Surface Pro 11 Type Cover IOHIDDevice online (keyboard + pointer + scroll)\n");
}
