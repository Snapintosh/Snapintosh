/* SPDX-License-Identifier: MIT */
/* Surface Pro 11 Type Cover SAM UART2 (GENI SE2 0x00B88000) IOHIDEventService kext.
 *
 * Matches /arm-io/sam-uart-hid ("snapintosh,geni-sam-uart"), maps the single
 * stage-2 passthrough 4 KiB GENI SE2 page, speaks Surface Serial Hub (SSH) via
 * compat/sam-frame.c at 4,000,000 baud, enables KIP HID events for keyboard
 * (iid=1) and touchpad (iid=3), and publishes two direct IOHIDEventService
 * children (SnapSAMKeyboard and SnapSAMPointer) for macOS WindowServer.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOService.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
#include <IOKit/hid/IOHIDDevice.h>
#include <IOKit/hid/IOHIDDeviceKeys.h>
#include <IOKit/hid/IOHIDKeys.h>
#include <IOKit/hidevent/IOHIDEventService.h>
#include <IOKit/pwr_mgt/IOPMPowerSource.h>
#include <kern/clock.h>
#include <libkern/c++/OSData.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sam-frame.h"
#include "sam-hid-parse.h"
#include "sam-mt2.h"
}

#ifndef SNAP_SAM_NATIVE_TRACKPAD
#define SNAP_SAM_NATIVE_TRACKPAD 1
#endif

#define LOG_PREFIX "SnapSAMHID: "

/* GENI SE2 register offsets (within the single 4 KiB page 0x00B88000..0x00B88FFF). */
enum {
    GENI_STATUS          = 0x040,
    GENI_SER_M_CLK_CFG   = 0x048,
    GENI_SER_S_CLK_CFG   = 0x04C,
    GENI_FW_REV_RO       = 0x068,
    UART_LOOPBACK_CFG    = 0x22C,
    SE_GENI_BYTE_GRAN    = 0x254,
    SE_DMA_MODE_EN       = 0x258,
    UART_TX_TRANS_CFG    = 0x25C,
    UART_TX_PACKING_CFG0 = 0x260,
    UART_TX_PACKING_CFG1 = 0x264,
    UART_TX_WORD_LEN     = 0x268,
    UART_TX_STOP_BIT_LEN = 0x26C,
    UART_TX_TRANS_LEN    = 0x270,
    UART_RX_TRANS_CFG    = 0x280,
    UART_RX_PACKING_CFG0 = 0x284,
    UART_RX_PACKING_CFG1 = 0x288,
    UART_RX_WORD_LEN     = 0x28C,
    UART_RX_STALE_CNT    = 0x294,
    UART_TX_PARITY_CFG   = 0x2A4,
    UART_RX_PARITY_CFG   = 0x2A8,
    UART_MANUAL_RFR      = 0x2AC,
    GENI_M_CMD0          = 0x600,
    GENI_M_IRQ_STATUS    = 0x610,
    GENI_M_IRQ_EN        = 0x614,
    GENI_M_IRQ_CLEAR     = 0x618,
    GENI_S_CMD0          = 0x630,
    GENI_S_IRQ_EN        = 0x644,
    GENI_S_IRQ_CLEAR     = 0x648,
    GENI_TX_FIFOn        = 0x700,
    GENI_RX_FIFOn        = 0x780,
    GENI_RX_FIFO_STATUS  = 0x804,
};

static const uint32_t kGeniProtoUart      = 2u;
static const uint32_t kMCmdActive         = 1u << 0;
static const uint32_t kSCmdActive         = 1u << 12;
static const uint32_t kUartStartTx        = 1u << 27;
static const uint32_t kUartStartRead      = 1u << 27;
static const uint32_t kMCmdDone           = 1u << 0;
static const uint32_t kPack4x8Cfg0        = 0x0004380Eu;
static const uint32_t kPack4x8Cfg1        = 0x000C3E0Eu;

static const uint8_t kTidHost = 0x00u;
static const uint8_t kTidSam  = 0x01u;
static const uint8_t kTidKip  = 0x02u;
static const uint8_t kTcSam   = 0x01u;
static const uint8_t kTcBat   = 0x02u;
static const uint8_t kTcHid   = 0x15u;
static const uint8_t kTcReg   = 0x21u;

class SnapSAMHIDBus;

