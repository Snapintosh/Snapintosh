# SP11 hello kext: can a code-bearing AuxKC kext start under the BaseSystem RAM-disk boot? (rung 18)

**Status: EXPERIMENTAL. A candidate record, not approved. Hardware: NOT RUN.** Everything below that says what the guest kernel does with the collection is INFERRED from a read of the 26A428 kernelcache and the public xnu source, or UNKNOWN; what the loader and the builder do with it is VERIFIED by host runs (the commands are in section 6). Nothing here authorises a boot.

## 1. The question and the cheapest way to ask it

Boot 37 (rung 17's record; the operator's film, read by the coordinator; OBSERVED once) showed the guest kernel's request for a kernel collection about 51 s after the MON CALL line: `KextLog: Loading FileSet KC(s)` and then `deferred rematching count 0`, with no collection to consume. The loader (`probes/xnuboot.py`, a profile with `aux_collection_linked`) can hand the kernel a kmutil-linked AuxKC through three words of the boot handoff, and the monitor does not gate it. Rung 18 gives the guest one such collection, holding one kext that logs one line, and asks whether the line appears.

Rung 18 is rung 14's record (the box of 110 s, rung 12's profile, the default pair SNAPMON-M1-ACK.BIN `6af26a84...` and SNAPREP-M1-ACK.BIN `562b9b6e...`) with the collection added: `GUEST.DAT` only. The plan's mark stays `Z-`; the facts' label `RUNG18` makes the pinned label `M1RUN-ACKPANIC-Z-RUNG18` (23 characters).

## 2. The kext

`drivers/snap-hello` (`org.snapintosh.driver.SnapHello`): an `IOService` with one personality (`IOProviderClass IOResources`, `IOResourceMatch IOKit`, `IOMatchCategory SnapHello`, `OSBundleRequired Root`). Its `start()` calls `IOService::start`, logs `SNAPHELLO: start OK <build>` with `IOLog` and, tagged `(printf)`, with `printf`, and calls `registerService`. `<build>` is the first eight characters of the commit (`SNAPHELLO_BUILD` overrides it). It touches no hardware. The kernel's own `KextLog:` lines reach the panel through `printf` (OBSERVED, boot 37); that `IOLog` reaches it for a third-party kext is UNKNOWN, hence both forms.

`bash drivers/snap-hello/build.sh` builds it as an arm64e kext against the SDK's kernel headers, signed ad hoc, with no sudo. Checks on the host (PASS): every undefined symbol of the build is exported by the 26A428 kernel of the KDK (`nm -u` against `nm -g`, `comm` is empty); the Mach-O is a kext bundle. NOT RUN: the stub-subclass vtable proof of AGENTS.md (the kext overrides only `start`).

## 3. Linking it (the operator's one sudo step)

kmutil drops kexts that are not `root:wheel` and still exits 0, and on this host it needs `--build 26A428` (`Missing Developer Kit ... matching your build` otherwise). The session's script `hello-link.sh` (not in the tree: it names the worktree) does, from the worktree, printing every command and stopping on any error:

