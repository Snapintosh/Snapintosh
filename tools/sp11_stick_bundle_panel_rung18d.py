# SPDX-License-Identifier: MIT
"""Section 5d of the record of rung 18 (docs/SP11-HELLO-KEXT.md), in the operator's words: what is new, the kext, the exposure, the aim, the carry, what to expect, what the record predicts and what falsifies it,
what to film, what the film and the page decide, what a panic looks like and what counts as a result. Rung 18 is rung 14's guest (the box of 110 s, rung 12's profile, the default root-carry pair) with one
kmutil-linked AuxKC, the SnapHello kext, handed to the guest kernel (tools/sp11_stick_bundle_rung18.py). It asks ONE new question of the film, whether the line `SNAPHELLO: start OK` appears in the window from
the MON CALL line to 70 s after it (boot 37's film, rung 17's record, showed the kernel's request for the AuxKC at about 51 s with no collection to consume); the RUN is read as rung 14's was (the box, the page,
the restart), so that the record's other classes are rung 14's own words relabelled. The words that are rung 14's are tools/sp11_stick_bundle_panel_rung14d.py's, called for this box. Evidence: EXPERIMENTAL,
hardware NOT RUN; every claim about what the kernel does with the collection is INFERRED from the 26A428 kernelcache and the public xnu source or UNKNOWN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung7d as d7  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung14d as d14  # noqa: E402
import sp11_stick_bundle_rung18 as r18b  # noqa: E402

patched_once = d14.patched_once
TICKS_HZ, AFTER_PAGE_S, times = d14.TICKS_HZ, d14.AFTER_PAGE_S, d14.times
HELLO_LINE = 'SNAPHELLO: start OK'
FIRST_S, LAST_S = 51, 70        # boot 37's `Loading FileSet KC(s)` came at about T0 + 51 s (OBSERVED once); the window of the film that decides this record ends at T0 + 70 s
RUNG14_RECORD = '1f2624e4...01bd4'     # rung 14's record (v2) of this tree, INFERRED to be the one that boot 36 ran (tools/sp11_stick_bundle_panel_rung17.py RUNG14_RECORD)
REFUSALS = ('`KextLog: AuxKC bundle org.snapintosh.driver.SnapHello marked as NOT loadable`', '`Kext org.snapintosh.driver.SnapHello is not loadable`', '`Failed to load kext org.snapintosh.driver.SnapHello (MAC policy error 0x...)`',
            '`is in exclude list`', '`start failed` or `failed to start`')
REJECTIONS = ('`An Aux KC has already been registered`', '`The Aux KC has no UUID`', '`Early boot AuxKC doesn\'t appear to be linked against the loaded BootKC`',
              '`KextLog: ERROR loading deferred AuxKC: PRELINK_INFO wasn\'t an OSDictionary`', '`KextLog: WARNING: did not find UUID in deferred Aux KC!`')


def heading(box_s):
    return (f'5d. Rung 18: the aim, what is new, the kext, the carry, what to film, what counts as a result (the box of {box_s} s, the SnapHello AuxKC, after boot 36\'s stop and boot 37\'s request for an AuxKC; '
            f'wait of {r9.CPU_WAIT_S} s)')


def new_text(panel):
    """WHAT IS NEW: rung 14's guest and one collection, the numbers of the builder's comparison."""
    r = panel['rung18']
    aux, ak = r['diff']['aux'], r['auxkc']
    pa_start, pa_end, va_base, va_end = aux['aux']
    added = r['guest_bytes'] - r18b.RUNG14_GUEST_BYTES
    return (f'WHAT IS NEW beyond rung 14 (record {RUNG14_RECORD}, boot 36: section 0a). GUEST.DAT has ONE kernel collection more: the AuxKC {ak["sha256"]} '
            f'({ak["bytes"]:,} bytes; one bundle, {", ".join(ak["bundles"])}), which kmutil linked against the guest\'s own BootKC. The loader puts it in guest RAM at 0X{pa_start:X} to 0X{pa_end:X} (the first {pa_end - pa_start:#x} bytes of its '
            f'16 MiB reservation: {len(aux["aux_chunks"])} chunk(s) of the file), for the virtual range 0X{va_base:X} to 0X{va_end:X} just above the primary collection, and writes three words into the boot handoff (+0X2D8 the '
            'base, +0X2E0 the Mach header, +0X2E8 the end) that the kernel reads in arm_vm_init: with the words zero it skips the collection, as in every earlier boot. THE BUILDER FINDS EXACTLY THIS AGAINST RUNG 14\'S OWN FILE and '
            f'refuses anything else (PANEL_MISMATCH): the collection\'s chunk(s); the payload area, the SEP preload and the RAM disk ({aux["moved"]} chunks), 16 MiB higher with their bytes unchanged; and four chunks that differ in a '
            f'few words (the boot handoff: avail_start twice and the three words above; PARAMS: avail_start, the SEP preload\'s base and the four words of the collection\'s virtual and physical range; the device tree: the '
            f'base of the SEP preload and of the RAM disk; the page tables: the {aux["leaf_pages"]} leaf descriptors of the collection\'s virtual pages, the page that holds its text without the execute-never bit). Taking '
            f'those out leaves rung 14\'s table to the SHA-256 ({r18b.RUNG14_TABLE_SHA256[:8]}..., {r18b.RUNG14_CHUNK_COUNT} rows) and rung 14\'s own comparison accepts the rest. EVERYTHING ELSE IS RUNG 14\'S, byte for byte: the '
            'monitor (053a239f..., inside SNAPMON-M1-ACK.BIN 6af26a84...), SNAPREP-M1-ACK.BIN 562b9b6e..., the runner (Q1N1-PAYLOAD.EFI af76e0bf...), the stores, let_panic, the acknowledge, the box (PARAMS word 24, 110), '
            f'the command line (cpu_boot_timeout_secs=360), the root, the ISC, the preload and the flags word 15. The file is {r["guest_bytes"]:,} bytes ({added:,} more than rung 14\'s: the collection and one table row for '
            f'each of its chunks) in {r["diff"]["count"][1]} chunks, with its own SHA-256 (it depends on the collection, which the operator links with sudo: the digest above is the one that this record names).')


def kext_text(panel):
    """THE KEXT: what SnapHello is, what its start() does and what it does not."""
    return ('THE KEXT. SnapHello (org.snapintosh.driver.SnapHello; source drivers/snap-hello/hello.cpp and Info.plist in this repository, built with the SDK\'s kernel headers for arm64e and signed ad hoc) is an IOService '
            'with one personality: IOProviderClass IOResources, IOResourceMatch IOKit, IOMatchCategory SnapHello, OSBundleRequired Root. IOResources is published when IOKit starts, so the personality is expected to '
            f'match as soon as the kernel\'s catalog holds it (INFERRED). Its start() calls IOService::start, logs `{HELLO_LINE} <build>` with IOLog and, tagged `(printf)`, with printf, and calls registerService: nothing '
            'else (the source is a file and its code a read, not a run). <build> is the first eight characters of the commit the kext was built from. It has no register access, no device, no thread, no allocation and no '
            'call outside the kernel\'s exported symbols (all of its undefined symbols are exported by the 26A428 kernel: a host check of the build). The kernel\'s own KextLog lines reach the panel through printf (boot 37: '
            'OBSERVED once); that IOLog reaches it for a third-party kext is not shown (UNKNOWN), which is why the line is printed both ways.')


def exposure_text(box_s):
    """THE EXPOSURE: rung 14's, and the one new thing, the kext's code."""
    return (f'THE EXPOSURE (INFERRED from the sources, read on the host). The guest, the box, the pair and the stores are rung 14\'s: one CPU is loaded for up to {box_s} s after the carry; the monitor stopped this '
            'guest at its box in boot 36 and the unit stayed up (OBSERVED once); the stick is read by the runner and written by nothing but the Shell\'s marker (section 0b). THE ONE NEW EXPOSURE IS THE KEXT\'S CODE: if the '
            'kernel admits the collection and loads the kext, about 99 KB of code that is ours and has never run on the unit executes at EL1 in the guest, under the monitor\'s stage 2, with no device access. What it can '
            'do is what any guest EL1 code can do: touch guest RAM, take a fault (the monitor stops the run or XNU\'s handler panics: THE RESULTS) or hang. That the SPTM model of the monitor grants '
            'execute to its pages, and that a stage-2 fault is not raised for them, are UNKNOWN: stage 2 maps the guest\'s RAM read-write and never execute (section 3c), and only a retype by the kernel through the '
            'SPTM calls the monitor serves makes a page executable (INFERRED from the sources; the loader\'s own tables have the one text page without the execute-never bit). The restart that ended boot 34 is not '
            'an exposure that this record creates (its cause is UNKNOWN); if it comes again the film shows it.')


def aim_text(panel, wait_s):
    """THE AIM: the one question, the steps the kernel takes, what each answer says, what it cannot show."""
    return (f'THE AIM. ONE question that one film answers: DOES THE LINE `{HELLO_LINE}` APPEAR, that is, does a code-bearing kext of ours, in an AuxKC that this monitor\'s loader hands to the stock guest kernel through the boot '
            f'handoff, load and start? Boot 37 (the operator\'s film of rung 17\'s record, the same guest under another monitor) showed the kernel\'s request for a kernel collection at about T0 + {FIRST_S} s, `KextLog: Loading FileSet '
            'KC(s)` and then `deferred rematching count 0`, with no collection to consume (OBSERVED once: frames read, the launchd stamp near 18.3 s). THE STEPS THE KERNEL TAKES (INFERRED from the 26A428 kernelcache and '
            'the public xnu source, a file and not a run; files/hello-kext-study.md): (1) arm_vm_init reads the three handoff words, slides the collection and signs its pointers; (2) the kernel keeps its '
            'prelink plist as a deferred collection if the BootKC UUID in it is the primary collection\'s; (3) the request `loadfilesetkc` adds its kexts, `KextLog: Adding kexts from in-memory AuxKC`; (4) the '
            'personalities go to the catalog and matching starts (`deferred rematching count N`); (5) the MAC policy vets the kext at load (AMFI\'s part was not found: UNKNOWN); (6) the kext\'s text pages are retyped '
            'through the SPTM calls that the monitor serves (UNKNOWN); (7) start() runs. kernelmanagerd, which does not activate collections in the BaseSystem (INFERRED from its strings), does not mark the bundle not loadable. '
            'EACH STEP CAN FAIL, AND THE FIRST LINE THAT IS MISSING NAMES IT (THE RESULTS). WHAT THE ANSWERS WOULD SAY (INFERRED; one boot decides nothing for good): the line, and a code-bearing kext of ours loads in the stock '
            'guest under this monitor with no change of the monitor, the loader\'s format or q1n1, which is what the GPU driver needs (the route is then 1 boot, not the 10 to 25 of an installed system); a refusal line '
            'names the lever (a policy, the daemon, the collection); no line at all, with the kernel\'s request seen, says that the collection was not taken (the handoff, the plist or the UUID). WHAT IT CANNOT SHOW (UNKNOWN): that a kext '
            'that touches a device would work (this one touches none); anything about the GPU; that the same holds when the collection comes from an installed system\'s Preboot; whether the guest goes on past its '
            'stop; and the monitor\'s own count of the collection\'s execute (the page prints no such counter).')


def carry_text(panel):
    """THE CARRY: rung 14's, with the narrative of boots 32 to 35 condensed (the record's size cap: their blocks are in the records of rungs 10 to 14) and the one word that it says of this record's file."""
    r = panel['rung18']
    added = r['guest_bytes'] - r18b.RUNG14_GUEST_BYTES
    text = d14.carry_text(panel)
    first, last = 'WHAT BOOT 32 SHOWED (OBSERVED once;', 'the carry is not a fixed number of seconds.'
    assert text.count(first) == 1 and text.count(last) == 1, 'the carry text of rung 14 has changed under rung 18'
    text = (text[:text.index(first)] + COMPACT_CARRY + text[text.index(last) + len(last):])
    return patched_once(text, ('the file is the size of boot 33\'s, boot 34\'s and boot 35\'s,', f'the file is {added:,} bytes larger than boot 36\'s (the collection),'),
                        ('this record changes one word of data in a file of boot 35\'s size, so a refusal would be new and is not expected.',
                         'this record adds one collection to a file of boot 36\'s size, so a refusal would be new and is not expected (a CHUNK_* or GUEST_* refusal would name the layout, which the builder holds to rung 14\'s).'))


