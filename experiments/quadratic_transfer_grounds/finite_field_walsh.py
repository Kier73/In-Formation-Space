"""Finite-field Walsh-Hadamard transform using block lookup tables.

The algorithm follows Josh Alman, "Faster Walsh-Hadamard Transform and Matrix
Multiplication over Finite Fields using Lookup Tables" (SOSA 2023). For a
fixed field size q it obtains O(N log N / log log N) bit operations by
precomputing all transforms of a carefully sized small block and applying
those blocks as Kronecker factors.

This implementation is a bounded-memory backend. It falls back to the ordinary
butterfly whenever the selected table exceeds max_table_entries or the
asymptotic block size is too small. It is exact modular arithmetic, not the
O(N sqrt(log N)) rational/complex circuit from the 2026 exact-DFT result.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
from typing import Sequence

import numpy as np


@dataclass(frozen=True)
class WalshResult:
    coefficients: tuple[int, ...]
    backend: str
    block_bits: int
    lookup_table_entries: int


def _butterfly(values: Sequence[int], modulus: int) -> list[int]:
    out = [value % modulus for value in values]
    step = 1
    while step < len(out):
        for start in range(0, len(out), 2 * step):
            for offset in range(step):
                left = out[start + offset]
                right = out[start + offset + step]
                out[start + offset] = (left + right) % modulus
                out[start + offset + step] = (left - right) % modulus
        step *= 2
    return out


def _encode(values: Sequence[int], modulus: int) -> int:
    code = 0
    multiplier = 1
    for value in values:
        code += (value % modulus) * multiplier
        multiplier *= modulus
    return code


def _decode(code: int, modulus: int, width: int) -> list[int]:
    values = []
    for _ in range(width):
        code, digit = divmod(code, modulus)
        values.append(digit)
    return values


@lru_cache(maxsize=16)
def _lookup_table(modulus: int, block_bits: int) -> tuple[int, ...]:
    width = 1 << block_bits
    entries = modulus ** width
    table = [0] * entries
    for code in range(entries):
        vector = _decode(code, modulus, width)
        transformed = _butterfly(vector, modulus)
        table[code] = _encode(transformed, modulus)
    return tuple(table)


def _apply_lookup_blocks(
    values: Sequence[int], modulus: int, bits: int, block_bits: int
) -> tuple[np.ndarray, tuple[int, ...]]:
    """Apply lookup blocks to all fibers using vectorized exact integer indexing."""
    array = np.fromiter(
        (int(value) % modulus for value in values),
        dtype=np.int64,
        count=len(values),
    )
    table_sizes = set()
    start = 0
    while start < bits:
        width_bits = min(block_bits, bits - start)
        width = 1 << width_bits
        table = np.asarray(_lookup_table(modulus, width_bits), dtype=np.int64)
        table_sizes.add(len(table))
        stride = 1 << (bits - start - width_bits)
        prefix_count = 1 << start

        shaped = array.reshape(prefix_count, width, stride)
        vectors = shaped.transpose(0, 2, 1).reshape(-1, width)
        powers = np.asarray(
            [modulus ** offset for offset in range(width)], dtype=np.int64
        )
        codes = vectors @ powers
        output_codes = table[codes]
        digits = (output_codes[:, None] // powers[None, :]) % modulus
        shaped[:] = digits.reshape(prefix_count, stride, width).transpose(0, 2, 1)
        start += width_bits

    return array, tuple(sorted(table_sizes))


def walsh_mod(
    values: Sequence[int],
    modulus: int,
    *,
    max_table_entries: int = 131_072,
) -> WalshResult:
    """Compute the normalized WHT exactly over Z/modulus Z.

    The modulus must be odd so the power-of-two transform length is invertible.
    The O(N log N/log log N) theorem assumes a fixed finite field; this routine
    also computes correctly over odd composite moduli, but makes no such
    asymptotic claim there.
    """
    if type(modulus) is not int or modulus < 3 or modulus % 2 == 0:
        raise ValueError("an odd integer modulus >= 3 is required")
    if type(max_table_entries) is not int or max_table_entries < 1:
        raise ValueError("max_table_entries must be a positive integer")
    if len(values) == 0 or any(type(value) is not int for value in values):
        raise ValueError("a nonempty vector of integer residues is required")
    size = len(values)
    if size & (size - 1):
        raise ValueError("input length must be a power of two")

    bits = size.bit_length() - 1
    block_bits = 0
    if bits >= 1:
        ratio = bits / (2 * math.log2(modulus))
        if ratio >= 1:
            block_bits = math.floor(math.log2(ratio))
    while block_bits >= 2 and modulus ** (1 << block_bits) > max_table_entries:
        block_bits -= 1

    if block_bits < 2:
        transformed = _butterfly(values, modulus)
        backend = "butterfly"
        used_block_bits = 0
        table_entries = 0
    else:
        transformed, table_sizes = _apply_lookup_blocks(
            values, modulus, bits, block_bits
        )
        backend = "lookup-table"
        used_block_bits = block_bits
        table_entries = sum(table_sizes)

    inverse_size = pow(size, -1, modulus)
    normalized = tuple(int(value) * inverse_size % modulus for value in transformed)
    return WalshResult(normalized, backend, used_block_bits, table_entries)
