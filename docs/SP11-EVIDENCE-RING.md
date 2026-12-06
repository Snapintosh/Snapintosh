<!-- SPDX-License-Identifier: MIT -->
# SP11 monitor evidence ring (SNAP_EVIDENCE_RING)

Opt-in, default off, EXPERIMENTAL. Hardware NOT RUN: no unit has run this code, and whether the unit's DRAM keeps its contents across the unit's own restart is UNKNOWN.
Labels as in the other SP11 notes: VERIFIED (a source read, a host build or a host test), OBSERVED (the unit), INFERRED, UNKNOWN.

## 1. Why

In boot 34 (rung 12) the unit restarted itself about 123 s after the monitor call, with no monitor stop and no report page. The monitor's counters, its last guest PC and its
event log exist only in private RAM until a stop copies them into the report window, so nothing of them survived. The ring is written while the guest runs, so that whatever reached
DRAM before such a restart can be read afterwards: a later boot's UEFI Shell dumps it with `dmem` into a file on the stick, and the Mac decodes it
(`tools/sp11_evidence_decode.py`). The runner cannot write the stick after ExitBootServices, so this is the only route that needs no new stick writer (the Shell is the one that writes).

## 2. Gate and build

`-DSNAP_EVIDENCE_RING=1` (probes/xnuboot.c). It needs `SNAP_PLATFORM_SP11` and `SNAP_SP11_CPU_START_ACK` (its report-window block follows the acknowledge's) and refuses
`SNAP_FAST_TIMER_IRQ_CPU0` (vCPU 0's lock-free tick would skip the sampler): each is an `#error`. The profile tool adds it on request:

    python3 tools/sp11_m1_profile.py build --nv2-record-header FILE --cpu-start ack --evidence-ring OUT

`profile-build.json` then carries `"evidence_ring": true`. Without the option the flags, the monitor and the record are what they were (VERIFIED: the gate-off build is byte for byte
the previous one, ELF included). A gate-on monitor is a different monitor: a new digest, so a new SNAPMON, a new pair, a new record. The reporter is NOT changed (SNAPREP keeps its digest);
a `MON RING` page line is designed in the evidence ring design note and is not built.

## 3. What it writes, and where

The last `EVR_RING_BYTES` = 0x10000 of the monitor's work area (`probes/xnuboot/setup.c` moves `work_end` down by that much, after the TXM-native carve and before any arena page, so the
table pool never hands it out; the three range checks that mean "the monitor's own work area" keep their old end through `WORK_RANGE_END`). Its physical address is
`work_base + work_size - 0x10000` (the page's `MON CALL` line prints X1 and X2). It is RAM the record's `ram` class already names ("its work area"); nothing in REPORT.DAT outside the
64 KiB window is written, and nothing in the window until the stop (a 16-word block, `OUT_EVIDENCE`, after the CPU-start acknowledge's).

Layout (compat/evidence-ring.h; little endian): a 4 KiB header page and 480 slots of 128 bytes. Slot (seq - 1) % 480 holds sample `seq`; the newest 480 survive. Header words 0 to 15: magic
"SNAPEVR1", layout, a per-run nonce, the header's own address, setup ticks, counter Hz, the interval in ticks, final sequence number and ticks (words 7 and 8, written at the stop and
outside the checksum), the build's gates, five zero words, a checksum. An entry: sequence, CNTPCT, the interrupted guest PC, SPSR_EL2 | kind | vCPU, ELR_EL1, x30, the guest stack
pointer, the stop timer's remaining ticks (signed), traps, ESR_EL1 | timer interrupts, events | calls, device reads | writes, UART bytes | PANIC calls | console length, the two newest
modelled SEP or AIC accesses (model index, direction, width, offset, value), a checksum over the other fifteen words seeded by the nonce. A torn, zero-filled or stale (other run) entry
fails the checksum. A final record (kind 2) is written when the monitor reports.

When: vCPU 0's locked EL2 timer tick, once per `EVR_INTERVAL_MS` (250 ms by default; 480 slots keep the last 120 s). The monitor also shortens the EL2 timer's wait (`timer_arm`) so a tick
comes at least that often even when the guest has no deadline of its own. Each sample is stored, its two cache lines are cleaned with DC CIVAC and one DSB SY waits for the clean. No lock
beyond the service token the tick already holds, no allocation, no blocking I/O, no loop beyond sixteen words (INFERRED cost: about 300 instructions, two DC CIVAC and one DSB SY per sample; a
tick that is not due does one compare).

## 4. Reading it

    python3 tools/sp11_evidence_decode.py locate WORK_BASE WORK_SIZE        # the address and the Shell lines
    python3 tools/sp11_evidence_decode.py decode SP11/EVID1.TXT [--address 0xPA] [--last N | --all] [--json]

The decoder reads the Shell's `dmem ... >a` text or the raw 64 KiB, rejects a bad magic, a damaged header, a wrong layout or version, a dump with no valid entry, a short dump, UCS-2 and
malformed text, and reports torn, stale, misplaced and missing entries, gaps, a wrapped ring and the final record. It ends with a `VERDICT:` line: WHOLE (nothing missing or inconsistent;
a ring that never wrapped has empty slots by design), PARTIAL (a torn, foreign, misplaced, duplicated, missing, mis-ordered or truncated entry, or a second final record), and a rejected dump
is the NONE of the retention measurement. Entries that carry a valid checksum under the ring's own nonce but that no honest writer stores (a counter before the setup tick or going backwards, a kind or vCPU the monitor never writes) make the verdict PARTIAL: only a run with the same nonce could have written them.

## 5. Limits and unknowns

- UNKNOWN: DRAM retention across the unit's own restart, a PSCI reset or a hand reset; whether firmware or Windows overwrites the region before the Shell can dump it; whether DC CIVAC
  reaches DRAM and not only a system cache; the Shell's `dmem` behaviour on this address. The ring's own checksums report WHOLE, PARTIAL or NONE after the first restart that is dumped.
- Single writer: every function runs on vCPU 0 under the service token; a secondary vCPU never calls it, and none is started in the M1 profile. Parallel unserialised writers are not supported.
- Counters are the low 32 bits (traps and the stop timer keep 64); the model index names a device only with the run's PARAMS.
- The guest's stage-2 range list includes the monitor's work area read-only (probes/xnuboot/stage2.c, VERIFIED by reading, never run), and the ring stays inside that range, so the guest may be able to read it.

Tests: `python3 tools/test-evidence-ring.py` (header C test with seeded faults, decoder with deliberately faulty dumps, source gating, monitor-build checks).
