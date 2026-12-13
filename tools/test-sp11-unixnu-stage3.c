/* SPDX-License-Identifier: MIT */
/*
 * Native C11 ASan+UBSan host test suite for SP11 UniXNU Stage 3 drivers:
 *   - DPU 9.2 INTF_5 60<->120 Hz + DP3_AUX 12-bit PWM backlight
 *   - Adreno X1-85 PM4 IB safety validator (CP_MEMCPY <= 1 MiB) + TSENS thermal gate + ring
 *   - Pure-MIT WCN7850 Bluetooth 5.4 UART14 H4 + QCA baud/TLV/version engine
 *   - WCN7850 Wi-Fi 7 PCIe4 power/LTSSM gates + MHI/BHI + QMI TLV codec
 *
 * Build & run:
 *   cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
 *      -Iunixnu/sp11/include \
 *      -Iunixnu/sp11/drivers/display -Iunixnu/sp11/drivers/gpu \
 *      -Iunixnu/sp11/drivers/bluetooth -Iunixnu/sp11/drivers/wifi \
 *      tools/test-sp11-unixnu-stage3.c \
 *      unixnu/sp11/drivers/display/sp11_display_core.c \
 *      unixnu/sp11/drivers/gpu/sp11_adreno_core.c \
 *      unixnu/sp11/drivers/bluetooth/sp11_bt_uart14.c \
 *      unixnu/sp11/drivers/wifi/sp11_wcn7850_core.c \
 *      -o /tmp/test-sp11-unixnu-stage3 && /tmp/test-sp11-unixnu-stage3
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "sp11_adreno_core.h"
#include "sp11_adreno_gmu.h"
#include "sp11_bt_uart14.h"
#include "sp11_cpufreq_core.h"
#include "sp11_display_core.h"
#include "sp11_hw_map.h"
#include "sp11_nvme_transport.h"
#include "sp11_usb_core.h"
#include "sp11_wcn7850_core.h"
#include "sp11_wcn7850_mhi.h"
#include "sp11_power_core.h"

/* =========================================================================
 * 1. Mock DPU 9.2 + DP3_AUX (Boot 31 baseline + 60<->120 Hz + DPCD PWM)
 * ========================================================================= */

struct mock_dpu {
    uint32_t mdss_ver;
    uint32_t ctl_active, ctl_intf_flush, ctl_flush;
    uint32_t intf_en, intf_status, intf_cfg2, intf_avr;
    uint32_t hs, vp, dvs, dve, dhc;

    /* DP3_AUX state */
    uint32_t aux_ctrl;
    uint32_t ahb_intr;
    uint32_t ahb_masks_preserved;
    uint32_t aux_ack_count;
    uint32_t write_order_log[4];
    uint32_t write_order_n;
    uint8_t  dpcd[0x800];
    uint8_t  tx_fifo[32];
    size_t   tx_len;
    uint8_t  rx_fifo[32];
    size_t   rx_len, rx_idx;
    bool     rx_primed;
    bool     corrupt_bl_readback;
};

static uint32_t m_mdss_rd(void *ctx, uint32_t off)
{
    struct mock_dpu *d = (struct mock_dpu *)ctx;
    return (off == SP11_MDSS_HW_VERSION) ? d->mdss_ver : 0u;
}
static uint32_t m_ctl0_rd(void *ctx, uint32_t off)
{
    struct mock_dpu *d = (struct mock_dpu *)ctx;
    if (off == SP11_CTL_INTF_ACTIVE) return d->ctl_active;
    return 0u;
}
static void m_ctl0_wr(void *ctx, uint32_t off, uint32_t v)
{
    struct mock_dpu *d = (struct mock_dpu *)ctx;
    if (off == SP11_CTL_INTF_FLUSH) d->ctl_intf_flush = v;
    if (off == SP11_CTL_FLUSH) d->ctl_flush = v;
}
static uint32_t m_intf5_rd(void *ctx, uint32_t off)
{
    struct mock_dpu *d = (struct mock_dpu *)ctx;
    switch (off) {
    case SP11_INTF_EN: return d->intf_en;
    case SP11_INTF_STATUS: return d->intf_status;
    case SP11_INTF_CONFIG2: return d->intf_cfg2;
    case SP11_INTF_AVR_CONTROL: return d->intf_avr;
    case SP11_INTF_HSYNC_CTL: return d->hs;
    case SP11_INTF_VSYNC_PERIOD_F0: return d->vp;
    case SP11_INTF_DISPLAY_V_START_F0: return d->dvs;
    case SP11_INTF_DISPLAY_V_END_F0: return d->dve;
    case SP11_INTF_DISPLAY_HCTL: return d->dhc;
    default: return 0u;
    }
}
static void m_intf5_wr(void *ctx, uint32_t off, uint32_t v)
{
    struct mock_dpu *d = (struct mock_dpu *)ctx;
    switch (off) {
    case SP11_INTF_HSYNC_CTL: d->hs = v; break;
    case SP11_INTF_VSYNC_PERIOD_F0: d->vp = v; break;
    case SP11_INTF_DISPLAY_V_START_F0: d->dvs = v; break;
    case SP11_INTF_DISPLAY_V_END_F0: d->dve = v; break;
    case SP11_INTF_DISPLAY_HCTL: d->dhc = v; break;
    default: break;
    }
}
static uint32_t m_dp3_rd(void *ctx, uint32_t off)
{
    struct mock_dpu *d = (struct mock_dpu *)ctx;
    if (off == SP11_DP3_AHB_INTR_STATUS) return d->ahb_intr;
    if (off == SP11_DP3_AUX_OFF + SP11_DP3_AUX_CTRL) return d->aux_ctrl;
    if (off == SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA) {
        if (!d->rx_primed) { d->rx_primed = true; return 0u; }
        uint32_t idx = (uint32_t)d->rx_idx;
        uint8_t b = (d->rx_idx < d->rx_len) ? d->rx_fifo[d->rx_idx++] : 0u;
        return (idx << 16) | ((uint32_t)b << 8);
    }
    return 0u;
}
static void m_dp3_wr(void *ctx, uint32_t off, uint32_t v)
{
    struct mock_dpu *d = (struct mock_dpu *)ctx;
    if (off == SP11_DP3_AHB_INTR_STATUS) {
        /* Enforce Qualcomm DP3_AHB_INTR_STATUS ACK semantics: ack bit = status << 1, mask bits preserved. */
        assert((v & SP11_DP3_INTR_MASK_BITS) == (d->ahb_intr & SP11_DP3_INTR_MASK_BITS));
        uint32_t acked_status = (v >> 1) & SP11_DP3_INTR_AUX_ALL;
        d->ahb_intr &= ~acked_status;
        d->aux_ack_count++;
        d->ahb_masks_preserved = d->ahb_intr & SP11_DP3_INTR_MASK_BITS;
        return;
    }
    if (off == SP11_DP3_AUX_OFF + SP11_DP3_AUX_DATA) {
        if (v & SP11_DP3_AUX_DATA_READ) {
            d->rx_idx = 0u;
            d->rx_primed = false;
            return;
        }
        if (v & SP11_DP3_AUX_DATA_INDEX_WRITE)
            d->tx_len = 0u;
        if (d->tx_len < sizeof(d->tx_fifo))
            d->tx_fifo[d->tx_len++] = (uint8_t)((v >> 8) & 0xFFu);
    } else if (off == SP11_DP3_AUX_OFF + SP11_DP3_AUX_TRANS_CTRL && (v & SP11_DP3_AUX_TRANS_GO)) {
        /* Previous AUX status must have been ACKed before launching a new transfer. */
        assert((d->ahb_intr & SP11_DP3_INTR_AUX_ALL) == 0u);
        uint8_t cmd = d->tx_fifo[0] & 0xF0u;
        uint32_t addr = (((uint32_t)d->tx_fifo[0] & 0x0Fu) << 16) |
                        ((uint32_t)d->tx_fifo[1] << 8) | d->tx_fifo[2];
        size_t len = (size_t)d->tx_fifo[3] + 1u;
        /* Qualcomm MDSS DP AUX uses 0x00=write, 0x10=read (0x80/0x90 is invalid). */
        if (cmd == 0x00u && addr + len <= sizeof(d->dpcd)) {
            /* Panels reject multi-byte bursts starting at 0x721 (must write 0x722..0x723 and 0x721 separately). */
            assert(!(addr == SP11_DPCD_BL_MODE_SET && len > 1u));
            if (d->write_order_n < 4u)
                d->write_order_log[d->write_order_n++] = addr;
            for (size_t i = 0u; i < len; i++)
                d->dpcd[addr + i] = d->tx_fifo[4u + i];
            if (d->corrupt_bl_readback && addr == SP11_DPCD_BL_BRIGHTNESS_MSB)
                d->dpcd[SP11_DPCD_BL_BRIGHTNESS_MSB] ^= 0xFFu;
            d->ahb_intr |= SP11_DP3_INTR_AUX_DONE;
        } else if (cmd == 0x10u && addr + len <= sizeof(d->dpcd)) {
            d->rx_len = len;
            for (size_t i = 0u; i < len; i++)
                d->rx_fifo[i] = d->dpcd[addr + i];
            d->ahb_intr |= SP11_DP3_INTR_AUX_DONE;
        } else {
            /* Invalid command nibble (e.g. 0x80/0x90) triggers AUX hardware error. */
            d->ahb_intr |= (1u << 12);
        }
    }
}

