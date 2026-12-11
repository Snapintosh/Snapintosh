#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Live EL2 Type Cover SAM UART2 (GENI SE2 0x00B88000) probe tool for Surface Pro 11.

Connects to Q1N1-CDC.EFI over USB-C CDC-ACM (`q1n1proxy.connect(serial=SP11_SERIAL)`)
to inspect the Qualcomm GENI Serial Engine 2 connected to the Microsoft Surface
Aggregator Module (SAM, Type Cover keyboard/touchpad) and speak Surface Serial Hub
(SSH) frames cleanly from public protocol facts.

Subcommands:
  sp11-sam-probe.py survey
      READ-ONLY: reads GENI SE2 status/clock/config/FIFO-status/IOS/HW_PARAM
      (never reads TX/RX FIFO data ports 0x700/0x780) plus P_SET_EXC_GUARD-protected
      reads of TLMM UART2/wake GPIO pins (8..11, 91), WRAP0 QUPV3_HW_VER, and GCC S2.
  sp11-sam-probe.py ping --write [--mode fw-version|ack|nak] [--timeout 2.0]
      Gated by --write: saves original GENI SE2 config, ensures 8N1 FIFO RX/TX,
      sends a read-only SAM firmware-version query (TC=0x01, TID=0x01, CID=0x13)
      or benign ACK/NAK, drains RX FIFO, decodes valid SSH frames & CRCs, and
      restores original GENI registers on exit.
  sp11-sam-probe.py listen --write [--seconds 5.0] [--ack]
      Gated by --write: polls SE_GENI_RX_FIFO_STATUS for N seconds with zero TX
      writes unless --ack is passed, capturing and decoding incoming SAM Type
      Cover keyboard/touchpad HID event frames (TC=0x15, TC=0x0E, TC=0x01, ...).

Safety invariants:
  1. `survey` never writes any register and never reads FIFO data ports (0x700/0x780).
  2. `ping` and `listen` refuse unless `--write` is explicitly supplied.
  3. `listen` performs zero TX writes unless `--ack` is also supplied.
  4. Non-SE2 blocks (TLMM, WRAP0, GCC) are read under P_SET_EXC_GUARD (GUARD_MARK)
     so unmapped windows report "unmapped" cleanly instead of faulting EL2.
  5. `ping` and `listen` refuse if GENI_FW_REV_RO protocol != 2 (UART), and restore
     every modified GENI SE2 register in a finally block.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import time
from typing import Any

# ------------------------------------------------------------------ hardware map (X1E80100 Hamoa)
# Verified on SP11 Boot 29/47 and public Linux hamoa.dtsi / geni-se.h / qcom_geni_serial.c facts.
SE2_BASE = 0x00B88000
WRAP0_BASE = 0x00BC0000
GCC_BASE = 0x00100000
TLMM_BASE = 0x0F100000

# GENI SE2 offsets (within 4 KiB page 0x00B88000..0x00B88FFF)
GENI_FORCE_DEFAULT_REG = 0x020
GENI_OUTPUT_CTRL = 0x024
GENI_CGC_CTRL = 0x028
GENI_STATUS = 0x040
GENI_SER_M_CLK_CFG = 0x048
GENI_SER_S_CLK_CFG = 0x04C
GENI_FW_REV_RO = 0x068
GENI_CLK_SEL = 0x07C
UART_LOOPBACK_CFG = 0x22C
SE_GENI_BYTE_GRAN = 0x254
SE_DMA_MODE_EN = 0x258
UART_TX_TRANS_CFG = 0x25C
UART_TX_PACKING_CFG0 = 0x260
UART_TX_PACKING_CFG1 = 0x264
UART_TX_WORD_LEN = 0x268
UART_TX_STOP_BIT_LEN = 0x26C
UART_TX_TRANS_LEN = 0x270
UART_RX_TRANS_CFG = 0x280
UART_RX_PACKING_CFG0 = 0x284
UART_RX_PACKING_CFG1 = 0x288
UART_RX_WORD_LEN = 0x28C
UART_RX_STALE_CNT = 0x294
UART_TX_PARITY_CFG = 0x2A4
UART_RX_PARITY_CFG = 0x2A8
UART_MANUAL_RFR = 0x2AC
GENI_M_CMD0 = 0x600
GENI_M_CMD_CTRL = 0x604
GENI_M_IRQ_STATUS = 0x610
GENI_M_IRQ_EN = 0x614
GENI_M_IRQ_CLEAR = 0x618
GENI_S_CMD0 = 0x630
GENI_S_CMD_CTRL = 0x634
GENI_S_IRQ_STATUS = 0x640
GENI_S_IRQ_EN = 0x644
GENI_S_IRQ_CLEAR = 0x648
GENI_TX_FIFOn = 0x700
GENI_RX_FIFOn = 0x780
GENI_TX_FIFO_STATUS = 0x800
GENI_RX_FIFO_STATUS = 0x804
GENI_TX_WATERMARK = 0x80C
GENI_RX_WATERMARK = 0x810
GENI_RX_RFR_WATERMARK = 0x814
GENI_IOS = 0x908
SE_HW_PARAM_0 = 0xE24
SE_HW_PARAM_1 = 0xE28

# GENI bitfields
GENI_PROTO_UART = 2
M_GENI_CMD_ACTIVE = 1 << 0
S_GENI_CMD_ACTIVE = 1 << 12
UART_START_TX = 1 << 27
UART_START_READ = 1 << 27
M_GENI_CMD_ABORT = 1 << 1
M_GENI_CMD_CANCEL = 1 << 2
S_GENI_CMD_ABORT = 1 << 1
S_GENI_CMD_CANCEL = 1 << 2
M_CMD_DONE_EN = 1 << 0
S_CMD_CANCEL_EN = 1 << 4
S_CMD_ABORT_EN = 1 << 5
RX_FIFO_WC_MSK = 0x01FFFFFF
RX_LAST = 1 << 31
RX_LAST_VALID_SHIFT = 28
RX_LAST_VALID_MSK = 0x7
TX_FIFO_WC_MSK = 0x0FFFFFFF

