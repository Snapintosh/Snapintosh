/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa X1E80100) CPUCP SCMI v4 Perf discovery and governor core.
 * Freestanding C11 (zero libc, zero dynamic allocation).
 */
#include "sp11_cpufreq_core.h"

static void mem_zero(void *dst, size_t n)
{
    uint8_t *p = (uint8_t *)dst;
    for (size_t i = 0; i < n; i++)
        p[i] = 0;
}

bool sp11_cpufreq_fc_pa_valid(uint64_t pa, uint32_t size)
{
    if (size == 0u || size > 16u || (pa & 3ULL) != 0ULL)
        return false;
    if (pa < SP11_CPUCP_FC_PA_MIN || pa > SP11_CPUCP_FC_PA_MAX - (uint64_t)size)
        return false;
    return true;
}

int sp11_scmi_xfer(struct sp11_cpufreq_state *st, const struct sp11_scmi_ops *ops,
                   uint8_t protocol, uint8_t message,
                   const uint32_t *tx_words, size_t tx_count,
                   uint32_t *rx_words, size_t rx_cap, size_t *rx_out)
{
    if (!st || !ops || !ops->shm_rd32 || !ops->shm_wr32 || !ops->tx_wr32)
        return SP11_CPUFREQ_ERR_ARG;
    if (tx_count > 0u && !tx_words)
        return SP11_CPUFREQ_ERR_ARG;
    if (4u * tx_count > SP11_CPUCP_SHMEM_SIZE - 28u)
        return SP11_CPUFREQ_ERR_ARG;
    if (rx_out)
        *rx_out = 0u;

    /* ARM SCMI shmem status (+0x04): bit 0 = channel FREE, bit 1 = ERROR. */
    uint32_t status = ops->shm_rd32(ops->ctx, 0x04u);
    if ((status & 1u) == 0u || (status & ~3u) != 0u)
        return SP11_CPUFREQ_ERR_BUSY;

    st->token = (st->token + 1u) & 0x3FFu;
    st->seq++;
    uint32_t header = (uint32_t)message | ((uint32_t)protocol << 10) | (st->token << 18);

    ops->shm_wr32(ops->ctx, 0x04u, 0u);                     /* clear FREE & ERROR */
    ops->shm_wr32(ops->ctx, 0x10u, 0u);                     /* polled completion (flags = 0) */
    ops->shm_wr32(ops->ctx, 0x14u, (uint32_t)(4u + 4u * tx_count));
    ops->shm_wr32(ops->ctx, 0x18u, header);
    for (size_t i = 0u; i < tx_count; i++)
        ops->shm_wr32(ops->ctx, (uint32_t)(0x1Cu + 4u * i), tx_words[i]);

    /* Ring CPUCP TX channel 0 doorbell (32-bit write to tx_base + 0x104). */
    ops->tx_wr32(ops->ctx, SP11_CPUCP_TX_DB_CH0_OFF, st->seq);

    bool done = false;
    for (uint32_t poll = 0u; poll < 500u; poll++) {
        status = ops->shm_rd32(ops->ctx, 0x04u);
        if (status & 3u) {
            done = true;
            break;
        }
        if (ops->delay_us)
            ops->delay_us(ops->ctx, 500u);
    }
    if (!done)
        return SP11_CPUFREQ_ERR_TIMEOUT;

    /* Acknowledge RX mailbox channel 0 if status & enable are set (matches qcom-cpucp-mbox). */
    if (ops->rx_rd64 && ops->rx_wr64) {
        uint64_t rstat = ops->rx_rd64(ops->ctx, SP11_CPUCP_RX_STAT_OFF);
        uint64_t rena = ops->rx_rd64(ops->ctx, SP11_CPUCP_RX_ENABLE_OFF);
        if ((rstat & 1ULL) && (rena & 1ULL))
            ops->rx_wr64(ops->ctx, SP11_CPUCP_RX_CLEAR_OFF, 1ULL);
    }

    if (status & 2u)
        return SP11_CPUFREQ_ERR_PROTO;

    uint32_t reply_len = ops->shm_rd32(ops->ctx, 0x14u);
    uint32_t reply_hdr = ops->shm_rd32(ops->ctx, 0x18u);
    if (reply_hdr != header || reply_len < 8u || reply_len > SP11_CPUCP_SHMEM_SIZE - 24u)
        return SP11_CPUFREQ_ERR_PROTO;

    int32_t scmi_rc = (int32_t)ops->shm_rd32(ops->ctx, 0x1Cu);
    if (scmi_rc != 0)
        return SP11_CPUFREQ_ERR_SCMI;

    size_t avail_words = (size_t)((reply_len - 8u) / 4u);
    size_t copy_n = (avail_words < rx_cap) ? avail_words : rx_cap;
    if (rx_words) {
        for (size_t i = 0u; i < copy_n; i++)
            rx_words[i] = ops->shm_rd32(ops->ctx, (uint32_t)(0x20u + 4u * i));
    }
    if (rx_out)
        *rx_out = copy_n;
    return SP11_CPUFREQ_OK;
}

