#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The words of rung 11 of the monitor entry run (tools/sp11_stick_bundle_panel_rung11.py and ..._rung11d.py; docs/SP11-VIRTUAL-SEP.md section 5): a phrase pin and a deletion mutant for each
sentence that rung 11 says again or adds to rung 10's record (v2, 098da579...) in sections 0, 0a, 3c and 5d: the keyed block of boot 32 (the carry, the guest, the still log, the page, why it stood still), the virtual SEP
service (what the model, the preload and the interrupt are, what the builder checked, what it cannot show), the carry as boot 32 measured it, the expected lines with their exact strings, the known noise, the falsifiers and
the classes of 5d, which are in the order that the aim gives, exclusive, and leave no film without one; the stale sentences of rung 10's record (its pending questions about the ISC, its "no run has reached", its
UNTESTED box of 300 s) are in no part of rung 11's, and the older records say nothing of rung 11. The mechanism (the form, the refusals, the comparison with rung 10's own guest, the pair, the cross uses) is
tools/test-sp11-stick-monitor-rung11.py, whose fixtures run here.

    python3 tools/test-sp11-stick-monitor-rung11-words.py

The record is built here by the stand-in loader with the numbers of the real guest (348 chunks, 299 of them the RAM disk, a preload of 6,144,000 bytes); what the text says of the carry is OBSERVED in boot 32 (one unit,
one boot) or INFERRED from boot 32's numbers, and no boot of this form has run. Nothing here runs the unit: Hardware NOT RUN."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung11_mechanism', TOOLS / 'test-sp11-stick-monitor-rung11.py')
M11 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M11)
STATE = M11.STATE
import sp11_stick_bundle_panel_rung11 as r11  # noqa: E402
import sp11_stick_bundle_panel_rung11d as d11  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402

FIVE_D = '5d. Rung 11: the aim'
HEAD3C = '3c. The panel as the kernel\'s console with the CPU-start stores acknowledged, let_panic, a wait of 360 s'
CLASSES = ('CARRY STOPPED', 'SEP PANIC', 'NEW USERSPACE STOP', 'PANIC TEXT', 'NOT A RESULT', 'NOT PASSED, (a)', 'WD1', 'NEW STOP', 'THE SAME STALL', 'EARLY BOOT', 'LATER WAIT', 'NOT PASSED, (b)')


def setUpModule():
    M11.setUpModule()


def tearDownModule():
    M11.tearDownModule()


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
                section3c=HEAD3C + f.split(HEAD3C)[1].split('4. Time box')[0], section5d=f.split(FIVE_D)[1])


