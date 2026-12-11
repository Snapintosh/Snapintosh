/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Adreno X1-85 (gen70500) freestanding GMU/HFI packet builders,
 * firmware header validators, PM4 ring-buffer IB emitter, and TSENS-gated DVFS
 * policy for UniXNU Stage 3B.
 *
 * Strictly MIT-licensed; loads zero embedded firmware blobs (local firmware
 * images are validated at runtime and never committed to Git).
 */
#ifndef SNAP_UNIXNU_SP11_ADRENO_GMU_H
#define SNAP_UNIXNU_SP11_ADRENO_GMU_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_adreno_core.h"

/* PM4 CP_INDIRECT_BUFFER opcode (Mesa freedreno_pm4.h). */
#define SP11_PM4_CP_INDIRECT_BUFFER     0x3Fu

/* HFI message types & IDs (a7xx fixed perf-table layout; docs/SP11-GPU-A7XX-STUDY.md). */
#define SP11_HFI_MSG_CMD                0u
#define SP11_HFI_MSG_ACK                1u
#define SP11_HFI_H2F_MSG_INIT           0u
#define SP11_HFI_H2F_MSG_FW_VERSION     1u
#define SP11_HFI_H2F_MSG_PERF_TABLE     4u
#define SP11_HFI_H2F_MSG_GX_BW_PERF_VOTE 30u

/* Safe initial OPP table for Adreno X1-85 on SP11 (OPP 0..4, ceiling 687 MHz). */
#define SP11_A7XX_OPP_LEVELS            5u
#define SP11_A7XX_BOOT_OPP_MHZ          310u

/* Minimum/maximum firmware image bounds (local linux-firmware gen70500_* sanity). */
#define SP11_A7XX_SQE_MIN_BYTES         4096u
#define SP11_A7XX_SQE_MAX_BYTES         (256u * 1024u)
#define SP11_A7XX_GMU_MIN_BYTES         4096u
#define SP11_A7XX_GMU_MAX_BYTES         (512u * 1024u)

struct sp11_a7xx_opp {
    uint32_t index;
    uint32_t freq_mhz;
    uint32_t gx_vote;
};

struct sp11_a7xx_ring_buf {
    uint32_t *words;
    uint32_t  capacity_dwords; /* must be power of two >= 256 */
    uint32_t  wptr;
    uint64_t  fence_gpu_va;
    struct sp11_gpu_ring state;
};

/* Validate locally-supplied gen70500_sqe.fw (dword-aligned microcode) and gen70500_gmu.bin (ELF32 ARM). */
int sp11_a7xx_validate_sqe_fw(const uint8_t *data, size_t len);
int sp11_a7xx_validate_gmu_elf(const uint8_t *data, size_t len);

/* Build a7xx HFI header dword: [7:0]=id, [15:8]=size_dwords, [19:16]=type, [31:20]=seqnum. */
uint32_t sp11_hfi_make_hdr(uint8_t msg_id, uint8_t size_dwords, uint8_t msg_type, uint16_t seq);

/* Build HFI_H2F_MSG_PERF_TABLE (fixed a7xx layout) for OPP 0..4 (310..687 MHz) and GX vote message. */
int sp11_hfi_build_perf_table(uint32_t *out, size_t cap_dwords, uint16_t seq, size_t *written_dwords);
int sp11_hfi_build_gx_vote(uint32_t *out, size_t cap_dwords, uint16_t seq,
                           uint32_t opp_index, uint32_t bw_index, size_t *written_dwords);

/* Thermal-clamped DVFS policy: returns target OPP index (0..4) or SP11_GPU_ERR_THERMAL at >= 80 C. */
int sp11_a7xx_dvfs_choose_opp(uint32_t busy_pct, int32_t max_temp_mc, uint32_t *opp_out);

/* Initialize a circular PM4 ring buffer and emit a validated IB + WAIT_FOR_IDLE + fence stamp. */
int sp11_a7xx_ringbuf_init(struct sp11_a7xx_ring_buf *rb, uint32_t *words,
                           uint32_t capacity_dwords, uint64_t fence_gpu_va);
int sp11_a7xx_ringbuf_emit_ib(struct sp11_a7xx_ring_buf *rb,
                              const uint32_t *ib_words, uint32_t ib_dwords,
                              uint64_t ib_gpu_va, const struct sp11_gpu_va_window *va_win,
                              uint32_t *fence_out, uint32_t *new_wptr_out);

#endif /* SNAP_UNIXNU_SP11_ADRENO_GMU_H */