# Byte packing: 4x 8-bit bytes per 32-bit FIFO word, little-endian (qcom-geni-se.c)
PACK_4X8_CFG0 = 0x0004380E
PACK_4X8_CFG1 = 0x000C3E0E

# Optional read-only survey companions (guarded with P_SET_EXC_GUARD)
QUPV3_HW_VER_PA = WRAP0_BASE + 0x004
GCC_S2_CBCR_PA = GCC_BASE + 0x42274
GCC_S2_DFS_CMD_PA = GCC_BASE + 0x4229C
GCC_APCS_CLK_BRANCH_ENA_VOTE_PA = GCC_BASE + 0x52020
GCC_S2_VOTE_BIT = 1 << 12
GCC_CBCR_CLK_OFF = 1 << 31
TLMM_GPIO_STRIDE = 0x1000
UART2_GPIOS = (
    (8, 'CTS'),
    (9, 'RTS'),
    (10, 'TX'),
    (11, 'RX'),
    (91, 'SAM_WAKE'),
)

# Proxy exception guard constants (matching q1n1proxy.py)
GUARD_OFF = 0
GUARD_MARK = 2
GUARD_MARKER_LO32 = 0xABAD1DEA

# Registers read in `survey` (strictly excludes FIFO ports 0x700..0x7FF)
SURVEY_SE2_REGS = (
    ('GENI_STATUS', GENI_STATUS),
    ('GENI_SER_M_CLK_CFG', GENI_SER_M_CLK_CFG),
    ('GENI_SER_S_CLK_CFG', GENI_SER_S_CLK_CFG),
    ('GENI_FW_REV_RO', GENI_FW_REV_RO),
    ('GENI_CLK_SEL', GENI_CLK_SEL),
    ('GENI_IOS', GENI_IOS),
    ('SE_DMA_MODE_EN', SE_DMA_MODE_EN),
    ('UART_LOOPBACK_CFG', UART_LOOPBACK_CFG),
    ('UART_TX_TRANS_CFG', UART_TX_TRANS_CFG),
    ('UART_TX_PACKING_CFG0', UART_TX_PACKING_CFG0),
    ('UART_TX_PACKING_CFG1', UART_TX_PACKING_CFG1),
    ('UART_TX_WORD_LEN', UART_TX_WORD_LEN),
    ('UART_TX_STOP_BIT_LEN', UART_TX_STOP_BIT_LEN),
    ('UART_RX_TRANS_CFG', UART_RX_TRANS_CFG),
    ('UART_RX_PACKING_CFG0', UART_RX_PACKING_CFG0),
    ('UART_RX_PACKING_CFG1', UART_RX_PACKING_CFG1),
    ('UART_RX_WORD_LEN', UART_RX_WORD_LEN),
    ('UART_RX_STALE_CNT', UART_RX_STALE_CNT),
    ('UART_TX_PARITY_CFG', UART_TX_PARITY_CFG),
    ('UART_RX_PARITY_CFG', UART_RX_PARITY_CFG),
    ('UART_MANUAL_RFR', UART_MANUAL_RFR),
    ('GENI_M_IRQ_STATUS', GENI_M_IRQ_STATUS),
    ('GENI_M_IRQ_EN', GENI_M_IRQ_EN),
    ('GENI_S_IRQ_STATUS', GENI_S_IRQ_STATUS),
    ('GENI_S_IRQ_EN', GENI_S_IRQ_EN),
    ('GENI_TX_FIFO_STATUS', GENI_TX_FIFO_STATUS),
    ('GENI_RX_FIFO_STATUS', GENI_RX_FIFO_STATUS),
    ('GENI_RX_WATERMARK', GENI_RX_WATERMARK),
    ('GENI_RX_RFR_WATERMARK', GENI_RX_RFR_WATERMARK),
    ('SE_HW_PARAM_0', SE_HW_PARAM_0),
    ('SE_HW_PARAM_1', SE_HW_PARAM_1),
)

# Registers saved and restored around --write mutations
SAVED_SE2_REGS = (
    SE_DMA_MODE_EN,
    SE_GENI_BYTE_GRAN,
    UART_TX_PACKING_CFG0,
    UART_TX_PACKING_CFG1,
    UART_RX_PACKING_CFG0,
    UART_RX_PACKING_CFG1,
    UART_TX_TRANS_CFG,
    UART_RX_TRANS_CFG,
    UART_TX_WORD_LEN,
    UART_RX_WORD_LEN,
    UART_TX_STOP_BIT_LEN,
    UART_TX_PARITY_CFG,
    UART_RX_PARITY_CFG,
    UART_RX_STALE_CNT,
    UART_MANUAL_RFR,
    UART_LOOPBACK_CFG,
    GENI_SER_M_CLK_CFG,
    GENI_SER_S_CLK_CFG,
)

# ------------------------------------------------------------------ Surface Serial Hub (SSH) codec
# Public protocol facts (CRC-16/CCITT-FALSE poly 0x1021, init 0xFFFF, check 0x29B1).
SSH_SYN = b'\xaa\x55'
SSH_CRC_INIT = 0xFFFF
SSH_CRC_POLY = 0x1021
SSH_OVERHEAD = 10               # 2 SYN + 4 hdr + 2 hdr_crc + 2 pay_crc
SSH_MAX_PAYLOAD = 4086

SSH_TYPE_DATA_NSQ = 0x00
SSH_TYPE_NAK = 0x04
SSH_TYPE_ACK = 0x40
SSH_TYPE_DATA_SEQ = 0x80
SSH_KNOWN_TYPES = (SSH_TYPE_DATA_NSQ, SSH_TYPE_NAK, SSH_TYPE_ACK, SSH_TYPE_DATA_SEQ)
SSH_DATA_TYPES = (SSH_TYPE_DATA_NSQ, SSH_TYPE_DATA_SEQ)
SSH_TYPE_NAMES = {
    SSH_TYPE_DATA_NSQ: 'DATA_NSQ',
    SSH_TYPE_NAK: 'NAK',
    SSH_TYPE_ACK: 'ACK',
    SSH_TYPE_DATA_SEQ: 'DATA_SEQ',
}

