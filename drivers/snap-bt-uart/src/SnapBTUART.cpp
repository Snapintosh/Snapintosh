/* SPDX-License-Identifier: MIT */
/* Surface Pro 11 WCN7850 Bluetooth GENI UART14 (QUP1 SE6 0x00A98000) H4 /dev/cu.BLTH driver.
 *
 * Matches /arm-io/bt-uart ("snapintosh,geni-bt-uart"), maps the single 4 KiB stage-2
 * passthrough GENI SE6 page, and publishes /dev/cu.BLTH so stock macOS bluetoothd
 * (with boot-arg bt-transport-override=1) can open, configure termios/TIOCEXCL, and
 * exchange standard H4 HCI frames with the pre-booted WCN7850 Bluetooth 5.4 radio.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOService.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSString.h>
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
#include <miscfs/devfs/devfs.h>
#include <sys/conf.h>
#include <sys/errno.h>
#include <sys/fcntl.h>
#include <sys/ioccom.h>
#include <sys/filio.h>
#include <sys/proc.h>
#include <sys/select.h>
#include <sys/systm.h>
#include <sys/ttycom.h>
#pragma push_macro("_POSIX_C_SOURCE")
#pragma push_macro("_DARWIN_C_SOURCE")
#undef _DARWIN_C_SOURCE
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif
#include <sys/termios.h>
#pragma pop_macro("_DARWIN_C_SOURCE")
#pragma pop_macro("_POSIX_C_SOURCE")
#include <sys/uio.h>
#include <sys/vnode.h>
#pragma clang diagnostic pop

extern "C" {
#include "bt-uart-ring.h"
}

#define LOG_PREFIX "SnapBTUART: "

/* IOSSIOSPEED ioctl from IOKit/serial/ioss.h (64-bit and 32-bit speed_t variants). */
#ifndef IOSSIOSPEED
#define IOSSIOSPEED _IOW('T', 2, speed_t)
#endif
static constexpr unsigned long kIossIoSpeed32 = _IOW('T', 2, uint32_t);
static constexpr unsigned long kIossIoSpeed64 = _IOW('T', 2, uint64_t);

/* GENI SE6 register offsets within the single 4 KiB page 0x00A98000..0x00A98FFF. */
enum {
    GENI_STATUS          = 0x040,
    GENI_SER_M_CLK_CFG   = 0x048,
    GENI_SER_S_CLK_CFG   = 0x04C,
    GENI_FW_REV_RO       = 0x068,
    UART_TX_TRANS_LEN    = 0x270,
    UART_MANUAL_RFR      = 0x2AC,
    GENI_M_CMD0          = 0x600,
    GENI_M_IRQ_STATUS    = 0x610,
    GENI_M_IRQ_CLEAR     = 0x618,
    GENI_S_CMD0          = 0x630,
    GENI_S_IRQ_CLEAR     = 0x648,
    GENI_TX_FIFOn        = 0x700,
    GENI_RX_FIFOn        = 0x780,
    GENI_TX_FIFO_STATUS  = 0x800,
    GENI_RX_FIFO_STATUS  = 0x804,
};

static constexpr uint32_t kGeniProtoUart = 2u;
static constexpr uint32_t kMCmdActive    = 1u << 0;
static constexpr uint32_t kSCmdActive    = 1u << 12;
static constexpr uint32_t kUartStartTx   = 1u << 27;
static constexpr uint32_t kUartStartRead = (1u << 27) | 0x80u; /* UART_PARAM_RFR_OPEN */
static constexpr uint32_t kTxFifoWater   = 44u;                /* SE6 HW depth = 48 words */

class SnapBTUART : public IOService {
    OSDeclareDefaultStructors(SnapBTUART)
public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;

