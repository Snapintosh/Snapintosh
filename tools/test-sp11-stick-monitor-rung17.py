#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of the mechanism of rung 17, rung 12's guest under the EVIDENCE-RING monitor pair with rung 12's box of 300 s (docs/SP11-EVIDENCE-RING.md section 6; EXPERIMENTAL, hardware NOT RUN): the form
(`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 ... --guest-profile j700ap-26A428-m1-quiet-rtc-acm-sep-xars --isc-image --time-box-s 300`) is the tenth entry of the closed list of forms,
rung 12's with a fifth element, the tag of the pair (ch.RUNG17_FORM), and the pair is pinned by digest (m1.RING_MONITOR_SHA256, m1.RING_REPORTER_SHA256) and held to the form's label, profile and box (m1.RING_USES).
Checked here: the closed list and the pair (rung 12's pair with this label and the ring pair with rung 12's, rung 13's or rung 14's label or box, a swapped or flipped digest, another profile or word are
M1_REPORT_MISMATCH or PANEL_MISMATCH by name); the comparison of the finished chunk table with rung 12's own on a small universe (the guest must BE rung 12's: every other box, every other flags word, an extra
changed PARAMS word, a changed or moved chunk, the preload, the RAM disk, the ISC image, a table that is not rung 12's by its SHA-256, a file that is not rung 12's by its SHA-256 are PANEL_MISMATCH); the ring's
address from the PARAMS chunk against the header of compat/evidence-ring.h; the builder end to end through the stand-in loader, with the records of rungs 14 and older unchanged (the default-off check) and
refused against rung 17's and the other way round (AUTH_RECORD_MISMATCH, nothing written); the placed entries of the ring monitor's ELF if it is built. The words are tools/test-sp11-stick-monitor-rung17-words.py's.

    python3 tools/test-sp11-stick-monitor-rung17.py

The real guest (the J700 kernelcache, the root, the ISC image) is the session's regeneration run, not this file: nothing here runs the unit: Hardware NOT RUN."""
import contextlib
import hashlib
import importlib.util
import re
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung14_mechanism', TOOLS / 'test-sp11-stick-monitor-rung14.py')
M14 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M14)
M13, M12, M11, M10, M9, M5 = M14.M13, M14.M12, M14.M11, M14.M10, M14.M9, M14.M5
SCRATCH = ROOT / 'build' / 'sp11-monitor-rung17-test-scratch'
M14.SCRATCH = M13.SCRATCH = M12.SCRATCH = M11.SCRATCH = M10.SCRATCH = M9.SCRATCH = M5.SCRATCH = M5.PS.SCRATCH = M5.PT.SCRATCH = M5.PT.BLD.SCRATCH = M5.PT.AUTH.SCRATCH = SCRATCH
PS, PT, pn, m1, BT, ch, sb, BLD, AUTH = M5.PS, M5.PT, M5.pn, M5.m1, M5.BT, M5.ch, M5.sb, M5.BLD, M5.AUTH
import sp11_stick_bundle_profile as gpb  # noqa: E402
import sp11_stick_bundle_rung7 as r7b  # noqa: E402
import sp11_stick_bundle_rung10 as r10b  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402
import sp11_stick_bundle_rung14 as r14b  # noqa: E402
import sp11_stick_bundle_rung17 as r17b  # noqa: E402
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402

STATE, W360 = M5.STATE, M9.W360
SEP, XARS = gpb.SEP, gpb.XARS
LABEL17 = 'RUNG17'
BOX_WORD, FLAGS_WORD = 24, 1050
VALID_FLAGS = M12.VALID_FLAGS
RING_PINS = ('RUNG12_PARAMS_SHA256', 'RUNG12_TABLE_SHA256', 'RUNG12_CHUNK_COUNT', 'RUNG12_GUEST_BYTES', 'PARAMS_AT')


class Any(str):
    """A digest that equals every digest: the stand-in guest has no rung 12 file to be compared with (the real comparison has its own test, `FileDigest`)."""
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = str.__hash__


def fake_compare17(chunks, table, guest_bytes, nodes, isc):
    """What `compare` returns for the stand-in loader's filler guest (the real comparison has its own tests below): rung 12's fake numbers and no changed word."""
    return dict(diff=M12.fake_compare12(chunks, table, guest_bytes, nodes, isc), params=(), table_sha256=r17b.RUNG12_TABLE_SHA256)


@contextlib.contextmanager
def patched17():
    fake = STATE['fake']
    with M12.patched12(), mock.patch.object(r17b, 'compare', fake_compare17), mock.patch.object(r17b, 'RUNG12_GUEST', Any(r17b.RUNG12_GUEST)), \
            mock.patch.dict(m1.RING_PAIRS, {AUTH.sha(fake['image']): AUTH.sha(fake['reporter'])}, clear=True):
        yield


