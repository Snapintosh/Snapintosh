#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The words of rung 17 of the monitor entry run (tools/sp11_stick_bundle_panel_rung17.py and ..._rung17d.py; docs/SP11-EVIDENCE-RING.md section 6): a phrase pin and a deletion mutant for each sentence that
rung 17 says again or adds to rung 14's record (v2, 1f2624e4...) in sections 0, 0a, 0b, 3c, 5c and 5d: the one change (the monitor pair with the evidence ring: what it stores, where, how often, its bounded cost,
no new store class, the gate-off equivalence, the review), boot 36's keyed block (the coordinator's one-line summary, everything else said to be UNKNOWN), the extraction after the run (the exact lines, the two
paths, why it may not work and that the film stays the primary evidence), the classes of 5d (CARRY STOPPED, (ii), (iii), (iv), (i), (v) and the ring's (a), (b), (c)), a threshold for every falsifier including
the new code's, and the stale sentences of rung 14's record (its box of 110 s, its one-word change, its pair) are in no part of rung 17's; the older records say nothing of rung 17. The mechanism (the form, the
pair, the comparison with rung 12's own guest, the cross uses) is tools/test-sp11-stick-monitor-rung17.py, whose fixtures run here.

    python3 tools/test-sp11-stick-monitor-rung17-words.py

The record is built here by the stand-in loader; what it says of boots 34 to 36 is the coordinator's reading of the films and photographs (OBSERVED once) or INFERRED, and no boot of this form has run.
Nothing here runs the unit: Hardware NOT RUN."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung17_mechanism', TOOLS / 'test-sp11-stick-monitor-rung17.py')
M17 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M17)
STATE = M17.STATE
import sp11_evidence_decode as ed  # noqa: E402
import sp11_stick_bundle_panel_rung13d as d13  # noqa: E402

FIVE_D = '5d. Rung 17: the evidence ring'
HEAD3C = '3c. The panel as the kernel\'s console with the CPU-start stores acknowledged, let_panic, a wait of 360 s'
RUN_CLASSES = ('RUNG 17 CARRY STOPPED', 'RUNG 17 (ii) PANIC OR OTHER STOP', 'RUNG 17 (iii) RESTART WITH NO PAGE', 'RUNG 17 (iv) PAGE, THEN RESTART', 'RUNG 17 (i) PAGE, NO RESTART', 'RUNG 17 (v) ANYTHING ELSE')
RING_CLASSES = ('RUNG 17 RING (a) EXTRACTED AND DECODED', 'RUNG 17 RING (b) EXTRACTED, NOTHING READABLE', 'RUNG 17 RING (c) NOT EXTRACTED')


def setUpModule():
    M17.setUpModule()