COMPACT_CARRY = ('WHAT BOOTS 32 TO 35 SHOWED OF IT (OBSERVED once each; their blocks are in the records of rungs 10 to 14 and are not repeated here: the record\'s size cap): the READ lines on the panel from about 8 s of the film to about 52 s '
                 '(about 40 MiB/s), the HASH lines to about 60 s, the five `PAYLOAD LOADED` lines together, a stretch of about 12 s that the firmware\'s sweep and the bounce fill, the wrapper\'s `STAGE=GUEST_OK` (25.3 s from its entry in boot 32) '
                 'and `STAGE=COPIED`, `SNAPMON NEXT GIC STORES AFTER 8 S` and `SNAPMON MON CALL` at 110 to 111 s of the film (boots 32 and 33), the kernel\'s text from 109 s (boot 34, whose film has none of the wrapper\'s lines) and from about 120 s '
                 '(boot 35: text recognition and brightness only, INFERRED): the carry is not a fixed number of seconds.')


def expect_text(panel, wait_s):
    """WHAT TO EXPECT: the course of the run from the MON CALL line, and where this record expects its lines."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    return (f'WHAT TO EXPECT. The run is boot 36\'s up to the first launchd lines (rung 14\'s record: `hello, launchd` about 6 to 8 s after T0, `Early boot complete. Continuing system boot.` about 21 to 24 s, OBSERVED once '
            f'each, boots 34 and 35; INFERRED to be the same here). In boot 37\'s film `KextLog: kernelmanagerd is not active` repeated before the request, and `KextLog: Loading FileSet KC(s)` followed by `deferred rematching count 0` '
            f'came about T0 + {FIRST_S} s (OBSERVED once). THIS RECORD EXPECTS (INFERRED; none of it has been seen with a collection) the same lines at about the same time, with `KextLog: Adding kexts from in-memory '
            f'AuxKC` between them and, if the kext loads, `{HELLO_LINE} <build>` and the same line tagged `(printf)` within a second of the catalog\'s delivery, before or after `deferred rematching count` (the order is UNKNOWN; the count '
            f'is expected to be at least 1). The page is due at about T0 + {t["due"]} s as in boot 36 (WATCHDOG, PANIC=0), if nothing stops the run before.')


def predicts_text(panel, wait_s):
    """WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT: no outcome is predicted over another; a threshold for every falsifier."""
    box_s, t = panel['run']['box_s'], times(panel['run']['box_s'], wait_s)
    return ('WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT (INFERRED; no probabilities; nothing of this has run). The host study found no blocker in the kernel\'s code, the loader\'s format or the monitor, and four things it could not '
            'rule out (AMFI\'s hook, the SPTM retype under this monitor, kernelmanagerd\'s marking, the link by a kmutil that differs from the A16\'s), so no outcome of THE RESULTS is predicted over another. '
            f'FALSIFIERS of what the record assumes, each with its threshold: (1) NO `Loading FileSet KC(s)` LINE BY T0 + {LAST_S} s on a film that shows the kernel\'s text from T0 to T0 + {LAST_S} s (boot 37 had it at {FIRST_S} s): the guest does not '
            f'go as in boot 37, and the answer to the question is not asked (a RUN class, not a result for the kext); (2) `hello, launchd` NOT ON THE PANEL BY T0 + 15 s, or `Early boot complete.` NOT BY T0 + 40 s (boots 34, 35: 6 to 8 s, 21 to 24 s): the guest does not go as '
            f'in boots 34 to 36; (3) A WATCHDOG PAGE EARLIER THAN T0 + {box_s - 5} s, or with TICKS above {-(-int((box_s + d14.CLEAN_BOUND_S) * TICKS_HZ) // 10_000_000) * 10_000_000:,} (the box plus {d14.CLEAN_BOUND_S} s for the prepare and the clean): the box is not '
            f'counted as the record says; (4) THE CARRY LONGER THAN {d14.CARRY_LIMIT_S} s from the film\'s start to T0 (boots 32 to 36: 110 s to 120.4 s). THE LAST LINE OF THE LOG AND THE TIME OF ITS LAST CHANGE are a result in every '
            'class that has no panic text. NO LINE OF THIS RECORD IS A PROMISE: boot 35\'s `BootPolicy: assert: success` and `disk1: device is write locked.` lines were seen by text recognition only and are not asked for.')


def filming_text(panel, wait_s):
    """THE FILM: rung 14's film, and the window that decides this record."""
    return (f'THE FILM is rung 14\'s (boot 36\'s), from the Shell\'s countdown through THE CARRY to {AFTER_PAGE_S} s after the page (step 2 of section 5c), with ONE window that decides this record: FROM THE MON CALL LINE TO '
            f'T0 + {LAST_S} s (the kernel\'s text, where the AuxKC lines are expected at about T0 + {FIRST_S} s). In that window the kernel\'s log scrolls, and a line that stays on the panel for less than the camera\'s frame '
            f'time is not on the film: film at 60 frames a second if the camera can, 30 at least; with a second camera or phone, film the TOP-LEFT quarter of the panel close up (the console\'s cells are 8 x 16 pixels, 120 '
            'rows of 360 columns), held steady, with focus and exposure locked, in a dim room, from T0 to T0 + 70 s and on. Say the time of day aloud at the start. Read the window frame by frame (the coordinator does; the '
            f'operator is not asked to). The film of the page and of the {AFTER_PAGE_S} s after it is asked as before (boot 36\'s film ended 35 s after its page; the question of the restart is not this record\'s). A film '
            f'that lacks T0 to T0 + {LAST_S} s, or in which the kernel\'s text is not legible, is NOT READ (THE RESULTS).')


