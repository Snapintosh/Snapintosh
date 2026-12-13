#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build SP11 Hamoa X1E80100 WCN7850 Bluetooth 5.4 kernel archive (libQcaBluetooth.a).

Compiles the external QcaBluetooth module (GPL-2.0-only, kept outside this MIT repo)
with its macOS /dev/cu.BLTH TTY front end (qbt_tty.c), BluetoothFirmware.c, and a
Hamoa X1E80100 GENI UART14 platform probe targeting the Surface Pro 11 WCN7850:
  - UART14 (QUP1 SE6): 0x00A98000, wrapper 0x00AC0000, GIC_SPI 806 (INTID 838)
  - QUP1 apps_smmu SID: 0x123 (apps_smmu 0x15000000)
  - GCC (0x00100000): GPLL0 vote 0x52030 BIT(0), UART14 vote 0x52008 0x103C0000,
    halt 0x18764, RCG 0x18770 (GPLL0_OUT_EVEN src 6)
  - TLMM (0x0F100000): GPIOs 56..59 func 1 (kRx=59), BT_EN=116, WCN_SW_EN=214,
    TLMM summary GIC_SPI 208 (INTID 240)

Opt-in at runtime via boot-arg `bluetooth=1`. Never pokes SM8550 PMIC/RPMh rails.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

SP11_GENI_UART14_C = r'''// SPDX-License-Identifier: MIT
// Hamoa X1E80100 GCC UART14 (QUP1 SE6) RCG & clock voting (gcc-x1e80100.c).
#include <IOKit/IOLocks.h>
#include <stdbool.h>
#include <stdint.h>
#include <sys/errno.h>

struct sp11_geni_clock_io {
    void *context;
    uint32_t (*read)(void *, uint32_t);
    void (*write)(void *, uint32_t, uint32_t);
    void (*delay_us)(void *, unsigned);
};

static IOLock *g_gcc_lock = NULL;
static IOLock *g_smmu_lock = NULL;
static uint32_t g_initial_wrap1_bus = 0;
static bool g_uart14_claimed = false;

static IOLock *get_gcc_lock(void) {
    IOLock *l = __atomic_load_n(&g_gcc_lock, __ATOMIC_ACQUIRE);
    if (!l) {
        IOLock *c = IOLockAlloc();
        if (!c) return NULL;
        if (__atomic_compare_exchange_n(&g_gcc_lock, &l, c, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) l = c;
        else IOLockFree(c);
    }
    return l;
}

bool sm8550_apps_smmu_lock(void) {
    IOLock *l = __atomic_load_n(&g_smmu_lock, __ATOMIC_ACQUIRE);
    if (!l) {
        IOLock *c = IOLockAlloc();
        if (!c) return false;
        if (__atomic_compare_exchange_n(&g_smmu_lock, &l, c, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) l = c;
        else IOLockFree(c);
    }
    IOLockLock(l);
    return true;
}
void sm8550_apps_smmu_unlock(void) { IOLockUnlock(g_smmu_lock); }

bool sp11_gcc_update32(volatile uint32_t *reg, uint32_t clear, uint32_t set) {
    if (!reg) return false;
    IOLock *l = get_gcc_lock();
    if (!l) return false;
    IOLockLock(l);
    *reg = (*reg & ~clear) | set;
    __asm__ volatile("dsb sy" ::: "memory");
    bool ok = ((*reg & set) == set) && ((*reg & (clear & ~set)) == 0u);
    IOLockUnlock(l);
    return ok;
}

// GCC_APCS_CLOCK_BRANCH_ENA_VOTE_1 (0x52008):
//   BIT(18..21) = wrap1 core_2x / core / m_ahb / s_ahb (0x003C0000)
//   BIT(28)     = gcc_qupv3_wrap1_s6_clk               (0x10000000)
bool sp11_geni_uart14_vote(volatile uint32_t *reg, bool enabled) {
    if (!reg) return false;
    IOLock *l = get_gcc_lock();
    if (!l) return false;
    IOLockLock(l);
    uint32_t v = *reg;
    const uint32_t kWrap1Bus = 0x003C0000u;
    const uint32_t kS6Bit    = 0x10000000u;
    const uint32_t kAll      = kWrap1Bus | kS6Bit;
    if (!enabled && !g_uart14_claimed) { IOLockUnlock(l); return true; }
    if (enabled) {
        if (!g_uart14_claimed) { g_initial_wrap1_bus = v & kWrap1Bus; g_uart14_claimed = true; }
        v |= kAll;
    } else {
        v &= ~kS6Bit;
        // Release only the wrap1 bus bits we newly voted if no other wrap1 SE is active.
        if (!(v & 0x2FC00000u)) v &= ~(kWrap1Bus & ~g_initial_wrap1_bus);
    }
    *reg = v;
    __asm__ volatile("dsb sy" ::: "memory");
    bool ok = ((*reg & kAll) == (v & kAll));
    IOLockUnlock(l);
    return ok;
}

// GCC_QUPV3_WRAP1_S6_CLK_SRC: cmd_rcgr = 0x18770, GPLL0_OUT_EVEN = src 6 (300 MHz).
int sp11_geni_uart14_source(const struct sp11_geni_clock_io *io, uint32_t baud, uint32_t *hz) {
    if (!io || !io->read || !io->write || !io->delay_us || !hz) return -EINVAL;
    uint32_t m, n, rate;
    switch (baud) {
        case 115200:  m = 384; n = 15625; rate = 7372800;  break;
        case 3000000: m = 4;   n = 25;    rate = 48000000; break;
        case 3200000: m = 64;  n = 375;   rate = 51200000; break;
        case 4000000: m = 16;  n = 75;    rate = 64000000; break;
        default: return -EINVAL;
    }
    const uint32_t root = 0x18770u;
    uint32_t dfs = io->read(io->context, root + 0x14u);
    io->write(io->context, root + 0x14u, dfs & ~1u);
    if (io->read(io->context, root + 0x14u) & 1u) return -EIO;
    io->write(io->context, root + 8u,  (io->read(io->context, root + 8u)  & ~0xffffu) | m);
    io->write(io->context, root + 12u, (io->read(io->context, root + 12u) & ~0xffffu) | (~(n - m) & 0xffffu));
    io->write(io->context, root + 16u, (io->read(io->context, root + 16u) & ~0xffffu) | (~n & 0xffffu));
    uint32_t cfg = io->read(io->context, root + 4u);
    cfg = (cfg & ~(0x1fu | 0x700u | 0x3000u | 0x100000u)) | 1u | (6u << 8) | (2u << 12);
    io->write(io->context, root + 4u, cfg);
    io->write(io->context, root, io->read(io->context, root) | 1u);
    for (unsigned i = 0; i < 1000u; ++i) {
        if (!(io->read(io->context, root) & 1u)) { *hz = rate; return 0; }
        io->delay_us(io->context, 1);
    }
    return -ETIMEDOUT;
}
'''

