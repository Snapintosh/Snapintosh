# SPDX-License-Identifier: MIT
"""The build side of the record of rung 18 (docs/SP11-HELLO-KEXT.md; EXPERIMENTAL, host only, hardware NOT RUN): rung 14's guest (rung 12's with the box 110 s) with a kmutil-linked AuxKC, the SnapHello kext, in
the loader's `aux collection` reservation. Whether the guest kernel loads the kext and starts it is UNKNOWN (the study files/hello-kext-study.md; the film is the evidence). What this file holds is the proof of
WHAT the AuxKC changes in GUEST.DAT, and nothing else: the loader (probes/xnuboot.py, a profile with aux_collection_linked) puts the collection in a 16 MiB reservation after the monitor's data, which pushes the
payload area (the SEP preload, the RAM disk) up by that reservation, and names it in three words of the boot handoff. On the host (a stand-in collection of 0x2c000 bytes, files/hello-kit-report.md) the finished
table differs from rung 14's in exactly: (a) the AuxKC's own chunks (KIND_OTHER, from the reservation's first byte); (b) every chunk of the payload area, moved up by the reservation, bytes unchanged; (c) four
chunks changed in a few words each: the HANDOFF chunk (avail_start twice, the three AuxKC words), PARAMS (avail_start, the SEP preload's base, the AuxKC's VA and PA range), the device tree (the base of the
SEP preload and of the RAM disk) and the page-table chunk (the stage-2 leaf descriptors that map the AuxKC's pages). The monitor, the reporter, the runner, the profile, the command line and the box are rung 14's.

 - `undo_auxkc` takes all of that back out of the finished chunks, with every word it touches checked against the others (the handoff and PARAMS agree on the AuxKC's range and on avail_start; the table's AuxKC
   chunks cover exactly the range; the stage-2 leaves that map the range are exactly the pages of the range): PANEL_MISMATCH for any word, chunk or leaf that is not accounted for.
 - `compare` holds the restored table to the SHA-256 of rung 14's own 348 rows (RUNG14_TABLE_SHA256) and the restored file size to rung 14's, then gives the restored guest to rung 14's own comparison
   (tools/sp11_stick_bundle_rung14.py compare, which puts the box back to 90 and goes on to rung 13's, rung 12's and rung 11's): a refusal there is PANEL_MISMATCH here too.
 - `with_guest` puts the comparison into the `panel` dict that the words of rung 18 read (tools/sp11_stick_bundle_panel_rung18.py, ..._rung18d.py), with the label, which must be M1RUN-ACKPANIC-Z-RUNG18.

Evidence: EXPERIMENTAL. RUNG14_* are what a host build of rung 14's record gave in this tree (a file comparison, not a run on the unit); the offsets are those of this profile on the J700 26A428 kernelcache and
change with the loader, which the pins then refuse. VERIFIED by a host build: the stand-in collection's effects are exactly the list above."""
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle as sb  # noqa: E402
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402
import sp11_stick_bundle_rung14 as r14b  # noqa: E402

