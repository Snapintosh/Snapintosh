#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Parser and decoder of the page of the payload `linksnap1` (step L0 of the live-link study: a read-only survey of the two USB controllers' identity and state and of the apps SMMU words around
their streams). It turns the film transcription of the page into the words that read, refuses a page that does not add up, and decodes the words into fields of the pinned public sources.

    python3 tools/sp11_linksnap1_parse.py film.txt                       # the transcription (lines that are not the payload's are ignored); prints the words and the decode
    python3 tools/sp11_linksnap1_parse.py film.txt --json out.json       # and writes {"words": ..., "decode": ...}
    python3 tools/sp11_linksnap1_parse.py film.txt --partial             # a page that stops without its end line after a hang or an SError: the lines it has

The page is strict. Every line of it is expected in its place with its keys in their order (the page has the same 33 lines whatever the unit answers, but for an abort and an all-ones word),
every number is in the payload's own form (a digit below 10, `0X` and the fewest upper-case hex digits above), every data line carries the check `K=` of its words (CRC-16/CCITT-FALSE of five
bytes a word: the state, then the value least significant byte first), and each word is in the state the words before it demand: `GATED` exactly when the controller's power and bus clocks, the
capability word, the port count or the SMMU's geometry do not allow the read, `SKIP` only after an all-ones word or an abort in its window, and a word read otherwise. The end line's counters
are the page's own. A missing, extra, duplicated or reordered line, a wrong key, a bad check, a page without its end line (but with `--partial`) and a page printed twice are errors (PageError),
never a partial answer: a transcription that does not add up is read again from the film.

