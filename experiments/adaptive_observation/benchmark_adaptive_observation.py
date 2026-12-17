"""Deterministic synthetic benchmark for adaptive byte-window acquisition.

This benchmark compares equal-byte-budget adaptive refinement against a
fixed, evenly spaced sample. It measures boundary-adjacent window recall and
distinct observed regions. It is a controlled synthetic experiment, not a
claim about arbitrary remote files or semantic image understanding.
"""
from __future__ import annotations

import json
from typing import Iterable

from experiments.adaptive_observation.adaptive_observer import AdaptiveByteObserver


WINDOW_SIZE = 64
WINDOW_COUNT = 32
ROUND_BUDGET = 2 * WINDOW_SIZE
ETAG = '"synthetic-fixture-v1"'


def make_fixture(boundaries: Iterable[int]) -> tuple[bytes, tuple[int, ...]]:
    """Create constant-valued regions separated at window boundaries."""
    boundaries = tuple(sorted(set(boundaries)))
    if any(type(value) is not int or not 0 < value < WINDOW_COUNT for value in boundaries):
        raise ValueError("boundaries must be unique interior window indices")
    starts = (0,) + boundaries
    values = tuple(24 + 37 * index for index in range(len(starts)))
    windows = []
    region_ids = []
    for index in range(WINDOW_COUNT):
        region = sum(index >= start for start in starts) - 1
        windows.append(bytes((values[region],)) * WINDOW_SIZE)
        region_ids.append(region)
    return b"".join(windows), tuple(region_ids)


def boundary_adjacent_indices(region_ids: tuple[int, ...]) -> set[int]:
    return {
        index
        for index in range(1, len(region_ids))
        if region_ids[index] != region_ids[index - 1]
        for index in (index - 1, index)
    }


def acquire_adaptive(payload: bytes) -> tuple[int, ...]:
    observer = AdaptiveByteObserver(
        source_etag=ETAG,
        source_length=len(payload),
        window_size=WINDOW_SIZE,
    )
    for _round in range(2):
        plan = observer.plan(budget_bytes=ROUND_BUDGET)
        if not plan.selected_windows:
            break
        for index in plan.selected_windows:
            start = index * WINDOW_SIZE
            observer.record(
                plan=plan,
                index=index,
                data=payload[start:start + WINDOW_SIZE],
                response_etag=ETAG,
            )
    return tuple(item.index for item in observer.observations)


def acquire_fixed_uniform() -> tuple[int, ...]:
    """Four predetermined centre-stratified samples; no feedback between reads."""
    count = (2 * ROUND_BUDGET) // WINDOW_SIZE
    return tuple(
        ((2 * slot + 1) * WINDOW_COUNT) // (2 * count)
        for slot in range(count)
    )


def score(indices: tuple[int, ...], regions: tuple[int, ...],
          boundary_indices: set[int]) -> dict[str, object]:
    observed_regions = {regions[index] for index in indices}
    hits = set(indices).intersection(boundary_indices)
    return {
        "selected_windows": list(indices),
        "bytes_observed": len(indices) * WINDOW_SIZE,
        "distinct_regions_observed": len(observed_regions),
        "boundary_adjacent_windows_found": len(hits),
        "boundary_adjacent_windows_total": len(boundary_indices),
        "boundary_recall_ppm": (
            len(hits) * 1_000_000 // len(boundary_indices)
            if boundary_indices else 1_000_000
        ),
    }


def run_benchmark() -> dict[str, object]:
    fixtures = {
        "aligned_three_boundaries": (8, 16, 24),
        "offset_three_boundaries": (6, 17, 27),
        "narrow_middle_region": (15, 17),
        "single_late_boundary": (23,),
    }
    results = {}
    for name, boundaries in fixtures.items():
        payload, regions = make_fixture(boundaries)
        boundary_indices = boundary_adjacent_indices(regions)
        adaptive = acquire_adaptive(payload)
        fixed = acquire_fixed_uniform()
        results[name] = {
            "ground_truth_boundaries": list(boundaries),
            "adaptive": score(adaptive, regions, boundary_indices),
            "fixed_uniform": score(fixed, regions, boundary_indices),
            "equal_byte_budget": (
                len(adaptive) * WINDOW_SIZE == len(fixed) * WINDOW_SIZE
            ),
        }
    return {
        "schema": "ifs.adaptive-observation.synthetic-benchmark.v1",
        "window_size": WINDOW_SIZE,
        "window_count": WINDOW_COUNT,
        "bytes_per_strategy": 4 * WINDOW_SIZE,
        "fixtures": results,
        "claim_boundary": (
            "Synthetic deterministic comparison only; boundary recall is not "
            "semantic accuracy or a guarantee for arbitrary sources."
        ),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), sort_keys=True, indent=2))
