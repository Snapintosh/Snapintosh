#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of the mechanism of rung 14, rung 13's form with the time box of 110 s (docs/SP11-VIRTUAL-SEP.md section 9; EXPERIMENTAL, hardware NOT RUN): the same form as rungs 12 and 13
(`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 ... --guest-profile j700ap-26A428-m1-quiet-rtc-acm-sep-xars --isc-image`) with ONE different box, which is a ninth entry of the closed list
of forms (ch.RUNG14_FORM: rung 12's word and profile, a box of 110 s). Checked here: the closed list and the box that is refused in every other value, the refusals of the profile and of the box outside their
forms, and the comparison of the finished chunk table with rung 13's own (every seeded fault is PANEL_MISMATCH: each other box, rung 13's and rung 12's own guests, each valid flags word of the monitor but 15 with
the box, an extra changed PARAMS word, a changed command-line word, a changed or moved chunk, the preload, the RAM disk, the ISC image, and a table that is not rung 13's by its SHA-256); the pair of the form (a
swapped monitor digest is M1_REPORT_MISMATCH); the builder end to end through the stand-in loader, with the records of rungs 13 and older unchanged (the default-off check) and refused against rung 14's and the other
way round (AUTH_RECORD_MISMATCH, nothing written). The words of the record are tools/test-sp11-stick-monitor-rung14-words.py's, which takes its fixtures from here.

    python3 tools/test-sp11-stick-monitor-rung14.py

The real guest (the J700 kernelcache, the root, the ISC image) is the session's regeneration run, not this file: nothing here runs the unit: Hardware NOT RUN."""
import contextlib
import hashlib
import importlib.util
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung13_mechanism', TOOLS / 'test-sp11-stick-monitor-rung13.py')
M13 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M13)
M12, M11, M10, M9, M5 = M13.M12, M13.M11, M13.M10, M13.M9, M13.M5
SCRATCH = ROOT / 'build' / 'sp11-monitor-rung14-test-scratch'
M13.SCRATCH = M12.SCRATCH = M11.SCRATCH = M10.SCRATCH = M9.SCRATCH = M5.SCRATCH = M5.PS.SCRATCH = M5.PT.SCRATCH = M5.PT.BLD.SCRATCH = M5.PT.AUTH.SCRATCH = SCRATCH
PS, PT, pn, m1, BT, ch, sb, BLD, AUTH = M5.PS, M5.PT, M5.pn, M5.m1, M5.BT, M5.ch, M5.sb, M5.BLD, M5.AUTH
import sp11_stick_bundle_profile as gpb  # noqa: E402
import sp11_stick_bundle_rung10 as r10b  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402
import sp11_stick_bundle_rung14 as r14b  # noqa: E402

STATE, W360 = M5.STATE, M9.W360
SEP, XARS = gpb.SEP, gpb.XARS
LABEL14 = 'RUNG14'
BOX_WORD, FLAGS_WORD = 24, 1050
VALID_FLAGS = M12.VALID_FLAGS


def fake_compare14(chunks, table, guest_bytes, nodes, isc):
    """What `compare` returns for the stand-in loader's filler guest (the real comparison has its own tests below): rung 13's fake numbers, with this build's box."""
    inner = M13.fake_compare13(chunks, table, guest_bytes, nodes, isc)
    return dict(inner=inner, diff=inner['diff'], params=((BOX_WORD, 90, 110),), table_sha256=r14b.RUNG13_TABLE_SHA256)


@contextlib.contextmanager
def patched14():
    with M13.patched13(), mock.patch.object(r14b, 'compare', fake_compare14):
        yield


def over14(over):
    """The arguments of a build of rung 14 over the stand-in loader: rung 12's with the box of 110 s and the facts label RUNG14."""
    return M9.over9({'facts': BLD.facts_with(LABEL14), 'guest_profile': XARS, 'time_box_s': 110, **M10.ISC_ARGS, **over})


def record14(name, let_panic=True, **over):
    """(code, text, err) of the record of rung 14 from the stand-in loader."""
    args = M5.args5(name, 110, **over14(over))
    with patched14(), PS.stand_in():
        return BT.cli(['authorisation-template', 'real', *M9.opts9(args, let_panic)])