static void unpack_name(const uint32_t words[4], char out[16])
{
    for (unsigned i = 0u; i < 4u; i++) {
        out[4u * i + 0u] = (char)(words[i] & 0xFFu);
        out[4u * i + 1u] = (char)((words[i] >> 8) & 0xFFu);
        out[4u * i + 2u] = (char)((words[i] >> 16) & 0xFFu);
        out[4u * i + 3u] = (char)((words[i] >> 24) & 0xFFu);
    }
    out[15] = '\0';
}

static int describe_fastchannel(struct sp11_cpufreq_state *st, const struct sp11_scmi_ops *ops,
                                uint32_t domain_id, uint32_t msg_id, struct sp11_cpufreq_fc *out)
{
    uint32_t tx[2] = {domain_id, msg_id};
    uint32_t rx[11];
    size_t got = 0u;
    int rc = sp11_scmi_xfer(st, ops, SP11_CPUCP_SCMI_PROTO_PERF, SP11_SCMI_PERF_DESCRIBE_FC,
                            tx, 2u, rx, 11u, &got);
    if (rc != SP11_CPUFREQ_OK || got < 5u)
        return SP11_CPUFREQ_ERR_NO_FC;

    uint32_t attr = rx[0];
    uint64_t addr = (uint64_t)rx[2] | ((uint64_t)rx[3] << 32);
    uint32_t size = rx[4];
    if (!sp11_cpufreq_fc_pa_valid(addr, size))
        return SP11_CPUFREQ_ERR_RANGE;

    mem_zero(out, sizeof(*out));
    out->addr = addr;
    out->size = size;
    if ((attr & 1u) && got >= 11u) {
        uint8_t width = (uint8_t)(1u << ((attr >> 1) & 3u));
        uint64_t db_addr = (uint64_t)rx[5] | ((uint64_t)rx[6] << 32);
        if (!sp11_cpufreq_fc_pa_valid(db_addr, width))
            return SP11_CPUFREQ_ERR_RANGE;
        out->has_doorbell = true;
        out->db_width = width;
        out->db_addr = db_addr;
        out->db_set = (uint64_t)rx[7] | ((uint64_t)rx[8] << 32);
        out->db_preserve = (uint64_t)rx[9] | ((uint64_t)rx[10] << 32);
    }
    return SP11_CPUFREQ_OK;
}

static void sort_opps_ascending(struct sp11_cpufreq_domain *d)
{
    for (uint32_t i = 1u; i < d->opp_count; i++) {
        struct sp11_cpufreq_opp key = d->opps[i];
        uint32_t j = i;
        while (j > 0u && d->opps[j - 1u].freq_khz > key.freq_khz) {
            d->opps[j] = d->opps[j - 1u];
            j--;
        }
        d->opps[j] = key;
    }
}

