"""PIX-008 reversible multiplexed structural-radiance wire protocol.

The stream has one ordered frame sequence and independent byte offsets per
channel. The source.raw channel is losslessly reconstructible. Observer and
structure channels carry projections that identify the exact raw frame from
which they were derived.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import json
import math
import struct
from typing import Any, BinaryIO, Callable, Iterable, Iterator, Mapping, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes, digest


MAGIC = b"PXRD"
VERSION = 1
PREFIX = struct.Struct("!4sBBHI")
MAX_HEADER_BYTES = 64 * 1024
MAX_PAYLOAD_BYTES = 16 * 1024 * 1024
RAW_CHANNEL = "source.raw"
FRAME_SCHEMA = "pixel.structural-radiance-frame.v1"
CURSOR_SCHEMA = "pixel.structural-radiance-cursor.v1"
INITIAL_CHAIN_DIGEST = "0" * 64


class RadianceProtocolError(ValueError):
    """Invalid frame, channel, sequence, payload, or stream boundary."""


class RadianceTruncatedStream(RadianceProtocolError):
    """Transport ended while a frame was incomplete."""


class RadianceBackpressure(RuntimeError):
    """The bounded stream buffer is full; retain the frame and retry later."""


def _sha(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _nonempty(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise RadianceProtocolError(name + " must be a non-empty string")
    return value


def _json_bytes(value: Mapping[str, Any]) -> bytes:
    return canonical_bytes(dict(value))


@dataclass(frozen=True)
class RadianceProjection:
    channel: str
    payload: bytes
    content_type: str = "application/json"

    def __post_init__(self):
        _nonempty(self.channel, "projection channel")
        if self.channel == RAW_CHANNEL:
            raise ValueError("observer projections cannot use source.raw")
        if not isinstance(self.payload, bytes):
            raise TypeError("projection payload must be bytes")
        if len(self.payload) > MAX_PAYLOAD_BYTES:
            raise ValueError("projection payload exceeds maximum frame size")
        _nonempty(self.content_type, "content_type")


@dataclass(frozen=True)
class RadianceFrame:
    stream_id: str
    source_id: str
    source_revision: int
    source_revision_id: str
    ground_version: str
    intention_id: str
    intention_revision: int
    sequence: int
    channel: str
    offset: int
    origin_sequence: int
    origin_offset: int
    origin_digest: str
    payload: bytes
    kind: str = "data"
    content_type: str = "application/octet-stream"

    def __post_init__(self):
        for name in ("stream_id", "source_id", "ground_version", "intention_id", "channel", "kind", "content_type"):
            _nonempty(getattr(self, name), name)
        for name in ("source_revision", "intention_revision", "sequence", "offset", "origin_sequence", "origin_offset"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(name + " must be a non-negative integer")
        if not _sha(self.source_revision_id):
            raise ValueError("source_revision_id must be a lowercase SHA-256 digest")
        if not _sha(self.origin_digest):
            raise ValueError("origin_digest must be a lowercase SHA-256 digest")
        if not isinstance(self.payload, bytes):
            raise TypeError("payload must be bytes")
        if len(self.payload) > MAX_PAYLOAD_BYTES:
            raise ValueError("payload exceeds maximum frame size")
        if self.channel == RAW_CHANNEL:
            if self.origin_sequence != self.sequence or self.origin_offset != self.offset:
                raise ValueError("raw source frames must identify themselves as their origin")
            if self.origin_digest != self.payload_digest:
                raise ValueError("raw source origin digest must match payload")
        if self.kind == "stream-end":
            if (
                self.channel != "stream.control"
                or self.origin_sequence != self.sequence
                or self.origin_digest != self.payload_digest
            ):
                raise ValueError("stream-end marker identity is invalid")

    @property
    def payload_digest(self) -> str:
        return hashlib.sha256(self.payload).hexdigest()

    def header(self) -> dict[str, Any]:
        return {
            "schema": FRAME_SCHEMA,
            "stream_id": self.stream_id,
            "source_id": self.source_id,
            "source_revision": self.source_revision,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "sequence": self.sequence,
            "channel": self.channel,
            "offset": self.offset,
            "origin_sequence": self.origin_sequence,
            "origin_offset": self.origin_offset,
            "origin_digest": self.origin_digest,
            "payload_length": len(self.payload),
            "payload_sha256": self.payload_digest,
            "kind": self.kind,
            "content_type": self.content_type,
        }

    def wire_digest(self) -> str:
        return hashlib.sha256(self.encode()).hexdigest()

    def encode(self) -> bytes:
        header = _json_bytes(self.header())
        if len(header) > MAX_HEADER_BYTES:
            raise RadianceProtocolError("frame header exceeds maximum size")
        return PREFIX.pack(MAGIC, VERSION, 0, len(header), len(self.payload)) + header + self.payload

    @classmethod
    def decode(cls, encoded: bytes) -> "RadianceFrame":
        if not isinstance(encoded, bytes) or len(encoded) < PREFIX.size:
            raise RadianceTruncatedStream("frame prefix is incomplete")
        magic, version, flags, header_len, payload_len = PREFIX.unpack_from(encoded)
        if magic != MAGIC or version != VERSION or flags != 0:
            raise RadianceProtocolError("unsupported radiance frame preamble")
        if header_len > MAX_HEADER_BYTES or payload_len > MAX_PAYLOAD_BYTES:
            raise RadianceProtocolError("frame declares a size above configured limits")
        expected = PREFIX.size + header_len + payload_len
        if len(encoded) != expected:
            raise RadianceTruncatedStream("encoded frame length does not match its prefix")
        raw_header = encoded[PREFIX.size:PREFIX.size + header_len]
        try:
            header = json.loads(raw_header.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RadianceProtocolError("frame header is not valid UTF-8 JSON") from exc
        if not isinstance(header, dict) or _json_bytes(header) != raw_header:
            raise RadianceProtocolError("frame header is not canonical JSON")
        expected_fields = {
            "schema", "stream_id", "source_id", "source_revision", "source_revision_id", "ground_version",
            "intention_id", "intention_revision", "sequence", "channel", "offset",
            "origin_sequence", "origin_offset", "origin_digest", "payload_length",
            "payload_sha256", "kind", "content_type",
        }
        if set(header) != expected_fields or header.get("schema") != FRAME_SCHEMA:
            raise RadianceProtocolError("frame header schema mismatch")
        if header["payload_length"] != payload_len:
            raise RadianceProtocolError("header and prefix payload lengths differ")
        payload = encoded[PREFIX.size + header_len:]
        if not _sha(header.get("payload_sha256")) or hashlib.sha256(payload).hexdigest() != header["payload_sha256"]:
            raise RadianceProtocolError("frame payload digest mismatch")
        try:
            frame = cls(
                stream_id=header["stream_id"],
                source_id=header["source_id"],
                source_revision=header["source_revision"],
                source_revision_id=header["source_revision_id"],
                ground_version=header["ground_version"],
                intention_id=header["intention_id"],
                intention_revision=header["intention_revision"],
                sequence=header["sequence"],
                channel=header["channel"],
                offset=header["offset"],
                origin_sequence=header["origin_sequence"],
                origin_offset=header["origin_offset"],
                origin_digest=header["origin_digest"],
                payload=payload,
                kind=header["kind"],
                content_type=header["content_type"],
            )
        except (TypeError, ValueError) as exc:
            raise RadianceProtocolError("frame fields failed validation") from exc
        return frame


class RadianceFrameDecoder:
    """Incrementally decode arbitrary transport chunks without buffering the source."""

    def __init__(self, *, max_buffer_bytes: int = MAX_PAYLOAD_BYTES + MAX_HEADER_BYTES + PREFIX.size):
        if type(max_buffer_bytes) is not int or max_buffer_bytes < PREFIX.size:
            raise ValueError("max_buffer_bytes must hold at least one prefix")
        self.max_buffer_bytes = max_buffer_bytes
        self._buffer = bytearray()

    @property
    def buffered_bytes(self) -> int:
        return len(self._buffer)

    def _drain(self, frames: list[RadianceFrame]) -> None:
        while len(self._buffer) >= PREFIX.size:
            magic, version, flags, header_len, payload_len = PREFIX.unpack_from(self._buffer)
            if magic != MAGIC or version != VERSION or flags != 0:
                raise RadianceProtocolError("invalid frame prefix in stream")
            if header_len > MAX_HEADER_BYTES or payload_len > MAX_PAYLOAD_BYTES:
                raise RadianceProtocolError("stream frame exceeds configured size limits")
            frame_len = PREFIX.size + header_len + payload_len
            if frame_len > self.max_buffer_bytes:
                raise RadianceProtocolError("one complete frame exceeds decoder buffer limit")
            if len(self._buffer) < frame_len:
                break
            encoded = bytes(self._buffer[:frame_len])
            del self._buffer[:frame_len]
            frames.append(RadianceFrame.decode(encoded))

    def feed(self, chunk: bytes) -> tuple[RadianceFrame, ...]:
        if not isinstance(chunk, bytes):
            raise TypeError("decoder input must be bytes")
        frames: list[RadianceFrame] = []
        position = 0
        while position < len(chunk):
            self._drain(frames)
            capacity = self.max_buffer_bytes - len(self._buffer)
            if capacity <= 0:
                raise RadianceProtocolError("decoder cannot advance within configured buffer limit")
            take = min(capacity, len(chunk) - position)
            self._buffer.extend(chunk[position:position + take])
            position += take
            self._drain(frames)
        return tuple(frames)

    def finish(self) -> None:
        if self._buffer:
            raise RadianceTruncatedStream(
                "transport ended with " + str(len(self._buffer)) + " unconsumed frame bytes"
            )


@dataclass(frozen=True)
class RadianceCursor:
    stream_id: str
    source_id: str
    source_revision: int
    source_revision_id: str
    ground_version: str
    intention_id: str
    intention_revision: int
    next_sequence: int
    channel_offsets: Mapping[str, int]
    chain_digest: str
    recent_origins: Mapping[str, Mapping[str, Any]]
    raw_frame_count: int
    source_chain_digest: str
    ended: bool

    @property
    def source_offset(self) -> int:
        return int(self.channel_offsets.get(RAW_CHANNEL, 0))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": CURSOR_SCHEMA,
            "stream_id": self.stream_id,
            "source_id": self.source_id,
            "source_revision": self.source_revision,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "next_sequence": self.next_sequence,
            "channel_offsets": dict(sorted(self.channel_offsets.items())),
            "chain_digest": self.chain_digest,
            "recent_origins": {
                str(key): dict(value) for key, value in sorted(self.recent_origins.items(), key=lambda item: int(item[0]))
            },
            "raw_frame_count": self.raw_frame_count,
            "source_chain_digest": self.source_chain_digest,
            "ended": self.ended,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "RadianceCursor":
        expected = {
            "schema", "stream_id", "source_id", "source_revision", "source_revision_id",
            "ground_version", "intention_id", "intention_revision", "next_sequence", "channel_offsets",
            "chain_digest", "recent_origins", "raw_frame_count",
            "source_chain_digest", "ended",
        }
        if not isinstance(value, Mapping) or set(value) != expected or value["schema"] != CURSOR_SCHEMA:
            raise RadianceProtocolError("radiance cursor schema mismatch")
        if not isinstance(value["channel_offsets"], Mapping):
            raise RadianceProtocolError("cursor channel offsets must be a mapping")
        if not isinstance(value["recent_origins"], Mapping):
            raise RadianceProtocolError("cursor recent origins must be a mapping")
        if not _sha(value["source_revision_id"]):
            raise RadianceProtocolError("cursor source revision identity is invalid")
        if not _sha(value["chain_digest"]):
            raise RadianceProtocolError("cursor chain digest is invalid")
        if not _sha(value["source_chain_digest"]):
            raise RadianceProtocolError("cursor source chain digest is invalid")
        if type(value["raw_frame_count"]) is not int or value["raw_frame_count"] < 0:
            raise RadianceProtocolError("cursor raw frame count is invalid")
        if type(value["ended"]) is not bool:
            raise RadianceProtocolError("cursor ended flag is invalid")
        for name in ("source_revision", "intention_revision", "next_sequence"):
            if type(value[name]) is not int or value[name] < 0:
                raise RadianceProtocolError("cursor " + name + " is invalid")
        offsets = dict(value["channel_offsets"])
        for channel, offset in offsets.items():
            _nonempty(channel, "cursor channel")
            if type(offset) is not int or offset < 0:
                raise RadianceProtocolError("cursor channel offset is invalid")
        origins = {}
        for key, item in value["recent_origins"].items():
            if not str(key).isdigit() or not isinstance(item, Mapping) or set(item) != {"offset", "digest"}:
                raise RadianceProtocolError("cursor recent origin record is invalid")
            if type(item["offset"]) is not int or item["offset"] < 0 or not _sha(item["digest"]):
                raise RadianceProtocolError("cursor recent origin fields are invalid")
            origins[str(key)] = dict(item)
        result = cls(
            stream_id=_nonempty(value["stream_id"], "stream_id"),
            source_id=_nonempty(value["source_id"], "source_id"),
            source_revision=value["source_revision"],
            source_revision_id=value["source_revision_id"],
            ground_version=_nonempty(value["ground_version"], "ground_version"),
            intention_id=_nonempty(value["intention_id"], "intention_id"),
            intention_revision=value["intention_revision"],
            next_sequence=value["next_sequence"],
            channel_offsets=offsets,
            chain_digest=value["chain_digest"],
            recent_origins=origins,
            raw_frame_count=value["raw_frame_count"],
            source_chain_digest=value["source_chain_digest"],
            ended=value["ended"],
        )
        if not isinstance(value["channel_offsets"].get(RAW_CHANNEL, 0), int):
            raise RadianceProtocolError("cursor raw source offset is invalid")
        return result


class RadianceEmitter:
    """Mux source bytes and independently-derived observation channels into one sequence."""

    def __init__(
        self,
        *,
        stream_id: str,
        source_id: str,
        source_revision: int,
        source_revision_id: str | None = None,
        ground_version: str,
        intention_id: str,
        intention_revision: int,
        next_sequence: int = 0,
        channel_offsets: Mapping[str, int] | None = None,
        raw_frame_count: int = 0,
        source_chain_digest: str = INITIAL_CHAIN_DIGEST,
        ended: bool = False,
    ):
        self.stream_id = _nonempty(stream_id, "stream_id")
        self.source_id = _nonempty(source_id, "source_id")
        self.ground_version = _nonempty(ground_version, "ground_version")
        self.intention_id = _nonempty(intention_id, "intention_id")
        for name, value in (("source_revision", source_revision),
                            ("intention_revision", intention_revision),
                            ("next_sequence", next_sequence)):
            if type(value) is not int or value < 0:
                raise ValueError(name + " must be a non-negative integer")
        self.source_revision = source_revision
        self.source_revision_id = (
            source_revision_id
            if source_revision_id is not None
            else digest({
                "schema": "pixel.synthetic-source-revision.v1",
                "source_id": self.source_id,
                "source_revision": source_revision,
            })
        )
        if not _sha(self.source_revision_id):
            raise ValueError("source_revision_id must be a SHA-256 digest")
        self.intention_revision = intention_revision
        self.next_sequence = next_sequence
        self.channel_offsets = dict(channel_offsets or {})
        if any(not isinstance(k, str) or not k or type(v) is not int or v < 0
               for k, v in self.channel_offsets.items()):
            raise ValueError("channel_offsets must contain non-negative integer offsets")
        if type(raw_frame_count) is not int or raw_frame_count < 0:
            raise ValueError("raw_frame_count must be non-negative")
        if not _sha(source_chain_digest):
            raise ValueError("source_chain_digest must be a SHA-256 digest")
        if type(ended) is not bool:
            raise ValueError("ended must be a boolean")
        self.raw_frame_count = raw_frame_count
        self.source_chain_digest = source_chain_digest
        self.ended = ended

    @classmethod
    def resume(cls, cursor: RadianceCursor) -> "RadianceEmitter":
        return cls(
            stream_id=cursor.stream_id,
            source_id=cursor.source_id,
            source_revision=cursor.source_revision,
            source_revision_id=cursor.source_revision_id,
            ground_version=cursor.ground_version,
            intention_id=cursor.intention_id,
            intention_revision=cursor.intention_revision,
            next_sequence=cursor.next_sequence,
            channel_offsets=cursor.channel_offsets,
            raw_frame_count=cursor.raw_frame_count,
            source_chain_digest=cursor.source_chain_digest,
            ended=cursor.ended,
        )

    def emit(
        self,
        channel: str,
        payload: bytes,
        *,
        origin: RadianceFrame | None = None,
        kind: str = "data",
        content_type: str = "application/octet-stream",
    ) -> RadianceFrame:
        _nonempty(channel, "channel")
        if not isinstance(payload, bytes):
            raise TypeError("payload must be bytes")
        if self.ended:
            raise RadianceProtocolError("cannot emit after the stream-end frame")
        offset = self.channel_offsets.get(channel, 0)
        sequence = self.next_sequence
        if channel == RAW_CHANNEL:
            if kind == "stream-end":
                raise ValueError("stream-end markers must use stream.control")
            if origin is not None:
                raise ValueError("raw source frame is its own origin")
            payload_digest = hashlib.sha256(payload).hexdigest()
            origin_sequence, origin_offset, origin_digest = sequence, offset, payload_digest
        elif channel == "stream.control" and kind == "stream-end":
            if origin is not None:
                raise ValueError("stream-end control frame does not take an observer origin")
            payload_digest = hashlib.sha256(payload).hexdigest()
            origin_sequence, origin_offset, origin_digest = sequence, self.channel_offsets.get(RAW_CHANNEL, 0), payload_digest
        else:
            if not isinstance(origin, RadianceFrame) or origin.channel != RAW_CHANNEL:
                raise ValueError("projection frame requires its originating raw source frame")
            origin_sequence = origin.sequence
            origin_offset = origin.offset
            origin_digest = origin.payload_digest
        frame = RadianceFrame(
            stream_id=self.stream_id,
            source_id=self.source_id,
            source_revision=self.source_revision,
            source_revision_id=self.source_revision_id,
            ground_version=self.ground_version,
            intention_id=self.intention_id,
            intention_revision=self.intention_revision,
            sequence=sequence,
            channel=channel,
            offset=offset,
            origin_sequence=origin_sequence,
            origin_offset=origin_offset,
            origin_digest=origin_digest,
            payload=payload,
            kind=kind,
            content_type=content_type,
        )
        self.channel_offsets[channel] = offset + len(payload)
        self.next_sequence += 1
        if channel == RAW_CHANNEL:
            self.raw_frame_count += 1
            self.source_chain_digest = digest({
                "schema": "pixel.structural-radiance-source-chain.v1",
                "previous": self.source_chain_digest,
                "offset": frame.offset,
                "payload_length": len(frame.payload),
                "payload_digest": frame.payload_digest,
            })
        if kind == "stream-end":
            self.ended = True
        return frame

    def finish(self) -> RadianceFrame:
        if self.ended:
            raise RadianceProtocolError("stream has already ended")
        body = {
            "schema": "pixel.structural-radiance-end.v1",
            "stream_id": self.stream_id,
            "source_bytes": self.channel_offsets.get(RAW_CHANNEL, 0),
            "raw_frame_count": self.raw_frame_count,
            "source_chain_digest": self.source_chain_digest,
        }
        return self.emit(
            "stream.control",
            canonical_bytes(body),
            kind="stream-end",
            content_type="application/json",
        )

    def iter_source(
        self,
        source: BinaryIO,
        *,
        chunk_size: int = 64 * 1024,
        observers: Sequence[Callable[[RadianceFrame], Iterable[RadianceProjection]]] = (),
    ) -> Iterator[RadianceFrame]:
        if self.ended:
            raise RadianceProtocolError("cannot resume a source iterator after stream end")
        if type(chunk_size) is not int or chunk_size < 1 or chunk_size > MAX_PAYLOAD_BYTES:
            raise ValueError("chunk_size is outside allowed frame payload limits")
        while True:
            payload = source.read(chunk_size)
            if not payload:
                break
            if not isinstance(payload, bytes):
                raise TypeError("source must be a binary readable stream")
            raw_frame = self.emit(RAW_CHANNEL, payload, kind="source-bytes")
            yield raw_frame
            for observer in observers:
                projections = observer(raw_frame)
                for projection in projections:
                    if not isinstance(projection, RadianceProjection):
                        raise TypeError("observer must yield RadianceProjection values")
                    yield self.emit(
                        projection.channel,
                        projection.payload,
                        origin=raw_frame,
                        kind="observation-projection",
                        content_type=projection.content_type,
                    )
        yield self.finish()

    def snapshot(self, *, chain_digest: str, recent_origins: Mapping[str, Mapping[str, Any]]) -> RadianceCursor:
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
            chain_digest=chain_digest,
            recent_origins=dict(recent_origins),
            raw_frame_count=self.raw_frame_count,
            source_chain_digest=self.source_chain_digest,
            ended=self.ended,
        )


class RadianceFrameBuffer:
    """Bounded queue that signals backpressure instead of silently dropping frames."""

    def __init__(self, *, max_frames: int, max_bytes: int):
        if type(max_frames) is not int or max_frames < 1:
            raise ValueError("max_frames must be positive")
        if type(max_bytes) is not int or max_bytes < PREFIX.size:
            raise ValueError("max_bytes must be at least a frame prefix")
        self.max_frames = max_frames
        self.max_bytes = max_bytes
        self._frames: list[bytes] = []
        self._bytes = 0

    @property
    def queued_frames(self) -> int:
        return len(self._frames)

    @property
    def queued_bytes(self) -> int:
        return self._bytes

    def try_push(self, frame: RadianceFrame) -> bool:
        encoded = frame.encode()
        if len(self._frames) >= self.max_frames or self._bytes + len(encoded) > self.max_bytes:
            return False
        self._frames.append(encoded)
        self._bytes += len(encoded)
        return True

    def pop(self) -> bytes:
        if not self._frames:
            raise IndexError("radiance frame buffer is empty")
        encoded = self._frames.pop(0)
        self._bytes -= len(encoded)
        return encoded


def frame_chain_digest(previous: str, frame: RadianceFrame) -> str:
    if not _sha(previous):
        raise RadianceProtocolError("previous chain digest is invalid")
    return digest({
        "schema": "pixel.structural-radiance-chain.v1",
        "previous": previous,
        "sequence": frame.sequence,
        "channel": frame.channel,
        "offset": frame.offset,
        "origin_sequence": frame.origin_sequence,
        "origin_offset": frame.origin_offset,
        "origin_digest": frame.origin_digest,
        "payload_digest": frame.payload_digest,
        "source_revision": frame.source_revision,
        "source_revision_id": frame.source_revision_id,
        "ground_version": frame.ground_version,
        "intention_id": frame.intention_id,
        "intention_revision": frame.intention_revision,
    })


__all__ = [
    "MAGIC", "VERSION", "RAW_CHANNEL", "INITIAL_CHAIN_DIGEST",
    "RadianceProtocolError", "RadianceTruncatedStream", "RadianceBackpressure",
    "RadianceProjection", "RadianceFrame", "RadianceFrameDecoder",
    "RadianceCursor", "RadianceEmitter", "RadianceFrameBuffer", "frame_chain_digest",
]