PINS_0 = {
    'box': "(1) D5''': A TIME BOX OF 300 s, as the records of rungs 9 and 10 asked.",
    'boot 32 spanned': 'Boot 32 spanned a box of 300 s once (TICKS 300.65 s at the watchdog stop)',
    'virtual sep': '(2) A GUEST WITH THE VIRTUAL SEP SERVICE.',
    'one change': 'with ONE change, in GUEST.DAT and as data:',
    'words 1 to 4': '(the words 1 to 4 of its configuration, 1, 346, 343 and 7)',
    'preload': 'is a preload in the guest\'s RAM at 0X88ED00000',
    'longer': 'GUEST.DAT is 6,144,128 bytes longer (348 chunks for 347).',
    'pair': '(3) THE ROOT-CARRY PAIR AND THE BIG-FILE RUNNER, which ran in boots 28 and 32',
    'monitor does not change': 'THE MONITOR DOES NOT CHANGE, BUT THE PART OF IT THAT THIS GUEST TURNS ON HAS NEVER RUN ON THE SURFACE',
    'reach': '(4) WHAT THE GUEST CAN REACH is rung 10\'s plus the SEP model',
    'window': 'the SEP ASC mailbox window at 0X282600000 (0X9000 bytes)',
    'why': 'THIS RECORD GIVES THE GUEST THE A16 CHAIN\'S VIRTUAL SEP SERVICE AND CHANGES NOTHING ELSE',
    'rung 10s': 'THE MONITOR, THE REPORTER, THE RUNNER, THE CLOCK, THE ISC, THE COMMAND LINE, THE PAIR AND THE BOX ARE RUNG 10\'S.',
}
PINS_0A = {
    'verdict': 'Rung 10 (record 098da579...b098a, boot 32; one unit, one boot; the operator\'s film, read by the coordinator): RUNG 10 SILENT WAIT.',
    'mounted': 'THE STOCK KERNEL MOUNTED THE ROOT AND THE ISC, LAUNCHD PASSED mount-phase-1 AND RAN ITS BOOT TASKS TO rc.cdrom, AND THE LOG THEN STOOD STILL TO THE END OF THE FILM (OBSERVED once). The film is one camera\'s, 301 s long, and ends 190 s into the call: the report page and the last 111 s of the box are NOT on it (UNKNOWN)',
    'stick read back': 'was read back on the host too: all 18 staged files intact, the only new file the Shell\'s marker (OBSERVED once).',
    'autorun': 'The AUTORUN line `AUTORUN M1RUN-ACKPANIC-M-RUNG10` at 2 s',
    'xart': 'Snapintosh-xART, Snapintosh-Preboot and Snapintosh-Hardware of the ISC (`mount-complete` each)',
    'skipping sep': '`(data-protection) Doing boot task` at 00:00:06.41 and `Skipping SEP firmware load`',
    'acm line': '`Sucessfully notified ACM TRM about being BaseSystem booted in () mode.` (by 131 s; the spelling is Apple\'s)',
    'seven': 'THEN, FROM 171.0 s, THE LINE `disk1: device is write locked.` CAME SEVEN TIMES, the seventh by 173.0 s',
    'nothing else': 'NOTHING ELSE CAME to the end of the film at 301 s',
    'neither': 'Neither `Sucessfully notified ACM TRM about being in the RecoveryOS.` nor `Not booted into the RecoveryOS.`',
    'page': '`MON RET=0X0 STATUS=0X0 ENTERED=1 TICKS=5772490110` (300.65 s at 19.2 MHz)',
    'watchdog': '`MON STOP WATCHDOG PC=0XFFFFFE000B8716A8 A=0X56000080 B=0X103C83F50 C=0XFFFFFE000BA87EA0`',
    'counts': '`MON COUNTS EVENTS=512 TRAPS=2947239 ABORTS=0 STEPS=97977 CALLS=155315 DROPPED=3889633`',
    'ack': '`MON ACK COUNT=15`',
    'why': 'WHY IT STOOD STILL (INFERRED; read on the host in the disassembly of the BaseSystem and of the kernelcache, a file and not a run).',
    'getsependpoint': 'every command path calls BootPolicy::getSEPEndpoint, which, while it has no endpoint, builds a name match for `sep-endpoint,pnon` and waits for it with waitForMatchingService and a timeout of -1',
    'settles': 'WHAT IT SETTLES (OBSERVED once, one unit, one boot): the ISC took (mount-phase-1 passed, the three volumes mounted)',
    'older blocks': 'Rungs 4 to 7 (boots 24 to 27; records 67d814f6...42fa, 64d87443...97f6, d9d79c87...5cda and e42f451d...3b01)',
    'rung 9': 'Rung 9 (record dd2f39f4...b6b, boot 28; the operator\'s two films): the carry of the 1.93 GB file worked',
}
PINS_3C = {
    'differences': 'THREE properties and in no other, which the builder proves by parsing the tree and putting them back:',
    'seven words': 'differs in SEVEN words, and no other:',
    'preload chunk': 'ONE chunk is new: the preload, kind OTHER, 6,144,000 bytes at 0X88ED00000',
    'model': 'This guest has the same model with its transport on and the flags 7 (rom status 1, service bootstrap 2, `pnon` 4; no xART service, no refusal service and no SKS, the flags 8, 16 and 32)',
    'pnon reply': 'to the BootPolicy command 0x3e a 36-byte answer that gives the OS type 2, "ordinary recoveryOS", and to any other command a 32-byte "not supported" (0xff)',
    'interrupt': 'the model\'s lines go to the virtual AIC (events 343 and 346 of 1,280) and reach the guest as a virtual IRQ (HCR_EL2.VI)',
    'cannot': 'WHAT THE SEP SERVICE CANNOT SHOW (UNKNOWN unless a film says):',
    'aligned': 'the RAM disk at 0X88F2DC000, 16 KiB aligned and no longer 1 MiB aligned',
    'capture': 'the host replay of the library\'s own query, tools/replay-bootpolicy-os-type.py, was not run: its capture is absent',
    'label': 'PIN label M1RUN-ACKPANIC-P-RUNG11',
    'map': 'a map of RAM at that size ran in boots 28 and 32 (OBSERVED once each).',
}
PINS_5D = {
    'new': 'WHAT IS NEW beyond rung 10 (record 098da579...b098a, boot 32: section 0a).',
    'exposure': 'THE NEW EXPOSURE (INFERRED from the sources, read on the host; nothing of it has run on the unit).',
    'aim': 'THE AIM. One question: does bs-early-tasks return, and launchd go on with its boot tasks, when the guest has a `sep-endpoint,pnon` service, and where is the next stop?',
    'gives the wait': 'THIS RECORD GIVES THE WAIT WHAT IT WAITS FOR and changes nothing else',
    'recovery': 'the task takes the recovery branch: `Sucessfully notified ACM TRM about being in the RecoveryOS.` or, if the ACM call fails, `ACMTRMRecoveryEntered() returned error: N`',
    'not recovery': '`Not booted into the RecoveryOS.` is NOT expected',
    'tasks': '`(init-with-data-volume) Doing boot task`, `(fips) Doing boot task`, "About to call the FIPS_POST function ..." and "Returned from calling the FIPS_POST ..."',
    'early': 'cache-start, init_featureflags, auearlyboot and aidearlyboot, the Skipping column and `Early boot complete. Continuing system boot.`',
    'carry read': '`PAYLOAD READ INDEX=2 MIB=64 OF=1838` at 8 s',
    'carry ticks': '`TICKS HZ=19200000 PLACED=40363 COPIED=505154854 HASHED=760266499` (26.3 s from the wrapper\'s entry to the end of the copy',
    'carry 109': 'So the carry took about 109 s from the AUTORUN line to the MON CALL line and about 103 s from the first READ line',
    'carry bytes': 'the file is 6,144,128 bytes longer (0.3 %)',
    'carry same': 'THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOT 32\'S TOOK, within a few seconds',
    'film one camera': 'with ONE camera that stays framed on the panel and in one orientation from the first frame to the last',
    'film minutes': 'after the SNAPREP page (about 9 minutes)',
    'noise': 'KNOWN NOISE (OBSERVED once in boot 32, expected again and not a failure): `disk1: device is write locked.` SEVEN TIMES, one line at a time from 171.0 s to 173.0 s of boot 32\'s film, that is about 60 to 62 s after the MON CALL line (111 s)',
    'noise usb': 'the three USB lines (`failed to find AppleTypeCPhy for atc-phy-parent`, `failed to find phyService`, `failed to find AppleUSBHostPort for usb-port`',
    'noise sep': 'NEW LINES ABOUT THE SEP in the kernel\'s log before launchd (AppleSEPManager and its clients) are possible and their text is UNKNOWN',
    'prediction': 'AppleSEPManager finds the preload and the model\'s ROM answers, the endpoint `sep-endpoint,pnon` is published',
    'falsifiers': 'FALSIFIERS: THE SAME STALL (the ACM line and nothing more to the end of the box',
    'sep window': 'a refusal of the SEP model (A= or B= in 0X282600000..0X282609000, or in the SEP register pages that have no model, 0X282609000..0X282688000 and 0X282050000..0X2820B0000)',
    'mmio': 'the page has no counter of the SEP model\'s traffic (`MON CNT MMIORD` and `MMIOWR` are the UART window\'s: boot 32\'s 17414 and 10)',
    'bs-early-tasks error line': '`bootpolicy_get_current_os_type() returned an error.` (the model\'s reply is not what libbootpolicy takes',
    'sep dma refusal not on the page': 'a refused SEP DART admission ends so too, its event (code 0X5345500000000000 plus a number) being in the monitor\'s log of 512 events and not on the page',
    'sep panic': 'RUNG 11 SEP PANIC: the panel shows a kernel panic that names AppleSEPManager, AppleSEPKeyStore, AppleSEPEndpoint',
    'same stall': 'RUNG 11 THE SAME STALL: no panic text, MON STOP WATCHDOG at the end of the 300 s box, and the log ends as boot 32\'s did',
    'early boot': 'RUNG 11 EARLY BOOT: no panic text, MON STOP WATCHDOG at the end of the 300 s box',
    'later wait': 'RUNG 11 LATER WAIT: no panic text, MON STOP WATCHDOG at the end of the 300 s box',
    'sep stop': 'A STOP IN THE SEP MODEL OR ITS DMA',
    'wd1': 'boot 32 spanned its wrap at 178.96 s',
    'old failure': 'or mount-phase-1 WITH its ten rounds of `wait_for_node:266: APFS IOKit node lookup timed out` (the old failure',
}