class SnapSAMKeyboard : public IOHIDEventService {
    OSDeclareDefaultStructors(SnapSAMKeyboard)
public:
    bool initWithBus(SnapSAMHIDBus *bus);
    bool handleStart(IOService *provider) override;
    IOWorkLoop *getWorkLoop() const override;
    OSString *getTransport() override { return OSString::withCString("UART"); }
    UInt32 getLocationID() override { return 0x53414D01u; }
    UInt32 getVendorID() override { return 0x045Eu; }
    UInt32 getProductID() override { return 0x0C8Bu; }
    UInt32 getVersion() override { return 0x0111u; }
    UInt32 getCountryCode() override { return 33u; }
    OSString *getManufacturer() override { return OSString::withCString("Microsoft"); }
    OSString *getProduct() override { return OSString::withCString("Surface Pro Type Cover Keyboard"); }
    UInt32 getReportInterval() override { return 4000u; }
    UInt32 getPrimaryUsagePage() override { return 0x01u; }
    UInt32 getPrimaryUsage() override { return 0x06u; }
    void handleReport(const uint8_t *data, size_t len);
    void releaseAll();
private:
    static void emit(void *ctx, uint32_t page, uint32_t usage, uint32_t down);
    SnapSAMHIDBus *fBus = nullptr;
    struct sam_kbd_state fState;
    uint64_t fNow = 0;
    uint32_t fReports = 0, fTransitions = 0;
};

class SnapSAMPointer : public IOHIDEventService {
    OSDeclareDefaultStructors(SnapSAMPointer)
public:
    bool initWithBus(SnapSAMHIDBus *bus);
    bool handleStart(IOService *provider) override;
    IOWorkLoop *getWorkLoop() const override;
    OSString *getTransport() override { return OSString::withCString("UART"); }
    UInt32 getLocationID() override { return 0x53414D03u; }
    UInt32 getVendorID() override { return 0x045Eu; }
    UInt32 getProductID() override { return 0x0C8Du; }
    UInt32 getVersion() override { return 0x0111u; }
    UInt32 getCountryCode() override { return 0u; }
    OSString *getManufacturer() override { return OSString::withCString("Microsoft"); }
    OSString *getProduct() override { return OSString::withCString("Surface Pro Type Cover Touchpad"); }
    UInt32 getReportInterval() override { return 4000u; }
    UInt32 getPrimaryUsagePage() override { return 0x01u; }
    UInt32 getPrimaryUsage() override { return 0x02u; }
    void handleReport(const uint8_t *data, size_t len);
private:
    static void emit(void *ctx, int32_t dx, int32_t dy, uint32_t buttons);
    static void emitScroll(void *ctx, int32_t axis1_fixed, int32_t axis2_fixed);
    SnapSAMHIDBus *fBus = nullptr;
    struct sam_ptp_state fPtp;
    uint64_t fNow = 0;
    uint32_t fReports = 0, fScrolls = 0;
};

class SnapSAMTrackpadDevice : public IOHIDDevice {
    OSDeclareDefaultStructors(SnapSAMTrackpadDevice)
public:
    bool initWithBus(SnapSAMHIDBus *bus);
    bool handleStart(IOService *provider) override;
    void handleStop(IOService *provider) override;
    void free() override;

    IOReturn newReportDescriptor(IOMemoryDescriptor **descriptor) const override;
    IOReturn getReport(IOMemoryDescriptor *report, IOHIDReportType reportType, IOOptionBits options) override;
    IOReturn setReport(IOMemoryDescriptor *report, IOHIDReportType reportType, IOOptionBits options) override;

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

    void handlePtpReport(const uint8_t *data, size_t len);
    void releaseAll();

private:
    static void emitMt2(void *ctx, const uint8_t *pkt, size_t len);
    uint64_t nowMs() const;
    void publishStats();

    SnapSAMHIDBus *fBus = nullptr;
    IOLock *fQueryLock = nullptr;
    IOBufferMemoryDescriptor *fReportBuf = nullptr;
    struct sam_mt2_state fMt2;
    uint64_t fStartUptime = 0;
    uint32_t fPtpReports = 0;
    uint32_t fMt2Reports = 0;
    uint32_t fGetLogCount = 0;
    uint32_t fSetLogCount = 0;
    bool fReady = false;
};

class SnapSAMBattery : public IOPMPowerSource {
    OSDeclareDefaultStructors(SnapSAMBattery)
public:
    bool init() override;
    void applyState(const struct sam_bat_iokit *st);
private:
    uint32_t fUpdates = 0;
};

class SnapSAMHIDBus : public IOService {
    OSDeclareDefaultStructors(SnapSAMHIDBus)
public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;
    IOWorkLoop *fWorkLoop = nullptr;

private:
    uint32_t rd32(uint32_t off) const { return *(volatile const uint32_t *)(fMmio + off); }
    void wr32(uint32_t off, uint32_t v) { *(volatile uint32_t *)(fMmio + off) = v; }
    bool initUart();
    bool txBytes(const uint8_t *buf, size_t len);
    void sendCommand(uint8_t tc, uint8_t tid, uint8_t iid, uint8_t cid, const uint8_t *data, size_t len);
    void pollBattery();
    void drainAndParse();
    static void onPoll(OSObject *owner, IOTimerEventSource *timer);

