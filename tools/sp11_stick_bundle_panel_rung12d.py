# SPDX-License-Identifier: MIT
"""Section 5d of the record of rung 12 (docs/SP11-VIRTUAL-SEP.md section 6), in the operator's words: the aim, what is new, the carry as boots 32 and 33 showed it, what to expect, what the record predicts and what
falsifies it, what to film, what the film and the page decide, what a panic looks like and what counts as a result. Rung 12 is rung 11's form with the xART service of the virtual SEP
(tools/sp11_stick_bundle_rung12.py): boot 33 ran rung 11's record and the guest panicked 74 s after the call (after launchd had started its daemons) in AppleSEPUserClient::DispatchUserClientLynxGetCPSN with `REQUIRE fail: !booted`
(tools/sp11_stick_bundle_panel_rung12.py, the keyed block of section 0a). The host reading (files/boot33-cpsn-report.md of the session: a read of the disassembly and an offline replay, INFERRED throughout) says that the
method waits 15 s for the endpoint `sep-endpoint,xars`, which rung 11's SEP model (flags 7) could not publish, so the one change of this rung is the model's flags word, 7 to 15.

The aim is TWO questions that one film answers: does the guest go past that call, and where is the next stop? The results are read in order and a film is in the first class that fits (CARRY STOPPED, THE SAME
PANIC, SEP PANIC, NEW USERSPACE STOP, PANIC TEXT, NOT A RESULT, NOT PASSED (a), WD1, NEW STOP, EARLY BOOT, LATER WAIT, NOT PASSED (b)): the classes are exclusive and leave no film without one. Every time-dependent
sentence takes the box from the record (`box_s`, and `wait_s`, the silence rule's wait for it).

Evidence: EXPERIMENTAL, hardware NOT RUN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung7d as d7  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung9d as d9  # noqa: E402
import sp11_stick_bundle_panel_rung11d as d11  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402
import sp11_stick_bundle_rung12 as r12b  # noqa: E402

patched_once = d11.patched_once
RECOVERY_LINE, ERROR_LINE, NOT_RECOVERY_LINE, BS_ERROR, ACM_LINE = d11.RECOVERY_LINE, d11.ERROR_LINE, d11.NOT_RECOVERY_LINE, d11.BS_ERROR, d11.ACM_LINE
PANIC_LINE = 'REQUIRE fail: !booted @ AppleSEPUserClient::DispatchUserClientLynxGetCPSN'
TIMEOUT_LINE = 'Timed out waiting <ns> for endpoint 0x78617273'      # the kernel's own text when the xART endpoint does not appear within the 15 s of the call (INFERRED from the disassembly, files/boot33-cpsn-report.md)
TIMEOUT_LINE = 'Timed out waiting 15000000000 ns for endpoint 0x78617273'      # boot 33's film read it as `0x7?617273` (BLURRY) at BootPolicyUserClient.cpp:50; 0x78617273 is the tag `xars`
NOISE = patched_once(d11.NOISE, ('NEW LINES ABOUT THE SEP in the kernel\'s log before launchd (AppleSEPManager and its clients) are possible and their text is UNKNOWN: they are a result to transcribe and not noise.',
                                 'LINES ABOUT THE SEP (AppleSEPManager, AppleSEPXART, AppleSEPUserClient and their clients), before launchd or after it, are possible and their text is UNKNOWN: they are a result to transcribe and not noise, and '
                                 f'so is the line `{TIMEOUT_LINE}`, which boot 33 printed 15 s before its panic and which is NOT expected here (a falsifier).'),
                      ('KNOWN NOISE (OBSERVED once in boot 32, expected again and not a failure): ', 'KNOWN NOISE (OBSERVED once in boot 32, NOT on the frames of boot 33 that were read, UNKNOWN why; a count or time of them is not a finding either way): '),
                      (', and the same count at about the same time is expected here: a different count or time is a finding about the guest\'s course and not a failure); the three',
                       '); the three'))


def heading(box_s):
    return f'5d. Rung 12: the aim, what is new, the carry, what to film, what counts as a result (xART service: wait of {r9.CPU_WAIT_S} s, box of {box_s} s)'


def new_text(panel):
    """WHAT IS NEW: rung 11's form with the xART service, the numbers of the builder's comparison with rung 11's own guest."""
    d = panel['rung12']['diff']
    return (f'WHAT IS NEW beyond rung 11 (record {r12b.RUNG11_RECORD[:8]}...{r12b.RUNG11_RECORD[-5:]}, boot 33: section 0a). The monitor (053a239f..., inside SNAPMON-M1-ACK.BIN), the root-carry pair, the runner (Q1N1-PAYLOAD.EFI af76e0bf...), '
            f'the reporter\'s lines, the panel, serial=2, the three store classes, let_panic, the acknowledge, the PMU\'s clock, the device tree ({d["nodes"][1]} of {d["nodes"][0]} nodes), the command line, the 6,144 MiB of RAM, the root, the ISC, '
            f'the SEP firmware preload at 0X{d["preload"]["dest"]:X} and the box of {panel["run"]["box_s"]} s are rung 11\'s, byte for byte in GUEST.DAT but for ONE word. WHAT CHANGES is one word of data in GUEST.DAT: PARAMS word 1050, the SEP '
            'ASC model\'s service flags, goes from 7 to 15 (rom status 1, service bootstrap 2 and `pnon` 4 as before, and now the xART service 8: the A16 chain\'s own `xars_refusal`, as in its profile j700ap-26A428-bootfb-xars). '
            f'NOTHING ELSE changes: no register, no system-register class, no store class, no device-tree property, no preload, no chunk and no byte of GUEST.DAT\'s size ({d["guest_bytes"][1]:,} bytes in {d["count"]} chunks, rung 11\'s): '
            'ONE chunk, PARAMS, has another SHA-256, and so the file has its own. The chain\'s next step after xars, `uniform` (the CPU clusters\' type label in the device tree, a scheduler change), is NOT taken: it is another change, and '
            'the panic of boot 33 does not point at it (INFERRED).')


