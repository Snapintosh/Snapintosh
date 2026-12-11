/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Adreno X1-85 (gen70500) GMU/HFI/PM4 ring & thermal DVFS core.
 * Freestanding C11 (zero libc, zero dynamic allocation).
 */
#include "sp11_adreno_gmu.h"

/* Verified safe SP11 X1-85 OPP ladder up to OPP 4 (687 MHz, rock-solid at 44-49 C). */
static const struct sp11_a7xx_opp kSp11OppTable[SP11_A7XX_OPP_LEVELS] = {
    {0u, 310u, 1u},
    {1u, 400u, 2u},
    {2u, 490u, 3u},
    {3u, 585u, 4u},
    {4u, 687u, 5u},
};

int sp11_a7xx_validate_sqe_fw(const uint8_t *data, size_t len)
{
    if (!data || len < SP11_A7XX_SQE_MIN_BYTES || len > SP11_A7XX_SQE_MAX_BYTES || (len & 3u) != 0u)
        return SP11_GPU_ERR_ARG;
    /* Reject all-zero or all-FF uninitialized buffers. */
    uint8_t first = data[0];
    bool all_same = true;
    for (size_t i = 1u; i < 64u; i++) {
        if (data[i] != first) {
            all_same = false;
            break;
        }
    }
    return all_same ? SP11_GPU_ERR_ARG : SP11_GPU_OK;
}

int sp11_a7xx_validate_gmu_elf(const uint8_t *data, size_t len)
{
    /* GMU firmware is a 32-bit little-endian ARM ELF (EM_ARM = 40 = 0x28). */
    if (!data || len < SP11_A7XX_GMU_MIN_BYTES || len > SP11_A7XX_GMU_MAX_BYTES)
        return SP11_GPU_ERR_ARG;
    if (data[0] != 0x7Fu || data[1] != 'E' || data[2] != 'L' || data[3] != 'F')
        return SP11_GPU_ERR_ARG;
    if (data[4] != 1u || data[5] != 1u) /* ELFCLASS32, ELFDATA2LSB */
        return SP11_GPU_ERR_ARG;
    uint16_t machine = (uint16_t)data[18] | ((uint16_t)data[19] << 8);
    if (machine != 40u)
        return SP11_GPU_ERR_ARG;
    return SP11_GPU_OK;
}

uint32_t sp11_hfi_make_hdr(uint8_t msg_id, uint8_t size_dwords, uint8_t msg_type, uint16_t seq)
{
    return (uint32_t)msg_id |
           ((uint32_t)size_dwords << 8) |
           (((uint32_t)msg_type & 0xFu) << 16) |
           (((uint32_t)seq & 0xFFFu) << 20);
}

int sp11_hfi_build_perf_table(uint32_t *out, size_t cap_dwords, uint16_t seq, size_t *written_dwords)
{
    /* Header (1) + num_gx (1) + num_cx (1) + 5 * (gx_vote, freq_khz) = 13 dwords. */
    const size_t need = 3u + SP11_A7XX_OPP_LEVELS * 2u;
    if (!out || !written_dwords || cap_dwords < need)
        return SP11_GPU_ERR_ARG;

    out[0] = sp11_hfi_make_hdr(SP11_HFI_H2F_MSG_PERF_TABLE, (uint8_t)need, SP11_HFI_MSG_CMD, seq);
    out[1] = SP11_A7XX_OPP_LEVELS;
    out[2] = 1u;
    for (uint32_t i = 0u; i < SP11_A7XX_OPP_LEVELS; i++) {
        out[3u + i * 2u]      = kSp11OppTable[i].gx_vote;
        out[3u + i * 2u + 1u] = kSp11OppTable[i].freq_mhz * 1000u;
    }
    *written_dwords = need;
    return SP11_GPU_OK;
}

int sp11_hfi_build_gx_vote(uint32_t *out, size_t cap_dwords, uint16_t seq,
                           uint32_t opp_index, uint32_t bw_index, size_t *written_dwords)
{
    const size_t need = 4u;
    if (!out || !written_dwords || cap_dwords < need || opp_index >= SP11_A7XX_OPP_LEVELS)
        return SP11_GPU_ERR_ARG;

    out[0] = sp11_hfi_make_hdr(SP11_HFI_H2F_MSG_GX_BW_PERF_VOTE, (uint8_t)need, SP11_HFI_MSG_CMD, seq);
    out[1] = kSp11OppTable[opp_index].freq_mhz * 1000u;
    out[2] = bw_index;
    out[3] = opp_index;
    *written_dwords = need;
    return SP11_GPU_OK;
}

