"""Exact binary linear-circuit representation and independent evaluators.

This module is a verification foundation, not the O(N*sqrt(log N)) circuit
construction. It represents arbitrary two-input rational linear gates, checks
their dependency order, evaluates over Q or a compatible modular ring, and
provides the conventional Walsh butterfly as a reference circuit.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from fractions import Fraction
from math import gcd
from typing import Sequence


def _fraction(value: int | Fraction) -> Fraction:
    if isinstance(value, Fraction):
        return value
    if type(value) is int:
        return Fraction(value)
    raise TypeError("circuit coefficients must be integers or Fractions")


@dataclass(frozen=True)
class LinearGate:
    """One gate computing a*wire[left] + b*wire[right]."""

    left: int
    right: int
    a: Fraction = Fraction(1)
    b: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        if type(self.left) is not int or type(self.right) is not int:
            raise TypeError("wire references must be integers")
        object.__setattr__(self, "a", _fraction(self.a))
        object.__setattr__(self, "b", _fraction(self.b))


@dataclass(frozen=True)
class LinearCircuit:
    """A topologically ordered binary linear circuit over rational scalars.

    Input wires are numbered [0, input_size). Gate i writes wire
    input_size+i. Outputs may select any available wire and apply a rational
    scalar, matching the usual linear-circuit convention.
    """

    input_size: int
    gates: tuple[LinearGate, ...]
    output_wires: tuple[int, ...]
    output_scales: tuple[Fraction, ...]

    def __post_init__(self) -> None:
        if type(self.input_size) is not int or self.input_size < 1:
            raise ValueError("input_size must be a positive integer")
        if len(self.output_wires) != len(self.output_scales):
            raise ValueError("each output wire needs exactly one output scale")
        available = self.input_size
        for index, gate in enumerate(self.gates):
            if not isinstance(gate, LinearGate):
                raise TypeError("gates must be LinearGate instances")
            if not (0 <= gate.left < available and 0 <= gate.right < available):
                raise ValueError(f"gate {index} reads a wire not yet available")
            available += 1
        for wire in self.output_wires:
            if type(wire) is not int or not 0 <= wire < available:
                raise ValueError("output references an unavailable wire")
        normalized = tuple(_fraction(x) for x in self.output_scales)
        object.__setattr__(self, "output_scales", normalized)

    def evaluate_rational(self, values: Sequence[int | Fraction]) -> tuple[Fraction, ...]:
        if len(values) != self.input_size:
            raise ValueError("input vector has the wrong length")
        wires = [_fraction(x) for x in values]
        for gate in self.gates:
            wires.append(gate.a * wires[gate.left] + gate.b * wires[gate.right])
        return tuple(scale * wires[wire]
                     for wire, scale in zip(self.output_wires, self.output_scales))

    def evaluate_modular(self, values: Sequence[int], modulus: int) -> tuple[int, ...]:
        """Evaluate in Z/modulus Z, refusing every noninvertible denominator."""
        if type(modulus) is not int or modulus < 2:
            raise ValueError("modulus must be an integer >= 2")
        if len(values) != self.input_size:
            raise ValueError("input vector has the wrong length")
        if any(type(x) is not int for x in values):
            raise TypeError("modular inputs must be integers")

        def reduce_scalar(value: Fraction) -> int:
            denominator = value.denominator
            if gcd(denominator, modulus) != 1:
                raise ValueError(
                    f"coefficient denominator {denominator} is not invertible "
                    f"modulo {modulus}"
                )
            return (value.numerator % modulus) * pow(denominator, -1, modulus) % modulus

        wires = [x % modulus for x in values]
        for gate in self.gates:
            a = reduce_scalar(gate.a)
            b = reduce_scalar(gate.b)
            wires.append((a * wires[gate.left] + b * wires[gate.right]) % modulus)
        result = []
        for wire, scale in zip(self.output_wires, self.output_scales):
            result.append(reduce_scalar(scale) * wires[wire] % modulus)
        return tuple(result)

    def to_record(self) -> dict[str, object]:
        """Serialize a canonical, digest-bound circuit artifact."""
        payload: dict[str, object] = {
            "schema": "ifs.linear-circuit.v1",
            "input_size": self.input_size,
            "gates": [
                [g.left, g.right, g.a.numerator, g.a.denominator,
                 g.b.numerator, g.b.denominator]
                for g in self.gates
            ],
            "output_wires": list(self.output_wires),
            "output_scales": [
                [scale.numerator, scale.denominator]
                for scale in self.output_scales
            ],
        }
        canonical = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return {**payload, "sha256": sha256(canonical.encode("utf-8")).hexdigest()}

    @classmethod
    def from_record(cls, record: object) -> "LinearCircuit":
        """Load only canonical, schema-valid, digest-matching artifacts."""
        if type(record) is not dict:
            raise ValueError("circuit artifact must be a JSON object")
        required = {
            "schema", "input_size", "gates", "output_wires",
            "output_scales", "sha256",
        }
        if set(record) != required:
            raise ValueError("circuit artifact has missing or unknown fields")
        if record["schema"] != "ifs.linear-circuit.v1":
            raise ValueError("unsupported circuit artifact schema")

        payload = {key: record[key] for key in required if key != "sha256"}
        canonical = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        digest = sha256(canonical.encode("utf-8")).hexdigest()
        if type(record["sha256"]) is not str or record["sha256"] != digest:
            raise ValueError("circuit artifact digest mismatch")

        def decode_fraction(value: object) -> Fraction:
            if (type(value) is not list or len(value) != 2 or
                type(value[0]) is not int or type(value[1]) is not int or
                value[1] <= 0):
                raise ValueError("invalid rational coefficient encoding")
            result = Fraction(value[0], value[1])
            if (result.numerator, result.denominator) != (value[0], value[1]):
                raise ValueError("rational coefficient encoding is not canonical")
            return result

        if type(record["input_size"]) is not int:
            raise ValueError("input_size must be an integer")
        if type(record["gates"]) is not list:
            raise ValueError("gates must be an array")
        gates = []
        for item in record["gates"]:
            if (type(item) is not list or len(item) != 6 or
                any(type(x) is not int for x in item)):
                raise ValueError("invalid gate encoding")
            left, right, an, ad, bn, bd = item
            gates.append(LinearGate(
                left, right, decode_fraction([an, ad]), decode_fraction([bn, bd])
            ))
        if (type(record["output_wires"]) is not list or
            any(type(x) is not int for x in record["output_wires"])):
            raise ValueError("output_wires must be an integer array")
        if type(record["output_scales"]) is not list:
            raise ValueError("output_scales must be an array")
        scales = tuple(decode_fraction(x) for x in record["output_scales"])
        return cls(
            record["input_size"], tuple(gates),
            tuple(record["output_wires"]), scales,
        )

    def matrix(self) -> tuple[tuple[Fraction, ...], ...]:
        """Materialize the exact matrix by evaluating standard basis vectors."""
        columns = [
            self.evaluate_rational(tuple(int(i == j) for i in range(self.input_size)))
            for j in range(self.input_size)
        ]
        return tuple(tuple(columns[j][i] for j in range(self.input_size))
                     for i in range(len(self.output_wires)))

    def computes(self, target: Sequence[Sequence[int | Fraction]]) -> bool:
        expected = tuple(tuple(_fraction(x) for x in row) for row in target)
        return self.matrix() == expected


def walsh_butterfly_circuit(bits: int, *, normalized: bool = True) -> LinearCircuit:
    """Build the standard exact WHT butterfly as a rational linear circuit.

    The result is intentionally the O(N log N) reference implementation.
    It is not the optimal-size construction from the external paper.
    """
    if type(bits) is not int or bits < 0:
        raise ValueError("bits must be a nonnegative integer")
    size = 1 << bits
    gates: list[LinearGate] = []
    wires = list(range(size))
    step = 1
    while step < size:
        next_wires = [0] * size
        for start in range(0, size, 2 * step):
            for offset in range(step):
                left = wires[start + offset]
                right = wires[start + offset + step]
                sum_wire = size + len(gates)
                gates.append(LinearGate(left, right, 1, 1))
                difference_wire = size + len(gates)
                gates.append(LinearGate(left, right, 1, -1))
                next_wires[start + offset] = sum_wire
                next_wires[start + offset + step] = difference_wire
        wires = next_wires
        step *= 2
    scale = Fraction(1, size) if normalized else Fraction(1)
    return LinearCircuit(size, tuple(gates), tuple(wires), (scale,) * size)
