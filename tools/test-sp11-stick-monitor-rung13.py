#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of the mechanism of rung 13, rung 12's form with the time box of 90 s (docs/SP11-VIRTUAL-SEP.md section 8; EXPERIMENTAL, hardware NOT RUN): the same form as rung 12
(`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 ... --guest-profile j700ap-26A428-m1-quiet-rtc-acm-sep-xars --isc-image`) with ONE different box, which is an eighth entry of the closed list
of forms (ch.RUNG13_FORM: rung 12's word and profile, a box of 90 s). Checked here: the closed list and the box that is refused in every other value, the refusals of the profile and of the box outside
their forms, and the comparison of the finished chunk table with rung 12's own (every seeded fault is PANEL_MISMATCH: each other box, each valid flags word of the monitor but 15 with the box, an extra
changed PARAMS word, a changed command-line word, a changed or moved chunk, the preload, the RAM disk, the ISC image, rung 12's own guest, and a table that is not rung 12's by its SHA-256); the pair of
the form (a swapped monitor digest is M1_REPORT_MISMATCH); the builder end to end through the stand-in loader, with the records of rungs 12 and older unchanged (the default-off check) and refused
against rung 13's and the other way round (AUTH_RECORD_MISMATCH, nothing written). The words of the record are tools/test-sp11-stick-monitor-rung13-words.py's, which takes its fixtures from here.

    python3 tools/test-sp11-stick-monitor-rung13.py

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

spec = importlib.util.spec_from_file_location('sp11_monitor_rung12_mechanism', TOOLS / 'test-sp11-stick-monitor-rung12.py')
M12 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M12)
M11, M10, M9, M5 = M12.M11, M12.M10, M12.M9, M12.M5
SCRATCH = ROOT / 'build' / 'sp11-monitor-rung13-test-scratch'
M12.SCRATCH = M11.SCRATCH = M10.SCRATCH = M9.SCRATCH = M5.SCRATCH = M5.PS.SCRATCH = M5.PT.SCRATCH = M5.PT.BLD.SCRATCH = M5.PT.AUTH.SCRATCH = SCRATCH
PS, PT, pn, m1, BT, ch, sb, BLD, AUTH = M5.PS, M5.PT, M5.pn, M5.m1, M5.BT, M5.ch, M5.sb, M5.BLD, M5.AUTH
import sp11_stick_bundle_profile as gpb  # noqa: E402
import sp11_stick_bundle_rootbundle as rb  # noqa: E402
import sp11_stick_bundle_rung10 as r10b  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402

STATE, W360 = M5.STATE, M9.W360
SEP, XARS = gpb.SEP, gpb.XARS
LABEL13 = 'RUNG13'
BOX_WORD, FLAGS_WORD = 24, 1050
VALID_FLAGS = M12.VALID_FLAGS


def fake_compare13(chunks, table, guest_bytes, nodes, isc):
    """What `compare` returns for the stand-in loader's filler guest (the real comparison has its own tests below): rung 12's fake numbers, with this build's node count, and the box."""
    return dict(diff=M12.fake_compare12(chunks, table, guest_bytes, nodes, isc), params=((BOX_WORD, 300, 90),), table_sha256=r13b.RUNG12_TABLE_SHA256)


@contextlib.contextmanager
def patched13():
    with M12.patched12(), mock.patch.object(r13b, 'compare', fake_compare13):
        yield


def over13(over):
    """The arguments of a build of rung 13 over the stand-in loader: rung 12's with the box of 90 s and the facts label RUNG13."""
    return M9.over9({'facts': BLD.facts_with(LABEL13), 'guest_profile': XARS, 'time_box_s': 90, **M10.ISC_ARGS, **over})


def record13(name, let_panic=True, **over):
    """(code, text, err) of the record of rung 13 from the stand-in loader."""
    args = M5.args5(name, 90, **over13(over))
    with patched13(), PS.stand_in():
        return BT.cli(['authorisation-template', 'real', *M9.opts9(args, let_panic)])


