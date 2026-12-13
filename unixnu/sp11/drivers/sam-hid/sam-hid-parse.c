/* SPDX-License-Identifier: MIT */
#include "sam-hid-parse.h"
#include "sp11_hw_map.h"

static int has_key(const uint8_t *arr, uint8_t n, uint8_t usage)
{
    for (uint8_t i = 0; i < n; i++)
        if (arr[i] == usage)
            return 1;
    return 0;
}

int sam_kbd_decode(struct sam_kbd_state *st, const uint8_t *report, size_t len,
                   sam_kbd_emit_fn emit, void *ctx)
{
    if (!st || !report || len < 3 || report[0] != 0x01u)
        return -1;

    uint8_t new_mods = report[1];
    uint8_t new_keys[SAM_HID_KBD_MAX_KEYS];
    uint8_t nnew = 0;
    size_t key_bytes = len - 2u;
    if (key_bytes > SAM_HID_KBD_MAX_KEYS)
        key_bytes = SAM_HID_KBD_MAX_KEYS;

    for (size_t i = 0; i < key_bytes; i++) {
        uint8_t u = report[2u + i];
        if (u == 0x01u) /* HID rollover error: ignore whole report */
            return 0;
        if (u >= 0x04u && !has_key(new_keys, nnew, u))
            new_keys[nnew++] = u;
    }

    int transitions = 0;
    /* Key releases first (matches standard HID ordering) */
    for (uint8_t i = 0; i < st->nkeys; i++) {
        if (!has_key(new_keys, nnew, st->keys[i])) {
            if (emit) emit(ctx, SAM_HID_PAGE_KEYBOARD, st->keys[i], 0u);
            transitions++;
        }
    }
    /* Modifier transitions (0xE0..0xE7) */
    uint8_t diff = st->mods ^ new_mods;
    for (uint8_t bit = 0; bit < 8u; bit++) {
        if (diff & (1u << bit)) {
            uint32_t down = (new_mods & (1u << bit)) ? 1u : 0u;
            if (emit) emit(ctx, SAM_HID_PAGE_KEYBOARD, 0xE0u + bit, down);
            transitions++;
        }
    }
    /* Key presses */
    for (uint8_t i = 0; i < nnew; i++) {
        if (!has_key(st->keys, st->nkeys, new_keys[i])) {
            if (emit) emit(ctx, SAM_HID_PAGE_KEYBOARD, new_keys[i], 1u);
            transitions++;
        }
    }

    st->mods = new_mods;
    st->nkeys = nnew;
    for (uint8_t i = 0; i < nnew; i++)
        st->keys[i] = new_keys[i];
    return transitions;
}

void sam_kbd_release_all(struct sam_kbd_state *st, sam_kbd_emit_fn emit, void *ctx)
{
    if (!st)
        return;
    for (uint8_t i = 0; i < st->nkeys; i++)
        if (emit) emit(ctx, SAM_HID_PAGE_KEYBOARD, st->keys[i], 0u);
    for (uint8_t bit = 0; bit < 8u; bit++)
        if (st->mods & (1u << bit))
            if (emit) emit(ctx, SAM_HID_PAGE_KEYBOARD, 0xE0u + bit, 0u);
    st->mods = 0;
    st->nkeys = 0;
}

int sam_ptr_decode(const uint8_t *report, size_t len, sam_ptr_emit_fn emit, void *ctx)
{
    if (!report || len < 4 || report[0] != 0x02u)
        return 0;
    uint32_t buttons = report[1] & 0x07u;
    int32_t dx = (int32_t)(int8_t)report[2];
    int32_t dy = (int32_t)(int8_t)report[3];
    if (emit)
        emit(ctx, dx, dy, buttons);
    return 1;
}

static uint16_t le16_at(const uint8_t *p, size_t off)
{
    return (uint16_t)((uint16_t)p[off] | ((uint16_t)p[off + 1u] << 8));
}

