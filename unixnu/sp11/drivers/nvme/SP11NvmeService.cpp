/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa PCIe6a, seg 6) static XNU kernel archive NVMe service.
 *
 * Opt-in only: stays completely dormant unless boot-arg `sp11-nvme=1` is passed.
 * Read-only by default: writes remain refused unless `sp11-nvme-rw=1` is ALSO
 * passed AND the CRC32-verified GPT parser confirms a disjoint APFS partition
 * on GPT Entry >= 5 (protecting Windows/EFI partitions 1..4).
 */
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <kern/clock.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sp11_hw_map.h"
#include "sp11_nvme_core.h"
#include "sp11_nvme_transport.h"
}

#define NVME_LOG "SP11Nvme: "

namespace {

static inline void dc_civac_range(const void *va, size_t len)
{
    uintptr_t start = reinterpret_cast<uintptr_t>(va) & ~(uintptr_t)63u;
    uintptr_t end = reinterpret_cast<uintptr_t>(va) + len;
    for (uintptr_t line = start; line < end; line += 64u)
        __asm__ volatile("dc civac, %0" :: "r"(line) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
}

static uint64_t monotonic_us()
{
    uint64_t abs_time = 0, ns = 0;
    clock_get_uptime(&abs_time);
    absolutetime_to_nanoseconds(abs_time, &ns);
    return ns / 1000u;
}

}  // namespace

class SP11NvmeController : public IOService {
    OSDeclareDefaultStructors(SP11NvmeController)

public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;

    bool isReady() const { return fCtrl.initialized && !fCtrl.dead; }
    int readBlocks(uint64_t lba, uint32_t count, void *dst);
    int writeBlocks(uint64_t lba, uint32_t count, const void *src);
    int flush();
    uint32_t lbaBytes() const { return fCtrl.lba_bytes; }
    uint64_t totalLbas() const { return fCtrl.total_lbas; }
    uint64_t apfsFirstLba() const { return fCtrl.write_first_lba; }
    uint64_t apfsLastLba() const { return fCtrl.write_last_lba; }

private:
    static uint32_t ecamRd32(void *ctx, uint32_t off);
    static void ecamWr32(void *ctx, uint32_t off, uint32_t val);
    static uint32_t barRd32(void *ctx, uint32_t off);
    static void barWr32(void *ctx, uint32_t off, uint32_t val);
    static void dmaClean(void *ctx, uint64_t off, size_t len);
    static void dmaInval(void *ctx, uint64_t off, size_t len);
    static uint64_t nowUs(void *ctx);
    static void delayUs(void *ctx, uint32_t us);

    IOLock *fLock = nullptr;
    IOMemoryDescriptor *fEcamDesc = nullptr;
    IOMemoryMap *fEcamMap = nullptr;
    volatile uint8_t *fEcam = nullptr;

    IOMemoryDescriptor *fBarDesc = nullptr;
    IOMemoryMap *fBarMap = nullptr;
    volatile uint8_t *fBar = nullptr;

