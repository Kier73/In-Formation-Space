"""PIX-008 end-to-end structural-radiance framing and receiver benchmark."""
from __future__ import annotations

import argparse
import io
import json
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.pixel_multifield.streaming_memory.active_vision import StructuralMemory
from protocol import RadianceFrameDecoder, RadianceEmitter
from receiver import MemorySourceSink, RadianceReceiver
from observers import channel_handlers, default_observers
from experiments.pixel_multifield.streaming_memory.throughput import (
    standard_workloads,
    single_lane_ceiling,
)


def _source_payload(size: int) -> bytes:
    return bytes(((index * 37) + (index // 13) + 19) % 256 for index in range(size))


def benchmark_case(
    *,
    data_bytes: int,
    chunk_size: int,
    repetitions: int,
    transport_chunk_size: int,
) -> dict[str, Any]:
    if data_bytes < 1 or chunk_size < 1 or repetitions < 1 or transport_chunk_size < 1:
        raise ValueError("benchmark parameters must be positive")
    data = _source_payload(data_bytes)
    elapsed_samples = []
    first_projection_samples = []
    final_metrics = None
    final_wire_bytes = 0
    final_frames = 0
    final_projection_bytes = 0

    for repetition in range(repetitions):
        emitter = RadianceEmitter(
            stream_id="pixel-008-benchmark-" + str(repetition),
            source_id="synthetic-benchmark-source",
            source_revision=0,
            ground_version="radiance-ground-v1",
            intention_id="measure-structural-radiance-throughput",
            intention_revision=0,
        )
        sink = MemorySourceSink()
        memory = StructuralMemory("radiance-benchmark-" + str(repetition))
        receiver = RadianceReceiver(
            sink=sink,
            memory=memory,
            channel_handlers=channel_handlers(),
        )
        decoder = RadianceFrameDecoder()
        wire_bytes = 0
        total_frames = 0
        raw_frames = 0
        projection_bytes = 0
        start = time.perf_counter_ns()
        first_projection_ns = None

        for frame in emitter.iter_source(
            io.BytesIO(data),
            chunk_size=chunk_size,
            observers=default_observers(frame_index_stride=chunk_size),
        ):
            encoded = frame.encode()
            wire_bytes += len(encoded)
            total_frames += 1
            if frame.channel == "source.raw":
                raw_frames += 1
            else:
                projection_bytes += len(frame.payload)
            for offset in range(0, len(encoded), transport_chunk_size):
                packet = encoded[offset:offset + transport_chunk_size]
                for decoded in decoder.feed(packet):
                    receiver.ingest(decoded)
                    if (
                        first_projection_ns is None
                        and decoded.channel != "source.raw"
                        and decoded.kind != "stream-end"
                    ):
                        first_projection_ns = time.perf_counter_ns() - start

        decoder.finish()
        elapsed = time.perf_counter_ns() - start
        if first_projection_ns is None:
            raise AssertionError("radiance stream emitted no observer projection")
        first_projection_samples.append(first_projection_ns)
        if bytes(sink.data) != data:
            raise AssertionError("radiance benchmark failed byte-exact reconstruction")
        elapsed_samples.append(elapsed)
        final_metrics = {
            "receiver": receiver.metrics(),
            "structural_memory": {
                "claims": memory.claim_count,
                "episodes": memory.fact_count,
                "unique_frame_evidence_records": memory.evidence_count,
                "evidence_records_per_claim": (
                    memory.evidence_count / memory.claim_count
                    if memory.claim_count else 0.0
                ),
                "canonical_serialized_bytes": memory.payload_bytes(),
                "raw_sensory_payload_bytes": 0,
            },
            "source_sink_bytes": sink.size,
        }
        final_wire_bytes = wire_bytes
        final_frames = total_frames
        final_projection_bytes = projection_bytes

    median_ns = statistics.median(elapsed_samples)
    chunks = (data_bytes + chunk_size - 1) // chunk_size
    return {
        "chunk_size_bytes": chunk_size,
        "source_bytes": data_bytes,
        "raw_source_frames": chunks,
        "all_radiance_frames": final_frames,
        "observer_channels_per_raw_frame": 2,
        "wire_bytes": final_wire_bytes,
        "projection_payload_bytes": final_projection_bytes,
        "wire_expansion_ratio": final_wire_bytes / data_bytes,
        "median_elapsed_ns": median_ns,
        "median_time_to_first_projection_ns": statistics.median(first_projection_samples),
        "median_source_bytes_per_second": data_bytes * 1e9 / median_ns,
        "median_radiance_frames_per_second": final_frames * 1e9 / median_ns,
        "median_raw_chunks_per_second": chunks * 1e9 / median_ns,
        "median_source_bytes_per_nanosecond": data_bytes / median_ns,
        "repetitions": repetitions,
        "transport_packet_bytes": transport_chunk_size,
        "metrics": final_metrics,
        "scope": (
            "Python encode + incremental decode + exact source sink + two observer "
            "projections + shared structural claim pool; excludes disk/network/GPU "
            "I/O, source decoding, scheduler overhead, and parallel worker execution"
        ),
    }


def run_benchmark(
    *,
    data_bytes: int = 1_048_576,
    repetitions: int = 3,
    chunk_sizes: tuple[int, ...] = (256, 1024, 4096, 16384),
    transport_chunk_size: int = 2048,
) -> dict[str, Any]:
    return {
        "schema": "pixel-008-structural-radiance-benchmark.v1",
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
        },
        "analytic_pixel_rates": [
            {
                "workload": workload.name,
                "raw_pixels_per_second": workload.raw_pixels_per_second,
                "raw_source_bytes_per_second": workload.required_source_bytes_per_second,
                "one_token_per_pixel_service_budget_ns": workload.maximum_single_lane_ns_per_token,
                "patch_16x16_tokens_per_second": (
                    (workload.tokens_per_frame / 256) * workload.frames_per_second
                ),
            }
            for workload in standard_workloads()
        ],
        "serial_lane_reference": [
            single_lane_ceiling(ns, 3)
            for ns in (1, 2, 5, 10, 50, 100, 1000)
        ],
        "cases": [
            benchmark_case(
                data_bytes=data_bytes,
                chunk_size=chunk_size,
                repetitions=repetitions,
                transport_chunk_size=transport_chunk_size,
            )
            for chunk_size in chunk_sizes
        ],
        "comparison_boundary": (
            "Measured source bytes/s and radiance frames/s are local reference-"
            "implementation timings. Analytic pixel rates are workload requirements, "
            "not achieved vision throughput. The frames are data envelopes, not "
            "H.264/AV1 video frames."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-bytes", type=int, default=1_048_576)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--chunk-sizes", default="256,1024,4096,16384")
    parser.add_argument("--transport-chunk-bytes", type=int, default=2048)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        chunk_sizes = tuple(int(value) for value in args.chunk_sizes.split(","))
    except ValueError:
        parser.error("chunk-sizes must be comma-separated positive integers")
    if (
        args.data_bytes < 1 or args.repetitions < 1
        or args.transport_chunk_bytes < 1
        or not chunk_sizes or any(value < 1 for value in chunk_sizes)
    ):
        parser.error("all benchmark sizes and repetitions must be positive")
    report = run_benchmark(
        data_bytes=args.data_bytes,
        repetitions=args.repetitions,
        chunk_sizes=chunk_sizes,
        transport_chunk_size=args.transport_chunk_bytes,
    )
    output = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