def exposure_text():
    """THE NEW EXPOSURE: what the xART service adds to the monitor's reach, what the refusal does, and which other clients it opens."""
    return ('THE NEW EXPOSURE (INFERRED from the sources, read on the host; the xART service has never run on the unit: UNKNOWN). Beyond WHAT DOES NOT CHANGE: with the flags 15 the model, at the shared-buffer handoff, publishes '
            'five replies together (rung 11\'s three, the OS-active notification and `pnon`\'s two advertisement words, and now the xART endpoint\'s two; the queue holds eight), serves the endpoint\'s buffer negotiation (two buffers '
            'of 0X8000 bytes in the guest\'s RAM, admitted through the SEP DART model next to `pnon`\'s) and answers the kernel\'s xART requests from its own state, writing the guest\'s RAM only in the buffers that the DART '
            'model admitted; a refused admission and a request that is not in its list are monitor stops (NEW STOP below). WHAT THE REFUSAL DOES: the three Lynx queries (chip serial number 0x0a, public key 0x0b, application hash 0x20) return the '
            'status 1 and no identity is made up, so the call that panicked boot 33 is expected to return that status to its caller instead of waiting 15 s and panicking (INFERRED: the host report\'s offline replay of the method with '
            'the kernel\'s own code gives a return of the status 1; not a run under this monitor). THE OTHER xART AND SKS CLIENTS: AppleSEPXART itself now starts, with its first traffic on the SP11 (the ISC has an xART volume: what the '
            'driver does with it is UNKNOWN); softwareupdated\'s GetEpochs gets 32 zero bytes and AppleMobileApNonce two empty slots; the paging-off and shutdown handlers, which assert on the xART endpoint, now find it, and whether '
            'they then wait for a reply that the model does not give is UNKNOWN; SKS and AppleKeyStore are NOT served (the flag 32 is off, as in rung 11), a client that waits for them is a possible next wait, and the model '
            'answers 0xff, "not supported", to any BootPolicy command but 0x3e. If the model misbehaves the monitor fails closed (a MON STOP, which the page names) or the guest waits and the box ends the run at 300 s; the '
            'recovery is section 5c\'s.')


