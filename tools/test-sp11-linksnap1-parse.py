#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of tools/sp11_linksnap1_parse.py: the parser and decoder of the page of the payload linksnap1 (docs/SP11-PAYLOAD-LINKSNAP1.md of the q1n1 fork).

    python3 tools/test-sp11-linksnap1-parse.py
    LINKSNAP1_Q1N1_DIR=<fork checkout> python3 tools/test-sp11-linksnap1-parse.py       (also the table of the payload's header, and the page of the host test's binary, if built)

The pages here come from a model written in this file from the design (its own gate rules, its own check, its own number form), not from the parser: the parser must read what the model prints, refuse
every deliberate fault (a bad check, a wrong, missing, extra, duplicated, reordered or swapped line or word, a word in a state its gate does not allow, wrong counters, a page printed twice, every
single-character substitution of a page), and read a page cut at a line boundary only with --partial. Without the fork checkout the table test SKIPs, never passes. Nothing here ran on hardware."""
import binascii
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import sp11_linksnap1_parse as parse  # noqa: E402

PREFIX = 'PAYLOAD LINKSNAP1 '
FULL = 0xFFFFFFFF
# The unit-like fixture of the payload's host test: the words boots 5 and 18A read are the unit's (OBSERVED), the others are made up (NOT the unit's).
UNIT = {}
for _c, _k in (('A', 0), ('B', 1)):
    UNIT.update({f'GDS{_c}': 0xF822F800, f'MST{_c}': 1, f'CFG{_c}': 1, f'AGG{_c}': 1, f'CAP{_c}': 0x1100020, f'HS1{_c}': 0x02000840, f'HS2{_c}': 0xF0000054, f'HS3{_c}': 0x00010004,
                 f'HC1{_c}': 0x0110FFC5, f'DBO{_c}': 0x2000, f'RTO{_c}': 0x1000, f'HC2{_c}': 0x1F, f'CMD{_c}': 0, f'STS{_c}': 0x11 if _k else 1, f'DCB{_c}': 0, f'PR1{_c}': 0x20002A0,
                 f'PR2{_c}': 0x24002C0 if _k else 0x20002A0, f'ID{_c}': 0x33313130, f'GC{_c}': 0x101005, f'GS{_c}': 0x7E800001, f'BE0{_c}': 0, f'GU{_c}': 0x12345678,
                 f'HW8{_c}': 0x00800108})
    UNIT.update({f'HW{i}{_c}': 0x20000001 + 0x111 * i + 0x1000 * _k for i in range(8)})
UNIT.update({'SCR0': 0x230406, 'SACR': 0x41C, 'ID0': 0x7C017E9A, 'ID1': 0x6000005F, 'ID2': 0x5222, 'ID7': 0x21, 'GFSR': 0, 'GFY0': 0, 'GFY1': 0, 'GFY2': 0,
             'SM2': 0x80001400, 'SM3': 0x80001420, 'SM4': 0x80001460, 'SM5': 0x80001480, 'SC2': 2, 'SC3': 3, 'SC4': 3, 'SC5': 5, 'CB0': 0x10000, 'CB1': 0x10001, 'CB2': 0x10002,
             'CB3': 0x35E03, 'CB4': 0x10004, 'CB5': 0x10005, 'CB6': 0x10006, 'CB7': 0x10007, 'CA3': 1, 'SCTL': 0xE0, 'TCR': 0, 'TCR2': 0x60, 'TT0L': 0, 'TT0H': 0, 'MAI0': 0, 'MAI1': 0,
             'FSR': 0x400, 'FALO': 0, 'FAHI': 0, 'FSY0': 0x460D5D})
assert len(UNIT) == 100


# ---- The model: the page the payload prints, from the design -------------------------------------------------------------------------------------------------------------------------
def text_of(value):
    return str(value) if value < 10 else f'0X{value:X}'


def model_page(values, aborts=(), dead_windows=()):
    """The lines of the page for the words `values` (key -> word), the keys whose load aborts and the windows whose every load aborts. Written from the design note, apart from the parser."""
    def window(key):
        if parse.BLOCK_OF[key] == 'GATE':
            return 'GCC'
        return 'SMMU' if parse.BLOCK_OF[key] == 'SMMU' else 'U0' if key[-1] == 'A' else 'U1'
    state, word, dead, stop = {}, {}, set(), None
    out = [parse.HEADER, parse.LEGEND]
    for block, lines in parse.LAYOUT:
        if stop:
            break
        out.append(f'NEXT {block}')
        for keys in lines:
            if stop:
                break
            for key in keys:
                if stop:
                    state[key], word[key] = 'SKIP', 0
                    continue
                known = {k: word[k] for k in word if state[k] == 'OK'}
                if not opens(key, known):
                    state[key], word[key] = 'GATED', 0
                elif window(key) in dead:
                    state[key], word[key] = 'SKIP', 0
                elif key in aborts or window(key) in dead_windows:
                    state[key], word[key] = 'FAULT', 6
                    dead.add(window(key))
                else:
                    state[key], word[key] = 'OK', values[key]
                    if values[key] == FULL and key not in parse.ANY:
                        stop = key
            data = b''.join(bytes([{'OK': 1, 'FAULT': 2, 'SKIP': 3, 'GATED': 5}[state[k]]]) + (word[k] if state[k] in ('OK', 'FAULT') else 0).to_bytes(4, 'little') for k in keys)
            tokens = ' '.join(f'{k}={text_of(word[k]) if state[k] == "OK" else f"FAULT:{word[k]}" if state[k] == "FAULT" else state[k]}' for k in keys)
            out.append(f'{block} {tokens} K={binascii.crc_hqx(data, 0xFFFF):04X}')
    states = list(state.values())
    blocks = {parse.BLOCK_OF[k] for k, s in state.items() if s != 'OK'}
    if stop:
        blocks |= set(parse.BLOCKS[parse.BLOCKS.index(parse.BLOCK_OF[stop]):])
    mask = sum(1 << parse.BLOCKS.index(b) for b in blocks)
    out.append(f'END LOADS={states.count("OK") + states.count("FAULT")} FAULTS={states.count("FAULT")} SKIPS={states.count("SKIP")} GATED={states.count("GATED")} '
               f'BLK={text_of(mask)} CUTS=0 LINES={len(out) + 1} STOP={stop or "NONE"}')
    return out


def opens(key, known):
    """The model's own gate rules (the design: a controller needs its power and three bus clocks, the operational words CAPLENGTH 0x20, a port its place, the SMMU its geometry)."""
    def ctrl(c):
        g = known.get(f'GDS{c}')
        if g is None or g == FULL or not g >> 31:
            return False
        for n in ('MST', 'CFG', 'AGG'):
            w = known.get(f'{n}{c}')
            if w is None or w == FULL or (w >> 31 and (w >> 28) & 7 != 2):
                return False
        return True
    c = key[-1]
    if key in ('SM2', 'SM3', 'SM4', 'SM5', 'SC2', 'SC3', 'SC4', 'SC5'):
        i = known.get('ID0')
        return i is not None and i != FULL and (i & 255) > int(key[2])
    if key[:2] == 'CB' or key in ('CA3', 'SCTL', 'TCR', 'TCR2', 'TT0L', 'TT0H', 'MAI0', 'MAI1', 'FSR', 'FALO', 'FAHI', 'FSY0'):
        i = known.get('ID1')
        n = int(key[2]) if key[:2] == 'CB' else 3
        return i is not None and i != FULL and not i >> 31 and (i >> 28) & 7 == 6 and (i & 255) > n
    if parse.BLOCK_OF[key] in ('XHC', 'DWC'):
        if not ctrl(c):
            return False
        if key[:3] in ('CMD', 'STS', 'DCB', 'PR1', 'PR2'):
            cap = known.get(f'CAP{c}')
            if cap is None or cap == FULL or cap & 255 != 0x20:
                return False
            if key[:2] == 'PR':
                h = known.get(f'HS1{c}')
                return h is not None and h != FULL and (h >> 24) >= int(key[2])
        return True
    return True


