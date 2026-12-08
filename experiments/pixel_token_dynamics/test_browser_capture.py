"""PIX-003 headless Chromium integration checks."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

from filevisor.contracts import ObservationReceipt as FileVisorReceipt


HERE = Path(__file__).resolve().parent


class PixelTokenBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result_path = HERE / "browser_results.json"
        if not result_path.is_file():
            raise unittest.SkipTest("PIX-003 browser results are produced by the dedicated Chromium workflow")
        cls.results = json.loads(result_path.read_text(encoding="utf-8"))

    def test_browser_profile_is_pinned_and_headless(self):
        profile = self.results["browser_profile"]
        self.assertEqual(profile["browser_name"], "chromium")
        self.assertTrue(profile["headless"])
        self.assertEqual(profile["device_scale_factor"], 1)
        self.assertEqual(profile["viewport"], {"width": 320, "height": 240})
        self.assertEqual(profile["color_scheme"], "light")
        self.assertEqual(profile["reduced_motion"], "reduce")
        self.assertTrue(profile["browser_version"])
        self.assertEqual(len(profile["profile_digest"]), 64)

    def test_png_bytes_are_filevisor_and_vl64_bound(self):
        self.assertEqual(self.results["capture_count"], 8)
        self.assertTrue(self.results["all_filevisor_receipts_verified"])
        self.assertTrue(self.results["all_png_headers_qualified_by_vl64"])
        for capture in self.results["captures"]:
            receipt = FileVisorReceipt(**capture["filevisor_receipt"])
            self.assertTrue(receipt.verify())
            self.assertEqual(receipt.evidence_scope, "complete-object")
            self.assertEqual(receipt.resources["requests"], 1)
            self.assertEqual(receipt.resources["bytes_read"], capture["metadata"]["png_bytes"])
            self.assertEqual(receipt.resources["bytes_transferred"], capture["metadata"]["png_bytes"])
            vl = capture["vl64_ground"]
            self.assertEqual(vl["kind"], "png")
            self.assertTrue(vl["header_only"])
            self.assertEqual((vl["width"], vl["height"]), (128, 128))
            self.assertEqual(vl["decode_scope"], "PNG-IHDR-not-verified-image-decode")
            self.assertEqual(len(vl["ground_digest"]), 64)
            self.assertEqual(len(vl["observation_digest"]), 64)

    def test_structural_vision_receipts_are_verified(self):
        self.assertTrue(self.results["all_structural_vision_receipts_verified"])
        for capture in self.results["captures"]:
            metadata = capture["metadata"]
            self.assertTrue(metadata["structural_vision_receipt_verified"])
            self.assertEqual(metadata["dimensions"], [128, 128])
            self.assertEqual(len(metadata["structural_vision_receipt_digest"]), 64)
            self.assertEqual(metadata["feature_count"], 23)
            self.assertEqual(metadata["patch_count"], 256)

    def test_canvas_sample_readback_is_exact_and_screenshot_error_is_measured(self):
        self.assertTrue(self.results["all_canvas_readbacks_exact"])
        summary = self.results["screenshot_error_summary"]
        self.assertGreaterEqual(summary["max_abs_error"], 0)
        self.assertGreaterEqual(summary["mean_abs_error"], 0.0)
        self.assertGreaterEqual(summary["max_mismatched_pixels"], 0)
        self.assertGreaterEqual(summary["max_mismatched_channel_values"], 0)
        for capture in self.results["captures"]:
            metadata = capture["metadata"]
            self.assertTrue(metadata["canvas_readback_exact_against_host_source"])
            self.assertIn("screenshot_pixel_exact_against_host_source", metadata)
            self.assertIn("screenshot_max_abs_error", metadata)
            self.assertIn("screenshot_to_canvas_max_abs_error", metadata)

    def test_velocity_twins_are_visually_identical_until_tick(self):
        pair = self.results["velocity_pair"]
        self.assertTrue(pair["same_current_rgba"])
        self.assertTrue(pair["same_current_dom"])
        self.assertTrue(pair["same_current_accessibility"])
        self.assertTrue(pair["different_future_rgba"])
        self.assertTrue(pair["same_future_dom"])
        self.assertTrue(pair["same_future_accessibility"])
        self.assertTrue(pair["left_initial_canvas_readback_exact"])
        self.assertTrue(pair["right_initial_canvas_readback_exact"])
        self.assertTrue(pair["left_future_canvas_readback_exact"])
        self.assertTrue(pair["right_future_canvas_readback_exact"])
        self.assertEqual(pair["action"], "tick")

    def test_occlusion_twins_are_visually_identical_until_reveal(self):
        pair = self.results["occlusion_pair"]
        self.assertTrue(pair["same_current_rgba"])
        self.assertTrue(pair["same_current_dom"])
        self.assertTrue(pair["same_current_accessibility"])
        self.assertTrue(pair["different_future_rgba"])
        self.assertTrue(pair["same_future_dom"])
        self.assertTrue(pair["same_future_accessibility"])
        self.assertTrue(pair["left_initial_canvas_readback_exact"])
        self.assertTrue(pair["right_initial_canvas_readback_exact"])
        self.assertTrue(pair["left_future_canvas_readback_exact"])
        self.assertTrue(pair["right_future_canvas_readback_exact"])
        self.assertEqual(pair["action"], "reveal")

    def test_successor_state_is_host_held_not_embedded_in_page(self):
        boundary = self.results["interpretation_boundary"]
        self.assertIn("not embedded in the page DOM or script", boundary)
        self.assertEqual(
            self.results["html_sha256"],
            self.results["captures"][0]["metadata"]["html_sha256"],
        )
        self.assertEqual(len(self.results["html_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