The decode names only fields the pinned sources name (Linux 7475ea8b58616b33c04afb976cf0fbaad9dd63fb: core.h, xhci-caps.h, xhci-port.h, arm-smmu.h; the references are on each field) and says
INFERRED for anything else; it never says what a word means for a later stage, and a word that is not on the page is absent, not guessed. Evidence: EXPERIMENTAL; hardware NOT RUN."""
import argparse
import binascii
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

PREFIX = 'PAYLOAD LINKSNAP1 '
HEADER = 'READ ONLY EL=2 STAGE=L0 CAP=100/34'
LEGEND = 'KEY=VALUE FAULT:6=ABORT SKIP=NOT READ GATED=NOT SAFE TO READ K=LINE CRC16'
FULL = 0xFFFFFFFF
LAYOUT = (
    ('GATE', (('GDSA', 'MSTA', 'CFGA', 'AGGA'), ('GDSB', 'MSTB', 'CFGB', 'AGGB'))),
    ('XHC', (('CAPA', 'HS1A', 'HS2A', 'HS3A'), ('HC1A', 'DBOA', 'RTOA', 'HC2A'), ('CAPB', 'HS1B', 'HS2B', 'HS3B'), ('HC1B', 'DBOB', 'RTOB', 'HC2B'),
             ('CMDA', 'STSA', 'DCBA', 'PR1A'), ('PR2A', 'CMDB', 'STSB', 'DCBB'), ('PR1B', 'PR2B'))),
    ('DWC', (('IDA', 'GCA', 'GSA', 'BE0A'), ('IDB', 'GCB', 'GSB', 'BE0B'), ('GUA', 'HW0A', 'HW1A', 'HW2A'), ('HW3A', 'HW4A', 'HW5A', 'HW6A'),
             ('HW7A', 'GUB', 'HW0B', 'HW1B'), ('HW2B', 'HW3B', 'HW4B', 'HW5B'), ('HW6B', 'HW7B', 'HW8A', 'HW8B'))),
    ('SMMU', (('SCR0', 'SACR', 'ID0', 'ID1'), ('ID2', 'ID7', 'GFSR', 'GFY0'), ('GFY1', 'GFY2', 'SM2', 'SM3'), ('SM4', 'SM5', 'SC2', 'SC3'), ('SC4', 'SC5', 'CB0', 'CB1'),
              ('CB2', 'CB3', 'CB4', 'CB5'), ('CB6', 'CB7', 'CA3', 'SCTL'), ('TCR', 'TCR2', 'TT0L', 'TT0H'), ('MAI0', 'MAI1', 'FSR', 'FALO'), ('FAHI', 'FSY0'))),
)
BLOCKS = tuple(block for block, _ in LAYOUT)
KEYS = tuple(key for _, lines in LAYOUT for line in lines for key in line)
BLOCK_OF = {key: block for block, lines in LAYOUT for line in lines for key in line}
STATE_CODE = {'OK': 1, 'FAULT': 2, 'SKIP': 3, 'GATED': 5}
# The window of a key: the clock controller, usb_1_ss0 (the A rows), usb_1_ss1 (the B rows) or the apps SMMU. A window that aborted once is not read again.
WINDOW = {key: ('GCC' if BLOCK_OF[key] == 'GATE' else 'SMMU' if BLOCK_OF[key] == 'SMMU' else 'U1' if key.endswith('B') else 'U0') for key in KEYS}
# Rows whose all-ones word can be a real value: it does not end the page.
ANY = frozenset({'DCBA', 'DCBB', 'BE0A', 'BE0B', 'GUA', 'GUB', 'GFY0', 'GFY1', 'GFY2', 'SM2', 'SM3', 'SM4', 'SM5', 'SC2', 'SC3', 'SC4', 'SC5', 'CB0', 'CB1', 'CB2', 'CB3', 'CB4', 'CB5',
                 'CB6', 'CB7', 'CA3', 'SCTL', 'TCR', 'TCR2', 'TT0L', 'TT0H', 'MAI0', 'MAI1', 'FSR', 'FALO', 'FAHI', 'FSY0'})
# Where each word is (window name, offset), as the payload's table has them; the test compares this list with payloads/linksnap1-regs.h of the fork when it can.
ADDRESS = {
    **{f'{n}{c}': ('GCC', off) for c, base in (('A', 0x39000), ('B', 0xA1000)) for n, off in (('GDS', base + 0x4), ('MST', base + 0x18), ('CFG', base + 0x8C), ('AGG', base + 0x90))},
    **{f'{n}{c}': (f'U{k}', off) for k, c in enumerate('AB') for n, off in (('CAP', 0x0), ('HS1', 0x4), ('HS2', 0x8), ('HS3', 0xC), ('HC1', 0x10), ('DBO', 0x14), ('RTO', 0x18), ('HC2', 0x1C),
                                                                          ('CMD', 0x20), ('STS', 0x24), ('DCB', 0x50), ('PR1', 0x420), ('PR2', 0x430), ('ID', 0xC120), ('GC', 0xC110),
                                                                          ('GS', 0xC118), ('BE0', 0xC130), ('GU', 0xC128), ('HW8', 0xC600))},
    **{f'HW{i}{c}': (f'U{k}', 0xC140 + 4 * i) for k, c in enumerate('AB') for i in range(8)},
    'SCR0': ('SMMU', 0x0), 'SACR': ('SMMU', 0x10), 'ID0': ('SMMU', 0x20), 'ID1': ('SMMU', 0x24), 'ID2': ('SMMU', 0x28), 'ID7': ('SMMU', 0x3C), 'GFSR': ('SMMU', 0x48),
    'GFY0': ('SMMU', 0x50), 'GFY1': ('SMMU', 0x54), 'GFY2': ('SMMU', 0x58),
    **{f'SM{i}': ('SMMU', 0x800 + 4 * i) for i in range(2, 6)}, **{f'SC{i}': ('SMMU', 0xC00 + 4 * i) for i in range(2, 6)}, **{f'CB{i}': ('SMMU', 0x1000 + 4 * i) for i in range(8)},
    'CA3': ('SMMU', 0x1800 + 12), 'SCTL': ('SMMU', 0x83000), 'TCR': ('SMMU', 0x83030), 'TCR2': ('SMMU', 0x83010), 'TT0L': ('SMMU', 0x83020), 'TT0H': ('SMMU', 0x83024),
    'MAI0': ('SMMU', 0x83038), 'MAI1': ('SMMU', 0x8303C), 'FSR': ('SMMU', 0x83058), 'FALO': ('SMMU', 0x83060), 'FAHI': ('SMMU', 0x83064), 'FSY0': ('SMMU', 0x83068),
}
WINDOW_BASE = {'GCC': 0x00100000, 'U0': 0x0A600000, 'U1': 0x0A800000, 'SMMU': 0x15000000}
TOKEN = re.compile(r'([A-Z][A-Z0-9]*)=(FAULT:(?:0|[1-9][0-9]*)|SKIP|GATED|BUDGET|NA|0X[0-9A-F]+|[0-9]+)')


class PageError(ValueError):
    """The transcription is not a page of the payload."""


class _PageEnds(Exception):
    """parse_page(partial=True) only: the transcription ends at a line boundary, before the end line."""


@dataclass(frozen=True)
class Word:
    state: str                  # 'OK' (a word that read), 'FAULT' (an abort; `value` is its code), 'SKIP' (not read after an abort or an all-ones word) or 'GATED' (not safe to read)
    value: int


@dataclass
class Page:
    words: dict                 # key -> Word, for every word the page shows
    stop: str                   # the key of the first all-ones word that ends the page, or None
    end: dict                   # the end line's fields, or None for a partial page
    lines: int                  # the lines of the page, the end line included
    complete: bool = True       # False for a partial page: it ends at a line boundary without its end line, and no counter was checked


def number(text):
    """The payload's number form: one digit below 10, `0X` and the fewest upper-case hex digits from 10 up."""
    if re.fullmatch(r'[0-9]', text):
        return int(text)
    found = re.fullmatch(r'0X([1-9A-F][0-9A-F]{0,7})', text)
    if not found or int(found.group(1), 16) < 10:
        raise PageError(f'{text!r} is not a number in the form the page prints (a digit below 10, else 0X and the fewest upper-case hex digits of at most 32 bits)')
    return int(found.group(1), 16)


