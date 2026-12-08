"""Reproducible Pixel active-vision and memory-path microbenchmark.

Comparisons are kept task-specific:
- active_vision measures one pooled multi-specialist stream;
- Structural-Vision OnlineObserver measures prediction/novelty updates;
- SummerDeltaAttention measures associative key/value writes and retrieval.
They are not interchangeable accuracy metrics.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from structural_vision.models import ObservationUnit, Provenance
from structural_vision.streaming import OnlineObserver
from summer_delta_attention import SummerDeltaAttention

# Direct script execution sets sys.path[0] to this folder, not the repository
# root. Add the root before importing shared Pixel contracts.
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from experiments.pixel_multifield.affordance_replay.contracts import digest
from experiments.pixel_multifield.observer_join.join_contract import SourcePin
from active_vision import (
    ActiveVisionInterpreter,
    PixelToken,
    RollingSensoryCache,
    StructuralMemory,
    default_specialists,
)
from throughput import (
    FrameWorkload,
    ServiceStage,
    pipeline_capacity,
    single_lane_ceiling,
    standard_workloads,
    workload_feasibility,
)


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def make_tokens(count: int) -> list[PixelToken]:
    state_digest = digest({"source": "synthetic-stream", "revision": 0})
    source_pin = SourcePin("synthetic-stream", 0, state_digest)
    tokens = []
    for sequence in range(count):
        # Long stable spans punctuated by transitions and controlled motion.
        block = sequence // 64
        colour = ("red", "blue", "green")[block % 3]
        aspect = (1.6, 1.0, 0.65)[block % 3]
        x = float((sequence % 64) // 4)
        features = {
            "colour": colour,
            "aspect_ratio": aspect,
            "position_x": x,
            "occluded": bool((sequence // 17) % 2),
            "object_class": ("vehicle", "person")[block % 2],
        }
        payload = bytes((sequence % 256, (sequence * 3) % 256, (sequence * 7) % 256))
        frame_digest = digest({"sequence": sequence, "payload": payload.hex()})
        tokens.append(PixelToken(
            sequence=sequence,
            source_pin=source_pin,
            ground_version="pixel-ground-v1",
            evidence_ref="external-fixture://synthetic-stream/frame/" + str(sequence),
            frame_index=sequence,
            frame_digest=frame_digest,
            entity_id="entity-0",
            intention_id="track-and-classify",
            intention_revision=1,
            payload=payload,
            features=features,
        ))
    return tokens


def benchmark_active_vision(
    *,
    tokens_per_batch: int = 2048,
    repetitions: int = 7,
    cache_tokens: int = 32,
) -> dict[str, Any]:
    batch_times = []
    final_metrics = None
    for _ in range(repetitions):
        tokens = make_tokens(tokens_per_batch)  # upstream decode/source preparation excluded
        cache = RollingSensoryCache(cache_tokens)
        memory = StructuralMemory()
        interpreter = ActiveVisionInterpreter(
            cache=cache, memory=memory, specialists=default_specialists()
        )
        start = time.perf_counter_ns()
        for token in tokens:
            interpreter.process(token)
        elapsed = time.perf_counter_ns() - start
        batch_times.append(elapsed / tokens_per_batch)
        final_metrics = interpreter.metrics()
    median_ns = statistics.median(batch_times)
    return {
        "task": "stream token fan-out into five specialists and shared temporal structural memory",
        "execution_mode": "serial Python reference fan-out; parallel classifier capacity is analytic only",
        "tokens_per_batch": tokens_per_batch,
        "repetitions": repetitions,
        "median_ns_per_token": median_ns,
        "p95_batch_mean_ns_per_token": _percentile(batch_times, 0.95),
        "tokens_per_second_from_median": 1e9 / median_ns,
        "batch_medians_ns_per_token": batch_times,
        "metrics": final_metrics,
        "measurement_scope": (
            "Python interpreter path only; excludes external I/O, decode, browser capture, "
            "transport and durable journal/fsync"
        ),
    }


def benchmark_structural_vision(
    *,
    observations: int = 2048,
    repetitions: int = 7,
    dimension: int = 32,
) -> dict[str, Any]:
    batches = []
    last_observer = None
    for _ in range(repetitions):
        observer = OnlineObserver(
            dimension=dimension, stream_id="pixel-007-benchmark",
            min_observations=5,
        )
        units = [
            ObservationUnit(
                id="unit-" + str(index),
                modality="visual",
                kind="pixel-feature",
                features={
                    "hue_bin": float(index % 8),
                    "edge_energy": float((index * 7) % 13),
                    "occlusion": float(index % 2),
                },
                position={},
                provenance=Provenance("synthetic-stream", locator=str(index)),
            )
            for index in range(observations)
        ]
        start = time.perf_counter_ns()
        for unit in units:
            observer.observe(unit)
        elapsed = time.perf_counter_ns() - start
        batches.append(elapsed / observations)
        last_observer = observer
    median_ns = statistics.median(batches)
    # Numeric-state lower bound only: two dimension-length float traces and one
    # residual scale. Python object/tuple/runtime overhead is not included.
    numeric_state_bytes = (2 * dimension + 1) * 8
    return {
        "task": "predict-before-update stream novelty observer",
        "observations": observations,
        "repetitions": repetitions,
        "median_ns_per_observation": median_ns,
        "p95_batch_mean_ns_per_observation": _percentile(batches, 0.95),
        "observations_per_second_from_median": 1e9 / median_ns,
        "dimension": dimension,
        "numeric_state_lower_bound_bytes": numeric_state_bytes,
        "sequence": last_observer.observations_seen,
        "measurement_scope": (
            "OnlineObserver.observe call path; excludes upstream capture/encoding outside "
            "the observer and does not measure structural archive retrieval"
        ),
    }


def benchmark_sda(
    *,
    writes: int = 2048,
    queries: int = 512,
    repetitions: int = 7,
    key_dim: int = 64,
    value_dim: int = 16,
    capacity: int = 128,
) -> dict[str, Any]:
    write_batches = []
    read_batches = []
    last = None
    rng = np.random.default_rng(20261208)
    keys = rng.normal(size=(writes, key_dim))
    values = rng.normal(size=(writes, value_dim))
    query_index = np.arange(queries) % writes
    query_data = keys[query_index]
    for _ in range(repetitions):
        memory = SummerDeltaAttention(
            key_dim, value_dim, capacity=capacity, beta=0.05,
            threshold=0.75, seed=17,
        )
        start = time.perf_counter_ns()
        for key, value in zip(keys, values):
            memory.write(key, value)
        write_elapsed = time.perf_counter_ns() - start

        start = time.perf_counter_ns()
        for query in query_data:
            memory.read(query)
        read_elapsed = time.perf_counter_ns() - start
        write_batches.append(write_elapsed / writes)
        read_batches.append(read_elapsed / queries)
        last = memory
    write_median = statistics.median(write_batches)
    read_median = statistics.median(read_batches)
    # With exact archived-key queries, this is the expected fraction of this
    # finite write set represented in the bounded reservoir; query order is known.
    archived = last.archive_size
    return {
        "task": "associative key/value write and exact archived-key read",
        "writes": writes,
        "queries": queries,
        "repetitions": repetitions,
        "key_dim": key_dim,
        "value_dim": value_dim,
        "archive_capacity": capacity,
        "archive_size": archived,
        "state_and_archive_bytes": last.bytes_of_state_and_archive,
        "median_write_ns": write_median,
        "median_read_ns": read_median,
        "writes_per_second": 1e9 / write_median,
        "reads_per_second": 1e9 / read_median,
        "exact_written_key_coverage_ceiling": min(1.0, archived / writes),
        "measurement_scope": (
            "NumPy reference implementation; bounded reservoir archive; exact-key "
            "coverage is capacity-dependent, not a measure of semantic vision"
        ),
    }


def analytic_report(bytes_per_token: int = 3) -> dict[str, Any]:
    lanes = [
        single_lane_ceiling(service_ns, bytes_per_token)
        for service_ns in (1, 2, 5, 10, 20, 50, 100, 500, 1000)
    ]
    specialist_stages = (
        ServiceStage("external-stream-read", 3.0, workers=2),
        ServiceStage("cache-append-evict", 1.0, workers=1),
        ServiceStage("colour-model", 8.0, workers=4),
        ServiceStage("geometry-model", 12.0, workers=4),
        ServiceStage("motion-model", 20.0, workers=2),
        ServiceStage("occlusion-model", 6.0, workers=2),
        ServiceStage("identity-model", 18.0, workers=4),
    )
    per_claim_pool = pipeline_capacity(
        specialist_stages + (
            ServiceStage("shared-memory-pool-per-claim", 5.0, workers=1, calls_per_token=5.0),
        )
    )
    batched_pool = pipeline_capacity(
        specialist_stages + (
            ServiceStage("shared-memory-pool-batched", 10.0, workers=1, calls_per_token=1.0),
        )
    )
    workloads = standard_workloads(bytes_per_token)
    patch_workloads = {
        str(patch_pixels): [
            FrameWorkload(
                workload.name + "/" + str(patch_pixels) + "-pixel-token",
                workload.width, workload.height, workload.frames_per_second,
                token_patch_pixels=patch_pixels,
                bytes_per_token=bytes_per_token,
                source_bytes_per_pixel=3,
            )
            for workload in workloads
        ]
        for patch_pixels in (16, 64, 256, 1024)
    }
    return {
        "status": "analytic scenario; not measured hardware performance",
        "bytes_per_token": bytes_per_token,
        "single_lane_ceilings": lanes,
        "parallel_specialist_pipeline_unbatched_pool": per_claim_pool,
        "parallel_specialist_pipeline_batched_pool": batched_pool,
        "workloads": {
            "one_token_per_pixel": {
                "unbatched_pool": [
                    workload_feasibility(workload, per_claim_pool, rolling_cache_tokens=4096)
                    for workload in workloads
                ],
                "batched_pool": [
                    workload_feasibility(workload, batched_pool, rolling_cache_tokens=4096)
                    for workload in workloads
                ],
            },
            "patch_tokens": {
                patch_size_pixels: {
                    "unbatched_pool": [
                        workload_feasibility(workload, per_claim_pool, rolling_cache_tokens=4096)
                        for workload in patch_group
                    ],
                    "batched_pool": [
                        workload_feasibility(workload, batched_pool, rolling_cache_tokens=4096)
                        for workload in patch_group
                    ],
                }
                for patch_size_pixels, patch_group in patch_workloads.items()
            },
        },
        "interpretation": (
            "Per-stage service capacity constrains steady-state input rate. Independent "
            "specialists execute in parallel. Five individual pool writes per input have "
            "a different bound from one batched pool update; this is why shared-memory "
            "merge cost matters. If arrival exceeds any stage capacity, backlog grows "
            "and the stream is no longer pseudo-continuous without a loss policy."
        ),
    }


def run_benchmark(
    *,
    tokens: int = 2048,
    repetitions: int = 7,
    cache_tokens: int = 32,
) -> dict[str, Any]:
    return {
        "schema": "pixel-007-streaming-memory-benchmark.v1",
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "numpy": np.__version__,
        },
        "analytic": analytic_report(),
        "active_vision": benchmark_active_vision(
            tokens_per_batch=tokens, repetitions=repetitions,
            cache_tokens=cache_tokens,
        ),
        "structural_vision": benchmark_structural_vision(
            observations=tokens, repetitions=repetitions,
        ),
        "summer_delta_attention": benchmark_sda(
            writes=tokens, queries=min(tokens, 512), repetitions=repetitions,
        ),
        "comparison_boundary": (
            "The three measured paths answer different tasks. Their ns/op and memory "
            "figures are diagnostic, not a winner ranking or common accuracy score."
        ),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tokens", type=int, default=2048)
    parser.add_argument("--repetitions", type=int, default=7)
    parser.add_argument("--cache-tokens", type=int, default=32)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.tokens < 1 or args.repetitions < 1 or args.cache_tokens < 1:
        parser.error("tokens, repetitions, and cache-tokens must be positive")
    report = run_benchmark(
        tokens=args.tokens, repetitions=args.repetitions,
        cache_tokens=args.cache_tokens,
    )
    encoded = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")


if __name__ == "__main__":
    main()