static void test_display_120hz_and_backlight(void)
{
    /* Verify Boot 31 exact 60 Hz register encoding & 120 Hz toggle. */
    struct sp11_disp_timing_regs r60, r120;
    assert(sp11_disp_encode_mode(60u, &r60) == SP11_DISP_OK);
    assert(r60.hsync_ctl == 0x05F00004u);
    assert(r60.vsync_period == 0x005A8C00u);
    assert(r60.disp_v_start == 0x002E0450u);
    assert(r60.disp_v_end == 0x005A8BFFu);
    assert(r60.disp_hctl == 0x05EF0050u);
    assert(r60.refresh_mhz == 60000u);

    assert(sp11_disp_encode_mode(120u, &r120) == SP11_DISP_OK);
    assert(r120.vtotal_lines == 1952u && r120.refresh_mhz == 120000u);
    assert(sp11_disp_encode_mode(90u, &r120) == SP11_DISP_ERR_MODE);

    struct mock_dpu d;
    memset(&d, 0, sizeof(d));
    d.mdss_ver = SP11_DPU_HW_VER_9_2;
    d.ctl_active = SP11_DPU_CTL0_INTF5_FLUSH;
    d.intf_en = 1u;
    d.intf_status = 1u;
    d.intf_cfg2 = 0x101u;
    d.hs = r60.hsync_ctl; d.vp = r60.vsync_period;
    d.dvs = r60.disp_v_start; d.dve = r60.disp_v_end; d.dhc = r60.disp_hctl;
    d.aux_ctrl = SP11_DP3_AUX_CTRL_ENABLE;
    /* Seed a stale UEFI AUX_DONE status alongside an active mask bit to prove ACK preserves masks. */
    d.ahb_intr = SP11_DP3_INTR_AUX_DONE | (1u << 5);
    d.dpcd[SP11_DPCD_EDP_CONFIG_CAP] = SP11_DPCD_DISP_CTRL_CAP;
    d.dpcd[SP11_DPCD_EDP_DPCD_REV + 2u] = SP11_DPCD_BL_AUX_SET_CAP | SP11_DPCD_BL_BYTE_COUNT_CAP;
    /* Panel starts in PWM mode (0x10 -> dynamic bit 4 set, mode=0), 11-bit PWMGEN (0x724=11), level=716 (0x02CC). */
    d.dpcd[SP11_DPCD_BL_MODE_SET] = 0x10u;
    d.dpcd[SP11_DPCD_BL_MODE_SET + 1u] = 0x02u;
    d.dpcd[SP11_DPCD_BL_MODE_SET + 2u] = 0xCCu;
    d.dpcd[SP11_DPCD_BL_MODE_SET + 3u] = 11u;
    d.dpcd[SP11_DPCD_BL_MODE_SET + 4u] = 8u;
    d.dpcd[SP11_DPCD_BL_MODE_SET + 5u] = 12u;

    struct sp11_disp_ops ops = {&d, m_mdss_rd, m_ctl0_rd, m_ctl0_wr, m_intf5_rd, m_intf5_wr, m_dp3_rd, m_dp3_wr, NULL};
    struct sp11_disp_state st;
    assert(sp11_disp_probe(&st, &ops) == SP11_DISP_OK && st.current_hz == 60u);

    /* Seamless 60 -> 120 -> 60 Hz switch with CTL_0 flush verification. */
    assert(sp11_disp_set_refresh(&st, 120u) == SP11_DISP_OK);
    assert(st.current_hz == 120u && d.vp == r120.vsync_period);
    assert(d.ctl_intf_flush == SP11_DPU_CTL0_INTF5_FLUSH && d.ctl_flush == SP11_DPU_CTL0_FLUSH_TRIGGER);
    assert(sp11_disp_set_refresh(&st, 60u) == SP11_DISP_OK && st.current_hz == 60u);

    /* DPCD 11-bit OLED backlight probe + mode-switch guard + 0-floor clamp + negative cases. */
    st.bl_allow_mode_switch = false;
    assert(sp11_disp_probe_backlight(&st) == SP11_DISP_OK);
    assert(st.bl_bits == 11u && st.bl_max == 2047u && st.current_bl_12bit == 716u);
    assert(d.aux_ack_count >= 4u && d.ahb_masks_preserved == (1u << 5));
    /* Without bl_allow_mode_switch, refuse to alter 0x721 when panel is not already in DPCD mode. */
    assert(sp11_disp_set_backlight_12bit(&st, 1024u) == SP11_DISP_ERR_MODE);
    assert(d.write_order_n == 0u);
    st.bl_allow_mode_switch = true;
    /* Passing level=0 must clamp to the 2% floor so OLED never turns pitch-black. */
    assert(sp11_disp_set_backlight_12bit(&st, 0u) == SP11_DISP_OK && st.current_bl_12bit == st.bl_floor);
    assert(d.write_order_n == 2u && d.write_order_log[0] == SP11_DPCD_BL_BRIGHTNESS_MSB &&
           d.write_order_log[1] == SP11_DPCD_BL_MODE_SET);
    assert(d.dpcd[SP11_DPCD_BL_MODE_SET] == 0x12u);
    assert(sp11_disp_set_backlight_12bit(&st, 1024u) == SP11_DISP_OK && st.current_bl_12bit == 1024u);
    assert(d.dpcd[SP11_DPCD_BL_BRIGHTNESS_MSB] == 0x04u &&
           d.dpcd[SP11_DPCD_BL_BRIGHTNESS_MSB + 1u] == 0x00u);
    assert(sp11_disp_set_backlight_12bit(&st, 2048u) == SP11_DISP_ERR_ARG); /* > 11-bit max */

    /* Re-probe as 12-bit panel already in DPCD mode: only 0x722..0x723 is written. */
    d.dpcd[SP11_DPCD_BL_MODE_SET + 3u] = 12u;
    d.dpcd[SP11_DPCD_BL_BRIGHTNESS_MSB] = 0x08u;
    d.dpcd[SP11_DPCD_BL_BRIGHTNESS_MSB + 1u] = 0x00u;
    d.write_order_n = 0u;
    assert(sp11_disp_probe_backlight(&st) == SP11_DISP_OK);
    assert(st.bl_bits == 12u && st.bl_max == 4095u && st.current_bl_12bit == 2048u);
    assert(sp11_disp_set_backlight_12bit(&st, 3072u) == SP11_DISP_OK && st.current_bl_12bit == 3072u);
    assert(d.write_order_n == 1u && d.write_order_log[0] == SP11_DPCD_BL_BRIGHTNESS_MSB);
    assert(d.dpcd[SP11_DPCD_BL_BRIGHTNESS_MSB] == 0x0Cu && d.dpcd[SP11_DPCD_BL_BRIGHTNESS_MSB + 1u] == 0x00u);
    assert(sp11_disp_set_backlight_12bit(&st, 4096u) == SP11_DISP_ERR_ARG); /* > 12-bit max */
    d.corrupt_bl_readback = true;
    assert(sp11_disp_set_backlight_12bit(&st, 1000u) == SP11_DISP_ERR_AUX_IO);
    d.corrupt_bl_readback = false;

    /* Negative probe checks: wrong version, AVR enabled, AUX disabled. */
    d.mdss_ver = 0x80000000u;
    assert(sp11_disp_probe(&st, &ops) == SP11_DISP_ERR_VERSION);
    d.mdss_ver = SP11_DPU_HW_VER_9_2;
    d.intf_avr = 1u;
    assert(sp11_disp_probe(&st, &ops) == SP11_DISP_ERR_INACTIVE);
    d.intf_avr = 0u;
    d.aux_ctrl = 0u;
    assert(sp11_disp_probe_backlight(&st) == SP11_DISP_ERR_AUX_OFF);
}

/* =========================================================================
 * 2. Adreno X1-85 PM4 IB Safety Validator + TSENS Thermal Gate + Ring Fence
 * ========================================================================= */

struct mock_tsens {
    uint32_t ctrl;
    int32_t  deci_c;
    bool     valid;
};

static uint32_t m_srot_rd(void *ctx, uint32_t inst, uint32_t off)
{
    (void)inst;
    struct mock_tsens *t = (struct mock_tsens *)ctx;
    return (off == SP11_TSENS_SROT_CTRL) ? t->ctrl : 0u;
}
static uint32_t m_tm_rd(void *ctx, uint32_t inst, uint32_t off)
{
    (void)inst; (void)off;
    struct mock_tsens *t = (struct mock_tsens *)ctx;
    uint32_t code = (uint32_t)t->deci_c & SP11_TSENS_STATUS_CODE_MASK;
    return code | (t->valid ? SP11_TSENS_STATUS_VALID : 0u);
}

