# SPDX-License-Identifier: MIT
"""Rung 17 of the monitor entry run (docs/SP11-EVIDENCE-RING.md section 6): rung 12's guest, byte for byte, under the EVIDENCE-RING MONITOR PAIR, with the box of 300 s. Boot 34 ran rung 12's record (7f57bebf...aece3):
the Surface restarted itself about 123 s after the first kernel text with no report page, and nothing of the monitor's own state survived to say why. Boots 35 and 36 (rung 13's and rung 14's records, boxes of 90 s
and 110 s) were ended by the monitor and the unit stayed up. The monitor of this record is built with -DSNAP_EVIDENCE_RING=1 (compat/evidence-ring.h, probes/xnuboot/evidence.c): while the guest runs it writes a
64 KiB ring of samples into the tail of its work area, so that a later Shell boot may read the guest's last moments from DRAM if DRAM survived (UNKNOWN). The words of this record are rung 14's (which are rung 13's and
rung 12's: the guest is rung 12's, so what they say of the guest holds) with the box and the monitor said again; `patched` asserts that a sentence of rung 14's that is kept with a change is in rung 14's words
exactly once, so that a change of those words cannot go unnoticed here. The words of the ring, of the extraction and of the classes are tools/sp11_stick_bundle_panel_rung17d.py's. The key of the guide's table
PANEL is `console+cpu_boot_timeout_secs=360+let_panic+j700ap-26A428-m1-quiet-rtc-acm-sep-xars+isc+ring` (tools/sp11_stick_bundle_panel_rungs.py KEY17).

Evidence: EXPERIMENTAL, hardware NOT RUN. Boot 36's block is the coordinator's summary, OBSERVED once; why the Surface restarted in boot 34 is UNKNOWN; whether DRAM keeps the ring across any restart is UNKNOWN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung10 as r10  # noqa: E402
import sp11_stick_bundle_panel_rung13 as r13  # noqa: E402
import sp11_stick_bundle_panel_rung14 as r14  # noqa: E402
import sp11_stick_bundle_rung17 as r17b  # noqa: E402

NUMBER = 17
PROFILE = ch.RUNG12_PROFILE
BOX_S = ch.RUNG17_BOX_S
patched = r9.patched
RUNG14_RECORD = '1f2624e4e74003fc842c8a5bf59e6a3884a9ea8180b354ae4692403006c01bd4'      # the SHA-256 of rung 14's record (v2) of this tree, INFERRED to be the one that boot 36 ran
BOOT36_RECORD = f'{RUNG14_RECORD[:8]}...{RUNG14_RECORD[-5:]}'
BOOT34_RECORD = r14.r14b.r13b.RUNG12_RECORD
STAND_HEAD = '0a. Where things stand (boots 20, 21, 23 to 28 and 32 to 36; one unit, one boot each; OBSERVED unless INFERRED)'
HEADER = patched(r14.HEADER, ('(rung 14: the box of 110 s,', f'(rung 17: the box of {BOX_S} s,'), ('the root-carry pair, stock kernel', 'the evidence-ring pair, stock kernel'))
VERDICTS = (*r14.VERDICTS, 'STOP BY THE MONITOR, UNIT STAYED UP')
RING_INNER = r17b.RING_XNUBOOT_SHA256
OLD_INNER = '053a239f963e99df6ba6b77a05b4e0622e49bbb5101b58405a7c12525fa818ac'
DEFAULT_PAIR_TEXT = 'SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN 562b9b6e..., the monitor inside 053a239f...'
RING_PAIR_TEXT = f'SNAPMON-M1-ACK.BIN {r17b.RING_MONITOR_SHA256[:8]}... (450,191 bytes) and SNAPREP-M1-ACK.BIN {r17b.RING_REPORTER_SHA256[:8]}... (58,634 bytes, unchanged), the monitor inside {RING_INNER[:8]}... (319,119 bytes)'


def keyed_lines(block, what):
    """The paragraphs of section 0a that are one run's result: rung 14's rules (ASCII, a label in every paragraph, never the word that the project keeps for what an independent run showed), with the verdicts of
    this record's (rung 14's and boot 36's). AssertionError for a verdict that this record is not for."""
    assert block['verdict'] in VERDICTS, f'the verdict of {what} is not one that rung 17 is the record for'
    for paragraph in block['words']:
        assert paragraph.isascii() and r9.pp.NEVER not in paragraph, 'a paragraph of a keyed block is not ASCII or uses the word that M1 records never use'
        assert any(label in paragraph for label in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT RUN')), 'a paragraph of a keyed block has no label'
    head = f'{what} (record {block["record"]}, {block["boot"]}; one unit, one boot; the operator\'s film, read by the coordinator): {what.upper()} {block["verdict"]}.'
    return (*m1t.wrap(head), *(line for paragraph in block['words'] for line in m1t.wrap(paragraph)))


# Boot 36 ran rung 14's record (box 110 s). Only the coordinator's one-line summary is in this text: the page's values, the film's length after the page and whether the unit restarted later were not read for it.
RUNG14 = dict(record=BOOT36_RECORD, boot='boot 36', verdict='STOP BY THE MONITOR, UNIT STAYED UP', words=(
    'THE MONITOR ENDED THE RUN AT ITS BOX AND THE UNIT STAYED UP, PAST THE POINT WHERE BOOT 34 RESTARTED (OBSERVED once; plan M1RUN-ACKPANIC-Z-RUNG14, box 110 s; the operator\'s film and a photograph of the page, '
    'which the coordinator read by eye). The page: MON STOP WATCHDOG PC=0XFFFFFE000C22B408 A=0X82000007, EXIT SPSR=0X60400204, TICKS=2124557830 (110.65 s: 0.65 s over the box, as boots 32, 33 and 35), '
    'TRAPS=10999142 STEPS=651997 CALLS=647378 IRQS=29269, PANIC=0 (the panel\'s font draws 0 and 8 alike). The photograph shows q1n1\'s UPTIME 213 s (OBSERVED), about 165 s after the MON CALL line (INFERRED: that line '
    'was not found on the film). Other page fields and the film times of the film report are text recognition and brightness only (INFERRED) and are not used here.',
    'WHAT IT SHOWS (INFERRED; one boot): the film (270.7 s) shows the page from about 225 s to its end, with no blank and no restart. The unit stayed up with the page on the panel to UPTIME 213 s, about 40 s past '
    'boot 34\'s restart (call + about 123 s), so a restart at a fixed time after the call that a stopped guest would also get is excluded by this boot. The SPSR '
    'is EL1t with IRQ, FIQ and SError open and the PC is the instruction after a `genter` in an SPTM call stub (x16 = 2, MAP_PAGE; INFERRED from the kernelcache, runtime address = file address): the guest '
    'was running, not idle and not in a panic spin.',
    'UNKNOWN: whether the restart of boot 34 needs the guest to run past about 123 s, what restarted it, the exact time of the MON CALL line and the stick after boot 36.',))
def patched_words(word, pair):
    """`word` with the pair put in place if it has the old text (the pair is held to exactly one word below)."""
    return word.replace(*pair)


RUNG10 = dict(record='098da579...b098a', boot='boot 32', verdict='SILENT WAIT', words=(
    'THE STOCK KERNEL MOUNTED THE ROOT AND THE ISC, LAUNCHD RAN ITS BOOT TASKS TO rc.cdrom, AND THE LOG THEN STOOD STILL TO THE END OF THE FILM (OBSERVED once; one camera, 301 s, ending 190 s into the call: the page was not on it). '
    'Film times: `SNAPMON MON CALL` at 111 s; `hello, launchd` at 00:00:04.29 of launchd\'s clock; `disk1: device is write locked.` SEVEN TIMES from 171.0 s to 173.0 s and nothing else. The page, one photograph (OBSERVED once): '
    '`MON STOP WATCHDOG`, TICKS=5772490110 (300.65 s), `PANIC=0`, `CHUNKS TOTAL=347`. WHY IT STOOD STILL (INFERRED; the host\'s read of the BaseSystem and kernelcache, a file and not a run): bs-early-tasks waits without '
    'a timeout for the endpoint `sep-endpoint,pnon`; rung 11 gave it one.',))
RUNG11 = dict(record='28d7822a...b8f30', boot='boot 33', verdict='SEP PANIC', words=(
    'THE GUEST PASSED bs-early-tasks, RAN ITS BOOT TASKS AND STARTED ITS DAEMONS, AND PANICKED 74 s AFTER THE MON CALL LINE (OBSERVED once; the coordinator\'s reading of one camera\'s film of 421.9 s, BLURRY where said): '
    '`Timed out waiting 15000000000 ns for endpoint 0x7?617273` (the tag `xars` is 0x78617273, so the unreadable digit would be 8: INFERRED) and a nested panic, `REQUIRE fail: !booted` in AppleSEPUserClient::'
    'DispatchUserClientLynxGetCPSN, with the SEP extensions in its backtrace. The page at the box\'s end: `MON STOP WATCHDOG`, TICKS=5772532003 (300.65 s), `PANIC=12`, EXIT SPSR=0X604003C5 (all interrupts masked: '
    'INFERRED a guest that spun in its panic). NOT READ (UNKNOWN): the first line of the panic screen, the process that made the call, and any write-locked line. Rung 12 added the xART service that the endpoint needs.',))
BOOT35_TRIM = (" The film shows the guest as in boot 34, about 11 s later (INFERRED: the kernel's text began at about 120 s of this film, 109.27 s in boot 34; text recognition and brightness, no frame read by eye); "
               "the MON CALL line was not found on the film, and its time, about 119.8 s, is INFERRED from the page's time and TICKS.", " The MON CALL line was not found on the film (INFERRED time: about 119.8 s of it).")
BOOT35_OPEN = ("So boot 35 does NOT rule out a restart a fixed time after the call; boots 32 and 33 (a page to UPTIME about 350 s, no restart) exclude a bound on q1n1's UPTIME alone. The cause of boot 34's restart, the exact time of its MON CALL line and the state of the stick after boot 35 are UNKNOWN. This record's box of 110 s asks the first (section 5d).",
               "So boot 35 left a restart a fixed time after the call open, which boot 36 closed (below). The cause of boot 34's restart, the exact time of its MON CALL line and the stick after boot 35 are UNKNOWN.")
BOOT35_PAGE = ("PANIC=0 UNDEF=0 ABORTS=0, MMIORD=4738 MMIOWR=10 UARTTX=0, GIC RESTORE CLEAN=YES (the panel's font draws 0 and 8 alike: PC, A, SPSR, TICKS, TRAPS, STEPS, CALLS, IRQS and PANIC are read from the photographs; ABORTS, UNDEF, MMIORD, MMIOWR and UARTTX come from the film report's text recognition and were not read by eye). The guest's last launchd stamp was about 00:00:18.7 (INFERRED: text recognition); `BootPolicy: assert: success` and `disk1: device is write locked.` lines were on the panel (INFERRED: text recognition; none of them is promised by any record), and no panic text, no `Timed out waiting` and no `GetCPSN` line was seen.",
               "PANIC=0, GIC RESTORE CLEAN=YES (the panel's font draws 0 and 8 alike; read from the photographs). The guest's last launchd stamp was about 00:00:18.7 (INFERRED: text recognition), with no panic text, no `Timed out waiting` and no `GetCPSN` line seen.")
BLOCKS = {**r14.BLOCKS, 'Rung 10': RUNG10, 'Rung 11': RUNG11, 'Rung 13': dict(r14.RUNG13, words=tuple(
    patched_words(patched_words(patched_words(word, BOOT35_OPEN), BOOT35_TRIM), BOOT35_PAGE) for word in r14.RUNG13['words'])),
          'Rung 14': RUNG14}
assert sum(BOOT35_PAGE[0] in word for word in r14.RUNG13['words']) == 1, 'boot 35\'s page sentence of rung 14\'s words has changed under rung 17'
assert sum(BOOT35_OPEN[0] in word for word in r14.RUNG13['words']) == 1, 'boot 35\'s block of rung 14\'s words has changed under rung 17'
assert sum(BOOT35_TRIM[0] in word for word in r14.RUNG13['words']) == 1, 'boot 35\'s film sentence of rung 14\'s words has changed under rung 17'


OLD_PLAIN_NOTE = ('Boots 20, 21 and 23 (the plain monitor; records 31e5d4c2...a802, 1ad122b3...fc3b and 749361cf...a1a7): boot 20 ran its 5 s box and ended as MON STOP WATCHDOG; boot 21 ran the panel as the kernel\'s console and '
                  'stopped after 2.044 s at the kernel\'s first CPU-start write (INFERRED), and boot 23 added cpus=1 (OBSERVED once each). Their full blocks are in those records and are not repeated here (the record\'s size cap).')


def stand_extra(real):
    """The paragraphs that section 0a gets after boot 20's: rung 14's, with the keyed block of boot 36 after boot 35's."""
    lines = r10.stand_extra(real)
    at = next(i for i, line in enumerate(lines) if line.startswith('   Rung 8 (record'))
    stick = next(i for i, line in enumerate(lines) if line.startswith('   The stick after boots'))
    return (*m1t.wrap(OLD_PLAIN_NOTE), *m1t.wrap(r13.OLD_BLOCKS_NOTE), *(line for name, block in BLOCKS.items() for line in keyed_lines(block, name)), *lines[at:stick], *m1t.wrap(r14.STICK_NOTE))


def __getattr__(name):
    """A hook or a constant that this module does not say again is rung 14's (and then rung 13's, rung 12's and the older rungs')."""
    if name.startswith('__'):
        raise AttributeError(name)
    return getattr(r14, name)


def again(text, *pairs):
    """`text` with `pairs` put in place once each (AssertionError unless `old` is in it exactly once), keeping the leading space that the guide's joins expect."""
    return (' ' if text.startswith(' ') else '') + patched(text, *pairs)


# ---- section 0 ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def decides(real, box_s, wait_s):
    """Section 0's four decisions for this record: the box of 300 s, rung 12's guest, the new monitor pair with the evidence ring, what the guest can reach."""
    ring = real['panel_facts']['ring']
    return (
        f"(1) D5''': A TIME BOX OF {BOX_S} s, the box of the records of rungs 9 to 12 (boots 28, 32, 33 and 34), longer than the 120 s of rungs 6 to 8, the 90 s of rung 13 (boot 35) and the 110 s of rung 14 (boot 36). The "
        "monitor's own stop timer ends the run 300 s after the guest's first instruction (the box counts from there, after the monitor's prepare, and not from the carry or the MON CALL line: probes/xnuboot/clock_timer.c, "
        "xnuboot_watchdog, a file read on the host), so the page is expected about 301 s after the MON CALL line (INFERRED: the TICKS of boots 27, 32, 33 and 35 exceeded their boxes by 0.185 s, 0.65 s, 0.65 s and 0.65 s), "
        "IF THE SURFACE DOES NOT RESTART FIRST. Boot 34 ran this very box with rung 12's record, and the Surface restarted itself about 123 s after the first kernel text (OBSERVED once; about 123 s after the MON CALL line is "
        "INFERRED, the line was not on the film: section 0a); boots 35 and 36, with boxes of 90 s and 110 s, were ended by the monitor and the unit stayed up (OBSERVED once each). THE RESTART MAY COME AGAIN (INFERRED "
        "from one boot), and then no page comes: this record is built for it (the ring and section 5d). AC power REQUIRED, one CPU loaded for up to 300 s after a carry of about two minutes, no temperature readout, and the "
        "exposure sums of section 0b and section 4, which are for 300 s. "
        "(2) A GUEST THAT IS RUNG 12'S, BYTE FOR BYTE. GUEST.DAT is rung 12's (the one that boot 34 ran: rung 11's guest with the SEP model's service flags 15, which adds the xART service to `pnon`): the same 348 chunks in the "
        "same places, the same box in PARAMS word 24 (300), and the SHA-256 of rung 12's file, 8e25966e...adb58 (the builder holds the finished table to the SHA-256 of rung 12's rows and the finished file to rung 12's digest, "
        "and refuses any difference). PIN.DAT (its label, M1RUN-ACKPANIC-Z-RUNG17, and the digests), PAYLOAD.MAN, README.TXT and PLAN.TXT are this record's own. "
        f"(3) THE MONITOR CHANGES, AND IT IS THE ONLY CHANGE: {RING_PAIR_TEXT}, in place of {DEFAULT_PAIR_TEXT} (the monitor inside the new one is 1,728 bytes longer), with the runner Q1N1-PAYLOAD.EFI af76e0bf... named "
        "again and unchanged. The monitor of this record is built with -DSNAP_EVIDENCE_RING=1: IT HAS A NEW EL2 CODE PATH, THE EVIDENCE RING, THAT HAS NEVER RUN ON THE SURFACE OR ON ANY UNIT (NOT RUN; run on the host as a model "
        f"only; section 5d, WHAT IS NEW). IT STORES a 64 KiB ring ({ring['entries']} samples of 128 bytes after a 4 KiB header) in the last 64 KiB of the monitor's work area, 0X{ring['address']:X} to 0X{ring['address'] + ring['bytes']:X} "
        f"(work_base 0X{ring['work_base']:X} + work_size 0X{ring['work_size']:X} - 0X{ring['bytes']:X}, recomputed from this guest's PARAMS), once per {ring['interval_ms']} ms on CPU 0's EL2 timer tick, each sample about 300 EL2 "
        "instructions, 2 DC CIVAC and 1 DSB SY (INFERRED from the disassembly; not measured). It is RAM that the ram class already names (the work area) and that the placement of section 2 contains: NO STORE CLASS IS "
        "ADDED, PIN.DAT authorised_stores stays 7, and no register, system-register class or PARAMS word is new (INFERRED from the sources and the census, a file and not a run). With the ring's gate off the build is "
        "byte for byte the old monitor (053a239f..., a file comparison on the host), so THIS BOOT IS A DIFFERENT EXPERIMENT from boots 34 to 36 only by the gate's code: the timer ticks at least every 250 ms and the page's "
        "timer counters change (compare none with theirs). An independent review (host only) found no blocker and one major finding, of the gate-on code and unreachable with this placement; its fixes are in the build (section 5d). "
        "(4) WHAT THE GUEST CAN REACH is rung 12's: a guest RAM of 6,144 MiB at 0X880000000 with the preload and the RAM disk inside it, the panel range, and the SEP ASC mailbox window at 0X282600000 (0X9000 bytes), which "
        "the monitor serves and does not map; the ring is in the work area, which stage 2 maps to the guest read-only (INFERRED from probes/xnuboot/stage2.c, never run), the same exposure as the monitor's tables. "
        "Nothing of the run writes to the stick but the Shell's marker file (section 0b): the runner reads it, and there is no host link. After the run, in ANOTHER Shell session that this approval does not "
        "cover as a boot, the operator types the commands of section 5d, THE EXTRACT, which write SP11\\EVID1H.TXT and SP11\\EVID1.TXT to the stick: those are the Shell's own writes, and the only ones; this "
        "approval is for that reach for up to the carry and the box.")


DECIDES = decides


def why_lines(real):
    """Section 0's paragraph for this record: why rung 17, the one change, the prediction in a line and where the rest is."""
    return m1t.wrap(
        f'WHY RUNG 17. Boot 34 (rung 12, record {BOOT34_RECORD[:8]}...{BOOT34_RECORD[-5:]}, box 300 s) ran the guest to launchd\'s daemons, and the Surface restarted itself about 123 s after the first kernel text with no report page; '
        f'nothing of the monitor\'s own state survived to say why. Boots 35 and 36 (rungs 13 and 14, boxes 90 s and 110 s, record {BOOT36_RECORD} for the second) ended with the monitor\'s own stop and the unit stayed up, '
        'to about 40 s past boot 34\'s restart point in boot 36, so a restart at a fixed time after the call that a stopped guest would also get is excluded, and one that needs the guest to run past about 123 s is NOT ruled out (INFERRED, one boot). WHAT RESTARTED THE SURFACE IS UNKNOWN. THIS RECORD CHANGES NOTHING OF THE GUEST: it '
        'runs rung 12\'s guest, with rung 12\'s box of 300 s, under a monitor that records, while the guest runs, its guest PC, link register, stack pointer, stop timer and counters every 250 ms into the last 64 KiB of '
        'its work area (the evidence ring: section 5d). If the Surface restarts again, the film cannot say what the guest was doing; the ring might, IF DRAM KEEPS IT ACROSS THE RESTART, WHICH IS UNKNOWN, and IF the '
        'operator can reach the UEFI Shell before anything else uses that memory, which is UNKNOWN too (section 5d, THE EXTRACT). THE FILM STAYS THE PRIMARY EVIDENCE; THE RING IS A BONUS, AND ITS RESULT, WHATEVER IT IS, '
        'IS A MEASUREMENT OF DRAM RETENTION. THE REPORTER, THE RUNNER, THE PROFILE, THE ISC, THE PRELOAD, THE COMMAND LINE (cpu_boot_timeout_secs=360: its CPU-start panic, about 362 s after the call, is 62 s outside the box) '
        'AND THE GUEST ARE RUNG 12\'S. THE CLASSES, WHAT EACH ONE SAYS, WHAT TO FILM AND WHAT TO DO AFTER THE RUN are in section 5d, in the operator\'s words (INFERRED; nothing of this has run).')


def over(base, key, *pairs):
    """The hook `key` of rung 14's words with `pairs` put in place: a text, or a function of (real, box_s, wait_s) whose text gets them."""
    value = base[key]
    if callable(value):
        return lambda real, box_s, wait_s: again(value(real, box_s, wait_s), *pairs)
    return again(value, *pairs)


RUNG_PAIRS = (("each of rungs 1 to 13,", "each of rungs 1 to 14,"), ("(rung 12, boot 34: section 0a), whose", "(rung 12, boot 34) and with the boxes of 90 s and 110 s (rungs 13 and 14, boots 35 and 36: section 0a), whose"),
              ("those of rungs 1 to 7 and 9 to 13 spent", "those of rungs 1 to 7 and 9 to 14 spent"), ("this record is rung 14, the box of 110 s,", "this record is rung 17, rung 12's guest under the evidence-ring pair,"))
CONSOLE_PAIRS = (("boot 34, with the xART service, and boot 35, with the box of 90 s: the kernel's log", "boot 34, with the xART service, boot 35, with the box of 90 s, and boot 36, with the box of 110 s: the kernel's log"),
                 ("and in boot 35 for 90.65 s, to the monitor's own stop (OBSERVED once).", "in boot 35 for 90.65 s, to the monitor's own stop, and in boot 36 to the monitor's own stop at its box of 110 s (OBSERVED once each)."))
RAN_PAIRS = (("ran in its acknowledging build eight times,", "ran in its acknowledging build nine times,"),
             ("(boot 35: ended by its own stop timer, the page OBSERVED once), and in its plain build", "(boot 35: ended by its own stop timer, the page OBSERVED once) and to its box of 110 s (boot 36: ended by its own stop timer, the unit stayed up, OBSERVED once), and in its plain build"),
             ("The wrapper and the reporter that this record names are the root-carry pair, which ran in boots 28, 32, 33, 34 and 35 (OBSERVED once each).",
              "The reporter that this record names is the root-carry pair's, which ran in boots 28 and 32 to 36 (OBSERVED once each); the monitor and the wrapper that carries it, in SNAPMON-M1-ACK.BIN, are NEW and have not run (NOT RUN; "
              "the wrapper is the root-carry wrapper with the new monitor's length and digest pinned in it)."))
RESTART = ("FOR THIS RECORD A RESTART BEFORE THE REPORT IS NONETHELESS A RESULT OF RUNG 17 (section 5d, class (iii)), though it is NOT A RESULT for M1. Inside a box of 300 s with the stock kernel running, whether the Surface restarts "
           "is UNKNOWN: boot 34, with this box, restarted about 123 s after the call with no page, its guest in launchd's daemons (OBSERVED once; section 0a), boots 35 and 36, with boxes of 90 s and 110 s, were stopped by the "
           "monitor and the unit stayed up (OBSERVED once each), and boots 27 and 32 spanned 120 s and 300 s without a restart to the end of their films (OBSERVED once each); whether the restart comes again with this box, and "
           "what the guest was doing when it came, is what the film and the ring ask (section 5d, THE AIM).")
RESTART_C_PAIRS = (("and for 90.65 s in boot 35 (the same guest, stopped by the monitor, no restart seen: OBSERVED once each). A guest that runs the processes after early boot is UNTESTED for a stop at 110 s,",
                    "for 90.65 s in boot 35 and to its box of 110 s in boot 36 (the same guest, stopped by the monitor, the unit stayed up: OBSERVED once each). A guest that runs the processes after early boot is UNTESTED past about 123 s of its run (boot 34's restart point),"),)
HAZARD_PAIRS = (("(OBSERVED once: boots 21, 24, 25, 26, 27, 28, 32, 33, 34 and 35)", "(OBSERVED once: boots 21, 24, 25, 26, 27, 28, 32, 33, 34, 35 and 36)"),
                ("with the guest running and no panic text (OBSERVED once each); what the guest does after 110 s is UNKNOWN", "with the guest running and no panic text, and in boot 36, with the box of 110 s, to the monitor's own stop (OBSERVED once each); what the guest does after 110 s is UNKNOWN"),
                ("A box of 110 s, with a CPU that may be mostly idle after the first minute or so (INFERRED from boots 25 to 28), is a decision, D5''', which approving this text makes (section 0): it is shorter than the longest runs of the guest, boot 27's 120.185 s, boot 32's and boot 33's 300.65 s (pages: OBSERVED once each) and boot 34's about 123 s to the restart of the Surface (INFERRED from the film), and longer than boot 35's 90.65 s (page: OBSERVED once).",
                 "A box of 300 s, with a CPU that may be mostly idle after the first minute or so (INFERRED from boots 25 to 28), is a decision, D5''', which approving this text makes (section 0): it is the box of boots 28, 32, 33 and 34, as long as the longest runs of the guest, boot 32's and boot 33's 300.65 s (pages: OBSERVED once each), longer than boot 27's 120.185 s and boot 34's about 123 s to the restart of the Surface (INFERRED from the film), and than the stops of boots 35 and 36."))
RING_HAZARD = (" THE MONITOR OF THIS RECORD HAS NEW EL2 CODE THAT HAS NEVER RUN ON A UNIT (the evidence ring: section 3, section 5d): a data abort at EL2 inside a sample runs the monitor's own stop, which reports; one inside the ring's setup, before the "
               "monitor's vectors are installed, would land in the firmware's or the wrapper's vectors instead (INFERRED; the independent review found it unreachable with this placement, by reading, not by a run); a hang in a sample "
               "would show as no page at the wait of section 5 (FORCE OFF as before). These are untried on this CPU (UNKNOWN), and this boot is where they are tried.")
D8_PAIRS = (("for this box of 110 s, which is shorter than the 300 s that the approvals of rungs 9 to 12 took for boots 28, 32, 33 and 34 (boot 32 spanned it to the watchdog: OBSERVED once) and longer than the 90 s that rung 13's approval took for boot 35 (the monitor stopped it there: OBSERVED once), approving this text decides it (section 0)",
             "for this box of 300 s, which is the 300 s that the approvals of rungs 9 to 12 took for boots 28, 32, 33 and 34 (boots 32 and 33 spanned it to the watchdog: OBSERVED once each) and longer than the 90 s and 110 s that the approvals of rungs 13 and 14 took for boots 35 and 36 (the monitor stopped them there: OBSERVED once each), approving this text decides it (section 0)"),)


def hazard(base):
    inner = over(base, 'hazard', *HAZARD_PAIRS)
    return lambda real, box_s, wait_s: inner(real, box_s, wait_s) + RING_HAZARD


def decided(real, box_s, wait_s):
    """Section 0, after the decisions of 2026-11-17: the answer of 2026-11-19 (the box of 120 s) and what the approvals of rungs 9 to 14 and this record add."""
    first, *rest = m1t.wrap('the time box of rungs 6 to 8 was 120 s, with AC power REQUIRED, one CPU loaded for up to 120 s and no temperature readout (D8\'). The approvals of rungs 9 to 12 took 300 s for boots 28, 32, 33 '
                            'and 34 (D5\'\'\'), and boots 32 and 33 spanned it to the watchdog; the approvals of rungs 13 and 14 took 90 s and 110 s for boots 35 and 36, which the monitor spanned to its stop; this record asks 300 s again, '
                            'which approving this text decides for this boot. Sections 0b and 4 give the exposure.', first=8, rest=8)
    return (*m1t.wrap('Decided by the operator on 2026-11-19 (the answer "let\'s go with 120 seconds", quoted from the app, to the question whether the box of rung 6\'s record should be 120 s or 60 s):'),
            '   ' + 'D5\'\''.ljust(5) + first[8:], *rest)


# ---- section 3c --------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def word_text():
    """The paragraph of section 3c on cpu_boot_timeout_secs: rung 14's, with its distance from the box said for this record's box."""
    return again(r14.word_text(), (f'{r9.CPU_PANIC_AT_S - r14.BOX_S} s outside the box of {r14.BOX_S} s,', f'{r9.CPU_PANIC_AT_S - BOX_S} s outside the box of {BOX_S} s,'))


def extra_paragraphs(panel):
    """The paragraphs of section 3c that only these records have: rung 12's (the guest is rung 12's) with what boots 34 to 36 add, and the line that tells this record's files from rung 12's."""
    paragraphs = list(r13.r12.extra_paragraphs(panel))
    old = 'boot 32 300.65 s (OBSERVED once each), and this record runs up to 300 s.'
    hits = [i for i, text in enumerate(paragraphs) if old in ' '.join(text.split())]
    assert len(hits) == 1, 'rung 12\'s words have changed under rung 17'
    paragraphs[hits[0]] = patched(paragraphs[hits[0]], (old, 'boot 32 300.65 s and boot 33 300.65 s (OBSERVED once each; boot 34 ran about 123 s: INFERRED from the film), and this record runs up to 300 s.'))
    what, cannot, _ = r13.r12.root_paragraphs(panel)
    paragraphs[-3:] = [what, cannot, tell_text(panel)]
    return tuple(paragraphs)


def tell_text(panel):
    """The paragraph that tells this record's files from rung 12's: its label, its monitor digest and what the page prints."""
    r = panel['rung17']
    return (f'TELLS IT APART FROM RUNG 12\'S (INFERRED until it runs): PIN label {r["label"]} (rung 12\'s: {r17b.RUNG12_LABEL}); INDEX=0 on the PAYLOAD LOADED line shows SHA={r17b.RING_MONITOR_SHA256[:16].upper()} (rung 12\'s: '
            f'{r17b.m1.ROOT_CARRY_MONITOR_SHA256[:16].upper()}) and INDEX=1 the same SHA as rung 12\'s, {r17b.RING_REPORTER_SHA256[:16].upper()}; INDEX=2 shows BYTES={r["guest_bytes"]} SHA={r["guest_sha16"]}, rung 12\'s own '
            f'(the panel\'s font draws 0 and 8 alike, so compare the other digits too); the SNAPMON STAGE=PIN_OK line shows CHUNKS={r["diff"]["diff"]["count"]} (rung 12\'s: {r17b.RUNG12_CHUNK_COUNT}, the same), and the page\'s '
            f'MON IMAGE line shows BYTES={r17b.RING_XNUBOOT_BYTES} (rung 12\'s: 317391) and SHA=0X{int(RING_INNER[:16], 16):X} (rung 12\'s: 0X53A239F963E99DF); INDEX=3\'s SHA is PIN.DAT\'s, which holds this record\'s own SHA-256: no '
            'record names it.')


def in_short(panel):
    """The summary of section 3c."""
    ring = panel['ring']
    return ('In short. This record is rung 17: rung 12\'s record (boot 34: section 0a) with the monitor changed and nothing else: GUEST.DAT is rung 12\'s, byte for byte, and its box is 300 s. The monitor is built with '
            f'the evidence ring: every {ring["interval_ms"]} ms of the guest\'s run it stores one sample, the guest PC, link register, stack pointer, stop timer and counters among them, into the last 64 KiB of its work area '
            f'at 0X{ring["address"]:X}, so that a later Shell boot may read them if DRAM kept them. Before the guest runs, the carry takes about two minutes, as in boots 32 to 36: the runner\'s progress lines for 1.9 GB, a page '
            'that stands still for the sweep and the bounce, and the wrapper\'s digests, copy and verify. What it expects, what falsifies that, what to do after the run and what counts as a result are in section 5d, in the '
            'operator\'s words; this section is the evidence for them.')


def intro(panel):
    """The introduction of section 3c: rung 12 and rungs 13 and 14 are the runs before; this record changes the monitor."""
    return (f'Rung 12 is the guest of this record: the panel as the console with the CPU-start stores acknowledged, let_panic, cpu_boot_timeout_secs=360, the guest profile quiet-rtc-acm-sep-xars (the root, the ISC, the SEP '
            f'preload and the `pnon` and xART services) and a box of 300 s, record {BOOT34_RECORD[:8]}...{BOOT34_RECORD[-5:]}, boot 34 (section 0a: OBSERVED once); rungs 13 and 14 ran its guest with boxes of 90 s and 110 s '
            f'(boots 35 and 36). Their approvals are spent and this text neither gives nor assumes another. This record is rung 17: its guest is rung 12\'s, and its pair is new, the evidence-ring pair (section 0); its runner '
            'is the one that carried the 1.93 GB file in boots 28 and 32 to 36. It is not decided: approving the SHA-256 of this record is that decision, and it covers ONE boot of this stick (section 5c, THIS APPROVAL COVERS ONE '
            f'BOOT). SNAPMON.BIN is {r17b.RING_MONITOR_SHA256[:8]}... (new) and SNAPREP.BIN {r17b.RING_REPORTER_SHA256[:8]}... (the reporter that ran in boots 28 and 32 to 36); GUEST.DAT is rung 12\'s, PIN.DAT (the label and the '
            'digests), PAYLOAD.MAN, which lists them, README.TXT and PLAN.TXT are this record\'s own; REPORT.DAT is the staged all-zero buffer as before.')


def other_differences(panel):
    """The sentence of section 3c on what else differs: made from the builder's own comparison with rung 12's finished table (tools/sp11_stick_bundle_rung17.py compare)."""
    c = panel['rung17']['diff']
    d = c['diff']
    return (f'From rung 12\'s guest (GUEST.DAT {r17b.RUNG12_GUEST[:16].upper()}..., {d["guest_bytes"][0]:,} bytes, {d["count"]} chunks, the one that rung 12\'s record builds and that boot 34 ran) this one differs in NOTHING: the '
            f'builder holds the PARAMS chunk to the SHA-256 of rung 12\'s own ({r17b.RUNG12_PARAMS_SHA256[:8]}..., the box 300 s in it), the whole finished table of {d["count"]} rows to the SHA-256 of rung 12\'s '
            f'({c["table_sha256"][:8]}...) and the finished file to rung 12\'s digest, gives the guest to rung 12\'s comparison with rung 11\'s table (every other chunk by SHA-256, HANDOFF chunk 0 and the device tree of '
            f'{d["dt_bytes"][1]:,} bytes by their data, the SEP preload, the RAM disk of {d["medium"]["chunks"]} chunks, the GPT, the root and the ISC) and refuses any difference (PANEL_MISMATCH): all {d["count"]} chunks '
            'are rung 12\'s byte for byte, which is also the proof that the monitor\'s digest is not in the guest. Rung 12\'s own difference from rung 11\'s (the flags word 1050, 7 to 15, the xART service) is section 0a\'s. '
            f'The builder reads the medium back through its chunks, holds it to the GPT (probes/bootmedia.py inspect), the root partition to the SHA-256 that the profile pins ({r17b.r12b.ROOT_SHA256[:8]}...) and the ISC '
            f'partition to the image of rung 10\'s record ({d["isc"]["sha256"][:8]}...). The table has {d["table_room"]} entries of its 1,024 to spare. GUEST.DAT is {panel["rung17"]["guest_bytes"]:,} bytes, the same size '
            'as rung 12\'s, rung 13\'s and rung 14\'s, with rung 12\'s SHA-256 (docs/SP11-STICK-REAL.md section 2).')


def expect_text(run):
    """The paragraph of section 3c that stands where rung 3's and 4's what-the-run-may-end-as is: the classes and the prediction are section 5d's, in the operator's words."""
    return again(r14.expect_text(run), ('class (iii) of rung 14 (section 5d)', 'class (iii) of rung 17 (section 5d)'), ('none of it has been seen with a box of 110 s)', 'none of it has been seen with the evidence-ring monitor)'))


def label(panel, label_text):
    """The label paragraph of section 3c: rung 14's, with the labels of rungs 14, 13 and 12 said as the earlier ones."""
    return again(r14.label(panel, label_text), ("(rung 13's label, M1RUN-ACKPANIC-Z-RUNG13, and rung 12's,", "(rung 14's label, M1RUN-ACKPANIC-Z-RUNG14, rung 13's, M1RUN-ACKPANIC-Z-RUNG13, and rung 12's,"))


def section_5d(panel, wait_s):
    """Section 5d of the record, the operator's words: tools/sp11_stick_bundle_panel_rung17d.py."""
    import sp11_stick_bundle_panel_rung17d as d
    return d.section_5d(panel, wait_s)


# ---- sections 4, 5 and 5c ------------------------------------------------------------------------------------------------------------------------------------------------------------
def guide_words(base):
    """The guide's PANEL entry of this record: rung 14's (`base`), with the words that this module says again."""
    def step4(guest, label_text):
        return again(r13.step4(guest, label_text), ("The monitor's, the reporter's and the runner's digits are rung 12's (the root-carry pair, which ran in boots 28, 32, 33 and 34): INDEX=0 ... SHA=6AF26A840736A714 and INDEX=1 ... SHA=562B9B6EEAF97B87.",
                                                       f"The monitor's digits are NEW and the reporter's and the runner's are rung 12's: INDEX=0 ... SHA={r17b.RING_MONITOR_SHA256[:16].upper()} (rung 12's: 6AF26A840736A714) and INDEX=1 ... SHA={r17b.RING_REPORTER_SHA256[:16].upper()}."),
                      ("(OBSERVED once in boots 28, 32, 33 and 34:", "(OBSERVED once in boots 28, 32, 33 and 34, with the other monitor:"))

    def film(real, box_s, wait_s):
        return again(base['film'](real, box_s, wait_s),
                     ("a restart by itself is part of what this record asks, and a touch would hide it.", "a restart by itself is part of what this record asks, and a touch would hide it, EXCEPT the one thing that section 5d, THE EXTRACT, asks for after a restart."))

    def step7(real, box_s, wait_s):
        return again(base['step7'](real, box_s, wait_s),
                     ("A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 14 (section 5d, class (iii)): say on the video the time of the first dark frame and what the panel does next (a logo, a menu, the Shell's countdown), then, once the logo has been on for 10 seconds, switch the unit off as before (not a failure: do not let Windows boot, a BitLocker recovery screen may come) and note the time of day.",
                      "A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 17 (section 5d, class (iii)): say on the video the time of the first dark frame and what the panel does next (a logo, a menu, the Shell's countdown), and follow section 5d, THE EXTRACT, "
                      "FIRST (try to reach the UEFI Shell before Windows; do NOT let Windows boot, a BitLocker recovery screen may come); if Windows' logo comes instead, switch the unit off as THE EXTRACT, A3, says (not a failure) "
                      "and go on with THE EXTRACT from the power-off; note the time of day."))

    def no_result(real, box_s, wait_s):
        return again(base['no_result'](real, box_s, wait_s), ("(a result of rung 14 all the same: section 5d, class (iii))", "(a result of rung 17 all the same: section 5d, class (iii))"))

    def silence_tail():
        return again(base['silence_tail'], ("The 170 s leave about 15 s of margin over section 4's bound for the clean of this guest (44.6 s: 110 + 44.6 = 154.6)", f"The {BOX_S + 60} s leave about 15 s of margin over section 4's bound for the clean of this guest (44.6 s: {BOX_S} + 44.6 = {BOX_S + 44.6:.1f})"))

    words = {**base, 'decides': decides, 'hazard': hazard(base), 'row_f': ', the Shell\'s own EVID files if THE EXTRACT was done (section 5d)', 'rung': again(base['rung'], *RUNG_PAIRS), 'why': why_lines, 'stand': stand_extra, 'stand_head': STAND_HEAD, 'console': again(base['console'], *CONSOLE_PAIRS),
             'ran': again(base['ran'], *RAN_PAIRS), 'idle': again(base['idle'], ("which is less than the time at which boot 34's Surface restarted itself (about 123 s after the call: section 0a); a guest that waits is idle, and the box ends it, 110 s after its first instruction",
                                                                               "which is MORE than the time at which boot 34's Surface restarted itself (about 123 s after the call: section 0a), and the ring is there to record what the guest did before such a restart (section 5d); a guest that waits is idle, and the box ends it, 300 s after its first instruction")),
             'restart': RESTART, 'restart_c': again(base['restart_c'], *RESTART_C_PAIRS),
             'step6': again(base['step6'], ("If the Surface restarts on its own again, keep filming until the logo that appears has been on the panel for 10 seconds, say the time on the video, then switch the unit off at the logo as before (this is not a failure: do not let Windows boot, a BitLocker recovery screen may come) and note the time of day; touch nothing before that.",
                                           "If the Surface restarts on its own again, follow section 5d, THE EXTRACT, path A (hold Volume-Down to reach the Shell; if Windows' logo comes instead, switch the unit off as A3 says: not a failure, do not let Windows boot, a BitLocker recovery screen may come), keep filming, say the time on the video and note the time of day. After the page and its 200 seconds, THE EXTRACT, path B, starts from the FORCE OFF.")),
             'box_decision': again(base['box_decision'], ("this record asks 110 s, shorter than the 300 s of the records of rungs 9 to 12 and longer than the 90 s of rung 13 and longer than the 5 s that D5 and D8 decided,",
                                                          "this record asks 300 s, the box of the records of rungs 9 to 12, longer than the 90 s of rung 13, the 110 s of rung 14 and the 5 s that D5 and D8 decided,")),
             'd8_decision': over(base, 'd8_decision', *D8_PAIRS), 'decided': decided,
             'carry': again(base['carry'], ("Boots 32 to 35 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record's file is the same size as boot 35's (1,933,128,512 bytes: one word of PARAMS, the box, differs)",
                                            "Boots 32 to 36 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record's file is rung 12's, the same size as boots 34's to 36's (1,933,128,512 bytes)")),
             'guest_gets': again(base['guest_gets'], ("ran in boots 28, 32, 33, 34 and 35, OBSERVED once each", "ran in boots 28, 32, 33, 34, 35 and 36, OBSERVED once each")),
             'ram_note': again(base['ram_note'], ("and boot 35 one for 90.65 s, OBSERVED once each)", "boot 35 one for 90.65 s and boot 36 one for its box of 110 s, OBSERVED once each)")),
             'step4': step4, 'silence_tail': silence_tail(), 'film': film, 'step7': step7, 'no_result': no_result}
    return words
