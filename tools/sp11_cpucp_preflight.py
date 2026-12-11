#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fail-closed CPUCP SCMI preflight for Surface Pro 11 live boots.

This path intentionally does not touch SAM, fan profiles, thermal sensors,
 performance limits, or boost levels. It verifies the firmware-described
 fastchannels, parks all three X1E80100 NCC domains at OPP 1 (806.4 MHz)
 through standard PERF_LEVEL_SET, and refuses to launch if LEVEL_GET does not
 publish that floor.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import struct
import time
from typing import Any, Protocol


TRANSPORT = dict(
    tx=0x18830000,
    rx=0x17430000,
    shmem=0x18b4e000,
    notify=0x18b4e200,
    size=0x200,
    channel=0,
    intid=60,
    rx_clear=True,
)
LEVEL_SET = tuple((0x18830154, 0x1883015C, 0x18830164))
LEVEL_GET = tuple((0x17430118, 0x17430120, 0x17430128))
DOMAIN_NAMES = ('NCC0', 'NCC1', 'NCC2')
DOMAIN_LEVEL_COUNTS = (13, 16, 16)
FLOOR_LEVEL = 1
FLOOR_KHZ = 806400
PERF_LEVEL_SET = 7
PERF_DOMAIN_ATTRIBUTES = 3
PERF_DESCRIBE_LEVELS = 4
SET_LEVEL = 1 << 30
FASTCHANNELS = 1 << 27
LEVEL_INDEXING = 1 << 25


class Refused(RuntimeError):
    """The CPUCP control path is not proven."""


class Proxy(Protocol):
    def bootinfo(self) -> dict[str, Any]: ...
    def read32(self, address: int) -> int: ...
    def read64(self, address: int) -> int: ...
    def write32(self, address: int, value: int) -> None: ...
    def write64(self, address: int, value: int) -> None: ...
    def writemem(self, address: int, data: bytes | bytearray) -> None: ...
    def flush_code(self, address: int, size: int) -> None: ...
    def call(self, address: int, argument: int, *, timeout: int = 2) -> int: ...
    def get_exc_count(self) -> int: ...


