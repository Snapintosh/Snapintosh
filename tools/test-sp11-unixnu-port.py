#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Host regression and negative-mutant test suite for the SP11 UniXNU 4 KiB scaffold.

Run from the repository root:
    python3 tools/test-sp11-unixnu-port.py
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SP11_DIR = ROOT / "unixnu" / "sp11"
PORT_DOC = ROOT / "docs" / "SP11-UNIXNU-PORT.md"
VERIFIER_PATH = SP11_DIR / "scripts" / "verify_sp11_unixnu.py"

spec = importlib.util.spec_from_file_location("verify_sp11_unixnu", VERIFIER_PATH)
assert spec is not None and spec.loader is not None
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


class TestSP11UniXNUPort(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_sp11 = Path(self._tmp.name) / "sp11"
        shutil.copytree(SP11_DIR, self.tmp_sp11)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_real_scaffold_passes_all_checks(self) -> None:
        results = verifier.run_all_checks(SP11_DIR, PORT_DOC)
        by_name = {r.name: r for r in results}
        for name, res in by_name.items():
            self.assertNotEqual(res.status, "FAIL", f"{name} failed: {res.detail}")
        self.assertEqual(by_name["board_toml"].status, "PASS")
        self.assertEqual(by_name["porting_toml"].status, "PASS")
        self.assertEqual(by_name["manifest_licenses"].status, "PASS")
        self.assertEqual(by_name["dts_hw_map"].status, "PASS")
        self.assertEqual(by_name["hygiene_provenance"].status, "PASS")
        if shutil.which("dtc"):
            self.assertEqual(by_name["dtc_compile"].status, "PASS")

    # ---- Deliberately faulty negative cases (AGENTS.md host-first discipline) ----

    def test_rejects_oversized_stage1_memory_window(self) -> None:
        p = self.tmp_sp11 / "board.toml"
        p.write_text(p.read_text().replace('"0x180000000"', '"0x200000000"'))
        res = verifier.verify_board_toml(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("owned_memory_size", res.detail)

    def test_rejects_wrong_timebase_arg(self) -> None:
        p = self.tmp_sp11 / "board.toml"
        p.write_text(p.read_text().replace("timebase-hz=19200000", "timebase-hz=24000000"))
        res = verifier.verify_board_toml(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("timebase-hz=19200000", res.detail)

    def test_rejects_missing_contiguous_hint_workaround(self) -> None:
        p = self.tmp_sp11 / "board.toml"
        p.write_text(p.read_text().replace('"use_contiguous_hint=0",', ""))
        res = verifier.verify_board_toml(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("use_contiguous_hint=0", res.detail)

    def test_rejects_overclaimed_device_verified_without_evidence(self) -> None:
        p = self.tmp_sp11 / "porting.toml"
        p.write_text(p.read_text().replace('status = "planned"', 'status = "device-verified"', 1))
        res = verifier.verify_porting_toml(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("empty evidence[]", res.detail)

    def test_rejects_gpl_item_marked_default_on(self) -> None:
        p = self.tmp_sp11 / "patches" / "manifest.json"
        data = json.loads(p.read_text())
        for item in data["items"]:
            if "GPL" in item["license"]:
                item["gate"] = "default-on"
                item["license_boundary"] = "permissive-kernel"
        p.write_text(json.dumps(data, indent=2))
        res = verifier.verify_manifest_and_licenses(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("gpl-isolated-opt-in", res.detail)

    def test_rejects_stage2_defconfig_enabled_by_default(self) -> None:
        p = self.tmp_sp11 / "configs" / "sp11_macos_defconfig"
        p.write_text(p.read_text().replace("CONFIG_SP11_NVME_PCIE6A=n", "CONFIG_SP11_NVME_PCIE6A=y"))
        res = verifier.verify_feeds_and_defconfig(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("CONFIG_SP11_NVME_PCIE6A", res.detail)

    def test_rejects_corrupted_cpu_mpidr_in_dts(self) -> None:
        p = self.tmp_sp11 / "dts" / "sp11_denali.dts"
        p.write_text(p.read_text().replace("reg = <0x0 0x20300>;", "reg = <0x0 0x20301>;"))
        res = verifier.verify_dts_and_hw_map(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("CPU MPIDRs", res.detail)

    def test_rejects_missing_adt_intc_name(self) -> None:
        p = self.tmp_sp11 / "dts" / "sp11_denali.dts"
        p.write_text(p.read_text().replace('unixnu,adt-name = "intc";', ""))
        res = verifier.verify_dts_and_hw_map(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("intc", res.detail)

    def test_rejects_address_drift_between_dts_and_hw_map(self) -> None:
        p = self.tmp_sp11 / "dts" / "sp11_denali.dts"
        p.write_text(p.read_text().replace("0x00a98000", "0x00a99000"))
        res = verifier.verify_dts_and_hw_map(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("serial@a98000", res.detail)

    def test_rejects_invalid_120hz_vtotal_in_hw_map(self) -> None:
        p = self.tmp_sp11 / "include" / "sp11_hw_map.h"
        p.write_text(p.read_text().replace("#define SP11_DISP_120HZ_VTOTAL      1952u",
                                           "#define SP11_DISP_120HZ_VTOTAL      1900u"))
        res = verifier.verify_dts_and_hw_map(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("60/120 Hz", res.detail)

    def test_rejects_forbidden_vendor_file_and_personal_path(self) -> None:
        (self.tmp_sp11 / "fake.ipsw").write_bytes(b"not-a-real-ipsw")
        res = verifier.verify_hygiene_and_provenance(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("forbidden binary/vendor file", res.detail)

        (self.tmp_sp11 / "fake.ipsw").unlink()
        (self.tmp_sp11 / "include" / "IOGPUFamily26A428.h").write_text("/* SPDX-License-Identifier: MIT */\n")
        res_hdr = verifier.verify_hygiene_and_provenance(self.tmp_sp11)
        self.assertEqual(res_hdr.status, "FAIL")
        self.assertIn("forbidden binary/vendor file", res_hdr.detail)
        (self.tmp_sp11 / "include" / "IOGPUFamily26A428.h").unlink()

        readme = self.tmp_sp11 / "README.md"
        readme.write_text(readme.read_text() + "\nLocal path: /Users/example/private\n")
        res2 = verifier.verify_hygiene_and_provenance(self.tmp_sp11)
        self.assertEqual(res2.status, "FAIL")
        self.assertIn("personal macOS home path", res2.detail)

    def test_rejects_broken_dts_syntax_with_dtc(self) -> None:
        if not shutil.which("dtc"):
            self.skipTest("dtc not installed")
        p = self.tmp_sp11 / "dts" / "sp11_denali.dts"
        p.write_text(p.read_text() + "\nbroken_token_without_semicolon\n")
        res = verifier.verify_dtc_compile(self.tmp_sp11)
        self.assertEqual(res.status, "FAIL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
