"""PIX-008 lossless wire, independent channels, backpressure, and crash tests."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace

from filevisor import ArtifactStore
from filevisor.journal import JournalCheckpoint, JournalReader, JournalWriter

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes
from experiments.pixel_multifield.streaming_memory.active_vision import StructuralMemory
from observers import (
    ChunkLengthObserver,
    FirstByteObserver,
    channel_handlers,
    default_observers,
)
from protocol import (
    PREFIX,
    RAW_CHANNEL,
    RadianceBackpressure,
    RadianceEmitter,
    RadianceFrame,
    RadianceFrameBuffer,
    RadianceFrameDecoder,
    RadianceProjection,
    RadianceProtocolError,
    RadianceTruncatedStream,
)
from receiver import (
    FileSourceSink,
    MemorySourceSink,
    ReferenceOnlySourceSink,
    RadianceCheckpointStore,
    RadianceReceiver,
)


def context(emitter_sequence=0):
    return {
        "stream_id": "stream-008-A",
        "source_id": "file-object-008",
        "source_revision": 4,
        "ground_version": "radiance-ground-v1",
        "intention_id": "understand-file-structure",
        "intention_revision": 2,
        "next_sequence": emitter_sequence,
    }


def make_emitter(**overrides):
    values = context()
    values.update(overrides)
    return RadianceEmitter(**values)


def source_bytes(length: int) -> bytes:
    return bytes(((index * 31) + (index // 11) + 7) % 256 for index in range(length))


def decode_all(frames):
    decoder = RadianceFrameDecoder()
    result = []
    for frame in frames:
        wire = frame.encode()
        for split in (wire[:1], wire[1:8], wire[8:]):
            result.extend(decoder.feed(split))
    decoder.finish()
    return result


def consume_stream(data: bytes, *, chunk_size: int = 13):
    emitter = make_emitter()
    sink = MemorySourceSink()
    memory = StructuralMemory("pixel-008-integration")
    receiver = RadianceReceiver(
        sink=sink, memory=memory, channel_handlers=channel_handlers()
    )
    frames = tuple(emitter.iter_source(
        io.BytesIO(data), chunk_size=chunk_size,
        observers=default_observers(frame_index_stride=chunk_size)
    ))
    for frame in decode_all(frames):
        receiver.ingest(frame)
    return frames, sink, memory, receiver


def crash_worker(root: Path):
    source_path = root / "source.bin"
    sink_path = root / "reconstructed.bin"
    data_path = root / "stream.fvjr"
    index_path = root / "stream.fvji"
    source = source_path.open("rb")
    sink = FileSourceSink(sink_path)
    writer = JournalWriter(data_path, index_path, stride=1)
    artifacts = ArtifactStore(root / "artifacts")
    from filevisor import OperationLedger
    ledger = OperationLedger(writer, artifacts)
    memory = StructuralMemory("pixel-008-crash-memory")
    receiver = RadianceReceiver(
        sink=sink, memory=memory, channel_handlers=channel_handlers()
    )
    emitter = make_emitter()
    store = RadianceCheckpointStore(ledger)
    checkpoint_saved = False

    for frame in emitter.iter_source(
        source, chunk_size=7, observers=default_observers(frame_index_stride=7)
    ):
        receiver.ingest(frame)
        if (
            not checkpoint_saved
            and receiver.source_offset >= 21
            and frame.channel == FirstByteObserver.channel
        ):
            receipt = store.checkpoint(receiver, logical_time=100)
            (root / "radiance-receipt.json").write_bytes(canonical_bytes(receipt))
            checkpoint = writer.checkpoint()
            (root / "journal-checkpoint.json").write_bytes(
                canonical_bytes(checkpoint.to_dict())
            )
            checkpoint_saved = True
            continue
        if checkpoint_saved:
            # The next frame is a raw source chunk. Its bytes become durable in
            # the external sink, but its cursor/observer updates are not committed.
            if frame.channel == RAW_CHANNEL:
                writer.append(101, {"kind": "pixel.radiance.uncommitted-tail"})
                os._exit(73)
    os._exit(74)


class RadianceWireTests(unittest.TestCase):
    def test_incremental_decoder_is_independent_of_packet_boundaries(self):
        data = source_bytes(4097)
        emitter = make_emitter()
        frames = tuple(emitter.iter_source(
            io.BytesIO(data), chunk_size=127, observers=default_observers(frame_index_stride=127)
        ))
        encoded = b"".join(frame.encode() for frame in frames)
        decoder = RadianceFrameDecoder(max_buffer_bytes=MAX_ONE_FRAME)
        decoded = []
        # One transport write may contain many complete frames. The decoder
        # must parse them incrementally rather than demanding a huge buffer.
        for offset in range(0, len(encoded), 4093):
            decoded.extend(decoder.feed(encoded[offset:offset + 4093]))
        decoder.finish()
        self.assertEqual(tuple(decoded), frames)
        raw = b"".join(frame.payload for frame in decoded if frame.channel == RAW_CHANNEL)
        self.assertEqual(raw, data)

    def test_frame_encoding_is_canonical_and_round_trips_exactly(self):
        frame = make_emitter().emit(RAW_CHANNEL, b"\x00\xffPIXEL")
        encoded = frame.encode()
        self.assertEqual(encoded[:4], b"PXRD")
        self.assertEqual(RadianceFrame.decode(encoded), frame)
        self.assertEqual(RadianceFrame.decode(encoded).payload, b"\x00\xffPIXEL")

    def test_payload_tampering_is_detected(self):
        encoded = bytearray(make_emitter().emit(RAW_CHANNEL, b"reversible").encode())
        encoded[-1] ^= 0x01
        with self.assertRaises(RadianceProtocolError):
            RadianceFrame.decode(bytes(encoded))

    def test_truncated_transport_is_not_silently_accepted(self):
        encoded = make_emitter().emit(RAW_CHANNEL, b"unfinished").encode()
        decoder = RadianceFrameDecoder()
        self.assertEqual(decoder.feed(encoded[:-1]), ())
        with self.assertRaises(RadianceTruncatedStream):
            decoder.finish()

    def test_header_declared_oversize_is_rejected_before_payload_allocation(self):
        prefix = PREFIX.pack(b"PXRD", 1, 0, 1, 99_000_000) + b"{"
        decoder = RadianceFrameDecoder()
        with self.assertRaises(RadianceProtocolError):
            decoder.feed(prefix)

    def test_projection_must_reference_exact_admitted_source_frame(self):
        emitter = make_emitter()
        raw = emitter.emit(RAW_CHANNEL, b"frame-data")
        projection = emitter.emit(
            "observer.test",
            b'{"answer":1}',
            origin=raw,
            content_type="application/json",
        )
        sink = MemorySourceSink()
        receiver = RadianceReceiver(sink=sink)
        receiver.ingest(raw)
        corrupted_origin = replace(
            projection,
            origin_digest="f" * 64,
        )
        with self.assertRaises(RadianceProtocolError):
            receiver.ingest(corrupted_origin)

    def test_global_sequence_and_per_channel_offsets_are_enforced(self):
        emitter = make_emitter()
        raw0 = emitter.emit(RAW_CHANNEL, b"abc")
        projection0 = emitter.emit(
            "observer.test", b"xyz", origin=raw0
        )
        raw1 = emitter.emit(RAW_CHANNEL, b"def")
        receiver = RadianceReceiver(sink=MemorySourceSink())
        receiver.ingest(raw0)
        with self.assertRaises(RadianceProtocolError):
            receiver.ingest(raw1)  # projection sequence 1 was omitted
        receiver.ingest(projection0)
        bad_offset = replace(raw1, offset=99, origin_offset=99)
        with self.assertRaises(RadianceProtocolError):
            receiver.ingest(bad_offset)

    def test_bounded_buffer_signals_backpressure_without_dropping(self):
        emitter = make_emitter()
        frame = emitter.emit(RAW_CHANNEL, b"source-frame")
        buffer = RadianceFrameBuffer(max_frames=1, max_bytes=1000)
        self.assertTrue(buffer.try_push(frame))
        self.assertFalse(buffer.try_push(frame))
        self.assertEqual(buffer.queued_frames, 1)
        recovered = RadianceFrame.decode(buffer.pop())
        self.assertEqual(recovered, frame)
        self.assertEqual(buffer.queued_frames, 0)

    def test_projection_requires_its_source_origin(self):
        emitter = make_emitter()
        raw = emitter.emit(RAW_CHANNEL, b"raw")
        projection = emitter.emit(
            "observer.geometry", b"shape", origin=raw
        )
        other = make_emitter(stream_id="different-stream")
        receiver = RadianceReceiver(sink=MemorySourceSink())
        receiver.ingest(raw)
        foreign_projection = replace(projection, stream_id="different-stream")
        with self.assertRaises(RadianceProtocolError):
            receiver.ingest(foreign_projection)


class RadianceIntegrationTests(unittest.TestCase):
    def test_multichannel_radiance_reconstructs_original_source_exactly(self):
        data = source_bytes(10_003)
        frames, sink, memory, receiver = consume_stream(data, chunk_size=113)
        raw_frames = [frame for frame in frames if frame.channel == RAW_CHANNEL]
        projection_frames = [
            frame for frame in frames
            if frame.channel != RAW_CHANNEL and frame.kind != "stream-end"
        ]
        self.assertEqual(bytes(sink.data), data)
        self.assertEqual(len(projection_frames), len(raw_frames) * 2)
        self.assertEqual(receiver.source_offset, len(data))
        self.assertEqual(receiver.next_sequence, len(frames))
        self.assertTrue(receiver.ended)
        self.assertEqual(memory.claim_count, len(raw_frames) * 2)
        self.assertEqual(memory.evidence_count, len(raw_frames))
        self.assertEqual(
            receiver.channel_offsets["observer.chunk-length"],
            sum(len(frame.payload) for frame in projection_frames
                if frame.channel == "observer.chunk-length"),
        )
        self.assertEqual(
            receiver.channel_offsets["observer.first-byte-class"],
            sum(len(frame.payload) for frame in projection_frames
                if frame.channel == "observer.first-byte-class"),
        )

    def test_one_source_frame_pools_multiple_observers_into_one_evidence_record(self):
        frames, sink, memory, receiver = consume_stream(source_bytes(9), chunk_size=9)
        self.assertEqual(memory.claim_count, 2)
        self.assertEqual(memory.evidence_count, 1)
        self.assertEqual(len(memory.model_view()["evidence_manifest"]), 1)
        self.assertEqual(
            memory.query("file-object-008", "chunk.byte_length")[0]["supporting_specialists"],
            ["chunk-length"],
        )
        self.assertEqual(
            memory.query("file-object-008", "chunk.first_byte_class")[0]["supporting_specialists"],
            ["first-byte-class"],
        )
        self.assertEqual(receiver.metrics()["raw_source_bytes"], 9)

    def test_empty_source_emits_a_valid_end_marker(self):
        emitter = make_emitter()
        frames = tuple(emitter.iter_source(io.BytesIO(b""), observers=default_observers()))
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].channel, "stream.control")
        self.assertEqual(frames[0].kind, "stream-end")
        receiver = RadianceReceiver(sink=MemorySourceSink())
        receiver.ingest(frames[0])
        self.assertTrue(receiver.ended)
        self.assertEqual(receiver.source_offset, 0)
        self.assertEqual(receiver.raw_frame_count, 0)

    def test_stream_end_rejects_mismatched_source_length(self):
        import json
        emitter = make_emitter()
        raw = emitter.emit(RAW_CHANNEL, b"abc")
        end = emitter.finish()
        record = json.loads(end.payload.decode())
        record["source_bytes"] = 4
        from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes
        bad_end = replace(end, payload=canonical_bytes(record), origin_digest=hashlib.sha256(canonical_bytes(record)).hexdigest())
        receiver = RadianceReceiver(sink=MemorySourceSink())
        receiver.ingest(raw)
        with self.assertRaises(RadianceProtocolError):
            receiver.ingest(bad_end)

    def test_source_and_projection_channels_remain_distinct(self):
        data = b"alpha-beta-gamma"
        frames, sink, memory, _receiver = consume_stream(data, chunk_size=4)
        self.assertEqual(
            [f.channel for f in frames[:3]],
            [RAW_CHANNEL, "observer.chunk-length", "observer.first-byte-class"],
        )
        self.assertEqual(bytes(sink.data), data)
        self.assertEqual(memory.fact_count, 2)
        self.assertEqual(memory.claim_count, 8)
        self.assertEqual(memory.evidence_count, 4)
        self.assertEqual(
            {
                row["predicate"]
                for row in memory.facts()
            },
            {"chunk.byte_length", "chunk.first_byte_class"},
        )


MAX_ONE_FRAME = 64 * 1024 + 16 * 1024 * 1024 + PREFIX.size


class RadianceRecoveryTests(unittest.TestCase):
    def test_external_source_persistence_needs_no_local_raw_copy(self):
        from filevisor import OperationLedger

        with tempfile.TemporaryDirectory(prefix="pixel008-reference-only-") as temporary:
            root = Path(temporary)
            writer = JournalWriter(root / "stream.fvjr", root / "stream.fvji", stride=1)
            artifacts = ArtifactStore(root / "artifacts")
            ledger = OperationLedger(writer, artifacts)
            data = source_bytes(1000)
            memory = StructuralMemory("pixel-008-no-local-copy")
            sink = ReferenceOnlySourceSink()
            receiver = RadianceReceiver(
                sink=sink, memory=memory, channel_handlers=channel_handlers()
            )
            emitter = make_emitter()
            for frame in emitter.iter_source(
                io.BytesIO(data), chunk_size=100,
                observers=default_observers(frame_index_stride=100),
            ):
                receiver.ingest(frame)
            self.assertEqual(sink.size, len(data))
            self.assertFalse(hasattr(sink, "data"))
            self.assertFalse(hasattr(sink, "path"))
            self.assertEqual(receiver.source_offset, len(data))
            self.assertEqual(memory.model_view()["evidence_count"], 10)

            store = RadianceCheckpointStore(ledger)
            store.checkpoint(receiver, logical_time=10)
            resumed_sink = ReferenceOnlySourceSink()
            restored, _receipt = store.restore_latest(
                receiver.stream_id,
                sink=resumed_sink,
                channel_handlers=channel_handlers(),
            )
            self.assertEqual(resumed_sink.size, len(data))
            self.assertEqual(restored.cursor(), receiver.cursor())
            self.assertEqual(restored.memory.model_view(), memory.model_view())
            writer.close()


    def test_checkpoint_couples_cursor_and_structural_memory(self):
        from filevisor import OperationLedger

        with tempfile.TemporaryDirectory(prefix="pixel008-checkpoint-") as temporary:
            root = Path(temporary)
            writer = JournalWriter(root / "stream.fvjr", root / "stream.fvji", stride=1)
            artifacts = ArtifactStore(root / "artifacts")
            ledger = OperationLedger(writer, artifacts)
            emitter = make_emitter()
            memory = StructuralMemory("pixel-008-checkpoint")
            sink = MemorySourceSink()
            receiver = RadianceReceiver(
                sink=sink, memory=memory, channel_handlers=channel_handlers()
            )
            for frame in list(emitter.iter_source(
                io.BytesIO(source_bytes(30)), chunk_size=10,
                observers=default_observers(frame_index_stride=10)
            ))[:3]:
                receiver.ingest(frame)
            store = RadianceCheckpointStore(ledger)
            receipt = store.checkpoint(receiver, logical_time=10)
            restored, restored_receipt = store.restore_latest(
                receiver.stream_id, sink=sink, channel_handlers=channel_handlers()
            )
            self.assertEqual(restored_receipt, receipt)
            self.assertEqual(restored.cursor(), receiver.cursor())
            self.assertEqual(restored.memory.model_view(), receiver.memory.model_view())
            writer.close()

    def test_hard_crash_discards_uncheckpointed_raw_tail_and_resumes_exactly(self):
        from filevisor import OperationLedger

        with tempfile.TemporaryDirectory(prefix="pixel008-crash-") as temporary:
            root = Path(temporary)
            source = source_bytes(83)
            (root / "source.bin").write_bytes(source)
            env = dict(os.environ)
            repo_root = str(Path(__file__).resolve().parents[3])
            env["PYTHONPATH"] = repo_root + os.pathsep + env.get("PYTHONPATH", "")
            child = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "--crash-after-uncheckpointed-raw", str(root)],
                capture_output=True, text=True, timeout=25, env=env,
            )
            self.assertEqual(child.returncode, 73, child.stderr)
            sink_path = root / "reconstructed.bin"
            self.assertEqual(sink_path.stat().st_size, 28)

            checkpoint = JournalCheckpoint.from_dict(
                json.loads((root / "journal-checkpoint.json").read_text(encoding="utf-8"))
            )
            resumed_writer = JournalWriter.resume(
                root / "stream.fvjr", root / "stream.fvji", checkpoint
            )
            artifacts = ArtifactStore(root / "artifacts")
            sink = FileSourceSink(sink_path)
            try:
                with JournalReader(root / "stream.fvjr", root / "stream.fvji") as reader:
                    ledger = OperationLedger.recover(reader, resumed_writer, artifacts)
                    reader.verify()
                store = RadianceCheckpointStore(ledger)
                receiver, receipt = store.restore_latest(
                    "stream-008-A", sink=sink, channel_handlers=channel_handlers()
                )
                self.assertEqual(receiver.source_offset, 21)
                self.assertEqual(sink.size, 21)  # uncheckpointed seven-byte tail removed

                with (root / "source.bin").open("rb") as source_stream:
                    source_stream.seek(receiver.source_offset)
                    emitter = RadianceEmitter.resume(receiver.cursor())
                    for frame in emitter.iter_source(
                        source_stream, chunk_size=7, observers=default_observers(frame_index_stride=7)
                    ):
                        receiver.ingest(frame)

                expected_chunks = (len(source) + 6) // 7
                self.assertEqual(sink.path.read_bytes(), source)
                self.assertEqual(receiver.source_offset, len(source))
                self.assertTrue(receiver.ended)
                self.assertEqual(receiver.raw_frame_count, expected_chunks)
                self.assertGreater(receiver.next_sequence, receipt["next_sequence"])
                self.assertEqual(receiver.memory.claim_count, expected_chunks * 2)
                self.assertEqual(receiver.memory.evidence_count, expected_chunks)
            finally:
                resumed_writer.close()

    def test_checkpoint_replay_does_not_change_structural_evidence_counts(self):
        from filevisor import OperationLedger

        with tempfile.TemporaryDirectory(prefix="pixel008-idempotent-") as temporary:
            root = Path(temporary)
            writer = JournalWriter(root / "x.fvjr", root / "x.fvji", stride=1)
            artifacts = ArtifactStore(root / "objects")
            ledger = OperationLedger(writer, artifacts)
            receiver = RadianceReceiver(
                sink=MemorySourceSink(),
                memory=StructuralMemory("pixel-008-idempotence"),
                channel_handlers=channel_handlers(),
            )
            for frame in make_emitter().iter_source(
                io.BytesIO(b"repeat"), chunk_size=6,
                observers=default_observers(frame_index_stride=6)
            ):
                receiver.ingest(frame)
            store = RadianceCheckpointStore(ledger)
            first = store.checkpoint(receiver, logical_time=1)
            second = store.checkpoint(receiver, logical_time=3)
            self.assertEqual(first, second)
            writer.close()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--crash-after-uncheckpointed-raw":
        crash_worker(Path(sys.argv[2]))
    else:
        unittest.main()
