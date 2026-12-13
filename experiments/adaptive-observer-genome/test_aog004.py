import unittest
from aog004 import Interval, PRECISION_TIERS, THRESHOLD, classify, evaluate_plan, observe

class AOG004Tests(unittest.TestCase):
    def test_precision_cells_are_nested(self):
        for value in range(256):
            cells = [observe(value, b).interval for b in PRECISION_TIERS]
            for a, b in zip(cells, cells[1:]):
                self.assertLessEqual(a.lo, b.lo)
                self.assertGreaterEqual(a.hi, b.hi)

    def test_every_cell_contains_source(self):
        for value in range(256):
            for bits in PRECISION_TIERS:
                cell = observe(value, bits).interval
                self.assertLessEqual(cell.lo, value)
                self.assertGreaterEqual(cell.hi, value)

    def test_ambiguous_interval_does_not_guess(self):
        self.assertIsNone(classify(Interval(100, 150)))

    def test_uniform_intervals_answer(self):
        self.assertFalse(classify(Interval(0, 127)))
        self.assertTrue(classify(Interval(128, 255)))

    def test_future_transition_forces_refinement(self):
        r = evaluate_plan(100, (0, 40))
        self.assertEqual(r.precision_bits, 4)
        self.assertEqual(r.answers, (False, True))
        self.assertEqual(r.answers, r.exact_oracle_answers)

    def test_far_from_boundary_uses_coarse_tier(self):
        r = evaluate_plan(20, (0, -10, -10))
        self.assertEqual(r.precision_bits, 1)
        self.assertEqual(r.refinements, 0)

    def test_near_boundary_requires_exact_tier(self):
        r = evaluate_plan(127, (0, 1))
        self.assertEqual(r.precision_bits, 8)
        self.assertEqual(r.answers, (False, True))

    def test_exact_interval_shift_and_saturation(self):
        for value in range(256):
            for delta in (-300, -1, 0, 1, 300):
                i = observe(value, 8).interval.shift(delta)
                expected = min(255, max(0, value + delta))
                self.assertEqual((i.lo, i.hi), (expected, expected))

    def test_all_single_step_values_match_oracle(self):
        for value in range(256):
            r = evaluate_plan(value, (0,))
            self.assertEqual(r.answers, (value >= THRESHOLD,))
            self.assertEqual(r.answers, r.exact_oracle_answers)

    def test_all_two_step_plans_in_offset_corpus(self):
        for value in range(256):
            for a in (-40, -1, 0, 1, 40):
                for b in (-40, -1, 0, 1, 40):
                    r = evaluate_plan(value, (a, b))
                    self.assertEqual(r.answers, r.exact_oracle_answers)

    def test_invalid_inputs_rejected(self):
        for bad in (-1, 256, True, 1.5):
            with self.assertRaises(ValueError): observe(bad, 8)
        with self.assertRaises(ValueError): observe(10, 3)
        with self.assertRaises(ValueError): evaluate_plan(10, ())

if __name__ == "__main__":
    unittest.main()