SSH_PAYLOAD_CMD = 0x80
SSH_CMD_HDR_LEN = 8

# Public SAM target IDs, categories, and command IDs
TID_HOST = 0x00
TID_SAM = 0x01
TID_KIP = 0x02

TC_SAM = 0x01
TC_BAT = 0x02
TC_TMP = 0x03
TC_KIP = 0x0E
TC_HID = 0x15
TC_REG = 0x21

TC_NAMES = {
    TC_SAM: 'SAM',
    TC_BAT: 'BAT',
    TC_TMP: 'TMP',
    TC_KIP: 'KIP',
    TC_HID: 'HID',
    TC_REG: 'REG',
}
HID_INSTANCE_NAMES = {
    0x01: 'keyboard',
    0x02: 'pen-stash',
    0x03: 'touchpad',
    0x05: 'fw-update',
}

CID_SAM_FW_VERSION = 0x13       # read-only SAM firmware version -> u32
CID_SAM_DISPLAY_ON = 0x16
CID_KIP_STATE = 0x2C
CID_HID_INPUT = 0x00


class Refused(RuntimeError):
    """Safety or protocol guard refusal."""


class SSHFrameError(ValueError):
    """Malformed SSH frame or command payload."""


def crc16_ccitt_false(data: bytes | bytearray | memoryview, init: int = SSH_CRC_INIT) -> int:
    """CRC-16/CCITT-FALSE (IBM-3740): poly 0x1021, init 0xFFFF, MSB-first, no reflect/xorout."""
    crc = init & 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ SSH_CRC_POLY) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def pack_frame(ftype: int, seq: int, payload: bytes = b'') -> bytes:
    """Pack one SSH wire frame: SYN(2) + hdr(ty, len_le16, seq) + hdr_crc(2) + payload + pay_crc(2)."""
    if ftype not in SSH_KNOWN_TYPES:
        raise SSHFrameError(f'unknown frame type {ftype:#x}')
    if not 0 <= seq <= 0xFF:
        raise SSHFrameError(f'seq out of range: {seq}')
    if len(payload) > 0xFFFF:
        raise SSHFrameError(f'payload too large: {len(payload)}')
    is_data = ftype in SSH_DATA_TYPES
    if is_data and not payload:
        raise SSHFrameError('data frame requires non-empty payload')
    if not is_data and payload:
        raise SSHFrameError('control frame must have empty payload')
    hdr = struct.pack('<BHB', ftype, len(payload), seq)
    hdr_crc = struct.pack('<H', crc16_ccitt_false(hdr))
    pay_crc = struct.pack('<H', crc16_ccitt_false(payload))
    return SSH_SYN + hdr + hdr_crc + bytes(payload) + pay_crc


def pack_ack(seq: int) -> bytes:
    return pack_frame(SSH_TYPE_ACK, seq, b'')


def pack_nak() -> bytes:
    return pack_frame(SSH_TYPE_NAK, 0, b'')


def pack_command_payload(
    tc: int,
    tid: int,
    sid: int,
    iid: int,
    cid: int,
    rqid: int = 0,
    data: bytes = b'',
    payload_type: int = SSH_PAYLOAD_CMD,
) -> bytes:
    """Pack 8-byte SSH command header + optional data bytes."""
    for name, val in (('payload_type', payload_type), ('tc', tc), ('tid', tid), ('sid', sid), ('iid', iid), ('cid', cid)):
        if not 0 <= val <= 0xFF:
            raise SSHFrameError(f'{name} out of u8 range: {val}')
    if not 0 <= rqid <= 0xFFFF:
        raise SSHFrameError(f'rqid out of u16 range: {rqid}')
    return struct.pack('<BBBBBHB', payload_type, tc, tid, sid, iid, rqid, cid) + bytes(data)


def pack_command(
    tc: int,
    tid: int,
    sid: int,
    iid: int,
    cid: int,
    rqid: int = 0,
    data: bytes = b'',
    *,
    seq: int = 0,
    sequenced: bool = True,
) -> bytes:
    """Build a complete SSH data frame carrying a command payload."""
    ftype = SSH_TYPE_DATA_SEQ if sequenced else SSH_TYPE_DATA_NSQ
    payload = pack_command_payload(tc, tid, sid, iid, cid, rqid=rqid, data=data)
    return pack_frame(ftype, seq, payload)


def unpack_command_payload(payload: bytes) -> dict[str, Any]:
    """Decode an 8-byte SSH command header + data bytes."""
    if len(payload) < SSH_CMD_HDR_LEN:
        raise SSHFrameError(f'command payload truncated ({len(payload)} < {SSH_CMD_HDR_LEN})')
    ptype, tc, tid, sid, iid, rqid, cid = struct.unpack_from('<BBBBBHB', payload, 0)
    if ptype != SSH_PAYLOAD_CMD:
        raise SSHFrameError(f'unsupported payload type {ptype:#x}')
    body = bytes(payload[SSH_CMD_HDR_LEN:])
    out: dict[str, Any] = {
        'type': ptype,
        'tc': tc,
        'tc_name': TC_NAMES.get(tc, f'0x{tc:02x}'),
        'tid': tid,
        'sid': sid,
        'iid': iid,
        'rqid': rqid,
        'cid': cid,
        'is_event': 1 <= rqid <= 38,
        'data_hex': body.hex(),
        'data_len': len(body),
    }
    if tc == TC_SAM and cid == CID_SAM_FW_VERSION and len(body) == 4:
        raw_ver = struct.unpack('<I', body)[0]
        out['fw_version_raw'] = f'{raw_ver:#010x}'
        out['fw_version'] = f'{(raw_ver >> 24) & 0xFF}.{(raw_ver >> 8) & 0xFFFF}.{raw_ver & 0xFF}'
    elif tc == TC_HID:
        out['hid_device'] = HID_INSTANCE_NAMES.get(iid, f'iid_{iid}')
        if cid == CID_HID_INPUT:
            out['hid_event'] = 'input_report'
    return out


