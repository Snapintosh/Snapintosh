/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 DPU 9.2 INTF_5 (60 <-> 120 Hz) and DP3_AUX DPCD backlight core.
 * Freestanding C11 (no libc): usable in XNU static archives and host ASan/UBSan tests.
 */
#include "sp11_display_core.h"

int sp11_disp_encode_mode(uint32_t target_hz, struct sp11_disp_timing_regs *out)
{
    if (!out)
        return SP11_DISP_ERR_ARG;

    uint32_t vtotal = 0u, vstart_line = 0u;
    if (target_hz == 60u) {
        vtotal = SP11_DISP_60HZ_VTOTAL;
        vstart_line = SP11_DISP_60HZ_VSTART_LINE;
    } else if (target_hz == 120u) {
        vtotal = SP11_DISP_120HZ_VTOTAL;
        vstart_line = SP11_DISP_120HZ_VSTART_LINE;
    } else {
        return SP11_DISP_ERR_MODE;
    }

    if (vstart_line + SP11_DISP_HEIGHT > vtotal)
        return SP11_DISP_ERR_GEOM;

    uint32_t htotal = SP11_DISP_LINE_CLOCKS;
    uint32_t vend_line = vstart_line + SP11_DISP_HEIGHT - 1u;

    out->hsync_ctl    = (htotal << 16) | SP11_DISP_HSYNC_PULSE_CLKS;
    out->vsync_period = vtotal * htotal;
    out->disp_v_start = vstart_line * htotal + SP11_DISP_HSTART_CLK;
    out->disp_v_end   = vend_line * htotal + SP11_DISP_HEND_CLK;
    out->disp_hctl    = (SP11_DISP_HEND_CLK << 16) | SP11_DISP_HSTART_CLK;
    out->vtotal_lines = vtotal;
    out->refresh_mhz  = sp11_disp_refresh_mhz(vtotal);
    return SP11_DISP_OK;
}

int sp11_disp_probe(struct sp11_disp_state *st, const struct sp11_disp_ops *ops)
{
    if (!st || !ops || !ops->mdss_rd32 || !ops->ctl0_rd32 || !ops->ctl0_wr32 ||
        !ops->intf5_rd32 || !ops->intf5_wr32) {
        return SP11_DISP_ERR_ARG;
    }

    st->ops = *ops;
    st->probed = false;
    st->aux_capable = false;
    st->current_hz = 0u;
    st->current_bl_12bit = 0u;
    st->bl_mode_orig = 0u;

    uint32_t ver = ops->mdss_rd32(ops->ctx, SP11_MDSS_HW_VERSION);
    st->hw_version = ver;
    if ((ver & 0xFFFF0000u) != SP11_DPU_HW_VER_9_2)
        return SP11_DISP_ERR_VERSION;

    uint32_t en = ops->intf5_rd32(ops->ctx, SP11_INTF_EN);
    uint32_t status = ops->intf5_rd32(ops->ctx, SP11_INTF_STATUS);
    uint32_t cfg2 = ops->intf5_rd32(ops->ctx, SP11_INTF_CONFIG2);
    uint32_t avr = ops->intf5_rd32(ops->ctx, SP11_INTF_AVR_CONTROL);
    uint32_t ctl_active = ops->ctl0_rd32(ops->ctx, SP11_CTL_INTF_ACTIVE);

    if (!(en & 1u) || !(status & 1u) || !(cfg2 & 1u) || avr != 0u ||
        !(ctl_active & SP11_DPU_CTL0_INTF5_FLUSH)) {
        return SP11_DISP_ERR_INACTIVE;
    }

    uint32_t hs = ops->intf5_rd32(ops->ctx, SP11_INTF_HSYNC_CTL);
    uint32_t vp = ops->intf5_rd32(ops->ctx, SP11_INTF_VSYNC_PERIOD_F0);
    uint32_t dhc = ops->intf5_rd32(ops->ctx, SP11_INTF_DISPLAY_HCTL);
    uint32_t htotal = hs >> 16;
    uint32_t h_start = dhc & 0xFFFFu;
    uint32_t h_end = dhc >> 16;
    if (htotal != SP11_DISP_LINE_CLOCKS || h_end < h_start ||
        (h_end - h_start + 1u) * 2u != SP11_DISP_WIDTH || (vp % htotal) != 0u) {
        return SP11_DISP_ERR_GEOM;
    }

    uint32_t vtotal = vp / htotal;
    if (vtotal == SP11_DISP_60HZ_VTOTAL)
        st->current_hz = 60u;
    else if (vtotal == SP11_DISP_120HZ_VTOTAL)
        st->current_hz = 120u;
    else
        return SP11_DISP_ERR_GEOM;

    st->probed = true;
    return SP11_DISP_OK;
}

