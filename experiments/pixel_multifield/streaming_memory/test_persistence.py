"""PIX-007 FileVisor checkpoint, snapshot verification, and hard-crash restore tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from filevisor import ArtifactStore, OperationLedger
from filevisor.journal import JournalCheckpoint, JournalReader, JournalWriter

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes, digest
from experiments.pixel_multifield.observer_join.join_contract import SourcePin
from active_vision import StructuralClaim, StructuralMemory, MemoryContractError
from persistence import (
    StructuralMemoryCheckpointStore,
    StructuralMemoryPersistenceError,
)


def make_pin(revision: int) -> SourcePin:
    return SourcePin(
        "durable-video-stream",
        revision,
        digest({"stream": "durable-video-stream", "source_revision": revision}),
    )


def make_claim(frame: int, revision: int, value: str = "red") -> StructuralClaim:
    return StructuralClaim.create(
        entity_id="object-17",
        predicate="surface.colour",
        value=value,
        frame_index=frame,
        source_pin=make_pin(revision),
        ground_version="vision-ground-v3",
        evidence_ref="filevisor://frames/stream-A/" + str(frame),
        frame_digest=digest({"frame": frame, "revision": revision}),
        intention_id="track-visible-object",
        intention_revision=2,
        specialist_id="colour-specialist",
        confidence=0.97,
        modality="visual-colour",
    )


def journal_paths(root: Path):
    return root / "memory.fvjr", root / "memory.fvji"


def write_atomic(path: Path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(canonical_bytes(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def crash_worker(root: Path):
    data_path, index_path = journal_paths(root)
    writer = JournalWriter(data_path, index_path, stride=1)
    artifacts = ArtifactStore(root / "objects")
    ledger = OperationLedger(writer, artifacts)
    memory = StructuralMemory("pixel-007-hard-crash")
    for frame in range(4):
        memory.ingest(make_claim(frame, frame))
    store = StructuralMemoryCheckpointStore(ledger)
    receipt = store.checkpoint(memory, logical_time=10)
    write_atomic(root / "checkpoint-receipt.json", receipt)
    checkpoint = writer.checkpoint()
    write_atomic(root / "journal-checkpoint.json", checkpoint.to_dict())
    writer.append(99, {"kind": "uncommitted.pixel007.tail"})
    os._exit(73)


class StructuralMemoryCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pixel007-checkpoint-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data_path, self.index_path = journal_paths(self.root)
        self.writer = JournalWriter(self.data_path, self.index_path, stride=1)
        self.addCleanup(self.writer.close)
        self.artifacts = ArtifactStore(self.root / "objects")
        self.ledger = OperationLedger(self.writer, self.artifacts)
        self.memory = StructuralMemory("pixel-007-test-memory")
        self.store = StructuralMemoryCheckpointStore(self.ledger)

    def test_checkpoint_restores_structural_facts_and_exact_external_pins(self):
        for frame in range(5):
            self.memory.ingest(make_claim(frame, frame))
        receipt = self.store.checkpoint(self.memory, logical_time=10)
        restored, restored_receipt = self.store.restore_latest(self.memory.memory_id)
        self.assertEqual(restored.model_view(), self.memory.model_view())
        self.assertEqual(restored_receipt, receipt)
        episode = restored.query("object-17", "surface.colour")[0]
        self.assertEqual(episode["support_count"], 5)
        self.assertEqual(
            [item["source_pin"]["revision"] for item in restored.evidence_for_episode(episode)],
            [0, 1, 2, 3, 4],
        )
        # The restored fact index remains writable and extends this episode.
        restored.ingest(make_claim(5, 5))
        extended = restored.query("object-17", "surface.colour")[0]
        self.assertEqual((extended["start_frame"], extended["end_frame"]), (0, 5))
        self.assertEqual(extended["support_count"], 6)
        snapshot = self.ledger.read_committed_result(receipt["operation_id"]).decode()
        self.assertNotIn("payload", snapshot)
        self.assertEqual(receipt["status"], "committed")

    def test_same_revision_checkpoint_is_idempotent_and_new_revision_supersedes(self):
        self.memory.ingest(make_claim(0, 0))
        first = self.store.checkpoint(self.memory, logical_time=1)
        duplicate = self.store.checkpoint(self.memory, logical_time=3)
        self.assertEqual(first, duplicate)
        snapshots = [
            item for item in self.ledger.projection()
            if item["descriptor"].get("schema") == "pixel.structural-memory-checkpoint.v1"
        ]
        self.assertEqual(len(snapshots), 1)

        self.memory.ingest(make_claim(1, 1))
        second = self.store.checkpoint(self.memory, logical_time=5)
        self.assertGreater(second["revision"], first["revision"])
        restored, latest = self.store.restore_latest(self.memory.memory_id)
        self.assertEqual(latest["operation_id"], second["operation_id"])
        self.assertEqual(restored.model_view(), self.memory.model_view())

    def test_restore_rejects_tampered_snapshot_even_with_a_recomputed_outer_digest(self):
        self.memory.ingest(make_claim(0, 0))
        model = self.memory.model_view()
        tampered = dict(model)
        tampered["episodes"] = [dict(model["episodes"][0])]
        tampered["episodes"][0]["value"] = "blue"
        body = {key: value for key, value in tampered.items() if key != "model_digest"}
        tampered["model_digest"] = digest(body)
        with self.assertRaises(MemoryContractError):
            StructuralMemory.from_model_view(tampered)

    def test_hard_crash_after_snapshot_commit_restores_latest_memory_without_reclassification(self):
        with tempfile.TemporaryDirectory(prefix="pixel007-crash-") as temporary:
            root = Path(temporary)
            env = dict(os.environ)
            repo_root = str(Path(__file__).resolve().parents[3])
            env["PYTHONPATH"] = repo_root + os.pathsep + env.get("PYTHONPATH", "")
            child = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "--crash-after-memory-checkpoint", str(root)],
                capture_output=True, text=True, timeout=20, env=env,
            )
            self.assertEqual(child.returncode, 73, child.stderr)

            data_path, index_path = journal_paths(root)
            checkpoint = JournalCheckpoint.from_dict(
                json.loads((root / "journal-checkpoint.json").read_text(encoding="utf-8"))
            )
            resumed = JournalWriter.resume(data_path, index_path, checkpoint)
            artifacts = ArtifactStore(root / "objects")
            try:
                with JournalReader(data_path, index_path) as reader:
                    ledger = OperationLedger.recover(reader, resumed, artifacts)
                    self.assertEqual(reader.verify(), 2)
                store = StructuralMemoryCheckpointStore(ledger)
                restored, receipt = store.restore_latest("pixel-007-hard-crash")
                self.assertEqual(restored.revision, 4)
                episode = restored.query("object-17", "surface.colour")[0]
                self.assertEqual(episode["start_frame"], 0)
                self.assertEqual(episode["end_frame"], 3)
                self.assertEqual(len(restored.evidence_for_episode(episode)), 4)
                saved_receipt = json.loads(
                    (root / "checkpoint-receipt.json").read_text(encoding="utf-8")
                )
                self.assertEqual(receipt, saved_receipt)
                self.assertEqual(receipt["status"], "committed")
            finally:
                resumed.close()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--crash-after-memory-checkpoint":
        crash_worker(Path(sys.argv[2]))
    else:
        unittest.main()