Refused = ch.Refused
RUNG14_LABEL, RUNG18_LABEL = r14b.RUNG14_LABEL, 'M1RUN-ACKPANIC-Z-RUNG18'
RUNG14_TABLE_SHA256 = '8522b4eb42e3c2a37dfe8831f8e7b0207d83bf810e66e64c9415dfdcbfd6e155'       # of rung 14's 348 rows, one `kind destination size sha256` line each (r12b._text), LF-ended
RUNG14_CHUNK_COUNT, RUNG14_GUEST_BYTES = 348, 1933128512        # rung 14's table and file (the box 110 s in PARAMS; rung 12's and 13's have the same count and size)
AUX_SPAN = 0x1000000            # the loader's reservation (probes/xnuboot.py AUXKC_SPAN) and the distance by which the payload area moves
LEAF_BYTES = 0x4000             # the stage-2 granule of the monitor's tables: one leaf descriptor per 16 KiB of the AuxKC
# Where the AuxKC leaves its marks, as offsets into the finished chunks of this profile on this kernelcache (VERIFIED by the host build of the stand-in, the pin of the restored table being the check).
HANDOFF_WORDS = dict(avail_start=0x18, boot_args_top=0x1020, aux_va_base=0x2d8, aux_va_header=0x2e0, aux_va_end=0x2e8)       # boot_args at +0x1000 of the 8 KiB HANDOFF chunk: top_of_kernel_data at +0x20
PARAMS_WORDS = dict(avail_start=0x170, sep_base=0x2310, aux_va_base=0x2320, aux_va_end=0x2328, aux_pa_start=0x2330, aux_pa_end=0x2338)
DEVICE_TREE_BASES = dict(ramdisk_base=0x11ab0, sep_base=0x136f4)        # 8-byte little-endian addresses: boot-ramdmg-extents' base and SEPFW's base
SHIFTED = {'HANDOFF': ('avail_start', 'boot_args_top'), 'PARAMS': ('avail_start', 'sep_base')}
DESCRIPTOR_VALID, OUTPUT_MASK = 3, 0x0000FFFFFFFFC000
TABLES_AT, AUX_LEAF_AT = 0x88d800000, 0x186b0        # the page-table chunk that holds the kernel's leaf descriptors for the AuxKC's virtual pages, and the offset of the first of them (the AuxKC's VA base is the kernel's vmax)
AUX_VA_BASE = 0xfffffe000e358000     # the loader puts the AuxKC directly above the primary kernel collection (probes/xnuboot.py: base = image.vmax); VERIFIED for the 26A428 kernelcache by the host build


def _mismatch(detail):
    raise Refused('PANEL_MISMATCH', detail)


def _only(chunks, kind, what):
    found = [c for c in chunks if c['kind'] == kind and c.get('data') is not None]
    if kind == sb.KIND_HANDOFF:        # the loader's boot data span has more than one chunk with data; the words are in the first, the 8 KiB one at the placement's base
        found = found[:1]
    if len(found) != 1:
        _mismatch(f'the guest has {len(found)} {what} chunks with data, and rung 18 has one')
    return found[0]


def _q(data, at):
    return struct.unpack_from('<Q', data, at)[0]


def _size(chunk):
    """The bytes a chunk covers at its destination: its data, or the size of a ZERO chunk or of a window of a Source (a RAM-disk chunk)."""
    return len(chunk['data']) if chunk.get('data') is not None else chunk['size']


def aux_range(chunks):
    """(pa_start, pa_end, va_base, va_end) of the AuxKC from the finished PARAMS chunk, after the checks that make them a range: PANEL_MISMATCH for an empty one, one that is not a whole number of leaf pages, one above
    the reservation's size or one whose virtual range is smaller than the physical."""
    params = bytes(_only(chunks, sb.KIND_PARAMS, 'PARAMS')['data'])
    pa_start, pa_end, va_base, va_end = (_q(params, PARAMS_WORDS[k]) for k in ('aux_pa_start', 'aux_pa_end', 'aux_va_base', 'aux_va_end'))
    top = pa_end - pa_start
    if not 0 < top <= AUX_SPAN or pa_start % LEAF_BYTES or top % LEAF_BYTES:
        _mismatch(f'the AuxKC range in PARAMS (PA {pa_start:#x} to {pa_end:#x}) is empty, above the reservation or not a whole number of {LEAF_BYTES:#x}-byte pages')
    if va_base != AUX_VA_BASE or va_end - va_base < top:
        _mismatch(f'the AuxKC virtual range {va_base:#x} to {va_end:#x} is smaller than its physical range')
    return pa_start, pa_end, va_base, va_end


def _shift_back(data, offsets, what):
    for at in offsets:
        if _q(data, at) < AUX_SPAN:
            _mismatch(f'{what}: the word at {at:#x} is below the reservation, so it was not moved up by it')
        struct.pack_into('<Q', data, at, _q(data, at) - AUX_SPAN)


