# SPDX-License-Identifier: MIT
"""Rung 18 of the monitor entry run (docs/SP11-HELLO-KEXT.md): rung 14's record (the box of 110 s, rung 12's guest profile, the default root-carry pair SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN
562b9b6e...) with ONE kernel collection added to the guest: a kmutil-linked AuxKC holding the SnapHello kext (drivers/snap-hello, org.snapintosh.driver.SnapHello), which logs one line when its start() runs. Boot 37
(OBSERVED once, the operator's film) showed `KextLog: Loading FileSet KC(s)` and `deferred rematching count 0` about 51 s after the MON CALL line: the guest kernel's consumer of an in-memory AuxKC ran, with nothing
to add. Whether a kernel that is given an AuxKC through the boot handoff admits it, publishes its personality, matches it, passes the MAC policy and starts the kext is UNKNOWN (the study files/hello-kext-study.md,
INFERRED from the kernelcache's code; no run). This record asks that, once. The words of this record are rung 14's (which are rung 13's and rung 12's: the guest is rung 14's but for the collection, so what they say
of the guest holds) with the guest, the new exposure and the film said again; `patched` asserts that a sentence of rung 14's that is kept with a change is in rung 14's words exactly once, so that a change of those
words cannot go unnoticed here. The sections that say what boots 34 to 36 showed are rung 17's (the record of the evidence ring, which has the same history); section 5d is
tools/sp11_stick_bundle_panel_rung18d.py's. The key of the guide's table PANEL is `console+cpu_boot_timeout_secs=360+let_panic+j700ap-26A428-m1-quiet-rtc-acm-sep-xars+isc+auxkc`
(tools/sp11_stick_bundle_panel_rungs.py KEY18).

Evidence: EXPERIMENTAL, hardware NOT RUN. Everything the kext does in the guest is UNKNOWN; the host facts (the loader places the collection, the builder holds the guest to rung 14's table) are VERIFIED by host runs."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung13 as r13  # noqa: E402
import sp11_stick_bundle_panel_rung14 as r14  # noqa: E402
import sp11_stick_bundle_panel_rung17 as r17  # noqa: E402
import sp11_stick_bundle_rung18 as r18b  # noqa: E402

NUMBER = 18
PROFILE = ch.RUNG12_PROFILE
BOX_S = ch.RUNG18_BOX_S
patched = r9.patched
RUNG14_RECORD = r17.RUNG14_RECORD       # the SHA-256 of rung 14's record (v2) of this tree, INFERRED to be the one that boot 36 ran
STAND_HEAD, BLOCKS, VERDICTS, stand_extra = r17.STAND_HEAD, r17.BLOCKS, r17.VERDICTS, r17.stand_extra
HEADER = patched(r14.HEADER, ('(rung 14: the box of 110 s,', f'(rung 18: the box of {BOX_S} s and the SnapHello AuxKC,'))
HELLO_LINE = 'SNAPHELLO: start OK'     # drivers/snap-hello/hello.cpp: IOLog and printf of `SNAPHELLO: start OK <build>`; the film's search string is this prefix
CALL_S = 51                           # boot 37's `Loading FileSet KC(s)`, seconds after the MON CALL line (OBSERVED once, the operator's film read frame by frame)


def __getattr__(name):
    """A hook or a constant that this module does not say again is rung 14's (and then rung 13's, rung 12's and the older rungs')."""
    if name.startswith('__'):
        raise AttributeError(name)
    return getattr(r14, name)


def again(text, *pairs):
    """`text` with `pairs` put in place once each (AssertionError unless `old` is in it exactly once), keeping the leading space that the guide's joins expect."""
    return (' ' if text.startswith(' ') else '') + patched(text, *pairs)


def over(base, key, *pairs):
    """The hook `key` of rung 14's words with `pairs` put in place: a text, or a function of (real, box_s, wait_s) whose text gets them."""
    value = base[key]
    if callable(value):
        return lambda real, box_s, wait_s: again(value(real, box_s, wait_s), *pairs)
    return again(value, *pairs)


def facts_of(panel_or_real):
    """(rung18 dict, the AuxKC's range facts) of a panel dict, or of the real dict that carries it."""
    panel = panel_or_real.get('panel_facts', panel_or_real)
    r = panel['rung18']
    return r, r['diff']['aux']


