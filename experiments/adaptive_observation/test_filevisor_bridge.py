from __future__ import annotations

from dataclasses import dataclass
import hashlib
from types import SimpleNamespace
import unittest

from experiments.adaptive_observation.filevisor_bridge import (
    FileVisorAdaptiveSession,
    FileVisorBridgeError,
)
from experiments.adaptive_observation.structural_vision_bridge import (
    build_window_priority_hints,
)
from experiments.pixel_multifield.adaptive_observation.contracts import NoveltyReceipt
from experiments.pixel_multifield.adaptive_observation.tokenizer import AdaptiveTokenizer


@dataclass(frozen=True)
class FakePin:
    source_id: str
    revision_id: str
    strength: str = "strong"


@dataclass(frozen=True)
class FakeDescriptor:
    source_id: str
    revision_id: str
    etag: str
    size: int
    revision_strength: str = "strong"


class FakeFileVisorHandle:
    def __init__(self, payload: bytes, *, etag: str = '"fixture-v1"',
                 strength: str = "strong", malformed: bool = False):
        self.payload = payload
        self.source_id = "a" * 64
        self.revision_id = "b" * 64
        self.etag = etag
        self.strength = strength
        self.malformed = malformed
        self.drift_on_read = False
        self.read_calls = []
        self.retained_flags = []

    @property
    def total_bytes(self):
        return len(self.payload)

    def pin(self):
        return FakePin(self.source_id, self.revision_id, self.strength)

    def revalidate(self):
        if self.drift_on_read:
            return FakePin(self.source_id, "c" * 64, self.strength)
        return self.pin()

    def describe(self):
        revision_id = "c" * 64 if self.drift_on_read else self.revision_id
        return FakeDescriptor(
            self.source_id, revision_id, self.etag, len(self.payload),
            self.strength,
        )

    def read(self, offset, length, *, retain=False, use_retained=True):
        self.read_calls.append((offset, length))
        self.retained_flags.append((retain, use_retained))
        data = self.payload[offset:offset + length]
        start = offset + 1 if self.malformed else offset
        return SimpleNamespace(
            source_id=self.source_id,
            revision_id=self.revision_id,
            start=start,
            end=offset + length - 1,
            total_length=len(self.payload),
            data=data,
            bytes_transferred=len(data),
            response_status=206,
            scope="verified-range",
        )


class FileVisorAdaptiveBridgeTests(unittest.TestCase):
    def make_session(self, handle):
        return FileVisorAdaptiveSession(
            handle,
            ground_version="byte-ground-v1",
            intention_id="inspect-remote-stream",
            intention_revision=4,
            source_revision=0,
            window_size=8,
        )

    def test_filevisor_range_reads_feed_only_acquired_pixel009_units(self):
        payload = bytes(range(32))
        handle = FakeFileVisorHandle(payload)
        session = self.make_session(handle)

        result = session.acquire_round(budget_bytes=16)

        self.assertEqual(result.plan.selected_windows, (1, 3))
        self.assertEqual(result.plan.planned_bytes, 16)
        self.assertEqual(sum(item.length for item in result.range_receipts), 16)
        self.assertEqual(len(result.pixel_units), 2)
        self.assertEqual(len(handle.read_calls), 2)
        self.assertEqual(sum(length for _, length in handle.read_calls), 16)
        self.assertTrue(all(flags == (False, True) for flags in handle.retained_flags))
        self.assertEqual(
            {unit.frame_digest for unit in result.pixel_units},
            {
                hashlib.sha256(payload[index * 8:(index + 1) * 8]).hexdigest()
                for index in result.plan.selected_windows
            },
        )
        self.assertTrue(all(unit.source_revision_id == "b" * 64 for unit in result.pixel_units))
        self.assertEqual(result.session_receipt["observed_bytes"], 16)
        self.assertEqual(result.session_receipt["source_bytes_persisted_by_planner"], False)

    def test_next_round_refines_same_filevisor_source_without_mixing_revisions(self):
        payload = b"A" * 16 + bytes(range(16))
        handle = FakeFileVisorHandle(payload)
        session = self.make_session(handle)

        first = session.acquire_round(budget_bytes=16)
        second = session.acquire_round(budget_bytes=16)

        self.assertEqual(first.plan.strategy, "stratified-initial")
        self.assertEqual(second.plan.strategy, "residual-and-gap-refinement")
        self.assertTrue(
            set(first.plan.selected_windows).isdisjoint(second.plan.selected_windows)
        )
        self.assertEqual(second.session_receipt["observed_bytes"], 32)
        self.assertEqual(len(second.pixel_units), 4)


    def test_filevisor_acquisition_accepts_context_bound_structural_vision_hints(self):
        payload = b"".join((
            bytes([61]) * (8 * 64),
            bytes([98]) * (16 * 64),
            bytes([135]) * (8 * 64),
        ))
        handle = FakeFileVisorHandle(payload)
        session = FileVisorAdaptiveSession(
            handle,
            ground_version="byte-ground-v1",
            intention_id="inspect-remote-stream",
            intention_revision=4,
            source_revision=0,
            window_size=64,
        )
        first = session.acquire_round(budget_bytes=128)
        self.assertEqual(first.plan.selected_windows, (8, 24))
        tokenizer = AdaptiveTokenizer()
        tokens = tokenizer.push_many(first.pixel_units) + tokenizer.flush()
        self.assertEqual(len(tokens), 2)
        receipts = tuple(
            NoveltyReceipt(
                token_id=token.token_id,
                stream_id="sv-filevisor-test",
                sequence=token.last_sequence + 1,
                route="NOVEL" if index == 0 else "ROUTINE",
                residual=0.8 if index == 0 else 0.0,
                surprise_ratio=4.2 if index == 0 else 1.0,
                novelty_ppm=1_000_000 if index == 0 else 0,
                settled=False,
                source_revision_id=token.source_revision_id,
                ground_version=token.ground_version,
                intention_id=token.intention_id,
                intention_revision=token.intention_revision,
            )
            for index, token in enumerate(tokens)
        )
        hints = build_window_priority_hints(tokens, receipts, window_size=64)

        second = session.acquire_round(
            budget_bytes=128,
            attention_hints=hints,
        )

        self.assertEqual(second.plan.attention_hint_digest, hints.hint_digest)
        self.assertTrue(any(abs(index - 8) <= 1 for index in second.plan.selected_windows))
        self.assertEqual(second.session_receipt["observed_bytes"], 256)

    def test_filevisor_revision_drift_refuses_the_round(self):
        handle = FakeFileVisorHandle(b"A" * 32)
        session = self.make_session(handle)
        handle.drift_on_read = True
        with self.assertRaisesRegex(FileVisorBridgeError, "revision drifted"):
            session.acquire_round(budget_bytes=8)

    def test_malformed_filevisor_range_coordinates_are_rejected(self):
        handle = FakeFileVisorHandle(b"A" * 32, malformed=True)
        session = self.make_session(handle)
        with self.assertRaisesRegex(FileVisorBridgeError, "outside the admitted plan"):
            session.acquire_round(budget_bytes=8)

    def test_weak_filevisor_revision_pin_is_rejected(self):
        handle = FakeFileVisorHandle(b"A" * 32, strength="weak")
        with self.assertRaisesRegex(FileVisorBridgeError, "pin must be strong"):
            self.make_session(handle)

    def test_weak_etag_is_rejected(self):
        handle = FakeFileVisorHandle(b"A" * 32, etag='W/"weak"')
        with self.assertRaisesRegex(FileVisorBridgeError, "strong ETag"):
            self.make_session(handle)


if __name__ == "__main__":
    unittest.main()
