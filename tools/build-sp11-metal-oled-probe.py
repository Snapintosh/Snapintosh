#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build, sign, and host-verify the SP11 2880x1920 Metal OLED probe + trust additions.

Compiles tools/sp11-metal-oled-probe.m for arm64e (macOS 27.0), ad-hoc signs it,
extracts CDHashes for the probe and the supplied A7XX AdrenoMetal.bundle (plus
libAdrenoCompiler.dylib if present), writes trust-additions.json (compatible with
probes/trustcache.py & tools/augment-trust-cache.py), emits both an installed-OS
LaunchDaemon plist and a BaseSystem single-user staging script, and runs the
probe in --host-reference mode on this Mac to validate Metal clear + IOSurface
readback + 2880x1920 composition.

Host-only; never touches hardware, /dev/cu.usbmodem*, /Volumes/*, or sudo.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'tools/sp11-metal-oled-probe.m'


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def codesign_cdhash(path: Path) -> str:
    proc = subprocess.run(
        ['codesign', '-d', '--verbose=4', str(path)],
        capture_output=True, text=True, check=False,
    )
    out = proc.stdout + proc.stderr
    if proc.returncode != 0:
        raise RuntimeError(f'codesign inspect failed for {path}:\n{out}')
    matches = re.findall(r'^CDHash=([0-9a-f]{40})$', out, re.M)
    if len(matches) != 1:
        raise RuntimeError(f'expected 1 CDHash for {path}, got {matches}:\n{out}')
    return matches[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bundle', type=Path, required=True, help='path to built A7XX AdrenoMetal.bundle')
    ap.add_argument('--output', type=Path, required=True, help='new output directory under build/')
    ap.add_argument('--firmware', type=Path, default=None, help='optional j700ap firmware dir to test trust-cache augmentation')
    ap.add_argument('--skip-host-run', action='store_true', help='build and sign only; skip --host-reference run')
    args = ap.parse_args(argv)

    bundle = args.bundle.resolve()
    bundle_bin = bundle / 'Contents/MacOS/AdrenoMetal'
    if not bundle_bin.is_file():
        raise SystemExit(f'AdrenoMetal executable not found at {bundle_bin}')
    subprocess.run(['codesign', '--verify', '--strict', str(bundle)], check=True)

    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    binary = out / 'sp11-metal-oled-probe'

    compile_cmd = [
        'xcrun', 'clang',
        '-arch', 'arm64e',
        '-mmacosx-version-min=27.0',
        '-fobjc-arc', '-fobjc-arc-exceptions',
        '-O2', '-Wall', '-Wextra', '-Werror',
        '-Wno-deprecated-declarations',
        str(SOURCE), '-o', str(binary),
        '-framework', 'Foundation',
        '-framework', 'Metal',
        '-framework', 'IOKit',
        '-framework', 'IOSurface',
        '-framework', 'CoreGraphics',
    ]
    subprocess.run(compile_cmd, check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(binary)], check=True)
    subprocess.run(['codesign', '--verify', '--strict', str(binary)], check=True)

    arch = subprocess.check_output(['lipo', '-archs', str(binary)], text=True).strip()
    if arch != 'arm64e':
        raise RuntimeError(f'expected arm64e binary, got {arch!r}')

    plugin_sha = sha256_file(bundle_bin)
    probe_sha = sha256_file(binary)

    trust_rows = [
        {'name': 'AdrenoMetal', 'cdhash': codesign_cdhash(bundle), 'category': 2, 'flags': 0},
        {'name': 'sp11-metal-oled-probe', 'cdhash': codesign_cdhash(binary), 'category': 2, 'flags': 0},
    ]
    compiler_dylib = bundle / 'Contents/Frameworks/libAdrenoCompiler.dylib'
    if compiler_dylib.is_file():
        subprocess.run(['codesign', '--verify', '--strict', str(compiler_dylib)], check=True)
        trust_rows.append({
            'name': 'libAdrenoCompiler.dylib',
            'cdhash': codesign_cdhash(compiler_dylib),
            'category': 2,
            'flags': 0,
        })

    trust_path = out / 'trust-additions.json'
    trust_path.write_text(json.dumps(trust_rows, indent=2) + '\n')

    trust_augmented = None
    if args.firmware is not None:
        fw_dir = args.firmware.resolve()
        base_tc = fw_dir / 'basesystem-26A428.trustcache'
        if base_tc.is_file():
            sys.path.insert(0, str(ROOT / 'probes'))
            import trustcache as tc  # noqa: E402
            aug = tc.augment(base_tc.read_bytes(), tc.addition_entries(trust_rows))
            parsed = tc.parse_v2(aug)
            aug_path = out / 'basesystem-sp11-metal.trustcache'
            aug_path.write_bytes(aug)
            trust_augmented = {
                'path': str(aug_path),
                'entries': parsed['count'],
                'bytes': len(aug),
                'sha256': sha256_file(aug_path),
            }

    plist_obj = {
        'Label': 'org.snapintosh.sp11-metal-oled-probe',
        'ProgramArguments': [
            '/Library/Snapintosh/sp11-metal-oled-probe',
            '--present',
            '--plugin-sha256', plugin_sha,
            '--wait', '300',
            '--hold', '3600',
            '--report-base', '/var/db/Snapintosh/sp11-metal-oled-probe',
        ],
        'RunAtLoad': True,
        'StandardOutPath': '/var/log/sp11-metal-oled-probe.log',
        'StandardErrorPath': '/var/log/sp11-metal-oled-probe.log',
    }
    plist_path = out / 'org.snapintosh.sp11-metal-oled-probe.plist'
    plist_path.write_bytes(plistlib.dumps(plist_obj, sort_keys=True))

    shell_script = (
        '#!/bin/sh\n'
        '# Run inside SP11 BaseSystem single-user shell (-s) after staging onto ISC iSCPreboot:\n'
        'set -eu\n'
        '/sbin/mount -P 1\n'
        '/usr/libexec/rc.temporaryDataVolume.sh || true\n'
        'mkdir -p /Library/GPUBundles /Library/Snapintosh\n'
        'cp -R /System/Volumes/iSCPreboot/snapintosh/AdrenoMetal.bundle /Library/GPUBundles/\n'
        'cp /System/Volumes/iSCPreboot/snapintosh/sp11-metal-oled-probe /Library/Snapintosh/\n'
        f'/Library/Snapintosh/sp11-metal-oled-probe --present --plugin-sha256 {plugin_sha} --wait 60 --hold 300\n'
    )
    (out / 'run-in-basesystem-shell.sh').write_text(shell_script)

    host_report = None
    if not args.skip_host_run:
        report_base = out / 'host-ref'
        subprocess.run(
            [str(binary), '--host-reference', '--report-base', str(report_base)],
            check=True,
        )
        matches = sorted(out.glob('host-ref-*.json'))
        if len(matches) != 1:
            raise RuntimeError(f'expected 1 host reference report, found {matches}')
        host_report = json.loads(matches[0].read_text())
        if host_report.get('result') != 'HOST_METAL_OLED_REFERENCE_PASS':
            raise RuntimeError(f'host reference failed: {host_report}')

    summary = {
        'status': 'SP11_METAL_OLED_PROBE_BUILT_HOST_VERIFIED' if host_report else 'SP11_METAL_OLED_PROBE_BUILT',
        'binary': str(binary),
        'binary_sha256': probe_sha,
        'arch': arch,
        'bundle': str(bundle),
        'plugin_sha256': plugin_sha,
        'trust_additions': str(trust_path),
        'trust_rows': trust_rows,
        'trust_augmented': trust_augmented,
        'launchd_plist': str(plist_path),
        'host_reference': host_report,
    }
    (out / 'build.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps({
        'status': summary['status'],
        'arch': arch,
        'binary_sha256': probe_sha,
        'plugin_sha256': plugin_sha,
        'trust_entries': len(trust_rows),
        'host_surface_sha256': host_report['presentation']['surface_sha256'] if host_report else None,
    }, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