def unpack_frame(raw: bytes, *, max_payload: int = SSH_MAX_PAYLOAD) -> dict[str, Any]:
    """Strictly unpack one complete SSH frame (no leading/trailing garbage allowed)."""
    if len(raw) < 2 or raw[:2] != SSH_SYN:
        raise SSHFrameError('bad-sync')
    if len(raw) < 8:
        raise SSHFrameError('truncated')
    hdr = raw[2:6]
    want_hdr_crc = struct.unpack_from('<H', raw, 6)[0]
    got_hdr_crc = crc16_ccitt_false(hdr)
    if got_hdr_crc != want_hdr_crc:
        raise SSHFrameError(f'header-crc (got {got_hdr_crc:#06x}, want {want_hdr_crc:#06x})')
    ftype, length, seq = struct.unpack('<BHB', hdr)
    if ftype not in SSH_KNOWN_TYPES:
        raise SSHFrameError(f'unknown-type ({ftype:#x})')
    if length > max_payload:
        raise SSHFrameError(f'oversize ({length} > {max_payload})')
    if (ftype in SSH_DATA_TYPES) != (length != 0):
        raise SSHFrameError(f'bad-length (type={ftype:#x}, len={length})')
    total = SSH_OVERHEAD + length
    if len(raw) < total:
        raise SSHFrameError(f'truncated (have {len(raw)}, need {total})')
    if len(raw) > total:
        raise SSHFrameError(f'trailing ({len(raw) - total} extra bytes)')
    payload = bytes(raw[8:8 + length])
    want_pay_crc = struct.unpack_from('<H', raw, 8 + length)[0]
    got_pay_crc = crc16_ccitt_false(payload)
    if got_pay_crc != want_pay_crc:
        raise SSHFrameError(f'payload-crc (got {got_pay_crc:#06x}, want {want_pay_crc:#06x})')
    frame: dict[str, Any] = {
        'type': ftype,
        'type_name': SSH_TYPE_NAMES[ftype],
        'len': length,
        'seq': seq,
        'payload_hex': payload.hex(),
        'raw_hex': bytes(raw).hex(),
    }
    if ftype in SSH_DATA_TYPES and len(payload) >= SSH_CMD_HDR_LEN and payload[0] == SSH_PAYLOAD_CMD:
        frame['command'] = unpack_command_payload(payload)
    return frame


class StreamDecoder:
    """Incremental SSH byte-stream decoder with CRC/framing error counters."""

    def __init__(self, max_payload: int = SSH_MAX_PAYLOAD, max_buf: int = 16384):
        self.max_payload = max_payload
        self.max_buf = max_buf
        self.buf = bytearray()
        self.errors: dict[str, int] = {
            'bad_sync': 0,
            'header_crc': 0,
            'unknown_type': 0,
            'oversize': 0,
            'bad_length': 0,
            'payload_crc': 0,
            'overflow': 0,
        }
        self.bytes_skipped = 0

    def feed(self, data: bytes) -> list[dict[str, Any]]:
        self.buf += data
        if len(self.buf) > self.max_buf:
            drop = len(self.buf) - self.max_buf
            del self.buf[:drop]
            self.bytes_skipped += drop
            self.errors['overflow'] += 1
        frames: list[dict[str, Any]] = []
        while self.buf:
            idx = self.buf.find(SSH_SYN)
            if idx < 0:
                drop = len(self.buf) - (1 if self.buf[-1] == SSH_SYN[0] else 0)
                if drop:
                    del self.buf[:drop]
                    self.bytes_skipped += drop
                    self.errors['bad_sync'] += 1
                break
            if idx > 0:
                del self.buf[:idx]
                self.bytes_skipped += idx
                self.errors['bad_sync'] += 1
            if len(self.buf) < 8:
                break
            hdr = bytes(self.buf[2:6])
            want_hdr_crc = struct.unpack_from('<H', self.buf, 6)[0]
            if crc16_ccitt_false(hdr) != want_hdr_crc:
                self.errors['header_crc'] += 1
                del self.buf[:2]
                self.bytes_skipped += 2
                continue
            ftype, length, seq = struct.unpack('<BHB', hdr)
            if ftype not in SSH_KNOWN_TYPES:
                self.errors['unknown_type'] += 1
                del self.buf[:2]
                self.bytes_skipped += 2
                continue
            if length > self.max_payload:
                self.errors['oversize'] += 1
                del self.buf[:2]
                self.bytes_skipped += 2
                continue
            if (ftype in SSH_DATA_TYPES) != (length != 0):
                self.errors['bad_length'] += 1
                del self.buf[:2]
                self.bytes_skipped += 2
                continue
            total = SSH_OVERHEAD + length
            if len(self.buf) < total:
                break
            raw = bytes(self.buf[:total])
            payload = raw[8:8 + length]
            want_pay_crc = struct.unpack_from('<H', raw, 8 + length)[0]
            if crc16_ccitt_false(payload) != want_pay_crc:
                self.errors['payload_crc'] += 1
                del self.buf[:2]
                self.bytes_skipped += 2
                continue
            frames.append(unpack_frame(raw, max_payload=self.max_payload))
            del self.buf[:total]
        return frames


# ------------------------------------------------------------------ EL2 proxy session & GENI I/O

def _load_q1n1proxy():
    candidates = []
    if os.environ.get('Q1N1_SP11_TREE'):
        candidates.append(Path(os.environ['Q1N1_SP11_TREE']) / 'tools' / 'q1n1proxy.py')
    here = Path(__file__).resolve()
    root = here.parents[1]
    candidates.extend([
        root.parent / 'q1n1' / 'tools' / 'q1n1proxy.py',
    ])
    for cand in candidates:
        if cand.is_file():
            spec = importlib.util.spec_from_file_location('q1n1proxy', cand)
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise RuntimeError('q1n1proxy.py not found; set Q1N1_SP11_TREE')


