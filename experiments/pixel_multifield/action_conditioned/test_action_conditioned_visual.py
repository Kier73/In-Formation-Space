"""Integration tests for PIX-003 action-conditioned visual sufficiency."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from structural_vision.contracts import GroundSpec
from action_conditioned_visual import run_experiment


class ActionConditionedVisualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configured = os.environ.get("PIXEL_ACTION_OUTPUT_DIR")
        cls._temporary = None
        if configured:
            cls.output_dir = Path(configured)
        else:
            cls._temporary = tempfile.TemporaryDirectory(prefix="pixel-action-")
            cls.output_dir = Path(cls._temporary.name)
        cls.result = run_experiment(cls.output_dir)

    @classmethod
    def tearDownClass(cls):
        if cls._temporary is not None:
            cls._temporary.cleanup()

    def test_current_pixel_dom_and_accessibility_partition_has_three_classes(self):
        result = self.result
        quotient = result["intention_relative_quotients"]["current_view_only"]
        self.assertEqual(quotient["class_count"], 4)
        self.assertEqual(
            sorted(len(block) for block in quotient["partition"]),
            [1, 1, 2, 2],
        )

    def test_one_action_does_not_reveal_the_hidden_route(self):
        witness = self.result["counterexample"]
        self.assertTrue(witness["same_current_pixels_dom_accessibility"])
        self.assertTrue(witness["same_after_first_action"])
        self.assertTrue(witness["one_step_trace_signature_equal"])

    def test_two_step_continuation_reveals_the_hidden_route(self):
        witness = self.result["counterexample"]
        self.assertTrue(witness["different_after_second_action"])
        self.assertTrue(witness["two_step_trace_signature_different"])
        self.assertEqual(
            witness["distinguishing_action_sequence"],
            ["stage_click", "arrow_right"],
        )
        self.assertNotEqual(
            witness["final_red_rgba_sha256"],
            witness["final_blue_rgba_sha256"],
        )

    def test_existing_transition_congruence_checker_finds_the_aliasing_witness(self):
        check = self.result["current_partition_transition_congruence"]
        self.assertFalse(check["is_congruence"])
        self.assertGreater(check["violation_count"], 0)
        self.assertTrue(
            any(witness["action"] == "arrow_right" for witness in check["witnesses"])
        )

    def test_existing_refiner_computes_coarsest_stable_visual_partition(self):
        quotient = self.result["intention_relative_quotients"]["action_conditioned_navigation"]
        self.assertEqual(quotient["initial_class_count"], 4)
        self.assertEqual(quotient["stable_class_count"], 6)
        self.assertEqual(quotient["refinement_rounds"], 2)
        self.assertEqual(
            sorted(len(block) for block in quotient["partition"]),
            [1, 1, 1, 1, 1, 1],
        )

    def test_structural_vision_receipts_bind_both_intentions_to_same_visual_ground(self):
        evidence = self.result["structural_vision"]
        self.assertEqual(len(evidence["current_view_receipts"]), 6)
        self.assertEqual(len(evidence["navigation_receipts"]), 6)
        raw_ground = evidence["ground"]
        reconstructed = GroundSpec(
            ground_id=raw_ground["ground_id"],
            revision=raw_ground["revision"],
            language=raw_ground["language"],
            state_space=raw_ground["state_space"],
            transitions=tuple(raw_ground["transitions"]),
            invariants=tuple(raw_ground["invariants"]),
            observers=tuple(raw_ground["observers"]),
            cost_model=raw_ground["cost_model"],
            evidence=raw_ground["evidence"],
        )
        self.assertEqual(evidence["ground_digest"], reconstructed.digest)
        for state in evidence["ground"]["state_space"]["states"]:
            current = evidence["current_view_receipts"][state]
            navigation = evidence["navigation_receipts"][state]
            self.assertEqual(current["source"], navigation["source"])
            self.assertNotEqual(current["intention"], navigation["intention"])
            self.assertEqual(current["intention"]["action_alphabet"], [])
            self.assertEqual(current["intention"]["horizon"], 0)
            self.assertEqual(navigation["intention"]["action_alphabet"], ["stage_click", "arrow_right"])
            self.assertEqual(navigation["intention"]["horizon"], 2)
            self.assertTrue(current["receipt_digest"])
            self.assertTrue(navigation["receipt_digest"])

    def test_filevisor_journal_verifies_and_replays_all_action_events(self):
        journal = self.result["filevisor_journal"]
        self.assertEqual(journal["event_count"], 12)
        self.assertEqual(journal["verified_count"], 12)
        self.assertEqual(journal["replayed_count"], 12)
        self.assertEqual(journal["checkpoint"]["sequence"], 12)
        self.assertEqual(journal["checkpoint"]["schema"], "filevisor.journal-checkpoint.v1")

    def test_every_browser_transition_matches_its_declared_finite_successor(self):
        records = self.result["action_records"]
        self.assertEqual(len(records), 12)
        self.assertTrue(all(record["browser_observed_successor_matches_model"] for record in records))
        self.assertTrue(all(record["before"]["rgba_sha256"] for record in records))
        self.assertTrue(all(record["after"]["rgba_sha256"] for record in records))

    def test_evidence_is_scoped_to_the_declared_finite_fixture(self):
        result = self.result
        self.assertEqual(result["scope"], "finite-local-synthetic-browser-fixture")
        self.assertEqual(result["ground"]["state_count"], 6)
        self.assertEqual(result["ground"]["action_transition_count"], 12)
        self.assertTrue(result["interpretation"]["stable_partition_is_exact_only_for_supplied_finite_fixture"])


if __name__ == "__main__":
    unittest.main()
