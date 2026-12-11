#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The words of rung 12 of the monitor entry run (tools/sp11_stick_bundle_panel_rung12.py and ..._rung12d.py; docs/SP11-VIRTUAL-SEP.md section 6): a phrase pin and a deletion mutant for each sentence that
rung 12 says again or adds to rung 11's record (v2, 28d7822a...) in sections 0, 0a, 3c and 5d: the keyed blocks of boots 32 (shortened) and 33 (the coordinator's reading of the film as relayed, with what it did
not give said to be UNKNOWN), the xART service (what the flags 15 add, what the model does with them, what the builder checked, what it cannot show), the carry as boots 32 and 33 show it, the expected lines with
their exact strings, the known noise, the falsifiers, the film that is asked for (the whole run, a second camera or four frames a second, the stills) and the classes of 5d, which are in the order that the aim
gives, exclusive, and leave no film without one; the stale sentences of rung 11's record (its aim about bs-early-tasks, its "THE SAME STALL", its flags 7 as the guest's, its seven changed words) are in no part
of rung 12's, and the older records say nothing of rung 12. The mechanism (the form, the refusals, the comparison with rung 11's own guest, the pair, the cross uses) is
tools/test-sp11-stick-monitor-rung12.py, whose fixtures run here.

    python3 tools/test-sp11-stick-monitor-rung12-words.py

The record is built here by the stand-in loader with the numbers of the real guest (348 chunks, 299 of them the RAM disk, a preload of 6,144,000 bytes, one changed PARAMS word); what the text says of boot 33 is
the coordinator's reading of one film as relayed (OBSERVED once) or INFERRED, and no boot of this form has run. Nothing here runs the unit: Hardware NOT RUN."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung12_mechanism', TOOLS / 'test-sp11-stick-monitor-rung12.py')
M12 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M12)
STATE = M12.STATE
import sp11_stick_bundle_panel_rung12 as r12  # noqa: E402
import sp11_stick_bundle_panel_rung12d as d12  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402

FIVE_D = '5d. Rung 12: the aim'
HEAD3C = '3c. The panel as the kernel\'s console with the CPU-start stores acknowledged, let_panic, a wait of 360 s'
CLASSES = ('CARRY STOPPED', 'THE SAME PANIC', 'SEP PANIC', 'NEW USERSPACE STOP', 'PANIC TEXT', 'NOT A RESULT', 'NOT PASSED, (a)', 'WD1', 'NEW STOP', 'EARLY BOOT', 'LATER WAIT', 'NOT PASSED, (b)')


def setUpModule():
    M12.setUpModule()


def tearDownModule():
    M12.tearDownModule()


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
                section5c=f.split('5c. The operator\'s actions')[1].split(FIVE_D)[0], section5d=f.split(FIVE_D)[1])