    IOMemoryMap *fMap = nullptr;
    volatile uint8_t *fMmio = nullptr;
    IOTimerEventSource *fTimer = nullptr;
    SnapSAMKeyboard *fKeyboard = nullptr;
    SnapSAMPointer *fPointer = nullptr;
    SnapSAMTrackpadDevice *fTrackpad = nullptr;
    SnapSAMBattery *fBattery = nullptr;
    struct sam_bat_bix fBix;
    struct sam_bat_bst fBst;
    bool fHaveBix = false;
    bool fHaveBst = false;
    uint8_t fBatPresent = 1;
    uint8_t fAcOnline = 0;
    bool fPtpConfirmed = false;
    uint32_t fPollTicks = 0;
    struct sam_parser fParser;
    uint8_t fParserBuf[1024];
    uint8_t fSeq = 1;
    uint16_t fRqid = 0x100;
    uint32_t fPollMs = 2;
    uint32_t fFrames = 0;
    bool fStopping = false;
};

OSDefineMetaClassAndStructors(SnapSAMKeyboard, IOHIDEventService)
OSDefineMetaClassAndStructors(SnapSAMPointer, IOHIDEventService)
OSDefineMetaClassAndStructors(SnapSAMTrackpadDevice, IOHIDDevice)
OSDefineMetaClassAndStructors(SnapSAMBattery, IOPMPowerSource)
OSDefineMetaClassAndStructors(SnapSAMHIDBus, IOService)

/* ---- SnapSAMBattery ---- */
bool SnapSAMBattery::init()
{
    if (!IOPMPowerSource::init())
        return false;
    setBatteryInstalled(true);
    setExternalChargeCapable(true);
    setLocation(0);
    if (const OSSymbol *m = OSSymbol::withCString("Microsoft")) {
        setManufacturer(const_cast<OSSymbol *>(m));
        m->release();
    }
    if (const OSSymbol *mod = OSSymbol::withCString("Surface Pro 11 Battery")) {
        setModel(const_cast<OSSymbol *>(mod));
        mod->release();
    }
    return true;
}

void SnapSAMBattery::applyState(const struct sam_bat_iokit *st)
{
    if (!st) return;
    setBatteryInstalled(st->present != 0);
    setExternalConnected(st->external_connected != 0);
    setExternalChargeCapable(st->external_connected != 0);
    setIsCharging(st->is_charging != 0);
    setAtWarnLevel(st->at_warn != 0);
    setAtCriticalLevel(st->at_critical != 0);
    if (st->max_mah > 0u) {
        setMaxCapacity(st->max_mah);
        setCurrentCapacity(st->current_mah);
    }
    if (st->voltage_mv > 0u)
        setVoltage(st->voltage_mv);
    setAmperage(st->amperage_ma);
    if (st->cycle_count > 0u)
        setCycleCount(st->cycle_count);
    if (st->time_remaining_min >= 0)
        setTimeRemaining(st->time_remaining_min);
    if (st->design_mah > 0u) {
        if (OSNumber *dn = OSNumber::withNumber(st->design_mah, 32)) {
            setProperty("DesignCapacity", dn);
            dn->release();
        }
    }
    updateStatus();
    fUpdates++;
    if (fUpdates == 1 || (fUpdates % 60) == 0) {
        IOLog(LOG_PREFIX "battery %u%% (%u/%u mAh, %u mV, %d mA, AC=%u chg=%u cyc=%u)\n",
              st->pct, st->current_mah, st->max_mah, st->voltage_mv,
              st->amperage_ma, st->external_connected, st->is_charging, st->cycle_count);
    }
}

/* ---- SnapSAMKeyboard ---- */
bool SnapSAMKeyboard::initWithBus(SnapSAMHIDBus *bus)
{
    OSDictionary *props = OSDictionary::withCapacity(2);
    if (!props) return false;
    props->setObject(kIOHIDBuiltInKey, kOSBooleanTrue);
    if (OSString *empty = OSString::withCString("")) {
        props->setObject("HIDDefaultBehavior", empty);
        empty->release();
    }
    bool ok = IOHIDEventService::init(props);
    props->release();
    if (!ok) return false;
    fBus = bus;
    bzero(&fState, sizeof(fState));
    return true;
}

bool SnapSAMKeyboard::handleStart(IOService *provider)
{
    return provider == fBus && IOHIDEventService::handleStart(provider);
}

IOWorkLoop *SnapSAMKeyboard::getWorkLoop() const
{
    return fBus && fBus->fWorkLoop ? fBus->fWorkLoop : IOHIDEventService::getWorkLoop();
}

void SnapSAMKeyboard::emit(void *ctx, uint32_t page, uint32_t usage, uint32_t down)
{
    auto *self = static_cast<SnapSAMKeyboard *>(ctx);
    self->fTransitions++;
    self->dispatchKeyboardEvent(self->fNow, page, usage, down);
}

void SnapSAMKeyboard::handleReport(const uint8_t *data, size_t len)
{
    clock_get_uptime(&fNow);
    fReports++;
    int n = sam_kbd_decode(&fState, data, len, emit, this);
    if (fReports == 1 || (fReports % 100) == 0)
        IOLog(LOG_PREFIX "keyboard reports=%u transitions=%u last=%d\n", fReports, fTransitions, n);
}

