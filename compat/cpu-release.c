/* SPDX-License-Identifier: MIT */
#include "cpu-release.h"
#include "cpu.h"
int guest_cpu_release_write(struct guest_cpu_release *s,uint64_t allowed,
    uint64_t offset,unsigned width,uint64_t value,
    int (*launch)(void *,unsigned),void *context)
{
    const uint64_t max_allowed = ((UINT64_C(1) << GUEST_CPU_COUNT) - 1) & ~UINT64_C(1);
    const int cluster2_ok = GUEST_CPU_COUNT > 8;
    if (!s || !launch || width!=4 || !allowed || (allowed & ~max_allowed) ||
        s->armed&~allowed || s->issued&~s->armed ||
        (offset!=4 && offset!=8 && offset!=12 && (!cluster2_ok || offset!=16))) return 0;
    if (!value) return 1; /* the stock loop also writes zero to an idle cluster */
    if (value&(value-1)) return 0;
    /* The global bitmap is packed E0..E3,P0..P3[,P4..P7]. Cluster registers are
     * local bitmaps: +8 selects cluster 0; +12 selects cluster 1; +16 selects cluster 2. */
    uint64_t global=value;
    if (offset==8 && (value&~UINT64_C(0xf))) return 0;
    if (offset==12) {
        const uint64_t c1_mask = GUEST_CPU_COUNT > 6 ? UINT64_C(0xf) : UINT64_C(3);
        if (value & ~c1_mask) return 0;
        global=value<<4;
    }
    if (offset==16) {
        if (value & ~UINT64_C(0xf)) return 0;
        global=value<<8;
    }
    if (global&~allowed) return 0;
    if (offset==4) { s->armed|=global;return 1; }
    if (!(s->armed&global) || (s->issued&global)) return 0;
    unsigned slot=(unsigned)__builtin_ctzll(global);
    if (!launch(context,slot)) return 0;
    s->issued|=global;
    return 1;
}