def render(lines):
    return ''.join(PREFIX + line + '\n' for line in lines)


class Golden(unittest.TestCase):
    def test_the_unit_like_page_reads_and_decodes(self):
        page = parse.parse_page(render(model_page(UNIT)))
        self.assertEqual((page.lines, page.stop, page.complete), (33, None, True))
        self.assertEqual(page.end, {'LOADS': 100, 'FAULTS': 0, 'SKIPS': 0, 'GATED': 0, 'BLK': 0, 'CUTS': 0, 'LINES': 33, 'STOP': None})
        self.assertEqual({k: w.value for k, w in page.words.items()}, UNIT)
        d = parse.decode(page)
        a, b = d['controllers']['A'], d['controllers']['B']
        self.assertEqual((a['name'], b['name'], a['gate'], b['gate']), ('usb_1_ss0', 'usb_1_ss1', 'open', 'open'))
        self.assertEqual((a['caplength'], a['hciversion'], a['max_ports'], a['dwc3_ip'], a['prtcapdir'], a['curmod']), (0x20, '0110', 2, '3331', 'host', 'host'))
        self.assertEqual(a['ports'][1]['link_state'], 'RxDetect')
        self.assertTrue(a['ports'][1]['powered'] and not a['ports'][1]['connected'])
        self.assertEqual((b['ports'][2]['link_state'], b['ports'][2]['raw']), ('Inactive', 0x24002C0))
        self.assertTrue(b['ports'][2]['change_bits']['PLC'] and not b['ports'][2]['change_bits']['CSC'])
        self.assertEqual((a['usbsts']['halted'], b['usbsts']['halted'], b['usbsts']['port_change'], a['usbsts']['host_controller_error']), (True, True, True, False))
        self.assertFalse(a['firmware_rings_present'])
        self.assertEqual((a['hwparams0_mode'], a['ghwparams'][8]), ('host only', 0x00800108))
        s = d['smmu']
        self.assertEqual((s['stream_match_registers'], s['page_size'], s['numpagendxb'], s['num_context_banks'], s['num_s2_context_banks']), (154, '4 KiB', 6, 95, 0))
        self.assertEqual(s['usb_stream_matches'], {'usb_1_ss0 0x1420': 3, 'usb_1_ss1 0x1460': 4})
        self.assertEqual(s['banks'][3]['type'], 'stage 1 then stage 2 (nested)')
        self.assertEqual((s['bank3']['stage1_enabled'], s['bank3']['fsr_format'], s['bank3']['fsr_fault_bits'], s['bank3']['va64']), (False, 2, [], True))
        text = '\n'.join(parse.findings(page))
        self.assertIn('stage 1 off', text)
        self.assertIn('UNKNOWN', text)

    def test_every_key_of_the_layout_is_one_row_with_an_address_and_a_window(self):
        self.assertEqual(len(parse.KEYS), 100)
        self.assertEqual(len(set(parse.KEYS)), 100)
        self.assertEqual(set(parse.ADDRESS), set(parse.KEYS))
        self.assertEqual(sum(len(lines) for _, lines in parse.LAYOUT), 26)
        for key in parse.KEYS:
            window, offset = parse.ADDRESS[key]
            self.assertEqual(window, parse.WINDOW[key], key)
            self.assertFalse(offset & 3, key)
        self.assertEqual(len({(parse.WINDOW[k], parse.ADDRESS[k][1]) for k in parse.KEYS}), 100)

    def test_a_missing_word_is_absent_never_guessed(self):
        text = render(model_page(UNIT, aborts={'HW0A'}))
        page = parse.parse_page(text)
        d = parse.decode(page)['controllers']['A']
        self.assertNotIn('hwparams0_mode', d)
        self.assertIn('GHWPARAMS0 not read', '\n'.join(parse.findings(page)))
        self.assertEqual(page.words['HW0A'].state, 'FAULT')
        self.assertEqual(page.words['HW1A'].state, 'SKIP')                      # the window of controller A is dead
        self.assertEqual(page.words['HW0B'].state, 'OK')


