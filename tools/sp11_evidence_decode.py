#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Decoder of the monitor evidence ring (SNAP_EVIDENCE_RING; compat/evidence-ring.h, docs/SP11-EVIDENCE-RING.md): reads a dump of the ring's 64 KiB, checks every checksum and says
what the guest and the monitor were doing at each sample. Host only; it never writes the input and runs nothing on the unit.

    python3 tools/sp11_evidence_decode.py decode FILE [--address 0xPA] [--json] [--all | --last N]
    python3 tools/sp11_evidence_decode.py locate WORK_BASE WORK_SIZE [--txm-native] [--file SP11\\EVID1.TXT]

FILE is either the raw 65,536 bytes or the UEFI Shell's own text, `dmem <address> 0x10000 >a SP11\\EVID1.TXT` (the pinned Shell prints "Memory Address <16 hex digits> <size> Bytes"
and then lines of "  <low 32 bits of the address>: XX ... XX-XX ... XX  *<16 characters>*", the format tools/sp11_retention_check.py reads). Lines after the dump (memmap, date, time and
an `EVIDENCE-EXTRACT-END` echo line) are ignored.

What is rejected (exit status 1, a named reason, nothing judged): an empty file, UCS-2 text (`>` and not `>a`), a text block that is malformed or whose dump address disagrees with
--address, a dump shorter than the header page, a magic that is not "SNAPEVR1", a header whose checksum fails, another version, entry size or entry count, a ring address in the header
that disagrees with --address, and a dump that holds no valid entry at all with the header intact (all zero: the monitor set up the ring and never sampled, or the RAM was cleared).
What is reported and tolerated: slots that are all zero (never written), slots whose checksum fails (a torn write, or an entry of an earlier run: counted by kind), a slot whose sequence
number does not belong to it, a truncated tail (the entries that are whole are kept), gaps in the sequence, a wrapped ring and a final record.

`locate` prints the physical address of the ring from the work area's base and size (the page's `MON CALL` line names them: X1 and X2) and the Shell commands to type. Evidence:
EXPERIMENTAL; hardware NOT RUN: no dump from a unit exists, and whether DRAM keeps its contents across the unit's own restart is UNKNOWN."""
import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

MAGIC = 0x3152564550414E53          # "SNAPEVR1"
VERSION = 1
ENTRY_WORDS, ENTRY_BYTES, ENTRIES = 16, 128, 480
HEADER_BYTES = 4096
RING_BYTES = HEADER_BYTES + ENTRIES * ENTRY_BYTES        # 0x10000: compat/evidence-ring.h
TXM_NATIVE_BYTES = 0x300000
MASK = (1 << 64) - 1
KINDS = {1: 'PERIODIC', 2: 'FINAL'}
BLOCK_HEAD = re.compile(r'Memory Address ([0-9A-Fa-f]{16}) ([0-9A-Fa-f]+) Bytes')
DATA_LINE = re.compile(r'  ([0-9A-Fa-f]{1,16}): ((?:[0-9A-Fa-f]{2} ){7}[0-9A-Fa-f]{2}-(?:[0-9A-Fa-f]{2} ){7}[0-9A-Fa-f]{2})  \*(.{16})\*')
END_LINE = re.compile(r'EVIDENCE-EXTRACT-END ring=(0x[0-9A-Fa-f]+) bytes=(0x[0-9A-Fa-f]+)')


class Rejected(Exception):
    """A dump this tool will not judge; `reason` is the name, `detail` says where."""

    def __init__(self, reason, detail=''):
        super().__init__(f'{reason}: {detail}' if detail else reason)
        self.reason, self.detail = reason, detail


def fold(nonce, words):
    """compat/evidence-ring.h evr_sum: a multiplicative fold seeded by the nonce, never zero."""
    h = nonce ^ 0x9E3779B97F4A7C15
    for word in words:
        h = ((h ^ word) * 0x100000001B3) & MASK
        h ^= h >> 29
    return h or 1


