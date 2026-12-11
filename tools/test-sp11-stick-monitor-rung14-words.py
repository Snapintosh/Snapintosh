#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The words of rung 14 of the monitor entry run (tools/sp11_stick_bundle_panel_rung14.py and ..._rung14d.py; docs/SP11-VIRTUAL-SEP.md section 9): a phrase pin and a deletion mutant for each sentence that
rung 14 says again or adds to rung 13's record (v2, 29437efe...) in sections 0, 0a, 0b, 3c, 5c and 5d: the keyed block of boot 35 (the coordinator's reading of the film and two photographs, with its own labels and
what it did not give said to be UNKNOWN), the one change (the box, 90 s to 110 s) and why, the classes of 5d (CARRY STOPPED, (ii), (iii), (iv), (i), (v)), which are in the order that the aim gives, exclusive,
with times that leave no restart and no page without one, with a missing page that may also be an undrawn one, a threshold for every falsifier and a short film that is not a result, the film and the operator's
steps (the whole run, kept rolling to 200 s after the page: boot 35's film ended 10 s after its page), and the stale sentences of rung 13's record (its box of 90 s, its classes, its 150 s wait) are in no part of
rung 14's; the older records say nothing of rung 14. The mechanism (the form, the refusals, the comparison with rung 13's own guest, the pair, the cross uses) is tools/test-sp11-stick-monitor-rung14.py, whose
fixtures run here.

    python3 tools/test-sp11-stick-monitor-rung14-words.py

