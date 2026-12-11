# SPDX-License-Identifier: MIT
"""Opt-in 12-core T6041 (J616cAP / mac16j, 26A428) guest profile & DT builder for SP11.

Stock J700 (T8140) kernelcache.release.mac17p compiles CpuDataEntries[6] (MAX_CPUS=6).
Stock J616c (T6041) kernelcache.release.mac16j (same 26A428 build, identical TXM and
SPTM ABI) compiles CpuDataEntries[16] across 3 clusters. Pruning its 16 CPUs (4+6+6)
to 12 CPUs (4+4+4) maps 1:1 onto the SP11 Snapdragon X1E80100's 3x4 Oryon v1 cores.

Default J700/A16 paths are untouched unless --t6041-12c is explicitly requested.
"""
from __future__ import annotations

import pathlib
import struct
from dataclasses import replace

import adreno
import appledt
import devicemodel as dm
import displaytiming
import guestprofile as gp
import i2cinput
import qcc2072wifi
from chipid import ChipIDBootSpec, populate_board_id, populate_chip_id, populate_image4_identity
from pmgrboot import VIRTUAL_ANE_STATES

ROOT = pathlib.Path(__file__).resolve().parents[1]
J616C_DIR = ROOT / 'downloads/extracted/j616cap'
J616C_KC = J616C_DIR / 'kernelcache.release.mac16j'
J616C_DT = J616C_DIR / 'DeviceTree.j616cap'
J616C_SPTM = J616C_DIR / 'sptm.t6041.release'
J616C_TXM = J616C_DIR / 'txm.macosx.release'
J616C_SEP = J616C_DIR / 'sep-firmware.j616c.RELEASE'

J616C_KC_SHA256 = '425443373a0fd1a7f5cac5a772aa18e43f40e6f71fe0f21cf8a468b33180983f'
J616C_DT_SHA256 = 'b1ea42ac9780776fbfdc3d82a89ca19a0db2e188b197eee779922207c00b520f'
J616C_SPTM_SHA256 = 'ef4a1012d00fa972edde3a78db71f5f5445fb6b9850a51310265f7d0640ef806'
J616C_TXM_SHA256 = 'b746aaba8d3c0874911a53bf51f9591854783aa6e7b02f25494c2d782eecd246'
J616C_SEP_SHA256 = 'e1e5caba4df67990fe3e3cd5802ae64926684057bfa36f2df6bbde11d9cf6f07'

# Verified from kernel.release.t6041.dSYM (slide 0x495c000 into mac16j)
J616C_VBAR = 0xfffffe000bc64000
J616C_PANIC_TRAP_PC = 0xfffffe000bcb8e30
J616C_FRAME_TYPE_INFO_VA = 0xfffffff02709e370
J616C_MSGBUFP_VA = 0xfffffe000ca73110
J616C_KEXT_SUMMARIES_VA = 0xfffffe000cb19a20

# Nodes kept under /device-tree/arm-io (everything else is cleanly pruned to
# prevent unbacked Apple silicon peripherals from stalling or faulting).
KEEP_ARM_IO = frozenset((
    'aic', 'aic-timebase', 'pmgr', 'pmp', 'wdt', 'dockchannel-uart',
    'ans', 'sart-ans',
    'qspi',
    'nub-spmi0',
    'sep', 'dart-sep',
    'aes', 'dart-sio',
    'adreno', 'adreno-display', 'dart-adreno', 'snapintosh-adreno', 'adreno-x2',
    'sam-uart-hid', 'bt-uart', 'i2c-hid-kbd', 'i2c-hid-tpd',
    'snap-sam-hid', 'snap-i2c-hid', 'snap-qcc2072',
))

KEEP_TOP_LEVEL = frozenset((
    'aliases', 'arm-io', 'chosen', 'cpus', 'defaults',
    'filesystems', 'filesystems-props', 'iboot-syscfg',
    'memory', 'options', 'osenvironments', 'pram', 'product',
))


