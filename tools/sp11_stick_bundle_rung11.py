# SPDX-License-Identifier: MIT
"""The build side of the record of rung 11 (docs/SP11-VIRTUAL-SEP.md section 5; EXPERIMENTAL, host only, hardware NOT RUN): rung 10's form with the virtual SEP's `pnon` service.
Rung 10 (record 098da579...b098a, boot 32) ran launchd through rc.cdrom and then stood still at bs-early-tasks' ACM line for the rest of the box (OBSERVED; files/result-boot32-film.md of the session). The
candidate cause is a wait without a timeout for the service `sep-endpoint,pnon` (INFERRED). Rung 11 is the SAME form (the root-carry pair, the gate-on runner, a box of 300 s, cpu_boot_timeout_secs=360,
let_panic, 6,144 MiB of RAM, the ISC) with ONE change to the guest's data: the profile quiet-rtc-acm-sep (probes/guestprofile_m1.py), which turns on the SEP ASC model that rung 10's PARAMS already carry
(switched off) and gives it the SEP firmware as a preload. What is here is the proof of what the guest is against rung 10's own, and the numbers that the words of rung 11 are made from:

 - `compare` reads the finished chunk table against the table of rung 10's own bundle (RUNG10_OUTSIDE: the kind, destination, size and SHA-256 of each of the 48 chunks that precede the RAM disk;
   RUNG10_DISK_ROWS_SHA256: the digest of the 299 rows of the RAM disk, one `kind destination size sha256` line each, as rung 10's table has them) and refuses (PANEL_MISMATCH) unless the guest is rung 10's in
   every chunk but these: HANDOFF chunk 0, PARAMS and the device tree, each rung 10's again to the SHA-256 once the data that the preload adds is put back (EXPECTED_PARAMS, EXPECTED_HANDOFF, EXPECTED_TREE:
   each value is checked to be the expected one before it is put back, so a wrong flags word, a wrong address or another changed word is a mismatch and not a silent difference); ONE new chunk, the preload,
   kind OTHER, at the address where rung 10's RAM disk began, whose SHA-256 is the SEP firmware's; and the 299 chunks of the RAM disk, rung 10's rows displaced by exactly the preload's size. The medium is then
   read through its chunks and must be a valid GPT whose root partition has the SHA-256 that the profile pins and whose ISC partition is rung 10's image (ISC_SHA256).
 - `with_guest` puts the profile and that comparison into the `panel` dict that the words of rung 11 read (tools/sp11_stick_bundle_panel_rung11.py, ..._rung11d.py), with what the runner's page prints of this
   guest (the 16 capitals of its SHA-256, its size) and its label, which must be M1RUN-ACKPANIC-P-RUNG11.

Evidence: EXPERIMENTAL. RUNG10_OUTSIDE and the other pins are what the host build of rung 10's record and bundle gave: GUEST.DAT 94d0d370... is the file that the approved record names (a file comparison,
not a run on the unit; boot 32 printed its size and its label)."""
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'probes'))
import sp11_stick_bundle as sb  # noqa: E402
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_panel_profile as pt  # noqa: E402
import sp11_stick_bundle_rung7 as r7b  # noqa: E402
import sp11_stick_bundle_rung9 as r9b  # noqa: E402
import sp11_stick_bundle_rung10 as r10b  # noqa: E402

