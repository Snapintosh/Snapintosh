#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The virtual SEP profile of the SP11 M1 menu (probes/guestprofile_m1.py SEP_MENU, docs/SP11-VIRTUAL-SEP.md): EXPERIMENTAL, host only, hardware NOT RUN.

Checked, with no Apple input: the profile is the root-mount profile plus the A16 chain's own SEP service fields (`pnon` only) and preload, and nothing else; a profile that already has
the service, or another SEP ASC, cannot take it; and the stick builder builds it with the root-guest command alone (no record or bundle form admits it, and the let_panic gate reads it as
rung 9's form only for root-guest, with the form's own box and word). The guest it makes is the business of the host run in the session's report, not of this file.

    python3 tools/test-sp11-m1-sep-profile.py
"""
import dataclasses
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'probes'))
sys.path.insert(0, str(ROOT / 'tools'))
import guestprofile as gp  # noqa: E402
import guestprofile_m1 as menu  # noqa: E402
import sp11_stick_bundle_chunks as ch  # noqa: E402
import sp11_stick_bundle_profile as gpb  # noqa: E402
import sp11_stick_bundle_root as rootb  # noqa: E402

BASE = 'j700ap-26A428'
P = BASE + '-m1-'
SEP, ROOT_PROFILE = P + 'quiet-rtc-acm-sep', P + 'quiet-rtc-acm'
EARLIER = tuple(n for n in gpb.NAMES if n != SEP)


def flags(spec):
    return (spec.reply_transport, spec.rom_status, spec.service_bootstrap, spec.pnon_recovery, spec.xars_refusal, spec.pnon_refusal, spec.sks_startup)


class Data(unittest.TestCase):
    def test_it_is_the_root_profile_and_the_chains_own_sep_fields_and_nothing_else(self):
        sep, root, chain = gp.get_profile(SEP), gp.get_profile(ROOT_PROFILE), gp.J700_26A428_SEP_PRELOAD
        differing = {f.name for f in dataclasses.fields(sep) if getattr(sep, f.name) != getattr(root, f.name)}
        self.assertEqual(differing, {'name', 'sep_asc', 'firmware', 'sep_preload'})
        self.assertIs(sep.sep_preload, chain.sep_preload)
        self.assertEqual(sep.firmware, chain.firmware)
        self.assertEqual(flags(sep.sep_asc), (True, True, True, True, False, False, False), 'pnon only: no xars, no refusal service, no SKS')
        self.assertEqual((sep.sep_asc.node, sep.sep_asc.sha256), (root.sep_asc.node, root.sep_asc.sha256))
        self.assertEqual(menu.sets_of(sep), ('accel', 'audio'))
        self.assertTrue(menu.sep_of(sep))
        self.assertFalse(any(menu.sep_of(gp.get_profile(n)) for n in EARLIER), 'no other profile of the menu has it')
        self.assertTrue(menu.binds_clock(SEP) and menu.acm_of(sep) and menu.rtc_of(sep))

    def test_a_profile_that_already_has_a_sep_or_has_another_sep_asc_cannot_take_it(self):
        sep = gp.get_profile(SEP)
        for bad in (sep, dataclasses.replace(gp.get_profile(ROOT_PROFILE), sep_asc=dataclasses.replace(gp.J700_26A428.sep_asc, reply_transport=True))):
            with self.subTest(bad.name), self.assertRaises(RuntimeError):
                menu.bind_sep(bad)
        with self.assertRaises(menu.MenuError) as caught:       # half of the service is a shape error, not a smaller menu entry
            menu.sets_of(dataclasses.replace(sep, sep_preload=None))
        self.assertEqual(caught.exception.kind, 'shape')


class Builder(unittest.TestCase):
    def test_root_guest_builds_it_and_no_record_or_bundle_form_admits_it(self):
        form = ch.RUNG9_FORM
        self.assertNotIn(SEP, gpb.FORM_PROFILES)
        self.assertEqual((gpb.SEP, ch.RUNG9_SEP_PROFILE, gpb.mark_of(SEP)), (SEP, SEP, 'P-'))
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(SEP, form[1], True, 'ack', form[0], True, form[2])
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], form[2], 'ack', SEP))
        self.assertTrue(ch.let_panic_form_ok(form[0], form[1], form[2], 'ack', SEP, root_guest=True))
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], 120, 'ack', SEP, root_guest=True), 'the box is the form\'s')
        self.assertFalse(ch.let_panic_form_ok(form[0], 'cpu_boot_timeout_secs=120', form[2], 'ack', SEP, root_guest=True), 'the word is the form\'s')
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], form[2], 'stop', SEP, root_guest=True), 'the plain monitor has no root form')
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], form[2], 'ack', P + 'quiet', root_guest=True), 'the flag names no other profile')
        self.assertTrue(ch.let_panic_form_ok(form[0], form[1], form[2], 'ack', ch.RUNG9_PROFILE), 'rung 9\'s own profile is as it was')
        is_form = lambda name: rootb.is_form(types.SimpleNamespace(guest_profile=name))      # noqa: E731
        self.assertTrue(is_form(SEP) and is_form(ROOT_PROFILE) and not is_form(P + 'quiet'))


if __name__ == '__main__':
    unittest.main()
