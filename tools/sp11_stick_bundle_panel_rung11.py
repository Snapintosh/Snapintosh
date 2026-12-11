# SPDX-License-Identifier: MIT
"""Rung 11 of the monitor entry run (docs/SP11-VIRTUAL-SEP.md section 5): rung 10's form with the virtual SEP's `pnon` service. Boot 32 ran rung 10's record (098da579...b098a): the
stock kernel mounted the root and the ISC, launchd passed mount-phase-1 and ran its boot tasks to rc.cdrom, and the log then stood still to the end of the box, at the ACM line of bs-early-tasks (OBSERVED once;
files/result-boot32-film.md of the session, the keyed block RUNG10 of section 0a). The host reading (files/boot32-writelock-report.md section 3.4: a read of the disassembly of the BaseSystem's bs-early-tasks and of
the kernelcache, INFERRED throughout) says that the task's next call, bootpolicy_get_current_os_type, waits without a timeout in BootPolicy::getSEPEndpoint for the service `sep-endpoint,pnon`, which only a SEP
manager that has an endpoint advertisement can publish. This record changes ONE thing, in GUEST.DAT and as data: the guest profile quiet-rtc-acm-sep (tools/sp11_stick_bundle_rung11.py; probes/guestprofile_m1.py
bind_sep) switches on the SEP ASC model that rung 10's PARAMS already carry, switched off, and gives it the SEP firmware as a preload. The monitor, the reporter and the runner are rung 10's, byte for byte.

`--cpu-start ack --let-panic --boot-arg cpu_boot_timeout_secs=360 --panel console --time-box-s 300 --guest-profile j700ap-26A428-m1-quiet-rtc-acm-sep --bigfile --ramdisk ... --root-hash ... --trust-cache ...
--isc-image ... --sptm-hvc-calls 0` is the one combination that builds it (tools/sp11_stick_bundle_chunks.py RUNG11_FORM), with the facts' build_label RUNG11 and the label M1RUN-ACKPANIC-P-RUNG11. The guide's table
PANEL takes its words by the key `console+cpu_boot_timeout_secs=360+let_panic+j700ap-26A428-m1-quiet-rtc-acm-sep+isc` (tools/sp11_stick_bundle_panel_rungs.py, kind_key). The words that it shares with rung 10 are
tools/sp11_stick_bundle_panel_rung10.py's, by attribute (a hook that this module does not define is rung 10's, and then rung 9's), and where a sentence of rung 10's is kept with a change, `patched` asserts that it is in
rung 10's words exactly once, so that a change of those words cannot go unnoticed here. Section 5d is tools/sp11_stick_bundle_panel_rung11d.py's. Every sentence that says what this guest is against rung 10's is made from
the builder's own comparison (tools/sp11_stick_bundle_rung11.py, `compare`).

Evidence: EXPERIMENTAL, hardware NOT RUN. The keyed block of boot 32 is the coordinator's reading of one film and one photograph, OBSERVED once; the host reading of why the log stood still is INFERRED; nothing of the
SEP model has run on the unit (UNKNOWN)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_record_m1 as m1t  # noqa: E402
import sp11_stick_bundle_panel_rung5 as r5  # noqa: E402
import sp11_stick_bundle_panel_rung9 as r9  # noqa: E402
import sp11_stick_bundle_panel_rung10 as r10  # noqa: E402
import sp11_stick_bundle_rung11 as r11b  # noqa: E402

NUMBER = 11
PROFILE = ch.RUNG11_PROFILE                 # j700ap-26A428-m1-quiet-rtc-acm-sep
CPU_WAIT_S, BOX_S = r9.CPU_WAIT_S, r9.BOX_S
patched = r9.patched
BOOT32_RECORD = f'{r11b.RUNG10_RECORD[:8]}...{r11b.RUNG10_RECORD[-5:]}'
STAND_HEAD = '0a. Where things stand (boots 20, 21, 23 to 28 and 32; one unit, one boot each; OBSERVED unless INFERRED)'
HEADER = ('3c. The panel as the kernel\'s console with the CPU-start stores acknowledged, let_panic, a wait of 360 s, the quiet guest with the PMU\'s clock bound, a RAM disk that holds the root and an ISC and the '
          'virtual SEP service (rung 11: D9 panel handed, serial=2, cpu_boot_timeout_secs=360, let_panic set, guest profile quiet-rtc-acm-sep, the root-carry pair, stock kernel; docs/SP11-STICK-MONITOR.md section 20)')
VERDICTS = (*r9.VERDICTS, 'SILENT WAIT')
CARRY_WAIT_MIN = r10.CARRY_WAIT_MIN


def keyed_lines(block, what):
    """The paragraphs of section 0a that are one run's result: a keyed block (rung 7's rules: ASCII, no claim without a label, never the word that the project keeps for what an independent run showed),
    with the verdicts of this record (rung 9's and SILENT WAIT, the class that boot 32 fell in). AssertionError for a verdict that this record is not for."""
    assert block['verdict'] in VERDICTS, f'the verdict of {what} is not one that rung 11 is the record for'
    for paragraph in block['words']:
        assert paragraph.isascii() and r9.pp.NEVER not in paragraph, 'a paragraph of a keyed block is not ASCII or uses the word that M1 records never use'
        assert any(label in paragraph for label in ('OBSERVED', 'INFERRED', 'UNKNOWN', 'NOT RUN')), 'a paragraph of a keyed block has no label'
    head = f'{what} (record {block["record"]}, {block["boot"]}; one unit, one boot; the operator\'s film, read by the coordinator): {what.upper()} {block["verdict"]}.'
    return (*m1t.wrap(head), *(line for paragraph in block['words'] for line in m1t.wrap(paragraph)))


# KEYED BLOCK of boot 32 (rung 10: the ISC). The coordinator's reading of the operator's film of the panel and of one photograph of the report page (files/result-boot32-film.md of the session); every line quoted is
# transcribed from a frame, and what the film did not show is said to be UNKNOWN.
RUNG10 = dict(record=BOOT32_RECORD, boot='boot 32', verdict='SILENT WAIT', words=(
    'THE STOCK KERNEL MOUNTED THE ROOT AND THE ISC, LAUNCHD PASSED mount-phase-1 AND RAN ITS BOOT TASKS TO rc.cdrom, AND THE LOG THEN STOOD STILL TO THE END OF THE FILM (OBSERVED once). The film is one camera\'s, 301 s long, '
    'and ends 190 s into the call: the report page and the last 111 s of the box are NOT on it (UNKNOWN); the phone was moved and defocused in the carry (film seconds 64 to 76) and turned at about 113 to 118 s, so the kernel\'s first lines before launchd are smeared (UNKNOWN in part: '
    '`load_init_program`, `bsd_init` and the GPT lines were not read). The report page is one photograph. M1\'s page reads `VERDICTS PIN=OK GUEST=OK POLICY=0X3 '
    'LINES=29` and `MON STATUS=OK ENTERED=0X1` (OBSERVED once).',
    'THE GUEST (OBSERVED once; times are the film\'s clock, 1 s; the carry is timed in section 5d, THE CARRY). The AUTORUN line `AUTORUN M1RUN-ACKPANIC-M-RUNG10` at 2 s, `SNAPMON MON CALL` at 111 s, the panel cleared at 111.7 s and '
    'the kernel\'s text from about 112 s. The kernel\'s lines before launchd are smeared (BLURRY): the '
    'path text of IOHDIXController, KDIDiskImageHub and IODiskImageBlockStorageDeviceInKernel, `mounting volume macOS Base System ... requested by: kernel_task (pid 0)`. libignition printed `hello: hello from launchd.1`, '
    '`boot spec name : disk image`, `root ramdisk : 0x0` and `hardware target : j700ap`; launchd\'s first line is `hello, launchd UUID: D339377B-2AD6-3AED-8AF7-2A437F8C71FE` at 2026-11-20 00:00:04.29 (the clock model took). '
    'The tasks, with launchd\'s own stamps: `(exclaves-boot) Doing boot task`, `(fsck) Skipping boot-task`, `(mount-phase-1) Doing boot task` at 00:00:04.40, whose apfs_boot_util lines mounted Snapintosh-xART, Snapintosh-Preboot and '
    'Snapintosh-Hardware of the ISC (`mount-complete` each) and failed the optional lookups of roles 10, c0 and 20 with status 49245 and `Update volume mount failed - error c05d (errno 93). Ignoring...` and `Log volume mount '
    'failed - error c05d (errno 93). Ignoring...`; `(data-protection) Doing boot task` at 00:00:06.41 and `Skipping SEP firmware load`; detect-installed-roots, select-boot-mode, commit-boot-mode, auto-pivot-root and '
    'allow-non-platform-code at 00:00:06.64; `(restore-datapartition) Doing boot task` with its `+` trace (`rc.temporaryDataVolume`, `bs-data-tasks`, `mount_tmpfs` of the data volume and of /Volumes, `ditto`, setlanguage, '
    'prebootensurer); `(mount-phase-2) Skipping`, `(enable-swap) Skipping`, `(sandbox-enable-root-translation) Doing` and `(rc.cdrom) Doing '
    'boot task` at 00:00:12.78.',
    'THE STILL LOG (OBSERVED once). After rc.cdrom the log has the `ASP: Security policy would not allow process: 23, /System/Volumes/Data/private/etc/rc.cdrom.sh` lines and `vm: ... triggered unnest of range ... of DYLD shared '
    'region` lines of its children (pids 23 to 27, 30), `rc.cdrom -- Arguments:[]`, `rc.prelogindata -- Arguments:[]`, `Preboot is not a mount point - exiting`, `AppleCredentialManagerUserClient: start: SUID=-1,`, `ACMTRM: '
    '_onBaseSystemBooted: BaseSystem booted (bootMode=\'\') - TRM enabled, TRM will start from BS daemon.` and, as its last line of that task, `Sucessfully notified ACM TRM about being BaseSystem booted in () mode.` (by 131 s; the '
    'spelling is Apple\'s). Three USB lines (`failed to find AppleTypeCPhy for atc-phy-parent`, `failed to find phyService`, `failed to find AppleUSBHostPort for usb-port`) came by about 150 s. THEN, FROM 171.0 s, THE LINE '
    '`disk1: device is write locked.` CAME SEVEN TIMES, the seventh by 173.0 s (about 60 to 62 s after the MON CALL line), and NOTHING ELSE CAME to the end of the film at 301 s: no new line, no panic, no `Nested panic`, no '
    '`timed out`. Neither `Sucessfully notified ACM TRM about being in the RecoveryOS.` nor `Not booted into the RecoveryOS.`, the two lines that bs-early-tasks prints after its next call, was printed (OBSERVED once; not every '
    'frame of the scroll was read: a line that went by in under a second can be missing).',
    'THE PAGE (OBSERVED once, one photograph; the report was drawn over the guest\'s last screen): `MON RET=0X0 STATUS=0X0 ENTERED=1 TICKS=5772490110` (300.65 s at 19.2 MHz), `GIC RESTORE CLEAN=YES`, `STAGE=DONE`, `MON STOP '
    'WATCHDOG PC=0XFFFFFE000B8716A8 A=0X56000080 B=0X103C83F50 C=0XFFFFFE000BA87EA0`, `MON EXIT ... SPSR=0X604003C4 ESR=0X0 FAR=0X0` (EL1h with the interrupts masked: the idle thread, INFERRED), `MON COUNTS EVENTS=512 '
    'TRAPS=2947239 ABORTS=0 STEPS=97977 CALLS=155315 DROPPED=3889633`, `MON TIM IRQS=40432 ASSERTS=79537 CLEARS=79537 VECTORS=39048`, `MON CNT MAPS=95404 MAPFAIL=0 DISP=0 PANIC=0 UNDEF=0 MAPOUT=56922 MAPDEV=995 MMIORD=17414 '
    'MMIOWR=10` and `MON ACK COUNT=15`; `CHUNKS TOTAL=347 COPIED=347 HASHED=180` and `GUEST.DAT BASE=0XF8D248000 BYTES=1926984384`.',
    'WHY IT STOOD STILL (INFERRED; read on the host in the disassembly of the BaseSystem and of the kernelcache, a file and not a run). bs-early-tasks, after its ACM line, calls bootpolicy_get_current_os_type, which '
    'sends the BootPolicy command 0x3e through the BootPolicy kext; every command path calls BootPolicy::getSEPEndpoint, which, while it has no endpoint, builds a name match for `sep-endpoint,pnon` and waits for it with '
    'waitForMatchingService and a timeout of -1 (that -1 means forever is the XNU default, INFERRED). Only AppleSEPManager, from an '
    'endpoint advertisement of a SEP, publishes that service, and this guest has `sepfw-load-at-boot` 0 (`Skipping SEP firmware load`, OBSERVED), no SEP preload and a SEP ASC model that rung 10\'s PARAMS carry '
    'switched off. So bs-early-tasks never returns, rc.cdrom never returns and launchd starts no further task (INFERRED; no timeout string for boot tasks was found in launchd). The seven `disk1: device is write locked.` '
    'lines name the ISC\'s container and are a separate matter (INFERRED: a write that the RAM disk\'s backing store refuses; the same lines are expected again: section 5d).',
    'WHAT IT SETTLES (OBSERVED once, one unit, one boot): the ISC took (mount-phase-1 passed, the three volumes mounted) and the boot tasks ran to rc.cdrom; the carry took about 109 s from the Shell\'s AUTORUN line to the MON '
    'CALL line; a box of 300 s was spanned to the watchdog (TICKS 300.65 s, on the page), and the film (190 s into the call) shows the same state and no restart of the Surface to its end. UNKNOWN: the kernel\'s first lines, '
    'the last 111 s of the box, the writer of the `disk1` lines, and whether anything of the SEP model has ever run on the unit (no counter of the page says: MMIORD and MMIOWR count the UART window only; INFERRED that it has not).',))
BLOCKS = {**r10.BLOCKS, 'Rung 10': RUNG10}
STICK_NOTE = ('The stick after boots 21, 23, 24, 25, 26, 27 and 28 was unchanged but for the Shell\'s marker (and, after boots 21, 23 and 24, the Mac\'s own .fseventsd entry), and REPORT.DAT kept its all-zero staged '
              'digest: a run does not write the report back, so the page on the panel is its only record (OBSERVED once each; boots 26\'s, 27\'s and 28\'s by a read on the host of the stick as returned). The stick after boot 32 '
              'was read back on the host too: all 18 staged files intact, the only new file the Shell\'s marker (OBSERVED once).')


# ---- section 0 ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------
DECIDES = ('APPROVING THIS TEXT ALSO DECIDES FOUR THINGS. (1) D5\'\'\': A TIME BOX OF 300 s, as the records of rungs 9 and 10 asked. Boot 32 spanned a box of 300 s once (TICKS 300.65 s at the watchdog stop) with the stock kernel '
           'running in launchd\'s boot tasks, after a carry of about 110 s, and the film (190 s into the call) showed no restart of the Surface to its end (OBSERVED once). This record asks 300 s again: AC power REQUIRED, one CPU loaded for up to '
           '300 s after a carry of about two minutes, no temperature readout, and the exposure sums of section 0b and section 4. The SEP model, if it works, adds work at EL2 for a few dozen exits and not a sustained load (INFERRED). '
           '(2) A GUEST WITH THE VIRTUAL SEP SERVICE. The guest is rung 10\'s (its device tree of 352 nodes, its clock, let_panic, six CPUs, none started, 6,144 MiB of RAM, its command line, its trust cache, its root and its ISC) '
           'with ONE change, in GUEST.DAT and as data: the SEP ASC model that rung 10\'s PARAMS carry, switched off, is switched on as the A16 chain\'s virtual SEP `pnon` service (the words 1 to 4 of its configuration, 1, 346, 343 and 7), '
           'and the SEP firmware of the extracted J700 set, 6,144,000 bytes, unchanged, is a preload in the guest\'s RAM at 0X88ED00000 (the address where rung 10\'s RAM disk began; the RAM disk moves up by the same size), named in '
           'the device tree by two properties and in PARAMS by two words. GUEST.DAT is 6,144,128 bytes longer (348 chunks for 347). (3) THE ROOT-CARRY PAIR AND THE BIG-FILE RUNNER, which ran in boots 28 and 32 and carried the 1.93 GB '
           'file (OBSERVED once each; section 5d): SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN 562b9b6e... (the monitor inside, 053a239f..., ran in boots 25 to 28 and 32) and Q1N1-PAYLOAD.EFI af76e0bf..., named again and '
           'unchanged. THE MONITOR DOES NOT CHANGE, BUT THE PART OF IT THAT THIS GUEST TURNS ON HAS NEVER RUN ON THE SURFACE: the SEP model, its ROM and bootstrap code, the SEP DART admission of its buffers and the virtual interrupt '
           'lines 346 and 343 are compiled into the monitor and answered nothing in every earlier boot (INFERRED from the symbols of its ELF and the counters of boot 32), and a host replay of them against the kernel\'s own code is not a run '
           'of them under this monitor (section 5d, THE NEW EXPOSURE). (4) WHAT THE GUEST CAN REACH is rung 10\'s plus the SEP model: a guest RAM of 6,144 MiB at 0X880000000 with the preload and the RAM disk inside it, the panel '
           'range, and the SEP ASC mailbox window at 0X282600000 (0X9000 bytes), which the monitor serves and does not map; no new register, no new system-register class and no new store class (INFERRED from the placement '
           'arithmetic and compat/cpu-start-ack.h, a file and not a run); an access in another SEP register page is a monitor stop, as before. Nothing of this record writes to the stick but the Shell\'s marker file '
           '(section 0b): the runner reads it, and there is no host link; this approval is for that reach for up to the carry and the box.')
RUNG = patched(r10.RUNG, ('each of rungs 1 to 9,', 'each of rungs 1 to 10,'),
               ('and with the RAM-disk root (rung 9, boot 28: section 0a), whose records have their own approvals (those of rungs 1 to 7 and 9 spent, rung 8\'s its own: this text does not know it): this record is rung 10, the ISC, and no approval covers another\'s boot',
                'with the RAM-disk root (rung 9, boot 28: section 0a) and with the ISC (rung 10, boot 32: section 0a), whose records have their own approvals (those of rungs 1 to 7, 9 and 10 spent, rung 8\'s its own: this text does not know it): '
                'this record is rung 11, the virtual SEP service, and no approval covers another\'s boot'))
BOX_DECISION = ('this record asks 300 s again, as the records of rungs 9 and 10 did, and approving this text decides it again for this boot, with the exposure that section 4 gives, which D8 accepted for a box of 5 s only')
IDLE = ('the extra seconds are there for what comes after bs-early-tasks, which no run has reached: the boot tasks that follow rc.cdrom (init-with-data-volume, fips and the early tasks of section 5d) and the daemons; '
        'a guest that waits is idle, and the box ends it')
RESTART = ('Inside a box of 300 s with the stock kernel running, whether the Surface restarts was UNKNOWN until boot 32, which spanned it to the watchdog with launchd\'s boot tasks done and the guest idle, and no restart to '
           'the end of its film (190 s into the call; the page shows the box reached: OBSERVED once); a guest that gets past bs-early-tasks runs more processes than boot 32\'s, and whether the Surface restarts with them is UNKNOWN (section 4).')
RESTART_CONTROL = ('That control ran no guest; the stock kernel ran inside a box of 120 s once, in boot 27, and for 300 s in boot 32 (an idle guest after launchd\'s boot tasks), without a restart to the end of their films '
                   '(OBSERVED once each). A guest that runs the processes after early boot is UNTESTED, and the argument above does not reach it.')
RAN = ('ran in its acknowledging build five times, for 60 s (boot 25), for 61.6 s (boot 26), for 120.2 s (boot 27: section 0a), for 40.08 s (boot 28, as the root-carry pair) and for 300.65 s (boot 32), and in its plain build in '
       'boots 20, 21, 23 and 24. The wrapper and the reporter that this record names are the root-carry pair, which ran in boots 28 and 32 (OBSERVED once each).')
CONSOLE = patched(r10.CONSOLE, ('and its command line is serial=2 with cpu_boot_timeout_secs=360 and acm_fastsim=1, its device tree is the profile quiet\'s plus the /chosen properties of the RAM disk (a GPT medium of the root and the ISC), its PARAMS bind the PMU\'s clock,',
                                'and its command line is serial=2 with cpu_boot_timeout_secs=360 and acm_fastsim=1, its device tree is the profile quiet\'s plus the /chosen properties of the RAM disk (a GPT medium of the root and the ISC) and of the SEP preload, its PARAMS bind the PMU\'s clock and the SEP model,'),
                (', and boot 28, with one: the kernel\'s log, launchd\'s text and panic text were on it, OBSERVED once each)', ', boot 28, with one, and boot 32, with an ISC: the kernel\'s log, launchd\'s text and panic text were on it, OBSERVED once each)'),
                ('what the acknowledge, let_panic and the withdrawn nodes do with the ISC in the RAM disk is INFERRED and has not been seen (boot 28 saw them with the clock bound and the root, for 40.08 s, to launchd\'s panic).',
                 'what the acknowledge, let_panic and the withdrawn nodes do with the SEP model switched on is INFERRED and has not been seen (boot 32 saw them with the clock bound, the root and the ISC, for 300.65 s, to a still log).'))


def _d(real):
    return real['panel_facts']['rung11']['diff']


def why_lines(real):
    """Section 0's paragraph for this record: why rung 11, the change, the prediction in a line and where the rest is."""
    d, r = _d(real), real['panel_facts']['rung11']
    m = d['medium']
    return m1t.wrap(f'WHY RUNG 11. Boot 32 (rung 10, record {BOOT32_RECORD}) mounted the ISC, ran launchd\'s boot tasks to rc.cdrom and then showed nothing new for the rest of its box (section 0a, OBSERVED once). The host reading '
                    'says that bs-early-tasks waits without a timeout for a SEP endpoint, `sep-endpoint,pnon`, that this guest has no way to publish (INFERRED: section 5d, THE AIM). THIS RECORD GIVES THE GUEST THE A16 CHAIN\'S VIRTUAL '
                    f'SEP SERVICE AND CHANGES NOTHING ELSE: GUEST.DAT is {r["guest_bytes"]:,} bytes (rung 10\'s: {d["guest_bytes"][0]:,}) in {d["count"]} chunks (rung 10\'s: {r11b.RUNG10_CHUNK_COUNT}): the {d["before"]} chunks '
                    f'before the RAM disk are rung 10\'s, {d["before"] - d["put_back"]} of them byte for byte and {d["put_back"]} (HANDOFF chunk 0, PARAMS and the device tree) with the {len(d["params"])} PARAMS words, the three HANDOFF '
                    f'words and the three device-tree properties that the preload and the SEP model add; ONE chunk is new, the SEP firmware, {d["preload"]["bytes"]:,} bytes at 0X{d["preload"]["dest"]:X}; and the {m["chunks"]} chunks '
                    f'of the RAM disk are rung 10\'s displaced by {r11b.SEP_BYTES:,} bytes. THE MONITOR, THE REPORTER, THE RUNNER, THE CLOCK, THE ISC, THE COMMAND LINE, THE PAIR AND THE BOX ARE RUNG 10\'S. THE AIM, THE ORDER OF THE '
                    'CLASSES, THE PREDICTION, ITS FALSIFIERS AND WHAT TO WAIT FOR AND FILM are in section 5d, in the operator\'s words (INFERRED; nothing of this has run).')


OLD_BLOCKS_NOTE = ('Rungs 4 to 7 (boots 24 to 27; records 67d814f6...42fa, 64d87443...97f6, d9d79c87...5cda and e42f451d...3b01) ran the panel as the console with let_panic, the acknowledged CPU-start stores, a wait of 90 or 120 s '
                   'and, in the last, the quiet profile: their keyed blocks are in those records and are not repeated here (the record\'s size cap); '
                   'what this text cites from those boots it cites with the boot (OBSERVED once each). Rung 9 (record dd2f39f4...b6b, boot 28; the operator\'s two films): the carry of the 1.93 GB file worked; the stock kernel mounted the 1.86 GB RAM-disk root with acm_fastsim=1 and no ISC and ran /sbin/launchd, the first EL0 code on the unit under the monitor (the clock took); launchd\'s first boot task, mount-phase-1, failed for want of an ISC volume (`failed to find volume with role = 10`, ten rounds of `wait_for_node` and `Boot task '
                   'failed: mount-phase-1`), a userspace panic followed, and the page read `MON STOP S2_FAULT` at the kernel\'s chip-reset path after 40.08 s (OBSERVED once each; the roles are INFERRED to be Preboot, 0x10, and Update, '
                   '0xC0). UNKNOWN: what the kernel printed from the MON CALL line to launchd (on neither film).')


def stand_extra(real):
    """The paragraphs that section 0a gets after boot 20's: rung 10's without the keyed blocks of rungs 4 to 7 and 9 (one paragraph says what they showed: the record is held to a size and their blocks are in their own
    records), boot 32's keyed block, a line on rung 8 and the stick's."""
    lines = r10.stand_extra(real)
    first = next(i for i, line in enumerate(lines) if line.startswith('   Rung 4 (record'))
    at = next(i for i, line in enumerate(lines) if line.startswith('   Rung 8 (record'))
    stick = next(i for i, line in enumerate(lines) if line.startswith('   The stick after boots'))
    return (*lines[:first], *m1t.wrap(OLD_BLOCKS_NOTE), *keyed_lines(RUNG10, 'Rung 10'), *lines[at:stick], *m1t.wrap(STICK_NOTE))


def hazard(real, box_s, wait_s):
    """The panel's bullet of 0b: rung 10's, with boot 32's course and what is UNKNOWN beyond bs-early-tasks."""
    text = patched(r10.hazard(real, box_s, wait_s),
                   ('(OBSERVED once: boots 21, 24, 25, 26, 27 and 28): from the MON CALL line', '(OBSERVED once: boots 21, 24, 25, 26, 27, 28 and 32): from the MON CALL line'),
                   ('and in boot 28, with the clock bound and a root, to the root, launchd and launchd\'s first '
                    'boot task (OBSERVED once); what it does after that task, with an ISC in the RAM disk, is UNKNOWN (it may pass it and run the tasks that follow, fail the mount of the xART volume, stop at a task that needs a service '
                    'this guest lacks, panic, wait, or run a daemon that reaches a device that has no model and stop there; section 5d).',
                    'in boot 28, with the clock bound and a root, to the root, launchd and launchd\'s first '
                    'boot task, and in boot 32, with the ISC, through launchd\'s boot tasks to rc.cdrom and a still log to the end of its film, 190 s into the box (OBSERVED once each); what it does with the SEP model switched on is UNKNOWN: the model\'s '
                    'code has never run on the unit (it may publish the endpoint and run the tasks that follow, stop in a driver that waits for another SEP service, panic in AppleSEPManager or AppleSEPKeyStore, make the monitor stop at a '
                    'SEP register page that has no model, at the SEP DART or at the virtual interrupt, or wait as before; section 5d).'),
                   ('a run of 300 s is UNTESTED (boot 28\'s guest ended at 40.08 s).', 'a run of 300 s was seen once, in boot 32 (OBSERVED once).'))
    return patched(text, ('the longest run of the guest so far was boot 27\'s 120.185 s, whose film showed no restart of the Surface to its end, 152 s (OBSERVED once): a run of 300 s was seen once, in boot 32 (OBSERVED once).',
                          'the longest run of the guest so far was boot 32\'s 300.65 s, whose film (ending 190 s into the call) showed no restart of the Surface to its end and whose page shows the box reached (OBSERVED once); boot 27\'s was 120.185 s (OBSERVED once).'),
                   ('is a decision that no run has tested, D5\'\'\', which', 'is a decision, D5\'\'\', that boot 32 tested once and which'))


def d8_decision(real, box_s, wait_s):
    """0b and section 4, beside the exposure: D8 accepted it for 5 s, the approvals of rungs 9 and 10 took 300 s, boot 32 measured the wrapper's carry."""
    return (f'D8 accepted the exposure of one CPU for a box of {5} s only: for this box of {box_s} s, which the approvals of rungs 9 and 10 took for boots 28 and 32 and which boot 32 spanned to the watchdog (OBSERVED once), approving '
            'this text decides it again (section 0), and the carry before the call loads the CPU too (boot 32: the runner\'s read and hash took about 54 s, from the first READ line at 8 s to the last HASH line at 62 s of the film, and '
            'the wrapper\'s digests and copy 26.3 s from its entry by its own TICKS line, OBSERVED once; section 5d, THE CARRY). The wrapper\'s step in the table above is scaled from the dry run (38.9 s); boot 32 measured it at '
            f'26.3 s for digests and copy together for the {r11b.RUNG10_CHUNK_COUNT} chunks that place 3.11 GB, and this guest places {r11b.SEP_BYTES / 1e6:.1f} MB more (0.2 %), so its digests and copy are INFERRED to take about 26.4 s '
            'and the verify\'s share is UNKNOWN: the high sum above is an estimate and not a bound for this record.')


def decided(real, box_s, wait_s):
    """Section 0, after the decisions of 2026-11-17: the answer of 2026-11-19 (the box of 120 s) and what the approvals of rungs 9 and 10 and this record add."""
    first, *rest = m1t.wrap(f'the time box of rungs 6 to 8 was 120 s, with AC power REQUIRED, one CPU loaded for up to 120 s and no temperature readout (D8\'). The approvals of rungs 9 and 10 took {box_s} s for boots 28 and 32 (D5\'\'\'), '
                            f'and boot 32 spanned it to the watchdog; this record asks {box_s} s again, which approving this text decides for this boot. Sections 0b and 4 give the exposure.', first=8, rest=8)
    return (*m1t.wrap('Decided by the operator on 2026-11-19 (the answer "let\'s go with 120 seconds", quoted from the app, to the question whether the box of rung 6\'s record should be 120 s or 60 s):'),
            '   ' + 'D5\'\''.ljust(5) + first[8:], *rest)


def guest_gets():
    return ('Apple\'s BaseSystem root and an ISC as a RAM disk, the SEP firmware as a preload and the virtual SEP service, inside its own RAM, no other storage, no USB and the unit\'s framebuffer (the panel range of section 3c, '
            'which it can read and write): its build has the root, the ISC and the SEP model and no storage or USB model, and stage 2 maps it its RAM (6,144 MiB, the preload and the RAM disk part of it) and the panel range only '
            '(INFERRED from the sources; a map of 6,144 MiB ran in boots 28 and 32, OBSERVED once each; a map of 384 MiB ran in boots 20 to 27)')


CARRY = ('THE CARRY. Before the guest runs, the runner reads GUEST.DAT, 1.9 GB, from the stick into memory and hashes it, and the wrapper digests it, copies it into the guest\'s placement and verifies the copy. Boot 32 '
         'ran this carry once for rung 10\'s file (OBSERVED once: section 5d, THE CARRY); this record\'s file is 6,144,128 bytes longer (0.3 %), so its carry takes what boot 32\'s took within a second or two (INFERRED). A restart of '
         'the Surface during the carry is a result of the carry and not of the guest (the guest has not run); a dark panel by itself is not a result (section 5d).')


def carry_rows():
    """The row of section 4's table for the runner: before the wrapper's first line, so in neither sum (boot 32's film)."""
    return [f'      {"runner: read and hash of GUEST.DAT":<41}about 54 s  OBSERVED once (boot 32), before the wrapper: in neither sum']


def pre_call(panel):
    """The bullets of section 5 on the waits before the call: tools/sp11_stick_bundle_panel_rung11d.py pre_call_lines."""
    import sp11_stick_bundle_panel_rung11d as d
    return d.pre_call_lines(panel)


def guide_words(base):
    """The guide's PANEL entry of this record: rung 10's (`base`, which already holds rung 10's wrappers of step5 and film), with the words that this module says again."""
    import sp11_stick_bundle_panel_rung11d as d

    def step5(real, box_s, wait_s):
        text = base['step5'](d.r10_real(real), box_s, wait_s)
        old = d.r10d.step5_text(d.r10_real(real)['panel_facts'])
        assert text.startswith(old), 'rung 10\'s step 5 does not begin with its carry sentence'
        return d.step5_text(real['panel_facts']) + text[len(old):]

    def checks(real, box_s, wait_s):
        return (f'up to about {d.WRAPPER_S} s of the wrapper\'s checks, copy and verify (boot 32 measured 26.3 s for digests and copy by the wrapper\'s own TICKS line, and PAYLOAD CALL 0 to the MON CALL line in at most about 40 s: section '
                f'5d, THE CARRY; the runner\'s read and hash of the file, about {d.READ_S + d.HASH_S} s of progress lines, OBSERVED once, come before PAYLOAD CALL 0)')

    def film(real, box_s, wait_s):
        text = base['film'](d.r10_real(real), box_s, wait_s)
        before = (f'The film runs about {d.r10d.film_min(d.r10_real(real)["panel_facts"]["rung10"]["diff"], box_s)} minutes for this box (the Shell\'s countdown and the runner\'s first lines, the carry of up to about three minutes, the call of {box_s} s, '
                  f'the stop and {r5.FILM_AFTER_S} s after the report page: an estimate, not a measurement)')
        after = (f'The film runs about {d.film_min(box_s)} minutes for this box (the Shell\'s countdown and the runner\'s first lines, the carry of about two minutes as boot 32\'s was, the call of {box_s} s, the stop and '
                 f'{r5.FILM_AFTER_S} s after the report page: an estimate, not a measurement)')
        return (' ' if text.startswith(' ') else '') + patched(text, (before, after))

    def film_until(real, box_s, wait_s):
        return patched(base['film_until'](real, box_s, wait_s), ('through the carry (up to about three minutes:', 'through the carry (about two minutes, as in boot 32:'))
    return {**base, 'decides': DECIDES, 'hazard': hazard, 'rung': RUNG, 'why': why_lines, 'stand': stand_extra, 'stand_head': STAND_HEAD, 'console': CONSOLE, 'ran': RAN, 'step4': d.step4_text,
            'idle': IDLE, 'restart': RESTART, 'restart_c': RESTART_CONTROL, 'box_decision': BOX_DECISION, 'd8_decision': d8_decision, 'decided': decided, 'step5': step5, 'film': film, 'film_until': film_until,
            'checks': checks, 'guest_gets': guest_gets(), 'carry': CARRY, 'page': d.page_legend, 'no_result': no_result, 'step7_head': step7_head,
            'ram_note': '(INFERRED; boots 20 to 27 ran a map of RAM, with the panel range from boot 21, for up to 120.2 s, and boots 28 and 32 a map of 6,144 MiB for 40.08 s and 300.65 s, OBSERVED once each)'}


WAIT_OLD = r10.WAIT_OLD


def wait_swap():
    return r10.wait_swap()


def no_result(real, box_s, wait_s):
    """5a, NOT A RESULT: rung 10's (a dark panel is a result of nothing until it has shown no text for the wait of section 5 that applies)."""
    return r10.no_result(real, box_s, wait_s)


def step7_head(real, box_s, wait_s):
    return r10.step7_head(real, box_s, wait_s)


def kind_lines(panel):
    """The lines that section 3 adds after the kind's own line: rung 10's, with the SEP service in the guest's description."""
    return m1t.wrap(patched(r10.kind_lines(panel), ('a RAM disk of 2.94 GB in its RAM that holds the root and an ISC (quiet-rtc-acm),',
                                                    'a RAM disk of 2.94 GB in its RAM that holds the root and an ISC and the virtual SEP service with its 6.1 MB firmware preload (quiet-rtc-acm-sep),')))


def in_short(panel):
    """The summary of section 3c."""
    d = panel['rung11']['diff']
    return ('In short. This record is rung 11, the first run with a virtual SEP service, after rung 10 (boot 32: section 0a): everything is rung 10\'s but the SEP model, which is switched on (PARAMS words 1047 to 1050 and 1122, 1123), '
            f'the SEP firmware, which is a preload of {d["preload"]["bytes"]:,} bytes at 0X{d["preload"]["dest"]:X} (one new chunk, the {d["before"] - d["put_back"]} chunks before it that are not HANDOFF, PARAMS or the tree are rung 10\'s), the RAM disk, '
            f'which moves up by the same size ({d["medium"]["chunks"]} chunks), the three words of HANDOFF and of PARAMS that name the end of the RAM disk and the three properties of the device tree. Before the guest runs, the carry takes '
            'about two minutes, as in boot 32: the runner\'s progress lines for 1.9 GB, a page that stands still for the sweep and the bounce, and the wrapper\'s digests, copy and verify. What it expects, what falsifies that and what '
            'counts as a result are in section 5d, in the operator\'s words; this section is the evidence for them.')


def intro(panel):
    """The introduction of section 3c: rung 10 is the run before; this record gives its guest the virtual SEP service."""
    box_s = panel['run']['box_s']
    return (f'Rung 10 is the run before this one: the panel as the console with the CPU-start stores acknowledged, let_panic, cpu_boot_timeout_secs=360, the guest profile quiet-rtc-acm, the root and the ISC as the RAM disk, the '
            f'root-carry pair and a box of 300 s, record {BOOT32_RECORD}, boot 32 (section 0a: OBSERVED once); its approval is spent and this text neither gives nor assumes another. This record is rung 11: its guest is rung 10\'s '
            f'with the virtual SEP service and the preload and the /chosen properties and free-memory words that follow; its pair and its runner are rung 10\'s, and its box is {box_s} s (section 0). It is not decided: approving the '
            'SHA-256 of this record is that decision, and it covers ONE boot of this stick (section 5c, THIS APPROVAL COVERS ONE BOOT). SNAPMON.BIN and SNAPREP.BIN are rung 10\'s (SNAPMON-M1-ACK.BIN 6af26a84... and SNAPREP-M1-ACK.BIN '
            '562b9b6e..., which ran in boots 28 and 32); GUEST.DAT, PIN.DAT (the label and the digests) and PAYLOAD.MAN, which lists them, are this record\'s own; REPORT.DAT is the staged all-zero buffer as before.')


def other_differences(panel):
    """The sentence of section 3c on what else differs: made from the builder's own chunk comparison with rung 10's guest (tools/sp11_stick_bundle_rung11.py compare)."""
    d = panel['rung11']['diff']
    m, pre = d['medium'], d['preload']
    words = ', '.join(f'{w} ({old:#x} to {new:#x})' for w, old, new in d['params'])
    return (f'From rung 10\'s guest (GUEST.DAT {r11b.RUNG10_GUEST[:16].upper()}..., {d["guest_bytes"][0]:,} bytes, {r11b.RUNG10_CHUNK_COUNT} chunks, the one that rung 10\'s record builds and that boot 32 ran) this one has '
            f'{d["count"]} chunks, which the builder compares by SHA-256 with the table of rung 10\'s own bundle that it pins, and it refuses any other difference (PANEL_MISMATCH): the {d["before"]} chunks before the RAM disk are rung 10\'s, '
            f'{d["before"] - d["put_back"]} byte for byte and {d["put_back"]} once the data of the preload is put back, each value being checked to be the expected one before it is: HANDOFF chunk 0 differs in the free-memory start, '
            f'0X{d["avail"][0]:X} in rung 10\'s and 0X{d["avail"][1]:X} here, held twice (offsets 0X18 and 0X1020), and in boot_args\' device-tree length (0X1068: {d["dt_bytes"][0]:,} bytes in rung 10\'s, {d["dt_bytes"][0] + r11b.DT_ADDED_BYTES:,} here, '
            f'and the DEVICE_TREE chunk, padded to 16 bytes, is {d["dt_bytes"][1]:,}); PARAMS '
            f'({9232:,} bytes in both) differs in SEVEN words, and no other: PARAMS word {words}, where word 46 is the free-memory start, words 1047 to 1050 are the configuration words 1 to 4 of the SEP ASC model (the last of the 120 device '
            f'models: rung 10\'s model answers nothing, this one has the transport, the interrupts 346 and 343 and the flags 7) and words 1122 and 1123 are the preload\'s base and size for the monitor\'s DMA check; DEVICE_TREE '
            f'({d["nodes"][1]} of {d["nodes"][0]} nodes, the same nodes) differs in THREE properties and in no other, which the builder proves by parsing the tree and putting them back: `sepfw-loaded` (empty) is added to '
            f'/device-tree/arm-io/sep/iop-sep-nub, `SEPFW` (the preload\'s base and size) to /device-tree/chosen/memory-map, and boot-ramdmg-extents starts at 0X{m["dest"]:X} where it started at 0X{pre["dest"]:X}; with those '
            f'put back it is rung 10\'s tree to the SHA-256. ONE chunk is new: the preload, kind OTHER, {pre["bytes"]:,} bytes at 0X{pre["dest"]:X}, the SEP firmware whole (SHA-256 {pre["sha256"][:8]}..., the digest that the profile pins), '
            f'and it ends where the RAM disk now begins. The RAM disk is the GPT medium of probes/bootmedia.py, unchanged: {m["chunks"]} kind-OTHER chunks ({m["zero"]} of them ZERO, {m["data_bytes"]:,} bytes of data and {m["zero_bytes"]:,} '
            f'of zeros) that cover 0X{m["dest"]:X} to 0X{m["end"]:X} without a gap, rung 10\'s {r11b.RUNG10_DISK_ROWS} rows displaced by exactly {r11b.SEP_BYTES:,} bytes (by SHA-256, row for row); the builder reads the medium back through '
            f'these chunks, holds it to the GPT (probes/bootmedia.py inspect), the root partition to the SHA-256 that the profile pins ({r11b.ROOT_SHA256[:8]}...) and the ISC partition to the image of rung 10\'s record '
            f'({d["isc"]["sha256"][:8]}...). The table has {d["table_room"]} entries of its 1,024 to spare. GUEST.DAT is {d["guest_bytes"][1]:,} bytes, {d["guest_bytes"][1] - d["guest_bytes"][0]:,} more than rung 10\'s, and has its own '
            'SHA-256 (docs/SP11-STICK-REAL.md section 2).')


def root_paragraphs(panel):
    """The paragraphs of section 3c on the SEP service: what it is and where it comes from, what the builder checked, what it cannot show, and how to tell this guest apart."""
    d, r = panel['rung11']['diff'], panel['rung11']
    what = (f'THE VIRTUAL SEP SERVICE (EXPERIMENTAL; the guest profile {PROFILE}, mark P-, composed with rung 10\'s form). Rung 10\'s guest had a SEP ASC mailbox model at 0X282600000 (0X9000 bytes, device model kind 45) whose '
            'configuration words were 8, 0, 0, 0, 0: it exists and answers nothing and raises no interrupt; the SEP node, its children and the SEP DART with its mappers are among the published nodes (the quiet profile retains them). '
            'This guest has the same model with its transport on and the flags 7 (rom status 1, service bootstrap 2, `pnon` 4; no xART service, no refusal service and no SKS, the flags 8, 16 and 32), with the interrupts 346 '
            '(the reply queue) and 343 (the request queue) of the node\'s 344, 343, 346 and 345: the `sep_asc` of the A16 chain\'s own profile j700ap-26A428-sep-preload (probes/guestprofile.py), which the menu takes as it is. The code '
            'that serves it is in the monitor, compiled in without a gate (the symbols sep_asc_*, sep_rom_bootstrap, sep_service_admit and sep_pnon_* are in the ELF of the profile build that was rebuilt byte for byte to this pair: '
            'a file read on the host, INFERRED): the virtual ROM\'s status replies, the shared-buffer bootstrap through the SEP DART, the admission of the endpoint buffers, and the `pnon` reply (compat/sep-pnon.c): to the BootPolicy '
            'command 0x3e a 36-byte answer that gives the OS type 2, "ordinary recoveryOS", and to any other command a 32-byte "not supported" (0xff). THE PRELOAD (above) is required by the monitor, which refuses a SEP service '
            'flag without it (-25 in probes/xnuboot/prepare.c, read on the host); the kernel reads its bytes through the SEPFW descriptor. THE INTERRUPT: the model\'s lines go to the virtual AIC (events 343 and 346 of 1,280) and reach '
            'the guest as a virtual IRQ (HCR_EL2.VI); the SP11\'s physical GIC serves only the EL2 timer (INFERRED from the sources, read on the host); whether a model line was ever asserted on the unit is UNKNOWN. The builder reads '
            'the tree back property by property (GUEST_PROFILE_READBACK: the preload\'s two properties exactly where the loader put the payload, and only then), compares the whole guest with rung 10\'s (Other differences, above) '
            'and holds the command line to the form (PANEL_MISMATCH). Whether the monitor\'s prepare accepts these PARAMS is not run here (UNKNOWN).')
    cannot = ('WHAT THE SEP SERVICE CANNOT SHOW (UNKNOWN unless a film says): that the ROM model\'s handshake, the SEP DART admission of its buffers and the virtual interrupts 346 and 343 work under this monitor in real time (the replays of the '
              'host run the kernel\'s own code against the model and prove nothing about this monitor, the unit\'s timing or the guest\'s AIC driver); that AppleSEPManager, once it has a SEP that is up, does not panic, power it, '
              'wait for a service that is not served here (xART, SKS, entropy) or reach a SEP register page that has no model (a monitor stop); that the RAM disk at 0X88F2DC000, 16 KiB aligned and no longer 1 MiB aligned, '
              'is found by the kernel as before (INFERRED: the A16 route placed its preload before its RAM disk too, from the loader\'s order); that acm_fastsim=1 keeps the credential manager on its software path with a live SEP manager; '
              'that the model\'s reply is what libbootpolicy accepts (the host replay of the library\'s own query, tools/replay-bootpolicy-os-type.py, was not run: its capture is absent, and the model\'s C tests that need the A16 capture were not run either).')
    tell = (f'TELLS IT APART (INFERRED until it runs): PIN label {r["label"]}; INDEX=2 on the PAYLOAD LOADED line shows BYTES={r["guest_bytes"]} SHA={r["guest_sha16"]} (rung 10\'s: {r11b.RUNG10_GUEST_BYTES} bytes, '
            f'SHA={r11b.RUNG10_GUEST[:16].upper()}); the SNAPMON STAGE=PIN_OK line shows CHUNKS={d["count"]} (rung 10\'s: {r11b.RUNG10_CHUNK_COUNT}) and the page\'s CHUNKS TOTAL={d["count"]}; INDEX=3\'s SHA is PIN.DAT\'s, which holds this '
            'record\'s own SHA-256: no record names it.')
    return (what, cannot, tell)


def profile_paragraphs(panel):
    """The paragraphs of section 3c on the guest profile: rung 10's (the quiet profile's withdrawn nodes, the clock, what is not claimed, the hazard and the result), with this profile's own first paragraph."""
    d = panel['rung11']['diff']
    base = r10.profile_paragraphs(dict(panel, rung10=dict(diff=dict(nodes=d['nodes'], count=d['count'], outside=d['before']))))
    changes = (f'{r9.pp.LEAD}: {r9.pp.PREFIX}quiet-rtc-acm-sep, mark P-, composed with rung 11\'s form: the profile quiet-rtc-acm (the quiet profile\'s device tree, {d["nodes"][1]} of {d["nodes"][0]} nodes, the PMU\'s clock bound at '
               'nub-spmi0 and the credential manager\'s software mode, which adds acm_fastsim=1 to the command line) with the A16 chain\'s virtual SEP service (probes/guestprofile_m1.py bind_sep: the chain\'s own sep_asc and '
               'SEP preload, nothing else). The tree has the same nodes as rung 10\'s and three more properties; the models are the same 120 with the SEP model\'s configuration changed. Against rung 10\'s own guest it has '
               f'{d["count"]} chunks, {d["before"] - d["put_back"] + d["medium"]["chunks"]} of them rung 10\'s byte for byte or displaced (Other differences, above), which the builder compares by SHA-256.')
    claimed = patched(base[3], ('that the ISC changes what launchd waits for or stops at (INFERRED: section 5d)', 'that the virtual SEP service changes what launchd waits for or stops at (INFERRED: section 5d)'),
                      ('they ran to launchd\'s panic in boot 28, OBSERVED once', 'they ran to launchd\'s panic in boot 28 and to a still log in boot 32, OBSERVED once each'))
    return (changes, *base[1:3], claimed, *base[4:])


def extra_paragraphs(panel):
    """The paragraphs of section 3c that only these records have, after the command line's: rung 6's (the PARAMS word, the acknowledge, what still stops the run, the panic path and the page), with this record's
    reach of the acknowledge, the profile's paragraphs and the SEP service's at the end."""
    parts = r9.r6.extra_paragraphs(panel)
    assert len(parts) == 6 and parts[2].startswith('What the acknowledge lets the guest reach.'), 'the paragraphs of rung 6 have changed under rung 11'
    params = patched(parts[0], ('for the records of rungs 4, 5 and 6 only', 'for the records of rungs 4 to 11 only'),
                     ('used here for the first time on the Surface Pro 11,', 'used on the Surface Pro 11 in boots 24 to 28 and 32 (OBSERVED once each),'))
    stops = patched(parts[3], ('MON STOP WATCHDOG (OBSERVED once: boot 20)', f'MON STOP WATCHDOG ({r9.r8.WD_BOXES.replace("25 and 27", "25, 27 and 32")})'))
    ack_reach = patched(r9.ACK_REACH, ('boot 26 61.6 s and boot 27 120.2 s (OBSERVED once each), and this record runs up to 300 s.', 'boot 26 61.6 s, boot 27 120.2 s and boot 32 300.65 s (OBSERVED once each), and this record runs up to 300 s.'),
                        ('the monitor\'s map of RAM at that size has never run (UNKNOWN).', 'a map of RAM at that size ran in boots 28 and 32 (OBSERVED once each).'))
    return (params, parts[1], ack_reach, stops, *parts[4:], *profile_paragraphs(panel), *root_paragraphs(panel))


def record_problems(text, panel):
    """What is wrong with `text`, the finished record of rung 11: the names of each sentence of pp.FALSE_FOR_A_PROFILE that it carries ('FALSE: ...') and 'MISSING' if a paragraph of profile_paragraphs is not in it."""
    flat = ' '.join(text.split())
    problems = [f'FALSE: {name}' for name, pattern in r9.pp.FALSE_FOR_A_PROFILE if r9.re.search(pattern, flat)]
    return problems + ['MISSING' for paragraph in profile_paragraphs(panel) if ' '.join(paragraph.split()) not in flat][:1]


def expect_text(run):
    """The paragraph of section 3c that stands where rung 3's and 4's what-the-run-may-end-as is: the prediction, the order of the classes and the falsifiers are section 5d's, in the operator's words."""
    return patched(r10.expect_text(run), ('NOT PASSED for rung 10 (section 5d)', 'NOT PASSED for rung 11 (section 5d)'),
                   ('from the host analysis of boots 24 to 28, of the BaseSystem image and of the ISC: none of it has been seen with an ISC',
                    'from the host analysis of boots 24 to 28 and 32, of the BaseSystem image, of the ISC, of bs-early-tasks and of the SEP model: none of it has been seen with a SEP service'))


def label(panel, label_text):
    """The label paragraph of section 3c: rung 10's, with this record's label."""
    return patched(r10.label(panel, label_text), (f'(rung 9\'s label, {r11b.r10b.RUNG9_LABEL}, had the same mark)',
                                                  f'(rung 10\'s label, {r11b.RUNG10_LABEL}, had the mark M-, which this record\'s guest profile, quiet-rtc-acm-sep, replaces by P-)'))


def section_5d(panel, wait_s):
    """Section 5d of the record, the operator's words: tools/sp11_stick_bundle_panel_rung11d.py."""
    import sp11_stick_bundle_panel_rung11d as d
    return d.section_5d(panel, wait_s)


def __getattr__(name):
    """A hook or a constant that this module does not say again is rung 10's (and then rung 9's: screen_text, stop_seen, word_text and the rest)."""
    if name.startswith('__'):
        raise AttributeError(name)
    return getattr(r10, name)
