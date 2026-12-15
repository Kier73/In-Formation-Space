"""Comprehensive unit tests for `gtn_forge` inside In-Formation-Space."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from gtn_forge.forge_engine import (
    DEFAULT_LEDGER_PATH,
    FORGE_ROOT,
    IFS_ROOT,
    PROJECTS_DIR,
    ForgeSecurityError,
    append_ledger_event,
    audit_python_source_strict,
    forge_project,
    observe_bytes_zero_float,
    verify_event_history,
)


class TestGTNForge(unittest.TestCase):
    def test_forge_engine_passes_zero_float_ast_audit(self) -> None:
        src_path = FORGE_ROOT / "forge_engine.py"
        res = audit_python_source_strict(src_path.read_text(encoding="utf-8"), src_path.name)
        self.assertTrue(res["ok"], f"AST violations in forge_engine.py: {res['violations']}")

    def test_ast_auditor_rejects_floats_truediv_and_eval(self) -> None:
        bad_float = audit_python_source_strict("x = 1.5\n", "bad.py")
        self.assertFalse(bad_float["ok"])
        bad_div = audit_python_source_strict("x = 3 / 2\n", "bad.py")
        self.assertFalse(bad_div["ok"])
        bad_aug_div = audit_python_source_strict("x = 4\nx /= 2\n", "bad.py")
        self.assertFalse(bad_aug_div["ok"])
        bad_eval = audit_python_source_strict("eval('1+1')\n", "bad.py")
        self.assertFalse(bad_eval["ok"])

    def test_zero_float_byte_vision_empty_and_anomaly(self) -> None:
        empty = observe_bytes_zero_float(b"", window_size=32)
        self.assertEqual(empty["observed_bytes"], 0)
        self.assertEqual(empty["window_count"], 1)

        payload = (b"Z" * 32) + bytes(range(32, 64)) + (b"Z" * 32) + (b"Z" * 32)
        obs = observe_bytes_zero_float(payload, window_size=32)
        self.assertEqual(obs["window_count"], 4)
        self.assertEqual(obs["top_attention"][0]["window_id"], "window:1")
        self.assertGreater(obs["top_attention"][0]["residual_l1"], 0)

    def test_forge_all_three_templates_in_sandbox_and_ifs_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            proj_dir = tmp_path / "projects"
            ledger_path = tmp_path / "ledger.json"

            cases = [
                ("obs_byte_proj", "stream http range etag byte vision", "byte_dag_observer"),
                ("crypto_audit_proj", "verify sha256 seal chain ledger", "crypto_chain_auditor"),
                ("q16_math_proj", "prove fwht parseval q16 tensor lean", "q16_tensor_kernel"),
            ]
            for expected_count, (slug, prompt, expected_tpl) in enumerate(cases, 1):
                rec = forge_project(
                    slug=slug,
                    prompt=prompt,
                    projects_dir=proj_dir,
                    ledger_path=ledger_path,
                )
                self.assertTrue(rec["ok"])
                self.assertEqual(rec["template"], expected_tpl)
                self.assertEqual(rec["ledger_event_count"], expected_count)
                mod_file = proj_dir / slug / "observer_kernel.py"
                test_file = proj_dir / slug / "test_observer_kernel.py"
                man_file = proj_dir / slug / "manifest.json"
                self.assertTrue(mod_file.is_file())
                self.assertTrue(man_file.is_file())
                # Bit-exact LF + on-disk SHA-256 parity with manifest.json
                mod_raw = mod_file.read_bytes()
                test_raw = test_file.read_bytes()
                self.assertNotIn(b"\r\n", mod_raw)
                self.assertNotIn(b"\r\n", test_raw)
                man_doc = json.loads(man_file.read_text(encoding="utf-8"))
                self.assertEqual(hashlib.sha256(mod_raw).hexdigest(), man_doc["observer_kernel_sha256"])
                self.assertEqual(hashlib.sha256(test_raw).hexdigest(), man_doc["test_observer_kernel_sha256"])

            # Re-forging existing slug without allow_improve must fail closed
            with self.assertRaises(ForgeSecurityError):
                forge_project(
                    slug="obs_byte_proj",
                    prompt="overwrite without improve",
                    projects_dir=proj_dir,
                    ledger_path=ledger_path,
                )

            # Explicit allow_improve=True increments revision and links previous_manifest_sha256
            prev_manifest_sha = hashlib.sha256((proj_dir / "obs_byte_proj" / "manifest.json").read_bytes().rstrip(b"\n")).hexdigest()
            imp = forge_project(
                slug="obs_byte_proj",
                prompt="stream http range etag byte vision revision 2",
                projects_dir=proj_dir,
                ledger_path=ledger_path,
                allow_improve=True,
            )
            self.assertTrue(imp["ok"])
            self.assertEqual(imp["revision"], 2)
            self.assertEqual(imp["previous_manifest_sha256"], prev_manifest_sha)
            self.assertEqual(imp["ledger_event_count"], 4)

            # Verify sandbox ledger with ifs_verify CLI directly
            p_canon = subprocess.run(
                [sys.executable, "-m", "ifs_verify", "canonical-check", str(ledger_path)],
                cwd=str(IFS_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_canon.returncode, 0, p_canon.stderr)
            p_chain = subprocess.run(
                [sys.executable, "-m", "ifs_verify", "event-chain", str(ledger_path)],
                cwd=str(IFS_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_chain.returncode, 0, p_chain.stderr)
            chain_out = json.loads(p_chain.stdout)
            self.assertEqual(chain_out["event_count"], 4)

    def test_fail_closed_security_slug_path_and_ledger_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for bad_slug in ("../escape", "BadCaps", "1starts_digit", "has-dash", ""):
                with self.assertRaises(ForgeSecurityError):
                    forge_project(
                        slug=bad_slug,
                        prompt="test",
                        projects_dir=tmp_path / "projects",
                        ledger_path=tmp_path / "ledger.json",
                    )

            # Outside allowlisted root must fail closed
            outside = tmp_path / "outside.txt"
            outside.write_text("secret", encoding="utf-8")
            with self.assertRaises(ForgeSecurityError):
                forge_project(
                    slug="safe_slug",
                    prompt="test",
                    observe_paths=[outside],
                    projects_dir=tmp_path / "projects",
                    ledger_path=tmp_path / "ledger.json",
                    allowlisted_root=IFS_ROOT,
                )

            # Ledger tamper must fail closed
            ledger_path = tmp_path / "tamper_ledger.json"
            doc = append_ledger_event(ledger_path, "OPEN", {"n": 1})
            doc["event_history"][0]["payload"]["n"] = 2
            with self.assertRaises(ForgeSecurityError):
                verify_event_history(doc["event_history"], expected_head=doc["accounting"]["event_head"])

    def test_committed_inaugural_project_and_ledger_verified(self) -> None:
        self.assertTrue(DEFAULT_LEDGER_PATH.is_file())
        proj_dir = PROJECTS_DIR / "continuous_byte_dag_observer"
        mod_file = proj_dir / "observer_kernel.py"
        test_file = proj_dir / "test_observer_kernel.py"
        man_file = proj_dir / "manifest.json"
        self.assertTrue(mod_file.is_file())
        self.assertTrue(man_file.is_file())

        # Exact on-disk LF & SHA-256 parity on committed project
        mod_raw = mod_file.read_bytes()
        test_raw = test_file.read_bytes()
        self.assertNotIn(b"\r\n", mod_raw)
        self.assertNotIn(b"\r\n", test_raw)
        man = json.loads(man_file.read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256(mod_raw).hexdigest(), man["observer_kernel_sha256"])
        self.assertEqual(hashlib.sha256(test_raw).hexdigest(), man["test_observer_kernel_sha256"])

        # RFC 9110 strong-ETag edge cases on committed observer_kernel
        from gtn_forge.projects.continuous_byte_dag_observer.observer_kernel import validate_strong_etag_range

        self.assertFalse(validate_strong_etag_range('"', 0, 1, 10)["admitted"])
        self.assertFalse(validate_strong_etag_range('"a\r\nX: 1"', 0, 1, 10)["admitted"])
        self.assertFalse(validate_strong_etag_range('"a"b"', 0, 1, 10)["admitted"])
        self.assertTrue(validate_strong_etag_range('"strong-v2"', 0, 1, 10)["admitted"])

        doc = json.loads(DEFAULT_LEDGER_PATH.read_text(encoding="utf-8"))
        ver = verify_event_history(doc["event_history"], expected_head=doc["accounting"]["event_head"])
        self.assertTrue(ver["ok"])
        self.assertGreaterEqual(ver["event_count"], 1)


if __name__ == "__main__":
    unittest.main()
