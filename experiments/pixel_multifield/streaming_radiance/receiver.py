"""PIX-008 receiver, external byte sink, and FileVisor cursor+memory checkpoints."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from filevisor import OperationLedger, operation_identity

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes, digest
from experiments.pixel_multifield.streaming_memory.active_vision import StructuralMemory
from protocol import (
    INITIAL_CHAIN_DIGEST,
    RAW_CHANNEL,
    RadianceCursor,
    RadianceFrame,
    RadianceProtocolError,
    frame_chain_digest,
)


class RadianceSinkError(IOError):
    """External source sink differs from the admitted cursor."""


class SourceSink(Protocol):
    @property
    def size(self) -> int: ...

    def write_at(self, offset: int, payload: bytes) -> None: ...

    def truncate_to(self, offset: int) -> None: ...


class RadianceCheckpointError(ValueError):
    """Invalid or conflicting radiance checkpoint."""


class MemorySourceSink:
    """In-memory test sink; production uses an external durable source/store."""

    def __init__(self, initial: bytes = b""):
        if not isinstance(initial, bytes):
            raise TypeError("initial source content must be bytes")
        self.data = bytearray(initial)

    @property
    def size(self) -> int:
        return len(self.data)

    def write_at(self, offset: int, payload: bytes) -> None:
        if type(offset) is not int or offset < 0 or not isinstance(payload, bytes):
            raise ValueError("invalid sink write")
        end = offset + len(payload)
        if len(self.data) == offset:
            self.data.extend(payload)
        elif len(self.data) == end and bytes(self.data[offset:end]) == payload:
            return
        else:
            raise RadianceSinkError("source sink does not match the next sequential write")

    def truncate_to(self, offset: int) -> None:
        if type(offset) is not int or offset < 0:
            raise ValueError("truncate offset must be non-negative")
        if len(self.data) < offset:
            raise RadianceSinkError("external source sink is shorter than committed cursor")
        del self.data[offset:]


class ReferenceOnlySourceSink:
    """Non-retaining sink for data whose persistence remains at the external source.

    It advances only a byte cursor. It deliberately stores no source payload.
    Recovery resets the cursor to the committed radiance checkpoint offset;
    the external source and its revision pin are responsible for reacquiring
    the bytes after that cut.
    """

    def __init__(self, initial_offset: int = 0):
        if type(initial_offset) is not int or initial_offset < 0:
            raise ValueError("initial_offset must be non-negative")
        self._size = initial_offset

    @property
    def size(self) -> int:
        return self._size

    def write_at(self, offset: int, payload: bytes) -> None:
        if type(offset) is not int or offset < 0 or not isinstance(payload, bytes):
            raise ValueError("invalid reference-only sink write")
        if offset != self._size:
            raise RadianceSinkError(
                "reference-only sink requires contiguous source offsets"
            )
        self._size += len(payload)

    def truncate_to(self, offset: int) -> None:
        if type(offset) is not int or offset < 0:
            raise ValueError("truncate offset must be non-negative")
        # No bytes are retained here. This moves only the interpreter's
        # checkpointed source cursor; the external source remains unchanged.
        self._size = offset


class FileSourceSink:
    """Durable sequential source sink with idempotent same-offset writes."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=True)

    @property
    def size(self) -> int:
        return self.path.stat().st_size

    def write_at(self, offset: int, payload: bytes) -> None:
        if type(offset) is not int or offset < 0 or not isinstance(payload, bytes):
            raise ValueError("invalid sink write")
        end = offset + len(payload)
        current_size = self.size
        if current_size == offset:
            mode = "r+b" if self.path.exists() else "w+b"
            with self.path.open(mode) as stream:
                stream.seek(offset)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            return
        if current_size == end:
            with self.path.open("rb") as stream:
                stream.seek(offset)
                existing = stream.read(len(payload))
            if existing == payload:
                return
        raise RadianceSinkError(
            "file source sink has an uncommitted or conflicting tail; recover/truncate first"
        )

    def truncate_to(self, offset: int) -> None:
        if type(offset) is not int or offset < 0:
            raise ValueError("truncate offset must be non-negative")
        if self.size < offset:
            raise RadianceSinkError("external file is shorter than committed radiance cursor")
        if self.size > offset:
            with self.path.open("r+b") as stream:
                stream.truncate(offset)
                stream.flush()
                os.fsync(stream.fileno())


