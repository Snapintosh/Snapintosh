# SPDX-License-Identifier: MIT
"""The build side of the record of rung 12 (docs/SP11-VIRTUAL-SEP.md section 6; EXPERIMENTAL, host only, hardware NOT RUN): rung 11's form with the xART service of the virtual SEP.
Boot 33 ran rung 11's record (28d7822a...8f30): the guest panicked 74 s after the call, in AppleSEPUserClient::DispatchUserClientLynxGetCPSN with `REQUIRE fail: !booted`
(OBSERVED once; the coordinator's reading of the film). The host reading (files/boot33-cpsn-report.md of the session: a read of the kernelcache's disassembly and a replay of the method, tools/replay-sep-xars.py)
says that the method waits 15 s for the endpoint `sep-endpoint,xars`, and that a SEP manager that is booted and has no such endpoint panics there (INFERRED as the cause of boot 33's panic). Rung 12 is the SAME
form as rung 11 (the root-carry pair, the gate-on runner, a box of 300 s, cpu_boot_timeout_secs=360, let_panic, 6,144 MiB of RAM, the ISC, the SEP preload) with ONE change to the guest's data: the profile
quiet-rtc-acm-sep-xars (probes/guestprofile_m1.py bind_xars) adds `xars_refusal`, the A16 chain's own field, to the SEP ASC model, whose flags word goes from 7 to 15. The field has no device-tree property, no
PARAMS word of its own and no preload: the whole difference of the two guests is ONE PARAMS word (word 1050, the model's configuration word 4), so the two GUEST.DAT files have the same size, the same 348 chunks in the
same places, and one chunk, PARAMS, with another SHA-256. What is here is the proof of that, and the numbers that the words of rung 12 are made from:

 - `compare` reads the finished chunk table against the table of rung 11's own bundle (RUNG11_OUTSIDE_SHA256 and RUNG11_DISK_ROWS_SHA256: the SHA-256 of its 49 rows before the RAM disk, which `rung11_rows` derives from
   rung 10's pins and the three chunks that rung 11 changed, and of the 299 rows of the RAM disk, one `kind destination size sha256` line each) and refuses (PANEL_MISMATCH) unless the guest is rung 11's in every chunk but PARAMS, which is rung 11's again to the
   SHA-256 once word 1050 is put back from 15 to 7 (the value is checked to be 15 before it is put back, so another flags word, another changed word or an extra changed word is a mismatch and not a silent
   difference). The medium is then read through its chunks and must be a valid GPT whose root partition has the SHA-256 that the profile pins and whose ISC partition is rung 10's image (ISC_SHA256).
 - `with_guest` puts the profile and that comparison into the `panel` dict that the words of rung 12 read (tools/sp11_stick_bundle_panel_rung12.py, ..._rung12d.py), with what the runner's page prints of this guest
   (the 16 capitals of its SHA-256, its size) and its label, which must be M1RUN-ACKPANIC-Z-RUNG12.

Evidence: EXPERIMENTAL. RUNG11_* are what the host build of rung 11's record and bundle gave: GUEST.DAT 82f61935... is the file that the approved record names (a file comparison, not a run on the unit)."""
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'probes'))
import sp11_stick_bundle as sb  # noqa: E402
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_panel_profile as pt  # noqa: E402
import sp11_stick_bundle_rung10 as r10b  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402