int sp11_cpufreq_discover(struct sp11_cpufreq_state *st, const struct sp11_scmi_ops *ops)
{
    if (!st || !ops)
        return SP11_CPUFREQ_ERR_ARG;

    uint32_t cap_saved = st->cap_khz;
    mem_zero(st, sizeof(*st));
    st->cap_khz = cap_saved;

    uint32_t rx[84];
    size_t got = 0u;

    int rc = sp11_scmi_xfer(st, ops, SP11_CPUCP_SCMI_PROTO_BASE, SP11_SCMI_MSG_VERSION,
                            NULL, 0u, rx, 1u, &got);
    if (rc != SP11_CPUFREQ_OK || got < 1u || (rx[0] >> 16) < 2u)
        return (rc != SP11_CPUFREQ_OK) ? rc : SP11_CPUFREQ_ERR_PROTO;
    st->base_version = rx[0];

    rc = sp11_scmi_xfer(st, ops, SP11_CPUCP_SCMI_PROTO_PERF, SP11_SCMI_MSG_VERSION,
                        NULL, 0u, rx, 1u, &got);
    if (rc != SP11_CPUFREQ_OK || got < 1u || (rx[0] >> 16) < 3u)
        return (rc != SP11_CPUFREQ_OK) ? rc : SP11_CPUFREQ_ERR_PROTO;
    st->perf_version = rx[0];
    const bool is_v4 = ((st->perf_version >> 16) >= 4u);

    rc = sp11_scmi_xfer(st, ops, SP11_CPUCP_SCMI_PROTO_PERF, SP11_SCMI_MSG_ATTRIBUTES,
                        NULL, 0u, rx, 4u, &got);
    if (rc != SP11_CPUFREQ_OK || got < 1u)
        return (rc != SP11_CPUFREQ_OK) ? rc : SP11_CPUFREQ_ERR_PROTO;
    uint32_t ndom = rx[0] & 0xFFFFu;
    if (ndom < SP11_CPUFREQ_MAX_DOMAINS)
        return SP11_CPUFREQ_ERR_RANGE;
    st->num_domains = SP11_CPUFREQ_MAX_DOMAINS;

    const uint32_t entry_words = is_v4 ? 5u : 3u;
    for (uint32_t d = 0u; d < SP11_CPUFREQ_MAX_DOMAINS; d++) {
        struct sp11_cpufreq_domain *dom = &st->dom[d];
        dom->domain_id = d;

        uint32_t tx_d[1] = {d};
        rc = sp11_scmi_xfer(st, ops, SP11_CPUCP_SCMI_PROTO_PERF, SP11_SCMI_PERF_DOMAIN_ATTRIBUTES,
                            tx_d, 1u, rx, 8u, &got);
        if (rc != SP11_CPUFREQ_OK || got < 8u)
            return (rc != SP11_CPUFREQ_OK) ? rc : SP11_CPUFREQ_ERR_PROTO;
        dom->flags = rx[0];
        dom->sustained_khz = rx[2];
        dom->sustained_level = rx[3];
        unpack_name(&rx[4], dom->name);

        const bool use_index = is_v4 && ((dom->flags & SP11_SCMI_PERF_FLAG_LEVEL_INDEXING) != 0u);
        uint32_t index = 0u;
        for (uint32_t page = 0u; page < 16u; page++) {
            uint32_t tx_l[2] = {d, index};
            rc = sp11_scmi_xfer(st, ops, SP11_CPUCP_SCMI_PROTO_PERF, SP11_SCMI_PERF_DESCRIBE_LEVELS,
                                tx_l, 2u, rx, 84u, &got);
            if (rc != SP11_CPUFREQ_OK || got < 1u)
                return (rc != SP11_CPUFREQ_OK) ? rc : SP11_CPUFREQ_ERR_PROTO;
            uint32_t returned = rx[0] & 0xFFFFu;
            uint32_t remaining = rx[0] >> 16;
            if (returned == 0u || (size_t)(1u + returned * entry_words) > got)
                break;

            for (uint32_t i = 0u; i < returned; i++) {
                const uint32_t *e = &rx[1u + i * entry_words];
                uint32_t perf = e[0];
                uint32_t khz = 0u;
                uint32_t lvl_val = perf;
                if (is_v4) {
                    khz = e[3];
                    if (use_index)
                        lvl_val = e[4];
                }
                if (khz == 0u && dom->sustained_level > 0u && dom->sustained_khz > 0u)
                    khz = (uint32_t)(((uint64_t)dom->sustained_khz * perf) / dom->sustained_level);
                /* Reject SCMI sentinel levels 0 ("no request") and 255, and out-of-range frequencies. */
                if (lvl_val == 0u || lvl_val == 255u || khz < 300000u || khz > 5000000u)
                    continue;
                if (dom->opp_count < SP11_CPUFREQ_MAX_OPPS) {
                    dom->opps[dom->opp_count].perf_val = lvl_val;
                    dom->opps[dom->opp_count].freq_khz = khz;
                    dom->opp_count++;
                }
            }
            index += returned;
            if (remaining == 0u || dom->opp_count >= SP11_CPUFREQ_MAX_OPPS)
                break;
        }
        if (dom->opp_count == 0u)
            return SP11_CPUFREQ_ERR_RANGE;
        sort_opps_ascending(dom);

        if (describe_fastchannel(st, ops, d, SP11_SCMI_PERF_LEVEL_GET, &dom->get_fc) == SP11_CPUFREQ_OK)
            dom->has_get_fc = true;
        if (describe_fastchannel(st, ops, d, SP11_SCMI_PERF_LEVEL_SET, &dom->set_fc) == SP11_CPUFREQ_OK)
            dom->has_set_fc = true;
    }

    st->discovered = true;
    return SP11_CPUFREQ_OK;
}

