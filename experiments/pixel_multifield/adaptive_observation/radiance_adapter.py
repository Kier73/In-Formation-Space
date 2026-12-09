"""Bridge reversible radiance frames into source-linked adaptive observation units."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import math
from typing import Callable, Iterable, Mapping, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import digest
from experiments.pixel_multifield.streaming_radiance.protocol import RAW_CHANNEL, RadianceFrame
from .contracts import IntentionSpec, ObservationUnit


@dataclass(frozen=True)
class ObservationDescription:
    """One modality adapter's measurement of a source-linked region/window."""

    kind: str
    features: Mapping[str, float]
    position: Mapping[str, float] = field(default_factory=dict)
    event_flags: tuple[str, ...] = ()
    estimated_payload_bytes: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or not self.kind:
            raise ValueError("kind must be a non-empty string")
        if not isinstance(self.features, Mapping) or not self.features:
            raise ValueError("features must be a non-empty mapping")
        if not isinstance(self.position, Mapping):
            raise TypeError("position must be a mapping")
        if type(self.estimated_payload_bytes) is not int or self.estimated_payload_bytes < 0:
            raise ValueError("estimated_payload_bytes must be non-negative")
        for collection_name, collection in (("features", self.features), ("position", self.position)):
            for name, value in collection.items():
                if not isinstance(name, str) or not name:
                    raise ValueError(collection_name + " keys must be non-empty strings")
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError(collection_name + " values must be numeric")
                if not math.isfinite(float(value)):
                    raise ValueError(collection_name + " values must be finite")
        if any(not isinstance(flag, str) or not flag for flag in self.event_flags):
            raise ValueError("event_flags must contain non-empty strings")


Extractor = Callable[[RadianceFrame], Iterable[ObservationDescription]]