def header_sum(head):
    return fold(0, head[0:7] + head[9:15])


def words_of(blob):
    return [int.from_bytes(blob[i:i + 8], 'little') for i in range(0, len(blob) - len(blob) % 8, 8)]


def from_shell_text(text):
    """The bytes of the first `dmem` block of the Shell's text, with the block's address, and whether the block was complete."""
    lines = text.replace('\r\n', '\n').split('\n')
    head = next((i for i, line in enumerate(lines) if BLOCK_HEAD.fullmatch(line)), None)
    if head is None:
        raise Rejected('NO_DMEM_BLOCK', 'no "Memory Address ... Bytes" line')
    address, size = (int(g, 16) for g in BLOCK_HEAD.fullmatch(lines[head]).groups())
    data, complete, i = bytearray(), True, head + 1
    while i < len(lines) and DATA_LINE.fullmatch(lines[i]):
        found = DATA_LINE.fullmatch(lines[i])
        want = (address + len(data)) & 0xFFFFFFFF
        if int(found.group(1), 16) not in (want, address + len(data)):
            raise Rejected('LINE_ADDRESS', f'line {i + 1} says {found.group(1)}, 0x{want:X} follows the line before')
        raw = bytes(int(t, 16) for t in re.findall(r'[0-9A-Fa-f]{2}', found.group(2)))
        if found.group(3) != ''.join(chr(b) if 0x20 <= b < 0x7F else '.' for b in raw):
            raise Rejected('ASCII_COLUMN', f'line {i + 1}: the text column is not what the bytes print as')
        data += raw
        i += 1
    if i < len(lines) and re.match(r'  [0-9A-Fa-f]+:', lines[i]):
        raise Rejected('LINE_MALFORMED', f'line {i + 1}: {lines[i][:60]!r}')
    if len(data) < size:
        complete = False
    for line in lines[i:]:
        end = END_LINE.fullmatch(line)
        if end and int(end.group(1), 16) != address:
            raise Rejected('END_LINE_ADDRESS', f'the end line names {end.group(1)}, the block is 0x{address:X}')
    return bytes(data[:size]), address, complete


def load(path):
    blob = Path(path).read_bytes()
    if not blob:
        raise Rejected('EMPTY_FILE')
    if blob[:2] in (b'\xff\xfe', b'\xfe\xff'):
        raise Rejected('UCS2_OUTPUT', 'the redirect was `>` and not `>a`: the Shell wrote UCS-2')
    if b'Memory Address' in blob[:64]:
        if b'\0' in blob or any(b > 0x7E or (b < 0x20 and b not in b'\r\n') for b in blob):
            raise Rejected('NOT_ASCII', 'a byte outside printable ASCII, CR and LF in a text dump')
        return from_shell_text(blob.decode('ascii'))
    return blob, None, True


@dataclass
class Sample:
    slot: int
    seq: int
    ticks: int
    pc: int
    spsr: int
    kind: int
    cpu: int
    elr_el1: int
    lr: int
    sp: int
    remaining: int
    traps: int
    esr_el1: int
    timer_irqs: int
    events: int
    calls: int
    mmio_reads: int
    mmio_writes: int
    uart_tx: int
    panic_calls: int
    console_len: int
    tail: list = field(default_factory=list)


@dataclass
class Report:
    header: dict
    samples: list              # valid samples, in sequence order
    empty: int
    bad_checksum: int
    wrong_slot: int
    duplicates: int
    gaps: list                 # (first missing seq, last missing seq) inside the valid range
    wrapped: bool
    truncated_bytes: int       # bytes the dump lacks of the 64 KiB
    final: object              # the final sample, or None
    notes: list
    verdict: str = ''          # WHOLE: every sample the ring should hold is there and consistent; PARTIAL: something is missing or inconsistent (NONE is a rejected dump)


def signed(value):
    return value - (1 << 64) if value >> 63 else value


