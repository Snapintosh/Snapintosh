#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of the mechanism of rung 12, rung 11's form with the xART service of the virtual SEP (docs/SP11-VIRTUAL-SEP.md section 6; EXPERIMENTAL, hardware NOT RUN): the same form as rung 11
(`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 --time-box-s 300 ... --isc-image`) with ONE different profile, `j700ap-26A428-m1-quiet-rtc-acm-sep-xars`, which is a seventh entry of the closed
list of forms (ch.RUNG12_FORM: rung 9's box, word and pair, its own profile). Checked here: the closed list, the refusals of the profile outside its form, and the comparison of the finished chunk table with the
pinned table of rung 11's own bundle on a small universe that has the same rules (every seeded fault is PANEL_MISMATCH: each valid flags word of the monitor but 15 and a few invalid ones, an extra changed PARAMS
word, a changed box or command-line word, a missing xART change, a changed tree, a moved or changed preload, a displaced or changed disk chunk, the ISC image); the pair of the form (a swapped monitor digest is
M1_REPORT_MISMATCH); the builder end to end through the stand-in loader, with the records of rung 11 and the older ones unchanged (the default-off check) and refused against rung 12's (AUTH_RECORD_MISMATCH,
nothing written). The words of the record are tools/test-sp11-stick-monitor-rung12-words.py's, which takes its fixtures from here.

    python3 tools/test-sp11-stick-monitor-rung12.py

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

spec = importlib.util.spec_from_file_location('sp11_monitor_rung11_mechanism', TOOLS / 'test-sp11-stick-monitor-rung11.py')
M11 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M11)
M10, M9, M5 = M11.M10, M11.M9, M11.M5
SCRATCH = ROOT / 'build' / 'sp11-monitor-rung12-test-scratch'
M11.SCRATCH = M10.SCRATCH = M9.SCRATCH = M5.SCRATCH = M5.PS.SCRATCH = M5.PT.SCRATCH = M5.PT.BLD.SCRATCH = M5.PT.AUTH.SCRATCH = SCRATCH
PS, PT, pn, m1, BT, ch, sb, BLD, AUTH = M5.PS, M5.PT, M5.pn, M5.m1, M5.BT, M5.ch, M5.sb, M5.BLD, M5.AUTH
import sp11_stick_bundle_profile as gpb  # noqa: E402
import sp11_stick_bundle_rootbundle as rb  # noqa: E402
import sp11_stick_bundle_rung10 as r10b  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402

STATE, W360 = M5.STATE, M9.W360
SEP, XARS = gpb.SEP, gpb.XARS
LABEL12 = 'RUNG12'
FLAGS_WORD = 1050
VALID_FLAGS = (0, 1, 3, 7, 11, 15, 19, 27, 59)        # compat/device/device_core.c: the values that the monitor's own check of the SEP ASC model accepts
ISC_INFO = M11.ISC_INFO
# What `compare` returns for the real guest: the numbers of the session's host build (the regeneration script checks them against the real kernelcache, the real root and the real ISC image).
REAL_DIFF12 = dict(count=348, before=48, put_back=1, dt_bytes=(328_176, 328_176), avail=(r11b.RUNG11_END, r11b.RUNG11_END), preload=dict(dest=r11b.SEP_AT, bytes=r11b.SEP_BYTES, sha256=r11b.SEP_SHA256),
                   params=((FLAGS_WORD, 7, 15),), medium=M11.REAL_DIFF11['medium'], isc=M11.REAL_DIFF11['isc'], table_room=1024 - 348)


def fake_compare12(chunks, table, guest_bytes, nodes, isc):
    """What `compare` returns for the stand-in loader's filler guest (which is not rung 11's: the real comparison has its own tests below): the real numbers, with this build's node count."""
    return dict(REAL_DIFF12, nodes=(395, nodes), guest_bytes=(r12b.RUNG11_GUEST_BYTES, 1_933_128_512))


@contextlib.contextmanager
def patched12():
    with M9.patched(), mock.patch.object(rb, 'guest', M11.stand_in_guest11), mock.patch.object(r12b, 'compare', fake_compare12):
        yield