def tearDownModule():
    M17.tearDownModule()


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
    'box': "(1) D5''': A TIME BOX OF 300 s, the box of the records of rungs 9 to 12 (boots 28, 32, 33 and 34), longer than the 120 s of rungs 6 to 8, the 90 s of rung 13 (boot 35) and the 110 s of rung 14 (boot 36).",
    'page due': 'so the page is expected about 301 s after the MON CALL line (INFERRED: the TICKS of boots 27, 32, 33 and 35 exceeded their boxes by 0.185 s, 0.65 s, 0.65 s and 0.65 s), IF THE SURFACE DOES NOT RESTART FIRST.',
    'boot 34': 'Boot 34 ran this very box with rung 12\'s record, and the Surface restarted itself about 123 s after the first kernel text (OBSERVED once;',
    'restart again': 'THE RESTART MAY COME AGAIN (INFERRED from one boot), and then no page comes: this record is built for it (the ring and section 5d).',
    'guest': '(2) A GUEST THAT IS RUNG 12\'S, BYTE FOR BYTE.',
    'file digest': 'and the SHA-256 of rung 12\'s file, 8e25966e...adb58 (the builder holds the finished table to the SHA-256 of rung 12\'s rows and the finished file to rung 12\'s digest, and refuses any difference).',
    'monitor': '(3) THE MONITOR CHANGES, AND IT IS THE ONLY CHANGE: SNAPMON-M1-ACK.BIN eb62927e... (450,191 bytes) and SNAPREP-M1-ACK.BIN 562b9b6e... (58,634 bytes, unchanged), the monitor inside 004017f6... (319,119 bytes)',
    'old monitor': 'in place of SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN 562b9b6e..., the monitor inside 053a239f... (the monitor inside the new one is 1,728 bytes longer)',
    'new path': 'IT HAS A NEW EL2 CODE PATH, THE EVIDENCE RING, THAT HAS NEVER RUN ON THE SURFACE OR ON ANY UNIT (NOT RUN; run on the host as a model only; section 5d, WHAT IS NEW).',
    'stores': 'IT STORES a 64 KiB ring (480 samples of 128 bytes after a 4 KiB header) in the last 64 KiB of the monitor\'s work area, 0XA27FF0000 to 0XA28000000 (work_base 0XA19000000 + work_size 0XF000000 - 0X10000, recomputed from this guest\'s PARAMS)',
    'how often': 'once per 250 ms on CPU 0\'s EL2 timer tick, each sample about 300 EL2 instructions, 2 DC CIVAC and 1 DSB SY (INFERRED from the disassembly; not measured).',
    'no class': 'It is RAM that the ram class already names (the work area) and that the placement of section 2 contains: NO STORE CLASS IS ADDED, PIN.DAT authorised_stores stays 7, and no register, system-register class or PARAMS word is new',
    'gate off': 'With the ring\'s gate off the build is byte for byte the old monitor (053a239f..., a file comparison on the host), so THIS BOOT IS A DIFFERENT EXPERIMENT from boots 34 to 36 only by the gate\'s code:',
    'review': 'An independent review (host only) found no blocker and one major finding, of the gate-on code and unreachable with this placement; its fixes are in the build (section 5d).',
    'reach': '(4) WHAT THE GUEST CAN REACH is rung 12\'s:',
    'shell writes': 'which write SP11\\EVID1H.TXT and SP11\\EVID1.TXT to the stick: those are the Shell\'s own writes, and the only ones;',
    'why': 'WHY RUNG 17. Boot 34 (rung 12, record 7f57bebf...aece3, box 300 s) ran the guest to launchd\'s daemons',
    'unchanged': 'THIS RECORD CHANGES NOTHING OF THE GUEST: it runs rung 12\'s guest, with rung 12\'s box of 300 s, under a monitor that records, while the guest runs,',
    'unknown retention': 'the ring might, IF DRAM KEEPS IT ACROSS THE RESTART, WHICH IS UNKNOWN, and IF the operator can reach the UEFI Shell before anything else uses that memory, which is UNKNOWN too',
    'bonus': 'THE FILM STAYS THE PRIMARY EVIDENCE; THE RING IS A BONUS, AND ITS RESULT, WHATEVER IT IS, IS A MEASUREMENT OF DRAM RETENTION.',
    'decided': 'the approvals of rungs 13 and 14 took 90 s and 110 s for boots 35 and 36, which the monitor spanned to its stop; this record asks 300 s again,',
}
PINS_0A = {
    'plain note': 'Boots 20, 21 and 23 (the plain monitor; records 31e5d4c2...a802, 1ad122b3...fc3b and 749361cf...a1a7):',
    'boot 36': 'Rung 14 (record 1f2624e4...01bd4, boot 36; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 14 STOP BY THE MONITOR, UNIT STAYED UP.',
    'boot 36 summary': 'THE MONITOR ENDED THE RUN AT ITS BOX AND THE UNIT STAYED UP, PAST THE POINT WHERE BOOT 34 RESTARTED (OBSERVED once; plan M1RUN-ACKPANIC-Z-RUNG14, box 110 s;',
    'boot 36 page': 'The page: MON STOP WATCHDOG PC=0XFFFFFE000C22B408 A=0X82000007, EXIT SPSR=0X60400204, TICKS=2124557830 (110.65 s: 0.65 s over the box, as boots 32, 33 and 35), TRAPS=10999142 STEPS=651997 CALLS=647378 IRQS=29269, PANIC=0',
    'boot 36 uptime': 'The photograph shows q1n1\'s UPTIME 213 s (OBSERVED), about 165 s after the MON CALL line (INFERRED: that line was not found on the film).',
    'boot 36 ocr': 'Other page fields and the film times of the film report are text recognition and brightness only (INFERRED) and are not used here.',
    'boot 36 shows': 'WHAT IT SHOWS (INFERRED; one boot): the film (270.7 s) shows the page from about 225 s to its end, with no blank and no restart.',
    'boot 36 excluded': 'so a restart at a fixed time after the call that a stopped guest would also get is excluded by this boot.',
    'boot 36 unknown': 'UNKNOWN: whether the restart of boot 34 needs the guest to run past about 123 s, what restarted it, the exact time of the MON CALL line and the stick after boot 36.',
    'boot 35 asks': 'So boot 35 left a restart a fixed time after the call open, which boot 36 closed (below).',
    'boot 34 kept': 'Rung 12 (record 7f57bebf...aece3, boot 34; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 12 RESTART, NO PAGE.',
    'boot 33 short': 'Rung 11 (record 28d7822a...b8f30, boot 33; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 11 SEP PANIC.',
}
PINS_0B = {
    'ring hazard': 'THE MONITOR OF THIS RECORD HAS NEW EL2 CODE THAT HAS NEVER RUN ON A UNIT (the evidence ring: section 3, section 5d):',
    'abort': 'one inside the ring\'s setup, before the monitor\'s vectors are installed, would land in the firmware\'s or the wrapper\'s vectors instead',
    'untried': 'These are untried on this CPU (UNKNOWN), and this boot is where they are tried.',
    'wait': 'if the SNAPREP page is not on the screen 360 seconds after the MON CALL line, FORCE OFF',
    'box': 'A box of 300 s, with a CPU that may be mostly idle after the first minute or so',
}
PINS_3C = {
    'tell': 'TELLS IT APART FROM RUNG 12\'S (INFERRED until it runs): PIN label M1RUN-ACKPANIC-Z-RUNG17',
    'monitor digits': 'INDEX=0 on the PAYLOAD LOADED line shows SHA=EB62927EED91382E',
    'image line': 'MON IMAGE line shows BYTES=319119 (rung 12\'s: 317391) and SHA=0X4017F65AEB4AD5 (rung 12\'s: 0X53A239F963E99DF)',
    'nothing differs': 'this one differs in NOTHING:',
    'file': 'with rung 12\'s SHA-256 (docs/SP11-STICK-REAL.md section 2)',
    'in short': 'In short. This record is rung 17: rung 12\'s record (boot 34: section 0a) with the monitor changed and nothing else:',
    'label': '(rung 14\'s label, M1RUN-ACKPANIC-Z-RUNG14, rung 13\'s, M1RUN-ACKPANIC-Z-RUNG13, and rung 12\'s,',
    'outside the box': '62 s outside the box of 300 s,',
    'expect': 'class (iii) of rung 17 (section 5d)',
}
PINS_5C = {
    'step 4': 'The monitor\'s digits are NEW and the reporter\'s and the runner\'s are rung 12\'s: INDEX=0 ... SHA=EB62927EED91382E (rung 12\'s: 6AF26A840736A714) and INDEX=1 ... SHA=562B9B6EEAF97B87.',
    'step 6': 'follow section 5d, THE EXTRACT, path A (hold Volume-Down to reach the Shell; if Windows\' logo comes instead, switch the unit off as A3 says:',
    'step 6 b': 'After the page and its 200 seconds, THE EXTRACT, path B, starts from the FORCE OFF.',
    'step 7': 'A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 17 (section 5d, class (iii)): say on the video the time of the first dark frame',
    'step 7 extract': 'and follow section 5d, THE EXTRACT, FIRST (try to reach the UEFI Shell before Windows;',
    'film': 'The film runs about 11 minutes for this box',
}
PINS_5D = {
    'heading': ', what to do after the run, what to film, what counts as a result (the box of 300 s, wait of 360 s)',
    'new': 'THE MONITOR, AND NOTHING ELSE. GUEST.DAT is rung 12\'s byte for byte (348 chunks,',
    'sample': 'A SAMPLE (128 bytes, 15 words and a checksum seeded by a per-run nonce): the sequence number, CNTPCT, the interrupted guest PC, SPSR_EL2 with the kind and the vCPU, ELR_EL1, the guest\'s link register (x30) and stack pointer, the stop timer\'s remaining ticks',
    'slots': 'one sample is stored into one of 480 slots.',
    'setup': 'are taken out of the table pool, zeroed (8,192 stores and 1,024 DC CIVAC, once) and given a header;',
    'cost': 'COST (INFERRED from the disassembly and the source; nothing is measured): about 300 EL2 instructions, 2 DC CIVAC and 1 DSB SY per sample, 4 samples a second;',
    'scope': 'THE STORE SCOPE: RAM in the monitor\'s own work area, inside the range that section 2 authorises and that the ram class names (section 3); no store class is added (authorised_stores stays 7)',
    'gate off': 'GATE-OFF EQUIVALENCE (a file comparison on the host, INFERRED to carry over): the same sources built without the gate give xnuboot.bin 053a239f..., SNAPMON 6af26a84... and SNAPREP 562b9b6e...',
    'review': 'THE REVIEW (independent, host only, nothing run): 13 findings, 0 blockers, 1 major',
    'review left': 'LEFT AS THE REVIEW SAID: the ring has no run identity, so a ring left by another run decodes as WHOLE too (R-07: see THE EXTRACT);',
    'glue': 'the monitor\'s glue (evidence.c) has never been executed anywhere, only compiled, read and tested as a model (NOT RUN).',
    'stick': 'it writes only SP11\\EVID1H.TXT and SP11\\EVID1.TXT to the stick (the Shell\'s own writes, named here so that no write of this record is silent)',
    'aim': 'THE AIM. Three questions. (1) DOES THE SURFACE RESTART AGAIN WITH THIS GUEST AND THIS BOX, and when?',
    'aim readings': 'counters still rising and the PC moving in the last sample say that the guest was running when the Surface restarted',
    'aim stall': 'counters frozen over several samples and one PC say that the guest or the monitor stalled first and a watchdog bit after;',
    'aim measurement': '(3) DOES DRAM KEEP THE RING? A MEASUREMENT whatever the answer:',
    'extract': 'THE EXTRACT (new in this record; ASKED AFTER THE RUN, NEVER INSTEAD OF THE FILM).',
    'known': 'the stick has only ever been entered from OFF, with Volume-Down held and Power tapped',
    'not reliable': 'SO THE EXTRACT MAY NOT WORK AND CANNOT BE MADE RELIABLE FROM WHAT IS KNOWN: THE FILM IS THE PRIMARY EVIDENCE, AS BEFORE, AND THE RING IS A BONUS;',
    'path a': 'PATH A, THE SURFACE RESTARTED BY ITSELF (class (iii)). A1: from the first dark frame, say the time on the video and PRESS AND HOLD VOLUME-DOWN (not Power)',
    'a2': 'A2: if the Surface logo is followed by the Shell\'s line "Press ESC in N seconds to skip startup.nsh or any other key to continue"',
    'a3': 'A3: if the white Windows logo comes instead (boot 34: OBSERVED), do NOT let Windows boot',
    'path b': 'PATH B, THE PAGE STAYS UP (classes (i) and (iv)).',
    'power cycle': 'DRAM that is not refreshed loses its contents, and how fast on this unit is UNKNOWN: NONE is a likely result on this path and is still the measurement.',
    'script': 'If a "STEP 1" line is printed instead, POWER OFF NOW (hold Power; the 5 s before the marker is the only cancel): a second run would overwrite the ring and spend an approval nobody gave.',
    'esc': '1. PRESS ESC AT THE COUNTDOWN.',
    'marker stops': 'that marker is all that stops a second run, whose monitor would zero the whole ring about 110 s after its start, so DONE1.TXT must not be deleted or the stick re-staged between the run and the extract.',
    'volume': '2. `map -r`, then the stick\'s volume (usually fs0:: OBSERVED once): `fs0:`. 3. `ls SP11`: DONE1.TXT must be there and EVID1.TXT and EVID1H.TXT must not',
    'never overwrite': 'say so: never overwrite).',
    'header page': '4. The header page first: `dmem 0xA27FF0000 0x1000 >a SP11\\EVID1H.TXT`',
    'ascii': '(`>a` is ASCII, which the decoder reads; a plain `>` is UCS-2, which it refuses).',
    'decode': 'The coordinator decodes it (python3 tools/sp11_evidence_decode.py decode EVID1.TXT --address 0xA27FF0000; it ends with a VERDICT line: WHOLE, PARTIAL, and a rejected dump is NONE).',
    'run identity': 'WHETHER A RING IS THIS RUN\'S (R-07): the page or the film must show that the monitor was called',
    'control': 'A CONTROL (a Shell-only boot before the run that dumps the same range, to learn what a ring-less page holds and how long `dmem` takes) is NOT ASKED here: it is another hardware action and needs its own approval.',
    'carry': 'THE CARRY (boots 32 to 36 ran it;',
    'carry restart': 'the extract is NOT asked for it (the monitor had not run: any ring there is not this run\'s).',
    'expect': 'WHAT TO EXPECT. As in boots 21, 24 to 28 and 32 to 36:',
    'predicts': 'WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT (INFERRED; no probabilities; nothing of this monitor has run).',
    'f1': '(1) NO WATCHDOG PAGE BY T0 + 360 s with no restart (class (v));',
    'f2': '(2) A WATCHDOG PAGE EARLIER THAN T0 + 295 s, or with a TICKS above 6,620,000,000 (the box, 5,760,000,000 ticks at 19.2 MHz, plus 44.6 s for the prepare and the clean);',
    'f3': '(3) COUNTERS BELOW BOOT 35\'S on a WATCHDOG page (TRAPS below 8,759,066, STEPS below 520,975 or CALLS below 551,781)',
    'f4': '(4) `hello, launchd` not on the panel by T0 + 15 s, or `Early boot complete. Continuing system boot.` not by T0 + 40 s',
    'f5': '(5) THE CARRY LONGER THAN 135 s from the film\'s start to T0',
    'f6': '(6) A STALL IN THE NEW CODE: the panel not cleared and no kernel text within 30 s after the MON CALL line',
    'f7': '(7) THE EXTRACT\'S OWN ASSUMPTIONS:',
    'film': 'THE FILM is rung 9\'s, boot 28\'s and boots 32\'s to 36\'s,',
    'one touch': 'DO NOT TOUCH THE SURFACE during the run, from the countdown to the end of the film, but for the ONE touch that THE EXTRACT asks for after a restart has begun',
    'decide': 'WHAT THE FILM, THE PAGE AND THE RING DECIDE',
    'page shows nothing': 'The page prints nothing of the ring (the reporter is rung 12\'s; a MON RING line is designed and not built).',
    'results': 'THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside rung 17\'s.',
    'windows a': '(a) before T0 + 113 s: earlier than boot 34\'s by more than the film\'s error, so not a fixed 123 s after the call;',
    'windows b': '(b) from T0 + 113 s to T0 + 133 s: boot 34\'s time again, within the film\'s error, with this guest and this box',
    'windows c': '(c) after T0 + 133 s and before the wait: later than boot 34\'s.',
    'page': 'survived to 300 s, past boot 34\'s restart point, and the monitor ended the run.',
    'page ticks': 'Its TICKS is 5,760,000,000 (the box at 19.2 MHz) plus the prepare and the clean:',
    'page read': 'Read: the restart of boot 34 did not recur with this guest and this box under this monitor (INFERRED; one boot; the monitor differs, R-10).',
    'after': 'It says that this guest, stopped by the monitor at the box, is restarted anyway: the restart does not depend on the guest running (INFERRED; one boot).',
    'no stop': '(a) NO STOP: no page, no panic text and no restart by T0 + 360 s.',
    'short film': '(b) SHORT FILM: a page as in class (i) and no restart, but the film ends less than 200 s after the page:',
    'ring a': 'ends with VERDICT: WHOLE (no torn, foreign, misplaced or missing entry; a ring that never wrapped has empty slots by design) or VERDICT: PARTIAL (some entries fail: read those that pass, and say how many).',
    'ring a retention': 'It is evidence of RETENTION on the path that was taken (named: restart with Volume-Down held, restart and power-off, or page and power-off),',
    'ring b': 'THE RESULT IS THE MEASUREMENT: DRAM, or the region at 0xA27FF0000, was not retained across the path that was taken,',
    'ring b not code': 'It says nothing about the guest or the restart and is not a fault of the code.',
    'ring c': 'THE RESULT is the step that failed, with the film or the photograph of the screen: the ring gave nothing, and whether it held anything is UNKNOWN. No retention conclusion is drawn.',
}
STALE = ('A TIME BOX OF 110 s,', 'T0 + 111 s', 'T0 + 170 s', '13 s before', 'The 170 s leave', '110 + 44.6', 'RUNG 14 (', 'RUNG 13 (', 'WHAT IS NEW beyond rung 13', 'rung 13\'s record (boot 35: section 0a) with ONE word',
         'asks the first (section 5d).', 'This record\'s box of 110 s', 'the root-carry pair, which ran in boots 28, 32, 33, 34 and 35', 'about 8 minutes', 'THE MONITOR DOES NOT CHANGE', '252 s outside the box')