def aim_text(panel):
    """THE AIM: the two questions, what boot 33 showed, what the host reading says and the stages that the classes follow."""
    return ('THE AIM. Two questions that one film answers: does the run go past 74 s after the MON CALL line, where boot 33 panicked, to the end of the box, and where is the next stop or the last line? Boot 33 (rung 11) '
            'passed bs-early-tasks, ran launchd\'s tasks to `End Early Boot`, started the daemons, and then, with the log standing still from about 170 s of its film, panicked at about 184 s: a 15 s timeout of '
            'BootPolicyUserClient for an endpoint read as `0x7?617273` and, nested, `' + PANIC_LINE + ' ...:2499` (section 0a, OBSERVED once; the first line of the panic screen and the calling process are not read: UNKNOWN). '
            'The host reading (section 0a: files/boot33-cpsn-report.md of the session, a file and not a run; INFERRED) fits it: that call waits 15 s for the endpoint `sep-endpoint,xars`, which rung 11\'s SEP model, with the '
            'flags 7, `pnon` and no xART service, could not publish. THIS RECORD GIVES THE WAIT WHAT IT WAITS FOR and changes nothing else: the A16 chain\'s xART service '
            'advertises the endpoint, serves its buffers and answers the call with the refusal status 1. The stages, in the order the film meets them (INFERRED beyond boot 33\'s film; the xART service has not run on the unit, and '
            'the repo holds no A16 log of these lines): (0) THE CARRY, before the guest, as boots 32 and 33 showed it (below). (1) THE BASELINE, which boot 33 reached and this record must reach again (OBSERVED once): the noise '
            'of the missing models, the mounts, launchd and its tasks to rc.cdrom, `' + RECOVERY_LINE + '` at about 14 s after the MON CALL line, the tasks to `End Early Boot` and the first daemons by about 45 s (boot 33\'s film times). A film that does '
            'not reach it is a regression and not a result about xART. (2) THE SEP, before or during launchd: AppleSEPManager publishes the endpoints, now `pnon` and `xars`; the strings of its lines are UNKNOWN. (3) THE WAIT THAT '
            'PANICKED BOOT 33, from about 60 s to 74 s after the MON CALL line: with the xART endpoint present the call returns the status 1 within seconds, with no `' + TIMEOUT_LINE + '` line and no panic, and the log does not '
            'stand still there. (4) BEYOND IT, THE DAEMONS and what they wait for: kernelmanagerd with the ISC\'s empty volumes, softwareupdated and AppleMobileApNonce (xART epochs and slots), recoveryosd, and, as the expected end '
            'of a BaseSystem that has no Metal device, WindowServer\'s wait for one (about 30 s, then an abort and a respawn on demand: INFERRED from docs/GUI-BOOT-ROADMAP.md, an A16 reading, another unit). Each of them is a possible '
            'next wait. The film names the stage that the guest reached and the last line it printed there.')


