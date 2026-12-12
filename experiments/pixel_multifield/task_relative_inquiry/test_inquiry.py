"""PIX-013 finite Ground, intervention planning and blind-resolution tests."""
from __future__ import annotations

from copy import deepcopy
import unittest

from experiments.pixel_multifield.task_relative_inquiry.inquiry import (
    InquiryRefused,
    _apply_probe,
    build_probe_model,
    execute_measurement_host,
    make_cases,
    plan_case,
    resolve_observations,
    run_experiment,
)
from experiments.pixel_multifield.predictive_adaptive_language.pix010 import (
    initial_candidates,
    make_state_universe,
    render_rgb,
)
from intervention_attention import build_intervention_attention_frontier


class TaskRelativeInquiryTests(unittest.TestCase):
    def test_ground_reuses_exact_initial_rgb_source_across_hidden_hypotheses(self):
        frames = {render_rgb(state) for state in initial_candidates().values()}
        self.assertEqual(len(frames), 1)
        self.assertEqual(len(make_state_universe()), 64)

    def test_presence_query_is_resolved_by_reveal_only(self):
        document = plan_case(make_cases()[0])
        policy = document["frontier"][0]["policy"]
        self.assertEqual(document["status"], "complete_frontier")
        self.assertEqual(policy["probe_id"], "reveal")
        self.assertEqual(len(policy["branches"]), 2)
        self.assertTrue(all(branch["child"]["probe_id"] is None for branch in policy["branches"]))
        for hypothesis_id in make_cases()[0]["candidate_ids"]:
            returned = execute_measurement_host(document, hypothesis_id)
            resolved = resolve_observations(document, returned["events"])
            self.assertEqual(resolved["observation_count"], 1)
            self.assertEqual(
                resolved["result"],
                initial_candidates()[hypothesis_id].present,
            )

    def test_direction_query_reveals_before_step_becomes_enabled(self):
        case = make_cases()[1]
        document = plan_case(case)
        policy = document["frontier"][0]["policy"]
        self.assertEqual(document["status"], "complete_frontier")
        self.assertEqual(policy["probe_id"], "reveal")
        self.assertEqual(len(policy["branches"]), 1)
        child = policy["branches"][0]["child"]
        self.assertEqual(child["probe_id"], "step")
        for hypothesis_id in case["candidate_ids"]:
            returned = execute_measurement_host(document, hypothesis_id)
            self.assertEqual(
                [event["probe_id"] for event in returned["events"]],
                ["reveal", "step"],
            )
            self.assertTrue(
                returned["events"][1]["observation"]["accessibility"]["controls"][1]["enabled"]
            )
            resolved = resolve_observations(document, returned["events"])
            expected = initial_candidates()[hypothesis_id].direction < 0
            self.assertEqual(resolved["result"], expected)

    def test_disabled_step_is_a_noop_and_declared_inadmissible(self):
        state = initial_candidates()["left_present"]
        successor, observation = _apply_probe(state, "step")
        self.assertEqual(successor, state)
        self.assertFalse(observation["accessibility"]["controls"][1]["enabled"])
        _, probes = build_probe_model()
        step = next(probe for probe in probes if probe["probe_id"] == "step")
        row = next(
            item for key, item in step["transitions"].items()
            if key.endswith("_p1_x4_o1")
        )
        self.assertFalse(row["admissible"])

    def test_trial08_planner_skips_probe_until_every_survivor_admits_it(self):
        # The first probe preserves a hidden distinction but makes the second
        # probe admissible. The planner must retain that silent transform and
        # cannot attempt the second probe while any candidate disables it.
        plan = build_intervention_attention_frontier(
            world_states=("a0", "b0", "a1", "b1"),
            hypotheses=(
                {"hypothesis_id": "a", "initial_state": "a0", "query_value": True, "prior": "1/2"},
                {"hypothesis_id": "b", "initial_state": "b0", "query_value": False, "prior": "1/2"},
            ),
            probes=(
                {
                    "probe_id": "prepare",
                    "observation_cost": 1,
                    "transitions": {
                        "a0": {"outcome": "ready", "next_state": "a1", "intervention_cost": 1, "admissible": True},
                        "b0": {"outcome": "ready", "next_state": "b1", "intervention_cost": 1, "admissible": True},
                        "a1": {"outcome": "ready", "next_state": "a1", "intervention_cost": 0, "admissible": True},
                        "b1": {"outcome": "ready", "next_state": "b1", "intervention_cost": 0, "admissible": True},
                    },
                },
                {
                    "probe_id": "read",
                    "observation_cost": 1,
                    "transitions": {
                        "a0": {"outcome": "disabled", "next_state": "a0", "intervention_cost": 0, "admissible": False},
                        "b0": {"outcome": "disabled", "next_state": "b0", "intervention_cost": 0, "admissible": False},
                        "a1": {"outcome": "yes", "next_state": "a1", "intervention_cost": 0, "admissible": True},
                        "b1": {"outcome": "no", "next_state": "b1", "intervention_cost": 0, "admissible": True},
                    },
                },
            ),
            max_depth=2,
        )
        self.assertEqual(plan["status"], "complete_frontier")
        policy = plan["frontier"][0]["policy"]
        self.assertEqual(policy["probe_id"], "prepare")
        self.assertEqual(policy["branches"][0]["child"]["probe_id"], "read")

    def test_absent_direction_is_not_resolved_by_available_visual_probes(self):
        document = plan_case(make_cases()[2])
        self.assertEqual(document["status"], "unresolved_within_depth")
        self.assertEqual(document["frontier"], [])
        with self.assertRaises(InquiryRefused):
            execute_measurement_host(document, "absent_left")

    def test_tampered_observation_return_is_refused(self):
        document = plan_case(make_cases()[1])
        returned = execute_measurement_host(document, "left_present")
        events = deepcopy(returned["events"])
        events[0]["observation"]["visual"]["frame_sha256"] = "0" * 64
        with self.assertRaisesRegex(InquiryRefused, "digest"):
            resolve_observations(document, events)

    def test_observation_method_order_is_pinned_to_policy(self):
        document = plan_case(make_cases()[1])
        returned = execute_measurement_host(document, "left_present")
        events = deepcopy(returned["events"])
        events[0], events[1] = events[1], events[0]
        with self.assertRaises(InquiryRefused):
            resolve_observations(document, events)

    def test_inconsistent_observation_cannot_force_a_query_result(self):
        document = plan_case(make_cases()[0])
        returned = execute_measurement_host(document, "left_present")
        events = deepcopy(returned["events"])
        events[0]["outcome"] = "f" * 64
        with self.assertRaises(InquiryRefused):
            resolve_observations(document, events)

    def test_end_to_end_experiment_records_resolution_and_refusal(self):
        result = run_experiment()
        self.assertTrue(all(result["acceptance"].values()))
        self.assertEqual(result["cases"]["presence"]["status"], "complete_frontier")
        self.assertEqual(result["cases"]["trajectory_direction"]["status"], "complete_frontier")
        self.assertEqual(result["cases"]["absent_direction"]["status"], "unresolved_within_depth")


if __name__ == "__main__":
    unittest.main()
