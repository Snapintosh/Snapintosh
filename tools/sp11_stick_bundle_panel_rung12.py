# SPDX-License-Identifier: MIT
"""Rung 12 of the monitor entry run (docs/SP11-VIRTUAL-SEP.md section 6): rung 11's form with the xART service of the virtual SEP. Boot 33 ran rung 11's record (28d7822a...b8f30): the guest ran and
panicked 74 s after the MON CALL line in AppleSEPUserClient::DispatchUserClientLynxGetCPSN with `REQUIRE fail: !booted` (OBSERVED once; the coordinator's reading of the film, whose first line of panic text and
calling process are not read). The host reading (files/boot33-cpsn-report.md of the session: a read of the kernelcache's disassembly and an offline replay of the method, INFERRED as the cause) says that the method
waits 15 s for the endpoint `sep-endpoint,xars` and that a booted SEP manager without it panics there, and that the A16 chain's profiles that went on to run the BaseSystem added the xART service to this very
SEP profile. This record changes ONE thing, in GUEST.DAT and as data: the guest profile quiet-rtc-acm-sep-xars (tools/sp11_stick_bundle_rung12.py; probes/guestprofile_m1.py bind_xars) sets the SEP model's service
flags to 15, which is PARAMS word 1050 going from 7 to 15. The monitor, the reporter and the runner are rung 11's, byte for byte; so are the other 347 chunks of GUEST.DAT.

`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 --panel console --time-box-s 300 --guest-profile j700ap-26A428-m1-quiet-rtc-acm-sep-xars --bigfile --ramdisk ... --root-hash ... --trust-cache ...
--isc-image ... --sptm-hvc-calls 0` is the one combination that builds it (tools/sp11_stick_bundle_chunks.py RUNG12_FORM), with the facts' build_label RUNG12 and the label M1RUN-ACKPANIC-Z-RUNG12. The guide's table
PANEL takes its words by the key `console+cpu_boot_timeout_secs=360+let_panic+j700ap-26A428-m1-quiet-rtc-acm-sep-xars+isc` (tools/sp11_stick_bundle_panel_rungs.py, kind_key). The words that it shares with rung 11 are
tools/sp11_stick_bundle_panel_rung11.py's, by attribute (a hook that this module does not define is rung 11's, and then rung 10's and rung 9's), and where a sentence of rung 11's is kept with a change, `patched`
asserts that it is in rung 11's words exactly once, so that a change of those words cannot go unnoticed here. Rung 11's own words are read through `rung11_view`, which gives them the numbers of rung 11's guest.
Section 5d is tools/sp11_stick_bundle_panel_rung12d.py's. Every sentence that says what this guest is against rung 11's is made from the builder's own comparison (tools/sp11_stick_bundle_rung12.py, `compare`).

Evidence: EXPERIMENTAL, hardware NOT RUN. The keyed block of boot 33 is the coordinator's reading of one film, OBSERVED once, as relayed; the host reading of why the guest panicked is INFERRED; nothing of the
xART service has run on the unit (UNKNOWN)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung10 as r10  # noqa: E402
import sp11_stick_bundle_panel_rung11 as r11  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402

NUMBER = 12
PROFILE = ch.RUNG12_PROFILE                 # j700ap-26A428-m1-quiet-rtc-acm-sep-xars
CPU_WAIT_S, BOX_S = r9.CPU_WAIT_S, r9.BOX_S
patched = r9.patched
BOOT33_RECORD = f'{r12b.RUNG11_RECORD[:8]}...{r12b.RUNG11_RECORD[-5:]}'
BOOT32_RECORD = r11.BOOT32_RECORD
STAND_HEAD = '0a. Where things stand (boots 20, 21, 23 to 28, 32 and 33; one unit, one boot each; OBSERVED unless INFERRED)'
HEADER = patched(r11.HEADER, ('and the virtual SEP service (rung 11:', 'and the virtual SEP service with its xART service (rung 12:'),
                 ('guest profile quiet-rtc-acm-sep,', 'guest profile quiet-rtc-acm-sep-xars,'))
VERDICTS = (*r11.VERDICTS, 'SEP PANIC')
CARRY_WAIT_MIN = r11.CARRY_WAIT_MIN


def rung11_view(panel):
    """`panel` with the key that rung 11's words read, made from this guest's comparison with rung 11's: rung 11's own numbers (its comparison with rung 10's guest: the seven PARAMS words, the free memory, the
    device tree's size) and this guest's size, medium and ISC, which are rung 11's. Only for the sentences of rung 11 that this module patches or reads again."""
    d = panel['rung12']['diff']
    diff = dict(count=r12b.RUNG11_CHUNK_COUNT, before=len(r11b.CHUNKS10), put_back=len(r11b.PATCHED), nodes=d['nodes'], guest_bytes=(r11b.RUNG10_GUEST_BYTES, d['guest_bytes'][1]),
                dt_bytes=(r11b.CHUNKS10[r11b.DT_AT][2], d['dt_bytes'][1]), avail=(r11b.RUNG10_END, r11b.RUNG11_END), preload=d['preload'],
                params=tuple((w, old, new) for w, (old, new) in sorted(r11b.EXPECTED_PARAMS.items())), medium=d['medium'], isc=d['isc'], table_room=d['table_room'])
    return dict(panel, rung11=dict(diff=diff, label=r11b.RUNG11_LABEL, guest_bytes=r12b.RUNG11_GUEST_BYTES, guest_sha16=r12b.RUNG11_GUEST[:16].upper()))


def view_real(real):
    return dict(real, panel_facts=rung11_view(real['panel_facts']))


def keyed_lines(block, what):
    """The paragraphs of section 0a that are one run's result: a keyed block (rung 7's rules: ASCII, no claim without a label, never the word that the project keeps for what an independent run showed),
    with the verdicts of this record (rung 11's and SEP PANIC, the class that boot 33 fell in). AssertionError for a verdict that this record is not for."""
    assert block['verdict'] in VERDICTS, f'the verdict of {what} is not one that rung 12 is the record for'
    for paragraph in block['words']:
        assert paragraph.isascii() and r9.pp.NEVER not in paragraph, 'a paragraph of a keyed block is not ASCII or uses the word that M1 records never use'
        assert any(label in paragraph for label in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT RUN')), 'a paragraph of a keyed block has no label'
    head = f'{what} (record {block["record"]}, {block["boot"]}; one unit, one boot; the operator\'s film, read by the coordinator): {what.upper()} {block["verdict"]}.'
    return (*m1t.wrap(head), *(line for paragraph in block['words'] for line in m1t.wrap(paragraph)))


# KEYED BLOCKS. Boot 32 (rung 10) is rung 11's block shortened to what the other sections of this text cite (the record's size cap); boot 33 (rung 11) is the coordinator's reading of the operator's film (BLURRY
# where the block says so): what that reading did not give is said to be UNKNOWN.
RUNG10 = dict(record=BOOT32_RECORD, boot='boot 32', verdict='SILENT WAIT', words=(
    'THE STOCK KERNEL MOUNTED THE ROOT AND THE ISC, LAUNCHD RAN ITS BOOT TASKS TO rc.cdrom, AND THE LOG THEN STOOD STILL TO THE END OF THE FILM (OBSERVED once; one camera, 301 s, ending 190 s into the call: the page '
    'was not on it). Film times: `SNAPMON MON CALL` at 111 s; `hello, launchd` at 00:00:04.29 of launchd\'s clock and `(rc.cdrom) Doing boot task` at 00:00:12.78; `Sucessfully notified ACM TRM about being BaseSystem '
    'booted in () mode.` by 131 s (Apple\'s spelling); `disk1: device is write locked.` SEVEN TIMES from 171.0 s to 173.0 s and nothing else; neither RecoveryOS line was printed. The page, one photograph (OBSERVED once): '
    '`MON STOP WATCHDOG`, TICKS=5772490110 (300.65 s), `PANIC=0`, `MMIORD=17414 MMIOWR=10` (the UART window\'s counters), `CHUNKS TOTAL=347`. WHY IT STOOD STILL (INFERRED; the host\'s read of the BaseSystem and '
    'kernelcache disassembly, a file and not a run): bs-early-tasks waits without a timeout for the endpoint `sep-endpoint,pnon`; rung 11 gave it one.',))
RUNG11 = dict(record=BOOT33_RECORD, boot='boot 33', verdict='SEP PANIC', words=(
    'THE GUEST PASSED bs-early-tasks, RAN ITS BOOT TASKS AND STARTED ITS DAEMONS, AND PANICKED AT ABOUT 184 s OF THE FILM, 74 s AFTER THE MON CALL LINE (OBSERVED once; the coordinator\'s reading of one camera\'s film of 421.9 s, '
    'BLURRY where said). Film times: the MON CALL line at 110.0 s; `hello, launchd` at 116 s; at about 124.8 s `Sucessfully notified ACM TRM about being in the RecoveryOS.` (BLURRY, wording legible), the first run that printed '
    'a line of bs-early-tasks\'s end, then `(init-with-data-volume) Doing boot task`, the FIPS lines (all tests PASSED), `(keystore-init) Skipping`, `(cache-start) Doing boot task`, init_featureflags, `End Early Boot` (BLURRY), then the '
    'daemons (recoveryosd: `Failed to mount imgsrc device, no device info`; configd, logd) and a wall of `Failed to bootstrap path: ... error = 37: Operation already in progress` at launchd\'s clock of 00:00:18.25. The log '
    'STOOD STILL from about 170 s. At about 184.2 to 184.5 s the panel was redrawn as a panic screen: the first redraw reads, BLURRY, `BootPolicyUserClient.cpp:50` and `Timed out waiting 15000000000 ns for endpoint '
    '0x7?617273` (the tag `xars` is 0x78617273, so the unreadable digit would be 8: INFERRED) with `panic_caller: 0xfffffe000c245398`; the final screen, static to 410 s, reads `Nested panic detected - entry '
    'count: 4` and `REQUIRE fail: !booted @ ...AppleSEPUserClient::DispatchUserClientLynxGetCPSN ...:2499`, with a backtrace that repeats (INFERRED: the panic path panics again) and kernel extensions AppleSEPManager, RTBuddy, '
    'AppleA7IOP, IODARTFamily, IOSlaveProcessor and corecrypto. The page at about 410 s (the box\'s end): `MON STOP WATCHDOG`, TICKS=5772532003 (300.65 s), `PANIC=12`, UARTTX=17332, MMIORD=21215, MMIOWR=17342, a line `MON '
    'CON NESTED PANIC DETECTED - ENTRY COUNT: 2` and EXIT SPSR=0X604003C5 (all interrupts masked: INFERRED a guest that spun in its panic). The UART counters rose with the panic text passing through the UART model (INFERRED): '
    'they are not a count of SEP traffic. NOT READ (UNKNOWN): the first line of the panic screen, the process that made the call, the exact first panic string, and any `disk1: device is write locked.` line (the seven of '
    'boot 32 were not seen on the frames read, which are not all of them: a count or time of them is not a finding either way).',
    'WHY IT PANICKED (INFERRED; the host\'s read of the kernelcache disassembly and an offline replay of the method with the kernel\'s own code: files/boot33-cpsn-report.md of the session, a file and not a run; the '
    'film\'s 15 s timeout fits it): DispatchUserClientLynxGetCPSN waits 15 s for the endpoint `sep-endpoint,xars` and, if it does not appear while the SEP manager\'s property `sep-booted` (true once the kernel enters its '
    'SEP boot routine, which rung 11\'s preload made it do) is true, fails REQUIRE(!booted). Rung 11\'s SEP model had the flags 7 (rom status, service bootstrap, `pnon`) and NO xART service, so the endpoint could not '
    'appear; the log stood still from about 170 s to the panic at 184 s, 15 s. The A16 chain\'s profiles that ran the BaseSystem to many processes (docs/GUI-BOOT-ROADMAP.md: up to 70, another unit) have the flags 15.',
    'WHAT IT SETTLES (INFERRED, one unit, one boot): the `pnon` answer reached BootPolicy and the wait of boot 32 is gone; launchd ran its tasks beyond rc.cdrom for the first time. UNKNOWN: whether the Surface restarted '
    'after the panic.',))
BLOCKS = {'Rung 10': RUNG10, 'Rung 11': RUNG11}
OLD_BLOCKS_NOTE = ('Rungs 4 to 7 (boots 24 to 27; records 67d814f6...42fa, 64d87443...97f6, d9d79c87...5cda and e42f451d...3b01) ran the panel as the console with let_panic and the acknowledged CPU-start stores: their '
                   'blocks are in those records and are not repeated here (the record\'s size cap; OBSERVED once each). Rung 9 (record dd2f39f4...b6b, boot 28; two films): the 1.93 GB file carried; the stock kernel mounted '
                   'the RAM-disk root with no ISC and ran /sbin/launchd, the first EL0 code on the unit under the monitor (the clock took); mount-phase-1 failed for want of an ISC volume (`failed to find volume with role = 10`), '
                   'a userspace panic followed and the page read MON STOP S2_FAULT at the kernel\'s chip-reset path after 40.08 s (OBSERVED once). UNKNOWN: what the kernel printed from the MON CALL line to launchd.')
STICK_NOTE = ('The stick after boots 21, 23, 24, 25, 26, 27 and 28 was unchanged but for the Shell\'s marker (and, after boots 21, 23 and 24, the Mac\'s own .fseventsd entry), and REPORT.DAT kept its all-zero staged '
              'digest: a run does not write the report back, so the page on the panel is its only record (OBSERVED once each; boots 26\'s, 27\'s and 28\'s by a read on the host of the stick as returned). The stick after boot 32 '
              'was read back on the host too: all 18 staged files intact, the only new file the Shell\'s marker (OBSERVED once); the stick after boot 33 is not read back in this text (UNKNOWN).')


def stand_extra(real):
    """The paragraphs that section 0a gets after boot 20's: rung 10's without the keyed blocks of rungs 4 to 7 and 9 (one paragraph says what they showed: the record is held to a size and their blocks are in their own
    records), boot 32's keyed block shortened, boot 33's, a line on rung 8 and the stick's."""
    lines = r10.stand_extra(real)
    first = next(i for i, line in enumerate(lines) if line.startswith('   Rung 4 (record'))
    at = next(i for i, line in enumerate(lines) if line.startswith('   Rung 8 (record'))
    stick = next(i for i, line in enumerate(lines) if line.startswith('   The stick after boots'))
    return (*lines[:first], *m1t.wrap(OLD_BLOCKS_NOTE), *keyed_lines(RUNG10, 'Rung 10'), *keyed_lines(RUNG11, 'Rung 11'), *lines[at:stick], *m1t.wrap(STICK_NOTE))


# ---- section 0 ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------
DECIDES = ('APPROVING THIS TEXT ALSO DECIDES FOUR THINGS. (1) D5\'\'\': A TIME BOX OF 300 s, as the records of rungs 9 to 11 asked. Boot 32 spanned a box of 300 s once (TICKS 300.65 s at the watchdog stop) with the stock '
           'kernel running in launchd\'s boot tasks, after a carry of about 110 s, and the film (190 s into the call) showed no restart of the Surface to its end (OBSERVED once). This record asks 300 s again: AC power REQUIRED, '
           'one CPU loaded for up to 300 s after a carry of about two minutes, no temperature readout, and the exposure sums of section 0b and section 4. '
           '(2) A GUEST WITH THE xART SERVICE ADDED TO THE VIRTUAL SEP. The guest is rung 11\'s (the one that boot 33 ran: rung 10\'s guest with the SEP firmware, 6,144,000 bytes, as a preload at 0X88ED00000 and the SEP ASC '
           'model on with the `pnon` service) with ONE change, in GUEST.DAT and as data: the SEP model\'s service flags, PARAMS word 1050, go from 7 to 15, that is, the A16 chain\'s own xART service (`xars_refusal`) is added to '
           '`pnon`. Nothing else changes: GUEST.DAT has the same size (1,933,128,512 bytes) and the same 348 chunks in the same places, and ONE chunk, PARAMS, differs, in that one word. (3) THE ROOT-CARRY PAIR AND THE '
           'BIG-FILE RUNNER, which ran in boots 28, 32 and 33 and carried the 1.93 GB file (OBSERVED once each; section 5d): SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN '
           '562b9b6e... (the monitor inside, 053a239f..., ran in boots 25 to 28, 32 and 33) and Q1N1-PAYLOAD.EFI af76e0bf..., named again and unchanged. THE MONITOR DOES NOT CHANGE, BUT THE PART OF IT THAT THIS GUEST TURNS ON '
           'HAS NEVER RUN ON THE SURFACE: the xART service (the endpoint advertisement, the buffer negotiation through the SEP DART, the refusal of the Lynx queries, the empty slots and epochs) is compiled into the monitor and '
           'was switched off in every boot so far (INFERRED from the symbols of its ELF and from the flags of rungs 10 and 11, 0 and 7), and a host replay of it against the kernel\'s own code is not a run of it under this monitor (section 5d, THE NEW '
           'EXPOSURE); the model\'s `pnon` path ran in boot 33 (INFERRED: bs-early-tasks\'s RecoveryOS line needs its reply), and the page has no SEP counter. (4) WHAT THE GUEST CAN REACH is rung 11\'s: a guest RAM of 6,144 MiB at 0X880000000 with the '
           'preload and the RAM disk inside it, the panel range, and the SEP ASC mailbox window at 0X282600000 (0X9000 bytes), which the monitor serves and does not map; no new register, no new system-register class and no new '
           'store class (INFERRED from the placement arithmetic and compat/cpu-start-ack.h, a file and not a run); the two xART buffers of 0X8000 bytes are in the guest\'s RAM, admitted through the SEP DART model. Nothing of '
           'this record writes to the stick but the Shell\'s marker file (section 0b): the runner reads it, and there is no host link; this approval is for that reach for up to the carry and the box.')
RUNG = patched(r11.RUNG, ('each of rungs 1 to 10,', 'each of rungs 1 to 11,'),
               ('and with the ISC (rung 10, boot 32: section 0a), whose records',
                'with the ISC (rung 10, boot 32: section 0a) and with the virtual SEP service (rung 11, boot 33: section 0a), whose records'),
               ('those of rungs 1 to 7, 9 and 10 spent', 'those of rungs 1 to 7 and 9 to 11 spent'),
               ('this record is rung 11, the virtual SEP service,', 'this record is rung 12, the xART service,'))
BOX_DECISION = patched(r11.BOX_DECISION, ('as the records of rungs 9 and 10 did', 'as the records of rungs 9 to 11 did'))
IDLE = ('the extra seconds are there for what comes after the xART call that panicked boot 33, which no run has passed: the boot tasks that follow rc.cdrom and the daemons; a guest that waits is idle, and the box ends it')
RESTART = patched(r11.RESTART, ('a guest that gets past bs-early-tasks runs more processes than boot 32\'s, and whether the Surface restarts with them is UNKNOWN (section 4).',
                                'a guest that runs the processes after early boot runs more of them than boots 32 and 33 did, and whether the Surface restarts with them is UNKNOWN (section 4); what the unit did after boot 33\'s panic '
                                'is not in this text (UNKNOWN).'))
RESTART_CONTROL = r11.RESTART_CONTROL
RAN = patched(r11.RAN, ('ran in its acknowledging build five times,', 'ran in its acknowledging build six times,'),
              ('pair) and for 300.65 s (boot 32), and in its plain build', 'pair), for 300.65 s (boot 32) and for 300.65 s (boot 33, the last 226 s after a panic), and in its plain build'),
              ('which ran in boots 28 and 32 (OBSERVED once each)', 'which ran in boots 28, 32 and 33 (OBSERVED once each)'))
CONSOLE = patched(r11.CONSOLE, ('and of the SEP preload, its PARAMS bind the PMU\'s clock and the SEP model,', 'and of the SEP preload, its PARAMS bind the PMU\'s clock and the SEP model with its `pnon` and xART services,'),
                  ('and boot 32, with an ISC: the kernel\'s log', 'boot 32, with an ISC, and boot 33, with the SEP preload: the kernel\'s log'),
                  ('what the acknowledge, let_panic and the withdrawn nodes do with the SEP model switched on is INFERRED and has not been seen (boot 32 saw them with the clock bound, the root and the ISC, for 300.65 s, to a still log).',
                   'what the acknowledge, let_panic and the withdrawn nodes do with the xART service is INFERRED and has not been seen (boot 33 saw them with the `pnon` service, for 300.65 s).'))


def why_lines(real):
    """Section 0's paragraph for this record: why rung 12, the change, the prediction in a line and where the rest is."""
    d, r = real['panel_facts']['rung12']['diff'], real['panel_facts']['rung12']
    return m1t.wrap(f'WHY RUNG 12. Boot 33 (rung 11, record {BOOT33_RECORD}) ran, and the guest panicked 74 s after the MON CALL line, after launchd had started its daemons; the final screen reads, nested, AppleSEPUserClient::DispatchUserClientLynxGetCPSN with `REQUIRE fail: !booted` '
                    '(section 0a, OBSERVED once; which panic came first, the first line of the panic screen and the calling process are not read: UNKNOWN). The host reading says that this call waits 15 s for the endpoint `sep-endpoint,xars`, which rung 11\'s '
                    'SEP model could not publish, and that the A16 chain added the xART service to its SEP profile (INFERRED: section 5d, THE AIM). THIS RECORD GIVES THE GUEST THAT SERVICE AND CHANGES NOTHING ELSE: GUEST.DAT is '
                    f'{r["guest_bytes"]:,} bytes in {d["count"]} chunks, rung 11\'s size and count; {d["count"] - d["put_back"]} chunks are rung 11\'s byte for byte, and ONE, PARAMS, differs in ONE word, 1050 (0X7 to 0XF: the '
                    'SEP model\'s service flags). THE MONITOR, THE REPORTER, THE RUNNER, THE CLOCK, THE ISC, THE PRELOAD, THE COMMAND LINE, THE PAIR AND THE BOX ARE RUNG 11\'S. THE AIM, THE CLASSES, THE PREDICTION AND WHAT TO FILM '
                    'are in section 5d, in the operator\'s words (INFERRED; nothing of this has run).')


def hazard(real, box_s, wait_s):
    """The panel's bullet of 0b: rung 11's, with boot 33's course and what is UNKNOWN with the xART service."""
    text = r11.hazard(view_real(real), box_s, wait_s)
    return patched(text, ('(OBSERVED once: boots 21, 24, 25, 26, 27, 28 and 32): from the MON CALL line', '(OBSERVED once: boots 21, 24, 25, 26, 27, 28, 32 and 33): from the MON CALL line'),
                   ('and a still log to the end of its film, 190 s into the box (OBSERVED once each); what it does with the SEP model switched on is UNKNOWN: the model\'s code has never run on the unit (it may publish the endpoint '
                    'and run the tasks that follow, stop in a driver that waits for another SEP service, panic in AppleSEPManager or AppleSEPKeyStore, make the monitor stop at a SEP register page that has no model, at the SEP '
                    'DART or at the virtual interrupt, or wait as before; section 5d).',
                    'and a still log to the end of its film, 190 s into the box, and in boot 33, with the SEP preload and the `pnon` service, to a kernel panic in AppleSEPUserClient 74 s after the call (OBSERVED once each); '
                    'what it does with the xART service as well is UNKNOWN: its code has never run on the unit (it may return the refusal status and run the tasks that follow, wait at a SEP client that this guest does not serve '
                    '(SKS, AppleKeyStore), panic in a SEP class, make the monitor stop in the SEP window, at the SEP DART or at the virtual interrupt, or panic as boot 33 did; section 5d).'),
                   ('which boots 24 and 28 showed printing its text (OBSERVED once each)', 'which boots 24, 28 and 33 showed printing its text (OBSERVED once each)'))


def d8_decision(real, box_s, wait_s):
    """0b and section 4, beside the exposure: rung 11's, with boot 33 among the boots that took the box and this guest's carry the same as boot 33's."""
    text = r11.d8_decision(view_real(real), box_s, wait_s)
    return patched(text, ('which the approvals of rungs 9 and 10 took for boots 28 and 32 and which boot 32 spanned to the watchdog (OBSERVED once)',
                          'which the approvals of rungs 9 to 11 took for boots 28, 32 and 33 and which boot 32 spanned to the watchdog (OBSERVED once)'),
                   ('and this guest places 6.1 MB more (0.2 %), so its digests and copy are INFERRED to take about 26.4 s and the verify\'s share is UNKNOWN:',
                    'and this guest places the same bytes as boot 33\'s (6.1 MB more than boot 32\'s, 0.2 %), so its digests and copy are INFERRED to take about 26.4 s (boot 33\'s own figure is not in this text) and the verify\'s share is UNKNOWN:'))


def decided(real, box_s, wait_s):
    """Section 0, after the decisions of 2026-11-17: the answer of 2026-11-19 (the box of 120 s) and what the approvals of rungs 9 to 11 and this record add."""
    first, *rest = m1t.wrap(f'the time box of rungs 6 to 8 was 120 s, with AC power REQUIRED, one CPU loaded for up to 120 s and no temperature readout (D8\'). The approvals of rungs 9 to 11 took {box_s} s for boots 28, 32 and 33 (D5\'\'\'), '
                            f'and boot 32 spanned it to the watchdog; this record asks {box_s} s again, which approving this text decides for this boot. Sections 0b and 4 give the exposure.', first=8, rest=8)
    return (*m1t.wrap('Decided by the operator on 2026-11-19 (the answer "let\'s go with 120 seconds", quoted from the app, to the question whether the box of rung 6\'s record should be 120 s or 60 s):'),
            '   ' + 'D5\'\''.ljust(5) + first[8:], *rest)


GUEST_GETS_PATCHES = (('and the virtual SEP service, inside its own RAM', 'and the virtual SEP service with its `pnon` and xART endpoints, inside its own RAM'),
                      ('a map of 6,144 MiB ran in boots 28 and 32, OBSERVED once each', 'a map of 6,144 MiB ran in boots 28, 32 and 33, OBSERVED once each'))
RAM_NOTE_PATCH = ('and boots 28 and 32 a map of 6,144 MiB for 40.08 s and 300.65 s, OBSERVED once each)',
                  'boots 28 and 32 a map of 6,144 MiB for 40.08 s and 300.65 s, and boot 33 one for 300.65 s, OBSERVED once each)')
CARRY = ('THE CARRY. Before the guest runs, the runner reads GUEST.DAT, 1.9 GB, from the stick into memory and hashes it, and the wrapper digests it, copies it into the guest\'s placement and verifies the copy. Boots 32 '
         'and 33 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record\'s file is the same size as boot 33\'s (1,933,128,512 bytes: one word of PARAMS differs), so its carry takes what theirs took (INFERRED). '
         'A restart of the Surface during the carry is a result of the carry and not of the guest (the guest has not run); a dark panel by itself is not a result (section 5d).')


def step4(guest, label):
    """5c, step 4: the digits that tell this bundle from rung 11's (GUEST.DAT's digits, PIN.DAT's and PAYLOAD.MAN's, and the label, differ; the size and the chunk count are rung 11's; the programs and the runner are rung 10's and 11's)."""
    import sp11_stick_bundle_m1 as m1
    import sp11_stick_bundle_panel_rung11d as d11
    return (f' The monitor\'s, the reporter\'s and the runner\'s digits are rung 11\'s (the root-carry pair, which ran in boots 28, 32 and 33): INDEX=0 ... SHA={m1.ROOT_CARRY_MONITOR_SHA256[:16].upper()} and INDEX=1 ... SHA={m1.ROOT_CARRY_REPORTER_SHA256[:16].upper()}. '
            'The runner prints the five PAYLOAD LOADED lines TOGETHER, after the last of its PAYLOAD HASH lines and not before (OBSERVED once in boots 28, 32 and 33: they came after the READ and HASH lines, about '
            f'{d11.READ_S + d11.HASH_S} s after the first READ line), so INDEX=0 and INDEX=1 are on the screen only then; INDEX=2 is GUEST.DAT: INDEX=2 ... BYTES={guest["size"]} SHA={guest["sha256"][:16].upper()} (rung 11\'s: '
            f'{r12b.RUNG11_GUEST_BYTES} bytes, the same size, SHA={r12b.RUNG11_GUEST[:16].upper()}), and on the SNAPMON STAGE=PIN_OK line LABEL={label} CHUNKS={guest["chunks"]} (rung 11\'s record gave LABEL={r12b.RUNG11_LABEL} '
            f'CHUNKS={r12b.RUNG11_CHUNK_COUNT}; this record cannot name its own PIN.DAT SHA, which depends on this record\'s SHA-256). The line PAYLOAD BIGFILE CHUNK=... MAXOPS=... MAXFILE=... TOP=... is on the page too.')


STILLS_OLD = 'so that its lines can be read (asked, not required; section 5d).'
STILLS_NEW = 'so that its lines can be read (asked, not required; section 5d, which says what to do if a panic is on the panel).'


def guide_words(base):
    """The guide's PANEL entry of this record: rung 11's (`base`, which already holds rung 11's wrappers of step5 and film), with the words that this module says again."""
    def film(real, box_s, wait_s):
        text = base['film'](view_real(real), box_s, wait_s)
        return (' ' if text.startswith(' ') else '') + patched(text, ('have the camera\'s storage and battery ready for it.', 'have the camera\'s storage and battery ready for it, and film WITHOUT STOPPING: boot 33\'s panic came 74 s after the call (section 5d, THE FILM).'))

    return {**base, 'decides': DECIDES, 'hazard': hazard, 'rung': RUNG, 'why': why_lines, 'stand': stand_extra, 'stand_head': STAND_HEAD, 'console': CONSOLE, 'ran': RAN, 'step4': step4,
            'idle': IDLE, 'restart': RESTART, 'box_decision': BOX_DECISION, 'd8_decision': d8_decision, 'decided': decided, 'film': film, 'carry': CARRY,
            'guest_gets': patched(base['guest_gets'], *GUEST_GETS_PATCHES), 'ram_note': patched(base['ram_note'], RAM_NOTE_PATCH), 'step6': (' ' if base['step6'].startswith(' ') else '') + patched(base['step6'], (STILLS_OLD, STILLS_NEW))}


def kind_lines(panel):
    """The lines that section 3 adds after the kind's own line: rung 10's, with the SEP service and its xART service in the guest's description."""
    return m1t.wrap(patched(r10.kind_lines(panel), ('a RAM disk of 2.94 GB in its RAM that holds the root and an ISC (quiet-rtc-acm),',
                                                    'a RAM disk of 2.94 GB in its RAM that holds the root and an ISC and the virtual SEP service with its 6.1 MB firmware preload and its `pnon` and xART endpoints (quiet-rtc-acm-sep-xars),')))


def in_short(panel):
    """The summary of section 3c."""
    d = panel['rung12']['diff']
    return ('In short. This record is rung 12, the first run with the xART service of the virtual SEP, after rung 11 (boot 33: section 0a): everything is rung 11\'s but ONE word of PARAMS, 1050, the SEP model\'s service flags, '
            f'which goes from 0X7 to 0XF (the other {d["count"] - d["put_back"]} chunks of GUEST.DAT, the SEP preload and the RAM disk among them, are rung 11\'s byte for byte, and the file is the same size). Before the guest runs, the carry '
            'takes about two minutes, as in boots 32 and 33: the runner\'s progress lines for 1.9 GB, a page that stands still for the sweep and the bounce, and the wrapper\'s digests, copy and verify. What it expects, what falsifies '
            'that and what counts as a result are in section 5d, in the operator\'s words; this section is the evidence for them.')


def intro(panel):
    """The introduction of section 3c: rung 11 is the run before; this record gives its SEP model the xART service."""
    box_s = panel['run']['box_s']
    return (f'Rung 11 is the run before this one: the panel as the console with the CPU-start stores acknowledged, let_panic, cpu_boot_timeout_secs=360, the guest profile quiet-rtc-acm-sep (the root, the ISC, the SEP preload '
            f'and the `pnon` service), the root-carry pair and a box of 300 s, record {BOOT33_RECORD}, boot 33 (section 0a: OBSERVED once); its approval is spent and this text neither gives nor assumes another. This record is rung 12: '
            f'its guest is rung 11\'s with the xART service added (one word of PARAMS); its pair and its runner are rung 11\'s, and its box is {box_s} s (section 0). It is not decided: approving the SHA-256 of this record is that '
            'decision, and it covers ONE boot of this stick (section 5c, THIS APPROVAL COVERS ONE BOOT). SNAPMON.BIN and SNAPREP.BIN are rung 11\'s (SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN 562b9b6e..., which ran in '
            'boots 28, 32 and 33); GUEST.DAT, PIN.DAT (the label and the digests) and PAYLOAD.MAN, which lists them, are this record\'s own; REPORT.DAT is the staged all-zero buffer as before.')


def other_differences(panel):
    """The sentence of section 3c on what else differs: made from the builder's own chunk comparison with rung 11's guest (tools/sp11_stick_bundle_rung12.py compare)."""
    d = panel['rung12']['diff']
    m, pre = d['medium'], d['preload']
    (word, old, new), = d['params']
    return (f'From rung 11\'s guest (GUEST.DAT {r12b.RUNG11_GUEST[:16].upper()}..., {d["guest_bytes"][0]:,} bytes, {r12b.RUNG11_CHUNK_COUNT} chunks, the one that rung 11\'s record builds and that boot 33 ran) this one has '
            f'the same {d["count"]} chunks in the same places, which the builder compares by SHA-256 with the table of rung 11\'s own bundle that it pins, and it refuses any other difference (PANEL_MISMATCH): {d["count"] - d["put_back"]} '
            f'chunks are rung 11\'s byte for byte (the {d["before"] - d["put_back"]} before the RAM disk that are not PARAMS, among them HANDOFF chunk 0 with its free-memory start 0X{d["avail"][1]:X} and boot_args\' device-tree length, and the '
            f'DEVICE_TREE chunk of {d["dt_bytes"][1]:,} bytes, {d["nodes"][1]} of {d["nodes"][0]} nodes, with `sepfw-loaded`, `SEPFW` and boot-ramdmg-extents as in rung 11; the preload, kind OTHER, {pre["bytes"]:,} bytes at 0X{pre["dest"]:X}, the SEP '
            f'firmware whole, SHA-256 {pre["sha256"][:8]}...; and the {m["chunks"]} chunks of the RAM disk, {m["zero"]} of them ZERO, {m["data_bytes"]:,} bytes of data and {m["zero_bytes"]:,} of zeros, from 0X{m["dest"]:X} to 0X{m["end"]:X}), and ONE, '
            f'the PARAMS chunk ({9232:,} bytes in both), differs in ONE word, and no other: PARAMS word {word} ({old:#x} to {new:#x}), the configuration word 4 of the SEP ASC model (the last of the 120 device models), its service '
            'flags: rom status 1, service bootstrap 2 and `pnon` 4 as in rung 11, and now the xART service 8. The builder checks that word to be 0XF, puts it back to 0X7 and holds the chunk to rung 11\'s SHA-256: that is the proof '
            'that this word is the whole difference (another flags word, a second changed word or an extra one is a mismatch, and not a silent difference). The service has no device-tree property, no PARAMS word of its own, no '
            'preload and no memory: rung 11\'s own difference from rung 10\'s guest, seven PARAMS words and three device-tree properties, is unchanged. The builder reads the medium back through its chunks, holds it to the GPT (probes/bootmedia.py inspect), the root '
            f'partition to the SHA-256 that the profile pins ({r11b.ROOT_SHA256[:8]}...) and the ISC partition to the image of rung 10\'s record ({d["isc"]["sha256"][:8]}...). The table has {d["table_room"]} entries of its 1,024 to spare. '
            f'GUEST.DAT is {d["guest_bytes"][1]:,} bytes, {"the same size as" if d["guest_bytes"][1] == d["guest_bytes"][0] else "another size than"} rung 11\'s, and has its own SHA-256 (docs/SP11-STICK-REAL.md section 2).')


def root_paragraphs(panel):
    """The paragraphs of section 3c on the xART service: what it is and where it comes from, what it cannot show, and how to tell this guest apart."""
    d, r = panel['rung12']['diff'], panel['rung12']
    what = (f'THE xART SERVICE (EXPERIMENTAL; the guest profile {PROFILE}, mark Z-, composed with rung 11\'s form). Rung 11\'s guest had the SEP ASC mailbox model at 0X282600000 (0X9000 bytes, device model kind 45) with its transport '
            'on and the flags 7 (rom status 1, service bootstrap 2, `pnon` 4; the flags 8, 16 and 32, the xART service, the refusal service and SKS, were off), with the interrupts 346 (the reply queue) and 343 (the request queue). This '
            'guest has the same model with the flags 15: the A16 chain\'s own `xars_refusal` field, which that chain added to its SEP profile in its profile j700ap-26A428-bootfb-xars (probes/guestprofile.py), and which the menu takes '
            'from the chain with nothing else (probes/guestprofile_m1.py bind_xars: the `sep_asc` that results is the chain\'s, never retyped). The code that serves it is in the monitor, compiled in without a gate (the symbols '
            'sep_xars_* and sep_service_admit are in the ELF of the profile build that was rebuilt byte for byte to this pair: a file read on the host, INFERRED; compat/sep-xars.c). WHAT THE MODEL DOES WITH IT, from the sources '
            '(INFERRED): at the shared-buffer handoff it publishes five replies together (the OS-active notification, `pnon`\'s two advertisement words and the xART endpoint\'s two: the queue holds eight), serves the endpoint\'s '
            'buffer negotiation (two buffers of 0X8000 bytes admitted through the SEP DART model, disjoint from `pnon`\'s), REFUSES the three Lynx queries (the chip serial number 0x0a, the public key 0x0b, the application hash '
            '0x20) with the status 1 and makes up no identity, answers the AP slot-info query (0x18) with two empty slots of 56 zero bytes and getFullEpochs (0x17) with 32 zero bytes (the kernel panics on any other length), and '
            'any other request on the endpoint is a monitor stop. The method that panicked boot 33 is then expected to return that status to its caller instead of panicking (the host report\'s offline replay of the method with the kernel\'s '
            'own code gives `client_refusal`, a return of the status 1: not a run under this monitor). THE PRELOAD and THE INTERRUPT lines are rung 11\'s and do not change (the preload is required by the monitor for any SEP '
            'service flag; the model\'s lines go to the virtual AIC, events 343 and 346, as a virtual IRQ). The builder reads the tree back property by property (GUEST_PROFILE_READBACK), compares the whole guest with rung 11\'s '
            '(Other differences, above) and holds the command line to the form (PANEL_MISMATCH). Whether the monitor\'s prepare accepts these PARAMS is not run here (UNKNOWN; flag 15 is among the values its own check lists).')
    cannot = ('WHAT THE xART SERVICE CANNOT SHOW (UNKNOWN unless a film says): that the SEP DART admission of the two xART buffers succeeds on this unit (the A16\'s did: this unit\'s is not known); that the endpoint '
              'advertisement is delivered and found by AppleSEPManager under this monitor in real time (the replays run the kernel\'s own code against the model and prove nothing about this monitor, the unit\'s timing or the '
              'guest\'s AIC driver); that AppleSEPXART and its clients (the call that panicked boot 33, softwareupdated\'s GetEpochs, AppleMobileApNonce) accept the refusal status, the empty slots and the 32 zero bytes without '
              'retrying or waiting; that the paging-off and shutdown handlers, which need the xART endpoint, do not then wait for a reply that the model does not give; that the other SEP services that this guest does not give '
              '(SKS, AppleKeyStore) do not wait or panic; and the model\'s traffic, which the page cannot count.')
    tell = (f'TELLS IT APART (INFERRED until it runs): PIN label {r["label"]}; INDEX=2 on the PAYLOAD LOADED line shows BYTES={r["guest_bytes"]} SHA={r["guest_sha16"]} (rung 11\'s: {r12b.RUNG11_GUEST_BYTES} bytes, the same size, '
            f'SHA={r12b.RUNG11_GUEST[:16].upper()}); the SNAPMON STAGE=PIN_OK line shows CHUNKS={d["count"]} (rung 11\'s: {r12b.RUNG11_CHUNK_COUNT}, the same) and the page\'s CHUNKS TOTAL={d["count"]}; INDEX=3\'s SHA is PIN.DAT\'s, '
            'which holds this record\'s own SHA-256: no record names it.')
    return (what, cannot, tell)


def profile_paragraphs(panel):
    """The paragraphs of section 3c on the guest profile: rung 11's (the withdrawn nodes, the clock, what is not claimed, the hazard and the result), with this profile's own first paragraph."""
    d = panel['rung12']['diff']
    base = r11.profile_paragraphs(rung11_view(panel))
    changes = (f'{r9.pp.LEAD}: {r9.pp.PREFIX}quiet-rtc-acm-sep-xars, mark Z-, composed with rung 12\'s form: the profile quiet-rtc-acm-sep (rung 11\'s: the quiet profile\'s device tree, {d["nodes"][1]} of {d["nodes"][0]} nodes, the PMU\'s '
               'clock bound at nub-spmi0, the credential manager\'s software mode, which adds acm_fastsim=1 to the command line, and the A16 chain\'s virtual SEP service with its preload) with the A16 chain\'s xART service '
               '(probes/guestprofile_m1.py bind_xars: the chain\'s own sep_asc with `xars_refusal`, nothing else). The tree is rung 11\'s byte for byte and so are the 120 models but for the SEP model\'s flags word. Against '
               f'rung 11\'s own guest it has the same {d["count"]} chunks, {d["count"] - d["put_back"]} of them byte for byte (Other differences, above), which the builder compares by SHA-256.')
    claimed = patched(base[3], ('that the virtual SEP service changes what launchd waits for or stops at (INFERRED: section 5d)',
                                'that the xART service changes what the SEP client that panicked boot 33, or launchd, waits for or stops at (INFERRED: section 5d)'),
                      ('they ran to launchd\'s panic in boot 28 and to a still log in boot 32, OBSERVED once each',
                       'they ran to launchd\'s panic in boot 28, to a still log in boot 32 and to a kernel panic in AppleSEPUserClient in boot 33, OBSERVED once each'))
    return (changes, *base[1:3], claimed, *base[4:])


def extra_paragraphs(panel):
    """The paragraphs of section 3c that only these records have, after the command line's: rung 11's (the PARAMS word, the acknowledge, what still stops the run, the panic path and the page), with the profile's
    paragraphs and the xART service's in place of rung 11's last ones."""
    view = rung11_view(panel)
    full = r11.extra_paragraphs(view)
    tail = len(r11.profile_paragraphs(view)) + len(r11.root_paragraphs(view))
    head = list(full[:-tail])
    head[0] = patched(head[0], ('for the records of rungs 4 to 11 only', 'for the records of rungs 4 to 12 only'))
    return (*head, *profile_paragraphs(panel), *root_paragraphs(panel))


def record_problems(text, panel):
    """What is wrong with `text`, the finished record of rung 12: the names of each sentence of pp.FALSE_FOR_A_PROFILE that it carries ('FALSE: ...') and 'MISSING' if a paragraph of profile_paragraphs is not in it."""
    flat = ' '.join(text.split())
    problems = [f'FALSE: {name}' for name, pattern in r9.pp.FALSE_FOR_A_PROFILE if r9.re.search(pattern, flat)]
    return problems + ['MISSING' for paragraph in profile_paragraphs(panel) if ' '.join(paragraph.split()) not in flat][:1]


def expect_text(run):
    """The paragraph of section 3c that stands where rung 3's and 4's what-the-run-may-end-as is: the prediction, the order of the classes and the falsifiers are section 5d's, in the operator's words."""
    return patched(r11.expect_text(run), ('NOT PASSED for rung 11 (section 5d)', 'NOT PASSED for rung 12 (section 5d)'),
                   ('from the host analysis of boots 24 to 28 and 32, of the BaseSystem image, of the ISC, of bs-early-tasks and of the SEP model: none of it has been seen with a SEP service',
                    'from the host analysis of boots 24 to 28, 32 and 33, of the BaseSystem image, of the ISC, of bs-early-tasks, of the SEP model and of the kernel\'s xART wait: none of it has been seen with the xART service'))


def label(panel, label_text):
    """The label paragraph of section 3c: rung 10's, with this record's label."""
    return patched(r10.label(panel, label_text), ('the mark M- of the guest profile quiet-rtc-acm (', 'the mark Z- of the guest profile quiet-rtc-acm-sep-xars ('),
                   (f'(rung 9\'s label, {r11b.r10b.RUNG9_LABEL}, had the same mark)',
                    f'(rung 11\'s label, {r12b.RUNG11_LABEL}, had the mark P-, rung 10\'s, {r11b.RUNG10_LABEL}, the mark M-)'))


def section_5d(panel, wait_s):
    """Section 5d of the record, the operator's words: tools/sp11_stick_bundle_panel_rung12d.py."""
    import sp11_stick_bundle_panel_rung12d as d
    return d.section_5d(panel, wait_s)


def __getattr__(name):
    """A hook or a constant that this module does not say again is rung 11's (and then rung 10's and rung 9's: pre_call, carry_rows, screen_text, stop_seen, word_text and the rest)."""
    if name.startswith('__'):
        raise AttributeError(name)
    return getattr(r11, name)