def carry_text(panel):
    """THE CARRY: rung 11's (what boot 32 showed of it, OBSERVED once), with boot 33's one number, this record's file (the size of boot 33's) and what to wait for."""
    r = panel['rung12']
    size = r['guest_bytes']
    lines, of, ops = size // (d11.PROGRESS_MIB << 20), -(-size // (1 << 20)), -(-size // (8 << 20))
    text = d11.carry_text(dict(panel, rung11=dict(diff=panel['rung12']['diff'], label=r['label'], guest_bytes=size, guest_sha16=r['guest_sha16'])))
    a, b = text.index(' WHAT THIS RECORD CHANGES'), text.index('THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOT 32\'S TOOK')
    middle = (' WHAT BOOT 33 SHOWED OF IT (OBSERVED once, the coordinator\'s reading of its film): the READ lines were on the panel by 7 s, the last at 55 s, the HASH lines to 59 s, the five `PAYLOAD LOADED` lines and `PAYLOAD READY '
              'FILES=5 RANGES=8 CODE=2` at 60 s, the blue bounce at 61 to 63 s and the MON CALL line at 110.0 s of the film (boot 32\'s: 111 s), so the carry took what boot 32\'s took; the wrapper\'s lines between were not re-read '
              '(UNKNOWN). WHAT THIS RECORD CHANGES (INFERRED; the arithmetic is boot 32\'s): nothing of the carry: the file is the size of '
              f'boot 33\'s, {size:,} bytes, so the runner reads and hashes {lines} lines of each (MIB=64 to {lines * d11.PROGRESS_MIB}, OF={of}) and the sweep has {ops} operations of 8 MiB, and the wrapper places, digests, copies and '
              'verifies the same bytes. ')
    text = text[:a] + middle + text[b:]
    cut_a, cut_b = text.index('WHAT TO FILM is the whole panel'), text.index('A REFUSAL OF THE CARRY')
    text = text[:cut_a] + 'WHAT TO FILM is in THE FILM, below (boot 32\'s film lost the wrapper\'s first lines to a moved phone, OBSERVED once). ' + text[cut_b:]
    return patched_once(text, ('THE CARRY (boot 32 ran it once, for rung 10\'s file of 1,926,984,384 bytes; the lines',
                               'THE CARRY (boots 32 and 33 ran it, for rung 10\'s file of 1,926,984,384 bytes and rung 11\'s of 1,933,128,512; the lines'),
                       ('THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOT 32\'S TOOK', 'THE CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOTS 32 AND 33 TOOK'),
                       ('Boot 32\'s file passed all of them; a refusal that is new would come from what this record changes (a longer file by 6 MB and 231 operations, a placement with a preload: PLACE_* and CHUNK_* are not expected).',
                        'Boots 32 and 33 passed all of them (boot 33 by the fact that its guest ran); this record changes one word of data in a file of boot 33\'s size, so a refusal would be new and is not expected.'))


def expect_text(panel, wait_s):
    """WHAT TO EXPECT: the course of the run from the MON CALL line, in the stages of THE AIM."""
    box_s = panel['run']['box_s']
    return ('WHAT TO EXPECT. As in boots 21, 24 to 28, 32 and 33: from the MON CALL line the panel is cleared and fills with the kernel\'s log, and the SNAPREP report page appears on its right when the guest has stopped: at the end of '
            f'the box ({box_s} s) if the guest goes on, sooner on another stop. The first lines are boot 32\'s (OBSERVED once): the noise of the missing models ({d11.r10d.d8.START_LINES}), the bsd_init block, the mount of the root and of the ISC, '
            '`load_init_program: attempting to load /sbin/launchd`, libignition\'s lines, `BaseSystem environment starting.` and launchd\'s boot tasks, each as `(NAME) Doing boot task` or `(NAME) Skipping boot-task`, through '
            f'`(rc.cdrom) Doing boot task` at launchd\'s clock of about 12.8 s (boot 32: by about 13 s after the MON CALL line) and the ACM lines by about 20 s (boot 33: 15 s). Boot 33 went on (OBSERVED once; times after the MON CALL line): '
            f'`{RECOVERY_LINE}` at 15 s, the boot tasks to `End Early Boot` and the daemons from about 25 s (recoveryosd\'s `Failed to mount imgsrc device, no device info` and a wall of `Failed to bootstrap path ... error = 37: '
            'Operation already in progress` lines are noise of that run), the log standing still from 60 s and the panic at 74 s. WHAT IS NEW is the film going on past those 74 s: the call that waits for the xART endpoint is '
            'expected to return its refusal within seconds (INFERRED; the times are UNKNOWN). ' + NOISE
            + ' A silent stretch is not a failure by itself: a boot task that waits is silent. A dark panel is expected for part of the time when the kernel clears it; it is a restart only if the Shell\'s countdown or the runner\'s '
            f'first lines come back. {d11.r2.force_off(wait_s)}. {d11.r2.COUNT.format(wait=wait_s)}')