int sp11_disp_set_refresh(struct sp11_disp_state *st, uint32_t target_hz)
{
    if (!st || !st->probed)
        return SP11_DISP_ERR_INACTIVE;

    struct sp11_disp_timing_regs regs;
    int rc = sp11_disp_encode_mode(target_hz, &regs);
    if (rc != SP11_DISP_OK)
        return rc;

    /* Program the 5 timing registers on INTF_5 without tearing down the eDP HBR3 link. */
    st->ops.intf5_wr32(st->ops.ctx, SP11_INTF_HSYNC_CTL, regs.hsync_ctl);
    st->ops.intf5_wr32(st->ops.ctx, SP11_INTF_VSYNC_PERIOD_F0, regs.vsync_period);
    st->ops.intf5_wr32(st->ops.ctx, SP11_INTF_DISPLAY_V_START_F0, regs.disp_v_start);
    st->ops.intf5_wr32(st->ops.ctx, SP11_INTF_DISPLAY_V_END_F0, regs.disp_v_end);
    st->ops.intf5_wr32(st->ops.ctx, SP11_INTF_DISPLAY_HCTL, regs.disp_hctl);

    /* Atomically commit INTF_5 via CTL_0 active flush (CTL_INTF_FLUSH=0x20, CTL_FLUSH=0x80000000). */
    st->ops.ctl0_wr32(st->ops.ctx, SP11_CTL_INTF_FLUSH, SP11_DPU_CTL0_INTF5_FLUSH);
    st->ops.ctl0_wr32(st->ops.ctx, SP11_CTL_FLUSH, SP11_DPU_CTL0_FLUSH_TRIGGER);

    /* Verify VSYNC_PERIOD readback matches the requested mode. */
    if (st->ops.intf5_rd32(st->ops.ctx, SP11_INTF_VSYNC_PERIOD_F0) != regs.vsync_period)
        return SP11_DISP_ERR_GEOM;

    st->current_hz = target_hz;
    return SP11_DISP_OK;
}

static void dp3_aux_ack(const struct sp11_disp_ops *ops, uint32_t status)
{
    /* Acknowledge only AUX status bits (ack bit is status << 1) while preserving
     * every interrupt mask bit (status << 2) and leaving HPD/PLL bits untouched. */
    if (status & SP11_DP3_INTR_AUX_ALL) {
        ops->dp3_wr32(ops->ctx, SP11_DP3_AHB_INTR_STATUS,
                      ((status & SP11_DP3_INTR_AUX_ALL) << 1) |
                      (status & SP11_DP3_INTR_MASK_BITS));
    }
}

