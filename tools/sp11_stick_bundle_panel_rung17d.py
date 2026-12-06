# SPDX-License-Identifier: MIT
"""Section 5d of the record of rung 17 (docs/SP11-EVIDENCE-RING.md section 6), in the operator's words: what is new (the evidence ring), the aim, what to do after the run to read the ring (THE EXTRACT), the carry,
what to expect, what falsifies the record, what to film, what each class would say, what a panic looks like and what counts as a result. Rung 17 is rung 12's guest under the evidence-ring monitor pair, with rung 12's
box of 300 s (tools/sp11_stick_bundle_rung17.py). Boot 34 ran rung 12's record: the Surface restarted itself about 123 s after the first kernel text with no page; boots 35 and 36 (boxes 90 s and 110 s) were ended
by the monitor and the unit stayed up (tools/sp11_stick_bundle_panel_rung17.py, the keyed blocks of section 0a). The cause of boot 34's restart is UNKNOWN. The ring records what the guest was doing; whether it
survives the restart in DRAM, and whether the operator can reach the Shell before anything uses it, is UNKNOWN. There are two axes, the run (CARRY STOPPED, (ii) PANIC OR OTHER STOP, (iii) RESTART WITH NO PAGE,
(iv) PAGE, THEN RESTART, (i) PAGE, NO RESTART, (v) ANYTHING ELSE, read in that order, exclusive, leaving no film without one) and the ring (RING (a) EXTRACTED AND DECODED, (b) EXTRACTED, NOTHING READABLE, (c) NOT
EXTRACTED); a boot has one class of each.

Evidence: EXPERIMENTAL, hardware NOT RUN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung7d as d7  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung13d as d13  # noqa: E402
import sp11_stick_bundle_panel_rung14d as d14  # noqa: E402
import sp11_stick_bundle_rung17 as r17b  # noqa: E402

patched_once = d13.d12.patched_once
BOOT34_END_S, TOLERANCE_S, AFTER_PAGE_S, PAGE_OVER_BOX_S = d13.BOOT34_END_S, d13.TOLERANCE_S, d13.AFTER_PAGE_S, d13.PAGE_OVER_BOX_S
times = d13.times
TICKS_HZ, CLEAN_BOUND_S = d14.TICKS_HZ, d14.CLEAN_BOUND_S
BOOT35 = d14.BOOT35
EARLY_BOOT_S, HELLO_S, CARRY_LIMIT_S = d14.EARLY_BOOT_S, d14.HELLO_S, d14.CARRY_LIMIT_S
STALL_S = 30            # boots 28 to 35: the kernel's text began within about 2 s of the MON CALL line (boot 32: 111 s to 112 s of its film); 30 s is a margin, not a measurement (INFERRED)


def heading(box_s):
    return f'5d. Rung 17: the evidence ring, what to do after the run, what to film, what counts as a result (the box of {box_s} s, wait of {r9.CPU_WAIT_S} s)'


def ring_hex(ring):
    return f'0x{ring["address"]:X}'


def new_text(panel):
    """WHAT IS NEW: the monitor, the ring, what a sample holds, what it costs, what is unchanged, the review."""
    ring, c = panel['ring'], panel['rung17']['diff']
    d = c['diff']
    return (f'WHAT IS NEW beyond rung 12 (record {r17b.RUNG12_RECORD[:8]}...{r17b.RUNG12_RECORD[-5:]}, boot 34: section 0a): THE MONITOR, AND NOTHING ELSE. GUEST.DAT is rung 12\'s byte for byte ({d["count"]} chunks, '
            f'{d["guest_bytes"][1]:,} bytes, the box 300 s, the flags word 15, the device tree of {d["nodes"][1]} of {d["nodes"][0]} nodes, cpu_boot_timeout_secs=360, the 6,144 MiB of RAM, the root, the ISC, the SEP preload at '
            f'0X{d["preload"]["dest"]:X}); the reporter ({r17b.RING_REPORTER_SHA256[:8]}...) and the runner (af76e0bf...) are those of boots 28 and 32 to 36. SNAPMON-M1-ACK.BIN is NEW ({r17b.RING_MONITOR_SHA256[:8]}...): the same '
            f'wrapper with the monitor {r17b.RING_XNUBOOT_SHA256[:8]}... (319,119 bytes), built with -DSNAP_EVIDENCE_RING=1 (compat/evidence-ring.h, probes/xnuboot/evidence.c; EXPERIMENTAL, never run on a unit). THE RING: at '
            f'the monitor\'s setup, before any table is built, the last 0X{ring["bytes"]:X} bytes of the work area, {ring_hex(ring)} to 0X{ring["address"] + ring["bytes"]:X} (work_base 0X{ring["work_base"]:X} + work_size '
            f'0X{ring["work_size"]:X} - 0X{ring["bytes"]:X}, recomputed from this guest\'s PARAMS), are taken out of the table pool, zeroed (8,192 stores and 1,024 DC CIVAC, once) and given a header; then, on CPU 0\'s EL2 '
            f'timer tick, once per {ring["interval_ms"]} ms (the monitor caps its timer wait at that, so a wedged guest is still sampled), one sample is stored into one of {ring["entries"]} slots. A SAMPLE (128 bytes, 15 words '
            'and a checksum seeded by a per-run nonce): the sequence number, CNTPCT, the interrupted guest PC, SPSR_EL2 with the kind and the vCPU, ELR_EL1, the guest\'s link register (x30) and stack pointer, the stop timer\'s '
            'remaining ticks, the trap counter, ESR_EL1 and the timer interrupts, events and calls, device reads and writes, UART bytes, PANIC calls and the console length, and the two newest modelled SEP or '
            'interrupt-controller accesses. The newest 480 samples survive (120 s); a final record is written when the monitor reports. COST (INFERRED from the disassembly and the source; nothing is measured): about 300 EL2 '
            'instructions, 2 DC CIVAC and 1 DSB SY per sample, 4 samples a second; a tick that is not due does one compare; about 10 instructions per modelled SEP or interrupt-controller access; no allocation, no new lock, '
            'no blocking input or output; the latency of DC CIVAC and DSB SY on this CPU is UNKNOWN. THE STORE SCOPE: RAM in the monitor\'s own work area, inside the range that section 2 authorises and that the ram class '
            'names (section 3); no store class is added (authorised_stores stays 7), no register, system-register class or PARAMS word is new, and the monitor and the wrapper write nothing of it to the stick. GATE-OFF '
            'EQUIVALENCE (a file comparison on the host, INFERRED to carry over): the same sources built without the gate give xnuboot.bin 053a239f..., SNAPMON 6af26a84... and SNAPREP 562b9b6e..., byte for byte the files of '
            'boots 28 and 32 to 36. THIS BOOT IS A DIFFERENT EXPERIMENT from boots 34 to 36 (review R-10: the timer ticks at least every 250 ms, each tick also runs the stop, thermal and device checks, and the page\'s timer '
            'counters change: compare none of them with theirs). THE REVIEW (independent, host only, nothing run): 13 findings, 0 blockers, 1 major (the gate-on code trusted the ring\'s address after a refused setup; '
            'unreachable with this placement), 10 minor, 2 nits. FIXED in the build: the ring is used only if the header\'s magic and address match (R-01), the final record and the slot index (R-02, R-03), the trap-path note on CPU 0 only '
            '(R-04), and the decoder\'s VERDICT line and notes (R-05, R-06). LEFT AS THE REVIEW SAID: the ring has no run identity, so a ring left by another run decodes as WHOLE too (R-07: see THE EXTRACT); the setup runs '
            'before the monitor\'s vectors, so an abort there would land in the firmware\'s or the wrapper\'s (R-08: INFERRED unreachable here); `dmem` of 64 KiB has never been run on the unit (R-09: UNKNOWN; the header '
            'page is dumped first); the monitor\'s glue (evidence.c) has never been executed anywhere, only compiled, read and tested as a model (NOT RUN).')


def fixed_text(panel):
    """WHAT DOES NOT CHANGE: the stick, the classes, the power, one boot; and the Shell's later writes."""
    return ('WHAT DOES NOT CHANGE. THE STICK IS READ ONLY BY THE RUNNER during the run: nothing of the run writes to it but the Shell\'s marker file (section 0b), no disk is written and there is no host link or cable. THE '
            'STORE CLASSES ARE THOSE OF EVERY RECORD OF THIS KIND, ram, el2_sysreg and gic as section 3 lists them, and no other (D4: PIN.DAT authorised_stores stays 7). AC POWER IS REQUIRED for the whole run, the carry '
            'included, and one CPU is loaded for all of it (section 4). THIS APPROVAL COVERS ONE BOOT (section 5c): PAYLOAD CALL 0 spends it; a restart or a reset before the report is NOT A RESULT for M1 (section 5a), is class '
            '(iii) of this record (below) and the boot is not retried; a boot that did not print PAYLOAD CALL 0 is repeated only with the same files, after the coordinator has found the cause. THE EXTRACT (below) is a '
            'second, separate Shell session after the run: it runs no payload and no monitor, it writes only SP11\\EVID1H.TXT and SP11\\EVID1.TXT to the stick (the Shell\'s own writes, named here so that no write of this '
            'record is silent), and it does not spend or renew the approval.')