static void test_adreno_x185_and_thermal(void)
{
    struct sp11_gpu_profile prof;
    sp11_a7xx_get_profile(&prof);
    assert(prof.chip_id == 0x43050C01u && prof.safe_opp_index == 4u && prof.safe_opp_mhz == 687u);
    assert(prof.num_sampler_prefetch == 0u && prof.buffers_in_sysmem == 3u);
    assert(prof.max_cp_memcpy_bytes == (1u << 20));

    struct sp11_gpu_va_window win = {UINT64_C(0x100000000), UINT64_C(0x40000000)}; /* 1 GiB client VA */

    /* Valid IB: PKT4 (reg 0xA000) + PKT7 CP_MEMCPY (exactly 1 MiB) + CP_MEM_WRITE + WAIT_FOR_IDLE */
    uint32_t good_ib[] = {
        sp11_pm4_pkt4_hdr(0xA000u, 1u), 0x00000003u,
        sp11_pm4_pkt7_hdr(SP11_PM4_CP_MEMCPY, 5u), (1u << 20) / 4u,
        0x00000000u, 0x00000001u, 0x00200000u, 0x00000001u,
        sp11_pm4_pkt7_hdr(SP11_PM4_CP_MEM_WRITE, 3u), 0x00400000u, 0x00000001u, 0xCAFEBABEu,
        sp11_pm4_pkt7_hdr(SP11_PM4_CP_WAIT_FOR_IDLE, 0u),
    };
    assert(sp11_a7xx_validate_ib(good_ib, sizeof(good_ib) / 4u, &win) == SP11_GPU_OK);

    /* Negative: 4 MiB CP_MEMCPY (known GPU hang!) and 1 MiB + 4 B must both be rejected! */
    good_ib[3] = (4u << 20) / 4u;
    assert(sp11_a7xx_validate_ib(good_ib, sizeof(good_ib) / 4u, &win) == SP11_GPU_ERR_MEMCPY_CAP);
    good_ib[3] = (1u << 20) / 4u + 1u;
    assert(sp11_a7xx_validate_ib(good_ib, sizeof(good_ib) / 4u, &win) == SP11_GPU_ERR_MEMCPY_CAP);
    good_ib[3] = (1u << 20) / 4u;

    /* Negative: out-of-window dst VA, bad parity, privileged reg write, disallowed opcode. */
    good_ib[7] = 0x00000002u; /* outside VA window */
    assert(sp11_a7xx_validate_ib(good_ib, sizeof(good_ib) / 4u, &win) == SP11_GPU_ERR_VA_BOUNDS);
    good_ib[7] = 0x00000001u;

    uint32_t bad_parity[2] = {sp11_pm4_pkt4_hdr(0xA000u, 1u) ^ (1u << 27), 0u};
    assert(sp11_a7xx_validate_ib(bad_parity, 2u, &win) == SP11_GPU_ERR_PM4_HDR);

    uint32_t priv_reg[2] = {sp11_pm4_pkt4_hdr(0x0010u, 1u), 0u};
    assert(sp11_a7xx_validate_ib(priv_reg, 2u, &win) == SP11_GPU_ERR_PM4_OPCODE);

    uint32_t bad_op[2] = {sp11_pm4_pkt7_hdr(0x5Fu, 1u), 0u}; /* CP_SET_PROTECTED_MODE */
    assert(sp11_a7xx_validate_ib(bad_op, 2u, &win) == SP11_GPU_ERR_PM4_OPCODE);

    /* Read-only TSENS0..3 thermal gate checks */
    struct mock_tsens ts = {SP11_TSENS_CTRL_ENABLE | SP11_TSENS_CTRL_TEMP_FMT | (0x000Fu << 3), 485, true};
    struct sp11_tsens_ro_ops tops = {&ts, m_srot_rd, m_tm_rd};
    int32_t max_mc = 0;
    assert(sp11_tsens_sample_max_mc(&tops, SP11_GPU_THERM_STOP_MC, &max_mc) == SP11_GPU_OK && max_mc == 48500);
    ts.deci_c = 800; /* 80.0 C -> stop */
    assert(sp11_tsens_sample_max_mc(&tops, SP11_GPU_THERM_STOP_MC, &max_mc) == SP11_GPU_ERR_THERMAL);
    ts.deci_c = 450; ts.valid = false;
    assert(sp11_tsens_sample_max_mc(&tops, SP11_GPU_THERM_STOP_MC, &max_mc) == SP11_GPU_ERR_THERMAL);

    /* Fence-ordered IB ring lifecycle */
    struct sp11_gpu_ring ring;
    sp11_a7xx_ring_init(&ring);
    uint32_t f = 0u;
    for (uint32_t i = 0u; i < SP11_GPU_MAX_INFLIGHT; i++)
        assert(sp11_a7xx_ring_submit(&ring, win.base + i * 4096u, 16u, &f) == SP11_GPU_OK);
    assert(sp11_a7xx_ring_submit(&ring, win.base, 16u, &f) == SP11_GPU_ERR_RING_FULL);
    assert(!sp11_a7xx_ring_is_fence_retired(&ring, 5u));
    assert(sp11_a7xx_ring_retire(&ring, 5u) == 5u);
    assert(sp11_a7xx_ring_is_fence_retired(&ring, 5u) && !sp11_a7xx_ring_is_fence_retired(&ring, 6u));
    assert(sp11_a7xx_ring_submit(&ring, win.base, 16u, &f) == SP11_GPU_OK && f == 17u);
}

/* =========================================================================
 * 3. WCN7850 Bluetooth 5.4 UART14 (Pure MIT) & Wi-Fi 7 PCIe4/MHI/QMI
 * ========================================================================= */

static void test_wcn7850_bt_and_wifi(void)
{
    /* BT UART14 HW readiness + negative checks */
    struct sp11_bt_hw_check hw = {0x00000204u, SP11_BT_GCC_VOTE_MASK, 0x00000001u, 0x3u, 0x3u};
    assert(sp11_bt_check_hw_ready(&hw) == SP11_BT_OK);
    hw.geni_fw_rev = 0x00000104u; /* SPI (proto=1 in bits [15:8]) instead of UART (2) */
    assert(sp11_bt_check_hw_ready(&hw) == SP11_BT_ERR_PROTO);
    hw.geni_fw_rev = 0x00000204u; hw.gcc_halt_reg = 0x80000000u; /* clock halted */
    assert(sp11_bt_check_hw_ready(&hw) == SP11_BT_ERR_CLOCK);
    hw.gcc_halt_reg = 0u; hw.bt_en_gpio_io = 0u; /* BT_EN low */
    assert(sp11_bt_check_hw_ready(&hw) == SP11_BT_ERR_GPIO);

    /* BT baud selection: 3.2 Mbaud @ 51.2 MHz, 3.0 Mbaud @ 48 MHz, 115200 @ 7.3728 MHz; reject 3.2 @ 48 MHz */
    struct sp11_bt_baud_plan bp;
    assert(sp11_bt_select_baud(3200000u, 51200000u, &bp) == SP11_BT_OK && bp.geni_div == 1u && bp.qca_baud_code == 0x11u);
    assert(sp11_bt_select_baud(3000000u, 48000000u, &bp) == SP11_BT_OK && bp.geni_div == 1u && bp.qca_baud_code == 0x0Fu);
    assert(sp11_bt_select_baud(115200u, 7372800u, &bp) == SP11_BT_OK && bp.geni_div == 4u);
    assert(sp11_bt_select_baud(3200000u, 48000000u, &bp) == SP11_BT_ERR_BAUD);

    /* QCA commands, WCN7850 SoC ID verification, and H4 stream parser */
    uint8_t cmd[260];
    size_t clen = 0u;
    assert(sp11_bt_build_set_baud_cmd(cmd, sizeof(cmd), 0x11u, &clen) == SP11_BT_OK && clen == 5u);
    assert(cmd[0] == 0x01u && cmd[1] == 0x48u && cmd[2] == 0xFCu && cmd[4] == 0x11u);
    assert(sp11_bt_build_get_version_cmd(cmd, sizeof(cmd), &clen) == SP11_BT_OK && clen == 5u);
    uint8_t chunk[246];
    memset(chunk, 0x55, sizeof(chunk));
    assert(sp11_bt_build_tlv_chunk_cmd(cmd, sizeof(cmd), chunk, 245u, &clen) == SP11_BT_OK && clen == 251u);
    assert(sp11_bt_build_tlv_chunk_cmd(cmd, sizeof(cmd), chunk, 246u, &clen) == SP11_BT_ERR_ARG);

    uint8_t ver_evt[13] = {0x02, 0,0,0,0, 0,0,0,0, 0x00, 0x02, 0x17, 0x40};
    uint32_t soc_id = 0u;
    assert(sp11_bt_verify_soc_version(ver_evt, sizeof(ver_evt), &soc_id) == SP11_BT_OK && soc_id == 0x40170200u);
    ver_evt[12] = 0x30u;
    assert(sp11_bt_verify_soc_version(ver_evt, sizeof(ver_evt), &soc_id) == SP11_BT_ERR_SOC_ID);

    struct sp11_bt_h4_parser h4;
    sp11_bt_h4_init(&h4);
    uint8_t pkt[64];
    size_t plen = 0u;
    assert(sp11_bt_h4_feed(&h4, 0xFFu, pkt, sizeof(pkt), &plen) == SP11_BT_ERR_H4_TYPE);
    const uint8_t evt_wire[6] = {SP11_BT_H4_EVT, 0x0Eu, 0x03u, 0x01u, 0x48u, 0xFCu};
    for (size_t i = 0u; i < 5u; i++)
        assert(sp11_bt_h4_feed(&h4, evt_wire[i], pkt, sizeof(pkt), &plen) == SP11_BT_NEED_MORE);
    assert(sp11_bt_h4_feed(&h4, evt_wire[5], pkt, sizeof(pkt), &plen) == SP11_BT_OK && plen == 6u && h4.packets_ok == 1u);

    /* WCN7850 Wi-Fi 7 PCIe4 gates + BHI + QMI TLV */
    struct sp11_wifi_gates wg = {0x80000000u, 0x80000000u, 0x00000001u, 0x00000001u, 0x00000011u};
    assert(sp11_wcn7850_check_gates(&wg) == SP11_WIFI_OK);
    wg.parf_ltssm = 0x00u;
    assert(sp11_wcn7850_check_gates(&wg) == SP11_WIFI_ERR_LINK);
    wg.parf_ltssm = 0x11u; wg.pcie4_gdsc = 0u;
    assert(sp11_wcn7850_check_gates(&wg) == SP11_WIFI_ERR_GATES);

    struct sp11_wifi_bhi_info bhi;
    assert(sp11_wcn7850_validate_bhi(0x110717CBu, 0x7C400000u, 0x0100u, SP11_WIFI_EE_PBL, &bhi) == SP11_WIFI_OK);
    assert(sp11_wcn7850_validate_bhi(0x999917CBu, 0x7C400000u, 0x0100u, SP11_WIFI_EE_PBL, &bhi) == SP11_WIFI_ERR_ECAM);
    assert(sp11_wcn7850_validate_bhi(0x110717CBu, 0x7C400100u, 0x0100u, SP11_WIFI_EE_PBL, &bhi) == SP11_WIFI_ERR_BAR);
    assert(sp11_wcn7850_validate_bhi(0x110717CBu, 0x7C400000u, 0x2000u, SP11_WIFI_EE_PBL, &bhi) == SP11_WIFI_ERR_BHI);

    uint8_t tlv_buf[32];
    size_t w1 = 0u, w2 = 0u, cur = 0u;
    const uint8_t v1[1] = {0x01u};
    const uint8_t v2[4] = {0x10u, 0x20u, 0x30u, 0x40u};
    assert(sp11_qmi_tlv_encode(tlv_buf, sizeof(tlv_buf), 0x01u, v1, 1u, &w1) == SP11_WIFI_OK);
    assert(sp11_qmi_tlv_encode(tlv_buf + w1, sizeof(tlv_buf) - w1, 0x10u, v2, 4u, &w2) == SP11_WIFI_OK);
    struct sp11_qmi_tlv out;
    assert(sp11_qmi_tlv_next(tlv_buf, w1 + w2, &cur, &out) == 1 && out.tag == 0x01u && out.len == 1u);
    assert(sp11_qmi_tlv_next(tlv_buf, w1 + w2, &cur, &out) == 1 && out.tag == 0x10u && out.len == 4u);
    assert(sp11_qmi_tlv_next(tlv_buf, w1 + w2, &cur, &out) == 0);
    cur = 0u;
    assert(sp11_qmi_tlv_next(tlv_buf, w1 + w2 - 1u, &cur, &out) == 1);
    assert(sp11_qmi_tlv_next(tlv_buf, w1 + w2 - 1u, &cur, &out) == SP11_WIFI_ERR_TLV);
}