void SnapSAMKeyboard::releaseAll()
{
    clock_get_uptime(&fNow);
    sam_kbd_release_all(&fState, emit, this);
}

/* ---- SnapSAMPointer ---- */
bool SnapSAMPointer::initWithBus(SnapSAMHIDBus *bus)
{
    OSDictionary *props = OSDictionary::withCapacity(2);
    if (!props) return false;
    props->setObject(kIOHIDBuiltInKey, kOSBooleanTrue);
    if (OSString *empty = OSString::withCString("")) {
        props->setObject("HIDDefaultBehavior", empty);
        empty->release();
    }
    bool ok = IOHIDEventService::init(props);
    props->release();
    if (!ok) return false;
    fBus = bus;
    bzero(&fPtp, sizeof(fPtp));
    return true;
}

bool SnapSAMPointer::handleStart(IOService *provider)
{
    return provider == fBus && IOHIDEventService::handleStart(provider);
}

IOWorkLoop *SnapSAMPointer::getWorkLoop() const
{
    return fBus && fBus->fWorkLoop ? fBus->fWorkLoop : IOHIDEventService::getWorkLoop();
}

void SnapSAMPointer::emit(void *ctx, int32_t dx, int32_t dy, uint32_t buttons)
{
    auto *self = static_cast<SnapSAMPointer *>(ctx);
    self->dispatchRelativePointerEvent(self->fNow, dx, dy, buttons);
}

void SnapSAMPointer::emitScroll(void *ctx, int32_t axis1_fixed, int32_t axis2_fixed)
{
    auto *self = static_cast<SnapSAMPointer *>(ctx);
    self->fScrolls++;
    self->dispatchScrollWheelEventWithFixed(self->fNow, (IOFixed)axis1_fixed, (IOFixed)axis2_fixed, 0);
}

void SnapSAMPointer::handleReport(const uint8_t *data, size_t len)
{
    clock_get_uptime(&fNow);
    fReports++;
    if (!sam_ptp_decode(&fPtp, data, len, emit, emitScroll, this))
        sam_ptr_decode(data, len, emit, this);
    if (fReports == 1 || (fReports % 200) == 0)
        IOLog(LOG_PREFIX "pointer reports=%u scrolls=%u mode=%u rid=0x%02x len=%zu\n",
              fReports, fScrolls, fPtp.mode, len ? (unsigned)data[0] : 0u, len);
}

/* ---- SnapSAMTrackpadDevice (native Apple MT2 IOHIDDevice) ---- */
bool SnapSAMTrackpadDevice::initWithBus(SnapSAMHIDBus *bus)
{
    if (!IOHIDDevice::init(nullptr))
        return false;
    fBus = bus;
    sam_mt2_init(&fMt2);
    fQueryLock = IOLockAlloc();
    fReportBuf = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, 0, SAM_MT2_MAX_REPORT_LEN);
    if (!fQueryLock || !fReportBuf)
        return false;
    clock_get_uptime(&fStartUptime);
    return true;
}

bool SnapSAMTrackpadDevice::handleStart(IOService *provider)
{
    if (provider != fBus || !fReportBuf || !fQueryLock)
        return false;
    if (!IOHIDDevice::handleStart(provider))
        return false;
    fReady = true;
    IOLog(LOG_PREFIX "native MT2 trackpad started (VID=0x%04x PID=0x%04x)\n",
          SAM_MT2_VENDOR_ID, SAM_MT2_PRODUCT_ID);
    return true;
}

void SnapSAMTrackpadDevice::handleStop(IOService *provider)
{
    fReady = false;
    IOHIDDevice::handleStop(provider);
}

void SnapSAMTrackpadDevice::free()
{
    OSSafeReleaseNULL(fReportBuf);
    if (fQueryLock) {
        IOLockFree(fQueryLock);
        fQueryLock = nullptr;
    }
    IOHIDDevice::free();
}

IOReturn SnapSAMTrackpadDevice::newReportDescriptor(IOMemoryDescriptor **descriptor) const
{
    if (!descriptor)
        return kIOReturnBadArgument;
    size_t len = 0;
    const uint8_t *desc = sam_mt2_report_descriptor(&len);
    IOBufferMemoryDescriptor *buf = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, 0, len);
    if (!buf)
        return kIOReturnNoMemory;
    buf->writeBytes(0, desc, len);
    *descriptor = buf;
    return kIOReturnSuccess;
}