Refused = ch.Refused
RUNG10_RECORD = '098da57967372a02f0cf615d4cf0059ca62276d36e397e809cd6d85e3aeb098a'      # the SHA-256 of the record of rung 10 (v2), the one that boot 32 ran
RUNG10_GUEST = '94d0d37082c4d188d910251fa334b2ac1175b5342aff4dea7295a98960c6f8af'       # GUEST.DAT of rung 10's bundle (1,926,984,384 bytes, 347 chunks)
RUNG10_GUEST_BYTES, RUNG10_CHUNK_COUNT = 1_926_984_384, 347
RUNG10_LABEL, RUNG11_LABEL = r10b.RUNG10_LABEL, 'M1RUN-ACKPANIC-P-RUNG11'
ISC_SHA256 = 'c0fcee356551e21f8175f7ba160fcc05c062d4548ec8df99ddb65052bdf6e034'          # the ISC image of rung 10's record (tools/make-isc-fixture.py --build-three-role; not reproducible byte for byte)
ROOT_SHA256 = r10b.ROOT_SHA256
SEP_AT = r10b.RAMDISK_AT                # 0X88ED00000: where rung 10's RAM disk began, and where the preload goes (16 KiB aligned, after the fixed reservations)
SEP_BYTES = 6_144_000                   # probes/guestprofile.py J700_26A428_SEP_PRELOAD: sep-firmware.j700.RELEASE, whole and unchanged (0X5DC000)
SEP_SHA256 = '9d6a9636c5a8bc326c27ab21b250b9309e4835f4c057c58c0b795a8bcabef2a1'         # the profile's pin of that file
DISK_AT = SEP_AT + SEP_BYTES            # 0X88F2DC000: the RAM disk's start in rung 11's guest
RUNG10_END = r10b.RAMDISK_AT + r10b.MEDIUM_BYTES        # 0X93E000000: rung 10's free-memory start
RUNG11_END = RUNG10_END + SEP_BYTES                     # 0X93E5DC000
SEP_FLAGS, SEP_IRQS = 7, (346, 343)     # config words 4 (rom_status 1 | service_bootstrap 2 | pnon 4) and 2, 3 of the SEP ASC model (compat/device/device_core.c valid values; the sep node's interrupts)
RUNG10_ROWS, RUNG10_DISK_ROWS, RUNG10_DISK_ZERO = 347, 299, 147
RUNG10_DISK_ROWS_SHA256 = 'ea50d9a99b2684cd5706f6bb2f4d2ca161a9dcac41450a1dd0ccfc5d0176ceaf'    # of the 299 rows `kind dest size sha256` (LF-ended), dest as rung 10 has it
# Rung 10's 48 chunks before the RAM disk, `kind destination size sha256` (zero-fill chunks have an all-zero digest): HANDOFF kind 3, PARAMS 5, DEVICE_TREE 4.
RUNG10_OUTSIDE = """\
3 0x880000000 8192 9f904a8830d55d0f026e649547442ab1028d4fe7f21abeac9b176a82b385a927
3 0x880003000 36864 376042f201008507c77a2c8128bacd0e6f0fe3ec664a42d1ec7de31a8d0dc69b
5 0x88000c000 9232 2120bee4b023f180b4402702efb80f9936d3c1cb1d1f45662b9a75c54398ba54
4 0x880010000 328080 4723ad25c33948ff96ae02444560c484c130070fe4ba428ba1e721a7a6957fef
1 0x880080000 14272592 1efb4c415ea0da87d015e7339a5aefbdf9824c2769eb3b94f802013de201d65b
1 0x880e1c850 571360 0000000000000000000000000000000000000000000000000000000000000000
1 0x880ea8030 385808 8798c3fc0720ea7ee2821de3ab690c4fc713f6b31cc997d8ec7c09315789ccdb
1 0x880f06340 163856 0000000000000000000000000000000000000000000000000000000000000000
1 0x880f2e350 7371072 3d13bf66bbdbee8da5ff4dcb544c89bcd835bbd3ea1a8e250c9cecc642af7241
1 0x881635c90 66432 0000000000000000000000000000000000000000000000000000000000000000
1 0x881646010 287792 43fa8f7f49465021550c58fba2d5005ce6dd34f3a0112e8da62e136e30262975
1 0x88168c440 535520 0000000000000000000000000000000000000000000000000000000000000000
1 0x88170f020 3140368 aa5e5d6a57d99d7096c9ea3b02c88c39f2d25eb7fe2049d2f9449e2fdb5ad4a4
1 0x881a0db30 484560 0000000000000000000000000000000000000000000000000000000000000000
1 0x881a84000 63097072 9a19927d977b7873a09f4f4d904c762ed486754b985240d54bf081c7d5959720
1 0x8856b08f0 489232 0000000000000000000000000000000000000000000000000000000000000000
1 0x885728000 183200 924dc083459d8bb1dbb760524000652d7b208464ed941c997fbe2450863b9e11
1 0x885754ba0 1438816 0000000000000000000000000000000000000000000000000000000000000000
1 0x8858b4000 16 2d3c875b83c3f44ce9e1820e9d9bfafe110aa9e582f48359d13b399f74732371
1 0x8858b4010 114672 0000000000000000000000000000000000000000000000000000000000000000
1 0x8858d0000 859648 c371a0b98149a3d4b2de8629afb7cc6aff29d09a7812f421c8c644badf97d5a0
1 0x8859a1e00 75712 0000000000000000000000000000000000000000000000000000000000000000
1 0x8859b45c0 197376 27ba38d7337bf2ac6d274dc4ec42a366aa746f6ecba8589a50bdb81dc621b00d
1 0x8859e48c0 117072 0000000000000000000000000000000000000000000000000000000000000000
1 0x885a01210 210800 94900bd476a882e35a4cd6cec9706eb3a5e8732e677c84b5dd049077e351dce6
1 0x885a34980 520592 0000000000000000000000000000000000000000000000000000000000000000
1 0x885ab3b10 79136 b0a978d7ccca2e5a1c82ef71e18b0bf708e13c5da101f5edcdce2dc327a482fe
1 0x885ac7030 92704 0000000000000000000000000000000000000000000000000000000000000000
1 0x885adda50 26174896 81c669b84fb1fd16796dfed3db5621ee17119a4f2736726a7a5ae15e3196f037
6 0x887400000 130032 4117c764ca46f763391161d1c063fed00cc6844884131ef5c2952ca4d83447e3
6 0x88741fbf0 493344 0000000000000000000000000000000000000000000000000000000000000000
6 0x887498310 458016 44046b32567bc5e6d49288d4980afe3f7096485d8e10340f59e64c13c23e0aaa
6 0x887508030 163792 0000000000000000000000000000000000000000000000000000000000000000
6 0x887530000 32 35685210db047d4a1b4f54df2156a8adadb54a7360b52715fac1f086f6b6c97a
6 0x887600000 589856 b746aaba8d3c0874911a53bf51f9591854783aa6e7b02f25494c2d782eecd246
7 0x887800000 26736 b728069a3e8f816a15c43ed1b7edbbc34f22905cc31d02cf454be70a4557bc98
7 0x887806870 3364752 0000000000000000000000000000000000000000000000000000000000000000
7 0x889800000 21600 42865e8b54ba6af4a8a33ef23b2202d5c9732f6b74ac9a09d755f75862fdf8d6
7 0x889805460 31886240 0000000000000000000000000000000000000000000000000000000000000000
7 0x88b66e000 6701056 7ff4482bc658f22b7b699780904325518bac75af599cb720979b6402582c4490
2 0x88d800000 3522560 c75c4154fe7c046c8b7ffdef3310197b30061982d5246a232abf114782b60eee
2 0x88db5c000 212992 0000000000000000000000000000000000000000000000000000000000000000
2 0x88db90000 98304 82a6e689384c08b1912faf9d994a3b0791b1f95185bbfed7d2bae0765dbd559b
7 0x88e800000 4342096 0000000000000000000000000000000000000000000000000000000000000000
7 0x88ec24150 16048 6799b1b7f84bca25a584daf756857009cc7be4194467905d96411b8ddf547e40
7 0x88ec28000 131072 0000000000000000000000000000000000000000000000000000000000000000
7 0x88ec48000 98304 5984bd5c94e7222843e972900f67f69a448b2dd4657d485c620b1466cc5933e1
7 0x88ec7c000 212992 0000000000000000000000000000000000000000000000000000000000000000
"""
CHUNKS10 = tuple((int(k), int(d, 16), int(s), h) for k, d, s, h in (line.split() for line in RUNG10_OUTSIDE.splitlines()))
HANDOFF_AT, PARAMS_AT, DT_AT = 0, 2, 3      # rows of RUNG10_OUTSIDE that rung 11's guest differs in, each rung 10's again once the data of the preload is put back
PATCHED = (HANDOFF_AT, PARAMS_AT, DT_AT)
AVAIL_WORDS = r10b.AVAIL_WORDS              # offsets into HANDOFF chunk 0 of the two copies of the free-memory start (the SPTM handoff page and boot_args), a u64 each
DT_LENGTH_WORD = r7b.BOOT_ARGS_AT + r7b.DT_LENGTH_AT    # 0X1068 in HANDOFF chunk 0: boot_args' device-tree length, a u32
PARAMS_END_WORD = r10b.PARAMS_END_WORD      # PARAMS word 46: the free-memory start
SEP_MODEL_WORDS = (1047, 1048, 1049, 1050)  # the SEP ASC model's config words 1 to 4 (the last model of the 120: words 1043 to 1050; word 1043 is the kind, 1044 to 1046 base, span and the transport)
SEP_DMA_WORDS = (1122, 1123)                # seppreload.dma_contract: the preload's base and size, which the monitor holds the SEP DMA to
SEP_PROPERTY, SEP_NODE, SEP_MAP_NODE = 'sepfw-loaded', '/device-tree/arm-io/sep/iop-sep-nub', '/device-tree/chosen/memory-map'
CHOSEN = r10b.CHOSEN
DT_ADDED_BYTES = 88                         # 'sepfw-loaded' (32 + 4 + 0) and 'SEPFW' (32 + 4 + 16) as the device tree stores a property: the tree's growth and the length word's
EXPECTED_PARAMS = {PARAMS_END_WORD: (RUNG10_END, RUNG11_END), SEP_MODEL_WORDS[0]: (0, 1), SEP_MODEL_WORDS[1]: (0, SEP_IRQS[0]), SEP_MODEL_WORDS[2]: (0, SEP_IRQS[1]), SEP_MODEL_WORDS[3]: (0, SEP_FLAGS),
                   SEP_DMA_WORDS[0]: (0, SEP_AT), SEP_DMA_WORDS[1]: (0, SEP_BYTES)}      # word: (rung 10's value, this guest's): the seven words of the guest's difference, and no other