ChannelHandler = Callable[[RadianceFrame, StructuralMemory], None]


class RadianceReceiver:
    """Consumes ordered frames, writes raw bytes externally, and fans out projections."""

    def __init__(
        self,
        *,
        sink: SourceSink,
        memory: StructuralMemory | None = None,
        channel_handlers: Mapping[str, ChannelHandler] | None = None,
        cursor: RadianceCursor | None = None,
        recent_origin_capacity: int = 256,
    ):
        if not (
            callable(getattr(sink, "write_at", None))
            and callable(getattr(sink, "truncate_to", None))
            and isinstance(getattr(sink, "size", None), int)
            and getattr(sink, "size", -1) >= 0
        ):
            raise TypeError(
                "sink must expose a non-negative size, write_at(offset, bytes), "
                "and truncate_to(offset)"
            )
        if memory is not None and not isinstance(memory, StructuralMemory):
            raise TypeError("memory must be StructuralMemory")
        if type(recent_origin_capacity) is not int or recent_origin_capacity < 1:
            raise ValueError("recent_origin_capacity must be positive")
        self.sink = sink
        self.memory = memory or StructuralMemory()
        self.channel_handlers = dict(channel_handlers or {})
        if any(not isinstance(k, str) or not k or not callable(v)
               for k, v in self.channel_handlers.items()):
            raise ValueError("channel handlers require non-empty names and callables")
        self.recent_origin_capacity = recent_origin_capacity
        self.stream_id: str | None = None
        self.source_id: str | None = None
        self.source_revision: int | None = None
        self.source_revision_id: str | None = None
        self.ground_version: str | None = None
        self.intention_id: str | None = None
        self.intention_revision: int | None = None
        self.next_sequence = 0
        self.channel_offsets: dict[str, int] = {}
        self.chain_digest = INITIAL_CHAIN_DIGEST
        self.recent_origins: dict[str, dict[str, Any]] = {}
        self.raw_frame_count = 0
        self.source_chain_digest = INITIAL_CHAIN_DIGEST
        self.ended = False
        self.accepted_frames = 0
        if cursor is not None:
            self._restore_cursor(cursor)

    def _restore_cursor(self, cursor: RadianceCursor) -> None:
        self.stream_id = cursor.stream_id
        self.source_id = cursor.source_id
        self.source_revision = cursor.source_revision
        self.source_revision_id = cursor.source_revision_id
        self.ground_version = cursor.ground_version
        self.intention_id = cursor.intention_id
        self.intention_revision = cursor.intention_revision
        self.next_sequence = cursor.next_sequence
        self.channel_offsets = dict(cursor.channel_offsets)
        self.chain_digest = cursor.chain_digest
        self.recent_origins = {
            str(key): dict(value) for key, value in cursor.recent_origins.items()
        }
        self.raw_frame_count = cursor.raw_frame_count
        self.source_chain_digest = cursor.source_chain_digest
        self.ended = cursor.ended

    def _admit_context(self, frame: RadianceFrame) -> None:
        if self.stream_id is None:
            self.stream_id = frame.stream_id
            self.source_id = frame.source_id
            self.source_revision = frame.source_revision
            self.source_revision_id = frame.source_revision_id
            self.ground_version = frame.ground_version
            self.intention_id = frame.intention_id
            self.intention_revision = frame.intention_revision
        expected = (
            self.stream_id, self.source_id, self.source_revision, self.source_revision_id,
            self.ground_version, self.intention_id, self.intention_revision,
        )
        actual = (
            frame.stream_id, frame.source_id, frame.source_revision, frame.source_revision_id,
            frame.ground_version, frame.intention_id, frame.intention_revision,
        )
        if expected != actual:
            raise RadianceProtocolError("frame source/Ground/Intention context changed mid-stream")

    def ingest(self, frame: RadianceFrame) -> None:
        if not isinstance(frame, RadianceFrame):
            raise TypeError("receiver accepts RadianceFrame values")
        if self.ended:
            raise RadianceProtocolError("received a frame after the stream-end marker")
        self._admit_context(frame)
        if frame.sequence != self.next_sequence:
            raise RadianceProtocolError(
                "frame sequence mismatch: expected "
                + str(self.next_sequence) + ", received " + str(frame.sequence)
            )
        expected_offset = self.channel_offsets.get(frame.channel, 0)
        if frame.offset != expected_offset:
            raise RadianceProtocolError(
                "channel offset mismatch for " + frame.channel + ": expected "
                + str(expected_offset) + ", received " + str(frame.offset)
            )

        if frame.channel == RAW_CHANNEL:
            if frame.origin_sequence != frame.sequence or frame.origin_offset != frame.offset:
                raise RadianceProtocolError("raw frame origin identity mismatch")
            if frame.origin_digest != frame.payload_digest:
                raise RadianceProtocolError("raw frame origin digest mismatch")
            self.sink.write_at(frame.offset, frame.payload)
            self.recent_origins[str(frame.sequence)] = {
                "offset": frame.offset,
                "digest": frame.payload_digest,
            }
            while len(self.recent_origins) > self.recent_origin_capacity:
                oldest = min(int(key) for key in self.recent_origins)
                self.recent_origins.pop(str(oldest), None)
            self.raw_frame_count += 1
            self.source_chain_digest = digest({
                "schema": "pixel.structural-radiance-source-chain.v1",
                "previous": self.source_chain_digest,
                "offset": frame.offset,
                "payload_length": len(frame.payload),
                "payload_digest": frame.payload_digest,
            })
        elif frame.kind == "stream-end":
            if frame.channel != "stream.control":
                raise RadianceProtocolError("stream-end marker must use stream.control")
            if (
                frame.origin_sequence != frame.sequence
                or frame.origin_offset != self.source_offset
                or frame.origin_digest != frame.payload_digest
            ):
                raise RadianceProtocolError("stream-end origin does not match current source cursor")
            try:
                end_record = json.loads(frame.payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RadianceProtocolError("stream-end payload is invalid JSON") from exc
            expected_end = {
                "schema": "pixel.structural-radiance-end.v1",
                "stream_id": self.stream_id,
                "source_bytes": self.source_offset,
                "raw_frame_count": self.raw_frame_count,
                "source_chain_digest": self.source_chain_digest,
            }
            if end_record != expected_end or canonical_bytes(end_record) != frame.payload:
                raise RadianceProtocolError("stream-end manifest does not match received source")
            self.ended = True
        else:
            origin = self.recent_origins.get(str(frame.origin_sequence))
            if origin is None:
                raise RadianceProtocolError("projection references an unavailable source frame")
            if (
                origin["offset"] != frame.origin_offset
                or origin["digest"] != frame.origin_digest
            ):
                raise RadianceProtocolError("projection origin does not match admitted source frame")
            handler = self.channel_handlers.get(frame.channel)
            if handler is not None:
                # Handlers should be idempotent on stream_id + sequence. If a
                # process dies before the next cursor checkpoint, this frame is
                # replayed from the previous durable cut.
                handler(frame, self.memory)

        self.channel_offsets[frame.channel] = expected_offset + len(frame.payload)
        self.chain_digest = frame_chain_digest(self.chain_digest, frame)
        self.next_sequence += 1
        self.accepted_frames += 1

    def cursor(self) -> RadianceCursor:
        if self.stream_id is None:
            raise RadianceCheckpointError("cannot checkpoint before the first frame")
        return RadianceCursor(
            stream_id=self.stream_id,
            source_id=self.source_id,
            source_revision=self.source_revision,
            source_revision_id=self.source_revision_id,
            ground_version=self.ground_version,
            intention_id=self.intention_id,
            intention_revision=self.intention_revision,
            next_sequence=self.next_sequence,
            channel_offsets=dict(self.channel_offsets),
            chain_digest=self.chain_digest,
            recent_origins=dict(self.recent_origins),
            raw_frame_count=self.raw_frame_count,
            source_chain_digest=self.source_chain_digest,
            ended=self.ended,
        )

    @property
    def source_offset(self) -> int:
        return self.channel_offsets.get(RAW_CHANNEL, 0)

    @classmethod
    def restore(
        cls,
        *,
        sink: MemorySourceSink | FileSourceSink,
        memory: StructuralMemory,
        cursor: RadianceCursor,
        channel_handlers: Mapping[str, ChannelHandler] | None = None,
        recent_origin_capacity: int = 256,
    ) -> "RadianceReceiver":
        receiver = cls(
            sink=sink, memory=memory, channel_handlers=channel_handlers,
            cursor=cursor, recent_origin_capacity=recent_origin_capacity,
        )
        sink.truncate_to(cursor.source_offset)
        return receiver

    def metrics(self) -> dict[str, Any]:
        return {
            "stream_id": self.stream_id,
            "accepted_frames": self.accepted_frames,
            "next_sequence": self.next_sequence,
            "raw_source_bytes": self.source_offset,
            "channel_offsets": dict(sorted(self.channel_offsets.items())),
            "rolling_origin_pins": len(self.recent_origins),
            "raw_frame_count": self.raw_frame_count,
            "source_chain_digest": self.source_chain_digest,
            "ended": self.ended,
            "structural_memory_revision": self.memory.revision,
        }


CHECKPOINT_NAMESPACE = "pixel.structural-radiance.checkpoint"
CHECKPOINT_SCHEMA = "pixel.structural-radiance-checkpoint.v1"


class RadianceCheckpointStore:
    """Atomically checkpoint one stream cursor together with structural memory."""

    def __init__(self, operation_ledger: OperationLedger):
        if not isinstance(operation_ledger, OperationLedger):
            raise TypeError("operation_ledger must be a FileVisor OperationLedger")
        self.operation_ledger = operation_ledger

    @staticmethod
    def operation_id(stream_id: str, next_sequence: int) -> str:
        if not isinstance(stream_id, str) or not stream_id:
            raise ValueError("stream_id must be non-empty")
        if type(next_sequence) is not int or next_sequence < 0:
            raise ValueError("next_sequence must be non-negative")
        return operation_identity(
            CHECKPOINT_NAMESPACE, stream_id + "/next-sequence/" + str(next_sequence)
        )

    def checkpoint(self, receiver: RadianceReceiver, *, logical_time: int) -> dict[str, Any]:
        if not isinstance(receiver, RadianceReceiver):
            raise TypeError("receiver must be a RadianceReceiver")
        if type(logical_time) is not int or logical_time < 0:
            raise ValueError("logical_time must be non-negative")
        cursor = receiver.cursor()
        memory_view = receiver.memory.model_view()
        checkpoint_body = {
            "schema": CHECKPOINT_SCHEMA,
            "cursor": cursor.to_dict(),
            "structural_memory": memory_view,
        }
        checkpoint_body["checkpoint_digest"] = digest(checkpoint_body)
        result_bytes = canonical_bytes(checkpoint_body)
        operation_id = self.operation_id(cursor.stream_id, cursor.next_sequence)
        descriptor = {
            "schema": CHECKPOINT_SCHEMA,
            "stream_id": cursor.stream_id,
            "next_sequence": cursor.next_sequence,
            "source_offset": cursor.source_offset,
            "chain_digest": cursor.chain_digest,
            "cursor_digest": digest(cursor.to_dict()),
            "memory_id": receiver.memory.memory_id,
            "memory_revision": receiver.memory.revision,
            "memory_digest": memory_view["model_digest"],
        }
        state = self.operation_ledger.get_state(operation_id)
        if state is None:
            self.operation_ledger.prepare(
                CHECKPOINT_NAMESPACE,
                cursor.stream_id + "/next-sequence/" + str(cursor.next_sequence),
                descriptor,
                logical_time=logical_time,
            )
            state = self.operation_ledger.commit(
                operation_id, result_bytes, logical_time=logical_time + 1
            )
        elif state.status == "prepared":
            if dict(state.descriptor) != descriptor:
                raise RadianceCheckpointError("prepared checkpoint descriptor mismatch")
            state = self.operation_ledger.commit(
                operation_id, result_bytes, logical_time=logical_time + 1
            )
        else:
            if dict(state.descriptor) != descriptor:
                raise RadianceCheckpointError("checkpoint identity reused for another cursor")
            if self.operation_ledger.read_committed_result(operation_id) != result_bytes:
                raise RadianceCheckpointError("committed checkpoint artifact differs")
        if state.result is None:
            raise RadianceCheckpointError("checkpoint has no committed artifact")
        return {
            "schema": CHECKPOINT_SCHEMA,
            "stream_id": cursor.stream_id,
            "next_sequence": cursor.next_sequence,
            "source_offset": cursor.source_offset,
            "operation_id": operation_id,
            "checkpoint_digest": checkpoint_body["checkpoint_digest"],
            "artifact_digest": state.result.sha256,
            "memory_revision": receiver.memory.revision,
            "status": state.status,
        }

    def restore_latest(
        self,
        stream_id: str,
        *,
        sink: MemorySourceSink | FileSourceSink,
        channel_handlers: Mapping[str, ChannelHandler] | None = None,
        recent_origin_capacity: int = 256,
    ) -> tuple[RadianceReceiver, dict[str, Any]]:
        if not isinstance(stream_id, str) or not stream_id:
            raise ValueError("stream_id must be non-empty")
        states = []
        for state in self.operation_ledger.projection():
            descriptor = state.get("descriptor", {})
            if (
                isinstance(descriptor, Mapping)
                and descriptor.get("schema") == CHECKPOINT_SCHEMA
                and descriptor.get("stream_id") == stream_id
                and state.get("status") in {"committed", "published"}
            ):
                sequence = descriptor.get("next_sequence")
                if type(sequence) is not int or sequence < 0:
                    raise RadianceCheckpointError("checkpoint sequence is invalid")
                states.append((sequence, state))
        if not states:
            raise RadianceCheckpointError("no committed cursor checkpoint for stream")
        sequence, state = max(states, key=lambda item: item[0])
        operation_id = self.operation_id(stream_id, sequence)
        if state["operation_id"] != operation_id:
            raise RadianceCheckpointError("checkpoint operation identity does not match descriptor")
        raw = self.operation_ledger.read_committed_result(operation_id)
        try:
            checkpoint_body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RadianceCheckpointError("checkpoint artifact is not valid JSON") from exc
        if canonical_bytes(checkpoint_body) != raw:
            raise RadianceCheckpointError("checkpoint artifact is not canonical")
        if (
            not isinstance(checkpoint_body, dict)
            or checkpoint_body.get("schema") != CHECKPOINT_SCHEMA
            or set(checkpoint_body) != {"schema", "cursor", "structural_memory", "checkpoint_digest"}
        ):
            raise RadianceCheckpointError("checkpoint artifact schema mismatch")
        checkpoint_digest = checkpoint_body["checkpoint_digest"]
        unsigned = {
            key: value for key, value in checkpoint_body.items()
            if key != "checkpoint_digest"
        }
        if checkpoint_digest != digest(unsigned):
            raise RadianceCheckpointError("checkpoint envelope digest mismatch")
        cursor = RadianceCursor.from_dict(checkpoint_body["cursor"])
        if cursor.stream_id != stream_id or cursor.next_sequence != sequence:
            raise RadianceCheckpointError("checkpoint cursor identity mismatch")
        descriptor = state["descriptor"]
        if (
            descriptor.get("source_offset") != cursor.source_offset
            or descriptor.get("chain_digest") != cursor.chain_digest
            or descriptor.get("cursor_digest") != digest(cursor.to_dict())
            or descriptor.get("memory_digest") != checkpoint_body["structural_memory"].get("model_digest")
        ):
            raise RadianceCheckpointError("checkpoint cursor and operation descriptor disagree")
        memory = StructuralMemory.from_model_view(checkpoint_body["structural_memory"])
        if (
            memory.memory_id != descriptor.get("memory_id")
            or memory.revision != descriptor.get("memory_revision")
        ):
            raise RadianceCheckpointError("checkpoint structural memory identity mismatch")
        receiver = RadianceReceiver.restore(
            sink=sink, memory=memory, cursor=cursor,
            channel_handlers=channel_handlers,
            recent_origin_capacity=recent_origin_capacity,
        )
        return receiver, {
            "schema": CHECKPOINT_SCHEMA,
            "stream_id": stream_id,
            "next_sequence": sequence,
            "source_offset": cursor.source_offset,
            "operation_id": operation_id,
            "checkpoint_digest": checkpoint_digest,
            "artifact_digest": state["result"]["sha256"],
            "memory_revision": memory.revision,
            "status": state["status"],
        }


__all__ = [
    "SourceSink", "RadianceSinkError", "RadianceCheckpointError", "MemorySourceSink",
    "FileSourceSink", "ReferenceOnlySourceSink", "RadianceReceiver",
    "RadianceCheckpointStore",
]
