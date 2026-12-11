#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The words of rung 18 of the monitor entry run (tools/sp11_stick_bundle_panel_rung18.py and ..._rung18d.py; docs/SP11-HELLO-KEXT.md): a phrase pin and a deletion mutant for each sentence that rung 18 says again or
adds to rung 14's record (v2, 1f2624e4...) in sections 0, 0b, 3c, 5c and 5d: the one change (a kmutil-linked AuxKC with the SnapHello kext in the guest, which the builder takes out again to find rung 14's guest), the
new exposure (code that is not Apple's, run by the guest kernel, and what is UNKNOWN of it), what the kext is and does, the aim and the steps that the kernel takes, where the record expects the lines (about 51 s after
the MON CALL line, boot 37's request for a collection), the window of the film (the MON CALL line to 70 s after it), the outcomes of THE KEXT (KEXT STARTED, STOPPED IN THE KEXT, KEXT REFUSED, COLLECTION REJECTED,
ADMITTED NOT STARTED, NOT TAKEN, NO REQUEST, NOT READ) and the classes of THE RUN (rung 14's, relabelled), a threshold for every falsifier, no promise about the write-locked lines, and that the stale sentences of rung
14's record (its one-word change, its own classes) are in no part of rung 18's; the older records say nothing of a collection. The mechanism (the form, the option, the comparison with rung 14's own guest, the cross
uses) is tools/test-sp11-stick-monitor-rung18.py, whose fixtures run here.

    python3 tools/test-sp11-stick-monitor-rung18-words.py

The record is built here by the stand-in loader and a stand-in collection; what it says of boots 34 to 37 is the coordinator's reading of the films and photographs (OBSERVED once) or INFERRED, and no boot of this
form has run. Nothing here runs the unit: Hardware NOT RUN."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung18_mechanism', TOOLS / 'test-sp11-stick-monitor-rung18.py')
M18 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M18)
STATE = M18.STATE

FIVE_D = '5d. Rung 18: the aim, what is new, the kext'
HEAD3C = '3c. The panel as the kernel\'s console with the CPU-start stores acknowledged, let_panic, a wait of 360 s'
RUN_CLASSES = ('RUNG 18 RUN CARRY STOPPED', 'RUNG 18 RUN (ii) PANIC OR OTHER STOP', 'RUNG 18 RUN (iii) RESTART WITH NO PAGE', 'RUNG 18 RUN (iv) PAGE, THEN RESTART', 'RUNG 18 RUN (i) PAGE, NO RESTART',
               'RUNG 18 RUN (v) ANYTHING ELSE')
KEXT_OUTCOMES = ('KEXT STARTED:', 'STOPPED IN THE KEXT:', 'KEXT REFUSED:', 'COLLECTION REJECTED:', 'ADMITTED, NOT STARTED:', 'NOT TAKEN:', 'NO REQUEST:', 'NOT READ:')


def setUpModule():
    M18.setUpModule()


def tearDownModule():
    M18.tearDownModule()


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


def numbers():
    """The stand-in record's own numbers: rung 14's size and chunk count are the stand-in's (tools/test-sp11-stick-monitor-rung18.py STAND_IN_RUNG14), the guest is the filler's."""
    p = STATE['r18-panel']['rung18']
    n14, c14 = M18.STAND_IN_RUNG14['RUNG14_GUEST_BYTES'], M18.STAND_IN_RUNG14['RUNG14_CHUNK_COUNT']
    count = p['diff']['count'][1]
    return dict(gb=p['guest_bytes'], added=p['guest_bytes'] - n14, n14=n14, c14=c14, count=count, extra=count - c14)


def formatted(pins):
    return {name: phrase.format(**numbers()) for name, phrase in pins.items()}


def sections(text):
    f = flat(text)
    return dict(section0=f.split('0. What approving this text decides (read this first)')[1].split('0a. Where things stand')[0],
                section0b=f.split('0b. The hazards')[1].split('1. What may run')[0],
                section3c=HEAD3C + f.split(HEAD3C)[1].split('4. Time box')[0],
                section5a=f.split('5a. What M1 is, and when it has passed or failed')[1].split('5b. The page')[0],
                section5c=f.split('5c. The operator\'s actions')[1].split(FIVE_D)[0], section5d=FIVE_D + f.split(FIVE_D)[1])


