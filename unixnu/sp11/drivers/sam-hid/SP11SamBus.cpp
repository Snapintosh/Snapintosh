/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Type Cover SAM UART2 (GENI SE2 0x00B88000) static XNU kernel
 * archive for UniXNU Stage 2.
 *
 * Opt-in only: stays dormant unless boot-arg `sp11-sam-hid=1` is passed.
 * Publishes an IOPMPowerSource battery child directly (built into XNU core) and
 * queues decoded Type Cover keyboard (iid=1), PTP touchpad (iid=3), and scroll
 * events into a lock-free ring consumed by the macOS IOHIDFamily adapter.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#include <IOKit/pwr_mgt/IOPMPowerSource.h>
#include <kern/clock.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSSymbol.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sam-frame.h"
#include "sam-hid-parse.h"
#include "sp11_hw_map.h"
}

#define SAM_LOG "SP11SamHid: "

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

static const uint32_t kGeniProtoUart = 2u;
static const uint32_t kMCmdActive    = 1u << 0;
static const uint32_t kSCmdActive    = 1u << 12;
static const uint32_t kUartStartTx   = 1u << 27;
static const uint32_t kUartStartRead = 1u << 27;
static const uint32_t kMCmdDone      = 1u << 0;
static const uint32_t kPack4x8Cfg0   = 0x0004380Eu;
static const uint32_t kPack4x8Cfg1   = 0x000C3E0Eu;

static const uint8_t kTidHost = 0x00u;
static const uint8_t kTidSam  = 0x01u;
static const uint8_t kTidKip  = 0x02u;
static const uint8_t kTcSam   = 0x01u;
static const uint8_t kTcBat   = 0x02u;
static const uint8_t kTcHid   = 0x15u;

/* Decoded HID event pushed into the lock-free ring for IOHIDFamily consumption. */
enum sp11_sam_event_kind {
    SP11_SAM_EV_KEY    = 1,
    SP11_SAM_EV_PTR    = 2,
    SP11_SAM_EV_SCROLL = 3,
};

struct sp11_sam_event {
    uint64_t timestamp;
    uint32_t kind;
    int32_t  a;   /* key: page, ptr: dx, scroll: axis1_fixed */
    int32_t  b;   /* key: usage, ptr: dy, scroll: axis2_fixed */
    uint32_t c;   /* key: down, ptr: buttons */
};

static const uint32_t kSamEventRingMask = 255u;

class SP11SamBattery : public IOPMPowerSource {
    OSDeclareDefaultStructors(SP11SamBattery)
public:
    bool init() override;
    void applyState(const struct sam_bat_iokit *st);
private:
    uint32_t fUpdates = 0;
};

class SP11SamBus : public IOService {
    OSDeclareDefaultStructors(SP11SamBus)
public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;
    bool popEvent(struct sp11_sam_event *out);

private:
    uint32_t rd32(uint32_t off) const { return *reinterpret_cast<volatile const uint32_t *>(fMmio + off); }
    void wr32(uint32_t off, uint32_t v) { *reinterpret_cast<volatile uint32_t *>(fMmio + off) = v; }
    bool initUart();
    bool txBytes(const uint8_t *buf, size_t len);
    void sendCommand(uint8_t tc, uint8_t tid, uint8_t iid, uint8_t cid, const uint8_t *data, size_t len);
    void drainAndParse();
    void pollBattery();
    void pushEvent(uint32_t kind, int32_t a, int32_t b, uint32_t c);

    static void onPoll(OSObject *owner, IOTimerEventSource *timer);
    static void onKeyEmit(void *ctx, uint32_t page, uint32_t usage, uint32_t down);
    static void onPtrEmit(void *ctx, int32_t dx, int32_t dy, uint32_t buttons);
    static void onScrollEmit(void *ctx, int32_t axis1_fixed, int32_t axis2_fixed);

    IOMemoryDescriptor *fDesc = nullptr;
    IOMemoryMap *fMap = nullptr;
    volatile uint8_t *fMmio = nullptr;
    IOWorkLoop *fWorkLoop = nullptr;
    IOTimerEventSource *fTimer = nullptr;
    SP11SamBattery *fBattery = nullptr;