def over12(over):
    """The arguments of a build of rung 12 over the stand-in loader: rung 9's with the ISC image, the xART profile and the facts label RUNG12."""
    return M9.over9({'facts': BLD.facts_with(LABEL12), 'guest_profile': XARS, **M10.ISC_ARGS, **over})


def record12(name, let_panic=True, **over):
    """(code, text, err) of the record of rung 12 from the stand-in loader."""
    args = M5.args5(name, 300, **over12(over))
    with patched12(), PS.stand_in():
        return BT.cli(['authorisation-template', 'real', *M9.opts9(args, let_panic)])


def build12(name, approved=None, **over):
    """(code, text, err, out) of a build of rung 12 with the approved record `approved` (its own by default)."""
    out, args = SCRATCH / 'out' / name, M5.args5(name, 300, **over12(over))
    with patched12(), PS.stand_in():
        text = approved if approved is not None else BT.cli(['authorisation-template', 'real', *M9.opts9(dict(args))])[1]
        argv = ['real', *M9.opts9(dict(args)), '--out', out, '--no-manifest', '--authorisation', BT.write(SCRATCH / 'records' / f'{name}.txt', text.encode())]
        return (*BT.cli(argv), out)


def setUpModule():
    M11.setUpModule()
    code, text, err = record12('setup-r12')
    assert code == 0, err
    STATE['r12'] = text
    made, real_with = [], r12b.with_guest

    def spy(*args):
        made.append(real_with(*args))
        return made[-1]
    with mock.patch.object(r12b, 'with_guest', spy):
        code, text, err = record12('setup-r12-panel')
    assert code == 0, err
    STATE['r12-panel'] = made[0]


def tearDownModule():
    M11.tearDownModule()


def universe12():
    """A small universe with the rules of rung 12's comparison, from rung 11's own (M11.universe): rung 11's guest is four chunks outside the RAM disk (HANDOFF chunk 0, PARAMS, the device tree and one that
    stays), the preload and the displaced medium; rung 12's is the same with the flags word of PARAMS at 15. Returns (the pins for r12b, those for r11b, those for r10b, rung 11's chunks, rung 11's table, rung 12's
    chunks, rung 12's table, the ISC's facts)."""
    pins11, pins10b, chunks10, table10, chunks11, table11, isc = M11.universe()
    sha = lambda data: hashlib.sha256(bytes(data)).hexdigest()    # noqa: E731
    params11 = chunks11[1]['data']
    params12 = params11[:8 * FLAGS_WORD] + struct.pack('<Q', 15) + params11[8 * FLAGS_WORD + 8:]
    chunks12 = [dict(c, data=params12) if c['dest'] == 0x4000 else c for c in chunks11]
    table12 = [dict(row, sha256=hashlib.sha256(params12).digest()) if row['dest'] == 0x4000 else row for row in table11]
    rows11 = {i: (table11[i]['kind'], table11[i]['dest'], table11[i]['size'], bytes(table11[i]['sha256']).hex()) for i in (0, 1, 2)}
    base, sep = pins11['SEP_AT'], pins11['SEP_BYTES']
    disk11 = [row for row in table11 if row['dest'] >= base + sep]
    text = ''.join(f'{r["kind"]} {r["dest"]:#x} {r["size"]} {bytes(r["sha256"]).hex()}\n' for r in disk11)
    pins12 = dict(SEP_AT=base, SEP_BYTES=sep, SEP_SHA256=pins11['SEP_SHA256'], DISK_AT=base + sep, PARAMS_AT=1, RUNG11_PATCHED_ROWS=rows11, RUNG11_DISK_ROWS_SHA256=sha(text.encode()), RUNG11_END=pins11['RUNG11_END'],
                  RUNG11_GUEST_BYTES=4900, RUNG11_CHUNK_COUNT=len(table11), ISC_SHA256=pins11['ISC_SHA256'], ROOT_SHA256=pins11['ROOT_SHA256'])
    return pins12, pins11, pins10b, chunks11, table11, chunks12, table12, isc