def undo_handoff(data, aux):
    """The HANDOFF chunk's data as rung 14's: avail_start (twice) back down by the reservation, the three AuxKC words zero after the check that they say the range that PARAMS says (the header's VA is inside it)."""
    pa_start, pa_end, va_base, va_end = aux
    page = bytearray(data)
    base, header, end = (_q(page, HANDOFF_WORDS[k]) for k in ('aux_va_base', 'aux_va_header', 'aux_va_end'))
    if (base, end) != (va_base, va_end) or not base <= header < end or header % LEAF_BYTES:
        _mismatch(f'the HANDOFF words of the AuxKC ({base:#x}, {header:#x}, {end:#x}) are not the range of PARAMS ({va_base:#x} to {va_end:#x}) with the header inside it')
    if _q(page, HANDOFF_WORDS['avail_start']) != _q(page, HANDOFF_WORDS['boot_args_top']):
        _mismatch('the HANDOFF chunk\'s avail_start and boot_args\' top_of_kernel_data are not the same address')
    _shift_back(page, [HANDOFF_WORDS[k] for k in SHIFTED['HANDOFF']], 'HANDOFF')
    for k in ('aux_va_base', 'aux_va_header', 'aux_va_end'):
        struct.pack_into('<Q', page, HANDOFF_WORDS[k], 0)
    return bytes(page)


def undo_params(data, aux, avail_start):
    """The PARAMS chunk's data as rung 14's: avail_start and the SEP preload's base back down by the reservation, the four words of the AuxKC's range zero."""
    params = bytearray(data)
    if _q(params, PARAMS_WORDS['avail_start']) != avail_start:
        _mismatch('PARAMS\' avail_start is not the HANDOFF chunk\'s')
    _shift_back(params, [PARAMS_WORDS[k] for k in SHIFTED['PARAMS']], 'PARAMS')
    for k in ('aux_va_base', 'aux_va_end', 'aux_pa_start', 'aux_pa_end'):
        struct.pack_into('<Q', params, PARAMS_WORDS[k], 0)
    return bytes(params)


def undo_device_tree(data):
    """The device tree's data as rung 14's: the base of the RAM disk and of the SEP preload back down by the reservation (nothing else of the tree changes)."""
    tree = bytearray(data)
    _shift_back(tree, list(DEVICE_TREE_BASES.values()), 'the device tree')
    return bytes(tree)


def undo_tables(data, aux):
    """The page-table chunk's data as rung 14's: the run of leaf descriptors at AUX_LEAF_AT that map the AuxKC's virtual pages (the stage-1 leaves of the kernel's own tables: the loader's `kernel_collection_slide` input) back to
    zero. PANEL_MISMATCH unless there is one valid descriptor for each page of the range, in order, each with its own page's address. The same pages are mapped a second time by descriptors that rung 14 already has (the
    guest-physical aperture over the payload area): those stay, and the SHA-256 of the restored table is what says that nothing else was added."""
    pa_start, pa_end, _, _ = aux
    words = memoryview(bytearray(data)).cast('Q')
    want = list(range(pa_start, pa_end, LEAF_BYTES))
    first = AUX_LEAF_AT // 8
    got = [words[first + i] for i in range(len(want))] if first + len(want) <= len(words) else []
    if len(got) != len(want) or any(w & 3 != DESCRIPTOR_VALID or w & OUTPUT_MASK != page for w, page in zip(got, want)):
        _mismatch(f'the page-table chunk has no run of {len(want)} valid leaf descriptors at offset {AUX_LEAF_AT:#x} that map the pages {pa_start:#x} to {pa_end:#x} in order')
    for i in range(len(want)):
        words[first + i] = 0
    return bytes(words.obj)


