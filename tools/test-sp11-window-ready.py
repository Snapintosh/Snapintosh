#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the user-space SP11 WindowServer readiness timer for the guest."""
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="sp11-window-ready-") as temporary:
    output = Path(temporary) / "sp11-window-ready"
    subprocess.run([
        "xcrun", "clang", "-arch", "arm64", "-mmacosx-version-min=27.0",
        "-fobjc-arc", "tools/sp11-window-ready.m", "-o", str(output),
        "-framework", "Foundation", "-framework", "CoreGraphics",
    ], cwd=ROOT, check=True)
    subprocess.run(["codesign", "-f", "-s", "-", str(output)], check=True)
print("PASS: SP11 WindowServer readiness timer build")