int sam_ptp_decode(struct sam_ptp_state *st, const uint8_t *report, size_t len,
                   sam_ptr_emit_fn ptr_emit, sam_scroll_emit_fn scroll_emit, void *ctx)
{
    if (!st || !report || len < 15u || report[0] != 0x81u)
        return 0;

    uint16_t scan_time = le16_at(report, 11u);
    uint8_t contact_count = report[13] & 0x7Fu;

    uint8_t f0 = report[1];
    uint8_t conf0 = f0 & 1u, tip0 = (f0 >> 1) & 1u, id0 = (f0 >> 2) & 0x3Fu;
    int32_t x0 = (int32_t)le16_at(report, 2u);
    int32_t y0 = (int32_t)le16_at(report, 4u);

    uint8_t f1 = report[6];
    uint8_t conf1 = f1 & 1u, tip1 = (f1 >> 1) & 1u, id1 = (f1 >> 2) & 0x3Fu;
    int32_t x1 = (int32_t)le16_at(report, 7u);
    int32_t y1 = (int32_t)le16_at(report, 9u);

    /* Hybrid continuation packet (extra fingers 3..5) ONLY occurs immediately after a primary
     * packet with contact_count >= 3 and matching scan_time. Any other contact_count == 0 frame
     * means 0 fingers are on the pad and must fall through to reset mode and release buttons. */
    if (contact_count == 0u) {
        if (st->expect_cont > 0u && scan_time == st->cont_scan_time) {
            st->expect_cont--;
            return 1;
        }
        st->expect_cont = 0u;
    } else if (contact_count >= 3u) {
        st->expect_cont = (contact_count > 4u) ? 2u : 1u;
        st->cont_scan_time = scan_time;
    } else {
        st->expect_cont = 0u;
    }

    uint8_t phys_btn = report[14] & 0x07u;
    /* Slot 0 is only valid when contact_count >= 1; Slot 1 is only valid when contact_count >= 2.
     * Reject duplicate contact IDs or uninitialized (0,0) phantom slot-1 entries so stale buffer
     * bytes from prior 2-finger frames never falsely lock 2-finger scroll/right-click mode. */
    uint8_t active0 = (contact_count >= 1u && tip0 && conf0) ? 1u : 0u;
    uint8_t active1 = (contact_count >= 2u && tip1 && conf1 &&
                       !(active0 && id1 == id0) && !(x1 == 0 && y1 == 0)) ? 1u : 0u;

    /* Preserve an active 1-finger click-drag (thumb resting on clickpad while moving primary finger). */
    if (active0 && active1 && st->mode == 1u && (st->prev_buttons & 1u) && (phys_btn & 1u)) {
        if (id0 == st->prev_id0)
            active1 = 0u;
        else if (id1 == st->prev_id0)
            active0 = 0u;
    }

    uint8_t active = active0 + active1;

    if (active >= 2u) {
        int32_t mx = (x0 + x1) / 2;
        int32_t my = (y0 + y1) / 2;
        /* Physical click with 2 fingers down -> secondary (right) click. */
        uint32_t out_btn = (phys_btn & 1u) ? 2u : (uint32_t)(phys_btn & 0x06u);
        if (out_btn != st->prev_buttons) {
            if (ptr_emit)
                ptr_emit(ctx, 0, 0, out_btn);
            st->prev_buttons = (uint8_t)out_btn;
        }
        if (st->mode == 2u && id0 == st->prev_id0 && id1 == st->prev_id1) {
            int32_t dmx = mx - st->prev_x;
            int32_t dmy = my - st->prev_y;
            if (dmx > -400 && dmx < 400 && dmy > -400 && dmy < 400 && (dmx != 0 || dmy != 0)) {
                /* 16.16 fixed-point scroll ticks: ~20 pad units per scroll notch (verified live). */
                int32_t v_fixed = (dmy * 65536) / 20;
                int32_t h_fixed = (dmx * 65536) / 20;
                if (scroll_emit)
                    scroll_emit(ctx, v_fixed, h_fixed);
            }
        }
        st->mode = 2u;
        st->prev_id0 = id0;
        st->prev_id1 = id1;
        st->prev_x = mx;
        st->prev_y = my;
    } else if (active == 1u) {
        int32_t cx = active0 ? x0 : x1;
        int32_t cy = active0 ? y0 : y1;
        uint8_t cid = active0 ? id0 : id1;
        int32_t dx = 0, dy = 0;
        if (st->mode == 1u && cid == st->prev_id0) {
            int32_t raw_dx = cx - st->prev_x;
            int32_t raw_dy = cy - st->prev_y;
            if (raw_dx > -400 && raw_dx < 400 && raw_dy > -400 && raw_dy < 400) {
                dx = (raw_dx * 5) / 4;
                dy = (raw_dy * 5) / 4;
            }
        }
        if (dx != 0 || dy != 0 || phys_btn != st->prev_buttons) {
            if (ptr_emit)
                ptr_emit(ctx, dx, dy, phys_btn);
            st->prev_buttons = phys_btn;
        }
        st->mode = 1u;
        st->prev_id0 = cid;
        st->prev_x = cx;
        st->prev_y = cy;
    } else {
        st->mode = 0u;
        if (phys_btn != st->prev_buttons) {
            if (ptr_emit)
                ptr_emit(ctx, 0, 0, phys_btn);
            st->prev_buttons = phys_btn;
        }
    }
    return 1;
}