IOReturn SnapSAMTrackpadDevice::setReport(IOMemoryDescriptor *report, IOHIDReportType reportType, IOOptionBits options)
{
    uint8_t rid = (uint8_t)(options & 0xFFu);
    uint8_t tmp[64];
    size_t n = 0;
    if (report) {
        n = report->getLength();
        if (n > sizeof(tmp))
            n = sizeof(tmp);
        if (n > 0)
            report->readBytes(0, tmp, n);
    }
    IOLockLock(fQueryLock);
    sam_mt2_handle_set_report(&fMt2, rid, tmp, n);
    IOLockUnlock(fQueryLock);
    if (fSetLogCount < 24u) {
        fSetLogCount++;
        IOLog(LOG_PREFIX "MT2 setReport type=%u rid=0x%02x len=%zu b0=0x%02x b1=0x%02x\n",
              (unsigned)reportType, (unsigned)rid, n,
              n > 0 ? (unsigned)tmp[0] : 0u, n > 1 ? (unsigned)tmp[1] : 0u);
    }
    return kIOReturnSuccess;
}

IOReturn SnapSAMTrackpadDevice::getReport(IOMemoryDescriptor *report, IOHIDReportType reportType, IOOptionBits options)
{
    if (!report)
        return kIOReturnBadArgument;
    uint8_t rid = (uint8_t)(options & 0xFFu);
    uint8_t buf[80];
    IOLockLock(fQueryLock);
    size_t n = sam_mt2_handle_get_report(&fMt2, rid, buf, sizeof(buf));
    IOLockUnlock(fQueryLock);
    if (fGetLogCount < 24u) {
        fGetLogCount++;
        IOLog(LOG_PREFIX "MT2 getReport type=%u rid=0x%02x -> %zu bytes (cap=%zu)\n",
              (unsigned)reportType, (unsigned)rid, n, (size_t)report->getLength());
    }
    if (n == 0u)
        return kIOReturnUnsupported;
    size_t cap = report->getLength();
    size_t wlen = (n < cap) ? n : cap;
    report->writeBytes(0, buf, wlen);
    return kIOReturnSuccess;
}

uint64_t SnapSAMTrackpadDevice::nowMs() const
{
    uint64_t now = 0, ns = 0;
    clock_get_uptime(&now);
    uint64_t delta = (now >= fStartUptime) ? (now - fStartUptime) : 0ULL;
    absolutetime_to_nanoseconds(delta, &ns);
    return ns / 1000000ULL;
}

void SnapSAMTrackpadDevice::emitMt2(void *ctx, const uint8_t *pkt, size_t len)
{
    auto *self = static_cast<SnapSAMTrackpadDevice *>(ctx);
    if (!self || !self->fReady || !self->fReportBuf || len == 0u || len > SAM_MT2_MAX_REPORT_LEN)
        return;
    bcopy(pkt, self->fReportBuf->getBytesNoCopy(), len);
    self->fReportBuf->setLength(len);
    self->fMt2Reports++;
    self->handleReport(self->fReportBuf, kIOHIDReportTypeInput);
}

void SnapSAMTrackpadDevice::publishStats()
{
    OSDictionary *d = OSDictionary::withCapacity(10);
    if (!d)
        return;
    auto put = [&](const char *k, uint32_t v) {
        if (OSNumber *n = OSNumber::withNumber(v, 32)) {
            d->setObject(k, n);
            n->release();
        }
    };
    put("PtpReports", fPtpReports);
    put("Mt2Reports", fMt2Reports);
    put("MaxRawContacts", fMt2.stat_max_raw_cc);
    put("MaxMt2Fingers", fMt2.stat_max_mt2_fingers);
    put("Cc3Packets", fMt2.stat_cc3_pkts);
    put("ContMatched", fMt2.stat_cont_matched);
    put("ContDropped", fMt2.stat_cont_dropped);
    put("LastScanDelta", fMt2.stat_last_scan_delta);
    put("LastForce", fMt2.stat_last_force);
    setProperty("SnapSAMTrackpadStats", d);
    d->release();
}

void SnapSAMTrackpadDevice::handlePtpReport(const uint8_t *data, size_t len)
{
    if (!fReady)
        return;
    fPtpReports++;
    uint32_t prev_cc3 = fMt2.stat_cc3_pkts;
    uint32_t prev_cm  = fMt2.stat_cont_matched;
    uint64_t ms = nowMs();
    sam_mt2_feed_ptp(&fMt2, data, len, ms, emitMt2, this);
    if (fPtpReports == 1u || (fPtpReports % 200u) == 0u ||
        (fMt2.stat_cc3_pkts != prev_cc3 && fMt2.stat_cc3_pkts <= 8u) ||
        (fMt2.stat_cont_matched != prev_cm && fMt2.stat_cont_matched <= 8u)) {
        publishStats();
    }
    if (fPtpReports == 1u || (fPtpReports % 400u) == 0u) {
        IOLog(LOG_PREFIX "MT2 ptp=%u mt2_out=%u rid=0x%02x len=%zu\n",
              fPtpReports, fMt2Reports, len ? (unsigned)data[0] : 0u, len);
    }
}

void SnapSAMTrackpadDevice::releaseAll()
{
    if (!fReady)
        return;
    sam_mt2_release_all(&fMt2, nowMs(), emitMt2, this);
}

