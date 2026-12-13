/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Adreno X1-85 (chip_id=0x43050c01, gen70500) freestanding EL1
 * driver core: PM4 Type-4/Type-7 safety validator (CP_MEMCPY <= 1 MiB, VA bounds),
 * read-only Hamoa TSENS0..3 thermal gate, and fence-ordered IB ring manager.
 *
 * Strictly MIT-licensed; does not copy GPL CP_PROTECT tables.
 */
#ifndef SNAP_UNIXNU_SP11_ADRENO_CORE_H
#define SNAP_UNIXNU_SP11_ADRENO_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_hw_map.h"

/* Verified A7xx GPU register byte offsets within GPU base 0x03D00000 (docs/SP11-GPU-A7XX-STUDY.md). */
#define SP11_A7XX_RBBM_GBIF_HALT        0x0058u
#define SP11_A7XX_RBBM_GBIF_HALT_ACK    0x005Cu
#define SP11_A7XX_RBBM_INT_0_STATUS     0x0804u
#define SP11_A7XX_RBBM_STATUS           0x0840u
#define SP11_A7XX_CP_RB_BASE            0x2000u
#define SP11_A7XX_CP_RB_BASE_HI         0x2004u
#define SP11_A7XX_CP_RB_CNTL            0x2008u
#define SP11_A7XX_CP_RB_RPTR            0x2018u
#define SP11_A7XX_CP_RB_WPTR            0x201Cu
#define SP11_A7XX_CP_SQE_CNTL           0x2020u
#define SP11_A7XX_CP_HW_FAULT           0x2084u
#define SP11_A7XX_CP_INTERRUPT_STATUS   0x208Cu

/* Verified Hamoa X1E80100 GPUCC / GMU status addresses (gpucc-x1e80100.c:533). */
#define SP11_GPUCC_CX_GDSCR_PA          UINT64_C(0x03D99108)
#define SP11_GMU_SPTPRAC_PWR_CLK_PA     UINT64_C(0x03D7E340)
#define SP11_GMU_AHB_FENCE_STATUS_PA    UINT64_C(0x03D8EC4C)

/* PM4 Type-7 allowed safe user IB opcodes (Mesa/Freedreno adreno_pm4.xml facts). */
#define SP11_PM4_CP_NOP                 0x10u
#define SP11_PM4_CP_WAIT_MEM_WRITES     0x12u
#define SP11_PM4_CP_EVENT_WRITE7        0x46u
#define SP11_PM4_CP_WAIT_FOR_IDLE       0x26u
#define SP11_PM4_CP_MEM_WRITE           0x3Du
#define SP11_PM4_CP_DRAW_INDX_OFFSET    0x38u
#define SP11_PM4_CP_EXEC_CS             0x33u
#define SP11_PM4_CP_SET_MARKER          0x65u
#define SP11_PM4_CP_MEMCPY              0x75u
#define SP11_PM4_CP_CCHE_INVALIDATE     0x49u

/* Read-only Hamoa TSENS v2 offsets (verified from compat/hamoa-thermal.c). */
#define SP11_TSENS_SROT_CTRL            0x004u
#define SP11_TSENS_TM_STATUS_0          0x0A0u
#define SP11_TSENS_CTRL_ENABLE          (1u << 0)
#define SP11_TSENS_CTRL_TEMP_FMT        (1u << 21)
#define SP11_TSENS_STATUS_VALID         (1u << 21)
#define SP11_TSENS_STATUS_CODE_MASK     0x0FFFu

/* Thermal safety ceilings (millidegrees C). */
#define SP11_GPU_THERM_WARN_MC          68000
#define SP11_GPU_THERM_CLAMP_MC         75000
#define SP11_GPU_THERM_STOP_MC          80000
#define SP11_GPU_THERM_HYST_MC           2000
#define SP11_GPU_THERM_MIN_PLAUSIBLE_MC (-40000)
#define SP11_GPU_THERM_MAX_PLAUSIBLE_MC 120000
#define SP11_GPU_THERM_INVALID_MC       INT32_MIN

#define SP11_GPU_MAX_INFLIGHT           16u

