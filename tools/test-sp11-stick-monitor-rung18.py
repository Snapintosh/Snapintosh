#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of the mechanism of rung 18, rung 14's guest with the SnapHello AuxKC (docs/SP11-HELLO-KEXT.md; EXPERIMENTAL, hardware NOT RUN): the form (`--cpu-start ack --let-panic --boot-arg
cpu_boot_timeout_secs=360 ... --guest-profile j700ap-26A428-m1-quiet-rtc-acm-sep-xars --isc-image --auxkc FILE --auxkc-sha256 SHA --time-box-s 110`) is the eleventh entry of the closed list of forms, rung 14's with
a fifth element, the tag of the AuxKC (ch.RUNG18_FORM), under the DEFAULT pair; the option is held to the label, profile and box of rung 18 (tools/sp11_stick_bundle_auxkc.py). Checked here: the closed list;
the option's refusals; the collection's reader (a stand-in file and manifest: the digest, the manifest, the bundle list, the size); the comparison of the finished chunks with rung 14's own on a small universe in which
every effect of a collection is made by `forward` (the collection's chunks, the payload area 16 MiB higher, four chunks with a few words changed) and each word, chunk and leaf is checked against the others, with a
seeded fault for each (the restored table must be rung 14's to the SHA-256 and rung 14's own comparison must accept it); the dispatch; the panel's key; the builder end to end through the stand-in loader, with the
older records unchanged and refused against rung 18's and the other way round (AUTH_RECORD_MISMATCH, nothing written). The words are tools/test-sp11-stick-monitor-rung18-words.py's.

    python3 tools/test-sp11-stick-monitor-rung18.py

The real guest (the J700 kernelcache, the root, the ISC image) is the session's regeneration run, not this file: nothing here runs the unit: Hardware NOT RUN."""
import contextlib
import hashlib
import importlib.util
import json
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
SCRATCH = ROOT / 'build' / 'sp11-monitor-rung18-test-scratch'
M14.SCRATCH = M13.SCRATCH = M12.SCRATCH = M11.SCRATCH = M10.SCRATCH = M9.SCRATCH = M5.SCRATCH = M5.PS.SCRATCH = M5.PT.SCRATCH = M5.PT.BLD.SCRATCH = M5.PT.AUTH.SCRATCH = SCRATCH
PS, PT, pn, m1, BT, ch, sb, BLD, AUTH = M5.PS, M5.PT, M5.pn, M5.m1, M5.BT, M5.ch, M5.sb, M5.BLD, M5.AUTH
import sp11_stick_bundle_auxkc as ax  # noqa: E402
import sp11_stick_bundle_profile as gpb  # noqa: E402
import sp11_stick_bundle_rung7 as r7b  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402
import sp11_stick_bundle_rung14 as r14b  # noqa: E402
import sp11_stick_bundle_rung18 as r18b  # noqa: E402

STATE, W360 = M5.STATE, M9.W360
XARS = gpb.XARS
LABEL18 = 'RUNG18'
PINS18 = ('RUNG14_TABLE_SHA256', 'RUNG14_GUEST_BYTES', 'RUNG14_CHUNK_COUNT')
SPAN, LEAF = r18b.AUX_SPAN, r18b.LEAF_BYTES
PA0, AVAIL, PAYLOAD = 0x88ed00000, 0x93e5dc000, 0x88ed00000
AUX_BYTES = 0x2c000


def standin_auxkc(name='aux-hello.kc', bundle=None, top='0x2c000', **manifest):
    """A stand-in collection file and its manifest in the scratch directory: (path, sha256). The file is not a kmutil output (the reader checks bytes and manifest, and the loader's admission has its own tests)."""
    data = b'stand-in AuxKC, not a kmutil output\n' * 40
    path = SCRATCH / 'auxkc' / name
    sha = hashlib.sha256(data).hexdigest()
    body = dict(format=ax.MANIFEST_FORMAT, sha256=sha, bytes=len(data), bundles=[bundle or ax.AUXKC_BUNDLE], admission=dict(top=top))
    body.update(manifest)
    BT.write(path, data)
    BT.write(path.with_name(path.name + '.json'), json.dumps(body).encode())
    return path, sha


def over18(over):
    """The arguments of a build of rung 18 over the stand-in loader: rung 14's, with the facts label RUNG18 and the stand-in collection."""
    path, sha = standin_auxkc()
    return M9.over9({'facts': BLD.facts_with(LABEL18), 'guest_profile': XARS, 'time_box_s': 110, 'auxkc': path, 'auxkc_sha256': sha, **M10.ISC_ARGS, **over})


def fake_compare18(chunks, table, guest_bytes, nodes, isc):
    """What `compare` returns for the stand-in loader's filler guest (the real comparison has its own tests below): rung 14's fake numbers and a collection of 0x2c000 bytes."""
    inner = M14.fake_compare14(chunks, table, guest_bytes, nodes, isc)
    aux = dict(aux=(PA0, PA0 + AUX_BYTES, r18b.AUX_VA_BASE, r18b.AUX_VA_BASE + 0x2c000), aux_chunks=[(PA0, AUX_BYTES, False)], moved=299, leaf_pages=AUX_BYTES // LEAF)
    return dict(inner=inner, aux=aux, table_sha256=r18b.RUNG14_TABLE_SHA256, guest_bytes=(r18b.RUNG14_GUEST_BYTES, guest_bytes), count=(r18b.RUNG14_CHUNK_COUNT, len(table)))


STAND_IN_RUNG14 = dict(RUNG14_GUEST_BYTES=1000, RUNG14_CHUNK_COUNT=5)      # the stand-in loader's filler guest is a few MiB in a few chunks: rung 14's size and count are put below it so that the record's numbers read as the real ones do


@contextlib.contextmanager
def patched18():
    with M14.patched14(), mock.patch.object(r18b, 'compare', fake_compare18), mock.patch.multiple(r18b, **STAND_IN_RUNG14):
        yield


def record18(name, let_panic=True, **over):
    """(code, text, err) of the record of rung 18 from the stand-in loader."""
    args = M5.args5(name, 110, **over18(over))
    with patched18(), PS.stand_in():
        return BT.cli(['authorisation-template', 'real', *M9.opts9(args, let_panic)])


def build18(name, approved=None, **over):
    """(code, text, err, out) of a build of rung 18 with the approved record `approved` (its own by default)."""
    out, args = SCRATCH / 'out' / name, M5.args5(name, 110, **over18(over))
    with patched18(), PS.stand_in():
        text = approved if approved is not None else BT.cli(['authorisation-template', 'real', *M9.opts9(dict(args))])[1]
        argv = ['real', *M9.opts9(dict(args)), '--out', out, '--no-manifest', '--authorisation', BT.write(SCRATCH / 'records' / f'{name}.txt', text.encode())]
        return (*BT.cli(argv), out)


def setUpModule():
    M14.setUpModule()
    code, text, err = record18('setup-r18')
    assert code == 0, err
    STATE['r18'] = text
    made, real_with = [], r18b.with_guest

    def spy(*args):
        made.append(real_with(*args))
        return made[-1]
    with mock.patch.object(r18b, 'with_guest', spy):
        code, text, err = record18('setup-r18-panel')
    assert code == 0, err
    STATE['r18-panel'] = made[0]


def tearDownModule():
    M14.tearDownModule()


# ---- a small universe: rung 14's chunks, and what a collection does to them ----------------------------------------------------------------------------------------
def q(data, at, value):
    struct.pack_into('<Q', data, at, value)


def row(c):
    return dict(kind=c['kind'], dest=c['dest'], size=len(c['data']) if c.get('data') is not None else c['size'],
                sha256=hashlib.sha256(c['data']).digest() if c.get('data') is not None else bytes(32))


def rung14_universe():
    """(chunks, rows) of a small rung 14: a kernel chunk, the four chunks that a collection changes, the SEP preload and the RAM disk at the payload area's start and a ZERO chunk; the words that a collection
    changes hold rung 14's values (avail_start, the preload's base, the disk's base) or zero."""
    handoff, params, tree, tables = (bytearray(8192), bytearray(0x2410), bytearray(0x13800), bytearray(0x20000))
    q(handoff, 0x18, AVAIL)
    q(handoff, 0x1020, AVAIL)
    q(params, 0x170, AVAIL)
    q(params, 0x2310, PAYLOAD)
    q(tree, 0x11ab0, PAYLOAD + 0x400000)
    q(tree, 0x136f4, PAYLOAD)
    for i in range(0, 0x8000, 24):
        q(tables, i, 0x6000000000703 + (i << 20))       # descriptors of other pages; the run where a collection's leaves go is zero in rung 14's tables, as in the real ones
    q(params, 24, 110)
    chunks = [dict(kind=sb.KIND_KERNEL, dest=0x880100000, data=bytes(range(64))), dict(kind=sb.KIND_HANDOFF, dest=0x880000000, data=bytes(handoff)),
              dict(kind=sb.KIND_PARAMS, dest=0x88000c000, data=bytes(params)), dict(kind=sb.KIND_DEVICE_TREE, dest=0x880010000, data=bytes(tree)),
              dict(kind=sb.KIND_TABLES, dest=r18b.TABLES_AT, data=bytes(tables)), dict(kind=sb.KIND_OTHER, dest=PAYLOAD, data=b'sep preload.....' * 4096),
              dict(kind=sb.KIND_OTHER, dest=PAYLOAD + 0x400000, data=b'root image......' * 1024), dict(kind=sb.KIND_OTHER, dest=PAYLOAD + 0x800000, size=0x100000)]
    chunks.sort(key=lambda c: c['dest'])
    return chunks, [row(c) for c in chunks]


def forward(chunks, aux_chunks=None, top=AUX_BYTES, va_base=None, **fault):
    """The universe of rung 18 from rung 14's (`chunks`): the collection's chunks, the payload area 16 MiB higher and the words of the four changed chunks, as the loader makes them. `fault` seeds what a test
    wants broken: `handoff` (word offset: value), `params`, `tree`, `leaves` (a function of the list of descriptors), `leaf_at`."""
    va_base = r18b.AUX_VA_BASE if va_base is None else va_base
    va_end, header = va_base + top, va_base + 0x8000
    out = []
    for c in chunks:
        c = dict(c)
        if c['dest'] >= PAYLOAD:
            c['dest'] += SPAN
        elif c['kind'] == sb.KIND_HANDOFF:
            d = bytearray(c['data'])
            q(d, 0x18, AVAIL + SPAN)
            q(d, 0x1020, AVAIL + SPAN)
            q(d, 0x2d8, va_base)
            q(d, 0x2e0, header)
            q(d, 0x2e8, va_end)
            for at, value in fault.get('handoff', {}).items():
                q(d, at, value)
            c['data'] = bytes(d)
        elif c['kind'] == sb.KIND_PARAMS:
            d = bytearray(c['data'])
            q(d, 0x170, AVAIL + SPAN)
            q(d, 0x2310, PAYLOAD + SPAN)
            q(d, 0x2320, va_base)
            q(d, 0x2328, va_end)
            q(d, 0x2330, PA0)
            q(d, 0x2338, PA0 + top)
            for at, value in fault.get('params', {}).items():
                q(d, at, value)
            c['data'] = bytes(d)
        elif c['kind'] == sb.KIND_DEVICE_TREE:
            d = bytearray(c['data'])
            q(d, 0x11ab0, PAYLOAD + 0x400000 + SPAN)
            q(d, 0x136f4, PAYLOAD + SPAN)
            for at, value in fault.get('tree', {}).items():
                q(d, at, value)
            c['data'] = bytes(d)
        elif c['kind'] == sb.KIND_TABLES:
            d = bytearray(c['data'])
            leaves = [0x6000000000703 | page for page in range(PA0, PA0 + top, LEAF)]
            if len(leaves) > 7:
                leaves[7] = PA0 + 7 * LEAF + 0x703         # the page that holds the collection's text has no execute-never bit
            leaves = fault['leaves'](leaves) if 'leaves' in fault else leaves
            at = fault.get('leaf_at', r18b.AUX_LEAF_AT)
            for i, leaf in enumerate(leaves):
                q(d, at + 8 * i, leaf)
            c['data'] = bytes(d)
        out.append(c)
    out += [dict(c) for c in (aux_chunks if aux_chunks is not None else [dict(kind=sb.KIND_OTHER, dest=PA0, data=bytes(range(16)) * (top // 16))])]
    out.sort(key=lambda c: c['dest'])
    return out, [row(c) for c in out]


@contextlib.contextmanager
def pinned(chunks14, rows14):
    """The pins of rung 14 for the small universe, and rung 14's own comparison as a recorder of what it is given."""
    seen = []

    def inner(chunks, table, guest_bytes, nodes, isc):
        seen.append((chunks, table, guest_bytes))
        return dict(inner=dict(diff=dict(count=len(table))), diff=dict(count=len(table)), params=(), table_sha256='x')
    with mock.patch.multiple(r18b, RUNG14_TABLE_SHA256=r13b.table_sha256(rows14), RUNG14_GUEST_BYTES=r18b.packed_bytes(chunks14), RUNG14_CHUNK_COUNT=len(chunks14)), mock.patch.object(r14b, 'compare', inner):
        yield seen


class Form(unittest.TestCase):
    def test_the_closed_list_is_eleven_forms_and_rung_18s_is_rung_14s_with_the_tag_of_the_collection(self):
        self.assertEqual(ch.ACK_FORMS, (ch.RUNG5_FORM, ch.RUNG6_FORM, ch.RUNG7_FORM, ch.RUNG8_FORM, ch.RUNG9_FORM, ch.RUNG11_FORM, ch.RUNG12_FORM, ch.RUNG13_FORM, ch.RUNG14_FORM, ch.RUNG17_FORM, ch.RUNG18_FORM))
        self.assertEqual((ch.RUNG18_FORM, ch.RUNG18_BOX_S, ch.RUNG18_TAG), ((*ch.RUNG14_FORM, 'auxkc'), 110, 'auxkc'))
        self.assertEqual(ch.RUNG18_FORM[:4], ch.RUNG14_FORM, 'the options are rung 14\'s: the collection, not the options, tells the two records apart')
        self.assertEqual(ch.FORM_PROFILE[ch.RUNG18_FORM], XARS)
        self.assertEqual(len(set(ch.ACK_FORMS)), 11)
        self.assertEqual(ch.LET_PANIC_FORMS_TEXT.count('--guest-profile'), 7, 'a repeated form text is said once')
        self.assertEqual(ch.LET_PANIC_FORMS_TEXT.count('--time-box-s 110 --guest-profile ' + XARS), 1)
        self.assertEqual((gpb.FORM_PROFILES, gpb.RUNG_OF[XARS], gpb.mark_of(XARS)), ((gpb.QUIET, gpb.RTC, gpb.ROOT, gpb.SEP, XARS), 12, 'Z-'), 'no new profile and no new mark: the label alone tells the records apart')
        self.assertEqual(len(ax.AUXKC_LABEL), 23)
        self.assertEqual(ax.AUXKC_LABEL, 'M1RUN-ACKPANIC-Z-RUNG18')
        self.assertEqual((r18b.RUNG18_LABEL, r18b.RUNG14_LABEL), (ax.AUXKC_LABEL, r14b.RUNG14_LABEL))

    def test_the_menu_does_not_gain_a_profile_and_the_aux_flag_is_applied_in_memory(self):
        import guestprofile as gp
        import guestprofile_m1 as menu
        self.assertEqual(sorted(n for n in gp.PROFILES if n.endswith('-auxkc') and '-m1-' in n), [])
        profile = gp.PROFILES[XARS]
        bound = menu.bind_auxkc(profile)
        self.assertEqual((profile.aux_collection_linked, bound.aux_collection_linked, bound.name), (False, True, profile.name))
        self.assertEqual(bound, __import__('dataclasses').replace(profile, aux_collection_linked=True), 'nothing else of the profile changes')
        with self.assertRaises(RuntimeError):
            menu.bind_auxkc(bound)


class Options(unittest.TestCase):
    def args(self, **kw):
        return type('A', (), kw)()

    def refused(self, **kw):
        label, profile, box = kw.pop('label', ax.AUXKC_LABEL), kw.pop('profile', XARS), kw.pop('box', 110)
        with self.assertRaises(ch.Refused) as caught:
            ax.check_args(self.args(**kw), profile, label, box)
        self.assertEqual(caught.exception.name, 'AUXKC_REFUSED')
        return caught.exception.detail

    def test_the_option_the_digest_and_the_label_go_together(self):
        ax.check_args(self.args(auxkc='f', auxkc_sha256='a' * 64), XARS, ax.AUXKC_LABEL, 110)
        ax.check_args(self.args(), XARS, r14b.RUNG14_LABEL, 110)
        ax.check_args(self.args(), None, 'M1RUN-LETPANIC-RUNG4', 5)
        self.assertIn('is the guest of the record', self.refused(auxkc='f', auxkc_sha256='a' * 64, label=r14b.RUNG14_LABEL))
        self.assertIn('has no --auxkc', self.refused(label=ax.AUXKC_LABEL))
        self.assertIn('given together', self.refused(auxkc='f'))
        self.assertIn('given together', self.refused(auxkc_sha256='a' * 64, label=r14b.RUNG14_LABEL))

    def test_the_option_has_the_profile_and_box_of_the_record(self):
        for kw in (dict(profile=gpb.SEP), dict(profile=None), dict(box=90), dict(box=300), dict(box=None)):
            with self.subTest(kw):
                self.assertIn('belongs to', self.refused(auxkc='f', auxkc_sha256='a' * 64, **kw))


class Reader(unittest.TestCase):
    def read(self, **kw):
        path, sha = standin_auxkc(**kw.pop('file', {}))
        return ax.read(type('A', (), dict(auxkc=path, auxkc_sha256=kw.pop('sha', sha)))())

    def refused(self, **kw):
        with self.assertRaises(ch.Refused) as caught:
            self.read(**kw)
        self.assertEqual(caught.exception.name, 'AUXKC_REFUSED')
        return caught.exception.detail

    def test_the_collection_is_read_from_its_bytes_and_its_manifest(self):
        info = self.read()
        self.assertEqual((info['bundles'], info['top'], info['bytes']), ((ax.AUXKC_BUNDLE,), '0x2c000', len(b'stand-in AuxKC, not a kmutil output\n' * 40)))
        self.assertEqual(info['sha256'], hashlib.sha256(b'stand-in AuxKC, not a kmutil output\n' * 40).hexdigest())
        self.assertIsNone(ax.read(type('A', (), {})()))

    def test_a_wrong_digest_manifest_bundle_or_size_is_refused(self):
        self.assertIn('not the', self.refused(sha='0' * 64))
        self.assertIn('64 lowercase hex', self.refused(sha='AB' * 32))
        self.assertIn('exactly', self.refused(file=dict(bundle='com.apple.driver.AppleSGPIO')))
        self.assertIn('not this collection', self.refused(file=dict(format='other')))
        self.assertIn('not this collection', self.refused(file=dict(sha256='f' * 64)))
        self.assertIn('not this collection', self.refused(file=dict(bytes=1)))
        self.assertIn('pin the collection', self.missing_manifest())

    def missing_manifest(self):
        path, sha = standin_auxkc('lonely.kc')
        path.with_name('lonely.kc.json').unlink()
        with self.assertRaises(ch.Refused) as caught:
            ax.read(type('A', (), dict(auxkc=path, auxkc_sha256=sha))())
        return caught.exception.detail

    def test_a_missing_file_a_link_and_a_huge_collection_are_refused(self):
        with self.assertRaises(ch.Refused):
            ax.read(type('A', (), dict(auxkc=SCRATCH / 'auxkc' / 'nothing.kc', auxkc_sha256='0' * 64))())
        path, sha = standin_auxkc('target.kc')
        link = path.with_name('link.kc')
        link.unlink(missing_ok=True)
        link.symlink_to(path)
        with self.assertRaises(ch.Refused):
            ax.read(type('A', (), dict(auxkc=link, auxkc_sha256=sha))())
        with mock.patch.object(ax, 'MAX_BYTES', 10), self.assertRaises(ch.Refused) as caught:
            self.read()
        self.assertIn('at most', caught.exception.detail)


class Compare(unittest.TestCase):
    def setUp(self):
        self.chunks14, self.rows14 = rung14_universe()

    def run_compare(self, chunks, rows, guest_bytes=None, **mutate):
        with pinned(self.chunks14, self.rows14) as seen:
            out = r18b.compare(chunks, rows, guest_bytes or r18b.packed_bytes(chunks), 352, dict(bytes=1, sha256='ab' * 32))
        return out, seen

    def refused(self, chunks, rows, guest_bytes=None):
        with self.assertRaises(ch.Refused) as caught:
            self.run_compare(chunks, rows, guest_bytes)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')
        return caught.exception.detail

    def test_rung_14_with_the_collection_is_accepted_and_what_rung_14s_comparison_is_given_is_rung_14s_guest(self):
        chunks, rows = forward(self.chunks14, top=AUX_BYTES)
        out, seen = self.run_compare(chunks, rows)
        self.assertEqual((out['aux']['aux'], out['aux']['moved'], out['aux']['leaf_pages'], out['count']), ((PA0, PA0 + AUX_BYTES, r18b.AUX_VA_BASE, r18b.AUX_VA_BASE + AUX_BYTES), 3, 11, (len(self.chunks14), len(rows))))
        (got_chunks, got_rows, got_bytes), = seen
        self.assertEqual((got_rows, got_bytes), (self.rows14, r18b.packed_bytes(self.chunks14)), 'the restored table is rung 14\'s to the row, and the restored file is rung 14\'s size')
        self.assertEqual([(c['kind'], c['dest']) for c in got_chunks], [(c['kind'], c['dest']) for c in self.chunks14])
        for restored, original in zip(got_chunks, self.chunks14):
            self.assertEqual(restored.get('data'), original.get('data'))

    def test_a_collection_of_several_chunks_with_a_zero_stretch_is_accepted(self):
        top = 0x20000
        aux = [dict(kind=sb.KIND_OTHER, dest=PA0, data=b'\x01' * 0x4000), dict(kind=sb.KIND_OTHER, dest=PA0 + 0x4000, size=0x10000), dict(kind=sb.KIND_OTHER, dest=PA0 + 0x14000, data=b'\x02' * 0xc000)]
        chunks, rows = forward(self.chunks14, aux, top=top)
        out, _ = self.run_compare(chunks, rows)
        self.assertEqual(out['aux']['aux_chunks'], [(PA0, 0x4000, False), (PA0 + 0x4000, 0x10000, True), (PA0 + 0x14000, 0xc000, False)])

    def test_the_effects_of_the_collection_are_each_checked(self):
        for what, fault in (('the handoff\'s base is not PARAMS\'', dict(handoff={0x2d8: r18b.AUX_VA_BASE + 0x4000})), ('the handoff\'s end is not PARAMS\'', dict(handoff={0x2e8: r18b.AUX_VA_BASE + 0x40000})),
                            ('the header is below the base', dict(handoff={0x2e0: r18b.AUX_VA_BASE - 0x4000})), ('the header is past the end', dict(handoff={0x2e0: r18b.AUX_VA_BASE + 0x30000})),
                            ('the header is not page aligned', dict(handoff={0x2e0: r18b.AUX_VA_BASE + 0x8004})), ('avail_start and the boot_args\' top differ', dict(handoff={0x1020: AVAIL})),
                            ('PARAMS\' avail_start is not the handoff\'s', dict(params={0x170: AVAIL})), ('the preload\'s base was not moved', dict(params={0x2310: PAYLOAD})),
                            ('the RAM disk\'s base was not moved', dict(tree={0x11ab0: PAYLOAD + 0x400000})), ('the preload\'s base in the tree was not moved', dict(tree={0x136f4: PAYLOAD})),
                            ('a word of PARAMS that is not the collection\'s changed (the box)', dict(params={24: 300})), ('a word of the handoff that is not the collection\'s changed', dict(handoff={0x40: 1})),
                            ('a word of the tree that is not the collection\'s changed', dict(tree={0x100: 1})), ('the first leaf is missing', dict(leaves=lambda l: [0] + l[1:])),
                            ('the last leaf is missing', dict(leaves=lambda l: l[:-1])), ('an extra leaf', dict(leaves=lambda l: [*l, 0x6000000000703 | (PA0 + 0x2c000)])),
                            ('a leaf maps another page', dict(leaves=lambda l: [*l[:3], l[3] + 0x4000, *l[4:]])), ('a leaf is not valid', dict(leaves=lambda l: [*l[:3], l[3] & ~3, *l[4:]])),
                            ('the leaves are in the wrong order', dict(leaves=lambda l: [l[1], l[0], *l[2:]])), ('the leaves are at another offset', dict(leaf_at=r18b.AUX_LEAF_AT + 8)),
                            ('the virtual base is not the kernel\'s vmax', dict(va_base=r18b.AUX_VA_BASE + LEAF))):
            with self.subTest(what):
                chunks, rows = forward(self.chunks14, **fault)
                self.refused(chunks, rows)

    def test_the_collections_chunks_are_held_to_its_range(self):
        for what, aux in (('it starts late', [dict(kind=sb.KIND_OTHER, dest=PA0 + LEAF, data=bytes(AUX_BYTES - LEAF))]), ('it runs past its end', [dict(kind=sb.KIND_OTHER, dest=PA0, data=bytes(AUX_BYTES + 16))]),
                          ('it ends early', [dict(kind=sb.KIND_OTHER, dest=PA0, data=bytes(AUX_BYTES - 16))]), ('it is another kind', [dict(kind=sb.KIND_MONITOR_DATA, dest=PA0, data=bytes(AUX_BYTES))]),
                          ('there is none', []), ('a stray chunk follows it inside the reservation', [dict(kind=sb.KIND_OTHER, dest=PA0, data=bytes(AUX_BYTES)), dict(kind=sb.KIND_OTHER, dest=PA0 + AUX_BYTES, data=bytes(16))])):
            with self.subTest(what):
                chunks, rows = forward(self.chunks14, aux)
                self.refused(chunks, rows)

    def test_the_range_in_params_must_be_a_range(self):
        for what, top in (('it is empty', 0), ('it is bigger than the reservation', SPAN + LEAF), ('it is not a whole number of pages', 0x2c010)):
            with self.subTest(what):
                chunks, rows = forward(self.chunks14, [dict(kind=sb.KIND_OTHER, dest=PA0, data=bytes(max(top, 16)))], top=top)
                self.refused(chunks, rows)

    def test_the_payload_area_and_the_table_are_held(self):
        chunks, rows = forward(self.chunks14)
        shifted = [dict(c, dest=c['dest'] - 0x800000) if c['dest'] == PAYLOAD + SPAN + 0x400000 else c for c in chunks]      # the RAM disk moved by half a reservation
        self.refused(shifted, [row(c) for c in shifted])
        unmoved = [dict(c, dest=c['dest'] - SPAN) if c['dest'] >= PAYLOAD + SPAN and c['kind'] == sb.KIND_OTHER and c.get('data') is not None and c['dest'] > PA0 + SPAN else c for c in chunks]
        self.refused(sorted(unmoved, key=lambda c: c['dest']), [row(c) for c in sorted(unmoved, key=lambda c: c['dest'])])
        self.refused(chunks, rows[:-1])
        self.refused(chunks, [dict(rows[0], dest=rows[0]['dest'] + 16), *rows[1:]])
        self.refused([*chunks, dict(kind=sb.KIND_OTHER, dest=0x890000000 + 16 * SPAN, size=0x10000)], [*rows, dict(kind=sb.KIND_OTHER, dest=0x890000000 + 16 * SPAN, size=0x10000, sha256=bytes(32))])
        self.refused(chunks, rows, guest_bytes=r18b.packed_bytes(chunks) + 64)
        data_changed = [dict(c, data=c['data'] + bytes(16)) if c['kind'] == sb.KIND_KERNEL else c for c in chunks]
        self.refused(data_changed, [row(c) for c in data_changed])
        with mock.patch.object(r18b, 'RUNG14_TABLE_SHA256', 'ab' * 32), self.assertRaises(ch.Refused) as caught:
            r18b.compare(chunks, rows, r18b.packed_bytes(chunks), 352, None)
        self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')

    def test_a_refusal_of_rung_14s_comparison_is_a_mismatch_here_too(self):
        chunks, rows = forward(self.chunks14)

        def refuse(*args):
            raise ch.Refused('PANEL_MISMATCH', 'the box is not 110')
        with pinned(self.chunks14, self.rows14), mock.patch.object(r14b, 'compare', refuse), self.assertRaises(ch.Refused) as caught:
            r18b.compare(chunks, rows, r18b.packed_bytes(chunks), 352, None)
        self.assertIn('with the AuxKC taken out', caught.exception.detail)
        self.assertIn('the box is not 110', caught.exception.detail)

    def test_the_pins_are_rung_14s_own_bundle(self):
        self.assertEqual((r18b.RUNG14_TABLE_SHA256[:8], r18b.RUNG14_GUEST_BYTES, r18b.RUNG14_CHUNK_COUNT), ('8522b4eb', 1_933_128_512, 348))
        self.assertEqual((r18b.RUNG14_GUEST_BYTES, r18b.RUNG14_CHUNK_COUNT), (r14b.RUNG13_GUEST_BYTES, r14b.RUNG13_CHUNK_COUNT), 'rung 14 has rung 13\'s count and size: the box is one word')
        self.assertEqual((r18b.AUX_SPAN, r18b.LEAF_BYTES), (0x1000000, 0x4000))
        source = (ROOT / 'probes/xnuboot.py').read_text()
        self.assertIn('AUXKC_SPAN = 0x01000000', source)


class Dispatch(unittest.TestCase):
    def call(self, run, label, auxkc=None):
        panel = dict(run=run, **({'auxkc': auxkc} if auxkc else {}))
        return r7b.with_guest(panel, XARS, dict(build_label=label), [], [], b'', 352, M11.ISC_INFO)

    def test_rung_18s_label_or_collection_always_reaches_rung_18s_comparison_and_is_refused_unless_both_hold(self):
        run = dict(box_s=110, monitor=m1.ROOT_CARRY_MONITOR_SHA256, reporter=m1.ROOT_CARRY_REPORTER_SHA256)
        for what, label, aux in (('the label of rung 14 with a collection', r14b.RUNG14_LABEL, dict(top='0x2c000')), ('rung 18\'s label without a collection', ax.AUXKC_LABEL, None)):
            with self.subTest(what), self.assertRaises(ch.Refused) as caught:
                self.call(run, label, aux)
            self.assertEqual(caught.exception.name, 'PANEL_MISMATCH')

    def test_rung_14s_form_still_reaches_rung_14s_comparison(self):
        seen = []
        run = dict(box_s=110, monitor=m1.ROOT_CARRY_MONITOR_SHA256, reporter=m1.ROOT_CARRY_REPORTER_SHA256)
        with mock.patch.object(r14b, 'with_guest', lambda *a: seen.append(a) or 'r14'), mock.patch.object(r18b, 'with_guest', side_effect=AssertionError('rung 18 reached')):
            out = r7b.with_guest(dict(run=run), XARS, dict(build_label=r14b.RUNG14_LABEL), [], [], b'', 352, M11.ISC_INFO)
        self.assertEqual((out, len(seen)), ('r14', 1))


class Builder(unittest.TestCase):
    def test_the_record_of_rung_18_is_built_with_its_label_and_is_under_the_held_limit(self):
        text = STATE['r18']
        self.assertTrue(text.startswith('SNAPINTOSH SP11 STICK BUNDLE - AUTHORISATION RECORD (format 1, label M1RUN-ACKPANIC-Z-RUNG18)'))
        self.assertLessEqual(len(text.encode()), M5.HELD_LIMIT)
        self.assertGreater(M5.HELD_LIMIT - len(text.encode()), 512, 'the record is under the held limit with a margin: the real guest\'s numbers have the same width as the stand-in\'s')
        self.assertNotEqual(text, STATE['r14'])
        self.assertIn('BOX_S=110', text)
        self.assertIn(standin_auxkc()[1], text, 'the record names the collection by its SHA-256')

    def test_the_older_records_are_what_they_were_with_rung_18_in_the_tree(self):
        for name, key, again in (('14', 'r14', M14.record14), ('13', 'r13', M13.record13), ('12', 'r12', M12.record12), ('11', 'r11', M11.record11), ('10', 'r10', M10.record10), ('9', 'r9', M9.record9)):
            code, text, err = again(f'again-{name}-r18')
            self.assertEqual((code, text), (0, STATE[key]), err)
        for key in ('r14', 'r13', 'r12', 'r11', 'r10', 'r9', 'r8', 'r7'):
            with self.subTest(key):
                self.assertNotIn('RUNG18', STATE[key])
                self.assertNotIn('AuxKC', STATE[key].replace('AuxKC route', ''), 'no older record names a collection')

    def test_a_build_with_the_approved_record_of_another_kind_is_refused_whichever_is_the_guest(self):
        for what in ('rung 14', 'rung 13', 'rung 12', 'rung 11'):
            key = 'r' + what.split()[1]
            with self.subTest(f'rung 18\'s guest under {what}\'s record'):
                code, out, err, written = build18('cross-18-' + what.replace(' ', ''), approved=STATE[key])
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists(), 'nothing is written')
        for what, builder in (('rung 14', M14.build14), ('rung 13', M13.build13), ('rung 12', M12.build12)):
            with self.subTest(f'{what}\'s guest under rung 18\'s record'):
                code, out, err, written = builder('cross-' + what.replace(' ', '') + '-with-18', approved=STATE['r18'])
                self.assertEqual((code, BT.refusal(out)), (1, 'REFUSED=AUTH_RECORD_MISMATCH'), err)
                self.assertFalse(written.exists())

    def test_the_approved_record_of_rung_18_builds_its_own_bundle_through_the_stand_in_loader(self):
        code, out, err, written = build18('own-18', approved=STATE['r18'])
        self.assertEqual(code, 0, err)
        self.assertTrue(any(written.rglob('GUEST.DAT')))

    def test_rung_18_without_its_collection_or_with_another_box_word_label_or_digest_is_refused(self):
        for what, over, names in (('no collection', dict(auxkc=None, auxkc_sha256=None), ('AUXKC_REFUSED',)), ('no digest', dict(auxkc_sha256=None), ('AUXKC_REFUSED',)),
                                  ('a wrong digest', dict(auxkc_sha256='0' * 64), ('AUXKC_REFUSED',)), ('box 90', dict(time_box_s=90), ('AUXKC_REFUSED', 'M1_REPORT_MISMATCH', 'PANEL_MISMATCH')),
                                  ('box 300', dict(time_box_s=300), ('AUXKC_REFUSED', 'LET_PANIC_REFUSED', 'GUEST_PROFILE_REFUSED', 'M1_REPORT_MISMATCH')),
                                  ('word 361', dict(boot_arg='cpu_boot_timeout_secs=361'), ('BOOT_ARG_REFUSED',)), ('rung 11 profile', dict(guest_profile=gpb.SEP), ('AUXKC_REFUSED', 'GUEST_PROFILE_REFUSED', 'M1_REPORT_MISMATCH')),
                                  ('no ISC image', dict(isc_image=None), ('GUEST_PROFILE_REFUSED', 'AUXKC_REFUSED'))):
            with self.subTest(what):
                code, text, err = record18('refused-18-' + what.replace(' ', ''), **over)
                self.assertEqual(code, 1, err)
                self.assertIn(BT.refusal(text).split('=', 1)[1], names)

    def test_rung_14_with_a_collection_and_the_label_of_rung_14_is_refused(self):
        path, sha = standin_auxkc()
        args = M5.args5('r14-with-aux', 110, **M14.over14(dict(auxkc=path, auxkc_sha256=sha)))
        with M14.patched14(), PS.stand_in():
            code, text, err = BT.cli(['authorisation-template', 'real', *M9.opts9(args)])
        self.assertEqual((code, BT.refusal(text)), (1, 'REFUSED=AUXKC_REFUSED'), err)

    def test_the_default_pair_serves_rung_18_and_the_ring_pair_does_not(self):
        with mock.patch.dict(m1.ACK_PAIRS, M5.REAL_PAIRS):
            m1.check_pair_form('ack', W360, m1.ROOT_CARRY_MONITOR_SHA256, m1.ROOT_CARRY_REPORTER_SHA256, XARS, 110, ax.AUXKC_LABEL)
            with self.assertRaises(ch.Refused) as caught:
                m1.check_pair_form('ack', W360, m1.RING_MONITOR_SHA256, m1.RING_REPORTER_SHA256, XARS, 110, ax.AUXKC_LABEL)
            self.assertEqual(caught.exception.name, 'M1_REPORT_MISMATCH')

    def test_the_panel_of_rung_18_is_what_the_words_read(self):
        panel = STATE['r18-panel']
        self.assertEqual((panel['profile'], panel['isc'], panel['key_tail'], panel['rung18']['label']), (XARS, True, '+auxkc', r18b.RUNG18_LABEL))
        self.assertEqual(panel['rung18']['auxkc']['bundles'], (ax.AUXKC_BUNDLE,))
        self.assertEqual((panel['rung14']['label'], panel['rung12']['guest_sha16']), (r18b.RUNG18_LABEL, panel['rung18']['guest_sha16']))
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True, rung18=panel['rung18'], rung14=panel['rung14'])), pn.rungs.r18)
        self.assertIs(pn.rungs.rung_of(dict(let_panic=True, boot_arg=W360, profile=XARS, isc=True, rung14=panel['rung14'])), pn.rungs.r14)
        self.assertEqual(pn.kind_key(dict(panel='console', boot_arg=W360, let_panic=True, panel_facts=panel)), pn.rungs.KEY18)
        self.assertEqual(pn.rungs.KEY18, pn.rungs.KEY12 + '+auxkc')
        self.assertEqual(len({pn.rungs.KEY12, pn.rungs.KEY13, pn.rungs.KEY14, pn.rungs.KEY17, pn.rungs.KEY18}), 5)


class Hygiene(unittest.TestCase):
    def test_the_new_files_are_under_the_size_of_a_file_of_this_tool_and_say_nothing_of_the_machine(self):
        for name in ('sp11_stick_bundle_auxkc.py', 'sp11_stick_bundle_rung18.py', 'sp11_stick_bundle_panel_rung18.py', 'sp11_stick_bundle_panel_rung18d.py', 'test-sp11-stick-monitor-rung18.py',
                     'test-sp11-stick-monitor-rung18-words.py'):
            data = (TOOLS / name).read_bytes()
            with self.subTest(name):
                self.assertLess(len(data), 51200)
                self.assertLess(data.count(b'\n'), 1500)
                self.assertTrue(data.splitlines()[1] == b'# SPDX-License-Identifier: MIT' or data.splitlines()[0] == b'# SPDX-License-Identifier: MIT')
                for private in (b'/Use' + b'rs/', b'sae' + b'ed', b'/Vol' + b'umes/'):
                    self.assertNotIn(private, data)
        for path in (ROOT / 'drivers/snap-hello/hello.cpp', ROOT / 'drivers/snap-hello/build.sh', ROOT / 'drivers/snap-hello/kmod_info.c'):
            self.assertIn(b'SPDX-License-Identifier: MIT', path.read_bytes())


if __name__ == '__main__':
    unittest.main()