def line_check(words):
    """CRC-16/CCITT-FALSE of five bytes a word: its state (1 read, 2 abort, 3 skip, 5 gated), then its value least significant byte first (zero for a word not read)."""
    data = b''.join(bytes([STATE_CODE[word.state]]) + word.value.to_bytes(4, 'little') for word in words)
    return binascii.crc_hqx(data, 0xFFFF)


# ---- The gates: the words that must read, and what they must say, before another word may -------------------------------------------------------------------------------------
def _ok(words, key):
    word = words.get(key)
    return word is not None and word.state == 'OK' and word.value != FULL


def controller_open(words, c):
    """Controller `c` (A usb_1_ss0, B usb_1_ss1) may be read: its GDSC says powered (PWR_ON, bit 31) and its master, cfg-noc and aggre branch clocks run (CLK_OFF, bit 31, clear, or the NoC FSM
    status, bits 30:28, equal to 2). A word that did not read, or read all ones, keeps it closed."""
    if not _ok(words, f'GDS{c}') or not words[f'GDS{c}'].value >> 31:
        return False
    for name in ('MST', 'CFG', 'AGG'):
        if not _ok(words, f'{name}{c}'):
            return False
        value = words[f'{name}{c}'].value
        if value >> 31 and (value >> 28) & 7 != 2:
            return False
    return True


def operational_open(words, c):
    return controller_open(words, c) and _ok(words, f'CAP{c}') and words[f'CAP{c}'].value & 0xFF == 0x20


def port_open(words, c, port):
    return operational_open(words, c) and _ok(words, f'HS1{c}') and words[f'HS1{c}'].value >> 24 >= port


def smr_open(words, index):
    return _ok(words, 'ID0') and words['ID0'].value & 0xFF > index


def bank_open(words, bank):
    """The context banks are at 0x80000 + n * 0x1000: ID1 says 4 KiB pages (bit 31 clear) and NUMPAGENDXB 6 (bits 30:28), and NUMCB (bits 7:0) is above the bank."""
    if not _ok(words, 'ID1'):
        return False
    value = words['ID1'].value
    return not value >> 31 and (value >> 28) & 7 == 6 and value & 0xFF > bank


def gate_open(words, key):
    """Whether the words before `key` allow its read."""
    c = key[-1] if key[-1] in 'AB' and BLOCK_OF[key] != 'GATE' else None
    if BLOCK_OF[key] in ('XHC', 'DWC') and c:
        if key[:3] in ('CMD', 'STS', 'DCB'):
            return operational_open(words, c)
        if key[:2] == 'PR':
            return port_open(words, c, int(key[2]))
        return controller_open(words, c)
    if key[:2] in ('SM', 'SC') and key[2:].isdigit():
        return smr_open(words, int(key[2:]))
    if key[:2] == 'CB' and key[2:].isdigit():
        return bank_open(words, int(key[2:]))
    if key in ('CA3', 'SCTL', 'TCR', 'TCR2', 'TT0L', 'TT0H', 'MAI0', 'MAI1', 'FSR', 'FALO', 'FAHI', 'FSY0'):
        return bank_open(words, 3)
    return True