class Rules(unittest.TestCase):
    def check(self, values, **kw):
        lines = model_page(values, **kw)
        page = parse.parse_page(render(lines))
        self.assertEqual(page.lines, len(lines))
        return page

    def test_gates_close_and_open_exactly_as_the_design_says(self):
        for c in 'AB':
            # (row, word, the state CAP{c} must have): power must be on and the three bus clocks must run (stopped, or the NoC FSM not ON, closes).
            for key, value, want in (('GDS', 0x7FFFFFFF, 'GATED'), ('GDS', 0xF822F800, 'OK'), ('MST', 0x80000000, 'GATED'), ('MST', 0xA0000000, 'OK'), ('CFG', 0x80000001, 'GATED'),
                                     ('AGG', 0x90000000, 'GATED'), ('AGG', 0xB0000000, 'GATED'), ('AGG', 0x20000000, 'OK')):
                page = self.check(dict(UNIT, **{f'{key}{c}': value}))
                self.assertEqual(page.words[f'CAP{c}'].state, want, (c, key, hex(value)))
            for key in ('GDS', 'MST', 'CFG', 'AGG'):
                self.assertEqual(self.check(dict(UNIT, **{f'{key}{c}': FULL})).stop, f'{key}{c}')
            # CAPLENGTH: only 0x20 opens the operational words; the capability words themselves stay.
            for cap, want in ((0x1100000, 'GATED'), (0x1100021, 'GATED'), (0x1100020, 'OK'), (0x20, 'OK'), (0xFF000020, 'OK'), (0x11000A0, 'GATED')):
                page = self.check(dict(UNIT, **{f'CAP{c}': cap}))
                self.assertEqual((page.words[f'CMD{c}'].state, page.words[f'HS1{c}'].state), (want, 'OK'), hex(cap))
        for ports, first, second in ((0, 'GATED', 'GATED'), (1, 'OK', 'GATED'), (2, 'OK', 'OK'), (0xFE, 'OK', 'OK')):
            page = self.check(dict(UNIT, HS1A=ports << 24))
            self.assertEqual((page.words['PR1A'].state, page.words['PR2A'].state), (first, second))
        page = self.check(dict(UNIT, ID0=3))
        self.assertEqual([page.words[f'SM{i}'].state for i in range(2, 6)], ['OK', 'GATED', 'GATED', 'GATED'])
        page = self.check(dict(UNIT, ID1=0x60000004))
        self.assertEqual([page.words[f'CB{i}'].state for i in range(8)], ['OK'] * 4 + ['GATED'] * 4)
        for id1 in (0xE000005F, 0x5000005F, 0x7000005F):
            page = self.check(dict(UNIT, ID1=id1))
            self.assertEqual({page.words[k].state for k in ('CB0', 'CA3', 'SCTL', 'FSY0')}, {'GATED'})

    def test_a_stop_ends_the_page_and_a_value_row_can_be_all_ones(self):
        page = self.check(dict(UNIT, HS2A=FULL))
        self.assertEqual((page.stop, page.end['LOADS'], page.words['HS3A'].state, 'HC1A' in page.words), ('HS2A', 11, 'SKIP', False))
        page = self.check(dict(UNIT, FALO=FULL, FAHI=FULL, GFY0=FULL, DCBA=FULL))
        self.assertEqual((page.stop, page.end['LOADS']), (None, 100))
        page = self.check({k: FULL for k in UNIT})
        self.assertEqual((page.stop, page.lines, page.end['BLK']), ('GDSA', 5, 15))

    def test_aborts_kill_their_window_only(self):
        page = self.check(UNIT, dead_windows={'U1'})
        self.assertEqual((page.end['FAULTS'], page.words['CAPB'].state, page.words['CAPA'].state, page.words['SCR0'].state), (1, 'FAULT', 'OK', 'OK'))
        page = self.check(UNIT, aborts={'MSTA'})
        self.assertEqual((page.words['CAPA'].state, page.words['CAPB'].state, page.words['GDSB'].state), ('GATED', 'GATED', 'SKIP'))
        page = self.check(UNIT, aborts={'ID1'})
        self.assertEqual((page.words['SM3'].state, page.words['CB0'].state, page.words['IDA'].state), ('SKIP', 'GATED', 'OK'))

    def test_random_worlds_round_trip(self):
        rng = random.Random(0x11A)
        pick = (0, 1, FULL, 0x80000000, 0xA0000000, 0x20, 0x1100020, 0x02000000, 0x60000008, 0x60000004, 0x7000005F, 0xF822F800, 0x7C017E03)
        for n in range(1500):
            values = dict(UNIT)
            for key in values:
                roll = rng.random()
                if roll > 0.9:
                    values[key] = rng.choice(pick)
                elif roll > 0.85:
                    values[key] = rng.getrandbits(32)
            aborts = {rng.choice(parse.KEYS)} if rng.random() < 0.15 else set()
            dead = {rng.choice(('GCC', 'U0', 'U1', 'SMMU'))} if rng.random() < 0.05 else set()
            lines = model_page(values, aborts=aborts, dead_windows=dead)
            page = parse.parse_page(render(lines))
            self.assertEqual(page.lines, len(lines))
            partial = parse.parse_page(render(lines), partial=True)
            self.assertEqual({k: (w.state, w.value) for k, w in page.words.items()}, {k: (w.state, w.value) for k, w in partial.words.items()})