def aim_text(panel, wait_s):
    """THE AIM: what the run and the ring answer, and what each answer would say."""
    box_s = panel['run']['box_s']
    t = times(box_s, wait_s)
    return (f'THE AIM. Three questions. (1) DOES THE SURFACE RESTART AGAIN WITH THIS GUEST AND THIS BOX, and when? Boot 34 did, about {BOOT34_END_S} s after the first kernel text (INFERRED: after the MON CALL line), with no page; boots 35 '
            f'and 36 were ended by the monitor at 90 s and 110 s and the unit stayed up. A page at about T0 + {t["due"]} s says that it did not restart this time (UNKNOWN why: this monitor ticks differently, R-10, and one boot '
            f'decides nothing for good); a restart near T0 + {BOOT34_END_S} s with no page says that it is reproducible with this guest and is not a property of the stop path. (2) IF IT RESTARTS, WHAT WAS THE GUEST DOING? The film '
            'cannot say; the ring might: the last samples give the guest PC, link register, stack pointer, the stop timer, the counters and the last SEP or interrupt accesses. WHAT THEY WOULD SAY (INFERRED; one boot): counters '
            'still rising and the PC moving in the last sample say that the guest was running when the Surface restarted, so the restart came from outside the guest\'s progress (a clock, the environment, a firmware watchdog '
            'that the monitor does not see); counters frozen over several samples and one PC say that the guest or the monitor stalled first and a watchdog bit after; the last sample\'s CNTPCT against the header\'s setup '
            f'ticks gives its time after the call (19.2 MHz), which tells whether the restart was at about {BOOT34_END_S} s; no final record (kind 2) says that the monitor never reached its own report. (3) DOES DRAM KEEP THE '
            'RING? A MEASUREMENT whatever the answer: WHOLE or PARTIAL says that DRAM, or this region, kept its contents across the path that was taken (a self-restart with Volume-Down held, a self-restart and a '
            'power-off, or a page and a power-off: the record says which); NONE says that it did not, on that path. THE CANDIDATES for the restart (INFERRED or UNKNOWN; files/boot34-reset-report.md of the session): a CPU '
            'or fabric stall followed by a watchdog bite, a hang in the monitor\'s own return path, a firmware-first fatal error, power, battery, heat or the embedded controller (boot 34 was on AC power at 80 percent '
            'battery, as the operator stated); a guest-requested reset through the monitor is disfavoured (it would have ended in a stop and a page). The ring tells the first two from the last. WHAT IT CANNOT SHOW '
            '(UNKNOWN): which agent restarted the Surface; any temperature; anything before the last 120 s; and nothing at all if DRAM did not keep it.')


