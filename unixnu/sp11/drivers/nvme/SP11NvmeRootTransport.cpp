/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Samsung NVMe (PCIe6a, 144d:a80b) transport for UniXNU
 * SourceStorage (ShengUfs + NativeRamBlock + VerifiedRoot).
 *
 * Bridges UniXNU's 4096-byte block root/store interface onto our verified
 * 512-byte sector sp11_nvme_core.c engine. Entries #1..#5 (Windows + existing
 * Snapintosh macOS) are unconditionally write-protected; only Entry #6
 * ("userdata") can ever accept writes when `data-persist=2` or `sp11-nvme-rw=1`.
 */
#include "SP11NvmeRootTransport.h"

#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <kern/clock.h>
#include <pexpert/pexpert.h>
#include <string.h>

extern "C" {
#include "sp11_hw_map.h"
#include "sp11_nvme_core.h"
}

#define SP11_RT_LOG "SP11NvmeRoot: "

/* Never allow writes to GPT Entries #1..#5 (EFI, MSR, Windows, WinRE, Snapintosh macOS). */
static const uint32_t kMinWritableGptEntry = 6u;

namespace {

struct Sp11NvmeRootState {
    IOLock *lock = nullptr;
    IOMemoryDescriptor *ecamDesc = nullptr;
    IOMemoryMap *ecamMap = nullptr;
    volatile uint8_t *ecam = nullptr;
    IOMemoryDescriptor *barDesc = nullptr;
    IOMemoryMap *barMap = nullptr;
    volatile uint8_t *bar = nullptr;
    IOBufferMemoryDescriptor *dmaDesc = nullptr;
    struct sp11_nvme_ctrl ctrl;
    bool ready = false;
    uint64_t e6First4k = 0;
    uint64_t e6Last4k = 0;
    uint64_t bootPeLba = 0;
    uint32_t bootNumEnt = 0;
    uint32_t bootEntSz = 0;
    uint32_t bootHdrCrc = 0;
    uint32_t bootEntCrc = 0;
    uint32_t bootNumParts = 0;
};

Sp11NvmeRootState gNvme;

uint32_t ecamRd32(void *ctx, uint32_t off)
{
    auto *s = static_cast<Sp11NvmeRootState *>(ctx);
    if (!s->ecam || off + 4u > SP11_NVME_ECAM_SIZE)
        return 0xFFFFFFFFu;
    return *reinterpret_cast<volatile const uint32_t *>(s->ecam + off);
}

void ecamWr32(void *ctx, uint32_t off, uint32_t val)
{
    auto *s = static_cast<Sp11NvmeRootState *>(ctx);
    if (!s->ecam || off + 4u > SP11_NVME_ECAM_SIZE)
        return;
    *reinterpret_cast<volatile uint32_t *>(s->ecam + off) = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

uint32_t barRd32(void *ctx, uint32_t off)
{
    auto *s = static_cast<Sp11NvmeRootState *>(ctx);
    if (!s->bar || off + 4u > 0x4000u)
        return 0xFFFFFFFFu;
    return *reinterpret_cast<volatile const uint32_t *>(s->bar + off);
}

void barWr32(void *ctx, uint32_t off, uint32_t val)
{
    auto *s = static_cast<Sp11NvmeRootState *>(ctx);
    if (!s->bar || off + 4u > 0x4000u)
        return;
    *reinterpret_cast<volatile uint32_t *>(s->bar + off) = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

void dmaClean(void *ctx, uint64_t off, size_t len)
{
    auto *s = static_cast<Sp11NvmeRootState *>(ctx);
    uintptr_t p = reinterpret_cast<uintptr_t>(s->ctrl.dma_virt) + static_cast<uintptr_t>(off);
    uintptr_t end = p + len;
    for (p &= ~uintptr_t(63); p < end; p += 64u)
        __asm__ volatile("dc cvac, %0" :: "r"(p) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
}

void dmaInval(void *ctx, uint64_t off, size_t len)
{
    auto *s = static_cast<Sp11NvmeRootState *>(ctx);
    uintptr_t p = reinterpret_cast<uintptr_t>(s->ctrl.dma_virt) + static_cast<uintptr_t>(off);
    uintptr_t end = p + len;
    for (p &= ~uintptr_t(63); p < end; p += 64u)
        __asm__ volatile("dc civac, %0" :: "r"(p) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
}

uint32_t readLe32(const uint8_t *p)
{
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

uint64_t nowUs(void *)
{
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns / 1000u;
}

void delayUs(void *, uint32_t us) { IODelay(us); }

}  // namespace

extern "C" bool sp11NvmeRootStart(const char **why)
{
    if (gNvme.ready)
        return true;

    unsigned targetGpt = kMinWritableGptEntry;
    PE_parse_boot_argn("sp11-nvme-gpt", &targetGpt, sizeof(targetGpt));
    if (targetGpt < kMinWritableGptEntry) {
        if (why) *why = "refused protected GPT entry (< 6)";
        return false;
    }

    unsigned dataPersist = 0;
    PE_parse_boot_argn("data-persist", &dataPersist, sizeof(dataPersist));
    unsigned nvmeRw = 0;
    PE_parse_boot_argn("sp11-nvme-rw", &nvmeRw, sizeof(nvmeRw));
    const bool allowRw = (dataPersist == 2u) || (nvmeRw == 1u);

    uint64_t ecamBase = SP11_NVME_ECAM_BASE;
    PE_parse_boot_argn("sp11-nvme-ecam", &ecamBase, sizeof(ecamBase));

    gNvme.lock = IOLockAlloc();
    if (!gNvme.lock) {
        if (why) *why = "IOLockAlloc failed";
        return false;
    }

    gNvme.ecamDesc = IOMemoryDescriptor::withPhysicalAddress(
        static_cast<IOPhysicalAddress>(ecamBase), SP11_NVME_ECAM_SIZE, kIODirectionInOut);
    if (!gNvme.ecamDesc || !(gNvme.ecamMap = gNvme.ecamDesc->map(kIOMapInhibitCache))) {
        if (why) *why = "PCIe6a ECAM map failed";
        return false;
    }
    gNvme.ecam = reinterpret_cast<volatile uint8_t *>(gNvme.ecamMap->getVirtualAddress());

    struct sp11_nvme_ops ops = {};
    ops.ctx = &gNvme;
    ops.ecam_rd32 = ecamRd32;
    ops.ecam_wr32 = ecamWr32;
    ops.bar_rd32 = barRd32;
    ops.bar_wr32 = barWr32;
    ops.dma_clean = dmaClean;
    ops.dma_inval = dmaInval;
    ops.now_us = nowUs;
    ops.delay_us = delayUs;

    struct sp11_nvme_pci_info pci;
    bzero(&pci, sizeof(pci));
    int rc = sp11_nvme_probe_ecam(&ops, true, &pci);
    if (rc != SP11_NVME_OK) {
        if (why) *why = "PCIe6a Samsung NVMe probe failed";
        return false;
    }

    gNvme.barDesc = IOMemoryDescriptor::withPhysicalAddress(
        static_cast<IOPhysicalAddress>(pci.bar0_phys), 0x4000u, kIODirectionInOut);
    if (!gNvme.barDesc || !(gNvme.barMap = gNvme.barDesc->map(kIOMapInhibitCache))) {
        if (why) *why = "NVMe BAR0 map failed";
        return false;
    }
    gNvme.bar = reinterpret_cast<volatile uint8_t *>(gNvme.barMap->getVirtualAddress());

    gNvme.dmaDesc = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
        kernel_task, static_cast<IOOptionBits>(kIODirectionInOut) | kIOMemoryPhysicallyContiguous,
        SP11_NVME_ARENA_BYTES, 0xFFFFFFFFFFFFF000ULL);
    if (!gNvme.dmaDesc) {
        if (why) *why = "NVMe DMA alloc failed";
        return false;
    }
    if (gNvme.dmaDesc->prepare() != kIOReturnSuccess) {
        gNvme.dmaDesc->release();
        gNvme.dmaDesc = nullptr;
        if (why) *why = "NVMe DMA prepare failed";
        return false;
    }
    IOByteCount segLen = 0;
    IOPhysicalAddress dmaPa = gNvme.dmaDesc->getPhysicalSegment(0, &segLen, 0);
    if (!dmaPa || segLen < SP11_NVME_ARENA_BYTES || (dmaPa & 0xFFFu) != 0u) {
        if (why) *why = "NVMe DMA non-contiguous";
        return false;
    }

    bzero(&gNvme.ctrl, sizeof(gNvme.ctrl));
    rc = sp11_nvme_init(&gNvme.ctrl, &ops,
                        static_cast<uint8_t *>(gNvme.dmaDesc->getBytesNoCopy()),
                        static_cast<uint64_t>(dmaPa), SP11_NVME_ARENA_BYTES, &pci);
    if (rc != SP11_NVME_OK) {
        static char errBuf[192];
        snprintf(errBuf, sizeof(errBuf),
                 "NVMe init rc=%d st=%u cap=%llx cc=%x csts=%x rp=%x ep=%x pm=%x/%x bar=%llx dma=%llx",
                 rc, gNvme.ctrl.init_step,
                 static_cast<unsigned long long>(gNvme.ctrl.init_cap),
                 gNvme.ctrl.init_cc, gNvme.ctrl.init_csts,
                 pci.rp_cmd, pci.ep_cmd, pci.rp_pmcsr, pci.ep_pmcsr,
                 static_cast<unsigned long long>(pci.bar0_phys),
                 static_cast<unsigned long long>(dmaPa));
        IOLog(SP11_RT_LOG "%s\n", errBuf);
        if (why) *why = errBuf;
        return false;
    }
    if (gNvme.ctrl.lba_bytes != 512u && gNvme.ctrl.lba_bytes != 4096u) {
        if (why) *why = "unsupported NVMe sector size";
        return false;
    }

    rc = sp11_nvme_parse_gpt(&gNvme.ctrl);
    if (rc != SP11_NVME_OK) {
        if (why) *why = "NVMe GPT verify failed";
        return false;
    }

    rc = sp11_nvme_arm_write_fence(&gNvme.ctrl, targetGpt, true, allowRw);
    if (rc != SP11_NVME_OK) {
        if (why) *why = "GPT Entry #6 fence refused";
        return false;
    }

    const uint64_t sectorsPer4k = 4096u / gNvme.ctrl.lba_bytes;
    if ((gNvme.ctrl.write_first_lba % sectorsPer4k) != 0u ||
        ((gNvme.ctrl.write_last_lba + 1u) % sectorsPer4k) != 0u) {
        if (why) *why = "GPT Entry #6 not 4 KiB aligned";
        return false;
    }

    static uint8_t hdrBuf[4096];
    if (sp11_nvme_read(&gNvme.ctrl, 1u, 1u, hdrBuf) != SP11_NVME_OK) {
        if (why) *why = "GPT header snapshot read failed";
        return false;
    }

    gNvme.e6First4k = gNvme.ctrl.write_first_lba / sectorsPer4k;
    gNvme.e6Last4k = ((gNvme.ctrl.write_last_lba + 1u) / sectorsPer4k) - 1u;
    gNvme.bootPeLba = uint64_t(readLe32(hdrBuf + 72u)) | (uint64_t(readLe32(hdrBuf + 76u)) << 32);
    gNvme.bootNumEnt = readLe32(hdrBuf + 80u);
    gNvme.bootEntSz = readLe32(hdrBuf + 84u);
    gNvme.bootHdrCrc = readLe32(hdrBuf + 16u);
    gNvme.bootEntCrc = readLe32(hdrBuf + 88u);
    gNvme.bootNumParts = gNvme.ctrl.gpt_part_count;
    gNvme.ready = true;

    IOLog(SP11_RT_LOG "online model='%s' lba=%uB Entry #%u 4K=%llu..%llu (%s)\n",
          gNvme.ctrl.model, gNvme.ctrl.lba_bytes, targetGpt,
          static_cast<unsigned long long>(gNvme.e6First4k),
          static_cast<unsigned long long>(gNvme.e6Last4k),
          gNvme.ctrl.allow_write ? "RW-FENCED-E6" : "READ-ONLY");
    return true;
}

extern "C" bool sp11NvmeRootRange(uint64_t *first4k, uint64_t *last4k, const char **why)
{
    if (!gNvme.ready || !first4k || !last4k) {
        if (why) *why = "NVMe root not started";
        return false;
    }
    *first4k = gNvme.e6First4k;
    *last4k = gNvme.e6Last4k;
    return true;
}

extern "C" IOReturn sp11NvmeRootRead4k(uint8_t lun, uint64_t lba4k, uint32_t blocks4k, void *dst)
{
    if (!gNvme.ready || lun != 0u || !dst || blocks4k == 0u)
        return kIOReturnBadArgument;

    const uint64_t sPer4k = 4096u / gNvme.ctrl.lba_bytes;
    const uint32_t max4k = static_cast<uint32_t>(gNvme.ctrl.max_transfer_bytes / 4096u);
    if (max4k == 0u)
        return kIOReturnError;

    uint8_t *out = static_cast<uint8_t *>(dst);
    uint64_t cur4k = lba4k;
    uint32_t left = blocks4k;

    IOLockLock(gNvme.lock);
    int rc = SP11_NVME_OK;
    while (left > 0u) {
        uint32_t n4k = left > max4k ? max4k : left;
        rc = sp11_nvme_read(&gNvme.ctrl, cur4k * sPer4k,
                            static_cast<uint32_t>(n4k * sPer4k), out);
        if (rc != SP11_NVME_OK)
            break;
        out += static_cast<size_t>(n4k) * 4096u;
        cur4k += n4k;
        left -= n4k;
    }
    IOLockUnlock(gNvme.lock);
    return rc == SP11_NVME_OK ? kIOReturnSuccess : kIOReturnIOError;
}

extern "C" IOReturn sp11NvmeRootWrite4k(uint8_t lun, uint64_t lba4k, uint32_t blocks4k,
                                       const void *src, bool fua)
{
    if (!gNvme.ready || lun != 0u || !src || blocks4k == 0u)
        return kIOReturnBadArgument;
    if (!gNvme.ctrl.allow_write || !gNvme.ctrl.fence_armed)
        return kIOReturnNotWritable;
    if (lba4k < gNvme.e6First4k || lba4k > gNvme.e6Last4k ||
        blocks4k - 1u > gNvme.e6Last4k - lba4k)
        return kIOReturnNotWritable;

    const uint64_t sPer4k = 4096u / gNvme.ctrl.lba_bytes;
    const uint32_t max4k = static_cast<uint32_t>(gNvme.ctrl.max_transfer_bytes / 4096u);
    if (max4k == 0u)
        return kIOReturnError;

    const uint8_t *in = static_cast<const uint8_t *>(src);
    uint64_t cur4k = lba4k;
    uint32_t left = blocks4k;

    IOLockLock(gNvme.lock);
    int rc = SP11_NVME_OK;
    while (left > 0u) {
        uint32_t n4k = left > max4k ? max4k : left;
        rc = sp11_nvme_write(&gNvme.ctrl, cur4k * sPer4k,
                             static_cast<uint32_t>(n4k * sPer4k), in);
        if (rc != SP11_NVME_OK)
            break;
        in += static_cast<size_t>(n4k) * 4096u;
        cur4k += n4k;
        left -= n4k;
    }
    if (rc == SP11_NVME_OK && fua)
        rc = sp11_nvme_flush(&gNvme.ctrl);
    IOLockUnlock(gNvme.lock);
    return rc == SP11_NVME_OK ? kIOReturnSuccess : kIOReturnIOError;
}

extern "C" IOReturn sp11NvmeRootSyncCache(void)
{
    if (!gNvme.ready)
        return kIOReturnNotReady;
    IOLockLock(gNvme.lock);
    int rc = sp11_nvme_flush(&gNvme.ctrl);
    IOLockUnlock(gNvme.lock);
    return rc == SP11_NVME_OK ? kIOReturnSuccess : kIOReturnIOError;
}

extern "C" unsigned sp11NvmeRootGptCheck(void)
{
    if (!gNvme.ready)
        return 1u;
    /* Verify Primary GPT header + entry array CRC32s and geometry without mutating ctrl->fence_armed. */
    static uint8_t hdrBuf[4096];
    static uint8_t entBuf[4096];
    IOLockLock(gNvme.lock);
    int rc = sp11_nvme_read(&gNvme.ctrl, 1u, 1u, hdrBuf);
    if (rc != SP11_NVME_OK) {
        IOLockUnlock(gNvme.lock);
        return 2u;
    }
    const uint32_t hsz = readLe32(hdrBuf + 12u);
    const uint32_t hcrc = readLe32(hdrBuf + 16u);
    const uint64_t peLba = uint64_t(readLe32(hdrBuf + 72u)) | (uint64_t(readLe32(hdrBuf + 76u)) << 32);
    const uint32_t nEnt = readLe32(hdrBuf + 80u);
    const uint32_t entSz = readLe32(hdrBuf + 84u);
    const uint32_t ecrc = readLe32(hdrBuf + 88u);
    if (hsz < 92u || hsz > 512u || hcrc != gNvme.bootHdrCrc || ecrc != gNvme.bootEntCrc ||
        peLba != gNvme.bootPeLba || nEnt != gNvme.bootNumEnt || entSz != gNvme.bootEntSz ||
        entSz != 128u || nEnt == 0u || nEnt > 128u) {
        IOLockUnlock(gNvme.lock);
        return 3u;
    }
    hdrBuf[16] = hdrBuf[17] = hdrBuf[18] = hdrBuf[19] = 0u;
    if (sp11_nvme_crc32(hdrBuf, hsz) != hcrc) {
        IOLockUnlock(gNvme.lock);
        return 3u;
    }
    const uint32_t totalBytes = nEnt * entSz;
    const uint32_t secBytes = gNvme.ctrl.lba_bytes;
    uint32_t crcState = 0xFFFFFFFFu;
    uint32_t rem = totalBytes;
    uint64_t curLba = peLba;
    while (rem > 0u) {
        if (sp11_nvme_read(&gNvme.ctrl, curLba, 1u, entBuf) != SP11_NVME_OK) {
            IOLockUnlock(gNvme.lock);
            return 4u;
        }
        uint32_t take = rem < secBytes ? rem : secBytes;
        crcState = sp11_nvme_crc32_update(crcState, entBuf, take);
        rem -= take;
        curLba++;
    }
    IOLockUnlock(gNvme.lock);
    return (~crcState) == ecrc ? 0u : 5u;
}