class RadianceObservationAdapter:
    """Translate raw PXRD frames into monotonic source-linked observation units.

    The adapter does not decode a universal file format. The injected
    modality-specific extractor decides what measurements can be made from a
    raw source frame. This class pins those measurements to the exact frame,
    source revision, Ground, and Intention.
    """

    STATE_VERSION = 1

    def __init__(
        self,
        *,
        modality: str,
        extractor_id: str,
        extractor: Extractor,
        intention: IntentionSpec,
        extractor_contract_digest: str | None = None,
        next_unit_sequence: int = 0,
    ):
        if not isinstance(modality, str) or not modality:
            raise ValueError("modality must be non-empty")
        if not isinstance(extractor_id, str) or not extractor_id:
            raise ValueError("extractor_id must be non-empty")
        if not callable(extractor):
            raise TypeError("extractor must be callable")
        if not isinstance(intention, IntentionSpec):
            raise TypeError("intention must be IntentionSpec")
        if type(next_unit_sequence) is not int or next_unit_sequence < 0:
            raise ValueError("next_unit_sequence must be non-negative")
        if extractor_contract_digest is None:
            extractor_contract_digest = getattr(extractor, "contract_digest", None)
        if (
            not isinstance(extractor_contract_digest, str)
            or len(extractor_contract_digest) != 64
            or any(ch not in "0123456789abcdef" for ch in extractor_contract_digest)
        ):
            raise ValueError(
                "extractor must expose a stable contract_digest or supply extractor_contract_digest"
            )
        self.modality = modality
        self.extractor_id = extractor_id
        self.extractor = extractor
        self.extractor_contract_digest = extractor_contract_digest
        self.intention = intention
        self.next_unit_sequence = next_unit_sequence
        self._stream_id: str | None = None
        self._source_id: str | None = None
        self._source_revision: int | None = None
        self._source_revision_id: str | None = None
        self._last_raw_frame_sequence: int | None = None
        self._configuration_digest = digest({
            "schema": "pixel.radiance-observation-adapter.v1",
            "modality": modality,
            "extractor_id": extractor_id,
            "extractor_contract_digest": extractor_contract_digest,
            "intention_id": intention.intention_id,
            "intention_revision": intention.revision,
            "ground_version": intention.ground_version,
        })

    @property
    def configuration_digest(self) -> str:
        return self._configuration_digest

    def observe(self, frame: RadianceFrame) -> tuple[ObservationUnit, ...]:
        if not isinstance(frame, RadianceFrame):
            raise TypeError("adapter accepts RadianceFrame values")
        if frame.channel != RAW_CHANNEL:
            return ()
        if (
            frame.ground_version != self.intention.ground_version
            or frame.intention_id != self.intention.intention_id
            or frame.intention_revision != self.intention.revision
        ):
            raise ValueError("radiance frame belongs to another Ground or Intention")
        if self._last_raw_frame_sequence is not None and frame.sequence <= self._last_raw_frame_sequence:
            raise ValueError("raw radiance frame sequence must strictly increase")

        context = (
            frame.stream_id,
            frame.source_id,
            frame.source_revision,
            frame.source_revision_id,
        )
        expected = (
            self._stream_id,
            self._source_id,
            self._source_revision,
            self._source_revision_id,
        )
        if self._stream_id is not None and context != expected:
            raise ValueError("radiance source or revision changed inside one adapter stream")

        descriptions = tuple(self.extractor(frame))
        units = []
        for local_index, description in enumerate(descriptions):
            if not isinstance(description, ObservationDescription):
                raise TypeError("extractor must yield ObservationDescription values")
            sequence = self.next_unit_sequence
            evidence_ref = (
                f"radiance://{frame.stream_id}/frame/{frame.sequence}"
                f"/offset/{frame.offset}/unit/{local_index}"
            )
            units.append(ObservationUnit(
                unit_id=f"{frame.stream_id}:observation-unit:{sequence:012d}",
                source_id=frame.source_id,
                source_revision=frame.source_revision,
                source_revision_id=frame.source_revision_id,
                ground_version=frame.ground_version,
                intention_id=frame.intention_id,
                intention_revision=frame.intention_revision,
                sequence=sequence,
                frame_index=frame.sequence,
                modality=self.modality,
                kind=description.kind,
                evidence_ref=evidence_ref,
                frame_digest=frame.payload_digest,
                features=description.features,
                position=description.position,
                event_flags=description.event_flags,
                estimated_payload_bytes=description.estimated_payload_bytes,
            ))
            self.next_unit_sequence += 1

        self._stream_id = frame.stream_id
        self._source_id = frame.source_id
        self._source_revision = frame.source_revision
        self._source_revision_id = frame.source_revision_id
        self._last_raw_frame_sequence = frame.sequence
        return tuple(units)

    def state_dict(self) -> dict:
        if self._stream_id is None:
            stream_context = None
        else:
            stream_context = {
                "stream_id": self._stream_id,
                "source_id": self._source_id,
                "source_revision": self._source_revision,
                "source_revision_id": self._source_revision_id,
                "last_raw_frame_sequence": self._last_raw_frame_sequence,
            }
        return {
            "version": self.STATE_VERSION,
            "configuration_digest": self._configuration_digest,
            "modality": self.modality,
            "extractor_id": self.extractor_id,
            "extractor_contract_digest": self.extractor_contract_digest,
            "next_unit_sequence": self.next_unit_sequence,
            "stream_context": stream_context,
        }

    def load_state_dict(self, state: Mapping) -> None:
        if not isinstance(state, Mapping):
            raise TypeError("state must be a mapping")
        if state.get("version") != self.STATE_VERSION:
            raise ValueError("unsupported radiance observation adapter state version")
        if state.get("configuration_digest") != self._configuration_digest:
            raise ValueError("radiance observation adapter configuration mismatch")
        if (
            state.get("modality") != self.modality
            or state.get("extractor_id") != self.extractor_id
            or state.get("extractor_contract_digest") != self.extractor_contract_digest
        ):
            raise ValueError("radiance observation adapter identity/configuration mismatch")
        sequence = state.get("next_unit_sequence")
        if type(sequence) is not int or sequence < 0:
            raise ValueError("next_unit_sequence is invalid")
        context = state.get("stream_context")
        if context is None:
            self._stream_id = None
            self._source_id = None
            self._source_revision = None
            self._source_revision_id = None
            self._last_raw_frame_sequence = None
        else:
            expected = {
                "stream_id", "source_id", "source_revision",
                "source_revision_id", "last_raw_frame_sequence",
            }
            if not isinstance(context, Mapping) or set(context) != expected:
                raise ValueError("stream context schema mismatch")
            for name in ("stream_id", "source_id"):
                if not isinstance(context[name], str) or not context[name]:
                    raise ValueError("stream context " + name + " is invalid")
            if type(context["source_revision"]) is not int or context["source_revision"] < 0:
                raise ValueError("stream context source revision is invalid")
            if type(context["last_raw_frame_sequence"]) is not int or context["last_raw_frame_sequence"] < 0:
                raise ValueError("stream context last frame sequence is invalid")
            revision_id = context["source_revision_id"]
            if (
                not isinstance(revision_id, str)
                or len(revision_id) != 64
                or any(ch not in "0123456789abcdef" for ch in revision_id)
            ):
                raise ValueError("stream context source revision digest is invalid")
            self._stream_id = context["stream_id"]
            self._source_id = context["source_id"]
            self._source_revision = context["source_revision"]
            self._source_revision_id = revision_id
            self._last_raw_frame_sequence = context["last_raw_frame_sequence"]
        self.next_unit_sequence = sequence


