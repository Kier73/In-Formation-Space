"""Small independently-pluggable observers for the PIX-008 radiance fixture."""
from __future__ import annotations

import json
from typing import Iterable

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes
from protocol import RadianceFrame, RadianceProjection, RAW_CHANNEL


class ChunkLengthObserver:
    """Emit a compact length measurement for each exact source frame."""

    channel = "observer.chunk-length"
    specialist_id = "chunk-length"

    def __init__(self, frame_index_stride: int = 1):
        if type(frame_index_stride) is not int or frame_index_stride < 1:
            raise ValueError("frame_index_stride must be positive")
        self.frame_index_stride = frame_index_stride

    def __call__(self, frame: RadianceFrame) -> Iterable[RadianceProjection]:
        if frame.channel != RAW_CHANNEL:
            return ()
        body = {
            "observer_id": self.specialist_id,
            "origin_sequence": frame.sequence,
            "origin_offset": frame.offset,
            "origin_digest": frame.payload_digest,
            "frame_index": frame.offset // self.frame_index_stride,
            "value": len(frame.payload),
            "predicate": "chunk.byte_length",
            "confidence": 1.0,
        }
        return (RadianceProjection(self.channel, canonical_bytes(body)),)


class FirstByteObserver:
    """Emit a tiny categorical token that preserves the raw source reference."""

    channel = "observer.first-byte-class"
    specialist_id = "first-byte-class"

    def __init__(self, frame_index_stride: int = 1):
        if type(frame_index_stride) is not int or frame_index_stride < 1:
            raise ValueError("frame_index_stride must be positive")
        self.frame_index_stride = frame_index_stride

    def __call__(self, frame: RadianceFrame) -> Iterable[RadianceProjection]:
        if frame.channel != RAW_CHANNEL:
            return ()
        first = frame.payload[0] if frame.payload else 0
        body = {
            "observer_id": self.specialist_id,
            "origin_sequence": frame.sequence,
            "origin_offset": frame.offset,
            "origin_digest": frame.payload_digest,
            "frame_index": frame.offset // self.frame_index_stride,
            "value": "zero" if first == 0 else "nonzero",
            "predicate": "chunk.first_byte_class",
            "confidence": 0.99,
        }
        return (RadianceProjection(self.channel, canonical_bytes(body)),)


def structural_claim_handler(frame: RadianceFrame, memory) -> None:
    """Idempotently pool one projection claim into the shared structural memory."""
    from experiments.pixel_multifield.observer_join.join_contract import SourcePin
    from experiments.pixel_multifield.streaming_memory.active_vision import StructuralClaim

    try:
        record = json.loads(frame.payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("observer projection is not valid JSON") from exc
    required = {
        "observer_id", "origin_sequence", "origin_offset", "origin_digest",
        "frame_index", "value", "predicate", "confidence",
    }
    if not isinstance(record, dict) or set(record) != required:
        raise ValueError("observer projection schema mismatch")
    if (
        record["origin_sequence"] != frame.origin_sequence
        or record["origin_offset"] != frame.origin_offset
        or record["origin_digest"] != frame.origin_digest
        or record["frame_index"] < 0
    ):
        raise ValueError("observer projection origin differs from frame envelope")
    pin = SourcePin(
        frame.source_id,
        frame.source_revision,
        __import__("hashlib").sha256(
            (frame.source_id + ":" + str(frame.source_revision)).encode("utf-8")
        ).hexdigest(),
    )
    claim = StructuralClaim.create(
        entity_id=frame.source_id,
        predicate=record["predicate"],
        value=record["value"],
        frame_index=record["frame_index"],
        source_pin=pin,
        ground_version=frame.ground_version,
        evidence_ref=(
            "radiance://" + frame.stream_id
            + "/source-offset/" + str(frame.origin_offset)
        ),
        frame_digest=frame.origin_digest,
        intention_id=frame.intention_id,
        intention_revision=frame.intention_revision,
        specialist_id=record["observer_id"],
        confidence=record["confidence"],
        modality=frame.channel,
    )
    memory.ingest(claim)


def channel_handlers():
    return {
        ChunkLengthObserver.channel: structural_claim_handler,
        FirstByteObserver.channel: structural_claim_handler,
    }


def default_observers(frame_index_stride: int = 1):
    return (
        ChunkLengthObserver(frame_index_stride),
        FirstByteObserver(frame_index_stride),
    )