class SAMSession:
    """Thin safety-gated wrapper over q1n1proxy for GENI SE2 UART2 access."""

    def __init__(self, proxy: Any, *, allow_writes: bool = False, clock=time.monotonic, sleeper=time.sleep):
        self.p = proxy
        self.allow_writes = allow_writes
        self.clock = clock
        self.sleeper = sleeper

    def rd32(self, addr: int) -> int:
        return self.p.read32(addr) & 0xFFFFFFFF

    def wr32(self, addr: int, value: int) -> None:
        if not self.allow_writes:
            raise Refused(f'write to {addr:#x} refused without --write')
        self.p.write32(addr, value & 0xFFFFFFFF)

    def se_rd32(self, off: int) -> int:
        return self.rd32(SE2_BASE + off)

    def se_wr32(self, off: int, value: int) -> None:
        self.wr32(SE2_BASE + off, value)

    def guarded_rd32(self, addr: int) -> int | None:
        """Read a 32-bit word under P_SET_EXC_GUARD(GUARD_MARK); returns None if unmapped/faulted."""
        before = self.p.get_exc_count()
        self.p.set_exc_guard(GUARD_MARK)
        try:
            val = self.rd32(addr)
            after = self.p.get_exc_count()
        finally:
            self.p.set_exc_guard(GUARD_OFF)
        if after != before or val == GUARD_MARKER_LO32:
            return None
        return val


def _decode_hw_params(p0: int, p1: int) -> dict[str, int]:
    return {
        'tx_fifo_depth_words': (p0 >> 16) & 0x3F,
        'tx_fifo_width_bits': (p0 >> 24) & 0x3F,
        'rx_fifo_depth_words': (p1 >> 16) & 0x3F,
        'rx_fifo_width_bits': (p1 >> 24) & 0x3F,
    }


def _decode_clk_cfg(word: int) -> dict[str, Any]:
    return {
        'raw': f'{word:#010x}',
        'enabled': bool(word & 1),
        'divider': (word >> 4) & 0xFFF,
    }


def _decode_tlmm_cfg(cfg: int, inout: int) -> dict[str, Any]:
    return {
        'cfg': f'{cfg:#010x}',
        'in_out': f'{inout:#010x}',
        'pull': cfg & 0x3,
        'func_sel': (cfg >> 2) & 0xF,
        'drv_strength': (cfg >> 6) & 0x7,
        'oe': bool((cfg >> 9) & 1),
        'in_bit': inout & 1,
        'out_bit': (inout >> 1) & 1,
    }


def cmd_survey(sess: SAMSession) -> dict[str, Any]:
    """Read-only GENI SE2 + guarded TLMM/WRAP0/GCC survey. Zero writes, never reads FIFO ports."""
    regs: dict[str, int] = {}
    for name, off in SURVEY_SE2_REGS:
        regs[name] = sess.se_rd32(off)

    fw_rev = regs['GENI_FW_REV_RO']
    proto = (fw_rev >> 8) & 0xFF
    rx_st = regs['GENI_RX_FIFO_STATUS']
    tx_st = regs['GENI_TX_FIFO_STATUS']
    status = regs['GENI_STATUS']

    tlmm: dict[str, Any] = {}
    for pin, role in UART2_GPIOS:
        base = TLMM_BASE + pin * TLMM_GPIO_STRIDE
        cfg = sess.guarded_rd32(base + 0x0)
        if cfg is None:
            tlmm[f'gpio{pin}_{role}'] = 'unmapped'
        else:
            inout = sess.guarded_rd32(base + 0x4)
            tlmm[f'gpio{pin}_{role}'] = _decode_tlmm_cfg(cfg, inout if inout is not None else 0)

    qup_ver = sess.guarded_rd32(QUPV3_HW_VER_PA)
    s2_cbcr = sess.guarded_rd32(GCC_S2_CBCR_PA)
    s2_dfs = sess.guarded_rd32(GCC_S2_DFS_CMD_PA)

    return {
        'mode': 'survey',
        'se2_base': f'{SE2_BASE:#010x}',
        'writes_performed': 0,
        'registers': {k: f'{v:#010x}' for k, v in regs.items()},
        'decoded': {
            'protocol': proto,
            'protocol_name': 'UART' if proto == GENI_PROTO_UART else f'unknown({proto})',
            'fw_major': (fw_rev >> 4) & 0xF,
            'fw_minor': fw_rev & 0xF,
            'm_cmd_active': bool(status & M_GENI_CMD_ACTIVE),
            's_cmd_active': bool(status & S_GENI_CMD_ACTIVE),
            'm_clk': _decode_clk_cfg(regs['GENI_SER_M_CLK_CFG']),
            's_clk': _decode_clk_cfg(regs['GENI_SER_S_CLK_CFG']),
            'clk_sel': regs['GENI_CLK_SEL'] & 0x7,
            'ios': f"{regs['GENI_IOS']:#010x}",
            'rx_fifo_words': rx_st & RX_FIFO_WC_MSK,
            'rx_fifo_last': bool(rx_st & RX_LAST),
            'rx_fifo_last_valid': (rx_st >> RX_LAST_VALID_SHIFT) & RX_LAST_VALID_MSK,
            'tx_fifo_words': tx_st & TX_FIFO_WC_MSK,
            'hw_params': _decode_hw_params(regs['SE_HW_PARAM_0'], regs['SE_HW_PARAM_1']),
            'manual_rfr': f"{regs['UART_MANUAL_RFR']:#010x}",
            'tx_trans_cfg': f"{regs['UART_TX_TRANS_CFG']:#010x}",
            'rx_trans_cfg': f"{regs['UART_RX_TRANS_CFG']:#010x}",
            'dma_mode': bool(regs['SE_DMA_MODE_EN'] & 1),
        },
        'guarded': {
            'wrap0_qupv3_hw_ver': 'unmapped' if qup_ver is None else f'{qup_ver:#010x}',
            'gcc_s2_cbcr': 'unmapped' if s2_cbcr is None else f'{s2_cbcr:#010x}',
            'gcc_s2_dfs_cmd': 'unmapped' if s2_dfs is None else f'{s2_dfs:#010x}',
            'tlmm': tlmm,
        },
    }