class Form(unittest.TestCase):
    def test_the_closed_list_is_nine_forms_and_the_xart_form_is_rung_9s_box_and_word_with_its_own_profile(self):
        self.assertEqual(ch.ACK_FORMS, (ch.RUNG5_FORM, ch.RUNG6_FORM, ch.RUNG7_FORM, ch.RUNG8_FORM, ch.RUNG9_FORM, ch.RUNG11_FORM, ch.RUNG12_FORM, ch.RUNG13_FORM, ch.RUNG14_FORM, ch.RUNG17_FORM, ch.RUNG18_FORM))
        self.assertEqual(ch.RUNG12_FORM, (*ch.RUNG9_FORM[:3], XARS))
        self.assertEqual(ch.RUNG12_PROFILE, ch.RUNG11_PROFILE + '-xars')
        self.assertEqual(ch.FORM_PROFILE, {ch.RUNG7_FORM: gpb.QUIET, ch.RUNG8_FORM: gpb.RTC, ch.RUNG9_FORM: gpb.ROOT, ch.RUNG11_FORM: SEP, ch.RUNG12_FORM: XARS, ch.RUNG13_FORM: XARS, ch.RUNG14_FORM: XARS, ch.RUNG17_FORM: XARS, ch.RUNG18_FORM: XARS})
        self.assertEqual((gpb.FORM_PROFILES, gpb.RUNG_OF[XARS], gpb.mark_of(XARS), ch.ROOT_PROFILES), ((gpb.QUIET, gpb.RTC, gpb.ROOT, SEP, XARS), 12, 'Z-', (gpb.ROOT, SEP, XARS)))
        self.assertEqual(ch.LET_PANIC_FORMS_TEXT.count('--guest-profile'), 7)
        self.assertTrue(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 300, 'ack', XARS))
        self.assertTrue(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 300, 'ack', SEP), 'rung 11\'s form is still a form')
        self.assertFalse(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 120, 'ack', XARS), 'the box is the form\'s')
        self.assertFalse(ch.let_panic_form_ok('console', 'cpu_boot_timeout_secs=120', 300, 'ack', XARS), 'the word is the form\'s')
        self.assertFalse(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 300, 'stop', XARS), 'the plain monitor has no root form')
        self.assertFalse(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 300, 'ack', gpb.QUIET), 'the quiet profile is not this form\'s')

    def test_the_pair_of_the_form_is_the_root_carry_pair_and_a_swapped_monitor_digest_is_refused(self):
        self.assertEqual(m1.ACK_PAIRS[XARS], m1.ACK_PAIRS[gpb.ROOT])
        self.assertEqual(m1.ACK_PAIRS[XARS], m1.ACK_PAIRS[SEP])
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS):      # the builder's own table, under the stand-in pair that the fixtures put in its place
            self.assertEqual(m1.ACK_PAIRS[XARS], (m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256))
            m1.check_pair_form('ack', M9.W360, m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256, XARS)
            for what, monitor, reporter in (('the monitor of rungs 5 to 8', m1.ACK_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256), ('a made-up monitor', '00' * 32, m1.ROOT_CARRY_REPORTER_SHA256),
                                            ('the reporter of rung 6', m1.ROOT_CARRY_MONITOR_SHA256, m1.ACK_REPORTER6_SHA256)):
                with self.subTest(what), self.assertRaises(ch.Refused) as caught:
                    m1.check_pair_form('ack', M9.W360, monitor, reporter, XARS)
                self.assertEqual(caught.exception.name, 'M1_REPORT_MISMATCH')

    def test_the_profile_is_refused_without_its_inputs_in_every_other_form_and_for_other_profiles_options(self):
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_root(XARS, False)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        gpb.check_root(XARS, True)
        with self.assertRaises(ch.Refused) as caught:       # the profile's form is the console panel with the word, the box and the acknowledging monitor, and no other
            gpb.check_form(XARS, 'cpu_boot_timeout_secs=120', True, 'ack', 'console', True, 300)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        gpb.check_form(XARS, ch.RUNG9_FORM[1], True, 'ack', 'console', True, 300)
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(XARS, ch.RUNG9_FORM[1], False, 'ack', 'console', True, 300)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        with self.assertRaises(ch.Refused) as caught:
            rb.check_args(type('A', (), dict(guest_profile=XARS, ramdisk='x', root_hash='y', trust_cache='z', isc_image=None, bigfile=True, guest_mib=6144))(), XARS, 'real')
        self.assertIn('--isc-image', caught.exception.detail)
        self.assertIn('rung 12', caught.exception.detail)

    def test_the_label_of_rung_12_is_the_only_one_the_comparison_admits_and_is_23_characters(self):
        self.assertEqual(r12b.RUNG12_LABEL, 'M1RUN-ACKPANIC-Z-RUNG12')
        self.assertEqual(len(r12b.RUNG12_LABEL), 23)
        self.assertEqual(r12b.RUNG11_LABEL, 'M1RUN-ACKPANIC-P-RUNG11')
        self.assertEqual(len(set(gpb.MARKS.values())), len(gpb.NAMES), 'every profile has a mark of its own: Z- is nobody else\'s')
        for label in (r12b.RUNG11_LABEL, 'M1RUN-ACKPANIC-Z-RUNG11', 'M1RUN-ACKPANIC-P-RUNG12'):
            with self.subTest(label), self.assertRaises(ch.Refused) as caught:
                r12b.with_guest({}, XARS, dict(build_label=label), [], [], b'', 352, M11.ISC_INFO)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        with self.assertRaises(ch.Refused) as caught:
            r12b.with_guest({}, XARS, dict(build_label=r12b.RUNG12_LABEL), [], [], b'', 352, None)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')