/* ---- SnapSAMHIDBus ---- */
bool SnapSAMHIDBus::initUart()
{
    uint32_t fw = rd32(GENI_FW_REV_RO);
    uint32_t proto = (fw >> 8) & 0xFFu;
    if (proto != kGeniProtoUart) {
        IOLog(LOG_PREFIX "refusing GENI SE2 proto=%u fw=0x%08x (expected UART=2)\n", proto, fw);
        return false;
    }
    wr32(GENI_M_IRQ_EN, 0);
    wr32(GENI_S_IRQ_EN, 0);
    wr32(SE_DMA_MODE_EN, 0);
    wr32(SE_GENI_BYTE_GRAN, 0);
    wr32(UART_LOOPBACK_CFG, 0);
    wr32(UART_TX_PACKING_CFG0, kPack4x8Cfg0);
    wr32(UART_TX_PACKING_CFG1, kPack4x8Cfg1);
    wr32(UART_TX_WORD_LEN, 8);
    wr32(UART_TX_STOP_BIT_LEN, 0);
    wr32(UART_TX_TRANS_CFG, 0);
    wr32(UART_TX_PARITY_CFG, 0);
    wr32(UART_RX_PACKING_CFG0, kPack4x8Cfg0);
    wr32(UART_RX_PACKING_CFG1, kPack4x8Cfg1);
    wr32(UART_RX_WORD_LEN, 8);
    wr32(UART_RX_TRANS_CFG, 0);
    wr32(UART_RX_PARITY_CFG, 0);
    wr32(UART_RX_STALE_CNT, 160);
    wr32(UART_MANUAL_RFR, 0);
    if (!(rd32(GENI_SER_M_CLK_CFG) & 1u))
        wr32(GENI_SER_M_CLK_CFG, rd32(GENI_SER_M_CLK_CFG) | 1u);
    if (!(rd32(GENI_SER_S_CLK_CFG) & 1u))
        wr32(GENI_SER_S_CLK_CFG, rd32(GENI_SER_S_CLK_CFG) | 1u);
    if (!(rd32(GENI_STATUS) & kSCmdActive)) {
        wr32(GENI_S_IRQ_CLEAR, 0xFFFFFFFFu);
        wr32(GENI_S_CMD0, kUartStartRead);
    }
    return true;
}

bool SnapSAMHIDBus::txBytes(const uint8_t *buf, size_t len)
{
    if (!buf || !len || len > 64) return false;
    for (int i = 0; i < 2000 && (rd32(GENI_STATUS) & kMCmdActive); i++)
        IODelay(10);
    if (rd32(GENI_STATUS) & kMCmdActive)
        return false;
    wr32(GENI_M_IRQ_CLEAR, 0xFFFFFFFFu);
    wr32(UART_TX_TRANS_LEN, (uint32_t)len);
    wr32(GENI_M_CMD0, kUartStartTx);
    for (size_t off = 0; off < len; off += 4) {
        uint32_t w = 0;
        for (size_t b = 0; b < 4 && off + b < len; b++)
            w |= (uint32_t)buf[off + b] << (b * 8);
        wr32(GENI_TX_FIFOn, w);
    }
    for (int i = 0; i < 2000; i++) {
        uint32_t irq = rd32(GENI_M_IRQ_STATUS);
        if (irq & kMCmdDone) {
            wr32(GENI_M_IRQ_CLEAR, irq);
            return true;
        }
        if (!(rd32(GENI_STATUS) & kMCmdActive))
            return true;
        IODelay(10);
    }
    return false;
}

void SnapSAMHIDBus::sendCommand(uint8_t tc, uint8_t tid, uint8_t iid, uint8_t cid,
                                const uint8_t *data, size_t len)
{
    uint8_t wire[80];
    size_t written = 0;
    struct sam_command cmd = {tc, tid, kTidHost, iid, fRqid++, cid};
    if (sam_build_command(wire, sizeof(wire), SAM_FRAME_DATA_SEQ, fSeq++, &cmd, data, len, &written) == SAM_OK)
        (void)txBytes(wire, written);
}