SP11_BT_PROBE_CPP = r'''// SPDX-License-Identifier: MIT
// Surface Pro 11 (Hamoa X1E80100) WCN7850 Bluetooth 5.4 board probe for QcaBluetooth.
// Opt-in via boot-arg `bluetooth=1`. Serves /dev/cu.BLTH via qbt_tty.c.
#include <IOKit/IOLib.h>
#include <IOKit/IOService.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IODeviceTreeSupport.h>
#include <libkern/c++/OSData.h>
#include <kern/thread.h>
#include <kern/clock.h>
#include <pexpert/pexpert.h>
#include <sys/errno.h>
#include <stdint.h>
#include <string.h>

#include "qbt.h"
#include "qbt_geni.h"
#include "qbt_transport.h"
#include "SmmuBypass.h"
#include "AppsSmmuLock.h"
#include "BluetoothFirmware.h"

extern "C" {
struct sp11_geni_clock_io {
    void *context;
    uint32_t (*read)(void *, uint32_t);
    void (*write)(void *, uint32_t, uint32_t);
    void (*delay_us)(void *, unsigned);
};
int sp11_geni_uart14_source(const struct sp11_geni_clock_io *, uint32_t baud, uint32_t *hz);
bool sp11_gcc_update32(volatile uint32_t *, uint32_t clear, uint32_t set);
bool sp11_geni_uart14_vote(volatile uint32_t *, bool enabled);

int armcpu_spi_attach(uint32_t, bool, void (*)(void *), void *, uint32_t *, uint64_t *) __attribute__((weak_import));
int armcpu_spi_share(uint32_t, void (*)(void *), void *) __attribute__((weak_import));
int armcpu_spi_mask(uint32_t, bool) __attribute__((weak_import));
extern volatile int native_gpu_addon_stage;
extern volatile uint32_t native_wifi_stats[29] __attribute__((weak_import));

volatile uint64_t native_bluetooth_stats[32];
volatile uint64_t native_bluetooth_ibs[8];
}

namespace {

// Verified Surface Pro 11 (Hamoa X1E80100) UART14 hardware constants:
constexpr uint64_t kGccBase      = 0x00100000ULL;
constexpr uint64_t kUart14Base   = 0x00A98000ULL;
constexpr uint64_t kQup1Base     = 0x00AC0000ULL;
constexpr uint64_t kTlmmBase     = 0x0F100000ULL;
constexpr uint64_t kAppsSmmuBase = 0x15000000ULL;
constexpr uint32_t kUart14IntId  = 32u + 806u;   // GIC_SPI 806 = 838
constexpr uint32_t kTlmmIntId    = 32u + 208u;   // GIC_SPI 208 = 240
constexpr uint16_t kQup1Sid      = 0x123u;       // hamoa.dtsi qupv3_1 iommus
constexpr uint32_t kGccGpll0Vote = 0x52030u;     // gcc-x1e80100.c gcc_gpll0
constexpr uint32_t kGccUartVote  = 0x52008u;     // gcc-x1e80100.c wrap1_s6
constexpr uint32_t kGccUartHalt  = 0x18764u;     // gcc-x1e80100.c wrap1_s6 halt
constexpr unsigned kUartPinFirst = 56u;          // GPIOs 56..59: CTS/RTS/TX/RX func 1
constexpr unsigned kRxGpio       = 59u;
constexpr unsigned kBtEnable     = 116u;
constexpr unsigned kWcnSwEn      = 214u;
constexpr uint32_t kBtEnableCfg  = (7u << 6) | (1u << 9);  // 16 mA, no bias, output
constexpr uint32_t kDmaBytes     = 32768u;

struct Region { IOMemoryMap *map; volatile uint32_t *va; };
struct BtState {
    Region gcc, uart, wrapper, tlmm, smmu;
    IOService *radio;
    IOBufferMemoryDescriptor *dma;
    struct smmu_plan domain;
    uint64_t dma_address;
    struct qbt_geni geni;
    struct qbt *core;
    uint64_t rx_sequence;
    uint32_t pending, rx_wake, power_request, started;
    unsigned log, baud;
    uint8_t address[6];
    bool resources, powered, gated, clocked, serial_irq, wake_irq, service;
} bt;

bool mapRegion(Region &r, uint64_t base, size_t bytes) {
    if (r.va) return true;
    IODeviceMemory *m = IODeviceMemory::withRange(base, bytes);
    r.map = m ? m->map(kIOMapAnywhere | kIOMapInhibitCache) : nullptr;
    if (m) m->release();
    r.va = r.map ? reinterpret_cast<volatile uint32_t *>(r.map->getVirtualAddress()) : nullptr;
    return r.va != nullptr;
}
void barrier() { __asm__ volatile("dsb sy" ::: "memory"); }
uint64_t nowNs(void *) { uint64_t ns; absolutetime_to_nanoseconds(mach_absolute_time(), &ns); return ns; }
void wake(void *) { __atomic_store_n(&bt.pending, 1u, __ATOMIC_RELEASE); thread_wakeup(event_t(&bt.pending)); }
void waitUntil(void *, uint64_t deadline) {
    if (__atomic_exchange_n(&bt.pending, 0u, __ATOMIC_ACQ_REL)) return;
    if (deadline == UINT64_MAX) assert_wait(event_t(&bt.pending), THREAD_UNINT);
    else { uint64_t abs; nanoseconds_to_absolutetime(deadline, &abs); assert_wait_deadline(event_t(&bt.pending), THREAD_UNINT, abs); }
    if (__atomic_exchange_n(&bt.pending, 0u, __ATOMIC_ACQ_REL)) clear_wait(current_thread(), THREAD_AWAKENED);
    else thread_block(THREAD_CONTINUE_NULL);
}
uint32_t urd(void *, uint32_t reg) { return bt.uart.va[reg / 4]; }
void uwr(void *, uint32_t reg, uint32_t v) { bt.uart.va[reg / 4] = v; barrier(); }
uint32_t grd(void *, uint32_t reg) { return bt.gcc.va[reg / 4]; }
void gwr(void *, uint32_t reg, uint32_t v) { bt.gcc.va[reg / 4] = v; barrier(); }
uint32_t srd(void *, uint32_t reg) { return bt.smmu.va[reg / 4]; }
void swr(void *, uint32_t reg, uint32_t v) { bt.smmu.va[reg / 4] = v; barrier(); }
void delayUs(void *, unsigned us) { IODelay(us); }
void dmaBarrier(void *) { barrier(); }
void dmaSync(void *, const struct qbt_dma_buffer *buf, size_t bytes, bool device, bool tx) {
    if (bytes && (device || !tx)) {
        uint64_t ctr; __asm__ volatile("mrs %0, ctr_el0" : "=r"(ctr));
        size_t line = 4u << ((ctr >> 16) & 15u);
        uintptr_t at = reinterpret_cast<uintptr_t>(buf->bytes) & ~(line - 1u);
        uintptr_t end = reinterpret_cast<uintptr_t>(buf->bytes) + bytes;
        for (; at < end; at += line) {
            if (tx) __asm__ volatile("dc cvac, %0" :: "r"(at) : "memory");
            else if (device) __asm__ volatile("dc civac, %0" :: "r"(at) : "memory");
            else __asm__ volatile("dc ivac, %0" :: "r"(at) : "memory");
        }
    }
    barrier();
}
void irqMask(void *, bool masked) { if (bt.serial_irq && armcpu_spi_mask) (void)armcpu_spi_mask(kUart14IntId, masked); }
void serialIrq(void *) { qbt_geni_irq(&bt.geni); }
void pin(unsigned gpio, uint32_t cfg, int output = -1) {
    if (output >= 0) bt.tlmm.va[(gpio * 4096u + 4u) / 4] = output ? 2u : 0u;
    bt.tlmm.va[(gpio * 4096u) / 4] = cfg;
    barrier();
}
void rxIrq(void *) {
    volatile uint32_t *r = bt.tlmm.va + (kRxGpio * 4096u) / 4;
    if (!(r[3] & 1u)) return;
    if (!(r[2] & 1u)) { native_bluetooth_ibs[5] = native_bluetooth_ibs[5] + 1; return; }
    r[2] &= ~1u; r[3] = 0; barrier();
    native_bluetooth_ibs[7] = native_bluetooth_ibs[7] + 1;
    __atomic_store_n(&bt.rx_wake, 1u, __ATOMIC_RELEASE);
    wake(nullptr);
}
void disarmRxWake() {
    bt.tlmm.va[(kRxGpio * 4096u + 8u) / 4] &= ~1u;
    bt.tlmm.va[(kRxGpio * 4096u + 12u) / 4] = 0;
    pin(kRxGpio, 3u | (1u << 2));
}
bool serialClock(bool enabled) {
    if (!sp11_geni_uart14_vote(bt.gcc.va + kGccUartVote / 4, enabled)) return false;
    if (!enabled) { bt.clocked = false; return true; }
    for (unsigned i = 0; i < 1000u; ++i) {
        if (!(grd(nullptr, kGccUartHalt) & (1u << 31))) { bt.clocked = true; return true; }
        IODelay(1);
    }
    return false;
}
size_t rxBytes(void *, const uint8_t *bytes, size_t n) { bt.rx_sequence += n; return qbt_receive(bt.core, bytes, n); }
size_t nativeRx(void *, const uint8_t *bytes, size_t n) { return qbt_transport_receive(bytes, static_cast<uint32_t>(n)); }
size_t writeUart(void *, const uint8_t *p, size_t n) { return qbt_geni_write(&bt.geni, p, n); }
bool drained(void *) { return bt.gated || qbt_geni_drained(&bt.geni); }
int flow(void *, bool en) { qbt_geni_set_flow(&bt.geni, en); return 0; }

void pump(void *) {
    if (__atomic_exchange_n(&bt.rx_wake, 0u, __ATOMIC_ACQ_REL) && bt.powered) {
        qbt_rx_wake(bt.core);
        const uint8_t wakeByte = 0xfdu;
        bt.rx_sequence++;
        (void)qbt_receive(bt.core, &wakeByte, 1);
    }
    if (!bt.gated) {
        if (qbt_geni_service(&bt.geni)) wake(nullptr);
        if (bt.geni.state == QBT_GENI_FAILED) qbt_fail(bt.core, bt.geni.error);
    }
}
int quiesce() {
    uint64_t end = nowNs(nullptr) + 40000000ULL;
    for (;;) {
        int e = qbt_geni_quiesce(&bt.geni);
        if (!e) return 0;
        if (e != -EINPROGRESS && e != -EBUSY) return e;
        pump(nullptr);
        if (bt.geni.state == QBT_GENI_STOPPED) return 0;
        if (nowNs(nullptr) >= end) return -ETIMEDOUT;
        uint64_t next = qbt_geni_deadline(&bt.geni);
        if (next > end) next = end;
        waitUntil(nullptr, next);
    }
}
int clockVote(void *, bool enabled) {
    if (enabled) {
        if (!bt.gated) return 0;
        if (!serialClock(true)) return -EIO;
        disarmRxWake(); IODelay(10); bt.gated = false;
        return qbt_geni_resume(&bt.geni);
    }
    if (bt.gated) return 0;
    uint64_t seq = bt.rx_sequence;
    int e = quiesce(); if (e) return e;
    if (seq != bt.rx_sequence || qbt_transport_tx_pending()) { qbt_geni_resume(&bt.geni); return -EBUSY; }
    volatile uint32_t *r = bt.tlmm.va + (kRxGpio * 4096u) / 4;
    r[2] = 0; r[3] = 0; pin(kRxGpio, 3u);
    r[2] = (3u << 5) | (2u << 2) | (1u << 4) | 1u; barrier();
    if (!(r[1] & 1u) || (r[3] & 1u)) { disarmRxWake(); qbt_geni_resume(&bt.geni); return -EBUSY; }
    uwr(nullptr, 0x2acu, 0x80000001u);
    bt.gated = true;
    if (!serialClock(false)) { bt.gated = false; disarmRxWake(); qbt_geni_resume(&bt.geni); return -EIO; }
    return 0;
}
int setRate(void *, uint32_t baud) {
    int e = quiesce(); if (e) return e;
    uint32_t hz = 0;
    struct sp11_geni_clock_io io = { nullptr, grd, gwr, delayUs };
    e = sp11_geni_uart14_source(&io, baud, &hz);
    if (!e) e = qbt_geni_set_rate(&bt.geni, baud, hz, 16);
    if (!e) e = qbt_geni_resume(&bt.geni);
    if (!e) bt.baud = baud;
    return e;
}
void *allocate(void *, size_t n) { return IOMallocData(n); }
void releaseMem(void *, void *p, size_t n) { IOFreeData(p, n); }
int firmware(void *, const char *name, const uint8_t **data, size_t *size) {
    uint8_t *bytes = nullptr;
    int e = sheng_bt_firmware_read(name, &bytes, size);
    *data = bytes;
    return -e;
}
void firmwarePut(void *, const uint8_t *data, size_t size) {
    sheng_bt_firmware_release(const_cast<uint8_t *>(data), size);
}
void btLog(void *, int level, const char *line) {
    if (level <= 4 || bt.log) printf("[sp11-bluetooth] %s\n", line);
}

bool publishAddress() {
    IORegistryEntry *chosen = IORegistryEntry::fromPath("/chosen", gIODTPlane);
    OSData *id = chosen ? OSDynamicCast(OSData, chosen->getProperty("unique-chip-id")) : nullptr;
    uint64_t hash = 0xcbf29ce484222325ULL;
    static const char domain[] = "sp11-unixnu-bt";
    for (unsigned i = 0; i < sizeof(domain) - 1; ++i) hash = (hash ^ static_cast<uint8_t>(domain[i])) * 0x100000001b3ULL;
    if (id && id->getLength() >= 8) {
        const uint8_t *seed = static_cast<const uint8_t *>(id->getBytesNoCopy());
        for (unsigned i = 0; i < id->getLength(); ++i) hash = (hash ^ seed[i]) * 0x100000001b3ULL;
    }
    for (unsigned i = 0; i < 6; ++i) bt.address[i] = static_cast<uint8_t>(hash >> (i * 8));
    bt.address[0] = static_cast<uint8_t>((bt.address[0] & 0xfe) | 2u);
    if (chosen) {
        chosen->setProperty("mac-address-bluetooth0", bt.address, 6);
        chosen->release();
    }
    if (IORegistryEntry *node = IORegistryEntry::fromPath("/arm-io/bluetooth", gIODTPlane)) {
        node->setProperty("local-mac-address", bt.address, 6);
        node->release();
    }
    if (!bt.radio) {
        IOService *radio = new IOService;
        if (radio && radio->init()) {
            radio->setName("bluetooth");
            uint32_t enc = 1u, spd = 3200000u;
            radio->setProperty("device_type", "bluetooth");
            radio->setProperty("transport-encoding", &enc, sizeof(enc));
            radio->setProperty("transport-speed", &spd, sizeof(spd));
            radio->setProperty("local-mac-address", bt.address, 6);
            IOService *plat = IOService::getPlatform();
            if (plat && radio->attach(plat)) { bt.radio = radio; radio->registerService(); }
            else radio->release();
        } else if (radio) {
            radio->release();
        }
    }
    return true;
}

int resources() {
    if (bt.resources) return 0;
    if (!mapRegion(bt.gcc, kGccBase, 0x80000u) ||
        !mapRegion(bt.uart, kUart14Base, 0x4000u) ||
        !mapRegion(bt.wrapper, kQup1Base, 0x2000u) ||
        !mapRegion(bt.tlmm, kTlmmBase, 0xE0000u) ||
        !mapRegion(bt.smmu, kAppsSmmuBase, 0xD0000u)) {
        return -ENOMEM;
    }
    (void)publishAddress();
    const IOOptionBits opts = static_cast<IOOptionBits>(kIODirectionInOut) |
                              static_cast<IOOptionBits>(kIOMemoryPhysicallyContiguous) |
                              static_cast<IOOptionBits>(kIOMemoryMapperNone);
    if (!bt.dma) {
        bt.dma = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
            kernel_task, opts, kDmaBytes, 0x00000000FFFFF000ULL);
        if (!bt.dma) {
            bt.dma = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
                kernel_task, opts, kDmaBytes, 0x0000000FFFFFF000ULL);
        }
        if (bt.dma && bt.dma->prepare() != kIOReturnSuccess) {
            bt.dma->release();
            bt.dma = nullptr;
        }
    }
    if (!bt.dma) return -ENOMEM;
    IOByteCount contig = 0;
    uint64_t pa = bt.dma->getPhysicalSegment(0, &contig, kIOMemoryMapperNone);
    if (!pa || contig < kDmaBytes || (pa + kDmaBytes - 1u) > 0x0000000FFFFFFFFFULL) return -EIO;

    // Configure apps_smmu bypass stream for QUP1 (SID 0x123) if apps_smmu is active.
    // Fail closed if bypass configuration fails so GENI DMA never runs untranslated.
    AppsSmmuLock guard;
    if (guard.ready()) {
        struct smmu_io io = { nullptr, srd, swr };
        bt.domain = smmu_plan_bypass(&io, kQup1Sid, pa, kDmaBytes);
        const char *err = bt.domain.error ? bt.domain.error : smmu_configure_bypass(&io, &bt.domain, kQup1Sid);
        if (err) {
            printf("[sp11-bluetooth] apps_smmu QUP1 SID 0x%x bypass failed: %s (failing closed)\n", kQup1Sid, err);
            return -EIO;
        }
        printf("[sp11-bluetooth] apps_smmu bypass SID 0x%x slot=%u bank=%u pa=%llx\n",
               kQup1Sid, bt.domain.slot, bt.domain.bank, static_cast<unsigned long long>(pa));
    }
    bt.dma_address = pa;
    bt.resources = true;
    return 0;
}

int stopEngine() {
    irqMask(nullptr, true); uwr(nullptr, 0xe1cu, 0);
    if ((urd(nullptr, 0x40u) & 0x1001u) || (urd(nullptr, 0xe40u) & 3u)) {
        uwr(nullptr, 0x604u, 2u); uwr(nullptr, 0x634u, 2u);
        unsigned i = 0;
        for (; i < 1000u && (urd(nullptr, 0x40u) & 0x1001u); ++i) IODelay(1);
        if (i == 1000u) return -ETIMEDOUT;
        uwr(nullptr, 0xc58u, 1u); uwr(nullptr, 0xd58u, 1u);
        for (i = 0; i < 1000u && (urd(nullptr, 0xe40u) & 3u); ++i) IODelay(1);
        if (i == 1000u) return -ETIMEDOUT;
    }
    uwr(nullptr, 0x618u, UINT32_MAX); uwr(nullptr, 0x648u, UINT32_MAX);
    uwr(nullptr, 0xc44u, UINT32_MAX); uwr(nullptr, 0xd44u, UINT32_MAX);
    bt.geni.state = QBT_GENI_OFF;
    bt.geni.rx_busy = bt.geni.tx_busy = false;
    return 0;
}

int prepareEngine() {
    uint8_t *bytes = static_cast<uint8_t *>(bt.dma->getBytesNoCopy());
    struct qbt_dma_buffer tx = { bytes, bt.dma_address, QBT_GENI_TX_SIZE };
    struct qbt_dma_buffer rx[QBT_GENI_RX_COUNT];
    for (unsigned i = 0; i < QBT_GENI_RX_COUNT; ++i) {
        rx[i] = { bytes + 4096u + i * QBT_GENI_RX_SIZE, bt.dma_address + 4096u + i * QBT_GENI_RX_SIZE, QBT_GENI_RX_SIZE };
    }
    struct qbt_geni_ops ops = { nullptr, urd, uwr, dmaBarrier, dmaSync, nowNs, irqMask, wake, rxBytes };
    int e = qbt_geni_prepare(&bt.geni, &ops, &tx, rx); if (e) return e;
    uint32_t hz = 0;
    struct sp11_geni_clock_io clocks = { nullptr, grd, gwr, delayUs };
    e = sp11_geni_uart14_source(&clocks, 115200, &hz); if (e) return e;
    e = qbt_geni_set_rate(&bt.geni, 115200, hz, 16); if (e) return e;
    bt.baud = 115200;
    return 0;
}

int powerOn() {
    if (bt.powered) return 0;
    native_bluetooth_stats[14] = 1;
    int e = resources(); if (e) return e;
    native_bluetooth_stats[14] = 2;

    // On SP11, UEFI leaves WCN_SW_EN (GPIO 214) HIGH and WCN7850 PMU supplies up.
    // Never touch SM8550 RPMh/PMIC rails; accept either IN (bit 0) or OUT (bit 1) HIGH.
    uint32_t wcnSw = bt.tlmm.va[(kWcnSwEn * 4096u + 4u) / 4];
    if ((wcnSw & 0x3u) == 0u) {
        printf("[sp11-bluetooth] WCN_SW_EN (GPIO %u) is LOW (io=0x%x); refusing unsafe rail write\n", kWcnSwEn, wcnSw);
        return -ENODEV;
    }
    bt.powered = true; bt.gated = true;
    native_bluetooth_stats[14] = 3;

    // Reset BT controller cleanly via BT_EN (GPIO 116) while UART pins idle.
    for (unsigned g = kUartPinFirst; g < kUartPinFirst + 4u; ++g) pin(g, g >= kUartPinFirst + 2u ? 3u : 1u);
    pin(kBtEnable, kBtEnableCfg, 0);
    IOSleep(100);

    // Vote GPLL0 (0x52030 BIT(0) on Hamoa) and UART14 (0x52008 0x103C0000).
    if (!sp11_gcc_update32(bt.gcc.va + kGccGpll0Vote / 4, 0u, 1u)) return -EIO;
    for (unsigned i = 0; i < 1000u && !(grd(nullptr, 0u) & (1u << 31)); ++i) IODelay(1);
    if (!(grd(nullptr, 0u) & (1u << 31)) || !serialClock(true)) return -EIO;
    bt.gated = false;
    native_bluetooth_stats[11] = urd(nullptr, 0x68u);
    native_bluetooth_stats[12] = bt.wrapper.va[1];
    native_bluetooth_stats[13] = grd(nullptr, kGccUartVote);
    native_bluetooth_stats[14] = 4;
    if (((urd(nullptr, 0x68u) >> 8) & 0xffu) != 2u) return -ENXIO;

    e = stopEngine(); if (e) return e;
    e = prepareEngine(); if (e) return e;
    if (!bt.serial_irq && armcpu_spi_attach) {
        e = armcpu_spi_attach(kUart14IntId, false, serialIrq, nullptr, nullptr, nullptr);
        if (e) return -EIO;
        bt.serial_irq = true;
        irqMask(nullptr, true);
    }
    if (!bt.wake_irq && armcpu_spi_share) {
        e = armcpu_spi_share(kTlmmIntId, rxIrq, nullptr);
        if (e) return -EIO;
        bt.wake_irq = true;
    }

    pin(kBtEnable, kBtEnableCfg, 1);
    IOSleep(60);
    for (unsigned g = kUartPinFirst; g < kUartPinFirst + 4u; ++g) {
        pin(g, (1u << 2) | (g >= kUartPinFirst + 2u ? 3u : 1u));
    }
    disarmRxWake();
    e = qbt_geni_start(&bt.geni); if (e) return e;
    native_bluetooth_stats[14] = 6;
    return qbt_boot(bt.core, 3200000u, bt.address);
}

int powerOff() {
    if (!bt.powered) return 0;
    qbt_set_service(bt.core, false); bt.service = false;
    int e = 0;
    if (bt.geni.state != QBT_GENI_OFF) {
        if (bt.gated) { int r = clockVote(nullptr, true); if (!e) e = r; }
        if (bt.clocked) { int s = qbt_shutdown(bt.core); if (!e) e = s; }
    }
    if (bt.clocked && bt.geni.state != QBT_GENI_OFF) { int s = quiesce(); if (!e) e = s; }
    irqMask(nullptr, true); disarmRxWake();
    pin(kBtEnable, kBtEnableCfg, 0); IOSleep(100);
    int ret = bt.clocked ? stopEngine() : 0; if (!e) e = ret;
    if (!ret) bt.gated = serialClock(false);
    bt.powered = false;
    __atomic_store_n(&bt.rx_wake, 0u, __ATOMIC_RELEASE);
    return e;
}

int requestPower(void *, bool en) {
    uint32_t expected = 0;
    if (!__atomic_compare_exchange_n(&bt.power_request, &expected, en ? 1u : 2u, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
        return EBUSY;
    wake(nullptr);
    return 0;
}

void powerResult(bool enabled, int error) {
    struct qbt_info info{}; qbt_get_info(bt.core, &info);
    native_bluetooth_stats[17] = info.product;
    native_bluetooth_stats[18] = info.soc;
    native_bluetooth_stats[19] = (static_cast<uint32_t>(info.rom) << 16) | info.patch;
    if (enabled && !error) native_bluetooth_stats[14] = 7;
    qbt_transport_power_result(enabled, error < 0 ? -error : error, info.firmware, info.baud);
    native_bluetooth_stats[0] = error ? 3 : enabled ? 2 : 0;
    native_bluetooth_stats[1] = static_cast<uint64_t>(static_cast<int64_t>(error));
    printf("[sp11-bluetooth] power=%u result=%d soc=0x%x baud=%u\n", enabled, error, info.soc, info.baud);
}

void btWorker(void *, wait_result_t) {
    thread_set_thread_name(current_thread(), "sp11-bluetooth");
    struct qbt_platform ops = {
        nullptr, allocate, releaseMem, nowNs, writeUart, drained, setRate,
        flow, clockVote, pump, waitUntil, nativeRx, firmware, firmwarePut, btLog, nullptr
    };
    bt.core = qbt_create(&ops);
    if (!bt.core) { native_bluetooth_stats[0] = 3; return; }
    struct qbt_transport_ops transport = { nullptr, wake, requestPower };
    if (qbt_transport_init(&transport)) { native_bluetooth_stats[0] = 3; return; }

    // Wait for NGPUADD2 Data overlay to finish staging firmware (stage 5 = mounted and visible), bounded to 60 s.
    const uint64_t waitEnd = nowNs(nullptr) + 60000000000ULL;
    while (native_gpu_addon_stage < 5 && nowNs(nullptr) < waitEnd)
        waitUntil(nullptr, nowNs(nullptr) + 50000000ULL);
    int e = powerOn();
    if (e) {
        printf("[sp11-bluetooth] powerOn failed at step=%llu err=%d addon_stage=%d\n",
               static_cast<unsigned long long>(native_bluetooth_stats[14]), e, native_gpu_addon_stage);
        (void)powerOff();
    }
    powerResult(true, e);

    uint64_t closeAt = 0;
    for (;;) {
        uint32_t cmd = __atomic_exchange_n(&bt.power_request, 0u, __ATOMIC_ACQ_REL);
        if (cmd) {
            e = (cmd == 1u) ? powerOn() : powerOff();
            if (e && cmd == 1u) (void)powerOff();
            powerResult(cmd == 1u, e);
        }
        if (bt.powered) {
            pump(nullptr);
            bool active = qbt_transport_active();
            if (active != bt.service) {
                qbt_set_service(bt.core, active);
                bt.service = active;
                closeAt = active ? 0 : nowNs(nullptr) + 500000000ULL;
            }
            uint8_t tx[2048];
            size_t room = qbt_transmit_capacity(bt.core);
            if (room > sizeof(tx)) room = sizeof(tx);
            if (room) {
                uint32_t n = qbt_transport_tx_take(tx, static_cast<uint32_t>(room));
                if (n && qbt_transmit(bt.core, tx, n)) e = -EIO;
            }
            qbt_step(bt.core);
            struct qbt_info info{}; qbt_get_info(bt.core, &info);
            if (info.state == 3 || bt.geni.state == QBT_GENI_FAILED || (closeAt && nowNs(nullptr) >= closeAt)) {
                int err = info.state == 3 ? info.error : bt.geni.error;
                (void)powerOff();
                powerResult(false, err);
                closeAt = 0;
            }
        }
        uint64_t next = bt.powered ? qbt_deadline(bt.core) : UINT64_MAX;
        if (bt.powered && !bt.gated) {
            uint64_t gd = qbt_geni_deadline(&bt.geni);
            if (gd < next) next = gd;
        }
        if (closeAt && closeAt < next) next = closeAt;
        waitUntil(nullptr, next);
    }
}

}  // namespace

extern "C" void sheng_bluetooth_probe(void) {
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("bluetooth", &enabled, sizeof(enabled)) || !enabled) return;
    uint32_t expected = 0;
    if (!__atomic_compare_exchange_n(&bt.started, &expected, 1u, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) return;
    native_bluetooth_stats[0] = 1;
    (void)publishAddress();
    PE_parse_boot_argn("log-bluetooth", &bt.log, sizeof(bt.log));
    thread_t t = nullptr;
    if (kernel_thread_start(btWorker, nullptr, &t) == KERN_SUCCESS) thread_deallocate(t);
    else native_bluetooth_stats[0] = 3;
}
'''


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tree", type=Path, required=True, help="Active UniXNU build tree")
    ap.add_argument("--sheng-ref", type=Path, required=True, help="Pinned UniXNU-sheng reference dir")
    ap.add_argument("--sm8550-common", type=Path, required=True, help="Pinned UniXNU-sm8550-common dir")
    ap.add_argument("--out", type=Path, required=True, help="Output directory for libQcaBluetooth.a")
    args = ap.parse_args()

    tree = args.tree.resolve()
    sheng = args.sheng_ref.resolve()
    common = args.sm8550_common.resolve()
    comp = sheng / "drivers/QcaBluetooth"
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    subprocess.run([sys.executable, str(comp / "tools/prepare-linux.py")], check=True)

    bsd_json = tree / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT/kern_exec.o.json"
    iokit_json = tree / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOService.cpo.json"
    c_entry = json.loads("[" + bsd_json.read_text().strip().rstrip(",") + "]")[0]
    c_cwd = Path(c_entry["directory"])
    c_cmd_base = list(c_entry["arguments"])
    cpp_entry = json.loads("[" + iokit_json.read_text().strip().rstrip(",") + "]")[0]
    cpp_cwd = Path(cpp_entry["directory"])
    cpp_cmd_base = list(cpp_entry["arguments"])

    inc_dirs = [
        comp / "include",
        comp / "src",
        comp / "shim",
        comp / "out/linux",
        sheng / "package",
        common / "kits/Sm8550Platform",
    ]
    inc_flags = [f"-I{d}" for d in inc_dirs]

    uart_c = out / "Sp11GeniUart14.c"
    uart_c.write_text(SP11_GENI_UART14_C)
    probe_cpp = out / "Sp11BluetoothProbe.cpp"
    probe_cpp.write_text(SP11_BT_PROBE_CPP)

    def compile_with_base(base_args, cwd: Path, src: Path, obj: Path):
        cmd = []
        skip = False
        for tok in base_args:
            if skip:
                skip = False
                continue
            if tok in ("-o", "-MF", "-MT", "-MQ"):
                skip = True
                continue
            if tok in ("-MD", "-MMD", "-MP", "-Werror"):
                continue
            if tok.endswith(".cpp") or tok.endswith(".c"):
                continue
            cmd.append(tok)
        cmd += ["-DXNU_TARGET_OS_OSX=1", "-Wno-error", "-Wno-sign-compare", *inc_flags,
                "-c", str(src), "-o", str(obj)]
        subprocess.run(cmd, cwd=cwd, check=True)
        return obj

    # macOS front end: src/qbt_tty.c (/dev/cu.BLTH)
    c_sources = [
        comp / "src/qbt_core.c",
        comp / "src/qbt_linux.c",
        comp / "src/qbt_geni.c",
        comp / "src/qbt_tty.c",
        comp / "out/linux/btqca.c",
        sheng / "package/BluetoothFirmware.c",
        uart_c,
    ]
    objs = [compile_with_base(c_cmd_base, c_cwd, src, out / (src.stem + ".o")) for src in c_sources]
    objs.append(compile_with_base(cpp_cmd_base, cpp_cwd, probe_cpp, out / "Sp11BluetoothProbe.o"))

    archive = out / "libQcaBluetooth.a"
    archive.unlink(missing_ok=True)
    subprocess.run(["ar", "rcs", str(archive), *[str(o) for o in objs]], check=True)
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out / "report.json").write_text(json.dumps({
        "built": True,
        "target": "sp11-hamoa-uart14-wcn7850-bt",
        "hardware_verified": False,
        "archive": str(archive),
        "archive_sha256": sha,
        "object_count": len(objs),
    }, indent=2) + "\n")
    print(f"Built {archive} ({len(objs)} objects, sha256={sha[:16]}...)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