def build13(name, approved=None, **over):
    """(code, text, err, out) of a build of rung 13 with the approved record `approved` (its own by default)."""
    out, args = SCRATCH / 'out' / name, M5.args5(name, 90, **over13(over))
    with patched13(), PS.stand_in():
        text = approved if approved is not None else BT.cli(['authorisation-template', 'real', *M9.opts9(dict(args))])[1]
        argv = ['real', *M9.opts9(dict(args)), '--out', out, '--no-manifest', '--authorisation', BT.write(SCRATCH / 'records' / f'{name}.txt', text.encode())]
        return (*BT.cli(argv), out)


def setUpModule():
    M12.setUpModule()
    code, text, err = record13('setup-r13')
    assert code == 0, err
    STATE['r13'] = text
    made, real_with = [], r13b.with_guest

    def spy(*args):
        made.append(real_with(*args))
        return made[-1]
    with mock.patch.object(r13b, 'with_guest', spy):
        code, text, err = record13('setup-r13-panel')
    assert code == 0, err
    STATE['r13-panel'] = made[0]


def tearDownModule():
    M12.tearDownModule()


def universe13():
    """A small universe with the rules of rung 13's comparison, from rung 12's own (M12.universe12): rung 12's guest is four chunks outside the RAM disk, the preload and the displaced medium, with the box
    at 300 and the flags word at 15; rung 13's is the same with the box at 90. Returns (the pins for r13b, those for r12b, r11b, r10b, rung 12's chunks and table, rung 13's chunks and table, the ISC's facts)."""
    pins12, pins11, pins10b, chunks11, table11, chunks12, table12, isc = M12.universe12()
    params12 = chunks12[1]['data']
    params13 = params12[:8 * BOX_WORD] + struct.pack('<Q', 90) + params12[8 * BOX_WORD + 8:]
    chunks13 = [dict(c, data=params13) if c['dest'] == 0x4000 else c for c in chunks12]
    table13 = [dict(row, sha256=hashlib.sha256(params13).digest()) if row['dest'] == 0x4000 else row for row in table12]
    pins13 = dict(RUNG12_PARAMS_SHA256=hashlib.sha256(params12).hexdigest(), RUNG12_TABLE_SHA256=r13b.table_sha256(table12), RUNG12_GUEST_BYTES=4900, RUNG12_CHUNK_COUNT=len(table12), PARAMS_AT=1)
    return pins13, pins12, pins11, pins10b, chunks12, table12, chunks13, table13, isc