    int handleOpen(int flags, int devtype, proc_t p);
    int handleClose(int flags, int devtype, proc_t p);
    int handleRead(struct uio *uio, int ioflag);
    int handleWrite(struct uio *uio, int ioflag);
    int handleIoctl(u_long cmd, caddr_t data, int fflag, proc_t p);
    int handleSelect(int which, void *wql, proc_t p);

private:
    uint32_t rd32(uint32_t off) const { return *(volatile const uint32_t *)(fMmio + off); }
    void wr32(uint32_t off, uint32_t v) { *(volatile uint32_t *)(fMmio + off) = v; }
    bool txChunk(const uint8_t *buf, size_t len);
    void pollRx();
    void schedulePoll();
    void publishStats();

    IOWorkLoop *fWorkLoop = nullptr;
    IOTimerEventSource *fTimer = nullptr;
    IOMemoryMap *fMap = nullptr;
    volatile uint8_t *fMmio = nullptr;
    IOLock *fRxLock = nullptr;
    IOLock *fTxLock = nullptr;
    struct bt_uart_ring fRxRing;
    struct bt_h4_observer fTxObs;
    struct bt_h4_observer fRxObs;
    struct bt_h4_rx_filter fRxFilter;
    struct bt_h4_tx_filter fTxFilter;
    struct termios fTermios;
    /* XNU 26A428 struct selinfo is 0x40 bytes (opaque in Kernel.framework sys/select.h). */
    alignas(16) uint8_t fSelInfoBuf[128];
    struct selinfo *selInfo() { return reinterpret_cast<struct selinfo *>(fSelInfoBuf); }
    int fMajor = -1;
    void *fDevNode = nullptr;
    bool fStopping = false;
    bool fExcl = false;
    bool fChipAsleep = false;
    uint32_t fOpenCount = 0;
    uint32_t fTotalOpens = 0;
    int fLastPid = 0;
    uint64_t fTxBytes = 0;
    uint64_t fTxErrors = 0;
    uint64_t fRxPolls = 0;
    uint16_t fFirstOps[16];
    uint32_t fFirstOpsCount = 0;
    uint16_t fRecentOps[8];
    uint32_t fRecentIdx = 0;
    uint8_t fTxBuf[512];
    uint8_t fRxScratch[512];
    uint8_t fRxClean[4096];
};

static SnapBTUART *gBtInstance = nullptr;

static int btCdevOpen(dev_t, int flags, int devtype, proc_t p)
{
    return gBtInstance ? gBtInstance->handleOpen(flags, devtype, p) : ENXIO;
}
static int btCdevClose(dev_t, int flags, int devtype, proc_t p)
{
    return gBtInstance ? gBtInstance->handleClose(flags, devtype, p) : 0;
}
static int btCdevRead(dev_t, struct uio *uio, int ioflag)
{
    return gBtInstance ? gBtInstance->handleRead(uio, ioflag) : ENXIO;
}
static int btCdevWrite(dev_t, struct uio *uio, int ioflag)
{
    return gBtInstance ? gBtInstance->handleWrite(uio, ioflag) : ENXIO;
}
static int btCdevIoctl(dev_t, u_long cmd, caddr_t data, int fflag, proc_t p)
{
    return gBtInstance ? gBtInstance->handleIoctl(cmd, data, fflag, p) : ENXIO;
}
static int btCdevSelect(dev_t, int which, void *wql, proc_t p)
{
    return gBtInstance ? gBtInstance->handleSelect(which, wql, p) : 0;
}

static const struct cdevsw gBtCdev = {
    .d_open       = btCdevOpen,
    .d_close      = btCdevClose,
    .d_read       = btCdevRead,
    .d_write      = btCdevWrite,
    .d_ioctl      = btCdevIoctl,
    .d_stop       = eno_stop,
    .d_reset      = eno_reset,
    .d_ttys       = nullptr,
    .d_select     = btCdevSelect,
    .d_mmap       = eno_mmap,
    .d_strategy   = eno_strat,
    .d_reserved_1 = eno_getc,
    .d_reserved_2 = eno_putc,
    .d_type       = D_TTY,
};

#define super IOService
OSDefineMetaClassAndStructors(SnapBTUART, IOService)