def aux_text(r, aux):
    """The collection in one sentence: its digest, size, bundle and where the loader puts it."""
    pa_start, pa_end, va_base, va_end = aux['aux']
    return (f'the AuxKC {r["auxkc"]["sha256"]} ({r["auxkc"]["bytes"]:,} bytes, one bundle, {", ".join(r["auxkc"]["bundles"])}), linked by kmutil against the guest\'s own BootKC, placed by the loader in guest RAM '
            f'at 0X{pa_start:X} to 0X{pa_end:X} ({pa_end - pa_start:#x} bytes of the 16 MiB reservation of probes/xnuboot.py AUXKC_SPAN), virtual range 0X{va_base:X} to 0X{va_end:X}')


def decides(real, box_s, wait_s):
    """Section 0's four decisions for this record: the box of 110 s, rung 14's guest and one collection more, the code that the kernel may run, what the guest can reach."""
    r, aux = facts_of(real)
    return (
        f"APPROVING THIS TEXT ALSO DECIDES FOUR THINGS. (1) D5''': A TIME BOX OF {BOX_S} s, the box of rung 14 (boot 36: the monitor ended the run at its box and the unit stayed up, OBSERVED once; section 0a), shorter than the "
        "300 s of the records of rungs 9 to 12 and than the 120 s of rungs 6 to 8, and 20 s longer than the 90 s of rung 13. The monitor's own stop timer ends the run 110 s after the guest's first instruction (the box counts "
        f"from there, after the monitor's prepare, and not from the carry or the MON CALL line: probes/xnuboot/clock_timer.c, xnuboot_watchdog, a file read on the host), so the page is expected about {BOX_S + 1} s after the MON CALL line "
        "(INFERRED: the TICKS of boots 27, 32, 33, 35 and 36 exceeded their boxes by 0.185 s, 0.65 s, 0.65 s, 0.65 s and 0.65 s), IF THE SURFACE DOES NOT RESTART FIRST: boot 34 restarted about 123 s after the first kernel text "
        "(OBSERVED once; section 0a), and boot 36's box of 110 s ended before that and the unit stayed up. AC power REQUIRED, one CPU loaded for up to 110 s after a carry of about two minutes, no temperature readout, and the "
        f"exposure sums of section 0b and section 4, which are for {BOX_S} s. "
        "(2) A GUEST THAT IS RUNG 14'S WITH ONE KERNEL COLLECTION ADDED. GUEST.DAT is rung 14's (rung 12's guest, which boot 34 ran, with the box of 110 s, which boot 36 ran) plus "
        f"{aux_text(r, aux)}. The builder finds exactly that against rung 14's own file (the collection's {len(aux['aux_chunks'])} chunk(s), the payload area {aux['moved']} chunks higher, a few words of four chunks: section 5d, WHAT IS NEW), "
        "holds what is left to the SHA-256 of rung 14's 348 rows and to rung 14's own comparison, and refuses any other difference (PANEL_MISMATCH). PIN.DAT (its label, M1RUN-ACKPANIC-Z-RUNG18, and the digests), "
        "PAYLOAD.MAN, README.TXT and PLAN.TXT are this record's own. "
        "(3) THE GUEST KERNEL MAY RUN CODE THAT IS NOT APPLE'S, AND THAT IS THE ONE NEW EXPOSURE. The collection holds the kext SnapHello (drivers/snap-hello, source in this repository, signed ad hoc): its start() logs the one line "
        f"`{HELLO_LINE} <build>` and calls registerService; it has no register access, no device and no thread (read in its source, a file and not a run). IF THE KERNEL ADMITS THE COLLECTION AND MATCHES THE KEXT, ITS CODE RUNS AT EL1 "
        "IN THE GUEST, UNDER THE MONITOR'S STAGE 2 (INFERRED from probes/xnuboot/stage2.c and the loader, never run with an AuxKC on the unit). Nothing in the monitor changes: the pair is the root-carry pair that ran in "
        "boots 28 and 32 to 36, and the monitor only counts the collection (compat/auxkc-observe.h, NOT RUN on the unit). That the kernel admits it, that nothing on the guest's side refuses it (a MAC policy such as AMFI) and "
        "that the stage-2 retype of its text under this monitor works are UNKNOWN: this boot is where they are tried. "
        "(4) WHAT THE GUEST CAN REACH is rung 12's: a guest RAM of 6,144 MiB at 0X880000000 with the preload, the RAM disk and now the collection inside it, the panel range, and the SEP ASC mailbox window at "
        "0X282600000 (0X9000 bytes), which the monitor serves and does not map. Nothing of the run writes to the stick but the Shell's marker file (section 0b): the runner reads it, and there is no host link. This approval is "
        "for that reach for up to the carry and the box.")


