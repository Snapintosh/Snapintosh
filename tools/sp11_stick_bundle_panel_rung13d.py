# SPDX-License-Identifier: MIT
"""Section 5d of the record of rung 13 (docs/SP11-VIRTUAL-SEP.md section 8), in the operator's words: the aim, what is new, the carry, what to expect, what each class would say, what to film, what the film and the page
decide, what a panic looks like and what counts as a result. Rung 13 is rung 12's form with the box of 90 s instead of 300 s (tools/sp11_stick_bundle_rung13.py): boot 34 ran rung 12's record, the guest went on past
the xART call to launchd's daemons, and the Surface restarted itself about 123 s after the MON CALL line with no report page and no panic text (tools/sp11_stick_bundle_panel_rung13.py, the keyed block of section 0a).
The cause is UNKNOWN. A box that ends the run before that time makes the monitor print its page, and the film then shows whether the restart still comes with the guest stopped.

The aim is TWO questions that one film answers: does the monitor end the run and print its page at the box, and does the Surface still restart, and when? The classes are read in order and a film is in the first class that
fits (CARRY STOPPED, (iii) PANIC OR OTHER STOP, (ii) RESTART BEFORE THE PAGE, (i) PAGE AT THE BOX, NO STOP, NOT A RESULT): they are exclusive and leave no film without one. Every time of a class is counted from T0 and takes the box
from the record (`box_s`).

Evidence: EXPERIMENTAL, hardware NOT RUN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung7d as d7  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung9d as d9  # noqa: E402
import sp11_stick_bundle_panel_rung12d as d12  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402

BOOT34_END_S = 123               # boot 34: the first blank frame, 123.4 s after the first kernel text (30 fps), INFERRED 123 s after the MON CALL line
TOLERANCE_S = 10                 # what the film's frames and the unknown offset of T0 allow when a restart is compared with boot 34's
AFTER_PAGE_S = 200               # the film runs this long after the page (tools/sp11_stick_bundle_panel_rung13.py FILM_AFTER_S)
PAGE_OVER_BOX_S = 1              # the page is due about this long after the box: the prepare and the clean took 0.185 to 0.65 s in boots 27, 32 and 33, and the page is drawn after them (INFERRED)


def heading(box_s):
    return f'5d. Rung 13: the aim, what is new, the carry, what to film, what counts as a result (the box of {box_s} s, after boot 34\'s restart; wait of {r9.CPU_WAIT_S} s)'


def times(box_s, wait_s):
    """The times of the classes, from T0: the page is due at `due`, the guide's wait for it ends at `wait_s`, boot 34's restart is at BOOT34_END_S (within TOLERANCE_S)."""
    return dict(due=box_s + PAGE_OVER_BOX_S, lo=BOOT34_END_S - TOLERANCE_S, hi=BOOT34_END_S + TOLERANCE_S, wait=wait_s)


def new_text(panel):
    """WHAT IS NEW: rung 12's form with the box of 90 s, the numbers of the builder's comparison with rung 12's own guest."""
    c = panel['rung13']['diff']
    d = c['diff']
    return (f'WHAT IS NEW beyond rung 12 (record {r13b.RUNG12_RECORD[:8]}...{r13b.RUNG12_RECORD[-5:]}, boot 34: section 0a). The monitor (053a239f..., inside SNAPMON-M1-ACK.BIN), the root-carry pair, the runner '
            f'(Q1N1-PAYLOAD.EFI af76e0bf...), the reporter\'s lines, the panel, serial=2, the three store classes, let_panic, the acknowledge, the PMU\'s clock, the device tree ({d["nodes"][1]} of {d["nodes"][0]} nodes), the command '
            f'line (cpu_boot_timeout_secs=360), the 6,144 MiB of RAM, the root, the ISC, the SEP firmware preload at 0X{d["preload"]["dest"]:X} and the SEP model\'s flags word 15 (the xART service) are rung 12\'s, byte for byte in '
            f'GUEST.DAT but for ONE word. WHAT CHANGES is one word of data in GUEST.DAT: PARAMS word 24, watchdog_seconds, the time box, goes from {c["params"][0][1]} to {c["params"][0][2]}. NOTHING ELSE changes: no register, no '
            f'system-register class, no store class, no device-tree property, no preload, no chunk and no byte of GUEST.DAT\'s size ({d["guest_bytes"][1]:,} bytes in {d["count"]} chunks, rung 12\'s): ONE chunk, PARAMS, has '
            'another SHA-256, and so the file has its own. THE BOX is the monitor\'s own stop timer: it is armed at the guest\'s first instruction, after the monitor\'s prepare, and ends the run 90 s later '
            '(probes/xnuboot/clock_timer.c, a file read on the host; boots 20, 25 and 27 ended at their boxes: OBSERVED once each); the page\'s TICKS counts the whole call, so it is the box plus the prepare and the clean '
            '(boots 27, 32 and 33: 0.185 s, 0.65 s and 0.65 s over). The carry before the call is not in the box. The guest\'s own panic for the CPU that never comes (cpu_boot_timeout_secs=360, about 362 s after the call) is far '
            'outside it. The chain\'s next step after xars, `uniform` (a scheduler change), is NOT taken: it is another change, and nothing in boot 34 points at it (INFERRED).')


