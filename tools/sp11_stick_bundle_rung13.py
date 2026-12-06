# SPDX-License-Identifier: MIT
"""The build side of the record of rung 13 (docs/SP11-VIRTUAL-SEP.md section 8; EXPERIMENTAL, host only, hardware NOT RUN): rung 12's guest with ONE changed word, the time box, 300 s to 90 s.
Boot 34 ran rung 12's record (7f57bebf...ce3): the guest went on past the xART call to launchd's daemons and the Surface then restarted by itself about 123 s after the MON CALL line, with no report page
(OBSERVED once; files/result-boot34-film.md of the session). The box of 300 s was not reached. The cause is UNKNOWN (files/boot34-reset-report.md: a platform-side restart that the monitor never sees is the
remaining family, INFERRED). A box of 90 s ends the run inside that window: the monitor's own stop timer runs out, the reporter prints its page, and the film can show the counters, the PC and the stop before
the unit's own restart, if it comes. The box lives in PARAMS word 24 (watchdog_seconds, tools/sp11_stick_bundle_chunks.py PARAMS_WATCHDOG; probes/xnuboot/clock_timer.c xnuboot_watchdog arms CNTPCT + CNTFRQ *
seconds at the guest's first instruction, after the monitor's prepare), carried in the PARAMS chunk of GUEST.DAT, and nowhere else in the guest: the monitor, the reporter, the runner, the profile (the SEP
model's flags, 15), the command line (cpu_boot_timeout_secs=360), the preload, the RAM disk and the 347 other chunks are rung 12's. What is here is the proof of that:

 - `compare` puts the box back from 90 to 300 in the PARAMS chunk (after checking that it is 90), holds that chunk to the SHA-256 of rung 12's own PARAMS chunk (RUNG12_PARAMS_SHA256), and then gives the
   guest, so restored, to rung 12's own comparison (tools/sp11_stick_bundle_rung12.py compare: rung 11's table, the flags word 15, the RAM disk, the ISC); a refusal of that comparison is PANEL_MISMATCH here too.
   The finished table, restored, must also be rung 12's whole table to the SHA-256 (RUNG12_TABLE_SHA256, the 348 rows of GUEST.DAT 8e25966e...), so a second changed word, a changed chunk, a moved
   chunk or another box is a mismatch and not a silent difference.
 - `with_guest` puts the comparison into the `panel` dict that the words of rung 13 read (tools/sp11_stick_bundle_panel_rung13.py, ..._rung13d.py), with the label, which must be M1RUN-ACKPANIC-Z-RUNG13: the
   mark Z- is the profile's (unchanged), the facts' build_label RUNG13 tells this plan from rung 12's.

Evidence: EXPERIMENTAL. RUNG12_* are what the host build of rung 12's record gave: GUEST.DAT 8e25966e... is the file that the approved record names (a file comparison, not a run on the unit)."""
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle as sb  # noqa: E402
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402

Refused = ch.Refused
RUNG12_RECORD = '7f57bebf2989dea5e880241fd4c74e862d090ad474b009e525059b39c6caece3'      # the SHA-256 of the record of rung 12 (v2), the one that boot 34 ran
RUNG12_GUEST = '8e25966e1596b1d841284efd832a75300f46eff93f83d3a7a27fec45a28adb58'       # GUEST.DAT of rung 12's bundle (1,933,128,512 bytes, 348 chunks)
RUNG12_PARAMS_SHA256 = '44e0c34547f01011cf4ea876c308f0b78135c169421a2d40d9656c20d113bb6b'      # its PARAMS chunk (9,232 bytes at 0X88000C000)
RUNG12_TABLE_SHA256 = 'ee742ef889e0707514cc256a4b1efe5b1cdd9a4a1b939cf8884844a3cf4da5cd'       # of its 348 rows, one `kind destination size sha256` line each (r12b._text), LF-ended
RUNG12_LABEL, RUNG13_LABEL = r12b.RUNG12_LABEL, 'M1RUN-ACKPANIC-Z-RUNG13'
RUNG12_BOX_S, BOX_S = 300, ch.RUNG13_BOX_S
BOX_WORD = ch.PARAMS_WATCHDOG           # PARAMS word 24: watchdog_seconds, how long the guest runs before the monitor takes it back
EXPECTED_PARAMS = {BOX_WORD: (RUNG12_BOX_S, BOX_S)}      # word: (rung 12's value, this guest's): the one word of the guest's difference from rung 12's, and no other
PARAMS_AT, RUNG12_CHUNK_COUNT, RUNG12_GUEST_BYTES = r12b.PARAMS_AT, r12b.RUNG11_CHUNK_COUNT, r12b.RUNG11_GUEST_BYTES     # rung 12's table has rung 11's rows but PARAMS; its file is rung 11's size