bool SnapBTUART::start(IOService *provider)
{
    if (!super::start(provider))
        return false;

    fMap = provider->mapDeviceMemoryWithIndex(0);
    if (!fMap) {
        IOLog(LOG_PREFIX "failed to map GENI SE6 MMIO page\n");
        return false;
    }
    fMmio = reinterpret_cast<volatile uint8_t *>(fMap->getVirtualAddress());

    uint32_t fwRev = rd32(GENI_FW_REV_RO);
    uint32_t proto = (fwRev >> 8) & 0xFFu;
    uint32_t st = rd32(GENI_STATUS);
    IOLog(LOG_PREFIX "SE6 mapped phys=0x%llx FW_REV=0x%08x proto=%u STATUS=0x%08x M_CLK=0x%x\n",
          (unsigned long long)fMap->getPhysicalAddress(), fwRev, proto, st, rd32(GENI_SER_M_CLK_CFG));
    if (proto != kGeniProtoUart) {
        IOLog(LOG_PREFIX "refusing non-UART GENI protocol %u\n", proto);
        return false;
    }

    /* Ensure RX reader is active with RFR open if EL2 paused it across handoff. */
    if (!(st & kSCmdActive)) {
        wr32(UART_MANUAL_RFR, 0);
        wr32(GENI_S_IRQ_CLEAR, 0xFFFFFFFFu);
        wr32(GENI_S_CMD0, kUartStartRead);
    }

    bt_ring_init(&fRxRing);
    bt_h4_init(&fTxObs);
    bt_h4_init(&fRxObs);
    bt_h4_rx_filter_init(&fRxFilter);
    bt_h4_tx_filter_init(&fTxFilter);
    bzero(fSelInfoBuf, sizeof(fSelInfoBuf));
    bzero(&fTermios, sizeof(fTermios));
    fTermios.c_cflag = CS8 | CREAD | CLOCAL | 0x00030000u; /* CCTS_OFLOW | CRTS_IFLOW */
    fTermios.c_ispeed = 3200000;
    fTermios.c_ospeed = 3200000;
    fTermios.c_cc[VMIN] = 1;
    fTermios.c_cc[VTIME] = 0;

    fRxLock = IOLockAlloc();
    fTxLock = IOLockAlloc();
    fWorkLoop = IOWorkLoop::workLoop();
    if (!fRxLock || !fTxLock || !fWorkLoop)
        return false;

    fTimer = IOTimerEventSource::timerEventSource(this, [](OSObject *owner, IOTimerEventSource *) {
        static_cast<SnapBTUART *>(owner)->pollRx();
    });
    if (!fTimer || fWorkLoop->addEventSource(fTimer) != kIOReturnSuccess)
        return false;

    gBtInstance = this;
    fMajor = cdevsw_add(-1, &gBtCdev);
    if (fMajor < 0) {
        gBtInstance = nullptr;
        IOLog(LOG_PREFIX "cdevsw_add failed\n");
        return false;
    }
    fDevNode = devfs_make_node(makedev((uint32_t)fMajor, 0), DEVFS_CHAR, UID_ROOT, GID_WHEEL, 0666, "cu.BLTH");
    if (!fDevNode) {
        cdevsw_remove(fMajor, &gBtCdev);
        fMajor = -1;
        gBtInstance = nullptr;
        IOLog(LOG_PREFIX "devfs_make_node(/dev/cu.BLTH) failed\n");
        return false;
    }

    schedulePoll();
    publishStats();
    registerService();
    IOLog(LOG_PREFIX "/dev/cu.BLTH ready (major=%d, GENI SE6 UART14)\n", fMajor);
    return true;
}