Refused = ch.Refused
RUNG11_RECORD = '28d7822a357aa3bfdab033043bcf58c6dde909d090578a94a923c4c7edcb8f30'      # the SHA-256 of the record of rung 11 (v2), the one that boot 33 ran
RUNG11_GUEST = '82f6193525686190d93529c76399996f2f9e649f3d43a0079815f846bc3abcf5'       # GUEST.DAT of rung 11's bundle (1,933,128,512 bytes, 348 chunks)
RUNG11_GUEST_BYTES, RUNG11_CHUNK_COUNT = 1_933_128_512, 348
RUNG11_LABEL, RUNG12_LABEL = r11b.RUNG11_LABEL, 'M1RUN-ACKPANIC-Z-RUNG12'
# Rung 11's three chunks that differ from rung 10's (row index of the 48 before the RAM disk: HANDOFF chunk 0, PARAMS, the device tree), as rung 11's bundle has them: `kind destination size sha256`.
RUNG11_PATCHED_ROWS = {
    r11b.HANDOFF_AT: (3, 0x880000000, 8192, 'b31f022703137ce614634063a27da544ecd4be4f3db142d6bc44f91d5cd1ed33'),
    r11b.PARAMS_AT: (5, 0x88000C000, 9232, '8f71089db4a46d66c989562becb156a53166b1f6f2b7e538eb5f273582a5e565'),
    r11b.DT_AT: (4, 0x880010000, 328176, '528cd169663fffe94cd68dece7429dbaaa30133e24b7d9c0c6152741a2049cd3'),
}
RUNG11_DISK_ROWS_SHA256 = 'afadf9df987135690951f7937526b22f322906744ad3f5bf97ab505009a1e345'     # of the 299 rows of the RAM disk `kind dest size sha256` (LF-ended), dest as rung 11 has it
RUNG11_OUTSIDE_SHA256 = '06a3abd31f7ca6c4237b0bad63219a9c238e79111c730224079a9148200f380e'       # of rung 11's 49 rows before the RAM disk (the 48 chunks and the preload), in the same form
ISC_SHA256, ROOT_SHA256 = r11b.ISC_SHA256, r11b.ROOT_SHA256
SEP_AT, SEP_BYTES, SEP_SHA256, DISK_AT = r11b.SEP_AT, r11b.SEP_BYTES, r11b.SEP_SHA256, r11b.DISK_AT
RUNG11_END = r11b.RUNG11_END            # 0X93E5DC000: the free-memory start of rung 11's guest, and of this one (nothing moves)
PARAMS_AT = r11b.PARAMS_AT              # the row of the PARAMS chunk among the 48 chunks before the preload
FLAGS_WORD = r11b.SEP_MODEL_WORDS[3]    # PARAMS word 1050: the SEP ASC model's configuration word 4, its service flags
RUNG11_FLAGS, XARS_FLAGS = 7, 15        # rom_status 1 | service_bootstrap 2 | pnon 4, and with xars 8 (probes/devicemodel.py sep_asc_models; compat/device/device_core.c lists 15 among the valid values)
EXPECTED_PARAMS = {FLAGS_WORD: (RUNG11_FLAGS, XARS_FLAGS)}      # word: (rung 11's value, this guest's): the one word of the guest's difference, and no other


def rung11_rows():
    """Rung 11's rows before the RAM disk `(kind, destination, size, sha256 hex)`: (the 48 chunks, the preload row). The 48 are rung 10's pinned rows (r11b.CHUNKS10) with the three that rung 11 changed
    (RUNG11_PATCHED_ROWS); the preload is the SEP firmware at SEP_AT. Not a second source of truth: RUNG11_OUTSIDE_SHA256 holds the result to what rung 11's bundle has (checked at import)."""
    before = [RUNG11_PATCHED_ROWS.get(i, row) for i, row in enumerate(r11b.CHUNKS10)]
    preload = [(sb.KIND_OTHER, SEP_AT, SEP_BYTES, SEP_SHA256)]
    return before, preload


def _text(row):
    return f'{row[0]} {row[1]:#x} {row[2]} {row[3]}\n'


def layout(isc_bytes):
    return r10b.layout(isc_bytes)


def _data(chunks, dest):
    return r11b._data(chunks, dest)


def put_back_params(chunks):
    """The PARAMS chunk's data with the one flags word put back from this guest's value to rung 11's, after the check that it is this guest's: PANEL_MISMATCH unless word 1050 is XARS_FLAGS (the other
    valid values, 0, 1, 3, 7, 11, 19, 27 and 59, are other guests than this record's). The bytes then are rung 11's PARAMS to the SHA-256 (compare checks that), which is the proof that this word is the
    whole difference: a second changed word is a hash mismatch."""
    params = _data(chunks, RUNG11_PATCHED_ROWS[PARAMS_AT][1])
    if params is None or len(params) != RUNG11_PATCHED_ROWS[PARAMS_AT][2]:
        raise Refused('PANEL_MISMATCH', 'the guest has no PARAMS chunk with data of the size of rung 11\'s')
    word = struct.unpack_from('<Q', params, 8 * FLAGS_WORD)[0]
    if word != XARS_FLAGS:
        raise Refused('PANEL_MISMATCH', f'PARAMS word {FLAGS_WORD} (the SEP model\'s service flags) is {word:#x}; the guest of rung 12 has {XARS_FLAGS:#x} there (rung 11: {RUNG11_FLAGS:#x})')
    fixed = bytearray(params)
    struct.pack_into('<Q', fixed, 8 * FLAGS_WORD, RUNG11_FLAGS)
    return bytes(fixed)


