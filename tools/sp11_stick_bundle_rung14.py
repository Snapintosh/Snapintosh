# SPDX-License-Identifier: MIT
"""The build side of the record of rung 14 (docs/SP11-VIRTUAL-SEP.md section 9; EXPERIMENTAL, host only, hardware NOT RUN): rung 13's guest with ONE changed word, the time box, 90 s to 110 s.
Boot 35 ran rung 13's record (29437efe...2b1d): the monitor ended the run itself at its box of 90 s (MON STOP WATCHDOG, PANIC=0, TICKS 1,740,488,402 = 90.65 s) and the page stayed on the panel to the end of
the film with no restart of the Surface (OBSERVED once; files/result-boot35.md of the session, whose page digits are OCR with '?' marks). Boot 34 (rung 12's record, a box of 300 s) had restarted by itself about
123 s after the first kernel text. Boots 32 and 33 stood a page for 350 s of the q1n1 UPTIME, so a bound on that clock alone is excluded. What is UNKNOWN is whether the restart needs the guest to run longer than
90.65 s or is something else. A box of 110 s ends the run about 13 s before boot 34's restart point and shows the guest closer to the event, and tells whether it survives to 110 s. The box is PARAMS word 24
(watchdog_seconds, tools/sp11_stick_bundle_chunks.py PARAMS_WATCHDOG), carried in the PARAMS chunk of GUEST.DAT and nowhere else in the guest: the monitor, the reporter, the runner, the profile, the command line
(cpu_boot_timeout_secs=360), the preload, the RAM disk and the 347 other chunks are rung 13's, which are rung 12's. What is here is the proof of that:

 - `compare` puts the box back from 110 to 90 in the PARAMS chunk (after checking that it is 110), holds that chunk to the SHA-256 of rung 13's own PARAMS chunk (RUNG13_PARAMS_SHA256), holds the whole restored
   table to the SHA-256 of rung 13's 348 rows (RUNG13_TABLE_SHA256, GUEST.DAT 502cd778...), and then gives the guest, so restored, to rung 13's own comparison (tools/sp11_stick_bundle_rung13.py compare, which
   puts the box back to 300 and compares with rung 12's finished table, and so with rung 11's); a refusal of that comparison is PANEL_MISMATCH here too. A second changed word, a changed chunk, a moved chunk or
   another box is a mismatch and not a silent difference.
 - `with_guest` puts the comparison into the `panel` dict that the words of rung 14 read (tools/sp11_stick_bundle_panel_rung14.py, ..._rung14d.py), with the label, which must be M1RUN-ACKPANIC-Z-RUNG14: the mark
   Z- is the profile's (unchanged), the facts' build_label RUNG14 tells this plan from rung 13's and rung 12's.

Evidence: EXPERIMENTAL. RUNG13_* are what the host build of rung 13's record gave (a file comparison, not a run on the unit): GUEST.DAT 502cd778... is the file that the committed record names."""
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle as sb  # noqa: E402
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402

Refused = ch.Refused
RUNG13_RECORD = '29437efe3f9719d679e463a70330b2017f69b60fa34dad4c634eb81020052b1d'      # the SHA-256 of the record of rung 13 (v2), the one that boot 35 ran
RUNG13_GUEST = '502cd7782bd9668fd1c9793945628e599d5bde7a46d617ec0badad4bac95b129'       # GUEST.DAT of rung 13's bundle (1,933,128,512 bytes, 348 chunks)
RUNG13_PARAMS_SHA256 = '6be0a2c17b176e9ae6dd2cb5017ab6391ffc00e518a2ddc0538ba4dbbc841e60'      # its PARAMS chunk (9,232 bytes at 0X88000C000): rung 12's with word 24 = 90
RUNG13_TABLE_SHA256 = '4b080f79a13fd98dc39f94934db9d9b80971dc81700a331061afecfbfc042150'       # of its 348 rows, one `kind destination size sha256` line each (r12b._text), LF-ended
RUNG13_LABEL, RUNG14_LABEL = r13b.RUNG13_LABEL, 'M1RUN-ACKPANIC-Z-RUNG14'
RUNG13_BOX_S, BOX_S = r13b.BOX_S, ch.RUNG14_BOX_S
BOX_WORD = ch.PARAMS_WATCHDOG           # PARAMS word 24: watchdog_seconds, how long the guest runs before the monitor takes it back
EXPECTED_PARAMS = {BOX_WORD: (RUNG13_BOX_S, BOX_S)}      # word: (rung 13's value, this guest's): the one word of the guest's difference from rung 13's, and no other
PARAMS_AT, RUNG13_CHUNK_COUNT, RUNG13_GUEST_BYTES = r13b.PARAMS_AT, r13b.RUNG12_CHUNK_COUNT, r13b.RUNG12_GUEST_BYTES     # rung 13 has rung 12's rows but PARAMS and rung 12's file size