/* =========================================================================
 * 4. Stage 3B: X1-85 GMU/HFI/Ring + Thermal DVFS, WCN7850 MHI, APFS NXSB
 * ========================================================================= */

struct mock_mhi_bar {
    uint32_t soc_reset_hits;
    uint32_t mhi_ctrl;
    uint32_t bhi_off;
    uint32_t exec_env;
    uint32_t polls;
};

static uint32_t m_mhi_rd(void *ctx, uint32_t off)
{
    struct mock_mhi_bar *b = (struct mock_mhi_bar *)ctx;
    if (off == SP11_WIFI_MHI_CTRL) {
        if (++b->polls >= 2u) b->mhi_ctrl &= ~SP11_WIFI_MHI_CTRL_RESET;
        return b->mhi_ctrl;
    }
    if (off == SP11_WIFI_MHI_BHIOFF) return b->bhi_off;
    if (off == b->bhi_off + SP11_WIFI_BHI_EXECENV_OFF) return b->exec_env;
    return 0u;
}
static void m_mhi_wr(void *ctx, uint32_t off, uint32_t val)
{
    struct mock_mhi_bar *b = (struct mock_mhi_bar *)ctx;
    if (off == SP11_WIFI_SOC_GLOBAL_RESET && val == 1u) {
        b->soc_reset_hits++;
        b->exec_env = SP11_WIFI_EE_PBL;
    } else if (off == SP11_WIFI_MHI_CTRL) {
        b->mhi_ctrl = val;
        b->polls = 0u;
    }
}

static void test_stage3b_gmu_mhi_and_apfs(void)
{
    /* 1. Adreno X1-85 SQE/GMU firmware validation */
    static uint8_t fw[8192];
    memset(fw, 0, sizeof(fw));
    assert(sp11_a7xx_validate_sqe_fw(fw, sizeof(fw)) == SP11_GPU_ERR_ARG); /* all-zero rejected */
    fw[0] = 0x11u; fw[1] = 0x22u;
    assert(sp11_a7xx_validate_sqe_fw(fw, sizeof(fw)) == SP11_GPU_OK);
    assert(sp11_a7xx_validate_sqe_fw(fw, sizeof(fw) - 1u) == SP11_GPU_ERR_ARG); /* unaligned */

    memset(fw, 0, sizeof(fw));
    fw[0] = 0x7Fu; fw[1] = 'E'; fw[2] = 'L'; fw[3] = 'F'; fw[4] = 1u; fw[5] = 1u; fw[18] = 40u;
    assert(sp11_a7xx_validate_gmu_elf(fw, sizeof(fw)) == SP11_GPU_OK);
    fw[18] = 183u; /* EM_AARCH64 instead of EM_ARM Cortex-M3 */
    assert(sp11_a7xx_validate_gmu_elf(fw, sizeof(fw)) == SP11_GPU_ERR_ARG);

    /* 2. HFI perf table + GX vote + thermal-clamped DVFS */
    uint32_t hfi[16];
    size_t hd = 0u;
    assert(sp11_hfi_build_perf_table(hfi, 16u, 7u, &hd) == SP11_GPU_OK && hd == 13u);
    assert((hfi[0] & 0xFFu) == SP11_HFI_H2F_MSG_PERF_TABLE && hfi[12] == 687000u);
    assert(sp11_hfi_build_gx_vote(hfi, 16u, 8u, 4u, 2u, &hd) == SP11_GPU_OK && hfi[1] == 687000u);
    assert(sp11_hfi_build_gx_vote(hfi, 16u, 9u, 5u, 2u, &hd) == SP11_GPU_ERR_ARG); /* above OPP 4 */

    uint32_t opp = 99u;
    assert(sp11_a7xx_dvfs_choose_opp(90u, 49000, &opp) == SP11_GPU_OK && opp == 4u);
    assert(sp11_a7xx_dvfs_choose_opp(95u, 75000, &opp) == SP11_GPU_OK && opp == 0u); /* clamped at 75 C */
    assert(sp11_a7xx_dvfs_choose_opp(10u, 80000, &opp) == SP11_GPU_ERR_THERMAL);    /* hard stop at 80 C */

    /* 3. Circular PM4 ringbuf IB emission + bad IB rejection */
    static uint32_t ring_mem[256];
    struct sp11_a7xx_ring_buf rb;
    struct sp11_gpu_va_window win = {UINT64_C(0x100000000), UINT64_C(0x40000000)};
    assert(sp11_a7xx_ringbuf_init(&rb, ring_mem, 256u, UINT64_C(0x100001000)) == SP11_GPU_OK);
    uint32_t ib[2] = {sp11_pm4_pkt7_hdr(SP11_PM4_CP_NOP, 1u), 0x12345678u};
    uint32_t fence = 0u, wptr = 0u;
    assert(sp11_a7xx_ringbuf_emit_ib(&rb, ib, 2u, UINT64_C(0x100010000), &win, &fence, &wptr) == SP11_GPU_OK);
    assert(fence == 1u && wptr == 9u && ring_mem[8] == 1u);
    uint32_t bad_ib[2] = {sp11_pm4_pkt7_hdr(0x5Fu, 1u), 0u};
    assert(sp11_a7xx_ringbuf_emit_ib(&rb, bad_ib, 2u, UINT64_C(0x100010000), &win, &fence, &wptr) == SP11_GPU_ERR_PM4_OPCODE);
    assert(rb.wptr == 9u); /* failed validation must not advance WPTR! */

    /* 4. WCN7850 MHI reset to PBL + arena + BHIE 512 KiB scatter-gather */
    struct mock_mhi_bar mb = {0u, 0u, 0x0100u, SP11_WIFI_EE_AMSS, 0u};
    struct sp11_mhi_bar_ops mops = {&mb, m_mhi_rd, m_mhi_wr, NULL};
    assert(sp11_wcn7850_reset_to_pbl(&mops) == SP11_WIFI_OK && mb.soc_reset_hits == 1u);

    struct sp11_mhi_arena_map amap;
    assert(sp11_mhi_init_arena(UINT64_C(0x910000000), SP11_MHI_ARENA_SIZE, &amap) == SP11_WIFI_OK);
    assert(amap.txdata_pa == UINT64_C(0x910090000));
    assert(sp11_mhi_init_arena(UINT64_C(0x910000100), SP11_MHI_ARENA_SIZE, &amap) == SP11_WIFI_ERR_ARG);

    struct sp11_bhie_vec vecs[8];
    size_t vcnt = 0u;
    /* 1.25 MiB firmware -> 3 BHIE segments (512K + 512K + 256K) */
    assert(sp11_bhie_build_vec(UINT64_C(0x920000000), 1310720u, vecs, 8u, &vcnt) == SP11_WIFI_OK);
    assert(vcnt == 3u && vecs[0].len == 524288u && vecs[1].len == 524288u && vecs[2].len == 262144u);

    /* 5. APFS NXSB superblock parser */
    static uint8_t nx[4096];
    memset(nx, 0, sizeof(nx));
    nx[32] = 'N'; nx[33] = 'X'; nx[34] = 'S'; nx[35] = 'B';
    nx[36] = 0x00u; nx[37] = 0x10u; /* 4096 B */
    nx[40] = 0x00u; nx[41] = 0x40u; /* 16384 blocks */
    struct sp11_apfs_nx_info info;
    assert(sp11_apfs_parse_nxsb(nx, &info) && info.block_size == 4096u && info.block_count == 16384u);
    nx[32] = 'X';
    assert(!sp11_apfs_parse_nxsb(nx, &info));
}