def build14(name, approved=None, **over):
    """(code, text, err, out) of a build of rung 14 with the approved record `approved` (its own by default)."""
    out, args = SCRATCH / 'out' / name, M5.args5(name, 110, **over14(over))
    with patched14(), PS.stand_in():
        text = approved if approved is not None else BT.cli(['authorisation-template', 'real', *M9.opts9(dict(args))])[1]
        argv = ['real', *M9.opts9(dict(args)), '--out', out, '--no-manifest', '--authorisation', BT.write(SCRATCH / 'records' / f'{name}.txt', text.encode())]
        return (*BT.cli(argv), out)


def setUpModule():
    M13.setUpModule()
    code, text, err = record14('setup-r14')
    assert code == 0, err
    STATE['r14'] = text
    made, real_with = [], r14b.with_guest

    def spy(*args):
        made.append(real_with(*args))
        return made[-1]
    with mock.patch.object(r14b, 'with_guest', spy):
        code, text, err = record14('setup-r14-panel')
    assert code == 0, err
    STATE['r14-panel'] = made[0]


def tearDownModule():
    M13.tearDownModule()


def universe14():
    """A small universe with the rules of rung 14's comparison, from rung 13's own (M13.universe13): rung 13's guest has the box at 90; rung 14's is the same with the box at 110. Returns (the pins for r14b,
    those for r13b, r12b, r11b, r10b, rung 12's chunks and table, rung 13's chunks and table, rung 14's chunks and table, the ISC's facts)."""
    pins13, pins12, pins11, pins10b, chunks12, table12, chunks13, table13, isc = M13.universe13()
    params13 = chunks13[1]['data']
    params14 = params13[:8 * BOX_WORD] + struct.pack('<Q', 110) + params13[8 * BOX_WORD + 8:]
    chunks14 = [dict(c, data=params14) if c['dest'] == 0x4000 else c for c in chunks13]
    table14 = [dict(row, sha256=hashlib.sha256(params14).digest()) if row['dest'] == 0x4000 else row for row in table13]
    pins14 = dict(RUNG13_PARAMS_SHA256=hashlib.sha256(params13).hexdigest(), RUNG13_TABLE_SHA256=r13b.table_sha256(table13), RUNG13_GUEST_BYTES=4900, RUNG13_CHUNK_COUNT=len(table13), PARAMS_AT=1)
    return pins14, pins13, pins12, pins11, pins10b, chunks12, table12, chunks13, table13, chunks14, table14, isc


