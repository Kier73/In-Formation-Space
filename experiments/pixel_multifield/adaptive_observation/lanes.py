"""Observer lane adapters and task-relative sufficiency evaluation."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable, Mapping, Protocol, Sequence, runtime_checkable

from experiments.pixel_multifield.affordance_replay.contracts import digest
from .contracts import (
    AdaptiveToken,
    IntentionSpec,
    LaneObservation,
    LaneSpec,
    NoveltyReceipt,
    SufficiencyReceipt,
    SufficiencyStatus,
)


@runtime_checkable
class ObservationLane(Protocol):
    """An interchangeable observer backend with a declared capability contract."""

    @property
    def spec(self) -> LaneSpec: ...

    @property
    def contract_digest(self) -> str: ...

    def observe_batch(
        self,
        tokens: Sequence[AdaptiveToken],
        predicates_by_token: Mapping[str, Sequence[str]],
        intention: IntentionSpec,
    ) -> Sequence[LaneObservation]: ...


class FeatureRuleLane:
    """Deterministic reference lane for experiments and native parity tests.

    It reports only predicates explicitly mapped to available token features.
    The lane is a baseline, not a trained classifier or world-truth oracle.
    """

    def __init__(
        self,
        spec: LaneSpec,
        predicate_features: Mapping[str, str],
        *,
        boolean_thresholds: Mapping[str, float] | None = None,
        invert_boolean: Sequence[str] = (),
    ):
        if not isinstance(spec, LaneSpec):
            raise TypeError("spec must be LaneSpec")
        mapping = dict(predicate_features)
        if not mapping or any(not isinstance(k, str) or not k for k in mapping):
            raise ValueError("predicate_features must map non-empty predicate names")
        if any(value not in spec.predicates for value in mapping):
            raise ValueError("predicate mapping contains a predicate outside LaneSpec")
        if any(not isinstance(feature, str) or not feature for feature in mapping.values()):
            raise ValueError("feature names must be non-empty strings")
        thresholds = dict(boolean_thresholds or {})
        if set(thresholds) - set(mapping):
            raise ValueError("boolean_thresholds contains an unmapped predicate")
        for predicate, threshold in thresholds.items():
            if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
                raise ValueError("boolean thresholds must be finite numbers")
            if not __import__("math").isfinite(float(threshold)):
                raise ValueError("boolean thresholds must be finite numbers")
        self._spec = spec
        self.predicate_features = mapping
        self.boolean_thresholds = {key: float(value) for key, value in thresholds.items()}
        self.invert_boolean = frozenset(invert_boolean)
        if self.invert_boolean - set(mapping):
            raise ValueError("invert_boolean contains an unmapped predicate")
        self._contract_digest = digest({
            "schema": "pixel.feature-rule-lane.v1",
            "lane_spec_digest": spec.contract_digest,
            "predicate_features": dict(sorted(mapping.items())),
            "boolean_thresholds": dict(sorted(self.boolean_thresholds.items())),
            "invert_boolean": sorted(self.invert_boolean),
        })

    @property
    def spec(self) -> LaneSpec:
        return self._spec

    @property
    def contract_digest(self) -> str:
        return self._contract_digest

    def observe_batch(
        self,
        tokens: Sequence[AdaptiveToken],
        predicates_by_token: Mapping[str, Sequence[str]],
        intention: IntentionSpec,
    ) -> tuple[LaneObservation, ...]:
        results = []
        for token in tokens:
            if not token.verify():
                raise ValueError("lane received an invalid adaptive token")
            if (
                token.intention_id != intention.intention_id
                or token.intention_revision != intention.revision
                or token.ground_version != intention.ground_version
            ):
                raise ValueError("lane received a token from another Ground or Intention")
            requested = tuple(dict.fromkeys(predicates_by_token.get(token.token_id, ())))
            for predicate in requested:
                if predicate not in self._spec.predicates:
                    raise ValueError("scheduler requested an unsupported predicate")
                feature = self.predicate_features.get(predicate)
                if feature is None or feature not in token.features:
                    continue
                value = token.features[feature]
                if predicate in self.boolean_thresholds:
                    value = bool(float(value) >= self.boolean_thresholds[predicate])
                    if predicate in self.invert_boolean:
                        value = not value
                results.append(LaneObservation(
                    lane_id=self._spec.lane_id,
                    lane_contract_digest=self.contract_digest,
                    token_id=token.token_id,
                    token_digest=token.token_digest,
                    source_id=token.source_id,
                    source_revision=token.source_revision,
                    source_revision_id=token.source_revision_id,
                    ground_version=token.ground_version,
                    intention_id=token.intention_id,
                    intention_revision=token.intention_revision,
                    predicate=predicate,
                    value=value,
                    confidence_ppm=self._spec.confidence_hint_ppm,
                    evidence_refs=token.evidence_refs,
                ))
        return tuple(results)


class StructuralVisionNoveltyAdapter:
    """Use Structural-Vision OnlineObserver as a predictive scheduling signal.

    The signal is deliberately not emitted as a structural fact. It can raise
    inspection priority; it cannot satisfy an Intention predicate or overwrite
    a specialist result. Structural-Vision remains independently versioned.
    """

    def __init__(self, observer=None, *, dimension: int = 64, stream_id: str = "pixel009"):
        if observer is None:
            try:
                from structural_vision.streaming import OnlineObserver
            except ImportError as exc:
                raise RuntimeError(
                    "Structural-Vision is optional; install its pinned package "
                    "or inject a compatible OnlineObserver"
                ) from exc
            observer = OnlineObserver(dimension=dimension, stream_id=stream_id)
        if not callable(getattr(observer, "observe", None)):
            raise TypeError("observer must expose observe(ObservationUnit)")
        self.observer = observer
        self.stream_id = getattr(observer, "stream_id", stream_id)

    def observe(self, token: AdaptiveToken) -> NoveltyReceipt:
        if not token.verify():
            raise ValueError("novelty adapter received an invalid token")
        try:
            from structural_vision.models import ObservationUnit, Provenance
        except ImportError as exc:
            raise RuntimeError(
                "Structural-Vision's ObservationUnit model is unavailable"
            ) from exc
        unit = ObservationUnit(
            id=token.token_id,
            modality=token.modality,
            kind=token.token_kind,
            features={
                key: float(value)
                for key, value in token.features.items()
                if key not in {"grid_x.min", "grid_x.max", "grid_y.min", "grid_y.max"}
            },
            position={
                key: float(value)
                for key, value in token.position.items()
                if not key.endswith(".min") and not key.endswith(".max")
            },
            provenance=Provenance(
                source=token.source_id,
                locator=token.evidence_refs[0],
            ),
            metadata={
                "token_digest": token.token_digest,
                "source_revision_id": token.source_revision_id,
                "evidence_refs": list(token.evidence_refs),
                "ground_version": token.ground_version,
                "intention_id": token.intention_id,
                "intention_revision": token.intention_revision,
            },
        )
        step = self.observer.observe(unit)
        route = step.route.value if hasattr(step.route, "value") else str(step.route)
        ratio = step.surprise_ratio
        if ratio is None:
            novelty_ppm = 0
        else:
            novelty_ppm = int(round(min(1.0, max(0.0, (ratio - 1.0) / 3.0)) * 1_000_000))
        return NoveltyReceipt(
            token_id=token.token_id,
            stream_id=step.stream_id,
            sequence=step.sequence,
            route=route,
            residual=step.residual,
            surprise_ratio=ratio,
            novelty_ppm=novelty_ppm,
            settled=bool(step.settled),
            source_revision_id=token.source_revision_id,
            ground_version=token.ground_version,
            intention_id=token.intention_id,
            intention_revision=token.intention_revision,
        )

    def state_dict(self) -> dict:
        method = getattr(self.observer, "state_dict", None)
        if not callable(method):
            raise TypeError("wrapped observer does not expose state_dict")
        return method()

    def load_state_dict(self, state: Mapping) -> None:
        method = getattr(self.observer, "load_state_dict", None)
        if not callable(method):
            raise TypeError("wrapped observer does not expose load_state_dict")
        method(state)


class ModelHypothesisLane:
    """Wrap a model family while keeping uncertified outputs explicitly hypothetical.

    This is the V.I.P-compatible seam: an operator callback can expose a
    morphogen, sheaf, phase-coherence, or topological prediction. Without an
    independent verifier returning True, its output remains a hypothesis and
    cannot satisfy an Intention's measurement requirement.
    """

    def __init__(
        self,
        spec: LaneSpec,
        propose: Callable[[AdaptiveToken, str, IntentionSpec], object],
        *,
        model_contract_digest: str,
        verifier: Callable[[AdaptiveToken, str, object], bool] | None = None,
        verifier_contract_digest: str | None = None,
    ):
        if not isinstance(spec, LaneSpec):
            raise TypeError("spec must be LaneSpec")
        if not callable(propose):
            raise TypeError("propose must be callable")
        if verifier is not None and not callable(verifier):
            raise TypeError("verifier must be callable")
        if (
            not isinstance(model_contract_digest, str)
            or len(model_contract_digest) != 64
            or any(ch not in "0123456789abcdef" for ch in model_contract_digest)
        ):
            raise ValueError("model_contract_digest must be a lowercase SHA-256 digest")
        if verifier is not None:
            if (
                not isinstance(verifier_contract_digest, str)
                or len(verifier_contract_digest) != 64
                or any(ch not in "0123456789abcdef" for ch in verifier_contract_digest)
            ):
                raise ValueError("a verifier requires its own contract digest")
        elif verifier_contract_digest is not None:
            raise ValueError("verifier_contract_digest requires a verifier")
        self._spec = spec
        self._contract_digest = digest({
            "schema": "pixel.model-hypothesis-lane.v1",
            "lane_spec_digest": spec.contract_digest,
            "model_contract_digest": model_contract_digest,
            "verifier_contract_digest": verifier_contract_digest,
            "has_verifier": verifier is not None,
        })
        self.propose = propose
        self.verifier = verifier

    @property
    def spec(self) -> LaneSpec:
        return self._spec

    @property
    def contract_digest(self) -> str:
        return self._contract_digest

    def observe_batch(
        self,
        tokens: Sequence[AdaptiveToken],
        predicates_by_token: Mapping[str, Sequence[str]],
        intention: IntentionSpec,
    ) -> tuple[LaneObservation, ...]:
        results = []
        for token in tokens:
            if not token.verify():
                raise ValueError("model lane received an invalid token")
            if (
                token.intention_id != intention.intention_id
                or token.intention_revision != intention.revision
                or token.ground_version != intention.ground_version
            ):
                raise ValueError("model lane received a token from another Ground or Intention")
            for predicate in predicates_by_token.get(token.token_id, ()):
                if predicate not in self._spec.predicates:
                    raise ValueError("scheduler requested an unsupported model predicate")
                proposal = self.propose(token, predicate, intention)
                if proposal is None:
                    continue
                is_verified = self.verifier is not None and bool(
                    self.verifier(token, predicate, proposal)
                )
                value = proposal.get("value") if isinstance(proposal, Mapping) and "value" in proposal else proposal
                confidence = (
                    int(proposal.get("confidence_ppm", self._spec.confidence_hint_ppm))
                    if isinstance(proposal, Mapping)
                    else self._spec.confidence_hint_ppm
                )
                results.append(LaneObservation(
                    lane_id=self._spec.lane_id,
                    lane_contract_digest=self.contract_digest,
                    token_id=token.token_id,
                    token_digest=token.token_digest,
                    source_id=token.source_id,
                    source_revision=token.source_revision,
                    source_revision_id=token.source_revision_id,
                    ground_version=token.ground_version,
                    intention_id=token.intention_id,
                    intention_revision=token.intention_revision,
                    predicate=predicate,
                    value=value,
                    confidence_ppm=confidence,
                    evidence_refs=token.evidence_refs,
                    status="verified" if is_verified else "hypothesis",
                ))
        return tuple(results)


@dataclass(frozen=True)
class AssociativeHint:
    """Advisory retrieval result; it is not a source observation or a claim."""

    accepted: bool
    similarity_ppm: int
    archive_size: int

    def __post_init__(self):
        if type(self.accepted) is not bool:
            raise ValueError("accepted must be a boolean")
        if type(self.similarity_ppm) is not int or not 0 <= self.similarity_ppm <= 1_000_000:
            raise ValueError("similarity_ppm must be in [0, 1,000,000]")
        if type(self.archive_size) is not int or self.archive_size < 0:
            raise ValueError("archive_size must be non-negative")


class SummerDeltaHintAdapter:
    """Use SummerDeltaAttention only as bounded associative scheduling context.

    The adapter does not turn a retrieved value into a structural fact. The
    exact source/evidence graph remains StructuralMemory's responsibility.
    Key/value encoders are supplied by the caller because the correct
    embedding geometry is task-dependent.
    """

    def __init__(
        self,
        engine,
        *,
        key_encoder: Callable[[AdaptiveToken], object],
        value_encoder: Callable[[AdaptiveToken], object] | None = None,
    ):
        if not callable(getattr(engine, "read", None)) or not callable(getattr(engine, "write", None)):
            raise TypeError("engine must expose SummerDeltaAttention read/write methods")
        if not callable(key_encoder):
            raise TypeError("key_encoder must be callable")
        if value_encoder is not None and not callable(value_encoder):
            raise TypeError("value_encoder must be callable")
        self.engine = engine
        self.key_encoder = key_encoder
        self.value_encoder = value_encoder

    @staticmethod
    def _vector(value, name: str):
        try:
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("SummerDelta hint adapter requires NumPy") from exc
        vector = np.asarray(value, dtype=float)
        if vector.ndim != 1 or vector.size < 1 or not np.isfinite(vector).all():
            raise ValueError(name + " must encode a finite one-dimensional vector")
        if float(np.linalg.norm(vector)) == 0.0:
            raise ValueError(name + " must have non-zero norm")
        return vector

    def query(self, token: AdaptiveToken) -> AssociativeHint:
        if not token.verify():
            raise ValueError("associative hint query requires a valid token")
        key = self._vector(self.key_encoder(token), "key")
        _value, info = self.engine.read(key, details=True)
        accepted = bool(info.get("accepted", False))
        similarity = info.get("similarity")
        if similarity is None or not math.isfinite(float(similarity)):
            similarity_ppm = 0
        else:
            similarity_ppm = max(0, min(1_000_000, int(round(float(similarity) * 1_000_000))))
        return AssociativeHint(
            accepted=accepted,
            similarity_ppm=similarity_ppm,
            archive_size=int(info.get("archive_size", 0)),
        )

    def write(self, token: AdaptiveToken) -> None:
        if self.value_encoder is None:
            raise RuntimeError("value_encoder is required before writing associative memory")
        if not token.verify():
            raise ValueError("associative hint write requires a valid token")
        key = self._vector(self.key_encoder(token), "key")
        value = self._vector(self.value_encoder(token), "value")
        self.engine.write(key, value)


def _values_conflict(values: Sequence[LaneObservation]) -> bool:
    if len(values) < 2:
        return False
    digests = {item.value_digest for item in values}
    return len(digests) > 1


def evaluate_sufficiency(
    token: AdaptiveToken,
    intention: IntentionSpec,
    observations: Sequence[LaneObservation],
) -> SufficiencyReceipt:
    """Evaluate task coverage without majority vote or last-writer-wins."""
    if not token.verify():
        raise ValueError("cannot assess sufficiency for an invalid token")
    if (
        token.intention_id != intention.intention_id
        or token.intention_revision != intention.revision
        or token.ground_version != intention.ground_version
    ):
        raise ValueError("token does not belong to the requested Ground/Intention")

    grouped: dict[str, list[LaneObservation]] = {
        predicate: [] for predicate in intention.required_predicates
    }
    for item in observations:
        if not isinstance(item, LaneObservation):
            raise TypeError("observations must contain LaneObservation values")
        if (
            item.token_id != token.token_id
            or item.token_digest != token.token_digest
            or item.source_id != token.source_id
            or item.source_revision != token.source_revision
            or item.source_revision_id != token.source_revision_id
            or item.ground_version != token.ground_version
            or item.intention_id != intention.intention_id
            or item.intention_revision != intention.revision
            or item.evidence_refs != token.evidence_refs
        ):
            raise ValueError("stale or mismatched observer result cannot enter sufficiency")
        if item.predicate not in grouped:
            raise ValueError("observer returned a predicate outside the active Intention")
        if item.status in {"observed", "verified"} and item.confidence_ppm >= intention.min_confidence_ppm:
            grouped[item.predicate].append(item)

    covered = []
    missing = []
    conflicts = []
    witnesses = {}
    for predicate in intention.required_predicates:
        results = grouped[predicate]
        independent_lanes = tuple(sorted({item.lane_id for item in results}))
        witnesses[predicate] = independent_lanes
        if _values_conflict(results):
            conflicts.append(predicate)
            continue
        if len(independent_lanes) >= intention.witnesses_for(predicate):
            covered.append(predicate)
        else:
            missing.append(predicate)

    if conflicts:
        status = SufficiencyStatus.CONFLICT
    elif missing:
        status = SufficiencyStatus.UNDER_OBSERVED
    else:
        status = SufficiencyStatus.SUFFICIENT

    witness_observation_digests = {
        predicate: tuple(sorted(item.observation_digest for item in grouped[predicate]))
        for predicate in intention.required_predicates
    }
    body = {
        "schema": "pixel.sufficiency-receipt.v1",
        "token_id": token.token_id,
        "token_digest": token.token_digest,
        "source_revision_id": token.source_revision_id,
        "ground_version": token.ground_version,
        "intention_id": intention.intention_id,
        "intention_revision": intention.revision,
        "status": status.value,
        "covered_predicates": covered,
        "missing_predicates": missing,
        "conflicting_predicates": conflicts,
        "witness_lanes": {key: list(value) for key, value in sorted(witnesses.items())},
        "witness_observation_digests": {
            key: list(value)
            for key, value in sorted(witness_observation_digests.items())
        },
    }
    receipt = SufficiencyReceipt(
        token_id=token.token_id,
        token_digest=token.token_digest,
        source_revision_id=token.source_revision_id,
        ground_version=token.ground_version,
        intention_id=intention.intention_id,
        intention_revision=intention.revision,
        status=status,
        covered_predicates=tuple(covered),
        missing_predicates=tuple(missing),
        conflicting_predicates=tuple(conflicts),
        witness_lanes=witnesses,
        witness_observation_digests=witness_observation_digests,
        receipt_digest=digest(body),
    )
    if not receipt.verify():
        raise AssertionError("constructed sufficiency receipt failed digest verification")
    return receipt


__all__ = [
    "ObservationLane", "FeatureRuleLane", "StructuralVisionNoveltyAdapter",
    "ModelHypothesisLane", "AssociativeHint", "SummerDeltaHintAdapter",
    "evaluate_sufficiency",
]
