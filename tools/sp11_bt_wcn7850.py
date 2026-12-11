#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Bounded EL2 pre-boot bring-up for Surface Pro 11 WCN7850 Bluetooth (GENI UART14 0x00A98000).

Hardware facts verified live on SP11 (Snapdragon X1E80100 Hamoa):
  - GENI QUP1 SE6 @ 0x00A98000 (FW_REV=0x00000205, UART protocol 2)
  - TLMM GPIOs 56..59 (CTS/RTS/TX/RX), func 1 = qup1_se6; BT_EN = GPIO 116
  - GCC vote @ 0x00152008 bits 18,19,20,21,28; S6 RCG @ 0x00118770
  - WCN7850 v2.0 (SoC ID 0x40170200, Board ID 0x0000): 115200 -> 0xFC48 0x11 (3.2 Mbaud)
    -> hmtbtfw20.tlv + hmtnv20.bin (tag 17 baud=0x11, tag 27 sleep=0x00) -> HCI_RESET.
"""
from __future__ import annotations

from pathlib import Path
import struct
import subprocess
import tempfile
import time

GCC = 0x00100000
TLMM = 0x0F100000
SE6 = 0x00A98000

VOTE = GCC + 0x52008
VOTE_BITS = (1 << 18) | (1 << 19) | (1 << 20) | (1 << 21) | (1 << 28)
CBCRS = (GCC + 0x23150, GCC + 0x23154, GCC + 0x23158, GCC + 0x23168, GCC + 0x18764)
RCG_CMD = GCC + 0x18770
RCG_CFG = GCC + 0x18774
RCG_M = GCC + 0x18778
RCG_N = GCC + 0x1877C
RCG_D = GCC + 0x18780

_EL2_STREAMER_ASM = """
.global _start
/* x0 = packet stream buffer (u32 len, padded bytes..., terminated by len=0)
 * x1 = GENI SE6 MMIO base (0x00A98000)
 * Pure caller-saved leaf function (x9..x15). Drains RX FIFO while waiting so
 * WCN7850 never stalls CTS, and bounds every spin loop so EL2 can never hang.
 * Returns: >= 0 packets sent, or -(sent + 1) on timeout. */
_start:
    mov x9, x0            // ptr
    mov x10, x1           // SE6 base
    mov w11, #0           // sent count
    movz w15, #0x0000
    movk w15, #0x0200, lsl #16   // 33M iterations timeout per wait (~0.5-1s)
pkt_loop:
    ldr w12, [x9], #4     // pkt_len
    cbz w12, done
    mov w14, w15
