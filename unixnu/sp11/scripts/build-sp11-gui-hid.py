#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build SP11 macOS 27.3 GUI (GOP Legacy Display + KeyStore + SoftwareAES) and SAM IOHIDDevice archive.

Compiles and cryptographically verifies arm64e PAC vtable slot diversities against
the pinned macOS 27.3 (26C5035r) ABI fixtures for:
  1. GopFramebuffer (NativeLegacyDisplay + NativeGOPPresenter + LegacyDisplayProbe)
  2. AppleKeyStoreState (NativeKeyStoreEvents + KeyStoreProbe)
  3. SoftwareAES (NativeAES + SoftwareAesProbe)
  4. SP11SamHidDevice (IOHIDDevice bridging SP11SamBus UART2 Type Cover -> IOHIDFamily)

Produces build/native-legacy-display/libNativeLegacyDisplay.late.a without pulling
any SM8550 tablet-only drivers into the Surface Pro 11 kernel.
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from kernel_target import ARCH, IOS_VERSION, TRIPLE  # noqa: E402

BUILD = os.environ.get("UNIXNU_IPSW_BUILD") or "26C5035r"
MACOS = os.environ.get("UNIXNU_XNU_TARGET") == "macosx"
if ARCH != "arm64e" or IOS_VERSION.split(".")[0] != "27" or not MACOS or BUILD != "26C5035r":
    raise SystemExit("build-sp11-gui-hid.py targets arm64e macOS 27.3 (26C5035r) only")

DEVICE = Path(os.environ["UNIXNU_DEVICE"]).resolve()
REFERENCE = Path(os.environ["SP11_STORAGE_REFERENCE"]).resolve()
REF_SCRIPTS = REFERENCE / "scripts"
REF_PKG = REFERENCE / "package"

OUT = ROOT / "build/native-legacy-display"
OUT.mkdir(parents=True, exist_ok=True)


def run(cmd, **kw):
    return subprocess.check_output([str(x) for x in cmd], timeout=300, **kw)


def require(cond, why):
    if not cond:
        raise SystemExit(why)


def discriminator(name: str) -> int:
    """clang ptrauth_string_discriminator: SipHash-2-4 mod 0xffff + 1."""
    mask = (1 << 64) - 1
    rotl = lambda x, b: ((x << b) | (x >> (64 - b))) & mask  # noqa: E731
    key = bytes([0xB5, 0xD4, 0xC9, 0xEB, 0x79, 0x10, 0x4A, 0x79, 0x6F, 0xEC, 0x8B, 0x1B, 0x42, 0x87, 0x81, 0xD4])
    k0, k1 = struct.unpack("<2Q", key)
    v = [0x736F6D6570736575 ^ k0, 0x646F72616E646F6D ^ k1, 0x6C7967656E657261 ^ k0, 0x7465646279746573 ^ k1]

    def rounds(n: int) -> None:
        for _ in range(n):
            v[0] = (v[0] + v[1]) & mask; v[1] = rotl(v[1], 13) ^ v[0]; v[0] = rotl(v[0], 32)
            v[2] = (v[2] + v[3]) & mask; v[3] = rotl(v[3], 16) ^ v[2]
            v[0] = (v[0] + v[3]) & mask; v[3] = rotl(v[3], 21) ^ v[0]
            v[2] = (v[2] + v[1]) & mask; v[1] = rotl(v[1], 17) ^ v[2]; v[2] = rotl(v[2], 32)

    data = name.encode()
    full = len(data) & ~7
    for i in range(0, full, 8):
        m = struct.unpack_from("<Q", data, i)[0]
        v[3] ^= m; rounds(2); v[0] ^= m
    b = (len(data) << 56) & mask
    for i, c in enumerate(data[full:]):
        b |= c << (8 * i)
    v[3] ^= b; rounds(2); v[0] ^= b; v[2] ^= 0xFF; rounds(4)
    return (v[0] ^ v[1] ^ v[2] ^ v[3]) % 0xFFFF + 1


def macho(data: bytes) -> dict:
    magic, cpu, _, _, count = struct.unpack_from("<5I", data)
    require(magic == 0xFEEDFACF and cpu == 0x100000C, "arm64 Mach-O object expected")
    commands, segments, offset = [], [], 32
    for _ in range(count):
        command, size = struct.unpack_from("<2I", data, offset)
        commands.append((command, offset, size))
        if command == 0x19:
            nsects = struct.unpack_from("<I", data, offset + 64)[0]
            sections = []
            for i in range(nsects):
                at = offset + 72 + 80 * i
                va, length, fileoff = struct.unpack_from("<QQI", data, at + 32)
                sections.append({"name": data[at : at + 16].rstrip(b"\0").decode(), "va": va, "size": length,
                                 "fileoff": fileoff, "command_offset": at})
            segments.append({"sections": sections})
        offset += size
    return {"commands": commands, "segments": segments}


def object_symbols(data: bytes):
    commands = macho(data)["commands"]
    st = next(p for c, p, _ in commands if c == 2)
    sy, count, strings, _ = struct.unpack_from("<4I", data, st + 8)
    found = []
    for i in range(count):
        ix, kind, _, _, va = struct.unpack_from("<IBBHQ", data, sy + i * 16)
        found.append((data[strings + ix : data.index(b"\0", strings + ix)].decode(), va, kind))
    return found


def object_vtable(data: bytes, found, name: str, count: int):
    va = next(v for n, v, _ in found if n == name)
    entries = {}
    for seg in macho(data)["segments"]:
        for sec in seg["sections"]:
            if sec["va"] <= va < sec["va"] + sec["size"]:
                ro, rc = struct.unpack_from("<2I", data, sec["command_offset"] + 56)
                for i in range(rc):
                    off, bits = struct.unpack_from("<2I", data, ro + i * 8)
                    if (bits >> 27) & 1 and ((bits >> 25) & 3) == 3 and (bits >> 28) == 11:
                        entries[sec["va"] + off] = (
                            found[bits & 0xFFFFFF][0],
                            struct.unpack_from("<Q", data, sec["fileoff"] + off)[0],
                        )
    return [entries.get(va + 16 + i * 8) for i in range(count)]


