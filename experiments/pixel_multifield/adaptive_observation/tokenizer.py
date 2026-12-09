"""Online adaptive coalescing and explicit refinement of source-linked units."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import digest
from .contracts import AdaptiveToken, ObservationUnit


_COMPLEXITY_FEATURES = (
    "edge_energy",
    "boundary_energy",
    "motion_energy",
    "occlusion_entropy",
    "texture_entropy",
    "semantic_salience",
    "task_relevance",
    "surprise",
    "novelty",
)


@dataclass(frozen=True)
class TokenizerConfig:
    """Thresholds are task-local controls, not universal image semantics."""

    max_units_per_token: int = 16
    split_complexity_threshold: float = 0.62
    feature_change_threshold: float = 0.38
    event_singletons: bool = True
    require_contiguous_sequences: bool = True

    def __post_init__(self):
        if type(self.max_units_per_token) is not int or self.max_units_per_token < 1:
            raise ValueError("max_units_per_token must be positive")
        for name, value in (
            ("split_complexity_threshold", self.split_complexity_threshold),
            ("feature_change_threshold", self.feature_change_threshold),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(name + " must be finite and in [0, 1]")
            if not 0.0 <= float(value) <= 1.0:
                raise ValueError(name + " must be finite and in [0, 1]")


class AdaptiveTokenizer:
    """Online, source-preserving region/event tokenization.

    Quiet adjacent units can coalesce. Discontinuities, high local complexity,
    and explicit event flags force boundaries. Every output records all input
    unit IDs, evidence references and frame digests; tokenization never deletes
    or rewrites source evidence.
    """

    def __init__(self, config: TokenizerConfig | None = None):
        self.config = config or TokenizerConfig()
        self._pending: list[ObservationUnit] = []
        self._context: tuple[str, int, str, str, str, int] | None = None
        self._last_sequence: int | None = None
        self._emitted_tokens = 0
        self._emitted_units = 0

    @property
    def pending_units(self) -> int:
        return len(self._pending)

    def metrics(self) -> dict[str, int | float]:
        return {
            "pending_units": len(self._pending),
            "emitted_tokens": self._emitted_tokens,
            "emitted_units": self._emitted_units,
            "coalescing_ratio": (
                self._emitted_units / self._emitted_tokens
                if self._emitted_tokens else 0.0
            ),
        }

    @staticmethod
    def _bounded_feature(value: float) -> float:
        # Energy and salience signals may come from several modality adapters.
        # Their declared [0,1] interpretation is clipped here for scheduling,
        # while the original feature value remains intact in the token.
        return min(1.0, max(0.0, float(value)))

    @classmethod
    def unit_complexity(cls, unit: ObservationUnit) -> float:
        candidates = [
            cls._bounded_feature(unit.features[name])
            for name in _COMPLEXITY_FEATURES
            if name in unit.features
        ]
        return max(candidates, default=0.0)

    @classmethod
    def unit_novelty(cls, unit: ObservationUnit) -> float:
        candidates = [
            cls._bounded_feature(unit.features[name])
            for name in ("novelty", "surprise", "prediction_error", "residual_norm")
            if name in unit.features
        ]
        return max(candidates, default=0.0)

    @staticmethod
    def _feature_delta(left: ObservationUnit, right: ObservationUnit) -> float:
        shared = sorted(set(left.features).intersection(right.features))
        if not shared:
            return 0.0
        differences = []
        for name in shared:
            a = float(left.features[name])
            b = float(right.features[name])
            scale = max(1.0, abs(a), abs(b))
            differences.append(abs(a - b) / scale)
        return max(differences, default=0.0)

    @staticmethod
    def _spatially_adjacent(left: ObservationUnit, right: ObservationUnit) -> bool:
        left_grid = ("grid_x" in left.position, "grid_y" in left.position)
        right_grid = ("grid_x" in right.position, "grid_y" in right.position)
        if not any(left_grid) and not any(right_grid):
            return True
        if left_grid != (True, True) or right_grid != (True, True):
            return False
        return (
            int(left.position["grid_y"]) == int(right.position["grid_y"])
            and int(right.position["grid_x"]) == int(left.position["grid_x"]) + 1
        )

    def _must_split_before(self, unit: ObservationUnit) -> bool:
        if not self._pending:
            return False
        previous = self._pending[-1]
        if previous.context_key != unit.context_key:
            return True
        if previous.modality != unit.modality or previous.frame_index != unit.frame_index:
            return True
        if self.config.require_contiguous_sequences and unit.sequence != previous.sequence + 1:
            return True
        if not self._spatially_adjacent(previous, unit):
            return True
        if self.unit_complexity(previous) >= self.config.split_complexity_threshold:
            return True
        if self.unit_complexity(unit) >= self.config.split_complexity_threshold:
            return True
        if previous.event_flags or unit.event_flags:
            return True
        return self._feature_delta(previous, unit) >= self.config.feature_change_threshold

    def _make_token(
        self,
        units: Sequence[ObservationUnit],
        *,
        token_kind: str,
        parent_token_id: str | None = None,
    ) -> AdaptiveToken:
        units = tuple(units)
        if not units:
            raise ValueError("cannot form a token without source units")
        first = units[0]
        if any(unit.context_key != first.context_key for unit in units):
            raise ValueError("adaptive token cannot cross source/Ground/Intention revisions")
        if any(unit.frame_index != first.frame_index for unit in units):
            raise ValueError("adaptive token cannot cross source frames")
        if any(a.sequence >= b.sequence for a, b in zip(units, units[1:])):
            raise ValueError("token members must be strictly sequence ordered")

        feature_names = sorted({name for unit in units for name in unit.features})
        features = {}
        for name in feature_names:
            values = [float(unit.features[name]) for unit in units if name in unit.features]
            features[name] = sum(values) / len(values)
            features[name + ".min"] = min(values)
            features[name + ".max"] = max(values)

        position_names = sorted({name for unit in units for name in unit.position})
        position = {}
        for name in position_names:
            values = [float(unit.position[name]) for unit in units if name in unit.position]
            position[name] = sum(values) / len(values)
            position[name + ".min"] = min(values)
            position[name + ".max"] = max(values)

        complexity = max(self.unit_complexity(unit) for unit in units)
        novelty = max(self.unit_novelty(unit) for unit in units)
        flags = tuple(sorted({flag for unit in units for flag in unit.event_flags}))
        unit_ids = tuple(unit.unit_id for unit in units)
        evidence_refs = tuple(unit.evidence_ref for unit in units)
        frame_digests = tuple(unit.frame_digest for unit in units)
        estimated_bytes = sum(unit.estimated_payload_bytes for unit in units)

        identity = {
            "schema": "pixel.adaptive-token-identity.v1",
            "source_id": first.source_id,
            "source_revision": first.source_revision,
            "source_revision_id": first.source_revision_id,
            "ground_version": first.ground_version,
            "intention_id": first.intention_id,
            "intention_revision": first.intention_revision,
            "modality": first.modality,
            "token_kind": token_kind,
            "frame_index": first.frame_index,
            "first_sequence": units[0].sequence,
            "last_sequence": units[-1].sequence,
            "unit_ids": list(unit_ids),
            "parent_token_id": parent_token_id,
        }
        token_id = digest(identity)
        body = {
            "schema": "pixel.adaptive-token.v1",
            "token_id": token_id,
            "source_id": first.source_id,
            "source_revision": first.source_revision,
            "source_revision_id": first.source_revision_id,
            "ground_version": first.ground_version,
            "intention_id": first.intention_id,
            "intention_revision": first.intention_revision,
            "modality": first.modality,
            "token_kind": token_kind,
            "frame_index": first.frame_index,
            "first_sequence": units[0].sequence,
            "last_sequence": units[-1].sequence,
            "unit_ids": list(unit_ids),
            "evidence_refs": list(evidence_refs),
            "frame_digests": list(frame_digests),
            "features": dict(sorted(features.items())),
            "position": dict(sorted(position.items())),
            "event_flags": list(flags),
            "complexity": complexity,
            "novelty": novelty,
            "resolution_units": len(units),
            "estimated_bytes": estimated_bytes,
            "parent_token_id": parent_token_id,
        }
        token = AdaptiveToken(
            token_id=token_id,
            token_digest=digest(body),
            source_id=first.source_id,
            source_revision=first.source_revision,
            source_revision_id=first.source_revision_id,
            ground_version=first.ground_version,
            intention_id=first.intention_id,
            intention_revision=first.intention_revision,
            modality=first.modality,
            token_kind=token_kind,
            frame_index=first.frame_index,
            first_sequence=units[0].sequence,
            last_sequence=units[-1].sequence,
            unit_ids=unit_ids,
            evidence_refs=evidence_refs,
            frame_digests=frame_digests,
            features=features,
            position=position,
            event_flags=flags,
            complexity=complexity,
            novelty=novelty,
            resolution_units=len(units),
            estimated_bytes=estimated_bytes,
            parent_token_id=parent_token_id,
        )
        if not token.verify():
            raise AssertionError("constructed adaptive token failed its own digest check")
        self._emitted_tokens += 1
        self._emitted_units += len(units)
        return token

    def _flush_pending(self) -> AdaptiveToken | None:
        if not self._pending:
            return None
        units = tuple(self._pending)
        self._pending.clear()
        return self._make_token(units, token_kind="aggregate" if len(units) > 1 else "patch")

    def push(self, unit: ObservationUnit) -> tuple[AdaptiveToken, ...]:
        if not isinstance(unit, ObservationUnit):
            raise TypeError("AdaptiveTokenizer accepts ObservationUnit values")
        if self._last_sequence is not None and unit.sequence <= self._last_sequence:
            raise ValueError("observation unit sequence must strictly increase")
        emitted: list[AdaptiveToken] = []
        if self._context is not None and unit.context_key != self._context:
            token = self._flush_pending()
            if token is not None:
                emitted.append(token)
        if self._must_split_before(unit):
            token = self._flush_pending()
            if token is not None:
                emitted.append(token)

        is_event = bool(unit.event_flags) or (
            self.unit_complexity(unit) >= self.config.split_complexity_threshold
        )
        if is_event and self.config.event_singletons:
            token = self._make_token((unit,), token_kind="event")
            emitted.append(token)
        else:
            self._pending.append(unit)
            if len(self._pending) >= self.config.max_units_per_token:
                token = self._flush_pending()
                if token is not None:
                    emitted.append(token)
        self._context = unit.context_key
        self._last_sequence = unit.sequence
        return tuple(emitted)

    def push_many(self, units: Iterable[ObservationUnit]) -> tuple[AdaptiveToken, ...]:
        emitted: list[AdaptiveToken] = []
        for unit in units:
            emitted.extend(self.push(unit))
        return tuple(emitted)

    def flush(self) -> tuple[AdaptiveToken, ...]:
        token = self._flush_pending()
        return () if token is None else (token,)

    def refine(
        self,
        token: AdaptiveToken,
        source_units: Sequence[ObservationUnit],
        *,
        max_units_per_child: int = 1,
    ) -> tuple[AdaptiveToken, ...]:
        """Re-tokenize exactly the parent's units at a finer resolution.

        The caller must reacquire or provide the source-linked units. This
        method rejects missing, extra, reordered, or revision-mismatched
        evidence rather than manufacturing child tokens from aggregate means.
        """
        if not isinstance(token, AdaptiveToken) or not token.verify():
            raise ValueError("parent token is invalid")
        if type(max_units_per_child) is not int or max_units_per_child < 1:
            raise ValueError("max_units_per_child must be positive")
        units = tuple(source_units)
        if tuple(unit.unit_id for unit in units) != token.unit_ids:
            raise ValueError("refinement units must exactly reproduce the parent's member order")
        if any(unit.context_key != token.context_key for unit in units):
            raise ValueError("refinement evidence differs from parent source/Ground/Intention")
        if tuple(unit.evidence_ref for unit in units) != token.evidence_refs:
            raise ValueError("refinement evidence references differ from parent")
        if tuple(unit.frame_digest for unit in units) != token.frame_digests:
            raise ValueError("refinement frame digests differ from parent")

        children = []
        for start in range(0, len(units), max_units_per_child):
            group = units[start:start + max_units_per_child]
            kind = "refined" if len(group) == 1 else "aggregate"
            children.append(self._make_token(
                group, token_kind=kind, parent_token_id=token.token_id
            ))
        flattened = tuple(unit_id for child in children for unit_id in child.unit_ids)
        if flattened != token.unit_ids:
            raise AssertionError("refinement failed exact partition coverage")
        return tuple(children)


__all__ = ["TokenizerConfig", "AdaptiveTokenizer"]