def extract_text(panel):
    """THE EXTRACT: what to do after the run to read the ring, for a restart and for a page that stays up; the exact lines; what each failure means."""
    ring = panel['ring']
    a, n = ring_hex(ring), ring['bytes']
    return (f'THE EXTRACT (new in this record; ASKED AFTER THE RUN, NEVER INSTEAD OF THE FILM). WHAT IS KNOWN (OBSERVED): the stick has only ever been entered from OFF, with Volume-Down held and Power tapped '
            '(docs/SP11-STICK-BUILD.md section 8, docs/RUNNING.md: surface off, hold Volume-Down, tap Power, release at the logo, land at `Shell>`); after a restart that the Surface starts itself it follows its '
            'normal boot order and did not come back to the stick (boot 34, where Windows\' white logo came about 8.8 s after the panel went blank, and the self-restarts of the `cpuon` boots: OBSERVED); the page of q1n1 and of this wrapper says to power '
            'cycle to return to firmware, and UEFI ResetSystem did not reset after the bounce (OBSERVED once, 2026-11-11). WHAT IS UNKNOWN: whether the firmware honours a held Volume-Down on a restart that the Surface '
            f'started itself (nothing in the project shows it); whether DRAM keeps ANY content across a self-restart or a power-off; whether the firmware, Windows or the Shell overwrite {a} before the dump (its `memmap` '
            f'lines say how the extraction boot sees that page); how long `dmem` of {n // 1024} KiB takes and whether the unit\'s Shell prints it at all. SO THE EXTRACT MAY NOT WORK AND CANNOT BE MADE RELIABLE FROM WHAT IS '
            'KNOWN: THE FILM IS THE PRIMARY EVIDENCE, AS BEFORE, AND THE RING IS A BONUS; a failed step is class RING (c), not a failure of the record. '
            'PATH A, THE SURFACE RESTARTED BY ITSELF (class (iii)). A1: from the first dark frame, say the time on the video and PRESS AND HOLD VOLUME-DOWN (not Power) with a finger that was resting beside it, and keep '
            'holding it through the logo; this is the one touch that this record asks for, and only after the restart began. A2: if the Surface logo is followed by the Shell\'s line "Press ESC in N seconds to skip '
            'startup.nsh or any other key to continue" (N was 1 on the unit once: OBSERVED), release Volume-Down and press ESC at once, and go to THE LINES. A3: if the white Windows logo comes instead (boot 34: '
            'OBSERVED), do NOT let Windows boot (a BitLocker recovery screen may come: enter no key): when the logo has been on for 5 s, hold Power about 10 s until the panel is off (a power cycle: DRAM across it is '
            'UNKNOWN and the result is then a measurement across a power-off), then at once, without the usual wait, hold Volume-Down, tap Power and release at the logo as in the established steps, ESC at the countdown, '
            'THE LINES (if the unit does not start within 5 s, wait 10 s and try again, and say so on the video). '
            f'PATH B, THE PAGE STAYS UP (classes (i) and (iv)). After the film\'s {AFTER_PAGE_S} s and the photographs of the page, hold Power about 10 s until the panel is off (there is no warm return), then as A3 from '
            '"at once". DRAM that is not refreshed loses its contents, and how fast on this unit is UNKNOWN: NONE is a likely result on this path and is still the measurement. '
            'THE LINES (nothing else is typed: no `load`, no `.EFI`; AC power; film the screen). 1. PRESS ESC AT THE COUNTDOWN. If it is missed and the script runs, SP11\\DONE1.TXT is there from the run (the Shell writes it '
            'before it loads the runner) and the script prints that all steps are done and runs nothing (INFERRED from docs/RUNNING.md); that marker is all that stops a second run, whose monitor would '
            'zero the whole ring about 110 s after its start, so DONE1.TXT must not be deleted or the stick re-staged between the run and the extract. If a "STEP 1" line is printed instead, POWER OFF NOW (hold Power; the 5 s '
            'before the marker is the only cancel): a second run would overwrite the ring and spend an approval nobody gave. '
            '2. `map -r`, then the stick\'s volume (usually fs0:: OBSERVED once): `fs0:`. 3. `ls SP11`: DONE1.TXT must be there and EVID1.TXT and EVID1H.TXT must not (if they are, use EVID2H.TXT and EVID2.TXT in '
            f'every line below and say so: never overwrite). 4. The header page first: `dmem {a} 0x1000 >a SP11\\EVID1H.TXT`, then `ls SP11` and photograph its size. 5. Then the ring: `dmem {a} 0x{n:X} >a '
            f'SP11\\EVID1.TXT` ({n} bytes become about 330 KB of text: seconds to a minute, UNKNOWN; touch nothing until the prompt returns), then `memmap >>a SP11\\EVID1.TXT`, `date >>a SP11\\EVID1.TXT`, `time >>a '
            f'SP11\\EVID1.TXT` and `echo "EVIDENCE-EXTRACT-END ring={a} bytes=0x{n:X}" >>a SP11\\EVID1.TXT` (`>a` is ASCII, which the decoder reads; a plain `>` is UCS-2, which it refuses). 6. `ls SP11`, photograph it, '
            'hold Power about 10 s, take the stick to the Mac, and do not boot Windows. The coordinator decodes it (python3 tools/sp11_evidence_decode.py decode EVID1.TXT --address '
            f'{a}; it ends with a VERDICT line: WHOLE, PARTIAL, and a rejected dump is NONE). WHETHER A RING IS THIS RUN\'S (R-07): the page or the film must show that the monitor was called (STAGE=DONE or the MON CALL '
            'line), the header\'s setup ticks and nonce must be one ring\'s, and the extraction must be the first Shell session after the run. A CONTROL (a Shell-only boot before the run that dumps the same range, to learn '
            'what a ring-less page holds and how long `dmem` takes) is NOT ASKED here: it is another hardware action and needs its own approval.')


