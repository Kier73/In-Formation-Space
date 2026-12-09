"""PIX-008 FileVisor range-stream adapter tests; no network access required."""
from __future__ import annotations

import io
import unittest

from filevisor import (
    RangeObservation,
    RemoteHTTPSource,
    ResourceBudget,
    RevisionPin,
    SourceChangedError,
    SourceDescriptor,
)

from experiments.pixel_multifield.affordance_replay.contracts import digest
from observers import channel_handlers, default_observers
from protocol import RAW_CHANNEL, RadianceEmitter, RadianceFrameDecoder
from range_source import FileVisorRangeStream, RadianceSourceError
from receiver import MemorySourceSink, RadianceReceiver
from experiments.pixel_multifield.streaming_memory.active_vision import StructuralMemory


class FakeRangeSource(RemoteHTTPSource):
    """Fake the verified FileVisor range contract, preserving pin/offset semantics."""

    def __init__(self, data: bytes, *, strength="strong", size_known=True, mutate_after=None):
        self.data = data
        self.budget = ResourceBudget(
            max_bytes=1024,
            max_memory_bytes=2048,
            max_total_bytes=1_000_000,
            max_requests=100,
        )
        self.request_count = 0
        self.bytes_transferred = 0
        self._range_read_count = 0
        size = len(data) if size_known else None
        self._descriptor = SourceDescriptor(
            source_id=digest({"fake-source": "range-adapter"}),
            locator="https://source.example/object.bin",
            size=size,
            media_type="application/octet-stream",
            etag='"stable-revision"' if strength == "strong" else None,
            last_modified="Tue, 08 Dec 2026 12:00:00 GMT" if strength == "weak" else None,
            range_advertised=True,
            revision_id=digest({"fake-revision": strength, "length": len(data)}),
            revision_strength=strength,
        )
        self.mutate_after = mutate_after

    def describe(self):
        return self._descriptor

    def read_range(self, start, length, pin=None):
        if pin != RevisionPin.from_descriptor(self._descriptor):
            raise SourceChangedError("test source pin mismatch")
        if self.mutate_after is not None and self._range_read_count >= self.mutate_after:
            raise SourceChangedError("test source changed during streaming")
        if self._range_read_count and pin.strength == "unknown":
            raise SourceChangedError("unversioned source permits a single read")
        if start < 0 or start >= len(self.data):
            raise ValueError("range start is outside source")
        body = self.data[start:min(start + length, len(self.data))]
        observation = RangeObservation(
            source_id=self._descriptor.source_id,
            revision_id=self._descriptor.revision_id,
            start=start,
            end=start + len(body) - 1,
            total_length=len(self.data),
            data=body,
            bytes_transferred=len(body),
            scope=(
                "complete-object"
                if start == 0 and len(body) == len(self.data)
                else "verified-range"
            ),
        )
        self._range_read_count += 1
        self.request_count += 1
        self.bytes_transferred += len(body)
        return observation


class RangeFirstFakeSource(FakeRangeSource):
    """Simulate an origin that supports ranges but not a separate HEAD request."""

    def __init__(self, data: bytes, *, strength="strong"):
        super().__init__(data, strength=strength)
        self._discovered_descriptor = self._descriptor
        self._descriptor = None
        self.describe_calls = 0

    def describe(self):
        self.describe_calls += 1
        raise AssertionError("range-first discovery should not issue a HEAD request")

    def read_range(self, start, length, pin=None):
        if self._descriptor is None:
            if pin is not None:
                raise SourceChangedError("first range discovery does not accept a pre-supplied pin")
            self._descriptor = self._discovered_descriptor
            pin = RevisionPin.from_descriptor(self._descriptor)
        return super().read_range(start, length, pin)