enum sp11_gpu_err {
    SP11_GPU_OK              =  0,
    SP11_GPU_ERR_ARG         = -1,
    SP11_GPU_ERR_POWER_OFF   = -2,
    SP11_GPU_ERR_THERMAL     = -3,
    SP11_GPU_ERR_PM4_HDR     = -4,
    SP11_GPU_ERR_PM4_OPCODE  = -5,
    SP11_GPU_ERR_MEMCPY_CAP  = -6,
    SP11_GPU_ERR_VA_BOUNDS   = -7,
    SP11_GPU_ERR_RING_FULL   = -8,
    SP11_GPU_ERR_UNRETIRED   = -9,
};

struct sp11_gpu_va_window {
    uint64_t base;
    uint64_t size;
};

struct sp11_gpu_ib_slot {
    bool     in_use;
    uint32_t fence;
    uint64_t ib_gpu_va;
    uint32_t ib_dwords;
};

struct sp11_gpu_ring {
    uint32_t next_fence;
    uint32_t completed_fence;
    uint32_t inflight_count;
    uint32_t submitted_total;
    uint32_t retired_total;
    struct sp11_gpu_ib_slot slots[SP11_GPU_MAX_INFLIGHT];
};

struct sp11_gpu_profile {
    uint32_t chip_id;
    uint32_t gmu_chip_id;
    uint32_t safe_opp_index;
    uint32_t safe_opp_mhz;
    uint32_t num_sampler_prefetch;
    uint32_t buffers_in_sysmem;
    bool     shared_rb_viewport_zclamp;
    uint32_t max_cp_memcpy_bytes;
};

struct sp11_tsens_ro_ops {
    void *ctx;
    uint32_t (*srot_rd32)(void *ctx, uint32_t inst, uint32_t off);
    uint32_t (*tm_rd32)(void *ctx, uint32_t inst, uint32_t off);
};

struct sp11_tsens_snapshot {
    int32_t  inst_max_mc[SP11_TSENS_INSTANCES];
    int32_t  max_mc;
    uint32_t valid_sensors;
};

/* Populate verified Adreno X1-85 (gen70500) SP11 capability/quirk profile. */
void sp11_a7xx_get_profile(struct sp11_gpu_profile *out);

/* PM4 odd-parity header encoders (freedreno_pm4.h rules). */
uint32_t sp11_pm4_pkt4_hdr(uint32_t reg, uint32_t count);
uint32_t sp11_pm4_pkt7_hdr(uint32_t opcode, uint32_t count);

/* Validate an indirect buffer before GPU ring submission:
 * checks packet headers/parity, packet bounds, safe opcode allowlist,
 * CP_MEMCPY <= 1 MiB safety limit, and client GPU VA window containment. */
int sp11_a7xx_validate_ib(const uint32_t *words, size_t dwords,
                          const struct sp11_gpu_va_window *va_win);

/* Read-only Hamoa TSENS0..3 per-controller and overall max temperature sample (millidegrees C). */
int sp11_tsens_sample_all_mc(const struct sp11_tsens_ro_ops *ops, struct sp11_tsens_snapshot *out);

/* Read-only Hamoa TSENS0..3 maximum temperature sample (millidegrees C).
 * Fails closed with SP11_GPU_ERR_THERMAL if disabled, invalid, implausible, or >= stop_mc. */
int sp11_tsens_sample_max_mc(const struct sp11_tsens_ro_ops *ops, int32_t stop_mc, int32_t *max_mc_out);

/* 4-level Hamoa X1-85 GPU thermal cap (OPPs 1..4: 300/390/550/687 MHz).
 * Fails closed to OPP 1 (300 MHz) when telemetry is missing, stale, implausible, or >= 80 C. */
uint32_t sp11_a7xx_thermal_cap_level(uint8_t *tier_state, int32_t gpu_mc, bool sample_valid, uint32_t top_level);

/* Fence-ordered IB ring lifecycle: never recycles a slot until hardware fence >= slot.fence. */
void sp11_a7xx_ring_init(struct sp11_gpu_ring *ring);
int sp11_a7xx_ring_submit(struct sp11_gpu_ring *ring, uint64_t ib_va, uint32_t dwords, uint32_t *fence_out);
uint32_t sp11_a7xx_ring_retire(struct sp11_gpu_ring *ring, uint32_t hw_completed_fence);
bool sp11_a7xx_ring_is_fence_retired(const struct sp11_gpu_ring *ring, uint32_t fence);

#endif /* SNAP_UNIXNU_SP11_ADRENO_CORE_H */