    struct sam_parser fParser;
    uint8_t fParserBuf[1024];
    struct sam_kbd_state fKbd;
    struct sam_ptp_state fPtp;
    struct sam_bat_bix fBix;
    struct sam_bat_bst fBst;
    bool fHaveBix = false;
    bool fHaveBst = false;
    bool fPtpConfirmed = false;
    bool fStopping = false;
    uint8_t fBatPresent = 1u;
    uint8_t fAcOnline = 0u;
    uint8_t fSeq = 1u;
    uint16_t fRqid = 0x100u;
    uint32_t fPollTicks = 0u;
    uint32_t fFrames = 0u;
    uint32_t fDroppedEvents = 0u;

    struct sp11_sam_event fRing[256];
    volatile uint32_t fRingHead = 0u;
    volatile uint32_t fRingTail = 0u;
};

OSDefineMetaClassAndStructors(SP11SamBattery, IOPMPowerSource)
OSDefineMetaClassAndStructors(SP11SamBus, IOService)

static SP11SamBus *gSp11SamBus = nullptr;

bool SP11SamBattery::init()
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

void SP11SamBattery::applyState(const struct sam_bat_iokit *st)
{
    if (!st)
        return;
    setBatteryInstalled(st->present != 0u);
    setExternalConnected(st->external_connected != 0u);
    setExternalChargeCapable(st->external_connected != 0u);
    setIsCharging(st->is_charging != 0u);
    setAtWarnLevel(st->at_warn != 0u);
    setAtCriticalLevel(st->at_critical != 0u);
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
    if (fUpdates == 1u || (fUpdates % 60u) == 0u) {
        IOLog(SAM_LOG "battery %u%% (%u/%u mAh, %u mV, %d mA, AC=%u chg=%u cyc=%u)\n",
              st->pct, st->current_mah, st->max_mah, st->voltage_mv,
              st->amperage_ma, st->external_connected, st->is_charging, st->cycle_count);
    }
}

void SP11SamBus::pushEvent(uint32_t kind, int32_t a, int32_t b, uint32_t c)
{
    uint32_t tail = fRingTail;
    uint32_t next = (tail + 1u) & kSamEventRingMask;
    if (next == fRingHead) {
        fDroppedEvents++;
        return;
    }
    uint64_t now = 0;
    clock_get_uptime(&now);
    fRing[tail] = {now, kind, a, b, c};
    __asm__ volatile("dmb ishst" ::: "memory");
    fRingTail = next;
}

bool SP11SamBus::popEvent(struct sp11_sam_event *out)
{
    if (!out)
        return false;
    uint32_t head = fRingHead;
    if (head == fRingTail)
        return false;
    __asm__ volatile("dmb ishld" ::: "memory");
    *out = fRing[head];
    fRingHead = (head + 1u) & kSamEventRingMask;
    return true;
}

struct sp11_sam_hid_sink {
    void *ctx;
    void (*on_key)(void *ctx, uint32_t page, uint32_t usage, uint32_t down);
    void (*on_ptr)(void *ctx, int32_t dx, int32_t dy, uint32_t buttons);
    void (*on_scroll)(void *ctx, int32_t axis1_fixed, int32_t axis2_fixed);
};

static struct sp11_sam_hid_sink gSamHidSink = {};
static volatile uint32_t gSamHidSinkReady = 0u;

extern "C" void sp11_sam_register_hid_sink(const struct sp11_sam_hid_sink *sink)
{
    __atomic_store_n(&gSamHidSinkReady, 0u, __ATOMIC_RELEASE);
    if (sink) {
        gSamHidSink = *sink;
        __atomic_store_n(&gSamHidSinkReady, 1u, __ATOMIC_RELEASE);
    }
}

void SP11SamBus::onKeyEmit(void *ctx, uint32_t page, uint32_t usage, uint32_t down)
{
    static_cast<SP11SamBus *>(ctx)->pushEvent(SP11_SAM_EV_KEY, (int32_t)page, (int32_t)usage, down);
    if (__atomic_load_n(&gSamHidSinkReady, __ATOMIC_ACQUIRE) && gSamHidSink.on_key)
        gSamHidSink.on_key(gSamHidSink.ctx, page, usage, down);
}

