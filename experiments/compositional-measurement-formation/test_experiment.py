import copy
import unittest

from experiment import build_report, validate_report, STATES
from audit_report import audit_report


class DCP002Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = build_report()

    def test_current_observation_suffices_for_current_result_but_not_navigation(self):
        profile = self.report["observer_profiles"]["A"]
        self.assertTrue(profile["task_sufficiency"]["current_x"])
        self.assertFalse(profile["transition_congruent"])
        self.assertEqual(profile["transition_counterexample"]["action"], "advance")

    def test_baseline_observer_has_concrete_next_result_obstruction(self):
        witness = self.report["observer_profiles"]["A"]["task_counterexamples"]["next_x"]
        self.assertIsNotNone(witness)
        self.assertEqual(witness["shared_observation"], [0])
        self.assertNotEqual(witness["left_required_result"], witness["right_required_result"])

    def test_minimum_measurement_for_next_x_is_B(self):
        plan = self.report["intentions"]["next_x"]["plans"]["selected"]
        self.assertEqual(plan["selected_offers"], ["B"])
        self.assertEqual(plan["declared_cost_units"], 1)

    def test_mixed_intention_requires_both_B_and_C(self):
        plan = self.report["intentions"]["mixed_next"]["plans"]["selected"]
        self.assertEqual(plan["selected_offers"], ["B", "C"])
        self.assertEqual(plan["declared_cost_units"], 2)

    def test_derived_task_coordinate_is_sufficient_but_not_congruent(self):
        profile = self.report["observer_profiles"]["D_AB"]
        self.assertTrue(profile["task_sufficiency"]["next_x"])
        self.assertFalse(profile["transition_congruent"])
        self.assertTrue(self.report["composition_checks"]["D_AB_equals_next_x_for_all_states"])

    def test_joint_source_observer_AB_is_transition_congruent(self):
        profile = self.report["observer_profiles"]["AB"]
        self.assertTrue(profile["transition_congruent"])
        self.assertTrue(profile["task_sufficiency"]["next_x"])

    def test_derived_coordinate_adds_no_information_beyond_its_inputs(self):
        checks = self.report["composition_checks"]
        self.assertTrue(checks["derived_D_adds_no_distinctions_beyond_AB"])
        self.assertTrue(checks["derived_M_adds_no_distinctions_beyond_ABC"])
        self.assertEqual(self.report["observer_profiles"]["AB"]["cell_count"], 4)
        self.assertEqual(self.report["observer_profiles"]["D_AB"]["cell_count"], 2)

    def test_composition_is_associative_on_the_complete_fixture(self):
        self.assertTrue(self.report["composition_checks"]["xor_associativity_holds_for_all_states"])

    def test_wrong_composition_is_refuted_by_counterexample(self):
        self.assertTrue(self.report["composition_checks"]["wrong_xor_is_not_sufficient_for_next_x"])
        self.assertIsNotNone(self.report["observer_profiles"]["WRONG_XOR"]["task_counterexamples"]["next_x"])

    def test_measurement_plan_changes_with_intention(self):
        self.assertEqual(self.report["intentions"]["current_x"]["plans"]["selected"]["selected_offers"], [])
        self.assertEqual(self.report["intentions"]["next_x"]["plans"]["selected"]["selected_offers"], ["B"])
        self.assertEqual(self.report["intentions"]["mixed_next"]["plans"]["selected"]["selected_offers"], ["B", "C"])

    def test_independent_auditor_reconstructs_report(self):
        result = audit_report(self.report)
        self.assertTrue(result["valid"])
        self.assertEqual(result["checked_observers"], 9)

    def test_tampered_composition_is_rejected(self):
        changed = copy.deepcopy(self.report)
        changed["composition_checks"]["D_AB_equals_next_x_for_all_states"] = False
        with self.assertRaises(ValueError):
            audit_report(changed)

    def test_tampered_task_selection_is_rejected(self):
        changed = copy.deepcopy(self.report)
        changed["intentions"]["next_x"]["plans"]["selected"]["selected_offers"] = ["C"]
        with self.assertRaises(ValueError):
            validate_report(changed)

    def test_every_transition_stays_inside_declared_ground(self):
        from experiment import transition, ACTIONS
        for state in STATES:
            for action in ACTIONS:
                self.assertIn(transition(state, action), STATES)


if __name__ == "__main__":
    unittest.main()