def parse_word(key, text):
    found = TOKEN.fullmatch(text)
    if not found or found.group(1) != key:
        raise PageError(f'{text!r} is not the word {key}')
    value = found.group(2)
    if value in ('BUDGET', 'NA'):
        raise PageError(f'{key}={value} is not on a page of the shipped payload (100 loads, 34 lines, a table without a defect)')
    if value in ('SKIP', 'GATED'):
        return Word(value, 0)
    if value.startswith('FAULT:'):
        code = int(value[6:])
        if code > FULL:
            raise PageError(f'{key}: the abort code is out of range')
        return Word('FAULT', code)
    return Word('OK', number(value))


def parse_line(block, keys, text):
    found = re.fullmatch(rf'{block} (\S+(?: \S+)*) K=([0-9A-F]{{4}})', text)
    if not found:
        raise PageError(f'{text!r} is not a data line of the block {block} (the head, its words and K= with four upper-case hex digits)')
    tokens = found.group(1).split(' ')
    if len(tokens) != len(keys):
        raise PageError(f'{text!r} has {len(tokens)} words, the line has {len(keys)} ({", ".join(keys)})')
    words = [parse_word(key, token) for key, token in zip(keys, tokens)]
    if line_check(words) != int(found.group(2), 16):
        raise PageError(f'{text!r}: K={found.group(2)} is not the check of its words ({line_check(words):04X})')
    return words


def page_lines(text):
    """The lines of the page (without the prefix) in a transcription; the runner's own lines and anything else are not the page. Leading and trailing blanks are the film's."""
    return [line.strip()[len(PREFIX):] for line in text.splitlines() if line.strip().startswith(PREFIX)]


def parse_page(text, partial=False):
    """The Page of a transcription, or a PageError that names what does not add up. With `partial`, a page that ends at a line boundary after its header and legend without its end line (a hang, an
    SError or a reset behind the last line on the panel) is read as far as it goes: each line it has is checked as in a whole page, no counter can be, and the Page is marked incomplete."""
    body = page_lines(text)
    if not body:
        raise PageError(f'no line starts with {PREFIX!r}')
    for exit_line, meaning in (('SKIPPED_NOT_AT_EL2', 'the payload ran below EL2 and read nothing'), ('REFUSED_NO_LOAD32', 'the runner gave the payload no guarded load and it read nothing')):
        if body[0] == exit_line:
            raise PageError(f'{exit_line}: {meaning}; there is no page')
    at = 0

    def take(expected=None):
        nonlocal at
        if at >= len(body):
            if partial and at >= 2:
                raise _PageEnds
            hint = ('even a partial page has its header and its legend' if partial
                    else 'a page without its end line is not read (a page that stops after a hang or an SError is read only with --partial)')
            raise PageError(f'the page ends after {at} lines, before {expected or "its next line"}: {hint}')
        line = body[at]
        if expected is not None and line != expected:
            raise PageError(f'line {at + 1} is {line!r}, expected {expected!r}')
        at += 1
        return line

    take(HEADER)
    take(LEGEND)
    words, dead, stop = {}, set(), None
    try:
        for block, lines in LAYOUT:
            if stop:
                break
            take(f'NEXT {block}')
            for keys in lines:
                line_words = parse_line(block, keys, take())
                for key, word in zip(keys, line_words):
                    if key in words:
                        raise PageError(f'{key} is on the page twice')
                    if stop:
                        want, why = 'SKIP', f'it follows the all-ones word of {stop}'
                    elif not gate_open(words, key):
                        want, why = 'GATED', 'the words before it close its gate'
                    elif WINDOW[key] in dead:
                        want, why = 'SKIP', f'an earlier read of the window {WINDOW[key]} aborted'
                    else:
                        want, why = None, ''
                    if want and word.state != want:
                        raise PageError(f'{key} is {word.state} but must be {want}: {why}')
                    if not want and word.state in ('SKIP', 'GATED'):
                        raise PageError(f'{key} is {word.state} and nothing before it explains why (its gate is open, no abort in its window, no all-ones word)')
                    words[key] = word
                    if word.state == 'FAULT':
                        dead.add(WINDOW[key])
                    if word.state == 'OK' and word.value == FULL and key not in ANY and not stop:
                        stop = key
                if stop:
                    break
        end = take()
    except _PageEnds:
        return Page(words, stop, None, len(body), complete=False)
    found = re.fullmatch(r'END LOADS=(0|[1-9][0-9]*) FAULTS=(0|[1-9][0-9]*) SKIPS=(0|[1-9][0-9]*) GATED=(0|[1-9][0-9]*) BLK=(\S+) CUTS=(0|[1-9][0-9]*) LINES=(0|[1-9][0-9]*) '
                         r'STOP=([A-Z][A-Z0-9]*)', end)
    if not found:
        raise PageError(f'{end!r} is not the end line')
    fields = {'LOADS': int(found.group(1)), 'FAULTS': int(found.group(2)), 'SKIPS': int(found.group(3)), 'GATED': int(found.group(4)), 'BLK': number(found.group(5)),
              'CUTS': int(found.group(6)), 'LINES': int(found.group(7)), 'STOP': found.group(8) if found.group(8) != 'NONE' else None}
    if at != len(body):
        raise PageError(f'{len(body) - at} line(s) after the end line: a page printed twice, or a transcription of two pages')
    states = [word.state for word in words.values()]
    flagged = {BLOCK_OF[key] for key, word in words.items() if word.state != 'OK'}
    if stop:
        flagged |= set(BLOCKS[BLOCKS.index(BLOCK_OF[stop]):])
    expected = {'LOADS': states.count('OK') + states.count('FAULT'), 'FAULTS': states.count('FAULT'), 'SKIPS': states.count('SKIP'), 'GATED': states.count('GATED'), 'CUTS': 0,
                'LINES': len(body), 'STOP': stop, 'BLK': sum(1 << BLOCKS.index(block) for block in flagged)}
    for name, value in expected.items():
        if fields[name] != value:
            raise PageError(f'the end line says {name}={fields[name]}, the page adds up to {value}')
    return Page(words, stop, fields, len(body))