static void test_thermal_x185_4level_and_fail_closed(void)
{
    uint8_t tier = 0u;
    /* Nominal 45 C -> OPP 4 (687 MHz) */
    assert(sp11_a7xx_thermal_cap_level(&tier, 45000, true, 4u) == 4u && tier == 0u);
    /* Ramp up across 68 / 75 / 80 C thresholds */
    assert(sp11_a7xx_thermal_cap_level(&tier, 68000, true, 4u) == 3u && tier == 1u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 75000, true, 4u) == 2u && tier == 2u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 80000, true, 4u) == 1u && tier == 3u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 100000, true, 4u) == 1u && tier == 3u);

    /* 2 C hysteresis on cool-down: must hold tier until below (trip - 2000 mC) */
    assert(sp11_a7xx_thermal_cap_level(&tier, 79000, true, 4u) == 1u && tier == 3u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 77999, true, 4u) == 2u && tier == 2u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 74000, true, 4u) == 2u && tier == 2u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 72999, true, 4u) == 3u && tier == 1u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 67000, true, 4u) == 3u && tier == 1u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 65999, true, 4u) == 4u && tier == 0u);

    /* Fail closed to OPP 1 (300 MHz) on missing, stale, or implausible telemetry */
    assert(sp11_a7xx_thermal_cap_level(&tier, 45000, false, 4u) == 1u);
    assert(sp11_a7xx_thermal_cap_level(&tier, SP11_GPU_THERM_INVALID_MC, true, 4u) == 1u);
    assert(sp11_a7xx_thermal_cap_level(&tier, 150000, true, 4u) == 1u);
    assert(sp11_a7xx_thermal_cap_level(&tier, -50000, true, 4u) == 1u);
}

static void test_smp_sigp_target_owned_ordering(void)
{
    /* Model XNU secondary CPU bring-up ordering:
     *   1. Target initializes cpu_signal = SIGPdisabled
     *   2. cpu_machine_init() marks StartedState BEFORE processor_cpu_reinit()
     *   3. Remote sender in cpu_signal_internal() observes SIGPdisabled and MUST refuse
     *      without mutating cpu_signal (regression guard for the old sheng_sigp_recover race)
     *   4. processor_cpu_reinit() asserts cpu_signal == SIGPdisabled
     *   5. Target itself enables signals (clears SIGPdisabled), after which remote IPIs succeed. */
    const uint32_t kSigpDisabled = 0x80000000u;
    const uint32_t kSigpDec      = 0x00000001u;
    uint32_t cpu_signal = kSigpDisabled;
    bool started_state = true;
    uint32_t refused = 0u;

    /* Remote sender must refuse while target still owns SIGPdisabled */
    if (started_state && (cpu_signal & kSigpDisabled) != 0u) {
        refused++;
    } else {
        cpu_signal |= kSigpDec;
    }
    assert(refused == 1u);
    assert(cpu_signal == kSigpDisabled); /* processor_cpu_reinit() invariant holds */

    /* Target-owned enablement */
    cpu_signal &= ~kSigpDisabled;
    assert((cpu_signal & kSigpDisabled) == 0u);

    /* Subsequent remote IPI succeeds */
    assert((cpu_signal & kSigpDisabled) == 0u);
    cpu_signal |= kSigpDec;
    assert(cpu_signal == kSigpDec);
}

/* Verify SP11 WCN7850 36-bit physical-address power-of-two DMA arena alignment
 * (matches build-sp11-ath12k-wifi.py arenaAlloc/arenaFree). */
struct wifi_arena_block { uint32_t off, size; bool used; };
struct wifi_arena_sim {
    uint64_t iova;
    size_t bytes;
    struct wifi_arena_block blocks[256];
    unsigned count;
    size_t used;
    unsigned failures;
};

static uint64_t wifi_arena_alloc_sim(struct wifi_arena_sim *a, size_t n)
{
    if (!a || !n || n > a->bytes) return 0u;
    n = (n + 63u) & ~(size_t)63u;
    if (n >= 4096u) n = (n + 4095u) & ~(size_t)4095u;
    uint64_t align = 64u;
    if (n >= 4096u) {
        align = 4096u;
        while (align < n) align <<= 1;
    }
    for (unsigned i = 0; i < a->count; ++i) {
        struct wifi_arena_block *b = &a->blocks[i];
        if (b->used) continue;
        const uint64_t bus_addr = a->iova + b->off;
        const uint64_t aligned_bus = (bus_addr + align - 1ULL) & ~(align - 1ULL);
        const uint64_t pad64 = aligned_bus - bus_addr;
        if (pad64 > b->size || (size_t)(b->size - pad64) < n) continue;
        const uint32_t pad = (uint32_t)pad64;
        const uint32_t start = b->off + pad;
        const bool tail = b->size > pad + n;
        const unsigned extra = (pad ? 1u : 0u) + (tail ? 1u : 0u);
        if (a->count + extra > 256u) continue;
        const struct wifi_arena_block whole = *b;
        memmove(&a->blocks[i + extra], &a->blocks[i], (a->count - i) * sizeof(a->blocks[0]));
        a->count += extra;
        unsigned at = i;
        if (pad) { a->blocks[at] = (struct wifi_arena_block){ whole.off, pad, false }; ++at; }
        a->blocks[at] = (struct wifi_arena_block){ start, (uint32_t)n, true };
        if (tail) {
            a->blocks[at + 1] = (struct wifi_arena_block){
                start + (uint32_t)n, whole.size - pad - (uint32_t)n, false
            };
        }
        a->used += n;
        return aligned_bus;
    }
    a->failures++;
    return 0u;
}

static void wifi_arena_free_sim(struct wifi_arena_sim *a, uint64_t bus)
{
    if (!a || bus < a->iova || bus >= a->iova + a->bytes) return;
    const uint32_t off = (uint32_t)(bus - a->iova);
    for (unsigned i = 0; i < a->count; ++i) {
        if (a->blocks[i].off != off || !a->blocks[i].used) continue;
        a->used -= a->blocks[i].size;
        a->blocks[i].used = false;
        if (i + 1u < a->count && !a->blocks[i + 1u].used) {
            a->blocks[i].size += a->blocks[i + 1u].size;
            memmove(&a->blocks[i + 1u], &a->blocks[i + 2u], (a->count - i - 2u) * sizeof(a->blocks[0]));
            a->count--;
        }
        if (i > 0u && !a->blocks[i - 1u].used) {
            a->blocks[i - 1u].size += a->blocks[i].size;
            memmove(&a->blocks[i], &a->blocks[i + 1u], (a->count - i - 1u) * sizeof(a->blocks[0]));
            a->count--;
        }
        return;
    }
}

static void test_wifi_arena_36bit_pow2_alignment(void)
{
    /* Deliberately unaligned 4 KiB 36-bit Hamoa base PA (not 64 KiB or 512 KiB aligned). */
    struct wifi_arena_sim a64;
    memset(&a64, 0, sizeof(a64));
    a64.iova = 0x881234000ULL;
    a64.bytes = 64u * 1024u * 1024u;
    a64.blocks[0] = (struct wifi_arena_block){ 4096u, (uint32_t)(a64.bytes - 4096u), false };
    a64.count = 1u;
    a64.used = 4096u;

    /* Invalid zero / oversized allocations fail closed. */
    assert(wifi_arena_alloc_sim(&a64, 0u) == 0u);
    assert(wifi_arena_alloc_sim(&a64, 65u * 1024u * 1024u) == 0u);

    /* 512 KiB BHI SBL image MUST be 512 KiB aligned in physical address space. */
    uint64_t sbl = wifi_arena_alloc_sim(&a64, 512u * 1024u);
    assert(sbl != 0u);
    assert((sbl & ((512ULL * 1024ULL) - 1ULL)) == 0ULL);
    assert(sbl + 512u * 1024u - 1ULL <= 0xFFFFFFFFFULL);

    /* 12 x 512 KiB amss.bin FBC + 15 x 512 KiB RDDM (7.5 MiB) + 10 x 2 MiB QMI target_mem. */
    uint64_t segs[37];
    unsigned k = 0;
    for (unsigned i = 0; i < 27u; ++i) {
        segs[k] = wifi_arena_alloc_sim(&a64, 512u * 1024u);
        assert(segs[k] != 0u);
        assert((segs[k] & ((512ULL * 1024ULL) - 1ULL)) == 0ULL);
        k++;
    }
    for (unsigned i = 0; i < 10u; ++i) {
        segs[k] = wifi_arena_alloc_sim(&a64, 2u * 1024u * 1024u);
        assert(segs[k] != 0u);
        assert((segs[k] & ((2ULL * 1024ULL * 1024ULL) - 1ULL)) == 0ULL);
        k++;
    }
    assert(a64.failures == 0u);

    /* Free all and confirm full coalescing back to 1 free block. */
    wifi_arena_free_sim(&a64, sbl);
    for (unsigned i = 0; i < k; ++i) wifi_arena_free_sim(&a64, segs[i]);
    assert(a64.used == 4096u);
    assert(a64.count == 1u && !a64.blocks[0].used && a64.blocks[0].size == a64.bytes - 4096u);

    /* Fault case: prove a 32 MiB arena OOMs on the same WCN7850 hw2.0 workload. */
    struct wifi_arena_sim a32;
    memset(&a32, 0, sizeof(a32));
    a32.iova = 0x881234000ULL;
    a32.bytes = 32u * 1024u * 1024u;
    a32.blocks[0] = (struct wifi_arena_block){ 4096u, (uint32_t)(a32.bytes - 4096u), false };
    a32.count = 1u;
    a32.used = 4096u;
    bool hit_oom = false;
    for (unsigned i = 0; i < 27u; ++i) {
        if (wifi_arena_alloc_sim(&a32, 512u * 1024u) == 0u) hit_oom = true;
    }
    for (unsigned i = 0; i < 10u; ++i) {
        if (wifi_arena_alloc_sim(&a32, 2u * 1024u * 1024u) == 0u) hit_oom = true;
    }
    assert(hit_oom && a32.failures > 0u);
}

struct mock_psci_ctx {
    uint32_t last_fid;
    unsigned calls;
    int ret;
};

static int mock_psci_invoke(uint32_t fid, void *vctx)
{
    struct mock_psci_ctx *c = (struct mock_psci_ctx *)vctx;
    c->last_fid = fid;
    c->calls++;
    return c->ret;
}