def predicts_text(panel):
    """WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT, for the guest with the xART service."""
    box_s = panel['run']['box_s']
    return ('WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT (INFERRED; no probabilities; read on the host in the loader, the monitor\'s ELF, the kernelcache, the BaseSystem image and boot 33\'s film, a file and not a run). '
            'PREDICTION: the carry takes what boots 32 and 33 took (THE CARRY); the kernel mounts the root and the ISC and launchd runs its tasks to rc.cdrom as in boots 32 and 33; AppleSEPManager boots the SEP model and publishes the '
            'endpoints `pnon` and `xars`; the call that panicked boot 33 returns the status 1 within seconds and there is no `' + TIMEOUT_LINE + '` line and no `' + PANIC_LINE + '` panic; the tasks after rc.cdrom go in launchd\'s order to '
            '`Early boot complete. Continuing system boot.` and the daemons, and the log ends at WindowServer\'s wait for a Metal device or at another wait of the daemons. '
            f'THE CLEAN END THAT THIS RECORD CAN GIVE: MON STOP WATCHDOG at the end of the box ({box_s} s after the call) with PANIC=0 and the daemons or a later wait on the panel, wdt=-1 keeping XNU\'s own watchdog off. A '
            f'userspace panic ends the guest sooner, and the kernel\'s own panic for the CPU that never comes, "cpu 1 failed to boot for the first time", would come about {r9.CPU_PANIC_AT_S} s after the call (INFERRED), '
            f'{r9.CPU_PANIC_AT_S - box_s} s after the box: it is not expected inside it. FALSIFIERS: THE SAME PANIC (`' + PANIC_LINE + '`, with or without the nested panic: the xART service did not take); the line `' + TIMEOUT_LINE
            + '` at any time; a panic that names AppleSEPManager, AppleSEPXART, AppleSEPKeyStore or another SEP class; `' + NOT_RECOVERY_LINE + '` or `' + BS_ERROR + '` (the model\'s `pnon` reply is not what libbootpolicy takes: EARLY '
            'BOOT and LATER WAIT read on) and a log that ends at the ACM line as boot 32\'s did (a regression of rung 11\'s answer); the old failure, mount-phase-1 with its ten rounds, or a root that does not mount; a MON STOP of any '
            'kind but WATCHDOG (NEW STOP, WD1 and NOT PASSED (a) below: a refusal of the SEP model or of its DART admission among them); the ApplePMGR assertion again; the carry taking more than the waits of section 5. THE LAST LINE OF THE LOG AND THE TIME OF ITS LAST CHANGE are a result in every class that has no panic text; the page has no counter '
            'of the SEP model\'s traffic (`MON CNT MMIORD` and `MMIOWR` are the UART window\'s: they rose in boot 33 with the panic text), so the kernel\'s lines are the only sign that the model was used.')


FILM_ADD = (' FOR THIS RECORD, ASKED (not required): (1) film the WHOLE RUN WITHOUT STOPPING, from the Shell\'s countdown to 120 s after the report page: boot 33\'s panic came 74 s after the call, its screen\'s top lines were not read from the film (UNKNOWN), and the page came 300 s after the call (boot 32\'s film '
            'ended 190 s into it); (2) a panic SCROLLS, and its first lines name the cause: keep them with a SECOND CAMERA on the top-left quarter of the panel, held steady, or, with one camera, at 4 frames a second or more on '
            'the whole panel, in focus; (3) the THREE STILLS of the panic text (top band, middle, bottom) and the SHARP PHOTOGRAPH of the report page above are asked above all if a panic is on the panel: the stills show its '
            'last lines and the film its first.')


