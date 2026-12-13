/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (ATNA30DW01-1 2880x1920 OLED, DPU 9.2 INTF_5 / CTL_0 / DP3_AUX)
 * freestanding display core: seamless 60 <-> 120 Hz timing toggle and DPCD 12-bit
 * PWM backlight control for UniXNU Stage 3.
 *
 * All register offsets are verified against compat/dpu-intf.h, compat/edp-backlight.h,
 * docs/SP11-DISPLAY-STUDY.md (Boot 31 live capture), and mainline Linux dpu_hw_ctl.c.
 * Freestanding C11 (zero libc, zero dynamic allocation).
 */
#ifndef SNAP_UNIXNU_SP11_DISPLAY_CORE_H
#define SNAP_UNIXNU_SP11_DISPLAY_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_hw_map.h"

/* DPU 9.2 MDSS / INTF_5 / CTL_0 verified register offsets. */
#define SP11_MDSS_HW_VERSION            0x000u
#define SP11_INTF_EN                    0x000u
#define SP11_INTF_CONFIG                0x004u
#define SP11_INTF_HSYNC_CTL             0x008u
#define SP11_INTF_VSYNC_PERIOD_F0       0x00Cu
#define SP11_INTF_DISPLAY_V_START_F0    0x01Cu
#define SP11_INTF_DISPLAY_V_END_F0      0x024u
#define SP11_INTF_DISPLAY_HCTL          0x03Cu
#define SP11_INTF_CONFIG2               0x060u
#define SP11_INTF_FLC_EN                0x0A8u
#define SP11_INTF_FRAME_COUNT           0x0ACu
#define SP11_INTF_LINE_COUNT            0x0B0u
#define SP11_INTF_STATUS                0x26Cu
#define SP11_INTF_AVR_CONTROL           0x270u

#define SP11_CTL_FLUSH                  0x018u
#define SP11_CTL_MERGE_3D_ACTIVE        0x0E4u
#define SP11_CTL_INTF_ACTIVE            0x0F4u
#define SP11_CTL_INTF_FLUSH             0x110u

/* Verified Boot 31 horizontal geometry (DATABUS_WIDEN=1, 1520 dual-pixel clocks/line). */
#define SP11_DISP_HSYNC_PULSE_CLKS      4u
#define SP11_DISP_HSTART_CLK            0x050u  /* 80 dual-pixel clocks */
#define SP11_DISP_HEND_CLK              0x5EFu  /* 1519 -> 1440 clocks = 2880 px */
#define SP11_DISP_60HZ_VSTART_LINE      1984u
#define SP11_DISP_120HZ_VSTART_LINE     SP11_DISP_120HZ_VSTART

/* mdss_dp3 AHB (+0x000) & AUX (+0x200) register offsets (verified from compat/edp-backlight.h). */
#define SP11_DP3_AHB_INTR_STATUS        0x020u
#define SP11_DP3_AUX_OFF                0x200u
#define SP11_DP3_AUX_HPD_INT_STATUS     0x004u
#define SP11_DP3_AUX_CTRL               0x030u
#define SP11_DP3_AUX_DATA               0x034u
#define SP11_DP3_AUX_TRANS_CTRL         0x038u
#define SP11_DP3_AUX_PHY_INTR_CLEAR     0x04Cu
#define SP11_DP3_AUX_PHY_INTR_STATUS    0x0BCu

#define SP11_DP3_AUX_CTRL_ENABLE        (1u << 0)
#define SP11_DP3_AUX_DATA_READ          (1u << 0)
#define SP11_DP3_AUX_DATA_INDEX_WRITE   (1u << 31)
#define SP11_DP3_AUX_TRANS_GO           (1u << 9)
#define SP11_DP3_INTR_AUX_DONE          (1u << 3)
#define SP11_DP3_INTR_AUX_ERRORS        ((1u << 6) | (1u << 9) | (1u << 12) | (1u << 15) | \
                                         (1u << 18) | (1u << 21) | (1u << 27))
#define SP11_DP3_INTR_AUX_ALL           (SP11_DP3_INTR_AUX_DONE | SP11_DP3_INTR_AUX_ERRORS)
#define SP11_DP3_INTR_STATUS_BITS       0x09249249u
#define SP11_DP3_INTR_MASK_BITS         (SP11_DP3_INTR_STATUS_BITS << 2)
#define SP11_DP3_AUX_PHY_CLEAR_A        0x1Fu
#define SP11_DP3_AUX_PHY_CLEAR_B        0x9Fu
#define SP11_DP3_AUX_MAX_BYTES          16u

/* VESA eDP 1.4b DPCD backlight registers. */
#define SP11_DPCD_EDP_CONFIG_CAP        0x00Du
#define SP11_DPCD_DISP_CTRL_CAP         (1u << 3)
#define SP11_DPCD_EDP_DPCD_REV          0x700u
#define SP11_DPCD_BL_AUX_SET_CAP        (1u << 1)
#define SP11_DPCD_BL_BYTE_COUNT_CAP     (1u << 2)
#define SP11_DPCD_BL_MODE_SET           0x721u
#define SP11_DPCD_BL_BRIGHTNESS_MSB     0x722u
#define SP11_DPCD_BL_NITS_SET           0x734u
#define SP11_DPCD_BL_MODE_MASK          0x03u
#define SP11_DPCD_BL_MODE_DPCD          0x02u
#define SP11_DPCD_PWMGEN_BITS_MASK      0x1Fu
#define SP11_DPCD_BL_FLOOR_PERMILLE     20u

