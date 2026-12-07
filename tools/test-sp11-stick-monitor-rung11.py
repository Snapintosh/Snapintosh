#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of the mechanism of rung 11, rung 10's form with the virtual SEP service (docs/SP11-VIRTUAL-SEP.md section 5; EXPERIMENTAL, hardware NOT RUN): the same form as rung 10
(`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 --time-box-s 300 ... --isc-image`) with ONE different profile, `j700ap-26A428-m1-quiet-rtc-acm-sep`, which is a sixth entry of the closed list
of forms (ch.RUNG11_FORM: rung 9's box, word and pair, its own profile). Checked here: the closed list, the refusals of the profile outside its form, and the comparison of the finished chunk table with the pinned
table of rung 10's own bundle on a small universe that has the same rules (every seeded fault is PANEL_MISMATCH: a missing or misplaced preload, a wrong flags word, a changed box, a changed word of the command
line, an extra changed PARAMS word, a third property of the tree, the displacement of the RAM disk, the ISC image); the pair of the form (a swapped monitor digest is M1_REPORT_MISMATCH); the builder end to end
through the stand-in loader, with rung 10's record and the older ones unchanged (the default-off check) and refused against rung 11's (AUTH_RECORD_MISMATCH, nothing written). The words of the record are
tools/test-sp11-stick-monitor-rung11-words.py's, which takes its fixtures from here.

    python3 tools/test-sp11-stick-monitor-rung11.py

The real guest (the J700 kernelcache, the root, the ISC image) is the session's regeneration run, not this file: nothing here runs the unit: Hardware NOT RUN."""
import contextlib
import hashlib
import importlib.util
import os
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location('sp11_monitor_rung10_mechanism', TOOLS / 'test-sp11-stick-monitor-rung10.py')
M10 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M10)
M9, M5 = M10.M9, M10.M5
SCRATCH = ROOT / 'build' / 'sp11-monitor-rung11-test-scratch'
M10.SCRATCH = M9.SCRATCH = M5.SCRATCH = M5.PS.SCRATCH = M5.PT.SCRATCH = M5.PT.BLD.SCRATCH = M5.PT.AUTH.SCRATCH = SCRATCH
PS, PT, pn, m1, BT, ch, sb, BLD, AUTH = M5.PS, M5.PT, M5.pn, M5.m1, M5.BT, M5.ch, M5.sb, M5.BLD, M5.AUTH
import sp11_stick_bundle_profile as gpb  # noqa: E402
import sp11_stick_bundle_rootbundle as rb  # noqa: E402
import sp11_stick_bundle_rung10 as r10b  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402

STATE, W360 = M5.STATE, M9.W360
SEP = gpb.SEP
MIB = 1 << 20
LABEL11 = 'RUNG11'
ISC_INFO = dict(bytes=r10b.ISC_BYTES, sha256=r11b.ISC_SHA256, roles=[16, 256, 320])
# What `compare` returns for the real guest: the numbers of the session's host build (the regeneration script checks them against the real kernelcache, the real root and the real ISC image).
REAL_DIFF11 = dict(count=348, before=48, put_back=3, dt_bytes=(328_080, 328_176), avail=(r11b.RUNG10_END, r11b.RUNG11_END), preload=dict(dest=r11b.SEP_AT, bytes=r11b.SEP_BYTES, sha256=r11b.SEP_SHA256),
                   params=tuple((w, old, new) for w, (old, new) in sorted(r11b.EXPECTED_PARAMS.items())),
                   medium=dict(bytes=r10b.MEDIUM_BYTES, dest=r11b.DISK_AT, end=r11b.DISK_AT + r10b.MEDIUM_BYTES, chunks=299, zero=147, data_bytes=1_798_655_472, zero_bytes=1_140_503_056),
                   isc=dict(at=1_863_319_552, bytes=r10b.ISC_BYTES, sha256=r11b.ISC_SHA256), table_room=1024 - 348)


def fake_compare11(chunks, table, guest_bytes, nodes, isc):
    """What `compare` returns for the stand-in loader's filler guest (which is not rung 10's: the real comparison has its own tests below): the real numbers, with this build's node count."""
    return dict(REAL_DIFF11, nodes=(395, nodes), guest_bytes=(r11b.RUNG10_GUEST_BYTES, 1_933_128_512))


