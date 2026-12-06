# SPDX-License-Identifier: MIT
"""The build side of the record of rung 17 (docs/SP11-EVIDENCE-RING.md section 6; EXPERIMENTAL, host only, hardware NOT RUN): rung 12's guest, byte for byte, under the evidence-ring MONITOR PAIR.
Boot 34 ran rung 12's record (7f57bebf...aece3, box 300 s) and the Surface restarted itself about 123 s after the first kernel text with no page; boots 35 and 36 (boxes 90 s and 110 s) were ended by the
monitor and the unit stayed up. The monitor of this record is built with -DSNAP_EVIDENCE_RING=1 (compat/evidence-ring.h, probes/xnuboot/evidence.c): while the guest runs it writes a 64 KiB ring into the tail of its
work area (work_base + work_size - 0x10000) every 250 ms, so that a later Shell boot may find the guest's last moments in DRAM if DRAM survived (UNKNOWN). The guest does not change: nothing but the
monitor's digest (SNAPMON-M1-ACK.BIN eb62927e...; its SNAPREP-M1-ACK.BIN 562b9b6e... is the root-carry reporter byte for byte) and the facts' label differ from rung 12's record. What is here is the proof:

 - `compare` holds the finished table to the SHA-256 of rung 12's 348 rows (RUNG12_TABLE_SHA256, GUEST.DAT 8e25966e...) and the PARAMS chunk to rung 12's own (box 300 s), then gives the guest to rung 12's own
   comparison (tools/sp11_stick_bundle_rung12.py compare, against rung 11's): any other difference, one word, one chunk, one byte of the table, is PANEL_MISMATCH. GUEST.DAT carries neither the monitor nor its digest.
 - `with_guest` also holds the PAIR to the form: the panel's monitor digest must be the ring pair's (RING_MONITOR_SHA256) and the pinned label M1RUN-ACKPANIC-Z-RUNG17; rung 12's pair with this label, and the ring
   pair with rung 12's, 13's or 14's label or box, are refused (m1.check_pair_form refuses them earlier, before the guest is built; this is the second line).

Evidence: EXPERIMENTAL. RUNG12_* are what the host build of rung 12's record gave (a file comparison, not a run on the unit)."""
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle as sb  # noqa: E402
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_m1 as m1  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402

Refused = ch.Refused
RUNG12_RECORD, RUNG12_GUEST, RUNG12_LABEL = r13b.RUNG12_RECORD, r13b.RUNG12_GUEST, r13b.RUNG12_LABEL
RUNG12_PARAMS_SHA256, RUNG12_TABLE_SHA256 = r13b.RUNG12_PARAMS_SHA256, r13b.RUNG12_TABLE_SHA256
RUNG12_CHUNK_COUNT, RUNG12_GUEST_BYTES, PARAMS_AT = r13b.RUNG12_CHUNK_COUNT, r13b.RUNG12_GUEST_BYTES, r13b.PARAMS_AT
RUNG17_LABEL, BOX_S = m1.RING_LABEL, ch.RUNG17_BOX_S
RING_MONITOR_SHA256, RING_REPORTER_SHA256 = m1.RING_MONITOR_SHA256, m1.RING_REPORTER_SHA256
RING_XNUBOOT_SHA256 = '004017f65aeb4ad57affe62310f4b65652412721a5e83620d761b99be03f7f2c'      # the monitor inside SNAPMON-M1-ACK.BIN: 319,119 bytes (the default monitor's is 053a239f..., 317,391)
RING_XNUBOOT_BYTES = 319119
RING_ELF_SHA256 = '09a2ff478db4f5e515326a51410cfaefa28242517481a051f271c29e5f22da83'      # the ELF of that build (the census reads it: tools/sp11_monitor_census.py placed --binary monitor)
EXPECTED_PARAMS = {}        # the PARAMS words that differ from rung 12's: none; the box stays 300 s
# The ring's geometry as compat/evidence-ring.h has it (a test holds these to the header): the last RING_BYTES of the work area, ENTRIES slots of 128 bytes after a 4 KiB header page, one sample per INTERVAL_MS.
RING_BYTES, RING_ENTRIES, RING_INTERVAL_MS = 0x10000, 480, 250


def ring_of(chunks):
    """The ring's physical address and the work area that it ends, from the finished PARAMS chunk (word 31, mem_high, is the work base) and the builder's work size: work_base + work_size - RING_BYTES.
    PANEL_MISMATCH when the PARAMS chunk has no such word."""
    params = [c.get('data') for c in chunks if c['kind'] == sb.KIND_PARAMS]
    if len(params) != 1 or params[0] is None or len(params[0]) < 8 * (ch.PARAMS_MEM_HIGH + 1):
        raise Refused('PANEL_MISMATCH', 'the guest has no PARAMS chunk with a work base')
    work_base = int.from_bytes(params[0][8 * ch.PARAMS_MEM_HIGH:8 * ch.PARAMS_MEM_HIGH + 8], 'little')
    return dict(work_base=work_base, work_size=sb.WORK_BYTES, address=work_base + sb.WORK_BYTES - RING_BYTES, bytes=RING_BYTES, entries=RING_ENTRIES, interval_ms=RING_INTERVAL_MS)


