/* SPDX-License-Identifier: MIT */
#define SNAP_PLATFORM_SP11 1
#define GUEST_CPU_COUNT 12U
#include "compat/cpu-dvfs.h"
#include <stdio.h>
#include <string.h>

#define CHECK(expr, name) do { \
    checks++; \
    if (!(expr)) { fprintf(stderr, "FAIL: %s\n", name); return 1; } \
} while (0)

struct model {
    uint32_t get[CPU_DVFS_DOMAINS];
    unsigned writes;
};

static uint32_t read32(void *opaque, uint64_t address)
{
    struct model *m = opaque;
    for (unsigned domain = 0; domain < CPU_DVFS_DOMAINS; domain++)
        if (address == CPU_DVFS_DOMAIN[domain].level_get)
            return m->get[domain];
    return UINT32_MAX;
}

static void write32(void *opaque, uint64_t address, uint32_t value)
{
    struct model *m = opaque;
    m->writes++;
    for (unsigned domain = 0; domain < CPU_DVFS_DOMAINS; domain++)
        if (address == CPU_DVFS_DOMAIN[domain].level_set)
            m->get[domain] = value;
}

int main(void)
{
    unsigned checks = 0;
    struct cpu_dvfs_state state;
    const struct cpu_dvfs_io io = {0};
    uint64_t affinity[CPU_DVFS_SLOTS];
    for (unsigned n = 0; n < CPU_DVFS_SLOTS; n++)
        affinity[n] = ((uint64_t)(n / 4) << 16) | (uint64_t)(n % 4);

    struct model unpublished = {{0, 0, 0}, 0};
    struct cpu_dvfs_io unpublished_io = io;
    unpublished_io.ctx = &unpublished;
    unpublished_io.rd32 = read32;
    unpublished_io.wr32 = write32;
    cpu_dvfs_start(&state, &unpublished_io, 19200000, affinity, 1, 0);
    CHECK(state.status == CPU_DVFS_OFF, "unpublished GET keeps the governor off");
    CHECK(state.reason == 4, "unpublished GET records the SP11 preflight reason");
    CHECK(unpublished.writes == 0, "unpublished GET causes no fastchannel write");

    struct model published = {{1, 1, 1}, 0};
    struct cpu_dvfs_io published_io = io;
    published_io.ctx = &published;
    published_io.rd32 = read32;
    published_io.wr32 = write32;
    cpu_dvfs_start(&state, &published_io, 19200000, affinity, 1, 0);
    CHECK(state.status == CPU_DVFS_RUNNING, "published floor starts the governor");
    CHECK(state.reason == 0, "published floor has no refusal reason");
    CHECK(state.domain[0].initial_get == 1 && state.domain[1].initial_get == 1 &&
          state.domain[2].initial_get == 1, "all three domains retain verified publication");
    CHECK(published.writes == 0, "start does not write before the first 20 ms window");

    printf("PASS: %u SP11 CPUCP publication checks\n", checks);
    return 0;
}