def stand_in_guest11(a, xb, place, facts, profile):
    """Rung 9's stand-in loader, and the ISC's facts that real_guest reads from the image before the loader maps it."""
    built, nodes = M9.stand_in_guest(a, xb, place, facts, profile)
    a.isc_info = ISC_INFO
    return built, nodes


@contextlib.contextmanager
def patched11():
    with M9.patched(), mock.patch.object(rb, 'guest', stand_in_guest11), mock.patch.object(r11b, 'compare', fake_compare11):
        yield


def over11(over):
    """The arguments of a build of rung 11 over the stand-in loader: rung 9's with the ISC image, the SEP profile and the facts label RUNG11."""
    return M9.over9({'facts': BLD.facts_with(LABEL11), 'guest_profile': SEP, **M10.ISC_ARGS, **over})


def record11(name, let_panic=True, **over):
    """(code, text, err) of the record of rung 11 from the stand-in loader."""
    args = M5.args5(name, 300, **over11(over))
    with patched11(), PS.stand_in():
        return BT.cli(['authorisation-template', 'real', *M9.opts9(args, let_panic)])


def build11(name, approved=None, **over):
    """(code, text, err, out) of a build of rung 11 with the approved record `approved` (its own by default)."""
    out, args = SCRATCH / 'out' / name, M5.args5(name, 300, **over11(over))
    with patched11(), PS.stand_in():
        text = approved if approved is not None else BT.cli(['authorisation-template', 'real', *M9.opts9(dict(args))])[1]
        argv = ['real', *M9.opts9(dict(args)), '--out', out, '--no-manifest', '--authorisation', BT.write(SCRATCH / 'records' / f'{name}.txt', text.encode())]
        return (*BT.cli(argv), out)


def setUpModule():
    M10.setUpModule()
    code, text, err = record11('setup-r11')
    assert code == 0, err
    STATE['r11'] = text
    made, real_with = [], r11b.with_guest

    def spy(*args):
        made.append(real_with(*args))
        return made[-1]
    with mock.patch.object(r11b, 'with_guest', spy):
        code, text, err = record11('setup-r11-panel')
    assert code == 0, err
    STATE['r11-panel'] = made[0]


def tearDownModule():
    M10.tearDownModule()


def prop(name, value):
    return name.encode().ljust(32, b'\0') + struct.pack('<I', len(value)) + value + bytes(-len(value) % 4)


def node(props, kids=()):
    return struct.pack('<II', len(props), len(kids)) + b''.join(props) + b''.join(kids)


def tiny_tree(size, extents, sep=None):
    """A device tree of the nodes that rung 11's comparison reads, as probes/appledt.py reads it: /device-tree/arm-io/sep/iop-sep-nub, /device-tree/chosen with boot-ramdmg-size, boot-ramdmg-extents and a child
    memory-map. `sep` is None (rung 10's) or (base, size): the tree gets `sepfw-loaded` on the nub and `SEPFW` in the memory map."""
    nub = node([prop('name', b'iop-sep-nub\0'), prop('compatible', b'sep\0')] + ([prop('sepfw-loaded', b'')] if sep else []))
    memory_map = node([prop('name', b'memory-map\0'), prop('RAMDisk', bytes(16))] + ([prop('SEPFW', struct.pack('<QQ', *sep))] if sep else []))
    chosen = node([prop('name', b'chosen\0'), prop('boot-ramdmg-size', struct.pack('<Q', size)), prop('boot-ramdmg-extents', struct.pack('<QQ', *extents))], [memory_map])
    arm_io = node([prop('name', b'arm-io\0')], [node([prop('name', b'sep\0')], [nub])])
    return node([prop('name', b'device-tree\0')], [arm_io, chosen])