def _remove_subtree(dt, path):
    for child in list(dt.children.get(path, ())):
        _remove_subtree(dt, child)
    dt.nodes.pop(path, None)
    dt.children.pop(path, None)
    parent = path.rsplit('/', 1)[0]
    if parent in dt.children and path in dt.children[parent]:
        dt.children[parent].remove(path)


def _prune_dangling_functions(dt):
    """Drop function-* properties referencing removed phandles so IOKit never waits on them."""
    live_phandles = set()
    for props in dt.nodes.values():
        ph = props.get('AAPL,phandle')
        if ph is not None and len(ph.value) == 4:
            live_phandles.add(struct.unpack('<I', bytes(ph.value))[0])
    removed = 0
    for path, props in dt.nodes.items():
        for k in list(props.keys()):
            if not k.startswith('function-'):
                continue
            v = bytes(props[k].value)
            if len(v) >= 4:
                target = struct.unpack_from('<I', v, 0)[0]
                if target not in live_phandles:
                    del props[k]
                    removed += 1
    return removed


def _prune_cpus_to_12(dt):
    """Prune 16 T6041 CPUs (4+6+6) to 12 CPUs (4+4+4) matching SP11's 3x4 Oryon v1 topology."""
    prefix = '/device-tree/cpus/'
    # Remove extra cores in cluster 1 (cpu8, cpu9) and cluster 2 (cpu14, cpu15)
    for drop in ('cpu8', 'cpu9', 'cpu14', 'cpu15'):
        if prefix + drop in dt.nodes:
            _remove_subtree(dt, prefix + drop)
    # Renumber cluster 2 cpu10..cpu13 -> cpu8..cpu11 with cpu-id=8..11, reg=0x200..0x203
    for i in range(4):
        old = f'{prefix}cpu{10 + i}'
        new = f'{prefix}cpu{8 + i}'
        props = dt.nodes.pop(old)
        children = dt.children.pop(old, [])
        dt.nodes[new] = props
        dt.children[new] = children
        idx = dt.children['/device-tree/cpus'].index(old)
        dt.children['/device-tree/cpus'][idx] = new
        dt.set(new, 'name', f'cpu{8 + i}\0'.encode())
        dt.set(new, 'cpu-id', struct.pack('<I', 8 + i))
        dt.set(new, 'reg', struct.pack('<I', 0x200 + i))
        dt.set(new, 'cluster-id', struct.pack('<I', 2))

    # Set uniform E cluster-type so XNU schedules all 12 homogeneous Oryon v1 cores without CLPC
    for i in range(12):
        node = f'{prefix}cpu{i}'
        dt.set(node, 'cluster-type', b'E\0')
        dt.set(node, 'state', b'running\0' if i == 0 else b'waiting\0')

    # Update PMGR clusters = (4, 0), (4, 4), (4, 8) and AIC #main-cpus = 12
    dt.set('/device-tree/arm-io/pmgr', 'clusters', struct.pack('<6H', 4, 0, 4, 4, 4, 8))
    dt.set('/device-tree/arm-io/aic', '#main-cpus', struct.pack('<I', 12))