def tail_text(word):
    if not word:
        return '-'
    return f'm{word >> 57 & 0x7F}.{"W" if word >> 56 & 1 else "R"}{1 << (word >> 54 & 3)} +0x{word >> 32 & 0x3FFFFF:X}=0x{word & 0xFFFFFFFF:X}'


def decode_sample(slot, w):
    state, irq, ec, mm, ut = w[3], w[9], w[10], w[11], w[12]
    return Sample(slot, w[0], w[1], w[2], state & 0xFFFFFFFF, state >> 32 & 0xFF, state >> 40 & 0xFF, w[4], w[5], w[6], signed(w[7]), w[8], irq >> 32, irq & 0xFFFFFFFF,
                  ec >> 32, ec & 0xFFFFFFFF, mm >> 32, mm & 0xFFFFFFFF, ut >> 32, ut >> 16 & 0xFFFF, ut & 0xFFFF, [w[13], w[14]])


def decode(blob, address=None):
    """The Report of a dump, or Rejected. `address` (the physical address the dump was taken at) is compared with the header's own."""
    if len(blob) < HEADER_BYTES:
        raise Rejected('SHORT_DUMP', f'{len(blob)} bytes, the header page alone is {HEADER_BYTES}')
    head = words_of(blob[:128])
    if head[0] != MAGIC:
        raise Rejected('BAD_MAGIC', f'0x{head[0]:016X}' + (' (all zero: never set up, or the RAM was cleared)' if not any(words_of(blob[:HEADER_BYTES])) else ''))
    if header_sum(head) != head[15]:
        raise Rejected('HEADER_CHECKSUM', 'the header page is damaged or torn')
    version, entry_bytes, entries = head[1] & 0xFFFF, head[1] >> 16 & 0xFFFF, head[1] >> 32
    if (version, entry_bytes, entries) != (VERSION, ENTRY_BYTES, ENTRIES):
        raise Rejected('LAYOUT', f'version {version}, entry {entry_bytes} bytes, {entries} entries: this tool reads {VERSION}, {ENTRY_BYTES}, {ENTRIES}')
    if address is not None and head[3] != address:
        raise Rejected('ADDRESS_MISMATCH', f'the header says 0x{head[3]:X}, the dump was taken at 0x{address:X}')
    nonce = head[2]
    notes, samples, bad, empty, wrong = [], {}, 0, 0, 0
    available = (len(blob) - HEADER_BYTES) // ENTRY_BYTES
    truncated = RING_BYTES - len(blob)
    if truncated > 0:
        notes.append(f'TRUNCATED: {len(blob)} of {RING_BYTES} bytes; {ENTRIES - available} slots are missing')
    duplicates = 0
    for slot in range(min(available, ENTRIES)):
        w = words_of(blob[HEADER_BYTES + slot * ENTRY_BYTES:HEADER_BYTES + (slot + 1) * ENTRY_BYTES])
        if not any(w):
            empty += 1
        elif fold(nonce, w[:15]) != w[15]:
            bad += 1
        elif w[0] == 0 or (w[0] - 1) % ENTRIES != slot:
            wrong += 1
        elif w[0] in samples:
            duplicates += 1
        else:
            samples[w[0]] = decode_sample(slot, w)
    if not samples:
        raise Rejected('NO_VALID_ENTRY', f'header intact, {empty} empty, {bad} bad checksum, {wrong} in the wrong slot: the monitor never sampled, or this is an earlier run\'s RAM')
    ordered = [samples[s] for s in sorted(samples)]
    gaps, prev = [], ordered[0].seq
    for s in ordered[1:]:
        if s.seq != prev + 1:
            gaps.append((prev + 1, s.seq - 1))
        prev = s.seq
    final = next((s for s in reversed(ordered) if s.kind == 2), None)
    if bad:
        notes.append(f'{bad} slot(s) fail the checksum: a torn write, or an entry of another run (nonce 0x{nonce:X})')
    if wrong:
        notes.append(f'{wrong} slot(s) hold an entry whose sequence number belongs to another slot')
    if duplicates:
        notes.append(f'{duplicates} slot(s) repeat a sequence number that another slot holds')
    if head[7] and (final is None or final.seq != head[7]):
        notes.append(f'the header names a final record (seq {head[7]}) that is not among the valid entries')
    if final is not None and final.seq != ordered[-1].seq:
        notes.append(f'entries follow the final record (seq {final.seq}): a later run or a restart after the report')
    # Sealed entries that no honest writer produces: every one is a sign of another run with the same nonce, a mixed dump or a writer fault.
    finals = [s.seq for s in ordered if s.kind == 2]
    if len(finals) > 1:
        notes.append(f'{len(finals)} final records (seq {", ".join(map(str, finals))}): the writer stores one, at the stop')
    odd = [s.seq for s in ordered if s.kind not in KINDS or s.cpu != 0]
    if odd:
        notes.append(f'{len(odd)} entr(ies) with a kind other than 1 or 2 or a vCPU other than 0 (first: seq {odd[0]}): the monitor samples vCPU 0 only')
    early = [s.seq for s in ordered if s.ticks < head[4]]
    if early:
        notes.append(f'{len(early)} entr(ies) stamped before the ring was set up (first: seq {early[0]}): an earlier run with the same nonce, or a mixed dump')
    backwards = [b.seq for a, b in zip(ordered, ordered[1:]) if b.ticks < a.ticks]
    if backwards:
        notes.append(f'{len(backwards)} entr(ies) whose counter is earlier than the one before it (first: seq {backwards[0]}): a mixed dump or a writer fault')
    verdict = 'WHOLE' if not (bad or wrong or duplicates or gaps or truncated > 0 or odd or early or backwards or len(finals) > 1 or
                              (final is not None and final.seq != ordered[-1].seq)) else 'PARTIAL'
    hdr = dict(version=version, nonce=nonce, self_pa=head[3], setup_ticks=head[4], hz=head[5], interval_ticks=head[6], final_seq=head[7], final_ticks=head[8], flags=head[9])
    return Report(hdr, ordered, empty, bad, wrong, duplicates, gaps, ordered[-1].seq > ENTRIES, max(truncated, 0), final, notes, verdict)