class Words(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = STATE['r17']
        cls.sections = sections(cls.text)

    def test_the_decisions_the_one_change_and_why_every_sentence_is_pinned_once(self):
        mutants_rejected(self, self.sections['section0'], PINS_0)

    def test_the_keyed_blocks_of_boot_36_and_the_old_ones_in_the_size_cap_are_pinned(self):
        mutants_rejected(self, self.sections['section0a'], PINS_0A)

    def test_the_hazard_of_the_new_code_is_in_section_0b(self):
        mutants_rejected(self, self.sections['section0b'], PINS_0B)

    def test_the_evidence_of_section_3c_tells_the_guest_from_rung_12s_and_the_monitor_from_the_old_one(self):
        mutants_rejected(self, self.sections['section3c'], PINS_3C)

    def test_the_operators_steps_of_5c_say_the_extract(self):
        mutants_rejected(self, self.sections['section5c'], PINS_5C)

    def test_section_5d_pins_the_ring_the_extract_the_falsifiers_and_the_classes(self):
        mutants_rejected(self, self.sections['section5d'], PINS_5D)

    def test_the_classes_are_in_the_order_the_aim_gives_the_run_before_the_ring(self):
        f = self.sections['section5d']
        at = [f.index(name) for name in (*RUN_CLASSES, *RING_CLASSES)]
        self.assertEqual(at, sorted(at))
        for name in (*RUN_CLASSES, *RING_CLASSES):
            self.assertEqual(f.count(name), 1, f'{name} is one paragraph')

    def test_the_windows_of_the_restart_classes_leave_no_second_without_one_class(self):
        t = d13.times(300, 360)
        self.assertEqual((t['due'], t['wait'], t['lo'], t['hi']), (301, 360, 113, 133))
        self.assertLess(t['hi'], t['due'], 'a restart at boot 34\'s time comes long before the page is due')
        self.assertLess(t['due'], t['wait'])

    def test_the_lines_of_the_extract_are_the_decoders_own_lines_for_the_ring_address(self):
        f = flat(self.sections['section5d'])
        address = 0xA27FF0000
        self.assertEqual(ed.locate(0xA19000000, 240 << 20), address)
        for line in ed.shell_lines(address, 'SP11\\EVID1.TXT'):
            with self.subTest(line=line):
                self.assertIn(line.replace('0x', '0x'), f)
        self.assertIn(f'dmem 0x{address:X} 0x1000 >a SP11\\EVID1H.TXT', f)

    def test_the_stale_words_of_rung_14s_record_are_in_no_part_of_rung_17s(self):
        f = flat(self.text)
        for stale in STALE:
            with self.subTest(stale):
                self.assertNotIn(flat(stale), f)

    def test_the_labels_the_hygiene_and_the_size(self):
        text = self.text
        self.assertTrue(text.isascii())
        self.assertNotIn('VERI' + 'FIED', text)
        self.assertIn('Hardware: NOT RUN', text)
        for word in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT RUN'):
            self.assertIn(word, text)
        self.assertIn('EXPERIMENTAL', text)
        self.assertLessEqual(len(text.encode()), M17.M5.HELD_LIMIT)

    def test_the_older_records_say_nothing_of_the_ring_pair_or_rung_17(self):
        for key in ('r14', 'r13', 'r12', 'r11', 'r10', 'r9'):
            with self.subTest(key):
                self.assertNotIn('RUNG17', STATE[key])
                self.assertNotIn('evidence ring', STATE[key].lower())

    def test_the_ring_record_is_the_only_one_with_the_ring_monitors_placed_entries(self):
        self.assertIn('evr_record', self.text)
        for key in ('r14', 'r12', 'r9'):
            self.assertNotIn('evr_record', STATE[key])


if __name__ == '__main__':
    unittest.main()