The record is built here by the stand-in loader with the numbers of the real guest; what the text says of boot 35 is the coordinator's reading of one film and two photographs (OBSERVED once) or INFERRED, and
no boot of this form has run. Nothing here runs the unit: Hardware NOT RUN."""
import importlib.util
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung14_mechanism', TOOLS / 'test-sp11-stick-monitor-rung14.py')
M14 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M14)
STATE = M14.STATE
import sp11_stick_bundle_panel_rung14d as d14  # noqa: E402

FIVE_D = '5d. Rung 14: the aim'
HEAD3C = '3c. The panel as the kernel\'s console with the CPU-start stores acknowledged, let_panic, a wait of 360 s'
CLASSES = ('RUNG 14 CARRY STOPPED', 'RUNG 14 (ii) PANIC OR OTHER STOP', 'RUNG 14 (iii) RESTART WITH NO PAGE', 'RUNG 14 (iv) PAGE, THEN RESTART', 'RUNG 14 (i) PAGE, NO RESTART', 'RUNG 14 (v) ANYTHING ELSE')


def setUpModule():
    M14.setUpModule()


def tearDownModule():
    M14.tearDownModule()


def flat(text):
    return ' '.join(text.split())


def pin_problems(text, pins):
    """The names of the pins whose phrase is not in `text` (line breaks gone)."""
    f = flat(text)
    return [name for name, phrase in pins.items() if flat(phrase) not in f]


def mutants_rejected(test, text, pins):
    """`text` holds each phrase of `pins` once, and without one phrase it is rejected by the pin of that phrase alone."""
    f = flat(text)
    test.assertEqual(pin_problems(f, pins), [])
    for name, phrase in pins.items():
        with test.subTest(pin=name):
            test.assertEqual(f.count(flat(phrase)), 1, 'each sentence is in the text once')
            test.assertEqual(pin_problems(f.replace(flat(phrase), 'DAMAGED'), pins), [name])


def sections(text):
    f = flat(text)
    return dict(section0=f.split('0. What approving this text decides (read this first)')[1].split('0a. Where things stand')[0],
                section0a=f.split('0a. Where things stand')[1].split('0b. The hazards')[0],
                section0b=f.split('0b. The hazards')[1].split('1. What may run')[0],
                section3c=HEAD3C + f.split(HEAD3C)[1].split('4. Time box')[0],
                section4=f.split('4. Time box')[1].split('5. Refusal and stop rules')[0],
                section5=f.split('5. Refusal and stop rules')[1].split('5a.')[0],
                section5c=f.split('5c. The operator\'s actions')[1].split(FIVE_D)[0], section5d=f.split(FIVE_D)[1])


PINS_0 = {
    'box': "(1) D5''': A TIME BOX OF 110 s, shorter than the 300 s of the records of rungs 9 to 12 and than the 120 s of rungs 6 to 8, and 20 s longer than the 90 s of rung 13.",
    'first instruction': 'The monitor\'s own stop timer ends the run 110 s after the guest\'s first instruction',
    'page due': 'so the page is expected about 111 s after the MON CALL line (INFERRED: the TICKS of boots 27, 32, 33 and 35 exceeded their boxes by 0.185 s, 0.65 s, 0.65 s and 0.65 s).',
    'boot 34': 'Boot 34 ran rung 12\'s record with a box of 300 s, and the Surface restarted itself about 123 s after the first kernel text (OBSERVED once; about 123 s after the MON CALL line is INFERRED, the line was not on the film: section 0a).',
    'boot 35': 'Boot 35 ran rung 13\'s record with a box of 90 s: the monitor ended the run itself, the page stood to the end of the film and no restart was seen, but the last photograph, with the page still up, was taken 6 to 8 s before boot 34\'s restart point (INFERRED from the heading\'s UPTIME values; section 0a). This box ends the run about 13 s before that point (INFERRED).',
    'sums': 'one CPU loaded for up to 110 s after a carry of about two minutes, no temperature readout, and the exposure sums of section 0b and section 4, which are for 110 s.',
    'one word': '(2) A GUEST THAT IS RUNG 13\'S WITH ONE WORD CHANGED, THE BOX.',
    'word 24': 'but for PARAMS word 24, watchdog_seconds, which goes from 90 to 110:',
    'same size': 'GUEST.DAT has the same size (1,933,128,512 bytes) and the same 348 chunks in the same places, and ONE chunk, PARAMS, differs, in that one word.',
    'pair': '(3) THE ROOT-CARRY PAIR AND THE BIG-FILE RUNNER, which ran in boots 28, 32, 33, 34 and 35',
    'monitor': 'THE MONITOR DOES NOT CHANGE. The xART service that it serves to this guest ran in boots 34 and 35 (INFERRED:',
    'reach': '(4) WHAT THE GUEST CAN REACH is rung 12\'s',
    'why': 'WHY RUNG 14.',
    'why this': 'THIS RECORD CHANGES NOTHING BUT THE BOX',
    'why 35': 'Boot 35 (rung 13, record 29437efe...52b1d, box 90 s) ran the same guest, the monitor ended the run itself at 90.65 s with MON STOP WATCHDOG and PANIC=0',
    'not ruled out': 'so a restart a fixed time after the call is NOT ruled out, and boots 32 and 33 exclude a bound on q1n1\'s UPTIME alone (section 0a, OBSERVED once each).',
    'unknown cause': 'WHAT RESTARTED THE SURFACE IS UNKNOWN.',
    'rung 13s': 'THE COMMAND LINE (cpu_boot_timeout_secs=360: its CPU-start panic, about 362 s after the call, is far outside the box) AND THE PAIR ARE RUNG 13\'S.',
    'box decision': 'this record asks 110 s, shorter than the 300 s of the records of rungs 9 to 12 and longer than the 90 s of rung 13',
    'extra seconds': 'the extra seconds are there to see the guest\'s course for as long as the box allows, which is less than the time at which boot 34\'s Surface restarted itself',
    'd5': "the approval of rung 13 took 90 s for boot 35, which the monitor spanned to its stop; this record asks 110 s",
}
PINS_5C = {
    'this record': 'this record is rung 14, the box of 110 s, and no approval covers another\'s boot',
    'plan': 'The plan is named after the label, M1RUN-ACKPANIC-Z-RUNG14',
    'film': 'and the box until 200 seconds after the SNAPREP report page has appeared, or until the Surface restarts by itself, whichever comes first, or, if neither happens,',
    'minutes': 'The film runs about 8 minutes for this box',
    'not even': 'and film WITHOUT STOPPING, not even when the page appears: boot 34\'s Surface restarted itself about 123 s after the call with nothing on the film to say why (section 5d, THE FILM), and boot 35\'s film ended 10 s after its page: keep this one running to the end asked.',
    'charger': 'At the start say aloud on the video whether the charger is connected and the battery\'s percentage (AC power is REQUIRED; the operator stated that boot 34 was on AC power at 80 percent battery, which is not a measurement).',
    'do not touch': 'DO NOT TOUCH THE SURFACE from the Shell\'s countdown to the end of the film but as steps 3 to 7 say: no key, no button, no cable, no hand on it; a restart by itself is part of what this record asks, and a touch would hide it.',
    'step 4': '(rung 13\'s: 1933128512 bytes, the same size, SHA=502CD7782BD9668F; the panel\'s font draws 0 and 8 alike, which boot 34\'s film showed on this very line, so compare the other fifteen digits too)',
    'step 4 label': '(rung 13\'s record gave LABEL=M1RUN-ACKPANIC-Z-RUNG13 CHUNKS=348;',
    'count': 'Count them from the MON CALL line, or, if it is not on the film (it was not in boot 34: a static q1n1 page stood until the kernel\'s text cleared the panel), the first frame in which the panel is cleared and shows the kernel\'s text.',
    'step 6': 'For this record wait until 200 seconds after the SNAPREP page appeared, by the film, or until the Surface restarts by itself, whichever comes first, before any FORCE OFF (a margin, not a measurement), and touch nothing meanwhile.',
    'restart kept': 'If the Surface restarts on its own again, keep filming until the logo that appears has been on the panel for 10 seconds, say the time on the video, then switch the unit off at the logo as before (this is not a failure: do not let Windows boot, a BitLocker recovery screen may come) and note the time of day; touch nothing before that.',
    'photo': 'take a SHARP PHOTOGRAPH OF THE REPORT PAGE as soon as it is up, without stopping the film: the page may not stay.',
    'step 7': 'FOR THIS RECORD A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 14 (section 5d, class (iii)): say on the video the time of the first dark frame',
}
NO_RESULT = '(a result of rung 14 all the same: section 5d, class (iii))'
PINS_0B = {
    'hazard': 'and in boot 35, with the box of 90 s, to the monitor\'s own stop at 90.65 s with the guest running and no panic text (OBSERVED once each); what the guest does after 110 s is UNKNOWN',
    'ran': 'for 90.65 s (boot 35: ended by its own stop timer, the page OBSERVED once)',
    'box': "A box of 110 s, with a CPU that may be mostly idle after the first minute or so (INFERRED from boots 25 to 28), is a decision, D5''', which approving this text makes (section 0)",
    'longer': 'and longer than boot 35\'s 90.65 s (page: OBSERVED once).',
    'restart': 'FOR THIS RECORD A RESTART BEFORE THE REPORT IS NONETHELESS A RESULT OF RUNG 14 (section 5d, class (iii)), though it is NOT A RESULT for M1.',
    'restart boot 35': 'boot 35, with a box of 90 s, was stopped by the monitor at 90.65 s and its film ended before that point (OBSERVED once)',
    'd8': 'for this box of 110 s, which is shorter than the 300 s that the approvals of rungs 9 to 12 took for boots 28, 32, 33 and 34 (boot 32 spanned it to the watchdog: OBSERVED once) and longer than the 90 s that rung 13\'s approval took for boot 35 (the monitor stopped it there: OBSERVED once)',
}
PINS_0A = {
    'verdict 35': 'Rung 13 (record 29437efe...52b1d, boot 35; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 13 PAGE, NO RESTART.',
    'ended at box': 'THE MONITOR ENDED THE RUN AT ITS BOX, THE PAGE STOOD TO THE END OF THE FILM AND NO RESTART WAS SEEN (OBSERVED once; plan M1RUN-ACKPANIC-Z-RUNG13, box 90 s).',
    'page': 'The page: MON STOP WATCHDOG PC=0XFFFFFE000B97D268 A=0X56000080, EXIT SPSR=0X60400204, TICKS=1740488402 (90.65 s at 19.2 MHz: 0.65 s over the box, as boots 32 and 33)',
    'counters': 'TRAPS=8759066 STEPS=520975 CALLS=551781 IRQS=23175, PANIC=0 UNDEF=0 ABORTS=0, MMIORD=4738 MMIOWR=10 UARTTX=0, GIC RESTORE CLEAN=YES',
    'stamp': 'The guest\'s last launchd stamp was about 00:00:18.7 (INFERRED: text recognition); `BootPolicy: assert: success` and `disk1: device is write locked.` lines were on the panel (INFERRED: text recognition; none of them is promised by any record)',
    'photo digits': 'PC, A, SPSR, TICKS, TRAPS, STEPS, CALLS, IRQS and PANIC are read from the photographs; ABORTS, UNDEF, MMIORD, MMIOWR and UARTTX come from the film report\'s text recognition and were not read by eye',
    'shows': 'WHAT IT SHOWS (INFERRED; one boot): the monitor\'s own stop timer ends this guest in launchd\'s daemons, and its stop and return path work with it.',
    'spsr': 'The SPSR is EL1t with only the debug mask set (IRQ, FIQ and SError open) and the PC is not the idle `wfi` of boot 32: the guest was running, not in a panic spin.',
    'shift': 'about 11 s later (INFERRED: the kernel\'s text began at about 120 s of this film, 109.27 s in boot 34; text recognition and brightness, no frame read by eye)',
    'call time': 'the MON CALL line was not found on the film, and its time, about 119.8 s, is INFERRED from the page\'s time and TICKS.',
    'unknown': 'UNKNOWN: WHETHER THE RESTART OF BOOT 34 NEEDS THE GUEST TO RUN LONGER THAN 90.65 s, or is something else.',
    'film end': 'The film ended about 10 s after the page appeared (q1n1 UPTIME about 147 s) and the two photographs, with the page still up, were taken at UPTIME 155 s and 162 s (the heading\'s values; INFERRED: call + about 108 s and 115 s): 6 to 8 s short of boot 34\'s restart at UPTIME about 168 s (call + about 123 s).',
    'not ruled out': 'So boot 35 does NOT rule out a restart a fixed time after the call; boots 32 and 33 (a page to UPTIME about 350 s, no restart) exclude a bound on q1n1\'s UPTIME alone.',
    'unknowns': 'The cause of boot 34\'s restart, the exact time of its MON CALL line and the state of the stick after boot 35 are UNKNOWN.',
    'asks': 'This record\'s box of 110 s asks the first (section 5d).',
    'verdict 34': 'Rung 12 (record 7f57bebf...aece3, boot 34; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 12 RESTART, NO PAGE.',
    'end 34': 'THE END (OBSERVED once): the text was still changing at 232.57 s; at 232.63 s the panel was BLANK, within about 0.06 s, with no freeze before it; it stayed dark 8.8 s, and at 241.50 s the white four-pane Windows logo appeared',
    'operator facts 34': 'OPERATOR FACTS (OBSERVED (stated by the operator, not measured)): the Surface was on AC power and its battery was at 80 percent; the Windows logo appeared at 241.5 s of the film, and the operator then switched the unit off (to avoid the BitLocker recovery screen), so Windows never booted and no Windows event data exists.',
    'stick': 'the stick after boot 33 is not read back in this text (UNKNOWN); the stick after boot 34 was reported intact (not re-read in this text).',
    'verdict 32': 'Rung 10 (record 098da579...b098a, boot 32; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 10 SILENT WAIT.',
    'verdict 33': 'Rung 11 (record 28d7822a...b8f30, boot 33; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 11 SEP PANIC.',
}
PINS_3C = {
    'in short': 'In short. This record is rung 14: rung 13\'s record (boot 35: section 0a) with ONE word of PARAMS changed, 24, the time box, from 90 to 110',
    'intro': 'This record is rung 14: its guest is rung 13\'s with the box changed (one word of PARAMS); its pair and its runner are rung 13\'s, and its box is 110 s (section 0).',
    'label': 'PIN.DAT\'s build_label is M1RUN-ACKPANIC-Z-RUNG14.',
    'label 13': '(rung 13\'s label, M1RUN-ACKPANIC-Z-RUNG13, and rung 12\'s, M1RUN-ACKPANIC-Z-RUNG12, had the same mark and the facts\' labels RUNG13 and RUNG12;',
    'other': 'From rung 13\'s guest (GUEST.DAT 502CD7782BD9668F..., 1,933,128,512 bytes, 348 chunks, the one that rung 13\'s record builds and that boot 35 ran) this one has the same 348 chunks in the same places.',
    'compare': 'The builder puts the box back from 110 to 90 in the PARAMS chunk (after checking that it is 110), holds that chunk to the SHA-256 of rung 13\'s own (6be0a2c1...)',
    'table': 'and the whole restored table of 348 rows to the SHA-256 of rung 13\'s (4b080f79...)',
    'word 24': 'differs in ONE word, and no other: PARAMS word 24, watchdog_seconds (90 to 110), the monitor\'s time box, which it reads whole and which the root-carry pair accepts up to 1,200 s.',
    'two words': 'differs in two words, 24 (the box, 300 to 110) and 1050 (the SEP model\'s service flags, 7 to 15); the builder compares it with rung 13\'s, which is the one that boot 35 ran, and that with rung 12\'s, which is the one that boot 34 ran.',
    'whole guest': 'compares the whole guest with rung 13\'s, which it compares with rung 12\'s and that with rung 11\'s (Other differences, above)',
    'tell': 'TELLS IT APART FROM RUNG 13\'S (INFERRED until it runs): PIN label M1RUN-ACKPANIC-Z-RUNG14 (rung 13\'s: M1RUN-ACKPANIC-Z-RUNG13)',
    'tell digest': '(rung 13\'s: 1933128512 bytes, the same size, SHA=502CD7782BD9668F; the panel\'s font draws 0 and 8 alike, so compare the other digits too)',
    'box on page': 'and MON IMAGE ... BOX_S=110 (rung 13\'s: 90)',
    'restart': 'A restart of the Surface is NOT A RESULT for M1 (section 5a) and class (iii) of rung 14 (section 5d)',
    'wait 252': '252 s outside the box of 110 s, so that the box ends the run if nothing else does',
    'runs up to': 'boot 32 300.65 s and boot 33 300.65 s (OBSERVED once each; boot 34 ran about 123 s: INFERRED from the film), and this record runs up to 110 s.',
}
PINS_5D = {
    'heading': '5d. Rung 14: the aim, what is new, the carry, what to film, what counts as a result (the box of 110 s, after boot 35\'s stop and boot 34\'s restart; wait of 360 s)',
    'new': 'WHAT CHANGES: PARAMS word 24, watchdog_seconds, the time box, goes from 90 to 110: ONE chunk, PARAMS, has another SHA-256 and so the file has its own, of rung 13\'s size',
    'timer': 'THE BOX is the monitor\'s own stop timer: armed at the guest\'s first instruction, after the monitor\'s prepare, it ends the run 110 s later',
    'ticks': 'the page\'s TICKS counts the whole call: the box plus the prepare and the clean (boots 27, 32, 33 and 35: 0.185 s, 0.65 s, 0.65 s and 0.65 s over). The carry is not in the box.',
    'restart class': 'a restart or a reset before the report is NOT A RESULT for M1 (section 5a), is class (iii) of this record (below) and the boot is not retried',
    'exposure': 'the monitor stopped this guest at 90.65 s in boot 35 (OBSERVED once), and the box is shorter than boot 34\'s run and 20 s longer than boot 35\'s, so one CPU is loaded for up to 110 s after the carry and not for about 123 s.',
    'aim': 'THE AIM. Two questions that one film answers, as in rung 13, asked of a guest that runs 20 s longer than boot 35\'s.',
    'say': 'a page at about T0 + 111 s that stands for 200 s with no restart says that the restart needs the guest to be running past 110 s (or something that a stopped guest does not have), and not a clock from the call or the environment alone',
    'say 2': 'a page and then a restart, about as in boot 34, says that the restart does not depend on the guest: a clock that starts at the call, or the environment (power, heat, the embedded controller)',
    'candidates': 'THE CANDIDATES for the restart (INFERRED or UNKNOWN; files/boot34-reset-report.md of the session, a read of the code and not a run)',
    'not name': 'This record tells the guest-caused family from the clock-caused one; it does not name the cause.',
    'carry boot 35': 'WHAT BOOT 35 SHOWED OF IT (INFERRED: the film report\'s text recognition and frame brightness, no frame read by eye): the q1n1 page from about 73 s of its film',
    'expect 35': 'Boot 35 went on alike, about 11 s later in its film (INFERRED), and was stopped at 90.65 s with its last launchd stamp near 00:00:18.7 (OBSERVED once).',
    'expect stop': 'A stop at 110 s ends such a run after the write-locked lines of 92 s and inside the stretch of the daemons (99 s to 123 s in boot 34)',
    'not promised': 'none of these lines is promised or required: boot 32 printed the write-locked lines, the frames of boot 33 that were read did not show them, and boots 34 and 35 did.',
    'predicts': 'THE CAUSE OF BOOT 34\'S RESTART IS UNKNOWN, so no class is predicted over another; what each says is in THE RESULTS below: (i) a WATCHDOG page at about T0 + 111 s and no restart in the 200 s after it, (iv) the same page and a restart after it, (iii) a restart with no page, (ii) a panic or another stop, (v) anything else.',
    'f1': '(1) NO WATCHDOG PAGE BY T0 + 170 s with no restart (class (v): the stop timer did not end the run, or the page was not drawn: boot 34\'s film shows none of the wrapper\'s lines either);',
    'f2': '(2) A WATCHDOG PAGE EARLIER THAN T0 + 105 s, or with a TICKS above 2,970,000,000 (the box, 2,112,000,000 ticks at 19.2 MHz, plus 44.6 s for the prepare and the clean)',
    'f3': '(3) COUNTERS BELOW BOOT 35\'S on a WATCHDOG page (TRAPS below 8,759,066, STEPS below 520,975 or CALLS below 551,781)',
    'f4': '(4) `hello, launchd` not on the panel by T0 + 15 s, or `Early boot complete. Continuing system boot.` not by T0 + 40 s (boot 34: 6 s and 21 s; boot 35: about 8 s and 24 s)',
    'f5': '(5) THE CARRY LONGER THAN 135 s from the film\'s start (the Shell\'s countdown) to T0 (boots 32 to 35: 110 s to 120.4 s).',
    'pc': 'boot 35\'s PC=0XFFFFFE000B97D268 with SPSR=0X60400204 is a running guest (OBSERVED once; INFERRED reading)',
    'film': 'FOR THIS RECORD, ASKED: (1) film the whole run up to 200 s after the report page has appeared or until the Surface restarts and what appears has been on the panel for 10 s, whichever comes first, and do not stop when the page appears: the page is not the end of what is asked (boot 35\'s film ended 10 s after its page and its last photograph 6 to 8 s before boot 34\'s restart point, so the film that can tell is the one that runs at least 200 s after the page, to about T0 + 311 s);',
    'aloud': '(2) note aloud on the video the time of day at the start, whether the charger is connected and the battery\'s percentage',
    'photo': '(3) a SHARP PHOTOGRAPH OF THE REPORT PAGE as soon as it is up (the whole page, close, without glare)',
    'touch': '(5) DO NOT TOUCH THE SURFACE during the run, from the countdown to the end of the film: no key, no button, no cable, no hand on it, and do not wake it or press Power when the panel goes dark; a restart by itself is what this record asks to see, and a touch would hide it; if it restarts on its own again, switch it off at the logo as step 6 says',
    't0': 'T0 is the MON CALL line if it is on the film; in boot 34 it was not, and T0 is then the first frame in which the panel is cleared and shows the kernel\'s text (boot 34: 109.27 s of its film).',
    'results': 'THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside rung 14\'s.',
    'due': 'The page is due at about T0 + 111 s (the box, 110 s after the guest\'s first instruction, plus the prepare and the clean) and the wait of step 5 for it ends at T0 + 170 s.',
    'class ii': 'RUNG 14 (ii) PANIC OR OTHER STOP: before or instead of the page of classes (i) and (iv) the panel shows a panic text',
    'class iii': 'RUNG 14 (iii) RESTART WITH NO PAGE: no panic text and no report page, and the Surface restarts by itself after the carry',
    'iii a': '(a) before T0 + 111 s: the restart came before the box could end the run, earlier than boot 34\'s by more than 12 s, so it is not a fixed 123 s after the call;',
    'iii b': '(b) from T0 + 111 s to T0 + 113 s: the page was due and did not come, and the restart is earlier than boot 34\'s',
    'iii c': '(c) from T0 + 113 s to T0 + 133 s: boot 34\'s time again, within the film\'s error, with the box long over',
    'iii d': '(d) after T0 + 133 s up to the wait of step 5: later than boot 34\'s and still with no page.',
    'iii undrawn': 'The page may also have been drawn and not seen: the film tells this class from NO STOP (class (v)) by the restart, which it shows (the dark panel, then a logo), and a restart with no page seen is read here by its time; without a restart it is class (v).',
    'class iv': 'RUNG 14 (iv) PAGE, THEN RESTART: the page of class (i) below (WATCHDOG, PANIC=0, no panic text), and the Surface restarts by itself within 200 s after it',
    'iv a': '(a) before T0 + 113 s: earlier than boot 34\'s, with the guest stopped;',
    'iv b': '(b) from T0 + 113 s to T0 + 133 s: boot 34\'s time again, within the film\'s error, with the guest stopped by the monitor, so the restart does not depend on the guest (a clock from the call, or the environment)',
    'iv c': '(c) after T0 + 133 s and within 200 s of the page: later than boot 34\'s, with the guest stopped.',
    'class i': 'RUNG 14 (i) PAGE, NO RESTART: the SNAPREP report page appears, at any time up to T0 + 170 s, with MON STATUS=OK ENTERED=0X1, MON STOP WATCHDOG and PANIC=0 and no panic text before it: the guest survived to 110 s and the monitor ended the run.',
    'i ticks': 'Its TICKS is 2,112,000,000 (the box at 19.2 MHz) plus the prepare and the clean',
    'i counters': 'the counters against boot 35\'s: TRAPS 8,759,066, STEPS 520,975, CALLS 551,781 in 90.65 s',
    'i film': 'the Surface does not restart by itself in the 200 s after the page (the film runs that long, to about T0 + 311 s, with the page up through T0 + 133 s and past it)',
    'i read': 'Read: the guest, stopped by the monitor 13 s before boot 34\'s restart point, is not restarted by whatever restarted boot 34\'s (INFERRED; one boot)',
    'class v': 'RUNG 14 (v) ANYTHING ELSE, which is one of three: (a) NO STOP: no page, no panic text and no restart by T0 + 170 s',
    'v undrawn': 'OR that the page was not drawn: boot 34\'s film shows none of the wrapper\'s lines before the call (UNKNOWN why), so a missing page alone does not tell the two apart.',
    'v changing': 'Kernel text that is still changing after T0 + 111 s shows that the stop did not happen; text that stands still does not tell them apart',
    'v short': '(b) SHORT FILM: a page as in class (i) and no restart, but the film ends less than 200 s after the page (boot 35\'s ended 10 s after its page): the page is read as in class (i), and the second question is UNKNOWN; the boot is not repeated for it.',
    'v unread': '(c) NOT A RESULT: a film that does not let the coordinator read the panel for text or for MON STOP',
}


class Words(unittest.TestCase):
    def test_section_0_says_what_the_box_is_and_why_and_what_does_not_change(self):
        mutants_rejected(self, sections(STATE['r14'])['section0'], PINS_0)

    def test_section_0a_carries_the_keyed_block_of_boot_35_with_its_labels_and_the_older_blocks_unchanged(self):
        s = sections(STATE['r14'])['section0a']
        mutants_rejected(self, s, PINS_0A)
        block = s.split('RUNG 13 PAGE, NO RESTART.')[1].split('Rung 8 (record')[0]
        for label in ('OBSERVED', 'INFERRED', 'UNKNOWN'):
            self.assertIn(label, block)
        for word in ('froze', 'frozen', 'VERIFIED', 'ruled out boot 34'):
            self.assertNotIn(word, block, 'nothing in the block is VERIFIED, and boot 35 did not rule out the restart')
        self.assertNotIn('?', block, 'the film report\'s digits with a question mark are not used')
        self.assertEqual(s.count('RUNG 13 PAGE, NO RESTART'), 1)
        self.assertEqual(s.count('RUNG 12 RESTART, NO PAGE'), 1)
        self.assertIn('Boot 20 (record 31e5d4c2...a802) ran the monitor entry', s, 'no inherited text of 0a was cut')

    def test_section_0b_and_4_and_5_are_the_hazards_of_a_box_of_110(self):
        s = sections(STATE['r14'])
        mutants_rejected(self, s['section0b'], PINS_0B)
        f = flat(STATE['r14'])
        self.assertIn('Time box: 110 s of wall time on CNTPCT_EL0, carried in the PARAMS chunk (watchdog_seconds, word 24)', f)
        self.assertIn('e the stop came inside the time box: 110 s of wall time on CNTPCT_EL0, 2,112,000,000 ticks of 19.2 MHz.', f)
        self.assertIn('170 seconds after the MON CALL line, FORCE OFF', f)
        self.assertIn('The 170 s leave about 15 s of margin over section 4\'s bound for the clean of this guest (44.6 s: 110 + 44.6 = 154.6)', s['section5'])
        self.assertIn('The 170 s is the time box of 110 s plus 60 s', s['section5'])
        for stale in ('150 seconds after the MON CALL line', '360 seconds after the MON CALL line', 'The 150 s leave', '90 + 44.6 = 134.6'):
            self.assertNotIn(stale, f)

    def test_section_3c_says_what_this_guest_is_against_rung_13s_and_how_to_tell_it_apart(self):
        mutants_rejected(self, sections(STATE['r14'])['section3c'], PINS_3C)

    def test_section_5c_has_the_steps_of_this_record(self):
        mutants_rejected(self, sections(STATE['r14'])['section5c'], PINS_5C)
        self.assertEqual(flat(STATE['r14']).count(NO_RESULT), 1, 'the not-a-result sentence of the silence rules names rung 14\'s class for a restart')

    def test_section_5d_has_the_aim_the_film_the_classes_their_times_and_a_threshold_for_every_falsifier(self):
        mutants_rejected(self, STATE['r14'], PINS_5D)

    def test_the_classes_are_in_the_order_the_aim_gives_and_each_is_once(self):
        head = sections(STATE['r14'])['section5d'].split('THE RESULTS.')[1]
        at = [head.index(name) for name in CLASSES]
        self.assertEqual(at, sorted(at), 'the classes are read in this order, and the first that fits is the film\'s')
        for name in CLASSES:
            self.assertEqual(head.count(name), 1)
        for stale in ('RUNG 13 (iii)', 'RUNG 13 (ii)', 'RUNG 13 (i)', 'RUNG 13 NO STOP', 'RUNG 13 NOT A RESULT', 'RUNG 13 CARRY STOPPED', 'RUNG 12 ', 'NOT PASSED'):
            self.assertNotIn(stale, head, 'the classes of rungs 12 and 13 are not rung 14\'s')
        self.assertIn('(a) NO STOP', head)
        self.assertIn('(b) SHORT FILM', head)
        self.assertIn('(c) NOT A RESULT', head)

    def test_the_times_of_the_classes_leave_no_restart_and_no_page_without_one(self):
        t = d14.times(110, 170)
        self.assertEqual(t, dict(due=111, lo=113, hi=133, wait=170))
        self.assertLess(t['due'], t['lo'])
        self.assertLess(t['lo'], t['hi'])
        self.assertLess(t['hi'], t['wait'])
        after = d14.AFTER_PAGE_S
        for second in range(0, t['wait'] + 1):       # a restart with no page, at `second` after T0: (iii) (a) to (d), each second in one window and one only
            windows = [second < t['due'], t['due'] <= second < t['lo'], t['lo'] <= second <= t['hi'], t['hi'] < second <= t['wait']]
            self.assertEqual(sum(windows), 1, second)
        for page in (t['due'], t['due'] + 1, t['due'] + 20):     # a restart after the page, up to `after` s after it: (iv) (a) to (c), and none in that time is (i)
            for second in range(page, page + after + 1):
                windows = [second < t['lo'], t['lo'] <= second <= t['hi'], t['hi'] < second <= page + after]
                self.assertEqual(sum(windows), 1, (page, second))
        self.assertEqual((d14.BOOT34_END_S, d14.AFTER_PAGE_S), (123, 200))
        self.assertEqual((d14.BOOT34_END_S - d14.TOLERANCE_S, d14.BOOT34_END_S + d14.TOLERANCE_S), (t['lo'], t['hi']))
        self.assertLess(t['due'], d14.BOOT34_END_S, 'the box ends the run before boot 34\'s restart point')

    def test_every_threshold_of_a_falsifier_is_a_number_and_is_made_from_the_box(self):
        panel = STATE['r14-panel']
        text = flat(d14.predicts_text(panel, 170))
        for number in ('T0 + 170 s', 'T0 + 105 s', '2,970,000,000', '2,112,000,000', '8,759,066', '520,975', '551,781', 'T0 + 15 s', 'T0 + 40 s', '135 s'):
            self.assertIn(number, text)
        self.assertGreater(d14.BOOT35['traps'], 0)
        other = flat(d14.predicts_text(dict(panel, run=dict(box_s=60)), 120))
        for number in ('T0 + 120 s', 'T0 + 55 s', '2,010,000,000', '1,152,000,000'):
            self.assertIn(number, other)
        self.assertNotIn('2,970,000,000', other)
        results = flat(' '.join(d14.results_paragraphs(panel, dict(box_s=110), 170)))
        for number in ('T0 + 111 s', 'T0 + 113 s', 'T0 + 133 s', 'T0 + 170 s', '2,112,000,000', '200 s of the page', 'T0 + 311 s'):
            self.assertIn(number, results)
        smaller = flat(' '.join(d14.results_paragraphs(panel, dict(box_s=60), 120)))
        self.assertIn('T0 + 61 s', smaller)
        self.assertIn('1,152,000,000', smaller)
        self.assertNotIn('T0 + 111 s', smaller)

    def test_the_stale_sentences_of_rung_13s_record_are_in_no_part_of_rung_14s(self):
        f = flat(STATE['r14'])
        for stale in ('this record is rung 13', 'WHY RUNG 13', 'RUNG 13 (i) PAGE AT THE BOX', 'RUNG 13 (ii) RESTART BEFORE THE PAGE', 'RUNG 13 (iii) PANIC OR OTHER STOP', 'RUNG 13 NO STOP', 'RUNG 13 NOT A RESULT',
                      'A TIME BOX OF 90 s', 'T0 + 91 s', 'T0 + 150 s', 'about 91 s after the MON CALL line', 'a TICKS far above', 'Its TICKS is 1,728,000,000', 'THE CLASSES, WHAT EACH ONE SAYS AND WHAT TO FILM are in section 5d, in the operator\'s '
                      'words (INFERRED; nothing of this has run). Boot', 'this record runs up to 90 s', '272 s outside the box', 'The film runs about 7 minutes', 'A stop at 90 s ends such a run', 'the box of 90 s, after boot 34\'s restart',
                      'class (ii) of rung 13', '(a result of rung 13 all the same', 'RESTART BEFORE THE PAGE', 'PAGE AT THE BOX'):
            with self.subTest(stale=stale):
                self.assertNotIn(stale, f)

    def test_no_sentence_of_the_record_is_glued_to_the_next_by_a_lost_space(self):
        glued = [m.group(0) for m in re.finditer(r'[a-z)`]\.[A-Z][a-z]+', STATE['r14'])]
        self.assertEqual(glued, ['s.Video'], 'a patched() guide word lost its leading space; boot_args.Video is a name')

    def test_the_record_is_ascii_has_no_verified_label_and_claims_no_hardware_run(self):
        text = STATE['r14']
        self.assertTrue(text.isascii())
        self.assertNotIn('VERIFIED', text)
        self.assertIn('Hardware: NOT RUN.', text)
        for private in ('/Use' + 'rs/', 'sae' + 'ed', '/Vol' + 'umes/'):
            self.assertNotIn(private, text)

    def test_the_estimates_that_are_not_on_a_film_are_labelled_inferred_and_not_observed(self):
        f = flat(STATE['r14'])
        for phrase in ('about 123 s after the MON CALL line is INFERRED', 'its time, about 119.8 s, is INFERRED', '(INFERRED: after the MON CALL line)', 'call + about 108 s and 115 s'):
            self.assertIn(phrase, f)
        for bad in ('MON CALL line was OBSERVED', 'MON CALL line (OBSERVED', 'at 119.8 s (OBSERVED', 'restart at call + 123 s (OBSERVED'):
            self.assertNotIn(bad, f)

    def test_the_cap_and_the_room_of_the_record_are_the_ones_of_k17_and_nothing_of_0a_was_cut(self):
        self.assertEqual(M14.M13.M12.M10.bb.AUTHORISATION_CAP, 13 << 14)
        size = len(STATE['r14'].encode())
        self.assertLessEqual(size, M14.M5.HELD_LIMIT)
        self.assertGreater(M14.M5.HELD_LIMIT - size, 1024, 'the record is under the held limit with a margin')
        a13 = flat(STATE['r13']).split('0a. Where things stand')[1].split('0b. The hazards')[0]
        a14 = flat(STATE['r14']).split('0a. Where things stand')[1].split('0b. The hazards')[0]
        before, after = a13.split(' Rung 8 (record')
        after = ' Rung 8 (record' + after.split(' The stick after boots')[0]
        self.assertIn(before.split(') ', 1)[1], a14, 'the blocks of 0a before the keyed block of boot 35 are rung 13\'s, whole')
        self.assertIn(after, a14, 'and so is what follows it, to the stick\'s note')


if __name__ == '__main__':
    unittest.main()