DECIDES = decides


def why_lines(real):
    """Section 0's paragraph for this record: why rung 18, the one addition, the prediction in a line and where the rest is."""
    r, aux = facts_of(real)
    return m1t.wrap(
        f'WHY RUNG 18. The next step of the project after the guest runs launchd is a code-bearing kernel extension of its own (the GPU driver), and its load path in this boot is UNKNOWN. Boot 37 (the operator\'s film '
        f'of rung 17\'s record) showed the kernel\'s consumer of an in-memory AuxKC run about {CALL_S} s after the MON CALL line, `KextLog: Loading FileSet KC(s)` and `deferred rematching count 0`, with no collection to '
        'consume (OBSERVED once). THIS RECORD CHANGES NOTHING BUT THAT: it gives the guest a one-kext collection, SnapHello, whose start() logs one line, and asks whether the line appears. The study that '
        'precedes it (files/hello-kext-study.md of the session) found, by reading the kernelcache, that nothing in the monitor, the loader format or the guest\'s boot blocks the load, and named what it could not '
        'rule out: the MAC policy that vets a kext at load (AMFI\'s hook was not located), the stage-2 retype of the collection\'s text under this monitor, and the daemon marking the bundle not loadable '
        f'(INFERRED, not run). THE BOX, THE MONITOR, THE REPORTER, THE RUNNER, THE PROFILE, THE ISC, THE COMMAND LINE AND THE GUEST BUT FOR THE COLLECTION ARE RUNG 14\'S. THE CLASSES, WHAT EACH ONE SAYS AND WHAT TO FILM '
        'are in section 5d, in the operator\'s words (INFERRED; nothing of this has run). This text names the collection '
        f'{r["auxkc"]["sha256"]}; another collection is another record.')


HAZARD_PAIRS = r17.HAZARD_PAIRS[:2]
RUNG_PAIRS = (*r17.RUNG_PAIRS[:3], ("this record is rung 14, the box of 110 s,", "this record is rung 18, rung 14's guest with the SnapHello AuxKC,"))
RAN_PAIRS = r17.RAN_PAIRS[:2]


def hazard(base):
    inner = over(base, 'hazard', *HAZARD_PAIRS)
    extra = (' THE GUEST KERNEL MAY RUN A KEXT THAT NOTHING HAS RUN BEFORE (the collection of section 0): a fault in it that reaches the guest\'s own handler is a kernel panic with the kext\'s name in its backtrace (a '
             'load success: section 5d); one that reaches the monitor first is its own stop (MON STOP S2_FAULT or UNDEF, with the PC, ESR and FAR on the page); a hang in it would show as no page at the wait of section 5 '
             '(FORCE OFF as before). The kext has no device access; what its load does to the guest is UNTRIED here (UNKNOWN), and this boot is where it is tried.')
    return lambda real, box_s, wait_s: inner(real, box_s, wait_s) + extra


def section_5d(panel, wait_s):
    """Section 5d of the record, the operator's words: tools/sp11_stick_bundle_panel_rung18d.py."""
    import sp11_stick_bundle_panel_rung18d as d
    return d.section_5d(panel, wait_s)


# ---- section 3c --------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def in_short(panel):
    """The summary of section 3c."""
    r = panel['rung18']
    aux = r['diff']['aux']
    return ('In short. This record is rung 18: rung 14\'s record (boot 36: section 0a) with ONE kernel collection added to the guest, the AuxKC of the SnapHello kext, which the loader hands to the guest kernel through the boot handoff '
            f'({len(aux["aux_chunks"])} chunk(s) of {aux["aux"][1] - aux["aux"][0]:#x} bytes in a 16 MiB reservation, the payload area 16 MiB higher, and a few words changed in four chunks: section 5d, WHAT IS NEW). The box, '
            f'the monitor, the pair and everything else of the guest are rung 14\'s. Before the guest runs, the carry takes about two minutes, as in boots 32 to 36: the runner\'s progress lines for 1.9 GB, a page that stands still for '
            'the sweep and the bounce, and the wrapper\'s digests, copy and verify. What it expects, what falsifies that, what to film and what counts as a result are in section 5d, in the operator\'s words; this section is the evidence for them.')


