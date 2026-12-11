#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import sp11_cpucp_preflight as preflight


class FakeClient:
    def __init__(self, publish=True, *, vendor='Qualcomm', domains=3):
        self.publish = publish
        self.vendor = vendor
        self.domain_count = domains
        self.sets: list[tuple[int, int]] = []
        self.gets = [0, 0, 0]

    def identity(self):
        return (
            dict(vendor=self.vendor, protocol_ids=['0x13'], implementation='0x20000'),
            dict(version='0x40000', v4=True, domains=self.domain_count, power_flags='0x2'),
        )

    def domain(self, domain):
        levels_count = preflight.DOMAIN_LEVEL_COUNTS[domain]
        levels = [dict(index=i, indicative_khz=710400 if i == 0 else 806400 if i == 1 else 3417600, perf=i)
                  for i in range(levels_count)]
        return dict(
            domain=domain,
            flags=preflight.SET_LEVEL | preflight.FASTCHANNELS | preflight.LEVEL_INDEXING,
            name=preflight.DOMAIN_NAMES[domain],
            sustained_khz=3417600,
            sustained_level=12 if domain == 0 else 14,
            levels=levels,
            level_set=dict(addr=hex(preflight.LEVEL_SET[domain]), size=4, doorbell=False),
            level_get=dict(addr=hex(preflight.LEVEL_GET[domain]), size=4, doorbell=False),
        )

    def set_level(self, domain, level):
        self.sets.append((domain, level))
        if self.publish:
            self.gets[domain] = level

    def get_level(self, domain):
        return self.gets[domain]


class CpuCpPreflightTests(unittest.TestCase):
    def test_success_parks_all_domains_at_floor(self):
        client = FakeClient()
        record = preflight.run_preflight(client, publish_timeout_s=0)
        self.assertEqual(client.sets, [(0, 1), (1, 1), (2, 1)])
        self.assertEqual(record['published_level'], [1, 1, 1])

    def test_unpublished_fastchannels_refuse(self):
        client = FakeClient(publish=False)
        with self.assertRaisesRegex(preflight.Refused, 'did not publish floor'):
            preflight.run_preflight(client, publish_timeout_s=0)
        self.assertEqual(client.sets, [(0, 1), (1, 1), (2, 1)])

    def test_wrong_vendor_refuses_before_level_set(self):
        client = FakeClient(vendor='Other')
        with self.assertRaisesRegex(preflight.Refused, 'vendor'):
            preflight.run_preflight(client, publish_timeout_s=0)
        self.assertEqual(client.sets, [])

    def test_wrong_fastchannel_address_refuses_before_level_set(self):
        client = FakeClient()
        original = client.domain

        def bad_domain(domain):
            result = original(domain)
            if domain == 2:
                result['level_get']['addr'] = '0x0'
            return result

        client.domain = bad_domain
        with self.assertRaisesRegex(preflight.Refused, 'fastchannel'):
            preflight.run_preflight(client, publish_timeout_s=0)
        self.assertEqual(client.sets, [])

    def test_wrong_domain_count_refuses(self):
        with self.assertRaisesRegex(preflight.Refused, 'PERF shape'):
            preflight.run_preflight(FakeClient(domains=2), publish_timeout_s=0)

    def test_monitor_flag_detection_reads_adjacent_record(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            monitor = Path(directory) / 'xnuboot.bin'
            (Path(directory) / 'flags.json').write_text('{"flags":["-DSNAP_CPU_DVFS=1"]}')
            self.assertTrue(preflight.monitor_requires_preflight(monitor))
            (Path(directory) / 'flags.json').write_text('{"flags":[]}')
            self.assertFalse(preflight.monitor_requires_preflight(monitor))

            (Path(directory) / 'flags.json').write_text('{')
            with self.assertRaisesRegex(preflight.Refused, 'monitor flags metadata'):
                preflight.monitor_requires_preflight(monitor)


if __name__ == '__main__':
    unittest.main()
