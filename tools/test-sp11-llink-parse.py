#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests of tools/sp11_llink_parse.py: a real page (the payload under QEMU's EDK2 against QEMU's xHC and a USB device: the lines are the payload's own, the words are QEMU's, not the unit's),
the pages of the other outcomes built from it, and pages that must be refused (a missing witness, a code that disagrees, a reset without R/S, lines out of order or invented).
    python3 tools/test-sp11-llink-parse.py
Writes nothing. Hardware: NOT RUN."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_llink_parse as p  # noqa: E402

P = p.PREFIX
HEAD = ['U1 ID=0X0 CAPL=0X40 VER=0X100 HCS1=0X2001040 HCS2=0XF HCC1=0X87001', 'U1 CMD=0X0 STS=0X9:HCH.EINT DCBAAP=0X5EFA7000 SCRATCH=0 CSZ=32',
        'U1 PORTS P1=0X2A0:RXDET P2=0X603:CCS.PED.U0.FS', 'SMMU STREAM=0X1460 MATCH=NONE', 'SMMU0 GFSR=0X0',
        'WITNESS PSCI_RESET=OK ARENA=2 PAGES=3 RESET_AFTER_RS=30..75 S', 'NEXT SMMU S2CR4 BYPASS AFTER 8 S', 'SMMU FIX=NONE RC=41']
RUN = ['NEXT ARENA 2 STACK 0X5C133000 PAGES 3 AFTER 3 S', 'NEXT RESET AFTER 3 S', 'NEXT PROGRAM AFTER 3 S', 'NEXT RUN AFTER 8 S', 'NEXT NOOP AFTER 2 S',
       'RS ARENA=2 NOOP_OK STAGE=NOOP CC=1 STS=0X8:EINT EV=1 PSC=0 SMMU=SAME', 'BEACON GFSR=0X0']
LINK = ['PORT P1 0X202A0:RXDET', 'PORT P2 0X206E1:CCS.POLL.FS', 'NEXT PORT RESET P2 AFTER 3 S', 'PORT P2 0X220603:CCS.PED.U0.FS', 'NEXT ENUMERATE P2 AFTER 3 S',
        'DEV P2 USB=0X110 CLASS=0X9 MPS0=8 VID=0X0 PID=0X0']
CODE3 = HEAD + RUN + LINK + ['VERDICT NOOP_OK ARENA=2 CODE=3 ENUMERATED', 'RESET CODE=3 AFTER=67 S FIX=NONE STORES=29 LOADS=40']
CODE1 = HEAD + RUN + ['VERDICT NOOP_OK ARENA=2 CODE=1 NOOP', 'RESET CODE=1 AFTER=33 S FIX=NONE STORES=16 LOADS=115']


def page(lines, noise=True):
    body = [P + line for line in lines]
    return '\n'.join((['PAYLOAD CALL 1 ABCD', 'WTAB ATTR SMR4 DEVICE'] if noise else []) + body + (['UPTIME 5 S'] if noise else [])) + '\n'