def fixed_text(panel):
    """WHAT DOES NOT CHANGE: rung 9's, with the restart that this record reads as a result of its own."""
    return d12.patched_once(d9.fixed_text(panel), ('a restart or a reset before the report is NOT A RESULT for M1 (section 5a) and the boot is not retried',
                                                   'a restart or a reset before the report is NOT A RESULT for M1 (section 5a), is class (ii) of this record (below) and the boot is not retried'))


def exposure_text(box_s):
    """THE EXPOSURE: what this record asks of the unit, and the restart of boot 34, which it does not create."""
    return (f'THE EXPOSURE (INFERRED from the sources, read on the host). This record adds none beyond WHAT DOES NOT CHANGE: the xART service ran in boot 34 (INFERRED from its film), and the box is shorter than boot 34\'s run, '
            f'so one CPU is loaded for up to {box_s} s after the carry and not for about 123 s. The restart that ended boot 34 is NOT an exposure that this record creates (its cause is UNKNOWN); if it comes again the record is '
            'built to see it. The stick is read by the runner and written by nothing but the Shell\'s marker, whatever the Surface does (section 0b). Self-restarts have been seen before (boot 4, boot 7 and the `cpuon` step 2, '
            'and boot 34: the operators\' reports and film, causes UNKNOWN), and the unit and the stick were used again after them (INFERRED).')


def aim_text(panel, wait_s):
    """THE AIM: the two questions, what boot 34 showed, what each answer would say and the candidates for the restart."""
    t = times(panel['run']['box_s'], wait_s)
    return ('THE AIM. Two questions that one film answers. (1) Does the monitor end the run by its own stop timer, 90 s after the guest\'s first instruction, and print its page, with this guest in launchd\'s daemons? Boot 34 '
            f'never showed a page. (2) Does the Surface still restart by itself, and when? Boot 34\'s restart came {BOOT34_END_S} s after the first kernel text (INFERRED: after the MON CALL line), with the box at 300 s. WHAT EACH '
            f'ANSWER WOULD SAY (INFERRED; one boot decides nothing for good): if the page stands for {AFTER_PAGE_S} s with no restart, the restart needs the guest to be running; if the page stands and the Surface restarts anyway, '
            'about as in boot 34, the restart does not depend on the guest: it is a clock that starts at the call, or the environment (power, heat, the embedded controller); if the Surface restarts before the page, the monitor\'s '
            f'stop or return path is in question (the page was due at about T0 + {t["due"]} s) or the restart is earlier than boot 34\'s. THE CANDIDATES for the restart (INFERRED or UNKNOWN; files/boot34-reset-report.md of the '
            'session, a read of the code and not a run): (a) a guest-requested reset (the chip-reset window, WD1, an SMC): disfavoured, because each route through the monitor ends in a stop and a page; (b) a CPU or fabric stall '
            'followed by a secure or SoC watchdog bite, or a hang in the monitor\'s own return path; (c) a firmware-first fatal error; (d) power, battery, heat or the embedded controller (boot 34 was on AC power at 80 percent battery, as the operator stated: a thermal or battery cut is disfavoured, INFERRED; heat itself is not measured); (e) the operator '
            '(not supported by the reflection in boot 34\'s film). This record tells the guest-caused family from the clock-caused one; it does not name the cause. WHAT IT CANNOT SHOW (UNKNOWN): which agent restarted the '
            'Surface; any temperature; the SEP model\'s traffic (the page has no counter for it); the guest\'s text beyond what the film reads.')