# ---- The decode ----------------------------------------------------------------------------------------------------------------------------------------------------------------
def _field(words, key):
    word = words.get(key)
    return word.value if word is not None and word.state == 'OK' else None


def _bits(value, high, low):
    return value >> low & ((1 << (high - low + 1)) - 1)


PLS = {0: 'U0', 1: 'U1', 2: 'U2', 3: 'U3', 4: 'Disabled', 5: 'RxDetect', 6: 'Inactive', 7: 'Polling', 8: 'Recovery', 9: 'HotReset', 10: 'ComplianceMode', 11: 'TestMode', 15: 'Resume'}
SPEED = {0: 'undefined', 1: 'full', 2: 'low', 3: 'high', 4: 'super', 5: 'super+'}
DWC3_MODE = {0: 'gadget only', 1: 'host only', 2: 'dual role (DRD)'}
PRTCAP = {1: 'host', 2: 'device', 3: 'OTG'}
S2CR_TYPE = {0: 'translate', 1: 'bypass', 2: 'fault'}
CBAR_TYPE = {0: 'stage 2 only', 1: 'stage 1, stage 2 bypass', 2: 'stage 1, stage 2 fault', 3: 'stage 1 then stage 2 (nested)'}
FSR_FAULTS = ((31, 'MULTI'), (30, 'SS'), (8, 'UUT'), (7, 'ASF'), (6, 'TLBLKF'), (5, 'TLBMCF'), (4, 'EF'), (3, 'PF'), (2, 'AFF'), (1, 'TF'))


