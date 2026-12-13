/* SPDX-License-Identifier: MIT */
/* Portable pure-C HID report decoders for Surface Pro 11 Type Cover over SAM UART2.
 * Verified against live SP11 captures (0x045E:0x0C8B keyboard, 0x045E:0x0C8D touchpad). */
#pragma once

#include <stddef.h>
#include <stdint.h>

#define SAM_HID_PAGE_KEYBOARD 0x07u
#define SAM_HID_KBD_MAX_KEYS  10u

struct sam_kbd_state {
    uint8_t mods;
    uint8_t keys[SAM_HID_KBD_MAX_KEYS];
    uint8_t nkeys;
};

typedef void (*sam_kbd_emit_fn)(void *ctx, uint32_t page, uint32_t usage, uint32_t down);
typedef void (*sam_ptr_emit_fn)(void *ctx, int32_t dx, int32_t dy, uint32_t buttons);

/* Decode one SAM keyboard input report (Report ID 0x01: [0x01, mod_mask, key0..key9]).
 * Emits modifier (0xE0..0xE7) and key transitions via `emit`. Returns number of transitions, or -1 if ignored. */
int sam_kbd_decode(struct sam_kbd_state *st, const uint8_t *report, size_t len,
                   sam_kbd_emit_fn emit, void *ctx);

/* Release all currently held keys/modifiers cleanly. */
void sam_kbd_release_all(struct sam_kbd_state *st, sam_kbd_emit_fn emit, void *ctx);

/* Decode one SAM touchpad mouse-emulation report (Report ID 0x02: [0x02, buttons, dx_i8, dy_i8]).
 * Returns 1 if emitted, 0 if ignored. */
int sam_ptr_decode(const uint8_t *report, size_t len, sam_ptr_emit_fn emit, void *ctx);

/* ---- Surface Pro 11 Precision Touchpad (PTP, Report ID 0x81, 19 bytes) ---- */
typedef void (*sam_scroll_emit_fn)(void *ctx, int32_t axis1_fixed, int32_t axis2_fixed);

struct sam_ptp_state {
    uint8_t  mode;          /* 0=none, 1=one-finger cursor, 2=two-finger scroll */
    uint8_t  prev_id0;
    uint8_t  prev_id1;
    uint8_t  prev_buttons;
    uint8_t  expect_cont;
    uint8_t  pad;
    uint16_t cont_scan_time;
    int32_t  prev_x;
    int32_t  prev_y;
};

/* Decode one SAM PTP touchpad input report (Report ID 0x81, 19 bytes: 2 finger slots
 * [conf:1, tip:1, cid:6, x:u16, y:u16], scan_time:u16, contact_count:u8, buttons:u8, ...).
 * 1 finger -> relative cursor movement; 2 fingers -> 16.16 fixed-point scroll + right-click.
 * Returns 1 if handled (Report ID 0x81), 0 if not a PTP report. */
int sam_ptp_decode(struct sam_ptp_state *st, const uint8_t *report, size_t len,
                   sam_ptr_emit_fn ptr_emit, sam_scroll_emit_fn scroll_emit, void *ctx);

/* ---- Surface SAM Battery (TC=0x02, IID=0x01) decoders ---- */
#define SAM_BAT_UNKNOWN 0xFFFFFFFFu

struct sam_bat_bix {
    uint8_t  revision;
    uint32_t power_unit;          /* 0 = mWh, 1 = mAh */
    uint32_t design_cap;
    uint32_t last_full_cap;
    uint32_t design_voltage_mv;
    uint32_t cycle_count;
};

struct sam_bat_bst {
    uint32_t state;               /* bit0=discharging, bit1=charging, bit2=critical */
    uint32_t present_rate;        /* mW (unit=0) or mA (unit=1) */
    uint32_t remaining_cap;       /* mWh (unit=0) or mAh (unit=1) */
    uint32_t present_voltage_mv;
};