def carry_text(panel):
    """THE CARRY: rung 12's, with boot 34's course of it."""
    text = d12.carry_text(panel)
    return d12.patched_once(text, ('THE CARRY (boots 32 and 33 ran it,', 'THE CARRY (boots 32, 33 and 34 ran it,'),
                            ('so the carry took what boot 32\'s took; the wrapper\'s lines between were not re-read (UNKNOWN).',
                             'so the carry took what boot 32\'s took; the wrapper\'s lines between were not re-read (UNKNOWN). WHAT BOOT 34 SHOWED OF IT (OBSERVED once; the coordinator\'s reading of its film): the READ lines from 10.4 s '
                             'to 50.4 s, the HASH lines to 58.4 s, the five `PAYLOAD LOADED` lines and `PAYLOAD READY FILES=5 RANGES=8 CODE=2` at 60.4 s and the blue bounce at 62.4 s; then q1n1\'s static EL2 foothold page (`EL2 '
                             'CONFIRMED AFTER EXITBOOTSERVICES`, `UPTIME 0 S`) from 64.4 s to 109.2 s with NO wrapper line (`PAYLOAD VERIFY`, `PAYLOAD CALL 0`, `SNAPMON` lines, `MON CALL`) on any frame, where boot 33\'s film had '
                             'them (UNKNOWN why); the kernel\'s text began at 109.27 s.'),
                            ('THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOTS 32 AND 33 TOOK', 'THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOTS 32 TO 34 TOOK'),
                            ('nothing of the carry: the file is the size of boot 33\'s,', 'nothing of the carry: the file is the size of boot 33\'s and boot 34\'s,'),
                            ('Boots 32 and 33 passed all of them (boot 33 by the fact that its guest ran); this record changes one word of data in a file of boot 33\'s size',
                             'Boots 32, 33 and 34 passed all of them (boots 33 and 34 by the fact that their guest ran); this record changes one word of data in a file of boot 34\'s size'))