enum sp11_disp_err {
    SP11_DISP_OK          =  0,
    SP11_DISP_ERR_ARG     = -1,
    SP11_DISP_ERR_VERSION = -2,
    SP11_DISP_ERR_INACTIVE = -3,
    SP11_DISP_ERR_GEOM    = -4,
    SP11_DISP_ERR_MODE    = -5,
    SP11_DISP_ERR_AUX_OFF = -6,
    SP11_DISP_ERR_AUX_IO  = -7,
    SP11_DISP_ERR_AUX_CAP = -8,
    SP11_DISP_ERR_TIMEOUT = -9,
};

struct sp11_disp_ops {
    void *ctx;
    uint32_t (*mdss_rd32)(void *ctx, uint32_t off);
    uint32_t (*ctl0_rd32)(void *ctx, uint32_t off);
    void (*ctl0_wr32)(void *ctx, uint32_t off, uint32_t val);
    uint32_t (*intf5_rd32)(void *ctx, uint32_t off);
    void (*intf5_wr32)(void *ctx, uint32_t off, uint32_t val);
    uint32_t (*dp3_rd32)(void *ctx, uint32_t off);
    void (*dp3_wr32)(void *ctx, uint32_t off, uint32_t val);
    void (*delay_us)(void *ctx, uint32_t us);
};

struct sp11_disp_timing_regs {
    uint32_t hsync_ctl;
    uint32_t vsync_period;
    uint32_t disp_v_start;
    uint32_t disp_v_end;
    uint32_t disp_hctl;
    uint32_t vtotal_lines;
    uint32_t refresh_mhz;
};

struct sp11_disp_state {
    struct sp11_disp_ops ops;
    bool     probed;
    bool     aux_capable;
    bool     bl_allow_mode_switch;
    uint32_t hw_version;
    uint32_t current_hz;
    uint32_t current_bl_12bit; /* current raw panel level in [0..bl_max] */
    uint32_t bl_bits;
    uint32_t bl_max;
    uint32_t bl_floor;
    uint32_t bl_last_intr;
    uint32_t bl_caps700;       /* packed DPCD 0x700..0x703 (little-endian bytes) */
    uint32_t bl_regs721_lo;    /* packed DPCD 0x721..0x724 */
    uint32_t bl_regs725_hi;    /* packed DPCD 0x725..0x726 */
    uint32_t bl_regs734;       /* packed DPCD 0x734..0x737 (eDP HDR nits, if readable) */
    int32_t  bl_probe_rc;
    uint8_t  bl_cap00d;
    uint8_t  bl_lsb;
    uint8_t  bl_mode_orig;
};

/* Pure timing encoder for verified 60 Hz (Vtotal=3904) and 120 Hz (Vtotal=1952, Vstart=24). */
int sp11_disp_encode_mode(uint32_t target_hz, struct sp11_disp_timing_regs *out);

/* Read-only pipeline audit verifying DPU 9.2, INTF_5 active, DATABUS_WIDEN=1, CTL_0 routing. */
int sp11_disp_probe(struct sp11_disp_state *st, const struct sp11_disp_ops *ops);

/* Seamlessly switch between 60 Hz and 120 Hz via 5 INTF_5 timing regs + CTL_0 INTF_5 flush. */
int sp11_disp_set_refresh(struct sp11_disp_state *st, uint32_t target_hz);

/* Native DP3_AUX DPCD read/write (1..16 bytes). */
int sp11_dp3_aux_transfer(const struct sp11_disp_ops *ops, bool is_write,
                          uint32_t dpcd_addr, uint8_t *buf, size_t len);

/* Read panel DPCD backlight capabilities (0x00D, 0x700..0x703, 0x721..0x723) without writing. */
int sp11_disp_probe_backlight(struct sp11_disp_state *st);

/* Program 12-bit DPCD PWM backlight (0..4095) on DPCD 0x721..0x723 and verify readback. */
int sp11_disp_set_backlight_12bit(struct sp11_disp_state *st, uint32_t level_12bit);

/* Hamoa APPS_SMMU (0x15000000) Stage-1 4 KiB display scanout window geometry:
 * 4 x 32 MiB slots at IOVA 0x10000000..0x17FFFFFF plus 1 GiB identity blocks
 * covering 0x80000000..0xFFFFFFFF (including SP11 UEFI GOP 0xE4800000). */
#define SP11_DPU_SMMU_WINDOW        UINT32_C(0x10000000)
#define SP11_DPU_SMMU_SLOTS         4u
#define SP11_DPU_SMMU_SLOT_BYTES    (32u << 20)
#define SP11_DPU_SMMU_SLOT_PAGES    (SP11_DPU_SMMU_SLOT_BYTES >> 12)
#define SP11_DPU_SMMU_SLOT_TABLES   (SP11_DPU_SMMU_SLOT_BYTES >> 21)
#define SP11_DPU_SMMU_TABLE_PAGES   (2u + SP11_DPU_SMMU_SLOTS * SP11_DPU_SMMU_SLOT_TABLES)
#define SP11_DPU_SMMU_TABLE_BYTES   (SP11_DPU_SMMU_TABLE_PAGES * 4096u)

/* Initialize the self-referential L1/L2 + identity-mapped GOP + 4-slot L3 pointers. */
bool sp11_dpu_smmu_init_l1(uint64_t *l1, uint64_t table_pa);

/* Populate one 32 MiB slot's 16 L3 page tables (up to 8192 4 KiB pages).
 * Returns the slot's base IOVA on success, or 0 on any invalid argument/alignment. */
uint32_t sp11_dpu_smmu_map_slot(uint64_t *l1, uint32_t slot,
                                const uint64_t *pages, uint32_t count);

#endif /* SNAP_UNIXNU_SP11_DISPLAY_CORE_H */
