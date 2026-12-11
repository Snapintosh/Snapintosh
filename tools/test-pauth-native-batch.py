#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Instruction-model regression for the 1..64 record native PAuth batch helper."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'probes')]

from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
import unicorn.arm64_const as reg

BASE = 0x1000000
STACK = BASE + 0x18000
RETURN = BASE + 0x1F000
REQUEST = BASE + 0x10000
RESULT = BASE + 0x10100
ENTRIES = BASE + 0x10200
OUTPUT = BASE + 0x11000
KEYS = ('apia', 'apib', 'apda', 'apdb')
CFG = dict(
    currentel=8,
    id_aa64isar1_el1=0x110111100311002,
    id_aa64isar2_el1=0x11005112,
    sctlr_el2=0x10003000100D,
    tcr_el2=0x80843514,
    hcr_el2=0x88000010,
    daif=0x80,
)
for n, key in enumerate(KEYS):
    CFG[key + 'keylo_el1'] = 0x11110000 + n
    CFG[key + 'keyhi_el1'] = 0x22220000 + n


def build() -> bytes:
    out = ROOT / 'build' / 'pauth-native-batch-test'
    out.mkdir(parents=True, exist_ok=True)
    obj, blob = out / 'probe.o', out / 'probe.bin'
    clang = Path('/opt/homebrew/opt/llvm/bin/clang')
    objcopy = Path('/opt/homebrew/opt/llvm/bin/llvm-objcopy')
    subprocess.run([str(clang), '--target=aarch64-unknown-none-elf', '-ffreestanding', '-fno-pic',
                    '-mgeneral-regs-only', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-c', str(ROOT / 'compat/pauth-native-batch.S'), '-o', str(obj)], check=True)
    subprocess.run([str(objcopy), '-O', 'binary', str(obj), str(blob)], check=True)
    return blob.read_bytes()


def run_case(blob: bytes, entries: list[tuple[int, int, int]], *, tbi=0, tbid=0,
             corrupt_restore: str | None = None, override=None, rejected=False) -> None:
    import struct

    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.mem_map(BASE, 0x20000)
    uc.mem_write(BASE, blob)
    uc.mem_write(ENTRIES, b''.join(struct.pack('<QQI4x', *entry) for entry in entries))
    ia_lo, ia_hi = CFG['apiakeylo_el1'], CFG['apiakeyhi_el1']
    da_lo, da_hi = CFG['apdakeylo_el1'], CFG['apdakeyhi_el1']
    guest = dict(ia_lo=ia_lo ^ 0x1111, ia_hi=ia_hi ^ 0x2222,
                 da_lo=da_lo ^ 0x3333, da_hi=da_hi ^ 0x4444)
    uc.mem_write(REQUEST, struct.pack('<3Q4Q2Q', ENTRIES, len(entries), OUTPUT,
                                      guest['ia_lo'], guest['ia_hi'], guest['da_lo'], guest['da_hi'],
                                      tbi, tbid))
    initial = dict(CFG, **(override or {}))
    system = initial.copy()
    code = {ins.address: ins for ins in Cs(CS_ARCH_ARM64, CS_MODE_ARM).disasm(blob, BASE)}
    events: list[str] = []
    writes: list[str] = []
    reads: dict[str, int] = {}
    signed: dict[int, int] = {}
    active_index = -1

    def get(name):
        return uc.reg_read(getattr(reg, 'UC_ARM64_REG_' + name.upper()))

    def put(name, value):
        uc.reg_write(getattr(reg, 'UC_ARM64_REG_' + name.upper()), value)

    def pac_value(pointer, modifier, selector):
        key = KEYS[selector]
        field = 0xFF << 47
        if not (tbi and (selector >= 2 or not tbid)):
            field |= 0xFF << 56
        bits = pointer & ~field
        h = bits
        h ^= guest['ia_lo' if selector == 0 else 'da_lo']
        h ^= (guest['ia_hi' if selector == 0 else 'da_hi'] << 1)
        h ^= selector * 0x51
        h ^= tbi << 7
        h ^= tbid << 9
        h ^= h >> 29
        h *= 0xBF58476D1CE4E5B9
        h &= (1 << 64) - 1
        h ^= h >> 32
        return bits | (h & field)

    def hook(_u, address, size, _user):
        nonlocal active_index
        insn = code[address]
        op, operands = insn.mnemonic, insn.op_str.split(', ')
        if op == 'mrs':
            dst, src = operands
            value = system[src]
            if src == corrupt_restore and reads.get(src, 0):
                value ^= 1
            reads[src] = reads.get(src, 0) + 1
            put(dst, value)
        elif op == 'msr':
            dst, src = operands
            if dst == 'daifset':
                system['daif'] |= int(src[1:], 0) << 6
            else:
                system[dst] = get(src)
                writes.append(dst)
            events.append(op + ':' + dst)
        elif op == 'tlbi':
            assert insn.op_str == 'alle2'
            events.append('tlbi')
        elif op in ('isb', 'dsb'):
            events.append(op)
        elif op.startswith(('pac', 'aut')):
            selector = {'ia': 0, 'ib': 1, 'da': 2, 'db': 3}[op[3:]]
            assert selector in (0, 2)
            dst, src = operands
            index = active_index if op.startswith('aut') else len(
                [event for event in events if event in ('pacia', 'pacda')])
            entry = entries[index]
            assert selector == entry[2]
            assert get(src) == entry[1]
            if op.startswith('pac'):
                active_index = index
                assert get(dst) == entry[0]
                value = pac_value(entry[0], entry[1], selector)
                signed[index] = value
                put(dst, value)
            else:
                assert get(dst) == signed[index]
                put(dst, entry[0])
            events.append(op)
        else:
            return
        put('pc', address + size)

    uc.hook_add(UC_HOOK_CODE, hook)
    saved = {n: 0x31415000 + n for n in range(19, 29)}
    for n, value in saved.items():
        put('x' + str(n), value)
    put('sp', STACK)
    put('x30', RETURN)
    put('x0', REQUEST)
    put('x1', RESULT)
    try:
        uc.emu_start(BASE, RETURN, count=20000)
    except Exception:
        pc = get('pc')
        instruction = code.get(pc)
        raise AssertionError(f'exception at {pc:#x} x19={get("x19"):#x} x2={get("x2"):#x}: '
                             f'{instruction.mnemonic} {instruction.op_str}'
                             if instruction else f'exception at unmapped PC {pc:#x}')
    assert get('pc') == RETURN and get('sp') == STACK and get('x30') == RETURN
    assert all(get('x' + str(n)) == value for n, value in saved.items())
    restored, signed_count = struct.unpack('<2Q', bytes(uc.mem_read(RESULT, 16)))
    assert system == initial
    if rejected:
        assert get('x0') == 1 and restored == 0 and signed_count == 0
        assert not writes and not signed and 'tlbi' not in events
        return
    assert events.count('tlbi') == 2
    assert events[0] == 'msr:daifset' and events[-1] == 'msr:daif'
    corrupt_bit = {'tcr_el2': 1 << 4, 'sctlr_el2': 1 << 5}.get(corrupt_restore, 0)
    assert restored == 0x7F ^ corrupt_bit
    assert get('x0') == int(bool(corrupt_restore))
    assert signed_count == len(entries)
    output = struct.unpack(f'<{len(entries)}Q', bytes(uc.mem_read(OUTPUT, 8 * len(entries))))
    assert list(output) == [signed[i] for i in range(len(entries))]
    assert {name for name in writes if 'key' in name} == {
        'apiakeylo_el1', 'apiakeyhi_el1', 'apdakeylo_el1', 'apdakeyhi_el1'}


def main() -> None:
    blob = build()
    cases = 0
    for count in (1, 2, 7, 64):
        entries = [(0x100000000 + i * 16, 0x9876000000000000 + i, 2 if i & 1 else 0)
                   for i in range(count)]
        for tbi, tbid in ((0, 0), (1, 0), (1, 1)):
            run_case(blob, entries, tbi=tbi, tbid=tbid)
            cases += 1
    run_case(blob, [(0x1000, 0x1234, 0), (0x2000, 0x5678, 2)],
             corrupt_restore='tcr_el2')
    run_case(blob, [(0x1000, 0x1234, 0)], tbi=2, rejected=True)
    run_case(blob, [(0x1000, 0x1234, 0)], tbid=2, rejected=True)
    cases += 3
    print(json.dumps(dict(cases=cases, probe_bytes=len(blob),
                          probe_sha256=hashlib.sha256(blob).hexdigest(),
                          boundary='one setup/restore and two TLBI operations per mixed-key batch'),
                     indent=2))


if __name__ == '__main__':
    main()