class FaultyPages(unittest.TestCase):
    def setUp(self):
        self.lines = model_page(UNIT)

    def refused(self, lines, partial=False, why=None):
        with self.assertRaises(parse.PageError) as caught:
            parse.parse_page(render(lines), partial=partial)
        if why:
            self.assertIn(why, str(caught.exception))

    def test_a_wrong_check_is_refused_on_every_data_line(self):
        for n, line in enumerate(self.lines):
            if line.split(' ')[0] not in parse.BLOCKS:
                continue
            body, check = line.rsplit(' K=', 1)
            bad = f'{(int(check, 16) ^ 1):04X}'
            self.refused(self.lines[:n] + [f'{body} K={bad}'] + self.lines[n + 1:], why='is not the check of its words')

    def test_a_missing_extra_duplicated_or_reordered_line_is_refused(self):
        for n in range(len(self.lines)):
            self.refused(self.lines[:n] + self.lines[n + 1:])
            self.refused(self.lines[:n + 1] + self.lines[n:])
        for n in range(len(self.lines) - 1):
            swapped = list(self.lines)
            swapped[n], swapped[n + 1] = swapped[n + 1], swapped[n]
            self.refused(swapped)
        self.refused(self.lines + ['NEXT GATE'], why='after the end line')
        self.refused(self.lines + self.lines, why='after the end line')
        self.refused(self.lines[:-1], why='before its next line')

    def test_a_word_in_the_wrong_state_is_refused(self):
        def edit(key, old, new, why):
            lines = list(self.lines)
            for n, line in enumerate(lines):
                if f' {key}={old}' in line and not line.startswith('END'):
                    body = line.replace(f' {key}={old}', f' {key}={new}', 1).rsplit(' K=', 1)[0]
                    keys = [t.split('=')[0] for t in body.split(' ')[1:]]
                    words = {t.split('=')[0]: t.split('=')[1] for t in body.split(' ')[1:]}
                    data = b''
                    for k in keys:
                        v = words[k]
                        if v == 'GATED':
                            code, val = 5, 0
                        elif v == 'SKIP':
                            code, val = 3, 0
                        elif v.startswith('FAULT:'):
                            code, val = 2, int(v[6:])
                        elif v in ('BUDGET', 'NA'):
                            code, val = 1, 0
                        else:
                            code, val = 1, (int(v, 16) if v.startswith('0X') else int(v))
                        data += bytes([code]) + val.to_bytes(4, 'little')
                    lines[n] = f'{body} K={binascii.crc_hqx(data, 0xFFFF):04X}'
                    self.refused(lines, why=why)
                    return
            self.fail(f'{key}={old} is not on the page')
        edit('CAPA', '0X1100020', 'GATED', 'nothing before it explains why')
        edit('CAPA', '0X1100020', 'SKIP', 'nothing before it explains why')
        edit('HS3B', '0X10004', 'FAULT:6', 'but must be')                      # an abort, then every later word of the window must be SKIP: here they are OK
        edit('HW8B', '0X800108', 'BUDGET', 'is not on a page')
        edit('HW8B', '0X800108', 'NA', 'is not on a page')
        # A gate closed by the words, with the controller's rows printed as the other way round: the gate line says MSTB stopped but the XHC line of B shows read words, and the reverse.
        stopped = model_page(dict(UNIT, MSTB=0x80000000))
        good = model_page(UNIT)
        self.assertNotEqual(stopped[4], good[4])
        self.refused(stopped[:5] + good[5:], why='must be GATED')
        self.refused(good[:5] + stopped[5:], why='nothing before it explains why')

    def test_the_wrong_number_form_is_refused(self):
        for old, new in (('0X10004', '0X010004'), ('0X10004', '0x10004'), ('0X10004', '65540'), ('0X2000', '0X02000'), ('=1 ', '=01 '), ('0X1F', '0XA'), ('0X1100020', '0X')):
            lines = list(self.lines)
            hit = [i for i, line in enumerate(lines) if old in line and ' K=' in line]
            self.assertTrue(hit, old)
            lines[hit[0]] = lines[hit[0]].replace(old, new, 1)
            self.refused(lines)

    def test_the_end_line_counters_are_the_pages_own(self):
        end = self.lines[-1]
        for field in ('LOADS', 'FAULTS', 'SKIPS', 'GATED', 'CUTS', 'LINES'):
            value = int(re.search(rf' {field}=(\d+)', end).group(1))
            self.refused(self.lines[:-1] + [end.replace(f' {field}={value}', f' {field}={value + 1}')], why=f'{field}=')
        self.refused(self.lines[:-1] + [end.replace('BLK=0', 'BLK=1')], why='BLK=')
        self.refused(self.lines[:-1] + [end.replace('STOP=NONE', 'STOP=HS2A')], why='STOP')
        self.refused(self.lines[:-1] + [end.replace('END LOADS', 'END LOAD')], why='not the end line')

    def test_header_legend_and_exit_lines(self):
        self.refused([self.lines[0].replace('STAGE=L0', 'STAGE=L1')] + self.lines[1:])
        self.refused([self.lines[0], self.lines[1].replace('GATED=NOT SAFE TO READ ', '')] + self.lines[2:])
        self.refused(['SKIPPED_NOT_AT_EL2'], why='ran below EL2')
        self.refused(['REFUSED_NO_LOAD32'], why='no guarded load')
        with self.assertRaises(parse.PageError):
            parse.parse_page('this is not a page\n')

    def test_a_page_with_a_wrong_key_or_a_swapped_word_is_refused(self):
        self.refused([line.replace(' HS1A=', ' HS1B=', 1) for line in self.lines])
        lines = list(self.lines)
        n = next(i for i, line in enumerate(lines) if line.startswith('XHC CAPA='))
        body, check = lines[n].rsplit(' K=', 1)
        tokens = body.split(' ')
        tokens[2], tokens[3] = tokens[3], tokens[2]
        lines[n] = ' '.join(tokens) + ' K=' + check
        self.refused(lines)

    def test_every_single_character_substitution_of_the_page_is_refused(self):
        text = render(self.lines)
        refused = 0
        for at, ch in enumerate(text):
            line_start = text.rfind('\n', 0, at) + 1
            if ch == '\n' or at - line_start < len(PREFIX):
                continue                                                        # the prefix only says whether a line belongs to the page
            for sub in {'0': '1', '1': '0', 'A': 'B', 'X': 'Y', 'F': '7', '=': ':', ' ': '_', 'S': 'T', 'K': 'L'}.get(ch, 'Z'), '#':
                changed = text[:at] + sub + text[at + 1:]
                try:
                    parse.parse_page(changed)
                except parse.PageError:
                    refused += 1
                else:
                    self.fail(f'accepted a page with {ch!r} -> {sub!r} at {at}: {changed[max(0, at - 30):at + 30]!r}')
        self.assertGreater(refused, 3000)

    def test_a_page_cut_at_a_line_boundary_is_read_only_with_partial(self):
        for n in range(3, len(self.lines) - 1):
            self.refused(self.lines[:n])
            page = parse.parse_page(render(self.lines[:n]), partial=True)
            self.assertFalse(page.complete)
            self.assertIsNone(page.end)
        self.refused(self.lines[:2], partial=False)
        self.refused(self.lines[:1], partial=True)
        cut = self.lines[:9] + [self.lines[9][:30]]
        self.refused(cut, partial=True)
        page = parse.parse_page(render(self.lines[:5]), partial=True)
        self.assertEqual(sorted(page.words), sorted(parse.LAYOUT[0][1][0] + parse.LAYOUT[0][1][1]))
        self.assertIn('PARTIAL PAGE', parse.summary(page))
        # A page that has its end line is checked in full whatever the flag says.
        self.refused(self.lines[:-1] + [self.lines[-1].replace('LOADS=100', 'LOADS=99')], partial=True)