def filming_text(panel, wait_s):
    """THE FILM: rung 11's, with the numbers of this record and the requests that boot 33's panic makes (the whole run, a second camera or 4 frames a second, the stills)."""
    text = d11.filming_text(panel, wait_s)
    return patched_once(text, ('THE FILM is rung 9\'s, boot 28\'s and boot 32\'s,', 'THE FILM is rung 9\'s, boot 28\'s, boot 32\'s and boot 33\'s,'),
                        ('(boots 21, 23, 24, 25, 26, 27, 28 and 32: OBSERVED once each).', '(boots 21, 23, 24, 25, 26, 27, 28, 32 and 33: OBSERVED once each).' + FILM_ADD))


def decides_text():
    """WHAT THE FILM AND THE PAGE DECIDE: the carry, the panel, launchd's tasks in order with the test of the endpoints, then the page."""
    text = d11.decides_text()
    return patched_once(text, ('boots 21, 24 to 28 and 32 are the comparison, OBSERVED once each)', 'boots 21, 24 to 28, 32 and 33 are the comparison, OBSERVED once each)'),
                        ('(4) THE SEP: any line about AppleSEPManager, the SEP or its endpoint before or after launchd, and the line',
                         '(4) THE SEP: any line about AppleSEPManager, AppleSEPXART or the SEP and its endpoints before or after launchd, the line `' + TIMEOUT_LINE + '` (boot 33 printed it about 15 s '
                         'before its panic), and the line'),
                        ('The known noise of boot 32 is listed under WHAT TO EXPECT.', 'The known noise of boot 32 is listed under WHAT TO EXPECT; boot 33\'s page is in section 0a (OBSERVED once).'))


def panic_text():
    """WHAT A PANIC LOOKS LIKE: boot 33's, and the userspace panic that boot 28 showed, for this record."""
    return ('WHAT A PANIC LOOKS LIKE (boots 24, 28 and 33 showed one each, OBSERVED once each). A KERNEL PANIC is `panic(cpu 0 caller 0x...): ` and a reason; boot 33\'s first redraw read `Timed out waiting 15000000000 ns '
            'for endpoint 0x7?617273` (BootPolicyUserClient) and its final screen `' + PANIC_LINE + ' ...:2499` under `Nested panic detected - entry count: 4`, with a backtrace that repeats (BLURRY; which panic came first is INFERRED '
            'from the order of the redraws, and the screen\'s top lines were not read: UNKNOWN). A USERSPACE PANIC is boot 28\'s: launchd prints `Boot task failed: NAME` '
            'and `Panicking in 3 seconds.`, and the kernel panics with `userspace panic: boot task failure: NAME - exited due to SIGABRT`; nested panics in the RTBuddy path, `Nested panic count exceeds limit 5, machine will reset or '
            'spin` and `wdog: panic chipreset` follow, and about a second later MON STOP S2_FAULT at the kernel\'s chip-reset path (boots 24 and 28): a later stop and not a result of its own. THE TEXT AND THE LINES BEFORE IT ARE '
            'THE RESULT: the coordinator transcribes the first lines verbatim from the film and the stills; the class is RUNG 12 THE SAME PANIC if the text is boot 33\'s again, RUNG 12 SEP PANIC if another SEP class is named, '
            'RUNG 12 PANIC TEXT otherwise.')