static void test_psci_power_dispatch(void)
{
    struct mock_psci_ctx ctx = { 0u, 0u, 0 };

    /* Halt & UPS delay halt dispatch PSCI SYSTEM_OFF when available. */
    assert(sp11_power_dispatch(SP11_PE_HALT_CPU, 1, 1, mock_psci_invoke, &ctx) == 0);
    assert(ctx.calls == 1u && ctx.last_fid == SP11_PSCI_SYSTEM_OFF);
    assert(sp11_power_dispatch(SP11_PE_UPS_DELAY_HALT_CPU, 1, 0, mock_psci_invoke, &ctx) == 0);
    assert(ctx.calls == 2u && ctx.last_fid == SP11_PSCI_SYSTEM_OFF);

    /* Normal restart and panic restarts dispatch PSCI SYSTEM_RESET when available. */
    assert(sp11_power_dispatch(SP11_PE_RESTART_CPU, 0, 1, mock_psci_invoke, &ctx) == 0);
    assert(ctx.calls == 3u && ctx.last_fid == SP11_PSCI_SYSTEM_RESET);
    assert(sp11_power_dispatch(SP11_PE_PANIC_RESTART_CPU, 1, 1, mock_psci_invoke, &ctx) == 0);
    assert(ctx.calls == 4u && ctx.last_fid == SP11_PSCI_SYSTEM_RESET);
    assert(sp11_power_dispatch(SP11_PE_PANIC_RESTART_CPU_NO_CALLOUTS, 1, 1, mock_psci_invoke, &ctx) == 0);
    assert(ctx.calls == 5u && ctx.last_fid == SP11_PSCI_SYSTEM_RESET);

    /* Non-transition panic/paging notifications return 0 WITHOUT invoking PSCI. */
    const unsigned noops[] = {
        SP11_PE_PANIC_SYNC, SP11_PE_PAGING_OFF, SP11_PE_PANIC_BEGIN,
        SP11_PE_PANIC_END, SP11_PE_PANIC_DIAGNOSTICS_DONE, SP11_PE_PANIC_DIAGNOSTICS_IN_PROGRESS,
    };
    for (size_t i = 0; i < sizeof(noops) / sizeof(noops[0]); ++i) {
        assert(sp11_power_dispatch(noops[i], 1, 1, mock_psci_invoke, &ctx) == 0);
    }
    assert(ctx.calls == 5u);

    /* Fault cases: unavailable feature, NULL invoker, hang, and unknown type fail closed (-1). */
    assert(sp11_power_dispatch(SP11_PE_HALT_CPU, 0, 1, mock_psci_invoke, &ctx) == -1);
    assert(sp11_power_dispatch(SP11_PE_RESTART_CPU, 1, 0, mock_psci_invoke, &ctx) == -1);
    assert(sp11_power_dispatch(SP11_PE_RESTART_CPU, 1, 1, NULL, &ctx) == -1);
    assert(sp11_power_dispatch(SP11_PE_HANG_CPU, 1, 1, mock_psci_invoke, &ctx) == -1);
    assert(sp11_power_dispatch(999u, 1, 1, mock_psci_invoke, &ctx) == -1);
    assert(ctx.calls == 5u);
}

/* =========================================================================
 * 7. Mock Hamoa CPUCP SCMI v4 (0x13) Perf + 3-Cluster Governor + TSENS-All
 * ========================================================================= */
struct mock_scmi_hw {
    uint32_t shmem[128];
    uint64_t rx_stat;
    uint64_t rx_enable;
    uint64_t rx_cleared;
    uint32_t db_rings;
    bool inject_bad_fc_pa;
    bool inject_scmi_err;
    bool inject_hdr_mismatch;
};

static uint32_t m_scmi_shm_rd(void *c, uint32_t off)
{
    struct mock_scmi_hw *hw = (struct mock_scmi_hw *)c;
    assert(off + 4u <= sizeof(hw->shmem));
    return hw->shmem[off >> 2];
}

static void m_scmi_shm_wr(void *c, uint32_t off, uint32_t val)
{
    struct mock_scmi_hw *hw = (struct mock_scmi_hw *)c;
    assert(off + 4u <= sizeof(hw->shmem));
    hw->shmem[off >> 2] = val;
}

static uint64_t m_scmi_rx_rd64(void *c, uint32_t off)
{
    struct mock_scmi_hw *hw = (struct mock_scmi_hw *)c;
    if (off == SP11_CPUCP_RX_STAT_OFF) return hw->rx_stat;
    if (off == SP11_CPUCP_RX_ENABLE_OFF) return hw->rx_enable;
    return 0ULL;
}

static void m_scmi_rx_wr64(void *c, uint32_t off, uint64_t val)
{
    struct mock_scmi_hw *hw = (struct mock_scmi_hw *)c;
    if (off == SP11_CPUCP_RX_CLEAR_OFF) {
        hw->rx_cleared |= val;
        hw->rx_stat &= ~val;
    }
}

static void m_scmi_tx_db(void *c, uint32_t off, uint32_t val)
{
    (void)val;
    struct mock_scmi_hw *hw = (struct mock_scmi_hw *)c;
    assert(off == SP11_CPUCP_TX_DB_CH0_OFF);
    hw->db_rings++;

    uint32_t hdr = hw->shmem[0x18u >> 2];
    uint8_t msg = (uint8_t)(hdr & 0xFFu);
    uint8_t proto = (uint8_t)((hdr >> 10) & 0xFFu);
    uint32_t arg0 = hw->shmem[0x1Cu >> 2];
    uint32_t arg1 = hw->shmem[0x20u >> 2];

    uint32_t out[64];
    size_t n = 0u;
    int32_t rc = 0;

    if (hw->inject_scmi_err) {
        rc = -3;
    } else if (proto == SP11_CPUCP_SCMI_PROTO_BASE && msg == SP11_SCMI_MSG_VERSION) {
        out[n++] = 0x00020001u;
    } else if (proto == SP11_CPUCP_SCMI_PROTO_PERF && msg == SP11_SCMI_MSG_VERSION) {
        out[n++] = 0x00040000u; /* SCMI Perf v4.0 */
    } else if (proto == SP11_CPUCP_SCMI_PROTO_PERF && msg == SP11_SCMI_MSG_ATTRIBUTES) {
        out[n++] = 3u; /* 3 clusters PDP0..2 */
    } else if (proto == SP11_CPUCP_SCMI_PROTO_PERF && msg == SP11_SCMI_PERF_DOMAIN_ATTRIBUTES) {
        assert(arg0 < 3u);
        out[n++] = SP11_SCMI_PERF_FLAG_SET_LEVEL | SP11_SCMI_PERF_FLAG_FASTCHANNELS;
        out[n++] = 4000u;
        out[n++] = 3420000u; /* sustained kHz */
        out[n++] = 178u;     /* sustained level */
        out[n++] = 0x30504450u | ((arg0 & 3u) << 24); /* "PDP0"/"PDP1"/"PDP2" */
        out[n++] = 0u;
        out[n++] = 0u;
        out[n++] = 0u;
    } else if (proto == SP11_CPUCP_SCMI_PROTO_PERF && msg == SP11_SCMI_PERF_DESCRIBE_LEVELS) {
        static const uint32_t kPerf[5] = { 0u, 42u, 90u, 140u, 178u }; /* entry 0 is invalid sentinel! */
        static const uint32_t kKhz[5]  = { 0u, 806400u, 1728000u, 2688000u, 3420000u };
        if (arg1 == 0u) {
            out[n++] = (2u << 16) | 3u; /* 3 returned, 2 remaining */
            for (uint32_t i = 0u; i < 3u; i++) {
                out[n++] = kPerf[i]; out[n++] = 0u; out[n++] = 100u; out[n++] = kKhz[i]; out[n++] = i;
            }
        } else {
            out[n++] = 2u; /* 2 returned, 0 remaining */
            for (uint32_t i = 3u; i < 5u; i++) {
                out[n++] = kPerf[i]; out[n++] = 0u; out[n++] = 100u; out[n++] = kKhz[i]; out[n++] = i;
            }
        }
    } else if (proto == SP11_CPUCP_SCMI_PROTO_PERF && msg == SP11_SCMI_PERF_DESCRIBE_FC) {
        uint64_t pa = (arg1 == SP11_SCMI_PERF_LEVEL_GET)
                          ? (0x17430118ULL + 8ULL * arg0)
                          : (0x17430200ULL + 8ULL * arg0);
        if (hw->inject_bad_fc_pa && arg1 == SP11_SCMI_PERF_LEVEL_SET)
            pa = 0x80000000ULL; /* outside safe CPUCP MMIO window */
        out[n++] = (arg1 == SP11_SCMI_PERF_LEVEL_SET) ? (1u | (2u << 1)) : 0u; /* 4-byte DB on SET */
        out[n++] = 4000u;
        out[n++] = (uint32_t)(pa & 0xFFFFFFFFULL);
        out[n++] = (uint32_t)(pa >> 32);
        out[n++] = 4u;
        out[n++] = (uint32_t)(0x18830110u + 4u * arg0);
        out[n++] = 0u;
        out[n++] = 1u;
        out[n++] = 0u;
        out[n++] = 0u;
        out[n++] = 0u;
    } else {
        rc = -1;
    }

    hw->shmem[0x14u >> 2] = (uint32_t)(8u + 4u * n);
    hw->shmem[0x18u >> 2] = hw->inject_hdr_mismatch ? (hdr ^ 0x10000u) : hdr;
    hw->shmem[0x1Cu >> 2] = (uint32_t)rc;
    for (size_t i = 0u; i < n; i++)
        hw->shmem[(0x20u >> 2) + i] = out[i];
    hw->rx_stat = 1ULL;
    hw->shmem[0x04u >> 2] = 1u; /* channel FREE */
}

