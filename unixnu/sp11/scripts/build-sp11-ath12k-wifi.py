#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build SP11 Hamoa X1E80100 WCN7850 Wi-Fi 7 kernel archive (libSp11Wifi.a).

Compiles the external Ath12kWifi module (kept outside this MIT repo),
WifiFirmware.c, WifiNet.cpp (macOS ShengEthernet en0 adapter), and a
Hamoa X1E80100 PCIe4 board probe targeting the Surface Pro 11 WCN7850
(17cb:1107 on PCIe4: PARF 0x01C08000, DBI 0x7C000000, CONFIG 0x7C100000,
BAR0 0x7C400000, DesignWare iMSI GIC_SPI 141, dma-coherent direct DMA).

Opt-in at runtime via boot-arg `wifi=2` (or `wifi=1` read-only probe).
Never touches SM8550 PMIC/RPMh rails or SM8550 PCIe0 PHY tables.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

SP11_WIFI_PROBE_CPP = r'''// SPDX-License-Identifier: MIT
// Surface Pro 11 (Hamoa X1E80100) WCN7850 Wi-Fi 7 board probe for Ath12kWifi.
// Opt-in via boot-arg `wifi=2` (or `wifi=1` for read-only link/BAR qualification).
#include <IOKit/IOLib.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IODeviceTreeSupport.h>
#include <libkern/c++/OSData.h>
#include <kern/thread.h>
#include <kern/cpu_data.h>
#include <kern/clock.h>
#include <pexpert/pexpert.h>
#include <sys/kern_control.h>
#include <sys/kern_control_private.h>
#include <sys/kpi_mbuf.h>
#include <sys/errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <string.h>

#include "nw_abi.h"
#include "nw_control_endpoint.h"
#include "WifiFirmware.h"

extern "C" void native_wifi_logf(int level, const char *fmt, ...);
extern "C" int sheng_wifi_file(const char *name, const uint8_t **data, size_t *size);
extern "C" void sheng_wifi_wake(void);
extern "C" void sheng_wifi_net_start(const uint8_t mac[6]);
extern "C" int armcpu_spi_attach(uint32_t, bool, void (*)(void *), void *, uint32_t *, uint64_t *) __attribute__((weak_import));

extern "C" {
volatile uint32_t native_wifi_stats[29];
volatile uint32_t native_wifi_ep[16];
volatile uint32_t native_wifi_mhi[16];
volatile uint32_t native_wifi_chip[16];
char native_wifi_text[512][112];
volatile uint32_t native_wifi_text_n;
char native_wifi_note[128][112];
volatile uint32_t native_wifi_note_n;
}

extern "C" __attribute__((weak)) int boot_kthread_report(const char *, char *out, unsigned size) {
    if (out && size) out[0] = 0;
    return 0;
}
extern "C" __attribute__((weak)) unsigned boot_cpu_kick(char *out, unsigned size) {
    if (out && size) out[0] = 0;
    return 0;
}

namespace {

// Verified Surface Pro 11 (Hamoa X1E80100) PCIe4 WCN7850 windows (hamoa.dtsi + live SP11):
constexpr uint64_t kParfBase   = 0x01C08000ULL;
constexpr uint64_t kDbiBase    = 0x7C000000ULL;
constexpr uint64_t kCfgBase    = 0x7C100000ULL;
constexpr uint64_t kDefBar0    = 0x7C400000ULL;
constexpr uint64_t kBar0Span   = 0x00200000ULL;  // 2 MiB MHI/window BAR0
constexpr uint32_t kParfLtssm  = 0x1B0u;
constexpr uint32_t kMsiAddrLo  = 0x820u;
constexpr uint32_t kMsiAddrHi  = 0x824u;
constexpr uint32_t kMsiEnable0 = 0x828u;
constexpr uint32_t kMsiMask0   = 0x82Cu;
constexpr uint32_t kMsiStatus0 = 0x830u;
constexpr uint32_t kMsiSpi     = 141u;           // GIC_SPI 141 -> INTID 173 (hamoa.dtsi pcie4 msi0)
constexpr uint32_t kWcn7850Id  = 0x110717CBu;

struct Window { IOMemoryMap *map; volatile uint32_t *va; };
bool mapWindow(Window &w, uint64_t base, uint64_t size) {
    IODeviceMemory *mem = IODeviceMemory::withRange(base, size);
    w.map = mem ? mem->map(kIOMapAnywhere | kIOMapInhibitCache) : nullptr;
    if (mem) mem->release();
    w.va = w.map ? reinterpret_cast<volatile uint32_t *>(w.map->getVirtualAddress()) : nullptr;
    return w.va != nullptr;
}

Window gParf, gDbiWin, gCfgWin, gBarWin;
volatile uint32_t *gDbi = nullptr;
volatile uint32_t *gCfg = nullptr;
uint32_t gPcieCap = 0, gMsiCap = 0;

constexpr unsigned kArenaBlocks = 16384;
struct Arena {
    IOBufferMemoryDescriptor *desc;
    uint8_t *va;
    uint64_t iova;
    size_t bytes;
    struct Block { uint32_t off, size; bool used; } *blocks;
    unsigned count;
    size_t used, peak;
    unsigned failures;
} gArena;

uint64_t pNowNs() { uint64_t ns = 0; absolutetime_to_nanoseconds(mach_absolute_time(), &ns); return ns; }
uint64_t pBootNs() { uint64_t ns = 0; absolutetime_to_nanoseconds(mach_continuous_time(), &ns); return ns; }
uint64_t pNow() { return pNowNs() / 1000000ULL; }
void pSleep(unsigned ms) { IOSleep(ms); }
void pBusyDelayUs(unsigned int us) { IODelay(us); }
void pHalt() { for (;;) IOSleep(1000); }

void pLog(int level, const char *line) {
    static uint64_t first = 0;
    const uint64_t now = pNow();
    if (!first) first = now;
    const uint32_t i = __atomic_fetch_add(const_cast<uint32_t *>(&native_wifi_text_n), 1u, __ATOMIC_RELAXED) % 512u;
    snprintf(native_wifi_text[i], sizeof(native_wifi_text[i]), "%u %d %.100s",
             static_cast<uint32_t>(now - first), level, line);
    if (level <= 6) {
        const uint32_t j = __atomic_fetch_add(const_cast<uint32_t *>(&native_wifi_note_n), 1u, __ATOMIC_RELAXED) % 128u;
        memcpy(native_wifi_note[j], native_wifi_text[i], sizeof(native_wifi_note[j]));
    }
    if (level <= 5) IOLog("SP11Wifi: %s\n", line);
}

bool arenaInit() {
    if (gArena.desc && gArena.blocks) return true;
    // Hamoa pcie4 is dma-coherent direct physical DMA and WCN7850 uses 36-bit DMA
    // (ATH12K_PCI_DMA_MASK = 36). Prefer <4 GiB if free, otherwise allocate in
    // Hamoa's 36-bit high DRAM window (0x8_8000_0000..0xF_FFFF_FFFF).
    const struct { size_t sz; mach_vm_address_t mask; } plans[] = {
        { 32u * 1024u * 1024u, 0x00000000FFFFF000ULL },
        { 32u * 1024u * 1024u, 0x0000000FFFFFF000ULL },
        { 16u * 1024u * 1024u, 0x0000000FFFFFF000ULL },
        {  8u * 1024u * 1024u, 0x0000000FFFFFF000ULL },
    };
    const IOOptionBits opts = static_cast<IOOptionBits>(kIODirectionInOut) |
                              static_cast<IOOptionBits>(kIOMemoryPhysicallyContiguous) |
                              static_cast<IOOptionBits>(kIOMemoryMapperNone);
    for (const auto &pl : plans) {
        IOBufferMemoryDescriptor *d = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
            kernel_task, opts, pl.sz, pl.mask);
        if (!d) continue;
        IOByteCount segLen = 0;
        uint64_t pa = d->getPhysicalSegment(0, &segLen, kIOMemoryMapperNone);
        if (pa && segLen >= pl.sz && d->getBytesNoCopy()) {
            gArena.desc = d;
            gArena.va = static_cast<uint8_t *>(d->getBytesNoCopy());
            gArena.iova = pa;
            gArena.bytes = pl.sz;
            break;
        }
        d->release();
    }
    if (!gArena.desc) return false;
    gArena.blocks = static_cast<Arena::Block *>(IOMallocData(kArenaBlocks * sizeof(Arena::Block)));
    if (!gArena.blocks) return false;
    gArena.blocks[0] = { 4096u, static_cast<uint32_t>(gArena.bytes - 4096u), false };
    gArena.count = 1;
    gArena.used = gArena.peak = 4096u;
    gArena.failures = 0;
    bzero(gArena.va, gArena.bytes);
    native_wifi_logf(5, "wifi: Hamoa PCIe4 coherent DMA arena pa=0x%llx bytes=%zu",
                     static_cast<unsigned long long>(gArena.iova), gArena.bytes);
    return true;
}

void *arenaAlloc(size_t n, uint64_t *bus) {
    n = (n + 63u) & ~(size_t)63u;
    if (n >= 4096u) n = (n + 4095u) & ~(size_t)4095u;
    uint32_t align = 64u;
    if (n >= 4096u) { align = 4096u; while (align < n) align <<= 1; }
    for (unsigned i = 0; i < gArena.count; ++i) {
        Arena::Block &b = gArena.blocks[i];
        if (b.used) continue;
        const uint32_t start = (b.off + align - 1u) & ~(align - 1u);
        const uint32_t pad = start - b.off;
        if (b.size < pad + n) continue;
        const bool tail = b.size > pad + n;
        const unsigned extra = (pad ? 1u : 0u) + (tail ? 1u : 0u);
        if (gArena.count + extra > kArenaBlocks) continue;
        const Arena::Block whole = b;
        memmove(&gArena.blocks[i + extra], &gArena.blocks[i], (gArena.count - i) * sizeof(Arena::Block));
        gArena.count += extra;
        unsigned at = i;
        if (pad) { gArena.blocks[at] = { whole.off, pad, false }; ++at; }
        gArena.blocks[at] = { start, static_cast<uint32_t>(n), true };
        if (tail) gArena.blocks[at + 1] = { start + static_cast<uint32_t>(n), whole.size - pad - static_cast<uint32_t>(n), false };
        uint8_t *p = gArena.va + start;
        gArena.used += n;
        if (gArena.used > gArena.peak) gArena.peak = gArena.used;
        bzero(p, n);
        if (bus) *bus = gArena.iova + start;
        return p;
    }
    ++gArena.failures;
    return nullptr;
}

void arenaFree(void *p) {
    if (!p || static_cast<uint8_t *>(p) < gArena.va || static_cast<uint8_t *>(p) >= gArena.va + gArena.bytes) return;
    const uint32_t off = static_cast<uint32_t>(static_cast<uint8_t *>(p) - gArena.va);
    for (unsigned i = 0; i < gArena.count; ++i) {
        if (gArena.blocks[i].off != off || !gArena.blocks[i].used) continue;
        gArena.used -= gArena.blocks[i].size;
        gArena.blocks[i].used = false;
        if (i + 1 < gArena.count && !gArena.blocks[i + 1].used) {
            gArena.blocks[i].size += gArena.blocks[i + 1].size;
            memmove(&gArena.blocks[i + 1], &gArena.blocks[i + 2], (gArena.count - i - 2) * sizeof(Arena::Block));
            --gArena.count;
        }
        if (i > 0 && !gArena.blocks[i - 1].used) {
            gArena.blocks[i - 1].size += gArena.blocks[i].size;
            memmove(&gArena.blocks[i], &gArena.blocks[i + 1], (gArena.count - i - 1) * sizeof(Arena::Block));
            --gArena.count;
        }
        return;
    }
}

void *hAlloc(size_t n) {
    uint8_t *p = static_cast<uint8_t *>(IOMallocData(n + 16));
    if (!p) return nullptr;
    *reinterpret_cast<size_t *>(p) = n + 16;
    return p + 16;
}
void hFree(void *q) {
    if (!q) return;
    uint8_t *p = static_cast<uint8_t *>(q) - 16;
    IOFreeData(p, *reinterpret_cast<size_t *>(p));
}
void *pDmaAlloc(size_t n, uint64_t *bus) { return arenaAlloc(n, bus); }
void pDmaFree(size_t, void *p, uint64_t) { arenaFree(p); }
uint64_t pDmaMap(void *p, size_t, int) {
    if (static_cast<uint8_t *>(p) < gArena.va || static_cast<uint8_t *>(p) >= gArena.va + gArena.bytes) return 0;
    return gArena.iova + (static_cast<uint8_t *>(p) - gArena.va);
}
void pDmaSync(uint64_t, size_t, int) { __asm__ volatile("dsb sy" ::: "memory"); }

bool boardMac(uint8_t m[6]) {
    IORegistryEntry *chosen = IORegistryEntry::fromPath("/chosen", gIODTPlane);
    OSData *id = chosen ? OSDynamicCast(OSData, chosen->getProperty("unique-chip-id")) : nullptr;
    uint64_t seed = 0x5350313157494649ULL;
    if (id && id->getLength() >= sizeof(seed)) memcpy(&seed, id->getBytesNoCopy(), sizeof(seed));
    OSSafeReleaseNULL(chosen);
    uint64_t h = 0xcbf29ce484222325ULL;
    for (unsigned i = 0; i < 8; ++i) h = (h ^ ((seed >> (8 * i)) & 0xff)) * 0x100000001b3ULL;
    for (unsigned i = 0; i < 6; ++i) m[i] = static_cast<uint8_t>(h >> (8 * i));
    m[0] = static_cast<uint8_t>((m[0] & 0xfe) | 0x02);
    return true;
}

void publishMac() {
    uint8_t m[6];
    if (!boardMac(m)) return;
    if (IORegistryEntry *chosen = IORegistryEntry::fromPath("/chosen", gIODTPlane)) {
        if (!chosen->getProperty("mac-address-wifi0")) chosen->setProperty("mac-address-wifi0", m, sizeof(m));
        chosen->release();
    }
    if (IORegistryEntry *wlan = IORegistryEntry::fromPath("/arm-io/wlan", gIODTPlane)) {
        if (!wlan->getProperty("local-mac-address")) wlan->setProperty("local-mac-address", m, sizeof(m));
        wlan->release();
    }
}

struct FwCache { char name[24]; uint8_t *data; size_t size; bool tried; } gFw[8];
int macFile(const uint8_t **data, size_t *size) {
    static char text[40]; static size_t len;
    if (!len) {
        uint8_t m[6]; boardMac(m);
        len = static_cast<size_t>(snprintf(text, sizeof(text), "address=%02x%02x%02x%02x%02x%02x\n",
                                           m[0], m[1], m[2], m[3], m[4], m[5]));
    }
    *data = reinterpret_cast<const uint8_t *>(text); *size = len;
    return 0;
}

int pFwGet(const char *path, const uint8_t **data, size_t *size) {
    const char *base = path;
    for (const char *c = path; *c; ++c) if (*c == '/') base = c + 1;
    if (!strcmp(base, "wlan_mac.bin")) return macFile(data, size);
    FwCache *slot = nullptr;
    for (auto &f : gFw) { if (f.tried && !strncmp(f.name, base, 24)) { slot = &f; break; } }
    if (!slot) for (auto &f : gFw) if (!f.tried) { slot = &f; strlcpy(f.name, base, sizeof(f.name)); f.tried = true; break; }
    if (!slot) return -1;
    if (!slot->data && slot->size == 0) {
        if (sheng_wifi_firmware_read(base, &slot->data, &slot->size)) return -1;
        native_wifi_logf(5, "wifi: firmware %s (%zu bytes)", base, slot->size);
    }
    if (!slot->data) return -1;
    *data = slot->data; *size = slot->size;
    return 0;
}

void wakePciFnD0(volatile uint32_t *cfg) {
    uint8_t cap = static_cast<uint8_t>(cfg[0x34 / 4] & 0xffu);
    for (unsigned g = 0; cap >= 0x40u && g < 48u; ++g) {
        uint32_t w = cfg[cap / 4];
        if ((w & 0xffu) == 0x01u) {  // PCI Power Management Capability
            uint32_t pmcsr = cfg[(cap + 4u) / 4];
            if ((pmcsr & 3u) != 0u) {
                cfg[(cap + 4u) / 4] = pmcsr & ~3u;
                __asm__ volatile("dsb sy" ::: "memory");
                IOSleep(10);
            }
            break;
        }
        cap = static_cast<uint8_t>((w >> 8) & 0xffu);
    }
}

bool findCaps() {
    gPcieCap = gMsiCap = 0;
    uint8_t cap = static_cast<uint8_t>(gCfg[0x34 / 4] & 0xffu);
    for (unsigned g = 0; cap >= 0x40u && g < 48u; ++g) {
        const uint32_t w = gCfg[cap / 4];
        if ((w & 0xffu) == 0x10u) gPcieCap = cap;
        if ((w & 0xffu) == 0x05u) gMsiCap = cap;
        cap = static_cast<uint8_t>((w >> 8) & 0xffu);
    }
    return gPcieCap != 0 && gMsiCap != 0;
}

int pCfgRead(int off, int size, uint32_t *v) {
    uint32_t o = static_cast<uint32_t>(off);
    if (o & 0x80000000u) o = gPcieCap + (o & 0x7fffffffu);
    const uint32_t w = gCfg[(o & ~3u) / 4];
    *v = size == 4 ? w : size == 2 ? ((w >> ((o & 2) * 8)) & 0xffffu) : ((w >> ((o & 3) * 8)) & 0xffu);
    return 0;
}
int pCfgWrite(int off, int size, uint32_t v) {
    uint32_t o = static_cast<uint32_t>(off);
    if (o & 0x80000000u) o = gPcieCap + (o & 0x7fffffffu);
    if (size == 4) { gCfg[o / 4] = v; __asm__ volatile("dsb sy" ::: "memory"); return 0; }
    const unsigned shift = (size == 2 ? (o & 2) : (o & 3)) * 8;
    const uint32_t mask = (size == 2 ? 0xffffu : 0xffu) << shift;
    gCfg[(o & ~3u) / 4] = (gCfg[(o & ~3u) / 4] & ~mask) | ((v << shift) & mask);
    __asm__ volatile("dsb sy" ::: "memory");
    return 0;
}
int pMsiTarget(uint32_t *lo, uint32_t *hi, uint32_t *data) {
    *lo = static_cast<uint32_t>(gArena.iova);
    *hi = static_cast<uint32_t>(gArena.iova >> 32);
    *data = 0;
    return 0;
}

volatile uint32_t gMsiPending = 0, gMsiWake = 0, gMsiCount = 0;
bool gMsiAttached = false;

void pPoll() {
    nw_wifi_irq_mode(gMsiAttached);
    const uint32_t pending = __atomic_exchange_n(&gMsiPending, 0u, __ATOMIC_ACQ_REL);
    if (pending) nw_wifi_irq_pending(pending);
    nw_wifi_poll();
}

void msiIrq(void *) {
    const uint32_t status = gDbi[kMsiStatus0 / 4];
    if (status) { gDbi[kMsiStatus0 / 4] = status; __asm__ volatile("dsb sy" ::: "memory"); }
    gMsiCount = gMsiCount + 1;
    __atomic_fetch_or(&gMsiPending, status, __ATOMIC_RELEASE);
    static uint32_t empty = 0;
    empty = status ? 0 : empty + 1;
    if (empty > 100000u) { gDbi[kMsiEnable0 / 4] = 0; gMsiAttached = false; }
    __atomic_store_n(&gMsiWake, 1u, __ATOMIC_RELEASE);
    thread_wakeup(event_t(&gMsiWake));
}

int msiAttach() {
    if (!armcpu_spi_attach || !gDbi) return -78;
    gDbi[kMsiAddrLo / 4] = static_cast<uint32_t>(gArena.iova);
    gDbi[kMsiAddrHi / 4] = static_cast<uint32_t>(gArena.iova >> 32);
    gDbi[kMsiMask0 / 4] = 0;
    gDbi[kMsiEnable0 / 4] = 0xffffffffu;
    __asm__ volatile("dsb sy" ::: "memory");
    const int rc = armcpu_spi_attach(32u + kMsiSpi, false, msiIrq, nullptr, nullptr, nullptr);
    gMsiAttached = (rc == 0);
    return rc;
}

void msiWait(unsigned ms) {
    if (__atomic_exchange_n(&gMsiWake, 0u, __ATOMIC_ACQ_REL)) return;
    assert_wait_timeout(event_t(&gMsiWake), THREAD_UNINT, ms, NSEC_PER_MSEC);
    if (__atomic_exchange_n(&gMsiWake, 0u, __ATOMIC_ACQ_REL)) { clear_wait(current_thread(), THREAD_AWAKENED); return; }
    thread_block(THREAD_CONTINUE_NULL);
    __atomic_store_n(&gMsiWake, 0u, __ATOMIC_RELEASE);
}

struct ControlClient { uint64_t session; uint32_t unit; };
kern_ctl_ref gControlRef = nullptr;
IOLock *gControlLock = nullptr;
ControlClient *gControlClient = nullptr;

errno_t controlError(int s) {
    switch (s) {
        case NW_CONTROL_OK: return 0; case NW_CONTROL_INVALID: return EINVAL;
        case NW_CONTROL_BUSY: return EWOULDBLOCK; case NW_CONTROL_NOT_READY: return ENXIO;
        case NW_CONTROL_AUTH_FAILED: return EACCES; case NW_CONTROL_TIMED_OUT: return ETIMEDOUT;
        case NW_CONTROL_UNSUPPORTED: return EOPNOTSUPP; case NW_CONTROL_NO_MEMORY: return ENOBUFS;
        case NW_CONTROL_NOT_FOUND: return ENOENT; case NW_CONTROL_STALE: return ESTALE;
        default: return EIO;
    }
}
errno_t controlConnect(kern_ctl_ref, sockaddr_ctl *addr, void **info) {
    auto *owner = static_cast<ControlClient *>(IOMalloc(sizeof(ControlClient)));
    if (!owner) return ENOMEM;
    int s = nw_wifi_control_attach(&owner->session);
    if (s) { IOFree(owner, sizeof(*owner)); return controlError(s); }
    owner->unit = addr->sc_unit;
    IOLockLock(gControlLock); gControlClient = owner; IOLockUnlock(gControlLock);
    *info = owner;
    return 0;
}
errno_t controlDisconnect(kern_ctl_ref, uint32_t, void *info) {
    if (!info) return 0;
    auto *owner = static_cast<ControlClient *>(info);
    nw_wifi_control_detach(owner->session);
    IOLockLock(gControlLock); if (gControlClient == owner) gControlClient = nullptr; IOLockUnlock(gControlLock);
    IOFree(owner, sizeof(*owner));
    return 0;
}
int controlReadMbuf(void *src, void *dst, size_t len) { return mbuf_copydata(static_cast<mbuf_t>(src), 0, len, dst); }
errno_t controlReceive(kern_ctl_ref, uint32_t, void *info, mbuf_t pkt, int) {
    auto *owner = static_cast<ControlClient *>(info);
    int s = nw_wifi_control_receive(owner->session, mbuf_pkthdr_len(pkt), controlReadMbuf, pkt);
    mbuf_freem(pkt);
    return controlError(s);
}
void controlReceived(kern_ctl_ref, uint32_t, void *info, int) {
    nw_wifi_control_writable(static_cast<ControlClient *>(info)->session);
}
errno_t controlGetOption(kern_ctl_ref, uint32_t, void *info, int opt, void *bytes, size_t *len) {
    if (opt != NW_CONTROL_GET_SESSION) return ENOPROTOOPT;
    if (!len) return EINVAL;
    if (!bytes || *len < sizeof(uint64_t)) { *len = sizeof(uint64_t); return EMSGSIZE; }
    const uint64_t s = static_cast<ControlClient *>(info)->session;
    memcpy(bytes, &s, sizeof(s)); *len = sizeof(s);
    return 0;
}
int controlSend(void *, uint64_t session, const void *bytes, size_t len) {
    IOLockLock(gControlLock);
    const bool active = gControlClient && gControlClient->session == session;
    const uint32_t unit = active ? gControlClient->unit : 0;
    IOLockUnlock(gControlLock);
    if (!active) return NW_CONTROL_SEND_CLOSED;
    errno_t r = ctl_enqueuedata(gControlRef, unit, const_cast<void *>(bytes), len, CTL_DATA_EOR);
    return !r ? NW_CONTROL_SEND_OK : (r == ENOBUFS || r == EWOULDBLOCK) ? NW_CONTROL_SEND_AGAIN : NW_CONTROL_SEND_CLOSED;
}
void controlWake(void *) { sheng_wifi_wake(); }

int controlStart() {
    if (gControlRef) return 0;
    gControlLock = IOLockAlloc();
    if (!gControlLock) return ENOMEM;
    kern_ctl_reg reg{};
    snprintf(reg.ctl_name, sizeof(reg.ctl_name), "%s", NW_CONTROL_NAME);
    reg.ctl_flags = CTL_FLAG_PRIVILEGED | CTL_FLAG_REG_EXTENDED;
    reg.ctl_sendsize = 256 * 1024;
    reg.ctl_recvsize = 512 * 1024;
    reg.ctl_connect = controlConnect;
    reg.ctl_disconnect = controlDisconnect;
    reg.ctl_send = controlReceive;
    reg.ctl_getopt = controlGetOption;
    reg.ctl_rcvd = controlReceived;
    errno_t r = ctl_register(&reg, &gControlRef);
    if (r) return r;
    const nw_control_transport tr{ nullptr, controlSend, controlWake };
    int s = nw_wifi_control_transport_set(&tr);
    if (s) { ctl_deregister(gControlRef); gControlRef = nullptr; return controlError(s); }
    return 0;
}

void wifiWorker(void *, wait_result_t) {
    thread_set_thread_name(current_thread(), "sp11-wifi");
    unsigned mode = 0;
    PE_parse_boot_argn("wifi", &mode, sizeof(mode));

    publishMac();
    if (!mapWindow(gParf, kParfBase, 0x3000u) ||
        !mapWindow(gDbiWin, kDbiBase, 0x1000u) ||
        !mapWindow(gCfgWin, kCfgBase, 0x1000u)) {
        native_wifi_stats[0] = static_cast<uint32_t>(-1);
        pLog(3, "failed to map Hamoa PCIe4 PARF/DBI/CONFIG windows");
        return;
    }
    gDbi = gDbiWin.va;
    gCfg = gCfgWin.va;
    native_wifi_stats[6] = gParf.va[kParfLtssm / 4];
    native_wifi_stats[7] = gDbi[0];
    if ((native_wifi_stats[6] & 0x3Fu) != 0x11u) {
        native_wifi_stats[0] = static_cast<uint32_t>(-16);
        native_wifi_logf(3, "PCIe4 link not in L0 (LTSSM=0x%08x)", native_wifi_stats[6]);
        return;
    }

    wakePciFnD0(gDbi);
    gDbi[1] = (gDbi[1] & 0xffffu) | 0x0006u;
    __asm__ volatile("dsb sy" ::: "memory");
    wakePciFnD0(gCfg);

    uint32_t epId = gCfg[0];
    native_wifi_stats[15] = epId;
    if (epId != kWcn7850Id) {
        native_wifi_stats[0] = static_cast<uint32_t>(-17);
        native_wifi_logf(3, "unexpected PCIe4 endpoint ID 0x%08x (want 0x%08x)", epId, kWcn7850Id);
        return;
    }

    uint32_t barLo = gCfg[0x10 / 4];
    uint32_t barHi = ((barLo & 0x6u) == 0x4u) ? gCfg[0x14 / 4] : 0u;
    uint64_t bar0 = (static_cast<uint64_t>(barHi) << 32) | static_cast<uint64_t>(barLo & ~0xFu);
    if (!bar0) {
        bar0 = kDefBar0;
        gCfg[0x10 / 4] = static_cast<uint32_t>(bar0);
        if ((barLo & 0x6u) == 0x4u) gCfg[0x14 / 4] = 0;
    }
    gCfg[1] = (gCfg[1] & 0xffffu) | 0x0006u;
    __asm__ volatile("dsb sy" ::: "memory");
    native_wifi_ep[2] = static_cast<uint32_t>(bar0);
    native_wifi_ep[3] = gCfg[1];
    native_wifi_stats[0] = 17u;

    if (mode < 2u) {
        native_wifi_logf(5, "WCN7850 read-only probe passed (id=%08x bar0=0x%llx)", epId, static_cast<unsigned long long>(bar0));
        return;
    }
    if (!mapWindow(gBarWin, bar0, kBar0Span)) {
        native_wifi_mhi[0] = static_cast<uint32_t>(-10);
        return;
    }
    if (!arenaInit()) {
        native_wifi_mhi[0] = static_cast<uint32_t>(-11);
        pLog(3, "failed to allocate contiguous DMA arena");
        return;
    }
    if (!findCaps()) {
        native_wifi_mhi[0] = static_cast<uint32_t>(-12);
        return;
    }

    // Wait for NGPUADD2 Data overlay so firmware/ath12k/WCN7850/hw2.0/amss.bin is available.
    const uint8_t *probeImg = nullptr; size_t probeSz = 0;
    bool fwReady = false;
    for (unsigned i = 0; i < 240u; ++i) {
        if (!pFwGet("amss.bin", &probeImg, &probeSz) && probeSz > 0) { fwReady = true; break; }
        IOSleep(500);
    }
    if (!fwReady) {
        native_wifi_mhi[0] = static_cast<uint32_t>(-2);
        native_wifi_logf(3, "WCN7850 firmware unavailable at %s", SHENG_WIFI_FIRMWARE_ROOT);
        return;
    }

    static const struct lx_platform plat = {
        pNow, pSleep, pPoll, pLog, pHalt, hAlloc, hFree,
        pDmaAlloc, pDmaFree, pDmaMap, pDmaSync, pFwGet,
        pNowNs, pBootNs, pBusyDelayUs, _disable_preemption, _enable_preemption
    };
    nw_wifi_set_platform(&plat);
    static struct nw_board board{};
    board.bar = const_cast<uint32_t *>(gBarWin.va);
    board.bar_len = kBar0Span;
    board.device_id = static_cast<uint16_t>(epId >> 16);
    board.msi_cap = static_cast<uint16_t>(gMsiCap);
    board.irq_base = 1000;
    board.cfg_read = pCfgRead;
    board.cfg_write = pCfgWrite;
    board.msi_target = pMsiTarget;
    board.map_phys = nullptr;
    PE_parse_boot_argn("log-wifi", &board.diagnostics, sizeof(board.diagnostics));

    (void)controlStart();
    native_wifi_mhi[0] = 20u;
    const int r = nw_wifi_start(&plat, &board);
    native_wifi_mhi[0] = r ? (0x80000000u | static_cast<uint32_t>(-r & 0xffff)) : 21u;
    if (r) {
        native_wifi_logf(3, "nw_wifi_start failed rc=%d", r);
        return;
    }

    const int msiRc = msiAttach();
    nw_wifi_irq_mode(gMsiAttached);
    native_wifi_logf(5, "WCN7850 started (MSI SPI %u rc=%d)", kMsiSpi, msiRc);

    bool netDone = false;
    uint64_t sliceStarted = pNowNs();
    for (uint64_t n = 0;; ++n) {
        const int busy = nw_wifi_step();
        if (!netDone && nw_wifi_stats.stage >= 4) {
            netDone = true;
            struct nw_wifi_status st{};
            nw_wifi_status_get(&st);
            sheng_wifi_net_start(st.mac);
            native_wifi_logf(5, "WCN7850 attached to en0 (%02x:%02x:%02x:%02x:%02x:%02x)",
                             st.mac[0], st.mac[1], st.mac[2], st.mac[3], st.mac[4], st.mac[5]);
        }
        if (!busy) {
            if (gMsiAttached) {
                const unsigned wait = nw_wifi_wait_ms(1000);
                if (wait) msiWait(wait);
            } else {
                IOSleep(1);
            }
            sliceStarted = pNowNs();
        } else if (pNowNs() - sliceStarted >= 2000000ULL) {
            thread_yield_to_preemption();
            sliceStarted = pNowNs();
        }
        if ((n & 63u) == 0u) {
            native_wifi_mhi[1] = nw_wifi_stats.stage | (nw_wifi_stats.scans << 8) | (nw_wifi_stats.bss_seen << 16);
        }
    }
}

}  // namespace

extern "C" void native_wifi_logf(int level, const char *fmt, ...) {
    char line[160];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof(line), fmt, ap);
    va_end(ap);
    pLog(level, line);
}
extern "C" int sheng_wifi_file(const char *name, const uint8_t **data, size_t *size) {
    return pFwGet(name, data, size);
}
extern "C" void sheng_wifi_wake(void) {
    __atomic_store_n(&gMsiWake, 1u, __ATOMIC_RELEASE);
    thread_wakeup(event_t(&gMsiWake));
}
extern "C" void sheng_wifi_probe(void) {
    unsigned mode = 0;
    if (!PE_parse_boot_argn("wifi", &mode, sizeof(mode)) || mode == 0u) return;
    static volatile uint32_t started = 0;
    uint32_t expect = 0;
    if (!__atomic_compare_exchange_n(&started, &expect, 1u, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) return;
    // Reserve contiguous 36-bit DMA arena early before launchd fragments physical RAM.
    if (mode >= 2u) (void)arenaInit();
    thread_t t = nullptr;
    if (kernel_thread_start(wifiWorker, nullptr, &t) == KERN_SUCCESS) thread_deallocate(t);
}
'''


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tree", type=Path, required=True, help="Active UniXNU build tree (containing build/xnu/...)")
    ap.add_argument("--sheng-ref", type=Path, required=True, help="Pinned UniXNU-sheng reference dir")
    ap.add_argument("--out", type=Path, required=True, help="Output directory for libSp11Wifi.a")
    args = ap.parse_args()

    tree = args.tree.resolve()
    sheng = args.sheng_ref.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    # 1. Build upstream Ath12kWifi objects (_nwk-prefixed) for arm64e macOS 27.
    ath_out = out / "ath12k"
    env = dict(os.environ)
    env["UNIXNU_XNU_TARGET"] = "macosx"
    env["UNIXNU_XNU_ARCH"] = "arm64e"
    env["UNIXNU_IOS_VERSION"] = "27.0"
    unixnu_scripts = str(tree / "scripts")
    if not (tree / "scripts/kernel_target.py").is_file():
        unixnu_scripts = str(sheng.parent / "UniXNU/scripts")
    env["PYTHONPATH"] = unixnu_scripts + (":" + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    res = subprocess.run(
        [sys.executable, str(sheng / "scripts/build-ath12k-wifi.py"),
         str(sheng / "drivers/Ath12kWifi"), str(ath_out)],
        check=True, text=True, capture_output=True, env=env,
    )
    objs = [Path(line.split(" ", 1)[1].strip()) for line in res.stdout.splitlines() if line.startswith("OBJ ")]
    if not objs:
        raise SystemExit("build-ath12k-wifi.py produced no objects")

    # 2. Reuse exact XNU C / C++ compiler command flags from the active tree.
    bsd_json = tree / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT/kern_exec.o.json"
    iokit_json = tree / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOService.cpo.json"
    c_entry = json.loads("[" + bsd_json.read_text().strip().rstrip(",") + "]")[0]
    c_cwd = Path(c_entry["directory"])
    c_cmd_base = list(c_entry["arguments"])
    cpp_entry = json.loads("[" + iokit_json.read_text().strip().rstrip(",") + "]")[0]
    cpp_cwd = Path(cpp_entry["directory"])
    cpp_cmd_base = list(cpp_entry["arguments"])

    inc_dirs = [
        sheng / "package",
        sheng / "drivers/Ath12kWifi/include",
    ]
    inc_flags = [f"-I{d}" for d in inc_dirs]

    def compile_with_base(base_args, cwd: Path, src: Path, obj: Path, extra_flags=()):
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
        cmd += ["-DXNU_TARGET_OS_OSX=1", "-Wno-error", "-Wno-sign-compare", *inc_flags, *extra_flags,
                "-c", str(src), "-o", str(obj)]
        subprocess.run(cmd, cwd=cwd, check=True)
        return obj

    # Compile WifiFirmware.c
    objs.append(compile_with_base(c_cmd_base, c_cwd, sheng / "package/WifiFirmware.c", out / "WifiFirmware.o"))

    # Compile WifiNet.cpp (macOS SHENG_WIFI_ETHERNET=1 -> en0 ShengEthernet)
    objs.append(compile_with_base(cpp_cmd_base, cpp_cwd, sheng / "package/WifiNet.cpp", out / "WifiNet.o"))

    # Emit & compile Hamoa X1E80100 Sp11WifiProbe.cpp
    probe_src = out / "Sp11WifiProbe.cpp"
    probe_src.write_text(SP11_WIFI_PROBE_CPP)
    objs.append(compile_with_base(cpp_cmd_base, cpp_cwd, probe_src, out / "Sp11WifiProbe.o"))

    # Archive into libSp11Wifi.a
    archive = out / "libSp11Wifi.a"
    archive.unlink(missing_ok=True)
    subprocess.run(["ar", "rcs", str(archive), *[str(o) for o in objs]], check=True)
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out / "report.json").write_text(json.dumps({
        "built": True,
        "target": "sp11-hamoa-pcie4-wcn7850",
        "hardware_verified": False,
        "archive": str(archive),
        "archive_sha256": sha,
        "object_count": len(objs),
    }, indent=2) + "\n")
    print(f"Built {archive} ({len(objs)} objects, sha256={sha[:16]}...)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