wait_idle1:
    ldr w2, [x10, #0x804] // RX_FIFO_STATUS: drain any RX word to keep CTS open
    tst w2, #0xFF
    b.eq 1f
    ldr w3, [x10, #0x780]
1:
    ldr w2, [x10, #0x40]  // GENI_STATUS
    tbz w2, #0, start_tx
    subs w14, w14, #1
    b.ne wait_idle1
    b timed_out
start_tx:
    mov w2, #-1
    str w2, [x10, #0x618] // M_IRQ_CLEAR
    str w12, [x10, #0x270]// UART_TX_TRANS_LEN
    mov w2, #0x08000000
    str w2, [x10, #0x600] // M_CMD0 = UART_START_TX
    add w13, w12, #3
    lsr w13, w13, #2      // nwords
word_loop:
    cbz w13, wait_idle2_init
    mov w14, w15
wait_fifo:
    ldr w2, [x10, #0x804]
    tst w2, #0xFF
    b.eq 2f
    ldr w3, [x10, #0x780]
2:
    ldr w2, [x10, #0x800] // TX_FIFO_STATUS
    and w2, w2, #0xFF
    cmp w2, #44
    b.lt push_word
    subs w14, w14, #1
    b.ne wait_fifo
    b timed_out
push_word:
    ldr w3, [x9], #4
    str w3, [x10, #0x700] // TX_FIFO
    sub w13, w13, #1
    b word_loop
wait_idle2_init:
    mov w14, w15
wait_idle2:
    ldr w2, [x10, #0x804]
    tst w2, #0xFF
    b.eq 3f
    ldr w3, [x10, #0x780]
3:
    ldr w2, [x10, #0x40]
    tbz w2, #0, next_pkt
    subs w14, w14, #1
    b.ne wait_idle2
    b timed_out
next_pkt:
    add w11, w11, #1
    b pkt_loop
done:
    mov w0, w11
    ret
timed_out:
    add w0, w11, #1
    neg w0, w0
    sxtw x0, w0
    ret
"""


def _compile_streamer() -> bytes:
    with tempfile.TemporaryDirectory() as td:
        s_path = Path(td) / 'bt_stream.s'
        o_path = Path(td) / 'bt_stream.o'
        s_path.write_text(_EL2_STREAMER_ASM)
        subprocess.run(['clang', '-target', 'aarch64-none-elf', '-c', str(s_path), '-o', str(o_path)], check=True)
        b = o_path.read_bytes()
        e_shoff = struct.unpack_from('<Q', b, 40)[0]
        e_shentsize, e_shnum, e_shstrndx = struct.unpack_from('<HHH', b, 58)
        str_off = struct.unpack_from('<Q', b, e_shoff + e_shstrndx * e_shentsize + 24)[0]
        for i in range(e_shnum):
            sh = e_shoff + i * e_shentsize
            sh_name, _sh_type, _sh_flags, _sh_addr, sh_off, sh_size = struct.unpack_from('<IIQQQQ', b, sh)
            end = b.index(b'\x00', str_off + sh_name)
            if b[str_off + sh_name:end] == b'.text':
                return b[sh_off:sh_off + sh_size]
    raise RuntimeError('failed to extract .text from BT EL2 streamer')


def _set_rcg(p, rcg_cfg0: int, m: int, n: int, div: int) -> None:
    p.write32(RCG_M, m & 0xFFFF)
    p.write32(RCG_N, (~(n - m)) & 0xFFFF)
    p.write32(RCG_D, (~n) & 0xFFFF)
    p.write32(RCG_CFG, (rcg_cfg0 & ~0x10371F) | 0x2601)
    p.write32(RCG_CMD, 1)
    for _ in range(100):
        if (p.read32(RCG_CMD) & 1) == 0:
            break
        time.sleep(0.0002)
    p.write32(SE6 + 0x048, (div << 4) | 1)
    p.write32(SE6 + 0x04C, (div << 4) | 1)


def _drain_rx(p, wait_s: float = 0.15, stop_len: int = 0) -> bytes:
    out = bytearray()
    t0 = time.monotonic()
    while time.monotonic() - t0 < wait_s:
        st = p.read32(SE6 + 0x804)
        wc = st & 0x01FFFFFF
        if not wc:
            if stop_len and len(out) >= stop_len:
                break
            time.sleep(0.002)
            continue
        rx_last = bool(st & (1 << 31))
        last_valid = (st >> 28) & 0x7
        for i in range(wc):
            w = p.read32(SE6 + 0x780)
            nb = last_valid if (rx_last and i + 1 == wc and 1 <= last_valid <= 3) else 4
            for b in range(nb):
                out.append((w >> (8 * b)) & 0xFF)
        if stop_len and len(out) >= stop_len:
            break
    return bytes(out)


def _tx_bytes(p, data: bytes) -> bool:
    p.write32(SE6 + 0x618, 0xFFFFFFFF)
    p.write32(SE6 + 0x270, len(data))
    p.write32(SE6 + 0x600, 1 << 27)
    off = 0
    while off < len(data):
        tx_wc = p.read32(SE6 + 0x800) & 0x01FFFFFF
        room = 44 - tx_wc
        if room <= 0:
            time.sleep(0.0002)
            continue
        for _ in range(room):
            if off >= len(data):
                break
            w = 0
            for b in range(min(4, len(data) - off)):
                w |= data[off + b] << (8 * b)
            p.write32(SE6 + 0x700, w)
            off += 4
    t0 = time.monotonic()
    while time.monotonic() - t0 < 0.5:
        if (p.read32(SE6 + 0x040) & 1) == 0:
            return True
        time.sleep(0.0005)
    return False


def _patch_nvm(raw: bytes, baud_code: int = 0x11, disable_sleep: bool = True) -> bytes:
    """Apply standard btqca.c NVM overrides (tag 2 BD_ADDR, tag 17 baudrate, tag 27 sleep/IBS)."""
    nvm = bytearray(raw)
    pos = 4
    while pos + 12 <= len(nvm):
        tid, tlen = struct.unpack_from('<HH', nvm, pos)
        pay = pos + 12
        if tid == 2 and tlen >= 6:
            # Locally-administered unicast BD_ADDR (LSB first) so controller never reports 00:00:00:00:00:00
            nvm[pay:pay + 6] = bytes([0x11, 0x5B, 0x78, 0x50, 0x11, 0x02])
        elif tid == 17 and tlen >= 3:
            # hmtnv20.bin tag 17 layout: [0]=flags, [1]=baud_code (0x11 = 3.2 Mbaud), [2]=flow/config
            nvm[pay + 1] = baud_code
        elif disable_sleep and tid == 27 and tlen >= 2:
            # Clear both deep-sleep enable (byte 0) and IBS enable (byte 1)
            nvm[pay] = 0x00
            nvm[pay + 1] = 0x00
        pos += 12 + tlen
    return bytes(nvm)


def _pack_tlv_stream(blob: bytes, seg_max: int = 243) -> tuple[bytes, int]:
    wire = bytearray()
    off, segs = 0, 0
    while off < len(blob):
        seg = blob[off:off + seg_max]
        off += len(seg)
        segs += 1
        pkt = bytes([0x01, 0x00, 0xFC, len(seg) + 2, 0x1E, len(seg)]) + bytes(seg)
        pad = (-len(pkt)) & 3
        wire.extend(struct.pack('<I', len(pkt)))
        wire.extend(pkt)
        wire.extend(b'\x00' * pad)
    wire.extend(struct.pack('<I', 0))
    return bytes(wire), segs


def bring_up_wcn7850_bt(p, info: dict, fw_dir: Path, buf_pa: int = 0x881000000) -> tuple:
    """Bring up WCN7850 Bluetooth at 3.2 Mbaud on GENI SE6 and return restore token."""
    tlv_path = fw_dir / 'hmtbtfw20.tlv'
    nvm_path = fw_dir / 'hmtnv20.bin'
    if not tlv_path.is_file() or not nvm_path.is_file():
        raise FileNotFoundError(f'WCN7850 BT firmware missing in {fw_dir} (need hmtbtfw20.tlv and hmtnv20.bin)')

    vote0 = p.read32(VOTE)
    rcg_saved = (p.read32(RCG_CFG), p.read32(RCG_M), p.read32(RCG_N), p.read32(RCG_D))
    gpio_saved = {g: p.read32(TLMM + g * 0x1000) for g in (56, 57, 58, 59)}
    saved = (vote0, rcg_saved, gpio_saved)

    try:
        p.write32(VOTE, vote0 | VOTE_BITS)
        for _ in range(100):
            if all((p.read32(a) & (1 << 31)) == 0 for a in CBCRS):
                break
            time.sleep(0.0005)

        p.write32(TLMM + 56 * 0x1000, (1 << 2) | 3)  # CTS
        p.write32(TLMM + 57 * 0x1000, (1 << 2) | 0)  # RTS
        p.write32(TLMM + 58 * 0x1000, (1 << 2) | 0)  # TX
        p.write32(TLMM + 59 * 0x1000, (1 << 2) | 3)  # RX

        # Clean abort of any stale commands
        p.write32(SE6 + 0x604, 4); time.sleep(0.003); p.write32(SE6 + 0x604, 2); time.sleep(0.003)
        p.write32(SE6 + 0x634, 4); time.sleep(0.003); p.write32(SE6 + 0x634, 2); time.sleep(0.003)
        for _ in range(64):
            if (p.read32(SE6 + 0x804) & 0x01FFFFFF) == 0:
                break
            _ = p.read32(SE6 + 0x780)

        p.write32(SE6 + 0x024, 0x7F)
        p.write32(SE6 + 0x258, 0); p.write32(SE6 + 0x254, 0); p.write32(SE6 + 0x22C, 0)
        p.write32(SE6 + 0x260, 0x0004380E); p.write32(SE6 + 0x264, 0x000C3E0E)
        p.write32(SE6 + 0x268, 8); p.write32(SE6 + 0x26C, 0); p.write32(SE6 + 0x25C, 0); p.write32(SE6 + 0x2A4, 0)
        p.write32(SE6 + 0x284, 0x0004380E); p.write32(SE6 + 0x288, 0x000C3E0E)
        p.write32(SE6 + 0x28C, 8); p.write32(SE6 + 0x280, 0); p.write32(SE6 + 0x2A8, 0)
        p.write32(SE6 + 0x294, 160); p.write32(SE6 + 0x810, 1); p.write32(SE6 + 0x814, 0x1C)
        p.write32(SE6 + 0x2AC, 0)

        # Pulse BT_EN (GPIO 116) cleanly so WCN7850 starts fresh in ROM bootloader @ 115200
        _set_rcg(p, rcg_saved[0], 384, 15625, 4)
        p.write32(SE6 + 0x618, 0xFFFFFFFF); p.write32(SE6 + 0x648, 0xFFFFFFFF)
        p.write32(SE6 + 0x630, (1 << 27) | 0x80)
        p.write32(TLMM + 116 * 0x1000 + 4, 0); time.sleep(0.10)
        p.write32(TLMM + 116 * 0x1000 + 4, 2); time.sleep(0.12)
        _ = _drain_rx(p, 0.08)

        _tx_bytes(p, bytes([0x01, 0x00, 0xFC, 0x01, 0x19]))
        ver = _drain_rx(p, 0.25, stop_len=21)
        if len(ver) < 16 or ver[:3] != b'\x04\x0e\x12':
            raise RuntimeError(f'WCN7850 ROM version handshake failed: got {ver.hex(" ")}')

        # Switch to 3.2 Mbaud (0x11)
        _tx_bytes(p, bytes([0x01, 0x48, 0xFC, 0x01, 0x11]))
        time.sleep(0.01)
        _set_rcg(p, rcg_saved[0], 64, 375, 1)  # 51.2 MHz / 16 = 3.2 Mbaud
        time.sleep(0.01)
        _ = _drain_rx(p, 0.08)
        _tx_bytes(p, bytes([0x01, 0x00, 0xFC, 0x01, 0x19]))
        ver32 = _drain_rx(p, 0.2, stop_len=21)
        if len(ver32) < 16 or ver32[:3] != b'\x04\x0e\x12':
            raise RuntimeError(f'WCN7850 3.2 Mbaud verify failed: got {ver32.hex(" ")}')

        # Stream hmtbtfw20.tlv + patched hmtnv20.bin via bounded RX-draining EL2 stub
        code = _compile_streamer()
        stub_pa = (info['stage_base'] + 0x3E8000) & ~0xFFF
        p.writemem(stub_pa, code)
        p.flush_code(stub_pa, len(code))

        tlv_blob = tlv_path.read_bytes()
        nvm_blob = _patch_nvm(nvm_path.read_bytes(), baud_code=0x11, disable_sleep=True)

        for label, blob in (('hmtbtfw20.tlv', tlv_blob), ('hmtnv20.bin', nvm_blob)):
            wire, segs = _pack_tlv_stream(blob)
            p.writemem(buf_pa, wire)
            p.request(0x308, buf_pa, len(wire))
            t0 = time.monotonic()
            rc = p.call(stub_pa, buf_pa, SE6, timeout=15)
            if rc >= (1 << 63):
                rc -= (1 << 64)
            if rc != segs:
                raise RuntimeError(f'WCN7850 {label} upload failed: rc={rc} want={segs}')
            _ = _drain_rx(p, 0.15)
            print(f'WCN7850 BT {label} uploaded ({segs} segs, {len(blob)} B in {time.monotonic()-t0:.2f}s)', flush=True)

        time.sleep(0.10)
        chip_asleep = [False]
        def hci_clean(pkt: bytes, wait_s: float = 0.25) -> bytes:
            if chip_asleep[0]:
                _tx_bytes(p, b'\xFD')
                w = _drain_rx(p, 0.05)
                chip_asleep[0] = False
            _tx_bytes(p, pkt)
            raw = _drain_rx(p, wait_s)
            if 0xFD in raw:
                _tx_bytes(p, b'\xFC')
                raw += _drain_rx(p, 0.12)
            if raw.endswith(b'\xFE'):
                chip_asleep[0] = True
            return raw

        # Reset RAM firmware, disable QCA SoC diag logging (0xFC17 [0x14, 0x00]), verify version & BD_ADDR
        rst = hci_clean(bytes([0x01, 0x03, 0x0C, 0x00]), 0.3)
        _ = hci_clean(bytes([0x01, 0x17, 0xFC, 0x02, 0x14, 0x00]), 0.2)
        lver = hci_clean(bytes([0x01, 0x01, 0x10, 0x00]), 0.2)
        bd = hci_clean(bytes([0x01, 0x09, 0x10, 0x00]), 0.2)
        print(f'WCN7850 BT LIVE @ 3.2 Mbaud: reset={rst[:12].hex(" ")} lver={lver[:16].hex(" ")} bd={bd[:14].hex(" ")}', flush=True)
        return saved
    except Exception:
        restore_wcn7850_bt(p, saved)
        raise


def restore_wcn7850_bt(p, saved: tuple) -> None:
    vote0, rcg_saved, gpio_saved = saved
    try:
        p.write32(SE6 + 0x634, 4); time.sleep(0.002); p.write32(SE6 + 0x634, 2)
        p.write32(SE6 + 0x604, 4); time.sleep(0.002); p.write32(SE6 + 0x604, 2)
    except Exception:
        pass
    for g, cfg in gpio_saved.items():
        p.write32(TLMM + g * 0x1000, cfg)
    p.write32(RCG_M, rcg_saved[1]); p.write32(RCG_N, rcg_saved[2]); p.write32(RCG_D, rcg_saved[3])
    p.write32(RCG_CFG, rcg_saved[0]); p.write32(RCG_CMD, 1)
    p.write32(VOTE, vote0)
