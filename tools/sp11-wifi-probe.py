#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Surface Pro 11 WCN7850 (17cb:1107) Wi-Fi 7 Q1N1 probe (Gates X12a-X12c).

Default mode (`survey`) is strictly read-only per docs/SP11-WIFI-STUDY.md
section 3.2: checks GCC PCIE_4 power/clock gates (S1), TLMM GPIOs (S2), PARF
LTSSM (S3), ACPI MCFG / ECAM config space (S4), and PCIe SMMU (S5).

Opt-in `--bhi` (Gate X12b) temporarily sets EP CMD.MEM_EN=1 (BME=0) to read
MHI/BHI registers and SoC hardware version (via WCN7850 window reg 0x310C),
then restores CMD.

Opt-in `--mission` (Gate X12c, requires local linux-firmware WCN7850/hw2.0
files) boots amss.bin via BHI/BHIE, discovers QRTR WLFW (0x45), runs QMI
IND_REGISTER -> HOST_CAP -> MEM_REQ/RESP -> CAP_REQ -> REGDB -> BOARD -> M3
-> FW_READY (0x38) -> INI -> WLAN_CFG -> WLAN_MODE (MISSION, zero radio TX),
then executes WCN7850 SoC global reset (BAR0+0x3008) + MHI reset back to PBL
and restores RP/EP PCI command registers.
"""
from __future__ import annotations

import argparse
import fcntl
import os
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

# Verified Hamoa / Denali pcie4 & WCN7850 hw2.0 addresses (docs/SP11-WIFI-STUDY.md).
GCC_PCIE_4_GDSC = 0x0016B004
GCC_PCIE_4_PHY_GDSC = 0x0016C000
GCC_PCIE_4_CFG_AHB_CLK = 0x0016B034
GCC_PCIE_4_SLV_AXI_CLK = 0x0016B01C
TLMM_BASE = 0x0F100000
PARF_LTSSM = 0x01C081B0
PARF_BDF_TO_SID_CFG = 0x01C0AC00
PCIE_SMMU_BASE = 0x15400000

WCN7850_VID_DID = 0x110717CB
WCN7850_WINDOW_REG = 0x310C
WCN7850_SOC_HW_VER_ADDR = 0x01B00000
WCN7850_SOC_GLOBAL_RESET = 0x3008

MHI_CHUNK = 0x80000
MHI_ARENA_SZ = 0x110000
MHI_CTX_SZ = 44
MHI_CH_TX, MHI_CH_RX = 20, 21
MHI_OFF = dict(
    CHCTX=0x0000, EVCTX=0x2000, CMDCTX=0x3000,
    CMDRING=0x4000, EV0RING=0x5000, EV1RING=0x6000,
    TXRING=0x7000, RXRING=0x8000, RXDATA=0x10000, TXDATA=0x90000,
)

WCN7850_GPIOS = (
    ('VREG_WCN_3P3', 214),
    ('WLAN_EN', 117),
    ('BT_EN', 116),
    ('PERST_N', 146),
    ('CLKREQ_N', 147),
    ('WAKE_N', 148),
)


def gates_ok(g1: int, g2: int, g3: int, g4: int) -> bool:
    """Return True iff PCIE_4 and PHY GDSCs are ON (bit 31=1) and clocks ON (bit 31=0)."""
    return bool((g1 >> 31) & 1) and bool((g2 >> 31) & 1) and not ((g3 >> 31) & 1) and not ((g4 >> 31) & 1)


def qmi_tlv(tag: int, val: bytes) -> bytes:
    if not (0 <= tag <= 0xFF) or len(val) > 0xFFFF:
        raise ValueError(f'invalid QMI TLV tag={tag} len={len(val)}')
    return struct.pack('<BH', tag, len(val)) + val


def parse_qmi_tlvs(buf: bytes) -> dict[int, bytes]:
    out: dict[int, bytes] = {}
    i = 0
    while i + 3 <= len(buf):
        tag, length = struct.unpack_from('<BH', buf, i)
        i += 3
        if i + length > len(buf):
            raise ValueError('truncated QMI TLV')
        out[tag] = buf[i:i + length]
        i += length
    if i != len(buf):
        raise ValueError('trailing bytes in QMI TLV buffer')
    return out


def qrtr_v1_frame(qtype: int, sn: int, sp: int, dn: int, dp: int, body: bytes, confirm: int = 0) -> bytes:
    pad = (len(body) + 3) & ~3
    return struct.pack('<8I', 1, qtype, sn, sp, confirm, len(body), dn, dp) + body + b'\x00' * (pad - len(body))


def build_bdf_segments(blob: bytes, board_id: int, bdf_type: int, max_chunk: int = 6144) -> list[bytes]:
    if not blob or max_chunk <= 0:
        raise ValueError('empty BDF blob or invalid chunk size')
    segs: list[bytes] = []
    total = len(blob)
    for seg_id, off in enumerate(range(0, total, max_chunk)):
        part = blob[off:off + max_chunk]
        rem = total - off
        end_flag = 1 if rem == len(part) else 0
        segs.append(
            qmi_tlv(0x01, b'\x01')
            + qmi_tlv(0x10, struct.pack('<I', board_id))
            + qmi_tlv(0x11, struct.pack('<I', rem))
            + qmi_tlv(0x12, struct.pack('<I', seg_id))
            + qmi_tlv(0x13, struct.pack('<H', len(part)) + part)
            + qmi_tlv(0x14, bytes([end_flag]))
            + qmi_tlv(0x15, bytes([bdf_type]))
        )
    return segs


def _wr64_bar(p, bar0: int, off: int, val: int) -> None:
    p.write32(bar0 + off + 4, (val >> 32) & 0xFFFFFFFF)
    p.write32(bar0 + off, val & 0xFFFFFFFF)


def _wcn_reset(p, rp: int, ep: int, bar0: int, rp_cmd0: int, ep_cmd0: int) -> int:
    """Stop DMA, issue WCN7850 SoC global reset + MHI reset, and restore PCI command words."""
    p.write32(ep + 0x04, 0x0002)
    p.write32(bar0 + WCN7850_SOC_GLOBAL_RESET, 1)
    time.sleep(0.025)
    p.write32(bar0 + 0x38, 0x2)
    for _ in range(100):
        if (p.read32(bar0 + 0x38) & 0x2) == 0:
            break
        time.sleep(0.01)
    bhioff = p.read32(bar0 + 0x28)
    ee = p.read32(bar0 + bhioff + 0x28) if 0 < bhioff < 0x1000 else -1
    p.write32(ep + 0x04, ep_cmd0)
    p.write32(rp + 0x04, rp_cmd0)
    return ee


def run_survey(p, info: dict) -> dict:
    import nvme_m3

    g1, g2 = p.read32(GCC_PCIE_4_GDSC), p.read32(GCC_PCIE_4_PHY_GDSC)
    g3, g4 = p.read32(GCC_PCIE_4_CFG_AHB_CLK), p.read32(GCC_PCIE_4_SLV_AXI_CLK)
    ok = gates_ok(g1, g2, g3, g4)
    print(f'S1 Gates: PCIE4_GDSC={g1:#010x} PHY_GDSC={g2:#010x} CFG_AHB={g3:#010x} SLV_AXI={g4:#010x} -> OK={ok}')
    for name, gpio in WCN7850_GPIOS:
        base = TLMM_BASE + gpio * 0x1000
        cfg, io = p.read32(base), p.read32(base + 4)
        print(f'S2 {name:12s} (GPIO {gpio:3d}): func={(cfg>>2)&0xf} oe={(cfg>>9)&1} in={io&1} out={(io>>1)&1}')
    res = {'gates_ok': ok, 'rp': None, 'ep': None, 'bar0': None}
    if not ok:
        print('Verdict: ABSENT (S1 gate off — stopping before controller/config reads)')
        return res

    ltssm = p.read32(PARF_LTSSM)
    bdf2sid = p.read32(PARF_BDF_TO_SID_CFG)
    print(f'S3 PARF: LTSSM={ltssm:#010x} (state={ltssm&0x3f:#x}, en={(ltssm>>8)&1}) BDF_TO_SID={bdf2sid:#010x}')

    hw = nvme_m3.Hw(p)
    mcfg = nvme_m3.acpi_table(hw, info['acpi_rsdp'], b'MCFG')
    for i in range((len(mcfg) - 44) // 16):
        ebase, seg, b0, b1, _ = struct.unpack_from('<QHBBI', mcfg, 44 + i * 16)
        if 0x7C000000 <= ebase <= 0x7D000000:
            ep = ebase + (1 << 20)
            rp_id, ep_id = p.read32(ebase), p.read32(ep)
            ep_cmd, ep_sub = p.read32(ep + 0x04) & 0xFFFF, p.read32(ep + 0x2C)
            bars = [p.read32(ep + 0x10 + 4 * k) for k in range(4)]
            bar0 = (bars[0] & ~0xF) | (bars[1] << 32)
            print(f'S4 seg={seg} ECAM={ebase:#x}: RP={rp_id:#010x} EP={ep_id:#010x} SUB={ep_sub:#010x} CMD={ep_cmd:#06x} BAR0={bar0:#x}')
            res.update({'rp': ebase, 'ep': ep, 'bar0': bar0, 'ep_id': ep_id, 'ep_sub': ep_sub})
            break
    cr0 = p.read32(PCIE_SMMU_BASE + 0x20)
    print(f'S5 PCIe SMMU ({PCIE_SMMU_BASE:#x}): CR0={cr0:#010x} ({"BYPASS" if (cr0 & 1) == 0 else "ENABLED"})')
    return res


def run_bhi_probe(p, ep: int, bar0: int) -> None:
    cmd0 = p.read32(ep + 0x04) & 0xFFFF
    p.write32(ep + 0x04, (cmd0 & ~0x4) | 0x2)
    try:
        bhioff, bhieoff = p.read32(bar0 + 0x28), p.read32(bar0 + 0x2C)
        st = p.read32(bar0 + 0x48)
        ee = p.read32(bar0 + bhioff + 0x28) if 0 < bhioff < 0x1000 else -1
        old_win = p.read32(bar0 + WCN7850_WINDOW_REG)
        p.write32(bar0 + WCN7850_WINDOW_REG, (1 << 30) | ((WCN7850_SOC_HW_VER_ADDR >> 19) & 0x3F))
        soc_ver = p.read32(bar0 + 0x80000 + (WCN7850_SOC_HW_VER_ADDR & 0x7FFFF))
        p.write32(bar0 + WCN7850_WINDOW_REG, old_win)
        print(f'X12b BHI: BHIOFF={bhioff:#x} BHIEOFF={bhieoff:#x} STATUS={st:#x} EXECENV={ee} SOC_VER={soc_ver:#010x} (major={(soc_ver>>8)&0xf})')
    finally:
        p.write32(ep + 0x04, cmd0)


def run_mission(p, rp: int, ep: int, bar0: int, fw_dir: Path, arena: int) -> None:
    import sp11gpu
    import sp11_wifi_board as wb

    amss = (fw_dir / 'amss.bin').read_bytes()
    m3 = (fw_dir / 'm3.bin').read_bytes()
    b2 = (fw_dir / 'board-2.bin').read_bytes()

    s = sp11gpu.SP11Session(p, allow_writes=True)
    sbl_pa, vec_pa, seg_base = arena + 0x200000, arena + 0x280000, arena + 0x300000
    m3_pa, mem_alloc = arena + 0xC00000, arena + 0x1000000
    skip = MHI_CHUNK if len(amss) >= MHI_CHUNK + 4 and amss[MHI_CHUNK:MHI_CHUNK + 4] == b'\x7fELF' else 0
    bhie_data = amss[skip:]
    n_seg = (len(bhie_data) + MHI_CHUNK - 1) // MHI_CHUNK

    p.writemem(sbl_pa, amss[:MHI_CHUNK]); s.dc_cvac(sbl_pa, MHI_CHUNK)
    vecs = bytearray()
    for i in range(n_seg):
        seg = bhie_data[i * MHI_CHUNK:(i + 1) * MHI_CHUNK]
        pa = seg_base + i * MHI_CHUNK
        p.writemem(pa, seg); s.dc_cvac(pa, len(seg))
        vecs += struct.pack('<QQ', pa, len(seg))
    p.writemem(vec_pa, bytes(vecs)); s.dc_cvac(vec_pa, len(vecs))
    p.writemem(m3_pa, m3); s.dc_cvac(m3_pa, len(m3))

    rp_cmd0 = p.read32(rp + 0x04) & 0xFFFF
    ep_cmd0 = p.read32(ep + 0x04) & 0xFFFF
    p.write32(rp + 0x04, rp_cmd0 | 0x0006)
    p.write32(ep + 0x04, 0x0006)
    try:
        bhioff, bhieoff = p.read32(bar0 + 0x28), p.read32(bar0 + 0x2C)
        chdb, erdb, cfg = p.read32(bar0 + 0x18), p.read32(bar0 + 0x20), p.read32(bar0 + 0x10)
        if p.read32(bar0 + 0x48) & 4:
            p.write32(bar0 + 0x38, 0x2)
            for _ in range(100):
                if (p.read32(bar0 + 0x38) & 2) == 0:
                    break
                time.sleep(0.01)

        buf = bytearray(MHI_ARENA_SZ)
        def set_ctx(off: int, ring_off: int, count: int) -> None:
            struct.pack_into('<QQQQ', buf, off + 12, arena + ring_off, count * 16, arena + ring_off, arena + ring_off)
        set_ctx(MHI_OFF['CMDCTX'], MHI_OFF['CMDRING'], 128)
        for e, (ring_off, n) in enumerate([(MHI_OFF['EV0RING'], 32), (MHI_OFF['EV1RING'], 256)]):
            off = MHI_OFF['EVCTX'] + e * MHI_CTX_SZ
            struct.pack_into('<III', buf, off, (1 << 16) if e else 0, 1, e)
            set_ctx(off, ring_off, n)
            struct.pack_into('<Q', buf, off + 36, arena + ring_off + (n - 1) * 16)
        for ch, (ring_off, ctype) in [(MHI_CH_TX, (MHI_OFF['TXRING'], 1)), (MHI_CH_RX, (MHI_OFF['RXRING'], 2))]:
            off = MHI_OFF['CHCTX'] + ch * MHI_CTX_SZ
            struct.pack_into('<III', buf, off, 1 | (2 << 8), ctype, 1)
            set_ctx(off, ring_off, 64)
        p.writemem(arena, bytes(buf)); s.dc_cvac(arena, MHI_ARENA_SZ)

        p.write32(bar0 + bhioff + 0x08, sbl_pa & 0xFFFFFFFF); p.write32(bar0 + bhioff + 0x0C, sbl_pa >> 32)
        p.write32(bar0 + bhioff + 0x10, MHI_CHUNK); p.write32(bar0 + bhioff + 0x2C, 0); p.write32(bar0 + bhioff + 0x18, 1)
        ctx_pub = bhie_sent = False
        t0 = time.monotonic()
        while time.monotonic() - t0 < 8.0:
            st, ctl, ee = p.read32(bar0 + 0x48), p.read32(bar0 + 0x38), p.read32(bar0 + bhioff + 0x28)
            if not ctx_pub and (st & 1):
                _wr64_bar(p, bar0, 0x58, arena + MHI_OFF['CHCTX'])
                _wr64_bar(p, bar0, 0x60, arena + MHI_OFF['EVCTX'])
                _wr64_bar(p, bar0, 0x68, arena + MHI_OFF['CMDCTX'])
                _wr64_bar(p, bar0, 0x80, arena); _wr64_bar(p, bar0, 0x98, arena)
                _wr64_bar(p, bar0, 0x88, arena + (64 << 20) - 1); _wr64_bar(p, bar0, 0xA0, arena + (64 << 20) - 1)
                p.write32(bar0 + 0x10, (cfg & 0xFFFF) | (2 << 16))
                _wr64_bar(p, bar0, erdb, arena + MHI_OFF['EV0RING'] + 31 * 16)
                _wr64_bar(p, bar0, erdb + 8, arena + MHI_OFF['EV1RING'] + 255 * 16)
                p.write32(bar0 + 0x38, (ctl & ~0xFF00) | (2 << 8))
                ctx_pub = True
            if not bhie_sent and ee == 1:
                _wr64_bar(p, bar0, bhieoff + 0x2C, vec_pa)
                p.write32(bar0 + bhieoff + 0x34, len(vecs))
                p.write32(bar0 + bhieoff + 0x3C, 1)
                bhie_sent = True
            if bhie_sent and ee == 2 and ((st >> 8) & 0xFF) == 2:
                print(f'X12c: AMSS Mission Mode in {time.monotonic() - t0:.2f}s (EE=2 MHI=M0)')
                break
            time.sleep(0.02)
        else:
            raise RuntimeError('WCN7850 BHI/BHIE boot timeout')

        _wr64_bar(p, bar0, chdb + 127 * 8, 1)
        cmd_w, tx_w, rx_w, ev1_r, qtxn, pending_tx = [0], [0], [0], [0], [1], [0]
        wlfw: list[int | None] = [None, None]

        def mhi_cmd(ch: int) -> None:
            off = MHI_OFF['CMDRING'] + cmd_w[0] * 16
            p.writemem(arena + off, struct.pack('<QII', 0, 0, (ch << 24) | (18 << 16))); s.dc_cvac(arena + off, 16)
            cmd_w[0] = (cmd_w[0] + 1) % 128
            p.writemem(arena + MHI_OFF['CMDCTX'] + 36, struct.pack('<Q', arena + MHI_OFF['CMDRING'] + cmd_w[0] * 16))
            s.dc_cvac(arena + MHI_OFF['CMDCTX'] + 36, 8)
            _wr64_bar(p, bar0, 0x70, arena + MHI_OFF['CMDRING'] + cmd_w[0] * 16)

        def post_rx(cnt: int) -> None:
            for _ in range(cnt):
                i = rx_w[0]
                p.writemem(arena + MHI_OFF['RXRING'] + i * 16, struct.pack('<QII', arena + MHI_OFF['RXDATA'] + i * 8192, 8192, (2 << 16) | (1 << 9)))
                s.dc_cvac(arena + MHI_OFF['RXRING'] + i * 16, 16)
                rx_w[0] = (i + 1) % 64
            p.writemem(arena + MHI_OFF['CHCTX'] + MHI_CH_RX * MHI_CTX_SZ + 36, struct.pack('<Q', arena + MHI_OFF['RXRING'] + rx_w[0] * 16))
            s.dc_cvac(arena + MHI_OFF['CHCTX'] + MHI_CH_RX * MHI_CTX_SZ + 36, 8)
            _wr64_bar(p, bar0, chdb + MHI_CH_RX * 8, arena + MHI_OFF['RXRING'] + rx_w[0] * 16)

        def mhi_tx(payload: bytes) -> None:
            i = tx_w[0]
            p.writemem(arena + MHI_OFF['TXDATA'] + i * 8192, payload); s.dc_cvac(arena + MHI_OFF['TXDATA'] + i * 8192, len(payload))
            p.writemem(arena + MHI_OFF['TXRING'] + i * 16, struct.pack('<QII', arena + MHI_OFF['TXDATA'] + i * 8192, len(payload), (2 << 16) | (1 << 9)))
            s.dc_cvac(arena + MHI_OFF['TXRING'] + i * 16, 16)
            tx_w[0] = (i + 1) % 64
            p.writemem(arena + MHI_OFF['CHCTX'] + MHI_CH_TX * MHI_CTX_SZ + 36, struct.pack('<Q', arena + MHI_OFF['TXRING'] + tx_w[0] * 16))
            s.dc_cvac(arena + MHI_OFF['CHCTX'] + MHI_CH_TX * MHI_CTX_SZ + 36, 8)
            _wr64_bar(p, bar0, chdb + MHI_CH_TX * 8, arena + MHI_OFF['TXRING'] + tx_w[0] * 16)

        def poll_qmi(wait_s: float = 0.3, stop_on: int | None = None, wait_resume: bool = False):
            out = []
            t_end = time.monotonic() + wait_s
            while time.monotonic() < t_end:
                s.dc_civac(arena + MHI_OFF['EVCTX'] + MHI_CTX_SZ, MHI_CTX_SZ)
                rp = struct.unpack('<Q', p.readmem(arena + MHI_OFF['EVCTX'] + MHI_CTX_SZ + 28, 8))[0]
                end = (rp - (arena + MHI_OFF['EV1RING'])) // 16
                if ev1_r[0] != end:
                    while ev1_r[0] != end:
                        idx = ev1_r[0]
                        s.dc_civac(arena + MHI_OFF['EV1RING'] + idx * 16, 16)
                        ptr, d0, d1 = struct.unpack('<QII', p.readmem(arena + MHI_OFF['EV1RING'] + idx * 16, 16))
                        ev1_r[0] = (idx + 1) % 256
                        etype, ch, dlen = (d1 >> 16) & 0xFF, d1 >> 24, d0 & 0xFFFF
                        if etype == 0x22 and ch == MHI_CH_RX and dlen >= 16:
                            slot = (ptr - (arena + MHI_OFF['RXRING'])) // 16
                            s.dc_civac(arena + MHI_OFF['RXDATA'] + slot * 8192, dlen)
                            raw = p.readmem(arena + MHI_OFF['RXDATA'] + slot * 8192, dlen)
                            if raw[0] == 3:
                                qtype, cnf_rx, qlen, sn, sp, dn, dp = struct.unpack_from('<BBxIHHHH', raw, 1)
                                body = raw[16 + raw[3]:16 + raw[3] + qlen]
                            else:
                                _, qtype, sn, sp, cnf_rx, qlen, dn, dp = struct.unpack_from('<8I', raw, 0)
                                body = raw[32:32 + qlen]
                            if qtype == 4 and len(body) >= 20:
                                _, svc, _, nd, pt = struct.unpack_from('<5I', body, 0)
                                if svc == 0x45:
                                    wlfw[0], wlfw[1] = nd, pt
                            elif qtype == 7:
                                pending_tx[0] = 0
                            elif qtype == 1 and len(body) >= 7:
                                if cnf_rx:
                                    mhi_tx(qrtr_v1_frame(7, 1, 100, sn, sp, struct.pack('<5I', 7, 1, 100, 0, 0)))
                                qt, qtx, qid, ql = struct.unpack_from('<BHHH', body, 0)
                                out.append((qt, qtx, qid, parse_qmi_tlvs(body[7:7 + ql])))
                            post_rx(1)
                    widx = (ev1_r[0] - 1) % 256
                    p.writemem(arena + MHI_OFF['EVCTX'] + MHI_CTX_SZ + 36, struct.pack('<Q', arena + MHI_OFF['EV1RING'] + widx * 16))
                    s.dc_cvac(arena + MHI_OFF['EVCTX'] + MHI_CTX_SZ + 36, 8)
                    _wr64_bar(p, bar0, erdb + 8, arena + MHI_OFF['EV1RING'] + widx * 16)
                    if wait_resume and pending_tx[0] == 0:
                        return out
                    if stop_on is not None and any(qid == stop_on for _, _, qid, _ in out):
                        return out
                time.sleep(0.01)
            return out

        def send_qmi(msg_id: int, body: bytes) -> None:
            if pending_tx[0] >= 5:
                poll_qmi(0.5, wait_resume=True)
            tx = qtxn[0]; qtxn[0] += 1
            cnf = 1 if pending_tx[0] == 4 else 0
            pending_tx[0] += 1
            assert wlfw[0] is not None and wlfw[1] is not None
            mhi_tx(qrtr_v1_frame(1, 1, 100, wlfw[0], wlfw[1], struct.pack('<BHHH', 0, tx, msg_id, len(body)) + body, confirm=cnf))

        mhi_cmd(MHI_CH_TX); time.sleep(0.04)
        mhi_cmd(MHI_CH_RX); time.sleep(0.04)
        post_rx(48)
        mhi_tx(qrtr_v1_frame(2, 1, 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFE, struct.pack('<5I', 2, 0, 0, 0, 0)))
        poll_qmi(0.35)
        if wlfw[0] is None:
            raise RuntimeError('QRTR WLFW (0x45) not discovered')
        send_qmi(0x0020, qmi_tlv(0x10, b'\x01') + qmi_tlv(0x15, struct.pack('<I', 0x4B4E454C)) + qmi_tlv(0x16, b'\x01') + qmi_tlv(0x17, b'\x01') + qmi_tlv(0x18, b'\x01'))
        poll_qmi(0.25, stop_on=0x0020)
        send_qmi(0x0034, qmi_tlv(0x10, struct.pack('<I', 1)) + qmi_tlv(0x13, b'\x0e') + qmi_tlv(0x14, b'\x01') + qmi_tlv(0x16, b'\x01') + qmi_tlv(0x17, b'\x01') + qmi_tlv(0x1a, b'\x00') + qmi_tlv(0x1c, b'\x00') + qmi_tlv(0x27, struct.pack('<Q', 0x58)))
        msgs = poll_qmi(0.5, stop_on=0x0035)
        mem_reqs = []
        for _, _, qid, tl in msgs:
            if qid == 0x0035 and 0x01 in tl:
                mbuf = tl[0x01]; cnt, off = mbuf[0], 1
                for _ in range(cnt):
                    sz, tp, cc = struct.unpack_from('<IIB', mbuf, off); off += 9 + cc * 13
                    mem_reqs.append((sz, tp))
        cur = mem_alloc
        resp = bytearray([len(mem_reqs)])
        for sz, tp in mem_reqs:
            cur = (cur + 0xFFF) & ~0xFFF
            z = b'\x00' * min(sz, 256 * 1024)
            for o in range(0, sz, len(z)):
                p.writemem(cur + o, z[:min(len(z), sz - o)])
            s.dc_cvac(cur, sz)
            resp += struct.pack('<QIIB', cur, sz, tp, 0)
            cur += sz
        send_qmi(0x0036, qmi_tlv(0x01, bytes(resp)))
        poll_qmi(0.6, stop_on=0x0037)
        send_qmi(0x0024, b'')
        cap_msgs = poll_qmi(0.4, stop_on=0x0024)
        chip_id, board_id = 2, 255
        for _, _, qid, tl in cap_msgs:
            if qid == 0x0024:
                if 0x10 in tl and len(tl[0x10]) >= 4:
                    chip_id = struct.unpack_from('<I', tl[0x10], 0)[0]
                if 0x11 in tl and len(tl[0x11]) >= 4:
                    board_id = struct.unpack_from('<I', tl[0x11], 0)[0]
        bname = f'bus=pci,vendor=17cb,device=1107,subsystem-vendor=17cb,subsystem-device=1107,qmi-chip-id={chip_id},qmi-board-id={board_id}'
        cont = wb.parse(b2)
        board_blob = next(e.data for e in cont if e.kind == 'board' and bname in e.names)
        regdb_blob = next(e.data for e in cont if e.kind == 'regdb' and 'bus=pci' in e.names)
        print(f'X12c: QMI CAP chip_id={chip_id} board_id={board_id} -> board={len(board_blob)}B regdb={len(regdb_blob)}B')

        for blob, btype, label in [(regdb_blob, 4, 'REGDB'), (board_blob, 1 if board_blob[:4] == b'\x7fELF' else 0, 'BOARD')]:
            for seg_body in build_bdf_segments(blob, board_id, btype):
                send_qmi(0x0025, seg_body)
                r = poll_qmi(0.4, stop_on=0x0025)
                if not any(qid == 0x0025 and tl.get(0x02) == b'\x00\x00\x00\x00' for _, _, qid, tl in r):
                    raise RuntimeError(f'{label} BDF download failed: {r}')
            print(f'X12c: {label} downloaded PASS')

        send_qmi(0x003C, qmi_tlv(0x01, struct.pack('<Q', m3_pa)) + qmi_tlv(0x02, struct.pack('<I', len(m3))))
        r_m3 = poll_qmi(2.5, stop_on=0x0038)
        if not any(qid == 0x0038 for _, _, qid, _ in r_m3):
            raise RuntimeError(f'Missing WLFW_FW_READY_IND (0x38): {r_m3}')
        send_qmi(0x002F, qmi_tlv(0x10, b'\x01'))
        poll_qmi(0.4, stop_on=0x002F)
        target = [(0,2,32,2048,0),(1,1,32,2048,0),(2,1,32,2048,0),(3,2,32,2048,0),(4,2,256,256,8),(5,1,32,2048,0),(6,3,32,16384,0),(7,4,0,0,8),(8,3,32,16384,0)]
        svcs = [0x104, 0x102, 0x101, 0x103, 0x100, 1, 0x300]
        t_buf = bytearray([len(target)])
        for row in target:
            t_buf += struct.pack('<5I', *row)
        s_buf = bytearray([14])
        for i, sv in enumerate(svcs):
            for d in (2, 1):
                pipe = (0 if i == 5 else 4 if i == 6 else 3) if d == 2 else (1 if i == 6 else 2)
                s_buf += struct.pack('<3I', sv, d, pipe)
        send_qmi(0x0023, qmi_tlv(0x10, b'Snapintosh-WCN') + qmi_tlv(0x11, bytes(t_buf)) + qmi_tlv(0x12, bytes(s_buf)))
        poll_qmi(0.5, stop_on=0x0023)
        send_qmi(0x0022, qmi_tlv(0x01, struct.pack('<I', 0)) + qmi_tlv(0x10, b'\x00'))
        r_mode = poll_qmi(1.0, stop_on=0x0022)
        if not any(qid == 0x0022 and tl.get(0x02) == b'\x00\x00\x00\x00' for _, _, qid, tl in r_mode):
            raise RuntimeError(f'WLAN_MODE MISSION failed: {r_mode}')
        print('X12c PASS: WCN7850 reached WLFW_FW_READY + WLAN_MODE MISSION (zero radio TX)')
    finally:
        ee = _wcn_reset(p, rp, ep, bar0, rp_cmd0, ep_cmd0)
        print(f'X12c cleanup: WCN7850 reset to EXECENV={ee} (0=PBL), CMD restored')


def main() -> int:
    ap = argparse.ArgumentParser(description='SP11 WCN7850 Wi-Fi 7 Q1N1 probe (Gates X12a-X12c)')
    ap.add_argument('--bhi', action='store_true', help='Gate X12b: enable MEM_EN (BME=0) briefly to read MHI/BHI/SoC ver')
    ap.add_argument('--mission', action='store_true', help='Gate X12c: boot amss/regdb/board/m3 to MISSION mode then reset to PBL')
    ap.add_argument('--fw-dir', default=str(ROOT / 'downloads/sp11/firmware/ath12k/WCN7850/hw2.0'))
    ap.add_argument('--arena', default='0xb0000000', help='64 MiB <4 GiB EfiConventionalMemory DMA arena')
    args = ap.parse_args()

    import q1n1proxy as qp

    lock_fd = os.open('/tmp/sp11-q1n1-usb.lock', os.O_CREAT | os.O_RDWR, 0o666)
    fcntl.flock(lock_fd, fcntl.LOCK_EX)
    try:
        p = qp.connect(serial=qp.SP11_SERIAL)
        info = p.bootinfo()
        sv = run_survey(p, info)
        if not sv['gates_ok'] or sv['ep'] is None or sv['ep_id'] != WCN7850_VID_DID:
            return 1
        if args.bhi or args.mission:
            run_bhi_probe(p, sv['ep'], sv['bar0'])
        if args.mission:
            run_mission(p, sv['rp'], sv['ep'], sv['bar0'], Path(args.fw_dir), int(args.arena, 0))
        return 0
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


if __name__ == '__main__':
    raise SystemExit(main())