def put_back_box(chunks):
    """The PARAMS chunk's data with the box put back from this guest's value to rung 12's, after the check that it is this guest's: PANEL_MISMATCH unless word 24 is BOX_S (the box of rung 12, 300 s, or any
    other value is another guest than this record's). The bytes then are rung 12's PARAMS to the SHA-256, which is the proof that this word is the whole difference: a second changed word is a hash mismatch."""
    dest = r12b.RUNG11_PATCHED_ROWS[PARAMS_AT][1]
    params = r12b._data(chunks, dest)
    if params is None or len(params) != r12b.RUNG11_PATCHED_ROWS[PARAMS_AT][2]:
        raise Refused('PANEL_MISMATCH', 'the guest has no PARAMS chunk with data of the size of rung 12\'s')
    word = struct.unpack_from('<Q', params, 8 * BOX_WORD)[0]
    if word != BOX_S:
        raise Refused('PANEL_MISMATCH', f'PARAMS word {BOX_WORD} (the time box, watchdog_seconds) is {word}; the guest of rung 13 has {BOX_S} there (rung 12: {RUNG12_BOX_S})')
    fixed = bytearray(params)
    struct.pack_into('<Q', fixed, 8 * BOX_WORD, RUNG12_BOX_S)
    if hashlib.sha256(fixed).hexdigest() != RUNG12_PARAMS_SHA256:
        raise Refused('PANEL_MISMATCH', f'the PARAMS chunk is not rung 12\'s once word {BOX_WORD} is put back from {BOX_S} to {RUNG12_BOX_S}: it differs in more')
    return bytes(fixed)


def table_sha256(table):
    """The SHA-256 of the finished table's rows in the form that RUNG12_TABLE_SHA256 pins."""
    return hashlib.sha256(''.join(r12b._text((c['kind'], c['dest'], c['size'], bytes(c['sha256']).hex())) for c in table).encode()).hexdigest()


def compare(chunks, table, guest_bytes, nodes, isc):
    """What this guest is against rung 12's own bundle, from the finished chunks and the packed table: PANEL_MISMATCH unless the PARAMS chunk is rung 12's once word 24 is put back from 90 to 300 and the rest is
    rung 12's (every other chunk, by rung 12's own comparison with rung 11's table, and the whole table by its SHA-256). `isc` is dict(bytes, sha256) of the image that the builder read. Returns rung 12's numbers
    (`diff`: this guest against rung 11's, with the box put back) and the box's (`params`)."""
    if guest_bytes != RUNG12_GUEST_BYTES or len(table) != RUNG12_CHUNK_COUNT:
        raise Refused('PANEL_MISMATCH', f'the guest is {guest_bytes} bytes in {len(table)} chunks; rung 12\'s is {RUNG12_GUEST_BYTES} bytes in {RUNG12_CHUNK_COUNT} and rung 13 adds no chunk and no byte')
    fixed = put_back_box(chunks)
    dest = r12b.RUNG11_PATCHED_ROWS[PARAMS_AT][1]
    rows = [c for c in table if c['dest'] == dest and c['kind'] == sb.KIND_PARAMS]
    if len(rows) != 1:
        raise Refused('PANEL_MISMATCH', 'the table has not one PARAMS chunk at 0X88000C000')
    if bytes(rows[0]['sha256']) != hashlib.sha256(r12b._data(chunks, dest)).digest():
        raise Refused('PANEL_MISMATCH', 'the table\'s SHA-256 of the PARAMS chunk is not that of the chunk\'s data')
    if bytes(rows[0]['sha256']).hex() == RUNG12_PARAMS_SHA256:
        raise Refused('PANEL_MISMATCH', 'the PARAMS chunk is rung 12\'s: the guest does not have the box of this record')
    restored_chunks = [dict(c, data=fixed) if c['dest'] == dest else c for c in chunks]
    restored = [dict(c, sha256=bytes.fromhex(RUNG12_PARAMS_SHA256)) if c['dest'] == dest else c for c in table]
    try:
        diff = r12b.compare(restored_chunks, restored, guest_bytes, nodes, isc)
    except Refused as error:
        raise Refused('PANEL_MISMATCH', f'against rung 12\'s guest with the box put back to {RUNG12_BOX_S} s: {error.detail}') from None
    if table_sha256(restored) != RUNG12_TABLE_SHA256:
        raise Refused('PANEL_MISMATCH', 'the table, with the box put back, is not the table of rung 12\'s GUEST.DAT (SHA-256)')
    return dict(diff=diff, params=tuple((w, old, new) for w, (old, new) in sorted(EXPECTED_PARAMS.items())), table_sha256=RUNG12_TABLE_SHA256)


def with_guest(panel, profile, facts, chunks, table, guest, nodes, isc):
    """`panel` (the dict of read_panel) with what the words of rung 13 read: the profile, the comparison with rung 12's guest, the key that selects rung 13's words (`key_tail`, tools/sp11_stick_bundle_panel.py
    kind_key) and what the page prints of this guest. `rung12` holds this guest's numbers in the shape that rung 12's words read (its `diff` is the box-restored guest against rung 11's, which is what rung 12's words
    say of the guest's other 347 chunks). PANEL_MISMATCH unless the label is the one of this record (the facts' build_label is RUNG13) and an ISC was read."""
    if facts['build_label'] != RUNG13_LABEL:
        raise Refused('PANEL_MISMATCH', f'the pin label of rung 13 is {RUNG13_LABEL}, not {facts["build_label"]} (the facts\' own build_label is RUNG13, with the marker and the mark of the profile before it)')
    if not isc:
        raise Refused('PANEL_MISMATCH', 'rung 13\'s guest has the ISC of rung 10: no --isc-image was read')
    diff = compare(chunks, table, len(guest), nodes, isc)
    sha16 = (guest.sha256() if hasattr(guest, 'sha256') else hashlib.sha256(guest).hexdigest())[:16].upper()
    shared = dict(label=RUNG13_LABEL, guest_bytes=len(guest), guest_sha16=sha16)
    return dict(panel, profile=profile, isc=True, key_tail=f'+box{BOX_S}', rung12=dict(shared, diff=diff['diff']), rung13=dict(shared, diff=diff))
