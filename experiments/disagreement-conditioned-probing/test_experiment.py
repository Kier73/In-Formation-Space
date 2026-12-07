from __future__ import annotations

import copy
import unittest
from fractions import Fraction

from experiment import build_report, validate_report
from audit_report import audit_report


def _as_fraction(value):
    return Fraction(value["numerator"], value["denominator"])


class DisagreementConditionedProbingTests(unittest.TestCase):
    def test_raw_disagreement_prefers_task_irrelevant_probe(self):
        report = build_report(target_bit=1)
        by_id = {item["probe_id"]: item for item in report["candidates"]}
        self.assertEqual(report["selection"]["raw_disagreement_winner"], "pair_bits_2_3")
        self.assertGreater(
            by_id["pair_bits_2_3"]["diagnostics"]["all_pairs_separated"],
            by_id["task_bit_1"]["diagnostics"]["all_pairs_separated"],
        )
        self.assertEqual(_as_fraction(by_id["pair_bits_2_3"]["task_value_gain"]), Fraction(0, 1))

    def test_task_directed_value_selects_small_sufficient_probe(self):
        report = build_report(target_bit=1)
        by_id = {item["probe_id"]: item for item in report["candidates"]}
        self.assertEqual(_as_fraction(report["baseline"]["task_value"]), Fraction(1, 2))
        self.assertEqual(_as_fraction(by_id["task_bit_1"]["task_value"]), Fraction(1, 1))
        self.assertEqual(_as_fraction(by_id["pair_bits_2_3"]["task_value"]), Fraction(1, 2))
        self.assertEqual(report["selection"]["task_value_per_cost_winner"], "task_bit_1")
        self.assertEqual(by_id["task_bit_1"]["diagnostics"]["task_conflict_pairs_remaining"], 0)

    def test_same_probe_changes_value_when_intention_changes(self):
        task_one = build_report(target_bit=1)
        task_two = build_report(target_bit=2)
        one = {x["probe_id"]: x for x in task_one["candidates"]}
        two = {x["probe_id"]: x for x in task_two["candidates"]}
        self.assertEqual(_as_fraction(one["task_bit_1"]["task_value"]), Fraction(1, 1))
        self.assertEqual(_as_fraction(two["task_bit_1"]["task_value"]), Fraction(1, 2))
        self.assertEqual(_as_fraction(one["pair_bits_2_3"]["task_value"]), Fraction(1, 2))
        self.assertEqual(_as_fraction(two["pair_bits_2_3"]["task_value"]), Fraction(1, 1))
        self.assertEqual(task_two["selection"]["task_value_per_cost_winner"], "pair_bits_2_3")

    def test_report_reconstructs_exactly(self):
        report = build_report()
        self.assertEqual(validate_report(report), report)
        self.assertEqual(audit_report(report), report)

    def test_tampering_is_rejected_even_when_digest_is_recomputed_by_producer(self):
        report = build_report()
        forged = copy.deepcopy(report)
        forged["candidates"][0]["task_value"] = {"numerator": 1, "denominator": 1}
        with self.assertRaises(ValueError):
            validate_report(forged)
        with self.assertRaises(ValueError):
            audit_report(forged)

    def test_policy_budget_fails_closed(self):
        with self.assertRaises(ValueError):
            build_report(max_policies=1)

    def test_bad_target_is_rejected(self):
        with self.assertRaises(ValueError):
            build_report(target_bit=3)
        with self.assertRaises(ValueError):
            build_report(target_bit=True)


if __name__ == "__main__":
    unittest.main()