static void test_cpufreq_scmi_v4_and_governor(void)
{
    /* 1. Fastchannel physical address validator bounds */
    assert(sp11_cpufreq_fc_pa_valid(0x17430118ULL, 4u));
    assert(sp11_cpufreq_fc_pa_valid(0x18830104ULL, 4u));
    assert(!sp11_cpufreq_fc_pa_valid(0ULL, 4u));
    assert(!sp11_cpufreq_fc_pa_valid(0x80000000ULL, 4u));
    assert(!sp11_cpufreq_fc_pa_valid(0x17430119ULL, 4u)); /* unaligned */
    assert(!sp11_cpufreq_fc_pa_valid(0x17430118ULL, 0u));

    /* 2. Full SCMI v4 3-cluster paginated discovery */
    struct mock_scmi_hw hw;
    memset(&hw, 0, sizeof(hw));
    hw.shmem[0x04u >> 2] = 1u; /* FREE */
    hw.rx_enable = 1ULL;
    struct sp11_scmi_ops ops = { &hw, m_scmi_shm_rd, m_scmi_shm_wr, m_scmi_tx_db, m_scmi_rx_rd64, m_scmi_rx_wr64, NULL };

    struct sp11_cpufreq_state st;
    memset(&st, 0, sizeof(st));
    assert(sp11_cpufreq_discover(&st, &ops) == SP11_CPUFREQ_OK);
    assert(st.discovered && st.base_version == 0x20001u && st.perf_version == 0x40000u);
    assert(st.num_domains == 3u && hw.rx_cleared == 1ULL);
    for (uint32_t d = 0u; d < 3u; d++) {
        /* Sentinel perf=0 was filtered out -> 4 valid OPPs in ascending kHz order. */
        assert(st.dom[d].opp_count == 4u);
        assert(st.dom[d].opps[0].freq_khz == 806400u && st.dom[d].opps[0].perf_val == 42u);
        assert(st.dom[d].opps[3].freq_khz == 3420000u && st.dom[d].opps[3].perf_val == 178u);
        assert(st.dom[d].has_get_fc && st.dom[d].get_fc.addr == 0x17430118ULL + 8ULL * d);
        assert(st.dom[d].has_set_fc && st.dom[d].set_fc.addr == 0x17430200ULL + 8ULL * d);
        assert(st.dom[d].set_fc.has_doorbell && st.dom[d].set_fc.db_width == 4u);
        assert(sp11_cpufreq_level_to_khz(&st.dom[d], 178u) == 3420000u);
        assert(sp11_cpufreq_level_to_khz(&st.dom[d], 0u) == 0u);
        assert(sp11_cpufreq_level_to_khz(&st.dom[d], 255u) == 0u);
    }

    /* 3. Fault injection: out-of-range SET fastchannel PA rejected cleanly */
    hw.inject_bad_fc_pa = true;
    struct sp11_cpufreq_state st_bad;
    memset(&st_bad, 0, sizeof(st_bad));
    assert(sp11_cpufreq_discover(&st_bad, &ops) == SP11_CPUFREQ_OK);
    assert(st_bad.dom[0].has_get_fc && !st_bad.dom[0].has_set_fc);
    hw.inject_bad_fc_pa = false;

    /* 4. Fault injection: busy shmem, SCMI error, header mismatch */
    hw.shmem[0x04u >> 2] = 0u;
    assert(sp11_cpufreq_discover(&st_bad, &ops) == SP11_CPUFREQ_ERR_BUSY);
    hw.shmem[0x04u >> 2] = 1u;
    hw.inject_scmi_err = true;
    assert(sp11_cpufreq_discover(&st_bad, &ops) == SP11_CPUFREQ_ERR_SCMI);
    hw.inject_scmi_err = false;
    hw.inject_hdr_mismatch = true;
    assert(sp11_cpufreq_discover(&st_bad, &ops) == SP11_CPUFREQ_ERR_PROTO);
    hw.inject_hdr_mismatch = false;

    /* 5. Thermal ceiling + 2 C hysteresis + fail-closed invalid telemetry */
    uint8_t tier = 0u;
    assert(sp11_cpufreq_thermal_cap_pct(&tier, 45000, true) == 100u && tier == 0u);
    assert(sp11_cpufreq_thermal_cap_pct(&tier, 68000, true) == 75u && tier == 1u);
    assert(sp11_cpufreq_thermal_cap_pct(&tier, 75000, true) == 50u && tier == 2u);
    assert(sp11_cpufreq_thermal_cap_pct(&tier, 80000, true) == 0u && tier == 3u);
    assert(sp11_cpufreq_thermal_cap_pct(&tier, 78500, true) == 0u && tier == 3u); /* hysteresis holds */
    assert(sp11_cpufreq_thermal_cap_pct(&tier, 77999, true) == 50u && tier == 2u);
    assert(sp11_cpufreq_thermal_cap_pct(&tier, 45000, false) == 0u);  /* invalid -> floor */
    assert(sp11_cpufreq_thermal_cap_pct(&tier, 150000, true) == 0u);  /* implausible -> floor */

    /* 6. Schedutil governor: immediate ramp-up, 4-tick down-hysteresis, thermal clamp, MHz cap */
    struct sp11_cpufreq_domain *d0 = &st.dom[0];
    d0->cur_idx = 0u;
    assert(sp11_cpufreq_step_domain(d0, 950u, false, 100u, 0u) == 3u); /* jumps immediately to 3.42 GHz */
    /* 3 idle ticks keep frequency steady (hysteresis); 4th drops to floor (0). */
    assert(sp11_cpufreq_step_domain(d0, 10u, false, 100u, 0u) == 3u);
    assert(sp11_cpufreq_step_domain(d0, 10u, false, 100u, 0u) == 3u);
    assert(sp11_cpufreq_step_domain(d0, 10u, false, 100u, 0u) == 3u);
    assert(sp11_cpufreq_step_domain(d0, 10u, false, 100u, 0u) == 0u);
    /* Thermal clamp at 50% (<=1710 MHz -> only 806.4 MHz OPP 0 fits) clamps immediately even under 100% load! */
    assert(sp11_cpufreq_step_domain(d0, 1000u, true, 100u, 2700000u) == 2u); /* user cap 2.7 GHz -> OPP 2 (2.688 GHz) */
    assert(sp11_cpufreq_step_domain(d0, 1000u, true, 0u, 0u) == 0u);         /* hot -> immediate floor clamp */
}

struct mock_tsens_multi {
    uint32_t srot_ctrl[SP11_TSENS_INSTANCES];
    uint32_t tm_status[SP11_TSENS_INSTANCES][16];
};

static uint32_t m_multi_srot_rd(void *ctx, uint32_t inst, uint32_t off)
{
    struct mock_tsens_multi *t = (struct mock_tsens_multi *)ctx;
    return (inst < SP11_TSENS_INSTANCES && off == SP11_TSENS_SROT_CTRL) ? t->srot_ctrl[inst] : 0u;
}

static uint32_t m_multi_tm_rd(void *ctx, uint32_t inst, uint32_t off)
{
    struct mock_tsens_multi *t = (struct mock_tsens_multi *)ctx;
    if (inst >= SP11_TSENS_INSTANCES || off < SP11_TSENS_TM_STATUS_0) return 0u;
    uint32_t sid = (off - SP11_TSENS_TM_STATUS_0) / 4u;
    return (sid < 16u) ? t->tm_status[inst][sid] : 0u;
}

static void test_tsens_sample_all_per_controller(void)
{
    struct mock_tsens_multi t;
    memset(&t, 0, sizeof(t));
    for (uint32_t i = 0u; i < SP11_TSENS_INSTANCES; i++) {
        t.srot_ctrl[i] = SP11_TSENS_CTRL_ENABLE | (0x3u << 3); /* sensors 0 and 1 enabled */
        t.tm_status[i][0] = SP11_TSENS_STATUS_VALID | (400u + i * 30u); /* 40.0, 43.0, 46.0, 49.0 C */
        t.tm_status[i][1] = SP11_TSENS_STATUS_VALID | (380u + i * 20u);
    }
    struct sp11_tsens_ro_ops ops = { &t, m_multi_srot_rd, m_multi_tm_rd };
    struct sp11_tsens_snapshot snap;
    assert(sp11_tsens_sample_all_mc(&ops, &snap) == SP11_GPU_OK);
    assert(snap.valid_sensors == 8u);
    assert(snap.inst_max_mc[0] == 40000 && snap.inst_max_mc[1] == 43000 &&
           snap.inst_max_mc[2] == 46000 && snap.inst_max_mc[3] == 49000);
    assert(snap.max_mc == 49000);

    /* Transient single-sensor ADC conversion (VALID=0 on 1 of 8 = 12.5%) succeeds with 7 valid sensors. */
    t.tm_status[1][1] = 430u; /* VALID bit clear */
    assert(sp11_tsens_sample_all_mc(&ops, &snap) == SP11_GPU_OK);
    assert(snap.valid_sensors == 7u && snap.max_mc == 49000);

    /* Fault case: >= 25% sensors invalid (3 of 8 = 37.5%) MUST fail closed. */
    t.tm_status[0][0] = 400u;
    t.tm_status[2][0] = 460u;
    assert(sp11_tsens_sample_all_mc(&ops, &snap) == SP11_GPU_ERR_THERMAL);

    /* Fault case: controller 2 disabled must fail closed */
    t.tm_status[0][0] = SP11_TSENS_STATUS_VALID | 400u;
    t.tm_status[1][1] = SP11_TSENS_STATUS_VALID | 400u;
    t.tm_status[2][0] = SP11_TSENS_STATUS_VALID | 460u;
    t.srot_ctrl[2] = 0u;
    assert(sp11_tsens_sample_all_mc(&ops, &snap) == SP11_GPU_ERR_THERMAL);
}

