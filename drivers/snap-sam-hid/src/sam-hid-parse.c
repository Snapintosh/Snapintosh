/* SPDX-License-Identifier: MIT */
#include "sam-hid-parse.h"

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