void SnapSAMHIDBus::drainAndParse()
{
    uint8_t rx[256];
    size_t got = 0;
    for (int iter = 0; iter < 8 && got + 4 <= sizeof(rx); iter++) {
        uint32_t st = rd32(GENI_RX_FIFO_STATUS);
        uint32_t wc = st & 0x01FFFFFFu;
        if (!wc) break;
        bool rx_last = (st & (1u << 31)) != 0;
        uint32_t last_valid = (st >> 28) & 0x7u;
        uint32_t take = wc;
        if (take > (sizeof(rx) - got) / 4u)
            take = (uint32_t)((sizeof(rx) - got) / 4u);
        for (uint32_t i = 0; i < take; i++) {
            uint32_t w = rd32(GENI_RX_FIFOn);
            bool is_final = rx_last && (i + 1u == wc);
            uint32_t nb = (is_final && last_valid >= 1u && last_valid <= 3u) ? last_valid : 4u;
            for (uint32_t b = 0; b < nb; b++)
                rx[got++] = (uint8_t)(w >> (b * 8));
        }
        if (take < wc) break;
    }
    if (!got) return;

    size_t off = 0;
    while (off < got) {
        size_t pushed = sam_parser_push(&fParser, rx + off, got - off);
        off += pushed;
        struct sam_frame fr;
        while (sam_parser_next(&fParser, &fr) == SAM_OK) {
            fFrames++;
            if (fr.type == SAM_FRAME_DATA_SEQ) {
                uint8_t ack[16];
                size_t ack_len = 0;
                if (sam_build_ack(ack, sizeof(ack), fr.seq, &ack_len) == SAM_OK)
                    (void)txBytes(ack, ack_len);
            }
            if (fr.type == SAM_FRAME_DATA_SEQ || fr.type == SAM_FRAME_DATA_NSQ) {
                struct sam_command cmd;
                const uint8_t *data = nullptr;
                size_t dlen = 0;
                if (sam_command_decode(fr.payload, fr.payload_len, &cmd, &data, &dlen) == SAM_OK) {
                    if (cmd.tc == kTcSam && cmd.cid == 0x13u && dlen == 4u) {
                        uint32_t v = (uint32_t)data[0] | ((uint32_t)data[1] << 8) |
                                     ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
                        IOLog(LOG_PREFIX "SAM firmware %u.%u.%u (0x%08x)\n",
                              (v >> 24) & 0xFFu, (v >> 8) & 0xFFFFu, v & 0xFFu, v);
                    } else if (cmd.tc == kTcHid && cmd.cid == 0x00u) {
                        if (cmd.iid == 1u && fKeyboard)
                            fKeyboard->handleReport(data, dlen);
                        else if (cmd.iid == 3u) {
                            if (dlen == 4u && data[0] == 0x02u)
                                fPtpConfirmed = false;
                            if (fTrackpad)
                                fTrackpad->handlePtpReport(data, dlen);
                            else if (fPointer)
                                fPointer->handleReport(data, dlen);
                        }
                    } else if (cmd.tc == kTcHid && cmd.iid == 3u && cmd.cid == 0x02u && dlen >= 2u && data[0] == 0x84u) {
                        bool isPtp = (data[1] == 0x03u);
                        if (isPtp && !fPtpConfirmed) {
                            fPtpConfirmed = true;
                            IOLog(LOG_PREFIX "touchpad PTP mode confirmed (0x84=0x%02x)\n", (unsigned)data[1]);
                        }
                    } else if (cmd.tc == kTcBat && cmd.iid == 1u && fBattery) {
                        bool updated = false;
                        if (cmd.cid == 0x01u)
                            updated = sam_bat_decode_sta(data, dlen, &fBatPresent) != 0;
                        else if (cmd.cid == 0x02u)
                            updated = (fHaveBix = (sam_bat_decode_bix(data, dlen, &fBix) != 0));
                        else if (cmd.cid == 0x03u)
                            updated = (fHaveBst = (sam_bat_decode_bst(data, dlen, &fBst) != 0));
                        else if (cmd.cid == 0x0Du)
                            updated = sam_bat_decode_psr(data, dlen, &fAcOnline) != 0;
                        if (updated && fHaveBix && fHaveBst) {
                            struct sam_bat_iokit st;
                            sam_bat_compute_iokit(&fBix, 1, &fBst, 1,
                                                  fBatPresent, fAcOnline, &st);
                            fBattery->applyState(&st);
                        }
                    }
                }
            }
        }
        if (!pushed) break;
    }
}

void SnapSAMHIDBus::pollBattery()
{
    if (!fPtpConfirmed) {
        const uint8_t ptp_mode[2]   = {0x84u, 0x03u};
        const uint8_t ptp_switch[2] = {0x85u, 0x03u};
        const uint8_t get_mode[1]   = {0x84u};
        sendCommand(kTcHid, kTidKip, 3u, 0x03u, ptp_mode, sizeof(ptp_mode));
        IOSleep(10); drainAndParse();
        sendCommand(kTcHid, kTidKip, 3u, 0x03u, ptp_switch, sizeof(ptp_switch));
        IOSleep(10); drainAndParse();
        sendCommand(kTcHid, kTidKip, 3u, 0x02u, get_mode, sizeof(get_mode));
        IOSleep(10); drainAndParse();
    }
    if (!fHaveBix) {
        sendCommand(kTcBat, kTidSam, 1u, 0x01u, nullptr, 0); /* _STA */
        IOSleep(8); drainAndParse();
        sendCommand(kTcBat, kTidSam, 1u, 0x02u, nullptr, 0); /* _BIX */
        IOSleep(8); drainAndParse();
    }
    sendCommand(kTcBat, kTidSam, 1u, 0x03u, nullptr, 0);     /* _BST */
    IOSleep(8); drainAndParse();
    sendCommand(kTcBat, kTidSam, 1u, 0x0Du, nullptr, 0);     /* _PSR (AC adapter) */
}