uint32_t sp11_cpufreq_level_to_khz(const struct sp11_cpufreq_domain *d, uint32_t hw_level)
{
    if (!d || d->opp_count == 0u || hw_level == 0u || hw_level == 255u)
        return 0u;
    for (uint32_t i = 0u; i < d->opp_count; i++) {
        if (d->opps[i].perf_val == hw_level)
            return d->opps[i].freq_khz;
    }
    if (d->sustained_level > 0u && d->sustained_khz > 0u)
        return (uint32_t)(((uint64_t)d->sustained_khz * hw_level) / d->sustained_level);
    return 0u;
}

uint32_t sp11_cpufreq_thermal_cap_pct(uint8_t *tier_state, int32_t die_mc, bool sample_valid)
{
    /* Fail closed to floor OPP (0%) when thermal telemetry is missing or implausible. */
    if (!sample_valid || die_mc < -40000 || die_mc > 120000) {
        if (tier_state) *tier_state = 3u;
        return 0u;
    }
    static const int32_t kTrips[3] = {
        SP11_CPU_THERM_TIER1_MC, SP11_CPU_THERM_TIER2_MC, SP11_CPU_THERM_TIER3_MC,
    };
    static const uint32_t kPct[4] = {100u, 75u, 50u, 0u};

    uint8_t prev = tier_state ? *tier_state : 0u;
    uint8_t tier = 0u;
    for (uint8_t t = 0u; t < 3u; t++) {
        int32_t thr = (prev > t) ? (kTrips[t] - SP11_CPU_THERM_HYST_MC) : kTrips[t];
        if (die_mc < thr)
            break;
        tier = (uint8_t)(t + 1u);
    }
    if (tier_state)
        *tier_state = tier;
    return kPct[tier];
}

uint32_t sp11_cpufreq_step_domain(struct sp11_cpufreq_domain *d, uint32_t busy_pm,
                                  bool boost, uint32_t therm_cap_pct, uint32_t cap_khz)
{
    if (!d || d->opp_count == 0u)
        return 0u;

    if (busy_pm > 1000u)
        busy_pm = 1000u;
    d->last_busy_pm = busy_pm;

    /* Determine highest OPP allowed by both thermal ceiling and optional user cap. */
    uint32_t max_allowed_khz = d->opps[d->opp_count - 1u].freq_khz;
    if (therm_cap_pct == 0u) {
        max_allowed_khz = d->opps[0].freq_khz;
    } else if (therm_cap_pct < 100u) {
        max_allowed_khz = (uint32_t)(((uint64_t)max_allowed_khz * therm_cap_pct) / 100u);
    }
    if (cap_khz > 0u && cap_khz < max_allowed_khz)
        max_allowed_khz = cap_khz;

    uint32_t top_idx = 0u;
    for (uint32_t i = 0u; i < d->opp_count; i++) {
        if (d->opps[i].freq_khz <= max_allowed_khz)
            top_idx = i;
    }

    if (d->cur_idx >= d->opp_count)
        d->cur_idx = 0u;

    uint32_t want_idx = 0u;
    if (boost || busy_pm >= 900u) {
        want_idx = top_idx;
    } else if (busy_pm >= 50u) {
        /* Schedutil 1.25x headroom: target_khz = cur_khz * busy * 1.25. */
        uint32_t cur_khz = d->opps[d->cur_idx].freq_khz;
        uint32_t target_khz = (uint32_t)(((uint64_t)cur_khz * busy_pm * 5ULL) / 4000ULL);
        want_idx = top_idx;
        for (uint32_t i = 0u; i <= top_idx; i++) {
            if (d->opps[i].freq_khz >= target_khz) {
                want_idx = i;
                break;
            }
        }
    } else {
        want_idx = 0u;
    }

    if (want_idx > top_idx)
        want_idx = top_idx;

    /* Immediate step-up or thermal clamp; 4-window down-hysteresis to avoid oscillation. */
    if (want_idx >= d->cur_idx || d->cur_idx > top_idx) {
        d->down_streak = 0u;
        if (want_idx != d->cur_idx) {
            d->cur_idx = want_idx;
            d->changes++;
        }
    } else {
        if (++d->down_streak >= 4u) {
            d->down_streak = 0u;
            d->cur_idx = want_idx;
            d->changes++;
        }
    }
    return d->cur_idx;
}