def results_paragraphs(panel, run, wait_s):
    """The results of rung 12, one paragraph each, in the operator's words, read in this order from the film of either camera, the stills and the page: the first class that fits is the film's. The classes of rung 11 that
    still hold are rung 11's own words (tools/sp11_stick_bundle_panel_rung11d.py), with the rung's number changed and the facts of boot 33 put in."""
    box_s = run['box_s']
    old = [text.replace('RUNG 11 ', 'RUNG 12 ', 1) for text in d11.results_paragraphs(panel, run, wait_s)]
    carry, userspace, panic, not_a_result, not_passed_a, wd1, new_stop, later, not_passed_b = old[1], old[3], old[4], old[5], old[6], old[7], old[8], old[11], old[12]
    assert carry.startswith('RUNG 12 CARRY STOPPED') and userspace.startswith('RUNG 12 NEW USERSPACE STOP') and panic.startswith('RUNG 12 PANIC TEXT') and later.startswith('RUNG 12 LATER WAIT'), 'the classes of rung 11 have changed'
    assert not_a_result.startswith('RUNG 12 NOT A RESULT') and not_passed_a.startswith('RUNG 12 NOT PASSED, (a)') and wd1.startswith('RUNG 12 WD1') and new_stop.startswith('RUNG 12 NEW STOP'), 'the classes of rung 11 have changed'
    assert not_passed_b.startswith('RUNG 12 NOT PASSED, (b)'), 'the classes of rung 11 have changed'
    carry = patched_once(carry, ('(boots 28 and 32 passed the read, the hash, the placement, the descriptor, the read above 4 GiB and the flush: a refusal that is new points at what this record changes, a file 6 MB longer and a preload in '
                                 'the placement)',
                                 '(boots 28, 32 and 33 passed the read, the hash, the placement, the descriptor, the read above 4 GiB and the flush: a refusal that is new would not come from what this record changes, one word of '
                                 'data in a file of boot 33\'s size)'))
    wd1 = patched_once(wd1, ('with the SEP model switched on, may be that model\'s own request', 'with the SEP model\'s xART service switched on, may be that model\'s own request'))
    new_stop = patched_once(new_stop, ('boots 28 and 32 ran launchd, dyld and the shared cache without one (OBSERVED once each)', 'boots 28 and 32 ran launchd, dyld and the shared cache without one (OBSERVED once each; boot 33\'s page, a WATCHDOG stop after a guest panic, is in section 0a)')) + (
        ' THE xART SERVICE REFUSED A REQUEST (INFERRED from the sources): a request on the xART endpoint that is not in the service\'s list, or a buffer whose size is not 0X8000, ends the run as MON STOP UNNAMED with A=0X2D00000003 '
        '(an unknown request) or A=0X2D00000006 (a bad value) and B= in 0X282600000..0X282609000; the page does not say which request: the kernel\'s last line, its time and the PC= are the finding.')
    head = ('THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside rung 12\'s. The carry is read first, then the panel, then the stop, and for a stop at the end of the box the last line of the log and the '
            'time of its last change; a film is in the first class below that fits, in this order, and every film fits one. The aim of this rung is the answer to TWO questions, whether the guest goes past the xART call that '
            'panicked boot 33 and where the next stop is: THE SAME PANIC and SEP PANIC read the first, EARLY BOOT and LATER WAIT the second, each as a stage of THE AIM, and a stop of any kind is read for what it is. NEW USERSPACE '
            'STOP is a result about the tasks after the call. CARRY STOPPED, NOT A RESULT and the two NOT PASSED classes are the failures of the record: nothing is learnt about the guest, or the record did not reach its aim.')
    same = (f'RUNG 12 THE SAME PANIC: the panel shows boot 33\'s panic again, `{PANIC_LINE}` or the line `{TIMEOUT_LINE}` (with or without the nested panic and the repeating backtrace), at any time (boot 33\'s came 74 s after the MON CALL line). THE RESULT: the xART endpoint was not found within the 15 s of the call although the model has the service '
            '(INFERRED: the advertisement did not reach AppleSEPManager, or the manager did not create the endpoint under the name that the call waits for), so xART was not the missing piece, or not the only one. The page has no '
            'counter of the SEP model\'s traffic (`MON CNT MMIORD` and `MMIOWR` are the UART window\'s), so the next record is an instrumentation record, with counters of the SEP window and of the virtual interrupts 343 and 346 '
            'in the monitor and the reporter (new digests, a review), and not another change of data (INFERRED). This class is the one that the host reading predicts against: it falsifies it.')
    sep_panic = ('RUNG 12 SEP PANIC: the panel shows a kernel panic that names AppleSEPManager, AppleSEPXART, AppleSEPKeyStore, AppleSEPEndpoint or AppleSEPUserClient with a text that is not boot 33\'s, the credential manager in a SEP '
                 'path or another SEP class, with or without `Nested panic` and boot 24\'s and 28\'s end, MON STOP S2_FAULT at a read in the kernel\'s chip-reset path, which follows within about a second and is a later stop and not '
                 'a result of its own. THE TEXT IS THE RESULT: the coordinator transcribes its first lines verbatim from the film and the stills and hands them back, with the last kernel line before it and the time. It says that '
                 'the xART service got far enough for the SEP manager or a client to act on it (INFERRED) and what it did not like (UNKNOWN).')
    early = (f'RUNG 12 EARLY BOOT: no panic text, MON STOP WATCHDOG at the end of the {box_s} s box (an earlier stop is NEW STOP), the baseline of boot 33 reached again (`{RECOVERY_LINE}` or `{ERROR_LINE}`, the boot tasks to '
             f'`End Early Boot`, the first daemons: if not, it is a regression and the class is LATER WAIT) and the film going on past 74 s after the MON CALL line without the line `{TIMEOUT_LINE}` and without a panic. THE RESULTS '
             'ARE, each with its time from the MON CALL line: (1) what the log prints from about 60 s to 80 s, where boot 33\'s stood still, and that nothing panicked at 74 s (the xART call returned: INFERRED); (2) each line '
             'after the first daemons, and `Early boot complete. Continuing system boot.` if it is printed (boot 33 printed `End Early Boot`: BLURRY); (3) the daemons\' lines at the end (kernelmanagerd, softwareupdated, '
             'recoveryosd) and WINDOWSERVER\'S WAIT FOR A METAL DEVICE, about 30 s and then its abort and a respawn on demand (INFERRED from the A16), WHICH IS THE EXPECTED END STATE of a BaseSystem that has no Metal device: a log that '
             'ends there is this class at its best and claims nothing of a desktop; (4) the last line and the stop with its page, with PANIC=0 (boot 33\'s was 12). THIS IS THE BEST END THAT THIS RECORD CAN HAVE: macOS ran its early '
             'boot under the monitor to its daemons and past the SEP call that stopped boot 33.')
    later = patched_once(later, ('(INFERRED: another client of the SEP that this guest does not serve, xART, SKS or entropy, or a BootPolicy command other than 0x3e, which the model answers with 0xff;',
                                 '(INFERRED: another client of the SEP that this guest does not serve, SKS, AppleKeyStore or entropy, an xART request that the model answers with a refusal or an empty answer and the client then waits on, or '
                                 'a BootPolicy command other than 0x3e, which the model answers with 0xff;')) + (
        ' A log that ends at the ACM line as boot 32\'s did, with none of the RecoveryOS lines, is not this class but a regression of the `pnon` answer that rung 11 gave: say so.')
    not_passed_b = patched_once(not_passed_b, ('NOT PASSED for rung 11, which has not reached its aim', 'NOT PASSED for rung 12, which has not reached its aim'))
    return (head, carry, same, sep_panic, userspace, panic, not_a_result, not_passed_a, wd1, new_stop, early, later, not_passed_b)


def section_5d(panel, wait_s):
    """Section 5d of the record of rung 12, after 5c, in the operator's words. `wait_s` is the silence rule's wait for the box (the guide's silence_s)."""
    box_s = panel['run']['box_s']
    texts = (new_text(panel), d9.fixed_text(panel), exposure_text(), aim_text(panel), carry_text(panel), expect_text(panel, wait_s), predicts_text(panel), filming_text(panel, wait_s), d7.page_text(), decides_text(), panic_text(),
             *results_paragraphs(panel, panel['run'], wait_s))
    return (heading(box_s), *(line for text in texts for line in m1t.wrap(text, 3, 6)))
