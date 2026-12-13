/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 NVMe 4 KiB block transport & APFS container (NXSB) contract
 * bridging SP11NvmeController into UniXNU's 4 KiB SourceStorage / RootCommands.
 */
#ifndef SNAP_UNIXNU_SP11_NVME_TRANSPORT_H
#define SNAP_UNIXNU_SP11_NVME_TRANSPORT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Apple APFS container superblock magic ("NXSB" at byte offset 32, block size at offset 36). */
#define SP11_APFS_NXSB_MAGIC        UINT32_C(0x4253584E)
#define SP11_APFS_NXSB_MAGIC_OFF    32u
#define SP11_APFS_NXSB_BLKSIZE_OFF  36u
#define SP11_APFS_NXSB_BLKCNT_OFF   40u

struct sp11_apfs_nx_info {
    uint32_t magic;
    uint32_t block_size;
    uint64_t block_count;
};

static inline bool sp11_apfs_parse_nxsb(const uint8_t blk4k[4096], struct sp11_apfs_nx_info *out)
{
    if (!blk4k || !out)
        return false;
    uint32_t magic = (uint32_t)blk4k[SP11_APFS_NXSB_MAGIC_OFF] |
                     ((uint32_t)blk4k[SP11_APFS_NXSB_MAGIC_OFF + 1u] << 8) |
                     ((uint32_t)blk4k[SP11_APFS_NXSB_MAGIC_OFF + 2u] << 16) |
                     ((uint32_t)blk4k[SP11_APFS_NXSB_MAGIC_OFF + 3u] << 24);
    uint32_t bsz = (uint32_t)blk4k[SP11_APFS_NXSB_BLKSIZE_OFF] |
                   ((uint32_t)blk4k[SP11_APFS_NXSB_BLKSIZE_OFF + 1u] << 8) |
                   ((uint32_t)blk4k[SP11_APFS_NXSB_BLKSIZE_OFF + 2u] << 16) |
                   ((uint32_t)blk4k[SP11_APFS_NXSB_BLKSIZE_OFF + 3u] << 24);
    uint64_t bcnt = 0u;
    for (unsigned i = 0u; i < 8u; i++)
        bcnt |= (uint64_t)blk4k[SP11_APFS_NXSB_BLKCNT_OFF + i] << (i * 8u);

    out->magic = magic;
    out->block_size = bsz;
    out->block_count = bcnt;
    return (magic == SP11_APFS_NXSB_MAGIC) && (bsz == 4096u) && (bcnt > 0u);
}

#ifdef __cplusplus
extern "C" {
#endif

/* 4 KiB block transport entrypoints matching UniXNU RootCommands.h conventions. */
int sp11_nvme_block_ready(void);
int sp11_nvme_read_4k(uint64_t blk4k, uint32_t count_4k, void *dst);
int sp11_nvme_write_4k(uint64_t blk4k, uint32_t count_4k, const void *src);
int sp11_nvme_apfs_range_4k(uint64_t *first_4k, uint64_t *last_4k);

#ifdef __cplusplus
}
#endif

#endif /* SNAP_UNIXNU_SP11_NVME_TRANSPORT_H */
