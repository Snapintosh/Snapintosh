/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Adreno X1-85 (0x43050c01, gen70500) freestanding EL1 core:
 * PM4 IB safety validator, read-only TSENS thermal gate, and fence-ordered IB ring.
 */
#include "sp11_adreno_core.h"

static uint32_t odd_parity(uint32_t v)
{
    uint32_t p = 1u;
    while (v) {
        p ^= (v & 1u);
        v >>= 1;
    }
    return p;
}

void sp11_a7xx_get_profile(struct sp11_gpu_profile *out)
{
    if (!out)
        return;
    out->chip_id = SP11_GPU_CHIP_ID;
    out->gmu_chip_id = SP11_GPU_GMU_CHIP_ID;
    out->safe_opp_index = SP11_GPU_SAFE_OPP_INDEX;
    out->safe_opp_mhz = SP11_GPU_SAFE_OPP_MHZ;
    out->num_sampler_prefetch = SP11_GPU_NUM_SAMPLER_PREFETCH;
    out->buffers_in_sysmem = SP11_GPU_BUFFERS_IN_SYSMEM;
    out->shared_rb_viewport_zclamp = true;
    out->max_cp_memcpy_bytes = SP11_GPU_MAX_CP_MEMCPY;
}

uint32_t sp11_pm4_pkt4_hdr(uint32_t reg, uint32_t count)
{
    uint32_t r = reg & 0x3FFFFu;
    uint32_t c = count & 0x7Fu;
    return (4u << 28) | (odd_parity(r) << 27) | (r << 8) | (odd_parity(c) << 7) | c;
}

uint32_t sp11_pm4_pkt7_hdr(uint32_t opcode, uint32_t count)
{
    uint32_t op = opcode & 0x7Fu;
    uint32_t c = count & 0x7FFFu;
    return (7u << 28) | (odd_parity(op) << 23) | (op << 16) | (odd_parity(c) << 15) | c;
}

static bool va_range_in_window(uint64_t addr, uint64_t bytes, const struct sp11_gpu_va_window *win)
{
    if (!win || win->size == 0u || bytes == 0u)
        return false;
    if (addr < win->base || bytes > win->size)
        return false;
    return (addr - win->base) <= (win->size - bytes);
}

static bool pkt7_opcode_allowed(uint32_t op)
{
    switch (op) {
    case SP11_PM4_CP_NOP:
    case SP11_PM4_CP_WAIT_MEM_WRITES:
    case SP11_PM4_CP_EVENT_WRITE7:
    case SP11_PM4_CP_WAIT_FOR_IDLE:
    case SP11_PM4_CP_MEM_WRITE:
    case SP11_PM4_CP_DRAW_INDX_OFFSET:
    case SP11_PM4_CP_EXEC_CS:
    case SP11_PM4_CP_SET_MARKER:
    case SP11_PM4_CP_MEMCPY:
    case SP11_PM4_CP_CCHE_INVALIDATE:
        return true;
    default:
        return false;
    }
}

int sp11_a7xx_validate_ib(const uint32_t *words, size_t dwords,
                          const struct sp11_gpu_va_window *va_win)
{
    if (!words || dwords == 0u || !va_win || va_win->size == 0u)
        return SP11_GPU_ERR_ARG;

    size_t i = 0u;
    while (i < dwords) {
        uint32_t h = words[i];
        uint32_t type = h >> 28;
        if (type == 4u) {
            uint32_t reg = (h >> 8) & 0x3FFFFu;
            uint32_t cnt = h & 0x7Fu;
            if (h != sp11_pm4_pkt4_hdr(reg, cnt) || cnt == 0u || cnt > (dwords - i - 1u))
                return SP11_GPU_ERR_PM4_HDR;
            /* Reject privileged RBBM / CP control blocks (< 0x0800 or 0x0800..0x08FF). */
            if (reg < 0x0900u)
                return SP11_GPU_ERR_PM4_OPCODE;
            i += 1u + cnt;
        } else if (type == 7u) {
            uint32_t op = (h >> 16) & 0x7Fu;
            uint32_t cnt = h & 0x7FFFu;
            if (h != sp11_pm4_pkt7_hdr(op, cnt) || cnt > (dwords - i - 1u))
                return SP11_GPU_ERR_PM4_HDR;
            if (!pkt7_opcode_allowed(op))
                return SP11_GPU_ERR_PM4_OPCODE;

            if (op == SP11_PM4_CP_MEMCPY) {
                if (cnt != 5u)
                    return SP11_GPU_ERR_PM4_HDR;
                uint64_t copy_bytes = (uint64_t)words[i + 1u] * 4u;
                uint64_t src_va = (uint64_t)words[i + 2u] | ((uint64_t)words[i + 3u] << 32);
                uint64_t dst_va = (uint64_t)words[i + 4u] | ((uint64_t)words[i + 5u] << 32);
                /* Hard hardware safety rule (AGENTS.md): single CP_MEMCPY > 1 MiB hung the GPU. */
                if (copy_bytes == 0u || copy_bytes > SP11_GPU_MAX_CP_MEMCPY)
                    return SP11_GPU_ERR_MEMCPY_CAP;
                if (!va_range_in_window(src_va, copy_bytes, va_win) ||
                    !va_range_in_window(dst_va, copy_bytes, va_win)) {
                    return SP11_GPU_ERR_VA_BOUNDS;
                }
            } else if (op == SP11_PM4_CP_MEM_WRITE) {
                if (cnt < 3u)
                    return SP11_GPU_ERR_PM4_HDR;
                uint64_t dst_va = (uint64_t)words[i + 1u] | ((uint64_t)words[i + 2u] << 32);
                uint64_t wr_bytes = (uint64_t)(cnt - 2u) * 4u;
                if (!va_range_in_window(dst_va, wr_bytes, va_win))
                    return SP11_GPU_ERR_VA_BOUNDS;
            }
            i += 1u + cnt;
        } else {
            return SP11_GPU_ERR_PM4_HDR;
        }
    }
    return SP11_GPU_OK;
}