def layout(isc_bytes):
    return r10b.layout(isc_bytes)


def _data(chunks, dest):
    return r9b._data(chunks, dest)


def put_back_dt(tree_bytes, medium_bytes):
    """The device tree chunk `tree_bytes` with the preload's three differences put back to rung 10's values after the check that they are this guest's: `sepfw-loaded` (empty) on the SEP nub and `SEPFW` (the
    preload's base and size) in /chosen/memory-map are removed, boot-ramdmg-extents is the medium's at DISK_AT and goes back to SEP_AT. Parsed with probes/appledt.py, the loader's own reader; the bytes then are
    rung 10's tree to the SHA-256, which is the proof that these three are the whole difference (an extra property or a changed one is a hash mismatch)."""
    from appledt import DeviceTree
    try:
        tree = DeviceTree(bytes(tree_bytes))
        loaded, mapped = tree.nodes[SEP_NODE][SEP_PROPERTY], tree.nodes[SEP_MAP_NODE]['SEPFW']
        extents = tree.nodes[CHOSEN]['boot-ramdmg-extents']
        size = tree.nodes[CHOSEN]['boot-ramdmg-size']
    except (KeyError, struct.error, ValueError, IndexError):
        raise Refused('PANEL_MISMATCH', 'the device tree does not parse to the SEP nub\'s sepfw-loaded, the memory map\'s SEPFW and /chosen\'s boot-ramdmg-size and -extents') from None
    if bytes(loaded.value) != b'' or bytes(mapped.value) != struct.pack('<QQ', SEP_AT, SEP_BYTES):
        raise Refused('PANEL_MISMATCH', 'the device tree\'s sepfw-loaded is not empty, or its SEPFW is not the preload\'s base and size')
    if (bytes(size.value), bytes(extents.value)) != (struct.pack('<Q', medium_bytes), struct.pack('<QQ', DISK_AT, medium_bytes)):
        raise Refused('PANEL_MISMATCH', 'the device tree\'s boot-ramdmg-size and -extents are not the GPT medium\'s at the end of the preload')
    del tree.nodes[SEP_NODE][SEP_PROPERTY], tree.nodes[SEP_MAP_NODE]['SEPFW']
    tree.put(CHOSEN, 'boot-ramdmg-extents', struct.pack('<QQ', SEP_AT, medium_bytes))
    return tree.serialize()