class Cli(unittest.TestCase):
    def run_cli(self, text, *args, stdin=None):
        with tempfile.TemporaryDirectory(dir=str(ROOT)) as tmp:
            path = Path(tmp) / 'film.txt'
            path.write_text(text, encoding='utf-8')
            return subprocess.run([sys.executable, '-B', str(ROOT / 'tools' / 'sp11_linksnap1_parse.py'), str(path), *args], capture_output=True, text=True)

    def test_json_and_exit_codes(self):
        text = 'runner line\n' + render(model_page(UNIT)) + 'UPTIME 3 S\n'
        with tempfile.TemporaryDirectory(dir=str(ROOT)) as tmp:
            out = Path(tmp) / 'out.json'
            done = self.run_cli(text, '--json', str(out))
            self.assertEqual(done.returncode, 0, done.stderr)
            data = json.loads(out.read_text(encoding='utf-8'))
        self.assertEqual(data['words']['ID1'], {'state': 'OK', 'value': 0x6000005F})
        self.assertEqual(data['decode']['controllers']['A']['hwparams0_mode'], 'host only')
        self.assertTrue(data['complete'])
        self.assertIn('FINDINGS', done.stdout)
        bad = self.run_cli(text.replace('K=49DE', 'K=49DF'))
        self.assertEqual(bad.returncode, 1)
        self.assertIn('PAGE REFUSED', bad.stderr)
        cut = self.run_cli(render(model_page(UNIT)[:-1]))
        self.assertEqual(cut.returncode, 1)
        part = self.run_cli(render(model_page(UNIT)[:-1]), '--partial')
        self.assertEqual(part.returncode, 0, part.stderr)
        self.assertIn('PARTIAL PAGE', part.stdout)


