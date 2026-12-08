"""PIX-007 streaming active-vision memory: rolling sensory cache + pooled structure."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import math
from typing import Any, Callable, Mapping, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes, digest
from experiments.pixel_multifield.observer_join.join_contract import SourcePin


class MemoryContractError(ValueError):
    """Invalid rolling-cache token, specialist claim, or structural-memory merge."""


@dataclass(frozen=True)
class PixelToken:
    sequence: int
    source_pin: SourcePin
    evidence_ref: str
    frame_index: int
    frame_digest: str
    entity_id: str
    intention_id: str
    intention_revision: int
    payload: bytes
    features: Mapping[str, Any]

    def __post_init__(self):
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("sequence must be a non-negative integer")
        if type(self.frame_index) is not int or self.frame_index < 0:
            raise ValueError("frame_index must be a non-negative integer")
        if not isinstance(self.source_pin, SourcePin):
            raise TypeError("source_pin must be a SourcePin")
        for name in ("evidence_ref", "entity_id", "intention_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(name + " must be non-empty")
        for name in ("frame_digest",):
            value = getattr(self, name)
            if not isinstance(value, str) or len(value) != 64:
                raise ValueError(name + " must be a SHA-256 hex digest")
            if any(char not in "0123456789abcdef" for char in value):
                raise ValueError(name + " must be lowercase hexadecimal")
        if type(self.intention_revision) is not int or self.intention_revision < 0:
            raise ValueError("intention_revision must be non-negative")
        if not isinstance(self.payload, bytes):
            raise TypeError("payload must be bytes")
        if not isinstance(self.features, Mapping) or not self.features:
            raise ValueError("features must be a non-empty mapping")
        canonical_bytes(dict(self.features))


@dataclass(frozen=True)
class CacheEntry:
    sequence: int
    source_pin: SourcePin
    evidence_ref: str
    frame_index: int
    frame_digest: str
    payload: bytes
    features: Mapping[str, Any]
    feature_digest: str

    @property
    def byte_count(self) -> int:
        return len(self.payload) + len(canonical_bytes(dict(self.features)))


class RollingSensoryCache:
    """Bounded FIFO/ring semantics; source persistence remains external."""

    def __init__(self, capacity_tokens: int, *, payload_budget_bytes: int | None = None):
        if type(capacity_tokens) is not int or capacity_tokens < 1:
            raise ValueError("capacity_tokens must be a positive integer")
        if payload_budget_bytes is not None and (
            type(payload_budget_bytes) is not int or payload_budget_bytes < 1
        ):
            raise ValueError("payload_budget_bytes must be a positive integer")
        self.capacity_tokens = capacity_tokens
        self.payload_budget_bytes = payload_budget_bytes
        self._entries: OrderedDict[int, CacheEntry] = OrderedDict()
        self._payload_bytes = 0
        self.inserted = 0
        self.overwritten = 0
        self.first_sequence: int | None = None
        self.last_sequence: int | None = None

    @property
    def retained_tokens(self) -> int:
        return len(self._entries)

    @property
    def payload_bytes(self) -> int:
        return self._payload_bytes

    @property
    def oldest_sequence(self) -> int | None:
        return next(iter(self._entries), None)

    def append(self, token: PixelToken) -> CacheEntry:
        if not isinstance(token, PixelToken):
            raise TypeError("cache accepts PixelToken values only")
        if self.last_sequence is not None and token.sequence != self.last_sequence + 1:
            raise MemoryContractError("rolling cache requires contiguous token sequence")
        if self.payload_budget_bytes is not None and len(token.payload) > self.payload_budget_bytes:
            raise MemoryContractError("one token exceeds rolling-cache byte budget")
        feature_digest = digest(dict(token.features))
        entry = CacheEntry(
            token.sequence, token.source_pin, token.evidence_ref,
            token.frame_index, token.frame_digest, token.payload,
            dict(token.features), feature_digest,
        )
        if (
            self.payload_budget_bytes is not None
            and entry.byte_count > self.payload_budget_bytes
        ):
            raise MemoryContractError("token metadata and payload exceed cache byte budget")
        self._entries[token.sequence] = entry
        self._payload_bytes += entry.byte_count
        self.inserted += 1
        self.last_sequence = token.sequence
        if self.first_sequence is None:
            self.first_sequence = token.sequence
        while (
            len(self._entries) > self.capacity_tokens
            or (
                self.payload_budget_bytes is not None
                and self._payload_bytes > self.payload_budget_bytes
            )
        ):
            _sequence, removed = self._entries.popitem(last=False)
            self._payload_bytes -= removed.byte_count
            self.overwritten += 1
        return entry

    def latest(self, count: int | None = None) -> tuple[CacheEntry, ...]:
        if count is None:
            return tuple(self._entries.values())
        if type(count) is not int or count < 0:
            raise ValueError("count must be a non-negative integer")
        return tuple(list(self._entries.values())[-count:]) if count else ()

    def get(self, sequence: int) -> CacheEntry | None:
        return self._entries.get(sequence)

    def metrics(self) -> dict[str, Any]:
        return {
            "capacity_tokens": self.capacity_tokens,
            "retained_tokens": self.retained_tokens,
            "payload_bytes": self.payload_bytes,
            "inserted": self.inserted,
            "overwritten": self.overwritten,
            "oldest_sequence": self.oldest_sequence,
            "last_sequence": self.last_sequence,
            "source_persistence": "external",
            "eviction_policy": "oldest-first",
        }


@dataclass(frozen=True)
class StructuralClaim:
    entity_id: str
    predicate: str
    value: Any
    frame_index: int
    source_pin: SourcePin
    evidence_ref: str
    frame_digest: str
    intention_id: str
    intention_revision: int
    specialist_id: str
    confidence: float
    modality: str
    claim_digest: str

    @staticmethod
    def _body(
        entity_id, predicate, value, frame_index, source_pin,
        evidence_ref, frame_digest, intention_id, intention_revision,
        specialist_id, confidence, modality,
    ):
        return {
            "schema": "pixel.structural-claim.v1",
            "entity_id": entity_id,
            "predicate": predicate,
            "value": value,
            "frame_index": frame_index,
            "source_pin": source_pin.to_dict(),
            "evidence_ref": evidence_ref,
            "frame_digest": frame_digest,
            "intention_id": intention_id,
            "intention_revision": intention_revision,
            "specialist_id": specialist_id,
            "confidence": confidence,
            "modality": modality,
        }

    @classmethod
    def create(
        cls,
        *,
        entity_id: str,
        predicate: str,
        value: Any,
        frame_index: int,
        source_pin: SourcePin,
        evidence_ref: str,
        frame_digest: str,
        intention_id: str,
        intention_revision: int,
        specialist_id: str,
        confidence: float,
        modality: str,
    ) -> "StructuralClaim":
        body = cls._body(
            entity_id, predicate, value, frame_index, source_pin,
            evidence_ref, frame_digest, intention_id, intention_revision,
            specialist_id, confidence, modality,
        )
        return cls(
            entity_id, predicate, value, frame_index, source_pin,
            evidence_ref, frame_digest, intention_id, intention_revision,
            specialist_id, confidence, modality, digest(body),
        )

    def verify(self) -> bool:
        if not all(isinstance(x, str) and x for x in (
            self.entity_id, self.predicate, self.evidence_ref,
            self.intention_id, self.specialist_id, self.modality,
        )):
            return False
        if type(self.frame_index) is not int or self.frame_index < 0:
            return False
        if type(self.intention_revision) is not int or self.intention_revision < 0:
            return False
        if not isinstance(self.source_pin, SourcePin):
            return False
        if not isinstance(self.confidence, (int, float)) or isinstance(self.confidence, bool):
            return False
        if not math.isfinite(float(self.confidence)) or not 0 <= self.confidence <= 1:
            return False
        if not isinstance(self.frame_digest, str) or len(self.frame_digest) != 64:
            return False
        try:
            canonical_bytes(self.value)
        except (TypeError, ValueError):
            return False
        body = self._body(
            self.entity_id, self.predicate, self.value, self.frame_index,
            self.source_pin, self.evidence_ref, self.frame_digest,
            self.intention_id, self.intention_revision, self.specialist_id,
            self.confidence, self.modality,
        )
        return self.claim_digest == digest(body)

    def to_dict(self) -> dict[str, Any]:
        return {
            **self._body(
                self.entity_id, self.predicate, self.value, self.frame_index,
                self.source_pin, self.evidence_ref, self.frame_digest,
                self.intention_id, self.intention_revision, self.specialist_id,
                self.confidence, self.modality,
            ),
            "claim_digest": self.claim_digest,
        }


@dataclass(frozen=True)
class SpecialistRule:
    """One focused decision model; no requirement that every model inspect every field."""
    specialist_id: str
    modality: str
    input_feature: str
    predicate: str
    classify: Callable[[Any, tuple[CacheEntry, ...]], Any]
    confidence: float = 1.0

    def __post_init__(self):
        for name in ("specialist_id", "modality", "input_feature", "predicate"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise ValueError(name + " must be non-empty")
        if not callable(self.classify):
            raise TypeError("classify must be callable")
        if not math.isfinite(float(self.confidence)) or not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between zero and one")


class StructuralMemory:
    """Shared structural store of claims; no raw sensory payloads are retained."""

    def __init__(self):
        self._claims: dict[str, StructuralClaim] = {}
        self._facts: dict[tuple[str, str, int], dict[str, list[str]]] = {}
        self._revision = 0

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def claim_count(self) -> int:
        return len(self._claims)

    @property
    def fact_count(self) -> int:
        return sum(len(values) for values in self._facts.values())

    @property
    def conflict_count(self) -> int:
        return sum(max(0, len(values) - 1) for values in self._facts.values())

    def ingest(self, claim: StructuralClaim) -> bool:
        if not isinstance(claim, StructuralClaim) or not claim.verify():
            raise MemoryContractError("structural claim failed verification")
        if claim.claim_digest in self._claims:
            return False
        key = (claim.entity_id, claim.predicate, claim.frame_index)
        value_key = digest(claim.value)
        values = self._facts.setdefault(key, {})
        values.setdefault(value_key, []).append(claim.claim_digest)
        self._claims[claim.claim_digest] = claim
        self._revision += 1
        return True

    def facts(self) -> tuple[dict[str, Any], ...]:
        rows = []
        for (entity_id, predicate, frame_index), values in sorted(self._facts.items()):
            for value_digest, claim_digests in sorted(values.items()):
                claim = self._claims[claim_digests[0]]
                rows.append({
                    "entity_id": entity_id,
                    "predicate": predicate,
                    "frame_index": frame_index,
                    "value": claim.value,
                    "value_digest": value_digest,
                    "supporting_claims": sorted(claim_digests),
                    "supporting_specialists": sorted({
                        self._claims[claim_id].specialist_id
                        for claim_id in claim_digests
                    }),
                    "source_pin": claim.source_pin.to_dict(),
                    "evidence_refs": sorted({
                        self._claims[claim_id].evidence_ref for claim_id in claim_digests
                    }),
                })
        return tuple(rows)

    def conflicts(self) -> tuple[dict[str, Any], ...]:
        results = []
        for (entity_id, predicate, frame_index), values in sorted(self._facts.items()):
            if len(values) < 2:
                continue
            results.append({
                "entity_id": entity_id,
                "predicate": predicate,
                "frame_index": frame_index,
                "competing_value_digests": sorted(values),
                "claim_digests": sorted(
                    claim_id for claim_ids in values.values() for claim_id in claim_ids
                ),
                "resolution": "unresolved",
            })
        return tuple(results)

    def query(self, entity_id: str, predicate: str, *, frame_index: int | None = None):
        return tuple(
            row for row in self.facts()
            if row["entity_id"] == entity_id
            and row["predicate"] == predicate
            and (frame_index is None or row["frame_index"] == frame_index)
        )

    def model_view(self) -> dict[str, Any]:
        body = {
            "schema": "pixel.structural-memory-view.v1",
            "revision": self.revision,
            "facts": list(self.facts()),
            "conflicts": list(self.conflicts()),
            "claim_count": self.claim_count,
        }
        body["model_digest"] = digest(body)
        return body

    def payload_bytes(self) -> int:
        return len(canonical_bytes({
            "claims": [claim.to_dict() for _, claim in sorted(self._claims.items())],
            "model": self.model_view(),
        }))


class ActiveVisionInterpreter:
    """Route each incoming token through selected specialists into one shared memory."""

    def __init__(
        self,
        *,
        cache: RollingSensoryCache,
        memory: StructuralMemory,
        specialists: Sequence[SpecialistRule],
    ):
        if not isinstance(cache, RollingSensoryCache):
            raise TypeError("cache must be a RollingSensoryCache")
        if not isinstance(memory, StructuralMemory):
            raise TypeError("memory must be a StructuralMemory")
        self.cache = cache
        self.memory = memory
        rules = tuple(specialists)
        self.specialists = {rule.specialist_id: rule for rule in rules}
        if not self.specialists:
            raise ValueError("at least one specialist is required")
        if len(self.specialists) != len(rules):
            raise ValueError("specialist identities must be unique")
        self._last_claim_count = 0

    def process(
        self,
        token: PixelToken,
        *,
        active_specialists: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        self.cache.append(token)
        selected = (
            tuple(sorted(self.specialists))
            if active_specialists is None
            else tuple(sorted(set(active_specialists)))
        )
        unknown = set(selected) - set(self.specialists)
        if unknown:
            raise MemoryContractError("unknown specialist: " + ",".join(sorted(unknown)))
        context = self.cache.latest()
        emitted = []
        for specialist_id in selected:
            rule = self.specialists[specialist_id]
            if rule.input_feature not in token.features:
                continue
            value = rule.classify(token.features[rule.input_feature], context)
            claim = StructuralClaim.create(
                entity_id=token.entity_id,
                predicate=rule.predicate,
                value=value,
                frame_index=token.frame_index,
                source_pin=token.source_pin,
                evidence_ref=token.evidence_ref,
                frame_digest=token.frame_digest,
                intention_id=token.intention_id,
                intention_revision=token.intention_revision,
                specialist_id=rule.specialist_id,
                confidence=rule.confidence,
                modality=rule.modality,
            )
            if self.memory.ingest(claim):
                emitted.append(claim)
        self._last_claim_count = len(emitted)
        return {
            "token_sequence": token.sequence,
            "active_specialists": list(selected),
            "claims_emitted": len(emitted),
            "memory_revision": self.memory.revision,
            "memory_digest": self.memory.model_view()["model_digest"],
        }

    def activate_for_predicates(self, predicates: Sequence[str]) -> tuple[str, ...]:
        requested = set(predicates)
        return tuple(sorted(
            rule.specialist_id for rule in self.specialists.values()
            if rule.predicate in requested
        ))

    def metrics(self) -> dict[str, Any]:
        return {
            "cache": self.cache.metrics(),
            "structural_memory": {
                "revision": self.memory.revision,
                "claims": self.memory.claim_count,
                "facts": self.memory.fact_count,
                "conflicts": self.memory.conflict_count,
                "canonical_payload_bytes": self.memory.payload_bytes(),
                "raw_sensory_payload_bytes": 0,
                "stores_external_evidence_refs": True,
            },
            "specialist_count": len(self.specialists),
        }


def default_specialists() -> tuple[SpecialistRule, ...]:
    """Small deterministic fixture; production classifiers can replace these rules."""
    return (
        SpecialistRule(
            "colour", "visual-colour", "colour", "surface.colour",
            lambda value, _cache: str(value).lower(), 0.99,
        ),
        SpecialistRule(
            "geometry", "visual-geometry", "aspect_ratio", "shape.aspect_class",
            lambda value, _cache: (
                "wide" if float(value) > 1.25 else
                "tall" if float(value) < 0.8 else "square"
            ),
            0.97,
        ),
        SpecialistRule(
            "motion", "temporal-motion", "position_x", "motion.horizontal",
            lambda value, cache: (
                "unknown" if len(cache) < 2 else
                "right" if float(value) > _previous_feature(cache, "position_x") else
                "left" if float(value) < _previous_feature(cache, "position_x") else
                "still"
            ),
            0.93,
        ),
        SpecialistRule(
            "occlusion", "visual-occlusion", "occluded", "visibility.occluded",
            lambda value, _cache: bool(value), 0.98,
        ),
        SpecialistRule(
            "identity", "visual-identity", "object_class", "entity.class",
            lambda value, _cache: str(value), 0.95,
        ),
    )


def _previous_feature(cache: tuple[CacheEntry, ...], name: str) -> Any:
    if len(cache) < 2:
        raise MemoryContractError("motion classifier needs a predecessor token")
    previous = cache[-2].features
    if name not in previous:
        raise MemoryContractError("previous token has no " + name + " measurement")
    return previous[name]