def carry_text(panel):
    """THE CARRY: compact, from boots 32 to 36 (the read, the hash, the wrapper, the names of the refusals)."""
    return ('THE CARRY (boots 32 to 36 ran it; the lines and their order are read on the host in the runner\'s source, q1n1 9ea1bdc, a file and not a run). BOOT 32 (OBSERVED once; the film\'s clock, 1 s): (1) THE READ, '
            '8 s to 52 s, about 40 MiB/s: `PAYLOAD READ INDEX=2 MIB=64 OF=1838` and one such line for each further 64 MiB, the last MIB=1792. (2) THE HASH, 53 s to 62 s: `PAYLOAD HASH INDEX=2 MIB=64` to MIB=1792, then the '
            'five PAYLOAD LOADED lines TOGETHER, by 62 s. (3) The SP11 EBS lines, `PAYLOAD READY FILES=5 RANGES=8 CODE=2`, `PAYLOAD BIGFILE ...`, a stand-still while the firmware sweeps the declared ranges and the '
            'runner bounces, `PAYLOAD VERIFY=OK`, `PAYLOAD CALL 0` and `SNAPMON START VERSION=1 EL=0X8 POLICY=0X3`, by 88 s. (4) THE WRAPPER: `STAGE=GUEST_OK` (25.3 s from its entry: the digests), `STAGE=COPYING`, '
            '`STAGE=COPIED`, `SNAPMON NEXT GIC STORES AFTER 8 S` at 108 s and `SNAPMON MON CALL` at 111 s, the kernel\'s text at about 112 s: about 109 s from the AUTORUN line to the MON CALL line. '
            'Boots 33 to 35 (OBSERVED once each; boot 35\'s by text recognition) took 110 s to 120 s from the AUTORUN line to the kernel\'s text, so the carry is not a fixed number of seconds; boot 34\'s film showed no wrapper line between the bounce and the kernel\'s text (UNKNOWN why). WHAT THIS RECORD '
            'CHANGES: nothing of the file (rung 12\'s, 1,933,128,512 bytes: 28 READ and HASH lines, MIB=64 to 1792, OF=1844, 231 sweep operations of 8 MiB); the wrapper also digests, copies and verifies the new monitor\'s '
            '319,119 bytes (INFERRED: the same time within a few seconds). A DARK PANEL BY ITSELF IS NOT A RESULT. The waits before FORCE OFF are section 5\'s (120 s without a new READ or HASH line, 4 minutes without any '
            'change before PAYLOAD CALL 0, 180 s between it and the MON CALL line). A REFUSAL OF THE CARRY comes before the guest and its NAME is the result: FILE_NO_MEMORY, NOT_IN_ONE_DESCRIPTOR, FILE_TOO_BIG, FILE_READ, '
            'HASH (the runner\'s: PAYLOAD REFUSED=<name>) and PLACE_*, CHUNK_*, GUEST_*, INDEX_DIGEST, CHUNK_DIGEST, FILE_DIGEST, COPY_VERIFY (the wrapper\'s: SNAPMON REFUSED=<name>), each as section 5a says; the wrapper '
            'pins the monitor\'s length and digest, so a refusal naming the monitor would be new and is not expected. A RESTART DURING THE CARRY is a result of the carry and not of the guest (the approval is spent only if '
            'PAYLOAD CALL 0 printed); the extract is NOT asked for it (the monitor had not run: any ring there is not this run\'s).')


