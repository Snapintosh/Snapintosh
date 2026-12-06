# SPDX-License-Identifier: MIT
"""Section 5d of the record of rung 14 (docs/SP11-VIRTUAL-SEP.md section 9), in the operator's words: the aim, what is new, the carry, what to expect, what each class would say, what to film, what the film and the
page decide, what a panic looks like and what counts as a result. Rung 14 is rung 13's form with the box of 110 s instead of 90 s (tools/sp11_stick_bundle_rung14.py). Boot 35 ran rung 13's record: the monitor ended
the run at 90.65 s with MON STOP WATCHDOG and PANIC=0 and the page stood to the end of the film, which ended 10 s after it and 6 to 8 s before boot 34's restart point; boot 34 (rung 12) had restarted by itself about
123 s after the first kernel text with no page (tools/sp11_stick_bundle_panel_rung14.py, the keyed blocks of section 0a). The cause of boot 34's restart is UNKNOWN. A box that ends the run about 13 s before that point
shows the guest closer to it, and the film, kept running, shows whether the Surface still restarts and when.

The aim is TWO questions that one film answers: does the guest survive to the box and does the monitor end the run and print its page, and does the Surface still restart, and when? The classes are read in order and a
film is in the first class that fits (CARRY STOPPED, (ii) PANIC OR OTHER STOP, (iii) RESTART WITH NO PAGE, (iv) PAGE, THEN RESTART, (i) PAGE, NO RESTART, (v) ANYTHING ELSE): they are exclusive and leave no film
without one. Every time of a class is counted from T0 and takes the box from the record (`box_s`); the words that are rung 13's are tools/sp11_stick_bundle_panel_rung13d.py's, called for this box.

Evidence: EXPERIMENTAL, hardware NOT RUN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung7d as d7  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung13d as d13  # noqa: E402
import sp11_stick_bundle_rung14 as r14b  # noqa: E402

patched_once = d13.d12.patched_once
BOOT34_END_S, TOLERANCE_S, AFTER_PAGE_S, PAGE_OVER_BOX_S = d13.BOOT34_END_S, d13.TOLERANCE_S, d13.AFTER_PAGE_S, d13.PAGE_OVER_BOX_S
times = d13.times
TICKS_HZ = 19_200_000
CLEAN_BOUND_S = 44.6              # section 4's bound for the clean of this guest: the page's TICKS is the box plus the prepare and the clean
BOOT35 = dict(traps=8_759_066, steps=520_975, calls=551_781)     # the counters of boot 35's page (90.65 s): a guest that runs 20 s longer cannot have counted fewer (INFERRED)
EARLY_BOOT_S, HELLO_S, CARRY_LIMIT_S = 40, 15, 135              # boot 34 read 21 s and 6 s after T0, boot 35 about 24 s and 8 s; the carry took 110 s (boots 32 and 33) to 120.4 s (boot 35) to T0


def heading(box_s):
    return f'5d. Rung 14: the aim, what is new, the carry, what to film, what counts as a result (the box of {box_s} s, after boot 35\'s stop and boot 34\'s restart; wait of {r9.CPU_WAIT_S} s)'


def new_text(panel):
    """WHAT IS NEW: rung 13's form with the box of 110 s, the numbers of the builder's comparison with rung 13's own guest."""
    c = panel['rung14']['diff']
    d = c['diff']
    return (f'WHAT IS NEW beyond rung 13 (record {r14b.RUNG13_RECORD[:8]}...{r14b.RUNG13_RECORD[-5:]}, boot 35: section 0a). All of GUEST.DAT but ONE word is rung 13\'s, which is rung 12\'s, byte for byte, and so are the '
            f'monitor (053a239f..., inside SNAPMON-M1-ACK.BIN), the root-carry pair, the runner (Q1N1-PAYLOAD.EFI af76e0bf...), the reporter\'s lines, the stores, let_panic, the acknowledge, the device tree '
            f'({d["nodes"][1]} of {d["nodes"][0]} nodes), the command line (cpu_boot_timeout_secs=360), the RAM, the root, the ISC, the SEP preload at 0X{d["preload"]["dest"]:X} and the flags word 15 (the xART service). '
            f'WHAT CHANGES: PARAMS word 24, watchdog_seconds, the time box, goes from {c["params"][0][1]} to {c["params"][0][2]}: ONE chunk, PARAMS, has another SHA-256 and so the file has its own, of rung 13\'s size '
            f'({d["guest_bytes"][1]:,} bytes in {d["count"]} chunks). THE BOX is the monitor\'s own stop timer: armed at the guest\'s first instruction, after the monitor\'s prepare, it ends the run '
            f'{panel["run"]["box_s"]} s later (probes/xnuboot/clock_timer.c, a file read on the host; boots 20, 25, 27, 32, 33 and 35 ended at their boxes: OBSERVED once each); the page\'s TICKS counts the whole call: the box '
            'plus the prepare and the clean (boots 27, 32, 33 and 35: 0.185 s, 0.65 s, 0.65 s and 0.65 s over). The carry is not in the box. The guest\'s own panic for the CPU that never comes '
            '(cpu_boot_timeout_secs=360, about 362 s after the call) is far outside it. The chain\'s next step, `uniform` (a scheduler change), is NOT taken: nothing in boots 34 and 35 points at it (INFERRED).')