def put_back(chunks, medium_bytes, dt_bytes):
    """The three guest chunks that differ from rung 10's, put back to rung 10's bytes: {row index of RUNG10_OUTSIDE: bytes}. Each word of EXPECTED_PARAMS must be this guest's value and goes back to rung 10's; the
    two free-memory words of HANDOFF chunk 0 must be this guest's (RUNG11_END) and go back; boot_args' device-tree length must be the tree's size and goes back to rung 10's."""
    page, params, dt = (_data(chunks, CHUNKS10[i][1]) for i in PATCHED)
    if page is None or params is None or dt is None:
        raise Refused('PANEL_MISMATCH', 'the guest has no HANDOFF, PARAMS or DEVICE_TREE chunk with data')
    out = {}
    fixed = bytearray(page)
    for at in AVAIL_WORDS:
        if struct.unpack_from('<Q', fixed, at)[0] != RUNG11_END:
            raise Refused('PANEL_MISMATCH', f'HANDOFF chunk 0 holds {struct.unpack_from("<Q", fixed, at)[0]:#x} at {at:#x}; the free memory of this guest starts at {RUNG11_END:#x}')
        struct.pack_into('<Q', fixed, at, RUNG10_END)
    length = struct.unpack_from('<I', fixed, DT_LENGTH_WORD)[0]
    if length != CHUNKS10[DT_AT][2] + DT_ADDED_BYTES or not 0 <= len(dt_bytes) - length < 16 or any(dt_bytes[length:]):
        raise Refused('PANEL_MISMATCH', f'boot_args names a device tree of {length} bytes and the chunk has {len(dt_bytes)}: rung 10\'s tree is {CHUNKS10[DT_AT][2]} bytes, the two properties add {DT_ADDED_BYTES}, '
                                        'and the chunk is that padded with zeros to 16 bytes')
    struct.pack_into('<I', fixed, DT_LENGTH_WORD, CHUNKS10[DT_AT][2])
    out[HANDOFF_AT] = bytes(fixed)
    fixed = bytearray(params)
    for word, (old, new) in EXPECTED_PARAMS.items():
        if struct.unpack_from('<Q', fixed, 8 * word)[0] != new:
            raise Refused('PANEL_MISMATCH', f'PARAMS word {word} is {struct.unpack_from("<Q", fixed, 8 * word)[0]:#x}; the guest of rung 11 has {new:#x} there (rung 10: {old:#x})')
        struct.pack_into('<Q', fixed, 8 * word, old)
    out[PARAMS_AT] = bytes(fixed)
    out[DT_AT] = put_back_dt(dt, medium_bytes)
    return out