PINS_0 = {
    'box': "(1) D5''': A TIME BOX OF 110 s, the box of rung 14 (boot 36: the monitor ended the run at its box and the unit stayed up, OBSERVED once; section 0a)",
    'page due': 'so the page is expected about 111 s after the MON CALL line (INFERRED: the TICKS of boots 27, 32, 33, 35 and 36 exceeded their boxes by 0.185 s, 0.65 s, 0.65 s, 0.65 s and 0.65 s), IF THE SURFACE DOES NOT RESTART FIRST',
    'guest': "(2) A GUEST THAT IS RUNG 14'S WITH ONE KERNEL COLLECTION ADDED.",
    'builder finds': "The builder finds exactly that against rung 14's own file",
    'refuses': 'and refuses any other difference (PANEL_MISMATCH).',
    'exposure': "(3) THE GUEST KERNEL MAY RUN CODE THAT IS NOT APPLE'S, AND THAT IS THE ONE NEW EXPOSURE.",
    'what the kext does': 'its start() logs the one line `SNAPHELLO: start OK <build>` and calls registerService; it has no register access, no device and no thread',
    'monitor unchanged': 'Nothing in the monitor changes: the pair is the root-carry pair that ran in boots 28 and 32 to 36, and the monitor only counts the collection',
    'unknown': 'that the stage-2 retype of its text under this monitor works are UNKNOWN: this boot is where they are tried.',
    'reach': "(4) WHAT THE GUEST CAN REACH is rung 12's: a guest RAM of 6,144 MiB at 0X880000000 with the preload, the RAM disk and now the collection inside it",
    'why': 'WHY RUNG 18.',
    'one thing': 'THIS RECORD CHANGES NOTHING BUT THAT: it gives the guest a one-kext collection, SnapHello, whose start() logs one line, and asks whether the line appears.',
    'blockers': "and named what it could not rule out: the MAC policy that vets a kext at load (AMFI's hook was not located), the stage-2 retype of the collection's text under this monitor, and the daemon marking the bundle not loadable",
    'same': "THE BOX, THE MONITOR, THE REPORTER, THE RUNNER, THE PROFILE, THE ISC, THE COMMAND LINE AND THE GUEST BUT FOR THE COLLECTION ARE RUNG 14'S.",
    'one boot': 'Approving this text covers ONE boot of this stick.',
}
PINS_0B = {
    'kext hazard': 'THE GUEST KERNEL MAY RUN A KEXT THAT NOTHING HAS RUN BEFORE (the collection of section 0)',
    'where it goes': "a fault in it that reaches the guest's own handler is a kernel panic with the kext's name in its backtrace (a load success: section 5d)",
    'monitor stop': 'one that reaches the monitor first is its own stop (MON STOP S2_FAULT or UNDEF, with the PC, ESR and FAR on the page)',
    'untried': 'what its load does to the guest is UNTRIED here (UNKNOWN), and this boot is where it is tried.',
    'boot 36': 'boots 21, 24, 25, 26, 27, 28, 32, 33, 34, 35 and 36',
    'carry': "this record's file is larger than boot 36's by the collection (1,933,128,512 bytes in rung 14's)",
}
PINS_5A = {'no result': '(a result of rung 18 all the same: the run, section 5d, class (iii))'}
PINS_3C = {
    'in short': "In short. This record is rung 18: rung 14's record (boot 36: section 0a) with ONE kernel collection added to the guest, the AuxKC of the SnapHello kext",
    'run before': 'Rung 14 is the run before this one:',
    'intro': "This record is rung 18: its guest is rung 14's with a kernel collection added, its pair and its runner are rung 14's, and its box is 110 s (section 0).",
    'pair': "SNAPMON.BIN and SNAPREP.BIN are rung 14's (SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN 562b9b6e..., which ran in boots 28 and 32 to 36)",
    'label': "(rung 14's label, M1RUN-ACKPANIC-Z-RUNG14, rung 13's, M1RUN-ACKPANIC-Z-RUNG13, and rung 12's,",
    'other differences': "From rung 14's guest (GUEST.DAT {n14:,} bytes, {c14} chunks, the one that rung 14's record builds and that boot 36 ran) this one has the collection's 1 chunk(s) more ({count} chunks)",
    'takes out': "The builder takes the collection's chunks out, moves the 299 chunks of the payload area back down by 16 MiB, puts the changed words of the boot handoff, PARAMS, the device tree and the page tables back",
    'leaves': 'the page tables must hold exactly the 11 leaf descriptors of its pages',
    'table': "holds the restored table of {c14} rows to the SHA-256 of rung 14's (8522b4eb...) and the restored file to rung 14's size",
    'params': "The PARAMS chunk of this record differs from rung 14's in six words, all of the collection",
    'auxkc': 'THE AUXKC (EXPERIMENTAL; probes/xnuboot.py aux_collection_linked, probes/auxkc.py, tools/sp11_stick_bundle_auxkc.py).',
    'operator links': 'that the operator links on the Mac with sudo (kmutil drops kexts that are not root-owned)',
    'reaches': 'HOW IT REACHES THE KERNEL (VERIFIED by a host build for the loader\'s side; the kernel\'s side INFERRED from its code)',
    'not known': 'WHAT IS NOT KNOWN (UNKNOWN until the film): whether the kernel admits the collection, whether its MAC policy (AMFI) accepts a third-party kext in this boot',
    'tells apart': "TELLS IT APART FROM RUNG 14'S (INFERRED until it runs): PIN label M1RUN-ACKPANIC-Z-RUNG18 (rung 14's: M1RUN-ACKPANIC-Z-RUNG14)",
    'chunks': "the SNAPMON STAGE=PIN_OK line shows CHUNKS={count} (rung 14's: {c14})",
    'class': 'class (iii) of the run of rung 18 (section 5d)',
    'prediction': 'none of it has been seen with an AuxKC)',
}
PINS_5C = {
    'step 4 size': "(rung 14's: {n14} bytes, {added:,} fewer, without the collection;",
    'step 4 chunks': "(rung 14's record gave LABEL=M1RUN-ACKPANIC-Z-RUNG14 CHUNKS={c14}, and the collection adds {extra};",
    'film window': "THE WINDOW THAT DECIDES THIS RECORD is the MON CALL line to 70 s after it (section 5d, THE FILM): keep the kernel's text in frame, sharp and steady, for all of it.",
    'restart': 'A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 18 (the run: section 5d, class (iii))',
    'rung': "this record is rung 18, rung 14's guest with the SnapHello AuxKC, and no approval covers another's boot",
}
PINS_5D = {
    'heading': '5d. Rung 18: the aim, what is new, the kext, the carry, what to film, what counts as a result (the box of 110 s, the SnapHello AuxKC, after boot 36\'s stop and boot 37\'s request for an AuxKC; wait of 360 s)',
    'new': 'GUEST.DAT has ONE kernel collection more:',
    'builder finds': "THE BUILDER FINDS EXACTLY THIS AGAINST RUNG 14'S OWN FILE and refuses anything else (PANEL_MISMATCH)",
    'handoff words': 'writes three words into the boot handoff (+0X2D8 the base, +0X2E0 the Mach header, +0X2E8 the end) that the kernel reads in arm_vm_init: with the words zero it skips the collection, as in every earlier boot.',
    'four chunks': 'and four chunks that differ in a few words',
    'execute never': "the page that holds its text without the execute-never bit",
    'else': "EVERYTHING ELSE IS RUNG 14'S, byte for byte:",
    'size': "The file is {gb:,} bytes ({added:,} more than rung 14's: the collection and one table row for each of its chunks) in {count} chunks",
    'kext': 'THE KEXT. SnapHello (org.snapintosh.driver.SnapHello; source drivers/snap-hello/hello.cpp and Info.plist in this repository',
    'personality': 'IOProviderClass IOResources, IOResourceMatch IOKit, IOMatchCategory SnapHello, OSBundleRequired Root',
    'iolog': 'that IOLog reaches it for a third-party kext is not shown (UNKNOWN), which is why the line is printed both ways.',
    'new exposure': "THE ONE NEW EXPOSURE IS THE KEXT'S CODE:",
    'retype': 'That the SPTM model of the monitor grants execute to its pages, and that a stage-2 fault is not raised for them, are UNKNOWN',
    'aim': 'THE AIM. ONE question that one film answers: DOES THE LINE `SNAPHELLO: start OK` APPEAR',
    'boot 37': "Boot 37 (the operator's film of rung 17's record, the same guest under another monitor) showed the kernel's request for a kernel collection at about T0 + 51 s",
    'steps': 'THE STEPS THE KERNEL TAKES (INFERRED from the 26A428 kernelcache and the public xnu source',
    'seven': '(7) start() runs.',
    'each step': 'EACH STEP CAN FAIL, AND THE FIRST LINE THAT IS MISSING NAMES IT (THE RESULTS).',
    'cannot show': 'WHAT IT CANNOT SHOW (UNKNOWN): that a kext that touches a device would work (this one touches none); anything about the GPU',
    'carry': 'WHAT BOOTS 32 TO 35 SHOWED OF IT (OBSERVED once each; their blocks are in the records of rungs 10 to 14 and are not repeated here: the record\'s size cap)',
    'carry size': "the file is {added:,} bytes larger than boot 36's (the collection), {gb:,} bytes",
    'expect': 'THIS RECORD EXPECTS (INFERRED; none of it has been seen with a collection) the same lines at about the same time',
    'expect lines': '`SNAPHELLO: start OK <build>` and the same line tagged `(printf)` within a second of the catalog\'s delivery',
    'falsifier 1': '(1) NO `Loading FileSet KC(s)` LINE BY T0 + 70 s on a film that shows the kernel\'s text from T0 to T0 + 70 s (boot 37 had it at 51 s)',
    'falsifier 2': '(2) `hello, launchd` NOT ON THE PANEL BY T0 + 15 s, or `Early boot complete.` NOT BY T0 + 40 s',
    'falsifier 3': '(3) A WATCHDOG PAGE EARLIER THAN T0 + 105 s, or with TICKS above 2,970,000,000',
    'falsifier 4': '(4) THE CARRY LONGER THAN 135 s from the film\'s start to T0',
    'no promise': "NO LINE OF THIS RECORD IS A PROMISE: boot 35's `BootPolicy: assert: success` and `disk1: device is write locked.` lines were seen by text recognition only and are not asked for.",
    'window': "with ONE window that decides this record: FROM THE MON CALL LINE TO T0 + 70 s",
    'frame rate': 'film at 60 frames a second if the camera can, 30 at least',
    'not read': 'is NOT READ (THE RESULTS).',
    'decides': 'TWO THINGS ARE READ FROM EVERY FILM, and the second is as rung 14\'s: (1) THE KEXT, from the window of T0 to T0 + 70 s',
    'panic': 'a panic text that names SnapHello in its backtrace is STOPPED IN THE KEXT (the kext\'s outcomes, below): the kext loaded and ran.',
    'results': 'THE AIM OF THIS RUNG IS ONE ANSWER, THE KEXT\'S OUTCOME, from the window of T0 to T0 + 70 s',
    'order': 'read the window of T0 to T0 + 70 s in this order; the first outcome that fits is the film\'s',
    'started': 'KEXT STARTED: the line `SNAPHELLO: start OK <build>` (with or without `(printf)`) is on the panel.',
    'both forms': 'If both forms are on the panel, IOLog reaches it; if only the `(printf)` form is, it does not (UNKNOWN until read).',
    'stopped': 'STOPPED IN THE KEXT: a kernel panic whose backtrace names SnapHello, or MON STOP S2_FAULT or UNDEF with a PC inside the collection\'s virtual range',
    'refused': 'KEXT REFUSED: before or instead of the kext\'s line the panel shows a refusal that names the bundle: `KextLog: AuxKC bundle org.snapintosh.driver.SnapHello marked as NOT loadable`',
    'mac policy': '`Failed to load kext org.snapintosh.driver.SnapHello (MAC policy error 0x...)`',
    'rejected': 'COLLECTION REJECTED: the kernel\'s own errors about the collection, `An Aux KC has already been registered`, `The Aux KC has no UUID`',
    'admitted': 'ADMITTED, NOT STARTED: `KextLog: Adding kexts from in-memory AuxKC` is on the panel, and neither the kext\'s line nor a refusal, a rejection or a stop follows it by T0 + 70 s.',
    'not taken': 'NOT TAKEN: `KextLog: Loading FileSet KC(s)` is on the panel at about T0 + 51 s, as in boot 37, and `Adding kexts from in-memory AuxKC` is not',
    'no request': 'NO REQUEST: no `Loading FileSet KC(s)` line by T0 + 70 s although the kernel\'s text is legible to that time',
    'unread': 'NOT READ: the window T0 to T0 + 70 s is not on any film, or the kernel\'s text in it is not legible: NOT A RESULT for the kext',
    'run': 'THE RUN, after the kext\'s outcome:',
    'carry stopped': 'a collection added to a file of boot 36\'s size',
}
STALE = ("A GUEST THAT IS RUNG 13'S WITH ONE WORD CHANGED", 'with ONE word of PARAMS changed, 24, the time box, from 90 to 110', 'RUNG 14 (i) PAGE, NO RESTART', 'RUNG 14 CARRY STOPPED', 'This record is rung 14:',
         'WHAT IS NEW beyond rung 13', 'one word of data in a file of boot 35', 'EVIDENCE_RING', 'THE EVIDENCE RING', 'RUNG17 ', 'WHY RUNG 14')