def intro(panel):
    """The introduction of section 3c: rung 14 is the run before; this record adds a collection to its guest."""
    box_s = panel['run']['box_s']
    return (f'Rung 14 is the run before this one: the panel as the console with the CPU-start stores acknowledged, let_panic, cpu_boot_timeout_secs=360, the guest profile quiet-rtc-acm-sep-xars (the root, the ISC, the SEP '
            f'preload and the `pnon` and xART services), the root-carry pair and a box of {box_s} s, record {RUNG14_RECORD[:8]}...{RUNG14_RECORD[-5:]}, boot 36 (section 0a: OBSERVED once); its approval is spent and this text neither '
            f'gives nor assumes another. This record is rung 18: its guest is rung 14\'s with a kernel collection added, its pair and its runner are rung 14\'s, and its box is {box_s} s (section 0). It is not decided: approving '
            'the SHA-256 of this record is that decision, and it covers ONE boot of this stick (section 5c, THIS APPROVAL COVERS ONE BOOT). SNAPMON.BIN and SNAPREP.BIN are rung 14\'s (SNAPMON-M1-ACK.BIN 6af26a84... and '
            'SNAPREP-M1-ACK.BIN 562b9b6e..., which ran in boots 28 and 32 to 36); GUEST.DAT, PIN.DAT (the label and the digests) and PAYLOAD.MAN, which lists them, are this record\'s own; REPORT.DAT is the staged all-zero buffer as before.')


def other_differences(panel):
    """The sentence of section 3c on what else differs: made from the builder's own comparison with rung 14's finished table (tools/sp11_stick_bundle_rung18.py compare)."""
    r = panel['rung18']
    c = r['diff']
    inner = c['inner']
    d = inner['diff']
    aux = c['aux']
    return (f'From rung 14\'s guest (GUEST.DAT {r18b.RUNG14_GUEST_BYTES:,} bytes, {c["count"][0]} chunks, the one that rung 14\'s record builds and that boot 36 ran) this one has the collection\'s {len(aux["aux_chunks"])} chunk(s) more '
            f'({c["count"][1]} chunks) and nothing else that the builder does not account for. The builder takes the collection\'s chunks out, moves the {aux["moved"]} chunks of the payload area back down by 16 MiB, puts the '
            'changed words of the boot handoff, PARAMS, the device tree and the page tables back (checking each against the others: the handoff and PARAMS must agree on the collection\'s range, and the page tables must hold '
            f'exactly the {aux["leaf_pages"]} leaf descriptors of its pages), holds the restored table of {c["count"][0]} rows to the SHA-256 of rung 14\'s ({c["table_sha256"][:8]}...) and the restored file to rung 14\'s '
            'size, gives the guest so restored to rung 14\'s own comparison (which puts the box back to 90 s and goes on to rung 13\'s, rung 12\'s and rung 11\'s: every other chunk by SHA-256, HANDOFF chunk 0 and the '
            f'device tree of {d["dt_bytes"][1]:,} bytes by their data, the SEP preload, the RAM disk of {d["medium"]["chunks"]} chunks, the GPT, the root and the ISC), and refuses any other difference (PANEL_MISMATCH). Rung '
            '12\'s own difference from rung 11\'s (the flags word 1050, 7 to 15, the xART service), rung 13\'s (the box, 300 to 90) and rung 14\'s (90 to 110) are section 0a\'s. The builder reads the medium back through '
            f'its chunks, holds it to the GPT (probes/bootmedia.py inspect), the root partition to the SHA-256 that the profile pins ({r18b.r12b.ROOT_SHA256[:8]}...) and the ISC partition to the image of rung 10\'s '
            f'record ({d["isc"]["sha256"][:8]}...). The table has {1024 - c["count"][1]} entries of its 1,024 to spare. GUEST.DAT is {r["guest_bytes"]:,} bytes, {r["guest_bytes"] - r18b.RUNG14_GUEST_BYTES:,} more than rung 14\'s, '
            'and has its own SHA-256 (docs/SP11-STICK-REAL.md section 2).')


def tell_text(panel):
    """The paragraph that tells this guest from rung 14's: its label, its digest, its size and chunk count."""
    r = panel['rung18']
    c = r['diff']
    return (f'TELLS IT APART FROM RUNG 14\'S (INFERRED until it runs): PIN label {r["label"]} (rung 14\'s: {r18b.RUNG14_LABEL}); INDEX=2 on the PAYLOAD LOADED line shows BYTES={r["guest_bytes"]} SHA={r["guest_sha16"]} (rung 14\'s: '
            f'{r18b.RUNG14_GUEST_BYTES} bytes, {r["guest_bytes"] - r18b.RUNG14_GUEST_BYTES:,} fewer; the panel\'s font draws 0 and 8 alike, so compare the other digits too); the SNAPMON STAGE=PIN_OK line shows CHUNKS={c["count"][1]} '
            f'(rung 14\'s: {c["count"][0]}) and the page\'s CHUNKS TOTAL, and MON IMAGE ... BOX_S={BOX_S} (rung 14\'s: {BOX_S}, the same); INDEX=0 and INDEX=1 are rung 14\'s (SHA=6AF26A840736A714 and 562B9B6EEAF97B87); INDEX=3\'s SHA '
            'is PIN.DAT\'s, which holds this record\'s own SHA-256: no record names it.')