def expect_text(panel, wait_s):
    """WHAT TO EXPECT: the course of the run from the MON CALL line, in boot 34's film times."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    return ('WHAT TO EXPECT. As in boots 21, 24 to 28 and 32 to 34: from the MON CALL line the panel is cleared and fills with the kernel\'s log, and the SNAPREP report page appears on its right when the guest has stopped: '
            f'at the end of the box ({box_s} s after the guest\'s first instruction, so about T0 + {t["due"]} s) if the guest goes on, sooner on another stop. Boot 34 went on like this (OBSERVED once; seconds after the first '
            'kernel text, INFERRED T0): `hello, launchd` at 6 s; `SEP EP 1 enabled` and the RecoveryOS note at 15 s; `Early boot complete. Continuing system boot.` at 21 s; `SEP EP 2 enabled` and `SEP EP 2 disabled` at 55 s; '
            'AppleSEPKeyStore lines with `ret: e00002c2` at 74 s; `BootPolicy: assert: success` at 81.5 s; a wall of `Failed to bootstrap path ... error = 37` at 71 to 82 s; `disk1: device is write locked.` at 92 s; the daemons '
            f'(recoveryosd, Installer Progress, notifyd, tccd, cfprefsd, syslogd) from 99 s to the last readable line at 123 s. A stop at {box_s} s ends such a run between the `BootPolicy` line and the write-locked lines; '
            'the guest\'s pace varies from boot to boot by many seconds (INFERRED), and none of these lines is promised or required: boot 32 printed the write-locked lines, the frames of boot 33 that were read did not '
            'show them, and boot 34 did. '
            + d12.NOISE + ' A silent stretch is not a failure by itself: a boot task that waits is silent. A dark panel is expected for part of the time when the kernel clears it; it is a restart only if the Shell\'s countdown, '
            f'the runner\'s first lines or a logo come back (in boot 34 the white Windows logo came 8.8 s after the panel went blank). {d12.d11.r2.force_off(wait_s)}. {d12.d11.r2.COUNT.format(wait=wait_s)}')


def predicts_text(panel, wait_s):
    """WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT: no class is predicted over another; what each says."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    return ('WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT (INFERRED; no probabilities; nothing of this box has run). THE CAUSE OF BOOT 34\'S RESTART IS UNKNOWN, so no class below is predicted over another. What each says: '
            f'(i) THE PAGE APPEARS at about T0 + {t["due"]} s with MON STOP WATCHDOG, PANIC=0 and the guest\'s last lines on the panel: the box ended the run and the monitor\'s stop and return path work with this guest; read the film '
            f'beyond the page for {AFTER_PAGE_S} s: no restart means that the restart needs the guest to be running; a restart at about T0 + {BOOT34_END_S} s with the page up means a clock from the call or '
            f'the environment. (ii) THE SURFACE RESTARTS BEFORE THE PAGE, with no page: the restart is earlier than the page was due, or the page was not drawn; compare the time with T0 + {BOOT34_END_S} s (wall-clock or '
            f'early). (iii) A PANIC OR ANOTHER STOP: the text or the page names it. FALSIFIERS of what the record assumes: a page that does not come by T0 + {t["wait"]} s with no restart (NO STOP: the stop timer did not '
            f'end the run, or the page was not drawn: boot 34\'s film shows none of the wrapper\'s lines either); a TICKS far above {box_s * 19_200_000:,} on a WATCHDOG page (the stop path took long); a guest that does not reach the daemons by {box_s} s (the film\'s own times are the comparison); the carry '
            'taking more than boots 32 to 34 did. THE LAST LINE OF THE LOG AND THE TIME OF ITS LAST CHANGE are a result in every class that has no panic text; the page has no counter of the SEP model\'s traffic, so '
            'the kernel\'s lines are the only sign that the model was used. A PC= of the page at the idle routine\'s `wfi` (boots 25, 27 and 32: OBSERVED once each) means a guest that waits; another address, a busy one.')