def monitor_requires_preflight(monitor: str | Path) -> bool:
    flags_path = Path(monitor).parent / 'flags.json'
    if not flags_path.is_file():
        return False
    try:
        record = json.loads(flags_path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise Refused(f'cannot read monitor flags metadata {flags_path}: {error}') from error
    return '-DSNAP_CPU_DVFS=1' in record.get('flags', ())


def _load_scmi_tool(root: Path):
    path = root / 'tools' / 'a16-cpu-perf.py'
    spec = importlib.util.spec_from_file_location('_snap_cpucp_scmi', path)
    if spec is None or spec.loader is None:
        raise Refused(f'cannot load SCMI helper from {path}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _ProxyAccess:
    def __init__(self, proxy: Proxy, scmi_tool, barrier_pa: int):
        self.proxy = proxy
        self.scmi_tool = scmi_tool
        self.barrier_pa = barrier_pa
        self.mmio_writes: list[tuple[str, str, int]] = []

    def check(self, what: str) -> None:
        if self.proxy.get_exc_count() or getattr(self.proxy, 'exceptions', ()):
            raise Refused(f'q1n1 exception during {what}')

    def cached(self, _address: int) -> bool:
        return False

    def read32(self, address: int) -> int:
        value = self.proxy.read32(address)
        self.check(f'read32 {address:#x}')
        return value

    def read64(self, address: int) -> int:
        value = self.proxy.read64(address)
        self.check(f'read64 {address:#x}')
        return value

    def write32(self, address: int, value: int) -> None:
        self.proxy.write32(address, value)
        self.check(f'write32 {address:#x}')

    def mmio_write(self, address: int, value: int, width: int) -> None:
        allowed = (self.scmi_tool.doorbell(TRANSPORT), self.scmi_tool.rx(TRANSPORT, 'clear'))
        if address not in allowed:
            raise Refused(f'unexpected SCMI MMIO write to {address:#x}')
        self.mmio_writes.append((hex(address), hex(value), width))
        if width == 32:
            self.proxy.write32(address, value)
        elif width == 64:
            self.proxy.write64(address, value)
        else:
            raise Refused(f'unsupported MMIO width {width}')
        self.check(f'SCMI MMIO write {address:#x}')

    def sync(self, _address: int, _length: int, _operation: int) -> None:
        if self.proxy.call(self.barrier_pa, 0, timeout=2) != 0:
            raise Refused('EL2 ordering barrier did not return zero')


class CpuCpClient:
    def __init__(self, proxy: Proxy, scmi_tool, barrier_pa: int, timeout_s: float):
        self.access = _ProxyAccess(proxy, scmi_tool, barrier_pa)
        self.channel = scmi_tool.Channel(
            self.access,
            TRANSPORT,
            timeout=timeout_s,
            clock=time.monotonic,
            sleep=time.sleep,
        )
        self.scmi = scmi_tool.Scmi(self.channel)
        self.proxy = proxy
        self.tool = scmi_tool

    def identity(self) -> tuple[dict[str, Any], dict[str, Any]]:
        base = self.scmi.base()
        perf = self.scmi.perf()
        return base, perf

    def domain(self, domain: int) -> dict[str, Any]:
        attributes = self.channel.xfer(self.tool.PERF, PERF_DOMAIN_ATTRIBUTES, [domain], rx_words=8)
        levels: list[dict[str, int]] = []
        while True:
            words = self.channel.xfer(
                self.tool.PERF,
                PERF_DESCRIBE_LEVELS,
                [domain, len(levels)],
                rx_words=1 + 16 * 5,
            )
            returned, remaining = words[0] & 0xFFFF, words[0] >> 16
            if not returned or len(words) < 1 + returned * 5:
                raise Refused(f'NCC{domain}: truncated PERF_DESCRIBE_LEVELS')
            for i in range(returned):
                entry = words[1 + 5 * i:1 + 5 * (i + 1)]
                levels.append(dict(index=entry[4], indicative_khz=entry[3], perf=entry[0]))
            if not remaining:
                break
        flags = attributes[0]
        return dict(
            domain=domain,
            flags=flags,
            name=self.tool.text(attributes[4:8]),
            sustained_khz=attributes[2],
            sustained_level=attributes[3],
            levels=levels,
            level_set=self.scmi.describe_fc(domain, 'level_set'),
            level_get=self.scmi.describe_fc(domain, 'level_get'),
        )

    def set_level(self, domain: int, level: int) -> None:
        self.channel.xfer(self.tool.PERF, PERF_LEVEL_SET, [domain, level])

    def get_level(self, domain: int) -> int:
        return self.proxy.read32(LEVEL_GET[domain])


class PreflightClient(Protocol):
    def identity(self) -> tuple[dict[str, Any], dict[str, Any]]: ...
    def domain(self, domain: int) -> dict[str, Any]: ...
    def set_level(self, domain: int, level: int) -> None: ...
    def get_level(self, domain: int) -> int: ...


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise Refused(message)


def run_preflight(
    client: PreflightClient,
    *,
    clock=time.monotonic,
    sleep=time.sleep,
    publish_timeout_s: float = 0.5,
) -> dict[str, Any]:
    base, perf = client.identity()
    _require(base.get('vendor', '').lower().startswith('qualcomm'), f"unexpected SCMI vendor {base.get('vendor')!r}")
    _require('0x13' in base.get('protocol_ids', ()), 'SCMI performance protocol 0x13 is unavailable')
    _require(perf.get('v4') and perf.get('domains') == 3, f'unexpected CPUCP PERF shape: {perf}')

    domains = []
    for d in range(3):
        info = client.domain(d)
        flags = int(info['flags'])
        _require(info.get('name') == DOMAIN_NAMES[d], f"domain {d} name is {info.get('name')!r}")
        _require(bool(flags & SET_LEVEL), f'{DOMAIN_NAMES[d]} rejects PERF_LEVEL_SET')
        _require(bool(flags & FASTCHANNELS), f'{DOMAIN_NAMES[d]} has no fastchannels')
        _require(bool(flags & LEVEL_INDEXING), f'{DOMAIN_NAMES[d]} is not in level-index mode')
        levels = info.get('levels', ())
        _require(len(levels) == DOMAIN_LEVEL_COUNTS[d], f'{DOMAIN_NAMES[d]} has an unexpected OPP table size')
        floor = next((level for level in levels if level.get('index') == FLOOR_LEVEL), None)
        _require(floor is not None and floor.get('indicative_khz') == FLOOR_KHZ,
                 f'{DOMAIN_NAMES[d]} OPP 1 is not 806.4 MHz')
        for name, expected in (('level_set', LEVEL_SET[d]), ('level_get', LEVEL_GET[d])):
            fc = info.get(name, {})
            _require(not fc.get('error'), f"{DOMAIN_NAMES[d]} {name}: {fc.get('error')}")
            _require(fc.get('addr') == hex(expected) and fc.get('size') == 4 and not fc.get('doorbell'),
                     f'{DOMAIN_NAMES[d]} {name} fastchannel does not match {expected:#x}/4-byte/no-doorbell')
        domains.append(info)

    for d in range(3):
        client.set_level(d, FLOOR_LEVEL)

    deadline = clock() + publish_timeout_s
    published = [client.get_level(d) for d in range(3)]
    while published != [FLOOR_LEVEL] * 3 and clock() < deadline:
        sleep(0.01)
        published = [client.get_level(d) for d in range(3)]
    _require(published == [FLOOR_LEVEL] * 3,
             f'CPUCP did not publish floor fastchannels: got {published}, expected [1, 1, 1]')
    return dict(
        vendor=base['vendor'],
        implementation=base.get('implementation'),
        perf_version=perf.get('version'),
        domains=[dict(name=info['name'], levels=len(info['levels'])) for info in domains],
        published_level=published,
    )


def preflight(proxy: Proxy, root: Path, *, timeout_s: float = 0.2) -> dict[str, Any]:
    scmi_tool = _load_scmi_tool(root)
    info = proxy.bootinfo()
    stage_base, stage_size = int(info['stage_base']), int(info['stage_size'])
    if stage_size < 0x1000:
        raise Refused(f'q1n1 stage is too small for the ordering stub ({stage_size:#x})')
    barrier_pa = (stage_base + stage_size - 0x1000) & ~0xFFF
    # DSB SY; RET. q1n1's proxy calls execute with the MMIO stores completed.
    proxy.writemem(barrier_pa, struct.pack('<2I', 0xD5033F9F, 0xD65F03C0))
    proxy.flush_code(barrier_pa, 8)
    client = CpuCpClient(proxy, scmi_tool, barrier_pa, timeout_s)
    record = run_preflight(client)
    record['mmio_writes'] = [address for address, _value, _width in client.access.mmio_writes]
    return record
