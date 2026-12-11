#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of the opt-in monitor evidence ring (SNAP_EVIDENCE_RING; compat/evidence-ring.h, docs/SP11-EVIDENCE-RING.md):

  python3 tools/test-evidence-ring.py

HeaderTests: tools/test-evidence-ring.c against compat/evidence-ring.h (checksum vectors, due and wait, a wrapped ring, torn-write detection, clean accounting, the footprint of a
sample, token-serialised writers) and against 8 seeded faults of that header, each of which must make the program fail. DecoderTests: tools/sp11_evidence_decode.py reads the C
program's own dump and agrees, word for word, with an independent Python writer; deliberately faulty dumps (bad magic, a damaged header, zero-filled, header only, truncated,
torn and stale and misplaced entries, a gap, UCS-2 and malformed Shell text, a wrong address) are rejected or reported with their named reason; the Shell text of `dmem` decodes to the
same report as the raw bytes. SourceTests: every line of the monitor's sources that names the feature is inside an `#if SNAP_EVIDENCE_RING` region. MonitorBuild (clang and a q1n1
checkout, else SKIP, which is never a pass): the profile tool adds the define only on request and only with the CPU-start acknowledge, the gate off has none of the symbols, the gate on
has the window block after the acknowledge's, a context of the default's size (the ring is carved from the work area's tail, not a member of the context) and a build the gate does
not fit (no acknowledge, no SNAP_PLATFORM_SP11, the lock-free vCPU 0 tick) is an #error. Nothing here runs on hardware; the ring is EXPERIMENTAL."""
import contextlib
import io
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_wrapper_testlib as T  # noqa: E402
import sp11_evidence_decode as D  # noqa: E402

ROOT, TOOLS = T.ROOT, T.TOOLS
SCRATCH = ROOT / 'build' / 'evidence-ring-test-scratch'
HEADER = ROOT / 'compat/evidence-ring.h'
GATE = '#if SNAP_EVIDENCE_RING'
FEATURE = re.compile(r'\b(evidence_\w+|EVR_\w+|evr_\w+|OUT_EVIDENCE|SNAP_EVIDENCE_RING)\b')
MONITOR_FILES = ('probes/xnuboot.c', 'probes/xnuboot/async.c', 'probes/xnuboot/clock_timer.c', 'probes/xnuboot/mmio_dispatch.c', 'probes/xnuboot/report.c',
                 'probes/xnuboot/report_layout.c', 'probes/xnuboot/setup.c', 'probes/xnuboot/prepare.c', 'probes/xnuboot/stage2.c')
# (what is wrong, the text of the header that goes, the text that replaces it): each text occurs once, and each fault must fail tools/test-evidence-ring.c.
MUTANTS = (
    ('a checksum that ignores the nonce', 'uint64_t h = nonce ^ UINT64_C(0x9e3779b97f4a7c15);', 'uint64_t h = UINT64_C(0x9e3779b97f4a7c15);'),
    ('a checksum that may be zero', 'return h ? h : 1;', 'return h;'),
    ('a checksum that leaves out the last body word', 'w[EVR_E_CHECKSUM] = evr_sum(r->header.s.head[EVR_H_NONCE], w, EVR_E_CHECKSUM);',
     'w[EVR_E_CHECKSUM] = evr_sum(r->header.s.head[EVR_H_NONCE], w, EVR_E_CHECKSUM - 1);'),
    ('no clean of a sample', '    clean(e, EVR_ENTRY_BYTES);\n', ''),
    ('a ring whose slot is not derived from the sequence number', 'struct evr_entry *e = &r->entry[(seq - 1) % EVR_ENTRIES];', 'struct evr_entry *e = &r->entry[r->header.s.slot];'),
    ('a wait that ignores the guest\'s own deadline', 'return wait < delay ? wait : delay;', 'return wait;'),
    ('a wait that ignores the due time (a wedged guest is never sampled)', 'return wait < delay ? wait : delay;', 'return delay;'),
    ('a setup that leaves stale bytes', 'for (unsigned n = 0; n < EVR_RING_BYTES / 8; n++) ((volatile uint64_t *)(void *)r)[n] = 0;', ''),
    ('a final record whose header words are not cleaned', '    clean(r->header.s.head, 128);       /* words 7 and 8 are in different 64-byte lines */\n', ''),
    ('a final clean that stops at the first line (word 8 stays dirty)', 'clean(r->header.s.head, 128);', 'clean(r->header.s.head, 64);'),
)


def clang():
    return T.find_tool('clang')


def writer_script(count=700, final=True, nonce=0x0123456789ABCDEF):
    """The ring tools/test-evidence-ring.c --dump makes, written by an independent Python implementation of the layout: bytes."""
    ring = bytearray(D.RING_BYTES)
    hz, interval, setup = 19200000, 4800000, 5000000
    head = [D.MAGIC, D.ENTRIES << 32 | 128 << 16 | 1, nonce, 0x7509400000, setup, hz, interval, 0, 0, 1, 0, 0, 0, 0, 0, 0]
    head[15] = D.header_sum(head)
    tail = [0, 0]
    seq, final_ticks, noted, last_ticks, last_pc = 0, 0, 0, 0, 0

    def entry(ticks, pc, traps, irq, remaining, kind, elr_el1):
        nonlocal seq, last_ticks, last_pc
        seq += 1
        last_ticks, last_pc = ticks, pc
        w = [seq, ticks, pc, 0x3C5 | kind << 32, elr_el1, pc + 8, 0xFFFFFE0012345670, remaining & D.MASK, traps, 0x96000045 << 32 | irq, 512 << 32 | 40, 17414 << 32 | 10,
             3 << 32 | 1 << 16 | 90, tail[0], tail[1]]
        w.append(D.fold(nonce, w))
        at = D.HEADER_BYTES + (seq - 1) % D.ENTRIES * D.ENTRY_BYTES
        ring[at:at + D.ENTRY_BYTES] = struct.pack('<16Q', *w)

    for n in range(count):
        if n == 500:
            tail, noted = [7 << 57 | 1 << 56 | 2 << 54 | 0x1C << 32 | 0x1234, tail[0]], noted + 1
        if n == 600:
            tail, noted = [3 << 57 | 2 << 54 | 0x14600 << 32 | 0xFFFF0000, tail[0]], noted + 1
        entry(setup + interval * n, 0xFFFFFE000B86EAE8 + 4 * n, 1000 + n, 10 + n, 5760000000 - 4800000 * n, 1, 0xFFFFFE000B86EAE8 + 4 * n + 4)
    if final:
        final_ticks = setup + interval * 700 + 77
        entry(final_ticks, 0xFFFFFE000B8716A8, 123456, 777, -5, 2, 12)
        head[7], head[8] = seq, final_ticks
    ring[:128] = struct.pack('<16Q', *head)
    ring[128:200] = struct.pack('<9Q', seq + 1, seq % D.ENTRIES, last_ticks, seq, tail[0], tail[1], noted, last_pc, last_pc + 8)     # the writer's own state words
    return bytes(ring)


def shell_text(blob, address=0x7509400000, trailer=True, size=None):
    """The text the pinned Shell prints for `dmem address size` (low 32 bits of the line address), then what the extract lines add."""
    lines = [f'Memory Address {address:016X} {len(blob) if size is None else size:X} Bytes']
    for i in range(0, len(blob), 16):
        raw = blob[i:i + 16]
        hexes = ' '.join(f'{b:02X}' for b in raw[:8]) + '-' + ' '.join(f'{b:02X}' for b in raw[8:])
        lines.append(f'  {(address + i) & 0xFFFFFFFF:08X}: {hexes}  *{"".join(chr(b) if 0x20 <= b < 0x7F else "." for b in raw)}*')
    if trailer:
        lines += ['Type       Start            End              # Pages          Attributes', 'Available  0000000000000000-0000000000000FFF  0000000000000001 000000000000000F',
                  '04/05/2027', '01:20:58 (LOCAL)', f'EVIDENCE-EXTRACT-END ring=0x{address:X} bytes=0x{D.RING_BYTES:X}']
    return '\r\n'.join(lines) + '\r\n'


def host_test(header_dir=None, name='t', dump=None):
    """(exit status, output) of tools/test-evidence-ring.c built against the real header, or against the one in `header_dir` when that comes first on the include path."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    exe = SCRATCH / name
    include = [f'-I{header_dir}'] if header_dir else []
    built = subprocess.run([clang(), '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=undefined', *include,
                            f'-I{ROOT / "compat"}', str(TOOLS / 'test-evidence-ring.c'), '-o', str(exe), '-lpthread'], capture_output=True, text=True)
    if built.returncode:
        return None, built.stderr[-1500:]
    done = subprocess.run([str(exe), *(['--dump', str(dump)] if dump else [])], capture_output=True, text=True, timeout=300)
    return done.returncode, done.stdout + done.stderr


def inside_gate(text):
    """[(line number, line)] of the lines of `text` that name the feature outside every `#if SNAP_EVIDENCE_RING` region, found with a stack of the conditionals."""
    stack, outside = [], []
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if re.match(r'#\s*if', stripped):
            stack.append(stripped in (GATE, '#ifndef SNAP_EVIDENCE_RING'))
        elif re.match(r'#\s*endif', stripped):
            stack.pop()
        elif re.match(r'#\s*else', stripped) and stack:
            stack[-1] = False
        elif FEATURE.search(line) and not any(stack) and not stripped.startswith(('/*', '*', '//')):
            outside.append((number, line.strip()))
    return outside


@unittest.skipUnless(clang(), 'no clang')
class HeaderTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(SCRATCH / 'mutants', ignore_errors=True)

    def test_the_real_header_passes_and_the_dump_decodes_like_an_independent_writer(self):
        dump = SCRATCH / 'c-dump.bin'
        SCRATCH.mkdir(parents=True, exist_ok=True)
        code, text = host_test(dump=dump)
        self.assertEqual(code, 0, text)
        self.assertRegex(text, r'PASS: \d+ checks, 0 failed')
        self.assertEqual(dump.read_bytes(), writer_script(), 'the C writer and the Python writer of the layout disagree')

    def test_each_seeded_fault_of_the_header_fails_the_program(self):
        text = HEADER.read_text()
        for index, (what, old, new) in enumerate(MUTANTS):
            with self.subTest(what):
                self.assertEqual(text.count(old), 1, f'{what}: the text to replace occurs {text.count(old)} times')
                directory = SCRATCH / 'mutants' / str(index)
                directory.mkdir(parents=True, exist_ok=True)
                (directory / 'evidence-ring.h').write_text(text.replace(old, new))
                code, out = host_test(directory, f'mutant{index}')
                self.assertNotEqual(code, 0, f'{what}: the program passes with this fault')


class DecoderTests(unittest.TestCase):
    def reject(self, blob, reason, address=None):
        with self.assertRaises(D.Rejected) as caught:
            D.decode(blob, address)
        self.assertEqual(caught.exception.reason, reason, str(caught.exception))

    def sealed(self, blob, slot, **words):
        """A copy of `blob` whose entry in `slot` has the words in `words` (index: value) replaced and the checksum recomputed under the ring's own nonce."""
        blob = bytearray(blob)
        at = D.HEADER_BYTES + slot * D.ENTRY_BYTES
        w = list(struct.unpack('<16Q', blob[at:at + D.ENTRY_BYTES]))
        for index, value in words.items():
            w[int(index[1:])] = value
        w[15] = D.fold(0x0123456789ABCDEF, w[:15])
        blob[at:at + D.ENTRY_BYTES] = struct.pack('<16Q', *w)
        return bytes(blob)

    def test_a_clean_dump_is_whole_and_a_sealed_but_inconsistent_one_is_partial(self):
        good = writer_script()
        self.assertEqual(D.decode(good).verdict, 'WHOLE')
        self.assertEqual(D.decode(writer_script(count=5, final=False)).verdict, 'WHOLE')
        faults = {
            'a sequence number of another slot': self.sealed(good, 10, w0=500),
            'a sequence number five laps ahead': self.sealed(good, 10, w0=11 + 480 * 5),
            'a second final record': self.sealed(good, 20, w3=0x3C5 | 2 << 32),
            'a kind and a vCPU the writer never stores': self.sealed(good, 40, w3=0x3C5 | 3 << 32 | 9 << 40),
            'a counter before the ring was set up': self.sealed(good, 30, w1=1),
            'a counter that goes backwards': self.sealed(good, 31, w1=5000000 + 4800000 * 100),
        }
        for what, blob in faults.items():
            with self.subTest(what):
                self.assertEqual(D.decode(blob).verdict, 'PARTIAL', what)
        torn = bytearray(good)
        torn[D.HEADER_BYTES + 5 * D.ENTRY_BYTES + 64] ^= 1
        self.assertEqual(D.decode(bytes(torn)).verdict, 'PARTIAL')
        self.assertEqual(D.decode(good[:D.HEADER_BYTES + 100 * D.ENTRY_BYTES]).verdict, 'PARTIAL')

    def test_a_wrapped_ring_with_a_final_record(self):
        report = D.decode(writer_script(), 0x7509400000)
        self.assertEqual((len(report.samples), report.samples[0].seq, report.samples[-1].seq), (480, 222, 701))
        self.assertTrue(report.wrapped)
        self.assertEqual((report.empty, report.bad_checksum, report.wrong_slot, report.gaps, report.truncated_bytes), (0, 0, 0, [], 0))
        self.assertEqual((report.final.seq, report.final.pc, report.final.elr_el1, report.final.remaining), (701, 0xFFFFFE000B8716A8, 12, -5))
        last = report.samples[-2]
        self.assertEqual((last.traps, last.timer_irqs, last.events, last.calls, last.mmio_reads, last.mmio_writes, last.uart_tx, last.panic_calls, last.console_len),
                         (1699, 709, 512, 40, 17414, 10, 3, 1, 90))
        self.assertEqual([D.tail_text(w) for w in last.tail], ['m3.R4 +0x14600=0xFFFF0000', 'm7.W4 +0x1C=0x1234'])
        self.assertIn('WRAPPED', D.format_report(report))

    def test_an_unwrapped_ring_without_a_final_record_says_the_report_was_never_reached(self):
        report = D.decode(writer_script(count=37, final=False))
        self.assertEqual((len(report.samples), report.empty, report.wrapped, report.final), (37, 443, False, None))
        self.assertIn('did not reach the monitor\'s report', D.format_report(report))

    def test_the_shell_text_gives_the_same_report_as_the_bytes(self):
        blob = writer_script(count=100, final=False)
        text_blob, address, complete = D.from_shell_text(shell_text(blob))
        self.assertEqual((text_blob, address, complete), (blob, 0x7509400000, True))
        self.assertEqual(D.format_report(D.decode(text_blob, address)), D.format_report(D.decode(blob, 0x7509400000)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'EVID1.TXT'
            path.write_text(shell_text(blob), newline='')
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(D.main(['decode', str(path)]), 0, err.getvalue())
            self.assertIn('100 valid samples', out.getvalue())

    def test_bad_magic_and_a_zero_filled_dump_are_rejected(self):
        blob = bytearray(writer_script())
        blob[0] ^= 1
        self.reject(bytes(blob), 'BAD_MAGIC')
        self.reject(bytes(D.RING_BYTES), 'BAD_MAGIC')
        with self.assertRaises(D.Rejected) as caught:
            D.decode(bytes(D.RING_BYTES))
        self.assertIn('all zero', caught.exception.detail)

    def test_a_damaged_header_and_a_wrong_layout_are_rejected(self):
        blob = bytearray(writer_script())
        for word in (2, 3, 6, 14):                    # a checksummed word of the header
            damaged = bytearray(blob)
            damaged[word * 8] ^= 0x10
            self.reject(bytes(damaged), 'HEADER_CHECKSUM')
        unsummed = bytearray(blob)
        unsummed[7 * 8] ^= 0x10                       # the final-seq word is outside the checksum: still decodes, the note says so
        self.assertTrue(any('final record' in n for n in D.decode(bytes(unsummed)).notes))
        other = list(struct.unpack('<16Q', blob[:128]))
        other[1] = D.ENTRIES << 32 | 128 << 16 | 2
        other[15] = D.header_sum(other)
        self.reject(struct.pack('<16Q', *other) + blob[128:], 'LAYOUT')

    def test_a_short_dump_and_a_header_only_dump(self):
        blob = writer_script()
        self.reject(blob[:4000], 'SHORT_DUMP')
        self.reject(b'', 'SHORT_DUMP')
        self.reject(blob[:D.HEADER_BYTES], 'NO_VALID_ENTRY')
        self.reject(blob[:D.HEADER_BYTES] + bytes(len(blob) - D.HEADER_BYTES), 'NO_VALID_ENTRY')

    def test_a_truncated_dump_keeps_the_whole_entries(self):
        blob = writer_script(count=37, final=False)
        cut = blob[:D.HEADER_BYTES + 20 * 128 + 64]       # twenty whole entries and half of the twenty-first
        report = D.decode(cut)
        self.assertEqual((len(report.samples), report.truncated_bytes > 0), (20, True))
        self.assertTrue(any(n.startswith('TRUNCATED') for n in report.notes))

    def test_a_torn_last_entry_is_reported_and_the_rest_decodes(self):
        blob = bytearray(writer_script(count=37, final=False))
        newest = D.HEADER_BYTES + 36 * 128
        blob[newest + 64:newest + 128] = bytes(64)      # the second cache line never reached DRAM
        report = D.decode(bytes(blob))
        self.assertEqual((len(report.samples), report.bad_checksum, report.samples[-1].seq), (36, 1, 36))
        self.assertTrue(any('fail the checksum' in n for n in report.notes))

    def test_a_stale_entry_a_misplaced_entry_and_a_duplicate_are_not_taken(self):
        blob = bytearray(writer_script(count=37, final=False))
        other = writer_script(count=37, final=False, nonce=0x1111)
        at = D.HEADER_BYTES + 5 * 128
        blob[at:at + 128] = other[at:at + 128]                       # an entry of an earlier run in this run's RAM
        report = D.decode(bytes(blob))
        self.assertEqual((report.bad_checksum, len(report.samples), report.gaps), (1, 36, [(6, 6)]))
        blob = bytearray(writer_script(count=37, final=False))
        src, dst = D.HEADER_BYTES + 3 * 128, D.HEADER_BYTES + 100 * 128
        blob[dst:dst + 128] = blob[src:src + 128]                      # a whole entry in a slot its sequence number does not belong to
        report = D.decode(bytes(blob))
        self.assertEqual((report.wrong_slot, len(report.samples)), (1, 37))

    def test_a_gap_in_the_sequence_is_reported(self):
        blob = bytearray(writer_script(count=37, final=False))
        at = D.HEADER_BYTES + 10 * 128
        blob[at:at + 128] = bytes(128)
        report = D.decode(bytes(blob))
        self.assertEqual((report.gaps, report.empty, len(report.samples)), ([(11, 11)], 444, 36))

    def test_the_address_the_dump_was_taken_at_must_be_the_header_s(self):
        self.reject(writer_script(), 'ADDRESS_MISMATCH', 0xA27FF0000)
        self.assertEqual(len(D.decode(writer_script(), 0x7509400000).samples), 480)

    def test_faulty_shell_text_is_rejected(self):
        blob = writer_script(count=10, final=False)
        good = shell_text(blob)
        cases = {'NO_DMEM_BLOCK': good.replace('Memory Address', 'Memory Adress'), 'LINE_ADDRESS': good.replace('  09400010:', '  09400020:', 1),
                 'ASCII_COLUMN': good.replace('*SNAPEVR1', '*SNAPEVR2', 1), 'END_LINE_ADDRESS': good.replace('ring=0x7509400000', 'ring=0x7509400001')}
        for reason, text in cases.items():
            with self.subTest(reason):
                with self.assertRaises(D.Rejected) as caught:
                    D.from_shell_text(text)
                self.assertEqual(caught.exception.reason, reason)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'u.txt'
            path.write_bytes('\ufeffMemory Address'.encode('utf-16-le'))
            with self.assertRaises(D.Rejected) as caught:
                D.load(path)
            self.assertEqual(caught.exception.reason, 'UCS2_OUTPUT')
            path.write_bytes(b'')
            with self.assertRaises(D.Rejected) as caught:
                D.load(path)
            self.assertEqual(caught.exception.reason, 'EMPTY_FILE')

    def test_a_shell_text_that_ends_inside_the_block_keeps_the_whole_entries(self):
        blob = writer_script(count=37, final=False)
        text = shell_text(blob, trailer=False)
        cut = '\r\n'.join(text.split('\r\n')[:1 + (D.HEADER_BYTES + 20 * 128) // 16]) + '\r\n'
        data, address, complete = D.from_shell_text(cut)
        self.assertFalse(complete)
        self.assertEqual(len(D.decode(data, address).samples), 20)

    def test_the_command_line_exit_statuses_and_locate(self):
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = Path(tmp) / 'good.bin', Path(tmp) / 'bad.bin'
            good.write_bytes(writer_script(count=5, final=False))
            bad.write_bytes(bytes(D.RING_BYTES))
            for path, expected in ((good, 0), (bad, 1)):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(D.main(['decode', str(path), '--json']), expected, err.getvalue())
                if expected:
                    self.assertIn('REJECTED BAD_MAGIC', err.getvalue())
                else:
                    self.assertEqual(len(json.loads(out.getvalue())['samples']), 5)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                D.main(['locate', '0xA19000000', '0xF000000'])
            self.assertIn('dmem 0xA27FF0000 0x10000 >a SP11\\EVID1.TXT', out.getvalue())
            self.assertEqual(D.locate(0xA19000000, 0xF000000, txm_native=True), 0xA27FF0000 - 0x300000)


class SourceTests(unittest.TestCase):
    def test_every_line_that_names_the_feature_is_inside_the_gate(self):
        for name in MONITOR_FILES:
            with self.subTest(name):
                outside = inside_gate((ROOT / name).read_text())
                self.assertEqual(outside, [], f'{name} names the feature outside `{GATE}`')
        self.assertEqual(inside_gate((ROOT / 'probes/xnuboot/evidence.c').read_text()), [])

    def test_the_helper_finds_a_line_outside_the_gate(self):
        self.assertEqual(inside_gate('int a;\nevidence_tick(c);\n'), [(2, 'evidence_tick(c);')])
        self.assertEqual(inside_gate('#if SNAP_EVIDENCE_RING\nevidence_tick(c);\n#endif\n'), [])
        self.assertEqual(inside_gate('#if SNAP_EVIDENCE_RING\nint a;\n#else\nevidence_tick(c);\n#endif\n'), [(4, 'evidence_tick(c);')])

    def test_the_three_range_checks_use_the_end_the_ring_is_carved_below(self):
        for name, needle in (('probes/xnuboot/prepare.c', 'WORK_RANGE_END(c)-c->work_start'), ('probes/xnuboot/stage2.c', '.hi = WORK_RANGE_END(c)'),
                             ('probes/xnuboot/mmio_dispatch.c', 'pa < WORK_RANGE_END(c)')):
            self.assertIn(needle, (ROOT / name).read_text(), name)
        text = (ROOT / 'probes/xnuboot/evidence.c').read_text()
        self.assertIn('#define WORK_RANGE_END(ctx) ((ctx)->work_end + EVR_RING_BYTES)\n#else\n#define WORK_RANGE_END(ctx) ctx->work_end', text)

    def test_the_timer_hooks_sit_on_existing_lines_so_no_cited_line_moves(self):
        """The authorisation texts cite probes/xnuboot/async.c and clock_timer.c by line (tools/sp11_stick_bundle_panel_*.py): the hooks add no line to them."""
        async_lines = (ROOT / 'probes/xnuboot/async.c').read_text().splitlines()
        timer_lines = (ROOT / 'probes/xnuboot/clock_timer.c').read_text().splitlines()
        self.assertEqual((len(async_lines), len(timer_lines)), (203, 293))
        self.assertEqual(async_lines[95], '                vcpu_of(c)->timer_irq_pc = elr; EVIDENCE_TICK(c, elr, frame, physical, esr, el1)')
        self.assertEqual(timer_lines[210], '    /* CPU0 polls q1n1 for a host stop no less often than asked. */')
        self.assertEqual(timer_lines[211], '    const struct early_stop_params *stop = &c->params->early_stop; EVIDENCE_CAP(c, physical, delay)')
        self.assertEqual(timer_lines[192], '    uint64_t budget = (int64_t)(end - physical) > 0 ? end - physical : 0;')      # the lines tools/test-sp11-stick-monitor-record.py reads are untouched
        self.assertEqual(timer_lines[218], '    uint64_t next = physical + delay;')
        text = (ROOT / 'probes/xnuboot/evidence.c').read_text()
        self.assertIn('#else\n#define EVIDENCE_TICK(c, elr, frame, physical, esr_el1, elr_el1)\n#define EVIDENCE_CAP(c, physical, delay)\n#endif', text)

    def test_setup_takes_the_ring_before_any_arena_page_and_after_the_txm_carve(self):
        text = (ROOT / 'probes/xnuboot/setup.c').read_text()
        ring, carve, arena = text.index('evidence_setup(c)'), text.index('c->work_end=n->work;'), text.index('c->next_table + S2_RETRY_PAGES')
        self.assertTrue(carve < ring < arena)
        self.assertIn('if (evidence_setup(c)) return 1;', text)


@unittest.skipUnless(clang(), 'no clang')
class MonitorBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(TOOLS))
        import monitor_build_offline as offline
        cls.offline = offline
        cls.uefi, why = offline.locate_q1n1(ROOT)
        assert cls.uefi, why
        nv2 = T.load('nv2_record', TOOLS / 'nv2_record.py')
        cls.profile = T.load('sp11_m1_profile', TOOLS / 'sp11_m1_profile.py')
        cls.scratch = SCRATCH / 'monitor'
        shutil.rmtree(cls.scratch, ignore_errors=True)
        cls.scratch.mkdir(parents=True)
        record = nv2.Record(soc=nv2.SOC['x1e80100'], midr_el1=0xFEED4B01, revidr_el1=0, id_aa64mmfr2_el1=0x02001234, id_aa64mmfr4_el1=0,
                            vncr_redirect=nv2.RESULT['pass'], negative_control_trapped=nv2.RESULT['pass'], evidence=nv2.EVIDENCE['OBSERVED'],
                            tool='evr-test-only', build_id=0x4B02)
        text = nv2.emit_header(nv2.pack(record))
        T.write(cls.scratch / 'test-record.h', text.encode() if isinstance(text, str) else text)
        cls.header = str(cls.scratch / 'test-record.h')
        cls.flags = {}
        for name, extra in (('stop', ['--cpu-start', 'stop']), ('ack', ['--cpu-start', 'ack']), ('ring', ['--cpu-start', 'ack', '--evidence-ring'])):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cls.profile.main(['flags', '--nv2-record-header', cls.header, *extra])
            assert code == 0, err.getvalue()
            cls.flags[name] = json.loads(out.getvalue())['flags']

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.scratch, ignore_errors=True)

    def run_clang(self, flags, source, mode=('-fsyntax-only',), name='probe', root=ROOT):
        path = self.scratch / f'{name}.c'
        path.write_text(source)
        return subprocess.run([self.offline.LLVM / 'clang', *flags, f'-I{root / "shadow"}', f'-I{self.uefi}', *mode, str(path)], capture_output=True, text=True)

    def tu(self):
        return f'#include "{ROOT / "probes/xnuboot.c"}"\n#include <stddef.h>\n'

    def test_the_profile_adds_the_define_only_on_request_and_only_with_the_acknowledge(self):
        self.assertEqual(self.flags['ring'], [*self.flags['ack'][:-1], '-DSNAP_EVIDENCE_RING=1', self.flags['ack'][-1]])
        self.assertFalse([flag for flag in [*self.flags['stop'], *self.flags['ack']] if 'EVIDENCE' in flag])
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = self.profile.main(['flags', '--nv2-record-header', self.header, '--evidence-ring'])
        self.assertEqual(code, 2)
        self.assertIn('--evidence-ring needs --cpu-start ack', err.getvalue())

    def test_the_gate_off_has_none_of_it(self):
        names = ('OUT_EVIDENCE', 'EVR_MAGIC', 'EVR_RING_BYTES', 'EVR_ENTRIES')
        source = self.tu() + ''.join(f'#ifdef {n}\n#error "{n} is defined with the gate off"\n#endif\n' for n in names) + '#if SNAP_EVIDENCE_RING != 0\n#error "not off by default"\n#endif\n'
        for choice in ('stop', 'ack'):
            done = self.run_clang(self.flags[choice], source)
            self.assertEqual(done.returncode, 0, done.stderr[-1500:])

    def value(self, flags, expression, name='value'):
        done = self.run_clang(flags, self.tu() + f'_Static_assert(({expression}) == -1, "PROBE");\n', name=name)
        found = re.search(r"expression evaluates to '(-?\d+) == -1'", done.stderr)
        self.assertTrue(found, done.stderr[-800:])
        return int(found.group(1))

    def test_the_gate_on_has_the_window_block_after_the_acknowledges_and_the_default_context(self):
        asserts = '\n'.join(['_Static_assert(SNAP_EVIDENCE_RING == 1, "gate");', '_Static_assert(OUT_EVIDENCE == OUT_CPU_START_ACK + CPU_START_ACK_REPORT_WORDS, "after the acknowledge");',
                             '_Static_assert(OUT_EVIDENCE == 8024 && 16 + 8 * OUT_EVIDENCE == 0xFAD0, "window word and byte offset");',
                             '_Static_assert(OUT_EVIDENCE + EVR_SUMMARY_WORDS <= (0x10000 - 16) / 8, "fits");', '_Static_assert(EVR_RING_BYTES == 0x10000, "ring size");'])
        done = self.run_clang(self.flags['ring'], self.tu() + asserts + '\n')
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        wrong = self.run_clang(self.flags['ring'], self.tu() + '_Static_assert(OUT_EVIDENCE == 8025, "wrong");\n', name='wrong')
        self.assertNotEqual(wrong.returncode, 0, 'the check of the window offset can fail')
        ack, ring = (self.value(self.flags[choice], 'sizeof(struct context)', choice) for choice in ('ack', 'ring'))
        self.assertEqual(ack, ring, 'the ring is carved from the work area, not a member of the context')

    def test_with_the_gate_off_the_translation_unit_preprocesses_to_the_commits(self):
        """Like tools/test-cpu-start-ack.py: with the gate off (the acknowledging profile) the text the compiler sees is the checked-out commit's, so no byte of the monitor can differ;
        the lasting pins are the byte pins of the record suites and tools/monitor_baseline.py. A hunk that lost its gate is told apart."""
        head = self.scratch / 'head'
        head.mkdir()
        archive = subprocess.run(['git', '-C', str(ROOT), 'archive', 'HEAD', 'probes', 'compat', 'shadow'], capture_output=True)
        if archive.returncode:
            self.skipTest('git cannot archive HEAD')
        subprocess.run(['tar', '-x', '-C', str(head)], input=archive.stdout, check=True)
        source = lambda root: f'#include "{root / "probes/xnuboot.c"}"\n'
        mine = self.run_clang(self.flags['ack'], source(ROOT), ['-E', '-P'], name='mine')
        theirs = self.run_clang(self.flags['ack'], source(head), ['-E', '-P'], name='theirs', root=head)
        self.assertEqual((mine.returncode, theirs.returncode), (0, 0), mine.stderr[-500:] + theirs.stderr[-500:])
        self.assertGreater(len(mine.stdout), 200_000)
        if 'evidence_' in (head / 'probes/xnuboot.c').read_text() or (head / 'probes/xnuboot/evidence.c').exists():
            self.skipTest('the checked-out commit already holds the feature: the comparison is with itself')
        self.assertEqual(mine.stdout, theirs.stdout)

    def test_a_build_the_gate_does_not_fit_is_an_error(self):
        ring = self.flags['ring']
        without_ack = [f for f in ring if f != '-DSNAP_SP11_CPU_START_ACK=1']
        without_sp11 = [f for f in ring if f not in ('-DSNAP_PLATFORM_SP11=1', '-DSNAP_SP11_CPU_START_ACK=1')]
        for flags, what in ((without_ack, 'no acknowledge'), (without_sp11, 'no SNAP_PLATFORM_SP11'), ([*ring[:-1], '-DSNAP_FAST_TIMER_IRQ_CPU0=1', ring[-1]], 'the lock-free vCPU 0 tick')):
            with self.subTest(what):
                done = self.run_clang(flags, self.tu(), name='bad')
                self.assertNotEqual(done.returncode, 0, what)
                self.assertIn('error', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
