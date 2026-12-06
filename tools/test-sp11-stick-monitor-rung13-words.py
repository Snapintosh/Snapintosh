#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The words of rung 13 of the monitor entry run (tools/sp11_stick_bundle_panel_rung13.py and ..._rung13d.py; docs/SP11-VIRTUAL-SEP.md section 8): a phrase pin and a deletion mutant for each sentence that
rung 13 says again or adds to rung 12's record (v2, 7f57bebf...) in sections 0, 0a, 0b, 3c, 5c and 5d: the keyed block of boot 34 (the coordinator's reading of the film, with its own labels and what it did not
give said to be UNKNOWN), the one change (the box, 300 s to 90 s) and why, what each class says, the classes of 5d, which are in the order that the aim gives, exclusive, with times that leave no restart
and no page without one, the film and the operator's steps (the whole run, the charger's state, nothing touched, the sharp photograph of the page), and the stale sentences of rung 12's record (its aim about the
xART call, its box of 300 s, its 120 s after the page, its classes) are in no part of rung 13's; the older records say nothing of rung 13. The mechanism (the form, the refusals, the comparison with rung 12's own
guest, the pair, the cross uses) is tools/test-sp11-stick-monitor-rung13.py, whose fixtures run here.

    python3 tools/test-sp11-stick-monitor-rung13-words.py