1. `bash drivers/snap-hello/build.sh`, then `codesign --verify`;
2. a stage directory `build/auxkc-hello/stage`: `ditto`, `chmod -R go-w` as the user, then **`sudo chown -R root:wheel`** on the stage and, after the link, **`sudo rm -rf`** of the stage: the only two uses of sudo;
3. `kmutil create -z -x -n aux -a arm64e -V release -B downloads/extracted/j700ap/kernelcache.release.mac17p -A build/auxkc-hello/aux.kc -r <stage> -b org.snapintosh.driver.SnapHello -M --kdk /Library/Developer/KDKs/KDK_27.0_26A428.kdk --build 26A428 -s none` (`-s none` keeps the symbols, so that a panic PC inside the collection can be named);
4. `python3 tools/auxkc-bundles.py` (the bundle list is exact), the `Validating extension failed` check, the explicit-load check (`OSBundleRequireExplicitLoad` of the bundle in `__PRELINK_INFO`; if `true`, `tools/auxkc-autoload.py` flips the one token, which hides the personality otherwise, and writes a record), and
5. `python3 build/build-auxkc.py pin --kc build/auxkc-hello/aux-hello.kc --guest-profile j700ap-26A428-xars-uniform-auxkc --bundle org.snapintosh.driver.SnapHello --sha256 <sha>`, which admits the collection as the kernel will (Mach-O, fixups, ordering, the BootKC's UUID) and writes `aux-hello.kc.json`.

It moves earlier outputs to `prev-<time>/` and refuses to run outside the worktree. `--dry-run` stops before every sudo step; `--standin` does the same link, check and pin on a root-owned KDK kext (`AppleSGPIO`) with no sudo, for tests only.

## 4. The record path

- **Option.** `--auxkc FILE --auxkc-sha256 SHA` (`tools/sp11_stick_bundle_auxkc.py`): given together, only with the label `M1RUN-ACKPANIC-Z-RUNG18`, rung 12's profile and the box of 110 s, and that label only with the option (`AUXKC_REFUSED`). The reader holds the file to the digest and to its pinned manifest (format, SHA-256, size, exactly the hello bundle). The loader gets the profile with `aux_collection_linked` set **in memory** (`probes/guestprofile_m1.py bind_auxkc`); the closed menu and `gp.PROFILES` do not change.
- **Form.** `ch.RUNG18_FORM` is rung 14's form with a fifth element, `'auxkc'`: the eleventh entry of `ch.ACK_FORMS`. The pair is the default one (`m1.ACK_PAIRS`); the evidence-ring pair refuses this label.
- **Comparison** (`tools/sp11_stick_bundle_rung18.py`). Against rung 14's finished table the guest differs in exactly (VERIFIED on the host with a 0x2c000-byte stand-in collection, 349 rows against 348): the collection's chunk(s) from the reservation's first byte (`0x88ED00000`, KIND_OTHER); every chunk of the payload area (the SEP preload, the RAM disk) 16 MiB higher, bytes unchanged; and four chunks changed in a few words: HANDOFF (`avail_start` at +0x18 and the boot_args top at +0x1020, the three words at +0x2D8/+0x2E0/+0x2E8), PARAMS (`avail_start`, the preload's base, the four words of the range at +0x2320..+0x2338), the device tree (the base of the preload and of the RAM disk) and the page tables (the run of leaf descriptors, one per 16 KiB of the collection's virtual range, the text page without execute-never). `undo_auxkc` takes all of that out, checking each word against the others, and the result must be rung 14's 348 rows to the SHA-256 (`8522b4eb...`) and rung 14's own comparison (box back to 90 s, then rungs 13, 12, 11). Anything else is `PANEL_MISMATCH`.
- **Record.** `authorisation-template real` with the facts' label `RUNG18`: about 211 KB against the builder's cap of 208 KiB (212,992 bytes, `AUTHORISATION_CAP`); it names the collection by SHA-256, says what the kext is and does, that the guest kernel may run code that is not Apple's (the one new exposure), what each step of the kernel's load needs (UNKNOWN: AMFI's hook, the SPTM retype of the text under this monitor, kernelmanagerd's marking), the film's deciding window (the MON CALL line to 70 s after it), and eight outcomes of the kext (`KEXT STARTED`, `STOPPED IN THE KEXT`, `KEXT REFUSED`, `COLLECTION REJECTED`, `ADMITTED, NOT STARTED`, `NOT TAKEN`, `NO REQUEST`, `NOT READ`) beside rung 14's classes of the run. It promises none of the write-locked lines. Its SHA-256 depends on the real collection, which exists only after the operator's link step: the record is generated afterwards.

## 5. What the film shows

| Order | Panel line | Reads as |
|---|---|---|
| 1 | `KextLog: kernelmanagerd is not active` (repeated) | before the request (OBSERVED, boot 37) |
| 2 | `KextLog: Loading FileSet KC(s)` | the request arrived (OBSERVED, about 51 s) |
| 3 | `KextLog: Adding kexts from in-memory AuxKC` | collection placed, slid, UUID accepted (new) |
| 4 | no `not loadable`, no `MAC policy error` | loadable |
| 5 | `SNAPHELLO: start OK <build>` | the code-bearing kext ran in the guest kernel (new) |
| 6 | `deferred rematching count N` | catalog delivered |

Failure forms are the kernel's own strings, present in the 26A428 kernelcache (VERIFIED by `strings`): the record lists them. A `MON STOP S2_FAULT` with a PC inside the collection's range (`0xFFFFFE000E358000` and up) is the retype of its text under this monitor (UNKNOWN).

## 6. Tests (host)

`python3 tools/test-sp11-stick-monitor-rung18.py` (the closed list of eleven forms, the option's refusals, the reader, the comparison on a small universe with a seeded fault for each word, chunk and leaf it checks, the dispatch, the panel's key, the builder end to end through the stand-in loader with the older records unchanged and refused against this one) and `python3 tools/test-sp11-stick-monitor-rung18-words.py` (a phrase pin and a deletion mutant for each sentence the record adds). The older form-list pins now pin eleven forms. Hardware: NOT RUN.

## 7. Limits and open conditions

- UNKNOWN until a boot: whether the kernel admits the collection; whether AMFI's kext hook (not located) accepts a third-party kext; whether the SPTM retype of the collection's text works under the X1E monitor (the monitor only counts it: `compat/auxkc-observe.h`); whether kmutil's explicit-load marking of a non-Apple bundle needs the autoload step (the link script checks it on the real file); whether `IOLog` reaches the panel.
- The kext touches no device: a start does not show that a GPU kext would work. The installed route (an AuxKC from Preboot) is not tested by this rung.
- The real collection must be built from the tree it is linked in; another build is another SHA-256 and another record.
