"""Exact cyclotomic DFT reference circuits for prime transform lengths.

For an odd prime p, this module represents Q(zeta_{4p}) exactly using the
minimal polynomial Phi_p(-x^2) = 1 - x^2 + ... + x^(2(p-1)). This contains both
the p-th root of unity used by the DFT and i, so complex binary-float inputs
can be embedded as exact rational real/imaginary parts.

The included DFT circuit is the straightforward O(p^2)-gate reference, not
Alman's O(p*sqrt(log p)) optimal-size construction. Its purpose is to provide
an exact independent oracle and a coefficient domain for future circuit
imports.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
import cmath
from math import isqrt
from typing import Sequence


@lru_cache(maxsize=128)
def _is_odd_prime(value: int) -> bool:
    if type(value) is not int or value < 3 or value % 2 == 0:
        return False
    for divisor in range(3, isqrt(value) + 1, 2):
        if value % divisor == 0:
            return False
    return True


@dataclass(frozen=True)
class CyclotomicScalar:
    """An exact element of Q(zeta_(4p)) in the power basis."""

    prime: int
    coefficients: tuple[Fraction, ...]

    def __post_init__(self) -> None:
        if not _is_odd_prime(self.prime):
            raise ValueError("cyclotomic scalar requires an odd prime")
        degree = 2 * (self.prime - 1)
        if len(self.coefficients) != degree:
            raise ValueError("coefficient vector has the wrong cyclotomic degree")
        normalized = []
        for coefficient in self.coefficients:
            if isinstance(coefficient, Fraction):
                normalized.append(coefficient)
            elif type(coefficient) is int:
                normalized.append(Fraction(coefficient))
            else:
                raise TypeError("cyclotomic coefficients must be exact rationals")
        object.__setattr__(self, "coefficients", tuple(normalized))

    @classmethod
    def zero(cls, prime: int) -> "CyclotomicScalar":
        return cls(prime, (Fraction(0),) * (2 * (prime - 1)))

    @classmethod
    def one(cls, prime: int) -> "CyclotomicScalar":
        values = [Fraction(0)] * (2 * (prime - 1))
        values[0] = Fraction(1)
        return cls(prime, tuple(values))

    @classmethod
    def from_fraction(
        cls, prime: int, value: int | Fraction
    ) -> "CyclotomicScalar":
        rational = value if isinstance(value, Fraction) else Fraction(value)
        values = [Fraction(0)] * (2 * (prime - 1))
        values[0] = rational
        return cls(prime, tuple(values))

    @classmethod
    def zeta_4p(cls, prime: int) -> "CyclotomicScalar":
        values = [Fraction(0)] * (2 * (prime - 1))
        values[1] = Fraction(1)
        return cls(prime, tuple(values))

    @classmethod
    def imaginary_unit(cls, prime: int) -> "CyclotomicScalar":
        return cls.zeta_4p(prime) ** prime

    @classmethod
    def zeta_p(cls, prime: int) -> "CyclotomicScalar":
        return cls.zeta_4p(prime) ** 4

    @classmethod
    def from_complex(
        cls, prime: int, value: complex
    ) -> "CyclotomicScalar":
        z = complex(value)
        real = Fraction.from_float(float(z.real))
        imag = Fraction.from_float(float(z.imag))
        return (
            cls.from_fraction(prime, real)
            + cls.imaginary_unit(prime) * cls.from_fraction(prime, imag)
        )

    def _coerce(self, other: object) -> "CyclotomicScalar" | NotImplemented:
        if isinstance(other, CyclotomicScalar):
            if other.prime != self.prime:
                raise ValueError("cannot mix different cyclotomic fields")
            return other
        if isinstance(other, Fraction) or type(other) is int:
            return self.from_fraction(self.prime, other)
        return NotImplemented

    def __add__(self, other: object) -> "CyclotomicScalar":
        rhs = self._coerce(other)
        if rhs is NotImplemented:
            return NotImplemented
        return CyclotomicScalar(
            self.prime,
            tuple(a + b for a, b in zip(self.coefficients, rhs.coefficients)),
        )

    def __radd__(self, other: object) -> "CyclotomicScalar":
        return self + other

    def __neg__(self) -> "CyclotomicScalar":
        return CyclotomicScalar(
            self.prime, tuple(-value for value in self.coefficients)
        )

    def __sub__(self, other: object) -> "CyclotomicScalar":
        rhs = self._coerce(other)
        if rhs is NotImplemented:
            return NotImplemented
        return self + (-rhs)

    def __rsub__(self, other: object) -> "CyclotomicScalar":
        lhs = self._coerce(other)
        if lhs is NotImplemented:
            return NotImplemented
        return lhs - self

    def __mul__(self, other: object) -> "CyclotomicScalar":
        rhs = self._coerce(other)
        if rhs is NotImplemented:
            return NotImplemented
        prime = self.prime
        degree = 2 * (prime - 1)
        raw = [Fraction(0)] * (2 * degree - 1)
        left_terms = [
            (index, value) for index, value in enumerate(self.coefficients) if value
        ]
        right_terms = [
            (index, value) for index, value in enumerate(rhs.coefficients) if value
        ]
        for i, left in left_terms:
            for j, right in right_terms:
                raw[i + j] += left * right

        # Phi_(4p)(x) = Phi_p(-x^2)
        #             = 1 - x^2 + x^4 - ... + x^(2(p-1)).
        # Thus x^degree = -sum((-1)^j * x^(2j), j=0..p-2).
        for exponent in range(len(raw) - 1, degree - 1, -1):
            coefficient = raw[exponent]
            if not coefficient:
                continue
            shift = exponent - degree
            for j in range(prime - 1):
                term = shift + 2 * j
                raw[term] -= coefficient if j % 2 == 0 else -coefficient
            raw[exponent] = Fraction(0)

        return CyclotomicScalar(prime, tuple(raw[:degree]))

    def __rmul__(self, other: object) -> "CyclotomicScalar":
        return self * other

    def __pow__(self, exponent: int) -> "CyclotomicScalar":
        if type(exponent) is not int or exponent < 0:
            raise ValueError("cyclotomic exponent must be a nonnegative integer")
        result = self.one(self.prime)
        base = self
        power = exponent
        while power:
            if power & 1:
                result = result * base
            base = base * base
            power >>= 1
        return result

    def to_complex(self) -> complex:
        root = cmath.exp(2j * cmath.pi / (4 * self.prime))
        return sum(
            float(coefficient) * (root ** exponent)
            for exponent, coefficient in enumerate(self.coefficients)
        )


def _input_scalar(value: object, prime: int) -> CyclotomicScalar:
    if isinstance(value, CyclotomicScalar):
        if value.prime != prime:
            raise ValueError("input belongs to a different cyclotomic field")
        return value
    if isinstance(value, Fraction) or type(value) is int:
        return CyclotomicScalar.from_fraction(prime, value)
    if isinstance(value, complex):
        return CyclotomicScalar.from_complex(prime, value)
    if type(value) is float:
        return CyclotomicScalar.from_fraction(prime, Fraction.from_float(value))
    raise TypeError("inputs must be integers, Fractions, floats, complex values or field elements")


@dataclass(frozen=True)
class CyclotomicGate:
    left: int
    right: int
    a: CyclotomicScalar
    b: CyclotomicScalar


@dataclass(frozen=True)
class CyclotomicCircuit:
    prime: int
    input_size: int
    gates: tuple[CyclotomicGate, ...]
    output_wires: tuple[int, ...]
    output_scales: tuple[CyclotomicScalar, ...]

    def __post_init__(self) -> None:
        if not _is_odd_prime(self.prime):
            raise ValueError("circuit requires an odd prime transform length")
        if type(self.input_size) is not int or self.input_size < 1:
            raise ValueError("input_size must be positive")
        available = self.input_size
        for index, gate in enumerate(self.gates):
            if type(gate.left) is not int or type(gate.right) is not int:
                raise TypeError("wire references must be integers")
            if not (0 <= gate.left < available and 0 <= gate.right < available):
                raise ValueError(f"gate {index} reads an unavailable wire")
            if gate.a.prime != self.prime or gate.b.prime != self.prime:
                raise ValueError("gate coefficient belongs to a different field")
            available += 1
        if len(self.output_wires) != len(self.output_scales):
            raise ValueError("each output wire requires one output scale")
        for wire, scale in zip(self.output_wires, self.output_scales):
            if type(wire) is not int or not 0 <= wire < available:
                raise ValueError("output references an unavailable wire")
            if scale.prime != self.prime:
                raise ValueError("output scale belongs to a different field")

    def evaluate(self, values: Sequence[object]) -> tuple[CyclotomicScalar, ...]:
        if len(values) != self.input_size:
            raise ValueError("input vector has the wrong length")
        wires = [_input_scalar(value, self.prime) for value in values]
        for gate in self.gates:
            wires.append(
                gate.a * wires[gate.left] + gate.b * wires[gate.right]
            )
        return tuple(
            scale * wires[wire]
            for wire, scale in zip(self.output_wires, self.output_scales)
        )

    def matrix(self) -> tuple[tuple[CyclotomicScalar, ...], ...]:
        columns = []
        for column in range(self.input_size):
            basis = [
                CyclotomicScalar.one(self.prime) if i == column
                else CyclotomicScalar.zero(self.prime)
                for i in range(self.input_size)
            ]
            columns.append(self.evaluate(basis))
        return tuple(
            tuple(columns[column][row] for column in range(self.input_size))
            for row in range(len(self.output_wires))
        )

    def computes(self, target: Sequence[Sequence[CyclotomicScalar]]) -> bool:
        return self.matrix() == tuple(tuple(row) for row in target)


def dft_matrix(
    prime: int, *, inverse: bool = False, normalized: bool = False
) -> tuple[tuple[CyclotomicScalar, ...], ...]:
    """Exact p-point DFT matrix in Q(zeta_(4p)); forward uses NumPy's sign."""
    if not _is_odd_prime(prime):
        raise ValueError("DFT length must be an odd prime")
    root = CyclotomicScalar.zeta_p(prime)
    if not inverse:
        root = root ** (prime - 1)
    scale = Fraction(1, prime) if normalized else Fraction(1)
    scalar = CyclotomicScalar.from_fraction(prime, scale)
    return tuple(
        tuple(scalar * (root ** ((row * column) % prime))
              for column in range(prime))
        for row in range(prime)
    )


def naive_dft_circuit(
    prime: int, *, inverse: bool = False, normalized: bool = False
) -> CyclotomicCircuit:
    """Build the exact O(p^2)-gate DFT reference circuit."""
    target = dft_matrix(prime, inverse=inverse, normalized=False)
    one = CyclotomicScalar.one(prime)
    output_scale = CyclotomicScalar.from_fraction(
        prime, Fraction(1, prime) if normalized else Fraction(1)
    )
    gates: list[CyclotomicGate] = []
    outputs = []
    for row in range(prime):
        accumulator = 0
        for column in range(1, prime):
            gate_index = len(gates)
            gates.append(CyclotomicGate(
                accumulator,
                column,
                one,
                target[row][column],
            ))
            accumulator = prime + gate_index
        outputs.append(accumulator)
    return CyclotomicCircuit(
        prime,
        prime,
        tuple(gates),
        tuple(outputs),
        (output_scale,) * prime,
    )