The record is built here by the stand-in loader with the numbers of the real guest; what the text says of boot 34 is the coordinator's reading of one film (OBSERVED once) or INFERRED, and no boot of this
form has run. Nothing here runs the unit: Hardware NOT RUN."""
import importlib.util
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung13_mechanism', TOOLS / 'test-sp11-stick-monitor-rung13.py')
M13 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M13)
STATE = M13.STATE
import sp11_stick_bundle_panel_rung13d as d13  # noqa: E402

FIVE_D = '5d. Rung 13: the aim'
HEAD3C = '3c. The panel as the kernel\'s console with the CPU-start stores acknowledged, let_panic, a wait of 360 s'
CLASSES = ('CARRY STOPPED', '(iii) PANIC OR OTHER STOP', '(ii) RESTART BEFORE THE PAGE', '(i) PAGE AT THE BOX', 'NO STOP', 'NOT A RESULT')


def setUpModule():
    M13.setUpModule()


def tearDownModule():
    M13.tearDownModule()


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
                section5c=f.split('5c. The operator\'s actions')[1].split(FIVE_D)[0], section5d=f.split(FIVE_D)[1])


PINS_0 = {
    'box': "(1) D5''': A TIME BOX OF 90 s, shorter than the 300 s of the records of rungs 9 to 12 and shorter than the 120 s of rungs 6 to 8.",
    'first instruction': 'The monitor\'s own stop timer ends the run 90 s after the guest\'s first instruction',
    'not from the carry': 'the box counts from there, after the monitor\'s prepare, and not from the carry or the MON CALL line',
    'page due': 'so the page is expected about 91 s after the MON CALL line (INFERRED: the TICKS of boots 27, 32 and 33 exceeded their boxes by 0.185 s, 0.65 s and 0.65 s)',
    'boot 34': 'Boot 34 ran rung 12\'s record with a box of 300 s, and the Surface restarted itself about 123 s after the first kernel text (OBSERVED once; about 123 s after the MON CALL line is INFERRED, the line was not on the film: section 0a): this box ends the run before that.',
    'one word': '(2) A GUEST THAT IS RUNG 12\'S WITH ONE WORD CHANGED, THE BOX.',
    'word 24': 'but for PARAMS word 24, watchdog_seconds, which goes from 300 to 90',
    'same size': 'GUEST.DAT has the same size (1,933,128,512 bytes) and the same 348 chunks in the same places, and ONE chunk, PARAMS, differs, in that one word.',
    'pair': '(3) THE ROOT-CARRY PAIR AND THE BIG-FILE RUNNER, which ran in boots 28, 32, 33 and 34',
    'monitor': 'THE MONITOR DOES NOT CHANGE. The xART service that it serves to this guest ran in boot 34 (INFERRED:',
    'reach': '(4) WHAT THE GUEST CAN REACH is rung 12\'s',
    'why': 'THIS RECORD CHANGES NOTHING BUT THE BOX',
    'why boot 34': 'Boot 34 (rung 12, record 7f57bebf...aece3, box 300 s) ran: the guest passed the xART call that had panicked boot 33 (no panic text was seen)',
    'unknown cause': 'WHAT RESTARTED THE SURFACE IS UNKNOWN: the host research finds that every reset route through the monitor would have ended in a stop and a page',
    'rung 12s': 'THE MONITOR, THE REPORTER, THE RUNNER, THE PROFILE, THE ISC, THE PRELOAD, THE COMMAND LINE (cpu_boot_timeout_secs=360: its CPU-start panic, about 362 s after the call, is far outside the box) AND THE PAIR ARE RUNG 12\'S.',
    'extra seconds': 'the extra seconds are there to see the guest\'s course for as long as the box allows, which is less than the time at which boot 34\'s Surface restarted itself',
    'd5': "The approvals of rungs 9 to 12 took 300 s for boots 28, 32, 33 and 34 (D5'''), and boots 32 and 33 spanned it to the watchdog; this record asks 90 s",
}
PINS_5C = {
    'rung': 'with the virtual SEP service (rung 11, boot 33: section 0a) and with its xART service (rung 12, boot 34: section 0a), whose records have their own approvals',
    'this record': 'this record is rung 13, the box of 90 s, and no approval covers another\'s boot',
    'plan': 'The plan is named after the label, M1RUN-ACKPANIC-Z-RUNG13',
    'film': 'and the box until 200 seconds after the SNAPREP report page has appeared, or until the Surface restarts by itself, whichever comes first, or, if neither happens,',
    'minutes': 'The film runs about 7 minutes for this box',
    'not even': 'and film WITHOUT STOPPING, not even when the page appears: boot 34\'s Surface restarted itself about 123 s after the call with nothing on the film to say why (section 5d, THE FILM).',
    'charger': 'At the start say aloud on the video whether the charger is connected and the battery\'s percentage (AC power is REQUIRED; the operator stated that boot 34 was on AC power at 80 percent battery, which is not a measurement).',
    'do not touch': 'DO NOT TOUCH THE SURFACE from the Shell\'s countdown to the end of the film but as steps 3 to 7 say: no key, no button, no cable, no hand on it; a restart by itself is part of what this record asks, and a touch would hide it.',
    'step 4': 'SHA=8E25966E1596B1D8; the panel\'s font draws 0 and 8 alike, which boot 34\'s film showed on this very line, so compare the other fifteen digits too)',
    'count': 'Count them from the MON CALL line, or, if it is not on the film (it was not in boot 34: a static q1n1 page stood until the kernel\'s text cleared the panel), the first frame in which the panel is cleared and shows the kernel\'s text.',
    'step 6': 'For this record wait until 200 seconds after the SNAPREP page appeared, by the film, or until the Surface restarts by itself, whichever comes first, before any FORCE OFF (a margin, not a measurement), and touch nothing meanwhile.',
    'restart kept': 'If the Surface restarts on its own again, keep filming until the logo that appears has been on the panel for 10 seconds, say the time on the video, then switch the unit off at the logo as before (this is not a failure: do not let Windows boot, a BitLocker recovery screen may come) and note the time of day; touch nothing before that.',
    'photo': 'take a SHARP PHOTOGRAPH OF THE REPORT PAGE as soon as it is up, without stopping the film: the page may not stay.',
    'step 7': 'FOR THIS RECORD A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 13 (section 5d, class (ii)): say on the video the time of the first dark frame',
}
PINS_0B = {
    'hazard': 'in boot 33, with the SEP preload and the `pnon` service, to a kernel panic in AppleSEPUserClient 74 s after the call, and in boot 34, with the xART service as well, past that call to launchd\'s daemons, with no panic text, to the restart of the Surface about 123 s after the call (OBSERVED once each)',
    'ran': 'for 300.65 s (boot 33, the last 226 s after a panic) and for about 123 s (boot 34: INFERRED from the film; no page, the Surface restarted: what the monitor did at the end is UNKNOWN)',
    'box': 'A box of 90 s, with a CPU that may be mostly idle after the first minute or so (INFERRED from boots 25 to 28), is a decision, D5\'\'\', which approving this text makes (section 0): it is shorter than the longest runs of the guest',
    'restart': 'FOR THIS RECORD A RESTART BEFORE THE REPORT IS NONETHELESS A RESULT OF RUNG 13 (section 5d, class (ii)), though it is NOT A RESULT for M1.',
    'restart boot 34': 'boot 34, with a box of 300 s, restarted about 123 s after the call with no page, its guest in launchd\'s daemons (OBSERVED once; section 0a)',
    'd8': 'for this box of 90 s, which is shorter than the 300 s that the approvals of rungs 9 to 12 took for boots 28, 32, 33 and 34',
}
PINS_0A = {
    'verdict 34': 'Rung 12 (record 7f57bebf...aece3, boot 34; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 12 RESTART, NO PAGE.',
    'ran to daemons': 'THE GUEST RAN TO ITS DAEMONS WITH NO PANIC, AND THE SURFACE THEN RESTARTED ITSELF WITH NO REPORT PAGE (OBSERVED once; one camera, 242.1 s, 30 frames a second, BLURRY where said; plan M1RUN-ACKPANIC-Z-RUNG12, box 300 s).',
    'static page': 'a static q1n1 page stood from 64.4 s to 109.2 s and the MON CALL line was never on the film, so the call is INFERRED at about 109.2 s (boot 33\'s offset); kernel text from 109.27 s',
    'sep ep 2': '`SEP EP 2 enabled` and `SEP EP 2 disabled` at 164.3 s',
    'keystore': 'AppleSEPKeyStore lines `unexpected session uid: -1` and `operation failed (sel: 7 ret: e00002c2, -1)` at 183.4 s',
    'bootpolicy': '`BootPolicy: assert: success` at 190.7 s',
    'write locked': '`disk1: device is write locked.` eight times in a row at 200.9 s',
    'not seen': 'No panic text, no `Timed out waiting`, no `BootPolicyUserClient`, no `GetCPSN` line, no report page, no `MON` text and no `POWER CYCLE` text were seen (NOT SEEN: sharp frames every 3 to 8 s from 112 s to 232 s, not exhaustive).',
    'end': 'THE END (OBSERVED once): the text was still changing at 232.57 s; at 232.63 s the panel was BLANK, within about 0.06 s, with no freeze before it; it stayed dark 8.8 s, and at 241.50 s the white four-pane Windows logo appeared',
    'offset': 'That is 123.4 s after the first kernel text (INFERRED: 123 s after the MON CALL line) and 132.3 s to the logo; the box of 300 s, which would have ended at about 409 s, was not reached.',
    'reflection': 'The reflection in the dark panel shows the operator holding the phone steady from 214 s to the end, with no hand going to the Surface (OBSERVED).',
    'unknown': 'UNKNOWN: WHAT RESTARTED THE SURFACE, whether the restart depends on the wall clock since the call or on what the guest does, the exact time of the MON CALL line, and what the monitor was doing at 232 s',
    'operator facts': 'OPERATOR FACTS (OBSERVED (stated by the operator, not measured)): the Surface was on AC power and its battery was at 80 percent; the Windows logo appeared at 241.5 s of the film, and the operator then switched the unit off (to avoid the BitLocker recovery screen), so Windows never booted and no Windows event data exists. No cause is drawn from these facts; they only disfavour a thermal or battery cut (INFERRED).',
    'no stale windows': 'The stick was reported intact; the details are not in this text.',
    'family': 'what is left is a restart that the monitor never sees (INFERRED): a CPU or fabric stall followed by a secure or SoC watchdog bite, a hang in the monitor\'s return path, a firmware-first fatal error, or a power, thermal or embedded-controller event',
    'stick': 'the stick after boot 33 is not read back in this text (UNKNOWN); the stick after boot 34 was reported intact (not re-read in this text).',
    'verdict 32': 'Rung 10 (record 098da579...b098a, boot 32; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 10 SILENT WAIT.',
    'verdict 33': 'Rung 11 (record 28d7822a...b8f30, boot 33; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 11 SEP PANIC.',
}
PINS_3C = {
    'in short': 'In short. This record is rung 13: rung 12\'s record (boot 34: section 0a) with ONE word of PARAMS changed, 24, the time box, from 300 to 90',
    'intro': 'This record is rung 13: its guest is rung 12\'s with the box changed (one word of PARAMS); its pair and its runner are rung 12\'s, and its box is 90 s (section 0).',
    'label': 'PIN.DAT\'s build_label is M1RUN-ACKPANIC-Z-RUNG13.',
    'label 12': 'rung 12\'s label, M1RUN-ACKPANIC-Z-RUNG12, had the same mark and the facts\' label RUNG12',
    'compare': 'The builder puts the box back from 90 to 300 in the PARAMS chunk (after checking that it is 90), holds that chunk to the SHA-256 of rung 12\'s own (44e0c345...)',
    'table': 'holds the whole restored table of 348 rows to the SHA-256 of rung 12\'s (ee742ef8...), and refuses any other difference (PANEL_MISMATCH)',
    'word 24': 'differs in ONE word, and no other: PARAMS word 24, watchdog_seconds (300 to 90), the monitor\'s time box, which it reads whole and which the root-carry pair accepts up to 1,200 s.',
    'tell': 'TELLS IT APART FROM RUNG 12\'S (INFERRED until it runs): PIN label M1RUN-ACKPANIC-Z-RUNG13 (rung 12\'s: M1RUN-ACKPANIC-Z-RUNG12)',
    'box on page': 'and MON IMAGE ... BOX_S=90 (rung 12\'s: 300)',
    'restart': 'A restart of the Surface is NOT A RESULT for M1 (section 5a) and class (ii) of rung 13 (section 5d)',
    'two words': 'Against rung 11\'s guest the PARAMS chunk of this record differs in two words, 24 (the box, 300 to 90) and 1050 (the SEP model\'s service flags, 7 to 15); the builder compares it with rung 12\'s, which is the one that boot 34 ran.',
    'whole guest': 'compares the whole guest with rung 12\'s, which it compares with rung 11\'s (Other differences, above)',
    'wait 272': '272 s outside the box of 90 s, so that the box ends the run if nothing else does',
    'runs up to': 'boot 32 300.65 s and boot 33 300.65 s (OBSERVED once each; boot 34 ran about 123 s: INFERRED from the film), and this record runs up to 90 s.',
}
PINS_5D = {
    'heading': '5d. Rung 13: the aim, what is new, the carry, what to film, what counts as a result (the box of 90 s, after boot 34\'s restart; wait of 360 s)',
    'new': 'WHAT CHANGES is one word of data in GUEST.DAT: PARAMS word 24, watchdog_seconds, the time box, goes from 300 to 90.',
    'timer': 'THE BOX is the monitor\'s own stop timer: it is armed at the guest\'s first instruction, after the monitor\'s prepare, and ends the run 90 s later',
    'ticks': 'the page\'s TICKS counts the whole call, so it is the box plus the prepare and the clean (boots 27, 32 and 33: 0.185 s, 0.65 s and 0.65 s over). The carry before the call is not in the box.',
    'restart class': 'a restart or a reset before the report is NOT A RESULT for M1 (section 5a), is class (ii) of this record (below) and the boot is not retried',
    'exposure': 'The restart that ended boot 34 is NOT an exposure that this record creates (its cause is UNKNOWN)',
    'aim': 'THE AIM. Two questions that one film answers.',
    'say': 'if the page stands for 200 s with no restart, the restart needs the guest to be running; if the page stands and the Surface restarts anyway, about as in boot 34, the restart does not depend on the guest',
    'candidates': 'THE CANDIDATES for the restart (INFERRED or UNKNOWN; files/boot34-reset-report.md of the session, a read of the code and not a run)',
    'not name': 'This record tells the guest-caused family from the clock-caused one; it does not name the cause.',
    'carry boot 34': 'WHAT BOOT 34 SHOWED OF IT (OBSERVED once; the coordinator\'s reading of its film): the READ lines from 10.4 s to 50.4 s, the HASH lines to 58.4 s',
    'foothold': 'with NO wrapper line (`PAYLOAD VERIFY`, `PAYLOAD CALL 0`, `SNAPMON` lines, `MON CALL`) on any frame, where boot 33\'s film had them (UNKNOWN why); the kernel\'s text began at 109.27 s.',
    'expect': 'Boot 34 went on like this (OBSERVED once; seconds after the first kernel text, INFERRED T0): `hello, launchd` at 6 s;',
    'not promised': 'none of these lines is promised or required: boot 32 printed the write-locked lines, the frames of boot 33 that were read did not show them, and boot 34 did.',
    'predicts': 'THE CAUSE OF BOOT 34\'S RESTART IS UNKNOWN, so no class below is predicted over another. What each says:',
    'pred i': '(i) THE PAGE APPEARS at about T0 + 91 s with MON STOP WATCHDOG, PANIC=0 and the guest\'s last lines on the panel',
    'pred ii': '(ii) THE SURFACE RESTARTS BEFORE THE PAGE, with no page: the restart is earlier than the page was due, or the page was not drawn; compare the time with T0 + 123 s (wall-clock or early).',
    'pred iii': '(iii) A PANIC OR ANOTHER STOP: the text or the page names it.',
    'film': 'FOR THIS RECORD, ASKED: (1) film the whole run up to 200 s after the report page has appeared or until the Surface restarts and what appears has been on the panel for 10 s, whichever comes first, and do not stop when the page appears',
    'aloud': '(2) note aloud on the video the time of day at the start, whether the charger is connected and the battery\'s percentage',
    'photo': '(3) a SHARP PHOTOGRAPH OF THE REPORT PAGE as soon as it is up (the whole page, close, without glare)',
    'touch': '(5) DO NOT TOUCH THE SURFACE during the run, from the countdown to the end of the film: no key, no button, no cable, no hand on it, and do not wake it or press Power when the panel goes dark; a restart by itself is what this record asks to see, and a touch would hide it; if it restarts on its own again, switch it off at the logo as step 6 says',
    't0': 'T0 is the MON CALL line if it is on the film; in boot 34 it was not, and T0 is then the first frame in which the panel is cleared and shows the kernel\'s text (boot 34: 109.27 s of its film).',
    'results': 'THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside rung 13\'s.',
    'due': 'The page is due at about T0 + 91 s (the box, 90 s after the guest\'s first instruction, plus the prepare and the clean) and the wait of step 5 for it ends at T0 + 150 s.',
    'class iii': 'RUNG 13 (iii) PANIC OR OTHER STOP: before or instead of the page of class (i) the panel shows a panic text',
    'class ii': 'RUNG 13 (ii) RESTART BEFORE THE PAGE: no panic text and no report page, and the Surface restarts by itself after the carry',
    'ii a': '(a) before T0 + 91 s: the restart came before the box could end the run, earlier than boot 34\'s by more than 32 s, so it is not a fixed 123 s after the call;',
    'ii b': '(b) from T0 + 91 s to T0 + 113 s: the page was due and did not come, and the restart is earlier than boot 34\'s',
    'ii c': '(c) from T0 + 113 s to T0 + 133 s: boot 34\'s time again, within the film\'s error, with the box long over',
    'ii d': '(d) after T0 + 133 s up to the wait of step 5: later than boot 34\'s and still with no page.',
    'class i': 'RUNG 13 (i) PAGE AT THE BOX: the SNAPREP report page appears, at any time up to T0 + 150 s, with MON STATUS=OK ENTERED=0X1, MON STOP WATCHDOG and PANIC=0 and no panic text before it.',
    'i ticks': 'Its TICKS is 1,728,000,000 (the box at 19.2 MHz) plus the prepare and the clean',
    'i a': '(a) the page stands and the Surface does not restart in that time: the guest, stopped by the monitor, is not restarted by whatever restarted it in boot 34',
    'i b': '(b) the Surface restarts with the page up before T0 + 113 s: earlier than boot 34\'s, and with the guest stopped;',
    'i c': '(c) the Surface restarts with the page up from T0 + 113 s to T0 + 133 s: boot 34\'s time again with the guest stopped, so the restart does not depend on the guest',
    'i d': '(d) the Surface restarts with the page up after T0 + 133 s and within 200 s of the page: later than boot 34\'s.',
    'no stop': 'RUNG 13 NO STOP: no page, no panic text and no restart by T0 + 150 s',
    'no stop or not drawn': 'OR that the page was not drawn: boot 34\'s film shows none of the wrapper\'s lines before the call (UNKNOWN why), so a missing page alone does not tell the two apart.',
    'not a result': 'RUNG 13 NOT A RESULT: a film that does not let the coordinator read the panel for text or for MON STOP',
}


class Words(unittest.TestCase):
    def test_section_0_says_what_the_box_is_and_why_and_what_does_not_change(self):
        mutants_rejected(self, sections(STATE['r13'])['section0'], PINS_0)

    def test_section_0a_carries_the_keyed_block_of_boot_34_with_its_labels_and_the_older_blocks_unchanged(self):
        s = sections(STATE['r13'])['section0a']
        mutants_rejected(self, s, PINS_0A)
        block = s.split('RUNG 12 RESTART, NO PAGE.')[1].split('Rung 8 (record')[0]
        for label in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT SEEN', 'BLURRY'):
            self.assertIn(label, block)
        for word in ('froze', 'frozen', 'VERIFIED'):
            self.assertNotIn(word, block, 'boot 34 did not freeze: the text stopped changing by a blank, and nothing in the block is VERIFIED')
        self.assertEqual(s.count('RUNG 12 RESTART, NO PAGE'), 1)
        self.assertIn('Boot 20 (record 31e5d4c2...a802) ran the monitor entry', s, 'no inherited text of 0a was cut')

    def test_section_0b_and_4_are_the_hazards_of_a_box_of_90(self):
        s = sections(STATE['r13'])
        mutants_rejected(self, s['section0b'], PINS_0B)
        self.assertIn('Time box: 90 s of wall time on CNTPCT_EL0, carried in the PARAMS chunk (watchdog_seconds, word 24)', flat(STATE['r13']))
        self.assertIn('e the stop came inside the time box: 90 s of wall time on CNTPCT_EL0, 1,728,000,000 ticks of 19.2 MHz.', s['section0b'] + flat(STATE['r13']))
        self.assertIn('150 seconds after the MON CALL line, FORCE OFF', flat(STATE['r13']))
        self.assertNotIn('360 seconds after the MON CALL line', flat(STATE['r13']))

    def test_section_3c_says_what_this_guest_is_against_rung_12s_and_how_to_tell_it_apart(self):
        mutants_rejected(self, sections(STATE['r13'])['section3c'], PINS_3C)

    def test_section_5c_has_the_steps_of_this_record(self):
        mutants_rejected(self, sections(STATE['r13'])['section5c'], PINS_5C)

    def test_section_5d_has_the_aim_the_film_the_classes_and_their_times(self):
        mutants_rejected(self, STATE['r13'], PINS_5D)

    def test_the_classes_are_in_the_order_the_aim_gives_and_each_is_once(self):
        s = sections(STATE['r13'])['section5d']
        head = s.split('THE RESULTS.')[1]
        at = [head.index(f'RUNG 13 {name}') if name != 'CARRY STOPPED' else head.index('RUNG 13 CARRY STOPPED') for name in CLASSES]
        self.assertEqual(at, sorted(at), 'the classes are read in this order, and the first that fits is the film\'s')
        for name in CLASSES:
            self.assertEqual(head.count(f'RUNG 13 {name}'), 1 if name != 'CARRY STOPPED' else head.count('RUNG 13 CARRY STOPPED'))
        self.assertEqual(head.count('RUNG 13 CARRY STOPPED'), 1)
        for stale in ('THE SAME PANIC', 'SEP PANIC', 'NEW USERSPACE STOP', 'PANIC TEXT', 'EARLY BOOT', 'LATER WAIT', 'WD1', 'NEW STOP', 'NOT PASSED'):
            self.assertNotIn(f'RUNG 13 {stale}', head, 'the classes of rung 12 are not rung 13\'s')

    def test_the_times_of_the_classes_leave_no_restart_and_no_page_without_one(self):
        t = d13.times(90, 150)
        self.assertEqual(t, dict(due=91, lo=113, hi=133, wait=150))
        self.assertLess(t['due'], t['lo'])
        self.assertLess(t['lo'], t['hi'])
        self.assertLess(t['hi'], t['wait'])
        after = d13.AFTER_PAGE_S
        for second in range(0, t['wait'] + 1):       # a restart with no page, at `second` after T0: (ii) (a) to (d), each second in one window and one only
            windows = [second < t['due'], t['due'] <= second < t['lo'], t['lo'] <= second <= t['hi'], t['hi'] < second <= t['wait']]
            self.assertEqual(sum(windows), 1, second)
        for page in (t['due'], t['due'] + 1, t['due'] + 20):     # a restart after the page, up to `after` s after it: (i) (b) to (d), and none in that time is (a)
            for second in range(page, page + after + 1):
                windows = [second < t['lo'], t['lo'] <= second <= t['hi'], t['hi'] < second <= page + after]
                self.assertEqual(sum(windows), 1, (page, second))
        self.assertEqual(d13.BOOT34_END_S, 123)
        self.assertEqual((d13.BOOT34_END_S - d13.TOLERANCE_S, d13.BOOT34_END_S + d13.TOLERANCE_S), (t['lo'], t['hi']))

    def test_the_numbers_in_the_text_are_made_from_the_box_and_not_written_by_hand(self):
        for box, wait in ((90, 150), (60, 120)):
            t = d13.times(box, wait)
            self.assertEqual((t['due'], t['wait']), (box + d13.PAGE_OVER_BOX_S, wait))
        text = flat(' '.join(d13.results_paragraphs(STATE['r13-panel'], dict(box_s=90), 150)))
        for number in ('T0 + 91 s', 'T0 + 113 s', 'T0 + 133 s', 'T0 + 150 s', '1,728,000,000', '200 s of the page'):
            self.assertIn(number, text)
        other = flat(' '.join(d13.results_paragraphs(STATE['r13-panel'], dict(box_s=60), 120)))
        self.assertIn('T0 + 61 s', other)
        self.assertIn('1,152,000,000', other)
        self.assertNotIn('T0 + 91 s', other)

    def test_the_stale_sentences_of_rung_12s_record_are_in_no_part_of_rung_13s(self):
        f = flat(STATE['r13'])
        for stale in ('this record is rung 12', 'WHY RUNG 12', 'RUNG 12 THE SAME PANIC', 'RUNG 12 EARLY BOOT', 'RUNG 12 LATER WAIT', 'RUNG 12 NOT PASSED', 'THE NEW EXPOSURE (INFERRED from the sources, read on the host; the xART service has never run',
                      "A TIME BOX OF 300 s, as the records of rungs 9 to 11 asked", 'This record asks 300 s again', 'FORCE OFF 360 seconds', 'until 120 seconds after the SNAPREP report page', 'wait until 120 seconds after the SNAPREP page',
                      'and film WITHOUT STOPPING: boot 33\'s panic came 74 s after the call (section 5d, THE FILM)', 'is rung 11\'s with the xART service added',
                      'THE MONITOR DOES NOT CHANGE, BUT THE PART OF IT THAT THIS GUEST TURNS ON HAS NEVER RUN ON THE SURFACE', '62 s outside the box of 300 s', 'this record runs up to 300 s', 'The 360 s leave about 15 s',
                      'the first run with the xART service of the virtual SEP', 'a restart is NOT A RESULT for M1 (section 5a) and NOT PASSED for rung 12'):
            with self.subTest(stale=stale):
                self.assertNotIn(stale, f)

    def test_no_sentence_of_the_record_is_glued_to_the_next_by_a_lost_space(self):
        glued = [m.group(0) for m in re.finditer(r'[a-z)`]\.[A-Z][a-z]+', STATE['r13'])]
        self.assertEqual(glued, ['s.Video'], 'a patched() guide word lost its leading space; boot_args.Video is a name')

    def test_the_record_is_ascii_has_no_verified_label_and_claims_no_hardware_run(self):
        text = STATE['r13']
        self.assertTrue(text.isascii())
        self.assertNotIn('VERIFIED', text)
        self.assertIn('Hardware: NOT RUN.', text)
        for private in ('/Use' + 'rs/', 'sae' + 'ed', '/Vol' + 'umes/'):
            self.assertNotIn(private, text)

    def test_the_cap_and_the_room_of_the_record_are_the_ones_of_k17_and_nothing_of_0a_was_cut(self):
        self.assertEqual(M13.M12.M10.bb.AUTHORISATION_CAP, 13 << 14)
        size = len(STATE['r13'].encode())
        self.assertLessEqual(size, M13.M5.HELD_LIMIT)
        self.assertGreater(M13.M5.HELD_LIMIT - size, 1024, 'the record is under the held limit with a margin')
        a12 = flat(STATE['r12']).split('0a. Where things stand')[1].split('0b. The hazards')[0]
        a13 = flat(STATE['r13']).split('0a. Where things stand')[1].split('0b. The hazards')[0]
        before, after = a12.split(' Rung 8 (record')
        after = ' Rung 8 (record' + after.split(' The stick after boots')[0]
        self.assertIn(before.split(') ', 1)[1], a13, 'the blocks of 0a before the keyed block of boot 34 are rung 12\'s, whole')
        self.assertIn(after, a13, 'and so is what follows it, to the stick\'s note')


if __name__ == '__main__':
    unittest.main()