def _row_text(c, shift=0):
    return f'{c["kind"]} {c["dest"] - shift:#x} {c["size"]} {bytes(c["sha256"]).hex()}\n'


def compare(chunks, table, guest_bytes, nodes, isc):
    """What this guest is against rung 10's own bundle, from the finished chunks and the packed table: PANEL_MISMATCH unless the 48 chunks before the RAM disk are rung 10's (three of them put back), the one
    new chunk is the SEP firmware at SEP_AT, and the RAM disk is the 299 chunks of rung 10 displaced by SEP_BYTES and the GPT medium of the root and rung 10's ISC. `isc` is dict(bytes, sha256) of the image that
    the builder read. Returns the numbers the text says."""
    desc = layout(isc['bytes'])
    medium_bytes, root_at, (isc_at, isc_bytes) = desc['bytes'], desc['root'][0], desc['isc']
    if (isc['bytes'], medium_bytes) != (r10b.ISC_BYTES, r10b.MEDIUM_BYTES) or isc['sha256'] != ISC_SHA256:
        raise Refused('PANEL_MISMATCH', f'the ISC of rung 11 is the image of rung 10\'s record ({r10b.ISC_BYTES} bytes, SHA-256 {ISC_SHA256[:8]}...); this one is {isc["bytes"]} bytes, SHA-256 {isc["sha256"][:8]}...')
    before = [c for c in table if c['dest'] < SEP_AT]
    preload = [c for c in table if SEP_AT <= c['dest'] < DISK_AT]
    disk = [c for c in table if c['dest'] >= DISK_AT]
    if len(before) != len(CHUNKS10) or any((c['kind'], c['dest']) != (k, d) for c, (k, d, _, _) in zip(before, CHUNKS10)):
        raise Refused('PANEL_MISMATCH', f'the guest has {len(before)} chunks before the preload, in the places of rung 10\'s {len(CHUNKS10)}, and the record says no others')
    if len(preload) != 1 or (preload[0]['kind'], preload[0]['dest'], preload[0]['size'], preload[0]['flags'] & sb.CHUNK_ZERO) != (sb.KIND_OTHER, SEP_AT, SEP_BYTES, 0) \
            or bytes(preload[0]['sha256']).hex() != SEP_SHA256:
        raise Refused('PANEL_MISMATCH', f'the guest has not exactly one data chunk of kind OTHER, {SEP_BYTES} bytes at {SEP_AT:#x}, whose SHA-256 is the SEP firmware\'s ({SEP_SHA256[:8]}...)')
    if len(before) + len(preload) + len(disk) != len(table):
        raise Refused('PANEL_MISMATCH', 'the table holds a chunk beyond the RAM disk')
    dt = next(c for c in before if c['kind'] == sb.KIND_DEVICE_TREE)
    dt_data = _data(chunks, CHUNKS10[DT_AT][1])
    fixed = put_back(chunks, medium_bytes, dt_data if dt_data is not None else b'')
    for i, (c, (kind, dest, size, digest)) in enumerate(zip(before, CHUNKS10)):
        if i in fixed:
            if len(fixed[i]) != size or hashlib.sha256(fixed[i]).hexdigest() != digest:
                raise Refused('PANEL_MISMATCH', f'chunk {i} (kind {kind}, {dest:#x}) is not rung 10\'s once the data of the preload is put back: it differs in more')
        elif (c['size'], bytes(c['sha256']).hex(), bool(c['flags'] & sb.CHUNK_ZERO)) != (size, digest, set(digest) == {'0'}):
            raise Refused('PANEL_MISMATCH', f'chunk {i} (kind {kind}, {dest:#x}) is not rung 10\'s')
    if len(disk) != RUNG10_DISK_ROWS or hashlib.sha256(''.join(_row_text(c, SEP_BYTES) for c in disk).encode()).hexdigest() != RUNG10_DISK_ROWS_SHA256:
        raise Refused('PANEL_MISMATCH', f'the RAM disk is {len(disk)} chunks that are not rung 10\'s {RUNG10_DISK_ROWS} displaced by {SEP_BYTES:#x} (by digest)')
    if any(c['kind'] != sb.KIND_OTHER for c in disk) or sum(1 for c in disk if c['flags'] & sb.CHUNK_ZERO) != RUNG10_DISK_ZERO:
        raise Refused('PANEL_MISMATCH', f'a chunk of the RAM disk is not of kind OTHER, or it has not the {RUNG10_DISK_ZERO} ZERO chunks of rung 10')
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
    data = lambda rows: sum(c['size'] for c in rows if not c['flags'] & sb.CHUNK_ZERO)       # noqa: E731
    return dict(count=len(table), before=len(before), put_back=len(fixed), nodes=(pt.BASE_NODES, nodes), guest_bytes=(RUNG10_GUEST_BYTES, guest_bytes), dt_bytes=(CHUNKS10[DT_AT][2], dt['size']),
                avail=(RUNG10_END, RUNG11_END), preload=dict(dest=SEP_AT, bytes=SEP_BYTES, sha256=SEP_SHA256),
                params=tuple((w, old, new) for w, (old, new) in sorted(EXPECTED_PARAMS.items())),
                medium=dict(bytes=medium_bytes, dest=DISK_AT, end=DISK_AT + medium_bytes, chunks=len(disk), zero=RUNG10_DISK_ZERO, data_bytes=data(disk), zero_bytes=medium_bytes - data(disk)),
                isc=dict(at=isc_at, bytes=isc_bytes, sha256=isc['sha256']), table_room=sb.CHUNKS_MAX - len(table))


def with_guest(panel, profile, facts, chunks, table, guest, nodes, isc):
    """`panel` (the dict of read_panel) with what the words of rung 11 read: the profile, the comparison with rung 10's guest and what the page prints of this guest (the 16 capitals of its SHA-256, its size
    and the label). PANEL_MISMATCH unless the label is the one of this record (the facts' build_label is RUNG11) and an ISC was read."""
    if facts['build_label'] != RUNG11_LABEL:
        raise Refused('PANEL_MISMATCH', f'the pin label of rung 11 is {RUNG11_LABEL}, not {facts["build_label"]} (the facts\' own build_label is RUNG11, with the marker and the mark of the profile before it)')
    if not isc:
        raise Refused('PANEL_MISMATCH', 'rung 11\'s guest has the ISC of rung 10: no --isc-image was read')
    return dict(panel, profile=profile, isc=True, rung11=dict(diff=compare(chunks, table, len(guest), nodes, isc), label=RUNG11_LABEL, guest_bytes=len(guest),
                                                               guest_sha16=(guest.sha256() if hasattr(guest, 'sha256') else hashlib.sha256(guest).hexdigest())[:16].upper()))
