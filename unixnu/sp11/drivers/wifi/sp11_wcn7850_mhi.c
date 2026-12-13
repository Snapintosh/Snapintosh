/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 WCN7850 Wi-Fi 7 MHI/BHI reset & scatter-gather implementation.
 * Freestanding C11 (zero libc, zero dynamic allocation).
 */
#include "sp11_wcn7850_mhi.h"

int sp11_wcn7850_reset_to_pbl(const struct sp11_mhi_bar_ops *ops)
{
    if (!ops || !ops->rd32 || !ops->wr32)
        return SP11_WIFI_ERR_ARG;

    /* 1. Trigger WCN7850 SoC global reset (BAR0 + 0x3008 = 1). */
    ops->wr32(ops->ctx, SP11_WIFI_SOC_GLOBAL_RESET, 1u);
    if (ops->delay_us)
        ops->delay_us(ops->ctx, 5000u);

    /* 2. Assert MHI_CTRL.RESET (BAR0 + 0x38 bit 1) and wait for hardware clear. */
    ops->wr32(ops->ctx, SP11_WIFI_MHI_CTRL, SP11_WIFI_MHI_CTRL_RESET);
    bool cleared = false;
    for (uint32_t i = 0u; i < 200u; i++) {
        uint32_t ctrl = ops->rd32(ops->ctx, SP11_WIFI_MHI_CTRL);
        if ((ctrl & SP11_WIFI_MHI_CTRL_RESET) == 0u) {
            cleared = true;
            break;
        }
        if (ops->delay_us)
            ops->delay_us(ops->ctx, 1000u);
    }
    if (!cleared)
        return SP11_WIFI_ERR_BHI;

    /* 3. Confirm BHI execution environment returned to PBL (0). */
    uint32_t bhi_off = ops->rd32(ops->ctx, SP11_WIFI_MHI_BHIOFF);
    if (bhi_off == 0u || bhi_off >= 0x1000u || (bhi_off & 3u) != 0u)
        return SP11_WIFI_ERR_BHI;
    uint32_t ee = ops->rd32(ops->ctx, bhi_off + SP11_WIFI_BHI_EXECENV_OFF);
    return (ee == SP11_WIFI_EE_PBL) ? SP11_WIFI_OK : SP11_WIFI_ERR_BHI;
}

int sp11_mhi_init_arena(uint64_t dma_phys, size_t dma_size, struct sp11_mhi_arena_map *out)
{
    if (!out || dma_phys == 0u || (dma_phys & (SP11_PAGE_SIZE_4K - 1u)) != 0u ||
        dma_size < SP11_MHI_ARENA_SIZE) {
        return SP11_WIFI_ERR_ARG;
    }

    out->dma_phys   = dma_phys;
    out->chctx_pa   = dma_phys + SP11_MHI_OFF_CHCTX;
    out->evctx_pa   = dma_phys + SP11_MHI_OFF_EVCTX;
    out->cmdctx_pa  = dma_phys + SP11_MHI_OFF_CMDCTX;
    out->cmdring_pa = dma_phys + SP11_MHI_OFF_CMDRING;
    out->ev0ring_pa = dma_phys + SP11_MHI_OFF_EV0RING;
    out->txring_pa  = dma_phys + SP11_MHI_OFF_TXRING;
    out->rxring_pa  = dma_phys + SP11_MHI_OFF_RXRING;
    out->rxdata_pa  = dma_phys + SP11_MHI_OFF_RXDATA;
    out->txdata_pa  = dma_phys + SP11_MHI_OFF_TXDATA;
    return SP11_WIFI_OK;
}

int sp11_bhie_build_vec(uint64_t fw_dma_base, size_t fw_len,
                        struct sp11_bhie_vec *vecs, size_t max_vecs, size_t *count_out)
{
    if (!vecs || !count_out || fw_dma_base == 0u ||
        (fw_dma_base & (SP11_PAGE_SIZE_4K - 1u)) != 0u || fw_len == 0u) {
        return SP11_WIFI_ERR_ARG;
    }

    size_t count = 0u;
    size_t off = 0u;
    while (off < fw_len) {
        if (count >= max_vecs)
            return SP11_WIFI_ERR_NOSPACE;
        size_t chunk = fw_len - off;
        if (chunk > SP11_MHI_CHUNK_MAX)
            chunk = SP11_MHI_CHUNK_MAX;
        vecs[count].dma_addr = fw_dma_base + off;
        vecs[count].len = chunk;
        count++;
        off += chunk;
    }
    *count_out = count;
    return SP11_WIFI_OK;
}