def fixed_text(panel):
    """WHAT DOES NOT CHANGE: rung 13's, with the class that a restart with no page is in."""
    return patched_once(d13.fixed_text(panel), ('is class (ii) of this record (below) and the boot is not retried', 'is class (iii) of this record (below) and the boot is not retried'))


def exposure_text(box_s):
    """THE EXPOSURE: what this record asks of the unit, the stop that boot 35 showed, and the restart of boot 34, which it does not create."""
    return patched_once(d13.exposure_text(box_s), ('the xART service ran in boot 34 (INFERRED from its film), and the box is shorter than boot 34\'s run, so one CPU',
                                                   'the xART service ran in boots 34 and 35 (INFERRED from their films), the monitor stopped this guest at 90.65 s in boot 35 (OBSERVED once), and the box is shorter than boot 34\'s run and 20 s longer than boot 35\'s, so one CPU'))


def aim_text(panel, wait_s):
    """THE AIM: the two questions, what boots 34 and 35 showed, what each answer would say and the candidates for the restart."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    return (f'THE AIM. Two questions that one film answers, as in rung 13, asked of a guest that runs {box_s - r14b.RUNG13_BOX_S} s longer than boot 35\'s. (1) Does the guest survive to {box_s} s, and does the monitor end the run by its own '
            f'stop timer, {box_s} s after the guest\'s first instruction, and print its page, with this guest in launchd\'s daemons? Boot 35 did so at 90 s (OBSERVED once); boot 34 never showed a page. (2) Does the Surface '
            f'still restart by itself, and when? Boot 34\'s restart came {BOOT34_END_S} s after the first kernel text (INFERRED: after the MON CALL line), with the box at 300 s; boot 35\'s film ended 10 s after its page and its '
            f'photographs 6 to 8 s short of that point. WHAT EACH ANSWER WOULD SAY (INFERRED; one boot decides nothing for good): a page at about T0 + {t["due"]} s that stands for {AFTER_PAGE_S} s with no '
            f'restart says that the restart needs the guest to be running past {box_s} s (or something that a stopped guest does not have), and not a clock from the call or the environment alone; a page and then a restart, '
            'about as in boot 34, says that the restart does not depend on the guest: a clock that starts at the call, or the environment (power, heat, the embedded controller); a restart before the page says that it is not '
            f'a fixed time after the call (boot 35\'s guest ran to 90.65 s without one); the stop or return path is in question if the page was due and none came. THE CANDIDATES for the restart (INFERRED or UNKNOWN; files/boot34-reset-report.md '
            'of the session, a read of the code and not a run): a guest-requested reset through the monitor (disfavoured: it would have ended in a stop and a page), a CPU or fabric stall followed by a secure or SoC '
            'watchdog bite, a hang in the monitor\'s own return path, a firmware-first fatal error, and power, battery, heat or the embedded controller (boot 34 was on AC power at 80 percent battery, as the operator '
            'stated: a thermal or battery cut is disfavoured, INFERRED). This record tells the guest-caused family from the clock-caused one; it does not name the cause. WHAT IT CANNOT SHOW (UNKNOWN): which agent '
            'restarted the Surface; any temperature; the SEP model\'s traffic (the page has no counter for it); the guest\'s text beyond what the film reads.')


def carry_text(panel):
    """THE CARRY: rung 13's (boot 34's course of it), with boot 35's."""
    return patched_once(d13.carry_text(panel), ('THE CARRY (boots 32, 33 and 34 ran it,', 'THE CARRY (boots 32 to 35 ran it,'),
                                               ('the kernel\'s text began at 109.27 s.', 'the kernel\'s text began at 109.27 s. WHAT BOOT 35 SHOWED OF IT (INFERRED: the film report\'s text recognition and frame brightness, no frame read by eye): the q1n1 page from about 73 s of '
                                                'its film, the wrapper\'s lines over it from about 77 s, and the kernel\'s text from about 120 s, about 11 s later than boot 34\'s: the carry is not a fixed number of seconds.'),
                                               ('THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOTS 32 TO 34 TOOK', 'THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOTS 32 TO 35 TOOK'),
                                               ('the file is the size of boot 33\'s and boot 34\'s,', 'the file is the size of boot 33\'s, boot 34\'s and boot 35\'s,'),
                                               ('Boots 32, 33 and 34 passed all of them (boots 33 and 34 by the fact that their guest ran); this record changes one word of data in a file of boot 34\'s size',
                                                'Boots 32 to 35 passed all of them (boots 33 to 35 by the fact that their guest ran); this record changes one word of data in a file of boot 35\'s size'))


