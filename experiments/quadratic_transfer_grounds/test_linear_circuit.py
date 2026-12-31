"""Tests for exact rational circuits and safe modular specialization."""
from fractions import Fraction
import unittest

from linear_circuit import LinearCircuit, LinearGate, walsh_butterfly_circuit
from relational_ground import _walsh


def hadamard_matrix(bits):
    size = 1 << bits
    return tuple(
        tuple(Fraction(-1 if ((row & col).bit_count() & 1) else 1, size)
              for col in range(size))
        for row in range(size)
    )


class LinearCircuitTests(unittest.TestCase):
    def test_butterfly_exact_matrix(self):
        for bits in range(6):
            circuit = walsh_butterfly_circuit(bits)
            self.assertTrue(circuit.computes(hadamard_matrix(bits)))
            self.assertEqual(len(circuit.gates), (1 << bits) * bits)

    def test_modular_results_match_independent_existing_transform(self):
        for bits in range(6):
            circuit = walsh_butterfly_circuit(bits)
            size = 1 << bits
            values = tuple((17 * i * i + 5 * i + 3) for i in range(size))
            for prime in (3, 5, 7, 11, 257):
                self.assertEqual(
                    circuit.evaluate_modular(values, prime),
                    _walsh(values, prime),
                )

    def test_rational_and_modular_evaluation_agree_when_denominators_are_units(self):
        circuit = LinearCircuit(
            input_size=2,
            gates=(LinearGate(0, 1, Fraction(1, 3), Fraction(2, 3)),),
            output_wires=(2,),
            output_scales=(Fraction(3, 5),),
        )
        self.assertEqual(circuit.evaluate_rational((2, 7)), (Fraction(16, 5),))
        self.assertEqual(circuit.evaluate_modular((2, 7), 7), (6,))

    def test_noninvertible_gate_denominator_is_refused(self):
        circuit = LinearCircuit(
            input_size=2,
            gates=(LinearGate(0, 1, Fraction(1, 2), 1),),
            output_wires=(2,),
            output_scales=(Fraction(1),),
        )
        with self.assertRaisesRegex(ValueError, "not invertible"):
            circuit.evaluate_modular((1, 1), 2)

    def test_noninvertible_output_denominator_is_refused(self):
        circuit = LinearCircuit(1, (), (0,), (Fraction(1, 3),))
        with self.assertRaisesRegex(ValueError, "not invertible"):
            circuit.evaluate_modular((1,), 3)

    def test_forward_wire_reference_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "not yet available"):
            LinearCircuit(2, (LinearGate(0, 2),), (2,), (Fraction(1),))

    def test_input_and_modulus_validation(self):
        circuit = walsh_butterfly_circuit(1)
        with self.assertRaisesRegex(ValueError, "wrong length"):
            circuit.evaluate_rational((1,))
        with self.assertRaisesRegex(ValueError, "modulus"):
            circuit.evaluate_modular((1, 2), 1)


if __name__ == "__main__":
    unittest.main()