def put_back_box(chunks):
    """The PARAMS chunk's data with the box put back from this guest's value to rung 13's, after the check that it is this guest's: PANEL_MISMATCH unless word 24 is BOX_S (rung 13's 90 s, rung 12's 300 s
    or any other value is another guest than this record's). The bytes then are rung 13's PARAMS to the SHA-256, which is the proof that this word is the whole difference: a second changed word is a hash mismatch."""
    dest = r12b.RUNG11_PATCHED_ROWS[PARAMS_AT][1]
    params = r12b._data(chunks, dest)
    if params is None or len(params) != r12b.RUNG11_PATCHED_ROWS[PARAMS_AT][2]:
        raise Refused('PANEL_MISMATCH', 'the guest has no PARAMS chunk with data of the size of rung 13\'s')
    word = struct.unpack_from('<Q', params, 8 * BOX_WORD)[0]
    if word != BOX_S:
        raise Refused('PANEL_MISMATCH', f'PARAMS word {BOX_WORD} (the time box, watchdog_seconds) is {word}; the guest of rung 14 has {BOX_S} there (rung 13: {RUNG13_BOX_S})')
    fixed = bytearray(params)
    struct.pack_into('<Q', fixed, 8 * BOX_WORD, RUNG13_BOX_S)
    if hashlib.sha256(fixed).hexdigest() != RUNG13_PARAMS_SHA256:
        raise Refused('PANEL_MISMATCH', f'the PARAMS chunk is not rung 13\'s once word {BOX_WORD} is put back from {BOX_S} to {RUNG13_BOX_S}: it differs in more')
    return bytes(fixed)


def compare(chunks, table, guest_bytes, nodes, isc):
    """What this guest is against rung 13's own bundle, from the finished chunks and the packed table: PANEL_MISMATCH unless the PARAMS chunk is rung 13's once word 24 is put back from 110 to 90, the restored
    table is rung 13's to the SHA-256 and the rest is rung 13's, which rung 13's own comparison checks against rung 12's (and that against rung 11's). `isc` is dict(bytes, sha256) of the image that the builder read.
    Returns rung 13's numbers (`inner`: the box-restored guest against rung 12's, as r13b.compare gives them) and this box's (`params`)."""
    if guest_bytes != RUNG13_GUEST_BYTES or len(table) != RUNG13_CHUNK_COUNT:
        raise Refused('PANEL_MISMATCH', f'the guest is {guest_bytes} bytes in {len(table)} chunks; rung 13\'s is {RUNG13_GUEST_BYTES} bytes in {RUNG13_CHUNK_COUNT} and rung 14 adds no chunk and no byte')
    fixed = put_back_box(chunks)
    dest = r12b.RUNG11_PATCHED_ROWS[PARAMS_AT][1]
    rows = [c for c in table if c['dest'] == dest and c['kind'] == sb.KIND_PARAMS]
    if len(rows) != 1:
        raise Refused('PANEL_MISMATCH', 'the table has not one PARAMS chunk at 0X88000C000')
    if bytes(rows[0]['sha256']) != hashlib.sha256(r12b._data(chunks, dest)).digest():
        raise Refused('PANEL_MISMATCH', 'the table\'s SHA-256 of the PARAMS chunk is not that of the chunk\'s data')
    if bytes(rows[0]['sha256']).hex() == RUNG13_PARAMS_SHA256:
        raise Refused('PANEL_MISMATCH', 'the PARAMS chunk is rung 13\'s: the guest does not have the box of this record')
    restored_chunks = [dict(c, data=fixed) if c['dest'] == dest else c for c in chunks]
    restored = [dict(c, sha256=bytes.fromhex(RUNG13_PARAMS_SHA256)) if c['dest'] == dest else c for c in table]
    if r13b.table_sha256(restored) != RUNG13_TABLE_SHA256:
        raise Refused('PANEL_MISMATCH', 'the table, with the box put back, is not the table of rung 13\'s GUEST.DAT (SHA-256)')
    try:
        inner = r13b.compare(restored_chunks, restored, guest_bytes, nodes, isc)
    except Refused as error:
        raise Refused('PANEL_MISMATCH', f'against rung 13\'s guest with the box put back to {RUNG13_BOX_S} s: {error.detail}') from None
    return dict(inner=inner, diff=inner['diff'], params=tuple((w, old, new) for w, (old, new) in sorted(EXPECTED_PARAMS.items())), table_sha256=RUNG13_TABLE_SHA256)


def with_guest(panel, profile, facts, chunks, table, guest, nodes, isc):
    """`panel` (the dict of read_panel) with what the words of rung 14 read: the profile, the comparison with rung 13's guest, the key that selects rung 14's words (`key_tail`, tools/sp11_stick_bundle_panel.py
    kind_key) and what the page prints of this guest. `rung12` and `rung13` hold this guest's numbers in the shapes that rung 12's and rung 13's words read (`diff` of both is the box-restored guest against
    rung 11's, which is what their words say of the guest's other 347 chunks). PANEL_MISMATCH unless the label is the one of this record (the facts' build_label is RUNG14) and an ISC was read."""
    if facts['build_label'] != RUNG14_LABEL:
        raise Refused('PANEL_MISMATCH', f'the pin label of rung 14 is {RUNG14_LABEL}, not {facts["build_label"]} (the facts\' own build_label is RUNG14, with the marker and the mark of the profile before it)')
    if not isc:
        raise Refused('PANEL_MISMATCH', 'rung 14\'s guest has the ISC of rung 10: no --isc-image was read')
    diff = compare(chunks, table, len(guest), nodes, isc)
    sha16 = (guest.sha256() if hasattr(guest, 'sha256') else hashlib.sha256(guest).hexdigest())[:16].upper()
    shared = dict(label=RUNG14_LABEL, guest_bytes=len(guest), guest_sha16=sha16)
    return dict(panel, profile=profile, isc=True, key_tail=f'+box{BOX_S}', rung12=dict(shared, diff=diff['diff']), rung13=dict(shared, diff=diff['inner']),
                rung14=dict(shared, diff=diff))