def expect_text(panel, wait_s):
    """WHAT TO EXPECT: the course of the run from the MON CALL line, in boot 34's film times and boot 35's stop."""
    box_s = panel['run']['box_s']
    return patched_once(d13.expect_text(panel, wait_s), ('As in boots 21, 24 to 28 and 32 to 34:', 'As in boots 21, 24 to 28 and 32 to 35:'),
                        (f'A stop at {box_s} s ends such a run between the `BootPolicy` line and the write-locked lines;',
                         'Boot 35 went on alike, about 11 s later in its film (INFERRED), and was stopped at 90.65 s with its last launchd stamp near 00:00:18.7 (OBSERVED once). '
                         f'A stop at {box_s} s ends such a run after the write-locked lines of 92 s and inside the stretch of the daemons (99 s to 123 s in boot 34);'),
                        ('the frames of boot 33 that were read did not show them, and boot 34 did.', 'the frames of boot 33 that were read did not show them, and boots 34 and 35 did.'))


def predicts_text(panel, wait_s):
    """WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT: no class is predicted over another; what each says, and a threshold for every falsifier."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    ticks, bound = box_s * TICKS_HZ, -(-int((box_s + CLEAN_BOUND_S) * TICKS_HZ) // 10_000_000) * 10_000_000
    return ('WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT (INFERRED; no probabilities; nothing of this box has run). THE CAUSE OF BOOT 34\'S RESTART IS UNKNOWN, so no class is predicted over another; what each says is in THE '
            f'RESULTS below: (i) a WATCHDOG page at about T0 + {t["due"]} s and no restart in the {AFTER_PAGE_S} s after it, (iv) the same page and a restart after it, (iii) a restart with no page, (ii) a panic or another stop, (v) '
            f'anything else. FALSIFIERS of what the record assumes, each with its threshold: '
            f'(1) NO WATCHDOG PAGE BY T0 + {t["wait"]} s with no restart (class (v): the stop timer did not end the run, or the page was not drawn: boot 34\'s film shows none of the wrapper\'s lines either); '
            f'(2) A WATCHDOG PAGE EARLIER THAN T0 + {box_s - 5} s, or with a TICKS above {bound:,} (the box, {ticks:,} ticks at 19.2 MHz, plus {CLEAN_BOUND_S} s for the prepare and the clean): the box is not counted as this record '
            f'says, or the stop path took long; (3) COUNTERS BELOW BOOT 35\'S on a WATCHDOG page (TRAPS below {BOOT35["traps"]:,}, STEPS below {BOOT35["steps"]:,} or CALLS below {BOOT35["calls"]:,}): the guest, run '
            f'{box_s - r14b.RUNG13_BOX_S} s longer, cannot have counted fewer unless it stalled; (4) `hello, launchd` not on the panel by T0 + {HELLO_S} s, or `Early boot complete. Continuing system boot.` not by T0 + {EARLY_BOOT_S} s '
            f'(boot 34: 6 s and 21 s; boot 35: about 8 s and 24 s): the guest does not go as in boots 34 and 35; (5) THE CARRY LONGER THAN {CARRY_LIMIT_S} s from the film\'s start (the Shell\'s countdown) to T0 (boots 32 to 35: '
            '110 s to 120.4 s). THE LAST LINE OF THE LOG AND THE TIME OF ITS LAST CHANGE are a result in every class that has no panic text; the page has no counter of the SEP model\'s traffic, so the kernel\'s lines are the '
            'only sign that the model was used. A PC= of the page at the idle routine\'s `wfi` (boots 25, 27 and 32: OBSERVED once each) means a guest that waits; boot 35\'s PC=0XFFFFFE000B97D268 with SPSR=0X60400204 is a '
            'running guest (OBSERVED once; INFERRED reading).')


def filming_text(panel, wait_s):
    """THE FILM: rung 13's, with the lesson of boot 35's, whose film ended 10 s after its page."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    return patched_once(d13.filming_text(panel, wait_s), ('boots 32\'s to 34\'s,', 'boots 32\'s to 35\'s,'),
                        ('and do not stop when the page appears: the page is not the end of what is asked;',
                         f'and do not stop when the page appears: the page is not the end of what is asked (boot 35\'s film ended 10 s after its page and its last photograph 6 to 8 s before boot 34\'s restart point, so the film that can tell is the one that '
                         f'runs at least {AFTER_PAGE_S} s after the page, to about T0 + {t["due"] + AFTER_PAGE_S} s);'))