class RawByteWindowAdapter:
    """Deterministic byte-window statistics for arbitrary binary sources.

    It is a source-description baseline, not semantic parsing. A document,
    image, video, tensor, or HTML adapter can implement the same Extractor
    protocol and emit modality-specific regions instead.
    """

    def __init__(
        self,
        *,
        window_bytes: int = 256,
        high_transition_threshold: float = 0.88,
    ):
        if type(window_bytes) is not int or window_bytes < 1:
            raise ValueError("window_bytes must be positive")
        if isinstance(high_transition_threshold, bool) or not isinstance(high_transition_threshold, (int, float)):
            raise ValueError("high_transition_threshold must be finite")
        if not math.isfinite(float(high_transition_threshold)) or not 0.0 <= high_transition_threshold <= 1.0:
            raise ValueError("high_transition_threshold must be in [0, 1]")
        self.window_bytes = window_bytes
        self.high_transition_threshold = float(high_transition_threshold)
        self.contract_digest = digest({
            "schema": "pixel.raw-byte-window-extractor.v1",
            "window_bytes": self.window_bytes,
            "high_transition_threshold": self.high_transition_threshold,
        })

    def __call__(self, frame: RadianceFrame) -> tuple[ObservationDescription, ...]:
        if frame.channel != RAW_CHANNEL:
            return ()
        payload = frame.payload
        descriptions = []
        for local_index, start in enumerate(range(0, len(payload), self.window_bytes)):
            window = payload[start:start + self.window_bytes]
            if not window:
                continue
            counts = Counter(window)
            probabilities = [count / len(window) for count in counts.values()]
            entropy = -sum(p * math.log2(p) for p in probabilities) / 8.0
            mean = sum(window) / len(window) / 255.0
            variance = sum((byte / 255.0 - mean) ** 2 for byte in window) / len(window)
            std = math.sqrt(variance)
            zero_fraction = window.count(0) / len(window)
            printable_fraction = sum(1 for byte in window if 32 <= byte <= 126 or byte in (9, 10, 13)) / len(window)
            transitions = (
                sum(1 for left, right in zip(window, window[1:]) if left != right)
                / max(1, len(window) - 1)
            )
            dominant_fraction = max(counts.values()) / len(window)
            event_flags = (
                ("high-byte-transition",)
                if transitions >= self.high_transition_threshold and len(window) >= 4
                else ()
            )
            descriptions.append(ObservationDescription(
                kind="byte-window",
                features={
                    "byte_mean": mean,
                    "byte_std": std,
                    "byte_entropy": entropy,
                    "texture_entropy": entropy,
                    "zero_fraction": zero_fraction,
                    "printable_fraction": printable_fraction,
                    "byte_transition_rate": transitions,
                    "edge_energy": transitions,
                    "dominant_byte_fraction": dominant_fraction,
                    "task_relevance": 0.10,
                    "novelty": 0.0,
                },
                position={
                    "byte_offset": float(frame.offset + start),
                    "window_index": float(local_index),
                },
                event_flags=event_flags,
                estimated_payload_bytes=len(window),
            ))
        return tuple(descriptions)


__all__ = [
    "ObservationDescription", "RadianceObservationAdapter", "RawByteWindowAdapter",
]