def over17(over):
    """The arguments of a build of rung 17 over the stand-in loader: rung 12's, with the facts label RUNG17 and the box of 300 s."""
    return M9.over9({'facts': BLD.facts_with(LABEL17), 'guest_profile': XARS, 'time_box_s': 300, **M10.ISC_ARGS, **over})


def record17(name, let_panic=True, **over):
    """(code, text, err) of the record of rung 17 from the stand-in loader (the stand-in pair is the ring pair)."""
    args = M5.args5(name, 300, **over17(over))
    with patched17(), PS.stand_in():
        return BT.cli(['authorisation-template', 'real', *M9.opts9(args, let_panic)])


def build17(name, approved=None, **over):
    """(code, text, err, out) of a build of rung 17 with the approved record `approved` (its own by default)."""
    out, args = SCRATCH / 'out' / name, M5.args5(name, 300, **over17(over))
    with patched17(), PS.stand_in():
        text = approved if approved is not None else BT.cli(['authorisation-template', 'real', *M9.opts9(dict(args))])[1]
        argv = ['real', *M9.opts9(dict(args)), '--out', out, '--no-manifest', '--authorisation', BT.write(SCRATCH / 'records' / f'{name}.txt', text.encode())]
        return (*BT.cli(argv), out)


def setUpModule():
    M14.setUpModule()
    code, text, err = record17('setup-r17')
    assert code == 0, err
    STATE['r17'] = text
    made, real_with = [], r17b.with_guest

    def spy(*args):
        made.append(real_with(*args))
        return made[-1]
    with mock.patch.object(r17b, 'with_guest', spy):
        code, text, err = record17('setup-r17-panel')
    assert code == 0, err
    STATE['r17-panel'] = made[0]


def tearDownModule():
    M14.tearDownModule()


def universe17():
    """A small universe from rung 12's own (M13.universe13): rung 12's guest, which rung 17's must equal, and rung 13's (the box at 90). Returns (the pins for r17b, those for r12b, r11b, r10b, rung 12's chunks
    and table, rung 13's chunks and table, the ISC's facts)."""
    pins13, pins12, pins11, pins10b, chunks12, table12, chunks13, table13, isc = M13.universe13()
    return {key: pins13[key] for key in RING_PINS}, pins12, pins11, pins10b, chunks12, table12, chunks13, table13, isc


class Form(unittest.TestCase):
    def test_the_closed_list_is_ten_forms_and_rung_17s_is_rung_12s_with_the_tag_of_the_pair(self):
        self.assertEqual(ch.ACK_FORMS, (ch.RUNG5_FORM, ch.RUNG6_FORM, ch.RUNG7_FORM, ch.RUNG8_FORM, ch.RUNG9_FORM, ch.RUNG11_FORM, ch.RUNG12_FORM, ch.RUNG13_FORM, ch.RUNG14_FORM, ch.RUNG17_FORM, ch.RUNG18_FORM))
        self.assertEqual((ch.RUNG17_FORM, ch.RUNG17_BOX_S, ch.RUNG17_TAG), ((*ch.RUNG12_FORM, 'evidence-ring'), 300, 'evidence-ring'))
        self.assertEqual(ch.RUNG17_FORM[:4], ch.RUNG12_FORM, 'the options are rung 12\'s: the pair, not the options, tells the two records apart')
        self.assertEqual(ch.FORM_PROFILE[ch.RUNG17_FORM], XARS)
        self.assertEqual(len({form for form in ch.ACK_FORMS}), 11)
        self.assertEqual(ch.LET_PANIC_FORMS_TEXT.count('--guest-profile'), 7, 'a repeated form text is said once')
        self.assertEqual(ch.LET_PANIC_FORMS_TEXT.count('--time-box-s 300 --guest-profile ' + XARS), 1)
        self.assertEqual((gpb.FORM_PROFILES, gpb.RUNG_OF[XARS], gpb.mark_of(XARS)), ((gpb.QUIET, gpb.RTC, gpb.ROOT, SEP, XARS), 12, 'Z-'), 'no new profile and no new mark')
        self.assertTrue(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 300, 'ack', XARS))
        for box in (0, 1, 60, 89, 91, 109, 111, 299, 301, 600, 1200):
            with self.subTest(box=box):
                self.assertTrue(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], box, 'ack', XARS) == (box in (90, 110, 300)))

    def test_the_profile_refusal_names_the_forms_once_each_and_rung_17(self):
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(XARS, ch.RUNG9_FORM[1], True, 'ack', 'console', True, 120)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        self.assertIn('300 or 90 or 110', caught.exception.detail)
        self.assertIn('rung 17: the box of rung 12 with the evidence-ring pair', caught.exception.detail)
        gpb.check_form(XARS, ch.RUNG9_FORM[1], True, 'ack', 'console', True, 300)


