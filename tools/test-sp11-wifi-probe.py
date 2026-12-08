#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Host unit tests for tools/sp11-wifi-probe.py (no hardware required)."""
from __future__ import annotations

import importlib.util
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('sp11_wifi_probe', ROOT / 'tools/sp11-wifi-probe.py')
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MOD)


class SP11WifiProbeTests(unittest.TestCase):
    def test_gates_ok_enforces_all_four_bits(self):
        self.assertTrue(MOD.gates_ok(0x80000000, 0x80000000, 0x00000000, 0x00000000))
        self.assertFalse(MOD.gates_ok(0x00000000, 0x80000000, 0x00000000, 0x00000000))
        self.assertFalse(MOD.gates_ok(0x80000000, 0x00000000, 0x00000000, 0x00000000))
        self.assertFalse(MOD.gates_ok(0x80000000, 0x80000000, 0x80000000, 0x00000000))
        self.assertFalse(MOD.gates_ok(0x80000000, 0x80000000, 0x00000000, 0x80000000))

    def test_qmi_tlv_roundtrip_and_rejection(self):
        wire = MOD.qmi_tlv(0x02, b'\x00\x00\x00\x00') + MOD.qmi_tlv(0x10, struct.pack('<II', 2, 4))
        parsed = MOD.parse_qmi_tlvs(wire)
        self.assertEqual(parsed[0x02], b'\x00\x00\x00\x00')
        self.assertEqual(struct.unpack('<II', parsed[0x10]), (2, 4))
        with self.assertRaises(ValueError):
            MOD.parse_qmi_tlvs(wire[:-1])
        with self.assertRaises(ValueError):
            MOD.parse_qmi_tlvs(b'\x01\x02')

    def test_qrtr_v1_frame_pads_to_4_bytes(self):
        f = MOD.qrtr_v1_frame(1, 1, 100, 7, 1, b'\x01\x02\x03', confirm=1)
        self.assertEqual(len(f), 36)
        hdr = struct.unpack_from('<8I', f, 0)
        self.assertEqual(hdr, (1, 1, 1, 100, 1, 3, 7, 1))
        self.assertEqual(f[32:], b'\x01\x02\x03\x00')

    def test_bdf_segments_chunking_and_end_flag(self):
        segs = MOD.build_bdf_segments(b'A' * 13000, board_id=255, bdf_type=4, max_chunk=6144)
        self.assertEqual(len(segs), 3)
        t0, t2 = MOD.parse_qmi_tlvs(segs[0]), MOD.parse_qmi_tlvs(segs[2])
        self.assertEqual(t0[0x14], b'\x00')
        self.assertEqual(t2[0x14], b'\x01')
        self.assertEqual(t2[0x15], b'\x04')
        self.assertEqual(struct.unpack('<I', t0[0x11])[0], 13000)
        self.assertEqual(struct.unpack('<I', t2[0x11])[0], 13000 - 2 * 6144)
        with self.assertRaises(ValueError):
            MOD.build_bdf_segments(b'', 255, 4)


if __name__ == '__main__':
    unittest.main()
