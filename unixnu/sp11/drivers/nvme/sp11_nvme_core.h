/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa PCIe6a, seg 6) freestanding NVMe 1.4+ controller core
 * and CRC32-verified GPT partition write fence for UniXNU Stage 2.
 *
 * Design invariants:
 * - Freestanding C11 (stdint.h, stdbool.h, stddef.h only): zero heap allocation,
 *   usable inside XNU static kernel archives and ASan+UBSan host tests alike.
 * - Read-only by default: writes fail closed with SP11_NVME_ERR_READONLY unless
 *   explicitly enabled AND bounded by a verified GPT Entry >= 5 write window.
 * - Protected partitions (PMBR/GPT headers and GPT Entries 1..4: EFI, MSR,
 *   Windows, Recovery) can NEVER be written, even if overlapping LBAs are passed.
 */
#ifndef SNAP_UNIXNU_SP11_NVME_CORE_H
#define SNAP_UNIXNU_SP11_NVME_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_hw_map.h"

/* NVMe controller register offsets (NVM Express Base Specification 1.4/2.0). */
#define SP11_NVME_REG_CAP       0x0000u
#define SP11_NVME_REG_VS        0x0008u
#define SP11_NVME_REG_INTMS     0x000Cu
#define SP11_NVME_REG_INTMC     0x0010u
#define SP11_NVME_REG_CC        0x0014u
#define SP11_NVME_REG_CSTS      0x001Cu
#define SP11_NVME_REG_AQA       0x0024u
#define SP11_NVME_REG_ASQ       0x0028u
#define SP11_NVME_REG_ACQ       0x0030u
#define SP11_NVME_REG_DBS       0x1000u

/* CC / CSTS bits */
#define SP11_NVME_CC_EN         (1u << 0)
#define SP11_NVME_CC_SHN_MASK   (3u << 14)
#define SP11_NVME_CC_IOSQES_64  (6u << 16)
#define SP11_NVME_CC_IOCQES_16  (4u << 20)
#define SP11_NVME_CSTS_RDY      (1u << 0)
#define SP11_NVME_CSTS_CFS      (1u << 1)
#define SP11_NVME_CSTS_SHST_MASK (3u << 2)

/* Admin & NVM command opcodes */
#define SP11_NVME_ADM_CREATE_IOSQ  0x01u
#define SP11_NVME_ADM_CREATE_IOCQ  0x05u
#define SP11_NVME_ADM_IDENTIFY     0x06u
#define SP11_NVME_NVM_FLUSH        0x00u
#define SP11_NVME_NVM_WRITE        0x01u
#define SP11_NVME_NVM_READ         0x02u

/* Fixed 4 KiB-aligned DMA arena layout (256 KiB total, zero dynamic allocation). */
#define SP11_NVME_PAGE_SIZE     4096u
#define SP11_NVME_ADMIN_DEPTH   16u
#define SP11_NVME_IO_DEPTH      64u
#define SP11_NVME_OFF_ASQ       0x00000u  /* 4 KiB */
#define SP11_NVME_OFF_ACQ       0x01000u  /* 4 KiB */
#define SP11_NVME_OFF_IOSQ      0x02000u  /* 4 KiB (64 * 64 B) */
#define SP11_NVME_OFF_IOCQ      0x03000u  /* 4 KiB (64 * 16 B) */
#define SP11_NVME_OFF_PRP       0x04000u  /* 4 KiB (512 PRP entries -> up to 2 MiB) */
#define SP11_NVME_OFF_IDENT     0x05000u  /* 4 KiB Identify scratch */
#define SP11_NVME_OFF_DATA      0x08000u  /* 128 KiB I/O DMA bounce window */
#define SP11_NVME_DATA_MAX      0x20000u  /* 128 KiB max single bounce transfer */
#define SP11_NVME_ARENA_BYTES   0x40000u  /* 256 KiB total arena */

#define SP11_NVME_MAX_GPT_PARTS 16u

/* Error codes (0 = success, negative = explicit fail-closed refusal). */
enum sp11_nvme_err {
    SP11_NVME_OK              =  0,
    SP11_NVME_ERR_ARG         = -1,
    SP11_NVME_ERR_ECAM        = -2,
    SP11_NVME_ERR_BAR         = -3,
    SP11_NVME_ERR_CAP         = -4,
    SP11_NVME_ERR_CTRL        = -5,
    SP11_NVME_ERR_TIMEOUT     = -6,
    SP11_NVME_ERR_STATUS      = -7,
    SP11_NVME_ERR_IDENTIFY    = -8,
    SP11_NVME_ERR_READONLY    = -9,
    SP11_NVME_ERR_RANGE       = -10,
    SP11_NVME_ERR_FENCE       = -11,
    SP11_NVME_ERR_GPT         = -12,
    SP11_NVME_ERR_DEAD        = -13,
};

struct sp11_nvme_ops {
    void *ctx;
    uint32_t (*ecam_rd32)(void *ctx, uint32_t offset);
    void (*ecam_wr32)(void *ctx, uint32_t offset, uint32_t value);
    uint32_t (*bar_rd32)(void *ctx, uint32_t offset);
    void (*bar_wr32)(void *ctx, uint32_t offset, uint32_t value);
    void (*dma_clean)(void *ctx, uint64_t dma_offset, size_t len);
    void (*dma_inval)(void *ctx, uint64_t dma_offset, size_t len);
    uint64_t (*now_us)(void *ctx);
    void (*delay_us)(void *ctx, uint32_t us);
};

