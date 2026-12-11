#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The virtual SEP profile of the SP11 M1 menu (probes/guestprofile_m1.py SEP_MENU and XARS_MENU, docs/SP11-VIRTUAL-SEP.md): EXPERIMENTAL, host only, hardware NOT RUN.

Checked, with no Apple input: the SEP profile is the root-mount profile plus the A16 chain's own SEP service fields (`pnon` only) and preload, and nothing else; the xART profile (rung 12) is that
profile plus the chain's own `xars_refusal` and nothing else (the flags word 7 to 15); a profile that already has the service, or another SEP ASC, cannot take it, and the xART service needs the SEP
service; and the stick builder builds the SEP profile with the root-guest command and in the forms of rungs 11 and 12 (the let_panic gate reads each of them with the form's own box and word). With the
J700 device tree (a local input: skipped without it) the loader builds the two profiles' trees byte for byte equal and their device models equal but for the one flags word. The guest it makes is the
business of the host run in the session's report, not of this file.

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
XARS = SEP + '-xars'
EARLIER = tuple(n for n in gpb.NAMES if n not in (SEP, XARS))
DEVICE_TREE = ROOT / 'downloads' / 'extracted' / 'j700ap' / 'DeviceTree.j700ap'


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
        self.assertFalse(any(menu.sep_of(gp.get_profile(n)) for n in EARLIER), 'no other profile of the menu has it but the xART profile, which is built on it')
        self.assertTrue(menu.sep_of(gp.get_profile(XARS)))
        self.assertTrue(menu.binds_clock(SEP) and menu.acm_of(sep) and menu.rtc_of(sep))
        self.assertFalse(menu.xars_of(sep), 'the SEP profile of rung 11 has no xART service')

    def test_the_xart_profile_is_the_sep_profile_plus_the_chains_own_xars_refusal_and_nothing_else(self):
        sep, xars, chain = gp.get_profile(SEP), gp.get_profile(XARS), gp.J700_26A428_BOOTFB_XARS
        differing = {f.name for f in dataclasses.fields(xars) if getattr(xars, f.name) != getattr(sep, f.name)}
        self.assertEqual(differing, {'name', 'sep_asc'}, 'the same tree, firmware, preload, clock, credential mode and models: the SEP ASC spec alone')
        self.assertEqual(xars.sep_asc, chain.sep_asc, 'the chain\'s own spec (j700ap-26A428-bootfb-xars), never retyped')
        self.assertEqual(xars.sep_asc, dataclasses.replace(sep.sep_asc, xars_refusal=True))
        self.assertEqual(flags(xars.sep_asc), (True, True, True, True, True, False, False), 'pnon and xars: no refusal service, no SKS')
        self.assertIs(xars.sep_preload, sep.sep_preload)
        self.assertEqual(menu.sets_of(xars), ('accel', 'audio'))
        self.assertTrue(menu.sep_of(xars) and menu.xars_of(xars) and menu.binds_clock(XARS) and menu.acm_of(xars) and menu.rtc_of(xars))
        self.assertFalse(any(menu.xars_of(gp.get_profile(n)) for n in (*EARLIER, SEP)), 'no other profile of the menu has it')
        word = lambda spec: sum(int(bit) << i for i, bit in enumerate(flags(spec)[1:5]))      # noqa: E731  rom status 1, service bootstrap 2, pnon 4, xars 8
        self.assertEqual((word(sep.sep_asc), word(xars.sep_asc)), (7, 15), 'the flags word of the SEP ASC model, PARAMS word 1050')

    def test_the_xart_service_needs_the_sep_service_and_cannot_be_taken_twice_or_with_another_spec(self):
        sep, xars, root = gp.get_profile(SEP), gp.get_profile(XARS), gp.get_profile(ROOT_PROFILE)
        for bad in (root, xars):
            with self.subTest(bad.name), self.assertRaises(RuntimeError):
                menu.bind_xars(bad)
        with self.assertRaises(menu.MenuError) as caught:
            menu.compose('x', ('accel', 'audio'), rtc=True, acm=True, xars=True)
        self.assertEqual(caught.exception.kind, 'shape')
        for mutation in (dict(pnon_refusal=True), dict(sks_startup=True), dict(pnon_recovery=False), dict(xars_refusal=False, pnon_refusal=True)):
            with self.subTest(mutation), self.assertRaises((menu.MenuError, ValueError)):
                menu.sets_of(dataclasses.replace(xars, sep_asc=dataclasses.replace(xars.sep_asc, **mutation)))
        with self.assertRaises(RuntimeError):       # a spec that is not the chain's own is refused by bind_xars even on a SEP profile
            menu.bind_xars(dataclasses.replace(sep, sep_asc=dataclasses.replace(sep.sep_asc, sha256='00' * 32)))

    @unittest.skipUnless(DEVICE_TREE.exists(), 'the J700 device tree is a local input (downloads/extracted/j700ap): not here')
    def test_the_loader_builds_the_same_tree_and_the_same_models_but_the_one_flags_word(self):
        import contextlib
        import io
        import xnuboot as xb
        trees = []
        for name in (SEP, XARS):
            xb.configure_guest(name)
            xb.place(0x8c0000000, guest_span=8192 << 20)
            with contextlib.redirect_stdout(io.StringIO()):
                trees.append(xb.build_devicetree())
        a, b = trees
        changed = [(x, y) for x, y in zip(a.device_models, b.device_models) if x != y]
        self.assertEqual((len(a.device_models), len(changed)), (len(b.device_models), 1))
        before, after = changed[0]
        self.assertEqual((before.kind, before.config, after.config), (45, (8, 1, 346, 343, 7), (8, 1, 346, 343, 15)))
        self.assertEqual(after, dataclasses.replace(before, config=(8, 1, 346, 343, 15)))
        self.assertEqual(a.serialize(), b.serialize(), 'the published tree is the same bytes')

    def test_a_profile_that_already_has_a_sep_or_has_another_sep_asc_cannot_take_it(self):
        sep = gp.get_profile(SEP)
        for bad in (sep, dataclasses.replace(gp.get_profile(ROOT_PROFILE), sep_asc=dataclasses.replace(gp.J700_26A428.sep_asc, reply_transport=True))):
            with self.subTest(bad.name), self.assertRaises(RuntimeError):
                menu.bind_sep(bad)
        with self.assertRaises(menu.MenuError) as caught:       # half of the service is a shape error, not a smaller menu entry
            menu.sets_of(dataclasses.replace(sep, sep_preload=None))
        self.assertEqual(caught.exception.kind, 'shape')


class Builder(unittest.TestCase):
    def test_the_xart_profile_is_the_profile_of_rung_12s_form_and_of_no_other(self):
        form = ch.RUNG12_FORM
        self.assertIn(XARS, gpb.FORM_PROFILES)
        self.assertEqual((gpb.XARS, ch.RUNG12_PROFILE, gpb.mark_of(XARS), gpb.RUNG_OF[XARS]), (XARS, XARS, 'Z-', 12))
        gpb.check_form(XARS, form[1], True, 'ack', form[0], True, form[2])
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(XARS, form[1], True, 'ack', form[0], True, 120)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        self.assertTrue(ch.let_panic_form_ok(form[0], form[1], form[2], 'ack', XARS))
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], 120, 'ack', XARS), 'the box is the form\'s')
        self.assertFalse(ch.let_panic_form_ok(form[0], 'cpu_boot_timeout_secs=120', form[2], 'ack', XARS), 'the word is the form\'s')
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], form[2], 'stop', XARS), 'the plain monitor has no root form')
        is_form = lambda name: rootb.is_form(types.SimpleNamespace(guest_profile=name))      # noqa: E731
        self.assertTrue(is_form(XARS) and is_form(SEP) and is_form(ROOT_PROFILE) and not is_form(P + 'quiet'))

    def test_the_profile_is_the_profile_of_rung_11s_form_and_of_no_other(self):
        form = ch.RUNG11_FORM
        self.assertIn(SEP, gpb.FORM_PROFILES)
        self.assertEqual((gpb.SEP, ch.RUNG11_PROFILE, gpb.mark_of(SEP), gpb.RUNG_OF[SEP]), (SEP, SEP, 'P-', 11))
        gpb.check_form(SEP, form[1], True, 'ack', form[0], True, form[2])
        with self.assertRaises(ch.Refused) as caught:
            gpb.check_form(SEP, form[1], True, 'ack', form[0], True, 120)
        self.assertEqual(caught.exception.name, 'GUEST_PROFILE_REFUSED')
        self.assertTrue(ch.let_panic_form_ok(form[0], form[1], form[2], 'ack', SEP))
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], 120, 'ack', SEP), 'the box is the form\'s')
        self.assertFalse(ch.let_panic_form_ok(form[0], 'cpu_boot_timeout_secs=120', form[2], 'ack', SEP), 'the word is the form\'s')
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], form[2], 'stop', SEP), 'the plain monitor has no root form')
        self.assertFalse(ch.let_panic_form_ok(form[0], form[1], form[2], 'ack', P + 'quiet'), 'the form names no other profile')
        self.assertTrue(ch.let_panic_form_ok(form[0], form[1], form[2], 'ack', ch.RUNG9_PROFILE), 'rung 9\'s own profile is as it was')
        is_form = lambda name: rootb.is_form(types.SimpleNamespace(guest_profile=name))      # noqa: E731
        self.assertTrue(is_form(SEP) and is_form(ROOT_PROFILE) and not is_form(P + 'quiet'))


if __name__ == '__main__':
    unittest.main()