def _save_se2_state(sess: SAMSession) -> dict[int, int]:
    return {off: sess.se_rd32(off) for off in SAVED_SE2_REGS}


def _cancel_s_cmd(sess: SAMSession, timeout_s: float = 0.05) -> None:
    if not (sess.se_rd32(GENI_STATUS) & S_GENI_CMD_ACTIVE):
        return
    sess.se_wr32(GENI_S_IRQ_CLEAR, S_CMD_CANCEL_EN | S_CMD_ABORT_EN)
    sess.se_wr32(GENI_S_CMD_CTRL, S_GENI_CMD_CANCEL)
    deadline = sess.clock() + timeout_s
    while sess.clock() < deadline:
        if not (sess.se_rd32(GENI_STATUS) & S_GENI_CMD_ACTIVE):
            break
        sess.sleeper(0.001)
    if sess.se_rd32(GENI_STATUS) & S_GENI_CMD_ACTIVE:
        sess.se_wr32(GENI_S_CMD_CTRL, S_GENI_CMD_ABORT)
        deadline = sess.clock() + timeout_s
        while sess.clock() < deadline:
            if not (sess.se_rd32(GENI_STATUS) & S_GENI_CMD_ACTIVE):
                break
            sess.sleeper(0.001)
    sess.se_wr32(GENI_S_IRQ_CLEAR, 0xFFFFFFFF)


def _restore_se2_state(sess: SAMSession, saved: dict[int, int], was_rx_active: bool) -> None:
    if not was_rx_active:
        _cancel_s_cmd(sess)
    for off, val in saved.items():
        if sess.se_rd32(off) != val:
            sess.se_wr32(off, val)
    if was_rx_active and not (sess.se_rd32(GENI_STATUS) & S_GENI_CMD_ACTIVE):
        sess.se_wr32(GENI_S_CMD0, UART_START_READ)


def _require_uart_protocol(sess: SAMSession) -> int:
    fw_rev = sess.se_rd32(GENI_FW_REV_RO)
    proto = (fw_rev >> 8) & 0xFF
    if proto != GENI_PROTO_UART:
        raise Refused(f'GENI SE2 protocol is {proto:#x} (FW_REV={fw_rev:#x}), expected UART ({GENI_PROTO_UART})')
    return fw_rev


def _ensure_uart_ready(sess: SAMSession, *, need_tx: bool) -> bool:
    """Configure minimal 8N1 FIFO mode + start RX if needed. Returns prior S_GENI_CMD_ACTIVE."""
    was_rx_active = bool(sess.se_rd32(GENI_STATUS) & S_GENI_CMD_ACTIVE)
    if not was_rx_active:
        sess.se_wr32(SE_DMA_MODE_EN, 0)
        sess.se_wr32(SE_GENI_BYTE_GRAN, 0)
        sess.se_wr32(UART_RX_PACKING_CFG0, PACK_4X8_CFG0)
        sess.se_wr32(UART_RX_PACKING_CFG1, PACK_4X8_CFG1)
        sess.se_wr32(UART_RX_WORD_LEN, 8)
        sess.se_wr32(UART_RX_TRANS_CFG, 0)
        sess.se_wr32(UART_RX_PARITY_CFG, 0)
        sess.se_wr32(UART_RX_STALE_CNT, 160)
        sess.se_wr32(UART_MANUAL_RFR, 0)
        sess.se_wr32(UART_LOOPBACK_CFG, 0)
        if not (sess.se_rd32(GENI_SER_S_CLK_CFG) & 1):
            sess.se_wr32(GENI_SER_S_CLK_CFG, sess.se_rd32(GENI_SER_S_CLK_CFG) | 1)
        sess.se_wr32(GENI_S_IRQ_CLEAR, 0xFFFFFFFF)
        sess.se_wr32(GENI_S_CMD0, UART_START_READ)
    if need_tx:
        sess.se_wr32(SE_DMA_MODE_EN, 0)
        sess.se_wr32(SE_GENI_BYTE_GRAN, 0)
        sess.se_wr32(UART_TX_PACKING_CFG0, PACK_4X8_CFG0)
        sess.se_wr32(UART_TX_PACKING_CFG1, PACK_4X8_CFG1)
        sess.se_wr32(UART_TX_WORD_LEN, 8)
        sess.se_wr32(UART_TX_STOP_BIT_LEN, 0)
        sess.se_wr32(UART_TX_TRANS_CFG, 0)
        sess.se_wr32(UART_TX_PARITY_CFG, 0)
        if not (sess.se_rd32(GENI_SER_M_CLK_CFG) & 1):
            sess.se_wr32(GENI_SER_M_CLK_CFG, sess.se_rd32(GENI_SER_M_CLK_CFG) | 1)
    return was_rx_active


def drain_rx_fifo(sess: SAMSession, max_words: int = 256) -> bytes:
    """Drain currently queued words from SE_GENI_RX_FIFOn using RX_FIFO_STATUS."""
    out = bytearray()
    read_words = 0
    while read_words < max_words:
        st = sess.se_rd32(GENI_RX_FIFO_STATUS)
        wc = st & RX_FIFO_WC_MSK
        if wc == 0:
            break
        rx_last = bool(st & RX_LAST)
        last_valid = (st >> RX_LAST_VALID_SHIFT) & RX_LAST_VALID_MSK
        take = min(wc, max_words - read_words)
        for i in range(take):
            word = sess.se_rd32(GENI_RX_FIFOn)
            is_final = rx_last and (i == wc - 1)
            nbytes = last_valid if (is_final and 1 <= last_valid <= 3) else 4
            out += struct.pack('<I', word)[:nbytes]
        read_words += take
        if take < wc:
            break
    return bytes(out)