def decode_controller(words, c):
    """Fields of controller `c` from the words that read (xhci-caps.h, core.h, xhci-port.h at the pinned Linux; every field names its source)."""
    out = {'name': 'usb_1_ss0' if c == 'A' else 'usb_1_ss1'}
    gate = {key: _field(words, f'{key}{c}') for key in ('GDS', 'MST', 'CFG', 'AGG')}
    word = words.get(f'GDS{c}')
    out['gate'] = ('not on the page' if word is None else 'open' if controller_open(words, c) else 'closed or unread (GATED, an abort or all ones)')
    out['gate_words'] = {key: value for key, value in gate.items() if value is not None}
    cap = _field(words, f'CAP{c}')
    if cap is not None:
        out['caplength'] = cap & 0xFF                                           # xhci-caps.h:12
        out['hciversion'] = f'{_bits(cap, 31, 16):04X}'                         # xhci-caps.h:15
    hs1 = _field(words, f'HS1{c}')
    if hs1 is not None:
        out['max_slots'] = hs1 & 0xFF                                           # xhci-caps.h:18 (INFERRED field: the line is not cited here)
        out['max_intrs'] = _bits(hs1, 18, 8)                                    # xhci-caps.h:21
        out['max_ports'] = hs1 >> 24                                            # xhci-caps.h:24
    hc1 = _field(words, f'HC1{c}')
    if hc1 is not None:
        out['ac64'] = bool(hc1 & 1)                                             # xhci-caps.h:59
        out['context_bytes'] = 64 if hc1 & 4 else 32                            # xhci-caps.h:63-64
        out['port_power_control'] = bool(hc1 & 8)                               # xhci-caps.h:66
        out['xecp_offset'] = (hc1 >> 16) * 4                                    # xhci-caps.h:85
    for key, name in (('DBO', 'doorbell_offset'), ('RTO', 'runtime_offset'), ('HC2', 'hccparams2')):
        value = _field(words, f'{key}{c}')
        if value is not None:
            out[name] = value
    cmd, sts, dcb = (_field(words, f'{k}{c}') for k in ('CMD', 'STS', 'DCB'))
    if cmd is not None:
        out['usbcmd_run'] = bool(cmd & 1)                                       # xhci.h:127 (CMD_RUN)
    if sts is not None:
        out['usbsts'] = {'halted': bool(sts & 1), 'host_system_error': bool(sts & 4), 'event_interrupt': bool(sts & 8), 'port_change': bool(sts & 16),   # xhci.h:160-177
                         'controller_not_ready': bool(sts & 0x800), 'host_controller_error': bool(sts & 0x1000)}
    if dcb is not None:
        out['dcbaap_low'] = dcb
        out['firmware_rings_present'] = dcb != 0                                # INFERRED: a halted controller with DCBAAP 0 holds no firmware ring (S0b, OBSERVED: 0 in the direct topology)
    ports = {}
    for number in (1, 2):
        value = _field(words, f'PR{number}{c}')
        if value is not None:
            ports[number] = {'raw': value, 'connected': bool(value & 1), 'enabled': bool(value & 2), 'reset': bool(value & 0x10), 'link_state': PLS.get(_bits(value, 8, 5), f'?{_bits(value, 8, 5)}'),
                             'powered': bool(value & 0x200), 'speed': SPEED.get(_bits(value, 13, 10), f'?{_bits(value, 13, 10)}'),                      # xhci-port.h:5-42
                             'change_bits': {'CSC': bool(value >> 17 & 1), 'WRC': bool(value >> 19 & 1), 'PLC': bool(value >> 22 & 1), 'CEC': bool(value >> 23 & 1)}}
    out['ports'] = ports
    ident = _field(words, f'ID{c}')
    if ident is not None:
        out['gsnpsid'] = ident
        out['dwc3_ip'] = f'{ident >> 16:04X}'                                   # core.h:81, 83; 0x3331 is DWC31_IP (core.h:1294)
        out['dwc3_is_dwc_usb31'] = ident >> 16 == 0x3331
    gctl = _field(words, f'GC{c}')
    if gctl is not None:
        out['gctl'] = gctl
        out['prtcapdir'] = PRTCAP.get(_bits(gctl, 13, 12), f'?{_bits(gctl, 13, 12)}')   # core.h:263-267
    gsts = _field(words, f'GS{c}')
    if gsts is not None:
        out['gsts'] = gsts
        out['curmod'] = {0: 'device', 1: 'host'}.get(gsts & 3, f'?{gsts & 3}')           # core.h:295-297
        out['bus_error_address_valid'] = bool(gsts & 0x10)                               # core.h:294
    for key, name in (('BE0', 'gbuserraddr0'), ('GU', 'guid')):
        value = _field(words, f'{key}{c}')
        if value is not None:
            out[name] = value
    hw = {i: _field(words, f'HW{i}{c}') for i in range(8)}
    hw[8] = _field(words, f'HW8{c}')
    out['ghwparams'] = {i: value for i, value in hw.items() if value is not None}
    if hw[0] is not None:
        out['hwparams0_mode'] = DWC3_MODE.get(hw[0] & 3, f'reserved {hw[0] & 3}')        # core.h:356-359
        out['hwparams0_mbus_type'] = _bits(hw[0], 5, 3)                                  # core.h:360
        out['hwparams0_sbus_type'] = _bits(hw[0], 7, 6)                                  # core.h:361
        out['hwparams0_awidth'] = _bits(hw[0], 31, 24)                                   # core.h:364
    if hw[3] is not None:
        out['hwparams3_ssphy_ifc'] = {0: 'disabled', 1: 'gen1', 2: 'gen2'}.get(hw[3] & 3, '?')   # core.h:376-379
        out['hwparams3_hsphy_ifc'] = {0: 'disabled', 1: 'utmi', 2: 'ulpi', 3: 'utmi+ulpi'}[_bits(hw[3], 3, 2)]   # core.h:380-384
    if hw[1] is not None:
        out['hwparams1_en_pwropt'] = {0: 'no', 1: 'clock gating', 2: 'hibernation'}.get(_bits(hw[1], 25, 24), '?')   # core.h:367-370
    return out


