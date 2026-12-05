<!-- SPDX-License-Identifier: MIT -->
# SP11 virtual SEP: the `pnon` service in the M1 guest (host side)

Status: EXPERIMENTAL, host only; hardware NOT RUN. Labels are those of [SP11-STICK-BUNDLE.md](SP11-STICK-BUNDLE.md): VERIFIED (a source read or a host run that is named), OBSERVED (a boot on the unit), INFERRED, UNKNOWN. No Apple byte is quoted: names, hashes and counts only. Nothing here authorises a run: a run needs a record of its own, and none exists for this profile.

## 1. Why

Boot 32 (rung 10, with the ISC) ran `launchd` through `rc.cdrom` and then printed nothing until the monitor's box ended (OBSERVED). The last line is `bs-early-tasks`' ACM line. The next call of that task is `bootpolicy_get_current_os_type`, which reaches `BootPolicy::getSEPEndpoint`: a wait without a timeout for the service `sep-endpoint,pnon`, which only a running SEP publishes (the call shape is VERIFIED by disassembly of the kernelcache and of the guest's dyld cache; that this wait is the stall is INFERRED). The A16 chain answers that query with a virtual SEP endpoint, `compat/sep-pnon.c` (command 0x3e, reply: OS type 2, "ordinary recoveryOS"), selected by `j700ap-26A428-sep-preload` and every profile built on it.

## 2. The profile

`bind_sep` of `probes/guestprofile_m1.py` takes the chain's own objects and nothing else: `sep_asc` with `reply_transport`, `rom_status`, `service_bootstrap` and `pnon_recovery` (no xars, no refusal service, no SKS), the firmware entry of `sep-firmware.j700.RELEASE` and its `SEPPreloadSpec` (6,144,000 bytes, the unchanged extracted file). The monitor's SEP ROM model refuses a service flag without the preload (`probes/xnuboot/prepare.c`, -25), so the preload is part of the profile and not an option. `SEP_MENU` has one entry, `j700ap-26A428-m1-quiet-rtc-acm-sep` (mark `P-`): the root-mount profile of [SP11-M1-GUEST-PROFILES.md](SP11-M1-GUEST-PROFILES.md) section 8 plus this, read back by `sets_of` (`sep_of`).

It is in the NAMES of `tools/sp11_stick_bundle_profile.py` and in no form (`FORM_PROFILES`): `check_form` refuses it for every record and bundle (GUEST_PROFILE_REFUSED), and `root-guest` builds it in rung 9's form (`chunks.let_panic_form_ok(..., root_guest=True)`), so no record text, PIN.DAT or stage exists for it. Every other profile is built as before (the default-off check below).

## 3. What the guest differs in (VERIFIED, host run of `root-guest` with the ISC image, against rung 10's guest)

- PARAMS (same length, 9,232 bytes): word 46, the free-memory start, plus 0x5DC000; the SEP ASC model's config words 1 to 4 (0, 0, 0, 0 become 1, 346, 343, 7); the two words of the SEP preload extent (0 and 0 become 0x88ED00000 and 0x5DC000).
- Device tree (352 nodes, the same ones, the SEP node and its children retained): `sepfw-loaded` on `iop-sep-nub`, `SEPFW` in `/chosen/memory-map`, and `boot-ramdmg-extents` moved up by the preload's size; the HANDOFF page: the two free-memory words and the device tree's length.
- The table: one chunk of 6,144,000 bytes (the firmware, whose SHA-256 the profile pins) at rung 10's RAM-disk start, and the 299 chunks of the RAM disk displaced by exactly 0x5DC000. GUEST.DAT grows by 6,144,128 bytes (the data and one table entry), 348 chunks; the other 45 chunks outside the RAM disk are byte for byte rung 10's.
- The monitor binary does not change: the SEP models are compiled into it unconditionally (the pair of rung 10 rebuilt byte for byte from this tree).

## 4. What it does not say

Whether the endpoint is published on the SP11, whether the SEP ROM model, the SEP DART and the virtual AIC's events 343 and 346 behave under this monitor as on the A16, and what the kernel and `launchd` do after `bs-early-tasks` returns are UNKNOWN: none of it has run on the unit. The `disk1: device is write locked.` lines of boot 32 are a separate matter (the RAM disk's write-protected backing store) and this profile does not touch them.