def seconds(report, ticks):
    return (ticks - report.header['setup_ticks']) / report.header['hz'] if report.header['hz'] else float('nan')


def sample_line(report, s):
    hz = report.header['hz'] or 1
    return (f'#{s.seq:<6} t=+{seconds(report, s.ticks):9.3f}s {KINDS.get(s.kind, "KIND%d" % s.kind):8} cpu{s.cpu} pc=0x{s.pc:016X} lr=0x{s.lr:016X} sp=0x{s.sp:016X} spsr=0x{s.spsr:08X} '
            f'elr_el1=0x{s.elr_el1:016X} esr_el1=0x{s.esr_el1:08X} stop_in={s.remaining / hz:+.3f}s traps={s.traps} irq={s.timer_irqs} events={s.events} calls={s.calls} '
            f'mmio={s.mmio_reads}/{s.mmio_writes} uart={s.uart_tx} panic={s.panic_calls} con={s.console_len} tail={tail_text(s.tail[0])} {tail_text(s.tail[1])}')


def format_report(report, last=20, name=''):
    h, out = report.header, []
    out.append(f'EVIDENCE RING {name}: version {h["version"]}, ring at 0x{h["self_pa"]:X}, nonce 0x{h["nonce"]:016X}, counter {h["hz"]} Hz, interval {h["interval_ticks"] / h["hz"] * 1000:.0f} ms')
    first, newest = report.samples[0], report.samples[-1]
    out.append(f'  {len(report.samples)} valid samples, seq {first.seq} to {newest.seq}, t=+{seconds(report, first.ticks):.3f}s to +{seconds(report, newest.ticks):.3f}s of the monitor\'s run; '
               f'{"WRAPPED (older samples were overwritten)" if report.wrapped else "not wrapped"}')
    out.append(f'  slots: {report.empty} empty, {report.bad_checksum} bad checksum, {report.wrong_slot} wrong slot, {report.duplicates} duplicate; gaps: ' +
               (', '.join(f'{a}-{b}' for a, b in report.gaps) if report.gaps else 'none'))
    out.append('  FINAL RECORD: ' + (f'seq {report.final.seq} at t=+{seconds(report, report.final.ticks):.3f}s: the monitor stopped and reported' if report.final else
                                     'none: the run did not reach the monitor\'s report (the monitor stopped without one, or the unit restarted first)'))
    out.append(f'  VERDICT: {report.verdict}' + (' (no final record: the run did not reach the monitor\'s report)' if report.verdict == 'WHOLE' and not report.final else ''))
    out.extend(f'  NOTE {n}' for n in report.notes)
    shown = report.samples if last is None else report.samples[-last:]
    out.append(f'  last {len(shown)} samples:' if last is not None else '  all samples:')
    out.extend('  ' + sample_line(report, s) for s in shown)
    return '\n'.join(out)