def auxkc_paragraph(panel):
    """THE AUXKC: how the collection gets to the kernel and what is not known, in section 3c next to the guest's other parts."""
    r = panel['rung18']
    ak, aux = r['auxkc'], r['diff']['aux']
    pa_start, pa_end, va_base, va_end = aux['aux']
    return (f'THE AUXKC (EXPERIMENTAL; probes/xnuboot.py aux_collection_linked, probes/auxkc.py, tools/sp11_stick_bundle_auxkc.py). THE COLLECTION {ak["sha256"]} is a kmutil AuxKC ({ak["bytes"]:,} bytes, one bundle, '
            f'{", ".join(ak["bundles"])}) that the operator links on the Mac with sudo (kmutil drops kexts that are not root-owned), checks (the bundle list is exact; the explicit-load marking of the bundle, which hides its personality, '
            'is flipped by tools/auxkc-autoload.py if the check shows it) and pins (build/build-auxkc.py pin writes `<kc>.json`: the loader admits the collection as the kernel will, Mach-O, fixups, ordering and BootKC UUID). The builder reads '
            f'the file, holds its SHA-256 to --auxkc-sha256 and to the manifest, and refuses a build of this record without it and a collection without this record (AUXKC_REFUSED). HOW IT REACHES THE KERNEL (VERIFIED by a host build for the '
            f'loader\'s side; the kernel\'s side INFERRED from its code): the loader copies the collection\'s segments to 0X{pa_start:X}, the first of 16 MiB of guest RAM reserved after the monitor\'s data, and puts the payload area above it; '
            f'it does not relocate the collection: the kernel slides it and signs its pointers in place (the virtual range is 0X{va_base:X} to 0X{va_end:X}); the three handoff words name it. The monitor does not gate it: '
            'it counts (compat/auxkc-observe.h) and maps what the guest\'s tables say. WHAT IS NOT KNOWN (UNKNOWN until the film): whether the kernel admits the collection, whether its MAC policy (AMFI) accepts a third-party kext '
            'in this boot, whether the SPTM calls that retype its text are served by this monitor as they were on the A16, whether kernelmanagerd marks the bundle not loadable, and whether IOLog reaches the panel. THE KEXT and '
            'THE AIM (section 5d) have the steps and the lines.')


def extra_paragraphs(panel):
    """The paragraphs of section 3c that only these records have: rung 14's, with the guest told from rung 14's, and the paragraph of the AuxKC before the one that tells the guest apart."""
    paragraphs = list(r14.extra_paragraphs(panel))
    old = 'Against rung 11\'s guest the PARAMS chunk of this record differs in two words, 24 (the box, 300 to 110) and 1050 (the SEP model\'s service flags, 7 to 15); the builder compares it with rung 13\'s, which is the one that boot 35 ran, and that with rung 12\'s, which is the one that boot 34 ran.'
    hits = [i for i, text in enumerate(paragraphs) if old in ' '.join(text.split())]
    assert len(hits) == 1, 'the paragraph of rung 14 on the two words has changed under rung 18'
    paragraphs[hits[0]] = ('The PARAMS chunk of this record differs from rung 14\'s in six words, all of the collection (avail_start and the SEP preload\'s base, each 16 MiB higher, and the four words of the collection\'s '
                           'virtual and physical range); against rung 11\'s guest it differs in those and in two more, 24 (the box, 300 to 110) and 1050 (the SEP model\'s service flags, 7 to 15). The builder takes the '
                           'six back out, compares the chunk with rung 14\'s, which is the one that boot 36 ran, and that with rung 13\'s and rung 12\'s.')
    what, cannot, _ = paragraphs[-3:]
    paragraphs[-3:] = [again(what, ("compares the whole guest with rung 13's, which it compares with rung 12's and that with rung 11's (Other differences, above)",
                                    "compares the whole guest with rung 14's, which it compares with rung 13's, that with rung 12's and that with rung 11's (Other differences, above)")),
                       cannot, auxkc_paragraph(panel), tell_text(panel)]
    return tuple(paragraphs)