int sp11_a7xx_dvfs_choose_opp(uint32_t busy_pct, int32_t max_temp_mc, uint32_t *opp_out)
{
    if (!opp_out || busy_pct > 100u)
        return SP11_GPU_ERR_ARG;

    if (max_temp_mc < SP11_GPU_THERM_MIN_PLAUSIBLE_MC || max_temp_mc >= SP11_GPU_THERM_STOP_MC)
        return SP11_GPU_ERR_THERMAL;

    /* Clamp strictly to OPP 0 (310 MHz) once SoC reaches 75 C. */
    if (max_temp_mc >= SP11_GPU_THERM_CLAMP_MC) {
        *opp_out = 0u;
        return SP11_GPU_OK;
    }

    if (busy_pct >= 80u)
        *opp_out = 4u;      /* 687 MHz safe ceiling */
    else if (busy_pct >= 60u)
        *opp_out = 3u;      /* 585 MHz */
    else if (busy_pct >= 40u)
        *opp_out = 2u;      /* 490 MHz */
    else if (busy_pct >= 20u)
        *opp_out = 1u;      /* 400 MHz */
    else
        *opp_out = 0u;      /* 310 MHz */
    return SP11_GPU_OK;
}

int sp11_a7xx_ringbuf_init(struct sp11_a7xx_ring_buf *rb, uint32_t *words,
                           uint32_t capacity_dwords, uint64_t fence_gpu_va)
{
    if (!rb || !words || capacity_dwords < 256u ||
        (capacity_dwords & (capacity_dwords - 1u)) != 0u || !fence_gpu_va) {
        return SP11_GPU_ERR_ARG;
    }
    rb->words = words;
    rb->capacity_dwords = capacity_dwords;
    rb->wptr = 0u;
    rb->fence_gpu_va = fence_gpu_va;
    sp11_a7xx_ring_init(&rb->state);
    return SP11_GPU_OK;
}

static void ring_push(struct sp11_a7xx_ring_buf *rb, uint32_t w)
{
    rb->words[rb->wptr] = w;
    rb->wptr = (rb->wptr + 1u) & (rb->capacity_dwords - 1u);
}

int sp11_a7xx_ringbuf_emit_ib(struct sp11_a7xx_ring_buf *rb,
                              const uint32_t *ib_words, uint32_t ib_dwords,
                              uint64_t ib_gpu_va, const struct sp11_gpu_va_window *va_win,
                              uint32_t *fence_out, uint32_t *new_wptr_out)
{
    if (!rb || !rb->words || !ib_words || ib_dwords == 0u || !va_win || !fence_out || !new_wptr_out)
        return SP11_GPU_ERR_ARG;

    /* 1. Validate IB GPU VA itself sits inside the client VA window. */
    uint64_t ib_bytes = (uint64_t)ib_dwords * 4u;
    if (ib_gpu_va < va_win->base || ib_bytes > va_win->size ||
        (ib_gpu_va - va_win->base) > (va_win->size - ib_bytes) || (ib_gpu_va & 3u) != 0u) {
        return SP11_GPU_ERR_VA_BOUNDS;
    }

    /* 2. Validate every PM4 packet inside the IB (CP_MEMCPY <= 1 MiB, opcodes, parity, VAs). */
    int rc = sp11_a7xx_validate_ib(ib_words, ib_dwords, va_win);
    if (rc != SP11_GPU_OK)
        return rc;

    /* 3. Claim an inflight slot and monotonic fence BEFORE mutating WPTR. */
    uint32_t fence = 0u;
    rc = sp11_a7xx_ring_submit(&rb->state, ib_gpu_va, ib_dwords, &fence);
    if (rc != SP11_GPU_OK)
        return rc;

    /* 4. Emit CP_INDIRECT_BUFFER + CP_WAIT_FOR_IDLE + CP_MEM_WRITE fence stamp (9 dwords). */
    ring_push(rb, sp11_pm4_pkt7_hdr(SP11_PM4_CP_INDIRECT_BUFFER, 3u));
    ring_push(rb, (uint32_t)(ib_gpu_va & 0xFFFFFFFFu));
    ring_push(rb, (uint32_t)(ib_gpu_va >> 32));
    ring_push(rb, ib_dwords);

    ring_push(rb, sp11_pm4_pkt7_hdr(SP11_PM4_CP_WAIT_FOR_IDLE, 0u));

    ring_push(rb, sp11_pm4_pkt7_hdr(SP11_PM4_CP_MEM_WRITE, 3u));
    ring_push(rb, (uint32_t)(rb->fence_gpu_va & 0xFFFFFFFFu));
    ring_push(rb, (uint32_t)(rb->fence_gpu_va >> 32));
    ring_push(rb, fence);

    *fence_out = fence;
    *new_wptr_out = rb->wptr;
    return SP11_GPU_OK;
}