int sp11_dp3_aux_transfer(const struct sp11_disp_ops *ops, bool is_write,
                          uint32_t dpcd_addr, uint8_t *buf, size_t len)
{
    if (!ops || !ops->dp3_rd32 || !ops->dp3_wr32 || !buf ||
        len == 0u || len > SP11_DP3_AUX_MAX_BYTES || dpcd_addr > 0xFFFFFu) {
        return SP11_DISP_ERR_ARG;
    }

    uint32_t aux_ctrl = ops->dp3_rd32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_CTRL);
    if (!(aux_ctrl & SP11_DP3_AUX_CTRL_ENABLE))
        return SP11_DISP_ERR_AUX_OFF;

    /* Qualcomm MDSS DP AUX native header (compat/edp-backlight.h, Linux dp_aux.c):
     * hardware adds the native bit (0x80) automatically, so FIFO byte 0 encodes
     * 0x10 for native read and 0x00 for native write in bits [7:4]. */
    uint8_t cmd_nibble = is_write ? 0x00u : 0x10u;
    uint8_t hdr[4] = {
        (uint8_t)(cmd_nibble | ((dpcd_addr >> 16) & 0x0Fu)),
        (uint8_t)((dpcd_addr >> 8) & 0xFFu),
        (uint8_t)(dpcd_addr & 0xFFu),
        (uint8_t)(len - 1u),
    };

    size_t tx_total = is_write ? (4u + len) : 4u;
    for (size_t i = 0u; i < tx_total; i++) {
        uint8_t byte = (i < 4u) ? hdr[i] : buf[i - 4u];
        uint32_t word = ((uint32_t)byte << 8) | (i == 0u ? SP11_DP3_AUX_DATA_INDEX_WRITE : 0u);
        ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA, word);
    }

    ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_TRANS_CTRL, 0u);
    (void)ops->dp3_rd32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_PHY_INTR_STATUS);
    ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_PHY_INTR_CLEAR, SP11_DP3_AUX_PHY_CLEAR_A);
    ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_PHY_INTR_CLEAR, SP11_DP3_AUX_PHY_CLEAR_B);
    ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_PHY_INTR_CLEAR, 0u);
    ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_TRANS_CTRL, SP11_DP3_AUX_TRANS_GO);

    uint32_t intr = 0u;
    bool done = false;
    for (uint32_t iter = 0u; iter < 500u; iter++) {
        intr = ops->dp3_rd32(ops->ctx, SP11_DP3_AHB_INTR_STATUS);
        if (intr & SP11_DP3_INTR_AUX_ALL) {
            done = true;
            break;
        }
        if (ops->delay_us)
            ops->delay_us(ops->ctx, 50u);
    }

    if (done)
        dp3_aux_ack(ops, intr);

    uint32_t tc = ops->dp3_rd32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_TRANS_CTRL);
    ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_TRANS_CTRL, tc & ~SP11_DP3_AUX_TRANS_GO);

    if (!done)
        return SP11_DISP_ERR_TIMEOUT;
    if ((intr & SP11_DP3_INTR_AUX_ERRORS) || !(intr & SP11_DP3_INTR_AUX_DONE))
        return SP11_DISP_ERR_AUX_IO;

    if (!is_write) {
        ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA,
                      SP11_DP3_AUX_DATA_INDEX_WRITE | SP11_DP3_AUX_DATA_READ);
        (void)ops->dp3_rd32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA); /* reply header */
        for (size_t i = 0u; i < len; i++) {
            uint32_t v = ops->dp3_rd32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA);
            if (((v >> 16) & 0xFFu) != i)
                return SP11_DISP_ERR_AUX_IO;
            buf[i] = (uint8_t)((v >> 8) & 0xFFu);
        }
    }
    return SP11_DISP_OK;
}

static int dpcd_pwm_bits(uint8_t count, uint8_t cap_min, uint8_t cap_max, uint8_t lsb, uint32_t *out)
{
    uint32_t n = count & SP11_DPCD_PWMGEN_BITS_MASK;
    uint32_t lo = cap_min & SP11_DPCD_PWMGEN_BITS_MASK;
    uint32_t hi = cap_max & SP11_DPCD_PWMGEN_BITS_MASK;
    if (lo > hi)
        return -1;
    if (n < lo) n = lo;
    if (n > hi) n = hi;
    if (n == 0u || n > 16u || (!lsb && n > 8u))
        return -1;
    *out = n;
    return 0;
}

