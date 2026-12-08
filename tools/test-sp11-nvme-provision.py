#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Host-first unit tests for tools/sp11-nvme-provision.py (positive + negative fault cases)."""
import importlib.util
import json
import struct
import unittest
import uuid
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('sp11_nvme_provision', ROOT / 'tools' / 'sp11-nvme-provision.py')
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MOD)


def make_synthetic_gpt(plan: dict) -> tuple[bytes, bytes]:
    disk_guid = uuid.UUID(plan['disk']['gpt_guid'])
    nsze = plan['disk']['bytes'] // 512
    entries = bytearray(128 * 128)
    for p in plan['protected']:
        struct.pack_into(
            '<16s16sQQQ72s', entries, p['index'] * 128,
            uuid.UUID(p['type']).bytes_le, uuid.UUID(p['guid']).bytes_le,
            p['first_lba'], p['last_lba'], p['attributes'],
            p['name'].encode('utf-16le'),
        )
    acrc = zlib.crc32(entries) & 0xFFFFFFFF
    hdr = bytearray(512)
    struct.pack_into(
        '<8sIIIIQQQQ16sQIII', hdr, 0,
        b'EFI PART', 0x10000, 92, 0, 0, 1, nsze - 1,
        plan['disk']['first_usable'], plan['disk']['last_usable'],
        disk_guid.bytes_le, 2, 128, 128, acrc,
    )
    struct.pack_into('<I', hdr, 16, zlib.crc32(hdr[:92]) & 0xFFFFFFFF)
    return bytes(hdr), bytes(entries)


SAMPLE_PLAN = {
    'disk': {
        'bytes': 2000409264 * 512,
        'block': 512,
        'gpt_guid': '2f15b9ed-d4c1-4eae-a34b-9d416527102f',
        'first_usable': 34,
        'last_usable': 2000409230,
    },
    'protected': [
        {'index': 0, 'type': 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b', 'guid': '5d8bd556-72cb-4f5b-a2bb-466fa6dd869d',
         'first_lba': 2048, 'last_lba': 534527, 'attributes': 0, 'name': 'EFI system partition'},
        {'index': 2, 'type': 'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7', 'guid': '4ed85b6d-9ae8-4306-bc3a-f96269f16eac',
         'first_lba': 567296, 'last_lba': 1453819903, 'attributes': 0, 'name': 'Basic data partition'},
        {'index': 3, 'type': 'de94bba4-06d1-4d40-a16a-bfd50179d6ac', 'guid': 'c53cf44c-ccdf-4620-94c9-32b7d0df936d',
         'first_lba': 1997885440, 'last_lba': 2000408575, 'attributes': 0x8000000000000001, 'name': 'Basic data partition'},
    ],
    'new': {
        'expected_index': 4,
        'type': 'af494c0f-7849-4186-8d2c-9b05cf6ab8b8',
        'name': 'Snapintosh macOS',
        'first_lba': 1453821952,
        'last_lba': 1997883391,
        'bytes': (1997883391 - 1453821952 + 1) * 512,
        'guard_bytes': 1048576,
    },
}