class Form(unittest.TestCase):
    def test_the_closed_list_is_ten_forms_and_the_box_form_is_rung_12s_word_and_profile_with_a_box_of_110(self):
        self.assertEqual(ch.ACK_FORMS, (ch.RUNG5_FORM, ch.RUNG6_FORM, ch.RUNG7_FORM, ch.RUNG8_FORM, ch.RUNG9_FORM, ch.RUNG11_FORM, ch.RUNG12_FORM, ch.RUNG13_FORM, ch.RUNG14_FORM, ch.RUNG17_FORM, ch.RUNG18_FORM))
        self.assertEqual((ch.RUNG14_FORM, ch.RUNG14_BOX_S), ((*ch.RUNG12_FORM[:2], 110, XARS), 110))
        self.assertEqual(ch.FORM_PROFILE, {ch.RUNG7_FORM: gpb.QUIET, ch.RUNG8_FORM: gpb.RTC, ch.RUNG9_FORM: gpb.ROOT, ch.RUNG11_FORM: SEP, ch.RUNG12_FORM: XARS, ch.RUNG13_FORM: XARS, ch.RUNG14_FORM: XARS, ch.RUNG17_FORM: XARS, ch.RUNG18_FORM: XARS})
        self.assertEqual((gpb.FORM_PROFILES, gpb.RUNG_OF[XARS], gpb.mark_of(XARS)), ((gpb.QUIET, gpb.RTC, gpb.ROOT, SEP, XARS), 12, 'Z-'), 'the profile and its mark are rung 12\'s: no new profile')
        self.assertEqual(ch.LET_PANIC_FORMS_TEXT.count('--guest-profile'), 7)
        self.assertIn('--time-box-s 110', ch.LET_PANIC_FORMS_TEXT)
        self.assertEqual(len({form for form in ch.ACK_FORMS}), 11, 'the closed list is of distinct values: rung 17\'s form is rung 12\'s with a fifth element, the tag of the pair')
        self.assertLess(ch.RUNG13_BOX_S, ch.RUNG14_BOX_S)
        self.assertLess(ch.RUNG14_BOX_S, ch.RUNG9_FORM[2], 'the box is shorter than rung 12\'s')
        self.assertLess(ch.RUNG14_BOX_S, int(ch.RUNG9_FORM[1].split('=')[1]), 'cpu_boot_timeout_secs=360 (the panic for the CPU that never comes, about 362 s after the call) is far outside the box')

    def test_the_box_of_the_form_is_110_and_every_other_box_is_refused_for_the_profile_and_for_the_word(self):
        word = ch.RUNG9_FORM[1]
        for box in (110, 90, 300):
            self.assertTrue(ch.let_panic_form_ok('console', word, box, 'ack', XARS), 'the forms of rungs 14, 13 and 12 are forms')
        for box in (0, 1, 5, 60, 89, 91, 105, 109, 111, 120, 299, 301, 360, 600, 1200):
            with self.subTest(box=box):
                self.assertFalse(ch.let_panic_form_ok('console', word, box, 'ack', XARS))
                with self.assertRaises(ch.Refused) as caught:
                    m1.check_let_panic(True, 'console', word, box, True, 'ack', XARS)
                self.assertIn(caught.exception.name, ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED'))
        self.assertFalse(ch.let_panic_form_ok('console', word, 110, 'ack', SEP), 'rung 11\'s profile has no box of 110 s')
        self.assertFalse(ch.let_panic_form_ok('console', word, 110, 'ack', gpb.ROOT))
        self.assertFalse(ch.let_panic_form_ok('console', word, 110, 'ack', None), 'the base board has no box of 110 s with this word')
        self.assertFalse(ch.let_panic_form_ok('console', 'cpu_boot_timeout_secs=120', 110, 'ack', XARS), 'the word is the form\'s')
        self.assertFalse(ch.let_panic_form_ok('console', word, 110, 'stop', XARS), 'the plain monitor has no root form')
        for profile in (SEP, gpb.ROOT, None):
            with self.subTest(profile=profile), self.assertRaises(ch.Refused) as caught:
                m1.check_let_panic(True, 'console', word, 110, True, 'ack', profile)
            self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        m1.check_let_panic(True, 'console', word, 110, True, 'ack', XARS)

    def test_the_profile_is_refused_in_every_other_form_and_names_the_three_boxes(self):
        for box in (110, 90, 300):
            gpb.check_form(XARS, ch.RUNG9_FORM[1], True, 'ack', 'console', True, box)
        for box in (60, 89, 105, 111, 120, 600):
            with self.subTest(box=box), self.assertRaises(ch.Refused) as caught:
                gpb.check_form(XARS, ch.RUNG9_FORM[1], True, 'ack', 'console', True, box)
            self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
            self.assertIn('300 or 90 or 110', caught.exception.detail)
            self.assertIn('rung 13: the box 90 s', caught.exception.detail)
            self.assertIn('rung 14: the box 110 s', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(XARS, ch.RUNG9_FORM[1], False, 'ack', 'console', True, 110)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(SEP, ch.RUNG9_FORM[1], True, 'ack', 'console', True, 110)
        self.assertNotIn('rung 14', caught.exception.detail, 'rung 11\'s refusal does not name rung 14')

    def test_the_box_cap_of_the_root_carry_pair_admits_110_and_the_pair_of_the_form_is_the_root_carry_pair(self):
        m1.check_options(7, False, 110, 'console', 0, W360, True, 'ack', XARS)
        for box in (0, 1201):
            with self.subTest(box=box), self.assertRaises(ch.Refused) as caught:
                m1.check_options(7, False, box, 'console', 0, W360, True, 'ack', XARS)
            self.assertEqual(caught.exception.name, 'OPTIONS_BAD')
        with self.assertRaises(ch.Refused) as caught:
            m1.check_options(3, False, 110, 'console', 0, W360, True, 'ack', XARS)
        self.assertEqual(caught.exception.name, 'OPTIONS_BAD', 'the three store classes are the form\'s')
        self.assertEqual(m1.ACK_PAIRS[XARS], m1.ACK_PAIRS[gpb.ROOT])

    def test_a_swapped_monitor_or_reporter_digest_is_refused_for_the_form(self):
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS):
            m1.check_pair_form('ack', W360, m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256, XARS)
            for what, monitor, reporter in (('the monitor of rungs 5 to 8', m1.ACK_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256), ('a made-up monitor', '00' * 32, m1.ROOT_CARRY_REPORTER_SHA256),
                                            ('a flipped bit of the monitor', m1.ROOT_CARRY_MONITOR_SHA256[:-1] + ('0' if m1.ROOT_CARRY_MONITOR_SHA256[-1] != '0' else '1'), m1.ROOT_CARRY_REPORTER_SHA256),
                                            ('the reporter of rung 6', m1.ROOT_CARRY_MONITOR_SHA256, m1.ACK_REPORTER6_SHA256)):
                with self.subTest(what), self.assertRaises(ch.Refused) as caught:
                    m1.check_pair_form('ack', W360, monitor, reporter, XARS)
                self.assertEqual(caught.exception.name, 'M1_REPORT_MISMATCH')

    def test_the_label_of_rung_14_is_the_only_one_the_comparison_admits_and_is_23_characters(self):
        self.assertEqual((r14b.RUNG14_LABEL, len(r14b.RUNG14_LABEL), r14b.RUNG13_LABEL), ('M1RUN-ACKPANIC-Z-RUNG14', 23, 'M1RUN-ACKPANIC-Z-RUNG13'))
        for label in (r13b.RUNG13_LABEL, r13b.RUNG12_LABEL, 'M1RUN-ACKPANIC-P-RUNG14', 'M1RUN-ACKPANIC-Z-RUNG11'):
            with self.subTest(label), self.assertRaises(ch.Refused) as caught:
                r14b.with_guest({}, XARS, dict(build_label=label), [], [], b'', 352, M11.ISC_INFO)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        with self.assertRaises(ch.Refused) as caught:
            r14b.with_guest({}, XARS, dict(build_label=r14b.RUNG14_LABEL), [], [], b'', 352, None)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        for older in (r13b, r12b):      # the comparisons that a box of 90 s and of 300 s reach refuse rung 14's label
            with self.subTest(older.__name__), self.assertRaises(ch.Refused) as caught:
                older.with_guest({}, XARS, dict(build_label=r14b.RUNG14_LABEL), [], [], b'', 352, M11.ISC_INFO)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')


class Compare(unittest.TestCase):
    def setUp(self):
        (self.pins14, self.pins13, self.pins12, self.pins11, self.pins10b, self.chunks12, self.table12, self.chunks13, self.table13, self.chunks, self.table, self.isc) = universe14()
        self.params = self.chunks[1]['data']

    def run_compare(self, chunks=None, table=None, isc=None, pins14=None, pins13=None, pins12=None, guest_bytes=None):
        with mock.patch.multiple(r14b, **(pins14 or self.pins14)), mock.patch.multiple(r13b, **(pins13 or self.pins13)), mock.patch.multiple(r12b, **(pins12 or self.pins12)), \
                mock.patch.multiple(r11b, **self.pins11), mock.patch.multiple(r10b, **self.pins10b), mock.patch.object(r12b, 'pt', mock.Mock(BASE_NODES=395)):
            return r14b.compare(chunks or self.chunks, table or self.table, guest_bytes or 4900, 352, isc or self.isc)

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

    def test_the_comparison_reads_the_small_universe_and_says_what_differs(self):
        diff = self.run_compare()
        self.assertEqual(diff['params'], ((BOX_WORD, 90, 110),))
        self.assertEqual(diff['table_sha256'], self.pins14['RUNG13_TABLE_SHA256'])
        inner = diff['inner']
        self.assertEqual(inner['params'], ((BOX_WORD, 300, 90),), 'rung 13\'s own comparison ran on the guest with the box put back to 90')
        self.assertEqual(inner['table_sha256'], self.pins13['RUNG12_TABLE_SHA256'])
        self.assertIs(diff['diff'], inner['diff'])
        self.assertEqual((diff['diff']['before'], diff['diff']['count'], diff['diff']['guest_bytes']), (4, len(self.table), (4900, 4900)))
        self.assertEqual(diff['diff']['params'], ((FLAGS_WORD, 7, 15),), 'rung 12\'s own difference from rung 11\'s is what the innermost comparison reports')

    def test_rung_13s_and_rung_12s_own_guests_have_not_the_box_of_110_and_are_refused_by_name(self):
        detail = self.refused(self.chunks13, self.table13)
        self.assertIn('word 24', detail)
        self.assertIn('90', detail)
        detail = self.refused(self.chunks12, self.table12)
        self.assertIn('word 24', detail)
        self.assertIn('300', detail)

    def test_each_other_box_is_refused_and_so_are_the_boxes_of_the_older_rungs(self):
        for box in (0, 1, 5, 60, 89, 90, 91, 105, 109, 111, 120, 299, 300, 301, 360, 600, 1200, 1 << 32):
            blob = self.word(BOX_WORD, box)
            with self.subTest(box=box):
                self.refused(self.with_params(blob), self.rows_for(blob))

    def test_each_valid_flags_word_of_the_monitor_but_15_is_refused_with_the_box_of_110_and_so_are_the_invalid_ones(self):
        for flags in (*VALID_FLAGS, 2, 4, 5, 6, 7, 8, 9, 11, 14, 16, 19, 31, 63, 255, 1 << 32):
            blob = self.word(FLAGS_WORD, flags)
            with self.subTest(flags=flags):
                if flags == 15:
                    self.assertEqual(self.run_compare(self.with_params(blob), self.rows_for(blob))['params'], ((BOX_WORD, 90, 110),))
                else:
                    self.refused(self.with_params(blob), self.rows_for(blob))

    def test_a_params_chunk_with_the_box_of_110_and_the_hash_of_rung_13s_is_refused_and_so_is_one_not_put_back(self):
        sha13 = bytes.fromhex(self.pins14['RUNG13_PARAMS_SHA256'])
        self.refused(self.chunks, [dict(row, sha256=sha13) if row['dest'] == 0x4000 else row for row in self.table])
        self.refused(self.chunks, [dict(row, sha256=bytes(self.table13[1]['sha256'])) if row['dest'] == 0x4000 else row for row in self.table])
        self.refused(self.chunks, [dict(row, sha256=bytes(self.table12[1]['sha256'])) if row['dest'] == 0x4000 else row for row in self.table])

    def test_each_seeded_fault_of_the_guest_is_panel_mismatch_by_name(self):
        sha = lambda data: hashlib.sha256(data).digest()    # noqa: E731
        base, sep = self.pins12['SEP_AT'], self.pins12['SEP_BYTES']
        other = lambda i, **kw: [{**row, **kw} if n == i else row for n, row in enumerate(self.table)]    # noqa: E731
        with_data = lambda dest, data: [{**c, 'data': data} if c['dest'] == dest else c for c in self.chunks]    # noqa: E731
        disk_rows = [n for n, row in enumerate(self.table) if row['dest'] >= base + sep]
        zero_row = next(n for n in disk_rows if self.table[n]['flags'] & sb.CHUNK_ZERO)
        data_row = next(n for n in disk_rows[1:-1] if not self.table[n]['flags'] & sb.CHUNK_ZERO)
        handoff, tree = self.chunks[0]['data'], self.chunks[2]['data']
        flip = lambda blob, at: blob[:at] + bytes([blob[at] ^ 1]) + blob[at + 1:]    # noqa: E731
        preload_row = 4
        faults = {'a chunk before the preload differs': (self.chunks, other(3, sha256=sha(b'o'))), 'a chunk before the preload is shorter': (self.chunks, other(3, size=19)),
                  'a chunk before the preload is elsewhere': (self.chunks, other(3, dest=0x9001)), 'a chunk before the preload is missing': (self.chunks, self.table[:3] + self.table[4:]),
                  'a chunk is added before the preload': (self.chunks, [*self.table[:4], dict(kind=1, dest=0xD000, size=16, sha256=sha(b'x'), flags=0), *self.table[4:]]),
                  'the preload chunk is missing': (self.chunks, self.table[:preload_row] + self.table[preload_row + 1:]),
                  'the preload is at another address': (self.chunks, other(preload_row, dest=base + 0x4000)), 'the preload is another file': (self.chunks, other(preload_row, sha256=sha(b'other firmware'))),
                  'the preload is a ZERO chunk': (self.chunks, other(preload_row, flags=sb.CHUNK_ZERO)),
                  'PARAMS has an extra changed word': (with_data(0x4000, flip(self.params, 8 * 3)), self.table),
                  'PARAMS has the box and the end of rung 10': (with_data(0x4000, self.word(46, self.pins11['RUNG10_END'])), self.table),
                  'PARAMS has the box and another SEP interrupt': (with_data(0x4000, self.word(1048, 345)), self.table),
                  'PARAMS has the box and another preload size': (with_data(0x4000, self.word(1123, sep + 1)), self.table),
                  'PARAMS has the box and the next SEP word changed': (with_data(0x4000, flip(self.params, 8 * 1051)), self.table),
                  'PARAMS has the box and a byte of the box word changed': (with_data(0x4000, flip(self.params, 8 * BOX_WORD + 1)), self.table),
                  'PARAMS is shorter': (with_data(0x4000, self.params[:-8]), self.table), 'PARAMS is longer': (with_data(0x4000, self.params + bytes(8)), self.table),
                  'no data for PARAMS': ([c for c in self.chunks if c['dest'] != 0x4000], self.table),
                  'HANDOFF holds another end': (with_data(0x1000, handoff[:0x18] + struct.pack('<Q', 1) + handoff[0x20:]), self.table),
                  'HANDOFF has another command line': (with_data(0x1000, flip(handoff, 0x1000 + 0x6C + 40)), self.table), 'HANDOFF differs in another byte': (with_data(0x1000, flip(handoff, 0x100)), self.table),
                  'the tree differs in another property': (with_data(0x5000, tree.replace(b'compatible', b'compatibla')), self.table),
                  'a disk chunk is missing': (self.chunks, [row for n, row in enumerate(self.table) if n != disk_rows[1]]),
                  'a disk chunk is displaced': (self.chunks, other(disk_rows[1], dest=self.table[disk_rows[1]]['dest'] - sep)),
                  'a disk chunk differs': (self.chunks, other(data_row, sha256=sha(b'o'))), 'a disk chunk is not ZERO': (self.chunks, other(zero_row, flags=0)),
                  'a gap in the medium': (self.chunks, other(disk_rows[1], dest=self.table[disk_rows[1]]['dest'] + 16))}
        for what, (chunk_data, rows) in faults.items():
            with self.subTest(what):
                self.refused(chunk_data, rows)

    def test_the_whole_table_is_held_to_rung_13s_by_its_sha_256_and_the_size_and_count_are_rung_13s(self):
        detail = self.refused(pins14=dict(self.pins14, RUNG13_TABLE_SHA256='ab' * 32))
        self.assertIn('SHA-256', detail)
        self.refused(pins14=dict(self.pins14, RUNG13_TABLE_SHA256=r13b.table_sha256(self.table12)))
        self.refused(guest_bytes=4901)
        self.refused(self.chunks, [*self.table, dict(self.table[3])])
        self.refused(self.chunks, self.table[:-1])
        self.assertEqual(r13b.table_sha256(self.table13), self.pins14['RUNG13_TABLE_SHA256'])
        self.assertNotEqual(r13b.table_sha256(self.table), r13b.table_sha256(self.table13), 'the box changes the PARAMS row and so the table')

    def test_the_isc_the_root_and_the_gpt_are_held_through_rung_13s_comparison(self):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(isc=dict(self.isc, sha256='cd' * 32))
        self.assertIn('ISC of rung 12', caught.exception.detail)
        self.assertIn('against rung 13', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(pins12=dict(self.pins12, ROOT_SHA256='cd' * 32))
        self.assertIn('root partition', caught.exception.detail)

    def test_the_pins_are_rung_13s_own_bundle_and_the_one_word_that_the_form_changes(self):
        self.assertEqual((r14b.RUNG13_GUEST[:16], r14b.RUNG13_RECORD[:8], r14b.RUNG13_PARAMS_SHA256[:8], r14b.RUNG13_TABLE_SHA256[:8]), ('502cd7782bd9668f', '29437efe', '6be0a2c1', '4b080f79'))
        for pin in (r14b.RUNG13_RECORD, r14b.RUNG13_GUEST, r14b.RUNG13_PARAMS_SHA256, r14b.RUNG13_TABLE_SHA256):
            self.assertTrue(len(pin) == 64 and pin.strip('0123456789abcdef') == '')
        self.assertEqual((r14b.RUNG13_GUEST_BYTES, r14b.RUNG13_CHUNK_COUNT, r14b.BOX_S, r14b.RUNG13_BOX_S, r14b.BOX_WORD), (1_933_128_512, 348, 110, 90, BOX_WORD))
        self.assertEqual(r14b.EXPECTED_PARAMS, {BOX_WORD: (90, 110)}, 'one word and no other')
        self.assertEqual(ch.PARAMS_WATCHDOG, BOX_WORD, 'the box is watchdog_seconds, word 24 of struct params (probes/xnuboot/report_layout.c)')
        self.assertNotEqual(r14b.RUNG13_PARAMS_SHA256, r13b.RUNG12_PARAMS_SHA256, 'rung 13\'s PARAMS is not rung 12\'s')
        self.assertNotEqual(r14b.RUNG13_TABLE_SHA256, r13b.RUNG12_TABLE_SHA256)
        self.assertEqual((r14b.RUNG13_LABEL, r14b.RUNG14_LABEL), (r13b.RUNG13_LABEL, 'M1RUN-ACKPANIC-Z-RUNG14'))


class Builder(unittest.TestCase):
    def test_the_record_of_rung_14_is_built_with_its_label_and_is_under_the_held_limit(self):
        text = STATE['r14']
        self.assertTrue(text.startswith('SNAPINTOSH SP11 STICK BUNDLE - AUTHORISATION RECORD (format 1, label M1RUN-ACKPANIC-Z-RUNG14)'))
        self.assertLessEqual(len(text.encode()), M5.HELD_LIMIT)
        self.assertGreater(M5.HELD_LIMIT - len(text.encode()), 1024, 'the record is under the held limit with a margin: the real guest\'s numbers have the same width as the stand-in\'s')
        self.assertNotEqual(text, STATE['r13'])
        self.assertIn('BOX_S=110', text)

    def test_the_older_records_are_what_they_were_with_rung_14_in_the_tree(self):
        for name, key, again in (('13', 'r13', M13.record13), ('12', 'r12', M12.record12), ('11', 'r11', M11.record11), ('10', 'r10', M10.record10), ('9', 'r9', M9.record9)):
            code, text, err = again(f'again-{name}-r14')
            self.assertEqual((code, text), (0, STATE[key]), err)
        for key in ('r13', 'r12', 'r11', 'r10', 'r9', 'r8', 'r7'):
            with self.subTest(key):
                self.assertNotIn('rung 14', STATE[key].lower(), 'the older records say nothing of rung 14')
                self.assertNotIn('RUNG14', STATE[key])

    def test_a_build_with_the_approved_record_of_another_kind_is_refused_whichever_is_the_guest(self):
        approved = {'rung 13': STATE['r13'], 'rung 12': STATE['r12'], 'rung 11': STATE['r11'], 'rung 10': STATE['r10'], 'rung 9': STATE['r9'], 'rung 8': STATE['r8'], 'rung 7': STATE['r7']}
        for what, text in approved.items():
            with self.subTest(f'rung 14\'s guest under {what}\'s record'):
                code, out, err, written = build14('cross-14-' + what.replace(' ', ''), approved=text)
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists(), 'nothing is written')
        for what, builder in (('rung 13', M13.build13), ('rung 12', M12.build12), ('rung 11', M11.build11)):
            with self.subTest(f'{what}\'s guest under rung 14\'s record'):
                code, out, err, written = builder('cross-' + what.replace(' ', '') + '-with-14', approved=STATE['r14'])
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists())

    def test_the_approved_record_of_rung_14_builds_its_own_bundle_through_the_stand_in_loader(self):
        code, out, err, written = build14('own-14', approved=STATE['r14'])
        self.assertEqual(code, 0, err)
        self.assertTrue(any(written.rglob('GUEST.DAT')))

    def test_rung_14_without_the_isc_image_with_another_box_word_stores_or_profile_is_a_different_record_and_refused(self):
        code, out, err, written = build14('no-isc-14', isc_image=None)
        self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=GUEST_PROFILE_REFUSED'), err)
        self.assertFalse(written.exists())
        for what, over, names in (('box 60', dict(time_box_s=60), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED')), ('box 120', dict(time_box_s=120), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED')),
                                  ('box 600', dict(time_box_s=600), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED', 'OPTIONS_BAD')), ('box 109', dict(time_box_s=109), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED')),
                                  ('box 111', dict(time_box_s=111), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED')),
                                  ('word 361', dict(boot_arg='cpu_boot_timeout_secs=361'), ('BOOT_ARG_REFUSED',)), ('word 120', dict(boot_arg='cpu_boot_timeout_secs=120'), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED', 'BOOT_ARG_REFUSED')),
                                  ('two store classes', dict(stores='ram,el2_sysreg'), ('OPTIONS_BAD',)), ('rung 11 profile', dict(guest_profile=SEP), ('GUEST_PROFILE_REFUSED',))):
            with self.subTest(what):
                code, text, err = record14('refused-14-' + what.replace(' ', ''), **over)
                self.assertEqual(code, 1, err)
                self.assertIn(BT.refusal(text).split('=', 1)[1], names)

    def test_the_boxes_of_rungs_13_and_12_with_rung_14s_label_and_the_other_way_round_are_a_panel_mismatch_and_write_nothing(self):
        for box in (90, 300):
            code, text, err = record14(f'box{box}-label14', time_box_s=box)
            self.assertEqual((code, BT.refusal(text)), (1, 'REFUSED=PANEL_MISMATCH'), err)
        for label, name in ((M13.LABEL13, 'label13'), (M12.LABEL12, 'label12')):
            code, text, err = record14(f'box110-{name}', facts=BLD.facts_with(label))
            self.assertEqual((code, BT.refusal(text)), (1, 'REFUSED=PANEL_MISMATCH'), err)

    def test_the_comparison_of_rung_14_is_the_one_that_runs_for_its_box_and_the_older_ones_for_theirs(self):
        panel = STATE['r14-panel']
        self.assertEqual((panel['profile'], panel['isc'], panel['key_tail'], panel['rung14']['label']), (XARS, True, '+box110', r14b.RUNG14_LABEL))
        self.assertEqual(panel['rung14']['diff']['params'], ((BOX_WORD, 90, 110),))
        self.assertEqual((panel['rung12']['label'], panel['rung13']['label'], panel['rung12']['guest_sha16']), (r14b.RUNG14_LABEL, r14b.RUNG14_LABEL, panel['rung14']['guest_sha16']),
                         'the words of rungs 12 and 13 read this guest\'s label and digest')
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True, rung14=panel['rung14'], rung13=panel['rung13'])), pn.rungs.r14)
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True, rung13=panel['rung13'])), pn.rungs.r13)
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True)), pn.rungs.r12)
        self.assertEqual(pn.kind_key(dict(panel='console', boot_arg=W360, let_panic=True, panel_facts=panel)), pn.rungs.KEY14)
        self.assertEqual(pn.rungs.KEY14, pn.rungs.KEY12 + '+box110')
        self.assertEqual(pn.kind_key(dict(panel='console', boot_arg=W360, let_panic=True, panel_facts=dict(profile=XARS, isc=True, key_tail='+box90'))), pn.rungs.KEY13, 'rung 13\'s key is what it was')
        self.assertEqual(pn.kind_key(dict(panel='console', boot_arg=W360, let_panic=True, panel_facts=dict(profile=XARS, isc=True))), pn.rungs.KEY12, 'rung 12\'s key is what it was')
        self.assertEqual(len({pn.rungs.KEY12, pn.rungs.KEY13, pn.rungs.KEY14}), 3)


class Hygiene(unittest.TestCase):
    def test_the_new_files_are_under_the_size_of_a_file_of_this_tool_and_say_nothing_of_the_machine(self):
        for name in ('sp11_stick_bundle_rung14.py', 'sp11_stick_bundle_panel_rung14.py', 'sp11_stick_bundle_panel_rung14d.py', 'test-sp11-stick-monitor-rung14.py', 'test-sp11-stick-monitor-rung14-words.py'):
            data = (TOOLS / name).read_bytes()
            with self.subTest(name):
                self.assertLess(len(data), 51200)
                self.assertLess(data.count(b'\n'), 1500)
                self.assertTrue(data.splitlines()[1] == b'# SPDX-License-Identifier: MIT' or data.splitlines()[0] == b'# SPDX-License-Identifier: MIT')
                for private in (b'/Use' + b'rs/', b'sae' + b'ed', b'/Vol' + b'umes/'):
                    self.assertNotIn(private, data)


if __name__ == '__main__':
    unittest.main()