void SnapBTUART::publishStats()
{
    OSDictionary *d = OSDictionary::withCapacity(14);
    if (!d)
        return;
    auto put64 = [&](const char *k, uint64_t v) {
        OSNumber *n = OSNumber::withNumber(v, 64);
        if (n) { d->setObject(k, n); n->release(); }
    };
    put64("OpenCount", fOpenCount);
    put64("TotalOpens", fTotalOpens);
    put64("LastPid", (uint64_t)(fLastPid > 0 ? fLastPid : 0));
    put64("TxBytes", fTxBytes);
    put64("TxCmds", fTxObs.cmds);
    put64("TxErrors", fTxErrors);
    put64("LastTxOpcode", fTxObs.last_opcode);
    put64("RxBytes", fRxRing.pushed);
    put64("RxEvts", fRxObs.events);
    put64("LastRxEvent", fRxObs.last_event);
    put64("RxDrops", fRxRing.dropped);
    put64("IbsWakes", fRxFilter.ibs_wakes);
    put64("IbsSleeps", fRxFilter.ibs_sleeps);
    put64("DiagDropped", fRxFilter.diag_dropped);
    put64("VscIntercepted", fTxFilter.vsc_intercepted);
    put64("H4bcCtrl", fTxFilter.h4bc_ctrl_dropped);
    char ops[128];
    size_t pos = 0;
    ops[0] = '\0';
    for (uint32_t i = 0; i < fFirstOpsCount && pos + 8 < sizeof(ops); i++) {
        int w = snprintf(ops + pos, sizeof(ops) - pos, "%s%04x", i ? "," : "", fFirstOps[i]);
        if (w > 0) pos += (size_t)w;
    }
    OSString *s = OSString::withCString(ops);
    if (s) { d->setObject("FirstTxOpcodes", s); s->release(); }
    pos = 0;
    ops[0] = '\0';
    for (uint32_t i = 0; i < fTxFilter.vsc_ops_count && pos + 8 < sizeof(ops); i++) {
        int w = snprintf(ops + pos, sizeof(ops) - pos, "%s%04x", i ? "," : "", fTxFilter.vsc_ops[i]);
        if (w > 0) pos += (size_t)w;
    }
    OSString *vs = OSString::withCString(ops);
    if (vs) { d->setObject("VscOps", vs); vs->release(); }
    setProperty("SnapBTStats", d);
    d->release();
}

void SnapBTUART::stop(IOService *provider)
{
    fStopping = true;
    if (fTimer) {
        fTimer->cancelTimeout();
        if (fWorkLoop)
            fWorkLoop->removeEventSource(fTimer);
    }
    if (fRxLock) {
        IOLockLock(fRxLock);
        IOLockWakeup(fRxLock, &fRxRing, false);
        selthreadclear(selInfo());
        IOLockUnlock(fRxLock);
    }
    if (fDevNode) {
        devfs_remove(fDevNode);
        fDevNode = nullptr;
    }
    if (fMajor >= 0) {
        cdevsw_remove(fMajor, &gBtCdev);
        fMajor = -1;
    }
    if (gBtInstance == this)
        gBtInstance = nullptr;
    super::stop(provider);
}

void SnapBTUART::free()
{
    OSSafeReleaseNULL(fTimer);
    OSSafeReleaseNULL(fWorkLoop);
    OSSafeReleaseNULL(fMap);
    fMmio = nullptr;
    if (fRxLock) { IOLockFree(fRxLock); fRxLock = nullptr; }
    if (fTxLock) { IOLockFree(fTxLock); fTxLock = nullptr; }
    super::free();
}

void SnapBTUART::schedulePoll()
{
    if (!fStopping && fTimer)
        fTimer->setTimeoutUS(fOpenCount ? 1000u : 20000u);
}