def universe(sep_bytes=0x10000):
    """A small universe with the rules of rung 11's comparison, from rung 10's own small universe (M10.universe: a root, an ISC and the GPT medium): rung 10's guest is four chunks outside the RAM disk (HANDOFF chunk 0,
    PARAMS, the device tree and one that stays) and the medium's chunks; rung 11's is the same four with the data of the preload (the words, the properties), one preload chunk and the medium displaced. Returns (the
    pins for r11b, those for r10b, rung 10's chunks, rung 10's table, rung 11's chunks, rung 11's table, the ISC's facts)."""
    pins10, chunks10, table10, isc, medium = M10.universe()
    base, root_bytes = pins10['RAMDISK_AT'], pins10['ROOT_BYTES']
    end10, end11 = base + medium, base + sep_bytes + medium
    sha = lambda data: hashlib.sha256(bytes(data)).hexdigest()    # noqa: E731
    rng = os.urandom
    tree10 = tiny_tree(medium, (base, medium))
    tree11 = tiny_tree(medium, (base + sep_bytes, medium), (base, sep_bytes))
    handoff10 = bytearray(rng(0x2000))
    struct.pack_into('<Q', handoff10, 0x18, end10)
    struct.pack_into('<Q', handoff10, 0x1020, end10)
    struct.pack_into('<I', handoff10, r11b.DT_LENGTH_WORD, len(tree10))
    params10 = bytearray(rng(8 * 1130))
    for word, value in ((24, 300), (46, end10), (1047, 0), (1048, 0), (1049, 0), (1050, 0), (1122, 0), (1123, 0)):
        struct.pack_into('<Q', params10, 8 * word, value)
    handoff11, params11 = bytearray(handoff10), bytearray(params10)
    for at in r11b.AVAIL_WORDS:
        struct.pack_into('<Q', handoff11, at, end11)
    struct.pack_into('<I', handoff11, r11b.DT_LENGTH_WORD, len(tree11))
    expected = {46: (end10, end11), 1047: (0, 1), 1048: (0, 346), 1049: (0, 343), 1050: (0, 7), 1122: (0, base), 1123: (0, sep_bytes)}
    for word, (_, new) in expected.items():
        struct.pack_into('<Q', params11, 8 * word, new)
    keep = chunks10[3]['data']
    preload = rng(sep_bytes)

    def row(c, shift=0):
        if 'source' in c:
            return dict(kind=c['kind'], dest=c['dest'] + shift, size=c['size'], sha256=hashlib.sha256(c['source'].read_at(c['offset'], c['size'])).digest(), flags=0)
        if c.get('data') is None:
            return dict(kind=c['kind'], dest=c['dest'] + shift, size=c['size'], sha256=bytes(32), flags=sb.CHUNK_ZERO)
        return dict(kind=c['kind'], dest=c['dest'] + shift, size=len(c['data']), sha256=hashlib.sha256(c['data']).digest(), flags=0)
    out10 = [dict(kind=3, dest=0x1000, data=bytes(handoff10)), dict(kind=5, dest=0x4000, data=bytes(params10)), dict(kind=4, dest=0x5000, data=tree10), dict(kind=1, dest=0x9000, data=keep)]
    disk10 = chunks10[4:]
    rows10 = [row(c) for c in out10]
    disk_rows10 = [row(c) for c in disk10]
    text = ''.join(f'{r["kind"]} {r["dest"]:#x} {r["size"]} {bytes(r["sha256"]).hex()}\n' for r in disk_rows10)
    pins11 = dict(CHUNKS10=tuple((r['kind'], r['dest'], r['size'], bytes(r['sha256']).hex()) for r in rows10), SEP_AT=base, SEP_BYTES=sep_bytes, SEP_SHA256=sha(preload), DISK_AT=base + sep_bytes,
                  RUNG10_END=end10, RUNG11_END=end11, EXPECTED_PARAMS=expected, DT_ADDED_BYTES=len(tree11) - len(tree10), RUNG10_DISK_ROWS=len(disk_rows10), RUNG10_DISK_ROWS_SHA256=sha(text.encode()),
                  RUNG10_DISK_ZERO=sum(1 for r in disk_rows10 if r['flags']), ISC_SHA256=isc['sha256'], ROOT_SHA256=pins10['ROOT_SHA256'], PATCHED=(0, 1, 2), HANDOFF_AT=0, PARAMS_AT=1, DT_AT=2)
    pins10b = dict(ISC_BYTES=isc['bytes'], MEDIUM_BYTES=medium, ROOT_BYTES=root_bytes, RAMDISK_AT=base)
    out11 = [dict(kind=3, dest=0x1000, data=bytes(handoff11)), dict(kind=5, dest=0x4000, data=bytes(params11)), dict(kind=4, dest=0x5000, data=tree11), dict(kind=1, dest=0x9000, data=keep)]
    pre = dict(kind=sb.KIND_OTHER, dest=base, data=preload)
    disk11 = [dict(c, dest=c['dest'] + sep_bytes) for c in disk10]
    chunks11 = [*out11, pre, *disk11]
    table11 = [*(row(c) for c in out11), row(pre), *(row(c) for c in disk11)]
    return pins11, pins10b, chunks10, table10, chunks11, table11, dict(bytes=isc['bytes'], sha256=isc['sha256'])