class Form(unittest.TestCase):
    def test_the_closed_list_is_nine_forms_and_the_box_form_is_rung_12s_word_and_profile_with_a_box_of_90(self):
        self.assertEqual(ch.ACK_FORMS, (ch.RUNG5_FORM, ch.RUNG6_FORM, ch.RUNG7_FORM, ch.RUNG8_FORM, ch.RUNG9_FORM, ch.RUNG11_FORM, ch.RUNG12_FORM, ch.RUNG13_FORM, ch.RUNG14_FORM, ch.RUNG17_FORM, ch.RUNG18_FORM))
        self.assertEqual((ch.RUNG13_FORM, ch.RUNG13_BOX_S), ((*ch.RUNG12_FORM[:2], 90, XARS), 90))
        self.assertEqual(ch.FORM_PROFILE, {ch.RUNG7_FORM: gpb.QUIET, ch.RUNG8_FORM: gpb.RTC, ch.RUNG9_FORM: gpb.ROOT, ch.RUNG11_FORM: SEP, ch.RUNG12_FORM: XARS, ch.RUNG13_FORM: XARS, ch.RUNG14_FORM: XARS, ch.RUNG17_FORM: XARS, ch.RUNG18_FORM: XARS})
        self.assertEqual((gpb.FORM_PROFILES, gpb.RUNG_OF[XARS], gpb.mark_of(XARS)), ((gpb.QUIET, gpb.RTC, gpb.ROOT, SEP, XARS), 12, 'Z-'), 'the profile and its mark are rung 12\'s: no new profile')
        self.assertEqual(ch.LET_PANIC_FORMS_TEXT.count('--guest-profile'), 7)
        self.assertIn('--time-box-s 90', ch.LET_PANIC_FORMS_TEXT)
        self.assertLess(ch.RUNG13_BOX_S, ch.RUNG9_FORM[2], 'the box is shorter than rung 12\'s')
        self.assertLess(ch.RUNG13_BOX_S, int(ch.RUNG9_FORM[1].split('=')[1]), 'cpu_boot_timeout_secs=360 (the panic for the CPU that never comes, about 362 s after the call) is far outside the box')

    def test_the_box_of_the_form_is_90_and_every_other_box_is_refused_for_the_profile_and_for_the_word(self):
        word = ch.RUNG9_FORM[1]
        self.assertTrue(ch.let_panic_form_ok('console', word, 90, 'ack', XARS))
        self.assertTrue(ch.let_panic_form_ok('console', word, 300, 'ack', XARS), 'rung 12\'s form is still a form')
        for box in (0, 1, 5, 60, 89, 91, 105, 120, 299, 301, 360, 600, 1200):
            with self.subTest(box=box):
                self.assertFalse(ch.let_panic_form_ok('console', word, box, 'ack', XARS))
                with self.assertRaises(ch.Refused) as caught:
                    m1.check_let_panic(True, 'console', word, box, True, 'ack', XARS)
                self.assertIn(caught.exception.name, ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED'))
        self.assertFalse(ch.let_panic_form_ok('console', word, 90, 'ack', SEP), 'rung 11\'s profile has no box of 90 s')
        self.assertFalse(ch.let_panic_form_ok('console', word, 90, 'ack', gpb.ROOT))
        self.assertFalse(ch.let_panic_form_ok('console', word, 90, 'ack', None), 'the base board has no box of 90 s with this word')
        self.assertFalse(ch.let_panic_form_ok('console', 'cpu_boot_timeout_secs=120', 90, 'ack', XARS), 'the word is the form\'s')
        self.assertFalse(ch.let_panic_form_ok('console', word, 90, 'stop', XARS), 'the plain monitor has no root form')
        for profile in (SEP, gpb.ROOT, None):
            with self.subTest(profile=profile), self.assertRaises(ch.Refused) as caught:
                m1.check_let_panic(True, 'console', word, 90, True, 'ack', profile)
            self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        m1.check_let_panic(True, 'console', word, 90, True, 'ack', XARS)
        m1.check_let_panic(True, 'console', word, 300, True, 'ack', XARS)

    def test_the_profile_is_refused_in_every_other_form_and_names_both_boxes(self):
        gpb.check_form(XARS, ch.RUNG9_FORM[1], True, 'ack', 'console', True, 90)
        gpb.check_form(XARS, ch.RUNG9_FORM[1], True, 'ack', 'console', True, 300)
        for box in (60, 89, 120, 600):
            with self.subTest(box=box), self.assertRaises(ch.Refused) as caught:
                gpb.check_form(XARS, ch.RUNG9_FORM[1], True, 'ack', 'console', True, box)
            self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
            self.assertIn('300 or 90', caught.exception.detail)
            self.assertIn('rung 13', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(XARS, ch.RUNG9_FORM[1], False, 'ack', 'console', True, 90)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(SEP, ch.RUNG9_FORM[1], True, 'ack', 'console', True, 90)
        self.assertNotIn('rung 13', caught.exception.detail, 'rung 11\'s refusal does not name rung 13')

    def test_the_box_cap_of_the_root_carry_pair_admits_90_and_refuses_more_than_1200(self):
        m1.check_options(7, False, 90, 'console', 0, W360, True, 'ack', XARS)
        for box in (0, 1201):
            with self.subTest(box=box), self.assertRaises(ch.Refused) as caught:
                m1.check_options(7, False, box, 'console', 0, W360, True, 'ack', XARS)
            self.assertEqual(caught.exception.name, 'OPTIONS_BAD')
        with self.assertRaises(ch.Refused) as caught:
            m1.check_options(3, False, 90, 'console', 0, W360, True, 'ack', XARS)
        self.assertEqual(caught.exception.name, 'OPTIONS_BAD', 'the three store classes are the form\'s')

    def test_the_pair_of_the_form_is_the_root_carry_pair_and_a_swapped_monitor_digest_is_refused(self):
        self.assertEqual(m1.ACK_PAIRS[XARS], m1.ACK_PAIRS[gpb.ROOT])
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS):
            m1.check_pair_form('ack', W360, m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256, XARS)
            for what, monitor, reporter in (('the monitor of rungs 5 to 8', m1.ACK_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256), ('a made-up monitor', '00' * 32, m1.ROOT_CARRY_REPORTER_SHA256),
                                            ('the reporter of rung 6', m1.ROOT_CARRY_MONITOR_SHA256, m1.ACK_REPORTER6_SHA256)):
                with self.subTest(what), self.assertRaises(ch.Refused) as caught:
                    m1.check_pair_form('ack', W360, monitor, reporter, XARS)
                self.assertEqual(caught.exception.name, 'M1_REPORT_MISMATCH')

    def test_the_label_of_rung_13_is_the_only_one_the_comparison_admits_and_is_23_characters(self):
        self.assertEqual((r13b.RUNG13_LABEL, len(r13b.RUNG13_LABEL), r13b.RUNG12_LABEL), ('M1RUN-ACKPANIC-Z-RUNG13', 23, 'M1RUN-ACKPANIC-Z-RUNG12'))
        for label in (r13b.RUNG12_LABEL, 'M1RUN-ACKPANIC-P-RUNG13', 'M1RUN-ACKPANIC-Z-RUNG11'):
            with self.subTest(label), self.assertRaises(ch.Refused) as caught:
                r13b.with_guest({}, XARS, dict(build_label=label), [], [], b'', 352, M11.ISC_INFO)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        with self.assertRaises(ch.Refused) as caught:
            r13b.with_guest({}, XARS, dict(build_label=r13b.RUNG13_LABEL), [], [], b'', 352, None)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        with self.assertRaises(ch.Refused) as caught:      # rung 12's comparison, which a box of 300 still reaches, refuses rung 13's label
            r12b.with_guest({}, XARS, dict(build_label=r13b.RUNG13_LABEL), [], [], b'', 352, M11.ISC_INFO)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')


class Compare(unittest.TestCase):
    def setUp(self):
        self.pins13, self.pins12, self.pins11, self.pins10b, self.chunks12, self.table12, self.chunks, self.table, self.isc = universe13()
        self.params = self.chunks[1]['data']

    def run_compare(self, chunks=None, table=None, isc=None, pins13=None, pins12=None, guest_bytes=None):
        with mock.patch.multiple(r13b, **(pins13 or self.pins13)), mock.patch.multiple(r12b, **(pins12 or self.pins12)), mock.patch.multiple(r11b, **self.pins11), mock.patch.multiple(r10b, **self.pins10b), \
                mock.patch.object(r12b, 'pt', mock.Mock(BASE_NODES=395)):
            return r13b.compare(chunks or self.chunks, table or self.table, guest_bytes or 4900, 352, isc or self.isc)

    def refused(self, *args, **kw):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(*args, **kw)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        return caught.exception.detail

    def with_params(self, params):
        return [dict(c, data=params) if c['dest'] == 0x4000 else c for c in self.chunks]

    def word(self, w, value):
        return self.params[:8 * w] + struct.pack('<Q', value) + self.params[8 * w + 8:]

    def test_the_comparison_reads_the_small_universe_and_says_what_differs(self):
        diff = self.run_compare()
        self.assertEqual(diff['params'], ((BOX_WORD, 300, 90),))
        self.assertEqual(diff['table_sha256'], self.pins13['RUNG12_TABLE_SHA256'])
        inner = diff['diff']
        self.assertEqual((inner['before'], inner['put_back'], inner['count'], inner['nodes'], inner['guest_bytes']), (4, 1, len(self.table), (395, 352), (4900, 4900)))
        self.assertEqual(inner['params'], ((FLAGS_WORD, 7, 15),), 'rung 12\'s own difference from rung 11\'s is what the inner comparison reports')
        self.assertEqual((inner['preload']['dest'], inner['preload']['sha256']), (self.pins12['SEP_AT'], self.pins12['SEP_SHA256']))

    def test_rung_12s_own_guest_has_not_the_box_of_90_and_is_refused_by_name(self):
        detail = self.refused(self.chunks12, self.table12)
        self.assertIn('word 24', detail)
        self.assertIn('300', detail)

    def test_each_other_box_is_refused(self):
        for box in (0, 1, 5, 60, 89, 91, 105, 120, 299, 300, 301, 360, 600, 1200, 1 << 32):
            blob = self.word(BOX_WORD, box)
            table = [dict(row, sha256=hashlib.sha256(blob).digest()) if row['dest'] == 0x4000 else row for row in self.table]
            with self.subTest(box=box):
                self.refused(self.with_params(blob), table)

    def test_each_valid_flags_word_of_the_monitor_but_15_is_refused_with_the_box_of_90_and_so_are_the_invalid_ones(self):
        for flags in (*VALID_FLAGS, 2, 4, 5, 6, 8, 9, 14, 16, 31, 63, 255, 1 << 32):
            blob = self.word(FLAGS_WORD, flags)
            table = [dict(row, sha256=hashlib.sha256(blob).digest()) if row['dest'] == 0x4000 else row for row in self.table]
            with self.subTest(flags=flags):
                if flags == 15:
                    self.assertEqual(self.run_compare(self.with_params(blob), table)['params'], ((BOX_WORD, 300, 90),))
                else:
                    self.refused(self.with_params(blob), table)

    def test_a_params_chunk_with_the_box_of_90_and_the_hash_of_rung_12s_is_refused_and_so_is_one_not_put_back(self):
        sha12 = bytes.fromhex(self.pins13['RUNG12_PARAMS_SHA256'])
        self.refused(self.chunks, [dict(row, sha256=sha12) if row['dest'] == 0x4000 else row for row in self.table])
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

    def test_the_whole_table_is_held_to_rung_12s_by_its_sha_256_and_the_size_and_count_are_rung_12s(self):
        detail = self.refused(pins13=dict(self.pins13, RUNG12_TABLE_SHA256='ab' * 32))
        self.assertIn('SHA-256', detail)
        self.refused(guest_bytes=4901)
        self.refused(self.chunks, [*self.table, dict(self.table[3])])
        self.refused(self.chunks, self.table[:-1])
        self.assertEqual(r13b.table_sha256(self.table12), self.pins13['RUNG12_TABLE_SHA256'])
        self.assertNotEqual(r13b.table_sha256(self.table), r13b.table_sha256(self.table12), 'the box changes the PARAMS row and so the table')

    def test_the_isc_the_root_and_the_gpt_are_held_to_rung_10s_through_rung_12s_comparison(self):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(isc=dict(self.isc, sha256='cd' * 32))
        self.assertIn('ISC of rung 12', caught.exception.detail)
        self.assertIn('against rung 12', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(pins12=dict(self.pins12, ROOT_SHA256='cd' * 32))
        self.assertIn('root partition', caught.exception.detail)

    def test_the_pins_are_rung_12s_own_bundle_and_the_one_word_that_the_form_changes(self):
        self.assertEqual((r13b.RUNG12_GUEST[:16], r13b.RUNG12_RECORD[:8], r13b.RUNG12_PARAMS_SHA256[:8], r13b.RUNG12_TABLE_SHA256[:8]), ('8e25966e1596b1d8', '7f57bebf', '44e0c345', 'ee742ef8'))
        for pin in (r13b.RUNG12_RECORD, r13b.RUNG12_GUEST, r13b.RUNG12_PARAMS_SHA256, r13b.RUNG12_TABLE_SHA256):
            self.assertTrue(len(pin) == 64 and pin.strip('0123456789abcdef') == '')
        self.assertEqual((r13b.RUNG12_GUEST_BYTES, r13b.RUNG12_CHUNK_COUNT, r13b.BOX_S, r13b.RUNG12_BOX_S, r13b.BOX_WORD), (1_933_128_512, 348, 90, 300, BOX_WORD))
        self.assertEqual(r13b.EXPECTED_PARAMS, {BOX_WORD: (300, 90)}, 'one word and no other')
        self.assertEqual(ch.PARAMS_WATCHDOG, BOX_WORD, 'the box is watchdog_seconds, word 24 of struct params (probes/xnuboot/report_layout.c)')
        self.assertNotEqual(r13b.RUNG12_PARAMS_SHA256, r12b.RUNG11_PATCHED_ROWS[r12b.PARAMS_AT][3], 'rung 12\'s PARAMS is not rung 11\'s')
        self.assertEqual((r13b.RUNG12_LABEL, r13b.RUNG13_LABEL), (r12b.RUNG12_LABEL, 'M1RUN-ACKPANIC-Z-RUNG13'))


class Builder(unittest.TestCase):
    def test_the_record_of_rung_13_is_built_with_its_label_and_is_under_the_held_limit(self):
        text = STATE['r13']
        self.assertTrue(text.startswith('SNAPINTOSH SP11 STICK BUNDLE - AUTHORISATION RECORD (format 1, label M1RUN-ACKPANIC-Z-RUNG13)'))
        self.assertLessEqual(len(text.encode()), M5.HELD_LIMIT)
        self.assertGreater(M5.HELD_LIMIT - len(text.encode()), 1024, 'the record is under the held limit with a margin: the real guest\'s numbers have the same width as the stand-in\'s')
        self.assertNotEqual(text, STATE['r12'])
        self.assertIn('BOX_S=90', text)

    def test_the_older_records_are_what_they_were_with_rung_13_in_the_tree(self):
        code, text, err = M12.record12('again-12-r13')
        self.assertEqual((code, text), (0, STATE['r12']), err)
        code, text, err = M11.record11('again-11-r13')
        self.assertEqual((code, text), (0, STATE['r11']), err)
        code, text, err = M10.record10('again-10-r13')
        self.assertEqual((code, text), (0, STATE['r10']), err)
        code, text, err = M9.record9('again-9-r13')
        self.assertEqual((code, text), (0, STATE['r9']), err)
        for key in ('r12', 'r11', 'r10', 'r9', 'r8', 'r7'):
            with self.subTest(key):
                self.assertNotIn('rung 13', STATE[key].lower(), 'the older records say nothing of rung 13')
                self.assertNotIn('RUNG13', STATE[key])

    def test_a_build_with_the_approved_record_of_another_kind_is_refused_whichever_is_the_guest(self):
        approved = {'rung 12': STATE['r12'], 'rung 11': STATE['r11'], 'rung 10': STATE['r10'], 'rung 9': STATE['r9'], 'rung 8': STATE['r8'], 'rung 7': STATE['r7']}
        for what, text in approved.items():
            with self.subTest(f'rung 13\'s guest under {what}\'s record'):
                code, out, err, written = build13('cross-13-' + what.replace(' ', ''), approved=text)
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists(), 'nothing is written')
        with self.subTest('rung 12\'s guest under rung 13\'s record'):
            code, out, err, written = M12.build12('cross-12-with-13', approved=STATE['r13'])
            self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
            self.assertFalse(written.exists())
        with self.subTest('rung 11\'s guest under rung 13\'s record'):
            code, out, err, written = M11.build11('cross-11-with-13', approved=STATE['r13'])
            self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
            self.assertFalse(written.exists())

    def test_the_approved_record_of_rung_13_builds_its_own_bundle_through_the_stand_in_loader(self):
        code, out, err, written = build13('own-13', approved=STATE['r13'])
        self.assertEqual(code, 0, err)
        self.assertTrue(any(written.rglob('GUEST.DAT')))

    def test_rung_13_without_the_isc_image_with_another_box_word_stores_or_profile_is_a_different_record_and_refused(self):
        code, out, err, written = build13('no-isc-13', isc_image=None)
        self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=GUEST_PROFILE_REFUSED'), err)
        self.assertFalse(written.exists())
        for what, over, names in (('box 60', dict(time_box_s=60), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED')), ('box 120', dict(time_box_s=120), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED')),
                                  ('box 600', dict(time_box_s=600), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED', 'OPTIONS_BAD')), ('box 89', dict(time_box_s=89), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED')),
                                  ('word 361', dict(boot_arg='cpu_boot_timeout_secs=361'), ('BOOT_ARG_REFUSED',)), ('word 120', dict(boot_arg='cpu_boot_timeout_secs=120'), ('LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED', 'BOOT_ARG_REFUSED')),
                                  ('two store classes', dict(stores='ram,el2_sysreg'), ('OPTIONS_BAD',)), ('rung 11 profile', dict(guest_profile=SEP), ('GUEST_PROFILE_REFUSED',))):
            with self.subTest(what):
                code, text, err = record13('refused-13-' + what.replace(' ', ''), **over)
                self.assertEqual(code, 1, err)
                self.assertIn(BT.refusal(text).split('=', 1)[1], names)

    def test_rung_12s_box_with_rung_13s_label_and_the_other_way_round_is_a_panel_mismatch_and_writes_nothing(self):
        code, text, err = record13('box300-label13', time_box_s=300)
        self.assertEqual((code, BT.refusal(text)), (1, 'REFUSED=PANEL_MISMATCH'), err)
        code, text, err = record13('box90-label12', facts=BLD.facts_with(M12.LABEL12))
        self.assertEqual((code, BT.refusal(text)), (1, 'REFUSED=PANEL_MISMATCH'), err)

    def test_the_comparison_of_rung_13_is_the_one_that_runs_for_its_box_and_rung_12s_for_300(self):
        panel = STATE['r13-panel']
        self.assertEqual((panel['profile'], panel['isc'], panel['key_tail'], panel['rung13']['label']), (XARS, True, '+box90', r13b.RUNG13_LABEL))
        self.assertEqual(panel['rung13']['diff']['params'], ((BOX_WORD, 300, 90),))
        self.assertEqual((panel['rung12']['label'], panel['rung12']['guest_sha16']), (r13b.RUNG13_LABEL, panel['rung13']['guest_sha16']), 'rung 12\'s words read this guest\'s label and digest')
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True, rung13=panel['rung13'])), pn.rungs.r13)
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True)), pn.rungs.r12)
        self.assertEqual(pn.kind_key(dict(panel='console', boot_arg=W360, let_panic=True, panel_facts=panel)), pn.rungs.KEY13)
        self.assertEqual(pn.kind_key(dict(panel='console', boot_arg=W360, let_panic=True, panel_facts=dict(profile=XARS, isc=True))), pn.rungs.KEY12, 'rung 12\'s key is what it was')


class Hygiene(unittest.TestCase):
    def test_the_new_files_are_under_the_size_of_a_file_of_this_tool_and_say_nothing_of_the_machine(self):
        for name in ('sp11_stick_bundle_rung13.py', 'sp11_stick_bundle_panel_rung13.py', 'sp11_stick_bundle_panel_rung13d.py', 'test-sp11-stick-monitor-rung13.py', 'test-sp11-stick-monitor-rung13-words.py'):
            data = (TOOLS / name).read_bytes()
            with self.subTest(name):
                self.assertLess(len(data), 51200)
                self.assertLess(data.count(b'\n'), 1500)
                self.assertTrue(data.splitlines()[1] == b'# SPDX-License-Identifier: MIT' or data.splitlines()[0] == b'# SPDX-License-Identifier: MIT')
                for private in (b'/Use' + b'rs/', b'sae' + b'ed', b'/Vol' + b'umes/'):
                    self.assertNotIn(private, data)


if __name__ == '__main__':
    unittest.main()
