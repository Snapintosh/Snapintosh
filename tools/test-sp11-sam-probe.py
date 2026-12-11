#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Host unit tests for tools/sp11-sam-probe.py (no hardware access)."""
from __future__ import annotations

import binascii
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

TOOLS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('sp11_sam_probe', TOOLS / 'sp11-sam-probe.py')
assert spec and spec.loader
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


class FakeClock:
    def __init__(self, start: float = 100.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += dt


class FakeGENIProxy:
    """In-memory behavioral model of X1E80100 GENI SE2 + guarded TLMM/WRAP0/GCC."""

    def __init__(
        self,
        *,
        fw_rev: int = 0x00000205,
        tlmm_mapped: bool = True,
        wrap0_mapped: bool = True,
        gcc_mapped: bool = True,
        s_active_init: bool = False,
        on_tx=None,
    ):
        self.regs: dict[int, int] = {
            P.SE2_BASE + P.GENI_STATUS: P.S_GENI_CMD_ACTIVE if s_active_init else 0,
            P.SE2_BASE + P.GENI_SER_M_CLK_CFG: 0x00000011,
            P.SE2_BASE + P.GENI_SER_S_CLK_CFG: 0x00000011,
            P.SE2_BASE + P.GENI_FW_REV_RO: fw_rev,
            P.SE2_BASE + P.GENI_CLK_SEL: 0x00000006,
            P.SE2_BASE + P.GENI_IOS: 0x00000001,
            P.SE2_BASE + P.SE_GENI_BYTE_GRAN: 0x00000000,
            P.SE2_BASE + P.SE_DMA_MODE_EN: 0x00000000,
            P.SE2_BASE + P.UART_LOOPBACK_CFG: 0x00000000,
            P.SE2_BASE + P.UART_TX_TRANS_CFG: 0x00000000,
            P.SE2_BASE + P.UART_RX_TRANS_CFG: 0x00000000,
            P.SE2_BASE + P.UART_TX_PARITY_CFG: 0x00000000,
            P.SE2_BASE + P.UART_RX_PARITY_CFG: 0x00000000,
            P.SE2_BASE + P.UART_TX_WORD_LEN: 8,
            P.SE2_BASE + P.UART_RX_WORD_LEN: 8,
            P.SE2_BASE + P.UART_TX_STOP_BIT_LEN: 0,
            P.SE2_BASE + P.UART_TX_PACKING_CFG0: P.PACK_4X8_CFG0,
            P.SE2_BASE + P.UART_TX_PACKING_CFG1: P.PACK_4X8_CFG1,
            P.SE2_BASE + P.UART_RX_PACKING_CFG0: P.PACK_4X8_CFG0,
            P.SE2_BASE + P.UART_RX_PACKING_CFG1: P.PACK_4X8_CFG1,
            P.SE2_BASE + P.UART_RX_STALE_CNT: 160,
            P.SE2_BASE + P.UART_MANUAL_RFR: 0,
            P.SE2_BASE + P.GENI_M_IRQ_STATUS: 0,
            P.SE2_BASE + P.GENI_S_IRQ_STATUS: 0,
            P.SE2_BASE + P.SE_HW_PARAM_0: 0x20102868,
            P.SE2_BASE + P.SE_HW_PARAM_1: 0x20204800,
        }
        self.tlmm_mapped = tlmm_mapped
        self.wrap0_mapped = wrap0_mapped
        self.gcc_mapped = gcc_mapped
        if tlmm_mapped:
            for pin, cfg, io_val in (
                (8, 0x205, 0x1),
                (9, 0x207, 0x1),
                (10, 0x207, 0x1),
                (11, 0x205, 0x1),
                (91, 0x001, 0x0),
            ):
                self.regs[P.TLMM_BASE + pin * P.TLMM_GPIO_STRIDE] = cfg
                self.regs[P.TLMM_BASE + pin * P.TLMM_GPIO_STRIDE + 4] = io_val
        if wrap0_mapped:
            self.regs[P.QUPV3_HW_VER_PA] = 0x20050000
        if gcc_mapped:
            self.regs[P.GCC_S2_CBCR_PA] = 0x00004000
            self.regs[P.GCC_S2_DFS_CMD_PA] = 0x00000001

        self.guard_mode = P.GUARD_OFF
        self.exc_count = 0
        self.read_addrs: list[int] = []
        self.writes: list[tuple[int, int]] = []
        self.rx_chunks: list[bytes] = []
        self._cur_rx_words: list[int] = []
        self._cur_rx_last_valid = 0
        self._tx_expected = 0
        self._tx_buf = bytearray()
        self.tx_packets: list[bytes] = []
        self.on_tx = on_tx

    def queue_rx(self, data: bytes) -> None:
        self.rx_chunks.append(bytes(data))

    def _prime_rx(self) -> None:
        if self._cur_rx_words or not self.rx_chunks:
            return
        chunk = self.rx_chunks.pop(0)
        if not chunk:
            return
        words = []
        for off in range(0, len(chunk), 4):
            piece = chunk[off:off + 4]
            words.append(struct.unpack('<I', piece.ljust(4, b'\x00'))[0])
        self._cur_rx_words = words
        rem = len(chunk) % 4
        self._cur_rx_last_valid = rem if rem else 4

    def set_exc_guard(self, mode: int) -> None:
        self.guard_mode = mode

    def get_exc_count(self) -> int:
        return self.exc_count

    def _is_mapped(self, addr: int) -> bool:
        if P.SE2_BASE <= addr < P.SE2_BASE + 0x1000:
            return True
        if P.TLMM_BASE <= addr < P.TLMM_BASE + 0x200000:
            return self.tlmm_mapped
        if P.WRAP0_BASE <= addr < P.WRAP0_BASE + 0x2000:
            return self.wrap0_mapped
        if P.GCC_BASE <= addr < P.GCC_BASE + 0x100000:
            return self.gcc_mapped
        return False

    def read32(self, addr: int) -> int:
        self.read_addrs.append(addr)
        if not self._is_mapped(addr):
            if self.guard_mode == P.GUARD_MARK:
                self.exc_count += 1
                return P.GUARD_MARKER_LO32
            raise RuntimeError(f'unguarded EL2 data abort at {addr:#x}')
        if addr == P.SE2_BASE + P.GENI_RX_FIFO_STATUS:
            self._prime_rx()
            wc = len(self._cur_rx_words)
            if wc == 0:
                return 0
            return P.RX_LAST | ((self._cur_rx_last_valid & 0x7) << P.RX_LAST_VALID_SHIFT) | wc
        if addr == P.SE2_BASE + P.GENI_RX_FIFOn:
            if not self._cur_rx_words:
                return 0
            return self._cur_rx_words.pop(0)
        return self.regs.get(addr, 0)

    def write32(self, addr: int, val: int) -> None:
        val &= 0xFFFFFFFF
        self.writes.append((addr, val))
        if not self._is_mapped(addr):
            raise RuntimeError(f'write to unmapped {addr:#x}')
        off = addr - P.SE2_BASE
        if off == P.GENI_S_CMD0 and val == P.UART_START_READ:
            self.regs[P.SE2_BASE + P.GENI_STATUS] |= P.S_GENI_CMD_ACTIVE
        elif off == P.GENI_S_CMD_CTRL and (val & (P.S_GENI_CMD_CANCEL | P.S_GENI_CMD_ABORT)):
            self.regs[P.SE2_BASE + P.GENI_STATUS] &= ~P.S_GENI_CMD_ACTIVE
        elif off == P.UART_TX_TRANS_LEN:
            self._tx_expected = val
            self._tx_buf.clear()
        elif off == P.GENI_M_CMD0 and val == P.UART_START_TX:
            self.regs[P.SE2_BASE + P.GENI_STATUS] |= P.M_GENI_CMD_ACTIVE
        elif off == P.GENI_TX_FIFOn:
            raw = struct.pack('<I', val)
            need = self._tx_expected - len(self._tx_buf)
            self._tx_buf += raw[:max(0, min(4, need))]
            if len(self._tx_buf) >= self._tx_expected:
                pkt = bytes(self._tx_buf)
                self.tx_packets.append(pkt)
                self.regs[P.SE2_BASE + P.GENI_STATUS] &= ~P.M_GENI_CMD_ACTIVE
                self.regs[P.SE2_BASE + P.GENI_M_IRQ_STATUS] |= P.M_CMD_DONE_EN
                if self.on_tx is not None:
                    self.on_tx(self, pkt)
        elif off == P.GENI_M_IRQ_CLEAR:
            self.regs[P.SE2_BASE + P.GENI_M_IRQ_STATUS] &= ~val
        elif off == P.GENI_S_IRQ_CLEAR:
            self.regs[P.SE2_BASE + P.GENI_S_IRQ_STATUS] &= ~val
        else:
            self.regs[addr] = val


class TestSSHCodec(unittest.TestCase):
    def test_crc16_vectors(self):
        self.assertEqual(P.crc16_ccitt_false(b'123456789'), 0x29B1)
        self.assertEqual(P.crc16_ccitt_false(b''), 0xFFFF)
        for sample in (b'\x00', b'\x40\x00\x00\x01', b'\x80\x08\x00\x00', bytes(range(64))):
            self.assertEqual(P.crc16_ccitt_false(sample), binascii.crc_hqx(sample, 0xFFFF))

    def test_ack_nak_known_bytes(self):
        ack1 = P.pack_ack(1)
        self.assertEqual(ack1.hex(), 'aa55400000017dfaffff')
        u = P.unpack_frame(ack1)
        self.assertEqual((u['type'], u['type_name'], u['len'], u['seq'], u['payload_hex']), (0x40, 'ACK', 0, 1, ''))
        nak = P.pack_nak()
        u_nak = P.unpack_frame(nak)
        self.assertEqual((u_nak['type'], u_nak['type_name'], u_nak['len'], u_nak['seq']), (0x04, 'NAK', 0, 0))

    def test_command_roundtrip_and_fw_version_decode(self):
        req = P.pack_command(P.TC_SAM, P.TID_SAM, P.TID_HOST, 0, P.CID_SAM_FW_VERSION, rqid=0, seq=7)
        u_req = P.unpack_frame(req)
        self.assertEqual(u_req['type'], P.SSH_TYPE_DATA_SEQ)
        self.assertEqual(u_req['seq'], 7)
        self.assertEqual(u_req['len'], 8)
        cmd = u_req['command']
        self.assertEqual((cmd['tc'], cmd['tid'], cmd['sid'], cmd['iid'], cmd['rqid'], cmd['cid']), (1, 1, 0, 0, 0, 0x13))
        self.assertFalse(cmd['is_event'])

        ver_word = (14 << 24) | (312 << 8) | 9
        rsp = P.pack_command(
            P.TC_SAM, P.TID_HOST, P.TID_SAM, 0, P.CID_SAM_FW_VERSION,
            rqid=0, data=struct.pack('<I', ver_word), seq=3, sequenced=True,
        )
        u_rsp = P.unpack_frame(rsp)
        self.assertEqual(u_rsp['command']['fw_version'], '14.312.9')

    def test_hid_event_decode(self):
        report = bytes([0x01, 0x00, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00])
        ev = P.pack_command(
            P.TC_HID, P.TID_HOST, P.TID_KIP, 0x01, P.CID_HID_INPUT,
            rqid=0x15, data=report, seq=0, sequenced=False,
        )
        u = P.unpack_frame(ev)
        self.assertEqual(u['type_name'], 'DATA_NSQ')
        self.assertTrue(u['command']['is_event'])
        self.assertEqual(u['command']['hid_device'], 'keyboard')
        self.assertEqual(u['command']['hid_event'], 'input_report')
        self.assertEqual(u['command']['data_hex'], report.hex())

    def test_reject_corrupted_header_crc(self):
        raw = bytearray(P.pack_ack(2))
        raw[6] ^= 0x01
        with self.assertRaisesRegex(P.SSHFrameError, 'header-crc'):
            P.unpack_frame(bytes(raw))

    def test_reject_corrupted_payload_crc(self):
        raw = bytearray(P.pack_command(P.TC_SAM, P.TID_SAM, P.TID_HOST, 0, P.CID_SAM_FW_VERSION))
        raw[-1] ^= 0x80
        with self.assertRaisesRegex(P.SSHFrameError, 'payload-crc'):
            P.unpack_frame(bytes(raw))

    def test_reject_truncated_and_trailing_and_bad_len(self):
        frame = P.pack_command(P.TC_SAM, P.TID_SAM, P.TID_HOST, 0, P.CID_SAM_FW_VERSION)
        for cut in (0, 1, 2, 5, 7, 8, len(frame) - 1):
            with self.assertRaises(P.SSHFrameError):
                P.unpack_frame(frame[:cut])
        with self.assertRaisesRegex(P.SSHFrameError, 'trailing'):
            P.unpack_frame(frame + b'\x00')
        with self.assertRaisesRegex(P.SSHFrameError, 'non-empty'):
            P.pack_frame(P.SSH_TYPE_DATA_SEQ, 0, b'')
        with self.assertRaisesRegex(P.SSHFrameError, 'empty'):
            P.pack_frame(P.SSH_TYPE_ACK, 0, b'\x01')

    def test_stream_decoder_recovers_after_garbage_and_bad_crc(self):
        bad = bytearray(P.pack_ack(5))
        bad[7] ^= 0xFF
        good1 = P.pack_ack(9)
        good2 = P.pack_command(P.TC_HID, P.TID_HOST, P.TID_KIP, 3, P.CID_HID_INPUT, rqid=0x15, data=b'\x02\x10\x20', sequenced=False)
        stream = b'\xDE\xAD\xBE' + bytes(bad) + good1 + good2
        dec = P.StreamDecoder()
        got = []
        for i in range(0, len(stream), 3):
            got.extend(dec.feed(stream[i:i + 3]))
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0]['seq'], 9)
        self.assertEqual(got[1]['command']['hid_device'], 'touchpad')
        self.assertGreaterEqual(dec.errors['bad_sync'], 1)
        self.assertEqual(dec.errors['header_crc'], 1)