    IOBufferMemoryDescriptor *fDmaDesc = nullptr;
    struct sp11_nvme_ctrl fCtrl;
};

OSDefineMetaClassAndStructors(SP11NvmeController, IOService)

static SP11NvmeController *gSp11Nvme = nullptr;

uint32_t SP11NvmeController::ecamRd32(void *ctx, uint32_t off)
{
    auto *self = static_cast<SP11NvmeController *>(ctx);
    if (!self->fEcam || off + 4u > SP11_NVME_ECAM_SIZE)
        return 0xFFFFFFFFu;
    return *reinterpret_cast<volatile const uint32_t *>(self->fEcam + off);
}

void SP11NvmeController::ecamWr32(void *ctx, uint32_t off, uint32_t val)
{
    auto *self = static_cast<SP11NvmeController *>(ctx);
    if (!self->fEcam || off + 4u > SP11_NVME_ECAM_SIZE)
        return;
    *reinterpret_cast<volatile uint32_t *>(self->fEcam + off) = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

uint32_t SP11NvmeController::barRd32(void *ctx, uint32_t off)
{
    auto *self = static_cast<SP11NvmeController *>(ctx);
    if (!self->fBar || off + 4u > 0x4000u)
        return 0xFFFFFFFFu;
    return *reinterpret_cast<volatile const uint32_t *>(self->fBar + off);
}

void SP11NvmeController::barWr32(void *ctx, uint32_t off, uint32_t val)
{
    auto *self = static_cast<SP11NvmeController *>(ctx);
    if (!self->fBar || off + 4u > 0x4000u)
        return;
    *reinterpret_cast<volatile uint32_t *>(self->fBar + off) = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

void SP11NvmeController::dmaClean(void *ctx, uint64_t off, size_t len)
{
    auto *self = static_cast<SP11NvmeController *>(ctx);
    dc_civac_range(self->fCtrl.dma_virt + off, len);
}

void SP11NvmeController::dmaInval(void *ctx, uint64_t off, size_t len)
{
    auto *self = static_cast<SP11NvmeController *>(ctx);
    dc_civac_range(self->fCtrl.dma_virt + off, len);
}

uint64_t SP11NvmeController::nowUs(void *ctx)
{
    (void)ctx;
    return monotonic_us();
}

void SP11NvmeController::delayUs(void *ctx, uint32_t us)
{
    (void)ctx;
    IODelay(us);
}

bool SP11NvmeController::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;

    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-nvme", &enabled, sizeof(enabled)) || enabled != 1u)
        return false;

    unsigned allow_rw = 0;
    PE_parse_boot_argn("sp11-nvme-rw", &allow_rw, sizeof(allow_rw));
    unsigned target_gpt = SP11_NVME_MACOS_GPT_ENTRY;
    PE_parse_boot_argn("sp11-nvme-gpt", &target_gpt, sizeof(target_gpt));
    unsigned any_id = 0;
    PE_parse_boot_argn("sp11-nvme-any-id", &any_id, sizeof(any_id));
    uint64_t ecam_base = SP11_NVME_ECAM_BASE;
    PE_parse_boot_argn("sp11-nvme-ecam", &ecam_base, sizeof(ecam_base));

    fLock = IOLockAlloc();
    if (!fLock)
        return false;

    fEcamDesc = IOMemoryDescriptor::withPhysicalAddress(
        (IOPhysicalAddress)ecam_base, SP11_NVME_ECAM_SIZE, kIODirectionInOut);
    if (!fEcamDesc)
        return false;
    fEcamMap = fEcamDesc->map(kIOMapInhibitCache);
    if (!fEcamMap)
        return false;
    fEcam = reinterpret_cast<volatile uint8_t *>(fEcamMap->getVirtualAddress());

    struct sp11_nvme_ops ops = {};
    ops.ctx = this;
    ops.ecam_rd32 = ecamRd32;
    ops.ecam_wr32 = ecamWr32;
    ops.bar_rd32 = barRd32;
    ops.bar_wr32 = barWr32;
    ops.dma_clean = dmaClean;
    ops.dma_inval = dmaInval;
    ops.now_us = nowUs;
    ops.delay_us = delayUs;

    struct sp11_nvme_pci_info pci = {};
    int rc = sp11_nvme_probe_ecam(&ops, any_id == 0u, &pci);
    if (rc != SP11_NVME_OK) {
        IOLog(NVME_LOG "PCIe6a ECAM probe failed rc=%d (rp=%04x:%04x ep=%04x:%04x cls=%06x)\n",
              rc, pci.rp_vid, pci.rp_did, pci.ep_vid, pci.ep_did, pci.ep_class);
        return false;
    }

    fBarDesc = IOMemoryDescriptor::withPhysicalAddress(
        (IOPhysicalAddress)pci.bar0_phys, 0x4000u, kIODirectionInOut);
    if (!fBarDesc)
        return false;
    fBarMap = fBarDesc->map(kIOMapInhibitCache);
    if (!fBarMap)
        return false;
    fBar = reinterpret_cast<volatile uint8_t *>(fBarMap->getVirtualAddress());

    /* Allocate 4 KiB-aligned physically contiguous DMA arena (256 KiB). */
    fDmaDesc = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(
        kernel_task, (IOOptionBits)kIODirectionInOut | (IOOptionBits)kIOMemoryPhysicallyContiguous,
        SP11_NVME_ARENA_BYTES, 0xFFFFFFFFFFFFF000ULL);
    if (!fDmaDesc || fDmaDesc->prepare() != kIOReturnSuccess) {
        IOLog(NVME_LOG "failed to allocate 256 KiB contiguous DMA arena\n");
        return false;
    }
    IOByteCount seg_len = 0;
    IOPhysicalAddress dma_pa = fDmaDesc->getPhysicalSegment(0, &seg_len, kIOMemoryMapperNone);
    if (!dma_pa || seg_len < SP11_NVME_ARENA_BYTES) {
        IOLog(NVME_LOG "DMA arena not physically contiguous (seg_len=%llu)\n",
              static_cast<unsigned long long>(seg_len));
        return false;
    }

    rc = sp11_nvme_init(&fCtrl, &ops, static_cast<uint8_t *>(fDmaDesc->getBytesNoCopy()),
                        static_cast<uint64_t>(dma_pa), SP11_NVME_ARENA_BYTES, &pci);
    if (rc != SP11_NVME_OK) {
        IOLog(NVME_LOG "controller init failed rc=%d status=0x%04x\n", rc, fCtrl.last_status);
        return false;
    }

    IOLog(NVME_LOG "online model='%s' lba=%uB total_lbas=%llu max_xfer=%uB bar0=0x%llx\n",
          fCtrl.model, fCtrl.lba_bytes, static_cast<unsigned long long>(fCtrl.total_lbas),
          fCtrl.max_transfer_bytes, static_cast<unsigned long long>(pci.bar0_phys));

    rc = sp11_nvme_parse_gpt(&fCtrl);
    if (rc == SP11_NVME_OK) {
        IOLog(NVME_LOG "GPT verified: %u partitions (usable %llu..%llu)\n",
              fCtrl.gpt_part_count,
              static_cast<unsigned long long>(fCtrl.gpt_first_usable),
              static_cast<unsigned long long>(fCtrl.gpt_last_usable));
        int frc = sp11_nvme_arm_write_fence(&fCtrl, target_gpt, true, allow_rw == 1u);
        if (frc == SP11_NVME_OK) {
            IOLog(NVME_LOG "GPT Entry #%u APFS window %llu..%llu (%s)\n",
                  fCtrl.write_gpt_entry,
                  static_cast<unsigned long long>(fCtrl.write_first_lba),
                  static_cast<unsigned long long>(fCtrl.write_last_lba),
                  fCtrl.allow_write ? "FENCED-RW" : "READ-ONLY");
            /* Probe APFS NXSB superblock (first 4 KiB of Entry #5) using DMA scratch page. */
            uint32_t lbas_per_4k = 4096u / fCtrl.lba_bytes;
            uint8_t *nx_sec = static_cast<uint8_t *>(fDmaDesc->getBytesNoCopy()) + SP11_NVME_OFF_IDENT;
            if (lbas_per_4k >= 1u && sp11_nvme_read(&fCtrl, fCtrl.write_first_lba, lbas_per_4k, nx_sec) == SP11_NVME_OK) {
                struct sp11_apfs_nx_info nx = {};
                if (sp11_apfs_parse_nxsb(nx_sec, &nx)) {
                    IOLog(NVME_LOG "APFS NXSB container verified (block_size=%u blocks=%llu)\n",
                          nx.block_size, static_cast<unsigned long long>(nx.block_count));
                }
            }
        } else {
            IOLog(NVME_LOG "GPT Entry #%u fence not armed (rc=%d); staying READ-ONLY\n",
                  target_gpt, frc);
        }
    } else {
        IOLog(NVME_LOG "GPT parse refused (rc=%d); staying READ-ONLY\n", rc);
    }

    gSp11Nvme = this;
    registerService();
    return true;
}

int SP11NvmeController::readBlocks(uint64_t lba, uint32_t count, void *dst)
{
    IOLockLock(fLock);
    int rc = sp11_nvme_read(&fCtrl, lba, count, dst);
    IOLockUnlock(fLock);
    return rc;
}

int SP11NvmeController::writeBlocks(uint64_t lba, uint32_t count, const void *src)
{
    IOLockLock(fLock);
    int rc = sp11_nvme_write(&fCtrl, lba, count, src);
    IOLockUnlock(fLock);
    return rc;
}

int SP11NvmeController::flush()
{
    IOLockLock(fLock);
    int rc = sp11_nvme_flush(&fCtrl);
    IOLockUnlock(fLock);
    return rc;
}

void SP11NvmeController::stop(IOService *provider)
{
    if (gSp11Nvme == this)
        gSp11Nvme = nullptr;
    IOService::stop(provider);
}

void SP11NvmeController::free()
{
    if (fDmaDesc) {
        fDmaDesc->complete();
        fDmaDesc->release();
        fDmaDesc = nullptr;
    }
    if (fBarMap) { fBarMap->release(); fBarMap = nullptr; }
    if (fBarDesc) { fBarDesc->release(); fBarDesc = nullptr; }
    if (fEcamMap) { fEcamMap->release(); fEcamMap = nullptr; }
    if (fEcamDesc) { fEcamDesc->release(); fEcamDesc = nullptr; }
    if (fLock) { IOLockFree(fLock); fLock = nullptr; }
    IOService::free();
}

extern "C" {

int sp11_nvme_service_attach(void)
{
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-nvme", &enabled, sizeof(enabled)) || enabled != 1u)
        return 0;
    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform)
        return -1;
    SP11NvmeController *ctrl = OSTypeAlloc(SP11NvmeController);
    if (!ctrl || !ctrl->init() || !ctrl->attach(platform)) {
        if (ctrl) ctrl->release();
        return -1;
    }
    if (!ctrl->start(platform)) {
        ctrl->detach(platform);
        ctrl->release();
        return -1;
    }
    ctrl->release();
    return 1;
}

int sp11_nvme_block_ready(void)
{
    return (gSp11Nvme && gSp11Nvme->isReady()) ? 1 : 0;
}

int sp11_nvme_block_read(uint64_t lba, uint32_t count, void *dst)
{
    return gSp11Nvme ? gSp11Nvme->readBlocks(lba, count, dst) : SP11_NVME_ERR_DEAD;
}

int sp11_nvme_block_write(uint64_t lba, uint32_t count, const void *src)
{
    return gSp11Nvme ? gSp11Nvme->writeBlocks(lba, count, src) : SP11_NVME_ERR_DEAD;
}

int sp11_nvme_block_flush(void)
{
    return gSp11Nvme ? gSp11Nvme->flush() : SP11_NVME_ERR_DEAD;
}

int sp11_nvme_read_4k(uint64_t blk4k, uint32_t count_4k, void *dst)
{
    if (!gSp11Nvme || !gSp11Nvme->isReady() || gSp11Nvme->lbaBytes() == 0u)
        return SP11_NVME_ERR_DEAD;
    uint32_t scale = 4096u / gSp11Nvme->lbaBytes();
    if (scale == 0u)
        return SP11_NVME_ERR_RANGE;
    return gSp11Nvme->readBlocks(blk4k * scale, count_4k * scale, dst);
}

int sp11_nvme_write_4k(uint64_t blk4k, uint32_t count_4k, const void *src)
{
    if (!gSp11Nvme || !gSp11Nvme->isReady() || gSp11Nvme->lbaBytes() == 0u)
        return SP11_NVME_ERR_DEAD;
    uint32_t scale = 4096u / gSp11Nvme->lbaBytes();
    if (scale == 0u)
        return SP11_NVME_ERR_RANGE;
    return gSp11Nvme->writeBlocks(blk4k * scale, count_4k * scale, src);
}

int sp11_nvme_apfs_range_4k(uint64_t *first_4k, uint64_t *last_4k)
{
    if (!first_4k || !last_4k || !gSp11Nvme || !gSp11Nvme->isReady() || gSp11Nvme->lbaBytes() == 0u)
        return SP11_NVME_ERR_DEAD;
    uint32_t scale = 4096u / gSp11Nvme->lbaBytes();
    if (scale == 0u || gSp11Nvme->apfsLastLba() <= gSp11Nvme->apfsFirstLba())
        return SP11_NVME_ERR_FENCE;
    *first_4k = gSp11Nvme->apfsFirstLba() / scale;
    *last_4k = gSp11Nvme->apfsLastLba() / scale;
    return SP11_NVME_OK;
}

}  // extern "C"