def _prepare_t6041_pmgr(dt):
    """Strip unbacked T6041 PMGR features and publish nominal fixed performance tables."""
    pmgr = '/device-tree/arm-io/pmgr'
    props = dt.nodes[pmgr]
    for opt in ('hw-dpe-reg', 'cpu-apsc', 'soc-tvm', 'disp-tvm', 'disp2-tvm',
                'cpu-tvm', 'ave-tvm', 'gfx-tvm', 'dcs-tvm', 'afr-tvm',
                'ppt-thrtl', 'llc-thrtl', 'amx-thrtl', 'cpu-fixed-freq-pll-relock',
                'clpc', 'rosc-apply', 'volman-sw-err-check',
                'perf-groups', 'perf-counters', 'free-running-counter',
                'soc-dpe', 'axi2af-hack',
                'wake-time-events', 'snooze-counter',
                'pwrgateretention-workaround', 'ap-wake-sources',
                'check-ps-b4-sleep', 'device-check-ps-b4-sleep',
                'vdd-cio-rail-pg'):
        props.pop(opt, None)
    dt.put(pmgr, 'ap-wake-sources-disable', struct.pack('<I', 1))
    # Prune energy-counters entries for the 4 removed cores (PACC0_CPU4/5, PACC1_CPU4/5)
    # and renumber PACC1_CPU0..3_SRAM core indices (b0: 11..14 -> 9..12) to match 12 CPUs.
    ec_raw = bytes(props['energy-counters'].value)
    pruned_names = {
        b'PACC0_CPU4', b'PACC0_CPU5', b'PACC1_CPU4', b'PACC1_CPU5',
        b'PACC0_CPU4_SRAM', b'PACC0_CPU5_SRAM', b'PACC1_CPU4_SRAM', b'PACC1_CPU5_SRAM',
    }
    ec_out = bytearray()
    for off in range(0, len(ec_raw), 40):
        rec = bytearray(ec_raw[off:off + 40])
        cname = bytes(rec[8:40]).split(b'\x00', 1)[0]
        if cname in pruned_names:
            continue
        if cname.startswith(b'PACC1_CPU') and cname.endswith(b'_SRAM'):
            # Original b0 was 0xb..0xe (11..14); shift by -2 to 0x9..0xc (cores 8..11)
            rec[0] -= 2
        ec_out.extend(rec)
    dt.put(pmgr, 'energy-counters', bytes(ec_out))
    # Clear energy-counter link (u3) on pruned CPU rows in pmgr/devices (8, 9, 14, 15)
    devs = bytearray(props['devices'].value)
    for row in (8, 9, 14, 15):
        struct.pack_into('<I', devs, row * 48 + 12, 0)
    dt.put(pmgr, 'devices', bytes(devs))
    # Remove clpc and ppm subnodes under pmgr
    for child in list(dt.children.get(pmgr, ())):
        _remove_subtree(dt, child)
    # Publish nominal 1 GHz tables for CPU domains (1, 5, 13) and ANE (8) and indexed domains
    pd = bytes(props['perf-domains'].value)
    for off in range(0, len(pd), 28):
        dom, kind = pd[off], pd[off + 2]
        if kind == 1:
            entries = ((65536, 0),)
        elif dom == 8:
            entries = VIRTUAL_ANE_STATES
        else:
            entries = ((0, 0), (1, 0))
        encoded = b''.join(struct.pack('<II', *e) for e in entries)
        dt.put(pmgr, f'voltage-states{dom}', encoded)
        for pref in ('initial-performance', 'nominal-performance', 'boost-performance'):
            props.pop(f'{pref}{dom}', None)


def make_profile():
    base = gp.J700_26A428_XARS_UNIFORM_AUXKC_INSTALLED_ADRENO_METAL_DISPLAY_SKS_QUIET_SP11
    return replace(
        base,
        name='j616cap-26A428-sp11-12c',
        target='j616cap / T6041',
        firmware_subdir='j616cap',
        firmware=(
            ('kernelcache.release.mac16j', J616C_KC_SHA256),
            ('DeviceTree.j616cap', J616C_DT_SHA256),
            ('sptm.t6041.release', J616C_SPTM_SHA256),
            ('txm.macosx.release', J616C_TXM_SHA256),
            ('sep-firmware.j616c.RELEASE', J616C_SEP_SHA256),
        ),
        kernelcache='kernelcache.release.mac16j',
        devicetree='DeviceTree.j616cap',
        monitors=('sptm.t6041.release', 'txm.macosx.release'),
        critical_addresses=(('VBAR_EL1', J616C_VBAR),),
        sep_preload=replace(base.sep_preload, filename='sep-firmware.j616c.RELEASE',
                            sha256=J616C_SEP_SHA256, size=J616C_SEP.stat().st_size) if base.sep_preload else None,
        chip_id_boot=ChipIDBootSpec(0x6041, b'J616cAP', b'arm-io,t6041', board_id=0x06,
                                    certificate_production_status=True, security_domain=1),
        nvram_boot=replace(base.nvram_boot, bank_size=8192, common_end=4096) if base.nvram_boot else None,
        vbar=J616C_VBAR,
        panic_trap_pc=J616C_PANIC_TRAP_PC,
        frame_type_info_va=J616C_FRAME_TYPE_INFO_VA,
        monitor_stack_count=12,
        video_console=gp.VideoConsoleWitness(0xfffffe000cad3c38, 0xfffffe000cb4fd68, 0xfffffe000cb4fd6c),
        uniform_cpu_clusters=True,
    )


