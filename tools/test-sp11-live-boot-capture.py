#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Host test for sp11-live-boot's same-session framebuffer capture."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
Q1N1 = Path(os.environ.get('Q1N1_SP11_TREE', str(ROOT.parent / 'q1n1')))
for path in (Q1N1 / 'tools', ROOT / 'probes', ROOT / 'tools'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


class FakeProxy:
    def __init__(self, base: int, data: bytes):
        self.base = base
        self.data = data
        self.reads: list[tuple[int, int]] = []

    def readmem(self, address: int, size: int) -> bytes:
        self.reads.append((address, size))
        start = address - self.base
        return self.data[start:start + size]


class CapturePanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = importlib.util.spec_from_file_location(
            'sp11_live_boot', ROOT / 'tools/sp11-live-boot.py'
        )
        if cls.spec is None or cls.spec.loader is None:
            raise RuntimeError('cannot load sp11-live-boot.py')
        cls.module = importlib.util.module_from_spec(cls.spec)
        cls.spec.loader.exec_module(cls.module)

    def test_bgrx_rows_with_stride_padding_are_saved_without_modification(self) -> None:
        from PIL import Image

        pixels = bytes([
            0x00, 0x00, 0xFF, 0xFF, 0x00, 0x80, 0x00, 0xFF,
            0x11, 0x22, 0x33, 0x44,
            0xFF, 0xFF, 0xFF, 0xFF, 0x40, 0x80, 0xC0, 0xFF,
            0x55, 0x66, 0x77, 0x88,
        ])
        proxy = FakeProxy(0xE4800000, pixels)
        info = {
            'fb_base': proxy.base,
            'fb_width': 2,
            'fb_height': 2,
            'fb_stride': 3,
            'fb_format': 1,
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'panel.png'
            result = self.module.capture_panel(proxy, info, output)
            image = Image.open(output).convert('RGB')
            self.assertEqual(image.size, (2, 2))
            self.assertEqual(
                image.tobytes(),
                bytes([
                    255, 0, 0, 0, 128, 0,
                    255, 255, 255, 192, 128, 64,
                ]),
            )
        self.assertEqual(result['bytes'], len(pixels))
        self.assertEqual(proxy.reads, [(proxy.base, len(pixels))])

    def test_refuses_unknown_pixel_format_before_reading(self) -> None:
        proxy = FakeProxy(0xE4800000, b'')
        with self.assertRaisesRegex(RuntimeError, 'unsupported framebuffer format'):
            self.module.capture_panel(
                proxy,
                {
                    'fb_base': proxy.base,
                    'fb_width': 1,
                    'fb_height': 1,
                    'fb_stride': 1,
                    'fb_format': 2,
                },
                Path('/tmp/refused.png'),
            )
        self.assertEqual(proxy.reads, [])

    def test_empty_syscfg_v2_blob_matches_mobilegestalt_header(self) -> None:
        import struct

        blob = self.module.empty_syscfg_v2_blob()
        self.assertEqual(len(blob), 24)
        magic, size, max_size, ver, reserved, count = struct.unpack('<6I', blob)
        self.assertEqual(magic, 0x53436667)  # 'SCfg' LE
        self.assertEqual(size, 24)
        self.assertEqual(max_size, 24)
        self.assertEqual(ver, 0x00020000)
        self.assertEqual(reserved, 0)
        self.assertEqual(count, 0)


if __name__ == '__main__':
    unittest.main()
