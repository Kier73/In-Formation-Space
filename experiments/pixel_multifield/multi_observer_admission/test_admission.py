"""PIX-012 source-pinned multimodal proposal and integration tests."""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from experiments.pixel_multifield.multi_observer_admission.admission import (
    ACCESSIBILITY_OBSERVER,
    MODEL_PRECONDITIONS,
    REQUIRED_OBSERVERS,
    ObserverReturn,
    admit_joined_proposal,
    create_observer_bundle,
    join_bundle,
)
from experiments.pixel_multifield.observed_affordances.pix011 import (
    PIX011_HTML,
    observe_interface,
)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is installed by the pinned PIX workflow")
class MultiObserverAdmissionTests(unittest.TestCase):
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
        self.observation = observe_interface(self.page)
        self.reveal = self.observation.candidate("reveal")

    def tearDown(self):
        self.context.close()

    def test_reveal_requires_both_modalities_and_versioned_model(self):
        bundle = create_observer_bundle(self.observation, self.reveal)
        joined = join_bundle(bundle, current_stamp=self.observation.stamp)
        proposal = admit_joined_proposal(self.observation, self.reveal, bundle, joined)
        self.assertTrue(joined.joined)
        self.assertEqual(set(joined.contributors), set(REQUIRED_OBSERVERS))
        self.assertTrue(proposal.admitted)
        self.assertEqual(len(proposal.action_model_digest), 64)
        self.assertEqual(len(proposal.proposal_id), 64)
        self.assertIsNotNone(proposal.prediction)

    def test_missing_observer_is_partial_not_admissible(self):
        bundle = create_observer_bundle(self.observation, self.reveal)
        joined = join_bundle(
            bundle,
            current_stamp=self.observation.stamp,
            returns=bundle.returns[:1],
        )
        proposal = admit_joined_proposal(self.observation, self.reveal, bundle, joined)
        self.assertEqual(joined.status, "partial")
        self.assertFalse(proposal.admitted)
        self.assertEqual(proposal.status, "observer_join_partial")

    def test_disabled_step_cannot_borrow_visual_precondition(self):
        step = self.observation.candidate("step")
        bundle = create_observer_bundle(self.observation, step)
        joined = join_bundle(bundle, current_stamp=self.observation.stamp)
        proposal = admit_joined_proposal(self.observation, step, bundle, joined)
        self.assertTrue(joined.joined)
        self.assertFalse(proposal.admitted)
        self.assertEqual(proposal.status, "disabled")

    def test_unmodelled_visible_control_is_not_dispatchable(self):
        external = self.observation.candidate("external_navigation")
        bundle = create_observer_bundle(self.observation, external)
        joined = join_bundle(bundle, current_stamp=self.observation.stamp)
        proposal = admit_joined_proposal(self.observation, external, bundle, joined)
        self.assertTrue(joined.joined)
        self.assertFalse(proposal.admitted)
        self.assertEqual(proposal.status, "unsupported_operation")

    def test_old_observer_returns_are_refused_after_source_advances(self):
        bundle = create_observer_bundle(self.observation, self.reveal)
        self.page.evaluate("() => window.bumpRevisionWithoutVisualChange()")
        current = observe_interface(self.page)
        joined = join_bundle(bundle, current_stamp=current.stamp)
        self.assertEqual(joined.status, "refused")
        self.assertIn("stale", joined.reason.lower())

    def test_mixed_source_revisions_are_refused(self):
        bundle = create_observer_bundle(self.observation, self.reveal)
        old_accessibility = bundle.returns[1]
        mismatched_pin = replace(
            bundle.source_pin,
            revision=bundle.source_pin.revision + 1,
        )
        changed = ObserverReturn.create(
            observer_id=old_accessibility.observer_id,
            modality=old_accessibility.modality,
            observer_contract_digest=old_accessibility.observer_contract_digest,
            source_pin=mismatched_pin,
            observation_ground=old_accessibility.observation_ground,
            intention_id=old_accessibility.intention_id,
            intention_revision=old_accessibility.intention_revision,
            observer_epoch=old_accessibility.observer_epoch,
            sequence=old_accessibility.sequence + 1,
            fields=old_accessibility.fields,
        )
        joined = join_bundle(
            bundle,
            current_stamp=self.observation.stamp,
            returns=(bundle.returns[0], changed),
        )
        self.assertEqual(joined.status, "refused")
        self.assertIn("mixed source", joined.reason)

    def test_contradictory_overlap_is_refused_not_voted_away(self):
        bundle = create_observer_bundle(self.observation, self.reveal)
        visual_value = bundle.returns[0].fields["visual.marker_visible"]
        access_fields = dict(bundle.returns[1].fields)
        access_fields["visual.marker_visible"] = not visual_value
        old = bundle.returns[1]
        contradictory = ObserverReturn.create(
            observer_id=old.observer_id,
            modality=old.modality,
            observer_contract_digest=old.observer_contract_digest,
            source_pin=old.source_pin,
            observation_ground=old.observation_ground,
            intention_id=old.intention_id,
            intention_revision=old.intention_revision,
            observer_epoch=old.observer_epoch,
            sequence=old.sequence,
            fields=access_fields,
        )
        joined = join_bundle(
            bundle,
            current_stamp=self.observation.stamp,
            returns=(bundle.returns[0], contradictory),
        )
        self.assertEqual(joined.status, "refused")
        self.assertIn("conflicting overlapping", joined.reason)

    def test_digest_tampering_invalidates_observer_return(self):
        bundle = create_observer_bundle(self.observation, self.reveal)
        tampered = replace(
            bundle.returns[0],
            fields={**bundle.returns[0].fields, "visual.marker_visible": True},
        )
        joined = join_bundle(
            bundle,
            current_stamp=self.observation.stamp,
            returns=(tampered, bundle.returns[1]),
        )
        self.assertEqual(joined.status, "refused")
        self.assertIn("invalid observer", joined.reason)

    def test_integration_runs_filevisor_join_and_action_lifecycles(self):
        # Run the integrated browser scenario in a clean interpreter. The
        # individual test methods keep a class-level Sync Playwright session;
        # nesting another Sync API manager in that process is unsupported.
        script = Path(__file__).with_name("run_experiment.py")
        env = dict(os.environ)
        repo_root = str(Path(__file__).resolve().parents[3])
        env["PYTHONPATH"] = repo_root + os.pathsep + env.get("PYTHONPATH", "")
        completed = subprocess.run(
            [sys.executable, str(script)],
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertTrue(all(result["acceptance"].values()))
        self.assertEqual(result["baseline_successors"], [True, True])
        self.assertEqual(
            result["drift_mismatches"],
            ["marker_position", "status_text"],
        )


if __name__ == "__main__":
    unittest.main()