def expect_text(panel, wait_s):
    """WHAT TO EXPECT: the course of the run from the MON CALL line, boot 34's times and the stops of boots 35 and 36."""
    box_s = panel['run']['box_s']
    return (f'WHAT TO EXPECT. As in boots 21, 24 to 28 and 32 to 36: from the MON CALL line the panel is cleared and fills with the kernel\'s log, and the SNAPREP report page appears on its right when the guest has stopped: at the '
            f'end of the box (about T0 + {box_s + PAGE_OVER_BOX_S} s) if the guest goes on, sooner on another stop, and NOT AT ALL if the Surface restarts first. Boot 34 went on like this (OBSERVED once; seconds after the first '
            'kernel text, INFERRED T0): `hello, launchd` at 6 s; `Early boot complete. Continuing system boot.` at 21 s; `SEP EP 2 enabled` and `disabled` at 55 s; AppleSEPKeyStore lines with `ret: e00002c2` at 74 s; '
            '`BootPolicy: assert: success` at 81.5 s; `disk1: device is write locked.` at 92 s; the daemons (recoveryosd, Installer Progress, notifyd, tccd, cfprefsd, syslogd) from 99 s to the last readable line at 123 s, '
            'where the panel went blank. Boot 35 went on alike, about 11 s later in its film (INFERRED), and was stopped at 90.65 s with its last launchd stamp near 00:00:18.7 (INFERRED: text recognition); boot 36 went on to its stop at '
            '110 s and the unit stayed up to UPTIME 213 s (OBSERVED once; section 0a). The pace varies from boot to boot by many seconds (INFERRED), and none of these lines is promised or required. The lines that boot 32 printed as noise '
            '(OBSERVED once: the write-locked lines, the USB and role-lookup failures, ASP, AMFI and SPMI lines) are not findings either way. LINES ABOUT THE SEP are a result to transcribe, and `Timed out waiting 15000000000 '
            'ns for endpoint 0x78617273`, which boot 33 printed 15 s before its panic, is NOT expected (a falsifier). A dark panel is expected while the kernel clears it; it is a restart only if the Shell\'s countdown, the '
            f'runner\'s first lines or a logo come back. If the SNAPREP page is not on the screen {wait_s} seconds after the MON CALL line, FORCE OFF as step 5 says; a RESTART BEFORE THAT is class (iii) and THE EXTRACT.')


