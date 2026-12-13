/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 WCN7850 Wi-Fi 7 MHI/BHI reset, scatter-gather firmware
 * descriptor builder, and ring arena initializer for UniXNU Stage 3B.
 *
 * Verified arena layout & offsets match tools/sp11-wifi-probe.py.
 */
#ifndef SNAP_UNIXNU_SP11_WCN7850_MHI_H
#define SNAP_UNIXNU_SP11_WCN7850_MHI_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_wcn7850_core.h"

/* Verified WCN7850 MHI DMA arena layout (1 MiB + 64 KiB = 0x110000 bytes). */
#define SP11_MHI_ARENA_SIZE         0x110000u
#define SP11_MHI_CHUNK_MAX          0x080000u  /* 512 KiB max BHIE segment */
#define SP11_MHI_OFF_CHCTX          0x000000u
#define SP11_MHI_OFF_EVCTX          0x002000u
#define SP11_MHI_OFF_CMDCTX         0x003000u
#define SP11_MHI_OFF_CMDRING        0x004000u
#define SP11_MHI_OFF_EV0RING        0x005000u
#define SP11_MHI_OFF_EV1RING        0x006000u
#define SP11_MHI_OFF_TXRING         0x007000u
#define SP11_MHI_OFF_RXRING         0x008000u
#define SP11_MHI_OFF_RXDATA         0x010000u
#define SP11_MHI_OFF_TXDATA         0x090000u

#define SP11_MHI_CH_IPCR_TX         20u
#define SP11_MHI_CH_IPCR_RX         21u
#define SP11_MHI_MAX_BHIE_SEGS      32u

struct sp11_mhi_bar_ops {
    void *ctx;
    uint32_t (*rd32)(void *ctx, uint32_t off);
    void (*wr32)(void *ctx, uint32_t off, uint32_t val);
    void (*delay_us)(void *ctx, uint32_t us);
};

/* BHIE scatter-gather vector element (16 bytes LE: dma_addr, len). */
struct sp11_bhie_vec {
    uint64_t dma_addr;
    uint64_t len;
};

struct sp11_mhi_arena_map {
    uint64_t dma_phys;
    uint64_t chctx_pa;
    uint64_t evctx_pa;
    uint64_t cmdctx_pa;
    uint64_t cmdring_pa;
    uint64_t ev0ring_pa;
    uint64_t txring_pa;
    uint64_t rxring_pa;
    uint64_t rxdata_pa;
    uint64_t txdata_pa;
};

/* Clean WCN7850 SoC global reset (0x3008) + MHI reset (0x38 bit 1) returning to PBL. */
int sp11_wcn7850_reset_to_pbl(const struct sp11_mhi_bar_ops *ops);

/* Partition a 4 KiB-aligned 0x110000-byte DMA arena into MHI contexts and rings. */
int sp11_mhi_init_arena(uint64_t dma_phys, size_t dma_size, struct sp11_mhi_arena_map *out);

/* Split a firmware image into <= 512 KiB BHIE scatter-gather descriptors. */
int sp11_bhie_build_vec(uint64_t fw_dma_base, size_t fw_len,
                        struct sp11_bhie_vec *vecs, size_t max_vecs, size_t *count_out);

#endif /* SNAP_UNIXNU_SP11_WCN7850_MHI_H */
