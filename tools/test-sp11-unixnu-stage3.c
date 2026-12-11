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
#include "sp11_bt_uart14.h"
#include "sp11_display_core.h"
#include "sp11_hw_map.h"
#include "sp11_wcn7850_core.h"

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
        uint8_t b = (d->rx_idx < d->rx_len) ? d->rx_fifo[d->rx_idx++] : 0u;
        return (uint32_t)b << 8;
    }
    return 0u;
}
static void m_dp3_wr(void *ctx, uint32_t off, uint32_t v)
{
    struct mock_dpu *d = (struct mock_dpu *)ctx;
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
        uint8_t cmd = d->tx_fifo[0] & 0xF0u;
        uint32_t addr = (((uint32_t)d->tx_fifo[0] & 0x0Fu) << 16) |
                        ((uint32_t)d->tx_fifo[1] << 8) | d->tx_fifo[2];
        size_t len = (size_t)d->tx_fifo[3] + 1u;
        if (cmd == 0x80u && addr + len <= sizeof(d->dpcd)) {
            for (size_t i = 0u; i < len; i++)
                d->dpcd[addr + i] = d->tx_fifo[4u + i];
            if (d->corrupt_bl_readback && addr == SP11_DPCD_BL_MODE_SET)
                d->dpcd[SP11_DPCD_BL_MODE_SET + 1u] ^= 0xFFu;
        } else if (cmd == 0x90u && addr + len <= sizeof(d->dpcd)) {
            d->rx_len = len;
            for (size_t i = 0u; i < len; i++)
                d->rx_fifo[i] = d->dpcd[addr + i];
        }
        d->ahb_intr = SP11_DP3_INTR_AUX_DONE;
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
    d.dpcd[SP11_DPCD_EDP_CONFIG_CAP] = SP11_DPCD_DISP_CTRL_CAP;
    d.dpcd[SP11_DPCD_EDP_DPCD_REV + 2u] = SP11_DPCD_BL_AUX_SET_CAP | SP11_DPCD_BL_BYTE_COUNT_CAP;
    d.dpcd[SP11_DPCD_BL_MODE_SET] = 0x02u;
    d.dpcd[SP11_DPCD_BL_MODE_SET + 1u] = 0x80u; /* 0x800 = 2048/4095 */

    struct sp11_disp_ops ops = {&d, m_mdss_rd, m_ctl0_rd, m_ctl0_wr, m_intf5_rd, m_intf5_wr, m_dp3_rd, m_dp3_wr, NULL};
    struct sp11_disp_state st;
    assert(sp11_disp_probe(&st, &ops) == SP11_DISP_OK && st.current_hz == 60u);

    /* Seamless 60 -> 120 -> 60 Hz switch with CTL_0 flush verification. */
    assert(sp11_disp_set_refresh(&st, 120u) == SP11_DISP_OK);
    assert(st.current_hz == 120u && d.vp == r120.vsync_period);
    assert(d.ctl_intf_flush == SP11_DPU_CTL0_INTF5_FLUSH && d.ctl_flush == SP11_DPU_CTL0_FLUSH_TRIGGER);
    assert(sp11_disp_set_refresh(&st, 60u) == SP11_DISP_OK && st.current_hz == 60u);

    /* DPCD 12-bit PWM backlight probe + write + negative cases. */
    assert(sp11_disp_probe_backlight(&st) == SP11_DISP_OK && st.current_bl_12bit == 2048u);
    assert(sp11_disp_set_backlight_12bit(&st, 3072u) == SP11_DISP_OK && st.current_bl_12bit == 3072u);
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

int main(void)
{
    test_display_120hz_and_backlight();
    test_adreno_x185_and_thermal();
    test_wcn7850_bt_and_wifi();
    printf("PASS: SP11 Stage 3 Display 120Hz/AUX, Adreno X1-85/TSENS, WCN7850 BT UART14, and Wi-Fi 7 verified\n");
    return 0;
}