void SnapBTUART::pollRx()
{
    if (fStopping || !fMmio)
        return;

    uint8_t tmp[256];
    size_t got = 0;
    for (int iter = 0; iter < 8 && got + 4 <= sizeof(tmp); iter++) {
        uint32_t st = rd32(GENI_RX_FIFO_STATUS);
        uint32_t wc = st & 0x01FFFFFFu;
        if (!wc)
            break;
        bool rxLast = (st & (1u << 31)) != 0;
        uint32_t lastValid = (st >> 28) & 0x7u;
        uint32_t take = wc;
        if (take > (sizeof(tmp) - got) / 4u)
            take = (uint32_t)((sizeof(tmp) - got) / 4u);
        for (uint32_t i = 0; i < take; i++) {
            uint32_t w = rd32(GENI_RX_FIFOn);
            bool isFinal = rxLast && (i + 1u == wc);
            uint32_t nb = (isFinal && lastValid >= 1u && lastValid <= 3u) ? lastValid : 4u;
            for (uint32_t b = 0; b < nb; b++)
                tmp[got++] = (uint8_t)(w >> (b * 8));
        }
        if (take < wc)
            break;
    }

    if (got > 0) {
        int needAck = 0;
        IOLockLock(fRxLock);
        uint64_t prevSleeps = fRxFilter.ibs_sleeps;
        size_t cleanLen = bt_h4_rx_filter_push(&fRxFilter, tmp, got, fRxClean, sizeof(fRxClean), &needAck);
        bool wokeSleep = (fRxFilter.ibs_sleeps != prevSleeps);
        if (cleanLen > 0) {
            bt_ring_push(&fRxRing, fRxClean, cleanLen);
            uint64_t prevEv = fRxObs.events;
            bt_h4_feed(&fRxObs, fRxClean, cleanLen);
            if (fRxObs.events != prevEv && fRxObs.events <= 32) {
                IOLog(LOG_PREFIX "RX HCI evt #%llu code=0x%02x len=%zu\n",
                      fRxObs.events, fRxObs.last_event, cleanLen);
            }
            IOLockWakeup(fRxLock, &fRxRing, false);
            selwakeup(selInfo());
        }
        IOLockUnlock(fRxLock);
        if (wokeSleep)
            fChipAsleep = true;
        if (cleanLen > 0)
            fChipAsleep = false;
        if (needAck) {
            fChipAsleep = false;
            static const uint8_t kIbsWakeAck = 0xFCu;
            IOLockLock(fTxLock);
            (void)txChunk(&kIbsWakeAck, 1);
            IOLockUnlock(fTxLock);
        }
    }

    fRxPolls++;
    if ((fOpenCount && (fRxPolls % 1000u) == 0) || (!fOpenCount && (fRxPolls % 100u) == 0))
        publishStats();
    if (fOpenCount && (fRxPolls % 5000u) == 0) {
        IOLog(LOG_PREFIX "stats tx=%llu (cmds=%llu last_op=0x%04x err=%llu) rx=%llu (evts=%llu last_ev=0x%02x drop=%llu)\n",
              fTxBytes, fTxObs.cmds, fTxObs.last_opcode, fTxErrors,
              fRxRing.pushed, fRxObs.events, fRxObs.last_event, fRxRing.dropped);
    }
    schedulePoll();
}

bool SnapBTUART::txChunk(const uint8_t *buf, size_t len)
{
    if (!buf || !len || !fMmio)
        return false;
    for (int i = 0; i < 5000 && (rd32(GENI_STATUS) & kMCmdActive); i++)
        IODelay(10);
    if (rd32(GENI_STATUS) & kMCmdActive) {
        fTxErrors++;
        return false;
    }
    wr32(GENI_M_IRQ_CLEAR, 0xFFFFFFFFu);
    wr32(UART_TX_TRANS_LEN, (uint32_t)len);
    wr32(GENI_M_CMD0, kUartStartTx);

    size_t off = 0;
    int spin = 0;
    while (off < len) {
        uint32_t wc = rd32(GENI_TX_FIFO_STATUS) & 0x01FFFFFFu;
        if (wc >= kTxFifoWater) {
            if (++spin > 10000) {
                fTxErrors++;
                return false;
            }
            IODelay(5);
            continue;
        }
        spin = 0;
        uint32_t room = kTxFifoWater - wc;
        for (uint32_t n = 0; n < room && off < len; n++) {
            uint32_t w = 0;
            for (size_t b = 0; b < 4 && off + b < len; b++)
                w |= (uint32_t)buf[off + b] << (b * 8);
            wr32(GENI_TX_FIFOn, w);
            off += 4;
        }
    }
    for (int i = 0; i < 5000; i++) {
        if (!(rd32(GENI_STATUS) & kMCmdActive))
            return true;
        IODelay(10);
    }
    fTxErrors++;
    return false;
}

