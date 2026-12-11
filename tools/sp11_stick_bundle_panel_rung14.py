# SPDX-License-Identifier: MIT
"""Rung 14 of the monitor entry run (docs/SP11-VIRTUAL-SEP.md section 9): rung 13's record with ONE changed word, the time box, 90 s to 110 s. Boot 35 ran rung 13's record (29437efe...52b1d): the monitor ended
the run itself at its box (MON STOP WATCHDOG, PANIC=0, TICKS 1,740,488,402 = 90.65 s) and its page stood to the end of the film and of two photographs taken after it, with no restart of the Surface to q1n1's UPTIME
162 s (OBSERVED once; the coordinator's reading of the film and the photographs, files/result-boot35.md of the session, whose page digits are text recognition with '?' marks and are not used here). Boot 34 (rung 12's
record, a box of 300 s) had restarted by itself about 123 s after the first kernel text. Boots 32 and 33 stood their page to q1n1's UPTIME of about 350 s without a restart, so a bound on that clock alone is
excluded (OBSERVED once each); what is UNKNOWN is whether the restart needs the guest to run longer than boot 35's 90.65 s, or is something else. A box of 110 s ends the run about 13 s before boot 34's restart point
(INFERRED), shows the guest closer to that event, and tells whether the guest survives to 110 s. The box is PARAMS word 24 (tools/sp11_stick_bundle_rung14.py): the monitor, the reporter, the runner, the profile, the
ISC, the preload, the command line and the 347 other chunks of GUEST.DAT are rung 13's, which are rung 12's, byte for byte.

`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 --panel console --time-box-s 110 --guest-profile j700ap-26A428-m1-quiet-rtc-acm-sep-xars --bigfile --ramdisk ... --root-hash ... --trust-cache ...
--isc-image ... --sptm-hvc-calls 0` is the one combination that builds it (tools/sp11_stick_bundle_chunks.py RUNG14_FORM), with the facts' build_label RUNG14 and the label M1RUN-ACKPANIC-Z-RUNG14. The profile and its mark
Z- are rung 12's, so the plan name differs by the facts' label alone. The guide's table PANEL takes its words by the key `console+cpu_boot_timeout_secs=360+let_panic+j700ap-26A428-m1-quiet-rtc-acm-sep-xars+isc+box110`
(tools/sp11_stick_bundle_panel_rungs.py KEY14). The words that it shares with rung 13 are tools/sp11_stick_bundle_panel_rung13.py's (a hook that this module does not define is rung 13's), and `patched` asserts that
a sentence of rung 13's that is kept with a change is in rung 13's words exactly once, so that a change of those words cannot go unnoticed here. Section 5d is tools/sp11_stick_bundle_panel_rung14d.py's.

Evidence: EXPERIMENTAL, hardware NOT RUN. The keyed block of boot 35 is the coordinator's reading of one film and two photographs, OBSERVED once; why the Surface restarted in boot 34 is UNKNOWN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung10 as r10  # noqa: E402
import sp11_stick_bundle_panel_rung13 as r13  # noqa: E402
import sp11_stick_bundle_rung14 as r14b  # noqa: E402

NUMBER = 14
PROFILE = ch.RUNG12_PROFILE                 # j700ap-26A428-m1-quiet-rtc-acm-sep-xars, as rungs 12 and 13
BOX_S, OLD_BOX_S = ch.RUNG14_BOX_S, r14b.RUNG13_BOX_S
patched = r9.patched
BOOT35_RECORD = f'{r14b.RUNG13_RECORD[:8]}...{r14b.RUNG13_RECORD[-5:]}'
STAND_HEAD = '0a. Where things stand (boots 20, 21, 23 to 28 and 32 to 35; one unit, one boot each; OBSERVED unless INFERRED)'
HEADER = patched(r13.HEADER, ('(rung 13: the box of 90 s,', f'(rung 14: the box of {BOX_S} s,'))
VERDICTS = (*r13.VERDICTS, 'PAGE, NO RESTART')


def keyed_lines(block, what):
    """The paragraphs of section 0a that are one run's result: rung 13's rules (ASCII, a label in every paragraph, never the word that the project keeps for what an independent run showed), with the
    verdicts of this record's (rung 13's and boot 35's). AssertionError for a verdict that this record is not for."""
    assert block['verdict'] in VERDICTS, f'the verdict of {what} is not one that rung 14 is the record for'
    for paragraph in block['words']:
        assert paragraph.isascii() and r9.pp.NEVER not in paragraph, 'a paragraph of a keyed block is not ASCII or uses the word that M1 records never use'
        assert any(label in paragraph for label in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT RUN')), 'a paragraph of a keyed block has no label'
    head = f'{what} (record {block["record"]}, {block["boot"]}; one unit, one boot; the operator\'s film, read by the coordinator): {what.upper()} {block["verdict"]}.'
    return (*m1t.wrap(head), *(line for paragraph in block['words'] for line in m1t.wrap(paragraph)))


# Boot 35 is the coordinator's reading of the operator's film (59.94 frames a second, about 220 s, which ended 10 s after the page appeared) and of two photographs of the page taken after the film. The page values
# are those that the coordinator read from the photographs; the text recognition of the digits that the film report carries ('?' marks) is not used. Film seconds of the guest's lines are INFERRED (text
# recognition and frame brightness, no frame read by eye); what the film did not give is said to be UNKNOWN.
RUNG13 = dict(record=BOOT35_RECORD, boot='boot 35', verdict='PAGE, NO RESTART', words=(
    'THE MONITOR ENDED THE RUN AT ITS BOX, THE PAGE STOOD TO THE END OF THE FILM AND NO RESTART WAS SEEN (OBSERVED once; plan M1RUN-ACKPANIC-Z-RUNG13, box 90 s). The page: MON STOP WATCHDOG PC=0XFFFFFE000B97D268 '
    'A=0X56000080, EXIT SPSR=0X60400204, TICKS=1740488402 (90.65 s at 19.2 MHz: 0.65 s over the box, as boots 32 and 33), TRAPS=8759066 STEPS=520975 CALLS=551781 IRQS=23175, PANIC=0 UNDEF=0 ABORTS=0, MMIORD=4738 '
    'MMIOWR=10 UARTTX=0, GIC RESTORE CLEAN=YES (the panel\'s font draws 0 and 8 alike: PC, A, SPSR, TICKS, TRAPS, STEPS, CALLS, IRQS and PANIC are read from the photographs; ABORTS, UNDEF, MMIORD, MMIOWR and UARTTX come from the film report\'s text recognition and were not read by eye). The guest\'s last launchd stamp was about 00:00:18.7 (INFERRED: text recognition); `BootPolicy: assert: success` and `disk1: device is write locked.` lines were on the panel (INFERRED: text recognition; none of them is promised by any record), and no panic text, no `Timed out waiting` and no `GetCPSN` line was seen.',
    'WHAT IT SHOWS (INFERRED; one boot): the monitor\'s own stop timer ends this guest in launchd\'s daemons, and its stop and return path work with it. The SPSR is EL1t with only the debug mask set (IRQ, FIQ and '
    'SError open) and the PC is not the idle `wfi` of boot 32: the guest was running, not in a panic spin. The film shows the guest as in boot 34, about 11 s later (INFERRED: the kernel\'s text began at about 120 s of '
    'this film, 109.27 s in boot 34; text recognition and brightness, no frame read by eye); the MON CALL line was not found on the film, and its time, about 119.8 s, is INFERRED from the page\'s time and TICKS.',
    'UNKNOWN: WHETHER THE RESTART OF BOOT 34 NEEDS THE GUEST TO RUN LONGER THAN 90.65 s, or is something else. The film ended about 10 s after the page appeared (q1n1 UPTIME about 147 s) and the two photographs, with the '
    'page still up, were taken at UPTIME 155 s and 162 s (the heading\'s values; INFERRED: call + about 108 s and 115 s): 6 to 8 s short of boot 34\'s restart at UPTIME about 168 s (call + about 123 s). So boot 35 '
    'does NOT rule out a restart a fixed time after the call; boots 32 and 33 (a page to UPTIME about 350 s, no restart) exclude a bound on q1n1\'s UPTIME alone. The cause of boot 34\'s restart, the exact time of its '
    'MON CALL line and the state of the stick after boot 35 are UNKNOWN. This record\'s box of 110 s asks the first (section 5d).',))
BLOCKS = {**r13.BLOCKS, 'Rung 13': RUNG13}
STICK_NOTE = r13.STICK_NOTE


def stand_extra(real):
    """The paragraphs that section 0a gets after boot 20's: rung 13's, with the keyed block of boot 35 after boot 34's."""
    lines = r10.stand_extra(real)
    first = next(i for i, line in enumerate(lines) if line.startswith('   Rung 4 (record'))
    at = next(i for i, line in enumerate(lines) if line.startswith('   Rung 8 (record'))
    stick = next(i for i, line in enumerate(lines) if line.startswith('   The stick after boots'))
    return (*lines[:first], *m1t.wrap(r13.OLD_BLOCKS_NOTE), *(line for name, block in BLOCKS.items() for line in keyed_lines(block, name)), *lines[at:stick], *m1t.wrap(STICK_NOTE))


def __getattr__(name):
    """A hook or a constant that this module does not say again is rung 13's (and then rung 12's and the older rungs')."""
    if name.startswith('__'):
        raise AttributeError(name)
    return getattr(r13, name)


def again(text, *pairs):
    """`text` with `pairs` put in place once each (AssertionError unless `old` is in it exactly once), keeping the leading space that the guide's joins expect."""
    return (' ' if text.startswith(' ') else '') + patched(text, *pairs)


# ---- section 0 ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------
DECIDES = patched(
    r13.DECIDES,
    ("(1) D5''': A TIME BOX OF 90 s, shorter than the 300 s of the records of rungs 9 to 12 and shorter than the 120 s of rungs 6 to 8.",
     f"(1) D5''': A TIME BOX OF {BOX_S} s, shorter than the 300 s of the records of rungs 9 to 12 and than the 120 s of rungs 6 to 8, and {BOX_S - OLD_BOX_S} s longer than the {OLD_BOX_S} s of rung 13."),
    ("The monitor's own stop timer ends the run 90 s after", f"The monitor's own stop timer ends the run {BOX_S} s after"),
    ("so the page is expected about 91 s after the MON CALL line (INFERRED: the TICKS of boots 27, 32 and 33 exceeded their boxes by 0.185 s, 0.65 s and 0.65 s).",
     f"so the page is expected about {BOX_S + 1} s after the MON CALL line (INFERRED: the TICKS of boots 27, 32, 33 and 35 exceeded their boxes by 0.185 s, 0.65 s, 0.65 s and 0.65 s)."),
    ("the line was not on the film: section 0a): this box ends the run before that. AC power REQUIRED, one CPU loaded for up to 90 s after a carry of about two minutes, no temperature readout, and the exposure sums of section 0b and section 4, which are for 90 s.",
     "the line was not on the film: section 0a). Boot 35 ran rung 13's record with a box of 90 s: the monitor ended the run itself, the page stood to the end of the film and no restart was seen, but the last photograph, with the page still up, was taken "
     f"6 to 8 s before boot 34's restart point (INFERRED from the heading's UPTIME values; section 0a). This box ends the run about {123 - BOX_S} s before that point (INFERRED). AC power REQUIRED, one CPU loaded for up to {BOX_S} s after a carry of "
     f"about two minutes, no temperature readout, and the exposure sums of section 0b and section 4, which are for {BOX_S} s."),
    ("(2) A GUEST THAT IS RUNG 12'S WITH ONE WORD CHANGED, THE BOX. GUEST.DAT is rung 12's (the one that boot 34 ran: rung 11's guest with the SEP model's service flags 15, which adds the xART service to `pnon`) but for PARAMS word 24, watchdog_seconds, which goes from 300 to 90:",
     "(2) A GUEST THAT IS RUNG 13'S WITH ONE WORD CHANGED, THE BOX. GUEST.DAT is rung 13's (the one that boot 35 ran: rung 12's guest, which boot 34 ran, with the box 90 s; rung 12's is rung 11's guest with the SEP "
     f"model's service flags 15, which adds the xART service to `pnon`) but for PARAMS word 24, watchdog_seconds, which goes from {OLD_BOX_S} to {BOX_S}:"),
    ("which ran in boots 28, 32, 33 and 34 and carried the 1.93 GB file", "which ran in boots 28, 32, 33, 34 and 35 and carried the 1.93 GB file"),
    ("ran in boots 25 to 28 and 32 to 34)", "ran in boots 25 to 28 and 32 to 35)"),
    ("ran in boot 34 (INFERRED: the guest passed the call that panicked boot 33 and the SEP lines of section 0a followed; the page has no SEP counter and no page came).",
     "ran in boots 34 and 35 (INFERRED: the guest passed the call that panicked boot 33 and the SEP lines of section 0a followed; the page has no SEP counter, and boot 35's page came with PANIC=0)."))
BOX_DECISION = patched(r13.BOX_DECISION, (f"this record asks {OLD_BOX_S} s, shorter than the 300 s of the records of rungs 9 to 12", f"this record asks {BOX_S} s, shorter than the 300 s of the records of rungs 9 to 12 and longer than the {OLD_BOX_S} s of rung 13"))
IDLE = patched(r13.IDLE, ("which is less than the time at which boot 34's Surface restarted itself (about 123 s after the call: section 0a); a guest that waits is idle, and the box ends it, 90 s after its first instruction",
                          "which is less than the time at which boot 34's Surface restarted itself (about 123 s after the call: section 0a); a guest that waits is idle, and the box ends it, "
                          f"{BOX_S} s after its first instruction"))
RESTART = patched(r13.RESTART, ("FOR THIS RECORD A RESTART BEFORE THE REPORT IS NONETHELESS A RESULT OF RUNG 13 (section 5d, class (ii))", "FOR THIS RECORD A RESTART BEFORE THE REPORT IS NONETHELESS A RESULT OF RUNG 14 (section 5d, class (iii))"),
                                ("Inside a box of 90 s with the stock kernel running, whether the Surface restarts is UNKNOWN: boot 34, with a box of 300 s, restarted about 123 s after the call with no page, its guest in launchd's daemons (OBSERVED once; section 0a), and boots 27 and 32 spanned 120 s and 300 s without a restart to the end of their films (OBSERVED once each); whether a box of 90 s ends the run before a restart,",
                                 "Inside a box of 110 s with the stock kernel running, whether the Surface restarts is UNKNOWN: boot 34, with a box of 300 s, restarted about 123 s after the call with no page, its guest in launchd's daemons "
                                 "(OBSERVED once; section 0a), boot 35, with a box of 90 s, was stopped by the monitor at 90.65 s and its film ended before that point (OBSERVED once), and boots 27 and 32 spanned 120 s and 300 s without a "
                                 "restart to the end of their films (OBSERVED once each); whether a box of 110 s ends the run before a restart,"))
RESTART_CONTROL = patched(r13.RESTART_CONTROL, ("and for about 123 s in boot 34 (a guest in launchd's daemons), at the end of which the Surface restarted itself with no page (OBSERVED once each). A guest that runs the processes after early boot is UNTESTED for a stop at 90 s,",
                                                "for about 123 s in boot 34 (a guest in launchd's daemons), at the end of which the Surface restarted itself with no page, and for 90.65 s in boot 35 (the same guest, stopped by the monitor, no restart seen: "
                                                "OBSERVED once each). A guest that runs the processes after early boot is UNTESTED for a stop at 110 s,"))
CONSOLE = patched(r13.CONSOLE, ("and boot 34, with the xART service: the kernel's log", "boot 34, with the xART service, and boot 35, with the box of 90 s: the kernel's log"),
                  ("was seen in boot 34 for about 123 s, to the restart of the Surface (OBSERVED once; INFERRED from the film: what the monitor did at the end is UNKNOWN).",
                   "was seen in boot 34 for about 123 s, to the restart of the Surface (OBSERVED once; INFERRED from the film: what the monitor did at the end is UNKNOWN), and in boot 35 for 90.65 s, to the monitor's own stop (OBSERVED once)."))
RUNG = patched(r13.RUNG, ("each of rungs 1 to 12,", "each of rungs 1 to 13,"), ("those of rungs 1 to 7 and 9 to 12 spent", "those of rungs 1 to 7 and 9 to 13 spent"),
               ("this record is rung 13, the box of 90 s,", f"this record is rung 14, the box of {BOX_S} s,"))
CARRY = patched(r13.CARRY, ("Boots 32, 33 and 34 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record's file is the same size as boot 34's (1,933,128,512 bytes: one word of PARAMS, the box, differs)",
                            "Boots 32 to 35 ran this carry (OBSERVED once each: section 5d, THE CARRY); this record's file is the same size as boot 35's (1,933,128,512 bytes: one word of PARAMS, the box, differs)"))
RAN = patched(r13.RAN, ("ran in its acknowledging build seven times,", "ran in its acknowledging build eight times,"),
              ("what the monitor did at the end is UNKNOWN), and in its plain build", "what the monitor did at the end is UNKNOWN) and for 90.65 s (boot 35: ended by its own stop timer, the page OBSERVED once), and in its plain build"),
              ("which ran in boots 28, 32, 33 and 34 (OBSERVED once each)", "which ran in boots 28, 32, 33, 34 and 35 (OBSERVED once each)"))
RAM_NOTE_PATCH = ("boot 33 one for 300.65 s and boot 34 one for about 123 s (INFERRED from the film), OBSERVED once each)",
                  "boot 33 one for 300.65 s, boot 34 one for about 123 s (INFERRED from the film) and boot 35 one for 90.65 s, OBSERVED once each)")
GUEST_GETS_PATCH = ("a map of 6,144 MiB ran in boots 28, 32, 33 and 34, OBSERVED once each", "a map of 6,144 MiB ran in boots 28, 32, 33, 34 and 35, OBSERVED once each")


def why_lines(real):
    """Section 0's paragraph for this record: why rung 14, the change, the prediction in a line and where the rest is."""
    r = real['panel_facts']['rung14']
    return m1t.wrap(f'WHY RUNG 14. Boot 34 (rung 12, record 7f57bebf...aece3, box 300 s) ran the guest to launchd\'s daemons, and the Surface restarted itself about 123 s after the first kernel text with no report page. Boot 35 '
                    f'(rung 13, record {BOOT35_RECORD}, box 90 s) ran the same guest, the monitor ended the run itself at 90.65 s with MON STOP WATCHDOG and PANIC=0, and the page stood to the end of the film and of two '
                    'photographs with no restart: but the last photograph was taken 6 to 8 s before boot 34\'s restart point (INFERRED), so a restart a fixed time after the call is NOT ruled out, and boots 32 and 33 exclude a bound on q1n1\'s UPTIME '
                    f'alone (section 0a, OBSERVED once each). WHAT RESTARTED THE SURFACE IS UNKNOWN. THIS RECORD CHANGES NOTHING BUT THE BOX: GUEST.DAT is {r["guest_bytes"]:,} bytes in {r["diff"]["diff"]["count"]} chunks, '
                    f'rung 13\'s size and count, and ONE chunk, PARAMS, differs, in ONE word, 24, the time box ({OLD_BOX_S} to {BOX_S}). The monitor then ends the run about {123 - BOX_S} s before boot 34\'s restart point (INFERRED) '
                    'and the page shows the guest closer to the event: whether the guest survives to 110 s, its stop, PC and counters against boot 35\'s, and, with the film kept running, whether the Surface restarts '
                    'after the page and when (section 5d, THE AIM). THE MONITOR, THE REPORTER, THE RUNNER, THE PROFILE, THE ISC, THE PRELOAD, THE COMMAND LINE (cpu_boot_timeout_secs=360: its CPU-start panic, about 362 s after '
                    'the call, is far outside the box) AND THE PAIR ARE RUNG 13\'S. THE CLASSES, WHAT EACH ONE SAYS AND WHAT TO FILM are in section 5d, in the operator\'s words (INFERRED; nothing of this has run).')


def hazard(real, box_s, wait_s):
    """The panel's bullet of 0b: rung 13's, with boot 35's stop and the box of this record."""
    return again(r13.hazard(real, box_s, wait_s),
                 ("(OBSERVED once: boots 21, 24, 25, 26, 27, 28, 32, 33 and 34): from the MON CALL line", "(OBSERVED once: boots 21, 24, 25, 26, 27, 28, 32, 33, 34 and 35): from the MON CALL line"),
                 ("to the restart of the Surface about 123 s after the call (OBSERVED once each); what the guest does after 90 s is UNKNOWN",
                  "to the restart of the Surface about 123 s after the call, and in boot 35, with the box of 90 s, to the monitor's own stop at 90.65 s with the guest running and no panic text (OBSERVED once each); "
                  f"what the guest does after {BOX_S} s is UNKNOWN"),
                 (f"A box of {OLD_BOX_S} s, with a CPU that may be mostly idle", f"A box of {BOX_S} s, with a CPU that may be mostly idle"),
                 ("and boot 34's about 123 s to the restart of the Surface (INFERRED from the film).", "and boot 34's about 123 s to the restart of the Surface (INFERRED from the film), and longer than boot 35's 90.65 s (page: OBSERVED once)."))


def d8_decision(real, box_s, wait_s):
    """0b and section 4, beside the exposure: rung 13's, for the box of this record."""
    return again(r13.d8_decision(real, box_s, wait_s),
                 (f"for this box of {OLD_BOX_S} s, which is shorter than the 300 s that the approvals of rungs 9 to 12 took for boots 28, 32, 33 and 34 (boot 32 spanned it to the watchdog: OBSERVED once), approving this text decides it (section 0)",
                  f"for this box of {BOX_S} s, which is shorter than the 300 s that the approvals of rungs 9 to 12 took for boots 28, 32, 33 and 34 (boot 32 spanned it to the watchdog: OBSERVED once) and longer than the "
                  f"{OLD_BOX_S} s that rung 13's approval took for boot 35 (the monitor stopped it there: OBSERVED once), approving this text decides it (section 0)"))


def decided(real, box_s, wait_s):
    """Section 0, after the decisions of 2026-11-17: the answer of 2026-11-19 (the box of 120 s) and what the approvals of rungs 9 to 13 and this record add."""
    first, *rest = m1t.wrap(f'the time box of rungs 6 to 8 was 120 s, with AC power REQUIRED, one CPU loaded for up to 120 s and no temperature readout (D8\'). The approvals of rungs 9 to 12 took 300 s for boots 28, 32, 33 '
                            f'and 34 (D5\'\'\'), and boots 32 and 33 spanned it to the watchdog; the approval of rung 13 took {OLD_BOX_S} s for boot 35, which the monitor spanned to its stop; this record asks {BOX_S} s, which '
                            'approving this text decides for this boot. Sections 0b and 4 give the exposure.', first=8, rest=8)
    return (*m1t.wrap('Decided by the operator on 2026-11-19 (the answer "let\'s go with 120 seconds", quoted from the app, to the question whether the box of rung 6\'s record should be 120 s or 60 s):'),
            '   ' + 'D5\'\''.ljust(5) + first[8:], *rest)


# ---- section 3c --------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def word_text():
    """The paragraph of section 3c on cpu_boot_timeout_secs: rung 13's, with its distance from the box said for this record's box."""
    return again(r13.word_text(), (f'{r9.CPU_PANIC_AT_S - OLD_BOX_S} s outside the box of {OLD_BOX_S} s,', f'{r9.CPU_PANIC_AT_S - BOX_S} s outside the box of {BOX_S} s,'))


def extra_paragraphs(panel):
    """The paragraphs of section 3c that only these records have: rung 13's, with the guest told from rung 13's (the two words that differ from rung 11's, and the three of the xART service)."""
    paragraphs = list(r13.extra_paragraphs(panel))
    old = 'Against rung 11\'s guest the PARAMS chunk of this record differs in two words, 24 (the box, 300 to 90) and 1050 (the SEP model\'s service flags, 7 to 15); the builder compares it with rung 12\'s, which is the one that boot 34 ran.'
    hits = [i for i, text in enumerate(paragraphs) if old in ' '.join(text.split())]
    assert len(hits) == 1, 'the paragraph of rung 13 on the two words has changed under rung 14'
    paragraphs[hits[0]] = (f'Against rung 11\'s guest the PARAMS chunk of this record differs in two words, 24 (the box, 300 to {BOX_S}) and 1050 (the SEP model\'s service flags, 7 to 15); the builder compares it with rung '
                           '13\'s, which is the one that boot 35 ran, and that with rung 12\'s, which is the one that boot 34 ran.')
    what, cannot, _ = paragraphs[-3:]
    paragraphs[-3:] = [again(what, ("compares the whole guest with rung 12's, which it compares with rung 11's (Other differences, above)", "compares the whole guest with rung 13's, which it compares with rung 12's and that with rung 11's (Other differences, above)")),
                       cannot, tell_text(panel)]
    return tuple(paragraphs)


def tell_text(panel):
    """The paragraph that tells this guest from rung 13's: its label, its digest and the page's own numbers."""
    r = panel['rung14']
    return (f'TELLS IT APART FROM RUNG 13\'S (INFERRED until it runs): PIN label {r["label"]} (rung 13\'s: {r14b.RUNG13_LABEL}); INDEX=2 on the PAYLOAD LOADED line shows BYTES={r["guest_bytes"]} SHA={r["guest_sha16"]} '
            f'(rung 13\'s: {r14b.RUNG13_GUEST_BYTES} bytes, the same size, SHA={r14b.RUNG13_GUEST[:16].upper()}; the panel\'s font draws 0 and 8 alike, so compare the other digits too); the SNAPMON STAGE=PIN_OK line shows '
            f'CHUNKS={r["diff"]["diff"]["count"]} (rung 13\'s: {r14b.RUNG13_CHUNK_COUNT}, the same) and the page\'s CHUNKS TOTAL, and MON IMAGE ... BOX_S={BOX_S} (rung 13\'s: {OLD_BOX_S}); INDEX=3\'s SHA is PIN.DAT\'s, '
            'which holds this record\'s own SHA-256: no record names it.')


def in_short(panel):
    """The summary of section 3c."""
    d = panel['rung14']['diff']['diff']
    return ('In short. This record is rung 14: rung 13\'s record (boot 35: section 0a) with ONE word of PARAMS changed, 24, the time box, from 90 to 110 (the other '
            f'{d["count"] - 1} chunks of GUEST.DAT, the SEP preload and the RAM disk among them, are rung 13\'s byte for byte, and the file is the same size). The monitor\'s stop timer then ends the run {BOX_S} s after the '
            'guest\'s first instruction, about 13 s before the restart that ended boot 34 about 123 s after the call (INFERRED), so that the page can report the guest closer to that event. Before the guest runs, the carry takes about two '
            'minutes, as in boots 32 to 35: the runner\'s progress lines for 1.9 GB, a page that stands still for the sweep and the bounce, and the wrapper\'s digests, copy and verify. What it expects, what falsifies that and '
            'what counts as a result are in section 5d, in the operator\'s words; this section is the evidence for them.')


def intro(panel):
    """The introduction of section 3c: rung 13 is the run before; this record changes its box."""
    box_s = panel['run']['box_s']
    return (f'Rung 13 is the run before this one: the panel as the console with the CPU-start stores acknowledged, let_panic, cpu_boot_timeout_secs=360, the guest profile quiet-rtc-acm-sep-xars (the root, the ISC, the SEP preload '
            f'and the `pnon` and xART services), the root-carry pair and a box of 90 s, record {BOOT35_RECORD}, boot 35 (section 0a: OBSERVED once); its approval is spent and this text neither gives nor assumes another. This '
            f'record is rung 14: its guest is rung 13\'s with the box changed (one word of PARAMS); its pair and its runner are rung 13\'s, and its box is {box_s} s (section 0). It is not decided: approving the SHA-256 of this '
            'record is that decision, and it covers ONE boot of this stick (section 5c, THIS APPROVAL COVERS ONE BOOT). SNAPMON.BIN and SNAPREP.BIN are rung 13\'s (SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN 562b9b6e..., '
            'which ran in boots 28, 32, 33, 34 and 35); GUEST.DAT, PIN.DAT (the label and the digests) and PAYLOAD.MAN, which lists them, are this record\'s own; REPORT.DAT is the staged all-zero buffer as before.')


def other_differences(panel):
    """The sentence of section 3c on what else differs: made from the builder's own comparison with rung 13's finished table (tools/sp11_stick_bundle_rung14.py compare)."""
    c = panel['rung14']['diff']
    d, (word, old, new) = c['diff'], c['params'][0]
    return (f'From rung 13\'s guest (GUEST.DAT {r14b.RUNG13_GUEST[:16].upper()}..., {d["guest_bytes"][0]:,} bytes, {d["count"]} chunks, the one that rung 13\'s record builds and that boot 35 ran) this one has the same {d["count"]} '
            f'chunks in the same places. The builder puts the box back from {new} to {old} in the PARAMS chunk (after checking that it is {new}), holds that chunk to the SHA-256 of rung 13\'s own ({r14b.RUNG13_PARAMS_SHA256[:8]}...) '
            f'and the whole restored table of {d["count"]} rows to the SHA-256 of rung 13\'s ({c["table_sha256"][:8]}...), gives the guest so restored to rung 13\'s own comparison (which puts the box back to 300 and compares with '
            f'rung 12\'s table, that with rung 11\'s: every other chunk by SHA-256, HANDOFF chunk 0 and the device tree of {d["dt_bytes"][1]:,} bytes by their data, the SEP preload, the RAM disk of {d["medium"]["chunks"]} chunks, the '
            f'GPT, the root and the ISC), and refuses any other difference (PANEL_MISMATCH): {d["count"] - 1} chunks are rung 13\'s byte for byte, and ONE, the PARAMS chunk ({9232:,} bytes in both), differs in ONE word, and no '
            f'other: PARAMS word {word}, watchdog_seconds ({old} to {new}), the monitor\'s time box, which it reads whole and which the root-carry pair accepts up to 1,200 s. Rung 12\'s own difference from rung 11\'s (the flags '
            'word 1050, 7 to 15, the xART service) and rung 13\'s (the box, 300 to 90) are unchanged and are section 0a\'s. The builder reads the medium back through its chunks, holds it to the GPT (probes/bootmedia.py inspect), the '
            f'root partition to the SHA-256 that the profile pins ({r14b.r12b.ROOT_SHA256[:8]}...) and the ISC partition to the image of rung 10\'s record ({d["isc"]["sha256"][:8]}...). The table has '
            f'{d["table_room"]} entries of its 1,024 to spare. GUEST.DAT is {panel["rung14"]["guest_bytes"]:,} bytes, {"the same size as" if panel["rung14"]["guest_bytes"] == d["guest_bytes"][0] else "another size than"} rung 13\'s, and has its own '
            'SHA-256 (docs/SP11-STICK-REAL.md section 2).')


def expect_text(run):
    """The paragraph of section 3c that stands where rung 3's and 4's what-the-run-may-end-as is: the classes and the prediction are section 5d's, in the operator's words."""
    return again(r13.expect_text(run), ('class (ii) of rung 13 (section 5d)', 'class (iii) of rung 14 (section 5d)'),
                 ('none of it has been seen with a box of 90 s)', 'none of it has been seen with a box of 110 s)'))


def label(panel, label_text):
    """The label paragraph of section 3c: rung 13's, with the label of rung 13 said as the one before."""
    return again(r13.label(panel, label_text), ("(rung 12's label, M1RUN-ACKPANIC-Z-RUNG12, had the same mark and the facts' label RUNG12;",
                                                f"(rung 13's label, {r14b.RUNG13_LABEL}, and rung 12's, M1RUN-ACKPANIC-Z-RUNG12, had the same mark and the facts' labels RUNG13 and RUNG12;"))


def section_5d(panel, wait_s):
    """Section 5d of the record, the operator's words: tools/sp11_stick_bundle_panel_rung14d.py."""
    import sp11_stick_bundle_panel_rung14d as d
    return d.section_5d(panel, wait_s)


# ---- section 4, 5 and 5c -----------------------------------------------------------------------------------------------------------------------------------------------------------------
SILENCE_TAIL_PATCHES = (('The 150 s leave about 15 s of margin over section 4\'s bound for the clean of this guest (44.6 s: 90 + 44.6 = 134.6)', f'The {BOX_S + 60} s leave about 15 s of margin over section 4\'s bound for the clean of this guest (44.6 s: {BOX_S} + 44.6 = {BOX_S + 44.6:.1f})'),)


def step4(guest, label_text):
    """5c, step 4: rung 13's, with the digest of rung 13's GUEST.DAT and its label in place of rung 12's."""
    return again(r13.step4(guest, label_text), (f'(rung 12\'s: {r14b.r13b.RUNG12_GUEST_BYTES} bytes, the same size, SHA={r14b.r13b.RUNG12_GUEST[:16].upper()};', f'(rung 13\'s: {r14b.RUNG13_GUEST_BYTES} bytes, the same size, SHA={r14b.RUNG13_GUEST[:16].upper()};'),
                 (f'(rung 12\'s record gave LABEL={r14b.r13b.RUNG12_LABEL} CHUNKS={r14b.r13b.RUNG12_CHUNK_COUNT};', f'(rung 13\'s record gave LABEL={r14b.RUNG13_LABEL} CHUNKS={r14b.RUNG13_CHUNK_COUNT};'))


def guide_words(base):
    """The guide's PANEL entry of this record: rung 13's (`base`), with the words that this module says again."""
    def over(key, pairs):
        return lambda real, box_s, wait_s: again(base[key](real, box_s, wait_s), *pairs)
    paired = {'film': (('with nothing on the film to say why (section 5d, THE FILM).', 'with nothing on the film to say why (section 5d, THE FILM), and boot 35\'s film ended 10 s after its page: keep this one running to the end asked.'),),
              'step7': (('(section 5d, class (ii)): say on the video the time of the first dark frame', '(section 5d, class (iii)): say on the video the time of the first dark frame'),
                        ('A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 13', 'A RESTART BEFORE THE REPORT IS A RESULT OF RUNG 14')),
              'no_result': (('(a result of rung 13 all the same: section 5d, class (ii))', '(a result of rung 14 all the same: section 5d, class (iii))'),)}
    words = {**base, 'decides': DECIDES, 'hazard': hazard, 'rung': RUNG, 'why': why_lines, 'stand': stand_extra, 'stand_head': STAND_HEAD, 'console': CONSOLE, 'ran': RAN, 'idle': IDLE, 'restart': RESTART,
             'restart_c': RESTART_CONTROL, 'box_decision': BOX_DECISION, 'd8_decision': d8_decision, 'decided': decided, 'carry': CARRY, 'guest_gets': patched(base['guest_gets'], GUEST_GETS_PATCH),
             'ram_note': patched(base['ram_note'], RAM_NOTE_PATCH), 'step4': step4, 'silence_tail': patched(base['silence_tail'], *SILENCE_TAIL_PATCHES)}
    for key, pairs in paired.items():
        words[key] = over(key, pairs)
    return words