PINS_0 = {
    'box': "(1) D5''': A TIME BOX OF 300 s, as the records of rungs 9 to 11 asked.",
    'xart service': '(2) A GUEST WITH THE xART SERVICE ADDED TO THE VIRTUAL SEP.',
    'one change': 'with ONE change, in GUEST.DAT and as data:',
    'flags': 'the SEP model\'s service flags, PARAMS word 1050, go from 7 to 15',
    'same size': 'GUEST.DAT has the same size (1,933,128,512 bytes) and the same 348 chunks in the same places, and ONE chunk, PARAMS, differs, in that one word.',
    'pair': '(3) THE ROOT-CARRY PAIR AND THE BIG-FILE RUNNER, which ran in boots 28, 32 and 33',
    'monitor does not change': 'THE MONITOR DOES NOT CHANGE, BUT THE PART OF IT THAT THIS GUEST TURNS ON HAS NEVER RUN ON THE SURFACE',
    'switched off': 'was switched off in every boot so far (INFERRED from the symbols of its ELF and from the flags of rungs 10 and 11, 0 and 7)',
    'boot 33 model': 'the model\'s `pnon` path ran in boot 33 (INFERRED: bs-early-tasks\'s RecoveryOS line needs its reply), and the page has no SEP counter.',
    'reach': '(4) WHAT THE GUEST CAN REACH is rung 11\'s',
    'buffers': 'the two xART buffers of 0X8000 bytes are in the guest\'s RAM, admitted through the SEP DART model',
    'why': 'THIS RECORD GIVES THE GUEST THAT SERVICE AND CHANGES NOTHING ELSE',
    'why boot 33': 'Boot 33 (rung 11, record 28d7822a...b8f30) ran, and the guest panicked 74 s after the MON CALL line, after launchd had started its daemons; the final screen reads, nested, AppleSEPUserClient::DispatchUserClientLynxGetCPSN with `REQUIRE fail: !booted`',
    'rung 11s': 'THE MONITOR, THE REPORTER, THE RUNNER, THE CLOCK, THE ISC, THE PRELOAD, THE COMMAND LINE, THE PAIR AND THE BOX ARE RUNG 11\'S.',
    'rungs 9 to 11': 'this record asks 300 s again, as the records of rungs 9 to 11 did',
}
PINS_5C = {
    'rung': 'and with the virtual SEP service (rung 11, boot 33: section 0a), whose records have their own approvals',
    'this record': 'this record is rung 12, the xART service, and no approval covers another\'s boot',
}
PINS_0B = {
    'hazard': 'and in boot 33, with the SEP preload and the `pnon` service, to a kernel panic in AppleSEPUserClient 74 s after the call (OBSERVED once each)',
    'xart unknown': 'what it does with the xART service as well is UNKNOWN: its code has never run on the unit',
    'ran': 'for 300.65 s (boot 32) and for 300.65 s (boot 33, the last 226 s after a panic)',
}
PINS_0A = {
    'verdict 32': 'Rung 10 (record 098da579...b098a, boot 32; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 10 SILENT WAIT.',
    'still log': 'AND THE LOG THEN STOOD STILL TO THE END OF THE FILM (OBSERVED once;',
    'film ends': 'ending 190 s into the call: the page was not on it)',
    'acm line': 'by 131 s (Apple\'s spelling)',
    'seven': 'SEVEN TIMES from 171.0 s to 173.0 s and nothing else',
    'page 32': '`MON STOP WATCHDOG`, TICKS=5772490110 (300.65 s), `PANIC=0`, `MMIORD=17414 MMIOWR=10` (the UART window\'s counters), `CHUNKS TOTAL=347`',
    'why stood still': 'bs-early-tasks waits without a timeout for the endpoint `sep-endpoint,pnon`; rung 11 gave it one.',
    'older blocks': 'Rungs 4 to 7 (boots 24 to 27; records 67d814f6...42fa, 64d87443...97f6, d9d79c87...5cda and e42f451d...3b01)',
    'rung 9': 'Rung 9 (record dd2f39f4...b6b, boot 28; two films): the 1.93 GB file carried',
    'verdict 33': 'Rung 11 (record 28d7822a...b8f30, boot 33; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 11 SEP PANIC.',
    'panic': 'THE GUEST PASSED bs-early-tasks, RAN ITS BOOT TASKS AND STARTED ITS DAEMONS, AND PANICKED AT ABOUT 184 s OF THE FILM, 74 s AFTER THE MON CALL LINE (OBSERVED once;',
    'recovery line': 'at about 124.8 s `Sucessfully notified ACM TRM about being in the RecoveryOS.` (BLURRY, wording legible)',
    'stood still 33': 'The log STOOD STILL from about 170 s.',
    'first redraw': 'the first redraw reads, BLURRY, `BootPolicyUserClient.cpp:50` and `Timed out waiting 15000000000 ns for endpoint 0x7?617273`',
    'nested': 'the final screen, static to 410 s, reads `Nested panic detected - entry count: 4`',
    'page 33': '`MON STOP WATCHDOG`, TICKS=5772532003 (300.65 s), `PANIC=12`, UARTTX=17332, MMIORD=21215, MMIOWR=17342',
    'not read': 'NOT READ (UNKNOWN): the first line of the panic screen, the process that made the call, the exact first panic string',
    'uart counters': 'The UART counters rose with the panic text passing through the UART model (INFERRED): they are not a count of SEP traffic.',
    'write locked 33': '(the seven of boot 32 were not seen on the frames read, which are not all of them: a count or time of them is not a finding either way)',
    'why panic': 'WHY IT PANICKED (INFERRED; the host\'s read of the kernelcache disassembly and an offline replay of the method with the kernel\'s own code',
    'wait 15': 'waits 15 s for the endpoint `sep-endpoint,xars` and, if it does not appear while the SEP manager\'s property `sep-booted`',
    'booted': 'fails REQUIRE(!booted)',
    'price of flags 7': 'so the endpoint could not appear; the log stood still from about 170 s to the panic at 184 s, 15 s.',
    'a16': 'have the flags 15.',
    'settles': 'WHAT IT SETTLES (INFERRED, one unit, one boot): the `pnon` answer reached BootPolicy and the wait of boot 32 is gone; launchd ran its tasks beyond rc.cdrom for the first time.',
    'unknown caller': 'UNKNOWN: whether the Surface restarted after the panic.',
    'stick': 'the stick after boot 33 is not read back in this text (UNKNOWN).',
}
PINS_3C = {
    'in short': 'In short. This record is rung 12, the first run with the xART service of the virtual SEP, after rung 11 (boot 33: section 0a): everything is rung 11\'s but ONE word of PARAMS, 1050, the SEP model\'s service flags,',
    'label': 'the mark Z- of the guest profile quiet-rtc-acm-sep-xars (rung 11\'s label, M1RUN-ACKPANIC-P-RUNG11, had the mark P-, rung 10\'s, M1RUN-ACKPANIC-M-RUNG10, the mark M-)',
    'differences': 'differs in ONE word, and no other: PARAMS word 1050 (0x7 to 0xf)',
    'proof': 'The builder checks that word to be 0XF, puts it back to 0X7 and holds the chunk to rung 11\'s SHA-256: that is the proof that this word is the whole difference',
    'no property': 'The service has no device-tree property, no PARAMS word of its own, no preload and no memory:',
    'model': 'This guest has the same model with the flags 15: the A16 chain\'s own `xars_refusal` field',
    'bind': '(probes/guestprofile_m1.py bind_xars: the `sep_asc` that results is the chain\'s, never retyped)',
    'five replies': 'at the shared-buffer handoff it publishes five replies together (the OS-active notification, `pnon`\'s two advertisement words and the xART endpoint\'s two: the queue holds eight)',
    'lynx': 'REFUSES the three Lynx queries (the chip serial number 0x0a, the public key 0x0b, the application hash 0x20) with the status 1 and makes up no identity',
    'slots': 'answers the AP slot-info query (0x18) with two empty slots of 56 zero bytes and getFullEpochs (0x17) with 32 zero bytes (the kernel panics on any other length)',
    'replay': 'the host report\'s offline replay of the method with the kernel\'s own code gives `client_refusal`, a return of the status 1: not a run under this monitor',
    'cannot': 'WHAT THE xART SERVICE CANNOT SHOW (UNKNOWN unless a film says):',
    'dart': 'that the SEP DART admission of the two xART buffers succeeds on this unit (the A16\'s did: this unit\'s is not known)',
    'sks': 'that the other SEP services that this guest does not give (SKS, AppleKeyStore) do not wait or panic',
    'label tells': 'PIN label M1RUN-ACKPANIC-Z-RUNG12',
    'not claimed': 'to a still log in boot 32 and to a kernel panic in AppleSEPUserClient in boot 33, OBSERVED once each',
    'map': 'a map of RAM at that size ran in boots 28 and 32 (OBSERVED once each).',
}
PINS_5D = {
    'new': 'WHAT IS NEW beyond rung 11 (record 28d7822a...b8f30, boot 33: section 0a).',
    'one word': 'WHAT CHANGES is one word of data in GUEST.DAT: PARAMS word 1050, the SEP ASC model\'s service flags, goes from 7 to 15',
    'uniform': 'The chain\'s next step after xars, `uniform` (the CPU clusters\' type label in the device tree, a scheduler change), is NOT taken',
    'exposure': 'THE NEW EXPOSURE (INFERRED from the sources, read on the host; the xART service has never run on the unit: UNKNOWN).',
    'five replies': 'publishes five replies together (rung 11\'s three, the OS-active notification and `pnon`\'s two advertisement words, and now the xART endpoint\'s two; the queue holds eight)',
    'refusal': 'WHAT THE REFUSAL DOES: the three Lynx queries (chip serial number 0x0a, public key 0x0b, application hash 0x20) return the status 1 and no identity is made up',
    'other clients': 'THE OTHER xART AND SKS CLIENTS: AppleSEPXART itself now starts, with its first traffic on the SP11',
    'not served': 'SKS and AppleKeyStore are NOT served (the flag 32 is off, as in rung 11)',
    'aim': 'THE AIM. Two questions that one film answers: does the run go past 74 s after the MON CALL line, where boot 33 panicked, to the end of the box, and where is the next stop or the last line?',
    'gives the wait': 'THIS RECORD GIVES THE WAIT WHAT IT WAITS FOR and changes nothing else',
    'call': '(3) THE WAIT THAT PANICKED BOOT 33, from about 60 s to 74 s after the MON CALL line',
    'baseline': '(1) THE BASELINE, which boot 33 reached and this record must reach again (OBSERVED once)',
    'metal': 'as the expected end of a BaseSystem that has no Metal device, WindowServer\'s wait for one (about 30 s, then an abort and a respawn on demand: INFERRED from docs/GUI-BOOT-ROADMAP.md, an A16 reading, another unit)',
    'carry boot 33': 'WHAT BOOT 33 SHOWED OF IT (OBSERVED once, the coordinator\'s reading of its film): the READ lines were on the panel by 7 s',
    'carry same': 'THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOTS 32 AND 33 TOOK, within a few seconds',
    'carry read': '`PAYLOAD READ INDEX=2 MIB=64 OF=1838` at 8 s',
    'carry ticks': '`TICKS HZ=19200000 PLACED=40363 COPIED=505154854 HASHED=760266499` (26.3 s from the wrapper\'s entry to the end of the copy',
    'carry refusals': 'Boots 32 and 33 passed all of them (boot 33 by the fact that its guest ran); this record changes one word of data in a file of boot 33\'s size, so a refusal would be new and is not expected.',
    'noise': 'KNOWN NOISE (OBSERVED once in boot 32, NOT on the frames of boot 33 that were read, UNKNOWN why; a count or time of them is not a finding either way): `disk1: device is write locked.` SEVEN TIMES',
    'noise timeout': 'and so is the line `Timed out waiting 15000000000 ns for endpoint 0x78617273`, which boot 33 printed 15 s before its panic and which is NOT expected here (a falsifier).',
    'prediction': 'the call that panicked boot 33 returns the status 1 within seconds and there is no `Timed out waiting 15000000000 ns for endpoint 0x78617273` line',
    'falsifiers': 'FALSIFIERS: THE SAME PANIC (`REQUIRE fail: !booted @ AppleSEPUserClient::DispatchUserClientLynxGetCPSN`, with or without the nested panic: the xART service did not take)',
    'regression': 'a log that ends at the ACM line as boot 32\'s did (a regression of rung 11\'s answer)',
    'mmio': 'the page has no counter of the SEP model\'s traffic (`MON CNT MMIORD` and `MMIOWR` are the UART window\'s: they rose in boot 33 with the panic text)',
    'film whole run': 'FOR THIS RECORD, ASKED (not required): (1) film the WHOLE RUN WITHOUT STOPPING, from the Shell\'s countdown to 120 s after the report page: boot 33\'s panic came 74 s after the call, its screen\'s top lines were not read from the film',
    'film second camera': '(2) a panic SCROLLS, and its first lines name the cause: keep them with a SECOND CAMERA on the top-left quarter of the panel, held steady, or, with one camera, at 4 frames a second or more on the whole panel, in focus;',
    'film stills': '(3) the THREE STILLS of the panic text (top band, middle, bottom) and the SHARP PHOTOGRAPH of the report page above are asked above all if a panic is on the panel',
    'panic looks': 'WHAT A PANIC LOOKS LIKE (boots 24, 28 and 33 showed one each, OBSERVED once each).',
    'same panic': 'RUNG 12 THE SAME PANIC: the panel shows boot 33\'s panic again, `REQUIRE fail: !booted @ AppleSEPUserClient::DispatchUserClientLynxGetCPSN` or the line',
    'instrumentation': 'so the next record is an instrumentation record, with counters of the SEP window and of the virtual interrupts 343 and 346 in the monitor and the reporter (new digests, a review)',
    'sep panic': 'RUNG 12 SEP PANIC: the panel shows a kernel panic that names AppleSEPManager, AppleSEPXART, AppleSEPKeyStore, AppleSEPEndpoint or AppleSEPUserClient with a text that is not boot 33\'s',
    'early boot': 'RUNG 12 EARLY BOOT: no panic text, MON STOP WATCHDOG at the end of the 300 s box',
    'metal class': 'WINDOWSERVER\'S WAIT FOR A METAL DEVICE, about 30 s and then its abort and a respawn on demand (INFERRED from the A16), WHICH IS THE EXPECTED END STATE of a BaseSystem that has no Metal device',
    'later wait': 'RUNG 12 LATER WAIT: no panic text, MON STOP WATCHDOG at the end of the 300 s box',
    'later regression': 'is not this class but a regression of the `pnon` answer that rung 11 gave: say so.',
    'sep stop': 'A STOP IN THE SEP MODEL OR ITS DMA',
    'xart stop': 'THE xART SERVICE REFUSED A REQUEST (INFERRED from the sources): a request on the xART endpoint that is not in the service\'s list, or a buffer whose size is not 0X8000, ends the run as MON STOP UNNAMED with A=0X2D00000003',
    'wd1': 'boot 32 spanned its wrap at 178.96 s',
    'old failure': 'or mount-phase-1 WITH its ten rounds of `wait_for_node:266: APFS IOKit node lookup timed out` (the old failure',
}