int SnapBTUART::handleOpen(int flags, int, proc_t p)
{
    IOLockLock(fRxLock);
    if (fStopping) {
        IOLockUnlock(fRxLock);
        return ENXIO;
    }
    if (fExcl && fOpenCount > 0) {
        IOLockUnlock(fRxLock);
        return EBUSY;
    }
    fOpenCount++;
    fTotalOpens++;
    fLastPid = proc_pid(p);
    IOLockUnlock(fRxLock);
    IOLog(LOG_PREFIX "open /dev/cu.BLTH pid=%d flags=0x%x count=%u\n", fLastPid, flags, fOpenCount);
    publishStats();
    schedulePoll();
    return 0;
}

int SnapBTUART::handleClose(int, int, proc_t p)
{
    IOLockLock(fRxLock);
    if (fOpenCount > 0)
        fOpenCount--;
    if (fOpenCount == 0)
        fExcl = false;
    IOLockUnlock(fRxLock);
    IOLog(LOG_PREFIX "close /dev/cu.BLTH pid=%d count=%u tx=%llu(cmds=%llu) rx=%llu(evts=%llu) err=%04x:%02x recent=%04x,%04x,%04x,%04x,%04x,%04x\n",
          proc_pid(p), fOpenCount, fTxBytes, fTxObs.cmds, fRxRing.pushed, fRxObs.events,
          fRxFilter.last_err_op, fRxFilter.last_err_status,
          fRecentOps[(fRecentIdx + 2u) & 7u], fRecentOps[(fRecentIdx + 3u) & 7u],
          fRecentOps[(fRecentIdx + 4u) & 7u], fRecentOps[(fRecentIdx + 5u) & 7u],
          fRecentOps[(fRecentIdx + 6u) & 7u], fRecentOps[(fRecentIdx + 7u) & 7u]);
    return 0;
}

int SnapBTUART::handleRead(struct uio *uio, int ioflag)
{
    user_ssize_t resid = uio_resid(uio);
    if (resid <= 0)
        return 0;

    IOLockLock(fRxLock);
    while (bt_ring_avail(&fRxRing) == 0) {
        if (fStopping) {
            IOLockUnlock(fRxLock);
            return ENXIO;
        }
        if (ioflag & IO_NDELAY) {
            IOLockUnlock(fRxLock);
            return EAGAIN;
        }
        int wr = IOLockSleep(fRxLock, &fRxRing, THREAD_INTERRUPTIBLE);
        if (wr == THREAD_INTERRUPTED) {
            IOLockUnlock(fRxLock);
            return EINTR;
        }
    }

    size_t want = (size_t)resid;
    if (want > sizeof(fRxScratch))
        want = sizeof(fRxScratch);
    size_t got = bt_ring_pop(&fRxRing, fRxScratch, want);
    IOLockUnlock(fRxLock);

    if (!got)
        return 0;
    return uiomove((const char *)fRxScratch, (int)got, uio);
}