int sp11_disp_probe_backlight(struct sp11_disp_state *st)
{
    if (!st || !st->ops.dp3_rd32 || !st->ops.dp3_wr32)
        return SP11_DISP_ERR_ARG;

    st->aux_capable = false;
    st->bl_bits = 0u;
    st->bl_max = 0u;
    st->bl_floor = 0u;
    st->bl_lsb = 0u;
    st->bl_cap00d = 0u;
    st->bl_caps700 = 0u;
    st->bl_regs721_lo = 0u;
    st->bl_regs725_hi = 0u;
    st->bl_regs734 = 0u;
    st->bl_last_intr = st->ops.dp3_rd32(st->ops.ctx, SP11_DP3_AHB_INTR_STATUS);
    /* Clear any stale AUX completion/error statuses UEFI left behind before starting. */
    dp3_aux_ack(&st->ops, st->bl_last_intr);

    uint8_t cfg_cap = 0u;
    int rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_EDP_CONFIG_CAP, &cfg_cap, 1u);
    st->bl_last_intr = st->ops.dp3_rd32(st->ops.ctx, SP11_DP3_AHB_INTR_STATUS);
    st->bl_cap00d = cfg_cap;
    if (rc != SP11_DISP_OK) {
        st->bl_probe_rc = rc;
        return rc;
    }
    if (!(cfg_cap & SP11_DPCD_DISP_CTRL_CAP)) {
        st->bl_probe_rc = SP11_DISP_ERR_AUX_CAP;
        return SP11_DISP_ERR_AUX_CAP;
    }

    uint8_t caps[4] = {0};
    rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_EDP_DPCD_REV, caps, sizeof(caps));
    if (rc != SP11_DISP_OK) {
        st->bl_probe_rc = rc;
        return rc;
    }
    st->bl_caps700 = (uint32_t)caps[0] | ((uint32_t)caps[1] << 8) |
                     ((uint32_t)caps[2] << 16) | ((uint32_t)caps[3] << 24);
    if (!(caps[2] & SP11_DPCD_BL_AUX_SET_CAP)) {
        st->bl_probe_rc = SP11_DISP_ERR_AUX_CAP;
        return SP11_DISP_ERR_AUX_CAP;
    }

    uint8_t bl[6] = {0};
    rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_BL_MODE_SET, bl, sizeof(bl));
    if (rc != SP11_DISP_OK) {
        st->bl_probe_rc = rc;
        return rc;
    }
    st->bl_regs721_lo = (uint32_t)bl[0] | ((uint32_t)bl[1] << 8) |
                        ((uint32_t)bl[2] << 16) | ((uint32_t)bl[3] << 24);
    st->bl_regs725_hi = (uint32_t)bl[4] | ((uint32_t)bl[5] << 8);

    /* Opportunistically read VESA eDP 1.4b HDR luminance registers 0x734..0x737 for telemetry. */
    uint8_t nits_raw[4] = {0};
    if (sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_BL_NITS_SET, nits_raw, sizeof(nits_raw)) == SP11_DISP_OK) {
        st->bl_regs734 = (uint32_t)nits_raw[0] | ((uint32_t)nits_raw[1] << 8) |
                         ((uint32_t)nits_raw[2] << 16) | ((uint32_t)nits_raw[3] << 24);
    }

    uint8_t lsb = (caps[2] & SP11_DPCD_BL_BYTE_COUNT_CAP) ? 1u : 0u;
    uint32_t bits = 0u;
    if (dpcd_pwm_bits(bl[3], bl[4], bl[5], lsb, &bits) != 0) {
        /* Fallback only if panel leaves 0x724..0x726 zeroed: match byte count width. */
        bits = lsb ? 12u : 8u;
    }
    uint32_t max_lvl = (1u << bits) - 1u;
    uint32_t floor_lvl = (uint32_t)(((uint64_t)max_lvl * SP11_DPCD_BL_FLOOR_PERMILLE + 999u) / 1000u);
    if (floor_lvl == 0u) floor_lvl = 1u;

    st->bl_mode_orig = bl[0];
    st->bl_lsb = lsb;
    st->bl_bits = bits;
    st->bl_max = max_lvl;
    st->bl_floor = floor_lvl;
    uint32_t cur = lsb ? (((uint32_t)bl[1] << 8) | bl[2]) : (uint32_t)bl[1];
    if (cur > max_lvl) cur = max_lvl;
    st->current_bl_12bit = cur;
    st->aux_capable = true;
    st->bl_probe_rc = SP11_DISP_OK;
    return SP11_DISP_OK;
}