class FileVisorRangeStreamTests(unittest.TestCase):
    def test_bounded_range_reads_feed_radiance_without_materializing_source_file(self):
        source_bytes = bytes((i * 17 + 3) % 256 for i in range(257))
        remote = FakeRangeSource(source_bytes)
        stream = FileVisorRangeStream(remote, chunk_size=31)
        self.assertEqual(stream.source_id, remote.describe().source_id)
        self.assertEqual(stream.source_revision_id, remote.describe().revision_id)

        emitter = RadianceEmitter(
            stream_id="range-stream",
            source_id=stream.source_id,
            source_revision=stream.source_revision,
            source_revision_id=stream.source_revision_id,
            ground_version="range-ground-v1",
            intention_id="inspect-range-stream",
            intention_revision=1,
        )
        memory = StructuralMemory("range-adapter-memory")
        sink = MemorySourceSink()
        receiver = RadianceReceiver(
            sink=sink,
            memory=memory,
            channel_handlers=channel_handlers(),
        )
        decoder = RadianceFrameDecoder()
        frames_seen = []
        for frame in emitter.iter_source(
            stream,
            chunk_size=31,
            observers=default_observers(frame_index_stride=31),
        ):
            encoded = frame.encode()
            for packet_start in range(0, len(encoded), 23):
                for decoded in decoder.feed(encoded[packet_start:packet_start + 23]):
                    receiver.ingest(decoded)
                    frames_seen.append(decoded)
        decoder.finish()

        self.assertEqual(bytes(sink.data), source_bytes)
        self.assertEqual(stream.tell(), len(source_bytes))
        self.assertEqual(stream.bytes_read, len(source_bytes))
        self.assertEqual(stream.range_reads, 9)
        self.assertEqual(receiver.raw_frame_count, 9)
        self.assertTrue(receiver.ended)
        self.assertEqual(receiver.source_revision_id, remote.describe().revision_id)
        self.assertTrue(all(f.source_revision_id == remote.describe().revision_id for f in frames_seen))
        self.assertEqual(memory.claim_count, 18)
        self.assertEqual(memory.evidence_count, 9)

    def test_first_range_is_also_source_discovery_without_a_head_request(self):
        data = bytes((i * 9 + 1) % 256 for i in range(53))
        remote = RangeFirstFakeSource(data)
        stream = FileVisorRangeStream(remote, chunk_size=11)
        self.assertEqual(remote.describe_calls, 0)
        self.assertEqual(remote.range_read_count, 1)  # prefetched first source frame
        self.assertEqual(stream.source_revision_id, remote._discovered_descriptor.revision_id)

        pieces = [stream.read(11)]
        while True:
            piece = stream.read(11)
            if not piece:
                break
            pieces.append(piece)
        self.assertEqual(b"".join(pieces), data)
        self.assertEqual(remote.describe_calls, 0)
        self.assertEqual(stream.bytes_read, len(data))
        self.assertEqual(stream.range_reads, 5)

    def test_read_never_returns_more_than_requested_and_buffers_only_one_range(self):
        data = b"0123456789abcdefghijklmnop"
        remote = RangeFirstFakeSource(data)
        stream = FileVisorRangeStream(remote, chunk_size=8)
        self.assertEqual(stream.read(3), data[:3])
        self.assertEqual(stream.read(2), data[3:5])
        self.assertEqual(stream.range_reads, 1)
        self.assertEqual(stream.read(8), data[5:8])
        self.assertEqual(stream.range_reads, 1)
        self.assertEqual(stream.read(8), data[8:16])
        self.assertEqual(stream.range_reads, 2)

    def test_filevisor_revision_pin_is_required_to_resume_at_nonzero_offset(self):
        data = b"0123456789abcdefghij"
        remote = FakeRangeSource(data, strength="strong")
        first = FileVisorRangeStream(remote, chunk_size=5)
        self.assertEqual(first.read(5), data[:5])
        pin = first.pin

        resumed = FileVisorRangeStream(
            remote,
            chunk_size=5,
            start_offset=5,
            expected_pin=pin,
        )
        self.assertEqual(resumed.read(5), data[5:10])

        changed_pin = RevisionPin(
            source_id=pin.source_id,
            revision_id="f" * 64,
            strength=pin.strength,
            etag=pin.etag,
            last_modified=pin.last_modified,
            size=pin.size,
        )
        with self.assertRaises(SourceChangedError):
            FileVisorRangeStream(
                remote,
                chunk_size=5,
                start_offset=10,
                expected_pin=changed_pin,
            )

    def test_cursor_revision_digest_is_sufficient_to_resume_from_exact_remote_revision(self):
        data = b"0123456789abcdefghij"
        original_source = FakeRangeSource(data, strength="strong")
        original_stream = FileVisorRangeStream(original_source, chunk_size=5)
        self.assertEqual(original_stream.read(5), data[:5])
        cursor_revision_id = original_stream.source_revision_id

        resumed_source = FakeRangeSource(data, strength="strong")
        resumed_stream = FileVisorRangeStream(
            resumed_source,
            chunk_size=5,
            start_offset=5,
            expected_revision_id=cursor_revision_id,
        )
        self.assertEqual(resumed_stream.read(5), data[5:10])

        changed_source = FakeRangeSource(data + b"!", strength="strong")
        with self.assertRaises(SourceChangedError):
            FileVisorRangeStream(
                changed_source,
                chunk_size=5,
                start_offset=5,
                expected_revision_id=cursor_revision_id,
            )

    def test_unversioned_small_object_is_admitted_as_one_complete_range(self):
        data = b"small complete object"
        remote = FakeRangeSource(data, strength="unknown")
        stream = FileVisorRangeStream(remote, chunk_size=64)
        self.assertEqual(stream.read(64), data)
        self.assertEqual(stream.read(64), b"")
        self.assertEqual(stream.range_reads, 1)
        self.assertTrue(stream.eof)

    def test_unversioned_large_object_is_refused_before_multiple_range_reads(self):
        remote = FakeRangeSource(b"x" * 100, strength="unknown")
        with self.assertRaises(SourceChangedError):
            FileVisorRangeStream(remote, chunk_size=16)
        self.assertEqual(remote.range_read_count, 0)

    def test_unversioned_unknown_size_is_refused_if_first_range_is_not_complete(self):
        remote = FakeRangeSource(
            b"x" * 100, strength="unknown", size_known=False
        )
        stream = FileVisorRangeStream(remote, chunk_size=16)
        with self.assertRaises(SourceChangedError):
            stream.read(16)
        self.assertEqual(remote.range_read_count, 1)

    def test_source_size_change_between_strongly_pinned_ranges_is_refused(self):
        remote = FakeRangeSource(b"abcdefghij", strength="strong")
        stream = FileVisorRangeStream(remote, chunk_size=4)
        self.assertEqual(stream.read(4), b"abcd")
        original = remote.data
        remote.data = b"abcdefghijk"
        with self.assertRaises(SourceChangedError):
            stream.read(4)

    def test_chunk_size_must_fit_filevisor_memory_budget(self):
        remote = FakeRangeSource(b"abc")
        with self.assertRaises(RadianceSourceError):
            FileVisorRangeStream(remote, chunk_size=4096)


if __name__ == "__main__":
    unittest.main()
