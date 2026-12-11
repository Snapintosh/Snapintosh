/* SPDX-License-Identifier: MIT */
#pragma once

/*240MiB in4KiB pages by default (512MiB under SNAP_T6041 for 12-core + 26GiB +
 * SNAP_USER_JIT 4-variant copies). Keep the free-list sentinel representable;
 * root-cache slot masks remain64 bits and are independent of this capacity.
 * probes/monitor_work.py must reserve exactly this capacity. */
#if defined(SNAP_T6041) && SNAP_T6041
#define MONITOR_ARENA_PAGES 131072u
#else
#define MONITOR_ARENA_PAGES 61440u
#endif