def decode_smmu(words):
    out = {}
    id0, id1 = _field(words, 'ID0'), _field(words, 'ID1')
    for key, name in (('SCR0', 'scr0'), ('SACR', 'sacr'), ('ID2', 'id2'), ('ID7', 'id7'), ('GFSR', 'gfsr'), ('GFY0', 'gfsynr0'), ('GFY1', 'gfsynr1'), ('GFY2', 'gfsynr2')):
        value = _field(words, key)
        if value is not None:
            out[name] = value
    if id0 is not None:
        out['stream_match_registers'] = id0 & 0xFF                                       # arm-smmu.h:57
    if id1 is not None:
        out['page_size'] = '64 KiB' if id1 >> 31 else '4 KiB'                            # arm-smmu.h:60
        out['numpagendxb'] = _bits(id1, 30, 28)                                          # arm-smmu.h:61
        out['num_s2_context_banks'] = _bits(id1, 23, 16)                                 # arm-smmu.h:62
        out['num_context_banks'] = id1 & 0xFF                                            # arm-smmu.h:63
    matches = {}
    for index in range(2, 6):
        smr, s2cr = _field(words, f'SM{index}'), _field(words, f'SC{index}')
        if smr is None and s2cr is None:
            continue
        entry = {}
        if smr is not None:
            entry.update(raw_smr=smr, valid=bool(smr >> 31), id=smr & 0xFFFF, mask=smr >> 16 & 0x7FFF)       # arm-smmu.h:101-103
        if s2cr is not None:
            entry.update(raw_s2cr=s2cr, type=S2CR_TYPE.get(_bits(s2cr, 17, 16), f'?{_bits(s2cr, 17, 16)}'), cbndx=s2cr & 0xFF)   # arm-smmu.h:113-120
        matches[index] = entry
    out['matches'] = matches
    out['usb_stream_matches'] = {name: index for index, entry in matches.items() for name, sid in (('usb_1_ss0 0x1420', 0x1420), ('usb_1_ss1 0x1460', 0x1460))
                                 if entry.get('valid') and entry.get('id') == sid}
    banks = {}
    for index in range(8):
        cbar = _field(words, f'CB{index}')
        if cbar is not None:
            banks[index] = {'raw_cbar': cbar, 'type': CBAR_TYPE[_bits(cbar, 17, 16)], 'vmid_or_cbndx': cbar & 0xFF}   # arm-smmu.h:125-136
    out['banks'] = banks
    bank = {}
    cba2r = _field(words, 'CA3')
    if cba2r is not None:
        bank['cba2r'] = cba2r
        bank['va64'] = bool(cba2r & 1)                                                   # INFERRED: bit 0 of CBA2R is VA64 (the stick log's S0b decode; not in a pinned line)
    sctl = _field(words, 'SCTL')
    if sctl is not None:
        bank['sctlr'] = sctl
        bank['stage1_enabled'] = bool(sctl & 1)                                          # arm-smmu.h:154 (M)
    for key, name in (('TCR', 'tcr'), ('TCR2', 'tcr2'), ('MAI0', 'mair0'), ('MAI1', 'mair1')):
        value = _field(words, key)
        if value is not None:
            bank[name] = value
    for lo, hi, name in (('TT0L', 'TT0H', 'ttbr0'), ('FALO', 'FAHI', 'far')):
        a, b = _field(words, lo), _field(words, hi)
        if a is not None and b is not None:
            bank[name] = b << 32 | a
    fsr = _field(words, 'FSR')
    if fsr is not None:
        bank['fsr'] = fsr
        bank['fsr_format'] = _bits(fsr, 10, 9)                                           # arm-smmu.h:203
        bank['fsr_fault_bits'] = [name for bit, name in FSR_FAULTS if fsr >> bit & 1]    # arm-smmu.h:201-211, 218-224
    fsy0 = _field(words, 'FSY0')
    if fsy0 is not None:
        bank['fsynr0'] = fsy0
    out['bank3'] = bank
    return out