def decides_text(panel, wait_s):
    """WHAT THE FILM AND THE PAGE DECIDE: the kext's outcome from the window, the run's class from the page and the film."""
    return ('WHAT THE FILM AND THE PAGE DECIDE. TWO THINGS ARE READ FROM EVERY FILM, and the second is as rung 14\'s: (1) THE KEXT, from the window of T0 to T0 + 70 s: the first outcome below (KEXT STARTED ... NOT READ) that fits; (2) THE RUN, '
            'from the film and the page: the first class of RUNG 18 RUN below that fits. Rung 14\'s boot 36 (the page and no restart to the end of its film, INFERRED from the coordinator\'s summary) is the comparison for the '
            'run; boot 37 for the kernel\'s lines. A panic, a stop or a restart before T0 + 51 s means that the kext question was not asked, whatever the kext is; one after the kext\'s outcome is read does not change it.')


def panic_text():
    """WHAT A PANIC LOOKS LIKE: rung 14's, and what a panic in the kext adds."""
    return patched_once(d14.panic_text(), ('the class is RUNG 14 (ii).', 'the class is RUNG 18 RUN (ii), and a panic text that names SnapHello in its backtrace is STOPPED IN THE KEXT (the kext\'s outcomes, below): the kext loaded and ran.'))


def kext_paragraphs(panel, run, wait_s):
    """The outcomes of THE KEXT, one paragraph each, read in this order from the window: the first that fits is the film's."""
    ak = panel['rung18']['auxkc']
    return (
        f'THE KEXT: read the window of T0 to T0 + {LAST_S} s in this order; the first outcome that fits is the film\'s, and its first line (the one that is there, or the one that is missing) is the result.',
        f'KEXT STARTED: the line `{HELLO_LINE} <build>` (with or without `(printf)`) is on the panel. THE RESULT is the line, its film second after T0, the lines around it (`KextLog: Adding kexts from in-memory AuxKC`, `deferred '
        'rematching count N`) and whether the guest went on without a panic. It says (INFERRED; one boot) that the AuxKC route loads a code-bearing kext of ours in the stock guest under this monitor, that the MAC '
        'policy accepted it and that the SPTM retype of its text worked: the load path for the GPU driver is settled for this boot, and nothing more (the kext touches no device). If both forms are on the panel, '
        'IOLog reaches it; if only the `(printf)` form is, it does not (UNKNOWN until read).',
        'STOPPED IN THE KEXT: a kernel panic whose backtrace names SnapHello, or MON STOP S2_FAULT or UNDEF with a PC inside the collection\'s virtual range (the PC, ESR and FAR are on the page; the range is in WHAT IS NEW). The kext '
        'was loaded and its code ran or was fetched: this is a load success and a fault of the kext or of the stage-2 permission of its text (UNKNOWN which: S2_FAULT with the PC at the collection\'s first text '
        'page and an instruction-fetch syndrome in ESR_EL2 is the retype). THE RESULT is the page and the lines before it.',
        'KEXT REFUSED: before or instead of the kext\'s line the panel shows a refusal that names the bundle: ' + ', '.join(REFUSALS) + ', or one that names a policy (AMFI, `code signature`, `trust`) near it. THE RESULT is the exact '
        'line and its film second. It says which lever is next: a policy (a decision of its own, not made here), the daemon\'s marking (the boot argument that keeps kernelmanagerd from building a collection at boot, '
        'INFERRED from its strings), or the kext.',
        'COLLECTION REJECTED: the kernel\'s own errors about the collection, ' + ', '.join(REJECTIONS) + ': the handoff words were read and the collection was not taken. THE RESULT is the line. The collection was linked against '
        'another BootKC, or the plist is wrong; the host pin should have caught both, and a second boot is not asked before the cause is found on the host.',
        'ADMITTED, NOT STARTED: `KextLog: Adding kexts from in-memory AuxKC` is on the panel, and neither the kext\'s line nor a refusal, a rejection or a stop follows it by T0 + 70 s. The personality did not match or was not '
        'published (the explicit-load marking, which the operator\'s link step checks, or the matching category), or the line did not reach the panel. THE RESULT is the lines around the gap; IOLog not reaching the panel is '
        'the cheap reading (UNKNOWN).',
        f'NOT TAKEN: `KextLog: Loading FileSet KC(s)` is on the panel at about T0 + {FIRST_S} s, as in boot 37, and `Adding kexts from in-memory AuxKC` is not: the kernel did not register the collection (the three handoff words '
        'were not read, or the plist was not parsed). THE RESULT is that pair of lines, and the cause is on the host: the handoff words of GUEST.DAT against the loader\'s (the builder\'s comparison held them).',
        f'NO REQUEST: no `Loading FileSet KC(s)` line by T0 + {LAST_S} s although the kernel\'s text is legible to that time: the guest did not reach kernelmanagerd\'s request (falsifier 1 above); the RUN class says why. '
        f'NOT READ: the window T0 to T0 + {LAST_S} s is not on any film, or the kernel\'s text in it is not legible: NOT A RESULT for the kext, and the boot is not repeated for it before the coordinator has looked for '
        f'a better film (the collection {ak["sha256"][:16]}... and the files stay).')