class Form(unittest.TestCase):
    def test_the_closed_list_is_nine_forms_and_the_sep_form_is_rung_9s_box_and_word_with_its_own_profile(self):
        self.assertEqual(ch.ACK_FORMS, (ch.RUNG5_FORM, ch.RUNG6_FORM, ch.RUNG7_FORM, ch.RUNG8_FORM, ch.RUNG9_FORM, ch.RUNG11_FORM, ch.RUNG12_FORM, ch.RUNG13_FORM, ch.RUNG14_FORM, ch.RUNG17_FORM, ch.RUNG18_FORM))
        self.assertEqual(ch.RUNG11_FORM, (*ch.RUNG9_FORM[:3], SEP))
        self.assertEqual(ch.FORM_PROFILE, {ch.RUNG7_FORM: gpb.QUIET, ch.RUNG8_FORM: gpb.RTC, ch.RUNG9_FORM: gpb.ROOT, ch.RUNG11_FORM: SEP, ch.RUNG12_FORM: gpb.XARS, ch.RUNG13_FORM: gpb.XARS, ch.RUNG14_FORM: gpb.XARS, ch.RUNG17_FORM: gpb.XARS, ch.RUNG18_FORM: gpb.XARS})
        self.assertEqual((gpb.FORM_PROFILES, gpb.RUNG_OF[SEP], gpb.mark_of(SEP), ch.ROOT_PROFILES), ((gpb.QUIET, gpb.RTC, gpb.ROOT, SEP, gpb.XARS), 11, 'P-', (gpb.ROOT, SEP, gpb.XARS)))
        self.assertEqual(ch.LET_PANIC_FORMS_TEXT.count('--guest-profile'), 7)
        for box, word in ((300, ch.RUNG9_FORM[1]),):
            self.assertTrue(ch.let_panic_form_ok('console', word, box, 'ack', SEP))
        self.assertFalse(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 120, 'ack', SEP), 'the box is the form\'s')
        self.assertFalse(ch.let_panic_form_ok('console', 'cpu_boot_timeout_secs=120', 300, 'ack', SEP), 'the word is the form\'s')
        self.assertFalse(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 300, 'stop', SEP), 'the plain monitor has no root form')
        self.assertFalse(ch.let_panic_form_ok('console', ch.RUNG9_FORM[1], 300, 'ack', gpb.QUIET), 'the quiet profile is not this form\'s')

    def test_the_pair_of_the_form_is_the_root_carry_pair_and_a_swapped_monitor_digest_is_refused(self):
        self.assertEqual(m1.ACK_PAIRS[SEP], m1.ACK_PAIRS[gpb.ROOT])
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS):      # the builder's own table, under the stand-in pair that the fixtures put in its place
            self.assertEqual(m1.ACK_PAIRS[SEP], (m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256))
            m1.check_pair_form('ack', M9.W360, m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256, SEP)
            for what, monitor, reporter in (('the monitor of rungs 5 to 8', m1.ACK_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256), ('a made-up monitor', '00' * 32, m1.ROOT_CARRY_REPORTER_SHA256),
                                            ('the reporter of rung 6', m1.ROOT_CARRY_MONITOR_SHA256, m1.ACK_REPORTER6_SHA256)):
                with self.subTest(what), self.assertRaises(ch.Refused) as caught:
                    m1.check_pair_form('ack', M9.W360, monitor, reporter, SEP)
                self.assertEqual(caught.exception.name, 'M1_REPORT_MISMATCH')

    def test_the_profile_is_refused_without_its_inputs_in_every_other_form_and_for_other_profiles_options(self):
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_root(SEP, False)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        gpb.check_root(SEP, True)
        for profile in (gpb.QUIET, gpb.RTC):
            with self.subTest(profile), self.assertRaises(ch.Refused) as caught:
                gpb.check_root(profile, True)
            self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        with self.assertRaises(ch.Refused) as caught:       # the profile's form is the console panel with the word, the box and the acknowledging monitor, and no other
            gpb.check_form(SEP, 'cpu_boot_timeout_secs=120', True, 'ack', 'console', True, 300)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        gpb.check_form(SEP, ch.RUNG9_FORM[1], True, 'ack', 'console', True, 300)
        with self.assertRaises(ch.Refused) as caught:
            rb.check_args(type('A', (), dict(guest_profile=SEP, ramdisk='x', root_hash='y', trust_cache='z', isc_image=None, bigfile=True, guest_mib=6144))(), SEP, 'real')
        self.assertIn('--isc-image', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            rb.check_args(type('A', (), dict(guest_profile=gpb.QUIET, ramdisk=None, root_hash=None, trust_cache=None, isc_image='x'))(), gpb.QUIET, 'real')
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')

    def test_the_label_of_rung_11_is_the_only_one_the_comparison_admits_and_is_23_characters(self):
        self.assertEqual(r11b.RUNG11_LABEL, 'M1RUN-ACKPANIC-P-RUNG11')
        self.assertEqual(len(r11b.RUNG11_LABEL), 23)
        self.assertEqual(r11b.RUNG10_LABEL, 'M1RUN-ACKPANIC-M-RUNG10')
        for label in (r11b.RUNG10_LABEL, 'M1RUN-ACKPANIC-P-RUNG10'):
            with self.subTest(label), self.assertRaises(ch.Refused) as caught:
                r11b.with_guest({}, SEP, dict(build_label=label), [], [], b'', 352, ISC_INFO)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        with self.assertRaises(ch.Refused) as caught:
            r11b.with_guest({}, SEP, dict(build_label=r11b.RUNG11_LABEL), [], [], b'', 352, None)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')


class Compare(unittest.TestCase):
    def setUp(self):
        self.pins, self.pins10, self.chunks10, self.table10, self.chunks, self.table, self.isc = universe()

    def run_compare(self, chunks=None, table=None, isc=None, pins=None):
        with mock.patch.multiple(r11b, **(pins or self.pins)), mock.patch.multiple(r10b, **self.pins10), mock.patch.object(r11b, 'pt', mock.Mock(BASE_NODES=395)):
            return r11b.compare(chunks or self.chunks, table or self.table, 4900, 352, isc or self.isc)

    def refused(self, *args, **kw):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(*args, **kw)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        return caught.exception.detail

    def test_the_comparison_reads_the_small_universe_and_says_what_differs(self):
        diff = self.run_compare()
        self.assertEqual((diff['before'], diff['put_back'], diff['nodes'], diff['guest_bytes'], diff['dt_bytes'][1] - diff['dt_bytes'][0]), (4, 3, (395, 352), (r11b.RUNG10_GUEST_BYTES, 4900), self.pins['DT_ADDED_BYTES']))
        self.assertEqual((diff['preload']['dest'], diff['preload']['bytes'], diff['preload']['sha256']), (self.pins['SEP_AT'], self.pins['SEP_BYTES'], self.pins['SEP_SHA256']))
        self.assertEqual((diff['medium']['dest'], diff['medium']['chunks'], diff['medium']['bytes']), (self.pins['DISK_AT'], self.pins['RUNG10_DISK_ROWS'], self.pins10['MEDIUM_BYTES']))
        self.assertEqual(diff['avail'], (self.pins['RUNG10_END'], self.pins['RUNG11_END']))
        self.assertEqual(diff['medium']['data_bytes'] + diff['medium']['zero_bytes'], self.pins10['MEDIUM_BYTES'])
        self.assertEqual({w: new for w, _, new in diff['params']}, {w: new for w, (_, new) in self.pins['EXPECTED_PARAMS'].items()})

    def test_the_guest_of_rung_10_itself_is_refused_by_the_comparison_of_rung_11(self):
        self.refused(self.chunks10, self.table10)

    def test_each_seeded_fault_of_the_guest_is_panel_mismatch_by_name(self):
        sha = lambda data: hashlib.sha256(data).digest()    # noqa: E731
        base, sep = self.pins['SEP_AT'], self.pins['SEP_BYTES']
        other = lambda i, **kw: [{**row, **kw} if n == i else row for n, row in enumerate(self.table)]    # noqa: E731
        with_data = lambda dest, data: [{**c, 'data': data} if c['dest'] == dest else c for c in self.chunks]    # noqa: E731
        disk_rows = [n for n, row in enumerate(self.table) if row['dest'] >= base + sep]
        zero_row = next(n for n in disk_rows if self.table[n]['flags'] & sb.CHUNK_ZERO)
        data_row = next(n for n in disk_rows[1:-1] if not self.table[n]['flags'] & sb.CHUNK_ZERO)
        handoff, params, tree = self.chunks[0]['data'], self.chunks[1]['data'], self.chunks[2]['data']
        flip = lambda blob, at: blob[:at] + bytes([blob[at] ^ 1]) + blob[at + 1:]    # noqa: E731
        word = lambda blob, w, value: blob[:8 * w] + struct.pack('<Q', value) + blob[8 * w + 8:]    # noqa: E731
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
                  'the flags word is 5 (no ROM status)': (with_data(0x4000, word(params, 1050, 5)), self.table), 'the flags word is 15 (xART service)': (with_data(0x4000, word(params, 1050, 15)), self.table),
                  'the flags word is 0 (the model of rung 10)': (with_data(0x4000, word(params, 1050, 0)), self.table), 'a SEP interrupt is another': (with_data(0x4000, word(params, 1048, 345)), self.table),
                  'the transport word is 0': (with_data(0x4000, word(params, 1047, 0)), self.table),
                  'the preload is another address in PARAMS': (with_data(0x4000, word(params, 1122, base + 0x4000)), self.table), 'the preload has another size in PARAMS': (with_data(0x4000, word(params, 1123, sep + 1)), self.table),
                  'PARAMS holds another end': (with_data(0x4000, word(params, 46, 1)), self.table), 'PARAMS holds the end of rung 10': (with_data(0x4000, word(params, 46, self.pins['RUNG10_END'])), self.table),
                  'PARAMS has an extra changed word': (with_data(0x4000, flip(params, 8 * 3)), self.table), 'PARAMS has another box': (with_data(0x4000, word(params, 24, 600)), self.table),
                  'PARAMS differs in the next SEP word': (with_data(0x4000, flip(params, 8 * 1051)), self.table), 'PARAMS is shorter': (with_data(0x4000, params[:-8]), self.table),
                  'no data for PARAMS': ([c for c in self.chunks if c['dest'] != 0x4000], self.table),
                  'HANDOFF holds another end (first copy)': (with_data(0x1000, handoff[:0x18] + struct.pack('<Q', 1) + handoff[0x20:]), self.table),
                  'HANDOFF holds another end (second copy)': (with_data(0x1000, handoff[:0x1020] + struct.pack('<Q', 1) + handoff[0x1028:]), self.table),
                  'HANDOFF holds the end of rung 10': (with_data(0x1000, handoff[:0x18] + struct.pack('<Q', self.pins['RUNG10_END']) + handoff[0x20:]), self.table),
                  'HANDOFF names another tree length': (with_data(0x1000, handoff[:r11b.DT_LENGTH_WORD] + struct.pack('<I', 7) + handoff[r11b.DT_LENGTH_WORD + 4:]), self.table),
                  'HANDOFF has another command line': (with_data(0x1000, flip(handoff, 0x1000 + 0x6C + 40)), self.table), 'HANDOFF differs in another byte': (with_data(0x1000, flip(handoff, 0x100)), self.table),
                  'HANDOFF is shorter': (with_data(0x1000, handoff[:-1]), self.table),
                  'the tree has no sepfw-loaded': (with_data(0x5000, tiny_tree(self.pins10['MEDIUM_BYTES'], (base + sep, self.pins10['MEDIUM_BYTES']), None)), self.table),
                  'the tree has another SEPFW': (with_data(0x5000, tiny_tree(self.pins10['MEDIUM_BYTES'], (base + sep, self.pins10['MEDIUM_BYTES']), (base + 0x4000, sep))), self.table),
                  'the tree has another SEPFW size': (with_data(0x5000, tiny_tree(self.pins10['MEDIUM_BYTES'], (base + sep, self.pins10['MEDIUM_BYTES']), (base, sep - 16384))), self.table),
                  'the RAM disk is not moved in the tree': (with_data(0x5000, tiny_tree(self.pins10['MEDIUM_BYTES'], (base, self.pins10['MEDIUM_BYTES']), (base, sep))), self.table),
                  'the tree differs in another property': (with_data(0x5000, tree.replace(b'compatible', b'compatibla')), self.table),
                  'a disk chunk is missing': (self.chunks, [row for n, row in enumerate(self.table) if n != disk_rows[1]]),
                  'a disk chunk is not displaced': (self.chunks, other(disk_rows[1], dest=self.table[disk_rows[1]]['dest'] - sep)),
                  'a disk chunk differs': (self.chunks, other(data_row, sha256=sha(b'o'))), 'a disk chunk is not ZERO': (self.chunks, other(zero_row, flags=0)),
                  'a disk chunk is of another kind': (self.chunks, other(data_row, kind=1)), 'a gap in the medium': (self.chunks, other(disk_rows[1], dest=self.table[disk_rows[1]]['dest'] + 16))}
        for what, (chunk_data, rows) in faults.items():
            with self.subTest(what):
                self.refused(chunk_data, rows)

    def test_the_isc_the_root_and_the_gpt_are_held_to_rung_10s(self):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(isc=dict(self.isc, sha256='cd' * 32))
        self.assertIn('ISC of rung 11', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(pins=dict(self.pins, ROOT_SHA256='cd' * 32))
        self.assertIn('root partition', caught.exception.detail)
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(isc=dict(self.isc, bytes=self.isc['bytes'] + 0x4000))
        self.assertIn('ISC of rung 11', caught.exception.detail)

    def test_the_pins_are_rung_10s_own_bundle_48_chunks_before_the_ram_disk_and_the_numbers_of_the_preload(self):
        self.assertEqual(len(r11b.CHUNKS10), 48)
        self.assertEqual((r11b.CHUNKS10[0][0], r11b.CHUNKS10[2][0], r11b.CHUNKS10[3][0]), (sb.KIND_HANDOFF, sb.KIND_PARAMS, sb.KIND_DEVICE_TREE))
        self.assertTrue(all(len(h) == 64 and h.strip('0123456789abcdef') == '' for _, _, _, h in r11b.CHUNKS10))
        self.assertTrue(all(dest < r11b.SEP_AT for _, dest, _, _ in r11b.CHUNKS10))
        self.assertEqual((r11b.RUNG10_GUEST[:16], r11b.RUNG10_RECORD[:8], r11b.RUNG10_GUEST_BYTES, r11b.RUNG10_CHUNK_COUNT), ('94d0d37082c4d188', '098da579', 1_926_984_384, 347))
        self.assertEqual((r11b.RUNG10_DISK_ROWS + len(r11b.CHUNKS10), r11b.RUNG10_DISK_ZERO), (r11b.RUNG10_CHUNK_COUNT, 147))
        self.assertEqual((r11b.SEP_AT, r11b.SEP_BYTES, r11b.DISK_AT, r11b.SEP_SHA256[:8]), (0x88ED00000, 0x5DC000, 0x88F2DC000, '9d6a9636'))
        self.assertEqual((r11b.RUNG10_END, r11b.RUNG11_END), (0x93E000000, 0x93E5DC000))
        self.assertEqual(r11b.SEP_AT % 0x4000, 0, 'the preload is 16 KiB aligned')
        self.assertEqual(r11b.SEP_BYTES % 0x4000, 0)
        self.assertEqual(r11b.EXPECTED_PARAMS[1050][1], 7, 'rom status, service bootstrap and pnon')
        self.assertEqual(sorted(r11b.EXPECTED_PARAMS), [46, 1047, 1048, 1049, 1050, 1122, 1123])
        self.assertEqual(r11b.ISC_SHA256[:8], 'c0fcee35')
        self.assertEqual((r11b.RUNG11_LABEL, r10b.RAMDISK_AT), ('M1RUN-ACKPANIC-P-RUNG11', r11b.SEP_AT))


class Builder(unittest.TestCase):
    def test_the_record_of_rung_11_is_built_with_its_label_and_is_under_the_held_limit(self):
        text = STATE['r11']
        self.assertTrue(text.startswith('SNAPINTOSH SP11 STICK BUNDLE - AUTHORISATION RECORD (format 1, label M1RUN-ACKPANIC-P-RUNG11)'))
        self.assertLessEqual(len(text.encode()), M5.HELD_LIMIT)
        self.assertNotEqual(text, STATE['r10'])

    def test_the_older_records_are_what_they_were_with_rung_11_in_the_tree(self):
        code, text, err = M10.record10('again-10')
        self.assertEqual((code, text), (0, STATE['r10']), err)
        self.assertNotIn('rung 11', STATE['r10'].lower(), 'rung 10\'s record says nothing of rung 11')
        code, text, err = M9.record9('again-9-r11')
        self.assertEqual((code, text), (0, STATE['r9']), err)

    def test_a_build_with_the_approved_record_of_another_kind_is_refused_whichever_is_the_guest(self):
        approved = {'rung 10': STATE['r10'], 'rung 9': STATE['r9'], 'rung 8': STATE['r8'], 'rung 7': STATE['r7']}
        for what, text in approved.items():
            with self.subTest(f'rung 11\'s guest under {what}\'s record'):
                code, out, err, written = build11('cross-11-' + what.replace(' ', ''), approved=text)
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists(), 'nothing is written')
        with self.subTest('rung 10\'s guest under rung 11\'s record'):
            code, out, err, written = M10.build10('cross-10-with-11', approved=STATE['r11'])
            self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
            self.assertFalse(written.exists())

    def test_the_approved_record_of_rung_11_builds_its_own_bundle_through_the_stand_in_loader(self):
        code, out, err, written = build11('own-11', approved=STATE['r11'])
        self.assertEqual(code, 0, err)
        self.assertTrue(any(written.rglob('GUEST.DAT')))

    def test_rung_11_without_the_isc_image_or_with_the_profile_of_rung_9_and_the_isc_is_a_different_record(self):
        code, out, err, written = build11('no-isc-11', isc_image=None)
        self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=GUEST_PROFILE_REFUSED'), err)
        self.assertFalse(written.exists())
        code, text, err = record11('sep-box-120', time_box_s=120)
        self.assertEqual(code, 1, err)


class Hygiene(unittest.TestCase):
    def test_the_new_files_are_under_the_size_of_a_file_of_this_tool(self):
        for name in ('sp11_stick_bundle_rung11.py', 'sp11_stick_bundle_panel_rung11.py', 'sp11_stick_bundle_panel_rung11d.py', 'test-sp11-stick-monitor-rung11.py', 'test-sp11-stick-monitor-rung11-words.py'):
            data = (TOOLS / name).read_bytes()
            with self.subTest(name):
                self.assertLess(len(data), 51_200)
                self.assertLess(data.count(b'\n'), 1500)
                self.assertTrue(data.startswith(b'#!/usr/bin/env python3\n# SPDX-License-Identifier: MIT\n') or data.startswith(b'# SPDX-License-Identifier: MIT\n'))
                self.assertTrue(data.isascii(), name)


if __name__ == '__main__':
    unittest.main()