def packed_bytes(chunks):
    """The size of the GUEST.DAT that tools/sp11_stick_bundle.py pack_guest makes of `chunks`: the head, one 64-byte row each, and each chunk with data at the next multiple of 64."""
    end = sb.GUEST_HEAD_BYTES + sb.CHUNK_BYTES * len(chunks)
    for c in chunks:
        if c.get('data') is not None or 'source' in c:
            end = -(-end // sb.DATA_ALIGN) * sb.DATA_ALIGN + _size(c)
    return end


def undo_auxkc(chunks, table, guest_bytes):
    """(chunks, table, guest bytes, facts) of rung 14's guest, from the finished chunks and rows of this one: the AuxKC's chunks dropped, the payload area moved down by the reservation and the four changed chunks
    restored word by word. PANEL_MISMATCH for anything the list of the module does not account for. facts: the AuxKC's range and chunks, for the record's words."""
    aux = aux_range(chunks)
    pa_start, pa_end, va_base, va_end = aux
    if packed_bytes(chunks) != guest_bytes:
        _mismatch(f'the guest is {guest_bytes} bytes and its chunks pack to {packed_bytes(chunks)}')
    inside = [c for c in chunks if pa_start <= c['dest'] < pa_start + AUX_SPAN]
    if not inside or inside[0]['dest'] != pa_start or any(c['kind'] != sb.KIND_OTHER or c['dest'] + _size(c) > pa_end for c in inside):
        _mismatch(f'the reservation at {pa_start:#x} does not start with the AuxKC\'s chunk, holds a chunk of another kind or has one that runs past the AuxKC\'s end {pa_end:#x}')
    if inside[-1]['dest'] + _size(inside[-1]) != pa_end:
        _mismatch('the AuxKC\'s last chunk does not end at the end of its range')
    handoff, params, tree = _only(chunks, sb.KIND_HANDOFF, 'HANDOFF'), _only(chunks, sb.KIND_PARAMS, 'PARAMS'), _only(chunks, sb.KIND_DEVICE_TREE, 'device tree')
    tables = [c for c in chunks if c['kind'] == sb.KIND_TABLES and c['dest'] == TABLES_AT and c.get('data') is not None]
    if len(tables) != 1:
        _mismatch(f'the guest has no page-table chunk with data at {TABLES_AT:#x}')
    avail = _q(bytes(handoff['data']), HANDOFF_WORDS['avail_start'])
    restored = {id(handoff): undo_handoff(bytes(handoff['data']), aux), id(params): undo_params(bytes(params['data']), aux, avail), id(tree): undo_device_tree(bytes(tree['data']))}
    restored[id(tables[0])] = undo_tables(tables[0]['data'], aux)
    if len(chunks) != len(table):
        _mismatch('the chunks and the table are not the same list')
    inside_ids, out_chunks, out_rows, moved = {id(c) for c in inside}, [], [], 0
    for c, row in zip(chunks, table):
        if c['dest'] != row['dest'] or c['kind'] != row['kind']:
            _mismatch('the chunks and the table are not the same list')
        if id(c) in inside_ids:
            continue
        if c['dest'] >= pa_start + AUX_SPAN:
            c, row, moved = dict(c, dest=c['dest'] - AUX_SPAN), dict(row, dest=row['dest'] - AUX_SPAN), moved + 1
        elif id(c) in restored:
            c = dict(c, data=restored[id(c)])
            row = dict(row, sha256=hashlib.sha256(c['data']).digest())
        out_chunks.append(c)
        out_rows.append(row)
    return out_chunks, out_rows, packed_bytes(out_chunks), dict(aux=aux, aux_chunks=[(c['dest'], _size(c), c.get('data') is None and 'source' not in c) for c in inside], moved=moved,
                                                                  leaf_pages=(pa_end - pa_start) // LEAF_BYTES)


def compare(chunks, table, guest_bytes, nodes, isc):
    """What this guest is against rung 14's own, from the finished chunks and the packed table: PANEL_MISMATCH unless taking the AuxKC out (undo_auxkc) leaves rung 14's table to the SHA-256 and rung 14's file size,
    and rung 14's own comparison then accepts the restored guest (box back to 90 s, rung 13's, rung 12's, rung 11's). `isc` is dict(bytes, sha256) of the image that the builder read. Returns `inner` (rung 14's
    numbers for the restored guest), the AuxKC's facts (`aux`) and the restored table's digest."""
    restored_chunks, restored_rows, restored_bytes, aux = undo_auxkc(chunks, table, guest_bytes)
    if len(restored_rows) != RUNG14_CHUNK_COUNT or restored_bytes != RUNG14_GUEST_BYTES:
        _mismatch(f'the guest without the AuxKC is {restored_bytes} bytes in {len(restored_rows)} chunks; rung 14\'s is {RUNG14_GUEST_BYTES} in {RUNG14_CHUNK_COUNT}')
    if r13b.table_sha256(restored_rows) != RUNG14_TABLE_SHA256:
        _mismatch('the table, with the AuxKC taken out, is not the table of rung 14\'s GUEST.DAT (SHA-256)')
    try:
        inner = r14b.compare(restored_chunks, restored_rows, restored_bytes, nodes, isc)
    except Refused as error:
        raise Refused('PANEL_MISMATCH', f'against rung 14\'s guest with the AuxKC taken out: {error.detail}') from None
    return dict(inner=inner, aux=aux, table_sha256=RUNG14_TABLE_SHA256, guest_bytes=(RUNG14_GUEST_BYTES, guest_bytes), count=(RUNG14_CHUNK_COUNT, len(table)))


def with_guest(panel, profile, facts, chunks, table, guest, nodes, isc):
    """`panel` (the dict of read_panel) with what the words of rung 18 read: the profile, the comparison with rung 14's guest, the key that selects rung 18's words (`key_tail`, tools/sp11_stick_bundle_panel.py
    kind_key) and what the page prints of this guest. `rung12`, `rung13` and `rung14` hold this guest's numbers in the shapes that those rungs' words read (they say what the guest's other chunks are). PANEL_MISMATCH
    unless the label is the one of this record (the facts' build_label is RUNG18), an ISC was read and the panel carries the AuxKC the builder read (`auxkc`: sha256, bytes, bundles, top)."""
    if facts['build_label'] != RUNG18_LABEL:
        raise Refused('PANEL_MISMATCH', f'the pin label of rung 18 is {RUNG18_LABEL}, not {facts["build_label"]} (the facts\' own build_label is RUNG18, with the marker and the mark of the profile before it)')
    if not isc:
        raise Refused('PANEL_MISMATCH', 'rung 18\'s guest has the ISC of rung 10: no --isc-image was read')
    auxkc = (panel or {}).get('auxkc')
    if not auxkc:
        raise Refused('PANEL_MISMATCH', 'rung 18\'s guest has an AuxKC: no --auxkc was read')
    diff = compare(chunks, table, len(guest), nodes, isc)
    if diff['aux']['aux'][1] - diff['aux']['aux'][0] != int(auxkc['top'], 16):
        raise Refused('PANEL_MISMATCH', f'the AuxKC range of the guest is {diff["aux"]["aux"][1] - diff["aux"]["aux"][0]:#x} bytes; the pinned collection\'s top is {auxkc["top"]}')
    sha16 = (guest.sha256() if hasattr(guest, 'sha256') else hashlib.sha256(guest).hexdigest())[:16].upper()
    shared = dict(label=RUNG18_LABEL, guest_bytes=len(guest), guest_sha16=sha16)
    inner = diff['inner']
    return dict(panel, profile=profile, isc=True, key_tail='+auxkc', rung12=dict(shared, diff=inner['diff']), rung13=dict(shared, diff=inner['inner']), rung14=dict(shared, diff=inner),
                rung18=dict(shared, diff=diff, auxkc=auxkc))
