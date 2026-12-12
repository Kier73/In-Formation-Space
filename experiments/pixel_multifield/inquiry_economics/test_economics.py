"""PIX-014 empirical cost calibration and policy provenance tests."""
from __future__ import annotations

from copy import deepcopy
import unittest

from experiments.pixel_multifield.inquiry_economics.economics import (
    METHODS,
    MINIMUM_SAMPLES,
    _plan_case,
    build_probe_model,
    measure_costs,
    resolve_policy,
    execute_policy,
    run_experiment,
)


def deterministic_ticks(samples: int = 9):
    durations = {
        "reveal": [100 + index * 10 for index in range(samples)],
        "step_full": [300 + index * 10 for index in range(samples)],
        "step_roi": [20 + index * 10 for index in range(samples)],
    }
    ticks = []
    cursor = 1000
    for method in METHODS:
        for duration in durations[method]:
            ticks.extend((cursor, cursor + duration))
            cursor += duration + 5
    return iter(ticks).__next__


class InquiryEconomicsTests(unittest.TestCase):
    def test_calibration_uses_exact_successful_p90_samples_and_shared_clock(self):
        report = measure_costs(
            samples=9,
            clock_ns=deterministic_ticks(),
            clock_segment_id="test-segment",
        )
        self.assertEqual(report["statistic"], "p90_ns")
        self.assertEqual(report["costs_ns"], {
            "reveal": 180,
            "step_full": 380,
            "step_roi": 100,
        })
        self.assertEqual(len(report["spans"]), 27)
        self.assertEqual(
            {(item["clock_actor_id"], item["clock_segment_id"]) for item in report["spans"]},
            {("pix014-local-measurement-host", "test-segment")},
        )
        self.assertTrue(all(
            item["outcome"] == "succeeded" and item["clock_status"] == "measured"
            for item in report["spans"]
        ))
        self.assertTrue(all(
            len(report["provenance"][method]["source_span_digests"]) == 9
            for method in METHODS
        ))

    def test_under_sampled_calibration_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "samples must be an integer"):
            measure_costs(samples=MINIMUM_SAMPLES - 1)

    def test_measured_cost_only_changes_objective_not_visual_transition_evidence(self):
        low_costs = {"reveal": 180, "step_full": 380, "step_roi": 100}
        high_costs = {"reveal": 900, "step_full": 1200, "step_roi": 750}
        _, low = build_probe_model(low_costs)
        _, high = build_probe_model(high_costs)
        low_by_id = {item["probe_id"]: item for item in low}
        high_by_id = {item["probe_id"]: item for item in high}
        for method in METHODS:
            self.assertEqual(
                low_by_id[method]["transitions"],
                high_by_id[method]["transitions"],
            )
            self.assertNotEqual(
                low_by_id[method]["observation_cost"],
                high_by_id[method]["observation_cost"],
            )

    def test_direction_policy_selects_cheapest_measured_capture(self):
        costs = {"reveal": 180, "step_full": 380, "step_roi": 100}
        plan = _plan_case("trajectory_direction", costs)
        policy = plan["frontier"][0]["policy"]
        self.assertEqual(policy["probe_id"], "reveal")
        self.assertEqual(policy["branches"][0]["child"]["probe_id"], "step_roi")
        self.assertEqual(
            plan["frontier"][0]["costs"]["expected_observation"],
            {"numerator": 280, "denominator": 1},
        )
        self.assertEqual(
            plan["frontier"][0]["costs"]["expected_intervention"],
            {"numerator": 2, "denominator": 1},
        )

    def test_blind_resolver_accepts_measured_roi_policy(self):
        costs = {"reveal": 180, "step_full": 380, "step_roi": 100}
        plan = _plan_case("trajectory_direction", costs)
        returned = execute_policy(plan, "left_present")
        self.assertEqual(
            [event["method_id"] for event in returned["events"]],
            ["reveal", "step_roi"],
        )
        resolved = resolve_policy(plan, returned["events"])
        self.assertTrue(resolved["result"])
        self.assertFalse(resolved["hidden_state_disclosed"])

    def test_tampered_cost_does_not_validate_without_source_reconstruction(self):
        calibration = measure_costs(
            samples=9,
            clock_ns=deterministic_ticks(),
            clock_segment_id="tamper-test-segment",
        )
        altered_profile = deepcopy(calibration["profile"])
        altered_profile["profiles"][0]["p90_ns"] += 1
        from empirical_probe_costs import EmpiricalProbeCostModel, ProbeCostBinding
        bindings = tuple(
            ProbeCostBinding(
                method,
                {
                    "reveal": "pixel.inquiry.reveal.full_rgb",
                    "step_full": "pixel.inquiry.step.full_rgb",
                    "step_roi": "pixel.inquiry.step.roi_rgb",
                }[method],
                calibration["clock_actor_id"],
                calibration["clock_segment_id"],
            )
            for method in METHODS
        )
        with self.assertRaises(ValueError):
            EmpiricalProbeCostModel(
                calibration["spans"],
                altered_profile,
                bindings,
                minimum_samples=MINIMUM_SAMPLES,
            )

    def test_end_to_end_cost_calibration_keeps_absent_query_unresolved(self):
        result = run_experiment(
            samples=9,
            clock_ns=deterministic_ticks(),
        )
        self.assertTrue(all(result["acceptance"].values()))
        self.assertEqual(
            result["plans"]["absent_direction"]["status"],
            "unresolved_within_depth",
        )
        self.assertEqual(
            result["selected_direction_capture"],
            "step_roi",
        )


if __name__ == "__main__":
    unittest.main()