int SnapBTUART::handleWrite(struct uio *uio, int)
{
    if (fStopping)
        return ENXIO;

    IOLockLock(fTxLock);
    int err = 0;
    while (uio_resid(uio) > 0) {
        size_t chunk = (size_t)uio_resid(uio);
        if (chunk > sizeof(fTxBuf))
            chunk = sizeof(fTxBuf);
        err = uiomove((char *)fTxBuf, (int)chunk, uio);
        if (err)
            break;
        uint64_t prevCmds = fTxObs.cmds;
        bt_h4_feed(&fTxObs, fTxBuf, chunk);
        if (fTxObs.cmds != prevCmds) {
            if (fFirstOpsCount < 16)
                fFirstOps[fFirstOpsCount++] = fTxObs.last_opcode;
            fRecentOps[fRecentIdx & 7u] = fTxObs.last_opcode;
            fRecentIdx++;
            if (fTxObs.cmds <= 32) {
                IOLog(LOG_PREFIX "TX HCI cmd #%llu opcode=0x%04x len=%zu\n",
                      fTxObs.cmds, fTxObs.last_opcode, chunk);
            }
        }
        uint8_t wireOut[768];
        uint8_t synthEvt[256];
        size_t wireLen = 0, evtLen = 0;
        IOLockLock(fRxLock);
        bt_h4_tx_filter_push(&fTxFilter, fTxBuf, chunk, wireOut, sizeof(wireOut), &wireLen,
                             synthEvt, sizeof(synthEvt), &evtLen, &fRxFilter);
        IOLockUnlock(fRxLock);
        if (wireLen > 0) {
            if (fChipAsleep) {
                static const uint8_t kIbsWakeInd = 0xFDu;
                (void)txChunk(&kIbsWakeInd, 1);
                IODelay(2000);
                fChipAsleep = false;
            }
            if (!txChunk(wireOut, wireLen)) {
                err = EIO;
                break;
            }
        }
        if (evtLen > 0) {
            IOLockLock(fRxLock);
            bt_ring_push(&fRxRing, synthEvt, evtLen);
            bt_h4_feed(&fRxObs, synthEvt, evtLen);
            IOLockWakeup(fRxLock, &fRxRing, false);
            selwakeup(selInfo());
            IOLockUnlock(fRxLock);
        }
        fTxBytes += chunk;
    }
    IOLockUnlock(fTxLock);
    publishStats();
    return err;
}

int SnapBTUART::handleIoctl(u_long cmd, caddr_t data, int, proc_t)
{
    switch (cmd) {
    case TIOCGETA:
        IOLockLock(fRxLock);
        *(struct termios *)data = fTermios;
        IOLockUnlock(fRxLock);
        return 0;
    case TIOCSETA:
    case TIOCSETAW:
    case TIOCSETAF:
        IOLockLock(fRxLock);
        fTermios = *(const struct termios *)data;
        if (cmd == TIOCSETAF)
            bt_ring_clear(&fRxRing);
        IOLockUnlock(fRxLock);
        return 0;
    case TIOCEXCL:
        IOLockLock(fRxLock);
        fExcl = true;
        IOLockUnlock(fRxLock);
        return 0;
    case TIOCNXCL:
        IOLockLock(fRxLock);
        fExcl = false;
        IOLockUnlock(fRxLock);
        return 0;
    case TIOCFLUSH:
        IOLockLock(fRxLock);
        bt_ring_clear(&fRxRing);
        IOLockUnlock(fRxLock);
        return 0;
    case FIONREAD:
        IOLockLock(fRxLock);
        *(int *)data = (int)bt_ring_avail(&fRxRing);
        IOLockUnlock(fRxLock);
        return 0;
    case FIONBIO:
    case TIOCSDTR:
    case TIOCCDTR:
    case TIOCMSET:
    case TIOCMBIS:
    case TIOCMBIC:
        return 0;
    case TIOCMGET:
        *(int *)data = TIOCM_CTS | TIOCM_DSR | TIOCM_CAR | TIOCM_RTS | TIOCM_DTR;
        return 0;
    case kIossIoSpeed32:
    case kIossIoSpeed64:
        /* EL2 already locked GENI SE6 + WCN7850 at 3.2 Mbaud; acknowledge cleanly. */
        return 0;
    default:
        return ENOTTY;
    }
}

int SnapBTUART::handleSelect(int which, void *wql, proc_t p)
{
    if (which == FWRITE)
        return 1;
    if (which != FREAD)
        return 0;
    IOLockLock(fRxLock);
    int ready = bt_ring_avail(&fRxRing) > 0 || fStopping;
    if (!ready)
        selrecord(p, selInfo(), wql);
    IOLockUnlock(fRxLock);
    return ready;
}