class Words(unittest.TestCase):
    def setUp(self):
        self.text = STATE['r18']
        self.parts = sections(self.text)

    def test_section_0_says_the_one_addition_the_new_exposure_and_what_is_unknown(self):
        mutants_rejected(self, self.parts['section0'], PINS_0)

    def test_section_0_names_the_collection_by_its_digest(self):
        sha = M18.standin_auxkc()[1]
        self.assertIn(f'This text names the collection {sha}; another collection is another record.', flat(self.parts['section0']))
        self.assertIn(f'the AuxKC {sha} (', flat(self.parts['section0']))

    def test_section_0b_says_what_a_kext_may_do_in_the_guest(self):
        mutants_rejected(self, self.parts['section0b'], formatted(PINS_0B))

    def test_section_3c_is_the_evidence_for_the_collection_and_the_comparison(self):
        mutants_rejected(self, self.parts['section3c'], formatted(PINS_3C))

    def test_section_5c_has_the_operators_steps_for_this_record(self):
        mutants_rejected(self, self.parts['section5c'], formatted(PINS_5C))

    def test_section_5a_calls_a_restart_a_result_of_the_run_of_rung_18(self):
        mutants_rejected(self, self.parts['section5a'], PINS_5A)

    def test_section_5d_has_the_aim_the_window_the_outcomes_and_the_classes(self):
        mutants_rejected(self, self.parts['section5d'], formatted(PINS_5D))

    def test_the_outcomes_of_the_kext_come_in_order_and_each_once(self):
        f = flat(self.parts['section5d'])
        at = [f.index(name) for name in KEXT_OUTCOMES]
        self.assertEqual(at, sorted(at), 'the first outcome that fits is the film\'s: the order is the reading order')
        for name in KEXT_OUTCOMES:
            self.assertEqual(f.count(name), 1, name)

    def test_the_classes_of_the_run_are_rung_14s_relabelled_and_in_rung_14s_order(self):
        f = flat(self.parts['section5d'])
        at = [f.index(name) for name in RUN_CLASSES]
        self.assertEqual(at, sorted(at))
        for name in RUN_CLASSES:
            self.assertEqual(f.count(name), 1, name)
        self.assertGreater(f.index(RUN_CLASSES[0]), f.index('KEXT STARTED:'), 'the kext\'s outcomes come before the run\'s classes')
        self.assertNotIn('RUNG 14 ', f)

    def test_every_kext_refusal_string_is_a_string_of_the_kernel_that_the_study_listed(self):
        import sp11_stick_bundle_panel_rung18d as d
        self.assertEqual(len(d.REFUSALS), 5)
        self.assertEqual(len(d.REJECTIONS), 5)
        for line in d.REJECTIONS + d.REFUSALS:
            self.assertTrue(line.startswith('`') and line.endswith('`'), line)
        self.assertEqual((d.FIRST_S, d.LAST_S, d.HELLO_LINE), (51, 70, 'SNAPHELLO: start OK'))
        source = (ROOT / 'drivers/snap-hello/hello.cpp').read_text()
        self.assertIn(f'"{d.HELLO_LINE} %s\\n"', source, 'the line that the record asks for is the line that the kext logs')

    def test_stale_sentences_of_rung_14s_record_are_in_no_part_of_rung_18s(self):
        for stale in STALE:
            with self.subTest(stale):
                self.assertNotIn(flat(stale), flat(self.text))

    def test_no_label_other_than_the_documented_ones_and_ascii_only(self):
        self.assertTrue(self.text.isascii())
        for label in ('OBSERVED', 'INFERRED', 'UNKNOWN'):
            self.assertIn(label, self.parts['section5d'])
        self.assertIn('NOT RUN', self.text)
        self.assertNotIn('VERIFIED', flat(self.parts['section5d']).replace('VERIFIED by a host build', ''), 'a host run is the only evidence called verified in 5d')

    def test_the_older_records_say_nothing_of_a_collection(self):
        for key in ('r14', 'r13', 'r12', 'r11', 'r10', 'r9'):
            with self.subTest(key):
                self.assertNotIn('SnapHello', STATE[key])
                self.assertNotIn('SNAPHELLO', STATE[key])


if __name__ == '__main__':
    unittest.main()
