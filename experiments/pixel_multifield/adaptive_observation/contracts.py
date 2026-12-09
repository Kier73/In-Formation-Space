"""PIX-009 contracts for adaptive tokens, observer lanes and task sufficiency.

These records are intentionally source- and Intention-bound. The native ABI
uses the same digests and sequence identities; backend outputs never become
claims merely because a worker returned bytes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Any, Mapping, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes, digest


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(name + " must be a non-empty string")
    return value


def _sha(value: Any, name: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(ch not in "0123456789abcdef" for ch in value)
    ):
        raise ValueError(name + " must be a lowercase SHA-256 digest")
    return value


def _nonnegative_int(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(name + " must be a non-negative integer")
    return value


def _positive_int(value: Any, name: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(name + " must be a positive integer")
    return value


def _finite_unit(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + " must be a finite number in [0, 1]")
    result = float(value)
    if not math.isfinite(result) or not 0.0 <= result <= 1.0:
        raise ValueError(name + " must be a finite number in [0, 1]")
    return result


def _numeric_mapping(value: Mapping[str, Any], name: str) -> dict[str, float]:
    if not isinstance(value, Mapping):
        raise TypeError(name + " must be a mapping")
    result: dict[str, float] = {}
    for key, raw in value.items():
        _text(key, name + " key")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ValueError(name + " values must be numeric")
        number = float(raw)
        if not math.isfinite(number):
            raise ValueError(name + " values must be finite")
        result[key] = number
    return dict(sorted(result.items()))


@dataclass(frozen=True)
class ObservationUnit:
    """One source-linked patch, event, byte window, or structural fragment."""

    unit_id: str
    source_id: str
    source_revision: int
    source_revision_id: str
    ground_version: str
    intention_id: str
    intention_revision: int
    sequence: int
    frame_index: int
    modality: str
    kind: str
    evidence_ref: str
    frame_digest: str
    features: Mapping[str, float]
    position: Mapping[str, float] = field(default_factory=dict)
    event_flags: tuple[str, ...] = ()
    estimated_payload_bytes: int = 0

    def __post_init__(self) -> None:
        for name in (
            "unit_id", "source_id", "ground_version", "intention_id",
            "modality", "kind", "evidence_ref",
        ):
            _text(getattr(self, name), name)
        _nonnegative_int(self.source_revision, "source_revision")
        _nonnegative_int(self.intention_revision, "intention_revision")
        _nonnegative_int(self.sequence, "sequence")
        _nonnegative_int(self.frame_index, "frame_index")
        _sha(self.source_revision_id, "source_revision_id")
        _sha(self.frame_digest, "frame_digest")
        _nonnegative_int(self.estimated_payload_bytes, "estimated_payload_bytes")
        object.__setattr__(self, "features", _numeric_mapping(self.features, "features"))
        object.__setattr__(self, "position", _numeric_mapping(self.position, "position"))
        flags = tuple(sorted(set(self.event_flags)))
        if any(not isinstance(flag, str) or not flag for flag in flags):
            raise ValueError("event_flags must contain non-empty strings")
        object.__setattr__(self, "event_flags", flags)
        # Fail at the input boundary instead of discovering an unserializable
        # measurement after it has entered an adaptive token.
        canonical_bytes(dict(self.features))
        canonical_bytes(dict(self.position))

    @property
    def context_key(self) -> tuple[str, int, str, str, str, int]:
        return (
            self.source_id, self.source_revision, self.source_revision_id,
            self.ground_version, self.intention_id, self.intention_revision,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "pixel.observation-unit.v1",
            "unit_id": self.unit_id,
            "source_id": self.source_id,
            "source_revision": self.source_revision,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "sequence": self.sequence,
            "frame_index": self.frame_index,
            "modality": self.modality,
            "kind": self.kind,
            "evidence_ref": self.evidence_ref,
            "frame_digest": self.frame_digest,
            "features": dict(self.features),
            "position": dict(self.position),
            "event_flags": list(self.event_flags),
            "estimated_payload_bytes": self.estimated_payload_bytes,
        }


@dataclass(frozen=True)
class AdaptiveToken:
    """A coalesced region with a complete, inspectable set of source witnesses."""

    token_id: str
    token_digest: str
    source_id: str
    source_revision: int
    source_revision_id: str
    ground_version: str
    intention_id: str
    intention_revision: int
    modality: str
    token_kind: str
    frame_index: int
    first_sequence: int
    last_sequence: int
    unit_ids: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    frame_digests: tuple[str, ...]
    features: Mapping[str, float]
    position: Mapping[str, float]
    event_flags: tuple[str, ...]
    complexity: float
    novelty: float
    resolution_units: int
    estimated_bytes: int
    parent_token_id: str | None = None

    def __post_init__(self) -> None:
        _text(self.token_id, "token_id")
        _sha(self.token_digest, "token_digest")
        for name in ("source_id", "ground_version", "intention_id", "modality", "token_kind"):
            _text(getattr(self, name), name)
        _sha(self.source_revision_id, "source_revision_id")
        for name in (
            "source_revision", "intention_revision", "frame_index",
            "first_sequence", "last_sequence", "estimated_bytes",
        ):
            _nonnegative_int(getattr(self, name), name)
        if self.last_sequence < self.first_sequence:
            raise ValueError("last_sequence cannot precede first_sequence")
        unit_ids = tuple(self.unit_ids)
        evidence_refs = tuple(self.evidence_refs)
        frame_digests = tuple(self.frame_digests)
        if not unit_ids or len(unit_ids) != len(evidence_refs) or len(unit_ids) != len(frame_digests):
            raise ValueError("token source witnesses must be non-empty and aligned")
        if len(set(unit_ids)) != len(unit_ids):
            raise ValueError("token unit_ids must be unique")
        for ref in evidence_refs:
            _text(ref, "evidence_ref")
        for frame_digest in frame_digests:
            _sha(frame_digest, "frame_digest")
        if type(self.resolution_units) is not int or self.resolution_units != len(unit_ids):
            raise ValueError("resolution_units must equal the exact number of member units")
        object.__setattr__(self, "unit_ids", unit_ids)
        object.__setattr__(self, "evidence_refs", evidence_refs)
        object.__setattr__(self, "frame_digests", frame_digests)
        object.__setattr__(self, "features", _numeric_mapping(self.features, "features"))
        object.__setattr__(self, "position", _numeric_mapping(self.position, "position"))
        object.__setattr__(self, "event_flags", tuple(sorted(set(self.event_flags))))
        object.__setattr__(self, "complexity", _finite_unit(self.complexity, "complexity"))
        object.__setattr__(self, "novelty", _finite_unit(self.novelty, "novelty"))
        if self.parent_token_id is not None:
            _text(self.parent_token_id, "parent_token_id")

    def identity_body(self) -> dict[str, Any]:
        return {
            "schema": "pixel.adaptive-token-identity.v1",
            "source_id": self.source_id,
            "source_revision": self.source_revision,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "modality": self.modality,
            "token_kind": self.token_kind,
            "frame_index": self.frame_index,
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "unit_ids": list(self.unit_ids),
            "parent_token_id": self.parent_token_id,
        }

    def body(self) -> dict[str, Any]:
        return {
            "schema": "pixel.adaptive-token.v1",
            "token_id": self.token_id,
            "source_id": self.source_id,
            "source_revision": self.source_revision,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "modality": self.modality,
            "token_kind": self.token_kind,
            "frame_index": self.frame_index,
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "unit_ids": list(self.unit_ids),
            "evidence_refs": list(self.evidence_refs),
            "frame_digests": list(self.frame_digests),
            "features": dict(self.features),
            "position": dict(self.position),
            "event_flags": list(self.event_flags),
            "complexity": self.complexity,
            "novelty": self.novelty,
            "resolution_units": self.resolution_units,
            "estimated_bytes": self.estimated_bytes,
            "parent_token_id": self.parent_token_id,
        }

    def verify(self) -> bool:
        return (
            self.token_id == digest(self.identity_body())
            and self.token_digest == digest(self.body())
        )

    @property
    def context_key(self) -> tuple[str, int, str, str, str, int]:
        return (
            self.source_id, self.source_revision, self.source_revision_id,
            self.ground_version, self.intention_id, self.intention_revision,
        )


@dataclass(frozen=True)
class IntentionSpec:
    """Task-relative measurement requirements, not a global definition of truth."""

    intention_id: str
    revision: int
    ground_version: str
    required_predicates: tuple[str, ...]
    critical_predicates: tuple[str, ...] = ()
    predicate_weights: Mapping[str, float] = field(default_factory=dict)
    min_independent_witnesses: int = 1
    min_confidence_ppm: int = 700_000
    detail_threshold: float = 0.55
    max_latency_ns: int = 50_000_000

    def __post_init__(self) -> None:
        _text(self.intention_id, "intention_id")
        _text(self.ground_version, "ground_version")
        _nonnegative_int(self.revision, "revision")
        required = tuple(dict.fromkeys(self.required_predicates))
        critical = tuple(dict.fromkeys(self.critical_predicates))
        if not required:
            raise ValueError("IntentionSpec requires at least one predicate")
        if any(not isinstance(item, str) or not item for item in required + critical):
            raise ValueError("predicate names must be non-empty strings")
        if not set(critical).issubset(required):
            raise ValueError("critical_predicates must be a subset of required_predicates")
        weights = _numeric_mapping(self.predicate_weights, "predicate_weights")
        unknown = set(weights) - set(required)
        if unknown:
            raise ValueError("predicate_weights contains undeclared predicates")
        if any(weight <= 0 for weight in weights.values()):
            raise ValueError("predicate weights must be positive")
        _positive_int(self.min_independent_witnesses, "min_independent_witnesses")
        _nonnegative_int(self.min_confidence_ppm, "min_confidence_ppm")
        if self.min_confidence_ppm > 1_000_000:
            raise ValueError("min_confidence_ppm cannot exceed 1,000,000")
        object.__setattr__(self, "required_predicates", required)
        object.__setattr__(self, "critical_predicates", critical)
        object.__setattr__(self, "predicate_weights", weights)
        object.__setattr__(self, "detail_threshold", _finite_unit(self.detail_threshold, "detail_threshold"))
        _positive_int(self.max_latency_ns, "max_latency_ns")

    def witnesses_for(self, predicate: str) -> int:
        return max(
            self.min_independent_witnesses,
            2 if predicate in self.critical_predicates else 1,
        )


@dataclass(frozen=True)
class LaneSpec:
    """Measured or declared execution capability for one interchangeable lane."""

    lane_id: str
    backend: str
    modalities: tuple[str, ...]
    predicates: tuple[str, ...]
    worker_count: int = 1
    max_batch: int = 16
    queue_capacity: int = 64
    service_ns_per_unit: int = 100_000
    memory_bytes_per_unit: int = 4096
    confidence_hint_ppm: int = 800_000
    priority: int = 0
    deterministic: bool = True
    implementation_digest: str | None = None

    def __post_init__(self) -> None:
        _text(self.lane_id, "lane_id")
        if self.backend not in {"python", "native", "cuda", "remote"}:
            raise ValueError("unsupported backend kind")
        modalities = tuple(sorted(set(self.modalities)))
        predicates = tuple(sorted(set(self.predicates)))
        if not modalities or any(not item for item in modalities):
            raise ValueError("lane must declare at least one modality")
        if not predicates or any(not item for item in predicates):
            raise ValueError("lane must declare at least one predicate")
        object.__setattr__(self, "modalities", modalities)
        object.__setattr__(self, "predicates", predicates)
        for name in ("worker_count", "max_batch", "queue_capacity", "service_ns_per_unit", "memory_bytes_per_unit"):
            _positive_int(getattr(self, name), name)
        _nonnegative_int(self.confidence_hint_ppm, "confidence_hint_ppm")
        if self.confidence_hint_ppm > 1_000_000:
            raise ValueError("confidence_hint_ppm cannot exceed 1,000,000")
        if type(self.priority) is not int:
            raise ValueError("priority must be an integer")
        if type(self.deterministic) is not bool:
            raise ValueError("deterministic must be a boolean")
        if self.backend in {"native", "cuda", "remote"} and self.implementation_digest is None:
            raise ValueError("native, cuda and remote lanes require an implementation digest")
        if self.implementation_digest is not None:
            _sha(self.implementation_digest, "implementation_digest")

    @property
    def contract_digest(self) -> str:
        return digest({
            "schema": "pixel.observer-lane-contract.v1",
            "lane_id": self.lane_id,
            "backend": self.backend,
            "modalities": list(self.modalities),
            "predicates": list(self.predicates),
            "worker_count": self.worker_count,
            "max_batch": self.max_batch,
            "queue_capacity": self.queue_capacity,
            "service_ns_per_unit": self.service_ns_per_unit,
            "memory_bytes_per_unit": self.memory_bytes_per_unit,
            "confidence_hint_ppm": self.confidence_hint_ppm,
            "priority": self.priority,
            "deterministic": self.deterministic,
            "implementation_digest": self.implementation_digest,
        })


@dataclass(frozen=True)
class LaneObservation:
    """An observer result bound to one token, source revision and Intention."""

    lane_id: str
    lane_contract_digest: str
    token_id: str
    token_digest: str
    source_id: str
    source_revision: int
    source_revision_id: str
    ground_version: str
    intention_id: str
    intention_revision: int
    predicate: str
    value: Any
    confidence_ppm: int
    evidence_refs: tuple[str, ...]
    status: str = "observed"

    def __post_init__(self) -> None:
        for name in (
            "lane_id", "source_id", "ground_version", "intention_id", "predicate",
        ):
            _text(getattr(self, name), name)
        _sha(self.lane_contract_digest, "lane_contract_digest")
        _sha(self.token_digest, "token_digest")
        _sha(self.source_revision_id, "source_revision_id")
        _nonnegative_int(self.source_revision, "source_revision")
        _nonnegative_int(self.intention_revision, "intention_revision")
        _nonnegative_int(self.confidence_ppm, "confidence_ppm")
        if self.confidence_ppm > 1_000_000:
            raise ValueError("confidence_ppm cannot exceed 1,000,000")
        if self.status not in {"observed", "verified", "hypothesis", "ambiguous", "failed"}:
            raise ValueError("unsupported lane observation status")
        refs = tuple(self.evidence_refs)
        if not refs or any(not isinstance(ref, str) or not ref for ref in refs):
            raise ValueError("lane observations require source evidence references")
        object.__setattr__(self, "evidence_refs", refs)
        canonical_bytes(self.value)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "pixel.lane-observation.v1",
            "lane_id": self.lane_id,
            "lane_contract_digest": self.lane_contract_digest,
            "token_id": self.token_id,
            "token_digest": self.token_digest,
            "source_id": self.source_id,
            "source_revision": self.source_revision,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "predicate": self.predicate,
            "value": self.value,
            "confidence_ppm": self.confidence_ppm,
            "evidence_refs": list(self.evidence_refs),
            "status": self.status,
            "observation_digest": self.observation_digest,
        }

    @property
    def value_digest(self) -> str:
        return digest({"value": self.value})

    @property
    def observation_digest(self) -> str:
        return digest({
            "schema": "pixel.lane-observation.v1",
            "lane_id": self.lane_id,
            "lane_contract_digest": self.lane_contract_digest,
            "token_id": self.token_id,
            "token_digest": self.token_digest,
            "source_id": self.source_id,
            "source_revision": self.source_revision,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "predicate": self.predicate,
            "value": self.value,
            "confidence_ppm": self.confidence_ppm,
            "evidence_refs": list(self.evidence_refs),
            "status": self.status,
        })


@dataclass(frozen=True)
class SchedulerBudget:
    max_assignments: int = 256
    max_service_ns: int = 50_000_000
    max_memory_bytes: int = 16 * 1024 * 1024
    max_queue_tokens_per_lane: int = 64

    def __post_init__(self) -> None:
        for name in ("max_assignments", "max_service_ns", "max_memory_bytes", "max_queue_tokens_per_lane"):
            _positive_int(getattr(self, name), name)


@dataclass(frozen=True)
class ScheduleAssignment:
    lane_id: str
    token_id: str
    token_digest: str
    lane_contract_digest: str
    predicates: tuple[str, ...]
    priority_ppm: int
    estimated_service_ns: int
    estimated_memory_bytes: int

    def __post_init__(self) -> None:
        _text(self.lane_id, "lane_id")
        _text(self.token_id, "token_id")
        _sha(self.token_digest, "token_digest")
        _sha(self.lane_contract_digest, "lane_contract_digest")
        predicates = tuple(sorted(set(self.predicates)))
        if not predicates or any(not isinstance(item, str) or not item for item in predicates):
            raise ValueError("assignment must request at least one valid predicate")
        object.__setattr__(self, "predicates", predicates)
        _nonnegative_int(self.priority_ppm, "priority_ppm")
        _positive_int(self.estimated_service_ns, "estimated_service_ns")
        _positive_int(self.estimated_memory_bytes, "estimated_memory_bytes")

    def to_dict(self) -> dict[str, Any]:
        return {
            "lane_id": self.lane_id,
            "token_id": self.token_id,
            "token_digest": self.token_digest,
            "lane_contract_digest": self.lane_contract_digest,
            "predicates": list(self.predicates),
            "priority_ppm": self.priority_ppm,
            "estimated_service_ns": self.estimated_service_ns,
            "estimated_memory_bytes": self.estimated_memory_bytes,
        }


@dataclass(frozen=True)
class DeferredMeasurement:
    token_id: str
    token_digest: str
    predicate: str
    reason: str
    priority_ppm: int

    def __post_init__(self) -> None:
        _text(self.token_id, "token_id")
        _sha(self.token_digest, "token_digest")
        _text(self.predicate, "predicate")
        _text(self.reason, "reason")
        _nonnegative_int(self.priority_ppm, "priority_ppm")

    def to_dict(self) -> dict[str, Any]:
        return {
            "token_id": self.token_id,
            "token_digest": self.token_digest,
            "predicate": self.predicate,
            "reason": self.reason,
            "priority_ppm": self.priority_ppm,
        }


@dataclass(frozen=True)
class ScheduleDecision:
    intention_id: str
    intention_revision: int
    ground_version: str
    assignments: tuple[ScheduleAssignment, ...]
    deferred: tuple[DeferredMeasurement, ...]
    estimated_service_ns: int
    estimated_memory_bytes: int
    plan_digest: str

    def __post_init__(self) -> None:
        _text(self.intention_id, "intention_id")
        _nonnegative_int(self.intention_revision, "intention_revision")
        _text(self.ground_version, "ground_version")
        object.__setattr__(self, "assignments", tuple(self.assignments))
        object.__setattr__(self, "deferred", tuple(self.deferred))
        _nonnegative_int(self.estimated_service_ns, "estimated_service_ns")
        _nonnegative_int(self.estimated_memory_bytes, "estimated_memory_bytes")
        _sha(self.plan_digest, "plan_digest")

    def body(self) -> dict[str, Any]:
        return {
            "schema": "pixel.adaptive-schedule.v1",
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "ground_version": self.ground_version,
            "assignments": [item.to_dict() for item in self.assignments],
            "deferred": [item.to_dict() for item in self.deferred],
            "estimated_service_ns": self.estimated_service_ns,
            "estimated_memory_bytes": self.estimated_memory_bytes,
        }

    def verify(self) -> bool:
        return self.plan_digest == digest(self.body())


class SufficiencyStatus(str, Enum):
    SUFFICIENT = "sufficient"
    UNDER_OBSERVED = "under_observed"
    CONFLICT = "conflict"
    STALE = "stale"


@dataclass(frozen=True)
class SufficiencyReceipt:
    token_id: str
    token_digest: str
    source_revision_id: str
    ground_version: str
    intention_id: str
    intention_revision: int
    status: SufficiencyStatus
    covered_predicates: tuple[str, ...]
    missing_predicates: tuple[str, ...]
    conflicting_predicates: tuple[str, ...]
    witness_lanes: Mapping[str, tuple[str, ...]]
    witness_observation_digests: Mapping[str, tuple[str, ...]]
    receipt_digest: str

    def __post_init__(self) -> None:
        _text(self.token_id, "token_id")
        _sha(self.token_digest, "token_digest")
        _sha(self.source_revision_id, "source_revision_id")
        _text(self.ground_version, "ground_version")
        _text(self.intention_id, "intention_id")
        _nonnegative_int(self.intention_revision, "intention_revision")
        for name in ("covered_predicates", "missing_predicates", "conflicting_predicates"):
            values = tuple(getattr(self, name))
            if len(set(values)) != len(values) or any(not isinstance(value, str) or not value for value in values):
                raise ValueError(name + " must contain unique non-empty predicate names")
            object.__setattr__(self, name, values)
        witness_lanes = {
            key: tuple(sorted(set(value)))
            for key, value in self.witness_lanes.items()
        }
        witness_digests = {
            key: tuple(sorted(set(value)))
            for key, value in self.witness_observation_digests.items()
        }
        if set(witness_lanes) != set(witness_digests):
            raise ValueError("witness lane and observation-digest maps must cover the same predicates")
        for values in witness_digests.values():
            for value in values:
                _sha(value, "witness observation digest")
        object.__setattr__(self, "witness_lanes", witness_lanes)
        object.__setattr__(self, "witness_observation_digests", witness_digests)
        _sha(self.receipt_digest, "receipt_digest")

    def body(self) -> dict[str, Any]:
        return {
            "schema": "pixel.sufficiency-receipt.v1",
            "token_id": self.token_id,
            "token_digest": self.token_digest,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "status": self.status.value,
            "covered_predicates": list(self.covered_predicates),
            "missing_predicates": list(self.missing_predicates),
            "conflicting_predicates": list(self.conflicting_predicates),
            "witness_lanes": {
                key: list(value) for key, value in sorted(self.witness_lanes.items())
            },
            "witness_observation_digests": {
                key: list(value)
                for key, value in sorted(self.witness_observation_digests.items())
            },
        }

    def verify(self) -> bool:
        return self.receipt_digest == digest(self.body())


@dataclass(frozen=True)
class NoveltyReceipt:
    token_id: str
    stream_id: str
    sequence: int
    route: str
    residual: float | None
    surprise_ratio: float | None
    novelty_ppm: int
    settled: bool
    source_revision_id: str
    ground_version: str
    intention_id: str
    intention_revision: int

    def __post_init__(self) -> None:
        _text(self.token_id, "token_id")
        _text(self.stream_id, "stream_id")
        _nonnegative_int(self.sequence, "sequence")
        if self.route not in {"WARMUP", "ROUTINE", "INSPECT", "NOVEL"}:
            raise ValueError("unsupported novelty route")
        for name in ("residual", "surprise_ratio"):
            value = getattr(self, name)
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
                or value < 0
            ):
                raise ValueError(name + " must be None or finite and non-negative")
        if type(self.settled) is not bool:
            raise ValueError("settled must be a boolean")
        _nonnegative_int(self.novelty_ppm, "novelty_ppm")
        if self.novelty_ppm > 1_000_000:
            raise ValueError("novelty_ppm cannot exceed 1,000,000")
        _sha(self.source_revision_id, "source_revision_id")
        _text(self.ground_version, "ground_version")
        _text(self.intention_id, "intention_id")
        _nonnegative_int(self.intention_revision, "intention_revision")


__all__ = [
    "ObservationUnit", "AdaptiveToken", "IntentionSpec", "LaneSpec",
    "LaneObservation", "SchedulerBudget", "ScheduleAssignment",
    "DeferredMeasurement", "ScheduleDecision", "SufficiencyStatus",
    "SufficiencyReceipt", "NoveltyReceipt",
]