int sp11_disp_set_backlight_12bit(struct sp11_disp_state *st, uint32_t level)
{
    if (!st || !st->aux_capable || st->bl_max == 0u)
        return SP11_DISP_ERR_AUX_CAP;
    if (level > st->bl_max)
        return SP11_DISP_ERR_ARG;

    const bool need_mode_switch = ((st->bl_mode_orig & SP11_DPCD_BL_MODE_MASK) != SP11_DPCD_BL_MODE_DPCD);
    if (need_mode_switch && !st->bl_allow_mode_switch)
        return SP11_DISP_ERR_MODE;

    /* Never write below the 2% floor to an OLED panel so a 0-nit init fade cannot black out the display. */
    uint32_t clamped = (level < st->bl_floor) ? st->bl_floor : level;

    /* Write brightness level (0x722..0x723 right-aligned big-endian) FIRST, then switch
     * 0x721 mode bits to DPCD separately if the panel is not already in DPCD mode
     * (compat/edp-backlight.c: panels reject multi-byte bursts starting at 0x721). */
    uint8_t wr[2] = {0, 0};
    size_t wlen = 1u;
    if (st->bl_lsb) {
        wr[0] = (uint8_t)((clamped >> 8) & 0xFFu);
        wr[1] = (uint8_t)(clamped & 0xFFu);
        wlen = 2u;
    } else {
        wr[0] = (uint8_t)(clamped & 0xFFu);
    }

    int rc = sp11_dp3_aux_transfer(&st->ops, true, SP11_DPCD_BL_BRIGHTNESS_MSB, wr, wlen);
    if (rc != SP11_DISP_OK)
        return rc;

    uint8_t rd[2] = {0, 0};
    rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_BL_BRIGHTNESS_MSB, rd, wlen);
    if (rc != SP11_DISP_OK)
        return rc;
    if (rd[0] != wr[0] || (wlen == 2u && rd[1] != wr[1]))
        return SP11_DISP_ERR_AUX_IO;

    if (need_mode_switch) {
        uint8_t mode = (uint8_t)((st->bl_mode_orig & (uint8_t)~SP11_DPCD_BL_MODE_MASK) |
                                 SP11_DPCD_BL_MODE_DPCD);
        rc = sp11_dp3_aux_transfer(&st->ops, true, SP11_DPCD_BL_MODE_SET, &mode, 1u);
        if (rc != SP11_DISP_OK)
            return rc;
        uint8_t mrd = 0u;
        rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_BL_MODE_SET, &mrd, 1u);
        if (rc != SP11_DISP_OK || (mrd & SP11_DPCD_BL_MODE_MASK) != SP11_DPCD_BL_MODE_DPCD)
            return SP11_DISP_ERR_AUX_IO;
        st->bl_mode_orig = mrd;
    }

    st->current_bl_12bit = clamped;
    return SP11_DISP_OK;
}

bool sp11_dpu_smmu_init_l1(uint64_t *l1, uint64_t table_pa)
{
    if (!l1 || !table_pa || (table_pa & 0xFFFULL) != 0ULL)
        return false;

    for (size_t i = 0u; i < (SP11_DPU_SMMU_TABLE_BYTES / sizeof(uint64_t)); i++)
        l1[i] = 0ULL;

    /* Normal Non-Cacheable (MAIR attr 0 = 0x44), AF=1, AP[1]=1 (EL0/EL1 RW). */
    const uint64_t attrs = (1ULL << 10) | (1ULL << 6);

    /* Self-referential L0/L1 root:
     *   [0] points back to table_pa so both 3-level (L1->L2->L3) and 4-level walks resolve.
     *   [2],[3] identity-map 0x80000000..0xFFFFFFFF (covering SP11 UEFI GOP 0xE4800000).
     *   [128..191] point to the 64 L3 page tables for the 4 x 32 MiB scanout slots. */
    l1[0] = table_pa | 3ULL;
    l1[2] = UINT64_C(0x80000000) | attrs | 1ULL;
    l1[3] = UINT64_C(0xC0000000) | attrs | 1ULL;

    const uint32_t base_idx = SP11_DPU_SMMU_WINDOW >> 21; /* 128 */
    const uint32_t n_tables = SP11_DPU_SMMU_SLOTS * SP11_DPU_SMMU_SLOT_TABLES;
    for (uint32_t t = 0u; t < n_tables; t++)
        l1[base_idx + t] = (table_pa + (uint64_t)(2u + t) * 4096ULL) | 3ULL;

    return true;
}

uint32_t sp11_dpu_smmu_map_slot(uint64_t *l1, uint32_t slot,
                                const uint64_t *pages, uint32_t count)
{
    if (!l1 || slot >= SP11_DPU_SMMU_SLOTS || count == 0u ||
        count > SP11_DPU_SMMU_SLOT_PAGES || !pages)
        return 0u;

    /* Validate every page PA before mutating any live L3 descriptor. */
    for (uint32_t i = 0u; i < count; i++) {
        if (pages[i] == 0ULL || (pages[i] & 0xFFFULL) != 0ULL)
            return 0u;
    }

    const uint64_t attrs = (1ULL << 10) | (1ULL << 6);
    uint64_t *l3 = l1 + 1024u + (size_t)slot * SP11_DPU_SMMU_SLOT_TABLES * 512u;
    for (uint32_t i = 0u; i < SP11_DPU_SMMU_SLOT_PAGES; i++)
        l3[i] = (i < count) ? (pages[i] | attrs | 3ULL) : 0ULL;

    return SP11_DPU_SMMU_WINDOW + slot * SP11_DPU_SMMU_SLOT_BYTES;
}
