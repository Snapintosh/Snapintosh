# SPDX-License-Identifier: MIT
"""Section 5d of the record of rung 11 (docs/SP11-VIRTUAL-SEP.md section 5), in the operator's words: the aim, what is new, the carry as boot 32 showed it, what to expect, what the record
predicts and what falsifies it, what to film, what the film and the page decide, what a panic looks like and what counts as a result. Rung 11 is rung 10's form with the virtual SEP service
(tools/sp11_stick_bundle_rung11.py): boot 32 ran rung 10's record and the log stood still at the ACM line of bs-early-tasks to the end of the box (tools/sp11_stick_bundle_panel_rung11.py, the keyed block of
section 0a). The host reading (files/boot32-writelock-report.md section 3.4 of the session: a read of the disassembly, INFERRED throughout) says that the task's next call waits without a timeout for the service
`sep-endpoint,pnon`, so the one change of this rung is the guest's SEP model and its firmware preload.

The aim is ONE question: does bs-early-tasks return once the guest has a `pnon` service, and where is the next stop? The results are read in order and a film is in the first class that fits (CARRY STOPPED, SEP PANIC,
NEW USERSPACE STOP, PANIC TEXT, NOT A RESULT, NOT PASSED (a), WD1, NEW STOP, THE SAME STALL, EARLY BOOT, LATER WAIT, NOT PASSED (b)): the classes are exclusive and leave no film without one. Every time-dependent
sentence takes the box from the record (`box_s`, and `wait_s`, the silence rule's wait for it).

Evidence: EXPERIMENTAL, hardware NOT RUN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_m1 as m1  # noqa: E402
import sp11_stick_bundle_panel_rung2 as r2  # noqa: E402
import sp11_stick_bundle_panel_rung5 as r5  # noqa: E402
import sp11_stick_bundle_panel_rung7d as d7  # noqa: E402
import sp11_stick_bundle_panel_rung8 as r8  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung9d as d9  # noqa: E402
import sp11_stick_bundle_panel_rung10d as r10d  # noqa: E402
import sp11_stick_bundle_rung10 as r10b  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402

READ_S, HASH_S, GIC_ARM_S = r10d.READ_S, r10d.HASH_S, r10d.GIC_ARM_S
READ_MIB_S, HASH_MIB_S, PROGRESS_MIB = r10d.READ_MIB_S, r10d.HASH_MIB_S, r10d.PROGRESS_MIB
LINE_WAIT_S, CARRY_WAIT_MIN, CALL_WAIT_S = r10d.LINE_WAIT_S, r10d.CARRY_WAIT_MIN, r10d.CALL_WAIT_S
WRAPPER_S = 40                      # PAYLOAD CALL 0 to the MON CALL line in boot 32: at least 23 s and at most about 40 s (the call was on a frame by 88 s, OCR put the wrapper's first lines at 71 to 84 s, the MON CALL line is at 111 s)
CARRY_FILM_S = 120                  # from the Shell's countdown to the first kernel text: 112 s in boot 32's film, and a few seconds of margin for this record's file (INFERRED)
patched_once = r10d.patched_once
NOISE = ('KNOWN NOISE (OBSERVED once in boot 32, expected again and not a failure): `disk1: device is write locked.` SEVEN TIMES, one line at a time from 171.0 s to 173.0 s of boot 32\'s film, that is about 60 to 62 s after the MON CALL '
         'line (111 s), and nothing after them (INFERRED: a write that the RAM disk\'s backing store refuses, from a cause that is not the SEP; the lines name the ISC\'s container, and the same count at about the same time is '
         'expected here: a different count or time is a finding about the guest\'s course and not a failure); the three USB lines (`failed to find AppleTypeCPhy for atc-phy-parent`, `failed to find phyService`, `failed to find '
         'AppleUSBHostPort for usb-port`, by about 150 s of the film, about 40 s after the MON CALL line); the lookups of the roles 10, c0 and 20 that fail with status 49245 and the `Update volume mount failed - error c05d (errno 93). '
         'Ignoring...` and `Log volume mount failed` lines; `fsctl(APFSIOC_GET_DEV_BY_ROLE) error: 22` lines; `ASP: Security policy would not allow process` and `ASP: port is not ready for callouts` lines for the pids of rc.cdrom\'s '
         'children; `vm: ... triggered unnest of range ... of DYLD shared region` lines; `Preboot is not a mount point - exiting`; `AMFI ... unable to accelerate context` lines; the SPMI `readRegs failed` and `parity error` lines before the '
         'ThreadPool lines; and the processor lines of boot 21\'s log. NEW LINES ABOUT THE SEP in the kernel\'s log before launchd (AppleSEPManager and its clients) are possible and their text is UNKNOWN: they are a result to '
         'transcribe and not noise.')
NOT_THE_FAILURE = r10d.NOT_THE_FAILURE
ACM_LINE = 'Sucessfully notified ACM TRM about being BaseSystem booted in () mode.'
RECOVERY_LINE = 'Sucessfully notified ACM TRM about being in the RecoveryOS.'
ERROR_LINE = 'ACMTRMRecoveryEntered() returned error: N'
NOT_RECOVERY_LINE = 'Not booted into the RecoveryOS.'
BS_ERROR = 'bootpolicy_get_current_os_type() returned an error.'      # bs-early-tasks' own text (read on the host in the image's strings): it prints it and returns, as it prints NOT_RECOVERY_LINE and goes on


def r10_real(real):
    """`real` with the key that rung 10's wrappers of the guide's words read (they take the numbers of the RAM disk from it: the medium is the same in rung 11), for the sentences that this module patches."""
    facts = dict(real['panel_facts'], rung10=dict(diff=dict(medium=dict(bytes=r10b.MEDIUM_BYTES))))
    return dict(real, panel_facts=facts)


def film_min(box_s):
    return -(-(CARRY_FILM_S + box_s + r5.FILM_AFTER_S) // 60)


def heading(box_s):
    return f'5d. Rung 11: the aim, what is new, the carry, what to film, what counts as a result (SEP service: wait of {r9.CPU_WAIT_S} s, box of {box_s} s)'


def page_legend(m1_, box_s, real=None):
    """The lines that the guide's section 5b gets after MON EXIT: rung 10's (rung 7's legend of the reporter's window lines, then the runner's notes of its big-file mode and the lines of the carry)."""
    return r10d.page_legend(m1_, box_s, real)


def new_text(panel):
    """WHAT IS NEW: rung 10's form with the SEP service, the numbers of the builder's comparison with rung 10's own guest."""
    d = panel['rung11']['diff']
    pre = d['preload']
    return (f'WHAT IS NEW beyond rung 10 (record {r11b.RUNG10_RECORD[:8]}...{r11b.RUNG10_RECORD[-5:]}, boot 32: section 0a). The monitor (053a239f..., inside SNAPMON-M1-ACK.BIN), the root-carry pair, the runner (Q1N1-PAYLOAD.EFI '
            f'af76e0bf...), the reporter\'s lines, the panel, serial=2, the three store classes, let_panic, the acknowledge, the PMU\'s clock, the device tree ({d["nodes"][1]} of {d["nodes"][0]} nodes), the command line, the 6,144 MiB of RAM, the '
            f'root, the ISC and the box of {panel["run"]["box_s"]} s are rung 10\'s, byte for byte in GUEST.DAT but for the data that section 3c lists. WHAT CHANGES is data in GUEST.DAT alone: (1) THE SEP ASC MODEL IS SWITCHED ON: '
            'PARAMS words 1047 to 1050, the model\'s configuration words 1 to 4, go from 0, 0, 0, 0 to 1, 346, 343 and 7 (the transport, the interrupts and the flags rom status, service bootstrap and pnon), the model that rung 10 had '
            f'and that answered nothing. (2) THE SEP FIRMWARE IS A PRELOAD: {pre["bytes"]:,} bytes, the whole of sep-firmware.j700.RELEASE (SHA-256 {pre["sha256"][:8]}...), one new chunk at 0X{pre["dest"]:X}, named by the device tree (two '
            'properties, `SEPFW` in /chosen/memory-map and `sepfw-loaded` on the SEP nub) and by PARAMS words 1122 and 1123. (3) THE RAM DISK MOVES UP BY THE PRELOAD\'S SIZE, to '
            f'0X{d["medium"]["dest"]:X}: /chosen\'s boot-ramdmg-extents starts there, and the free-memory start moves from 0X{d["avail"][0]:X} to 0X{d["avail"][1]:X} in the three places that hold it (twice in HANDOFF, PARAMS word 46); '
            f'boot_args\' device-tree length grows by 88 bytes. (4) GUEST.DAT is {d["guest_bytes"][1]:,} bytes in {d["count"]} chunks (rung 10\'s: {d["guest_bytes"][0]:,} in {r11b.RUNG10_CHUNK_COUNT}): '
            f'{d["guest_bytes"][1] - d["guest_bytes"][0]:,} bytes more. NOTHING ELSE changes: no register, no system-register class, no store class, no host link, no write to the stick.')


def aim_text(panel):
    """THE AIM: the one question, what boot 32 showed, what the host reading says and the stages that the classes follow."""
    return ('THE AIM. One question: does bs-early-tasks return, and launchd go on with its boot tasks, when the guest has a `sep-endpoint,pnon` service, and where is the next stop? Boot 32 (rung 10) answered the question of rung 10: '
            'the ISC took, launchd ran its boot tasks to rc.cdrom and the log stood still from the ACM line of bs-early-tasks to the end of the box, apart from seven lines about a write-locked disk (section 0a, OBSERVED once). The host '
            'reading (files/boot32-writelock-report.md section 3.4 of the session: the disassembly of the BaseSystem and of the kernelcache, a file and not a run; INFERRED throughout) says why. After its ACM line bs-early-tasks '
            'calls bootpolicy_has_local_policy_support, which does no I/O, and bootpolicy_get_current_os_type, which sends the BootPolicy command 0x3e through the BootPolicy kext; every command path calls '
            'BootPolicy::getSEPEndpoint, which, while the kext has no endpoint, builds a name match for `sep-endpoint,pnon` and calls waitForMatchingService with a timeout of -1, then waits on a flag; no timeout path was found. Only '
            'AppleSEPManager, from the endpoint advertisements of a running SEP, creates an AppleSEPEndpoint of that name, and this guest has `sepfw-load-at-boot` 0, no SEP firmware and a SEP model that answered nothing, so the user '
            'thread sleeps in the kernel for ever, rc.cdrom never returns and launchd starts no other task. THIS RECORD GIVES THE WAIT WHAT IT WAITS FOR and changes nothing else: the A16 chain\'s virtual SEP service answers the '
            'ROM\'s status requests, bootstraps the shared buffers and advertises the `pnon` endpoint, and answers the command 0x3e with the OS type 2 ("ordinary recoveryOS"). The stages, in the order the film meets them (INFERRED; '
            'nothing of this has run on the unit, and the repo holds no A16 log of these lines): (0) THE CARRY, before the guest, as boot 32 showed it (below). (1) THE START AND THE MOUNTS as in boot 32: the noise of the missing models, '
            'the clock\'s lines, the mount of the root and of the ISC, launchd and its tasks to rc.cdrom (OBSERVED once). (2) THE SEP, new, in the kernel\'s log before launchd or during it: AppleSEPManager sees a firmware preload '
            '(the `sepfw-loaded` property), starts the ROM handshake with the model and '
            'publishes the endpoint; the strings of its lines are UNKNOWN. (3) bs-early-tasks, after its ACM line: bootpolicy_get_current_os_type gets the type 2 and the task takes the recovery branch: `' + RECOVERY_LINE
            + '` or, if the ACM call fails, `' + ERROR_LINE + '` (the task then exits non-zero, which launchd logs and survives: INFERRED); `' + NOT_RECOVERY_LINE + '` is NOT expected, and would mean that the type was neither 1 nor 2. '
            '(4) THE BOOT TASKS AFTER rc.cdrom, in launchd\'s order (INFERRED from docs/SP11-AFTER-ISC.md section 6.1): `(init-with-data-volume) Doing boot task`, `(fips) Doing boot task`, "About to call the FIPS_POST function ..." '
            'and "Returned from calling the FIPS_POST ..." (the first heavy EL0 compute: a failure is `boot task failure: fips`), cache-start, init_featureflags, auearlyboot and aidearlyboot, the Skipping column and `Early boot '
            'complete. Continuing system boot.` (5) BEYOND THEM, the daemons: kernelmanagerd with the ISC\'s empty volumes, WindowServer\'s wait for a Metal device, recoveryosd, and any client of the SEP that this guest does not '
            'serve (xART, SKS, entropy, other BootPolicy commands: the model answers 0xff, "not supported", to any command but 0x3e): each is a possible next wait. The film names the stage that the guest reached and the last '
            'line it printed there.')


def carry_text(panel):
    """THE CARRY: what boot 32 showed of it (OBSERVED once), what this record's file changes (INFERRED from boot 32's numbers), what to wait for and what each refusal would be."""
    d = panel['rung11']['diff']
    size = panel['rung11']['guest_bytes']
    lines, of = size // (PROGRESS_MIB << 20), -(-size // (1 << 20))
    ops = -(-size // (8 << 20))
    return ('THE CARRY (boot 32 ran it once, for rung 10\'s file of 1,926,984,384 bytes; the lines and their order are read on the host in the runner\'s source, q1n1 9ea1bdc, a file and not a run). WHAT BOOT 32 SHOWED '
            '(OBSERVED once; one film of one camera, the phone moved and defocused at 64 to 76 s of it; times are the film\'s clock, 1 s; the AUTORUN line is at 2 s): (1) THE READ, from 8 s to 52 s, about 40 MiB/s: '
            '`PAYLOAD READ INDEX=2 MIB=64 OF=1838` at 8 s and one such line for each further 64 MiB, ON THE PANEL, the last, MIB=1792, by 52 s (no line for 1838: the last step is not a multiple of 64 MiB, INFERRED). '
            f'(2) THE HASH, from 53 s to 62 s: `PAYLOAD HASH INDEX=2 MIB=64` at 53 s to MIB=1792, and then the five PAYLOAD LOADED lines TOGETHER, by 62 s. (3) The SP11 EBS lines, `PAYLOAD READY FILES=5 RANGES=8 CODE=2`, `PAYLOAD BIGFILE ...`, '
            'a stretch that the film did not frame (64 to 76 s) in which the firmware sweeps the declared ranges and the runner bounces, `PAYLOAD VERIFY=OK`, `PAYLOAD CALL 0 6AF26A840736A714` and `SNAPMON START VERSION=1 EL=0X8 POLICY=0X3`, '
            'on a frame by 88 s. (4) THE WRAPPER: `STAGE=GUEST_OK CHUNKS=347 POLICY=0X3 TICKS=486299748` (25.3 s from its entry: the digests of the file), `STAGE=COPYING` by 93 s, `STAGE=COPIED COPIED=347 BYTES=3112941024 '
            'HASHED=180 HASHED_BYTES=1926960160` by 103 s, `SNAPMON NEXT GIC STORES AFTER 8 S` at 108 s and `SNAPMON MON CALL` at 111 s; the panel was cleared at 111.7 s and the kernel\'s text began at about 112 s. The page of the '
            'end: `TICKS HZ=19200000 PLACED=40363 COPIED=505154854 HASHED=760266499` (26.3 s from the wrapper\'s entry to the end of the copy, 39.6 s to the HASHED figure, which is INFERRED to be the end of its verify: counted from probes/'
            'sp11-stick-wrapper.c, read on the host) and `GUEST.DAT BASE=0XF8D248000 BYTES=1926984384`. So the carry took about 109 s from the AUTORUN line to the MON CALL line and about 103 s from the first READ line, of which '
            'PAYLOAD CALL 0 to the MON CALL line was at least 23 s and about 40 s at most (UNKNOWN to a few seconds: the call\'s own line is on a frame by 88 s). The rate of the stick was about 40 MiB/s, as in boot 28. WHAT THIS RECORD '
            f'CHANGES (INFERRED; the arithmetic is boot 32\'s): the file is {d["guest_bytes"][1] - d["guest_bytes"][0]:,} bytes longer (0.3 %), so the runner reads and hashes {size:,} bytes: {lines} lines of each (MIB=64 to {lines * PROGRESS_MIB}, '
            f'OF={of}) and the sweep has {ops} operations of 8 MiB (rung 10\'s: 230); the wrapper places {r11b.SEP_BYTES:,} bytes more (0.2 %) and stores the preload like any data, so its digests and copy take about 0.1 s more than boot 32\'s 26.3 s. THE '
            f'CARRY IS THEREFORE EXPECTED TO TAKE WHAT BOOT 32\'S TOOK, within a few seconds, and THE WAIT BEFORE THE MON CALL LINE IS ABOUT {WRAPPER_S} s at most from PAYLOAD CALL 0, a page that is silent but for the wrapper\'s '
            'lines. WHAT THE OPERATOR SEES, IN ORDER, from the Shell\'s AUTORUN line: the READ lines, the HASH lines, the five PAYLOAD LOADED lines TOGETHER after the last HASH line, the SP11 EBS lines, PAYLOAD READY and PAYLOAD BIGFILE, '
            'the stand-still of the sweep and the bounce, the bring-up page, PAYLOAD VERIFY=OK, PAYLOAD CALL 0 (which spends the approval: section 5c) and the wrapper\'s lines to MON CALL (boot 32\'s film showed them). A DARK PANEL BY '
            'ITSELF IS NOT A RESULT. The waits before FORCE OFF are section 5\'s (a READ line is due about every ' + f'{PROGRESS_MIB / READ_MIB_S:.1f} s and a HASH line about every {PROGRESS_MIB / HASH_MIB_S:.1f} s; {LINE_WAIT_S} s without one, '
            f'{CARRY_WAIT_MIN} minutes without any change before PAYLOAD CALL 0 or {CALL_WAIT_S} s between it and MON CALL is a stall); they are several times the figures of boot 32 and not measurements, and FORCE OFF then spends a boot '
            'that did not run the guest, which the coordinator may repeat with the same files (section 5c). WHAT TO FILM is the whole panel from the '
            f'Shell\'s countdown to {r5.FILM_AFTER_S} s after the SNAPREP page (about {film_min(panel["run"]["box_s"])} minutes), with ONE camera that stays framed on the panel and in one orientation from the first frame to the last: '
            'boot 32\'s film lost the wrapper\'s first lines to a moved phone and the kernel\'s first lines before launchd to a turned one (OBSERVED once), and the READ lines scroll off, so the film and not a photograph is their '
            'record. Photograph the SNAPREP report page too, after the film, with the whole page in the frame. A REFUSAL OF THE CARRY comes before the guest: nothing of the kernel is on the panel, and its NAME is the result. '
            'The names and what each would mean: ' + '; '.join(f'{name}: {text}' for name, text in d9.CARRY_REFUSALS) + '. Boot 32\'s file passed all of them; a refusal that is new would come from what this record changes (a '
            'longer file by 6 MB and 231 operations, a placement with a preload: PLACE_* and CHUNK_* are not expected). A RESTART OF THE SURFACE DURING THE CARRY is a result of the carry and not of the guest: the guest has not run, the '
            'approval is spent only if PAYLOAD CALL 0 printed, and the film says when the Shell\'s countdown or the logo came back and what the last line was.')


def expect_text(panel, wait_s):
    """WHAT TO EXPECT: the course of the run from the MON CALL line, in the stages of THE AIM."""
    box_s = panel['run']['box_s']
    return ('WHAT TO EXPECT. As in boots 21 and 24 to 28 and 32: from the MON CALL line the panel is cleared and fills with the kernel\'s log, and the SNAPREP report page appears on its right when the guest has stopped: at the end of the '
            f'box ({box_s} s) if the guest goes on, sooner on another stop. The first lines are boot 32\'s (OBSERVED once): the noise of the missing models ({r10d.d8.START_LINES}), the bsd_init block, the mount of the root and of the ISC, '
            '`load_init_program: attempting to load /sbin/launchd`, libignition\'s lines, `BaseSystem environment starting.` and launchd\'s boot tasks, each as `(NAME) Doing boot task` or `(NAME) Skipping boot-task`, through '
            f'`(rc.cdrom) Doing boot task` at launchd\'s clock of about 12.8 s (boot 32: by about 13 s after the MON CALL line) and the ACM lines by about 20 s. WHAT IS NEW comes after the line `{ACM_LINE}`: boot 32 printed nothing more of '
            'that task; with the SEP service the next line is expected to be `' + RECOVERY_LINE + '` (or `' + ERROR_LINE + '`) and then `(init-with-data-volume) Doing boot task`, in the order of THE AIM, possibly within a '
            'few seconds (INFERRED; the time of the SEP handshake is UNKNOWN). ' + NOISE + ' A silent stretch is not a failure by itself: a boot task that waits is silent. A dark panel is expected for part of the time '
            'when the kernel clears it; it is a restart only if the Shell\'s countdown or the runner\'s first lines come back. ' + f'{r2.force_off(wait_s)}. {r2.COUNT.format(wait=wait_s)}')


def predicts_text(panel):
    """WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT, for the guest with the SEP service."""
    box_s = panel['run']['box_s']
    return ('WHAT THE RECORD PREDICTS, AND WHAT FALSIFIES IT (INFERRED; no probabilities; read on the host in the loader, the monitor\'s ELF, the BaseSystem image, the kernelcache and boot 32\'s film, a file and not a run). '
            'PREDICTION: the carry takes what boot 32\'s took (THE CARRY); the kernel mounts the root and the ISC and launchd runs its tasks to rc.cdrom as in boot 32, in the same order and at about the same times; AppleSEPManager '
            'finds the preload and the model\'s ROM answers, the endpoint `sep-endpoint,pnon` is published, bs-early-tasks gets the OS type 2 and prints `' + RECOVERY_LINE + '` (or `' + ERROR_LINE + '`), rc.cdrom returns and the '
            'tasks after it go in launchd\'s order to `Early boot complete. Continuing system boot.` and the daemons; the seven `disk1: device is write locked.` lines come again, as noise. THE CLEAN END THAT THIS RECORD CAN '
            f'GIVE: MON STOP WATCHDOG at the end of the box ({box_s} s after the call) with launchd\'s daemons or a later wait on the panel, wdt=-1 keeping XNU\'s own watchdog off. A userspace panic ends the guest sooner, and the '
            f'kernel\'s own panic for the CPU that never comes, "cpu 1 failed to boot for the first time", would come about {r9.CPU_PANIC_AT_S} s after the call (INFERRED), {r9.CPU_PANIC_AT_S - box_s} s after the box: it is not expected inside it. '
            'FALSIFIERS: THE SAME STALL (the ACM line and nothing more to the end of the box: the endpoint is still not published, or the wait is not where the host reading puts it); `' + NOT_RECOVERY_LINE + '` or `' + BS_ERROR + '` (the model\'s reply is '
            'not what libbootpolicy takes: EARLY BOOT and LATER WAIT read on); a panic that names AppleSEPManager, AppleSEPKeyStore or another SEP class; the old failure, mount-phase-1 with its ten rounds, or a root that does not mount (the RAM disk\'s new start, '
            '16 KiB aligned and not 1 MiB aligned, is not found as before); a MON STOP of any kind but WATCHDOG, among them a refusal of the SEP model (A= or B= in 0X282600000..0X282609000, or in the SEP register pages that have '
            'no model, 0X282609000..0X282688000 and 0X282050000..0X2820B0000) or of the SEP DART admission (an UNNAMED stop, A= 0X2D00000000 plus the device result), a MON STOP DEVICE_RESET (class WD1), or '
            f'a MON STOP S2_FAULT with {r5.WINDOW} {r5.FALSIFIER_ACK}; the ApplePMGR assertion again; a count of the seven write-locked lines or a time that is not boot 32\'s (a finding); the carry taking more than the waits of '
            'section 5. THE LAST LINE OF THE LOG AND THE TIME OF ITS LAST CHANGE are a result in every class that has no panic text; the page has no counter of the SEP model\'s traffic (`MON CNT MMIORD` and `MMIOWR` are the UART '
            'window\'s: boot 32\'s 17414 and 10), so the kernel\'s lines are the only sign that the model was used.')


def decides_text():
    """WHAT THE FILM AND THE PAGE DECIDE: the carry, the panel, launchd's tasks in order with the test of the endpoint, then the page."""
    old = r10d.decides_text()
    return patched_once(old,
                        ('(what this record changes has not been seen; boots 21 and 24 to 28 are the comparison, OBSERVED once each)', '(what this record changes has not been seen; boots 21, 24 to 28 and 32 are the comparison, OBSERVED once each)'),
                        ('from the film, against boot 28\'s (THE CARRY)', 'from the film, against boot 32\'s (THE CARRY)'),
                        ('(boot 28: the model\'s seed plus 4 s)', '(boots 28 and 32: the model\'s seed plus 4 s)'),
                        ('(3) AT mount-phase-1: do the ten rounds of `wait_for_node:266: APFS IOKit node lookup timed out` come (THE ISC DID NOT TAKE), and are the lines about the roles 10 and c0 as in boot 28; '
                         '(4) the first task after mount-phase-1 and every `+` line of a script that follows it, and the NAME in `Boot task failed: NAME` if there is one; (5) any line about the ISC, the xART volume, '
                         '/System/Volumes/xarts, a mount error or SEP, and any panic text;',
                         '(3) AT mount-phase-1: do the ten rounds of `wait_for_node:266: APFS IOKit node lookup timed out` come again (they did not in boot 32: the lookup found the ISC), and are the three volumes mounted as in boot 32; '
                         '(4) THE SEP: any line about AppleSEPManager, the SEP or its endpoint before or after launchd, and the line `' + ACM_LINE + '` followed, or not, by `' + RECOVERY_LINE + '`, `' + ERROR_LINE + '` or `'
                         + NOT_RECOVERY_LINE + '`, with its time; (5) the first task after rc.cdrom (`(init-with-data-volume) Doing boot task`), every `+` line of a script that follows it, and the NAME in `Boot task failed: NAME` if '
                         'there is one, and any panic text;'),
                        ('boot 27\'s stop was ', 'boot 32\'s stop was MON STOP WATCHDOG PC=0XFFFFFE000B8716A8 with SPSR 0X604003C4 after 300.65 s, boot 27\'s stop was '),
                        ('boot 28\'s was 769573015, 40.082 s', 'boot 28\'s was 769573015, 40.082 s and boot 32\'s 5772490110, 300.65 s')) + ' The known noise of boot 32 is listed under WHAT TO EXPECT.'


def filming_text(panel, wait_s):
    """THE FILM: rung 9's, with the carry as boot 32 showed it and the numbers of this record."""
    text = d9.filming_text(panel, wait_s)
    return r8.patched(text, ('THE FILM is rung 8\'s, from the Shell\'s countdown through THE CARRY (about two minutes: the runner\'s progress lines and then a still page, which the film times)',
                             'THE FILM is rung 9\'s, boot 28\'s and boot 32\'s, from the Shell\'s countdown through THE CARRY (the runner\'s progress lines, then a still page, which the film times), with one camera framed on the panel '
                             'in one orientation from the first frame to the last and without a stop (boot 32\'s film ended 190 s into the call)'),
                      (f'(about {r9.FILM_MIN} minutes in all for this box of {panel["run"]["box_s"]} s)', f'(about {film_min(panel["run"]["box_s"])} minutes in all for this box of {panel["run"]["box_s"]} s)'),
                      ('(the clock driver\'s lines about 7 s in, the time of the bsd_init block and THE LAST LINE OF THE LOG AND THE TIME OF ITS LAST CHANGE are results in every class that has no panic text)',
                       '(launchd\'s first line and the time of each of its tasks, the line `' + ACM_LINE + '` and the line after it, the last `+` line of a script, and THE LAST LINE OF THE LOG AND THE TIME OF ITS LAST CHANGE, '
                       'which are results in every class that has no panic text)'),
                      ('(boots 21, 23, 24, 25, 26 and 27: OBSERVED once each)', '(boots 21, 23, 24, 25, 26, 27, 28 and 32: OBSERVED once each)'))


def panic_text():
    """WHAT A PANIC LOOKS LIKE: the text of the kernel's panic and the userspace panic that boot 28 showed, for this record."""
    return ('WHAT A PANIC LOOKS LIKE (boots 24 and 28 showed one each, OBSERVED once each; boot 32 none). A KERNEL PANIC is `panic(cpu 0 caller 0x...): ` and a reason, which for the SEP names AppleSEPManager, AppleSEPKeyStore, '
            'AppleSEPEndpoint or the SEP (UNKNOWN: the strings of this kernel were not collected). A USERSPACE PANIC is boot 28\'s: launchd prints `Boot task failed: NAME` and `Panicking in 3 seconds.`, and the kernel '
            'panics with `userspace panic: boot task failure: NAME - exited due to SIGABRT`; nested panics in the RTBuddy path, `Nested panic count exceeds limit 5, machine will reset or spin` and `wdog: panic chipreset` follow, '
            'and about a second later MON STOP S2_FAULT at the kernel\'s chip-reset path (boots 24 and 28): a later stop and not a result of its own. THE TEXT AND THE LINES BEFORE IT ARE THE RESULT: the coordinator transcribes the '
            'first lines verbatim from the film and the stills; the class is RUNG 11 SEP PANIC if a SEP class is named, RUNG 11 PANIC TEXT otherwise.')


def results_paragraphs(panel, run, wait_s):
    """The results of rung 11, one paragraph each, in the operator's words, read in this order from the film of either camera, the stills and the page: the first class that fits is the film's. The classes of rung 10 that
    still hold are rung 10's own words (tools/sp11_stick_bundle_panel_rung10d.py), with the rung's number changed and the facts of boot 32 put in."""
    box_s = run['box_s']
    old = r10d.results_paragraphs(panel, run, wait_s)
    again = [text.replace('RUNG 10 ', 'RUNG 11 ', 1) for text in old]
    carry, panic, not_a_result, not_passed_a, wd1, new_stop, not_passed_b = again[1], again[4], again[5], again[6], again[7], again[9], again[12]
    assert carry.startswith('RUNG 11 CARRY STOPPED') and panic.startswith('RUNG 11 PANIC TEXT') and not_a_result.startswith('RUNG 11 NOT A RESULT'), 'the classes of rung 10 have changed'
    assert not_passed_a.startswith('RUNG 11 NOT PASSED, (a)') and wd1.startswith('RUNG 11 WD1') and new_stop.startswith('RUNG 11 NEW STOP') and not_passed_b.startswith('RUNG 11 NOT PASSED, (b)'), 'the classes of rung 10 have changed'
    carry = patched_once(carry, ('(boot 28 passed the read, the hash, the placement, the descriptor, the read above 4 GiB and the flush: a refusal that is new points at what this record changes, the ISC\'s zeros in the copy and the verify)',
                                 '(boots 28 and 32 passed the read, the hash, the placement, the descriptor, the read above 4 GiB and the flush: a refusal that is new points at what this record changes, a file 6 MB longer and a preload in '
                                 'the placement)'))
    not_a_result = patched_once(not_a_result, ('read launchd\'s lines and the last lines of the log', 'read launchd\'s lines, the ACM line and the lines after it, and the last lines of the log'))
    wd1 = ('RUNG 11 WD1: no panic text and MON STOP DEVICE_RESET: a device model of the monitor asked for a reset of the guest (A= and B= are the two words of the bitmap of the models that asked: probes/xnuboot/clock_timer.c:245-253 '
           'and report_layout.c:170, read on the host). The guest\'s virtual watchdog, WD1, is INFERRED to be the usual one, but boot 32 spanned its wrap at 178.96 s (2^32 ticks of the guest\'s 24 MHz counter) and ran to MON STOP '
           'WATCHDOG at 300.65 s with no reset (OBSERVED once), so a reset here is new and, with the SEP model switched on, may be that model\'s own request. THE RESULT IS THAT THE RUN WAS CUT BY A DEVICE MODEL\'S RESET: the last line of the '
           'log and its time say how far the kernel had got (a finding to hand back, with the page).')
    new_stop = patched_once(new_stop, ('boot 28 ran launchd, dyld and the shared cache to a panic of its own without one (OBSERVED once)', 'boots 28 and 32 ran launchd, dyld and the shared cache without one (OBSERVED once each)'))
    clock_from, clock_to = new_stop.index(' THE CLOCK MODEL REFUSED AN ACCESS:'), new_stop.index(' THE PROFILE DID NOT TAKE:')
    new_stop = new_stop[:clock_from] + (' THE CLOCK MODEL REFUSED AN ACCESS: MON STOP UNNAMED with B= in 0X308700000..0X308718000, the clock model\'s window (INFERRED from probes/xnuboot/mmio_dispatch.c: the reporter does not name a '
                                        'device model\'s refusal): a finding about the model; boot 32\'s 1,180,003 clock reads ran without one (OBSERVED once).') + new_stop[clock_to:]
    not_passed_b = patched_once(not_passed_b, ('NOT PASSED for rung 10, which has not reached its aim', 'NOT PASSED for rung 11, which has not reached its aim'))
    cut_from, cut_to = new_stop.index(' THE PROFILE DID NOT TAKE:'), new_stop.index(' THE STOP MOVED:')
    new_stop = (new_stop[:cut_from] + ' THE PROFILE DID NOT TAKE: A= lies in the window of a node that the quiet profile withdrew (the 43 nodes of the base board\'s DeviceTree.j700ap, listed in section 3c under WITHDRAWN): boots 27, 28 and '
                '32 ran this tree without such a stop (OBSERVED once each), so it would be new.' + new_stop[cut_to:]) + (
        ' A STOP IN THE SEP MODEL OR ITS DMA (INFERRED from the sources, read on the host: probes/xnuboot/mmio_dispatch.c and compat/device/device_asc.c): a MON STOP whose A= or B= lies in the SEP ASC window, 0X282600000 to 0X282609000, '
        'or in a SEP register page that has no model (0X282609000 to 0X282688000, 0X282050000 to 0X2820B0000: the monitor fails closed on an access it does not take), or an UNNAMED stop with the device result of the SEP model '
        '(A= is 0X2D00000000 plus the device result, B= the address): a refused SEP DART admission ends so too, its event (code 0X5345500000000000 plus a number) being in the monitor\'s '
        'log of 512 events and not on the page, which prints five events and the stop): the register or the buffer that the SEP manager '
        'reached, its PC=, A= and the last line of the log with its time are the result, and the finding is which part of the SEP model the next record has to give or refuse.')
    head = ('THE RESULTS. M1\'s own verdict is section 5a\'s and is reported beside rung 11\'s. The carry is read first, then the panel, then the stop, and for a stop at the end of the box the last line of the log and the '
            'time of its last change; a film is in the first class below that fits, in this order, and every film fits one. The aim of this rung is the answer to ONE question, whether bs-early-tasks returns once the guest has the '
            f'virtual SEP service, and where the next stop is: THE SAME STALL, EARLY BOOT and LATER WAIT read it, each as a stage of THE AIM, and a stop of any kind is read for what it is. SEP PANIC and NEW USERSPACE STOP are '
            'results about the SEP service and the tasks after it. CARRY STOPPED, NOT A RESULT and the two NOT PASSED classes are the failures of the record: nothing is learnt about the guest, or the record did not reach its aim.')
    sep_panic = ('RUNG 11 SEP PANIC: the panel shows a kernel panic that names AppleSEPManager, AppleSEPKeyStore, AppleSEPEndpoint, the credential manager in a SEP path or another SEP class, with or without `Nested panic` and '
                 'boot 24\'s and 28\'s end, MON STOP S2_FAULT at a read in the kernel\'s chip-reset path, which follows within about a second and is a later stop and not a result of its own. THE TEXT IS THE RESULT: the coordinator '
                 'transcribes its first lines verbatim from the film and the stills and hands them back, with the last kernel line before it and the time. It says that the SEP model got far enough for the SEP manager to act on it '
                 '(INFERRED) and what it did not like (UNKNOWN: the panic region of the ROM model, a power transition, the firmware release, a service that the model does not give).')
    userspace = ('RUNG 11 NEW USERSPACE STOP: launchd\'s panic names a task: `Boot task failed: NAME` and `userspace panic: boot task failure: NAME - ...`, with a NAME that is not mount-phase-1 (INFERRED to be init-with-data-volume, '
                 'fips or one of the early tasks of THE AIM: fips is the first heavy EL0 compute, and `FIPS_POST failed!` precedes `boot task failure: fips`), or mount-phase-1 WITH its ten rounds of `wait_for_node:266: APFS IOKit node '
                 'lookup timed out` (the old failure: the ISC did not take, and the guest\'s RAM disk, which now starts 16 KiB aligned at 0X88F2DC000, is the suspect: UNKNOWN). THE RESULT IS THE NAME, the `+` lines of a script that came '
                 'before it, the lines of the failed command and the time. A boot task that does not fail but waits is LATER WAIT. The S2_FAULT after the panic is a later stop and not a result of its own.')
    same = (f'RUNG 11 THE SAME STALL: no panic text, MON STOP WATCHDOG at the end of the {box_s} s box, and the log ends as boot 32\'s did: the line `{ACM_LINE}` is the last of its task, then the three USB lines and the seven `disk1: '
            f'device is write locked.` lines (noise: KNOWN NOISE above), and nothing else; none of `{RECOVERY_LINE}`, `{NOT_RECOVERY_LINE}` and `{BS_ERROR}` came. THE RESULT: the endpoint is still not published, or the wait is not '
            'where the host reading puts it (INFERRED). The next reading is the kernel\'s own lines about the SEP before launchd (a handshake that stopped, `no-firmware-boot` or `boot-required`: UNKNOWN strings), which are the only sign that the model was used (the page '
            'has no counter of it: MMIORD and MMIOWR are the UART window\'s), and then the question is whether AppleSEPManager published nothing (the model\'s answers '
            'did not reach it: a finding about the interrupt or the model\'s time) or published something else. NOT the failure of the record: the aim, one question, is answered.')
    early = (f'RUNG 11 EARLY BOOT: no panic text, MON STOP WATCHDOG at the end of the {box_s} s box (an earlier stop is NEW STOP), and `{RECOVERY_LINE}` or `{ERROR_LINE}` printed (or `{NOT_RECOVERY_LINE}` or `{BS_ERROR}`), then '
             '`(init-with-data-volume) Doing boot task`, `(fips) Doing boot task`, the two FIPS lines and `Early boot complete. Continuing system boot.`. THE RESULTS ARE, each with its time from the MON CALL line: (1) the line after the '
             'ACM line and its text (the endpoint was published: INFERRED); (2) each boot task named after rc.cdrom; (3) `Early boot complete`; (4) the daemons\' lines at the end (kernelmanagerd, WindowServer\'s abort and '
             'restart, recoveryosd: INFERRED from the A16) and the last line; (5) the stop and its page. THIS IS THE BEST END THAT THIS RECORD CAN HAVE: macOS ran its early boot under the monitor to its daemons, which is not a desktop '
             'and claims nothing of it.')
    later = (f'RUNG 11 LATER WAIT: no panic text, MON STOP WATCHDOG at the end of the {box_s} s box, `{RECOVERY_LINE}` or `{ERROR_LINE}` printed (or `{NOT_RECOVERY_LINE}` or `{BS_ERROR}`, as in EARLY BOOT; the endpoint was published and bs-early-tasks returned: INFERRED), and the log '
             'then ends before `Early boot complete`, silent for the last stretch (say how long, from the time of its last change), or at a `Doing boot task` line, a `+` line or a daemon\'s line that stands: a task that waits '
             '(INFERRED: another client of the SEP that this guest does not serve, xART, SKS or entropy, or a BootPolicy command other than 0x3e, which the model answers with 0xff; a long compute of fips; a driver that waits for a device '
             'that has no model). THE RESULT IS THE LAST LINE, ITS TIME AND THE NAME OF THE TASK, with the guess that the film allows. MON TIM says whether the timer is delivered (VECTORS above 0 is the normal page of a guest '
             'that waits, as in boots 26, 27 and 32). The MON ACK, MON CNT and MON CON lines are findings to read, not classes. The next record adds the layer that the last line points at.')
    return (head, carry, sep_panic, userspace, panic, not_a_result, not_passed_a, wd1, new_stop, same, early, later, not_passed_b)


def exposure_text():
    """THE NEW EXPOSURE: what the SEP model adds to the monitor's reach, and how it fails."""
    return ('THE NEW EXPOSURE (INFERRED from the sources, read on the host; nothing of it has run on the unit). Beyond WHAT DOES NOT CHANGE: the guest\'s accesses to the SEP ASC window, 0X282600000, 0X9000 bytes, trap to the monitor, '
            'whose SEP model answers them from its own state, writes the guest\'s RAM (status words and the shared buffers that the SEP DART model admits) and raises two virtual interrupt lines; it does not address the unit\'s own SEP, '
            'and the monitor\'s stores stay in the three classes. If the model misbehaves the monitor fails closed (a MON STOP, which the page names) or the guest waits and the box ends the run at 300 s; PARAMS that the monitor\'s '
            'prepare refuses (a SEP service flag without the preload is -25) end the run before the guest. The recovery is section 5c\'s. The monitor\'s SEP paths ran in no boot on the Surface (UNKNOWN), and a host replay of the '
            'kernel\'s own code against them is not a run of them under this monitor.')


def section_5d(panel, wait_s):
    """Section 5d of the record of rung 11, after 5c, in the operator's words. `wait_s` is the silence rule's wait for the box (the guide's silence_s)."""
    box_s = panel['run']['box_s']
    texts = (new_text(panel), d9.fixed_text(panel), exposure_text(), aim_text(panel), carry_text(panel), expect_text(panel, wait_s), predicts_text(panel), filming_text(panel, wait_s), d7.page_text(), decides_text(), panic_text(),
             *results_paragraphs(panel, panel['run'], wait_s))
    return (heading(box_s), *(line for text in texts for line in m1t.wrap(text, 3, 6)))


def step4_text(guest, label):
    """5c, step 4: the digits that tell this bundle from rung 10's (GUEST.DAT's size and digits, PIN.DAT's, the label, the chunk count and PAYLOAD.MAN's differ; the programs and the runner are rung 10's, boot 32's)."""
    return (f' The monitor\'s, the reporter\'s and the runner\'s digits are rung 10\'s (the root-carry pair, which ran in boots 28 and 32): INDEX=0 ... SHA={m1.ROOT_CARRY_MONITOR_SHA256[:16].upper()} and INDEX=1 ... SHA={m1.ROOT_CARRY_REPORTER_SHA256[:16].upper()}. The runner prints the '
            'five PAYLOAD LOADED lines TOGETHER, after the last of its PAYLOAD HASH lines and not before (OBSERVED once in boots 28 and 32: they came after the READ and HASH lines, about '
            f'{READ_S + HASH_S} s after the first READ line), so INDEX=0 and INDEX=1 are on the screen only then; INDEX=2 is GUEST.DAT: INDEX=2 ... BYTES={guest["size"]} SHA={guest["sha256"][:16].upper()} (rung 10\'s: '
            f'{r11b.RUNG10_GUEST_BYTES} bytes, SHA={r11b.RUNG10_GUEST[:16].upper()}), and on the SNAPMON STAGE=PIN_OK line LABEL={label} CHUNKS={guest["chunks"]} (rung 10\'s record gave '
            f'LABEL={r11b.RUNG10_LABEL} CHUNKS={r11b.RUNG10_CHUNK_COUNT}; this record cannot name its own PIN.DAT SHA, which depends on this record\'s SHA-256). The line PAYLOAD BIGFILE CHUNK=... MAXOPS=... MAXFILE=... TOP=... is on the page too.')


def step5_text(panel):
    """5c, step 5, before the base words' sentences: the carry's lines and waits of section 5, with boot 32's numbers."""
    return (f' The carry comes first (section 5d, THE CARRY): about {READ_S + HASH_S} s of progress lines from the first PAYLOAD READ line (boot 32: the READ lines from 8 s to 52 s of its film, the HASH lines from 53 s to 62 s), the five PAYLOAD LOADED lines '
            f'together, a page that stands still for the sweep and the bounce, and after PAYLOAD CALL 0 about {WRAPPER_S} s more (boot 32: at least 23 s and about 40 s at most) while the wrapper checks, copies and verifies the file '
            f'and the preload; section 5 gives the waits before FORCE OFF ({LINE_WAIT_S} s without a new READ or HASH line, {CARRY_WAIT_MIN} minutes without any change before PAYLOAD CALL 0 and {CALL_WAIT_S} s after it), which are '
            'several times those figures and not measurements.')


def pre_call_lines(panel):
    """The bullets of section 5 on the waits before the call, for the carry: a stall of the progress lines, no change of the page at all before the call, and the wrapper's digests, copy and verify after it."""
    times = f'{CALL_WAIT_S / (WRAPPER_S + GIC_ARM_S):.1f} times'
    return (
        *m1t.wrap(f'- If the progress lines are shown (they were in boots 28 and 32: OBSERVED once each): no new PAYLOAD READ or PAYLOAD HASH line for {LINE_WAIT_S} seconds while the runner loads GUEST.DAT (after the first of them and '
                  f'before the five PAYLOAD LOADED lines): note the last line, whose MIB says how far it had got, and FORCE OFF (section 5c). A line is due about every {PROGRESS_MIB / READ_MIB_S:.1f} s while the file is read, at the '
                  f'stick\'s rate of boot 32 (about {READ_MIB_S} MiB/s, OBSERVED once for one stick), and about every {PROGRESS_MIB / HASH_MIB_S:.1f} s while it is hashed; the {LINE_WAIT_S} s are about '
                  f'{LINE_WAIT_S / (PROGRESS_MIB / READ_MIB_S):.0f} times that gap. A slower stick makes the lines further apart and is no refusal. The approval is not spent (section 5c, THIS APPROVAL COVERS ONE BOOT).', first=3, rest=5),
        *m1t.wrap(f'- No change of the page for {CARRY_WAIT_MIN} minutes at any point after the Shell\'s AUTORUN line and before the runner\'s PAYLOAD CALL 0 line: nothing of M1 has run; note the last line and FORCE OFF '
                  '(section 5c). Besides the progress lines, the page stands still before the first PAYLOAD READ line (the runner\'s start, seconds) and after the last of the runner\'s console lines, PAYLOAD BIGFILE, while the firmware '
                  f'sweeps the declared ranges (231 operations of 8 MiB for GUEST.DAT: the time is UNKNOWN) and the bounce runs; the page is then drawn again (in boot 32 the bring-up page and the wrapper\'s lines were on the film by 88 s, '
                  f'about 26 s after the last HASH line). The {CARRY_WAIT_MIN} minutes are several times the whole carry up to that page, an operator-safe wait and not a measurement. The approval is not spent (section 5c, THIS APPROVAL '
                  'COVERS ONE BOOT).', first=3, rest=5),
        *m1t.wrap(f'- No page change for {CALL_WAIT_S} seconds at any point after the runner\'s PAYLOAD CALL 0 line and before the MON CALL line: note the last line and FORCE OFF (section 5c). The healthy silences in that '
                  f'stretch are the wrapper\'s digests of the file and its copy (together 26.3 s in boot 32 for rung 10\'s chunks, about 26.4 s INFERRED for this guest\'s), after STAGE=PIN_OK, and its verify (UNKNOWN, within the {WRAPPER_S} s '
                  f'that boot 32 took from the call to the MON CALL line), after STAGE=COPYING, and the {GIC_ARM_S} s that the NEXT GIC STORES AFTER 8 S line announces; the {CALL_WAIT_S} s are about {times} the sum of those figures, an '
                  'operator-safe wait and not a measurement.', first=3, rest=5))