def activate(xb, *, rtc_epoch_us: int = 0):
    """Install T6041 12-core profile and DT builder into xnuboot module."""
    dm.T6041_MODE = True
    prof = make_profile()
    gp.PROFILES[prof.name] = prof
    xb.MONITOR_OFFSET = 0x07c00000
    xb.FRAMETABLE_OFFSET = 0x08000000
    xb.FRAMEMAP_OFFSET = 0x08100000
    xb.TABLE_OFFSET = 0x09a00000
    xb.SPTM_DATA_OFFSET = 0x0aa00000
    xb.SCRATCH_COUNT = 12
    xb.SCRATCH_SPAN = 12 * xb.SCRATCH_STRIDE
    # kernel.release.t6041 compiles MAX_CPUS=16 and _code_signing_init translates
    # all 16 HANDOFF_TXM_STACKS slots unconditionally regardless of DT CPU count.
    xb.TXM_STACK_SLOTS = 16
    xb.configure_guest(prof.name)
    xb.FIRMWARE_DIR = J616C_DIR
    xb.DEFAULT_KERNELCACHE = J616C_KC
    xb.DEFAULT_DEVICETREE = J616C_DT
    xb.DEFAULT_SPTM = J616C_SPTM
    xb.DEFAULT_TXM = J616C_TXM

    def build_t6041_dt(path=None, *, include_deferred=False):
        dt = appledt.DeviceTree(pathlib.Path(path or J616C_DT).read_bytes())
        populate_chip_id(dt, prof.chip_id_boot)
        populate_board_id(dt, prof.chip_id_boot)
        populate_image4_identity(dt, prof.chip_id_boot)
        # Match installed Preboot's global Cryptex1 manifest (apticket.j700ap.im4m)
        # so libignition verifies OS/App cryptexes without modifying Preboot on disk.
        dt.put('/device-tree', 'target-type', b'J700\x00')
        dt.put('/device-tree', 'compatible', b'J700AP\x00Mac17,5\x00AppleARM\x00')
        dt.put('/device-tree/chosen', 'chip-id', struct.pack('<I', 0x8140))
        dt.put('/device-tree/chosen', 'board-id', struct.pack('<I', 0x64))
        # Match SP11 sRGB OLED (no MacBook Pro notch or P3/10-bit surface forcing)
        if '/device-tree/product' in dt.nodes:
            dt.put('/device-tree/product', 'artwork-display-gamut', b'sRGB\x00')
            dt.nodes['/device-tree/product'].pop('partially-occluded-display', None)
            dt.put('/device-tree/product', 'device-perf-memory-class', struct.pack('<I', 8))
        resolved = dt.resolve_placeholders()
        dt.set_u32('/device-tree', 'clock-frequency', xb.TIMEBASE_HZ)

        _prune_cpus_to_12(dt)
        dt.put('/device-tree/cpus/cpu0', 'timebase-frequency', struct.pack('<I', xb.TIMEBASE_HZ))
        dt.put('/device-tree/cpus/cpu0', 'fixed-frequency', struct.pack('<I', xb.TIMEBASE_HZ))
        dt.put_u64('/device-tree/chosen', 'dram-base', xb.PHYS_BASE)
        dt.put_u64('/device-tree/chosen', 'dram-size', xb.REGION_SPAN)
        xb.populate_boot_nvram(dt, prof.nvram_boot)

        # Read UAT geometry before pruning sgx
        dt.monitor_uat_geometry = xb.private_uat_geometry(dt)

        # Prepare Adreno, SAM HID, Wi-Fi 7, Display timing on arm-io before pruning
        owned = [(r.base, r.size) for r in xb.owned_ranges()]
        if prof.adreno is not None:
            dt.adreno = adreno.prepare_tree(dt, xb.adreno_spec(), owned)
        if xb.GUEST_PROFILE.i2c_input is not None:
            dt.i2c_input = i2cinput.prepare_tree(dt, xb.GUEST_PROFILE.i2c_input, owned)
        if xb.QCC2072_WIFI is not None:
            dt.qcc2072_wifi = qcc2072wifi.prepare_tree(dt, xb.QCC2072_WIFI, owned)
        if xb.DISPLAY_TIMING is not None:
            dt.display_timing = displaytiming.advertise(dt, xb.DISPLAY_TIMING, owned)

        # Prepare PMGR & prune unused subtrees
        _prepare_t6041_pmgr(dt)
        if not include_deferred:
            for top in list(dt.children.get('/device-tree', ())):
                if top.rsplit('/', 1)[-1] not in KEEP_TOP_LEVEL:
                    _remove_subtree(dt, top)
            for child in list(dt.children.get('/device-tree/arm-io', ())):
                name = child.rsplit('/', 1)[-1]
                if name not in KEEP_ARM_IO and not name.startswith('snap'):
                    _remove_subtree(dt, child)
            # Inside nub-spmi0, keep only spmi-chapelL1-b (T6041 main PMU/RTC; drop btm)
            for child in list(dt.children.get('/device-tree/arm-io/nub-spmi0', ())):
                if child.rsplit('/', 1)[-1] != 'spmi-chapelL1-b':
                    _remove_subtree(dt, child)
            # Keep /arm-io/pmp metadata for ApplePMGR without matching RTBuddy(PMP)
            if '/device-tree/arm-io/pmp' in dt.nodes:
                dt.nodes['/device-tree/arm-io/pmp'].pop('compatible', None)
            _prune_dangling_functions(dt)

        # Populate DART IDs on retained DARTs (dart-sep, dart-sio, dart-adreno)
        dart_nodes = [n for n in sorted(dt.nodes)
                      if n.startswith('/device-tree/arm-io/dart-') and n.count('/') == 3]
        dt.dart_devices = []
        next_id = 0
        for dn in dart_nodes:
            wins = xb.device_windows(dt, dn.rsplit('/', 1)[1], '/device-tree/arm-io')
            if dn.endswith('/dart-adreno'):
                did = 31
            elif dn.endswith('/dart-sep'):
                did = 20
            elif dn.endswith('/dart-sio'):
                did = 21
            else:
                did = next_id
                next_id += 1
            dt.put(dn, 'dart-id', struct.pack('<I', did))
            dt.dart_devices.append((dn, did, wins))
        dt.dart_apf_slices = ()

        # Build exact T6041 device_models list
        models = []
        # 1. AIC3 (0x302400000, clamped below aic-timebase at 0x302580000; irqs=2624, event=0x18000)
        aic_base, aic_span = xb.device_windows(dt, 'aic')[0]
        tb_base, tb_span = xb.device_windows(dt, 'aic-timebase')[0]
        if aic_base < tb_base < aic_base + aic_span:
            aic_span = tb_base - aic_base
        models.append(dm.DeviceModel('/device-tree/arm-io/aic', dm.AIC3_FLAT_V1,
                                     aic_base, aic_span, (2624, 4096, 0x18000, 0xa, 0)))
        dt.put('/device-tree/arm-io/aic', 'aic-iack-offset', struct.pack('<Q', 0x18000))

        # 2. AIC-timebase (0x302580000+0x1000)
        models.append(dm.DeviceModel('/device-tree/arm-io/aic-timebase', dm.AOP_TIMEBASE_V1,
                                     tb_base, tb_span, (xb.TIMEBASE_HZ, 0, 0, 0, 0)))

        # 3. Watchdog (0x50836c000+0x4000) + SMC disarm (0x508330000+0x1000)
        wdt_base, wdt_span = xb.device_windows(dt, 'wdt')[0]
        models.append(dm.DeviceModel('/device-tree/arm-io/wdt', dm.WATCHDOG_WD1_V1,
                                     wdt_base, wdt_span, (xb.TIMEBASE_HZ, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/wdt', dm.WATCHDOG_SMC_DISARM_V1,
                                     0x508330000, 0x1000, (8, 0, 0, 0, 0)))

        # 4. T6041 PMGR 4 PS groups + AON fuses (arm-io ranges adds +0x200000000 to child regs)
        for grp, base_pa, span_sz in (
            (0, 0x502800000, 0x9000),
            (1, 0x502280000, 0x11000),
            (2, 0x288e80000, 0x1000),
            (3, 0x508300000, 0xd000),
        ):
            models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_T6041_PS_V1,
                                         base_pa, span_sz, (grp, span_sz, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_AON_FUSES_V1,
                                     0x508374000, 0x4000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_AON_COUNTER_CONFIG_V1,
                                     0x508370000, 0x1000, (6, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_AP_WAKE_MASK_V1,
                                     0x508004000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_CPU_CLUSTER_ACTIVE_V1,
                                     0x502820000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_SOC_GATE_POLICY_V1,
                                     0x50282c000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_SOC_GATE_POLICY_V1,
                                     0x5029dc000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_SOC_GATE_POLICY_V1,
                                     0x5022d0000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_LLT_DISABLED_V1,
                                     0x502920000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PTD_PMP_ACTIVE_V1,
                                     0x5003c0000, 0x14000, (0x10000, 0x1a8, 0x1b8, 8, dm.PMP_ACTIVE_MASK)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PTD_IRQ_CONFIG_V1,
                                     0x5003d8000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMC_ENABLE_POLICY_V1,
                                     0x5048ac000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMC_RMBS_REQUEST_V1,
                                     0x504860000, 0x1000, (0, 0, 0, 0, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMC_DVMR_CONFIG_V1,
                                     0x5048a4000, 0x6000, (0, 0, 0, 0, 0)))
        # 4b. 3-cluster ACC perf/DVMR/boot-policy/energy banks (0x210.., 0x211.., 0x212..)
        for cl in range(3):
            cbase = 0x210000000 + cl * 0x1000000
            models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_CPU_PERF_BOOT_V1,
                                         cbase + 0xe78000, 0x1000, (cl, 0, 0, 0, 0)))
            models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_DVMR_WEIGHTS_V1,
                                         cbase + 0xe70000, 0x1000, (cl, 0, 0, 0, 0)))
            models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_ACC_PERF_RESTORE_V1,
                                         cbase + 0xe20000, 0x2000, (cl, 0, 0, 0, 0)))
            models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_ACC_BOOT_POLICY_V1,
                                         cbase + 0xe44000, 0x1000, (cl, 0, 0, 0, 0)))
            models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_ENERGY_RESTORE_V1,
                                         cbase + 0xe48000, 0x1000, (0, 0, 0, 0, 0)))
            for core in range(4):
                models.append(dm.DeviceModel('/device-tree/arm-io/pmgr', dm.PMGR_ENERGY_RESTORE_V1,
                                             cbase + 0x59000 + core * 0x100000, 0x1000, (0, 0, 0, 0, 0)))

        # 5. CoreSight lock registers for all 12 CPUs (3x4 clusters)
        for cpu in range(12):
            cs_pa = 0x210010000 + (cpu // 4) * 0x1000000 + (cpu % 4) * 0x100000
            models.append(dm.DeviceModel(f'/device-tree/cpus/cpu{cpu}', dm.CORESIGHT_LOCK_V1,
                                         cs_pa, 0x1000, (cpu, 0, 0, 0, 0)))

        # 6. SPMI0 with virtual PMU RTC (0x509000000, IRQ 832) + QSPI (NOR/IONVRAM)
        models.append(dm.DeviceModel('/device-tree/arm-io/nub-spmi0', dm.SPMI_PMU_RTC_V1,
                                     0x509000000, 0x18000,
                                     (0x14000, 0x4000, 832, rtc_epoch_us, dm.PMU_RTC_CONTRACT)))
        if '/device-tree/arm-io/qspi' in dt.nodes:
            qspi_base, _ = xb.device_windows(dt, 'qspi')[0]
            models.append(dm.DeviceModel('/device-tree/arm-io/qspi', dm.QSPI_BOOT_V1,
                                         qspi_base, 0x5000, (0, 0, 0, 0, 0)))

        # 7. AES software mode (0x42900c000+0x4000, IRQ 0x626) + key-disable (0x508340000+0x8000) + dart-sio
        models.append(dm.DeviceModel('/device-tree/arm-io/aes', dm.AES_SOFTWARE_V1,
                                     0x42900c000, 0x4000, (5, 42, 0x626, 21, 1)))
        models.append(dm.DeviceModel('/device-tree/arm-io/aes', dm.AES_NO_KEYS_V1,
                                     0x508340000, 0x8000, (0x0, 0x4, 0x8, 0xc, 0)))
        models.append(dm.DeviceModel('/device-tree/arm-io/dart-sio', dm.DART_T8110_V1,
                                     0x429060000, 0x20000, (16, dm.DART_SIO_BOOT_V1, 0x633, 36, 1 << 21)))

        # 8. SEP ASC mailbox (0x406600000+0x9000, IRQs outbox=669/0x29d, inbox=666/0x29a) + dart-sep (0x404c80000, IRQ 676)
        models.append(dm.DeviceModel('/device-tree/arm-io/sep', dm.SEP_ASC_MAILBOX_V1,
                                     0x406600000, 0x9000, (8, 1, 669, 666, 59)))
        models.append(dm.DeviceModel('/device-tree/arm-io/dart-sep', dm.DART_T8110_V1,
                                     0x404c80000, 0x20000, (3, dm.DART_SEP_BOOT_V1, 676, 36, 1 << 20)))

        # 9. Virtual Adreno DART if present
        if '/device-tree/arm-io/dart-adreno' in dt.nodes:
            ad_base, ad_span = xb.device_windows(dt, 'dart-adreno')[0]
            models.append(dm.DeviceModel('/device-tree/arm-io/dart-adreno', dm.DART_T8110_V1,
                                         ad_base, ad_span, (16, dm.DART_ADRENO_BOOT_V1, 0, 36, 1 << 31)))

        # 10. Virtual ANS2 NVMe (0x209600000 + 0x20dcc0000, IRQs 0x5fd, 0x5fa, 0xa17)
        if prof.ans_boot is not None:
            reservation = xb.ans_reservation()[0]
            # Publish minimal ANS2 firmware/pre-loaded properties
            ans_node = '/device-tree/arm-io/ans'
            dt.put(ans_node, 'nvme-queue-entries', struct.pack('<I', 64))
            ans_nub = ans_node + dm.ANS_NUB
            if ans_nub in dt.nodes:
                for k, v in dm.ans_firmware_state(reservation):
                    dt.put(ans_nub, k, v)
            models.append(dm.DeviceModel(ans_node, dm.ANS_ASC_V1,
                                         *dm.ANS_ASC_WINDOW_T6041, (reservation, 0x5fd, 0x5fa, 0, 0)))
            models.append(dm.DeviceModel(ans_node, dm.ANS_NVME_V1,
                                         *dm.ANS_NVME_WINDOW_T6041,
                                         (reservation, prof.ans_boot.disk_bytes, 0xa17,
                                          dm.ANS_WINDOW_MODE if prof.ans_boot.window else 0, 0)))

        dm.device_model_words(models)
        dt.device_models = models

        if prof.sip_lp_sip0 is not None:
            xb.local_boot_policy(dt, prof.sip_lp_sip0)
        if prof.apfs_without_sep and prof.installed_root:
            xb.filesystems_without_sep(dt)
        dt.deferred_nodes = ()
        if prof.adreno is not None and prof.adreno.display_slot and not include_deferred:
            dt.display_slot = adreno.display_slot(dt, prof.adreno.panel_size)
        dt.resolved = resolved
        return dt

    xb.build_devicetree = build_t6041_dt
    return prof
