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
    ground_version: str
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
        if not isinstance(self.ground_version, str) or not self.ground_version:
            raise ValueError("ground_version must be non-empty")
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
    ground_version: str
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
            token.sequence, token.source_pin, token.ground_version, token.evidence_ref,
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
            "retained_serialized_bytes": self.payload_bytes,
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
    ground_version: str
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
        ground_version, evidence_ref, frame_digest, intention_id, intention_revision,
        specialist_id, confidence, modality,
    ):
        return {
            "schema": "pixel.structural-claim.v1",
            "entity_id": entity_id,
            "predicate": predicate,
            "value": value,
            "frame_index": frame_index,
            "source_pin": source_pin.to_dict(),
            "ground_version": ground_version,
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
        ground_version: str,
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
            ground_version, evidence_ref, frame_digest, intention_id,
            intention_revision, specialist_id, confidence, modality,
        )
        return cls(
            entity_id, predicate, value, frame_index, source_pin,
            ground_version, evidence_ref, frame_digest, intention_id,
            intention_revision, specialist_id, confidence, modality, digest(body),
        )

    def verify(self) -> bool:
        if not all(isinstance(x, str) and x for x in (
            self.entity_id, self.predicate, self.ground_version, self.evidence_ref,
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
        if (
            not isinstance(self.frame_digest, str)
            or len(self.frame_digest) != 64
            or any(char not in "0123456789abcdef" for char in self.frame_digest)
        ):
            return False
        try:
            canonical_bytes(self.value)
        except (TypeError, ValueError):
            return False
        body = self._body(
            self.entity_id, self.predicate, self.value, self.frame_index,
            self.source_pin, self.ground_version, self.evidence_ref,
            self.frame_digest, self.intention_id, self.intention_revision,
            self.specialist_id, self.confidence, self.modality,
        )
        return self.claim_digest == digest(body)

    def to_dict(self) -> dict[str, Any]:
        return {
            **self._body(
                self.entity_id, self.predicate, self.value, self.frame_index,
                self.source_pin, self.ground_version, self.evidence_ref,
                self.frame_digest, self.intention_id, self.intention_revision,
                self.specialist_id, self.confidence, self.modality,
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
    """Shared temporal fact graph with one deduplicated external evidence index."""

    def __init__(self, memory_id: str = "pixel.structural.default"):
        if not isinstance(memory_id, str) or not memory_id:
            raise ValueError("memory_id must be a non-empty string")
        self.memory_id = memory_id
        self._episodes: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._episodes_by_fact: dict[tuple[str, str, str, str, str, str, int], list[dict[str, Any]]] = {}
        self._evidence_manifest: dict[str, dict[str, Any]] = {}
        self._revision = 0

    @property
    def revision(self) -> int:
        return self._revision

    @staticmethod
    def _support_count(episode: Mapping[str, Any]) -> int:
        return sum(
            end - start + 1
            for ranges in episode["support_ranges"].values()
            for start, end in ranges
        )

    @property
    def claim_count(self) -> int:
        return sum(self._support_count(ep) for eps in self._episodes.values() for ep in eps)

    @property
    def fact_count(self) -> int:
        return sum(len(eps) for eps in self._episodes.values())

    @property
    def evidence_count(self) -> int:
        return len(self._evidence_manifest)

    @staticmethod
    def _fact_index_key(
        entity_id: str, predicate: str, value_digest: str,
        source_id: str, ground_version: str,
        intention_id: str, intention_revision: int,
    ) -> tuple[str, str, str, str, str, str, int]:
        return (
            entity_id, predicate, value_digest, source_id,
            ground_version, intention_id, intention_revision,
        )

    @staticmethod
    def _claim_index_key(
        claim: StructuralClaim, value_digest: str
    ) -> tuple[str, str, str, str, str, str, int]:
        return StructuralMemory._fact_index_key(
            claim.entity_id, claim.predicate, value_digest,
            claim.source_pin.source_id, claim.ground_version,
            claim.intention_id, claim.intention_revision,
        )

    @staticmethod
    def _episode_index_key(
        episode: Mapping[str, Any],
    ) -> tuple[str, str, str, str, str, str, int]:
        return StructuralMemory._fact_index_key(
            episode["entity_id"], episode["predicate"], episode["value_digest"],
            episode["source_id"], episode["ground_version"],
            episode["intention_id"], episode["intention_revision"],
        )

    @staticmethod
    def _same_lineage(episode: Mapping[str, Any], claim: StructuralClaim) -> bool:
        # Source revision is retained per frame, but is not itself the identity
        # of a continuous source stream or of a structural fact episode.
        return (
            episode["source_id"] == claim.source_pin.source_id
            and episode["ground_version"] == claim.ground_version
            and episode["intention_id"] == claim.intention_id
            and episode["intention_revision"] == claim.intention_revision
        )

    @staticmethod
    def _contains(ranges: Sequence[Sequence[int]], frame: int) -> bool:
        return any(start <= frame <= end for start, end in ranges)

    @staticmethod
    def _merge_ranges(existing: Sequence[Sequence[int]],
                      incoming: Sequence[Sequence[int]]) -> list[list[int]]:
        merged: list[list[int]] = []
        for start, end in sorted(
            [list(pair) for pair in existing] + [list(pair) for pair in incoming]
        ):
            if merged and start <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        return merged

    @staticmethod
    def _evidence_record(claim: StructuralClaim) -> dict[str, Any]:
        body = {
            "source_id": claim.source_pin.source_id,
            "ground_version": claim.ground_version,
            "intention_id": claim.intention_id,
            "intention_revision": claim.intention_revision,
            "frame_index": claim.frame_index,
            "source_pin": claim.source_pin.to_dict(),
            "evidence_ref": claim.evidence_ref,
            "frame_digest": claim.frame_digest,
        }
        return {"evidence_id": digest(body), **body}

    def _add_evidence(self, claim: StructuralClaim) -> bool:
        record = self._evidence_record(claim)
        evidence_id = record["evidence_id"]
        if evidence_id in self._evidence_manifest:
            return False
        self._evidence_manifest[evidence_id] = record
        return True

    def evidence_for_episode(self, episode: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
        """Resolve compact episode coordinates to shared exact external evidence pins."""
        if not isinstance(episode, Mapping):
            raise TypeError("episode must be a mapping")
        matching = [
            record for record in self._evidence_manifest.values()
            if (
                record["source_id"] == episode["source_id"]
                and record["ground_version"] == episode["ground_version"]
                and record["intention_id"] == episode["intention_id"]
                and record["intention_revision"] == episode["intention_revision"]
                and episode["start_frame"] <= record["frame_index"] <= episode["end_frame"]
            )
        ]
        return tuple(dict(record) for record in sorted(
            matching,
            key=lambda item: (
                item["frame_index"], item["source_pin"]["revision"],
                item["evidence_ref"], item["frame_digest"],
            ),
        ))

    @staticmethod
    def _add_support(episode: dict[str, Any], specialist_id: str, frame: int) -> bool:
        ranges = [list(pair) for pair in episode["support_ranges"].get(specialist_id, [])]
        if StructuralMemory._contains(ranges, frame):
            return False
        episode["support_ranges"][specialist_id] = StructuralMemory._merge_ranges(
            ranges, ((frame, frame),)
        )
        return True

    @staticmethod
    def _add_episode_support(episode: dict[str, Any], claim: StructuralClaim) -> bool:
        support_added = StructuralMemory._add_support(
            episode, claim.specialist_id, claim.frame_index
        )
        previous_confidence = episode["min_confidence"]
        episode["min_confidence"] = min(
            episode["min_confidence"], float(claim.confidence)
        )
        changed = support_added or episode["min_confidence"] != previous_confidence
        if claim.frame_index < episode["start_frame"]:
            episode["start_frame"] = claim.frame_index
            episode["first_evidence_ref"] = claim.evidence_ref
            episode["first_frame_digest"] = claim.frame_digest
            changed = True
        if claim.frame_index > episode["end_frame"]:
            episode["end_frame"] = claim.frame_index
            episode["last_evidence_ref"] = claim.evidence_ref
            episode["last_frame_digest"] = claim.frame_digest
            changed = True
        return changed

    @staticmethod
    def _merge_episodes(target: dict[str, Any], other: Mapping[str, Any]) -> None:
        old_start, old_end = target["start_frame"], target["end_frame"]
        if other["start_frame"] < old_start:
            target["first_evidence_ref"] = other["first_evidence_ref"]
            target["first_frame_digest"] = other["first_frame_digest"]
        if other["end_frame"] > old_end:
            target["last_evidence_ref"] = other["last_evidence_ref"]
            target["last_frame_digest"] = other["last_frame_digest"]
        target["start_frame"] = min(old_start, other["start_frame"])
        target["end_frame"] = max(old_end, other["end_frame"])
        for specialist, ranges in other["support_ranges"].items():
            target["support_ranges"][specialist] = StructuralMemory._merge_ranges(
                target["support_ranges"].get(specialist, []), ranges
            )
        target["min_confidence"] = min(
            target["min_confidence"], other["min_confidence"]
        )

    def ingest(self, claim: StructuralClaim) -> bool:
        if not isinstance(claim, StructuralClaim) or not claim.verify():
            raise MemoryContractError("structural claim failed verification")
        key = (claim.entity_id, claim.predicate)
        episodes = self._episodes.setdefault(key, [])
        value_digest = digest(claim.value)
        fact_key = self._claim_index_key(claim, value_digest)
        candidates = self._episodes_by_fact.setdefault(fact_key, [])
        evidence_added = self._add_evidence(claim)

        # Narrow lookup to prior episodes for this exact value and source/
        # Ground/Intention lineage, not every fact under the predicate.
        matching = [
            ep for ep in candidates
            if ep["start_frame"] <= claim.frame_index <= ep["end_frame"]
        ]
        if matching:
            support_added = self._add_episode_support(matching[0], claim)
            if evidence_added or support_added:
                self._revision += 1
                return True
            return False

        adjacent = [
            ep for ep in candidates
            if (
                ep["end_frame"] + 1 == claim.frame_index
                or claim.frame_index + 1 == ep["start_frame"]
            )
        ]
        if adjacent:
            episode = adjacent[0]
            changed = self._add_episode_support(episode, claim) or evidence_added
            for other in list(candidates):
                if other is episode:
                    continue
                if (
                    other["start_frame"] <= episode["end_frame"] + 1
                    and episode["start_frame"] <= other["end_frame"] + 1
                ):
                    self._merge_episodes(episode, other)
                    episodes.remove(other)
                    candidates.remove(other)
                    changed = True
            if changed:
                self._revision += 1
            return changed

        episode = {
            "entity_id": claim.entity_id,
            "predicate": claim.predicate,
            "value": claim.value,
            "value_digest": value_digest,
            "start_frame": claim.frame_index,
            "end_frame": claim.frame_index,
            "source_id": claim.source_pin.source_id,
            "ground_version": claim.ground_version,
            "intention_id": claim.intention_id,
            "intention_revision": claim.intention_revision,
            "support_ranges": {},
            "first_evidence_ref": claim.evidence_ref,
            "last_evidence_ref": claim.evidence_ref,
            "first_frame_digest": claim.frame_digest,
            "last_frame_digest": claim.frame_digest,
            "min_confidence": float(claim.confidence),
        }
        self._add_episode_support(episode, claim)
        episodes.append(episode)
        episodes.sort(key=lambda ep: (ep["start_frame"], ep["value_digest"]))
        candidates.append(episode)
        candidates.sort(key=lambda ep: ep["start_frame"])
        self._revision += 1
        return True

    def facts(self) -> tuple[dict[str, Any], ...]:
        rows = []
        for key in sorted(self._episodes):
            for episode in sorted(
                self._episodes[key],
                key=lambda ep: (ep["start_frame"], ep["value_digest"]),
            ):
                rows.append({
                    **episode,
                    "support_ranges": {
                        specialist: [list(pair) for pair in ranges]
                        for specialist, ranges in sorted(episode["support_ranges"].items())
                    },
                    "supporting_specialists": sorted(episode["support_ranges"]),
                    "support_count": self._support_count(episode),
                })
        return tuple(rows)

    def conflicts(self) -> tuple[dict[str, Any], ...]:
        results = []
        for (entity_id, predicate), episodes in sorted(self._episodes.items()):
            for i, left in enumerate(episodes):
                for right in episodes[i + 1:]:
                    if left["value_digest"] == right["value_digest"]:
                        continue
                    if (
                        left["source_id"] != right["source_id"]
                        or left["ground_version"] != right["ground_version"]
                    ):
                        continue
                    if (
                        left["intention_id"] != right["intention_id"]
                        or left["intention_revision"] != right["intention_revision"]
                    ):
                        continue
                    start = max(left["start_frame"], right["start_frame"])
                    end = min(left["end_frame"], right["end_frame"])
                    if start <= end:
                        results.append({
                            "entity_id": entity_id,
                            "predicate": predicate,
                            "source_id": left["source_id"],
                            "ground_version": left["ground_version"],
                            "start_frame": start,
                            "end_frame": end,
                            "competing_value_digests": sorted((
                                left["value_digest"], right["value_digest"]
                            )),
                            "resolution": "unresolved",
                        })
        return tuple(sorted(
            results,
            key=lambda item: (
                item["entity_id"], item["predicate"],
                item["start_frame"], item["end_frame"],
                item["competing_value_digests"],
            ),
        ))

    @property
    def conflict_count(self) -> int:
        return len(self.conflicts())

    def query(self, entity_id: str, predicate: str, *, frame_index: int | None = None):
        return tuple(
            episode for episode in self.facts()
            if episode["entity_id"] == entity_id
            and episode["predicate"] == predicate
            and (
                frame_index is None
                or episode["start_frame"] <= frame_index <= episode["end_frame"]
            )
        )

    def model_view(self) -> dict[str, Any]:
        body = {
            "schema": "pixel.structural-memory-view.v1",
            "memory_id": self.memory_id,
            "revision": self.revision,
            "episodes": list(self.facts()),
            "evidence_manifest": [
                dict(record) for _key, record in sorted(self._evidence_manifest.items())
            ],
            "evidence_count": len(self._evidence_manifest),
            "conflicts": list(self.conflicts()),
            "claim_count": self.claim_count,
        }
        body["model_digest"] = digest(body)
        return body

    @classmethod
    def from_model_view(cls, value: Mapping[str, Any]) -> "StructuralMemory":
        """Reconstruct and independently validate one immutable structural snapshot."""
        expected_top = {
            "schema", "memory_id", "revision", "episodes", "evidence_manifest",
            "evidence_count", "conflicts", "claim_count", "model_digest",
        }
        if not isinstance(value, Mapping) or set(value) != expected_top:
            raise MemoryContractError("structural memory snapshot schema mismatch")
        if value["schema"] != "pixel.structural-memory-view.v1":
            raise MemoryContractError("unsupported structural memory snapshot")
        body = {key: value[key] for key in expected_top if key != "model_digest"}
        if value["model_digest"] != digest(body):
            raise MemoryContractError("structural memory snapshot digest mismatch")
        if type(value["revision"]) is not int or value["revision"] < 0:
            raise MemoryContractError("structural memory revision is invalid")
        if type(value["claim_count"]) is not int or value["claim_count"] < 0:
            raise MemoryContractError("structural memory claim count is invalid")
        if type(value["evidence_count"]) is not int or value["evidence_count"] < 0:
            raise MemoryContractError("structural memory evidence count is invalid")
        if not isinstance(value["episodes"], list) or not isinstance(value["conflicts"], list):
            raise MemoryContractError("structural memory episodes/conflicts must be arrays")
        if not isinstance(value["evidence_manifest"], list):
            raise MemoryContractError("structural evidence manifest must be an array")

        memory = cls(value["memory_id"])
        for raw in value["evidence_manifest"]:
            expected_evidence = {
                "evidence_id", "source_id", "ground_version", "intention_id",
                "intention_revision", "frame_index", "source_pin",
                "evidence_ref", "frame_digest",
            }
            if not isinstance(raw, Mapping) or set(raw) != expected_evidence:
                raise MemoryContractError("structural evidence record schema mismatch")
            pin = SourcePin.from_dict(raw["source_pin"])
            body = {key: raw[key] for key in expected_evidence if key != "evidence_id"}
            if (
                not isinstance(raw["source_id"], str) or not raw["source_id"]
                or pin.source_id != raw["source_id"]
                or not isinstance(raw["ground_version"], str) or not raw["ground_version"]
                or not isinstance(raw["intention_id"], str) or not raw["intention_id"]
                or type(raw["intention_revision"]) is not int or raw["intention_revision"] < 0
                or type(raw["frame_index"]) is not int or raw["frame_index"] < 0
                or not isinstance(raw["evidence_ref"], str) or not raw["evidence_ref"]
                or not isinstance(raw["frame_digest"], str) or len(raw["frame_digest"]) != 64
                or any(ch not in "0123456789abcdef" for ch in raw["frame_digest"])
                or raw["evidence_id"] != digest(body)
            ):
                raise MemoryContractError("structural evidence record is invalid")
            if raw["evidence_id"] in memory._evidence_manifest:
                raise MemoryContractError("duplicate structural evidence identity")
            memory._evidence_manifest[raw["evidence_id"]] = dict(raw)
        if len(memory._evidence_manifest) != value["evidence_count"]:
            raise MemoryContractError("structural evidence count mismatch")

        for raw in value["episodes"]:
            expected_episode = {
                "entity_id", "predicate", "value", "value_digest",
                "start_frame", "end_frame", "source_id", "ground_version",
                "intention_id", "intention_revision", "support_ranges",
                "first_evidence_ref", "last_evidence_ref", "first_frame_digest",
                "last_frame_digest", "min_confidence", "supporting_specialists",
                "support_count",
            }
            if not isinstance(raw, Mapping) or set(raw) != expected_episode:
                raise MemoryContractError("structural memory episode schema mismatch")
            for name in (
                "entity_id", "predicate", "source_id", "ground_version",
                "intention_id", "first_evidence_ref", "last_evidence_ref",
            ):
                if not isinstance(raw[name], str) or not raw[name]:
                    raise MemoryContractError("structural memory episode has invalid " + name)
            if type(raw["start_frame"]) is not int or raw["start_frame"] < 0:
                raise MemoryContractError("structural episode start frame is invalid")
            if type(raw["end_frame"]) is not int or raw["end_frame"] < raw["start_frame"]:
                raise MemoryContractError("structural episode end frame is invalid")
            if type(raw["intention_revision"]) is not int or raw["intention_revision"] < 0:
                raise MemoryContractError("structural episode Intention revision is invalid")
            if raw["value_digest"] != digest(raw["value"]):
                raise MemoryContractError("structural episode value digest mismatch")
            if (
                not isinstance(raw["min_confidence"], (int, float))
                or isinstance(raw["min_confidence"], bool)
                or not math.isfinite(float(raw["min_confidence"]))
                or not 0 <= raw["min_confidence"] <= 1
            ):
                raise MemoryContractError("structural episode confidence is invalid")
            if not isinstance(raw["support_ranges"], Mapping):
                raise MemoryContractError("structural support ranges must be a mapping")

            support_ranges: dict[str, list[list[int]]] = {}
            for specialist, ranges in raw["support_ranges"].items():
                if not isinstance(specialist, str) or not specialist or not isinstance(ranges, list):
                    raise MemoryContractError("structural support range entry is invalid")
                previous_end = -1
                normalized = []
                for pair in ranges:
                    if (
                        not isinstance(pair, list) or len(pair) != 2
                        or type(pair[0]) is not int or type(pair[1]) is not int
                        or pair[0] < raw["start_frame"]
                        or pair[1] > raw["end_frame"]
                        or pair[0] > pair[1]
                        or pair[0] <= previous_end
                    ):
                        raise MemoryContractError("structural support interval is invalid or overlapping")
                    normalized.append([pair[0], pair[1]])
                    previous_end = pair[1]
                if not normalized:
                    raise MemoryContractError("structural specialist has an empty support interval list")
                support_ranges[specialist] = normalized
            support_count = sum(
                end - start + 1
                for ranges in support_ranges.values()
                for start, end in ranges
            )
            if (
                type(raw["support_count"]) is not int
                or raw["support_count"] != support_count
                or raw["supporting_specialists"] != sorted(support_ranges)
            ):
                raise MemoryContractError("structural support summary does not match intervals")

            episode = {
                key: raw[key] for key in (
                    "entity_id", "predicate", "value", "value_digest",
                    "start_frame", "end_frame", "source_id", "ground_version",
                    "intention_id", "intention_revision", "first_evidence_ref",
                    "last_evidence_ref", "first_frame_digest", "last_frame_digest",
                    "min_confidence",
                )
            }
            episode["support_ranges"] = support_ranges
            matching_evidence = [
                item for item in memory._evidence_manifest.values()
                if (
                    item["source_id"] == episode["source_id"]
                    and item["ground_version"] == episode["ground_version"]
                    and item["intention_id"] == episode["intention_id"]
                    and item["intention_revision"] == episode["intention_revision"]
                    and episode["start_frame"] <= item["frame_index"] <= episode["end_frame"]
                )
            ]
            start_refs = [
                item for item in matching_evidence
                if item["frame_index"] == episode["start_frame"]
                and item["evidence_ref"] == episode["first_evidence_ref"]
                and item["frame_digest"] == episode["first_frame_digest"]
            ]
            end_refs = [
                item for item in matching_evidence
                if item["frame_index"] == episode["end_frame"]
                and item["evidence_ref"] == episode["last_evidence_ref"]
                and item["frame_digest"] == episode["last_frame_digest"]
            ]
            if not start_refs or not end_refs:
                raise MemoryContractError("structural episode boundary evidence is unavailable")
            memory._episodes.setdefault(
                (episode["entity_id"], episode["predicate"]), []
            ).append(episode)

        for episodes in memory._episodes.values():
            episodes.sort(key=lambda ep: (ep["start_frame"], ep["value_digest"]))
            for episode in episodes:
                index_key = memory._episode_index_key(episode)
                memory._episodes_by_fact.setdefault(index_key, []).append(episode)
        for candidates in memory._episodes_by_fact.values():
            candidates.sort(key=lambda ep: ep["start_frame"])
        memory._revision = value["revision"]
        if memory.claim_count != value["claim_count"]:
            raise MemoryContractError("structural memory total claim count mismatch")
        if list(memory.conflicts()) != value["conflicts"]:
            raise MemoryContractError("structural memory conflict projection mismatch")
        if memory.model_view() != dict(value):
            raise MemoryContractError("structural memory snapshot did not round-trip canonically")
        return memory

    def payload_bytes(self) -> int:
        return len(canonical_bytes(self.model_view()))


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
                ground_version=token.ground_version,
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
                "episodes": self.memory.fact_count,
                "unique_frame_evidence_records": self.memory.evidence_count,
                "evidence_records_per_claim": (
                    self.memory.evidence_count / self.memory.claim_count
                    if self.memory.claim_count else 0.0
                ),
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