static uint32_t le32_at(const uint8_t *p, size_t off)
{
    return (uint32_t)p[off] | ((uint32_t)p[off + 1u] << 8) |
           ((uint32_t)p[off + 2u] << 16) | ((uint32_t)p[off + 3u] << 24);
}

int sam_bat_decode_sta(const uint8_t *data, size_t len, uint8_t *present_out)
{
    if (!data || !present_out || len < 4u)
        return 0;
    uint32_t v = le32_at(data, 0u);
    *present_out = (v & 0x10u) ? 1u : 0u;
    return 1;
}

int sam_bat_decode_bix(const uint8_t *data, size_t len, struct sam_bat_bix *out)
{
    /* ACPI _BIX packed layout (upstream Linux surface_battery.c: 119 bytes). */
    if (!data || !out || len < 33u)
        return 0;
    out->revision          = data[0];
    out->power_unit        = le32_at(data, 1u);
    out->design_cap        = le32_at(data, 5u);
    out->last_full_cap     = le32_at(data, 9u);
    out->design_voltage_mv = le32_at(data, 17u);
    out->cycle_count       = le32_at(data, 29u);
    return 1;
}

int sam_bat_decode_bst(const uint8_t *data, size_t len, struct sam_bat_bst *out)
{
    if (!data || !out || len < 16u)
        return 0;
    out->state              = le32_at(data, 0u);
    out->present_rate       = le32_at(data, 4u);
    out->remaining_cap      = le32_at(data, 8u);
    out->present_voltage_mv = le32_at(data, 12u);
    return 1;
}

int sam_bat_decode_psr(const uint8_t *data, size_t len, uint8_t *ac_online_out)
{
    if (!data || !ac_online_out || len < 4u)
        return 0;
    *ac_online_out = (le32_at(data, 0u) != 0u) ? 1u : 0u;
    return 1;
}

static uint32_t to_mah(uint32_t val, uint32_t unit, uint32_t mv)
{
    if (val == SAM_BAT_UNKNOWN)
        return 0u;
    if (unit == 1u)
        return val;
    /* unit == 0 (mWh): mAh = (mWh * 1000) / mV */
    if (mv == 0u || mv == SAM_BAT_UNKNOWN)
        return 0u;
    return (uint32_t)(((uint64_t)val * 1000ULL + (mv / 2u)) / (uint64_t)mv);
}

void sam_bat_compute_iokit(const struct sam_bat_bix *bix, int have_bix,
                           const struct sam_bat_bst *bst, int have_bst,
                           uint8_t present, uint8_t ac_online,
                           struct sam_bat_iokit *out)
{
    if (!out)
        return;
    out->current_mah = 0u;
    out->max_mah = 0u;
    out->design_mah = 0u;
    out->voltage_mv = 0u;
    out->amperage_ma = 0;
    out->time_remaining_min = -1;
    out->cycle_count = 0u;
    out->pct = 0u;
    out->present = present ? 1u : 0u;
    out->external_connected = ac_online ? 1u : 0u;
    out->is_charging = 0u;
    out->at_warn = 0u;
    out->at_critical = 0u;

    uint32_t unit = have_bix ? bix->power_unit : 0u;
    uint32_t ref_mv = 0u;
    if (have_bix && bix->design_voltage_mv != 0u && bix->design_voltage_mv != SAM_BAT_UNKNOWN)
        ref_mv = bix->design_voltage_mv;
    if (have_bst && bst->present_voltage_mv != 0u && bst->present_voltage_mv != SAM_BAT_UNKNOWN)
        out->voltage_mv = bst->present_voltage_mv;
    else
        out->voltage_mv = ref_mv;