int sp11_tsens_sample_max_mc(const struct sp11_tsens_ro_ops *ops, int32_t stop_mc, int32_t *max_mc_out)
{
    if (!ops || !ops->srot_rd32 || !ops->tm_rd32 || !max_mc_out)
        return SP11_GPU_ERR_ARG;
    if (stop_mc < 30000 || stop_mc > 115000)
        return SP11_GPU_ERR_ARG;

    bool have_any = false;
    int32_t max_mc = SP11_GPU_THERM_MIN_PLAUSIBLE_MC;

    for (uint32_t inst = 0u; inst < SP11_TSENS_INSTANCES; inst++) {
        uint32_t ctrl = ops->srot_rd32(ops->ctx, inst, SP11_TSENS_SROT_CTRL);
        /* Hamoa X1E80100 TSENS0..3 SROT_CTRL has ENABLE=1 and bit 1 = 0 (deci-C two's-complement). */
        if (!(ctrl & SP11_TSENS_CTRL_ENABLE))
            return SP11_GPU_ERR_THERMAL;
        uint32_t mask = (ctrl >> 3) & 0xFFFFu;
        for (uint32_t sid = 0u; sid < 16u; sid++) {
            if (!(mask & (1u << sid)))
                continue;
            uint32_t st = ops->tm_rd32(ops->ctx, inst, SP11_TSENS_TM_STATUS_0 + sid * 4u);
            if (!(st & SP11_TSENS_STATUS_VALID))
                return SP11_GPU_ERR_THERMAL;
            int32_t raw12 = (int32_t)(st & SP11_TSENS_STATUS_CODE_MASK);
            if (raw12 & 0x800)
                raw12 |= ~0xFFF; /* sign-extend 12-bit two's-complement deci-degrees C */
            int32_t mc = raw12 * 100;
            if (mc < SP11_GPU_THERM_MIN_PLAUSIBLE_MC || mc > SP11_GPU_THERM_MAX_PLAUSIBLE_MC)
                return SP11_GPU_ERR_THERMAL;
            if (!have_any || mc > max_mc)
                max_mc = mc;
            have_any = true;
        }
    }

    if (!have_any)
        return SP11_GPU_ERR_THERMAL;
    *max_mc_out = max_mc;
    return (max_mc >= stop_mc) ? SP11_GPU_ERR_THERMAL : SP11_GPU_OK;
}

void sp11_a7xx_ring_init(struct sp11_gpu_ring *ring)
{
    if (!ring)
        return;
    ring->next_fence = 1u;
    ring->completed_fence = 0u;
    ring->inflight_count = 0u;
    ring->submitted_total = 0u;
    ring->retired_total = 0u;
    for (uint32_t i = 0u; i < SP11_GPU_MAX_INFLIGHT; i++) {
        ring->slots[i].in_use = false;
        ring->slots[i].fence = 0u;
        ring->slots[i].ib_gpu_va = 0u;
        ring->slots[i].ib_dwords = 0u;
    }
}

int sp11_a7xx_ring_submit(struct sp11_gpu_ring *ring, uint64_t ib_va, uint32_t dwords, uint32_t *fence_out)
{
    if (!ring || !ib_va || dwords == 0u || !fence_out)
        return SP11_GPU_ERR_ARG;

    for (uint32_t i = 0u; i < SP11_GPU_MAX_INFLIGHT; i++) {
        if (!ring->slots[i].in_use) {
            uint32_t fence = ring->next_fence++;
            if (ring->next_fence == 0u)
                ring->next_fence = 1u;
            ring->slots[i].in_use = true;
            ring->slots[i].fence = fence;
            ring->slots[i].ib_gpu_va = ib_va;
            ring->slots[i].ib_dwords = dwords;
            ring->inflight_count++;
            ring->submitted_total++;
            *fence_out = fence;
            return SP11_GPU_OK;
        }
    }
    return SP11_GPU_ERR_RING_FULL;
}

uint32_t sp11_a7xx_ring_retire(struct sp11_gpu_ring *ring, uint32_t hw_completed_fence)
{
    if (!ring)
        return 0u;
    if ((int32_t)(hw_completed_fence - ring->completed_fence) > 0)
        ring->completed_fence = hw_completed_fence;

    uint32_t retired = 0u;
    for (uint32_t i = 0u; i < SP11_GPU_MAX_INFLIGHT; i++) {
        if (ring->slots[i].in_use &&
            (int32_t)(ring->completed_fence - ring->slots[i].fence) >= 0) {
            ring->slots[i].in_use = false;
            ring->slots[i].ib_gpu_va = 0u;
            ring->slots[i].ib_dwords = 0u;
            ring->inflight_count--;
            ring->retired_total++;
            retired++;
        }
    }
    return retired;
}

bool sp11_a7xx_ring_is_fence_retired(const struct sp11_gpu_ring *ring, uint32_t fence)
{
    if (!ring || fence == 0u)
        return false;
    return (int32_t)(ring->completed_fence - fence) >= 0;
}