class Pins(unittest.TestCase):
    def test_each_sentence_that_rung_12_says_again_or_adds_is_pinned_and_a_record_without_it_is_rejected(self):
        parts = sections(STATE['r12'])
        for name, pins in (('section0', PINS_0), ('section0a', PINS_0A), ('section0b', PINS_0B), ('section3c', PINS_3C), ('section5c', PINS_5C), ('section5d', PINS_5D)):
            with self.subTest(name):
                mutants_rejected(self, parts[name], pins)

    def test_the_carry_counts_the_progress_lines_of_the_real_guest_file_which_is_boot_33s(self):
        panel = dict(STATE['r12-panel'], rung12=dict(STATE['r12-panel']['rung12'], guest_bytes=1_933_128_512))
        text = flat(d12.carry_text(panel))
        for phrase in ('the file is the size of boot 33\'s, 1,933,128,512 bytes, so the runner reads and hashes 28 lines of each (MIB=64 to 1792, OF=1844) and the sweep has 231 operations of 8 MiB',
                       'nothing of the carry'):
            with self.subTest(phrase):
                self.assertIn(phrase, text)
        self.assertNotIn('bytes longer', text, 'the file is not longer than rung 11\'s')
        self.assertEqual((1_933_128_512 - r12b.RUNG11_GUEST_BYTES, -(-1_933_128_512 // (8 << 20)), -(-1_933_128_512 // (1 << 20))), (0, 231, 1844))

    def test_the_classes_of_section_5d_are_in_the_order_of_the_aim_and_each_is_once(self):
        f = flat(STATE['r12']).split(FIVE_D)[1]
        at = [f.index(f'RUNG 12 {name}: ') for name in CLASSES]
        self.assertEqual(at, sorted(at))
        for name in CLASSES:
            with self.subTest(name):
                self.assertEqual(f.count(f'RUNG 12 {name}: '), 1)
        self.assertEqual((f.count('RUNG 10 '), f.count('RUNG 11 ')), (0, 0), 'no class of rungs 10 and 11 is left')
        self.assertNotIn('THE SAME STALL', f, 'rung 11\'s class is gone: the same stall is a LATER WAIT that ends at the ACM line, said to be a regression')

    def test_the_two_panic_classes_come_before_the_generic_ones_and_the_carry_first(self):
        f = flat(STATE['r12']).split(FIVE_D)[1]
        order = [f.index(f'RUNG 12 {name}: ') for name in ('CARRY STOPPED', 'THE SAME PANIC', 'SEP PANIC', 'PANIC TEXT', 'NEW STOP', 'EARLY BOOT', 'LATER WAIT')]
        self.assertEqual(order, sorted(order))

    def test_every_class_says_what_the_film_has_to_give(self):
        f = flat(STATE['r12']).split(FIVE_D)[1]
        for name in ('THE SAME PANIC', 'SEP PANIC', 'EARLY BOOT', 'LATER WAIT', 'NEW USERSPACE STOP'):
            body = f.split(f'RUNG 12 {name}: ')[1].split(' RUNG 12 ')[0]
            with self.subTest(name):
                self.assertTrue('THE RESULT' in body, name)

    def test_the_expected_strings_are_the_exact_ones_of_the_reports(self):
        self.assertEqual(d12.ACM_LINE, 'Sucessfully notified ACM TRM about being BaseSystem booted in () mode.')
        self.assertEqual(d12.RECOVERY_LINE, 'Sucessfully notified ACM TRM about being in the RecoveryOS.')
        self.assertEqual(d12.ERROR_LINE, 'ACMTRMRecoveryEntered() returned error: N')
        self.assertEqual(d12.NOT_RECOVERY_LINE, 'Not booted into the RecoveryOS.')
        self.assertEqual(d12.PANIC_LINE, 'REQUIRE fail: !booted @ AppleSEPUserClient::DispatchUserClientLynxGetCPSN')
        self.assertEqual(d12.TIMEOUT_LINE, 'Timed out waiting 15000000000 ns for endpoint 0x78617273')
        self.assertEqual(int.from_bytes(b'xars', 'big'), 0x78617273, 'the endpoint tag of the timeout line is `xars`')


class Hygiene(unittest.TestCase):
    def test_nothing_is_called_verified_and_the_record_is_ascii_and_within_the_line_width(self):
        text = STATE['r12']
        self.assertNotIn('VERIFIED', text)
        self.assertNotIn('RESULT PENDING', text)
        self.assertTrue(text.isascii())
        f = flat(text)
        self.assertIn('0a. Where things stand (boots 20, 21, 23 to 28, 32 and 33; one unit, one boot each; OBSERVED unless INFERRED)', f)
        self.assertEqual(f.count(FIVE_D), 1)
        body = text.split('0. What approving')[1].split('1. What may run')[0].splitlines() + text.split(FIVE_D)[1].splitlines()
        self.assertTrue(all(len(line) <= 120 for line in body), 'the lines of sections 0 and 5d are within the width of the record')

    def test_the_keyed_blocks_are_labelled_and_have_the_rules_of_a_keyed_block(self):
        for block in (r12.RUNG10, r12.RUNG11):
            for paragraph in block['words']:
                with self.subTest(block['boot'], paragraph=paragraph[:40]):
                    self.assertTrue(paragraph.isascii())
                    self.assertTrue(any(label in paragraph for label in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT RUN')), paragraph[:60])
                    self.assertNotIn('VERIFIED', paragraph)
        self.assertEqual((r12.RUNG11['record'], r12.RUNG11['boot'], r12.RUNG11['verdict']), ('28d7822a...b8f30', 'boot 33', 'SEP PANIC'))
        self.assertEqual((r12.RUNG10['record'], r12.RUNG10['boot'], r12.RUNG10['verdict']), ('098da579...b098a', 'boot 32', 'SILENT WAIT'))
        with self.assertRaises(AssertionError):
            r12.keyed_lines(dict(r12.RUNG11, verdict='NOT A VERDICT'), 'Rung 11')
        with self.assertRaises(AssertionError):
            r12.keyed_lines(dict(r12.RUNG11, words=('no label here',)), 'Rung 11')

    def test_what_the_film_of_boot_33_did_not_give_is_said_to_be_unknown_and_nothing_of_it_is_claimed_beyond_the_reading(self):
        block = flat(' '.join(r12.RUNG11['words']))
        for unknown in ('NOT READ (UNKNOWN): the first line of the panic screen, the process that made the call, the exact first panic string',
                        'any `disk1: device is write locked.` line (the seven of boot 32 were not seen on the frames read, which are not all of them',
                        'whether the Surface restarted after the panic', 'BLURRY where said', 'so the unreadable digit would be 8: INFERRED'):
            with self.subTest(unknown=unknown):
                self.assertIn(unknown, block)
        for claim in ('the panic was in the process', 'the caller was', 'has not read the film', 'is not read by this text'):
            self.assertNotIn(claim, block)
        self.assertEqual(block.count('0x7?617273'), 1, 'the endpoint tag is given as read, with its unreadable digit')

    def test_the_stale_sentences_of_rung_11s_record_are_in_no_part_of_rung_12s(self):
        f = flat(STATE['r12'])
        for stale in ('this record is rung 11, the virtual SEP service', 'WHY RUNG 11.', '(2) A GUEST WITH THE VIRTUAL SEP SERVICE.', 'THIS RECORD GIVES THE GUEST THE A16 CHAIN\'S VIRTUAL SEP SERVICE AND CHANGES NOTHING ELSE',
                      'GUEST.DAT is 6,144,128 bytes longer', 'WHAT IS NEW beyond rung 10', 'the first run with a virtual SEP service', 'THE AIM. One question: does bs-early-tasks return',
                      'the words 1 to 4 of its configuration, 1, 346, 343 and 7', 'differs in SEVEN words', 'RUNG 11 CARRY STOPPED', 'RUNG 11 EARLY BOOT', 'RUNG 11 LATER WAIT', 'RUNG 11 NEW STOP', 'NOT PASSED for rung 11', 'as the records of rungs 9 and 10 asked', 'THE SAME STALL',
                      'a rise in MMIOWR is the SEP model\'s traffic', 'a rise says that the SEP model was used', 'STOOD STILL FOR THE REST OF THE BOX', 'is a decision that no run has tested',
                      'The stick after boot 32 has not been read back', '(boot 28: the model\'s seed plus 4 s)', 'which no run has reached: the boot tasks', 'the monitor\'s SEP code ran in no boot',
                      'for 74 s after the call, to a kernel panic (boot 33', 'is UNKNOWN too (the page has no SEP counter)', 'at about the time of boot 33\'s, 74 s after the MON CALL line', 'one for 74 s after the call'):
            with self.subTest(stale=stale):
                self.assertNotIn(stale, f)

    def test_no_sentence_of_the_record_is_glued_to_the_next_by_a_lost_space(self):
        import re
        glued = [m.group(0) for m in re.finditer(r'[a-z)`]\.[A-Z][a-z]+', STATE['r12'])]
        self.assertEqual(glued, ['s.Video'], 'a patched() guide word lost its leading space (step 2 "frame.That", step 6 "ours.For"); boot_args.Video is a name')

    def test_the_older_records_say_nothing_of_rung_12(self):
        for key in ('r11', 'r10', 'r9', 'r8', 'r7'):
            with self.subTest(key):
                self.assertNotIn('rung 12', STATE[key].lower())
                self.assertNotIn('quiet-rtc-acm-sep-xars', STATE[key])

    def test_the_cap_and_the_room_of_the_record_are_the_ones_of_k17(self):
        self.assertEqual(M12.M10.bb.AUTHORISATION_CAP, 13 << 14)
        size = len(STATE['r12'].encode())
        self.assertLessEqual(size, M12.M5.HELD_LIMIT)
        self.assertGreater(M12.M5.HELD_LIMIT - size, 1024, 'the record is under the held limit with a margin: the real guest\'s numbers have the same width as the stand-in\'s')


if __name__ == '__main__':
    unittest.main()
