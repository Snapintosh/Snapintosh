#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Source and build qualification for the opt-in no-copy allocation fallback."""
from pathlib import Path
import json
import subprocess
import os
import tempfile


ROOT=Path(__file__).resolve().parents[1]
PLUGIN=ROOT/"gpu/adreno-kext/plugin"
SOURCE=(PLUGIN/"AdrenoMetal/AdrenoResources.m").read_text()
BUILD=(PLUGIN/"build.sh").read_text()

assert "if(!b && noCopy && len && !dealloc)" in SOURCE
assert "pointer:nil length:len" in SOURCE
assert "if(!t && d && bytes && len && !dealloc && required && len>=required)" in SOURCE
assert "len>=required" in SOURCE
assert "memcpy(destination,bytes,len)" in SOURCE
assert "if (t && !copied)" in SOURCE
assert "ADRENO_NOCOPY_COPY_FALLBACK" in BUILD
assert "ADRENO_NOCOPY_COPY_FALLBACK_BUFFERS" in SOURCE
assert "ADRENO_NOCOPY_COPY_FALLBACK_TEXTURES" in SOURCE
assert "ADRENO_NOCOPY_COPY_FALLBACK_BUFFERS" in BUILD
assert "ADRENO_NOCOPY_COPY_FALLBACK_TEXTURES" in BUILD
assert "ADRENO_TARGET_A7XX=1" in BUILD
assert 'strcmp(name, "GRAS_LRZ_CNTL")' in (
    PLUGIN/"AdrenoMetal/AdrenoDrawCommands/CommandStream.m").read_text()
device_source=(PLUGIN/"AdrenoMetal/AdrenoMTLDevice.m").read_text()
assert "static void AdrenoA7xxEarlyCAOptions(void)" in device_source
assert 'AdrenoApplyLiveCAOption("CA_FORCE_FP16_FRAMEBUFFER", "FP16 framebuffer", YES)' in device_source
assert "AdrenoForceFP16Framebuffer();" in device_source

variants=(
    ("off",0,0,0,0,0,0),
    ("buffers",0,1,0,0,1,0),
    ("textures",0,0,1,0,0,1),
    ("a7xx-buffers",0,1,0,1,1,0),
    ("all",1,0,0,0,1,1),
)
for name,all_fallback,buffers,textures,a7xx,want_buffer,want_texture in variants:
    environment=dict(os.environ,
                     ADRENO_NOCOPY_COPY_FALLBACK=str(all_fallback),
                     ADRENO_NOCOPY_COPY_FALLBACK_BUFFERS=str(buffers),
                     ADRENO_NOCOPY_COPY_FALLBACK_TEXTURES=str(textures),
                     ADRENO_TARGET_A7XX=str(a7xx),
                     OUT=str(Path("/tmp")/f"adreno-nocopy-fallback-{name}"),
                     ADRENO_COMPILER_RUNTIME=str(
                         ROOT/"build/arm64e-compiler/runtime/runtime"))
    subprocess.run(["sh",str(PLUGIN/"build.sh")],cwd=ROOT,env=environment,check=True)

    if name=="off":
        continue
    with tempfile.TemporaryDirectory(prefix=f"adreno-nocopy-{name}-fault-") as temporary:
        out=Path(temporary)
        lib=out/"default-device-interpose.dylib"
        executable=out/"ca-generic"
        subprocess.run([
            "xcrun","clang","-dynamiclib","-arch","arm64e",
            str(PLUGIN/"harness/default-device-interpose.m"),"-o",str(lib),
            "-framework","Foundation","-framework","Metal",
        ],cwd=ROOT,check=True)
        subprocess.run([
            "xcrun","clang","-arch","arm64e","-fobjc-arc","-O1","-Wall","-Werror",
            str(PLUGIN/"harness/ca-generic.m"),"-o",str(executable),
            "-framework","Foundation","-framework","Metal","-framework","QuartzCore",
            "-framework","IOSurface","-framework","IOKit","-framework","CoreGraphics",
        ],cwd=ROOT,check=True)
        subprocess.run(["codesign","-f","-s","-",str(lib)],check=True,capture_output=True)
        subprocess.run(["codesign","-f","-s","-",str(executable)],check=True,capture_output=True)
        result=out/"result"
        environment=dict(os.environ,
            DYLD_INSERT_LIBRARIES=str(lib),CA_BENCH="1",CA_BENCH_ARENAS="1",
            CA_BENCH_FAULTS="1",CA_BENCH_FRAMES="4",
            CA_GENERIC_TEST_WARMUP="square")
        subprocess.run([
            str(executable),"--adreno",
            f"/tmp/adreno-nocopy-fallback-{name}/AdrenoMetal.bundle",str(result),"square",
        ],cwd=ROOT,env=environment,check=True,timeout=600)
        report=json.loads((result/"report.json").read_text())["arenas"]["faults"]
        print(name,json.dumps(report,sort_keys=True))
        assert report["nocopy_buffer"]["ok"]==want_buffer
        assert report["nocopy_buffer"]["armed_left"]==0
        assert report["nocopy_texture"]["ok"]==want_texture
        assert report["nocopy_texture"]["armed_left"]==0

with tempfile.TemporaryDirectory(prefix="adreno-nocopy-baseline-") as temporary:
    baseline=Path(temporary)
    plugin=baseline/"gpu/adreno-kext/plugin"
    plugin.mkdir(parents=True)
    archive=subprocess.run(
        ["git","-C",str(PLUGIN),"archive","HEAD"],capture_output=True,check=True
    ).stdout
    subprocess.run(["tar","-x","-C",str(plugin)],input=archive,check=True)
    (baseline/"gpu/adreno-kext/include").symlink_to(
        ROOT/"gpu/adreno-kext/include",target_is_directory=True)
    (baseline/"gpu/air2ir3").symlink_to(ROOT/"gpu/air2ir3",target_is_directory=True)
    (baseline/"compat").symlink_to(ROOT/"compat",target_is_directory=True)
    before=baseline/"before"
    after=baseline/"after"
    for source,out in ((plugin,before),(PLUGIN,after)):
        subprocess.run(["sh",str(source/"build.sh")],cwd=ROOT,
                       env=dict(os.environ,OUT=str(out)),check=True)
    comparison=subprocess.run([
        "python3","tools/macho-sections.py",
        str(before/"AdrenoMetal.bundle/Contents/MacOS/AdrenoMetal"),
        str(after/"AdrenoMetal.bundle/Contents/MacOS/AdrenoMetal"),
    ],cwd=ROOT,capture_output=True,text=True,check=True).stdout
    differing=[line.split()[0] for line in comparison.splitlines()
               if line and not line.endswith("sections identical")]
    assert differing==["__ADRENO,__emptyfrag"],comparison
print("PASS: no-copy buffer and texture fallback gates build and fail independently")