class Pins(unittest.TestCase):
    def test_each_sentence_that_rung_11_says_again_or_adds_is_pinned_and_a_record_without_it_is_rejected(self):
        parts = sections(STATE['r11'])
        for name, pins in (('section0', PINS_0), ('section0a', PINS_0A), ('section3c', PINS_3C), ('section5d', PINS_5D)):
            with self.subTest(name):
                mutants_rejected(self, parts[name], pins)

    def test_the_carry_counts_the_progress_lines_of_the_real_guest_file(self):
        panel = dict(STATE['r11-panel'], rung11=dict(STATE['r11-panel']['rung11'], guest_bytes=1_933_128_512))
        text = flat(d11.carry_text(panel))
        for phrase in ('28 lines of each (MIB=64 to 1792, OF=1844)', 'the sweep has 231 operations of 8 MiB (rung 10\'s: 230)', 'places 6,144,000 bytes more (0.2 %)'):
            with self.subTest(phrase):
                self.assertIn(phrase, text)
        self.assertEqual((1_933_128_512 - r11b.RUNG10_GUEST_BYTES, -(-1_933_128_512 // (8 << 20)), -(-1_933_128_512 // (1 << 20))), (6_144_128, 231, 1844))

    def test_the_classes_of_section_5d_are_in_the_order_of_the_aim_and_each_is_once(self):
        f = flat(STATE['r11']).split(FIVE_D)[1]
        at = [f.index(f'RUNG 11 {name}: ') for name in CLASSES]
        self.assertEqual(at, sorted(at))
        for name in CLASSES:
            with self.subTest(name):
                self.assertEqual(f.count(f'RUNG 11 {name}: '), 1)
        self.assertEqual(f.count('RUNG 10 '), 0, 'no class of rung 10 is left')

    def test_the_sep_classes_come_before_the_generic_stops_and_the_carry_first(self):
        f = flat(STATE['r11']).split(FIVE_D)[1]
        order = [f.index(f'RUNG 11 {name}: ') for name in ('CARRY STOPPED', 'SEP PANIC', 'PANIC TEXT', 'NEW STOP', 'THE SAME STALL', 'EARLY BOOT')]
        self.assertEqual(order, sorted(order))

    def test_every_class_says_what_the_film_has_to_give(self):
        f = flat(STATE['r11']).split(FIVE_D)[1]
        for name in ('SEP PANIC', 'THE SAME STALL', 'EARLY BOOT', 'LATER WAIT', 'NEW USERSPACE STOP'):
            body = f.split(f'RUNG 11 {name}: ')[1].split(' RUNG 11 ')[0]
            with self.subTest(name):
                self.assertTrue('THE RESULT' in body, name)

    def test_the_expected_strings_are_the_exact_ones_of_the_reports(self):
        self.assertEqual(d11.ACM_LINE, 'Sucessfully notified ACM TRM about being BaseSystem booted in () mode.')
        self.assertEqual(d11.RECOVERY_LINE, 'Sucessfully notified ACM TRM about being in the RecoveryOS.')
        self.assertEqual(d11.ERROR_LINE, 'ACMTRMRecoveryEntered() returned error: N')
        self.assertEqual(d11.NOT_RECOVERY_LINE, 'Not booted into the RecoveryOS.')


class Hygiene(unittest.TestCase):
    def test_nothing_is_called_verified_and_the_record_is_ascii_and_within_the_line_width(self):
        text = STATE['r11']
        self.assertNotIn('VERIFIED', text)
        self.assertNotIn('RESULT PENDING', text)
        self.assertTrue(text.isascii())
        f = flat(text)
        self.assertIn('0a. Where things stand (boots 20, 21, 23 to 28 and 32; one unit, one boot each; OBSERVED unless INFERRED)', f)
        self.assertEqual(f.count(FIVE_D), 1)
        body = text.split('0. What approving')[1].split('1. What may run')[0].splitlines() + text.split(FIVE_D)[1].splitlines()
        self.assertTrue(all(len(line) <= 120 for line in body), 'the lines of sections 0 and 5d are within the width of the record')

    def test_every_paragraph_of_the_keyed_block_of_boot_32_is_labelled_and_the_block_has_the_rules_of_a_keyed_block(self):
        for paragraph in r11.RUNG10['words']:
            self.assertTrue(paragraph.isascii())
            self.assertTrue(any(label in paragraph for label in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT RUN')), paragraph[:60])
            self.assertNotIn('VERIFIED', paragraph)
        self.assertEqual((r11.RUNG10['record'], r11.RUNG10['boot'], r11.RUNG10['verdict']), ('098da579...b098a', 'boot 32', 'SILENT WAIT'))
        with self.assertRaises(AssertionError):
            r11.keyed_lines(dict(r11.RUNG10, verdict='NOT A VERDICT'), 'Rung 10')
        with self.assertRaises(AssertionError):
            r11.keyed_lines(dict(r11.RUNG10, words=('no label here',)), 'Rung 10')

    def test_the_stale_sentences_of_rung_10s_record_are_in_no_part_of_rung_11s(self):
        f = flat(STATE['r11'])
        for stale in ('this record is rung 10, the ISC', 'NOT PASSED for rung 10', 'WHY RUNG 10.', 'THIS RECORD GIVES THE RAM DISK AN ISC AND CHANGES NOTHING ELSE', 'THE ISC DID NOT TAKE: the panel shows', 'a run of 300 s is UNTESTED',
                      'a run of 300 s has never been spanned', 'the monitor\'s map of RAM at that size has never run', 'which no run has reached: the ISC\'s volumes', 'D5\'\'\': A TIME BOX OF 300 s, as the record of rung 9 asked',
                      'the longest run of the guest so far was boot 27\'s 120.185 s', 'STOOD STILL FOR THE REST OF THE BOX', 'a rise in MMIOWR is the SEP model\'s traffic', 'a rise says that the SEP model was used',
                      'and boot 32\'s was MON STOP WATCHDOG at the end of its box', 'is a decision that no run has tested', 'The stick after boot 32 has not been read back'):
            with self.subTest(stale=stale):
                self.assertNotIn(stale, f)

    def test_the_older_records_say_nothing_of_rung_11(self):
        for key in ('r10', 'r9', 'r8', 'r7'):
            with self.subTest(key):
                self.assertNotIn('rung 11', STATE[key].lower())
                self.assertNotIn('quiet-rtc-acm-sep', STATE[key])

    def test_the_cap_and_the_room_of_the_record_are_the_ones_of_k17(self):
        self.assertEqual(M11.M10.bb.AUTHORISATION_CAP, 13 << 14)
        size = len(STATE['r11'].encode())
        self.assertLessEqual(size, M11.M5.HELD_LIMIT)
        self.assertGreater(M11.M5.HELD_LIMIT - size, 1024, 'the record is under the held limit with a margin: the real guest\'s numbers have the same width as the stand-in\'s')


if __name__ == '__main__':
    unittest.main()