class AgainstThePayload(unittest.TestCase):
    """The table of the payload's header and the page of its host test's binary, when the fork checkout is at hand: SKIP otherwise."""

    @classmethod
    def setUpClass(cls):
        tree = os.environ.get('LINKSNAP1_Q1N1_DIR')
        if not tree or not (Path(tree) / 'payloads' / 'linksnap1-regs.h').is_file():
            raise unittest.SkipTest('set LINKSNAP1_Q1N1_DIR to the q1n1 fork checkout that has payloads/linksnap1-regs.h')
        cls.tree = Path(tree)

    def test_the_parsers_table_is_the_headers(self):
        text = (self.tree / 'payloads' / 'linksnap1-regs.h').read_text(encoding='utf-8')
        rows = re.findall(r'X\((\w+), "(\w+)", (0x[0-9a-f]+), WIN_(\w+), B_(\w+), ([^,]+), GT_(\w+), (\d+)\)', text)
        self.assertEqual([r[1] for r in rows], list(parse.KEYS))
        window = {'GCC': 'GCC', 'U0': 'U0', 'U1': 'U1', 'SMMU': 'SMMU'}
        for _, key, off, win, block, flags, gate, arg in rows:
            self.assertEqual(parse.ADDRESS[key], (window[win], int(off, 16)), key)
            self.assertEqual(parse.BLOCK_OF[key], block, key)
            self.assertEqual('F_ANY' in flags, key in parse.ANY, key)
        lines = re.findall(r'\{R_(\w+), R_(\w+), B_(\w+), 0, "(\w+)"\}', text)
        self.assertEqual(len(lines), 26)
        flat = [line for _, ls in parse.LAYOUT for line in ls]
        for (first, end, block, head), keys in zip(lines, flat):
            self.assertEqual((first, block, head), (keys[0], parse.BLOCK_OF[keys[0]], block), keys)
            self.assertEqual(len(keys), parse.KEYS.index(end) - parse.KEYS.index(first) if end != 'COUNT' else len(parse.KEYS) - parse.KEYS.index(first))
        self.assertEqual(parse.WINDOW_BASE, {'GCC': 0x00100000, 'U0': 0x0A600000, 'U1': 0x0A800000, 'SMMU': 0x15000000})

    def test_the_page_of_the_host_tests_binary_parses(self):
        binary = os.environ.get('LINKSNAP1_HARNESS')
        if not binary or not Path(binary).is_file():
            self.skipTest('set LINKSNAP1_HARNESS to the built host test binary of the fork (tools/test-q1n1-sp11-payload-linksnap1.c)')
        done = subprocess.run([binary, '--page'], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        page = parse.parse_page(done.stdout)
        self.assertEqual((page.lines, page.end['LOADS']), (33, 100))


if __name__ == '__main__':
    unittest.main()
