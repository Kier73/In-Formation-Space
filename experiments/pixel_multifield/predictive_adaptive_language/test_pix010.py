"""PIX-010 regression tests for action-conditioned adaptive visual language."""
from __future__ import annotations

import unittest

from experiments.pixel_multifield.predictive_adaptive_language.pix010 import (
    PROFILES,
    initial_candidates,
    initial_field_token_count,
    observation_signature,
    quotient_summary,
    render_rgb,
    run_experiment,
    shortest_distinguishing_word,
    transition,
)


class PredictiveAdaptiveLanguageTests(unittest.TestCase):
    def test_hidden_candidates_have_identical_initial_rendered_pixels(self):
        frames = {
            render_rgb(state)
            for state in initial_candidates().values()
        }
        self.assertEqual(len(frames), 1)
        self.assertEqual(len(observation_signature(next(iter(initial_candidates().values())))), 64)

    def test_current_view_presence_and_trajectory_form_distinct_quotients(self):
        summaries = {
            profile.name: quotient_summary(profile)
            for profile in PROFILES
        }
        self.assertEqual(summaries["current_view"]["stable_candidate_class_count"], 1)
        self.assertEqual(summaries["presence_inspection"]["stable_candidate_class_count"], 2)
        self.assertEqual(summaries["trajectory_tracking"]["stable_candidate_class_count"], 3)

    def test_distinguishing_words_match_visual_interventions(self):
        candidates = initial_candidates()
        presence = next(p for p in PROFILES if p.name == "presence_inspection")
        trajectory = next(p for p in PROFILES if p.name == "trajectory_tracking")
        self.assertEqual(
            shortest_distinguishing_word(
                candidates["left_present"], candidates["absent_left"],
                presence.action_alphabet,
            ),
            ("reveal",),
        )
        self.assertEqual(
            shortest_distinguishing_word(
                candidates["left_present"], candidates["right_present"],
                trajectory.action_alphabet,
            ),
            ("tick", "reveal"),
        )
        self.assertIsNone(shortest_distinguishing_word(
            candidates["absent_left"], candidates["absent_right"],
            trajectory.action_alphabet,
        ))

    def test_same_initial_field_gets_intention_specific_token_boundaries(self):
        counts = {
            profile.name: initial_field_token_count(profile)
            for profile in PROFILES
        }
        self.assertEqual(len({
            item["source_frame_sha256"] for item in counts.values()
        }), 1)
        self.assertEqual({item["source_samples"] for item in counts.values()}, {64})
        token_counts = {item["adaptive_tokens"] for item in counts.values()}
        self.assertGreater(len(token_counts), 1)
        self.assertTrue(all(
            item["exact_source_unit_coverage"] for item in counts.values()
        ))
        self.assertTrue(all(
            item["adaptive_tokens"] <= item["uniform_dense_dispatches"]
            for item in counts.values()
        ))

    def test_revealed_and_motion_changed_cells_are_event_tokens(self):
        result = run_experiment()
        trajectory = result["profiles"]["trajectory_tracking"]["trace_tokenization"]
        self.assertGreater(trajectory["event_token_count"], 0)
        self.assertTrue(trajectory["exact_source_unit_coverage"])
        self.assertLess(
            trajectory["adaptive_dispatches"],
            trajectory["uniform_dense_dispatches"],
        )

    def test_integrated_report_digest_and_scope_are_present(self):
        result = run_experiment()
        self.assertEqual(
            result["schema"], "ifs.pixel-predictive-adaptive-language.v0.1"
        )
        self.assertTrue(result["assertions"]["same_initial_visual_source"])
        self.assertIn("not a claim", result["scope"].lower())


if __name__ == "__main__":
    unittest.main()