class Pair(unittest.TestCase):
    RING, REPORTER = m1.RING_MONITOR_SHA256, m1.RING_REPORTER_SHA256
    PINNED = m1.RING_LABEL

    def check(self, monitor=None, reporter=None, profile=XARS, box=300, label=PINNED, word=W360):
        m1.check_pair_form('ack', word, monitor or self.RING, reporter or self.REPORTER, profile, box, label)

    def refused(self, **kw):
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS), self.assertRaises(ch.Refused) as caught:
            self.check(**kw)
        self.assertEqual(caught.exception.name, 'M1_REPORT_MISMATCH')
        return caught.exception.detail

    def test_the_pair_is_the_ring_build_and_its_reporter_is_the_root_carry_reporter(self):
        self.assertEqual((self.RING[:8], self.REPORTER[:8], m1.RING_LABEL, len(m1.RING_LABEL)), ('eb62927e', '562b9b6e', 'M1RUN-ACKPANIC-Z-RUNG17', 23))
        self.assertEqual(self.REPORTER, m1.ROOT_CARRY_REPORTER_SHA256, 'the reporter does not embed the monitor: its digest is the root-carry reporter\'s')
        self.assertNotEqual(self.RING, m1.ROOT_CARRY_MONITOR_SHA256)
        self.assertEqual(m1.RING_PAIRS, {self.RING: self.REPORTER})
        self.assertEqual(m1.RING_USES, {m1.RING_LABEL: (XARS, 300)}, 'the extension point: one row for each record that runs under the ring pair')
        self.assertEqual((m1.box_cap(self.RING), m1.box_cap(m1.ROOT_CARRY_MONITOR_SHA256)), (1200, 1200), 'the wrapper of the ring pair is the root-carry wrapper')
        self.assertEqual((r17b.RING_MONITOR_SHA256, r17b.RING_REPORTER_SHA256, r17b.RUNG17_LABEL), (self.RING, self.REPORTER, m1.RING_LABEL))

    def test_the_form_admits_its_pair_with_its_label_profile_and_box(self):
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS):
            self.check()
            self.check(box=None, label=None)
            self.check(label=None)
            self.check(box=None)
            m1.check_options(7, False, 300, 'console', 0, W360, True, 'ack', XARS)

    def test_rung_12s_pair_with_rung_17s_label_is_refused(self):
        detail = self.refused(monitor=m1.ROOT_CARRY_MONITOR_SHA256)
        self.assertIn('evidence-ring pair', detail)
        self.refused(monitor=m1.ROOT_CARRY_MONITOR_SHA256, box=None)

    def test_the_ring_pair_with_the_label_or_box_of_rung_12_13_or_14_is_refused(self):
        for label in (r13b.RUNG12_LABEL, r13b.RUNG13_LABEL, r14b.RUNG14_LABEL, 'M1RUN-ACKPANIC-P-RUNG17', 'M1RUN-ACKPANIC-Z-RUNG18'):
            with self.subTest(label=label):
                self.refused(label=label)
        for box in (0, 1, 60, 90, 110, 120, 299, 301, 1200):
            with self.subTest(box=box):
                self.refused(box=box)

    def test_the_ring_pair_with_another_profile_or_word_is_refused(self):
        for profile in (SEP, gpb.ROOT, gpb.RTC, gpb.QUIET, None):
            with self.subTest(profile=profile):
                self.refused(profile=profile, label=None, box=None)
        self.refused(profile=None, word='cpu_boot_timeout_secs=120', label=None, box=None)

    def test_a_swapped_flipped_or_gate_off_digest_is_refused(self):
        flip = lambda digest: digest[:-1] + ('0' if digest[-1] != '0' else '1')    # noqa: E731
        for what, kw in (('the ring monitor with the reporter of rung 6', dict(reporter=m1.ACK_REPORTER6_SHA256)), ('a flipped bit of the ring monitor', dict(monitor=flip(self.RING))),
                         ('a flipped bit of the reporter', dict(reporter=flip(self.REPORTER))), ('a made-up monitor', dict(monitor='00' * 32)),
                         ('the monitor of rungs 5 to 8', dict(monitor=m1.ACK_MONITOR_SHA256)), ('the gate-off monitor and the ring\'s label', dict(monitor=m1.ROOT_CARRY_MONITOR_SHA256))):
            with self.subTest(what):
                self.refused(**kw)

    def test_the_gate_off_pair_is_still_the_pair_of_rungs_9_to_14_and_the_ring_pair_is_not_theirs(self):
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS):
            for profile in (gpb.ROOT, SEP, XARS):
                m1.check_pair_form('ack', W360, m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256, profile, 300 if profile != XARS else 110, 'M1RUN-ACKPANIC-Z-RUNG14')
            for box, label in ((300, r13b.RUNG12_LABEL), (90, r13b.RUNG13_LABEL), (110, r14b.RUNG14_LABEL)):
                with self.subTest(box=box), self.assertRaises(ch.Refused) as caught:
                    m1.check_pair_form('ack', W360, self.RING, self.REPORTER, XARS, box, label)
                self.assertEqual(caught.exception.name, 'M1_REPORT_MISMATCH')
            self.assertEqual(m1.ACK_PAIRS[XARS], (m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256), 'the table of the forms is untouched')

    def test_a_later_record_that_reuses_the_ring_pair_is_one_row_of_the_table(self):
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS), mock.patch.dict(m1.RING_USES, {'M1RUN-ACKPANIC-Z-RUNG18': (XARS, 300)}):
            self.check(label='M1RUN-ACKPANIC-Z-RUNG18')
            self.check()
            self.refused(label='M1RUN-ACKPANIC-Z-RUNG19')

    def test_the_local_pair_files_are_the_pinned_digests_if_they_are_built(self):
        pair = ROOT / 'build/r21/ringpair'
        if not (pair / 'SNAPMON-M1-ACK.BIN').is_file():
            self.skipTest('the ring pair is not built here (build/r21/ringpair)')
        self.assertEqual(hashlib.sha256((pair / 'SNAPMON-M1-ACK.BIN').read_bytes()).hexdigest(), self.RING)
        self.assertEqual(hashlib.sha256((pair / 'SNAPREP-M1-ACK.BIN').read_bytes()).hexdigest(), self.REPORTER)
        report = __import__('json').loads((pair / 'build-report.json').read_text())
        self.assertEqual((report['monitor']['sha256'], report['monitor']['bytes']), (r17b.RING_XNUBOOT_SHA256, r17b.RING_XNUBOOT_BYTES))
        self.assertEqual(report['files']['SNAPMON-M1-ACK.BIN']['sha256'], self.RING)