    uint32_t cap_mv = ref_mv ? ref_mv : out->voltage_mv;
    if (have_bix) {
        out->design_mah = to_mah(bix->design_cap, unit, cap_mv);
        uint32_t full_raw = (bix->last_full_cap != 0u && bix->last_full_cap != SAM_BAT_UNKNOWN)
                            ? bix->last_full_cap : bix->design_cap;
        out->max_mah = to_mah(full_raw, unit, cap_mv);
        if (bix->cycle_count != SAM_BAT_UNKNOWN)
            out->cycle_count = bix->cycle_count;
    }

    if (have_bst) {
        out->current_mah = to_mah(bst->remaining_cap, unit, cap_mv);
        if (out->max_mah && out->current_mah > out->max_mah)
            out->current_mah = out->max_mah;
        uint32_t rate_ma = to_mah(bst->present_rate, unit, out->voltage_mv ? out->voltage_mv : cap_mv);
        uint8_t discharging = (bst->state & 1u) ? 1u : 0u;
        uint8_t charging = (bst->state & 2u) ? 1u : 0u;
        out->is_charging = charging;
        out->at_critical = (bst->state & 4u) ? 1u : 0u;
        if (discharging)
            out->amperage_ma = -(int32_t)rate_ma;
        else if (charging)
            out->amperage_ma = (int32_t)rate_ma;
        if (charging)
            out->external_connected = 1u;

        if (out->max_mah > 0u) {
            uint32_t p = (uint32_t)(((uint64_t)out->current_mah * 100ULL + (out->max_mah / 2u)) / (uint64_t)out->max_mah);
            out->pct = p > 100u ? 100u : p;
        }
        if (out->pct <= 10u && discharging)
            out->at_warn = 1u;
        if (out->pct <= 5u && discharging)
            out->at_critical = 1u;

        if (rate_ma > 0u) {
            if (discharging)
                out->time_remaining_min = (int32_t)(((uint64_t)out->current_mah * 60ULL) / (uint64_t)rate_ma);
            else if (charging && out->max_mah > out->current_mah)
                out->time_remaining_min = (int32_t)(((uint64_t)(out->max_mah - out->current_mah) * 60ULL) / (uint64_t)rate_ma);
        }
    }
}

uint32_t sam_s2_rcg2_decode_hz(uint32_t cfg, uint32_t m_reg, uint32_t n_reg)
{
    uint32_t src_sel = (cfg >> 8) & 0x7u;
    uint64_t hz = 0u;
    if (src_sel == 0u)
        hz = 19200000ULL;      /* XO */
    else if (src_sel == 1u)
        hz = 600000000ULL;     /* GPLL0_MAIN */
    else if (src_sel == 6u)
        hz = 300000000ULL;     /* GPLL0_EVEN (GPLL0 / 2) */
    else
        return 0u;

    uint32_t hid = cfg & 0x1Fu;
    if (hid != 0u)
        hz = (hz * 2ULL) / (uint64_t)(hid + 1u);

    if (((cfg >> 12) & 0x3u) != 0u) {
        uint32_t m = m_reg & 0xFFFFu;
        uint32_t n = ((~n_reg) & 0xFFFFu) + m;
        if (n == 0u || m == 0u)
            return 0u;
        hz = (hz * (uint64_t)m) / (uint64_t)n;
    }
    return (hz > 0xFFFFFFFFULL) ? 0u : (uint32_t)hz;
}

