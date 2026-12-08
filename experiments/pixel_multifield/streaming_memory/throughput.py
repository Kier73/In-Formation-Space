"""Analytic throughput ceilings and service-pipeline capacity for Pixel tokens."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence


NANOSECONDS_PER_SECOND = 1_000_000_000


class ThroughputModelError(ValueError):
    """Invalid throughput, frame, or service-stage assumption."""


@dataclass(frozen=True)
class ServiceStage:
    name: str
    service_ns: float
    workers: int = 1
    calls_per_token: float = 1.0

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("stage name must be non-empty")
        if not math.isfinite(float(self.service_ns)) or self.service_ns <= 0:
            raise ValueError("service_ns must be finite and positive")
        if type(self.workers) is not int or self.workers < 1:
            raise ValueError("workers must be a positive integer")
        if not math.isfinite(float(self.calls_per_token)) or self.calls_per_token <= 0:
            raise ValueError("calls_per_token must be finite and positive")

    @property
    def capacity_tokens_per_ns(self) -> float:
        return self.workers / (self.service_ns * self.calls_per_token)


@dataclass(frozen=True)
class FrameWorkload:
    name: str
    width: int
    height: int
    frames_per_second: float
    token_patch_pixels: int = 1
    bytes_per_token: int = 3
    source_bytes_per_pixel: int = 3

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("workload name must be non-empty")
        for name, value in (
            ("width", self.width), ("height", self.height),
            ("token_patch_pixels", self.token_patch_pixels),
            ("bytes_per_token", self.bytes_per_token),
            ("source_bytes_per_pixel", self.source_bytes_per_pixel),
        ):
            if type(value) is not int or value < 1:
                raise ValueError(name + " must be a positive integer")
        if not math.isfinite(float(self.frames_per_second)) or self.frames_per_second <= 0:
            raise ValueError("frames_per_second must be finite and positive")

    @property
    def raw_pixels_per_second(self) -> int:
        return self.width * self.height * self.frames_per_second

    @property
    def tokens_per_frame(self) -> int:
        # One semantic token represents this many source pixels on average.
        return math.ceil(self.width * self.height / self.token_patch_pixels)

    @property
    def required_tokens_per_second(self) -> float:
        return self.tokens_per_frame * self.frames_per_second

    @property
    def required_tokens_per_ns(self) -> float:
        return self.required_tokens_per_second / NANOSECONDS_PER_SECOND

    @property
    def required_source_bytes_per_second(self) -> float:
        # Raw frame bytes must still be acquired, even if semantic tokenization
        # reduces the downstream interpreter work.
        return self.raw_pixels_per_second * self.source_bytes_per_pixel

    @property
    def required_token_stream_bytes_per_second(self) -> float:
        return self.required_tokens_per_second * self.bytes_per_token

    @property
    def maximum_single_lane_ns_per_token(self) -> float:
        return NANOSECONDS_PER_SECOND / self.required_tokens_per_second


def single_lane_ceiling(service_ns_per_token: float, bytes_per_token: int = 3) -> dict[str, float]:
    if not math.isfinite(float(service_ns_per_token)) or service_ns_per_token <= 0:
        raise ThroughputModelError("service_ns_per_token must be finite and positive")
    if type(bytes_per_token) is not int or bytes_per_token < 1:
        raise ThroughputModelError("bytes_per_token must be a positive integer")
    tokens_per_ns = 1.0 / service_ns_per_token
    tokens_per_second = tokens_per_ns * NANOSECONDS_PER_SECOND
    return {
        "service_ns_per_token": float(service_ns_per_token),
        "tokens_per_ns": tokens_per_ns,
        "tokens_per_second": tokens_per_second,
        "input_bytes_per_second": tokens_per_second * bytes_per_token,
    }


def pipeline_capacity(stages: Sequence[ServiceStage]) -> dict[str, Any]:
    """Steady-state throughput is the slowest stage capacity, not summed latency."""
    stages = tuple(stages)
    if not stages:
        raise ThroughputModelError("at least one service stage is required")
    capacities = [
        {
            "name": stage.name,
            "capacity_tokens_per_ns": stage.capacity_tokens_per_ns,
            "capacity_tokens_per_second": (
                stage.capacity_tokens_per_ns * NANOSECONDS_PER_SECOND
            ),
            "workers": stage.workers,
            "service_ns": stage.service_ns,
            "calls_per_token": stage.calls_per_token,
        }
        for stage in stages
    ]
    bottleneck = min(capacities, key=lambda item: item["capacity_tokens_per_ns"])
    rate = bottleneck["capacity_tokens_per_ns"]
    return {
        "tokens_per_ns": rate,
        "tokens_per_second": rate * NANOSECONDS_PER_SECOND,
        "bottleneck": bottleneck["name"],
        "stages": capacities,
    }


def workload_feasibility(
    workload: FrameWorkload,
    pipeline: dict[str, Any],
    *,
    rolling_cache_tokens: int,
) -> dict[str, Any]:
    if type(rolling_cache_tokens) is not int or rolling_cache_tokens < 1:
        raise ThroughputModelError("rolling_cache_tokens must be positive")
    rate = float(pipeline["tokens_per_second"])
    required = workload.required_tokens_per_second
    return {
        "workload": workload.name,
        "tokens_per_frame": workload.tokens_per_frame,
        "required_tokens_per_second": required,
        "pipeline_tokens_per_second": rate,
        "speedup_over_realtime": rate / required,
        "sustainable": rate >= required,
        "max_single_lane_service_ns_per_token": workload.maximum_single_lane_ns_per_token,
        "raw_source_bandwidth_bytes_per_second": workload.required_source_bytes_per_second,
        "semantic_token_stream_bytes_per_second": workload.required_token_stream_bytes_per_second,
        "rolling_cache_tokens": rolling_cache_tokens,
        "rolling_cache_time_window_seconds_at_workload_rate": (
            rolling_cache_tokens / required
        ),
        "steady_state_rule": "every stage capacity must be >= input rate; otherwise backlog grows",
    }


def standard_workloads(bytes_per_token: int = 3) -> tuple[FrameWorkload, ...]:
    return (
        FrameWorkload("1080p30", 1920, 1080, 30, 1, bytes_per_token),
        FrameWorkload("4K60", 3840, 2160, 60, 1, bytes_per_token),
        FrameWorkload("8K60", 7680, 4320, 60, 1, bytes_per_token),
    )


def illustrative_pipeline(
    *,
    ingress_ns: float,
    cache_ns: float,
    classifier_service_ns: Sequence[float],
    classifier_workers: Sequence[int],
    pool_write_ns: float,
) -> tuple[ServiceStage, ...]:
    """One full-stream specialist per configured lane; pooled memory sees K writes/token."""
    services = tuple(classifier_service_ns)
    workers = tuple(classifier_workers)
    if not services or len(services) != len(workers):
        raise ThroughputModelError("classifier service and worker arrays must align")
    stages = [
        ServiceStage("external-read/decode", ingress_ns),
        ServiceStage("rolling-cache", cache_ns),
    ]
    for index, (service, worker_count) in enumerate(zip(services, workers)):
        stages.append(ServiceStage("specialist-" + str(index), service, worker_count))
    stages.append(
        ServiceStage("shared-structural-memory-pool", pool_write_ns, 1, len(services))
    )
    return tuple(stages)