def run_paragraphs(panel, run, wait_s):
    """The classes of THE RUN: rung 14's, relabelled (CARRY STOPPED, (ii) PANIC OR OTHER STOP, (iii) RESTART WITH NO PAGE, (iv) PAGE, THEN RESTART, (i) PAGE, NO RESTART, (v) ANYTHING ELSE)."""
    old = d14.results_paragraphs(panel, run, wait_s)
    paragraphs = tuple(text.replace('RUNG 14 ', 'RUNG 18 RUN ') for text in old[1:])
    stale = 'one word of data in a file of boot 35\'s size'
    assert sum(stale in text for text in paragraphs) == 1, 'the classes of rung 14 have changed under rung 18'
    return tuple(text.replace(stale, 'a collection added to a file of boot 36\'s size') for text in paragraphs)


def results_head(panel, run, wait_s):
    t = times(run['box_s'], wait_s)
    return (f'THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside this record\'s. The carry is read first, then the panel, then the page. THE AIM OF THIS RUNG IS ONE ANSWER, THE KEXT\'S OUTCOME, from the window '
            f'of T0 to T0 + {LAST_S} s (T0 is the MON CALL line, or, if it is not on the film, the first frame in which the panel is cleared and shows the kernel\'s text); the classes of THE RUN after it are rung 14\'s: the '
            f'page is due at about T0 + {t["due"]} s and the wait of step 5 for it ends at T0 + {t["wait"]} s, and CARRY STOPPED says that the guest never ran (and so that the kext question was not asked).')


def results_paragraphs(panel, run, wait_s):
    return (results_head(panel, run, wait_s), *kext_paragraphs(panel, run, wait_s), 'THE RUN, after the kext\'s outcome:', *run_paragraphs(panel, run, wait_s))


def section_5d(panel, wait_s):
    """Section 5d of the record of rung 18, after 5c, in the operator's words. `wait_s` is the silence rule's wait for the box (the guide's silence_s)."""
    box_s = panel['run']['box_s']
    texts = (new_text(panel), d14.fixed_text(panel), kext_text(panel), exposure_text(box_s), aim_text(panel, wait_s), carry_text(panel), expect_text(panel, wait_s), predicts_text(panel, wait_s),
             filming_text(panel, wait_s), d7.page_text(), decides_text(panel, wait_s), panic_text(), *results_paragraphs(panel, panel['run'], wait_s))
    return (heading(box_s), *(line for text in texts for line in m1t.wrap(text, 3, 6)))