struct sam_bat_iokit {
    uint32_t current_mah;
    uint32_t max_mah;
    uint32_t design_mah;
    uint32_t voltage_mv;
    int32_t  amperage_ma;         /* negative when discharging, positive when charging */
    int32_t  time_remaining_min;  /* -1 if unknown */
    uint32_t cycle_count;
    uint32_t pct;                 /* 0..100 */
    uint8_t  present;
    uint8_t  external_connected;
    uint8_t  is_charging;
    uint8_t  at_warn;
    uint8_t  at_critical;
};

/* Decode SAM TC=0x02 CID=0x01 (_STA): 4-byte LE, bit 4 (0x10) = battery present. */
int sam_bat_decode_sta(const uint8_t *data, size_t len, uint8_t *present_out);

/* Decode SAM TC=0x02 CID=0x02 (_BIX): 119-byte ACPI-style extended battery info. */
int sam_bat_decode_bix(const uint8_t *data, size_t len, struct sam_bat_bix *out);

/* Decode SAM TC=0x02 CID=0x03 (_BST): 16-byte ACPI-style dynamic battery state. */
int sam_bat_decode_bst(const uint8_t *data, size_t len, struct sam_bat_bst *out);

/* Decode SAM TC=0x02 CID=0x0D (_PSR): 4-byte LE, non-zero = AC adapter online. */
int sam_bat_decode_psr(const uint8_t *data, size_t len, uint8_t *ac_online_out);

/* Convert SAM _BIX + _BST + _PSR readings into macOS IOPMPowerSource units.
 * Handles both mWh (power_unit==0) and mAh (power_unit==1) and guards unknown/zero values. */
void sam_bat_compute_iokit(const struct sam_bat_bix *bix, int have_bix,
                           const struct sam_bat_bst *bst, int have_bst,
                           uint8_t present, uint8_t ac_online,
                           struct sam_bat_iokit *out);

/* ---- Hamoa GCC_QUPV3_WRAP0_S2 64 MHz engine clock bring-up (4 Mbaud SAM UART2) ---- */
enum sam_s2_clk_err {
    SAM_CLK_OK             =  0,
    SAM_CLK_ERR_ARGS       = -1,
    SAM_CLK_ERR_BUS_FAULT  = -2,
    SAM_CLK_ERR_BAD_DIV    = -3,
    SAM_CLK_ERR_GPLL0_OFF  = -4,
    SAM_CLK_ERR_CBCR_TMO   = -5,
    SAM_CLK_ERR_RCG_TMO    = -6,
    SAM_CLK_ERR_NO_DFS     = -7,
};

struct sam_s2_clk_ops {
    void *ctx;
    uint32_t (*rd_s2)(void *ctx, uint32_t off);
    void (*wr_s2)(void *ctx, uint32_t off, uint32_t val);
    uint32_t (*rd_vote)(void *ctx, uint32_t off);
    void (*wr_vote)(void *ctx, uint32_t off, uint32_t val);
    void (*delay_us)(void *ctx, uint32_t us);
};

struct sam_s2_clk_result {
    uint32_t cbcr_before;
    uint32_t cbcr_after;
    uint32_t rcg_cfg_after;
    uint32_t dfs_cmd;
    uint32_t m_clk_cfg;    /* value for GENI_SER_M_CLK_CFG / GENI_SER_S_CLK_CFG */
    uint8_t  voted_here;
    uint8_t  dfs_mode;
    uint8_t  clk_sel;      /* GENI_CLK_SEL value when dfs_mode == 1 */
};

/* Decode one Hamoa RCG2 (cfg, m, n) triplet into output Hz assuming XO=19.2 MHz, GPLL0=600 MHz. */
uint32_t sam_s2_rcg2_decode_hz(uint32_t cfg, uint32_t m_reg, uint32_t n_reg);

/* Enable GCC_QUPV3_WRAP0_S2_CLK and configure 64 MHz (plain RCG or DFS level select).
 * Never writes RCG M/N/D/CFG when DFS_EN (RCG+0x14 bit 0) is set. Rolls back vote on CBCR timeout. */
int sam_s2_enable_clock_64mhz(const struct sam_s2_clk_ops *ops, struct sam_s2_clk_result *res);