void SnapSAMHIDBus::onPoll(OSObject *owner, IOTimerEventSource *timer)
{
    auto *self = OSDynamicCast(SnapSAMHIDBus, owner);
    if (!self || self->fStopping) return;
    self->drainAndParse();
    /* Poll SAM battery + AC every ~5 seconds (2500 ticks * 2 ms). */
    if (++self->fPollTicks >= 2500u) {
        self->fPollTicks = 0;
        self->pollBattery();
    }
    timer->setTimeoutMS(self->fPollMs);
}

bool SnapSAMHIDBus::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;
    fMap = provider->mapDeviceMemoryWithIndex(0);
    if (!fMap || fMap->getLength() < 0x1000u) {
        IOLog(LOG_PREFIX "failed to map GENI SE2 MMIO page\n");
        return false;
    }
    fMmio = reinterpret_cast<volatile uint8_t *>(fMap->getVirtualAddress());
    if (sam_parser_init(&fParser, fParserBuf, sizeof(fParserBuf), 512u) != SAM_OK)
        return false;
    if (!initUart())
        return false;

    fWorkLoop = IOWorkLoop::workLoop();
    if (!fWorkLoop) return false;
    fTimer = IOTimerEventSource::timerEventSource(this, onPoll);
    if (!fTimer || fWorkLoop->addEventSource(fTimer) != kIOReturnSuccess)
        return false;

    /* Publish direct IOHIDEventService children for keyboard (iid=1) and touchpad (iid=3). */
    fKeyboard = new SnapSAMKeyboard;
    if (fKeyboard && fKeyboard->initWithBus(this) && fKeyboard->attach(this)) {
        if (fKeyboard->start(this))
            fKeyboard->registerService();
    }
    uint32_t legacyMouse = 0;
    PE_parse_boot_argn("sam_legacy_mouse", &legacyMouse, sizeof(legacyMouse));
    if (SNAP_SAM_NATIVE_TRACKPAD && !legacyMouse) {
        fTrackpad = new SnapSAMTrackpadDevice;
        if (fTrackpad && fTrackpad->initWithBus(this) && fTrackpad->attach(this)) {
            if (fTrackpad->start(this))
                fTrackpad->registerService();
        }
    } else {
        fPointer = new SnapSAMPointer;
        if (fPointer && fPointer->initWithBus(this) && fPointer->attach(this)) {
            if (fPointer->start(this))
                fPointer->registerService();
        }
    }
    bzero(&fBix, sizeof(fBix));
    bzero(&fBst, sizeof(fBst));
    fBattery = new SnapSAMBattery;
    if (fBattery && fBattery->init() && fBattery->attach(this)) {
        if (fBattery->start(this))
            fBattery->registerService();
    }

    /* Query SAM firmware version, enable Type Cover HID events, switch touchpad (iid=3)
     * into Windows Precision Touchpad multi-touch mode with ACK pacing, and poll battery. */
    sendCommand(kTcSam, kTidSam, 0u, 0x13u, nullptr, 0);
    IOSleep(10); drainAndParse();
    const uint8_t ev_kbd[5] = {kTcHid, 0u, kTcHid, 0u, 1u};
    const uint8_t ev_tpd[5] = {kTcHid, 0u, kTcHid, 0u, 3u};
    sendCommand(kTcReg, kTidKip, 0u, 0x01u, ev_kbd, sizeof(ev_kbd));
    IOSleep(10); drainAndParse();
    sendCommand(kTcReg, kTidKip, 0u, 0x01u, ev_tpd, sizeof(ev_tpd));
    IOSleep(10); drainAndParse();
    pollBattery();

    registerService();
    fTimer->setTimeoutMS(fPollMs);
    IOLog(LOG_PREFIX "started on GENI SE2 UART2 (keyboard + touchpad + battery active)\n");
    return true;
}

void SnapSAMHIDBus::stop(IOService *provider)
{
    fStopping = true;
    if (fTimer) fTimer->cancelTimeout();
    if (fKeyboard) fKeyboard->releaseAll();
    if (fTrackpad) fTrackpad->releaseAll();
    if (fTimer && fWorkLoop) fWorkLoop->removeEventSource(fTimer);
    IOService::stop(provider);
}

void SnapSAMHIDBus::free()
{
    OSSafeReleaseNULL(fTimer);
    OSSafeReleaseNULL(fKeyboard);
    OSSafeReleaseNULL(fPointer);
    OSSafeReleaseNULL(fTrackpad);
    OSSafeReleaseNULL(fBattery);
    OSSafeReleaseNULL(fWorkLoop);
    OSSafeReleaseNULL(fMap);
    IOService::free();
}
