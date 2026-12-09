"""Bounded binary read adapter over FileVisor's verified HTTPS range source."""
from __future__ import annotations

from filevisor import (
    RangeObservation,
    RemoteHTTPSource,
    RevisionPin,
    SourceChangedError,
    SourceDescriptor,
)


class RadianceSourceError(IOError):
    """FileVisor source cannot be represented as one stable radiance stream."""


class FileVisorRangeStream:
    """Binary read interface over sequential pinned FileVisor range observations.

    Only one bounded range is resident at a time. Strong/weak revision pins
    permit subsequent range reads. Unknown revision validators permit one
    complete-object range only; they never permit stitching multiple
    separately-observed ranges together.
    """

    def __init__(
        self,
        source: RemoteHTTPSource,
        *,
        chunk_size: int = 64 * 1024,
        start_offset: int = 0,
        expected_pin: RevisionPin | None = None,
        expected_revision_id: str | None = None,
    ):
        if not isinstance(source, RemoteHTTPSource):
            raise TypeError("source must be a FileVisor RemoteHTTPSource")
        if type(chunk_size) is not int or chunk_size < 1:
            raise ValueError("chunk_size must be positive")
        if type(start_offset) is not int or start_offset < 0:
            raise ValueError("start_offset must be non-negative")
        self.source = source
        if chunk_size > source.budget.max_bytes or chunk_size > source.budget.max_memory_bytes:
            raise RadianceSourceError(
                "radiance chunk size exceeds FileVisor per-range or memory budget"
            )
        self.chunk_size = chunk_size
        self.offset = start_offset
        self.range_reads = 0
        self.bytes_read = 0
        self._pending_observation: RangeObservation | None = None
        self._buffer = b""
        self._unknown_range_consumed = False

        # Prefer FileVisor's range-first discovery on a fresh source. The first
        # verified 206 response supplies both source revision metadata and the
        # first bytes, avoiding a separate HEAD round trip. A resumed stream
        # must rediscover and compare its saved pin before reading.
        descriptor = source.cached_descriptor
        if descriptor is None and start_offset == 0 and expected_pin is None:
            first_observation = source.read_range(0, chunk_size, None)
            descriptor = source.cached_descriptor
            if descriptor is None:
                raise RadianceSourceError(
                    "FileVisor range-first read did not establish a source descriptor"
                )
            self._pending_observation = first_observation
            self.range_reads = 1
        elif descriptor is None:
            descriptor = source.describe()

        self.descriptor: SourceDescriptor = descriptor
        self.pin = RevisionPin.from_descriptor(self.descriptor)
        if expected_pin is not None and expected_revision_id is not None:
            raise ValueError("supply expected_pin or expected_revision_id, not both")
        if expected_revision_id is not None and expected_revision_id != self.pin.revision_id:
            raise SourceChangedError(
                "remote source revision digest does not match the radiance cursor"
            )
        if expected_pin is not None and expected_pin != self.pin:
            raise SourceChangedError(
                "remote source revision does not match the checkpointed radiance pin"
            )
        if self.descriptor.size is not None and start_offset > self.descriptor.size:
            raise ValueError("start_offset is beyond the admitted source size")
        if self.pin.strength == "unknown":
            if start_offset != 0:
                raise SourceChangedError(
                    "an unversioned source cannot resume from a prior byte offset"
                )
            if self.descriptor.size is not None and self.descriptor.size > chunk_size:
                raise SourceChangedError(
                    "source has no stable revision validator and exceeds one bounded range"
                )
        self.total_size = self.descriptor.size
        self._finished = self.total_size == 0

    @property
    def source_id(self) -> str:
        return self.descriptor.source_id

    @property
    def source_revision_id(self) -> str:
        return self.pin.revision_id

    @property
    def source_revision(self) -> int:
        # Local ordinal for the stream protocol. The cryptographic FileVisor
        # revision_id, carried alongside it, is the actual remote revision pin.
        return 0

    @property
    def eof(self) -> bool:
        return self._finished

    def tell(self) -> int:
        return self.offset

    def seek(self, offset: int) -> int:
        """Allow only an explicit validated restart offset, never arbitrary rewind."""
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")
        if offset == self.offset:
            return self.offset
        if self.range_reads != 0:
            raise RadianceSourceError(
                "an active range stream cannot seek; construct a new stream with its checkpoint pin"
            )
        if offset and self.pin.strength == "unknown":
            raise SourceChangedError("an unversioned source cannot seek to a later range")
        if self.total_size is not None and offset > self.total_size:
            raise ValueError("offset is beyond source length")
        self.offset = offset
        self._finished = self.total_size is not None and offset == self.total_size
        return self.offset

    def _validate_observation(self, observation: RangeObservation) -> None:
        if observation.source_id != self.descriptor.source_id:
            raise SourceChangedError("FileVisor range belongs to another source")
        if observation.revision_id != self.pin.revision_id:
            raise SourceChangedError("FileVisor range revision differs from the admitted pin")
        if observation.start != self.offset:
            raise RadianceSourceError("FileVisor did not return the requested source offset")
        if len(observation.data) != observation.end - observation.start + 1:
            raise RadianceSourceError("FileVisor range byte count is inconsistent")
        if self.total_size is not None and observation.total_length != self.total_size:
            raise SourceChangedError("remote source length changed within the radiance stream")
        self.total_size = observation.total_length
        if self.offset + len(observation.data) > self.total_size:
            raise RadianceSourceError("range extends beyond admitted source length")

        if self.pin.strength == "unknown":
            self._unknown_range_consumed = True
            if (
                self.offset != 0
                or observation.start != 0
                or observation.end + 1 != observation.total_length
                or len(observation.data) != observation.total_length
            ):
                raise SourceChangedError(
                    "source revision is unknown and returned range is not a complete object"
                )

    def read(self, size: int = -1) -> bytes:
        """Read at most one configured chunk and never more than the requested size."""
        if type(size) is not int:
            raise TypeError("read size must be an integer")
        if size == 0 or self._finished:
            return b""
        if size < 0:
            size = self.chunk_size
        if size > self.chunk_size:
            size = self.chunk_size

        if not self._buffer:
            if self.pin.strength == "unknown":
                if self._unknown_range_consumed:
                    self._finished = True
                    return b""
                if self.total_size is not None:
                    request_length = self.total_size - self.offset
                else:
                    request_length = self.chunk_size
                if request_length < 1 or request_length > self.chunk_size:
                    raise RadianceSourceError(
                        "unversioned source does not fit within one bounded complete-object range"
                    )
            else:
                if self.total_size is not None:
                    if self.offset >= self.total_size:
                        self._finished = True
                        return b""
                    request_length = min(self.chunk_size, self.total_size - self.offset)
                else:
                    request_length = self.chunk_size

            if self._pending_observation is not None:
                observation = self._pending_observation
                self._pending_observation = None
            else:
                observation = self.source.read_range(
                    self.offset, request_length, self.pin
                )
                self.range_reads += 1
            self._validate_observation(observation)
            self._buffer = observation.data
            if not self._buffer:
                self._finished = self.total_size == self.offset
                return b""

        result = self._buffer[:size]
        self._buffer = self._buffer[len(result):]
        self.offset += len(result)
        self.bytes_read += len(result)
        self._finished = self.total_size is not None and self.offset == self.total_size
        return result



__all__ = ["RadianceSourceError", "FileVisorRangeStream"]