class TestProbeHardwareModel(unittest.TestCase):
    def test_survey_readonly_and_boot47_decode(self):
        proxy = FakeGENIProxy(tlmm_mapped=True, wrap0_mapped=True, gcc_mapped=True)
        sess = P.SAMSession(proxy, allow_writes=False)
        res = P.cmd_survey(sess)
        self.assertEqual(proxy.writes, [])
        self.assertNotIn(P.SE2_BASE + P.GENI_TX_FIFOn, proxy.read_addrs)
        self.assertNotIn(P.SE2_BASE + P.GENI_RX_FIFOn, proxy.read_addrs)
        self.assertEqual(res['decoded']['protocol_name'], 'UART')
        self.assertEqual(res['decoded']['m_clk'], {'raw': '0x00000011', 'enabled': True, 'divider': 1})
        self.assertEqual(res['decoded']['hw_params'], {
            'tx_fifo_depth_words': 16,
            'tx_fifo_width_bits': 32,
            'rx_fifo_depth_words': 32,
            'rx_fifo_width_bits': 32,
        })
        self.assertEqual(res['guarded']['tlmm']['gpio8_CTS']['func_sel'], 1)
        self.assertEqual(res['guarded']['tlmm']['gpio11_RX']['func_sel'], 1)
        self.assertEqual(proxy.guard_mode, P.GUARD_OFF)

    def test_survey_guarded_unmapped_tlmm_wrap0_gcc(self):
        proxy = FakeGENIProxy(tlmm_mapped=False, wrap0_mapped=False, gcc_mapped=False)
        sess = P.SAMSession(proxy, allow_writes=False)
        res = P.cmd_survey(sess)
        self.assertEqual(proxy.writes, [])
        self.assertEqual(proxy.guard_mode, P.GUARD_OFF)
        self.assertEqual(res['guarded']['wrap0_qupv3_hw_ver'], 'unmapped')
        self.assertEqual(res['guarded']['gcc_s2_cbcr'], 'unmapped')
        for key, val in res['guarded']['tlmm'].items():
            self.assertEqual(val, 'unmapped', key)

    def test_write_refusal_on_ping_and_listen(self):
        proxy = FakeGENIProxy()
        sess = P.SAMSession(proxy, allow_writes=False)
        with self.assertRaises(P.Refused):
            P.cmd_ping(sess)
        with self.assertRaises(P.Refused):
            P.cmd_listen(sess, seconds=1.0)
        self.assertEqual(proxy.writes, [])

        err = io.StringIO()
        with redirect_stderr(err):
            rc = P.main(['ping'], proxy=proxy)
        self.assertEqual(rc, 2)
        self.assertIn('REFUSED', err.getvalue())
        self.assertEqual(proxy.writes, [])

        err2 = io.StringIO()
        with redirect_stderr(err2):
            rc2 = P.main(['listen', '--seconds', '1'], proxy=proxy)
        self.assertEqual(rc2, 2)
        self.assertEqual(proxy.writes, [])

    def test_refuses_non_uart_engine(self):
        proxy = FakeGENIProxy(fw_rev=0x00000305)  # proto 3 = I2C, not UART
        sess = P.SAMSession(proxy, allow_writes=True)
        with self.assertRaisesRegex(P.Refused, 'expected UART'):
            P.cmd_ping(sess)
        self.assertEqual(proxy.writes, [])

    def test_ping_fw_version_roundtrip_and_restore(self):
        clk = FakeClock()

        def reply_handler(fp: FakeGENIProxy, pkt: bytes) -> None:
            fr = P.unpack_frame(pkt)
            cmd = fr.get('command')
            if cmd and cmd['tc'] == P.TC_SAM and cmd['cid'] == P.CID_SAM_FW_VERSION:
                ver = (10 << 24) | (200 << 8) | 5
                rsp = P.pack_command(
                    P.TC_SAM, P.TID_HOST, P.TID_SAM, 0, P.CID_SAM_FW_VERSION,
                    rqid=cmd['rqid'], data=struct.pack('<I', ver), seq=1, sequenced=True,
                )
                fp.queue_rx(P.pack_ack(fr['seq']))
                fp.queue_rx(rsp[:7])
                fp.queue_rx(rsp[7:])

        proxy = FakeGENIProxy(s_active_init=False, on_tx=reply_handler)
        orig_snapshot = {off: proxy.regs[P.SE2_BASE + off] for off in P.SAVED_SE2_REGS}
        sess = P.SAMSession(proxy, allow_writes=True, clock=clk, sleeper=clk.sleep)
        res = P.cmd_ping(sess, mode='fw-version', timeout_s=1.0, seq=0)

        self.assertTrue(res['tx_ok'])
        self.assertEqual(res['fw_version'], '10.200.5')
        self.assertEqual(res['acks_sent'], [1])
        self.assertEqual(len(proxy.tx_packets), 2)
        self.assertEqual(P.unpack_frame(proxy.tx_packets[1])['type_name'], 'ACK')
        self.assertEqual(proxy.regs[P.SE2_BASE + P.GENI_STATUS] & P.S_GENI_CMD_ACTIVE, 0)
        for off, want in orig_snapshot.items():
            self.assertEqual(proxy.regs[P.SE2_BASE + off], want, hex(off))

    def test_listen_zero_tx_by_default_and_ack_opt_in(self):
        kbd = P.pack_command(
            P.TC_HID, P.TID_HOST, P.TID_KIP, 0x01, P.CID_HID_INPUT,
            rqid=0x15, data=b'\x01\x00\x04\x00\x00\x00\x00\x00', seq=0, sequenced=False,
        )
        kip_seq = P.pack_command(
            P.TC_KIP, P.TID_HOST, P.TID_SAM, 0x00, P.CID_KIP_STATE,
            rqid=0x0E, data=b'\x01', seq=4, sequenced=True,
        )

        # Case 1: --ack omitted -> ZERO TX writes even on DATA_SEQ!
        clk1 = FakeClock()
        proxy1 = FakeGENIProxy(s_active_init=True)
        proxy1.queue_rx(kbd)
        proxy1.queue_rx(kip_seq)
        sess1 = P.SAMSession(proxy1, allow_writes=True, clock=clk1, sleeper=clk1.sleep)
        res1 = P.cmd_listen(sess1, seconds=0.05, ack=False)
        self.assertEqual(len(res1['frames']), 2)
        self.assertEqual(res1['frames'][0]['command']['hid_device'], 'keyboard')
        self.assertEqual(res1['frames'][1]['command']['tc_name'], 'KIP')
        self.assertEqual(res1['acks_sent'], [])
        self.assertEqual(proxy1.tx_packets, [])
        tx_addrs = {P.SE2_BASE + P.GENI_TX_FIFOn, P.SE2_BASE + P.GENI_M_CMD0, P.SE2_BASE + P.UART_TX_TRANS_LEN}
        self.assertEqual([a for a, _ in proxy1.writes if a in tx_addrs], [])

        # Case 2: --ack enabled -> sends ACK for DATA_SEQ only (never DATA_NSQ)
        clk2 = FakeClock()
        proxy2 = FakeGENIProxy(s_active_init=True)
        proxy2.queue_rx(kbd + kip_seq)
        sess2 = P.SAMSession(proxy2, allow_writes=True, clock=clk2, sleeper=clk2.sleep)
        res2 = P.cmd_listen(sess2, seconds=0.05, ack=True)
        self.assertEqual(len(res2['frames']), 2)
        self.assertEqual(res2['acks_sent'], [4])
        self.assertEqual(len(proxy2.tx_packets), 1)
        self.assertEqual(P.unpack_frame(proxy2.tx_packets[0])['seq'], 4)

    def test_cli_survey_json_output(self):
        proxy = FakeGENIProxy()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = P.main(['survey'], proxy=proxy)
        self.assertEqual(rc, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed['mode'], 'survey')
        self.assertEqual(parsed['decoded']['protocol_name'], 'UART')


if __name__ == '__main__':
    unittest.main()