def decides_text(panel, wait_s):
    """WHAT THE FILM AND THE PAGE DECIDE: rung 13's, with the classes of this record."""
    return patched_once(d13.decides_text(panel, wait_s), ('boots 21, 24 to 28 and 32 to 34 are the comparison', 'boots 21, 24 to 28 and 32 to 35 are the comparison'),
                        ('against boots 32 to 34 (THE CARRY above)', 'against boots 32 to 35 (THE CARRY above)'),
                        ('panic text (class (iii)), or a restart (class (ii))', 'panic text (class (ii)), or a restart (class (iii))'))


def panic_text():
    """WHAT A PANIC LOOKS LIKE: boot 33's and boot 28's; boots 34 and 35 showed none."""
    return patched_once(d13.panic_text(), ('boot 34 showed none)', 'boots 34 and 35 showed none)'), ('the class is RUNG 13 (iii).', 'the class is RUNG 14 (ii).'))


def results_paragraphs(panel, run, wait_s):
    """The classes of rung 14, one paragraph each, in the operator's words, read in this order from the film, the stills and the page: the first class that fits is the film's. CARRY STOPPED, the panic class and
    the two failures of the record are rung 13's own words (tools/sp11_stick_bundle_panel_rung13d.py), for this box and with the letters of this record."""
    box_s, t = run['box_s'], times(run['box_s'], wait_s)
    old = d13.results_paragraphs(panel, run, wait_s)
    carry = patched_once(old[1].replace('RUNG 13 CARRY STOPPED', 'RUNG 14 CARRY STOPPED', 1),
                         ('(boots 28, 32, 33 and 34 passed the read,', '(boots 28, 32, 33, 34 and 35 passed the read,'), ('in a file of boot 34\'s size)', 'in a file of boot 35\'s size)'))
    other = patched_once(old[2].replace('RUNG 13 (iii) PANIC OR OTHER STOP', 'RUNG 14 (ii) PANIC OR OTHER STOP', 1), ('before or instead of the page of class (i)', 'before or instead of the page of classes (i) and (iv)'))
    restart = patched_once(old[3].replace('RUNG 13 (ii) RESTART BEFORE THE PAGE', 'RUNG 14 (iii) RESTART WITH NO PAGE', 1),
                           ('A film that shows the carry\'s lines coming back is CARRY STOPPED and not this class.',
                            'A film that shows the carry\'s lines coming back is CARRY STOPPED and not this class. The page may also have been drawn and not seen: the film tells this class from NO STOP (class (v)) by the restart, '
                            'which it shows (the dark panel, then a logo), and a restart with no page seen is read here by its time; without a restart it is class (v).'))
    ticks = box_s * TICKS_HZ
    head = ('THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside rung 14\'s. The carry is read first, then the panel, then the page; a film is in the first class below that fits, in this order, and every film '
            f'fits one. T0 is the MON CALL line, or, if it is not on the film, the first frame in which the panel is cleared and shows the kernel\'s text. The page is due at about T0 + {t["due"]} s (the box, {box_s} s after '
            f'the guest\'s first instruction, plus the prepare and the clean) and the wait of step 5 for it ends at T0 + {t["wait"]} s. The aim of this rung is two answers, whether the guest survives to the box and the monitor '
            f'prints its page, and whether the Surface still restarts and when: classes (i) and (iv) give them, (iii) is a restart that the page did not precede, (ii) says that the guest stopped for another reason, (v) holds the '
            'failures of the record, and CARRY STOPPED says that the guest never ran.')
    page_head = (f'the SNAPREP report page appears, at any time up to T0 + {t["wait"]} s, with MON STATUS=OK ENTERED=0X1, MON STOP WATCHDOG and PANIC=0 and no panic text before it: the guest survived to {box_s} s and the '
                 f'monitor ended the run. Its TICKS is {ticks:,} (the box at 19.2 MHz) plus the prepare and the clean: a TICKS at or below {ticks:,} proves row e of section 5a, and a larger one does not fail it for a WATCHDOG '
                 'stop; boots 27, 32, 33 and 35 were 0.185 s, 0.65 s, 0.65 s and 0.65 s over. THE RESULT is the page (section 5b line by line: PC=, SPSR, the counters against boot 35\'s: TRAPS 8,759,066, STEPS 520,975, CALLS 551,781 '
                 'in 90.65 s, MON EXIT), the guest\'s last kernel lines and last launchd stamp (boot 35: about 00:00:18.7; boot 34: 00:00:24.06 at its last readable line), and the time of the page after T0')
    after = (f'RUNG 14 (iv) PAGE, THEN RESTART: the page of class (i) below (WATCHDOG, PANIC=0, no panic text), and the Surface restarts by itself within {AFTER_PAGE_S} s after it (the panel goes dark and a logo, a menu or the '
             'Shell\'s countdown comes back). THE RESULT is the page, as in (i), the film second of the first dark frame, q1n1\'s UPTIME on the page\'s heading if it is readable, and what the film shows next. Readings (INFERRED; one boot; the cause stays UNKNOWN): '
             f'(a) before T0 + {t["lo"]} s: earlier than boot 34\'s, with the guest stopped; (b) from T0 + {t["lo"]} s to T0 + {t["hi"]} s: boot 34\'s time again, within the film\'s error, with the guest stopped by the monitor, so the '
             'restart does not depend on the guest (a clock from the call, or the environment); (c) after T0 + '
             f'{t["hi"]} s and within {AFTER_PAGE_S} s of the page: later than boot 34\'s, with the guest stopped. In every reading the film second of the restart and what appears next are the result.')
    page = (f'RUNG 14 (i) PAGE, NO RESTART: {page_head}; and the Surface does not restart by itself in the {AFTER_PAGE_S} s after the page (the film runs that long, to about T0 + {t["due"] + AFTER_PAGE_S} s, with the page up '
            f'through T0 + {t["hi"]} s and past it). Read: the guest, stopped by the monitor {BOOT34_END_S - box_s} s before boot 34\'s restart point, is not restarted by whatever restarted boot 34\'s (INFERRED; one boot): the '
            'restart needs the guest to be running, or something else that a stopped guest does not have. A film that ends sooner than that is class (v), SHORT FILM.')
    no_stop = old[5].replace('RUNG 13 NO STOP: ', '', 1)
    unread = old[6].replace('RUNG 13 NOT A RESULT: ', '', 1)
    anything = ('RUNG 14 (v) ANYTHING ELSE, which is one of three: (a) NO STOP: ' + no_stop + ' (b) SHORT FILM: a page as in class (i) and no restart, but the film ends less than '
                f'{AFTER_PAGE_S} s after the page (boot 35\'s ended 10 s after its page): the page is read as in class (i), and the second question is UNKNOWN; the boot is not repeated for it. (c) NOT A RESULT: ' + unread)
    return (head, carry, other, restart, after, page, anything)


def section_5d(panel, wait_s):
    """Section 5d of the record of rung 14, after 5c, in the operator's words. `wait_s` is the silence rule's wait for the box (the guide's silence_s)."""
    box_s = panel['run']['box_s']
    texts = (new_text(panel), fixed_text(panel), exposure_text(box_s), aim_text(panel, wait_s), carry_text(panel), expect_text(panel, wait_s), predicts_text(panel, wait_s), filming_text(panel, wait_s), d7.page_text(),
             decides_text(panel, wait_s), panic_text(), *results_paragraphs(panel, panel['run'], wait_s))
    return (heading(box_s), *(line for text in texts for line in m1t.wrap(text, 3, 6)))