def tx_bytes(sess: SAMSession, data: bytes, timeout_s: float = 0.5) -> bool:
    """Transmit bytes over GENI SE2 primary sequencer (FIFO mode, 4 bytes/word)."""
    if not data:
        return True
    deadline = sess.clock() + timeout_s
    while sess.se_rd32(GENI_STATUS) & M_GENI_CMD_ACTIVE:
        if sess.clock() >= deadline:
            return False
        sess.sleeper(0.001)
    sess.se_wr32(GENI_M_IRQ_CLEAR, 0xFFFFFFFF)
    sess.se_wr32(UART_TX_TRANS_LEN, len(data))
    sess.se_wr32(GENI_M_CMD0, UART_START_TX)
    for off in range(0, len(data), 4):
        chunk = data[off:off + 4].ljust(4, b'\x00')
        word = struct.unpack('<I', chunk)[0]
        sess.se_wr32(GENI_TX_FIFOn, word)
    while sess.clock() < deadline:
        irq = sess.se_rd32(GENI_M_IRQ_STATUS)
        if irq & M_CMD_DONE_EN:
            sess.se_wr32(GENI_M_IRQ_CLEAR, irq)
            return True
        if not (sess.se_rd32(GENI_STATUS) & M_GENI_CMD_ACTIVE):
            return True
        sess.sleeper(0.001)
    return False


def _enable_s2_clock(sess: SAMSession) -> tuple[bool, int, int]:
    """Vote GCC_QUPV3_WRAP0_S2_CLK on via APCS vote bit 12 and poll CBCR CLK_OFF clear.

    Returns (voted_here, cbcr_before, cbcr_after). Fails closed if CBCR stays gated.
    """
    cbcr_before = sess.rd32(GCC_S2_CBCR_PA)
    if not (cbcr_before & GCC_CBCR_CLK_OFF):
        return (False, cbcr_before, cbcr_before)
    vote = sess.rd32(GCC_APCS_CLK_BRANCH_ENA_VOTE_PA)
    voted_here = not bool(vote & GCC_S2_VOTE_BIT)
    if voted_here:
        sess.wr32(GCC_APCS_CLK_BRANCH_ENA_VOTE_PA, vote | GCC_S2_VOTE_BIT)
    deadline = sess.clock() + 0.005
    cbcr_after = sess.rd32(GCC_S2_CBCR_PA)
    while (cbcr_after & GCC_CBCR_CLK_OFF) and sess.clock() < deadline:
        sess.sleeper(0.0002)
        cbcr_after = sess.rd32(GCC_S2_CBCR_PA)
    if cbcr_after & GCC_CBCR_CLK_OFF:
        if voted_here:
            cur = sess.rd32(GCC_APCS_CLK_BRANCH_ENA_VOTE_PA)
            sess.wr32(GCC_APCS_CLK_BRANCH_ENA_VOTE_PA, cur & ~GCC_S2_VOTE_BIT)
        raise Refused(f'GCC_S2_CBCR stayed gated after vote ({cbcr_after:#010x})')
    return (voted_here, cbcr_before, cbcr_after)


def _restore_s2_clock(sess: SAMSession, voted_here: bool) -> None:
    if voted_here:
        cur = sess.rd32(GCC_APCS_CLK_BRANCH_ENA_VOTE_PA)
        sess.wr32(GCC_APCS_CLK_BRANCH_ENA_VOTE_PA, cur & ~GCC_S2_VOTE_BIT)


def cmd_ping(
    sess: SAMSession,
    *,
    mode: str = 'fw-version',
    timeout_s: float = 2.0,
    seq: int = 0,
    enable_clock: bool = False,
) -> dict[str, Any]:
    """Send a read-only SAM firmware-version query (or ACK/NAK) and decode replies."""
    if not sess.allow_writes:
        raise Refused('ping requires --write')
    if mode == 'fw-version':
        tx_frame = pack_command(TC_SAM, TID_SAM, TID_HOST, 0, CID_SAM_FW_VERSION, rqid=0, data=b'', seq=seq, sequenced=True)
    elif mode == 'ack':
        tx_frame = pack_ack(seq)
    elif mode == 'nak':
        tx_frame = pack_nak()
    else:
        raise Refused(f'unknown ping mode: {mode}')

    voted_here = False
    cbcr_info: dict[str, str] | None = None
    if enable_clock:
        voted_here, cb0, cb1 = _enable_s2_clock(sess)
        cbcr_info = {'before': f'{cb0:#010x}', 'after': f'{cb1:#010x}', 'voted_here': str(voted_here)}

    saved: dict[int, int] | None = None
    was_rx_active = False
    raw_rx = bytearray()
    decoder = StreamDecoder()
    frames: list[dict[str, Any]] = []
    acks_sent: list[int] = []
    tx_ok = False
    stale_drained = 0
    try:
        _require_uart_protocol(sess)
        saved = _save_se2_state(sess)
        was_rx_active = _ensure_uart_ready(sess, need_tx=True)
        stale = drain_rx_fifo(sess)
        stale_drained = len(stale)
        tx_ok = tx_bytes(sess, tx_frame)
        deadline = sess.clock() + timeout_s
        got_fw_reply = False
        while sess.clock() < deadline:
            chunk = drain_rx_fifo(sess)
            if chunk:
                raw_rx += chunk
                new_frames = decoder.feed(chunk)
                for fr in new_frames:
                    frames.append(fr)
                    if fr['type'] == SSH_TYPE_DATA_SEQ:
                        tx_bytes(sess, pack_ack(fr['seq']))
                        acks_sent.append(fr['seq'])
                    cmd = fr.get('command')
                    if mode == 'fw-version' and cmd and cmd['tc'] == TC_SAM and cmd['cid'] == CID_SAM_FW_VERSION:
                        got_fw_reply = True
                if got_fw_reply:
                    break
            else:
                sess.sleeper(0.005)
    finally:
        if saved is not None:
            _restore_se2_state(sess, saved, was_rx_active)
        _restore_s2_clock(sess, voted_here)

    fw_version = None
    for fr in frames:
        cmd = fr.get('command')
        if cmd and 'fw_version' in cmd:
            fw_version = cmd['fw_version']
            break

    return {
        'mode': 'ping',
        'ping_mode': mode,
        'clock': cbcr_info,
        'tx_ok': tx_ok,
        'tx_hex': tx_frame.hex(),
        'stale_bytes_drained': stale_drained,
        'rx_bytes': len(raw_rx),
        'rx_hex': bytes(raw_rx).hex(),
        'frames': frames,
        'acks_sent': acks_sent,
        'fw_version': fw_version,
        'decode_errors': decoder.errors,
        'bytes_skipped': decoder.bytes_skipped,
        'restored': True,
    }