def predicts_text(panel, wait_s):
    """WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT: no class is predicted over another; a threshold for every falsifier, the ring's included."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    ticks, bound = box_s * TICKS_HZ, -(-int((box_s + CLEAN_BOUND_S) * TICKS_HZ) // 10_000_000) * 10_000_000
    return ('WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT (INFERRED; no probabilities; nothing of this monitor has run). THE CAUSE OF BOOT 34\'S RESTART IS UNKNOWN, so no class is predicted over another; if the restart is '
            f'tied to this guest and this box, class (iii) with its restart near T0 + {BOOT34_END_S} s is the likeliest single reading (INFERRED from one boot). FALSIFIERS of what the record assumes, each with its '
            f'threshold: (1) NO WATCHDOG PAGE BY T0 + {t["wait"]} s with no restart (class (v)); (2) A WATCHDOG PAGE EARLIER THAN T0 + {box_s - 5} s, or with a TICKS above {bound:,} (the box, {ticks:,} ticks at 19.2 MHz, '
            f'plus {CLEAN_BOUND_S} s for the prepare and the clean); (3) COUNTERS BELOW BOOT 35\'S on a WATCHDOG page (TRAPS below {BOOT35["traps"]:,}, STEPS below {BOOT35["steps"]:,} or CALLS below {BOOT35["calls"]:,}): a '
            f'guest that ran {box_s - 90} s longer cannot have counted fewer unless it stalled (the timer counters are not compared: R-10); (4) `hello, launchd` not on the panel by T0 + {HELLO_S} s, or `Early boot complete. '
            f'Continuing system boot.` not by T0 + {EARLY_BOOT_S} s (boot 34: 6 s and 21 s; boot 35: about 8 s and 24 s); (5) THE CARRY LONGER THAN {CARRY_LIMIT_S} s from the film\'s start to T0 (boots 32 to 35: 110 s to '
            f'120.4 s); (6) A STALL IN THE NEW CODE: the panel not cleared and no kernel text within {STALL_S} s after the MON CALL line (boots 28 to 35: about 1 to 2 s), or a MON EL2 FAULT page: the ring\'s setup or '
            'sample failed, a result of the new code whatever else follows; (7) THE EXTRACT\'S OWN ASSUMPTIONS: a Shell that does not list SP11\\DONE1.TXT, `dmem` refused or hanging, a file that the Mac cannot read. THE LAST '
            'LINE OF THE LOG AND THE TIME OF ITS LAST CHANGE are a result in every class that has no panic text. A PC= of the page at the idle routine\'s `wfi` (boots 25, 27 and 32: OBSERVED once each) means a guest that '
            'waits; boot 35\'s PC=0XFFFFFE000B97D268 with SPSR=0X60400204 is a running guest (OBSERVED once; INFERRED reading).')


def filming_text(panel, wait_s):
    """THE FILM: the whole run, past the restart or the page, and the extraction."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    return ('THE FILM is rung 9\'s, boot 28\'s and boots 32\'s to 36\'s, from the Shell\'s countdown through THE CARRY, one camera framed on the panel in one orientation from the first frame to the last, WITHOUT A STOP. FOR '
            f'THIS RECORD, ASKED: (1) film the whole run up to {AFTER_PAGE_S} s after the report page has appeared (about T0 + {t["due"] + AFTER_PAGE_S} s), or, if the Surface restarts, through the restart, the logo or '
            'the Shell, and THE EXTRACT that follows; do not stop when the page appears or when the panel goes dark; (2) note aloud on the video the time of day at the start, whether the charger is connected and the '
            'battery\'s percentage, and say the time of day when the page appears, when the panel goes dark, when anything comes back and when each line of THE EXTRACT is typed; (3) a SHARP PHOTOGRAPH OF THE REPORT '
            'PAGE as soon as it is up, with a second camera or phone while the first goes on filming; (4) if a panic is on the panel, a second camera on the top-left quarter or 4 frames a second or more on the '
            'whole panel, and the three stills of its text as step 6 says; (5) DO NOT TOUCH THE SURFACE during the run, from the countdown to the end of the film, but for the ONE touch that THE EXTRACT asks for after a '
            'restart has begun (Volume-Down, then the keys at the Shell): no key, no button, no cable, no hand on it, and do not wake it or press Power when the panel goes dark. T0 is the MON CALL line if it is on the '
            'film; in boot 34 it was not, and T0 is then the first frame in which the panel is cleared and shows the kernel\'s text (boot 34: 109.27 s of its film).')


def decides_text(panel, wait_s):
    """WHAT THE FILM AND THE PAGE DECIDE: in this order, the ring last."""
    t = times(panel['run']['box_s'], wait_s)
    return ('WHAT THE FILM, THE PAGE AND THE RING DECIDE (boots 21, 24 to 28 and 32 to 36 are the comparison, OBSERVED once each). In this order: (1) THE CARRY against boots 32 to 36. (2) T0 and the stretch to the first '
            'kernel text (falsifier 6). (3) THE PANEL: panic text (class (ii)), or a restart (class (iii)) with the film second of the first dark frame, of the logo and of anything that follows. (4) THE PAGE, if '
            f'there is one: its time after T0 (due at about {t["due"]} s), the MON STOP kind, MON STATUS=OK ENTERED=0X1, TICKS, PANIC=, MON EXIT, MON GX PC= and the counters, the lines of section 5b one by one; a page with '
            'every row of section 5a that applies is M1 PASSED beside the class. The page prints nothing of the ring (the reporter is rung 12\'s; a MON RING line is designed and not built). (5) WHAT COMES AFTER THE '
            f'PAGE: the film second at which the Surface restarts, or that it does not within {AFTER_PAGE_S} s. (6) THE RING: whether the file was written, what the decoder says, and, if it decodes, the last sample\'s '
            'time after the setup, PC, link register, counters and last SEP or interrupt accesses, against the film\'s last kernel line and the restart\'s film second.')