def as_json(report):
    return json.dumps(dict(header=report.header, samples=[s.__dict__ for s in report.samples], empty=report.empty, bad_checksum=report.bad_checksum, wrong_slot=report.wrong_slot,
                           duplicates=report.duplicates, gaps=report.gaps, wrapped=report.wrapped, truncated_bytes=report.truncated_bytes, final_seq=report.final.seq if report.final else 0,
                           notes=report.notes, verdict=report.verdict), indent=1)


def locate(base, size, txm_native=False):
    """The ring's physical address: the last RING_BYTES of the work area, below the TXM-native scratch when that is configured."""
    address = base + size - (TXM_NATIVE_BYTES if txm_native else 0) - RING_BYTES
    return address


def shell_lines(address, name):
    return [f'dmem 0x{address:X} 0x{RING_BYTES:X} >a {name}', f'memmap >>a {name}', f'date >>a {name}', f'time >>a {name}',
            f'echo "EVIDENCE-EXTRACT-END ring=0x{address:X} bytes=0x{RING_BYTES:X}" >>a {name}']


def number(text):
    return int(text, 0)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = ap.add_subparsers(dest='command', required=True)
    d = commands.add_parser('decode')
    d.add_argument('file')
    d.add_argument('--address', type=number, default=None, help='the physical address the dump was taken at (the dmem address)')
    d.add_argument('--json', action='store_true')
    group = d.add_mutually_exclusive_group()
    group.add_argument('--all', action='store_true')
    group.add_argument('--last', type=int, default=20)
    loc = commands.add_parser('locate')
    loc.add_argument('work_base', type=number)
    loc.add_argument('work_size', type=number)
    loc.add_argument('--txm-native', action='store_true')
    loc.add_argument('--file', default='SP11\\EVID1.TXT')
    args = ap.parse_args(argv)
    if args.command == 'locate':
        address = locate(args.work_base, args.work_size, args.txm_native)
        print(f'ring physical address 0x{address:X} ({RING_BYTES} bytes); type at the Shell prompt, after the boot that is to be read and before any run:')
        print('\n'.join('  ' + line for line in shell_lines(address, args.file)))
        return 0
    try:
        blob, taken_at, complete = load(args.file)
        report = decode(blob, args.address if args.address is not None else taken_at)
    except Rejected as rejection:
        print(f'REJECTED {rejection.reason}: {rejection.detail}', file=sys.stderr)
        return 1
    if not complete:
        report.notes.append('the Shell text ends before the block does: the entries that are whole are kept')
    print(as_json(report) if args.json else format_report(report, None if args.all else args.last, Path(args.file).name))
    return 0


if __name__ == '__main__':
    sys.exit(main())
