"""Bridge verified remote byte-window observations into PIX-009 ObservationUnits.

This is an optional adapter: the range planner remains transport-neutral,
while PIX-009 owns task-relative tokenization and lane scheduling. The bridge
never converts an unobserved byte range or a model prediction into evidence.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

try:
    from .adaptive_observer import AdaptiveByteObserver, ObservationError
except ImportError:  # unittest discovery with -s on this directory
    from adaptive_observer import AdaptiveByteObserver, ObservationError


def to_pixel009_observation_units(
    observer: AdaptiveByteObserver,
    *,
    source_id: str,
    source_revision: int,
    ground_version: str,
    intention_id: str,
    intention_revision: int,
    source_revision_id: str | None = None,
) -> tuple[Any, ...]:
    """Convert only recorded windows into source-linked PIX-009 ObservationUnits.

    PIX-009 is imported lazily so the byte-range planner can be used without
    the broader pixel research package. The caller supplies the source,
    Ground, and Intention identities; the bridge derives a revision digest
    from those identities and the planner's strong ETag/length.
    """
    if not isinstance(observer, AdaptiveByteObserver):
        raise ObservationError("observer must be an AdaptiveByteObserver")
    for value, label in (
        (source_id, "source_id"),
        (ground_version, "ground_version"),
        (intention_id, "intention_id"),
    ):
        if type(value) is not str or not value.strip():
            raise ObservationError(f"{label} must be non-empty text")
    if type(source_revision) is not int or source_revision < 0:
        raise ObservationError("source_revision must be a non-negative integer")
    if type(intention_revision) is not int or intention_revision < 0:
        raise ObservationError("intention_revision must be a non-negative integer")

    try:
        from experiments.pixel_multifield.adaptive_observation.contracts import ObservationUnit
    except ImportError as exc:
        raise ObservationError(
            "PIX-009 contracts are required for this optional bridge"
        ) from exc

    if source_revision_id is None:
        revision_body = {
            "schema": "ifs.pixel009.byte-source-revision.v1",
            "source_id": source_id,
            "source_revision": source_revision,
            "source_etag": observer.source_etag,
            "source_length": observer.source_length,
        }
        source_revision_id = hashlib.sha256(
            json.dumps(
                revision_body, sort_keys=True, separators=(",", ":"),
                ensure_ascii=True, allow_nan=False,
            ).encode("ascii")
        ).hexdigest()
    elif (
        type(source_revision_id) is not str
        or len(source_revision_id) != 64
        or any(char not in "0123456789abcdef" for char in source_revision_id)
    ):
        raise ObservationError("source_revision_id must be a lowercase SHA-256 digest")

    units = []
    for item in observer.observations:
        signature = item.signature
        features = {
            "byte.unique_values": signature.unique_values,
            "byte.mean_q8": signature.mean_q8,
            "byte.printable_ppm": signature.printable_ppm,
            "byte.zero_ppm": signature.zero_ppm,
            "byte.high_byte_ppm": signature.high_byte_ppm,
            "byte.transition_ppm": signature.transition_ppm,
        }
        position = {
            "byte_offset": item.offset,
            "byte_length": item.length,
            "byte_window_index": item.index,
        }
        units.append(ObservationUnit(
            unit_id=(
                f"byte-window:{source_revision_id[:16]}:"
                f"{item.index}:{item.sha256[:16]}"
            ),
            source_id=source_id,
            source_revision=source_revision,
            source_revision_id=source_revision_id,
            ground_version=ground_version,
            intention_id=intention_id,
            intention_revision=intention_revision,
            sequence=item.index,
            frame_index=0,
            modality="bytes",
            kind="byte-window",
            evidence_ref=(
                f"source-range://{source_id}/etag/{item.source_etag}"
                f"/bytes/{item.offset}/{item.length}"
            ),
            frame_digest=item.sha256,
            features=features,
            position=position,
            event_flags=(),
            estimated_payload_bytes=item.length,
        ))
    return tuple(units)