void SP11SamBus::onPtrEmit(void *ctx, int32_t dx, int32_t dy, uint32_t buttons)
{
    static_cast<SP11SamBus *>(ctx)->pushEvent(SP11_SAM_EV_PTR, dx, dy, buttons);
    if (__atomic_load_n(&gSamHidSinkReady, __ATOMIC_ACQUIRE) && gSamHidSink.on_ptr)
        gSamHidSink.on_ptr(gSamHidSink.ctx, dx, dy, buttons);
}

void SP11SamBus::onScrollEmit(void *ctx, int32_t axis1_fixed, int32_t axis2_fixed)
{
    static_cast<SP11SamBus *>(ctx)->pushEvent(SP11_SAM_EV_SCROLL, axis1_fixed, axis2_fixed, 0u);
    if (__atomic_load_n(&gSamHidSinkReady, __ATOMIC_ACQUIRE) && gSamHidSink.on_scroll)
        gSamHidSink.on_scroll(gSamHidSink.ctx, axis1_fixed, axis2_fixed);
}

bool SP11SamBus::initUart()
{
    uint32_t fw = rd32(GENI_FW_REV_RO);
    uint32_t proto = (fw >> 8) & 0xFFu;
    if (proto != kGeniProtoUart) {
        IOLog(SAM_LOG "refusing GENI SE2 proto=%u fw=0x%08x (expected UART=2)\n", proto, fw);
        return false;
    }
    wr32(GENI_M_IRQ_EN, 0u);
    wr32(GENI_S_IRQ_EN, 0u);
    wr32(SE_DMA_MODE_EN, 0u);
    wr32(SE_GENI_BYTE_GRAN, 0u);
    wr32(UART_LOOPBACK_CFG, 0u);
    wr32(UART_TX_PACKING_CFG0, kPack4x8Cfg0);
    wr32(UART_TX_PACKING_CFG1, kPack4x8Cfg1);
    wr32(UART_TX_WORD_LEN, 8u);
    wr32(UART_TX_STOP_BIT_LEN, 0u);
    wr32(UART_TX_TRANS_CFG, 0u);
    wr32(UART_TX_PARITY_CFG, 0u);
    wr32(UART_RX_PACKING_CFG0, kPack4x8Cfg0);
    wr32(UART_RX_PACKING_CFG1, kPack4x8Cfg1);
    wr32(UART_RX_WORD_LEN, 8u);
    wr32(UART_RX_TRANS_CFG, 0u);
    wr32(UART_RX_PARITY_CFG, 0u);
    wr32(UART_RX_STALE_CNT, 160u);
    wr32(UART_MANUAL_RFR, 0u);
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

bool SP11SamBus::txBytes(const uint8_t *buf, size_t len)
{
    if (!buf || !len || len > 64u)
        return false;
    for (int i = 0; i < 2000 && (rd32(GENI_STATUS) & kMCmdActive); i++)
        IODelay(10);
    if (rd32(GENI_STATUS) & kMCmdActive)
        return false;
    wr32(GENI_M_IRQ_CLEAR, 0xFFFFFFFFu);
    wr32(UART_TX_TRANS_LEN, (uint32_t)len);
    wr32(GENI_M_CMD0, kUartStartTx);
    for (size_t off = 0; off < len; off += 4u) {
        uint32_t w = 0u;
        for (size_t b = 0; b < 4u && off + b < len; b++)
            w |= (uint32_t)buf[off + b] << (b * 8u);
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

void SP11SamBus::sendCommand(uint8_t tc, uint8_t tid, uint8_t iid, uint8_t cid,
                             const uint8_t *data, size_t len)
{
    uint8_t wire[80];
    size_t written = 0u;
    struct sam_command cmd = {tc, tid, kTidHost, iid, fRqid++, cid};
    if (sam_build_command(wire, sizeof(wire), SAM_FRAME_DATA_SEQ, fSeq++, &cmd, data, len, &written) == SAM_OK)
        (void)txBytes(wire, written);
}

void SP11SamBus::drainAndParse()
{
    uint8_t rx[256];
    size_t got = 0u;
    for (int iter = 0; iter < 8 && got + 4u <= sizeof(rx); iter++) {
        uint32_t st = rd32(GENI_RX_FIFO_STATUS);
        uint32_t wc = st & 0x01FFFFFFu;
        if (!wc)
            break;
        bool rx_last = (st & (1u << 31)) != 0u;
        uint32_t last_valid = (st >> 28) & 0x7u;
        uint32_t take = wc;
        if (take > (sizeof(rx) - got) / 4u)
            take = (uint32_t)((sizeof(rx) - got) / 4u);
        for (uint32_t i = 0; i < take; i++) {
            uint32_t w = rd32(GENI_RX_FIFOn);
            bool is_final = rx_last && (i + 1u == wc);
            uint32_t nb = (is_final && last_valid >= 1u && last_valid <= 3u) ? last_valid : 4u;
            for (uint32_t b = 0; b < nb; b++)
                rx[got++] = (uint8_t)(w >> (b * 8u));
        }
        if (take < wc)
            break;
    }
    if (!got)
        return;

    size_t off = 0u;
    while (off < got) {
        size_t pushed = sam_parser_push(&fParser, rx + off, got - off);
        off += pushed;
        struct sam_frame fr;
        while (sam_parser_next(&fParser, &fr) == SAM_OK) {
            fFrames++;
            if (fr.type == SAM_FRAME_DATA_SEQ) {
                uint8_t ack[16];
                size_t ack_len = 0u;
                if (sam_build_ack(ack, sizeof(ack), fr.seq, &ack_len) == SAM_OK)
                    (void)txBytes(ack, ack_len);
            }
            if (fr.type == SAM_FRAME_DATA_SEQ || fr.type == SAM_FRAME_DATA_NSQ) {
                struct sam_command cmd;
                const uint8_t *data = nullptr;
                size_t dlen = 0u;
                if (sam_command_decode(fr.payload, fr.payload_len, &cmd, &data, &dlen) == SAM_OK) {
                    if (cmd.tc == kTcSam && cmd.cid == 0x13u && dlen == 4u) {
                        uint32_t v = (uint32_t)data[0] | ((uint32_t)data[1] << 8) |
                                     ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
                        IOLog(SAM_LOG "SAM firmware %u.%u.%u (0x%08x)\n",
                              (v >> 24) & 0xFFu, (v >> 8) & 0xFFFFu, v & 0xFFu, v);
                    } else if (cmd.tc == kTcHid && cmd.cid == 0x00u) {
                        if (cmd.iid == SP11_SAM_HID_IID_KEYBOARD)
                            (void)sam_kbd_decode(&fKbd, data, dlen, onKeyEmit, this);
                        else if (cmd.iid == SP11_SAM_HID_IID_TOUCHPAD) {
                            if (!sam_ptp_decode(&fPtp, data, dlen, onPtrEmit, onScrollEmit, this))
                                (void)sam_ptr_decode(data, dlen, onPtrEmit, this);
                        }
                    } else if (cmd.tc == kTcHid && cmd.iid == SP11_SAM_HID_IID_TOUCHPAD &&
                               cmd.cid == 0x02u && dlen >= 2u && data[0] == 0x84u && data[1] == 0x03u) {
                        if (!fPtpConfirmed) {
                            fPtpConfirmed = true;
                            IOLog(SAM_LOG "touchpad PTP mode confirmed (0x84=0x03)\n");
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
                            sam_bat_compute_iokit(&fBix, 1, &fBst, 1, fBatPresent, fAcOnline, &st);
                            fBattery->applyState(&st);
                        }
                    }
                }
            }
        }
        if (!pushed)
            break;
    }
}

void SP11SamBus::pollBattery()
{
    if (!fPtpConfirmed) {
        const uint8_t ptp_mode[2]   = {0x84u, 0x03u};
        const uint8_t ptp_switch[2] = {0x85u, 0x03u};
        const uint8_t get_mode[1]   = {0x84u};
        sendCommand(kTcHid, kTidKip, SP11_SAM_HID_IID_TOUCHPAD, 0x03u, ptp_mode, sizeof(ptp_mode));
        IOSleep(10); drainAndParse();
        sendCommand(kTcHid, kTidKip, SP11_SAM_HID_IID_TOUCHPAD, 0x03u, ptp_switch, sizeof(ptp_switch));
        IOSleep(10); drainAndParse();
        sendCommand(kTcHid, kTidKip, SP11_SAM_HID_IID_TOUCHPAD, 0x02u, get_mode, sizeof(get_mode));
        IOSleep(10); drainAndParse();
    }
    if (!fHaveBix) {
        sendCommand(kTcBat, kTidSam, 1u, 0x01u, nullptr, 0u);
        IOSleep(8); drainAndParse();
        sendCommand(kTcBat, kTidSam, 1u, 0x02u, nullptr, 0u);
        IOSleep(8); drainAndParse();
    }
    sendCommand(kTcBat, kTidSam, 1u, 0x03u, nullptr, 0u);
    IOSleep(8); drainAndParse();
    sendCommand(kTcBat, kTidSam, 1u, 0x0Du, nullptr, 0u);
}

void SP11SamBus::onPoll(OSObject *owner, IOTimerEventSource *timer)
{
    auto *self = OSDynamicCast(SP11SamBus, owner);
    if (!self || self->fStopping)
        return;
    self->drainAndParse();
    if (++self->fPollTicks >= 1250u) {
        self->fPollTicks = 0u;
        self->pollBattery();
    }
    timer->setTimeoutMS(4u);
}

bool SP11SamBus::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;

    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-sam-hid", &enabled, sizeof(enabled)) || enabled != 1u)
        return false;

    fDesc = IOMemoryDescriptor::withPhysicalAddress(
        (IOPhysicalAddress)SP11_SAM_UART2_BASE, SP11_SAM_UART2_SIZE, kIODirectionInOut);
    if (!fDesc)
        return false;
    fMap = fDesc->map(kIOMapInhibitCache);
    if (!fMap)
        return false;
    fMmio = reinterpret_cast<volatile uint8_t *>(fMap->getVirtualAddress());

    bzero(&fKbd, sizeof(fKbd));
    bzero(&fPtp, sizeof(fPtp));
    if (sam_parser_init(&fParser, fParserBuf, sizeof(fParserBuf), 512u) != SAM_OK)
        return false;
    if (!initUart())
        return false;

    fWorkLoop = IOWorkLoop::workLoop();
    if (!fWorkLoop)
        return false;
    fTimer = IOTimerEventSource::timerEventSource(this, onPoll);
    if (!fTimer || fWorkLoop->addEventSource(fTimer) != kIOReturnSuccess)
        return false;

    fBattery = OSTypeAlloc(SP11SamBattery);
    if (fBattery && fBattery->init() && fBattery->attach(this)) {
        fBattery->start(this);
        fBattery->registerService();
    } else if (fBattery) {
        fBattery->release();
        fBattery = nullptr;
    }

    /* Query SAM firmware version and kick initial PTP/battery handshake. */
    sendCommand(kTcSam, kTidSam, 0u, 0x13u, nullptr, 0u);
    pollBattery();

    gSp11SamBus = this;
    fTimer->setTimeoutMS(4u);
    registerService();
    IOLog(SAM_LOG "online on GENI UART2 0x%llx (4 Mbaud, battery=%s)\n",
          static_cast<unsigned long long>(SP11_SAM_UART2_BASE),
          fBattery ? "attached" : "none");
    return true;
}

void SP11SamBus::stop(IOService *provider)
{
    fStopping = true;
    if (gSp11SamBus == this)
        gSp11SamBus = nullptr;
    if (fTimer) {
        fTimer->cancelTimeout();
        if (fWorkLoop)
            fWorkLoop->removeEventSource(fTimer);
    }
    IOService::stop(provider);
}

void SP11SamBus::free()
{
    if (fBattery) { fBattery->release(); fBattery = nullptr; }
    if (fTimer) { fTimer->release(); fTimer = nullptr; }
    if (fWorkLoop) { fWorkLoop->release(); fWorkLoop = nullptr; }
    if (fMap) { fMap->release(); fMap = nullptr; }
    if (fDesc) { fDesc->release(); fDesc = nullptr; }
    IOService::free();
}

extern "C" {

int sp11_sam_service_attach(void)
{
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-sam-hid", &enabled, sizeof(enabled)) || enabled != 1u)
        return 0;
    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform)
        return -1;
    SP11SamBus *bus = OSTypeAlloc(SP11SamBus);
    if (!bus || !bus->init() || !bus->attach(platform)) {
        if (bus) bus->release();
        return -1;
    }
    if (!bus->start(platform)) {
        bus->detach(platform);
        bus->release();
        return -1;
    }
    bus->release();
    return 1;
}

int sp11_sam_pop_event(struct sp11_sam_event *out)
{
    return (gSp11SamBus && gSp11SamBus->popEvent(out)) ? 1 : 0;
}

}  // extern "C"