def panic_text():
    """WHAT A PANIC LOOKS LIKE: boot 33's and boot 28's; boots 34 to 36 showed none."""
    return patched_once(d14.panic_text(), ('boots 34 and 35 showed none)', 'boots 34 to 36 showed none)'), ('the class is RUNG 14 (ii).', 'the class is RUNG 17 (ii).'))


def results_paragraphs(panel, run, wait_s):
    """The classes of rung 17, one paragraph each, read in this order: the run's (CARRY STOPPED, (ii), (iii), (iv), (i), (v)), then the ring's (RING (a), (b), (c)); the first run class that fits is the film's."""
    box_s, t = run['box_s'], times(run['box_s'], wait_s)
    old = d13.results_paragraphs(panel, run, wait_s)
    a = ring_hex(panel['ring'])
    carry = patched_once(old[1].replace('RUNG 13 CARRY STOPPED', 'RUNG 17 CARRY STOPPED', 1), ('(boots 28, 32, 33 and 34 passed the read,', '(boots 28, 32, 33, 34, 35 and 36 passed the read,'),
                         ('one word of data in a file of boot 34\'s size)', 'a monitor that is not in the file, and a wrapper that pins its length and digest)'))
    other = patched_once(old[2].replace('RUNG 13 (iii) PANIC OR OTHER STOP', 'RUNG 17 (ii) PANIC OR OTHER STOP', 1), ('before or instead of the page of class (i)', 'before or instead of the page of classes (i) and (iv)'))
    ticks = box_s * TICKS_HZ
    restart = (f'RUNG 17 (iii) RESTART WITH NO PAGE: no panic text and no report page, and the Surface restarts by itself after the carry (the panel goes dark and a logo, a menu or the Shell\'s countdown comes back), '
               f'at any time up to the wait at T0 + {t["wait"]} s. THE RESULT is the film second of the first dark frame as a time after T0, what the panel shows next, the last kernel line and its time, and, if THE EXTRACT '
               f'was done, the ring\'s class. Readings by the time of the restart (INFERRED; one boot; the cause stays UNKNOWN): (a) before T0 + {t["lo"]} s: earlier than boot 34\'s by more than the film\'s error, so not a fixed '
               f'{BOOT34_END_S} s after the call; (b) from T0 + {t["lo"]} s to T0 + {t["hi"]} s: boot 34\'s time again, within the film\'s error, with this guest and this box (reproducible; the ring, if read, shows what the '
               f'guest did before it); (c) after T0 + {t["hi"]} s and before the wait: later than boot 34\'s. A film that shows the carry\'s lines coming back is CARRY STOPPED and not this class. The page may also have '
               'been drawn and not seen: the film tells this class from NO STOP (class (v)) by the restart, which it shows.')
    after = (f'RUNG 17 (iv) PAGE, THEN RESTART: the page of class (i) below (WATCHDOG, PANIC=0, no panic text), and the Surface restarts by itself within {AFTER_PAGE_S} s after it. THE RESULT is the page, as in (i), the '
             'film second of the first dark frame and what appears next. It says that this guest, stopped by the monitor at the box, is restarted anyway: the restart does not depend on the guest running (INFERRED; one '
             'boot). THE EXTRACT, path B, follows once the restart has been filmed to the logo; the ring then holds the run up to the stop and the final record (a measurement across a power-off).')
    page = (f'RUNG 17 (i) PAGE, NO RESTART: the SNAPREP report page appears, at any time up to T0 + {t["wait"]} s, with MON STATUS=OK ENTERED=0X1, MON STOP WATCHDOG and PANIC=0 and no panic text before it: the guest '
            f'survived to {box_s} s, past boot 34\'s restart point, and the monitor ended the run. Its TICKS is {ticks:,} (the box at 19.2 MHz) plus the prepare and the clean: a TICKS at or below {ticks:,} proves row e of '
            'section 5a, and a larger one does not fail it for a WATCHDOG stop; boots 27, 32, 33 and 35 were 0.185 s, 0.65 s, 0.65 s and 0.65 s over. THE RESULT is the page (section 5b line by line: PC=, SPSR, the counters '
            'against boot 35\'s: TRAPS 8,759,066, STEPS 520,975, CALLS 551,781 in 90.65 s; MON EXIT), the guest\'s last kernel lines and last launchd stamp (boot 35: about 00:00:18.7; boot 34: 00:00:24.06 at its last '
            f'readable line), the time of the page after T0, and that the Surface does not restart by itself in the {AFTER_PAGE_S} s after it. Read: the restart of boot 34 did not recur with this guest and this box under '
            'this monitor (INFERRED; one boot; the monitor differs, R-10). A film that ends sooner than that is class (v), SHORT FILM.')
    no_stop = (f'no page, no panic text and no restart by T0 + {t["wait"]} s. That is M1 FAILED (no controlled stop: row d of section 5a; a panel still dark then is NOT A RESULT) and says EITHER that the stop timer did not end the run '
               f'at {box_s} s (INFERRED: it is the EL2 physical timer, which EL1 cannot mask) OR that the page was not drawn (boot 34\'s film shows none of the wrapper\'s lines before the call: UNKNOWN why). Kernel text still '
               f'changing after T0 + {t["due"]} s shows that the stop did not happen; text standing still does not tell them apart. FORCE OFF as step 5 says, no stills first. THE RESULT is the last line, the time of its last '
               f'change and the panel at T0 + {t["wait"]} s. A static runner page with no kernel text is CARRY STOPPED.')
    unread = ('a film that does not let the coordinator read the panel for text or for MON STOP, or that shows neither T0 nor the carry\'s end. It says nothing about the guest or the restart; the boot is repeated only with '
              'the same files, after the coordinator has found the cause, if PAYLOAD CALL 0 did not print (section 5c).')
    anything = ('RUNG 17 (v) ANYTHING ELSE, which is one of three: (a) NO STOP: ' + no_stop + ' (b) SHORT FILM: a page as in class (i) and no restart, but the film ends less than '
                f'{AFTER_PAGE_S} s after the page: the page is read as in class (i), and whether the Surface restarts afterwards is UNKNOWN; the boot is not repeated for it. (c) NOT A RESULT: ' + unread)
    head = ('THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside rung 17\'s. The carry is read first, then the panel, then the page; a film is in the first RUN class below that fits, in this order, and '
            f'every film fits one. T0 is the MON CALL line, or, if it is not on the film, the first frame in which the panel is cleared and shows the kernel\'s text. The page is due at about T0 + {t["due"]} s and the wait of '
            'step 5 for it ends at T0 + ' f'{t["wait"]} s. Then the RING class, which is independent of the run class and is read from the file and the decoder, never from the film.')
    ring_a = (f'RUNG 17 RING (a) EXTRACTED AND DECODED: SP11\\EVID1.TXT (and EVID1H.TXT) exist, and the decoder (python3 tools/sp11_evidence_decode.py decode EVID1.TXT --address {a}) accepts the dump and ends with VERDICT: '
              'WHOLE (no torn, foreign, misplaced or missing entry; a ring that never wrapped has empty slots by design) or VERDICT: PARTIAL (some entries fail: read those that pass, and say how many). THE RESULT is the '
              'verdict, the number of valid samples and the span they cover (the last sample\'s CNTPCT against the header\'s setup ticks, at 19.2 MHz), whether a final record (kind 2) is present (it is only if the monitor '
              'reached its report), the last sample\'s PC, link register, stack pointer, stop timer and counters, the last SEP or interrupt accesses, and whether the counters rose to the last sample or stood still over '
              'several; against the film\'s last kernel line and the restart\'s film second. It is evidence of RETENTION on the path that was taken (named: restart with Volume-Down held, restart and power-off, or page and '
              'power-off), and it is this run\'s only if the page or the film shows that the monitor was called (R-07). WHOLE or PARTIAL is not by itself a finding about the cause of the restart.')
    ring_b = ('RUNG 17 RING (b) EXTRACTED, NOTHING READABLE: the file exists and the decoder rejects it (a bad magic, an all-zero or garbage dump, a damaged header, a foreign nonce on every entry, no valid entry) or the dump '
              f'is another run\'s. THE RESULT IS THE MEASUREMENT: DRAM, or the region at {a}, was not retained across the path that was taken, or was overwritten by the firmware, Windows or the Shell before the dump (the '
              '`memmap` lines in the file say whether the extraction boot saw that page as Available); retention on that path is then OBSERVED not to hold, once. It says nothing about the guest or the restart and is not a '
              'fault of the code. The boot is not repeated for it; the coordinator decides whether another path is worth a boot.')
    ring_c = ('RUNG 17 RING (c) NOT EXTRACTED: no Shell was reached (Windows came, the stick was not entered), the countdown was missed and a step ran (POWER OFF NOW), `dmem` was refused, hung or reset the unit, a file '
              'was not written or cannot be read on the Mac, or the run did not call the monitor. THE RESULT is the step that failed, with the film or the photograph of the screen: the ring gave nothing, and whether it '
              'held anything is UNKNOWN. No retention conclusion is drawn.')
    return (head, carry, other, restart, after, page, anything, ring_a, ring_b, ring_c)


def section_5d(panel, wait_s):
    """Section 5d of the record of rung 17, after 5c, in the operator's words. `wait_s` is the silence rule's wait for the box (the guide's silence_s)."""
    box_s = panel['run']['box_s']
    texts = (new_text(panel), fixed_text(panel), aim_text(panel, wait_s), extract_text(panel), carry_text(panel), expect_text(panel, wait_s), predicts_text(panel, wait_s), filming_text(panel, wait_s), d7.page_text(),
             decides_text(panel, wait_s), panic_text(), *results_paragraphs(panel, panel['run'], wait_s))
    return (heading(box_s), *(line for text in texts for line in m1t.wrap(text, 3, 6)))