int sam_s2_enable_clock_64mhz(const struct sam_s2_clk_ops *ops, struct sam_s2_clk_result *res)
{
    if (!ops || !ops->rd_s2 || !ops->wr_s2 || !ops->rd_vote || !ops->wr_vote || !ops->delay_us || !res)
        return SAM_CLK_ERR_ARGS;

    res->cbcr_before = 0u;
    res->cbcr_after = 0u;
    res->rcg_cfg_after = 0u;
    res->dfs_cmd = 0u;
    res->m_clk_cfg = 0x11u;
    res->voted_here = 0u;
    res->dfs_mode = 0u;
    res->clk_sel = 0u;

    uint32_t vote = ops->rd_vote(ops->ctx, SP11_SAM_GCC_VOTE_OFF);
    uint32_t gpll0_vote = ops->rd_vote(ops->ctx, SP11_SAM_GCC_GPLL0_VOTE_OFF);
    uint32_t cbcr = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_CBCR_OFF);
    uint32_t div = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_DIV_OFF);
    uint32_t dfs = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_DFS_CMD);
    res->cbcr_before = cbcr;
    res->dfs_cmd = dfs;

    if (vote == 0xFFFFFFFFu || gpll0_vote == 0xFFFFFFFFu ||
        cbcr == 0xFFFFFFFFu || div == 0xFFFFFFFFu || dfs == 0xFFFFFFFFu)
        return SAM_CLK_ERR_BUS_FAULT;
    if ((div & 0xFu) != 0u)
        return SAM_CLK_ERR_BAD_DIV;
    if ((gpll0_vote & 1u) == 0u)
        return SAM_CLK_ERR_GPLL0_OFF;

    /* Vote GCC_QUPV3_WRAP0_S2_CLK ON via APCS bit 12 and wait for CBCR CLK_OFF to clear. */
    if ((vote & SP11_SAM_GCC_S2_VOTE_BIT) == 0u) {
        ops->wr_vote(ops->ctx, SP11_SAM_GCC_VOTE_OFF, vote | SP11_SAM_GCC_S2_VOTE_BIT);
        res->voted_here = 1u;
    }
    for (unsigned i = 0u; i < 50u; i++) {
        cbcr = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_CBCR_OFF);
        if ((cbcr & SP11_SAM_GCC_CBCR_CLK_OFF) == 0u)
            break;
        ops->delay_us(ops->ctx, 100u);
    }
    res->cbcr_after = cbcr;
    if ((cbcr & SP11_SAM_GCC_CBCR_CLK_OFF) != 0u) {
        if (res->voted_here) {
            uint32_t cur = ops->rd_vote(ops->ctx, SP11_SAM_GCC_VOTE_OFF);
            ops->wr_vote(ops->ctx, SP11_SAM_GCC_VOTE_OFF, cur & ~SP11_SAM_GCC_S2_VOTE_BIT);
            res->voted_here = 0u;
        }
        return SAM_CLK_ERR_CBCR_TMO;
    }

    if ((dfs & 1u) != 0u) {
        /* DFS RCG: never write RCG M/N/D/CFG; locate an exact 4 Mbaud (64 MHz * k) firmware level. */
        res->dfs_mode = 1u;
        res->rcg_cfg_after = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CFG);
        for (uint8_t lv = 0u; lv < 8u; lv++) {
            uint32_t lcfg = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CMD + 0x1Cu + 4u * lv);
            uint32_t lm   = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CMD + 0x5Cu + 4u * lv);
            uint32_t ln   = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CMD + 0x9Cu + 4u * lv);
            uint32_t hz   = sam_s2_rcg2_decode_hz(lcfg, lm, ln);
            if (hz >= SP11_SAM_UART2_SRC_CLK_HZ && (hz % SP11_SAM_UART2_SRC_CLK_HZ) == 0u) {
                uint32_t eng_div = hz / SP11_SAM_UART2_SRC_CLK_HZ;
                if (eng_div >= 1u && eng_div <= 0xFFFu) {
                    res->clk_sel = lv;
                    res->m_clk_cfg = (eng_div << 4) | 1u;
                    return SAM_CLK_OK;
                }
            }
        }
        return SAM_CLK_ERR_NO_DFS;
    }

    /* Plain RCG (verified live on SP11 in commit a2dc45a): program 64 MHz and latch UPDATE. */
    uint32_t old_cfg = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CFG);
    ops->wr_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_M, SP11_SAM_RCG_M_64MHZ);
    ops->wr_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_N, SP11_SAM_RCG_N_64MHZ);
    ops->wr_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_D, SP11_SAM_RCG_D_64MHZ);
    ops->wr_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CFG,
               (old_cfg & ~SP11_SAM_RCG_CFG_MASK) | SP11_SAM_RCG_CFG_64MHZ);
    ops->wr_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CMD, 1u);
    for (unsigned i = 0u; i < 50u; i++) {
        if ((ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CMD) & 1u) == 0u)
            break;
        ops->delay_us(ops->ctx, 100u);
    }
    res->rcg_cfg_after = ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CFG);
    if ((ops->rd_s2(ops->ctx, SP11_SAM_GCC_S2_RCG_CMD) & 1u) != 0u)
        return SAM_CLK_ERR_RCG_TMO;

    res->m_clk_cfg = (1u << 4) | 1u; /* divider=1, enabled=1 -> 64 MHz / 16 = 4,000,000 baud */
    return SAM_CLK_OK;
}