def cmd_listen(
    sess: SAMSession,
    *,
    seconds: float = 5.0,
    ack: bool = False,
    enable_clock: bool = False,
) -> dict[str, Any]:
    """Poll RX FIFO for `seconds` seconds; zero TX writes unless `ack=True`."""
    if not sess.allow_writes:
        raise Refused('listen requires --write')
    if seconds < 0 or seconds > 600:
        raise Refused(f'listen seconds out of range [0, 600]: {seconds}')

    voted_here = False
    cbcr_info: dict[str, str] | None = None
    if enable_clock:
        voted_here, cb0, cb1 = _enable_s2_clock(sess)
        cbcr_info = {'before': f'{cb0:#010x}', 'after': f'{cb1:#010x}', 'voted_here': str(voted_here)}

    saved: dict[int, int] | None = None
    was_rx_active = False
    raw_rx = bytearray()
    decoder = StreamDecoder()
    frames: list[dict[str, Any]] = []
    acks_sent: list[int] = []
    polls = 0
    try:
        _require_uart_protocol(sess)
        saved = _save_se2_state(sess)
        was_rx_active = _ensure_uart_ready(sess, need_tx=ack)
        deadline = sess.clock() + seconds
        while True:
            polls += 1
            chunk = drain_rx_fifo(sess)
            if chunk:
                raw_rx += chunk
                new_frames = decoder.feed(chunk)
                for fr in new_frames:
                    frames.append(fr)
                    if ack and fr['type'] == SSH_TYPE_DATA_SEQ:
                        tx_bytes(sess, pack_ack(fr['seq']))
                        acks_sent.append(fr['seq'])
            if sess.clock() >= deadline:
                break
            if not chunk:
                sess.sleeper(0.005)
    finally:
        if saved is not None:
            _restore_se2_state(sess, saved, was_rx_active)
        _restore_s2_clock(sess, voted_here)

    return {
        'mode': 'listen',
        'seconds': seconds,
        'clock': cbcr_info,
        'ack_enabled': ack,
        'polls': polls,
        'rx_bytes': len(raw_rx),
        'rx_hex': bytes(raw_rx).hex(),
        'frames': frames,
        'acks_sent': acks_sent,
        'decode_errors': decoder.errors,
        'bytes_skipped': decoder.bytes_skipped,
        'restored': True,
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description='Live EL2 SP11 SAM UART2 (GENI SE2 0x00B88000) probe')
    ap.add_argument('--device', default=None, help='optional proxy tty/socket override')
    sub = ap.add_subparsers(dest='command', required=True)

    sub.add_parser('survey', help='read-only GENI SE2 + guarded TLMM/WRAP0/GCC survey')

    p_ping = sub.add_parser('ping', help='--write gated SAM version/ACK/NAK ping')
    p_ping.add_argument('--write', action='store_true', help='explicitly permit GENI UART writes')
    p_ping.add_argument('--enable-clock', action='store_true', help='vote GCC_QUPV3_WRAP0_S2_CLK on and restore on exit')
    p_ping.add_argument('--mode', choices=('fw-version', 'ack', 'nak'), default='fw-version')
    p_ping.add_argument('--timeout', type=float, default=2.0)
    p_ping.add_argument('--seq', type=int, default=0)

    p_listen = sub.add_parser('listen', help='--write gated passive RX capture (zero TX unless --ack)')
    p_listen.add_argument('--write', action='store_true', help='explicitly permit RX FIFO drain / RX arming')
    p_listen.add_argument('--enable-clock', action='store_true', help='vote GCC_QUPV3_WRAP0_S2_CLK on and restore on exit')
    p_listen.add_argument('--seconds', type=float, default=5.0)
    p_listen.add_argument('--ack', action='store_true', help='send SSH ACK for incoming DATA_SEQ frames')
    return ap


def main(argv: list[str] | None = None, *, proxy: Any = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in ('ping', 'listen') and not args.write:
        print(json.dumps({'status': 'REFUSED', 'error': f'{args.command} requires --write'}), file=sys.stderr)
        return 2
    if proxy is None:
        qp = _load_q1n1proxy()
        proxy = qp.connect(device=args.device, serial=getattr(qp, 'SP11_SERIAL', 'SP11-Q1N1-EL2'))
    allow_writes = bool(getattr(args, 'write', False))
    sess = SAMSession(proxy, allow_writes=allow_writes)
    try:
        if args.command == 'survey':
            result = cmd_survey(sess)
        elif args.command == 'ping':
            result = cmd_ping(sess, mode=args.mode, timeout_s=args.timeout, seq=args.seq,
                              enable_clock=args.enable_clock)
        elif args.command == 'listen':
            result = cmd_listen(sess, seconds=args.seconds, ack=args.ack,
                                enable_clock=args.enable_clock)
        else:
            raise Refused(f'unknown command {args.command}')
    except Refused as exc:
        print(json.dumps({'status': 'REFUSED', 'error': str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
