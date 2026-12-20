"""Exact structural-rank and constraint-composition primitives.

This experiment extracts reusable *computational patterns* motivated by the
BSD proof architecture. It does not implement BSD mathematics or infer
number-theoretic conclusions. Exact linear claims use Fraction arithmetic;
the floating-point second-moment diagnostic is explicitly descriptive.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
from typing import Iterable, Sequence

Scalar = int | Fraction


class StructuralEvidenceError(ValueError):
    """An input violates the declared finite-dimensional evidence contract."""


def _q(value: Scalar) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise StructuralEvidenceError("exact linear algebra accepts integers and Fractions only")
    return Fraction(value)


def _matrix(rows: Sequence[Sequence[Scalar]], *, width: int | None = None) -> list[list[Fraction]]:
    if not isinstance(rows, (list, tuple)):
        raise StructuralEvidenceError("matrix must be a finite sequence of rows")
    result = []
    expected = width
    for row in rows:
        if not isinstance(row, (list, tuple)):
            raise StructuralEvidenceError("each matrix row must be a finite sequence")
        if expected is None:
            expected = len(row)
        if len(row) != expected:
            raise StructuralEvidenceError("matrix rows must have equal width")
        result.append([_q(value) for value in row])
    return result


def _rref(rows: Sequence[Sequence[Scalar]], *, width: int | None = None):
    matrix = _matrix(rows, width=width)
    if not matrix:
        return matrix, ()
    pivot_columns: list[int] = []
    pivot_row = 0
    for column in range(len(matrix[0])):
        selected = next((r for r in range(pivot_row, len(matrix))
                         if matrix[r][column] != 0), None)
        if selected is None:
            continue
        matrix[pivot_row], matrix[selected] = matrix[selected], matrix[pivot_row]
        pivot = matrix[pivot_row][column]
        matrix[pivot_row] = [value / pivot for value in matrix[pivot_row]]
        for r in range(len(matrix)):
            if r == pivot_row:
                continue
            factor = matrix[r][column]
            if factor:
                matrix[r] = [a - factor * b for a, b in zip(matrix[r], matrix[pivot_row])]
        pivot_columns.append(column)
        pivot_row += 1
        if pivot_row == len(matrix):
            break
    return matrix, tuple(pivot_columns)


def exact_rank(rows: Sequence[Sequence[Scalar]], *, width: int | None = None) -> int:
    """Return exact row rank over Q."""
    _, pivots = _rref(rows, width=width)
    return len(pivots)


def nullspace_basis(rows: Sequence[Sequence[Scalar]], *, width: int | None = None):
    """Return a deterministic basis for the right kernel over Q."""
    matrix = _matrix(rows, width=width)
    ncols = width if width is not None else (len(matrix[0]) if matrix else 0)
    reduced, pivots = _rref(matrix, width=ncols)
    free = [c for c in range(ncols) if c not in pivots]
    basis = []
    for free_col in free:
        vector = [Fraction(0) for _ in range(ncols)]
        vector[free_col] = Fraction(1)
        for row_index, pivot_col in enumerate(pivots):
            vector[pivot_col] = -reduced[row_index][free_col]
        basis.append(tuple(vector))
    return tuple(basis)


def _dot(left: Sequence[Fraction], right: Sequence[Fraction]) -> Fraction:
    return sum((a * b for a, b in zip(left, right)), Fraction(0))


@dataclass(frozen=True)
class FiltrationReport:
    width: int
    prefix_ranks: tuple[int, ...]
    innovative_indices: tuple[int, ...]
    innovation_witnesses: tuple[tuple[int, tuple[Fraction, ...]], ...]


def analyze_filtration(rows: Sequence[Sequence[Scalar]]) -> FiltrationReport:
    """Measure rank growth as constraints/observations are admitted in order.

    Each innovation witness is a right-kernel vector annihilated by all
    previously admitted rows but not by the newly admitted row.
    """
    matrix = _matrix(rows)
    width = len(matrix[0]) if matrix else 0
    admitted: list[list[Fraction]] = []
    ranks = [0]
    innovative = []
    witnesses = []
    for index, row in enumerate(matrix):
        kernel = nullspace_basis(admitted, width=width)
        witness = next((v for v in kernel if _dot(row, v) != 0), None)
        before = ranks[-1]
        admitted.append(row)
        after = exact_rank(admitted, width=width)
        if after > before:
            if after != before + 1:
                raise AssertionError("one-row admission must increase rank by at most one")
            innovative.append(index)
            if witness is None:
                raise AssertionError("rank increase lacks a right-kernel innovation witness")
            witnesses.append((index, witness))
        ranks.append(after)
    return FiltrationReport(width, tuple(ranks), tuple(innovative), tuple(witnesses))


@dataclass(frozen=True)
class ConstraintReport:
    variable_count: int
    equation_count: int
    coefficient_rank: int
    augmented_rank: int
    consistent: bool
    contradiction_witness: tuple[Fraction, ...] | None


def analyze_constraints(coefficients: Sequence[Sequence[Scalar]],
                        rhs: Sequence[Scalar]) -> ConstraintReport:
    """Check a rational linear constraint system, including global consistency."""
    if not isinstance(rhs, (list, tuple)):
        raise StructuralEvidenceError("rhs must be a finite sequence")
    matrix = _matrix(coefficients)
    if len(matrix) != len(rhs):
        raise StructuralEvidenceError("one rhs value is required per equation")
    width = len(matrix[0]) if matrix else 0
    right = [_q(value) for value in rhs]
    augmented = [row + [value] for row, value in zip(matrix, right)]
    coefficient_rank = exact_rank(matrix, width=width)
    reduced, _ = _rref(augmented, width=width + 1)
    augmented_rank = exact_rank(augmented, width=width + 1)
    contradiction = next(
        (tuple(row) for row in reduced
         if all(value == 0 for value in row[:width]) and row[width] != 0),
        None,
    )
    return ConstraintReport(
        variable_count=width,
        equation_count=len(matrix),
        coefficient_rank=coefficient_rank,
        augmented_rank=augmented_rank,
        consistent=coefficient_rank == augmented_rank,
        contradiction_witness=contradiction,
    )


@dataclass(frozen=True)
class SecondMomentReport:
    sample_count: int
    feature_count: int
    gram_trace: float
    gram_frobenius_squared: float
    participation_ratio: float
    interpretation: str = "descriptive second-moment effective rank; not an exact rank or confidence bound"


def second_moment_report(vectors: Sequence[Sequence[float]]) -> SecondMomentReport:
    """Compute trace(G)^2 / ||G||_F^2 without constructing or diagonalizing G.

    G is the sample Gram matrix. The result is a participation-ratio
    diagnostic: useful for redundancy comparisons, not a proof of rank.
    """
    if not isinstance(vectors, (list, tuple)):
        raise StructuralEvidenceError("vectors must be a finite sequence")
    if not vectors:
        return SecondMomentReport(0, 0, 0.0, 0.0, 0.0)
    width = len(vectors[0])
    if width == 0 or any(not isinstance(row, (list, tuple)) or len(row) != width for row in vectors):
        raise StructuralEvidenceError("vectors must have a shared, non-zero width")
    data = []
    for row in vectors:
        converted = []
        for value in row:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise StructuralEvidenceError("second-moment inputs must be finite real numbers")
            converted.append(float(value))
        data.append(converted)
    norms = [sum(x * x for x in row) for row in data]
    trace = sum(norms)
    frobenius_squared = 0.0
    for i, left in enumerate(data):
        for j in range(i, len(data)):
            right = data[j]
            dot = sum(a * b for a, b in zip(left, right))
            contribution = dot * dot
            frobenius_squared += contribution if i == j else 2.0 * contribution
    # The loop above counts diagonal once and off-diagonal twice.
    ratio = (trace * trace / frobenius_squared) if frobenius_squared > 0 else 0.0
    return SecondMomentReport(len(data), width, trace, frobenius_squared, ratio)


def channel_rank_profile(channels: Sequence[Sequence[Sequence[Scalar]]]) -> tuple[int, ...]:
    """Return cumulative exact rank as channel row-families are pooled."""
    pooled: list[Sequence[Scalar]] = []
    ranks = [0]
    width = None
    for channel in channels:
        if not isinstance(channel, (list, tuple)):
            raise StructuralEvidenceError("each channel must be a sequence of rows")
        for row in channel:
            if width is None:
                width = len(row)
            if len(row) != width:
                raise StructuralEvidenceError("all channel rows must share one width")
            pooled.append(row)
        ranks.append(exact_rank(pooled, width=width or 0))
    return tuple(ranks)