def decode(page):
    """The decode of a Page: one object for each controller and one for the SMMU. A field is absent when its word is not on the page or did not read."""
    words = page.words
    return {'controllers': {c: decode_controller(words, c) for c in 'AB'}, 'smmu': decode_smmu(words)}


def findings(page):
    """What the words say for the two questions the survey exists for, each with its label; a question whose words are absent is UNKNOWN, never guessed."""
    d = decode(page)
    lines = []
    for c in 'AB':
        ctl = d['controllers'][c]
        mode = ctl.get('hwparams0_mode')
        if mode is not None:
            lines.append(f'{ctl["name"]}: GHWPARAMS0 MODE says {mode} (the decode is core.h:356-359); a gadget-capable core is {"possible" if mode != "host only" else "not offered by the hardware configuration"} (INFERRED)')
        else:
            lines.append(f'{ctl["name"]}: GHWPARAMS0 not read: whether the core is DRD is UNKNOWN')
        ports = ctl.get('ports', {})
        for number, port in sorted(ports.items()):
            lines.append(f'{ctl["name"]} port {number}: PORTSC 0x{port["raw"]:X}: {port["link_state"]}, {"connected" if port["connected"] else "no partner"}, {"powered" if port["powered"] else "unpowered"} (xhci-port.h)')
        if 'dcbaap_low' in ctl:
            lines.append(f'{ctl["name"]}: DCBAAP low half 0x{ctl["dcbaap_low"]:X}: ' + ('a ring base is programmed' if ctl['dcbaap_low'] else 'no ring base is programmed (halted, nothing adopted)'))
    smmu = d['smmu']
    if smmu.get('usb_stream_matches'):
        lines.append('SMMU: stream match entries of the USB streams: ' + ', '.join(f'{name} in entry {index}' for name, index in sorted(smmu['usb_stream_matches'].items())) + ' (OBSERVED shape in boots 5 and 18A)')
    else:
        lines.append('SMMU: the USB stream ids are not found in match entries 2 to 5 (or those words are not on the page): the bank the streams use is UNKNOWN from this page')
    for index, bank in sorted(smmu.get('banks', {}).items()):
        if index == 3:
            lines.append(f'SMMU bank 3: CBAR {bank["type"]}')
    bank3 = smmu.get('bank3', {})
    if 'stage1_enabled' in bank3:
        lines.append(f'SMMU bank 3: stage 1 {"enabled" if bank3["stage1_enabled"] else "off"} (SCTLR.M, arm-smmu.h:154); what stage 2 maps is UNKNOWN from these words')
    return lines


def summary(page):
    shown = []
    for key in KEYS:
        word = page.words.get(key)
        if word is None:
            shown.append(f'{key:4s} (not on the page)')
        else:
            text = {'OK': f'0x{word.value:08X}', 'FAULT': f'ABORT code {word.value}', 'SKIP': 'not read', 'GATED': 'GATED (not safe to read)'}[word.state]
            shown.append(f'{key:4s} {text}')
    state = f'stop at {page.stop}' if page.stop else 'no stop'
    if page.complete:
        return '\n'.join(shown + [f'page: {state}; end line {page.end}'])
    banner = (f'PARTIAL PAGE: {page.lines} lines and no end line (a hang, an SError or a reset behind the last line, or a transcription cut short): every line was checked, no counter could be; '
              'a key shown as not on the page was not read')
    return '\n'.join([banner] + shown + [f'page: {state}; NO END LINE'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('film', help='the transcription of the page (a file, or - for the standard input)')
    parser.add_argument('--json', help='write the words and the decode here')
    parser.add_argument('--partial', action='store_true', help='also read a page that ends without its end line after a hang or an SError: each line is checked as in a whole page, no counter can be')
    args = parser.parse_args(argv)
    text = sys.stdin.read() if args.film == '-' else Path(args.film).read_text(encoding='utf-8')
    try:
        page = parse_page(text, partial=args.partial)
    except PageError as error:
        print(f'PAGE REFUSED: {error}', file=sys.stderr)
        return 1
    print(summary(page))
    print('FINDINGS (labels as in the note; nothing here approves a later stage):')
    for line in findings(page):
        print('  ' + line)
    if args.json:
        words = {key: {'state': word.state, 'value': word.value} for key, word in page.words.items()}
        Path(args.json).write_text(json.dumps({'words': words, 'decode': decode(page), 'complete': page.complete, 'stop': page.stop}, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