def check_pair(run):
    """PANEL_MISMATCH unless the panel's `run` names the ring pair (monitor and reporter) and rung 12's box: the pair of this record and no other."""
    if run is None or m1.RING_PAIRS.get(run.get('monitor')) != run.get('reporter') or run.get('box_s') != BOX_S:
        raise Refused('PANEL_MISMATCH', f'the pair of rung 17 is SNAPMON-M1-ACK.BIN {RING_MONITOR_SHA256[:8]}... with SNAPREP-M1-ACK.BIN {RING_REPORTER_SHA256[:8]}... and the box {BOX_S} s; '
                                        f'got {(run or {}).get("monitor", "none")[:8]}..., {(run or {}).get("reporter", "none")[:8]}... and {(run or {}).get("box_s")}')


def compare(chunks, table, guest_bytes, nodes, isc):
    """What this guest is against rung 12's own bundle, from the finished chunks and the packed table: PANEL_MISMATCH unless it IS rung 12's guest: the size, the 348 rows, the PARAMS chunk (the box 300 s
    included) and the whole table to the SHA-256 that rung 12's GUEST.DAT has, and every chunk to rung 12's own comparison with rung 11's. `isc` is dict(bytes, sha256) of the image that the builder read.
    Returns rung 12's numbers (`diff`, against rung 11's) and the pins."""
    if guest_bytes != RUNG12_GUEST_BYTES or len(table) != RUNG12_CHUNK_COUNT:
        raise Refused('PANEL_MISMATCH', f'the guest is {guest_bytes} bytes in {len(table)} chunks; rung 12\'s is {RUNG12_GUEST_BYTES} bytes in {RUNG12_CHUNK_COUNT} and rung 17 adds no chunk and no byte')
    dest = r12b.RUNG11_PATCHED_ROWS[PARAMS_AT][1]
    rows = [c for c in table if c['dest'] == dest and c['kind'] == sb.KIND_PARAMS]
    if len(rows) != 1:
        raise Refused('PANEL_MISMATCH', 'the table has not one PARAMS chunk at 0X88000C000')
    params = r12b._data(chunks, dest)
    if params is None or bytes(rows[0]['sha256']) != hashlib.sha256(params).digest():
        raise Refused('PANEL_MISMATCH', 'the table\'s SHA-256 of the PARAMS chunk is not that of the chunk\'s data')
    if bytes(rows[0]['sha256']).hex() != RUNG12_PARAMS_SHA256:
        raise Refused('PANEL_MISMATCH', 'the PARAMS chunk is not rung 12\'s: rung 17 changes no word of the guest (the box stays 300 s)')
    if r13b.table_sha256(table) != RUNG12_TABLE_SHA256:
        raise Refused('PANEL_MISMATCH', 'the table is not the table of rung 12\'s GUEST.DAT (SHA-256)')
    try:
        diff = r12b.compare(chunks, table, guest_bytes, nodes, isc)
    except Refused as error:
        raise Refused('PANEL_MISMATCH', f'against rung 12\'s guest: {error.detail}') from None
    return dict(diff=diff, params=(), table_sha256=RUNG12_TABLE_SHA256)


def guest_sha256(guest):
    """The SHA-256 of GUEST.DAT as hex: `guest` is the bytes or the root form's stream with a sha256() method."""
    return guest.sha256() if hasattr(guest, 'sha256') else hashlib.sha256(guest).hexdigest()


def check_file(sha):
    """PANEL_MISMATCH unless the finished GUEST.DAT has rung 12's SHA-256: the guest carries neither the monitor nor its digest, so the file must be rung 12's byte for byte."""
    if sha != RUNG12_GUEST:
        raise Refused('PANEL_MISMATCH', f'GUEST.DAT has the SHA-256 {sha[:16]}...; rung 12\'s is {RUNG12_GUEST[:16]}... and rung 17 changes no byte of it')


def with_guest(panel, profile, facts, chunks, table, guest, nodes, isc):
    """`panel` (the dict of read_panel) with what the words of rung 17 read: the profile, the comparison with rung 12's guest, the key that selects rung 17's words (`key_tail`, tools/sp11_stick_bundle_panel.py
    kind_key) and what the page prints of this guest. `rung12` holds this guest's numbers in the shape that rung 12's words read. PANEL_MISMATCH unless the label is the one of this record (the facts' build_label
    is RUNG17), the pair is the ring pair with rung 12's box, and an ISC was read."""
    if facts['build_label'] != RUNG17_LABEL:
        raise Refused('PANEL_MISMATCH', f'the pin label of rung 17 is {RUNG17_LABEL}, not {facts["build_label"]} (the facts\' own build_label is RUNG17, with the marker and the mark of the profile before it)')
    check_pair((panel or {}).get('run'))
    if not isc:
        raise Refused('PANEL_MISMATCH', 'rung 17\'s guest has the ISC of rung 10: no --isc-image was read')
    diff = compare(chunks, table, len(guest), nodes, isc)
    sha = guest_sha256(guest)
    check_file(sha)
    sha16 = sha[:16].upper()
    shared = dict(label=RUNG17_LABEL, guest_bytes=len(guest), guest_sha16=sha16)
    return dict(panel, profile=profile, isc=True, key_tail='+ring', ring=ring_of(chunks), rung12=dict(shared, diff=diff['diff']), rung17=dict(shared, diff=diff))
