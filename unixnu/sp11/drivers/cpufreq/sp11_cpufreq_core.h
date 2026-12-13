/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 (Hamoa X1E80100) CPUCP SCMI v4 Perf (0x13) discovery and
 * 3-cluster dynamic frequency governor core.
 *
 * Freestanding C11 (zero libc, zero heap allocation) for both XNU static
 * kernel archives and host ASan/UBSan test suites.
 *
 * Hardware contracts (verified from hamoa.dtsi + live SP11):
 *   - SCMI TX shmem:  0x18B4E000 (0x200 B, cpu_scp_lpri0)
 *   - CPUCP TX mbox:  0x18830000 (ch0 doorbell +0x104)
 *   - CPUCP RX mbox:  0x17430000 (stat +0x4400, clear +0x4800, enable +0x4C00)
 *   - Domains:        PDP0 (CPUs 0..3), PDP1 (CPUs 4..7), PDP2 (CPUs 8..11)
 *   - Safe policy:    never writes PERF_LIMITS_SET, never writes level 0 or 255,
 *                     fails closed to floor OPP when TSENS telemetry is invalid/hot.
 */
#ifndef SNAP_UNIXNU_SP11_CPUFREQ_CORE_H
#define SNAP_UNIXNU_SP11_CPUFREQ_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sp11_hw_map.h"

#define SP11_CPUFREQ_MAX_DOMAINS    3u
#define SP11_CPUFREQ_MAX_OPPS       32u
#define SP11_CPUFREQ_CORES_PER_DOM  4u

/* Allowed SoC MMIO bounds for CPUCP fastchannel physical addresses (fail closed outside). */
#define SP11_CPUCP_FC_PA_MIN        UINT64_C(0x17000000)
#define SP11_CPUCP_FC_PA_MAX        UINT64_C(0x1C000000)

/* SCMI Perf protocol message IDs (ARM DEN0056E). */
#define SP11_SCMI_MSG_VERSION              0x00u
#define SP11_SCMI_MSG_ATTRIBUTES           0x01u
#define SP11_SCMI_PERF_DOMAIN_ATTRIBUTES   0x03u
#define SP11_SCMI_PERF_DESCRIBE_LEVELS     0x04u
#define SP11_SCMI_PERF_LIMITS_GET          0x06u
#define SP11_SCMI_PERF_LEVEL_SET           0x07u
#define SP11_SCMI_PERF_LEVEL_GET           0x08u
#define SP11_SCMI_PERF_DESCRIBE_FC         0x0Bu

/* SCMI Perf domain attribute flags. */
#define SP11_SCMI_PERF_FLAG_SET_LEVEL      (1u << 30)
#define SP11_SCMI_PERF_FLAG_FASTCHANNELS   (1u << 27)
#define SP11_SCMI_PERF_FLAG_LEVEL_INDEXING (1u << 25)

/* Unified Hamoa die thermal trip thresholds for CPU clusters (milli-Celsius). */
#define SP11_CPU_THERM_TIER1_MC     68000
#define SP11_CPU_THERM_TIER2_MC     75000
#define SP11_CPU_THERM_TIER3_MC     80000
#define SP11_CPU_THERM_HYST_MC      2000

enum sp11_cpufreq_err {
    SP11_CPUFREQ_OK          =  0,
    SP11_CPUFREQ_ERR_ARG     = -1,
    SP11_CPUFREQ_ERR_BUSY    = -2,
    SP11_CPUFREQ_ERR_TIMEOUT = -3,
    SP11_CPUFREQ_ERR_PROTO   = -4,
    SP11_CPUFREQ_ERR_SCMI    = -5,
    SP11_CPUFREQ_ERR_RANGE   = -6,
    SP11_CPUFREQ_ERR_NO_FC   = -7,
};

