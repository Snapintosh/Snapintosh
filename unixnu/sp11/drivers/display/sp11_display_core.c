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

    /* Native AUX request header: cmd[7:4] (0x8=write, 0x9=read) | addr[19:0], len-1. */
    uint8_t cmd_nibble = is_write ? 0x80u : 0x90u;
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
        if (intr & (SP11_DP3_INTR_AUX_DONE | SP11_DP3_INTR_AUX_ERRORS)) {
            done = true;
            break;
        }
        if (ops->delay_us)
            ops->delay_us(ops->ctx, 50u);
    }

    uint32_t tc = ops->dp3_rd32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_TRANS_CTRL);
    ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_TRANS_CTRL, tc & ~SP11_DP3_AUX_TRANS_GO);

    if (!done)
        return SP11_DISP_ERR_TIMEOUT;
    if ((intr & SP11_DP3_INTR_AUX_ERRORS) || !(intr & SP11_DP3_INTR_AUX_DONE))
        return SP11_DISP_ERR_AUX_IO;

    if (!is_write) {
        ops->dp3_wr32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA,
                      SP11_DP3_AUX_DATA_INDEX_WRITE | SP11_DP3_AUX_DATA_READ);
        (void)ops->dp3_rd32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA); /* dummy prime */
        for (size_t i = 0u; i < len; i++) {
            uint32_t v = ops->dp3_rd32(ops->ctx, SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA);
            buf[i] = (uint8_t)((v >> 8) & 0xFFu);
        }
    }
    return SP11_DISP_OK;
}

int sp11_disp_probe_backlight(struct sp11_disp_state *st)
{
    if (!st || !st->ops.dp3_rd32 || !st->ops.dp3_wr32)
        return SP11_DISP_ERR_ARG;

    st->aux_capable = false;
    uint8_t cfg_cap = 0u;
    int rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_EDP_CONFIG_CAP, &cfg_cap, 1u);
    if (rc != SP11_DISP_OK)
        return rc;
    if (!(cfg_cap & SP11_DPCD_DISP_CTRL_CAP))
        return SP11_DISP_ERR_AUX_CAP;

    uint8_t caps[4] = {0};
    rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_EDP_DPCD_REV, caps, sizeof(caps));
    if (rc != SP11_DISP_OK)
        return rc;
    if (!(caps[2] & SP11_DPCD_BL_AUX_SET_CAP) || !(caps[2] & SP11_DPCD_BL_BYTE_COUNT_CAP))
        return SP11_DISP_ERR_AUX_CAP;

    uint8_t bl[3] = {0};
    rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_BL_MODE_SET, bl, sizeof(bl));
    if (rc != SP11_DISP_OK)
        return rc;

    st->bl_mode_orig = bl[0];
    st->current_bl_12bit = (((uint32_t)bl[1] << 8) | bl[2]) >> 4;
    st->aux_capable = true;
    return SP11_DISP_OK;
}

int sp11_disp_set_backlight_12bit(struct sp11_disp_state *st, uint32_t level_12bit)
{
    if (!st || !st->aux_capable)
        return SP11_DISP_ERR_AUX_CAP;
    if (level_12bit > SP11_DPCD_BL_MAX_12BIT)
        return SP11_DISP_ERR_ARG;

    /* Encode 12-bit PWM left-aligned across DPCD 0x722 (MSB) and 0x723 (LSB). */
    uint16_t raw16 = (uint16_t)(level_12bit << 4);
    uint8_t wr[3] = {
        (uint8_t)((st->bl_mode_orig & (uint8_t)~SP11_DPCD_BL_MODE_MASK) | SP11_DPCD_BL_MODE_DPCD),
        (uint8_t)(raw16 >> 8),
        (uint8_t)(raw16 & 0xFFu),
    };
    int rc = sp11_dp3_aux_transfer(&st->ops, true, SP11_DPCD_BL_MODE_SET, wr, sizeof(wr));
    if (rc != SP11_DISP_OK)
        return rc;

    uint8_t rd[3] = {0};
    rc = sp11_dp3_aux_transfer(&st->ops, false, SP11_DPCD_BL_MODE_SET, rd, sizeof(rd));
    if (rc != SP11_DISP_OK)
        return rc;
    if ((rd[0] & SP11_DPCD_BL_MODE_MASK) != SP11_DPCD_BL_MODE_DPCD ||
        rd[1] != wr[1] || rd[2] != wr[2]) {
        return SP11_DISP_ERR_AUX_IO;
    }

    st->current_bl_12bit = level_12bit;
    return SP11_DISP_OK;
}
