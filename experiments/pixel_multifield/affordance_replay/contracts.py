"""Revision-bound action candidates derived from observed visual affordances."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
from typing import Any, Mapping


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


@dataclass(frozen=True)
class SnapshotStamp:
    source_id: str
    ground_version: str
    source_revision: int
    intention_id: str
    intention_revision: int
    frame_digest: str

    def __post_init__(self):
        for name in ("source_id", "ground_version", "intention_id", "frame_digest"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise ValueError(name + " must be a non-empty string")
        for name in ("source_revision", "intention_revision"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(name + " must be a non-negative integer")
        if len(self.frame_digest) != 64 or any(c not in "0123456789abcdef" for c in self.frame_digest):
            raise ValueError("frame_digest must be a lowercase SHA-256 digest")

    def to_dict(self):
        return {
            "source_id": self.source_id, "ground_version": self.ground_version,
            "source_revision": self.source_revision, "intention_id": self.intention_id,
            "intention_revision": self.intention_revision, "frame_digest": self.frame_digest,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]):
        expected = {"source_id", "ground_version", "source_revision", "intention_id", "intention_revision", "frame_digest"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("snapshot stamp schema mismatch")
        return cls(**dict(value))


@dataclass(frozen=True)
class ActionCandidate:
    stamp: SnapshotStamp
    control_id: str
    operation: str
    role: str
    accessible_name: str
    enabled: bool | None

    def __post_init__(self):
        if not isinstance(self.stamp, SnapshotStamp):
            raise TypeError("stamp must be a SnapshotStamp")
        for name in ("control_id", "operation", "role", "accessible_name"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(name + " must be a non-empty string")
        if self.role != "button":
            raise ValueError("only observed button affordances are admitted")
        if self.enabled is not None and type(self.enabled) is not bool:
            raise TypeError("enabled must be true, false, or unknown")

    def to_dict(self):
        return {
            "stamp": self.stamp.to_dict(), "control_id": self.control_id,
            "operation": self.operation, "role": self.role,
            "accessible_name": self.accessible_name, "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]):
        expected = {"stamp", "control_id", "operation", "role", "accessible_name", "enabled"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("action candidate schema mismatch")
        body = dict(value)
        body["stamp"] = SnapshotStamp.from_dict(body["stamp"])
        return cls(**body)

    @property
    def candidate_id(self):
        return digest({"schema": "pixel.action-candidate.v1", **self.to_dict()})


@dataclass(frozen=True)
class ActionAdmission:
    status: str
    reason: str

    @property
    def admitted(self):
        return self.status == "ready"


def admit_action(candidate: ActionCandidate, current: SnapshotStamp) -> ActionAdmission:
    """Require exact evidence, source, Ground, and Intention identity before dispatch."""
    if not isinstance(candidate, ActionCandidate) or not isinstance(current, SnapshotStamp):
        raise TypeError("candidate and current must be typed contract values")
    old = candidate.stamp
    if old.source_id != current.source_id:
        return ActionAdmission("source_mismatch", "candidate belongs to another source")
    if old.ground_version != current.ground_version:
        return ActionAdmission("ground_mismatch", "candidate uses another Ground version")
    if (old.intention_id, old.intention_revision) != (current.intention_id, current.intention_revision):
        return ActionAdmission("intention_mismatch", "candidate uses another Intention revision")
    if old.source_revision != current.source_revision:
        return ActionAdmission("stale_source_revision", "source advanced after observation")
    if old.frame_digest != current.frame_digest:
        return ActionAdmission("stale_frame", "visible frame changed after observation")
    if candidate.enabled is False:
        return ActionAdmission("disabled", "control is explicitly disabled")
    if candidate.enabled is None:
        return ActionAdmission("unknown_precondition", "enabled state is not declared")
    return ActionAdmission("ready", "all action preconditions match")