struct sp11_scmi_ops {
    void *ctx;
    uint32_t (*shm_rd32)(void *ctx, uint32_t off);
    void (*shm_wr32)(void *ctx, uint32_t off, uint32_t val);
    void (*tx_wr32)(void *ctx, uint32_t off, uint32_t val);
    uint64_t (*rx_rd64)(void *ctx, uint32_t off);
    void (*rx_wr64)(void *ctx, uint32_t off, uint64_t val);
    void (*delay_us)(void *ctx, uint32_t us);
};

struct sp11_cpufreq_opp {
    uint32_t perf_val;     /* value written to LEVEL_SET (or level_index when level_indexing) */
    uint32_t freq_khz;
};

struct sp11_cpufreq_fc {
    uint64_t addr;
    uint32_t size;
    bool     has_doorbell;
    uint8_t  db_width;     /* 1, 2, 4, or 8 bytes */
    uint64_t db_addr;
    uint64_t db_set;
    uint64_t db_preserve;
};

struct sp11_cpufreq_domain {
    uint32_t domain_id;
    char     name[16];
    uint32_t flags;
    uint32_t sustained_khz;
    uint32_t sustained_level;
    uint32_t opp_count;
    struct sp11_cpufreq_opp opps[SP11_CPUFREQ_MAX_OPPS];
    bool     has_get_fc;
    bool     has_set_fc;
    struct sp11_cpufreq_fc get_fc;
    struct sp11_cpufreq_fc set_fc;

    /* Live governor state */
    uint32_t cur_idx;
    uint32_t down_streak;
    uint32_t changes;
    uint32_t last_busy_pm;
    uint32_t last_hw_level;
    uint32_t last_hw_khz;
};

struct sp11_cpufreq_state {
    uint32_t base_version;
    uint32_t perf_version;
    uint32_t num_domains;
    uint32_t token;
    uint32_t seq;
    bool     discovered;
    uint8_t  thermal_tier;
    uint32_t cap_khz;      /* optional user cap in kHz (0 = uncapped) */
    struct sp11_cpufreq_domain dom[SP11_CPUFREQ_MAX_DOMAINS];
};

/* Validate that a firmware-reported fastchannel address is inside safe SoC MMIO space. */
bool sp11_cpufreq_fc_pa_valid(uint64_t pa, uint32_t size);

/* Send one polled ARM SCMI request over cpu_scp_lpri0 + cpucp_mbox ch0. */
int sp11_scmi_xfer(struct sp11_cpufreq_state *st, const struct sp11_scmi_ops *ops,
                   uint8_t protocol, uint8_t message,
                   const uint32_t *tx_words, size_t tx_count,
                   uint32_t *rx_words, size_t rx_cap, size_t *rx_out);

/* Discover all 3 Hamoa PDP0..2 performance domains, OPP tables, and LEVEL_GET/SET fastchannels. */
int sp11_cpufreq_discover(struct sp11_cpufreq_state *st, const struct sp11_scmi_ops *ops);

/* Translate a raw hardware LEVEL_GET value to kHz using the domain's discovered OPP table. */
uint32_t sp11_cpufreq_level_to_khz(const struct sp11_cpufreq_domain *d, uint32_t hw_level);

/* Compute the thermal ceiling percentage (0..100; 0 = floor only) with 2 C hysteresis.
 * Fails closed to 0 (floor OPP) when sample_valid is false or die_mc is out of plausible range. */
uint32_t sp11_cpufreq_thermal_cap_pct(uint8_t *tier_state, int32_t die_mc, bool sample_valid);

/* Compute next target OPP index for one cluster given busiest-core utilization (0..1000 pm),
 * boost flag, thermal cap percentage, and optional MHz cap. Pure & deterministic. */
uint32_t sp11_cpufreq_step_domain(struct sp11_cpufreq_domain *d, uint32_t busy_pm,
                                  bool boost, uint32_t therm_cap_pct, uint32_t cap_khz);

#endif /* SNAP_UNIXNU_SP11_CPUFREQ_CORE_H */
