# SPDX-License-Identifier: MIT
"""Rung 13 of the monitor entry run (docs/SP11-VIRTUAL-SEP.md section 8): rung 12's record with ONE changed word, the time box, 300 s to 90 s. Boot 34 ran rung 12's record (7f57bebf...ece3): the guest
passed the xART call that had panicked boot 33, launchd started its daemons, the text kept changing until 232.57 s of the film, and then the panel went blank, stayed dark 8.8 s and the Windows logo came: the Surface
restarted itself about 123 s after the MON CALL line (INFERRED: the line was not on the film), with no report page and no panic text; the box of 300 s was not reached (OBSERVED once; the coordinator's reading of the
film, files/result-boot34-film.md of the session). The cause is UNKNOWN: the host research (files/boot34-reset-report.md, a file and not a run) finds that every reset route that goes through the monitor ends in a stop
and a page, and leaves a platform-side restart that the monitor never sees (INFERRED). A box of 90 s makes the monitor's own stop timer end the run before that restart, so that the page can report. The box is PARAMS
word 24 (tools/sp11_stick_bundle_rung13.py): the monitor, the reporter, the runner, the profile and the 347 other chunks of GUEST.DAT are rung 12's, byte for byte.

`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 --panel console --time-box-s 90 --guest-profile j700ap-26A428-m1-quiet-rtc-acm-sep-xars --bigfile --ramdisk ... --root-hash ... --trust-cache ...
--isc-image ... --sptm-hvc-calls 0` is the one combination that builds it (tools/sp11_stick_bundle_chunks.py RUNG13_FORM), with the facts' build_label RUNG13 and the label M1RUN-ACKPANIC-Z-RUNG13. The profile and its mark Z-
are rung 12's, so the plan name differs by the facts' label alone. The guide's table PANEL takes its words by the key `console+cpu_boot_timeout_secs=360+let_panic+j700ap-26A428-m1-quiet-rtc-acm-sep-xars+isc+box90`
(tools/sp11_stick_bundle_panel_rungs.py KEY13, with the `key_tail` of the panel's facts). The words that it shares with rung 12 are tools/sp11_stick_bundle_panel_rung12.py's (a hook that this module does not define is
rung 12's, and then the earlier rungs'), called for rung 12's own box where the chain's sentences are written against 300 s, and `patched` asserts that a sentence of rung 12's that is kept with a change is in rung 12's
words exactly once, so that a change of those words cannot go unnoticed here. Section 5d is tools/sp11_stick_bundle_panel_rung13d.py's.

Evidence: EXPERIMENTAL, hardware NOT RUN. The keyed block of boot 34 is the coordinator's reading of one film, OBSERVED once; why the Surface restarted is UNKNOWN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung10 as r10  # noqa: E402
import sp11_stick_bundle_panel_rung12 as r12  # noqa: E402
import sp11_stick_bundle_rung13 as r13b  # noqa: E402

NUMBER = 13
PROFILE = ch.RUNG12_PROFILE                 # j700ap-26A428-m1-quiet-rtc-acm-sep-xars, as rung 12's
BOX_S, OLD_BOX_S, OLD_WAIT_S = ch.RUNG13_BOX_S, r13b.RUNG12_BOX_S, r9.BOX_S + 60     # the hooks of the chain are called for rung 12's box and its wait of 360 s, which their own sentences are written against
CPU_WAIT_S = r9.CPU_WAIT_S
patched = r9.patched
BOOT34_RECORD = f'{r13b.RUNG12_RECORD[:8]}...{r13b.RUNG12_RECORD[-5:]}'
STAND_HEAD = '0a. Where things stand (boots 20, 21, 23 to 28 and 32 to 34; one unit, one boot each; OBSERVED unless INFERRED)'
HEADER = patched(r12.HEADER, ('(rung 12: D9 panel handed,', f'(rung 13: the box of {BOX_S} s, D9 panel handed,'))
VERDICTS = (*r12.VERDICTS, 'RESTART, NO PAGE')


def keyed_lines(block, what):
    """The paragraphs of section 0a that are one run's result: a keyed block (ASCII, no claim without a label, never the word that the project keeps for what an independent run showed), with the verdicts of this
    record (rung 12's and the restart that boot 34 ended in). AssertionError for a verdict that this record is not for."""
    assert block['verdict'] in VERDICTS, f'the verdict of {what} is not one that rung 13 is the record for'
    for paragraph in block['words']:
        assert paragraph.isascii() and r9.pp.NEVER not in paragraph, 'a paragraph of a keyed block is not ASCII or uses the word that M1 records never use'
        assert any(label in paragraph for label in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT RUN')), 'a paragraph of a keyed block has no label'
    head = f'{what} (record {block["record"]}, {block["boot"]}; one unit, one boot; the operator\'s film, read by the coordinator): {what.upper()} {block["verdict"]}.'
    return (*m1t.wrap(head), *(line for paragraph in block['words'] for line in m1t.wrap(paragraph)))


# KEYED BLOCKS. Boots 32 and 33 are rung 12's own blocks, unchanged (the record fits its size cap without cutting them); boot 34 is the coordinator's reading of the operator's film
# (files/result-boot34-film.md of the session, 30 frames a second, the unit restarted before the end of it), BLURRY where the block says so: what that reading did not give is said to be UNKNOWN.
RUNG12 = dict(record=BOOT34_RECORD, boot='boot 34', verdict='RESTART, NO PAGE', words=(
    'THE GUEST RAN TO ITS DAEMONS WITH NO PANIC, AND THE SURFACE THEN RESTARTED ITSELF WITH NO REPORT PAGE (OBSERVED once; one camera, 242.1 s, 30 frames a second, BLURRY where said; plan M1RUN-ACKPANIC-Z-RUNG12, box 300 s). '
    'Film seconds: a static q1n1 page stood from 64.4 s to 109.2 s and the MON CALL line was never on the film, so the call is INFERRED at about 109.2 s (boot 33\'s offset); kernel text from 109.27 s; `hello, launchd` at '
    'about 115 s; `SEP EP 1 enabled` and the RecoveryOS note at 124.0 s; FIPS all tests PASSED at 126.8 s; `Early boot complete. Continuing system boot.` (launchd\'s clock 00:00:18.232087) at 130.5 s; `SEP EP 2 enabled` and '
    '`SEP EP 2 disabled` at 164.3 s; AppleSEPKeyStore lines `unexpected session uid: -1` and `operation failed (sel: 7 ret: e00002c2, -1)` at 183.4 s; `BootPolicy: assert: success` at 190.7 s; `disk1: device is write '
    'locked.` eight times in a row at 200.9 s; then the daemons (recoveryosd, Installer Progress, notifyd, tccd, cfprefsd, syslogd) to launchd\'s clock 00:00:24.06 (the last readable line, 232.57 s). No panic text, no '
    '`Timed out waiting`, no `BootPolicyUserClient`, no `GetCPSN` line, no report page, no `MON` text and no `POWER CYCLE` text were seen (NOT SEEN: sharp frames every 3 to 8 s from 112 s to 232 s, not exhaustive).',
    'THE END (OBSERVED once): the text was still changing at 232.57 s; at 232.63 s the panel was BLANK, within about 0.06 s, with no freeze before it; it stayed dark 8.8 s, and at 241.50 s the white four-pane Windows logo '
    'appeared and stayed to the end of the film (242.1 s). That is 123.4 s after the first kernel text (INFERRED: 123 s after the MON CALL line) and 132.3 s to the logo; the box of 300 s, which would have ended at about '
    '409 s, was not reached. The reflection in the dark panel shows the operator holding the phone steady from 214 s to the end, with no hand going to the Surface (OBSERVED). OPERATOR FACTS (OBSERVED (stated by the '
    'operator, not measured)): the Surface was on AC power and its battery was at 80 percent; the Windows logo appeared at 241.5 s of the film, and the operator then switched the unit off (to avoid the BitLocker '
    'recovery screen), so Windows never booted and no Windows event data exists. No cause is drawn from these facts; they only disfavour a thermal or battery cut (INFERRED). The stick was reported intact; the details '
    'are not in this text.',
    'UNKNOWN: WHAT RESTARTED THE SURFACE, whether the restart depends on the wall clock since the call or on what the guest does, the exact time of the MON CALL line, and what the '
    'monitor was doing at 232 s. The host research (files/boot34-reset-report.md, a file and not a run) finds that a reset by way of the monitor (the chip-reset window, WD1, an unknown SPTM or HVC call, an unmodelled '
    'device) would have stopped the run and printed a page first, and that the firmware watchdog is disarmed in every run (boots 32 and 33 ran 300.65 s: OBSERVED); what is left is a restart that the monitor never '
    'sees (INFERRED): a CPU or fabric stall followed by a secure or SoC watchdog bite, a hang in the monitor\'s return path, a firmware-first fatal error, or a power, thermal or embedded-controller event; the operator is '
    'not supported by the reflection. Each is INFERRED or UNKNOWN; none is read from the unit. This record\'s box tests it (section 5d).',))
BLOCKS = {'Rung 10': r12.RUNG10, 'Rung 11': r12.RUNG11, 'Rung 12': RUNG12}
OLD_BLOCKS_NOTE = r12.OLD_BLOCKS_NOTE
STICK_NOTE = patched(r12.STICK_NOTE, ('the stick after boot 33 is not read back in this text (UNKNOWN).', 'the stick after boot 33 is not read back in this text (UNKNOWN); the stick after boot 34 was reported intact (not re-read in this text).'))


def stand_extra(real):
    """The paragraphs that section 0a gets after boot 20's: rung 12's: the blocks of boots 32 and 33 as rung 12 has them, boot 34's, a line on rung 8 and the stick's."""
    lines = r10.stand_extra(real)
    first = next(i for i, line in enumerate(lines) if line.startswith('   Rung 4 (record'))
    at = next(i for i, line in enumerate(lines) if line.startswith('   Rung 8 (record'))
    stick = next(i for i, line in enumerate(lines) if line.startswith('   The stick after boots'))
    return (*lines[:first], *m1t.wrap(OLD_BLOCKS_NOTE), *(line for name, block in BLOCKS.items() for line in keyed_lines(block, name)), *lines[at:stick], *m1t.wrap(STICK_NOTE))


def __getattr__(name):
    """A hook or a constant that this module does not say again is rung 12's (and then rung 11's, rung 10's and rung 9's)."""
    if name.startswith('__'):
        raise AttributeError(name)
    return getattr(r12, name)


# ---- section 0 ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------
DECIDES = ('APPROVING THIS TEXT ALSO DECIDES FOUR THINGS. (1) D5\'\'\': A TIME BOX OF 90 s, shorter than the 300 s of the records of rungs 9 to 12 and shorter than the 120 s of rungs 6 to 8. The monitor\'s own stop timer '
           'ends the run 90 s after the guest\'s first instruction (the box counts from there, after the monitor\'s prepare, and not from the carry or the MON CALL line: probes/xnuboot/clock_timer.c, xnuboot_watchdog, a file read on '
           'the host), so the page is expected about 91 s after the MON CALL line (INFERRED: the TICKS of boots 27, 32 and 33 exceeded their boxes by 0.185 s, 0.65 s and 0.65 s). Boot 34 ran rung 12\'s record with a box of '
           '300 s, and the Surface restarted itself about 123 s after the first kernel text (OBSERVED once; about 123 s after the MON CALL line is INFERRED, the line was not on the film: section 0a): this box ends the run before that. AC power REQUIRED, one CPU loaded for up to 90 s after a carry of '
           'about two minutes, no temperature readout, and the exposure sums of section 0b and section 4, which are for 90 s. '
           '(2) A GUEST THAT IS RUNG 12\'S WITH ONE WORD CHANGED, THE BOX. GUEST.DAT is rung 12\'s (the one that boot 34 ran: rung 11\'s guest with the SEP model\'s service flags 15, which adds the xART service to `pnon`) '
           'but for PARAMS word 24, watchdog_seconds, which goes from 300 to 90: GUEST.DAT has the same size (1,933,128,512 bytes) and the same 348 chunks in the same places, and ONE chunk, PARAMS, differs, in that one word. '
           '(3) THE ROOT-CARRY PAIR AND THE BIG-FILE RUNNER, which ran in boots 28, 32, 33 and 34 and carried the 1.93 GB file (OBSERVED once each; section 5d): SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN 562b9b6e... '
           '(the monitor inside, 053a239f..., ran in boots 25 to 28 and 32 to 34) and Q1N1-PAYLOAD.EFI af76e0bf..., named again and unchanged. THE MONITOR DOES NOT CHANGE. The xART service that it serves to this guest ran '
           'in boot 34 (INFERRED: the guest passed the call that panicked boot 33 and the SEP lines of section 0a followed; the page has no SEP counter and no page came). (4) WHAT THE GUEST CAN REACH is rung 12\'s: a guest RAM of '
           '6,144 MiB at 0X880000000 with the preload and the RAM disk inside it, the panel range, and the SEP ASC mailbox window at 0X282600000 (0X9000 bytes), which the monitor serves and does not map; no new register, no '
           'new system-register class and no new store class (INFERRED from the placement arithmetic and compat/cpu-start-ack.h, a file and not a run). Nothing of this record writes to the stick but the Shell\'s marker file '
           '(section 0b): the runner reads it, and there is no host link; this approval is for that reach for up to the carry and the box.')
BOX_DECISION = (f'this record asks {BOX_S} s, shorter than the 300 s of the records of rungs 9 to 12 and longer than the 5 s that D5 and D8 decided, and approving this text decides it for this boot, with the exposure that '
                'section 4 gives, which D8 accepted for a box of 5 s only')
IDLE = ('the extra seconds are there to see the guest\'s course for as long as the box allows, which is less than the time at which boot 34\'s Surface restarted itself (about 123 s after the call: section 0a); a guest '
        'that waits is idle, and the box ends it, 90 s after its first instruction')
RESTART = (f'FOR THIS RECORD A RESTART BEFORE THE REPORT IS NONETHELESS A RESULT OF RUNG 13 (section 5d, class (ii)), though it is NOT A RESULT for M1. Inside a box of {BOX_S} s with the stock kernel running, whether the '
           'Surface restarts is UNKNOWN: boot 34, with a box of 300 s, restarted about 123 s after the call with no page, its guest in launchd\'s daemons (OBSERVED once; section 0a), and boots 27 and 32 spanned 120 s and '
           '300 s without a restart to the end of their films (OBSERVED once each); whether a box of 90 s ends the run before a restart, and whether the restart depends on what the guest does or on the clock, is what this '
           'record asks (section 5d, THE AIM).')
RESTART_CONTROL = ('That control ran no guest; the stock kernel ran inside a box of 120 s once, in boot 27, and for 300 s in boot 32 (an idle guest after launchd\'s boot tasks), without a restart to the end of their films, '
                   'and for about 123 s in boot 34 (a guest in launchd\'s daemons), at the end of which the Surface restarted itself with no page (OBSERVED once each). A guest that runs the processes after early boot is '
                   'UNTESTED for a stop at 90 s, and the argument above does not reach it.')
RAN = patched(r12.RAN, ('ran in its acknowledging build six times,', 'ran in its acknowledging build seven times,'),
              ('for 300.65 s (boot 33, the last 226 s after a panic), and in its plain build',
               'for 300.65 s (boot 33, the last 226 s after a panic) and for about 123 s (boot 34: INFERRED from the film; no page, the Surface restarted: what the monitor did at the end is UNKNOWN), and in its plain build'),
              ('which ran in boots 28, 32 and 33 (OBSERVED once each)', 'which ran in boots 28, 32, 33 and 34 (OBSERVED once each)'))
CONSOLE = patched(r12.CONSOLE, ('and boot 33, with the SEP preload: the kernel\'s log, launchd\'s text and panic text were on it', 'boot 33, with the SEP preload, and boot 34, with the xART service: the kernel\'s log, launchd\'s text and panic text were on it'),
                  ('what the acknowledge, let_panic and the withdrawn nodes do with the xART service is INFERRED and has not been seen (boot 33 saw them with the `pnon` service, for 300.65 s).',
                   'what the acknowledge, let_panic and the withdrawn nodes do with the xART service was seen in boot 34 for about 123 s, to the restart of the Surface (OBSERVED once; INFERRED from the film: what the monitor did at '
                   'the end is UNKNOWN).'))
RUNG = patched(r12.RUNG, ('each of rungs 1 to 11,', 'each of rungs 1 to 12,'),
               ('and with the virtual SEP service (rung 11, boot 33: section 0a), whose records', 'with the virtual SEP service (rung 11, boot 33: section 0a) and with its xART service (rung 12, boot 34: section 0a), whose records'),
               ('those of rungs 1 to 7 and 9 to 11 spent', 'those of rungs 1 to 7 and 9 to 12 spent'),
               ('this record is rung 12, the xART service,', f'this record is rung 13, the box of {BOX_S} s,'))
CARRY = patched(r12.CARRY, ('Boots 32 and 33 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record\'s file is the same size as boot 33\'s (1,933,128,512 bytes: one word of PARAMS differs)',
                            'Boots 32, 33 and 34 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record\'s file is the same size as boot 34\'s (1,933,128,512 bytes: one word of PARAMS, the box, differs)'))
GUEST_GETS_PATCHES = (('a map of 6,144 MiB ran in boots 28, 32 and 33, OBSERVED once each', 'a map of 6,144 MiB ran in boots 28, 32, 33 and 34, OBSERVED once each'),)
RAM_NOTE_PATCH = ('boots 28 and 32 a map of 6,144 MiB for 40.08 s and 300.65 s, and boot 33 one for 300.65 s, OBSERVED once each)',
                  'boots 28 and 32 a map of 6,144 MiB for 40.08 s and 300.65 s, boot 33 one for 300.65 s and boot 34 one for about 123 s (INFERRED from the film), OBSERVED once each)')


def old(hook):
    """`hook` called for rung 12's box and wait: the sentences of the chain that it calls (rungs 9 to 12) are written against 300 s and are patched here where they say what the box is."""
    return lambda real, box_s, wait_s: hook(real, OLD_BOX_S, OLD_WAIT_S)


def why_lines(real):
    """Section 0's paragraph for this record: why rung 13, the change, the prediction in a line and where the rest is."""
    r = real['panel_facts']['rung13']
    return m1t.wrap(f'WHY RUNG 13. Boot 34 (rung 12, record {BOOT34_RECORD}, box 300 s) ran: the guest passed the xART call that had panicked boot 33 (no panic text was seen), launchd started its daemons, and the Surface '
                    'then restarted itself about 123 s after the MON CALL line with no report page; the box was not reached (section 0a, OBSERVED once; the MON CALL line was not on the film, so its time is INFERRED). WHAT RESTARTED THE '
                    'SURFACE IS UNKNOWN: the host research finds that every reset route through the monitor would have ended in a stop and a page, so a restart that the monitor never sees is what is left (INFERRED; section 5d lists '
                    f'it). THIS RECORD CHANGES NOTHING BUT THE BOX: GUEST.DAT is {r["guest_bytes"]:,} bytes in {r["diff"]["diff"]["count"]} chunks, rung 12\'s size and count, and ONE chunk, PARAMS, differs, in ONE word, 24, the '
                    f'time box ({OLD_BOX_S} to {BOX_S}). The monitor\'s own stop timer then ends the run before the restart of boot 34, and the page, the one instrument that reports, can show the counters, the PC and the stop; whether '
                    'the Surface restarts anyway, and when, tells a restart that depends on what the guest does from one that depends on the clock (INFERRED; section 5d, THE AIM). THE MONITOR, THE REPORTER, THE RUNNER, THE '
                    'PROFILE, THE ISC, THE PRELOAD, THE COMMAND LINE (cpu_boot_timeout_secs=360: its CPU-start panic, about 362 s after the call, is far outside the box) AND THE PAIR ARE RUNG 12\'S. THE CLASSES, WHAT EACH ONE '
                    'SAYS AND WHAT TO FILM are in section 5d, in the operator\'s words (INFERRED; nothing of this has run).')


def hazard(real, box_s, wait_s):
    """The panel's bullet of 0b: rung 12's, with boot 34's course and what is UNKNOWN after it, and the box of this record."""
    text = r12.hazard(real, OLD_BOX_S, OLD_WAIT_S)
    return patched(text, ('(OBSERVED once: boots 21, 24, 25, 26, 27, 28, 32 and 33): from the MON CALL line', '(OBSERVED once: boots 21, 24, 25, 26, 27, 28, 32, 33 and 34): from the MON CALL line'),
                   ('and in boot 33, with the SEP preload and the `pnon` service, to a kernel panic in AppleSEPUserClient 74 s after the call (OBSERVED once each); what it does with the xART service as well is UNKNOWN: its code '
                    'has never run on the unit (it may return the refusal status and run the tasks that follow, wait at a SEP client that this guest does not serve (SKS, AppleKeyStore), panic in a SEP class, make the monitor stop '
                    'in the SEP window, at the SEP DART or at the virtual interrupt, or panic as boot 33 did; section 5d).',
                    'in boot 33, with the SEP preload and the `pnon` service, to a kernel panic in AppleSEPUserClient 74 s after the call, and in boot 34, with the xART service as well, past that call to launchd\'s daemons, '
                    'with no panic text, to the restart of the Surface about 123 s after the call (OBSERVED once each); what the guest does after 90 s is UNKNOWN (it may go on running daemons, wait at a SEP client that this '
                    'guest does not serve (SKS, AppleKeyStore), panic, or be stopped by the monitor\'s own timer first, which is this record\'s box; section 5d).'),
                   ('A box of 300 s, with a CPU that may be mostly idle after the first minute or so (INFERRED from boots 25 to 28), is a decision, D5\'\'\', that boot 32 tested once and which approving this text makes (section 0): '
                    'the longest run of the guest so far was boot 32\'s 300.65 s, whose film (ending 190 s into the call) showed no restart of the Surface to its end and whose page shows the box reached (OBSERVED once); boot '
                    '27\'s was 120.185 s (OBSERVED once).',
                    f'A box of {BOX_S} s, with a CPU that may be mostly idle after the first minute or so (INFERRED from boots 25 to 28), is a decision, D5\'\'\', which approving this text makes (section 0): it is shorter '
                    'than the longest runs of the guest, boot 27\'s 120.185 s, boot 32\'s and boot 33\'s 300.65 s (pages: OBSERVED once each) and boot 34\'s about 123 s to the restart of the Surface (INFERRED from the film).'),
                   (f'if the SNAPREP page is not on the screen {OLD_WAIT_S} seconds after the MON CALL line', f'if the SNAPREP page is not on the screen {wait_s} seconds after the MON CALL line'))


def word_text():
    """The paragraph of section 3c on cpu_boot_timeout_secs: rung 9's (through rung 12's), with its distance from the box said for this record's box."""
    return patched(r12.word_text(), (f'{r9.CPU_PANIC_AT_S - OLD_BOX_S} s outside the box of {OLD_BOX_S} s, so that the box ends the run if nothing else does;',
                                     f'{r9.CPU_PANIC_AT_S - BOX_S} s outside the box of {BOX_S} s, so that the box ends the run if nothing else does;'))


def extra_paragraphs(panel):
    """The paragraphs of section 3c that only these records have: rung 12's, with the sentence that is written against the box of 300 s said for this record's (how long the record runs), and the line that
    tells the guest apart from rung 12's in place of the one that tells it from rung 11's."""
    box_s = panel['run']['box_s']
    pairs = ((f'boot 32 300.65 s (OBSERVED once each), and this record runs up to {OLD_BOX_S} s.', f'boot 32 300.65 s and boot 33 300.65 s (OBSERVED once each; boot 34 ran about 123 s: INFERRED from the film), and this record runs up to {box_s} s.'),)
    paragraphs = list(r12.extra_paragraphs(panel))
    for old, new in pairs:
        hits = [i for i, text in enumerate(paragraphs) if old in ' '.join(text.split())]
        assert len(hits) == 1, f'rung 12\'s words have changed under rung 13: {old[:60]!r} is not in them exactly once'
        paragraphs[hits[0]] = patched(paragraphs[hits[0]], (old, new))
    at = [i for i, text in enumerate(paragraphs) if 'Against rung 11\'s own guest it has the same 348 chunks' in ' '.join(text.split())]
    assert len(at) == 1, 'the profile paragraph of rung 12 has changed under rung 13'
    paragraphs.insert(at[0] + 1, 'Against rung 11\'s guest the PARAMS chunk of this record differs in two words, 24 (the box, 300 to 90) and 1050 (the SEP model\'s service flags, 7 to 15); the builder compares it with rung 12\'s, '
                                 'which is the one that boot 34 ran.')
    assert paragraphs[-3:] == list(r12.root_paragraphs(panel)), 'rung 12\'s paragraphs on the xART service are not the last three'
    paragraphs[-3:] = root_paragraphs(panel)
    return tuple(paragraphs)


def d8_decision(real, box_s, wait_s):
    """0b and section 4, beside the exposure: rung 12's, for the box of this record."""
    text = r12.d8_decision(real, OLD_BOX_S, OLD_WAIT_S)
    return patched(text, (f'for this box of {OLD_BOX_S} s, which the approvals of rungs 9 to 11 took for boots 28, 32 and 33 and which boot 32 spanned to the watchdog (OBSERVED once), approving this text decides it again (section 0)',
                          f'for this box of {BOX_S} s, which is shorter than the {OLD_BOX_S} s that the approvals of rungs 9 to 12 took for boots 28, 32, 33 and 34 (boot 32 spanned it to the watchdog: OBSERVED once), approving this '
                          'text decides it (section 0)'),
                   ('so its digests and copy are INFERRED to take about 26.4 s (boot 33\'s own figure is not in this text)', 'so its digests and copy are INFERRED to take about 26.4 s (the figures of boots 33 and 34 are not in this text)'))


def decided(real, box_s, wait_s):
    """Section 0, after the decisions of 2026-11-17: the answer of 2026-11-19 (the box of 120 s) and what the approvals of rungs 9 to 12 and this record add."""
    first, *rest = m1t.wrap(f'the time box of rungs 6 to 8 was 120 s, with AC power REQUIRED, one CPU loaded for up to 120 s and no temperature readout (D8\'). The approvals of rungs 9 to 12 took {OLD_BOX_S} s for boots 28, 32, 33 '
                            f'and 34 (D5\'\'\'), and boots 32 and 33 spanned it to the watchdog; this record asks {BOX_S} s, which approving this text decides for this boot. Sections 0b and 4 give the exposure.', first=8, rest=8)
    return (*m1t.wrap('Decided by the operator on 2026-11-19 (the answer "let\'s go with 120 seconds", quoted from the app, to the question whether the box of rung 6\'s record should be 120 s or 60 s):'),
            '   ' + 'D5\'\''.ljust(5) + first[8:], *rest)


FILM_AFTER_S = 200                      # the film runs this long after the report page (boots 25 to 33 asked 120 s): the unit's own restart of boot 34 came 123 s after the call, 32 s after the page of this record's box
T0_TEXT = 'the MON CALL line, or, if it is not on the film (it was not in boot 34: a static q1n1 page stood until the kernel\'s text cleared the panel), the first frame in which the panel is cleared and shows the kernel\'s text'


def step4(guest, label):
    """5c, step 4: rung 12's, with its comparison made with rung 12's own guest (the digits of GUEST.DAT, PIN.DAT's label and PAYLOAD.MAN's differ from rung 12's; the size and the chunk count are rung 12's)."""
    text = patched(r12.step4(guest, label), ('are rung 11\'s (the root-carry pair, which ran in boots 28, 32 and 33)', 'are rung 12\'s (the root-carry pair, which ran in boots 28, 32, 33 and 34)'),
                   ('(OBSERVED once in boots 28, 32 and 33: they came after', '(OBSERVED once in boots 28, 32, 33 and 34: they came after'),
                   (f'(rung 11\'s: {r13b.RUNG12_GUEST_BYTES} bytes, the same size, SHA={r12.r12b.RUNG11_GUEST[:16].upper()})', f'(rung 12\'s: {r13b.RUNG12_GUEST_BYTES} bytes, the same size, SHA={r13b.RUNG12_GUEST[:16].upper()}; '
                                                                                                                  'the panel\'s font draws 0 and 8 alike, which boot 34\'s film showed on this very line, so compare the other fifteen digits too)'),
                   (f'(rung 11\'s record gave LABEL={r12.r12b.RUNG11_LABEL} CHUNKS={r12.r12b.RUNG11_CHUNK_COUNT};', f'(rung 12\'s record gave LABEL={r13b.RUNG12_LABEL} CHUNKS={r13b.RUNG12_CHUNK_COUNT};'))
    return ' ' + text


def film_text(prev, real, box_s, wait_s):
    """Step 2 of 5c: rung 12's words (`prev`), for the film of this record (until 200 s after the page or the Surface's restart, whichever is first; the charger's state said aloud; nothing touched)."""
    text = prev(real, box_s, wait_s)
    import sp11_stick_bundle_panel_rung11d as d11
    import sp11_stick_bundle_panel_rung5 as r5
    old_s = (f'The film runs about {d11.film_min(box_s)} minutes for this box (the Shell\'s countdown and the runner\'s first lines, the carry of about two minutes as boot 32\'s was, the call of {box_s} s, the stop and '
             f'{r5.FILM_AFTER_S} s after the report page: an estimate, not a measurement)')
    new_s = (f'The film runs about {-(-(d11.CARRY_FILM_S + box_s + FILM_AFTER_S) // 60)} minutes for this box (the Shell\'s countdown and the runner\'s first lines, the carry of about two minutes as boot 32\'s was, the call of {box_s} s, '
             f'the stop and {FILM_AFTER_S} s after the report page: an estimate, not a measurement)')
    return (' ' if text.startswith(' ') else '') + patched(text, (old_s, new_s),
                                                        ('and film WITHOUT STOPPING: boot 33\'s panic came 74 s after the call (section 5d, THE FILM).',
                                                         'and film WITHOUT STOPPING, not even when the page appears: boot 34\'s Surface restarted itself about 123 s after the call with nothing on the film to say why (section 5d, THE FILM). '
                                                         'At the start say aloud on the video whether the charger is connected and the battery\'s percentage (AC power is REQUIRED; the operator stated that boot 34 was on AC power at 80 percent battery, which is not a measurement). DO NOT TOUCH THE '
                                                         'SURFACE from the Shell\'s countdown to the end of the film but as steps 3 to 7 say: no key, no button, no cable, no hand on it; a restart by itself is part of what this record asks, and a touch would hide it.'))


def film_until(prev, real, box_s, wait_s):
    return patched(prev(real, box_s, wait_s), ('and the box until 120 seconds after the SNAPREP report page has appeared, or, if it never appears,',
                                              f'and the box until {FILM_AFTER_S} seconds after the SNAPREP report page has appeared, or until the Surface restarts by itself, whichever comes first, or, if neither happens,'))


def step5(prev, real, box_s, wait_s):
    return prev(real, box_s, wait_s) + f' Count them from {T0_TEXT}.'


def step7(prev, real, box_s, wait_s):
    return prev(real, box_s, wait_s) + (' FOR THIS RECORD A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 13 (section 5d, class (ii)): say on the video the time of the first dark frame and what the panel does next (a logo, a menu, '
                                        'the Shell\'s countdown), then, once the logo has been on for 10 seconds, switch the unit off as before (not a failure: do not let Windows boot, a BitLocker recovery screen may come) and note the time of day.')


def no_result(prev, real, box_s, wait_s):
    return patched(prev(real, box_s, wait_s), ('or a restart of the Surface, before STAGE=DONE and the SNAPREP page have been on the screen, or a film that does not show them',
                                              'or a restart of the Surface, before STAGE=DONE and the SNAPREP page have been on the screen (a result of rung 13 all the same: section 5d, class (ii)), or a film that does '
                                              'not show them'))


STEP6 = (f' For this record wait until {FILM_AFTER_S} seconds after the SNAPREP page appeared, by the film, or until the Surface restarts by itself, whichever comes first, before any FORCE OFF (a margin, not a measurement), '
         'and touch nothing meanwhile. If the Surface restarts on its own again, keep filming until the logo that appears has been on the panel for 10 seconds, say the time on the video, then switch the unit off at '
         'the logo as before (this is not a failure: do not let Windows boot, a BitLocker recovery screen may come) and note the time of day; touch nothing before that. If a second camera or phone is at hand, '
         'take a SHARP PHOTOGRAPH OF THE REPORT PAGE as soon as it is up, without stopping the film: the page may not stay. After those 200 seconds, and before FORCE OFF, if the page is still up, take three sharp still photographs '
         'of the part of the panel left of the report page (about its left 55 percent), close and without glare, one of its top band, one of its middle and one of its bottom, so that the text on it can be read, and a fourth of '
         'the whole report page, so that its lines can be read (asked, not required; section 5d, which says what to do if a panic is on the panel).')


def in_short(panel):
    """The summary of section 3c."""
    d = panel['rung13']['diff']['diff']
    return ('In short. This record is rung 13: rung 12\'s record (boot 34: section 0a) with ONE word of PARAMS changed, 24, the time box, from 300 to 90 (the other '
            f'{d["count"] - 1} chunks of GUEST.DAT, the SEP preload and the RAM disk among them, are rung 12\'s byte for byte, and the file is the same size). The monitor\'s stop timer then ends the run 90 s after the guest\'s first '
            'instruction, before the restart that ended boot 34 about 123 s after the call, so that the page can report. Before the guest runs, the carry takes about two minutes, as in boots 32 to 34: the runner\'s progress '
            'lines for 1.9 GB, a page that stands still for the sweep and the bounce, and the wrapper\'s digests, copy and verify. What it expects, what falsifies that and what counts as a result are in section 5d, in the '
            'operator\'s words; this section is the evidence for them.')


def intro(panel):
    """The introduction of section 3c: rung 12 is the run before; this record changes its box."""
    box_s = panel['run']['box_s']
    return (f'Rung 12 is the run before this one: the panel as the console with the CPU-start stores acknowledged, let_panic, cpu_boot_timeout_secs=360, the guest profile quiet-rtc-acm-sep-xars (the root, the ISC, the SEP preload '
            f'and the `pnon` and xART services), the root-carry pair and a box of 300 s, record {BOOT34_RECORD}, boot 34 (section 0a: OBSERVED once); its approval is spent and this text neither gives nor assumes another. This '
            f'record is rung 13: its guest is rung 12\'s with the box changed (one word of PARAMS); its pair and its runner are rung 12\'s, and its box is {box_s} s (section 0). It is not decided: approving the SHA-256 of this '
            'record is that decision, and it covers ONE boot of this stick (section 5c, THIS APPROVAL COVERS ONE BOOT). SNAPMON.BIN and SNAPREP.BIN are rung 12\'s (SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN 562b9b6e..., '
            'which ran in boots 28, 32, 33 and 34); GUEST.DAT, PIN.DAT (the label and the digests) and PAYLOAD.MAN, which lists them, are this record\'s own; REPORT.DAT is the staged all-zero buffer as before.')


def other_differences(panel):
    """The sentence of section 3c on what else differs: made from the builder's own comparison with rung 12's finished table (tools/sp11_stick_bundle_rung13.py compare)."""
    c = panel['rung13']['diff']
    d, (word, old, new) = c['diff'], c['params'][0]
    return (f'From rung 12\'s guest (GUEST.DAT {r13b.RUNG12_GUEST[:16].upper()}..., {d["guest_bytes"][0]:,} bytes, {d["count"]} chunks, the one that rung 12\'s record builds and that boot 34 ran) this one has the same {d["count"]} '
            f'chunks in the same places. The builder puts the box back from {new} to {old} in the PARAMS chunk (after checking that it is {new}), holds that chunk to the SHA-256 of rung 12\'s own ({r13b.RUNG12_PARAMS_SHA256[:8]}...), '
            f'gives the guest so restored to rung 12\'s comparison with rung 11\'s table (every other chunk by SHA-256, HANDOFF chunk 0 and the device tree of {d["dt_bytes"][1]:,} bytes by their data, the SEP preload, the RAM disk of '
            f'{d["medium"]["chunks"]} chunks, the GPT, the root and the ISC) and holds the whole restored table of {d["count"]} rows to the SHA-256 of rung 12\'s ({c["table_sha256"][:8]}...), and refuses any other difference '
            f'(PANEL_MISMATCH): {d["count"] - 1} chunks are rung 12\'s byte for byte, and ONE, the PARAMS chunk ({9232:,} bytes in both), differs in ONE word, and no other: PARAMS word {word}, watchdog_seconds ({old} to {new}), the '
            'monitor\'s time box, which it reads whole and which the root-carry pair accepts up to 1,200 s. Rung 12\'s own difference from rung 11\'s (the flags word 1050, 7 to 15, the xART service) is unchanged and is '
            f'section 0a\'s. The builder reads the medium back through its chunks, holds it to the GPT (probes/bootmedia.py inspect), the root partition to the SHA-256 that the profile pins ({r13b.r12b.ROOT_SHA256[:8]}...) '
            f'and the ISC partition to the image of rung 10\'s record ({d["isc"]["sha256"][:8]}...). The table has {d["table_room"]} entries of its 1,024 to spare. GUEST.DAT is {panel["rung13"]["guest_bytes"]:,} bytes, '
            f'{"the same size as" if panel["rung13"]["guest_bytes"] == d["guest_bytes"][0] else "another size than"} rung 12\'s, and has its own SHA-256 (docs/SP11-STICK-REAL.md section 2).')


def root_paragraphs(panel):
    """The paragraphs of section 3c on the xART service: rung 12's, with the line that tells this guest from rung 12's (its own label and digest) in place of the one that tells rung 12's from rung 11's."""
    what, cannot, _ = r12.root_paragraphs(panel)
    what = patched(what, ('compares the whole guest with rung 11\'s (Other differences, above)', 'compares the whole guest with rung 12\'s, which it compares with rung 11\'s (Other differences, above)'))
    r = panel['rung13']
    tell = (f'TELLS IT APART FROM RUNG 12\'S (INFERRED until it runs): PIN label {r["label"]} (rung 12\'s: {r13b.RUNG12_LABEL}); INDEX=2 on the PAYLOAD LOADED line shows BYTES={r["guest_bytes"]} SHA={r["guest_sha16"]} '
            f'(rung 12\'s: {r13b.RUNG12_GUEST_BYTES} bytes, the same size, SHA={r13b.RUNG12_GUEST[:16].upper()}); the SNAPMON STAGE=PIN_OK line shows CHUNKS={r["diff"]["diff"]["count"]} (rung 12\'s: {r13b.RUNG12_CHUNK_COUNT}, '
            f'the same) and the page\'s CHUNKS TOTAL, and MON IMAGE ... BOX_S={BOX_S} (rung 12\'s: {OLD_BOX_S}); INDEX=3\'s SHA is PIN.DAT\'s, which holds this record\'s own SHA-256: no record names it.')
    return (what, cannot, tell)


def expect_text(run):
    """The paragraph of section 3c that stands where rung 3's and 4's what-the-run-may-end-as is: the classes and the prediction are section 5d's, in the operator's words."""
    return patched(r12.expect_text(run), ('NOT PASSED for rung 12 (section 5d)', 'class (ii) of rung 13 (section 5d)'),
                   ('of the SEP model and of the kernel\'s xART wait: none of it has been seen with the xART service', 'of the SEP model and of the kernel\'s xART wait, and of boot 34: none of it has been seen with a box of 90 s'))


def label(panel, label_text):
    """The label paragraph of section 3c: rung 12's, with this record's label."""
    return patched(r12.label(panel, label_text), ('(rung 11\'s label, M1RUN-ACKPANIC-P-RUNG11, had the mark P-,', f'(rung 12\'s label, {r13b.RUNG12_LABEL}, had the same mark and the facts\' label RUNG12; rung 11\'s, M1RUN-ACKPANIC-P-RUNG11, had the mark P-,'))


def section_5d(panel, wait_s):
    """Section 5d of the record, the operator's words: tools/sp11_stick_bundle_panel_rung13d.py."""
    import sp11_stick_bundle_panel_rung13d as d
    return d.section_5d(panel, wait_s)


SILENCE_TAIL_PATCHES = (('The 360 s leave about 15 s of margin over section 4\'s bound for the clean of this guest (44.6 s: 300 + 44.6 = 344.6)', 'The 150 s leave about 15 s of margin over section 4\'s bound for the clean of this guest (44.6 s: 90 + 44.6 = 134.6)'),
                        ('The wait is 120 s after the STAGE=DONE line for this record', f'The wait is {FILM_AFTER_S} s after the STAGE=DONE line for this record, or until the Surface restarts by itself'))


def guide_words(base):
    """The guide's PANEL entry of this record: rung 12's (`base`), with the words that this module says again."""
    def wrap(hook, key):
        return lambda real, box_s, wait_s: hook(base[key], real, box_s, wait_s)
    return {**base, 'decides': DECIDES, 'hazard': hazard, 'rung': RUNG, 'why': why_lines, 'stand': stand_extra, 'stand_head': STAND_HEAD, 'console': CONSOLE, 'ran': RAN, 'idle': IDLE, 'restart': RESTART,
            'restart_c': RESTART_CONTROL, 'box_decision': BOX_DECISION, 'd8_decision': d8_decision, 'decided': decided, 'carry': CARRY, 'guest_gets': patched(base['guest_gets'], *GUEST_GETS_PATCHES),
            'ram_note': patched(base['ram_note'], RAM_NOTE_PATCH), 'step4': step4, 'film': wrap(film_text, 'film'), 'film_until': wrap(film_until, 'film_until'), 'step5': wrap(step5, 'step5'), 'step6': STEP6,
            'step7': wrap(step7, 'step7'), 'no_result': wrap(no_result, 'no_result'), 'silence_tail': patched(base['silence_tail'], *SILENCE_TAIL_PATCHES)}