struct sp11_nvme_pci_info {
    uint16_t rp_vid, rp_did;
    uint16_t ep_vid, ep_did;
    uint32_t ep_class;
    uint64_t bar0_phys;
    uint8_t  ep_bus, ep_dev, ep_fn;
    uint16_t rp_cmd, ep_cmd;
    uint16_t rp_pmcsr, ep_pmcsr;
};

struct sp11_gpt_partition {
    uint32_t entry_1based;
    uint8_t  type_guid[16];
    uint8_t  unique_guid[16];
    uint64_t first_lba;
    uint64_t last_lba;
    bool     is_apfs;
};

struct sp11_nvme_ctrl {
    struct sp11_nvme_ops ops;
    uint8_t *dma_virt;
    uint64_t dma_phys;
    size_t   dma_size;

    bool     initialized;
    bool     dead;
    bool     allow_write;
    bool     gpt_valid;
    bool     fence_armed;

    struct sp11_nvme_pci_info pci;
    uint32_t dstrd;
    uint32_t ready_timeout_ms;
    uint32_t lba_bytes;
    uint64_t total_lbas;
    uint32_t max_transfer_bytes;
    char     model[41];
    char     serial[21];

    /* Queue ring state */
    uint16_t adm_sq_tail, adm_cq_head;
    uint8_t  adm_cq_phase;
    uint16_t io_sq_tail, io_cq_head;
    uint8_t  io_cq_phase;
    uint16_t next_cid;

    /* GPT discovery & hard LBA write fence */
    uint64_t gpt_first_usable;
    uint64_t gpt_last_usable;
    uint32_t gpt_part_count;
    struct sp11_gpt_partition gpt_parts[SP11_NVME_MAX_GPT_PARTS];

    uint32_t write_gpt_entry;
    uint64_t write_first_lba;
    uint64_t write_last_lba;

    /* Counters & init diagnostics */
    uint64_t reads, writes, flushes, refused, errors;
    uint16_t last_status;
    uint32_t init_step;
    uint64_t init_cap;
    uint32_t init_cc;
    uint32_t init_csts;
};

_Static_assert(SP11_NVME_OFF_DATA + SP11_NVME_DATA_MAX <= SP11_NVME_ARENA_BYTES,
               "bounce window must fit inside DMA arena");
_Static_assert((SP11_NVME_OFF_ASQ & 0xFFFu) == 0u && (SP11_NVME_OFF_ACQ & 0xFFFu) == 0u &&
               (SP11_NVME_OFF_IOSQ & 0xFFFu) == 0u && (SP11_NVME_OFF_IOCQ & 0xFFFu) == 0u &&
               (SP11_NVME_OFF_PRP & 0xFFFu) == 0u && (SP11_NVME_OFF_DATA & 0xFFFu) == 0u,
               "all NVMe DMA structures must be 4 KiB page aligned");

/* Standard IEEE 802.3 CRC32 (single-shot and streaming) used by UEFI GPT validation. */
uint32_t sp11_nvme_crc32_update(uint32_t crc_state, const void *data, size_t len);
uint32_t sp11_nvme_crc32(const void *data, size_t len);

/* Probe PCIe6a ECAM (bus 0 RP + bus 1 EP), verify NVMe class 0x010802, enable MEM+BME, return BAR0.
 * When require_sp11_ids is true, requires Qualcomm RP 17cb:0111 and Samsung EP 144d:a80b. */
int sp11_nvme_probe_ecam(const struct sp11_nvme_ops *ops, bool require_sp11_ids,
                         struct sp11_nvme_pci_info *out);

/* Full standalone NVMe bring-up (reset, admin queues, Identify Ctrl/NS1, Create I/O CQ/SQ). */
int sp11_nvme_init(struct sp11_nvme_ctrl *ctrl, const struct sp11_nvme_ops *ops,
                   uint8_t *dma_virt, uint64_t dma_phys, size_t dma_size,
                   const struct sp11_nvme_pci_info *pci);

/* Read-only GPT header + partition array CRC32 parse; automatically locates macOS APFS GPT Entry >= 5. */
int sp11_nvme_parse_gpt(struct sp11_nvme_ctrl *ctrl);

/* Arm the hard write fence to one verified GPT entry (>= SP11_NVME_MACOS_GPT_ENTRY).
 * Refuses if GPT is invalid, entry < 5, overlaps protected entries 1..4, or (when require_apfs) not APFS. */
int sp11_nvme_arm_write_fence(struct sp11_nvme_ctrl *ctrl, uint32_t entry_1based,
                              bool require_apfs, bool enable_writes);

/* Synchronous block I/O (count LBAs, dst/src must hold count * lba_bytes). */
int sp11_nvme_read(struct sp11_nvme_ctrl *ctrl, uint64_t lba, uint32_t count, void *dst);
int sp11_nvme_write(struct sp11_nvme_ctrl *ctrl, uint64_t lba, uint32_t count, const void *src);
int sp11_nvme_flush(struct sp11_nvme_ctrl *ctrl);

#endif /* SNAP_UNIXNU_SP11_NVME_CORE_H */
