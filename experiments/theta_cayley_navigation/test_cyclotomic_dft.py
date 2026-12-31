"""Tests for exact prime-length cyclotomic DFT circuits."""
import unittest

import numpy as np

from cyclotomic_dft import (
    CyclotomicCircuit,
    CyclotomicGate,
    CyclotomicScalar,
    dft_matrix,
    naive_dft_circuit,
)


class CyclotomicDFTTests(unittest.TestCase):
    def test_cyclotomic_relations(self):
        for prime in (3, 5, 7, 11, 13):
            zeta_4p = CyclotomicScalar.zeta_4p(prime)
            zeta_p = CyclotomicScalar.zeta_p(prime)
            imaginary = CyclotomicScalar.imaginary_unit(prime)
            one = CyclotomicScalar.one(prime)
            zero = CyclotomicScalar.zero(prime)
            self.assertEqual(zeta_4p ** (4 * prime), one)
            self.assertEqual(zeta_p ** prime, one)
            self.assertEqual(imaginary ** 2, -one)
            total = zero
            for exponent in range(prime):
                total = total + zeta_p ** exponent
            self.assertEqual(total, zero)

    def test_naive_circuit_exactly_computes_dft_matrix(self):
        for prime in (3, 5, 7, 13):
            circuit = naive_dft_circuit(prime)
            self.assertEqual(len(circuit.gates), prime * (prime - 1))
            self.assertTrue(circuit.computes(dft_matrix(prime)))

    def test_inverse_dft_round_trip_is_exact(self):
        for prime in (3, 5, 7, 13):
            forward = naive_dft_circuit(prime)
            inverse = naive_dft_circuit(prime, inverse=True, normalized=True)
            values = tuple(
                complex((i + 1) / 7, (2 * i - 3) / 11)
                for i in range(prime)
            )
            recovered = inverse.evaluate(forward.evaluate(values))
            expected = tuple(
                CyclotomicScalar.from_complex(prime, value) for value in values
            )
            self.assertEqual(recovered, expected)

    def test_exact_circuit_matches_numpy_fft(self):
        for prime in (3, 5, 7, 11, 13):
            values = np.asarray([
                complex((i * 3 + 1) / 13, (i * i - 2) / 17)
                for i in range(prime)
            ])
            exact = naive_dft_circuit(prime).evaluate(values)
            approximate = np.asarray([value.to_complex() for value in exact])
            np.testing.assert_allclose(
                approximate, np.fft.fft(values), rtol=1e-11, atol=1e-11
            )

    def test_invalid_length_and_wire_reference_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "odd prime"):
            naive_dft_circuit(9)
        p = 3
        one = CyclotomicScalar.one(p)
        with self.assertRaisesRegex(ValueError, "unavailable wire"):
            CyclotomicCircuit(p, 2, (
                CyclotomicGate(0, 2, one, one),
            ), (2,), (one,))


if __name__ == "__main__":
    unittest.main()