def filming_text(panel, wait_s):
    """THE FILM: the whole run without stopping, until 200 s after the page or the restart, with the times and the sharp photograph of the page."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    return ('THE FILM is rung 9\'s, boot 28\'s and boots 32\'s to 34\'s, from the Shell\'s countdown through THE CARRY (the runner\'s progress lines, then a still page, which the film times), with one camera framed on the panel in '
            'one orientation from the first frame to the last, and WITHOUT A STOP (boot 34\'s film of 242 s at 30 frames a second, 3840 x 2160, was read to a hundredth of a second: OBSERVED once). FOR THIS RECORD, ASKED: (1) film '
            f'the whole run up to {AFTER_PAGE_S} s after the report page has appeared or until the Surface restarts and what appears has been on the panel for 10 s, whichever comes first, and do not stop when the page appears: '
            f'the page is not the end of what is asked; (2) note aloud on the video the time of day at the start, whether the charger is connected and the battery\'s percentage, and say the time of day when the page appears, when '
            'the panel goes dark and when anything comes back; (3) a SHARP PHOTOGRAPH OF THE REPORT PAGE as soon as it is up (the whole page, close, without glare), with a second camera or phone while the first goes on filming; '
            'with one camera only, the film at its best resolution is the record of the page; (4) if a panic is on the panel, a second camera on the top-left quarter of the panel or 4 frames a second or more on the whole '
            'panel, and the three stills of its text (top band, middle, bottom) as step 6 says; (5) DO NOT TOUCH THE SURFACE during the run, from the countdown to the end of the film: no key, no button, no cable, no hand on it, '
            'and do not wake it or press Power when the panel goes dark; a restart by itself is what this record asks to see, and a touch would hide it; if it restarts on its own again, switch it off at the logo as step 6 says '
            '(boot 34\'s film shows the operator steady with both hands on the phone: '
            f'OBSERVED). The film runs about {-(-(d12.d11.CARRY_FILM_S + box_s + AFTER_PAGE_S) // 60)} minutes (section 5c, step 2: an estimate, not a measurement). T0 is the MON CALL line if it is on the film; in boot 34 it '
            'was not, and T0 is then the first frame in which the panel is cleared and shows the kernel\'s text (boot 34: 109.27 s of its film).')


def decides_text(panel, wait_s):
    """WHAT THE FILM AND THE PAGE DECIDE: in order, the carry, T0, the panel, the page, and what comes after the page."""
    t = times(panel['run']['box_s'], wait_s)
    return ('WHAT THE FILM AND THE PAGE DECIDE (what this record changes has not been seen; boots 21, 24 to 28 and 32 to 34 are the comparison, OBSERVED once each). In this order: (1) THE CARRY: the lines and their times against '
            'boots 32 to 34 (THE CARRY above). (2) T0 and the stretch to the first kernel text. (3) THE PANEL: panic text (class (iii)), or a restart (class (ii)) with the film second of the first dark frame, of the logo and of '
            f'anything that follows. (4) THE PAGE, if there is one: its time after T0 (due at about {t["due"]} s), the MON STOP kind, MON STATUS=OK ENTERED=0X1, TICKS, PANIC=, MON EXIT, MON GX PC= and the counters '
            '(MON CNT: TRAPS, MMIORD, MMIOWR, UARTTX), the lines of section 5b one by one; a page with every row of section 5a that applies is M1 PASSED beside the class. (5) WHAT COMES AFTER THE PAGE: the film second at which '
            f'the Surface restarts, or that it does not within {AFTER_PAGE_S} s after the page. The last kernel line before the page or the restart and its time are a result in every class that has no panic text.')


def panic_text():
    """WHAT A PANIC LOOKS LIKE: boot 33's and boot 28's; boot 34 showed none."""
    return ('WHAT A PANIC LOOKS LIKE (boots 24, 28 and 33 showed one each, OBSERVED once each; boot 34 showed none). A KERNEL PANIC is `panic(cpu 0 caller 0x...): ` and a reason; boot 33\'s read `Timed out waiting 15000000000 ns '
            'for endpoint 0x7?617273` (BootPolicyUserClient) and, nested, `REQUIRE fail: !booted @ AppleSEPUserClient::DispatchUserClientLynxGetCPSN`. A USERSPACE PANIC is boot 28\'s: launchd prints `Boot task failed: NAME` and '
            '`Panicking in 3 seconds.`, and the kernel panics with `userspace panic: boot task failure: NAME`; nested panics follow, then `wdog: panic chipreset`, and about a second later MON STOP S2_FAULT at the kernel\'s '
            'chip-reset path (boots 24 and 28): a later stop and not a result of its own. THE TEXT AND THE LINES BEFORE IT ARE THE RESULT: the coordinator transcribes the first lines verbatim from the film and the stills; '
            'the class is RUNG 13 (iii).')


def results_paragraphs(panel, run, wait_s):
    """The classes of rung 13, one paragraph each, in the operator's words, read in this order from the film, the stills and the page: the first class that fits is the film's. CARRY STOPPED is rung 12's own."""
    box_s, t = run['box_s'], times(run['box_s'], wait_s)
    carry = d12.results_paragraphs(panel, run, wait_s)[1].replace('RUNG 12 CARRY STOPPED', 'RUNG 13 CARRY STOPPED', 1)
    assert carry.startswith('RUNG 13 CARRY STOPPED'), 'the classes of rung 12 have changed'
    carry = d12.patched_once(carry, ('(boots 28, 32 and 33 passed the read, the hash, the placement, the descriptor, the read above 4 GiB and the flush: a refusal that is new would not come from what this record changes, one word of '
                                     'data in a file of boot 33\'s size)',
                                     '(boots 28, 32, 33 and 34 passed the read, the hash, the placement, the descriptor, the read above 4 GiB and the flush: a refusal that is new would not come from what this record changes, one word '
                                     'of data in a file of boot 34\'s size)'))
    head = ('THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside rung 13\'s. The carry is read first, then the panel, then the page; a film is in the first class below that fits, in this order, and every film '
            f'fits one. T0 is the MON CALL line, or, if it is not on the film, the first frame in which the panel is cleared and shows the kernel\'s text. The page is due at about T0 + {t["due"]} s (the box, {box_s} s after '
            f'the guest\'s first instruction, plus the prepare and the clean) and the wait of step 5 for it ends at T0 + {t["wait"]} s. The aim of this rung is two answers, whether the monitor ends the run and prints its '
            'page, and whether the Surface still restarts and when: classes (i) and (ii) give them, (iii) says that the guest stopped for another reason, NO STOP and NOT A RESULT are the failures of the record, and CARRY STOPPED '
            'says that the guest never ran.')
    other = ('RUNG 13 (iii) PANIC OR OTHER STOP: before or instead of the page of class (i) the panel shows a panic text (a kernel panic, launchd\'s `userspace panic`, a nested panic), whatever the page says; or the page is there '
             'with a MON STOP of any kind but WATCHDOG (S2_FAULT, DEVICE_RESET, UNNAMED, PANIC_ENTRY, ASYNC, SERROR), or with PANIC= not 0, or it is a page of M1\'s FINDING or FAILED kinds (MON EL2 FAULT, MON QUARANTINE, MON REGS '
             'RESTORED=NO, MON PREPARE FAILED); the Surface may restart after it, which is noted and is not a class of its own. THE RESULT is the text or the stop with its PC=, A=, B=, the last kernel line and the times from '
             'T0: the coordinator transcribes the first lines of a panic verbatim and hands them back. MON STOP DEVICE_RESET would mean that the guest armed a device model\'s watchdog under this monitor (wdt=-1 is meant to '
             'keep it off: INFERRED). A MON STOP UNNAMED with A=0X2D00000003 or A=0X2D00000006 and B= in 0X282600000..0X282609000 is the xART service refusing a request (INFERRED from the sources). MON STOP S2_FAULT with A= in '
             '0X300734004..0X30073400C is the CPU-start stores again, which the acknowledge covers: it is not expected. A S2_FAULT at the kernel\'s chip-reset path after a panic text is a later stop and not a result of its own.')
    restart = (f'RUNG 13 (ii) RESTART BEFORE THE PAGE: no panic text and no report page, and the Surface restarts by itself after the carry (the panel goes dark and the Windows or Surface logo, a menu or the Shell\'s countdown comes back; '
               f'in boot 34 the logo came 8.8 s after the blank), before the page has appeared. THE RESULT IS THE TIME of the first dark frame after T0, and what the film shows next. Readings (INFERRED; the cause stays UNKNOWN, and a '
               f'restart before the page is NOT A RESULT for M1: section 5a): (a) before T0 + {t["due"]} s: the restart came before the box could end the run, earlier than boot 34\'s by more than {BOOT34_END_S - t["due"]} s, so it is not '
               f'a fixed {BOOT34_END_S} s after the call; (b) from T0 + {t["due"]} s to T0 + {t["lo"]} s: the page was due and did not come, and the restart is earlier than boot 34\'s: the monitor\'s stop or return path did not '
               f'report, or the restart overtook it; (c) from T0 + {t["lo"]} s to T0 + {t["hi"]} s: boot 34\'s time again, within the film\'s error, with the box long over: the page that was due did not come and the restart does '
               f'not follow the guest\'s stop (a clock from the call, or a hang of the stop path: UNKNOWN which); (d) after T0 + {t["hi"]} s up to the wait of step 5: later than boot 34\'s and still with no page. A film that shows the '
               'carry\'s lines coming back is CARRY STOPPED and not this class.')
    page = (f'RUNG 13 (i) PAGE AT THE BOX: the SNAPREP report page appears, at any time up to T0 + {t["wait"]} s, with MON STATUS=OK ENTERED=0X1, MON STOP WATCHDOG and PANIC=0 and no panic text before it. Its TICKS is '
            f'{box_s * 19_200_000:,} (the box at 19.2 MHz) plus the prepare and the clean: a TICKS at or below {box_s * 19_200_000:,} proves row e of section 5a, and a larger one does not fail it for a WATCHDOG stop; boots 27, 32 '
            f'and 33 were 0.185 s, 0.65 s and 0.65 s over. THE RESULT is the page (section 5b line by line: PC=, the counters, MON EXIT) with the guest\'s last kernel lines and the time of the page after T0, and then what comes '
            f'after it, read from the film for {AFTER_PAGE_S} s after the page: (a) the page stands and the Surface does not restart in that time: the guest, stopped by the monitor, is not restarted by whatever restarted it in '
            f'boot 34 (INFERRED; one boot: the restart needs the guest to be running); (b) the Surface restarts with the page up before T0 + {t["lo"]} s: earlier than boot 34\'s, and with the guest '
            f'stopped; (c) the Surface restarts with the page up from T0 + {t["lo"]} s to T0 + {t["hi"]} s: boot 34\'s time again with the guest stopped, so the restart does not depend on the guest (INFERRED: a clock from the '
            f'call, or the environment); (d) the Surface restarts with the page up after T0 + {t["hi"]} s and within {AFTER_PAGE_S} s of the page: later than boot 34\'s. In every reading the film second of the restart '
            'and what appears next are the result.')
    no_stop = (f'RUNG 13 NO STOP: no page, no panic text and no restart by T0 + {t["wait"]} s: the panel shows the kernel\'s text standing still or changing, a static screen or a dark panel with no logo. That is M1 FAILED (no '
               f'controlled stop: row d of section 5a; a panel still dark then is NOT A RESULT) and it says EITHER that the stop timer did not end the run at {box_s} s with this guest (INFERRED: it is the EL2 physical timer, '
               'which EL1 cannot mask) OR that the page was not drawn: boot 34\'s film shows none of the wrapper\'s lines before the call (UNKNOWN why), so a missing page alone does not tell the two apart. '
               f'Kernel text that is still changing after T0 + {box_s + 1} s shows that the stop did not happen; text that stands still does not tell them apart (the logs of boots 32 and 33 stood still while the guest ran on). '
               'FORCE OFF as step 5 says, no stills first. THE RESULT is the last line, the time of its last change and what the panel showed at T0 + '
               f'{t["wait"]} s. A static screen that is the runner\'s page with no kernel text is CARRY STOPPED.')
    unread = ('RUNG 13 NOT A RESULT: a film that does not let the coordinator read the panel for text or for MON STOP (too soft, too dark, the report unreadable under the kernel\'s text, moved or stopped before the end of '
              'the wait), or that shows neither T0 nor the carry\'s end. It says nothing about the guest or the restart: the record did not reach its aim, and the boot is repeated only with the same files, after '
              'the coordinator has found the cause, if PAYLOAD CALL 0 did not print; a boot that printed it has spent the approval (section 5c).')
    return (head, carry, other, restart, page, no_stop, unread)


def section_5d(panel, wait_s):
    """Section 5d of the record of rung 13, after 5c, in the operator's words. `wait_s` is the silence rule's wait for the box (the guide's silence_s)."""
    box_s = panel['run']['box_s']
    texts = (new_text(panel), fixed_text(panel), exposure_text(box_s), aim_text(panel, wait_s), carry_text(panel), expect_text(panel, wait_s), predicts_text(panel, wait_s), filming_text(panel, wait_s), d7.page_text(),
             decides_text(panel, wait_s), panic_text(), *results_paragraphs(panel, panel['run'], wait_s))
    return (heading(box_s), *(line for text in texts for line in m1t.wrap(text, 3, 6)))
