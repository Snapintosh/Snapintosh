#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Host qualification for the opt-in empty AppleSMC compatibility kext."""
from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "drivers/snap-smc-empty"


def run(command, **kwargs):
    return subprocess.run(command, check=True, cwd=ROOT, **kwargs)


with tempfile.TemporaryDirectory(prefix="snap-smc-empty-") as tmp:
    out = Path(tmp)
    test = out / "test-snap-smc-empty"
    run([
        "cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
        "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
        "tools/test-snap-smc-empty.c", "-o", str(test),
    ])
    env = dict(os.environ, ASAN_OPTIONS="abort_on_error=1:detect_leaks=0")
    run([str(test)], env=env)

    kext_out = out / "kext"
    run(["sh", str(DRIVER / "build.sh")], env=dict(os.environ, OUT=str(kext_out)))
    bundle = kext_out / "SnapSMCEmpty.kext"
    executable = bundle / "Contents/MacOS/SnapSMCEmpty"
    info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
    personalities = info["IOKitPersonalities"]
    smc = personalities["AppleSMC"]
    assert smc["IOClass"] == "AppleSMC"
    assert smc["IOProviderClass"] == "IOResources"
    assert info["CFBundleIdentifier"] == "org.snapintosh.driver.SnapSMCEmpty"
    run(["codesign", "--verify", "--strict", str(bundle)])
    symbols = run(["nm", "-g", str(executable)], capture_output=True, text=True).stdout
    assert shutil.which("c++filt")
    demangled = run(["c++filt"], input=symbols, capture_output=True, text=True).stdout
    assert "AppleSMCUserClient::externalMethod" in demangled
    assert "AppleSMC::newUserClient" in demangled
    assert "AppleSMC::externalMethod" not in demangled

print("PASS: empty SMC reply, Kext ABI symbols, signature and IOResources personality")