class Compare(unittest.TestCase):
    def setUp(self):
        self.pins17, self.pins12, self.pins11, self.pins10b, self.chunks12, self.table12, self.chunks13, self.table13, self.isc = universe17()
        self.chunks, self.table = self.chunks12, self.table12
        self.params = self.chunks[1]['data']

    def run_compare(self, chunks=None, table=None, isc=None, pins17=None, pins12=None, guest_bytes=None):
        with mock.patch.multiple(r17b, **(pins17 or self.pins17)), mock.patch.multiple(r12b, **(pins12 or self.pins12)), mock.patch.multiple(r11b, **self.pins11), \
                mock.patch.multiple(r10b, **self.pins10b), mock.patch.object(r12b, 'pt', mock.Mock(BASE_NODES=395)):
            return r17b.compare(chunks or self.chunks, table or self.table, guest_bytes or 4900, 352, isc or self.isc)

    def refused(self, *args, **kw):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(*args, **kw)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        return caught.exception.detail

    def with_params(self, params):
        return [dict(c, data=params) if c['dest'] == 0x4000 else c for c in self.chunks]

    def word(self, w, value):
        return self.params[:8 * w] + struct.pack('<Q', value) + self.params[8 * w + 8:]

    def rows_for(self, blob):
        return [dict(row, sha256=hashlib.sha256(blob).digest()) if row['dest'] == 0x4000 else row for row in self.table]

    def test_rung_12s_own_guest_is_accepted_and_nothing_differs(self):
        diff = self.run_compare()
        self.assertEqual(diff['params'], (), 'no PARAMS word differs from rung 12\'s')
        self.assertEqual(diff['table_sha256'], self.pins17['RUNG12_TABLE_SHA256'])
        self.assertEqual((diff['diff']['count'], diff['diff']['guest_bytes']), (len(self.table), (4900, 4900)))
        self.assertEqual(diff['diff']['params'], ((FLAGS_WORD, 7, 15),), 'rung 12\'s own difference from rung 11\'s is what the comparison reports')

    def test_rung_13s_guest_and_every_other_box_are_refused(self):
        detail = self.refused(self.chunks13, self.table13)
        self.assertIn('PARAMS chunk is not rung 12\'s', detail)
        for box in (0, 1, 5, 60, 89, 90, 91, 109, 110, 111, 120, 299, 301, 360, 600, 1200, 1 << 32):
            blob = self.word(BOX_WORD, box)
            with self.subTest(box=box):
                self.refused(self.with_params(blob), self.rows_for(blob))

    def test_every_other_flags_word_and_every_extra_changed_word_is_refused(self):
        for flags in (*(f for f in VALID_FLAGS if f != 15), 2, 4, 5, 6, 7, 8, 9, 11, 14, 16, 19, 31, 63, 255, 1 << 32):
            blob = self.word(FLAGS_WORD, flags)
            with self.subTest(flags=flags):
                self.refused(self.with_params(blob), self.rows_for(blob))
        for w in (0, 3, 23, 25, 46, 1048, 1051, 1123):
            blob = self.word(w, 0x1234)
            with self.subTest(word=w):
                self.refused(self.with_params(blob), self.rows_for(blob))
        self.refused(self.with_params(self.params[:-8]), self.rows_for(self.params[:-8]))
        self.refused(self.with_params(self.params + bytes(8)), self.rows_for(self.params + bytes(8)))

    def test_a_table_that_is_not_rung_12s_and_a_wrong_size_or_count_are_refused(self):
        self.refused(pins17=dict(self.pins17, RUNG12_TABLE_SHA256='ab' * 32))
        self.refused(guest_bytes=4901)
        self.refused(self.chunks, [*self.table, dict(self.table[3])])
        self.refused(self.chunks, self.table[:-1])
        self.refused(self.chunks, [dict(row, sha256=bytes(32)) if n == 3 else row for n, row in enumerate(self.table)])
        self.refused(self.chunks, [dict(row, dest=row['dest'] + 16) if n == 3 else row for n, row in enumerate(self.table)])
        self.refused(self.chunks, [dict(row, sha256=hashlib.sha256(b'x').digest()) if row['dest'] == 0x4000 else row for row in self.table])

    def test_the_isc_the_root_and_the_gpt_are_held_through_rung_12s_comparison(self):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(isc=dict(self.isc, sha256='cd' * 32))
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        self.assertIn('against rung 12', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(pins12=dict(self.pins12, ROOT_SHA256='cd' * 32))
        self.assertIn('root partition', caught.exception.detail)

    def test_the_pins_are_rung_12s_own_bundle(self):
        self.assertEqual((r17b.RUNG12_GUEST[:16], r17b.RUNG12_RECORD[:8], r17b.RUNG12_PARAMS_SHA256[:8], r17b.RUNG12_TABLE_SHA256[:8]), ('8e25966e1596b1d8', '7f57bebf', '44e0c345', 'ee742ef8'))
        self.assertEqual((r17b.RUNG12_GUEST_BYTES, r17b.RUNG12_CHUNK_COUNT, r17b.BOX_S, r17b.EXPECTED_PARAMS), (1_933_128_512, 348, 300, {}))
        self.assertEqual((r17b.RUNG12_RECORD, r17b.RUNG12_GUEST, r17b.RUNG12_PARAMS_SHA256, r17b.RUNG12_TABLE_SHA256), (r13b.RUNG12_RECORD, r13b.RUNG12_GUEST, r13b.RUNG12_PARAMS_SHA256, r13b.RUNG12_TABLE_SHA256))
        self.assertEqual(r17b.RUNG17_LABEL, 'M1RUN-ACKPANIC-Z-RUNG17')


class FileDigest(unittest.TestCase):
    def test_the_finished_file_must_be_rung_12s_by_its_sha_256(self):
        r17b.check_file(r17b.RUNG12_GUEST)
        for sha in ('00' * 32, r14b.RUNG13_GUEST, r17b.RUNG12_GUEST[:-1] + ('0' if r17b.RUNG12_GUEST[-1] != '0' else '1')):
            with self.subTest(sha=sha[:8]), self.assertRaises(ch.Refused) as caught:
                r17b.check_file(sha)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        self.assertEqual(r17b.guest_sha256(b'abc'), hashlib.sha256(b'abc').hexdigest())
        self.assertEqual(r17b.guest_sha256(mock.Mock(sha256=lambda: 'cafe')), 'cafe')


class Ring(unittest.TestCase):
    def test_the_ring_address_is_the_tail_of_the_work_area_from_the_params_chunk(self):
        params = bytearray(0x2410)
        struct.pack_into('<Q', params, 8 * ch.PARAMS_MEM_HIGH, 0xA19000000)
        ring = r17b.ring_of([dict(kind=sb.KIND_PARAMS, dest=0x4000, data=bytes(params))])
        self.assertEqual((ring['work_base'], ring['work_size'], ring['address'], ring['bytes'], ring['entries'], ring['interval_ms']), (0xA19000000, 0xF000000, 0xA27FF0000, 0x10000, 480, 250))
        self.assertEqual(ring['address'] + ring['bytes'], ring['work_base'] + ring['work_size'], 'the ring ends where the work area ends')
        for chunks in ([], [dict(kind=sb.KIND_PARAMS, data=None)], [dict(kind=sb.KIND_PARAMS, data=b'\0' * 16)], [dict(kind=sb.KIND_PARAMS, data=bytes(params))] * 2):
            with self.subTest(len(chunks)), self.assertRaises(ch.Refused) as caught:
                r17b.ring_of(chunks)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')

    def test_the_geometry_is_the_header_of_the_writer_and_the_decoder_s_locate(self):
        header = (ROOT / 'compat/evidence-ring.h').read_text()
        value = lambda name: int(re.search(rf'#define {name} (0x[0-9a-fA-F]+|\d+)u', header).group(1), 0)    # noqa: E731
        self.assertEqual((value('EVR_RING_BYTES'), value('EVR_ENTRIES'), value('EVR_INTERVAL_MS')), (r17b.RING_BYTES, r17b.RING_ENTRIES, r17b.RING_INTERVAL_MS))
        self.assertEqual(sb.WORK_BYTES, 240 << 20)
        import sp11_evidence_decode as ed
        self.assertEqual((ed.RING_BYTES, ed.ENTRIES), (r17b.RING_BYTES, r17b.RING_ENTRIES))
        self.assertEqual(ed.locate(0xA19000000, sb.WORK_BYTES), 0xA27FF0000, 'the decoder\'s locate and this record agree on the address')


class Dispatch(unittest.TestCase):
    RING_RUN = dict(box_s=300, monitor=m1.RING_MONITOR_SHA256, reporter=m1.RING_REPORTER_SHA256)

    def call(self, run, label, spy=None):
        panel = dict(run=run)
        with mock.patch.object(r17b, 'with_guest', spy or r17b.with_guest) if spy else contextlib.nullcontext():
            return r7b.with_guest(panel, XARS, dict(build_label=label), [], [], b'', 352, M11.ISC_INFO)

    def test_the_ring_pair_or_rung_17s_label_always_reaches_rung_17s_comparison_and_is_refused_unless_both_hold(self):
        for what, run, label in (('the ring pair with rung 12\'s label', self.RING_RUN, m1.RING_LABEL.replace('RUNG17', 'RUNG12')),
                                 ('the ring pair with rung 14\'s box and label', dict(self.RING_RUN, box_s=110), r14b.RUNG14_LABEL),
                                 ('the ring pair with rung 13\'s box and label', dict(self.RING_RUN, box_s=90), r13b.RUNG13_LABEL),
                                 ('rung 12\'s pair with rung 17\'s label', dict(self.RING_RUN, monitor=m1.ROOT_CARRY_MONITOR_SHA256), m1.RING_LABEL),
                                 ('the ring pair with another reporter', dict(self.RING_RUN, reporter=m1.ACK_REPORTER6_SHA256), m1.RING_LABEL),
                                 ('the ring pair with the box of rung 14 and rung 17\'s label', dict(self.RING_RUN, box_s=110), m1.RING_LABEL)):
            with self.subTest(what), self.assertRaises(ch.Refused) as caught:
                self.call(run, label)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')

    def test_rung_12s_pair_with_rung_12s_label_still_reaches_rung_12s_comparison(self):
        seen = []
        with mock.patch.object(r12b, 'with_guest', lambda *a: seen.append(a) or 'r12') as spy, mock.patch.object(r17b, 'with_guest', side_effect=AssertionError('rung 17 reached')):
            out = r7b.with_guest(dict(run=dict(box_s=300, monitor=m1.ROOT_CARRY_MONITOR_SHA256, reporter=m1.ROOT_CARRY_REPORTER_SHA256)), XARS, dict(build_label='M1RUN-ACKPANIC-Z-RUNG12'), [], [], b'', 352, M11.ISC_INFO)
        self.assertEqual((out, len(seen)), ('r12', 1))
        del spy


class Builder(unittest.TestCase):
    def test_the_record_of_rung_17_is_built_with_its_label_and_is_under_the_held_limit(self):
        text = STATE['r17']
        self.assertTrue(text.startswith('SNAPINTOSH SP11 STICK BUNDLE - AUTHORISATION RECORD (format 1, label M1RUN-ACKPANIC-Z-RUNG17)'))
        self.assertLessEqual(len(text.encode()), M5.HELD_LIMIT)
        self.assertGreater(M5.HELD_LIMIT - len(text.encode()), 512, 'the record is under the held limit with a margin: the real guest\'s numbers have the same width as the stand-in\'s')
        self.assertNotEqual(text, STATE['r12'])
        self.assertIn('BOX_S=300', text)

    def test_the_placed_entries_of_the_ring_monitor_replace_the_default_monitors_and_only_in_the_dc_civac_holders(self):
        text = STATE['r17']
        self.assertIn('xnuboot_report*4, xnuboot_setup', text)
        self.assertIn('const_region_seal, evr_record, fence_at*2', text)
        self.assertNotIn('vcpu_stage2_prepare, xnuboot_report*3', text, 'the default monitor\'s last DC CIVAC line is not in the record')
        a, b = m1t.PLACED_LINES, m1t.RING_PLACED_LINES
        a, b, n = m1t.PLACED_LINES, m1t.RING_PLACED_LINES, len(m1t.RING_CIVAC_LINES)
        civac, cvac = (next(i for i, line in enumerate(a) if line.startswith(head)) for head in ('   monitor DC CIVAC:', '   monitor DC CVAC:'))
        self.assertEqual((b[:civac], b[civac:civac + n], b[civac + n:]), (a[:civac], m1t.RING_CIVAC_LINES, a[cvac:]), 'only the holders of DC CIVAC differ')
        self.assertEqual(sorted(set(' '.join(m1t.RING_CIVAC_LINES).replace(',', ' ').split()) - set(' '.join(a[civac:cvac]).replace(',', ' ').split())), ['evr_record', 'xnuboot_report*4', 'xnuboot_setup'])
        self.assertEqual(m1t.ring_touches({'el2_sysreg': (*a,)}, m1.RING_MONITOR_SHA256)['el2_sysreg'], b)
        self.assertEqual(m1t.ring_touches({'el2_sysreg': (*a,)}, m1.ROOT_CARRY_MONITOR_SHA256)['el2_sysreg'], a)
        with self.assertRaises(AssertionError):
            m1t.ring_touches({'el2_sysreg': ('x',)}, m1.RING_MONITOR_SHA256)

    def test_the_ring_monitors_placed_entries_are_what_the_census_prints_for_its_elfs_if_they_are_built(self):
        import sp11_monitor_census as C
        monitor_elf, wrapper_elf = ROOT / 'build/r21/ringpair/xnuboot.elf', ROOT / 'build/r21/ringpair/snapmon-m1-ack.elf'
        if not (monitor_elf.is_file() and wrapper_elf.is_file()):
            self.skipTest('the ring pair\'s ELFs are not built here (build/r21/ringpair)')
        entries = m1t.RING_PLACED_LINES[next(i for i, line in enumerate(m1t.RING_PLACED_LINES) if re.match(r'   (wrapper|monitor) ', line)):]
        wanted = [line[6:] for line in C.placed_lines(C.census(wrapper_elf), 'wrapper') + C.placed_lines(C.census(monitor_elf), 'monitor')]
        self.assertEqual(list(entries), wanted)
        self.assertEqual(hashlib.sha256(monitor_elf.read_bytes()).hexdigest(), r17b.RING_ELF_SHA256)

    def test_the_older_records_are_what_they_were_with_rung_17_in_the_tree(self):
        for name, key, again in (('14', 'r14', M14.record14), ('13', 'r13', M13.record13), ('12', 'r12', M12.record12), ('11', 'r11', M11.record11), ('10', 'r10', M10.record10), ('9', 'r9', M9.record9)):
            code, text, err = again(f'again-{name}-r17')
            self.assertEqual((code, text), (0, STATE[key]), err)
        for key in ('r14', 'r13', 'r12', 'r11', 'r10', 'r9', 'r8', 'r7'):
            with self.subTest(key):
                self.assertNotIn('RUNG17', STATE[key])
                self.assertNotIn('EVIDENCE_RING', STATE[key])

    def test_a_build_with_the_approved_record_of_another_kind_is_refused_whichever_is_the_guest(self):
        approved = {'rung 14': STATE['r14'], 'rung 13': STATE['r13'], 'rung 12': STATE['r12'], 'rung 11': STATE['r11'], 'rung 10': STATE['r10'], 'rung 9': STATE['r9']}
        for what, text in approved.items():
            with self.subTest(f'rung 17\'s guest under {what}\'s record'):
                code, out, err, written = build17('cross-17-' + what.replace(' ', ''), approved=text)
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists(), 'nothing is written')
        for what, builder in (('rung 14', M14.build14), ('rung 13', M13.build13), ('rung 12', M12.build12)):
            with self.subTest(f'{what}\'s guest under rung 17\'s record'):
                code, out, err, written = builder('cross-' + what.replace(' ', '') + '-with-17', approved=STATE['r17'])
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists())

    def test_the_approved_record_of_rung_17_builds_its_own_bundle_through_the_stand_in_loader(self):
        code, out, err, written = build17('own-17', approved=STATE['r17'])
        self.assertEqual(code, 0, err)
        self.assertTrue(any(written.rglob('GUEST.DAT')))

    def test_rung_17_with_another_box_word_stores_profile_or_pair_is_a_different_record_and_refused(self):
        for what, over, names in (('box 60', dict(time_box_s=60), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED', 'M1_REPORT_MISMATCH')), ('box 90', dict(time_box_s=90), ('M1_REPORT_MISMATCH', 'PANEL_MISMATCH')),
                                  ('box 110', dict(time_box_s=110), ('M1_REPORT_MISMATCH', 'PANEL_MISMATCH')), ('box 301', dict(time_box_s=301), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED', 'M1_REPORT_MISMATCH')),
                                  ('word 361', dict(boot_arg='cpu_boot_timeout_secs=361'), ('BOOT_ARG_REFUSED',)), ('word 120', dict(boot_arg='cpu_boot_timeout_secs=120'), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED', 'BOOT_ARG_REFUSED')),
                                  ('two store classes', dict(stores='ram,el2_sysreg'), ('OPTIONS_BAD',)), ('rung 11 profile', dict(guest_profile=SEP), ('GUEST_PROFILE_REFUSED', 'M1_REPORT_MISMATCH')),
                                  ('no ISC image', dict(isc_image=None), ('GUEST_PROFILE_REFUSED',))):
            with self.subTest(what):
                code, text, err = record17('refused-17-' + what.replace(' ', ''), **over)
                self.assertEqual(code, 1, err)
                self.assertIn(BT.refusal(text).split('=', 1)[1], names)

    def test_the_labels_of_the_older_rungs_with_the_ring_pair_and_the_label_of_rung_17_with_the_other_pair_are_refused(self):
        for label in (M12.LABEL12, M13.LABEL13, M14.LABEL14):
            code, text, err = record17('ring-with-' + label, facts=BLD.facts_with(label))
            self.assertEqual((code, BT.refusal(text)), (1, 'REFUSED=M1_REPORT_MISMATCH'), err)
        args = M5.args5('r12pair-label17', 300, **over17({}))
        with M12.patched12(), PS.stand_in():       # the stand-in pair is not the ring pair here: this is rung 12's pair with rung 17's label
            code, text, err = BT.cli(['authorisation-template', 'real', *M9.opts9(args)])
        self.assertEqual((code, BT.refusal(text)), (1, 'REFUSED=M1_REPORT_MISMATCH'), err)

    def test_the_panel_of_rung_17_is_what_the_words_read(self):
        panel = STATE['r17-panel']
        self.assertEqual((panel['profile'], panel['isc'], panel['key_tail'], panel['rung17']['label']), (XARS, True, '+ring', r17b.RUNG17_LABEL))
        self.assertEqual(panel['rung17']['diff']['params'], ())
        self.assertEqual((panel['rung12']['label'], panel['rung12']['guest_sha16']), (r17b.RUNG17_LABEL, panel['rung17']['guest_sha16']))
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True, rung17=panel['rung17'])), pn.rungs.r17)
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True)), pn.rungs.r12)
        self.assertEqual(pn.kind_key(dict(panel='console', boot_arg=W360, let_panic=True, panel_facts=panel)), pn.rungs.KEY17)
        self.assertEqual(pn.rungs.KEY17, pn.rungs.KEY12 + '+ring')
        self.assertEqual(len({pn.rungs.KEY12, pn.rungs.KEY13, pn.rungs.KEY14, pn.rungs.KEY17}), 4)
        self.assertEqual(panel['ring']['address'], panel['ring']['work_base'] + panel['ring']['work_size'] - 0x10000)


class Hygiene(unittest.TestCase):
    def test_the_new_files_are_under_the_size_of_a_file_of_this_tool_and_say_nothing_of_the_machine(self):
        for name in ('sp11_stick_bundle_rung17.py', 'sp11_stick_bundle_panel_rung17.py', 'sp11_stick_bundle_panel_rung17d.py', 'test-sp11-stick-monitor-rung17.py', 'test-sp11-stick-monitor-rung17-words.py'):
            data = (TOOLS / name).read_bytes()
            with self.subTest(name):
                self.assertLess(len(data), 51200)
                self.assertLess(data.count(b'\n'), 1500)
                self.assertTrue(data.splitlines()[1] == b'# SPDX-License-Identifier: MIT' or data.splitlines()[0] == b'# SPDX-License-Identifier: MIT')
                for private in (b'/Use' + b'rs/', b'sae' + b'ed', b'/Vol' + b'umes/'):
                    self.assertNotIn(private, data)


if __name__ == '__main__':
    unittest.main()
