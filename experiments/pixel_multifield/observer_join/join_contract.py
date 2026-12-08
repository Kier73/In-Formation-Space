"""PIX-006 compatible multi-observer measurement joins.

This is a bounded, fail-closed join contract. It does not implement transport,
observer authentication, or a general theorem that two Grounds are equivalent.
Cross-Ground support is limited to an explicit finite identity-on-values field
map, with per-value witnesses for the exact values being joined.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import (
    canonical_bytes,
    digest,
)


class ObserverJoinError(ValueError):
    """Invalid observer return, morphism, intention, or join contract."""


def _sha(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _json_value(value: Any) -> bool:
    if value is None or isinstance(value, (str, bool, int)):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, list):
        return all(_json_value(item) for item in value)
    if isinstance(value, dict):
        return all(isinstance(k, str) and _json_value(v) for k, v in value.items())
    return False


@dataclass(frozen=True)
class SourcePin:
    source_id: str
    revision: int
    state_digest: str

    def __post_init__(self) -> None:
        if not isinstance(self.source_id, str) or not self.source_id:
            raise ValueError("source_id must be a non-empty string")
        if type(self.revision) is not int or self.revision < 0:
            raise ValueError("revision must be a non-negative integer")
        if not _sha(self.state_digest):
            raise ValueError("state_digest must be a lowercase SHA-256 digest")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "revision": self.revision,
            "state_digest": self.state_digest,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SourcePin":
        if not isinstance(value, Mapping) or set(value) != {
            "source_id", "revision", "state_digest"
        }:
            raise ObserverJoinError("source pin schema mismatch")
        return cls(**dict(value))


@dataclass(frozen=True)
class JoinIntention:
    intention_id: str
    revision: int
    source_id: str
    target_ground: str
    freshness: str
    snapshot_pin: SourcePin | None = None

    def __post_init__(self) -> None:
        for name in ("intention_id", "source_id", "target_ground"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(name + " must be a non-empty string")
        if type(self.revision) is not int or self.revision < 0:
            raise ValueError("Intention revision must be a non-negative integer")
        if self.freshness not in {"snapshot", "current"}:
            raise ValueError("freshness must be snapshot or current")
        if self.freshness == "snapshot":
            if not isinstance(self.snapshot_pin, SourcePin):
                raise ValueError("snapshot Intention requires an exact source pin")
            if self.snapshot_pin.source_id != self.source_id:
                raise ValueError("snapshot pin belongs to another source")
        elif self.snapshot_pin is not None:
            raise ValueError("current Intention cannot freeze a source pin")

    def to_dict(self) -> dict[str, Any]:
        return {
            "intention_id": self.intention_id,
            "revision": self.revision,
            "source_id": self.source_id,
            "target_ground": self.target_ground,
            "freshness": self.freshness,
            "snapshot_pin": self.snapshot_pin.to_dict() if self.snapshot_pin else None,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "JoinIntention":
        expected = {
            "intention_id", "revision", "source_id", "target_ground",
            "freshness", "snapshot_pin",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ObserverJoinError("join Intention schema mismatch")
        body = dict(value)
        if body["snapshot_pin"] is not None:
            body["snapshot_pin"] = SourcePin.from_dict(body["snapshot_pin"])
        return cls(**body)


@dataclass(frozen=True)
class ObserverReturn:
    observer_id: str
    modality: str
    observer_contract_digest: str
    source_pin: SourcePin
    observation_ground: str
    intention_id: str
    intention_revision: int
    observer_epoch: str
    sequence: int
    fields: Mapping[str, Any]
    payload_digest: str

    @staticmethod
    def _body(
        observer_id: str,
        modality: str,
        observer_contract_digest: str,
        source_pin: SourcePin,
        observation_ground: str,
        intention_id: str,
        intention_revision: int,
        observer_epoch: str,
        sequence: int,
        fields: Mapping[str, Any],
    ) -> dict[str, Any]:
        return {
            "schema": "pixel.observer-return.v1",
            "observer_id": observer_id,
            "modality": modality,
            "observer_contract_digest": observer_contract_digest,
            "source_pin": source_pin.to_dict(),
            "observation_ground": observation_ground,
            "intention_id": intention_id,
            "intention_revision": intention_revision,
            "observer_epoch": observer_epoch,
            "sequence": sequence,
            "fields": dict(fields),
        }

    @classmethod
    def create(
        cls,
        *,
        observer_id: str,
        modality: str,
        observer_contract_digest: str,
        source_pin: SourcePin,
        observation_ground: str,
        intention_id: str,
        intention_revision: int,
        observer_epoch: str,
        sequence: int,
        fields: Mapping[str, Any],
    ) -> "ObserverReturn":
        body = cls._body(
            observer_id, modality, observer_contract_digest, source_pin,
            observation_ground, intention_id, intention_revision,
            observer_epoch, sequence, fields,
        )
        result = cls(
            observer_id=observer_id,
            modality=modality,
            observer_contract_digest=observer_contract_digest,
            source_pin=source_pin,
            observation_ground=observation_ground,
            intention_id=intention_id,
            intention_revision=intention_revision,
            observer_epoch=observer_epoch,
            sequence=sequence,
            fields=dict(fields),
            payload_digest=digest(body),
        )
        if not result.verify():
            raise ValueError("observer return failed its own contract")
        return result

    def verify(self) -> bool:
        if not all(isinstance(x, str) and x for x in (
            self.observer_id, self.modality, self.observation_ground,
            self.intention_id, self.observer_epoch,
        )):
            return False
        if not _sha(self.observer_contract_digest):
            return False
        if type(self.intention_revision) is not int or self.intention_revision < 0:
            return False
        if type(self.sequence) is not int or self.sequence < 1:
            return False
        if not isinstance(self.source_pin, SourcePin):
            return False
        if not isinstance(self.fields, Mapping) or not self.fields:
            return False
        if any(
            not isinstance(key, str) or not key or not _json_value(value)
            for key, value in self.fields.items()
        ):
            return False
        body = self._body(
            self.observer_id, self.modality, self.observer_contract_digest,
            self.source_pin, self.observation_ground, self.intention_id,
            self.intention_revision, self.observer_epoch, self.sequence,
            self.fields,
        )
        return self.payload_digest == digest(body)

    def to_dict(self) -> dict[str, Any]:
        body = self._body(
            self.observer_id, self.modality, self.observer_contract_digest,
            self.source_pin, self.observation_ground, self.intention_id,
            self.intention_revision, self.observer_epoch, self.sequence,
            self.fields,
        )
        return {**body, "payload_digest": self.payload_digest}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ObserverReturn":
        expected = {
            "schema", "observer_id", "modality", "observer_contract_digest",
            "source_pin", "observation_ground", "intention_id",
            "intention_revision", "observer_epoch", "sequence", "fields",
            "payload_digest",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ObserverJoinError("observer return schema mismatch")
        if value["schema"] != "pixel.observer-return.v1":
            raise ObserverJoinError("unsupported observer return schema")
        body = dict(value)
        body.pop("schema")
        body["source_pin"] = SourcePin.from_dict(body["source_pin"])
        result = cls(**body)
        if not result.verify():
            raise ObserverJoinError("observer return digest or value contract failed")
        return result


@dataclass(frozen=True)
class GroundMorphism:
    """Finite witnessed feature-name translation, exact only on listed values."""
    morphism_id: str
    source_ground: str
    target_ground: str
    field_map: Mapping[str, str]
    witnessed_value_digests: Mapping[str, tuple[str, ...]]
    morphism_digest: str

    @staticmethod
    def _body(morphism_id, source_ground, target_ground,
              field_map, witnessed_value_digests):
        return {
            "schema": "pixel.ground-feature-morphism.v1",
            "morphism_id": morphism_id,
            "source_ground": source_ground,
            "target_ground": target_ground,
            "field_map": dict(field_map),
            "witnessed_value_digests": {
                key: list(values) for key, values in witnessed_value_digests.items()
            },
        }

    @classmethod
    def create(
        cls,
        *,
        morphism_id: str,
        source_ground: str,
        target_ground: str,
        field_map: Mapping[str, str],
        witnessed_values: Mapping[str, Sequence[Any]],
    ) -> "GroundMorphism":
        witness_digests = {
            key: tuple(sorted({digest(value) for value in values}))
            for key, values in witnessed_values.items()
        }
        body = cls._body(
            morphism_id, source_ground, target_ground, field_map, witness_digests
        )
        result = cls(
            morphism_id, source_ground, target_ground, dict(field_map),
            witness_digests, digest(body),
        )
        if not result.verify():
            raise ValueError("Ground feature morphism failed its own contract")
        return result

    def verify(self) -> bool:
        if not all(isinstance(x, str) and x for x in (
            self.morphism_id, self.source_ground, self.target_ground,
        )):
            return False
        if self.source_ground == self.target_ground:
            return False
        if not isinstance(self.field_map, Mapping) or not self.field_map:
            return False
        if set(self.field_map) != set(self.witnessed_value_digests):
            return False
        if any(
            not isinstance(source, str) or not source
            or not isinstance(target, str) or not target
            for source, target in self.field_map.items()
        ):
            return False
        if len(set(self.field_map.values())) != len(self.field_map):
            return False
        if any(
            not isinstance(values, tuple) or not values
            or any(not _sha(value) for value in values)
            for values in self.witnessed_value_digests.values()
        ):
            return False
        body = self._body(
            self.morphism_id, self.source_ground, self.target_ground,
            self.field_map, self.witnessed_value_digests,
        )
        return self.morphism_digest == digest(body)

    def translate(self, fields: Mapping[str, Any]) -> dict[str, Any]:
        if not self.verify():
            raise ObserverJoinError("Ground morphism failed verification")
        translated: dict[str, Any] = {}
        for source_field, value in fields.items():
            target_field = self.field_map.get(source_field)
            witnesses = self.witnessed_value_digests.get(source_field, ())
            if target_field is None or digest(value) not in witnesses:
                raise ObserverJoinError(
                    "Ground morphism has no finite preservation witness for "
                    + source_field
                )
            translated[target_field] = value
        return translated

    def to_dict(self) -> dict[str, Any]:
        return {
            **self._body(
                self.morphism_id, self.source_ground, self.target_ground,
                self.field_map, self.witnessed_value_digests,
            ),
            "morphism_digest": self.morphism_digest,
        }


@dataclass(frozen=True)
class JoinResult:
    status: str
    reason: str
    intention: Mapping[str, Any]
    source_pin: Mapping[str, Any] | None
    fields: Mapping[str, Any]
    contributors: tuple[str, ...]
    morphism_digests: tuple[str, ...]
    conflicts: tuple[Mapping[str, Any], ...]
    missing_observers: tuple[str, ...]

    @property
    def joined(self) -> bool:
        return self.status == "joined"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "pixel.observer-join-result.v1",
            "status": self.status,
            "reason": self.reason,
            "intention": dict(self.intention),
            "source_pin": dict(self.source_pin) if self.source_pin else None,
            "fields": dict(self.fields),
            "contributors": list(self.contributors),
            "morphism_digests": list(self.morphism_digests),
            "conflicts": [dict(item) for item in self.conflicts],
            "missing_observers": list(self.missing_observers),
        }


def admit_return(
    intention: JoinIntention,
    observer_return: ObserverReturn,
    *,
    current_pin: SourcePin | None,
    morphisms: Sequence[GroundMorphism] = (),
) -> tuple[dict[str, Any], str | None]:
    """Return translated fields or a refusal reason, without guessing."""
    if not observer_return.verify():
        return {}, "invalid observer return"
    if observer_return.source_pin.source_id != intention.source_id:
        return {}, "source identity mismatch"
    if (
        observer_return.intention_id != intention.intention_id
        or observer_return.intention_revision != intention.revision
    ):
        return {}, "Intention identity or revision mismatch"

    if intention.freshness == "snapshot":
        if observer_return.source_pin != intention.snapshot_pin:
            return {}, "snapshot source pin mismatch"
    else:
        if not isinstance(current_pin, SourcePin):
            return {}, "current source pin unavailable"
        if current_pin.source_id != intention.source_id:
            return {}, "current pin belongs to another source"
        if observer_return.source_pin != current_pin:
            return {}, "observer return is stale for current Intention"

    ground = observer_return.observation_ground
    if ground == intention.target_ground:
        return dict(observer_return.fields), None

    matches = [
        morphism for morphism in morphisms
        if morphism.source_ground == ground
        and morphism.target_ground == intention.target_ground
        and morphism.verify()
    ]
    if len(matches) != 1:
        return {}, "missing or ambiguous Ground morphism"
    try:
        translated = matches[0].translate(observer_return.fields)
    except ObserverJoinError as exc:
        return {}, str(exc)
    return translated, None


def join_observations(
    intention: JoinIntention,
    returns: Sequence[ObserverReturn],
    *,
    required_observers: Sequence[str],
    current_pin: SourcePin | None,
    morphisms: Sequence[GroundMorphism] = (),
) -> JoinResult:
    """Join admitted observer projections only when all lineage and overlaps agree."""
    required = tuple(sorted(set(required_observers)))
    if not required or any(not value for value in required):
        raise ValueError("required_observers must be a non-empty set of names")
    by_id: dict[str, ObserverReturn] = {}
    for item in returns:
        if not isinstance(item, ObserverReturn):
            return JoinResult(
                "refused", "untyped observer return", intention.to_dict(), None,
                {}, (), (), (), required,
            )
        if item.observer_id in by_id:
            return JoinResult(
                "refused", "duplicate observer identity", intention.to_dict(), None,
                {}, tuple(sorted(by_id)), (), (), (),
            )
        by_id[item.observer_id] = item

    extras = sorted(set(by_id) - set(required))
    if extras:
        return JoinResult(
            "refused", "unrequested observer present: " + ",".join(extras),
            intention.to_dict(), None, {}, tuple(sorted(by_id)), (), (), (),
        )

    missing = tuple(sorted(set(required) - set(by_id)))
    if missing:
        return JoinResult(
            "partial", "required observer returns are missing",
            intention.to_dict(), None, {}, tuple(sorted(by_id)), (), (), missing,
        )

    ordered = [by_id[observer] for observer in required]
    source_pins = {item.source_pin for item in ordered}
    if len(source_pins) != 1:
        return JoinResult(
            "refused", "observer returns refer to mixed source revisions",
            intention.to_dict(), None, {}, required, (), (), (),
        )
    source_pin = next(iter(source_pins))

    combined: dict[str, Any] = {}
    field_owner: dict[str, str] = {}
    conflicts = []
    used_morphisms = []
    for item in ordered:
        translated, refusal = admit_return(
            intention, item, current_pin=current_pin, morphisms=morphisms
        )
        if refusal is not None:
            return JoinResult(
                "refused", refusal, intention.to_dict(), source_pin.to_dict(),
                {}, required, tuple(sorted(set(used_morphisms))), (), (),
            )
        if item.observation_ground != intention.target_ground:
            morphism = next(
                x for x in morphisms
                if x.source_ground == item.observation_ground
                and x.target_ground == intention.target_ground
                and x.verify()
            )
            used_morphisms.append(morphism.morphism_digest)
        for field, value in translated.items():
            if field in combined and combined[field] != value:
                conflicts.append({
                    "field": field,
                    "first_observer": field_owner[field],
                    "second_observer": item.observer_id,
                    "first_value_digest": digest(combined[field]),
                    "second_value_digest": digest(value),
                })
            else:
                combined[field] = value
                field_owner[field] = item.observer_id

    if conflicts:
        return JoinResult(
            "refused", "conflicting overlapping observer measurements",
            intention.to_dict(), source_pin.to_dict(), {}, required,
            tuple(sorted(set(used_morphisms))), tuple(conflicts), (),
        )

    return JoinResult(
        "joined", "all required observer returns share an admitted lineage",
        intention.to_dict(), source_pin.to_dict(), combined, required,
        tuple(sorted(set(used_morphisms))), (), (),
    )
