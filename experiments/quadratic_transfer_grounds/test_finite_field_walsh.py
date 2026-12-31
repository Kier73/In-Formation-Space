"""Exactness and fallback tests for the finite-field lookup WHT."""
import unittest

from finite_field_walsh import walsh_mod
from relational_ground import _walsh


class LookupWalshTests(unittest.TestCase):
    def test_lookup_backend_matches_existing_reference(self):
        # N=2^16 selects four-bit lookup blocks over F_3.
        size = 1 << 16
        values = tuple((19 * i * i + 7 * i + 11) for i in range(size))
        result = walsh_mod(values, 3)
        self.assertEqual(result.backend, "lookup-table")
        self.assertEqual(result.block_bits, 2)
        self.assertEqual(result.coefficients, _walsh(values, 3))

    def test_small_vectors_and_moduli_match_reference(self):
        for bits in range(0, 10):
            size = 1 << bits
            values = tuple(13 * i * i + 3 * i + 1 for i in range(size))
            for modulus in (3, 5, 7, 9, 11, 17):
                result = walsh_mod(values, modulus)
                self.assertEqual(result.coefficients, _walsh(values, modulus))

    def test_table_budget_forces_exact_butterfly_fallback(self):
        size = 1 << 16
        values = tuple((i * 31 + 5) for i in range(size))
        result = walsh_mod(values, 3, max_table_entries=16)
        self.assertEqual(result.backend, "butterfly")
        self.assertEqual(result.lookup_table_entries, 0)
        self.assertEqual(result.coefficients, _walsh(values, 3))

    def test_input_validation(self):
        with self.assertRaisesRegex(ValueError, "odd"):
            walsh_mod((1, 2), 2)
        with self.assertRaisesRegex(ValueError, "power of two"):
            walsh_mod((1, 2, 3), 3)
        with self.assertRaisesRegex(ValueError, "integer residues"):
            walsh_mod((1, 2.0), 3)
        with self.assertRaisesRegex(ValueError, "max_table_entries"):
            walsh_mod((1, 2), 3, max_table_entries=0)


if __name__ == "__main__":
    unittest.main()