def compare(chunks, table, guest_bytes, nodes, isc):
    """What this guest is against rung 11's own bundle, from the finished chunks and the packed table: PANEL_MISMATCH unless every chunk but PARAMS is rung 11's (kind, place, size and SHA-256), the PARAMS chunk
    is rung 11's once word 1050 is put back from 15 to 7, the RAM disk is the GPT medium of the root and rung 10's ISC at rung 11's place and the file is rung 11's size. `isc` is dict(bytes, sha256) of the
    image that the builder read. Returns the numbers the text says."""
    before_rows, preload_rows = rung11_rows()
    desc = layout(isc['bytes'])
    medium_bytes, root_at, (isc_at, isc_bytes) = desc['bytes'], desc['root'][0], desc['isc']
    if (isc['bytes'], medium_bytes) != (r10b.ISC_BYTES, r10b.MEDIUM_BYTES) or isc['sha256'] != ISC_SHA256:
        raise Refused('PANEL_MISMATCH', f'the ISC of rung 12 is the image of rung 10\'s record ({r10b.ISC_BYTES} bytes, SHA-256 {ISC_SHA256[:8]}...); this one is {isc["bytes"]} bytes, SHA-256 {isc["sha256"][:8]}...')
    if guest_bytes != RUNG11_GUEST_BYTES or len(table) != RUNG11_CHUNK_COUNT:
        raise Refused('PANEL_MISMATCH', f'the guest is {guest_bytes} bytes in {len(table)} chunks; rung 11\'s is {RUNG11_GUEST_BYTES} bytes in {RUNG11_CHUNK_COUNT} and rung 12 adds no chunk and no byte')
    before = [c for c in table if c['dest'] < SEP_AT]
    preload = [c for c in table if SEP_AT <= c['dest'] < DISK_AT]
    disk = [c for c in table if c['dest'] >= DISK_AT]
    if len(before) != len(before_rows) or len(preload) != 1 or len(before) + len(preload) + len(disk) != len(table):
        raise Refused('PANEL_MISMATCH', f'the guest has {len(before)} chunks before the preload and {len(preload)} for it, in the places of rung 11\'s {len(before_rows)} and one')
    fixed = put_back_params(chunks)
    for i, (c, (kind, dest, size, digest)) in enumerate(zip(before + preload, before_rows + preload_rows)):
        if (c['kind'], c['dest']) != (kind, dest):
            raise Refused('PANEL_MISMATCH', f'chunk {i} (kind {c["kind"]}, {c["dest"]:#x}) is not where rung 11\'s is (kind {kind}, {dest:#x})')
        if i == PARAMS_AT:
            if len(fixed) != size or hashlib.sha256(fixed).hexdigest() != digest:
                raise Refused('PANEL_MISMATCH', f'the PARAMS chunk is not rung 11\'s once word {FLAGS_WORD} is put back from {XARS_FLAGS} to {RUNG11_FLAGS}: it differs in more')
            if bytes(c['sha256']).hex() == digest:
                raise Refused('PANEL_MISMATCH', 'the PARAMS chunk is rung 11\'s: the guest does not have the xART service')
            if bytes(c['sha256']) != hashlib.sha256(_data(chunks, dest)).digest():
                raise Refused('PANEL_MISMATCH', 'the table\'s SHA-256 of the PARAMS chunk is not that of the chunk\'s data')
        elif (c['size'], bytes(c['sha256']).hex(), bool(c['flags'] & sb.CHUNK_ZERO)) != (size, digest, set(digest) == {'0'}):
            raise Refused('PANEL_MISMATCH', f'chunk {i} (kind {kind}, {dest:#x}) is not rung 11\'s')
        elif i in RUNG11_PATCHED_ROWS:       # HANDOFF chunk 0 and the device tree are rung 11's own bytes: their data is hashed again here, not only their rows
            data = _data(chunks, dest)
            if data is None or len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise Refused('PANEL_MISMATCH', f'the data of chunk {i} (kind {kind}, {dest:#x}) is not rung 11\'s')
    if preload[0]['flags'] & sb.CHUNK_ZERO:
        raise Refused('PANEL_MISMATCH', 'the preload chunk is a ZERO chunk: rung 11\'s holds the SEP firmware')
    if len(disk) != r11b.RUNG10_DISK_ROWS or hashlib.sha256(''.join(r11b._row_text(c) for c in disk).encode()).hexdigest() != RUNG11_DISK_ROWS_SHA256:
        raise Refused('PANEL_MISMATCH', f'the RAM disk is {len(disk)} chunks that are not rung 11\'s {r11b.RUNG10_DISK_ROWS} (by digest)')
    if any(c['kind'] != sb.KIND_OTHER for c in disk) or sum(1 for c in disk if c['flags'] & sb.CHUNK_ZERO) != r11b.RUNG10_DISK_ZERO:
        raise Refused('PANEL_MISMATCH', f'a chunk of the RAM disk is not of kind OTHER, or it has not the {r11b.RUNG10_DISK_ZERO} ZERO chunks of rung 11')
    medium = r10b.Medium(chunks, disk, DISK_AT, medium_bytes)
    import bootmedia
    try:
        if bootmedia.inspect(medium.read, medium_bytes) != desc:
            raise ValueError('the partitions are not the layout')
    except ValueError as error:
        raise Refused('PANEL_MISMATCH', f'the RAM disk is not the GPT medium of the root and the ISC: {error}') from None
    if medium.digest(root_at, r10b.ROOT_BYTES) != ROOT_SHA256:
        raise Refused('PANEL_MISMATCH', 'the root partition of the RAM disk is not the image that the profile pins')
    if medium.digest(isc_at, isc_bytes) != isc['sha256']:
        raise Refused('PANEL_MISMATCH', 'the ISC partition of the RAM disk is not the image that the builder read')
    dt = next(c for c in before if c['kind'] == sb.KIND_DEVICE_TREE)
    data = lambda rows: sum(c['size'] for c in rows if not c['flags'] & sb.CHUNK_ZERO)       # noqa: E731
    return dict(count=len(table), before=len(before), put_back=1, nodes=(pt.BASE_NODES, nodes), guest_bytes=(RUNG11_GUEST_BYTES, guest_bytes), dt_bytes=(RUNG11_PATCHED_ROWS[r11b.DT_AT][2], dt['size']),
                avail=(RUNG11_END, RUNG11_END), preload=dict(dest=SEP_AT, bytes=SEP_BYTES, sha256=SEP_SHA256),
                params=tuple((w, old, new) for w, (old, new) in sorted(EXPECTED_PARAMS.items())),
                medium=dict(bytes=medium_bytes, dest=DISK_AT, end=DISK_AT + medium_bytes, chunks=len(disk), zero=r11b.RUNG10_DISK_ZERO, data_bytes=data(disk), zero_bytes=medium_bytes - data(disk)),
                isc=dict(at=isc_at, bytes=isc_bytes, sha256=isc['sha256']), table_room=sb.CHUNKS_MAX - len(table))


