import unittest
from fractions import Fraction

from structural_evidence import (
    StructuralEvidenceError, analyze_constraints, analyze_filtration,
    channel_rank_profile, exact_rank, nullspace_basis, second_moment_report,
)


class StructuralEvidenceTests(unittest.TestCase):
    def test_exact_rank_ignores_dependent_rows(self):
        self.assertEqual(exact_rank([[1, 2], [2, 4], [0, 1]]), 2)

    def test_filtration_exposes_independent_innovations_and_witnesses(self):
        report = analyze_filtration([[1, 0, 0], [2, 0, 0], [0, 1, 0], [1, 1, 0]])
        self.assertEqual(report.prefix_ranks, (0, 1, 1, 2, 2))
        self.assertEqual(report.innovative_indices, (0, 2))
        for index, witness in report.innovation_witnesses:
            prior = [[1, 0, 0], [2, 0, 0], [0, 1, 0], [1, 1, 0]][:index]
            self.assertTrue(all(sum(a*b for a, b in zip(row, witness)) == 0 for row in prior))
            current = [[1, 0, 0], [2, 0, 0], [0, 1, 0], [1, 1, 0]][index]
            self.assertNotEqual(sum(a*b for a, b in zip(current, witness)), 0)

    def test_right_kernel_is_exact(self):
        basis = nullspace_basis([[1, 1, 0], [0, 1, 1]])
        self.assertEqual(len(basis), 1)
        self.assertEqual(basis[0], (Fraction(1), Fraction(-1), Fraction(1)))

    def test_pairwise_consistent_constraints_can_be_globally_inconsistent(self):
        systems = [
            ([[1, 0], [0, 1]], [0, 0]),
            ([[1, 0], [1, 1]], [0, 1]),
            ([[0, 1], [1, 1]], [0, 1]),
        ]
        self.assertTrue(all(analyze_constraints(a, b).consistent for a, b in systems))
        global_report = analyze_constraints(
            [[1, 0], [0, 1], [1, 1]], [0, 0, 1]
        )
        self.assertFalse(global_report.consistent)
        self.assertEqual(global_report.coefficient_rank, 2)
        self.assertEqual(global_report.augmented_rank, 3)
        self.assertIsNotNone(global_report.contradiction_witness)

    def test_consistent_overdetermined_system(self):
        report = analyze_constraints([[1, 1], [2, 2], [1, -1]], [3, 6, 1])
        self.assertTrue(report.consistent)
        self.assertEqual(report.coefficient_rank, report.augmented_rank)

    def test_fraction_inputs_are_exact_and_float_inputs_rejected(self):
        self.assertEqual(exact_rank([[Fraction(1, 3), 1], [Fraction(2, 3), 2]]), 1)
        with self.assertRaises(StructuralEvidenceError):
            exact_rank([[0.5, 1.0]])

    def test_second_moment_detects_duplicate_vs_orthogonal_channels(self):
        redundant = second_moment_report([[1, 0], [1, 0], [1, 0]])
        diverse = second_moment_report([[1, 0], [0, 1]])
        self.assertAlmostEqual(redundant.participation_ratio, 1.0)
        self.assertAlmostEqual(diverse.participation_ratio, 2.0)
        self.assertIn("not an exact rank", diverse.interpretation)

    def test_second_moment_handles_aliased_duplicate_rows(self):
        row = [1.0, 0.0]
        report = second_moment_report([row] * 8)
        self.assertAlmostEqual(report.participation_ratio, 1.0)

    def test_second_moment_zero_and_invalid_values(self):
        self.assertEqual(second_moment_report([[0, 0], [0, 0]]).participation_ratio, 0.0)
        with self.assertRaises(StructuralEvidenceError):
            second_moment_report([[1, float("nan")]])

    def test_channel_rank_profile_measures_marginal_innovation(self):
        profile = channel_rank_profile([
            [[1, 0, 0], [0, 1, 0]],
            [[1, 1, 0], [0, 0, 1]],
            [[2, 0, 0]],
        ])
        self.assertEqual(profile, (0, 2, 3, 3))

    def test_empty_and_dimension_errors(self):
        self.assertEqual(exact_rank([]), 0)
        with self.assertRaises(StructuralEvidenceError):
            exact_rank([[1, 2], [1]])


if __name__ == "__main__":
    unittest.main()
