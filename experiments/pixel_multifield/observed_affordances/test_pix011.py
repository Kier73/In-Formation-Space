"""PIX-011 browser affordance, prediction and residual-refinement tests."""
from __future__ import annotations

import unittest

from experiments.pixel_multifield.observed_affordances.pix011 import (
    ACTION_MODELS,
    PIX011_HTML,
    assess_candidate,
    observe_interface,
    run_experiment,
    stale_candidate_experiment,
)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is installed by the pinned PIX workflow")
class ObservedAffordanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context(
            viewport={"width": 760, "height": 240},
            device_scale_factor=1,
            color_scheme="light",
            locale="en-US",
            timezone_id="UTC",
            reduced_motion="reduce",
        )
        self.context.set_offline(True)
        self.page = self.context.new_page()
        self.page.set_content(PIX011_HTML, wait_until="domcontentloaded")

    def tearDown(self):
        self.context.close()

    def test_candidates_are_visible_accessible_positioned_and_allowlisted(self):
        observation = observe_interface(self.page)
        by_id = {item.candidate.control_id: item for item in observation.affordances}
        self.assertNotIn("hidden-decoy", by_id)
        self.assertEqual(set(by_id), {"reveal", "step", "locked", "unmodelled", "custom"})
        self.assertTrue(by_id["reveal"].candidate.enabled)
        self.assertFalse(by_id["step"].candidate.enabled)
        self.assertFalse(by_id["locked"].candidate.enabled)
        self.assertIsNone(by_id["custom"].candidate.enabled)
        self.assertIn("left_of:step", by_id["reveal"].relations)
        self.assertIn("same_row:step", by_id["reveal"].relations)
        self.assertEqual(assess_candidate(by_id["reveal"], observation).status, "ready")
        self.assertEqual(assess_candidate(by_id["step"], observation).status, "disabled")
        self.assertEqual(assess_candidate(by_id["custom"], observation).status, "unknown_precondition")
        self.assertEqual(assess_candidate(by_id["unmodelled"], observation).status, "unsupported_operation")

    def test_source_revision_change_invalidates_same_visual_candidate(self):
        stale = stale_candidate_experiment(self.page)
        self.assertTrue(stale["visual_frame_unchanged"])
        self.assertTrue(stale["png_unchanged"])
        self.assertTrue(stale["dom_unchanged"])
        self.assertTrue(stale["accessibility_unchanged"])
        self.assertEqual(stale["old_candidate_admission"], "stale_source_revision")
        self.assertFalse(stale["old_candidate_dispatched"])

    def test_operation_models_are_versioned_and_separate_from_dom_labels(self):
        self.assertEqual(set(ACTION_MODELS), {"reveal", "step"})
        self.assertEqual(len(ACTION_MODELS["reveal"].model_digest), 64)
        self.assertNotEqual(
            ACTION_MODELS["reveal"].model_digest,
            ACTION_MODELS["step"].model_digest,
        )



@unittest.skipIf(sync_playwright is None, "Playwright is installed by the pinned PIX workflow")
class IntegratedPredictiveInteractionTests(unittest.TestCase):
    """Run the full CLI-equivalent experiment without an outer Playwright session."""

    def test_integrated_experiment_baseline_drift_and_refinement(self):
        result = run_experiment()
        self.assertTrue(result["acceptance"]["baseline_predictions_match"])
        self.assertTrue(result["acceptance"]["injected_successor_drift_detected"])
        self.assertTrue(result["acceptance"]["localized_refinement_verified"])
        self.assertTrue(result["acceptance"]["all_effect_lifecycles_published"])
        self.assertTrue(result["acceptance"]["unsupported_operation_refused"])
        self.assertTrue(result["acceptance"]["stale_candidate_refused_without_visual_change"])
        drift = result["trials"]["drift"]
        self.assertEqual(drift["actions"][1]["prediction"]["marker_column"], 4)
        self.assertEqual(drift["actions"][1]["successor"]["marker_column"], 5)
        self.assertTrue(drift["prediction_residual"]["exact_member_coverage"])


if __name__ == "__main__":
    unittest.main()