def _outside_sha256():
    """The SHA-256 of rung 11's rows before the RAM disk as `rung11_rows` derives them, in the form RUNG11_OUTSIDE_SHA256 pins."""
    before, preload = rung11_rows()
    return hashlib.sha256((''.join(_text(r) for r in before + preload)).encode()).hexdigest()


assert _outside_sha256() == RUNG11_OUTSIDE_SHA256, 'the rows of rung 10 and the three of rung 11 are not the table that rung 11\'s bundle has'


def with_guest(panel, profile, facts, chunks, table, guest, nodes, isc):
    """`panel` (the dict of read_panel) with what the words of rung 12 read: the profile, the comparison with rung 11's guest and what the page prints of this guest (the 16 capitals of its SHA-256, its size
    and the label). PANEL_MISMATCH unless the label is the one of this record (the facts' build_label is RUNG12) and an ISC was read."""
    if facts['build_label'] != RUNG12_LABEL:
        raise Refused('PANEL_MISMATCH', f'the pin label of rung 12 is {RUNG12_LABEL}, not {facts["build_label"]} (the facts\' own build_label is RUNG12, with the marker and the mark of the profile before it)')
    if not isc:
        raise Refused('PANEL_MISMATCH', 'rung 12\'s guest has the ISC of rung 10: no --isc-image was read')
    return dict(panel, profile=profile, isc=True, rung12=dict(diff=compare(chunks, table, len(guest), nodes, isc), label=RUNG12_LABEL, guest_bytes=len(guest),
                                                               guest_sha16=(guest.sha256() if hasattr(guest, 'sha256') else hashlib.sha256(guest).hexdigest())[:16].upper()))