def expect_text(run):
    """The paragraph of section 3c that stands where rung 3's and 4's what-the-run-may-end-as is: the classes and the prediction are section 5d's, in the operator's words."""
    return again(r14.expect_text(run), ('class (iii) of rung 14 (section 5d)', 'class (iii) of the run of rung 18 (section 5d)'), ('none of it has been seen with a box of 110 s)', 'none of it has been seen with an AuxKC)'))


def label(panel, label_text):
    """The label paragraph of section 3c: rung 14's, with the labels of rungs 14, 13 and 12 said as the earlier ones."""
    return again(r14.label(panel, label_text), (f"(rung 13's label, {r14.r14b.RUNG13_LABEL}, and rung 12's,", f"(rung 14's label, {r18b.RUNG14_LABEL}, rung 13's, {r14.r14b.RUNG13_LABEL}, and rung 12's,"))


# ---- sections 4, 5 and 5c ------------------------------------------------------------------------------------------------------------------------------------------------------------
def step4(guest, label_text):
    """5c, step 4: rung 14's, with this guest's size and chunk count told from rung 14's."""
    added = guest['size'] - r18b.RUNG14_GUEST_BYTES
    return again(r14.step4(guest, label_text), (f"(rung 13's: {r14.r14b.RUNG13_GUEST_BYTES} bytes, the same size, SHA={r14.r14b.RUNG13_GUEST[:16].upper()};", f"(rung 14's: {r18b.RUNG14_GUEST_BYTES} bytes, {added:,} fewer, without the collection;"),
                 (f"(rung 13's record gave LABEL={r14.r14b.RUNG13_LABEL} CHUNKS={r14.r14b.RUNG13_CHUNK_COUNT};",
                  f"(rung 14's record gave LABEL={r18b.RUNG14_LABEL} CHUNKS={r18b.RUNG14_CHUNK_COUNT}, and the collection adds {guest['chunks'] - r18b.RUNG14_CHUNK_COUNT};"))


def guide_words(base):
    """The guide's PANEL entry of this record: rung 14's (`base`), with the words that this module says again."""
    paired = {'film': (("keep this one running to the end asked.", "keep this one running to the end asked. THE WINDOW THAT DECIDES THIS RECORD is the MON CALL line to 70 s after it (section 5d, THE FILM): keep the kernel's text in frame, sharp and steady, for all of it."),),
              'step7': (("A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 14 (section 5d, class (iii))", "A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 18 (the run: section 5d, class (iii))"),),
              'no_result': (("(a result of rung 14 all the same: section 5d, class (iii))", "(a result of rung 18 all the same: the run, section 5d, class (iii))"),)}
    carry = again(base['carry'], ("Boots 32 to 35 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record's file is the same size as boot 35's (1,933,128,512 bytes: one word of PARAMS, the box, differs)",
                                  "Boots 32 to 36 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record's file is larger than boot 36's by the collection (1,933,128,512 bytes in rung 14's)"))
    words = {**base, 'decides': decides, 'hazard': hazard(base), 'rung': again(base['rung'], *RUNG_PAIRS), 'why': why_lines, 'stand': stand_extra, 'stand_head': STAND_HEAD,
             'console': again(base['console'], *r17.CONSOLE_PAIRS), 'ran': again(base['ran'], *RAN_PAIRS), 'restart_c': again(base['restart_c'], *r17.RESTART_C_PAIRS),
             'restart': again(base['restart'], ("A RESULT OF RUNG 14 (section 5d, class (iii))", "A RESULT OF RUNG 18 (the run: section 5d, class (iii))")), 'carry': carry,
             'guest_gets': again(base['guest_gets'], ("ran in boots 28, 32, 33, 34 and 35, OBSERVED once each", "ran in boots 28, 32, 33, 34, 35 and 36, OBSERVED once each")),
             'ram_note': again(base['ram_note'], ("and boot 35 one for 90.65 s, OBSERVED once each)", "boot 35 one for 90.65 s and boot 36 one for its box of 110 s, OBSERVED once each)")), 'step4': step4}
    for key, pairs in paired.items():
        value = base[key]
        words[key] = (lambda v, p: (lambda real, box_s, wait_s: again(v(real, box_s, wait_s), *p)))(value, pairs) if callable(value) else again(value, *pairs)
    return words