class TestSP11NvmeProvision(unittest.TestCase):
    def test_lba_guard_allows_window_and_refuses_protected_and_guards(self):
        allowed = [(1453821952, 1997883391)]
        protected = [(p['first_lba'], p['last_lba']) for p in SAMPLE_PLAN['protected']]
        MOD.check_lba_allowed(1453821952, 256, allowed, protected)
        MOD.check_lba_allowed(1997883391 - 7, 8, allowed, protected)
        # 1 LBA before window (inside guard band!) -> REFUSED
        with self.assertRaises(MOD.Refused):
            MOD.check_lba_allowed(1453821951, 8, allowed, protected)
        # 1 LBA past window -> REFUSED
        with self.assertRaises(MOD.Refused):
            MOD.check_lba_allowed(1997883390, 3, allowed, protected)
        # Overlapping Windows C: -> REFUSED even if erroneously placed in allowed
        with self.assertRaises(MOD.Refused):
            MOD.check_lba_allowed(1453819903, 1, [(0, 2000000000)], protected)
        # Zero/negative counts -> REFUSED
        with self.assertRaises(MOD.Refused):
            MOD.check_lba_allowed(1453821952, 0, allowed, protected)

    def test_build_gpt_entry5_preserves_protected_and_validates_crcs(self):
        ph, pe = make_synthetic_gpt(SAMPLE_PLAN)
        gid = uuid.UUID('11111111-2222-4333-8444-555555555555')
        nph, npe, nbe, nbh = MOD.build_gpt_with_entry5(ph, pe, SAMPLE_PLAN, gid)
        self.assertEqual(npe, nbe)
        # Protected slots 0..3 byte-identical!
        self.assertEqual(npe[:4 * 128], pe[:4 * 128])
        # Slot 4 matches plan + gid
        e4 = npe[4 * 128:5 * 128]
        self.assertEqual(str(uuid.UUID(bytes_le=e4[0:16])), SAMPLE_PLAN['new']['type'])
        self.assertEqual(uuid.UUID(bytes_le=e4[16:32]), gid)
        self.assertEqual(struct.unpack_from('<QQ', e4, 32), (1453821952, 1997883391))
        # Header CRCs valid
        for h in (nph, nbh):
            got = struct.unpack_from('<I', h, 16)[0]
            tmp = bytearray(h[:92]); struct.pack_into('<I', tmp, 16, 0)
            self.assertEqual(got, zlib.crc32(tmp) & 0xFFFFFFFF)
            self.assertEqual(struct.unpack_from('<I', h, 88)[0], zlib.crc32(npe) & 0xFFFFFFFF)

    def test_build_gpt_refuses_corrupt_crc_or_occupied_slot_or_guard_violation(self):
        ph, pe = make_synthetic_gpt(SAMPLE_PLAN)
        gid = uuid.uuid4()
        # Corrupt entry CRC
        bad_pe = bytearray(pe); bad_pe[0] ^= 1
        with self.assertRaises(MOD.Refused):
            MOD.build_gpt_with_entry5(ph, bytes(bad_pe), SAMPLE_PLAN, gid)
        # Occupied slot 4 with unrelated partition
        plan_occ = json.loads(json.dumps(SAMPLE_PLAN))
        occ_pe = bytearray(pe)
        struct.pack_into('<16s16sQQQ', occ_pe, 4 * 128, uuid.uuid4().bytes_le, uuid.uuid4().bytes_le, 1500000000, 1600000000, 0)
        occ_ph = bytearray(ph)
        struct.pack_into('<I', occ_ph, 88, zlib.crc32(occ_pe) & 0xFFFFFFFF)
        struct.pack_into('<I', occ_ph, 16, 0)
        struct.pack_into('<I', occ_ph, 16, zlib.crc32(occ_ph[:92]) & 0xFFFFFFFF)
        with self.assertRaises(MOD.Refused):
            MOD.build_gpt_with_entry5(bytes(occ_ph), bytes(occ_pe), plan_occ, gid)
        # Guard violation (first_lba only 100 LBAs past Windows C:)
        bad_plan = json.loads(json.dumps(SAMPLE_PLAN))
        bad_plan['new']['first_lba'] = 1453819903 + 100
        with self.assertRaises(MOD.Refused):
            MOD.build_gpt_with_entry5(ph, pe, bad_plan, gid)

    def test_build_snapwin_header_valid_and_negative(self):
        gid = uuid.uuid4()
        hdr = MOD.build_snapwin_header(
            gid, 1453821952, 1997883391,
            1025 * MOD.MIB, 1025 * MOD.MIB, 'aa' * 32,
            1800 * MOD.MIB, 'bb' * 32, 'cc' * 32, '2026-12-08T00:00:00Z',
        )
        self.assertEqual(len(hdr), 4096)
        self.assertEqual(hdr[:8], b'SNAPWIN1')
        self.assertEqual(struct.unpack_from('<I', hdr, 4092)[0], zlib.crc32(hdr[:4092]) & 0xFFFFFFFF)
        # Unaligned container size refused
        with self.assertRaises(MOD.Refused):
            MOD.build_snapwin_header(
                gid, 1453821952, 1997883391,
                1025 * MOD.MIB, 1025 * MOD.MIB, 'aa' * 32,
                1000, 'bb' * 32, 'cc' * 32,
            )


if __name__ == '__main__':
    unittest.main()