class Compare(unittest.TestCase):
    def setUp(self):
        self.pins12, self.pins11, self.pins10b, self.chunks11, self.table11, self.chunks, self.table, self.isc = universe12()
        self.params = self.chunks[1]['data']

    def run_compare(self, chunks=None, table=None, isc=None, pins=None, guest_bytes=None):
        with mock.patch.multiple(r12b, **(pins or self.pins12)), mock.patch.multiple(r11b, **self.pins11), mock.patch.multiple(r10b, **self.pins10b), \
                mock.patch.object(r12b, 'pt', mock.Mock(BASE_NODES=395)):
            return r12b.compare(chunks or self.chunks, table or self.table, guest_bytes or 4900, 352, isc or self.isc)

    def refused(self, *args, **kw):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(*args, **kw)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        return caught.exception.detail

    def with_params(self, params):
        return [dict(c, data=params) if c['dest'] == 0x4000 else c for c in self.chunks]

    def word(self, w, value, blob=None):
        blob = self.params if blob is None else blob
        return blob[:8 * w] + struct.pack('<Q', value) + blob[8 * w + 8:]

    def test_the_comparison_reads_the_small_universe_and_says_what_differs(self):
        diff = self.run_compare()
        self.assertEqual((diff['before'], diff['put_back'], diff['count'], diff['nodes'], diff['guest_bytes']), (4, 1, len(self.table), (395, 352), (4900, 4900)))
        self.assertEqual(diff['params'], ((FLAGS_WORD, 7, 15),))
        self.assertEqual(diff['avail'], (self.pins11['RUNG11_END'], self.pins11['RUNG11_END']), 'nothing moves')
        self.assertEqual(diff['dt_bytes'][0], diff['dt_bytes'][1], 'the tree is rung 11\'s byte for byte')
        self.assertEqual((diff['preload']['dest'], diff['preload']['bytes'], diff['preload']['sha256']), (self.pins12['SEP_AT'], self.pins12['SEP_BYTES'], self.pins12['SEP_SHA256']))
        self.assertEqual((diff['medium']['dest'], diff['medium']['chunks'], diff['medium']['bytes']), (self.pins12['DISK_AT'], self.pins11['RUNG10_DISK_ROWS'], self.pins10b['MEDIUM_BYTES']))
        self.assertEqual(diff['medium']['data_bytes'] + diff['medium']['zero_bytes'], self.pins10b['MEDIUM_BYTES'])

    def test_the_guest_of_rung_11_itself_has_no_xart_change_and_is_refused(self):
        detail = self.refused(self.chunks11, self.table11)
        self.assertIn('0x7', detail)
        self.assertIn('0xf', detail)

    def test_each_valid_flags_word_of_the_monitor_but_15_is_refused_and_so_are_the_invalid_ones(self):
        for flags in VALID_FLAGS:
            blob = self.word(FLAGS_WORD, flags)
            with self.subTest(flags=flags):
                if flags == 15:
                    self.assertEqual(self.run_compare(self.with_params(blob))['params'], ((FLAGS_WORD, 7, 15),))
                else:
                    self.refused(self.with_params(blob), self.table)
        for flags in (2, 4, 5, 6, 8, 9, 10, 12, 13, 14, 16, 17, 23, 31, 32, 47, 63, 255, 1 << 32):
            with self.subTest(invalid=flags):
                self.refused(self.with_params(self.word(FLAGS_WORD, flags)), self.table)

    def test_a_flags_word_of_15_with_the_hash_of_rung_11s_params_is_refused_and_so_is_a_params_chunk_that_was_not_put_back(self):
        self.refused(self.with_params(self.word(FLAGS_WORD, 15)), [dict(row, sha256=bytes(self.table11[1]['sha256'])) if row['dest'] == 0x4000 else row for row in self.table])
        self.refused(self.chunks, [dict(row, sha256=bytes(self.table11[1]['sha256'])) if row['dest'] == 0x4000 else row for row in self.table])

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
        medium = self.pins10b['MEDIUM_BYTES']
        preload_row = 4
        faults = {'a chunk before the preload differs': (self.chunks, other(3, sha256=sha(b'o'))), 'a chunk before the preload is shorter': (self.chunks, other(3, size=19)),
                  'a chunk before the preload is elsewhere': (self.chunks, other(3, dest=0x9001)), 'a chunk before the preload is missing': (self.chunks, self.table[:3] + self.table[4:]),
                  'a chunk is added before the preload': (self.chunks, [*self.table[:4], dict(kind=1, dest=0xD000, size=16, sha256=sha(b'x'), flags=0), *self.table[4:]]),
                  'the preload chunk is missing': (self.chunks, self.table[:preload_row] + self.table[preload_row + 1:]),
                  'the preload is at another address': (self.chunks, other(preload_row, dest=base + 0x4000)),
                  'the preload has another size': (self.chunks, other(preload_row, size=self.table[preload_row]['size'] - 16384)),
                  'the preload is another file': (self.chunks, other(preload_row, sha256=sha(b'other firmware'))),
                  'the preload is of another kind': (self.chunks, other(preload_row, kind=1)),
                  'the preload is a ZERO chunk': (self.chunks, other(preload_row, flags=sb.CHUNK_ZERO)),
                  'the preload is twice': (self.chunks, [*self.table[:preload_row + 1], dict(self.table[preload_row], dest=base + 0x8000), *self.table[preload_row + 1:]]),
                  'PARAMS has an extra changed word': (with_data(0x4000, flip(self.params, 8 * 3)), self.table),
                  'PARAMS has another box': (with_data(0x4000, self.word(24, 600)), self.table),
                  'PARAMS holds the end of rung 10': (with_data(0x4000, self.word(46, self.pins11['RUNG10_END'])), self.table),
                  'PARAMS holds another end': (with_data(0x4000, self.word(46, 1)), self.table),
                  'the transport word is 0': (with_data(0x4000, self.word(1047, 0)), self.table), 'a SEP interrupt is another': (with_data(0x4000, self.word(1048, 345)), self.table),
                  'the other SEP interrupt is another': (with_data(0x4000, self.word(1049, 344)), self.table),
                  'the preload is another address in PARAMS': (with_data(0x4000, self.word(1122, base + 0x4000)), self.table),
                  'the preload has another size in PARAMS': (with_data(0x4000, self.word(1123, sep + 1)), self.table),
                  'PARAMS differs in the next SEP word': (with_data(0x4000, flip(self.params, 8 * 1051)), self.table), 'PARAMS differs in a byte of the flags word that rung 11 had': (with_data(0x4000, flip(self.params, 8 * FLAGS_WORD + 1)), self.table),
                  'PARAMS is shorter': (with_data(0x4000, self.params[:-8]), self.table), 'PARAMS is longer': (with_data(0x4000, self.params + bytes(8)), self.table),
                  'no data for PARAMS': ([c for c in self.chunks if c['dest'] != 0x4000], self.table),
                  'HANDOFF holds another end (first copy)': (with_data(0x1000, handoff[:0x18] + struct.pack('<Q', 1) + handoff[0x20:]), self.table),
                  'HANDOFF holds another end (second copy)': (with_data(0x1000, handoff[:0x1020] + struct.pack('<Q', 1) + handoff[0x1028:]), self.table),
                  'HANDOFF holds the end of rung 10': (with_data(0x1000, handoff[:0x18] + struct.pack('<Q', self.pins11['RUNG10_END']) + handoff[0x20:]), self.table),
                  'HANDOFF names another tree length': (with_data(0x1000, handoff[:r11b.DT_LENGTH_WORD] + struct.pack('<I', 7) + handoff[r11b.DT_LENGTH_WORD + 4:]), self.table),
                  'HANDOFF has another command line': (with_data(0x1000, flip(handoff, 0x1000 + 0x6C + 40)), self.table), 'HANDOFF differs in another byte': (with_data(0x1000, flip(handoff, 0x100)), self.table),
                  'HANDOFF is shorter': (with_data(0x1000, handoff[:-1]), self.table),
                  'the tree is rung 10\'s (no sepfw-loaded)': (with_data(0x5000, M11.tiny_tree(medium, (base + sep, medium), None)), self.table),
                  'the tree has another SEPFW': (with_data(0x5000, M11.tiny_tree(medium, (base + sep, medium), (base + 0x4000, sep))), self.table),
                  'the RAM disk is not at the end of the preload in the tree': (with_data(0x5000, M11.tiny_tree(medium, (base, medium), (base, sep))), self.table),
                  'the tree differs in another property': (with_data(0x5000, tree.replace(b'compatible', b'compatibla')), self.table),
                  'a disk chunk is missing': (self.chunks, [row for n, row in enumerate(self.table) if n != disk_rows[1]]),
                  'a disk chunk is displaced': (self.chunks, other(disk_rows[1], dest=self.table[disk_rows[1]]['dest'] - sep)),
                  'a disk chunk differs': (self.chunks, other(data_row, sha256=sha(b'o'))), 'a disk chunk is not ZERO': (self.chunks, other(zero_row, flags=0)),
                  'a disk chunk is of another kind': (self.chunks, other(data_row, kind=1)), 'a gap in the medium': (self.chunks, other(disk_rows[1], dest=self.table[disk_rows[1]]['dest'] + 16))}
        for what, (chunk_data, rows) in faults.items():
            with self.subTest(what):
                self.refused(chunk_data, rows)

    def test_the_size_of_the_file_and_the_count_of_the_chunks_are_rung_11s(self):
        self.refused(guest_bytes=4901)
        self.refused(self.chunks, [*self.table, dict(self.table[3])])
        self.refused(self.chunks, self.table[:-1])

    def test_the_isc_the_root_and_the_gpt_are_held_to_rung_10s(self):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(isc=dict(self.isc, sha256='cd' * 32))
        self.assertIn('ISC of rung 12', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(pins=dict(self.pins12, ROOT_SHA256='cd' * 32))
        self.assertIn('root partition', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(isc=dict(self.isc, bytes=self.isc['bytes'] + 0x4000))
        self.assertIn('ISC of rung 12', caught.exception.detail)

    def test_the_pins_are_rung_11s_own_bundle_and_the_one_word_that_the_form_changes(self):
        self.assertEqual(sorted(r12b.RUNG11_PATCHED_ROWS), sorted(r11b.PATCHED))
        self.assertEqual((r12b.RUNG11_PATCHED_ROWS[r11b.HANDOFF_AT][0], r12b.RUNG11_PATCHED_ROWS[r11b.PARAMS_AT][0], r12b.RUNG11_PATCHED_ROWS[r11b.DT_AT][0]), (sb.KIND_HANDOFF, sb.KIND_PARAMS, sb.KIND_DEVICE_TREE))
        for row in r12b.RUNG11_PATCHED_ROWS.values():
            self.assertTrue(len(row[3]) == 64 and row[3].strip('0123456789abcdef') == '')
        for pin in (r12b.RUNG11_OUTSIDE_SHA256, r12b.RUNG11_DISK_ROWS_SHA256, r12b.RUNG11_GUEST, r12b.RUNG11_RECORD):
            self.assertTrue(len(pin) == 64 and pin.strip('0123456789abcdef') == '')
        self.assertEqual(r12b._outside_sha256(), r12b.RUNG11_OUTSIDE_SHA256, 'rung 10\'s 48 rows and the three of rung 11 are the table that rung 11\'s bundle has')
        self.assertEqual((r12b.RUNG11_GUEST[:16], r12b.RUNG11_RECORD[:8], r12b.RUNG11_GUEST_BYTES, r12b.RUNG11_CHUNK_COUNT), ('82f6193525686190', '28d7822a', 1_933_128_512, 348))
        self.assertEqual(r12b.RUNG11_CHUNK_COUNT, r11b.RUNG10_DISK_ROWS + len(r11b.CHUNKS10) + 1, '48 chunks before the preload, the preload and the 299 of the RAM disk')
        self.assertEqual(r12b.RUNG11_GUEST_BYTES, r11b.RUNG10_GUEST_BYTES + 6_144_128, 'rung 10\'s file, the preload and its chunk\'s table entry')
        self.assertEqual((r12b.FLAGS_WORD, r11b.SEP_MODEL_WORDS[3], r12b.RUNG11_FLAGS, r12b.XARS_FLAGS, r11b.SEP_FLAGS), (FLAGS_WORD, FLAGS_WORD, 7, 15, 7))
        self.assertEqual(r12b.EXPECTED_PARAMS, {FLAGS_WORD: (7, 15)}, 'one word and no other')
        self.assertEqual((r12b.SEP_AT, r12b.SEP_BYTES, r12b.DISK_AT, r12b.SEP_SHA256[:8]), (0x88ED00000, 0x5DC000, 0x88F2DC000, '9d6a9636'))
        self.assertEqual(r12b.RUNG11_END, 0x93E5DC000, 'the free memory does not move')

    def test_the_valid_flags_of_the_monitor_are_the_ones_the_tests_name_and_15_is_xart_with_pnon(self):
        text = (ROOT / 'compat' / 'device' / 'device_core.c').read_text()
        block = text[text.index('DEVICE_SEP_ASC_MAILBOX_V1) {'):]
        block = block[:block.index('} else if')]
        listed = {int(n) for n in re.findall(r'd->config\[4\]==(\d+)', block)}
        self.assertEqual(listed | {0}, set(VALID_FLAGS), 'the monitor accepts these flags words and no other (0 is the model that answers nothing)')
        self.assertEqual(15, 1 | 2 | 4 | 8, 'rom status, service bootstrap, pnon and the xART service')


class Builder(unittest.TestCase):
    def test_the_record_of_rung_12_is_built_with_its_label_and_is_under_the_held_limit(self):
        text = STATE['r12']
        self.assertTrue(text.startswith('SNAPINTOSH SP11 STICK BUNDLE - AUTHORISATION RECORD (format 1, label M1RUN-ACKPANIC-Z-RUNG12)'))
        self.assertLessEqual(len(text.encode()), M5.HELD_LIMIT)
        self.assertGreater(M5.HELD_LIMIT - len(text.encode()), 1024, 'the record is under the held limit with a margin: the real guest\'s numbers have the same width as the stand-in\'s')
        self.assertNotEqual(text, STATE['r11'])

    def test_the_older_records_are_what_they_were_with_rung_12_in_the_tree(self):
        code, text, err = M11.record11('again-11')
        self.assertEqual((code, text), (0, STATE['r11']), err)
        code, text, err = M10.record10('again-10-r12')
        self.assertEqual((code, text), (0, STATE['r10']), err)
        code, text, err = M9.record9('again-9-r12')
        self.assertEqual((code, text), (0, STATE['r9']), err)
        for key in ('r11', 'r10', 'r9', 'r8', 'r7'):
            with self.subTest(key):
                self.assertNotIn('rung 12', STATE[key].lower(), 'the older records say nothing of rung 12')
                self.assertNotIn('quiet-rtc-acm-sep-xars', STATE[key])

    def test_a_build_with_the_approved_record_of_another_kind_is_refused_whichever_is_the_guest(self):
        approved = {'rung 11': STATE['r11'], 'rung 10': STATE['r10'], 'rung 9': STATE['r9'], 'rung 8': STATE['r8'], 'rung 7': STATE['r7']}
        for what, text in approved.items():
            with self.subTest(f'rung 12\'s guest under {what}\'s record'):
                code, out, err, written = build12('cross-12-' + what.replace(' ', ''), approved=text)
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists(), 'nothing is written')
        with self.subTest('rung 11\'s guest under rung 12\'s record'):
            code, out, err, written = M11.build11('cross-11-with-12', approved=STATE['r12'])
            self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
            self.assertFalse(written.exists())
        with self.subTest('rung 10\'s guest under rung 12\'s record'):
            code, out, err, written = M10.build10('cross-10-with-12', approved=STATE['r12'])
            self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
            self.assertFalse(written.exists())

    def test_the_approved_record_of_rung_12_builds_its_own_bundle_through_the_stand_in_loader(self):
        code, out, err, written = build12('own-12', approved=STATE['r12'])
        self.assertEqual(code, 0, err)
        self.assertTrue(any(written.rglob('GUEST.DAT')))

    def test_rung_12_without_the_isc_image_or_with_another_box_is_a_different_record_and_refused(self):
        code, out, err, written = build12('no-isc-12', isc_image=None)
        self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=GUEST_PROFILE_REFUSED'), err)
        self.assertFalse(written.exists())
        code, text, err = record12('xars-box-120', time_box_s=120)
        self.assertEqual(code, 1, err)

    def test_the_comparison_of_rung_12_is_the_one_that_runs_for_its_profile(self):
        panel = STATE['r12-panel']
        self.assertEqual((panel['profile'], panel['isc'], panel['rung12']['label']), (XARS, True, r12b.RUNG12_LABEL))
        self.assertNotIn('rung11', panel, 'rung 11\'s comparison does not run for rung 12\'s profile')
        self.assertEqual(panel['rung12']['diff']['params'], ((FLAGS_WORD, 7, 15),))


class Hygiene(unittest.TestCase):
    def test_the_new_files_are_under_the_size_of_a_file_of_this_tool(self):
        for name in ('sp11_stick_bundle_rung12.py', 'sp11_stick_bundle_panel_rung12.py', 'sp11_stick_bundle_panel_rung12d.py', 'test-sp11-stick-monitor-rung12.py', 'test-sp11-stick-monitor-rung12-words.py'):
            data = (TOOLS / name).read_bytes()
            with self.subTest(name):
                self.assertLess(len(data), 51_200)
                self.assertLess(data.count(b'\n'), 1500)
                self.assertTrue(data.startswith(b'#!/usr/bin/env python3\n# SPDX-License-Identifier: MIT\n') or data.startswith(b'# SPDX-License-Identifier: MIT\n'))
                self.assertTrue(data.isascii(), name)


if __name__ == '__main__':
    unittest.main()