class Real(unittest.TestCase):
    def test_a_whole_page_is_read_and_the_other_lines_are_ignored(self):
        parsed = p.parse_page(page(CODE3))
        self.assertEqual((parsed['code'], parsed['fix'], parsed['controller'], parsed['arena']), (3, 'NONE', 1, 2))
        self.assertEqual(parsed['device'], {'port': 2, 'usb': 0x110, 'cls': 9, 'mps0': 8, 'vid': 0, 'pid': 0, 'mac_gadget': False})
        self.assertEqual(parsed['reset_after_s'], 67)
        self.assertEqual(p.parse_page(page(CODE1))['code'], 1)

    def test_the_reading_names_the_code_and_reads_a_dark_restart(self):
        self.assertIn('code 3 (ENUMERATED)', p.reading(p.parse_page(page(CODE3)))[0])
        for code in range(4):
            for extra in (p.L_MIN, p.L_MAX):
                self.assertEqual(p.read_dark(30 + 15 * code + extra), code)
        self.assertIsNone(p.read_dark(44))
        self.assertIsNone(p.read_dark(20))
        self.assertIn('in no window', p.reading(p.parse_page(page(CODE1)), 44)[1])

    def test_a_page_that_stops_is_read_only_with_partial_and_says_where(self):
        stopped = HEAD + RUN[:4]
        with self.assertRaises(p.PageError):
            p.parse_page(page(stopped))
        parsed = p.parse_page(page(stopped), partial=True)
        self.assertEqual(parsed['last_line'], 'NEXT RUN AFTER 8 S')
        self.assertIn('page stops after: NEXT RUN AFTER 8 S', p.reading(parsed)[0])

    def test_the_refusal_pages_and_the_fix_pages_are_read(self):
        refused = ['VERDICT REFUSED=NO_WTAB_RUNNER']
        self.assertEqual(p.parse_page(page(refused))['by']['VERDICT'], ['VERDICT REFUSED=NO_WTAB_RUNNER'])
        with self.assertRaises(p.PageError):
            p.parse_page(page(['SMMU0 GFSR=0X0', 'VERDICT REFUSED=NO_WITNESS']))     # a refusal after reads must start with the identity
        short = HEAD[:3] + ['SMMU STREAM=0X1420 SMR=3 TRANS CB=3 NCB=0X5F', 'SMMU0 GFSR=0X0 FSR=0X400 FAR=0X1 FSYNR0=0X2',
                            'WITNESS PSCI_RESET=MISSING ARENA=2 PAGES=3 RESET_AFTER_RS=30..75 S', 'VERDICT REFUSED=NO_WITNESS']
        self.assertEqual(p.parse_page(page(short))['smmu'], {'stream': 0x1420, 'entry': 3, 'type': 'TRANS', 'bank': 3})
        applied = [line.replace('SMMU FIX=NONE RC=41', 'SMMU FIX=APPLIED S2CR4=0X10003') for line in CODE1]
        self.assertEqual((p.parse_page(page(applied))['fix'], p.parse_page(page(applied))['s2cr']), ('APPLIED', 0x10003))
        stopped = HEAD[:7] + ['SMMU FIX=STOPPED RC=45', 'VERDICT STOPPED=SMMU_FIX WHY=45']
        self.assertEqual(p.parse_page(page(stopped))['fix'], 'STOPPED')


class Refused(unittest.TestCase):
    def refuse(self, lines, reason):
        with self.assertRaisesRegex(p.PageError, reason):
            p.parse_page(page(lines))

    def test_pages_that_do_not_add_up(self):
        self.refuse([l.replace('PSCI_RESET=OK', 'PSCI_RESET=MISSING') for l in CODE3], 'without a witness')
        self.refuse([l for l in CODE3 if not l.startswith('WITNESS')], 'without a witness')
        self.refuse([l.replace('CODE=3 ENUMERATED', 'CODE=2 ENUMERATED') for l in CODE3], 'differ')
        self.refuse([l.replace('RESET CODE=3', 'RESET CODE=1') for l in CODE3], 'another code')
        self.refuse([l for l in CODE3 if not l.startswith('NEXT RUN')] + [], 'out of order|without|no Op|No Op')
        self.refuse([l for l in CODE3 if not l.startswith('DEV')], 'code 3 without a device')
        self.refuse([l for l in CODE1 if not l.startswith('RESET CODE')], 'no RESET line')
        self.refuse(CODE1[:-2] + ['DEV P1 USB=0X200 CLASS=0X0 MPS0=64 VID=0X5AC PID=0X1905 MAC_GADGET'] + CODE1[-2:], 'out of order|below 3')
        self.refuse(HEAD[:6] + ['NEXT RUN AFTER 8 S'] + HEAD[6:], 'out of order')

    def test_a_reordered_repeated_or_invented_line(self):
        swapped = list(CODE3)
        swapped[9], swapped[10] = swapped[10], swapped[9]
        self.refuse(swapped, 'out of order')
        self.refuse(CODE3[:11] + [CODE3[10]] + CODE3[11:], 'repeated')
        self.refuse(CODE3 + ['INVENTED LINE'], "not the payload's")
        self.refuse(CODE3[:2] + ['U1 ID=0X0 CAPL=0X40 VER=0X100 HCS1=0X1 HCS2=0X2 HCC1=0X3'] + CODE3[2:], 'out of order')
        with self.assertRaises(p.PageError):
            p.parse_page('no payload line here\n')


if __name__ == '__main__':
    sys.exit(0 if unittest.main(verbosity=1, exit=False).result.wasSuccessful() else 1)