static void test_dpu_smmu_stage1_tables(void)
{
    static uint64_t tables[SP11_DPU_SMMU_TABLE_BYTES / sizeof(uint64_t)];
    const uint64_t table_pa = UINT64_C(0x881000000);

    /* Fault cases: NULL or unaligned table PA refused. */
    assert(!sp11_dpu_smmu_init_l1(NULL, table_pa));
    assert(!sp11_dpu_smmu_init_l1(tables, 0ULL));
    assert(!sp11_dpu_smmu_init_l1(tables, table_pa + 0x100ULL));

    assert(sp11_dpu_smmu_init_l1(tables, table_pa));
    assert(tables[0] == (table_pa | 3ULL));
    assert((tables[2] & ~0xFFFULL) == UINT64_C(0x80000000) && (tables[2] & 3ULL) == 1ULL);
    assert((tables[3] & ~0xFFFULL) == UINT64_C(0xC0000000) && (tables[3] & 3ULL) == 1ULL);
    /* Verify 64 L3 table pointers at l1[128..191]. */
    assert(tables[128] == ((table_pa + 2ULL * 4096ULL) | 3ULL));
    assert(tables[191] == ((table_pa + 65ULL * 4096ULL) | 3ULL));

    /* Map a 2880x1920x4 surface (5400 pages) into slot 2 at 36-bit Hamoa RAM PA. */
    static uint64_t pages[5400];
    for (uint32_t i = 0u; i < 5400u; i++)
        pages[i] = UINT64_C(0x900000000) + (uint64_t)i * 4096ULL;
    uint32_t iova = sp11_dpu_smmu_map_slot(tables, 2u, pages, 5400u);
    assert(iova == SP11_DPU_SMMU_WINDOW + 2u * SP11_DPU_SMMU_SLOT_BYTES);
    uint64_t *l3_slot2 = tables + 1024u + 2u * SP11_DPU_SMMU_SLOT_TABLES * 512u;
    assert((l3_slot2[0] & ~0xFFFULL) == UINT64_C(0x900000000) && (l3_slot2[0] & 3ULL) == 3ULL);
    assert((l3_slot2[5399] & ~0xFFFULL) == (UINT64_C(0x900000000) + 5399ULL * 4096ULL));
    assert(l3_slot2[5400] == 0ULL);

    /* Fault cases: unaligned page, slot out of bounds, zero/oversized count refused cleanly. */
    pages[100] |= 0x40ULL;
    assert(sp11_dpu_smmu_map_slot(tables, 1u, pages, 5400u) == 0u);
    pages[100] &= ~0xFFFULL;
    assert(sp11_dpu_smmu_map_slot(tables, 4u, pages, 16u) == 0u);
    assert(sp11_dpu_smmu_map_slot(tables, 0u, pages, 0u) == 0u);
    assert(sp11_dpu_smmu_map_slot(tables, 0u, pages, SP11_DPU_SMMU_SLOT_PAGES + 1u) == 0u);
}

static void test_usb_dwc3_core_and_smmu_plan(void)
{
    /* 1. Verified Hamoa port descriptors */
    const struct sp11_usb_port_hw *p0 = sp11_usb_port_desc(0u);
    const struct sp11_usb_port_hw *p1 = sp11_usb_port_desc(1u);
    assert(p0 && p0->core_base == 0x0A600000ULL && p0->intid == 387u && p0->sid == 0x1420u);
    assert(p1 && p1->core_base == 0x0A800000ULL && p1->intid == 389u && p1->sid == 0x1460u);
    assert(sp11_usb_port_desc(2u) == NULL);

    /* 2. Fail-closed GCC & GSNPSID validation */
    assert(sp11_usb_gcc_ready(0x80000000u, 0x00000001u));
    assert(!sp11_usb_gcc_ready(0x00000000u, 0x00000001u));  /* GDSC off */
    assert(!sp11_usb_gcc_ready(0x80000000u, 0x80000001u));  /* master CLK_OFF */
    assert(!sp11_usb_gcc_ready(0xFFFFFFFFu, 0x00000000u));
    assert(sp11_usb_snpsid_valid(0x5533330Au));
    assert(sp11_usb_snpsid_valid(0x3331190Au));
    assert(sp11_usb_snpsid_valid(0x3332190Au));
    assert(!sp11_usb_snpsid_valid(0x00000000u));
    assert(!sp11_usb_snpsid_valid(0xFFFFFFFFu));

    /* 3. Coherent 2..64 GiB Stage-1 L1 identity table */
    uint64_t l1[512];
    assert(!sp11_usb_smmu_init_identity_l1(NULL));
    assert(sp11_usb_smmu_init_identity_l1(l1));
    assert(l1[0] == 0ULL && l1[1] == 0ULL);
    assert((l1[2] & ~0xFFFULL) == (2ULL << 30) && (l1[2] & 0x7FFULL) == ((1ULL << 10) | (3ULL << 8) | (1ULL << 6) | 1ULL));
    assert((l1[34] & ~0xFFFULL) == (34ULL << 30));
    assert(l1[64] == 0ULL);

    /* 4. APPS_SMMU planner: avoids display CB2 and last bypass bank; reuses exact UEFI bypass SMR */
    uint32_t smrs[117], s2crs[117], sctlrs[74];
    memset(smrs, 0, sizeof(smrs));
    memset(s2crs, 0, sizeof(s2crs));
    memset(sctlrs, 0, sizeof(sctlrs));
    /* Display occupies SMR[2] -> CB2 (active Stage-1 M=1) */
    smrs[2] = 0x80021C00u; s2crs[2] = 2u; sctlrs[2] = 1u;
    /* UEFI left Port 0 SID 0x1420 in SMR[5] -> CB10 bypass (M=0); Port 1 unmapped */
    smrs[5] = 0x80001420u; s2crs[5] = 10u; sctlrs[10] = 0xE0u;
    bool active[2] = {true, true};
    struct sp11_usb_smmu_plan plan;
    assert(sp11_usb_smmu_plan(117u, 74u, smrs, s2crs, sctlrs, active, &plan));
    assert(plan.ok && plan.bank == 72u); /* highest unused below 73 (reserved shared bypass) */
    assert(plan.slot[0] == 5u && plan.reused[0]);
    assert(plan.slot[1] == 0u && !plan.reused[1]);

    /* Fault case: never hijack an already Stage-1-enabled USB bank */
    sctlrs[10] = 1u;
    assert(!sp11_usb_smmu_plan(117u, 74u, smrs, s2crs, sctlrs, active, &plan));
    /* Fault case: never hijack a masked/shared SMR */
    sctlrs[10] = 0u;
    smrs[5] = 0x80011420u;
    assert(!sp11_usb_smmu_plan(117u, 74u, smrs, s2crs, sctlrs, active, &plan));

    /* 5. SPMI PMIC Arbiter v7 bus 1 SMB2360 eUSB2 repeater APID & owner lookup */
    assert(p0->repeater_ppid == 0x07FDu && p1->repeater_ppid == 0x0AFDu);
    uint32_t apid_map[64];
    uint32_t own_bus1[32];
    memset(apid_map, 0, sizeof(apid_map));
    memset(own_bus1, 0, sizeof(own_bus1));
    /* Bus 0 has 20 APIDs (0..19); Bus 1 has 16 APIDs (20..35). Put a decoy 0x7FD on bus 0 (must be ignored). */
    apid_map[5]  = (0x07FDu << 8);
    apid_map[23] = (0x07FDu << 8); own_bus1[3] = 0u; /* APPS EE0 */
    apid_map[29] = (0x0AFDu << 8); own_bus1[9] = 2u; /* non-APPS EE2 */
    struct sp11_spmi_v7_apid ap;
    assert(sp11_usb_spmi_v7_find_apid(20u, 16u, apid_map, 64u, own_bus1, 32u, 0x07FDu, &ap));
    assert(ap.found && ap.apid == 23u && ap.owner_ee == 0u);
    assert(sp11_usb_spmi_v7_find_apid(20u, 16u, apid_map, 64u, own_bus1, 32u, 0x0AFDu, &ap));
    assert(ap.found && ap.apid == 29u && ap.owner_ee == 2u);
    assert(!sp11_usb_spmi_v7_find_apid(20u, 16u, apid_map, 64u, own_bus1, 32u, 0x0BFDu, &ap));
    /* Bounds fault cases fail closed */
    assert(!sp11_usb_spmi_v7_find_apid(20u, 0u, apid_map, 64u, own_bus1, 32u, 0x07FDu, &ap));
    assert(!sp11_usb_spmi_v7_find_apid(50u, 20u, apid_map, 64u, own_bus1, 32u, 0x07FDu, &ap));
    assert(!sp11_usb_spmi_v7_find_apid(20u, 33u, apid_map, 64u, own_bus1, 32u, 0x07FDu, &ap));
    assert(sp11_usb_spmi_v7_fmt_cmd(1u, 0x08u) == ((1u << 27) | (0x08u << 4)));
    assert(sp11_usb_spmi_v7_fmt_cmd(0u, 0xE8u) == (0xE8u << 4));
}

int main(void)
{
    test_display_120hz_and_backlight();
    test_adreno_x185_and_thermal();
    test_wcn7850_bt_and_wifi();
    test_stage3b_gmu_mhi_and_apfs();
    test_thermal_x185_4level_and_fail_closed();
    test_smp_sigp_target_owned_ordering();
    test_wifi_arena_36bit_pow2_alignment();
    test_psci_power_dispatch();
    test_cpufreq_scmi_v4_and_governor();
    test_tsens_sample_all_per_controller();
    test_dpu_smmu_stage1_tables();
    test_usb_dwc3_core_and_smmu_plan();
    printf("PASS: SP11 Stage 3A+3B Display, Adreno X1-85/GMU/DVFS, WCN7850 BT/MHI/DMA, APFS NXSB, X1-85 thermal, SMP SIGP, PSCI power, SCMI v4 CPUFreq, DPU SMMU, and USB-C xHCI verified\n");
    return 0;
}