def emit_bindings(out_dir: Path, stem: str, bindings: dict[str, int], data_pred, sdk: str) -> list[Path]:
    text, addrs = ".text\n.p2align 2\n", ""
    for name, va in sorted(bindings.items()):
        if data_pred(name):
            addrs += f".globl {name}\n.set {name}, {va:#x}\n"
        else:
            addrs += f".globl {name}.original\n.set {name}.original, {va:#x}\n"
            text += f".globl {name}\n{name}:\n bti c\n b {name}.original\n"
    b_s, a_s = out_dir / f"{stem}-bindings.S", out_dir / f"{stem}-addresses.S"
    b_s.write_text(text, encoding="utf-8")
    a_s.write_text(addrs, encoding="utf-8")
    objs = []
    for s_path in (b_s, a_s):
        o_path = s_path.with_suffix(".o")
        run(["xcrun", "clang", "-target", TRIPLE, "-isysroot", sdk, "-c", s_path, "-o", o_path])
        objs.append(o_path)
    return objs


def main() -> None:
    sdk = run(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"], text=True).strip()
    llvm = Path(run(["brew", "--prefix", "llvm"], text=True).strip()) / "bin"
    recipe = json.loads(
        (ROOT / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json")
        .read_text()
        .strip()
        .rstrip(",")
    )

    def compile_cpp(src: Path, dst: Path, extra=()):
        cmd, args, i = [], recipe["arguments"], 0
        while i < len(args):
            v = args[i]
            if v == recipe["file"]:
                cmd.append(str(src))
            elif v == "-o":
                cmd += ["-o", str(dst)]
                i += 1
            elif v in ("-MF", "-MT", "-MJ"):
                i += 1
            elif v == "-Xclang" and args[i + 1].startswith("-W"):
                i += 1
            elif not v.startswith("-W"):
                cmd.append(v)
            i += 1
        cmd += [
            "-Wall", "-Wextra", "-Werror",
            "-Wno-unused-parameter", "-Wno-unnecessary-virtual-specifier",
            "-Wno-c99-designator", "-Wno-reorder-init-list", "-Wno-deprecated-enum-enum-conversion",
            "-I", str(ROOT / ".cache/xnu-work/osfmk"),
            *extra,
        ]
        run(cmd, cwd=recipe["directory"])

    # 1. IOMobileFramebufferLegacy (GopFramebuffer) for macOS 27.3 WindowServer
    abi = json.loads((REF_SCRIPTS / f"legacy-display-{BUILD}.json").read_text())
    BASE = abi.get("base_slots", 168)
    slide = int(abi["collection_slide"], 16)
    slots = [(int(t, 16), int(d, 16)) for t, d in abi["slots"]]
    D, R, N = abi["display"], abi["request"], abi.get("notify", {})
    PROTOTYPES = abi["prototypes"]
    by_slot = {slot: name for name, slot in abi["methods"].items()}
    PURE_TARGET = int(abi["pure_target"], 16)
    pure = {i for i, (t, _) in enumerate(slots) if t == PURE_TARGET}
    renames = []
    for base, (name, suffix) in abi["names"].items():
        mangled = f"_ZN25IOMobileFramebufferLegacy{len(name)}{name}{suffix}"
        slot = abi["methods"].get(base) or int(base[len("opaque") :])
        require(discriminator(mangled) == slots[slot][1], f"Diversity mismatch on {name} slot {slot}")
        renames.append(f"#define {base} {name}\n")
    leaves = " ".join(f"LEAF({i})" for i in abi["leaves"])
    macos_consts = (
        "#define NATIVE_LEGACY_MACOS 1\n"
        f"static constexpr unsigned kLegacyCurrentSwap={D['current']};\n"
        f"static constexpr unsigned kRequestDropReasons={R.get('drop_reasons', 0)},kRequestSwapInfoA={R.get('swap_info_a', 0)},kRequestSwapInfoB={R.get('swap_info_b', 0)};\n"
        f"static constexpr unsigned kLegacySwapInfoTime={D.get('swap_info_time', 0)},kLegacySwapInfoHeld={D.get('swap_info_held', 0)};\n"
        f"static constexpr unsigned kNotifyAsyncReference={N.get('async_reference', 0)},kNotifyMask={N.get('mask', 0)},kNotifyLastTime={N.get('last_time', 0)};\n"
    )
    header = f"""// SPDX-License-Identifier: BSD-2-Clause-Patent
#pragma once
#include <IOKit/IOService.h>
#include <libkern/libkern.h>
extern "C" OSObject *native_legacy_default_surface_create(OSObject *,uint32_t,uint32_t);
struct OriginalLegacySwapRequest;
struct OriginalLegacyStateRequest {{uint32_t skipRequested,requested,skipPowered,powered;uint8_t changed;uint8_t pad[11];}};
static constexpr unsigned kLegacyVsyncClients={D['vsync_clients']};
static constexpr unsigned kRequestRect0={R['rect0']},kRequestRect1={R['rect1']},kRequestMasks={R['masks']},kRequestOptions={R['options']},kRequestDims={R['dims']},kRequestSurfaces={R['surfaces']},kRequestNext={R['next']};
#define NATIVE_LEGACY_LEAVES(LEAF) {leaves}
#define NATIVE_LEGACY_DEFAULT_SURFACE 1
#define NATIVE_LEGACY_CANCEL_SWAPS 1
{macos_consts}static constexpr unsigned kLegacyDefaultSurface={D['default_surface']};
{"".join(renames)}class IOMobileFramebufferLegacy : public IOService {{
 OSDeclareAbstractStructors(IOMobileFramebufferLegacy)
 unsigned char originalPrivate[{abi['instance_size']}-sizeof(IOService)];
public:
 bool installDefaultSurface(uint32_t width,uint32_t height) {{
  auto self=reinterpret_cast<unsigned char *>(this);
  OSObject *root=nullptr,*surface=nullptr;
  memcpy(&surface,self+kLegacyDefaultSurface,sizeof(surface));
  if(surface)return true;
  memcpy(&root,self+{D['surface_root']},sizeof(root));
  if(!root)return false;
  surface=native_legacy_default_surface_create(root,width,height);
  if(!surface)return false;
  memcpy(self+kLegacyDefaultSurface,&surface,sizeof(surface));
  return true;
 }}
 void installBootDimensions(uint32_t width,uint32_t height) {{
  memcpy(reinterpret_cast<unsigned char *>(this)+{D['width']},&width,4);
  memcpy(reinterpret_cast<unsigned char *>(this)+{D['height']},&height,4);
 }}
 const OriginalLegacySwapRequest *pendingSwapRequest() const {{
  const OriginalLegacySwapRequest *request=nullptr;
  memcpy(&request,reinterpret_cast<const unsigned char *>(this)+{D['head']},sizeof(request));return request;
 }}
 const OriginalLegacySwapRequest *queuedAfter(const OriginalLegacySwapRequest *request) const {{
  if(!request)return nullptr;
  const OriginalLegacySwapRequest *next=nullptr;
  memcpy(&next,reinterpret_cast<const unsigned char *>(request)+kRequestNext,sizeof(next));return next;
 }}
 bool activateOnlyPendingSwap(const OriginalLegacySwapRequest *request) {{
  auto self=reinterpret_cast<unsigned char *>(this);
  auto bytes=reinterpret_cast<const unsigned char *>(request);
  const void *current=nullptr,*head=nullptr,*tail=nullptr,*next=nullptr,*previous=nullptr;
  memcpy(&current,self+{D['current']},8);memcpy(&head,self+{D['head']},8);memcpy(&tail,self+{D['tail']},8);
  if(!request || current || head!=request)return false;
  memcpy(&next,bytes+{R['next']},8);memcpy(&previous,bytes+{R['prev']},8);
  if(previous!=self+{D['head']})return false;
  if(next) {{
   const void *link=self+{D['head']};
   memcpy(const_cast<unsigned char *>(reinterpret_cast<const unsigned char *>(next))+{R['prev']},&link,8);
  }} else if(tail!=bytes+{R['next']})return false;
  memcpy(self+{D['current']},&request,8);
  if(next) {{memcpy(self+{D['head']},&next,8);}}
  else {{const void *empty=nullptr,*emptyTail=self+{D['head']};memcpy(self+{D['head']},&empty,8);memcpy(self+{D['tail']},&emptyTail,8);}}
  return true;
 }}
 void free() override;
 bool init(OSDictionary *properties=nullptr) override;
 IOReturn setProperties(OSObject *) override;
 void systemWillShutdown(IOOptionBits) override;
 IOService *probe(IOService *,SInt32 *) override;
 bool start(IOService *) override;
 void stop(IOService *) override;
 IOWorkLoop *getWorkLoop() const override;
 IOReturn newUserClient(task_t,void *,UInt32,IOUserClient **) override;
 IOReturn setPowerState(unsigned long,IOService *) override;
"""
    for i in range(BASE, len(slots)):
        if i in by_slot:
            header += f" virtual {PROTOTYPES[by_slot[i]]};\n"
        elif i in pure:
            header += f" virtual __attribute__((noreturn)) void opaque{i}()=0;\n"
        else:
            header += f' virtual __attribute__((deprecated("Unclassified ABI"))) void opaque{i}();\n'
    header += f'}};\nstatic_assert(sizeof(IOMobileFramebufferLegacy)=={abi["instance_size"]},"Original instance extent");\n'
    (OUT / "OriginalLegacyFramebufferABI.h").write_text(header, encoding="utf-8")

    run(["python3", ROOT / "scripts/build-arm-driver.py", "NativeLegacyDisplay"])
    obj = OUT / "NativeLegacyDisplay.o"
    raw = obj.read_bytes()
    syms = object_symbols(raw)
    compiled = object_vtable(raw, syms, "__ZTV19NativeLegacyDisplay", len(slots))
    require(all(compiled), f"Expected {len(slots)}-entry NativeLegacyDisplay vtable")
    bindings = {n: int(va, 16) + slide for n, va in abi["bindings"].items()}
    owned = []
    for i, (name, word) in enumerate(compiled):
        require((word >> 63) and ((word >> 48) & 1) and (((word >> 49) & 3) == 0) and (((word >> 32) & 0xFFFF) == slots[i][1]),
                f"Legacy slot {i} ({name}) PAC diversity mismatch")
        if name.startswith(("__ZN19NativeLegacyDisplay", "__ZNK19NativeLegacyDisplay")):
            owned.append(i)
        elif "25IOMobileFramebufferLegacy" in name:
            require(i not in pure, f"Abstract slot {i} unimplemented")
            bindings[name] = slots[i][0] + slide
    require(pure <= set(owned), "Every abstract legacy slot implemented")
    legacy_bind_objs = emit_bindings(
        OUT, "original", bindings,
        lambda n: n in {"__ZN25IOMobileFramebufferLegacy10gMetaClassE", "__ZTV25IOMobileFramebufferLegacy"},
        sdk,
    )
    legacy_late = OUT / "NativeLegacyDisplay.late.o"
    run([llvm / "llvm-objcopy", "--remove-section=__DATA,__mod_init_func",
         "--globalize-symbol=__GLOBAL__sub_I_NativeLegacyDisplay.cpp", obj, legacy_late])

    # NativeGOPPresenter
    run(["python3", ROOT / "scripts/build-arm-driver.py", "NativeGOPPresenter"])
    gop_late = ROOT / "build/native-gop-presenter/NativeGOPPresenter.late.o"
    run([llvm / "llvm-objcopy", "--remove-section=__DATA,__mod_init_func",
         "--globalize-symbol=__GLOBAL__sub_I_NativeGOPPresenter.cpp",
         ROOT / "build/native-gop-presenter/NativeGOPPresenter.o", gop_late])

    # LegacyDisplayProbe + SP11 support (stubs out SM8550-only tablet probes cleanly;
    # raise IOSurfaceRoot wait from 5s to 20s so single-core bring-up never races IOKit matching)
    probe_src = OUT / "LegacyDisplayProbeSP11.cpp"
    probe_txt = (REF_PKG / "LegacyDisplayProbe.cpp").read_text(encoding="utf-8")
    probe_txt = probe_txt.replace("waitForMatchingService(matching,5000000000ULL)", "waitForMatchingService(matching,20000000000ULL)", 1)
    old_rej = "else {native_legacy_swap_rejected_count=native_legacy_swap_rejected_count+1;recordRejectedSwap(reason,request,surface);}"
    new_rej = (
        "else {native_legacy_swap_rejected_count=native_legacy_swap_rejected_count+1;recordRejectedSwap(reason,request,surface);"
        "if(native_legacy_swap_rejected_count<=3){printf(\"SP11SWAP-REJ#%u: rsn=%u fmt=0x%x %llux%llu p=%u str=%llu len=%llu sz=%ux%u\\n\","
        "(unsigned)native_legacy_swap_rejected_count,reason,(unsigned)native_legacy_rej_surface[2],"
        "(unsigned long long)native_legacy_rej_surface[0],(unsigned long long)native_legacy_rej_surface[1],"
        "(unsigned)native_legacy_rej_surface[3],(unsigned long long)native_legacy_rej_surface[4],"
        "(unsigned long long)native_legacy_rej_surface[6],(unsigned)native_legacy_rej_size[0],(unsigned)native_legacy_rej_size[1]);}}"
    )
    if old_rej not in probe_txt:
        raise SystemExit("LegacyDisplayProbe.cpp rejection anchor changed")
    probe_txt = probe_txt.replace(old_rej, new_rej, 1)
    probe_src.write_text(probe_txt, encoding="utf-8")
    compile_cpp(probe_src, OUT / "LegacyDisplayProbe.o")
    support = OUT / "SP11GuiSupport27.cpp"
    support.write_text('''/* SPDX-License-Identifier: MIT */
#include <IOKit/IOMemoryDescriptor.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/libkern.h>

extern "C" IOMemoryDescriptor *native_legacy_surface_descriptor(OSObject *);
extern "C" OSObject *native_legacy_surface_create(OSObject *, void *, OSDictionary *);
extern "C" IOReturn native_legacy_surface_allocate(OSObject *);
extern "C" uint64_t native_legacy_surface_width(OSObject *), native_legacy_surface_height(OSObject *);
extern "C" uint64_t native_legacy_surface_stride(OSObject *);
extern "C" uint32_t native_legacy_surface_format(OSObject *), native_legacy_surface_planes(OSObject *);

extern "C" OSObject *native_legacy_default_surface_create(OSObject *root, uint32_t width, uint32_t height)
{
    if (!root || !width || !height || width > 16384 || height > 16384) return nullptr;
    const uint64_t stride = (uint64_t(width) * 4 + 127) & ~uint64_t(127);
    const uint64_t bytes = (stride * height + 4095) & ~uint64_t(4095);
    OSDictionary *props = OSDictionary::withCapacity(6);
    if (!props) return nullptr;
    const char *keys[] = {"IOSurfaceWidth", "IOSurfaceHeight", "IOSurfaceBytesPerRow",
                          "IOSurfaceBytesPerElement", "IOSurfacePixelFormat", "IOSurfaceAllocSize"};
    const uint64_t vals[] = {width, height, stride, 4, 0x42475241, bytes};
    bool valid = true;
    for (unsigned i = 0; i < 6 && valid; ++i) {
        OSNumber *n = OSNumber::withNumber(vals[i], 64);
        valid = n && props->setObject(keys[i], n);
        if (n) n->release();
    }
    OSObject *surface = valid ? native_legacy_surface_create(root, nullptr, props) : nullptr;
    props->release();
    if (!surface) return nullptr;
    IOReturn st = native_legacy_surface_allocate(surface);
    IOMemoryDescriptor *mem = native_legacy_surface_descriptor(surface);
    valid = st == kIOReturnSuccess && mem && mem->getLength() >= bytes &&
            native_legacy_surface_width(surface) == width && native_legacy_surface_height(surface) == height &&
            native_legacy_surface_stride(surface) == stride && native_legacy_surface_format(surface) == 0x42475241 &&
            native_legacy_surface_planes(surface) == 0;
    if (!valid) { surface->release(); return nullptr; }
    return surface;
}

extern "C" uint64_t native_legacy_surface_allocation(OSObject *surface)
{
    IOMemoryDescriptor *mem = native_legacy_surface_descriptor(surface);
    return mem ? mem->getLength() : 0;
}

extern "C" {
char boot_progress_ext[8][48];
int boot_progress_prepare_scanout(void) { return 1; }
void boot_progress_cancel_scanout(void) {}
void boot_progress_stage(const char *) {}
int boot_progress_pulse_anchor(uintptr_t, uint64_t, unsigned, unsigned, unsigned) { return 0; }
int boot_kthread_report_nth(const char *, unsigned, char *, unsigned, char *, unsigned) { return -1; }
extern void sp11_sam_hid_device_probe(void);
void sheng_keyboard_probe(void) { sp11_sam_hid_device_probe(); }

/* Live Adreno X1-85 hooks live in libAdreno740.a (build-sp11-adreno-x185.py).
 * Keep weak fallbacks here so configs with CONFIG_XNU_NATIVE_ADRENO=n still link cleanly. */
__attribute__((weak)) bool native_adreno_fences(uint32_t *, uint32_t *) { return false; }
__attribute__((weak)) bool native_adreno_fences_detail(uint32_t *, uint32_t *, uint32_t *) { return false; }
__attribute__((weak)) bool native_adreno_surface_fence(uint64_t, uint64_t, uint64_t, void *) { return false; }
__attribute__((weak)) void native_adreno_register_display_wake(void (*)(void *), void *) {}
__attribute__((weak)) void native_adreno_arm_display_watch(uint32_t, uint32_t, uint32_t, bool) {}
__attribute__((weak)) void native_adreno_disarm_display_watch(void) {}
__attribute__((weak)) int native_gpu_trace_enabled(void) { return 0; }
__attribute__((weak)) void native_gpu_trace_record(uint32_t, uint32_t, const uint64_t *, uint32_t) {}
volatile uint32_t native_hid_input_events[8] = {0};
bool boot_latency_enabled(void) { return false; }
int boot_log_export_put(uint32_t, uint32_t, uint32_t, const void *, uint32_t) { return -1; }
void sheng_sched_note_gpu_client_thread(void) {}

/* SM8550 tablet-only probes intentionally omitted on Surface Pro 11 (SP11 runs its own drivers). */
void native_hid_input_probe(void) {}
void native_touch_probe(void) {}
void sheng_cpufreq_probe(void) {}
void sheng_thermal_probe(void) {}
void sheng_thermal_level_probe(void) {}
void sheng_board_clock_probe(void) {}
void sheng_gpu_pool_probe(void) {}
__attribute__((weak)) void sheng_gpu_power_probe(void) {}
void sheng_video_probe(void) {}
__attribute__((weak)) void sheng_wifi_probe(void) {}
__attribute__((weak)) void sheng_bluetooth_probe(void) {}
void sheng_usb_probe(void) {}
__attribute__((weak)) unsigned sheng_wifi_tx_room(void) { return 0; }
void sheng_adsp_probe(void) {}
void sheng_battery_probe(void) {}
void sheng_audio_probe(void) {}
void sheng_buttons_probe(void) {}
__attribute__((weak)) void sheng_backlight_probe(void) {}
void sheng_sleep_probe(void) {}
void sheng_dpu_probe(void) {}
}
''', encoding="utf-8")
    compile_cpp(support, OUT / "SP11GuiSupport27.o")

    # 2. AppleKeyStoreState
    compile_cpp(REF_PKG / "KeyStoreProbe.cpp", OUT / "KeyStoreProbe.o")
    run(["python3", ROOT / "scripts/build-arm-driver.py", "NativeKeyStoreEvents"])
    ks_late = ROOT / "build/apple-key-store-state/NativeKeyStoreEvents.late.o"
    run([llvm / "llvm-objcopy", "--remove-section=__DATA,__mod_init_func",
         "--globalize-symbol=__GLOBAL__sub_I_NativeKeyStoreEvents.cpp",
         ROOT / "build/apple-key-store-state/NativeKeyStoreEvents.o", ks_late])

    # 3. SoftwareAES (IOAESAccelerator required by AppleImage4 & Keychain on macOS 27.3)
    aes_dir = OUT / "software-aes"
    aes_dir.mkdir(exist_ok=True)
    aes_abi = json.loads((REF_SCRIPTS / f"software-aes-{BUILD}.json").read_text())
    require(aes_abi["kernelcache_sha256"] == abi["kernelcache_sha256"], "AES fixture mismatch")
    compile_cpp(ROOT / "drivers/SoftwareAES/NativeAES.cpp", aes_dir / "NativeAES.o", ("-DNATIVE_AES_DARWIN26=1",))
    aes_raw = (aes_dir / "NativeAES.o").read_bytes()
    aes_syms = object_symbols(aes_raw)
    aes_slots = [(int(t, 16), int(d, 16)) for t, d in aes_abi["slots"]]
    aes_pure = int(aes_abi["pure_target"], 16)
    aes_bindings = {n: int(v, 16) + slide for n, v in aes_abi["bindings"].items()}
    aes_family = ("19IOCryptoAccelerator", "16IOAESAccelerator")
    aes_own = ("__ZN9NativeAES", "__ZNK9NativeAES")
    aes_entries = object_vtable(aes_raw, aes_syms, "__ZTV9NativeAES", len(aes_slots) + 1)
    require(all(aes_entries[: len(aes_slots)]) and not aes_entries[len(aes_slots)], "NativeAES vtable length mismatch")
    for i, (name, word) in enumerate(aes_entries[: len(aes_slots)]):
        require((word >> 63) and ((word >> 48) & 1) and (((word >> 49) & 3) == 0) and (((word >> 32) & 0xFFFF) == aes_slots[i][1]),
                f"NativeAES slot {i} ({name}) PAC diversity mismatch")
        if not name.startswith(aes_own) and any(c in name for c in aes_family):
            require(aes_slots[i][0] != aes_pure, f"NativeAES abstract slot {i}")
            aes_bindings.setdefault(name, aes_slots[i][0] + slide)
    aes_used = {n for n, _, k in aes_syms if k == 1 and any(c in n for c in aes_family)}
    aes_used |= {e[0] for e in aes_entries[: len(aes_slots)] if not e[0].startswith(aes_own) and any(c in e[0] for c in aes_family)}
    aes_bind_objs = emit_bindings(
        aes_dir, "aes", {n: aes_bindings[n] for n in aes_used},
        lambda n: n.endswith("10gMetaClassE") or n.startswith("__ZTV"),
        sdk,
    )
    aes_late = aes_dir / "NativeAES.late.o"
    run([llvm / "llvm-objcopy", "--remove-section=__DATA,__mod_init_func",
         "--globalize-symbol=__GLOBAL__sub_I_NativeAES.cpp", aes_dir / "NativeAES.o", aes_late])
    compile_cpp(REF_PKG / "SoftwareAesProbe.cpp", aes_dir / "SoftwareAesProbe.o")

    # 4. SP11SamHidDevice (IOHIDDevice compiled against public IOHIDFamily headers + verified against hid-device-26C5035r.json)
    hid_dir = OUT / "sp11-sam-hid"
    hid_dir.mkdir(exist_ok=True)
    hid_hdr = ROOT / "refer/IOHIDFamily/IOHIDFamily"
    require((hid_hdr / "IOHIDDevice.h").is_file(), f"Missing IOHIDFamily headers at {hid_hdr}")
    hid_inc = hid_dir / "include"
    (hid_inc / "IOKit/hid").mkdir(parents=True, exist_ok=True)
    for h in hid_hdr.glob("*.h"):
        dst = hid_inc / "IOKit/hid" / h.name
        if not dst.exists():
            dst.symlink_to(h)
    hid_sys = ROOT / "refer/IOHIDFamily/IOHIDSystem/IOKit/hidsystem"
    if hid_sys.is_dir():
        hidsys_dir = hid_inc / "IOKit/hidsystem"
        hidsys_dir.mkdir(parents=True, exist_ok=True)
        for h in hid_sys.glob("*.h"):
            dst = hidsys_dir / h.name
            if not dst.exists():
                dst.symlink_to(h)

    macos_sdk = run(["xcrun", "--sdk", "macosx", "--show-sdk-path"], text=True).strip()
    sdk_kernel = Path(macos_sdk) / "System/Library/Frameworks/Kernel.framework/Versions/A/Headers"
    sam_hid_obj = hid_dir / "SP11SamHidDevice.o"
    compile_cpp(
        DEVICE / "drivers/sam-hid/SP11SamHidDevice.cpp",
        sam_hid_obj,
        ("-I", str(hid_inc), "-I", str(DEVICE / "drivers/sam-hid"),
         "-idirafter", str(sdk_kernel), "-Wno-deprecated-declarations", "-Wno-overloaded-virtual"),
    )
    hid_abi = json.loads((REF_SCRIPTS / f"hid-device-{BUILD}.json").read_text())
    hid_slots = [(int(t, 16), int(d, 16)) for t, d in hid_abi["slots"]]
    hid_pure = {i for i, (t, _) in enumerate(hid_slots) if t == PURE_TARGET}
    hid_bindings = {n: int(v, 16) + slide for n, v in hid_abi["bindings"].items()}
    by_div: dict[int, list[int]] = {}
    for i, (_, d) in enumerate(hid_slots):
        by_div.setdefault(d, []).append(i)

    hid_raw = sam_hid_obj.read_bytes()
    hid_syms = object_symbols(hid_raw)
    vt_names = ("__ZTV16SP11SamHidDevice", "__ZTV21SP11SamTrackpadDevice")
    slot_of: dict[str, int] = {}
    for vt_name in vt_names:
        hid_entries = object_vtable(hid_raw, hid_syms, vt_name, len(hid_slots))
        require(all(hid_entries), f"{vt_name}: missing entries in {len(hid_slots)}-slot IOHIDDevice vtable")
        for i, (name, word) in enumerate(hid_entries):
            require((word >> 63) and ((word >> 48) & 1) and (((word >> 49) & 3) == 0) and (((word >> 32) & 0xFFFF) == hid_slots[i][1]),
                    f"{vt_name} slot {i} ({name}) PAC diversity mismatch")
            if "11IOHIDDevice" in name:
                require(slot_of.setdefault(name, i) == i, f"{name}: inconsistent IOHIDDevice slot across vtables")
    for name in sorted({n for n, _, k in hid_syms if k == 1 and "11IOHIDDevice" in n} - set(hid_bindings)):
        if name in slot_of:
            slot = slot_of[name]
        else:
            matches = by_div.get(discriminator(name[1:]), [])
            require(len(matches) == 1, f"{name}: ambiguous IOHIDDevice discriminator")
            slot = matches[0]
        require(slot not in hid_pure, f"{name}: abstract IOHIDDevice slot {slot}")
        hid_bindings[name] = hid_slots[slot][0] + slide
    hid_bind_objs = emit_bindings(
        hid_dir, "hid", hid_bindings,
        lambda n: n in {"__ZN11IOHIDDevice10gMetaClassE", "__ZTV11IOHIDDevice"},
        sdk,
    )
    sam_hid_late = hid_dir / "SP11SamHidDevice.late.o"
    run([llvm / "llvm-objcopy", "--remove-section=__DATA,__mod_init_func",
         "--globalize-symbol=__GLOBAL__sub_I_SP11SamHidDevice.cpp", sam_hid_obj, sam_hid_late])

    # 5. ShengEthernet (en0 IOEthernetController for IOTimeSyncClockManager / clocksyncd / WindowServer)
    eth_dir = OUT / "ethernet"
    eth_dir.mkdir(exist_ok=True)
    eth_abi = json.loads((REF_SCRIPTS / f"net-ether-{BUILD}.json").read_text())
    require(eth_abi["kernelcache_sha256"] == abi["kernelcache_sha256"], "Ethernet fixture mismatch")
    ionet = ROOT / ".cache/IONetworkingFamily-188"
    if not (ionet / "IONetworkController.h").is_file():
        run(["git", "clone", "-q", "--depth", "1", "--branch", "IONetworkingFamily-188",
             "https://github.com/apple-oss-distributions/IONetworkingFamily.git", str(ionet)])
    ionet_inc = eth_dir / "include/IOKit"
    ionet_inc.mkdir(parents=True, exist_ok=True)
    if not (ionet_inc / "network").exists():
        (ionet_inc / "network").symlink_to(ionet)
    compile_cpp(
        REF_PKG / "ShengEthernet.cpp",
        eth_dir / "ShengEthernet.o",
        ("-I", str(eth_dir / "include"), "-idirafter", str(sdk_kernel),
         f'-DSHENG_ETHERNET_CONTROLLER_SIZE={eth_abi["instance_size"]}',
         f'-DSHENG_ETHERNET_INTERFACE_SIZE={eth_abi["interface_instance_size"]}'),
    )
    eth_raw = (eth_dir / "ShengEthernet.o").read_bytes()
    eth_syms = object_symbols(eth_raw)
    eth_pure = int(eth_abi["pure_target"], 16)
    eth_bindings = {n: int(v, 16) + slide for n, v in eth_abi["bindings"].items()}
    eth_family = tuple(
        f"{len(c)}{c}" for c in (
            "IONetworkController", "IOEthernetController", "IONetworkMedium",
            "IONetworkInterface", "IOEthernetInterface", "IOOutputQueue",
        )
    )
    eth_used = {n for n, _, k in eth_syms if k == 1 and any(c in n for c in eth_family)}

    def verify_eth_vtable(cls: str, base: str, slots: list[tuple[int, int]]) -> None:
        vt = f"__ZTV{len(cls)}{cls}"
        own = (f"__ZN{len(cls)}{cls}", f"__ZNK{len(cls)}{cls}")
        entries = object_vtable(eth_raw, eth_syms, vt, len(slots) + 1)
        require(all(entries[: len(slots)]) and not entries[len(slots)], f"{vt}: expected {len(slots)} {base} slots")
        override_slot: dict[str, int] = {}
        for i, (name, word) in enumerate(entries[: len(slots)]):
            require((word >> 63) and ((word >> 48) & 1) and (((word >> 49) & 3) == 0) and (((word >> 32) & 0xFFFF) == slots[i][1]),
                    f"{vt} slot {i} ({name}) PAC diversity mismatch")
            if name.startswith(own):
                override_slot[name[len(own[0]) if name.startswith(own[0]) else len(own[1]):]] = i
            elif any(c in name for c in eth_family):
                require(slots[i][0] != eth_pure, f"{vt} slot {i} abstract")
                eth_bindings.setdefault(name, slots[i][0] + slide)
        for name in sorted(eth_used - set(eth_bindings)):
            tail = next((name[len(q):] for q in (f"__ZN{len(base)}{base}", f"__ZNK{len(base)}{base}") if name.startswith(q)), None)
            if tail in override_slot:
                eth_bindings[name] = slots[override_slot[tail]][0] + slide
        eth_used.update(e[0] for e in entries[: len(slots)] if not e[0].startswith(own) and any(c in e[0] for c in eth_family))

    eth_slots = [(int(t, 16), int(d, 16)) for t, d in eth_abi["slots"]]
    if_slots = [(int(t, 16), int(d, 16)) for t, d in eth_abi["interface_slots"]]
    verify_eth_vtable("ShengEthernet", "IOEthernetController", eth_slots)
    verify_eth_vtable("ShengWifiInterface", "IOEthernetInterface", if_slots)
    missing_eth = sorted(eth_used - set(eth_bindings))
    require(not missing_eth, f"Missing IOEthernet bindings: {missing_eth[:5]}")
    eth_bind_objs = emit_bindings(
        eth_dir, "eth", {n: eth_bindings[n] for n in eth_used},
        lambda n: n.endswith("10gMetaClassE") or n.startswith("__ZTV"),
        sdk,
    )
    eth_late = eth_dir / "ShengEthernet.late.o"
    run([llvm / "llvm-objcopy", "--remove-section=__DATA,__mod_init_func",
         "--globalize-symbol=__GLOBAL__sub_I_ShengEthernet.cpp", eth_dir / "ShengEthernet.o", eth_late])

    # 6. SP11UsbXhci (AppleUSBXHCI subclass for Hamoa usb_1_ss0@0x0A600000 & usb_1_ss1@0x0A800000)
    usb_dir = OUT / "sp11-usb-xhci"
    usb_dir.mkdir(exist_ok=True)
    xhci_abi = json.loads((REF_SCRIPTS / f"usb-xhci-{BUILD}.json").read_text())
    require(xhci_abi["kernelcache_sha256"] == abi["kernelcache_sha256"], "AppleUSBXHCI fixture mismatch")
    xhci_slots = [(int(t, 16), int(d, 16)) for t, d in xhci_abi["slots"]]
    xhci_methods = {int(k): v for k, v in xhci_abi["methods"].items()}
    xhci_names = (
        {int(k): v for k, v in xhci_abi["macros"].items()}
        if "macros" in xhci_abi
        else {188: "XHCI_DESIRED_POWER", 315: "XHCI_READ64", 317: "XHCI_WRITE64"}
    )
    # Expose slot 420 (write32(void*, uint32_t, uint32_t), PAC div 0xcf44) for doorbell TRB diagnostics/coherency.
    if 420 in xhci_methods and xhci_slots[420][1] == 0xCF44:
        xhci_methods[420] = {"name": "opaque420_7631", "returns": "void", "parameters": "void *,uint32_t,uint32_t"}
        xhci_names[420] = "XHCI_WRITE32"
    xhci_header = "// Generated from reviewed AppleUSBXHCI ABI fixture; opaque private storage only.\n#pragma once\n#include <IOKit/IOService.h>\n"
    for slot_idx, macro in xhci_names.items():
        xhci_header += f'#define {macro} {xhci_methods[slot_idx]["name"]}\n'
    xhci_header += f"""class AppleUSBXHCI : public IOService {{
 OSDeclareAbstractStructors(AppleUSBXHCI)
 unsigned char originalPrivate[{xhci_abi['instance_size']}-sizeof(IOService)];
public:
 void free() override;
 bool init(OSDictionary *properties=nullptr) override;
 IOReturn setProperties(OSObject *) override;
 bool didTerminate(IOService *,IOOptionBits,bool *) override;
 void systemWillShutdown(IOOptionBits) override;
 void registerService(IOOptionBits options=0) override;
 bool start(IOService *) override;
 void stop(IOService *) override;
 bool open(IOService *,IOOptionBits options=0,void *arg=nullptr) override;
 void close(IOService *,IOOptionBits options=0) override;
 bool handleOpen(IOService *,IOOptionBits,void *) override;
 void handleClose(IOService *,IOOptionBits) override;
 bool handleIsOpen(const IOService *) const override;
 bool terminate(IOOptionBits options=0) override;
 bool matchPropertyTable(OSDictionary *,SInt32 *) override;
 bool attach(IOService *) override;
 IOWorkLoop *getWorkLoop() const override;
 IOReturn message(UInt32,IOService *,void *arg=nullptr) override;
 void PMstop() override;
 IOReturn setPowerState(unsigned long,IOService *) override;
 unsigned long maxCapabilityForDomainState(IOPMPowerFlags) override;
 unsigned long initialPowerStateForDomainState(IOPMPowerFlags) override;
 IOReturn powerStateWillChangeTo(IOPMPowerFlags,unsigned long,IOService *) override;
 IOReturn powerStateDidChangeTo(IOPMPowerFlags,unsigned long,IOService *) override;
"""
    xhci_base = xhci_abi.get("base_slots", 168)
    for i in range(xhci_base, len(xhci_slots)):
        m = xhci_methods[i]
        xhci_header += f' virtual {m["returns"]} {m["name"]}({m["parameters"]});\n'
    xhci_header += f'}};\nstatic_assert(sizeof(AppleUSBXHCI)=={xhci_abi["instance_size"]},"Original AppleUSBXHCI instance size");\n'
    (usb_dir / "OriginalUsbXhciABI.h").write_text(xhci_header)

    sp11_usb_src = DEVICE / "drivers/usb/SP11UsbXhci.cpp"
    sp11_usb_obj = usb_dir / "SP11UsbXhci.o"
    compile_cpp(
        sp11_usb_src,
        sp11_usb_obj,
        ("-I", str(usb_dir), "-I", str(DEVICE / "include"), "-I", str(DEVICE / "drivers/usb")),
    )
    sp11_usb_diag_obj = usb_dir / "SP11UsbDiag.o"
    compile_cpp(
        DEVICE / "drivers/usb/SP11UsbDiag.cpp",
        sp11_usb_diag_obj,
        ("-I", str(usb_dir), "-I", str(DEVICE / "include"), "-I", str(DEVICE / "drivers/usb")),
    )
    usb_raw = sp11_usb_obj.read_bytes()
    usb_syms = object_symbols(usb_raw)
    xhci_bindings = {n: int(v, 16) + slide for n, v in xhci_abi["bindings"].items()}
    xhci_vt = "__ZTV11SP11UsbXhci"
    xhci_entries = object_vtable(usb_raw, usb_syms, xhci_vt, len(xhci_slots))
    require(all(xhci_entries), f"{xhci_vt}: missing entries in {len(xhci_slots)}-slot AppleUSBXHCI vtable")
    for i, (name, word) in enumerate(xhci_entries):
        require(
            (word >> 63) and ((word >> 48) & 1) and (((word >> 49) & 3) == 0) and (((word >> 32) & 0xFFFF) == xhci_slots[i][1]),
            f"{xhci_vt} slot {i} ({name}) PAC diversity mismatch (want {xhci_slots[i][1]:#x})",
        )
        if "12AppleUSBXHCI" in name:
            require(
                xhci_bindings.setdefault(name, xhci_slots[i][0] + slide) == xhci_slots[i][0] + slide,
                f"{name}: conflicting AppleUSBXHCI target",
            )
        elif not name.startswith(("__ZN11SP11UsbXhci", "__ZNK11SP11UsbXhci")):
            require(i < xhci_base, f"{xhci_vt} slot {i} ({name}) unexpected non-IOService base slot")
    kernel_text = (
        range(*(int(x, 16) for x in xhci_abi["kernel_text"]))
        if "kernel_text" in xhci_abi
        else range(0xFFFFFE000B000000, 1 << 64)
    )
    xhci_io = {i for i, (t, _) in enumerate(xhci_slots[:xhci_base]) if t not in kernel_text and i not in (0, 1, 7)}
    for i in sorted(xhci_io):
        require(
            "12AppleUSBXHCI" in xhci_entries[i][0] or "SP11UsbXhci" in xhci_entries[i][0],
            f"{xhci_vt} slot {i} ({xhci_entries[i][0]}) must reach AppleUSBXHCI override",
        )
    xhci_slot_by_div = {d: i for i, (_, d) in enumerate(xhci_slots)}
    for name in sorted({n for n, _, k in usb_syms if k == 1 and "12AppleUSBXHCI" in n} - set(xhci_bindings)):
        slot_idx = xhci_slot_by_div.get(discriminator(name[1:]))
        require(slot_idx is not None, f"{name}: unknown AppleUSBXHCI symbol")
        xhci_bindings[name] = xhci_slots[slot_idx][0] + slide
    usb_bind_objs = emit_bindings(
        usb_dir, "usb", xhci_bindings,
        lambda n: n in {"__ZN12AppleUSBXHCI10gMetaClassE", "__ZTV12AppleUSBXHCI"},
        sdk,
    )
    sp11_usb_late = usb_dir / "SP11UsbXhci.late.o"
    run([llvm / "llvm-objcopy", "--remove-section=__DATA,__mod_init_func",
         "--globalize-symbol=__GLOBAL__sub_I_SP11UsbXhci.cpp", sp11_usb_obj, sp11_usb_late])

    archive = OUT / "libNativeLegacyDisplay.late.a"
    archive.unlink(missing_ok=True)
    objs = [
        legacy_late, *legacy_bind_objs,
        OUT / "LegacyDisplayProbe.o", OUT / "SP11GuiSupport27.o", gop_late,
        OUT / "KeyStoreProbe.o", ks_late,
        aes_late, *aes_bind_objs, aes_dir / "SoftwareAesProbe.o",
        sam_hid_late, *hid_bind_objs,
        eth_late, *eth_bind_objs,
        sp11_usb_late, sp11_usb_diag_obj, *usb_bind_objs,
    ]
    import hashlib
    run(["xcrun", "ar", "rcs", archive, *objs])
    src_hashes = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (
            ROOT / "drivers/GopFramebuffer/NativeLegacyDisplay.cpp",
            ROOT / "drivers/GopFramebuffer/NativeGOPPresenter.cpp",
            ROOT / "drivers/AppleKeyStoreState/NativeKeyStoreEvents.cpp",
            ROOT / "drivers/SoftwareAES/NativeAES.cpp",
        )
        if p.is_file()
    }
    (OUT / "build-report.json").write_text(
        json.dumps(
            {
                "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                "source_sha256": src_hashes,
                "kernelcache_sha256": abi["kernelcache_sha256"],
                "owned_legacy_slots": len(owned),
                "aes_slots": len(aes_slots),
                "hid_slots": len(hid_slots),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"SP11 GUI+HID PASS: {len(owned)} legacy owned, {len(aes_slots)} AES slots, {len(hid_slots)} IOHIDDevice slots -> {archive}")


if __name__ == "__main__":
    main()
