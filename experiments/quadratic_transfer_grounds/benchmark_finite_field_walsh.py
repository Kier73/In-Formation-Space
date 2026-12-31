"""Reproducible microbenchmark for exact finite-field WHT backends.

Run from the repository root:
  python experiments/quadratic_transfer_grounds/benchmark_finite_field_walsh.py
No timing threshold is asserted; output is diagnostic JSON.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time

import numpy as np

from finite_field_walsh import _lookup_table, walsh_mod
from relational_ground import _walsh


def numpy_butterfly(values, modulus):
    array = np.fromiter(
        (int(value) % modulus for value in values),
        dtype=np.int64,
        count=len(values),
    )
    step = 1
    while step < len(array):
        view = array.reshape(-1, 2 * step)
        left = view[:, :step].copy()
        right = view[:, step:].copy()
        view[:, :step] = (left + right) % modulus
        view[:, step:] = (left - right) % modulus
        step *= 2
    inverse = pow(len(array), -1, modulus)
    return tuple(int(value) * inverse % modulus for value in array)


def timed(function, repeats):
    samples = []
    result = None
    for _ in range(repeats):
        start = time.perf_counter()
        result = function()
        samples.append(time.perf_counter() - start)
    return result, statistics.median(samples), samples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--p", type=int, default=3)
    parser.add_argument("--bits", type=int, nargs="+", default=[16, 18, 20])
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--max-table-entries", type=int, default=131072)
    args = parser.parse_args()
    if args.repeat < 1 or any(bits < 1 for bits in args.bits):
        parser.error("repeat and all bit sizes must be positive")

    reports = []
    for bits in args.bits:
        size = 1 << bits
        values = tuple((19 * i * i + 7 * i + 11) % args.p for i in range(size))
        reference, reference_median, reference_samples = timed(
            lambda: _walsh(values, args.p), args.repeat
        )

        _lookup_table.cache_clear()
        cold_start = time.perf_counter()
        lookup_result = walsh_mod(
            values, args.p, max_table_entries=args.max_table_entries
        )
        cold_seconds = time.perf_counter() - cold_start
        if lookup_result.coefficients != reference:
            raise AssertionError(f"lookup result differs from reference at 2^{bits}")

        _, lookup_median, lookup_samples = timed(
            lambda: walsh_mod(
                values, args.p, max_table_entries=args.max_table_entries
            ),
            args.repeat,
        )
        numpy_result, numpy_median, numpy_samples = timed(
            lambda: numpy_butterfly(values, args.p), args.repeat
        )
        if numpy_result != reference:
            raise AssertionError(f"NumPy butterfly differs from reference at 2^{bits}")

        reports.append({
            "modulus": args.p,
            "length": size,
            "backend": lookup_result.backend,
            "block_bits": lookup_result.block_bits,
            "lookup_table_entries": lookup_result.lookup_table_entries,
            "lookup_cold_seconds": cold_seconds,
            "lookup_warm_median_seconds": lookup_median,
            "lookup_warm_samples_seconds": lookup_samples,
            "python_butterfly_reference_median_seconds": reference_median,
            "python_butterfly_reference_samples_seconds": reference_samples,
            "numpy_butterfly_median_seconds": numpy_median,
            "numpy_butterfly_samples_seconds": numpy_samples,
            "speed_ratio_numpy_over_lookup": numpy_median / lookup_median,
            "reference_equal": True,
        })

    print(json.dumps(reports, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
