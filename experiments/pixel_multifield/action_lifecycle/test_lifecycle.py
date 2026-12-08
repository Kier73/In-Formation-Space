"""PIX-005 state-machine, partial-effect, and hard-crash recovery tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from experiments.pixel_multifield.affordance_replay.contracts import (
    ActionCandidate, SnapshotStamp, canonical_bytes, digest,
)
from experiments.pixel_multifield.action_lifecycle.lifecycle import (
    ActionAdmissionRefused, ActionLifecycle, ActionLifecycleError, ActionTrace,
    EffectReceipt, replay_action_state,
)

try:
    from filevisor import (
        ArtifactStore, JournalCheckpoint, JournalReader, JournalWriter,
        OperationLedger, operation_identity,
    )
except ImportError:
    ArtifactStore = JournalCheckpoint = JournalReader = JournalWriter = None
    OperationLedger = operation_identity = None


def fixture_candidate(source_revision=7):
    stamp = SnapshotStamp(
        source_id="pixel005-fixture-source",
        ground_version="pixel005-ground-v1",
        source_revision=source_revision,
        intention_id="complete-workspace-transition",
        intention_revision=3,
        frame_digest="a" * 64,
    )
    candidate = ActionCandidate(
        stamp=stamp,
        control_id="advance",
        operation="advance",
        role="button",
        accessible_name="Advance workspace",
        enabled=True,
    )
    return candidate, stamp


class FixtureEffectOwner:
    """Single-writer atomic effect owner used only by this finite experiment."""

    def __init__(self, path: Path):
        self.path = path
        if not path.exists():
            self._write({"schema": "pixel005.effect-owner.v1", "operations": {}})
        self._read()

    def _read(self):
        value = json.loads(self.path.read_text(encoding="utf-8"))
        if value.get("schema") != "pixel005.effect-owner.v1":
            raise ValueError("unsupported fixture effect owner")
        body = {"schema": value["schema"], "operations": value["operations"]}
        if value.get("content_digest") != digest(body):
            raise ValueError("fixture effect-owner digest mismatch")
        return body

    def _write(self, body):
        value = {**body, "content_digest": digest(body)}
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("wb") as stream:
            stream.write(canonical_bytes(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.path)

    def commit(self, candidate, operation_id):
        body = self._read()
        existing = body["operations"].get(operation_id)
        if existing is not None:
            if existing["candidate_id"] != candidate.candidate_id:
                raise ValueError("operation identity was reused for another candidate")
            return EffectReceipt.from_dict(existing["receipt"]), False
        receipt = EffectReceipt.create(
            operation_id=operation_id,
            owner_id="finite-local-effect-owner",
            source_id=candidate.stamp.source_id,
            ground_version=candidate.stamp.ground_version,
            before_revision=candidate.stamp.source_revision,
            after_revision=candidate.stamp.source_revision + 1,
            outcome="committed",
            result_digest=digest({"candidate_id": candidate.candidate_id, "effect": "advanced"}),
        )
        body["operations"][operation_id] = {
            "candidate_id": candidate.candidate_id,
            "receipt": receipt.to_dict(),
        }
        self._write(body)
        return receipt, True

    def lookup(self, operation_id):
        value = self._read()["operations"].get(operation_id)
        return EffectReceipt.from_dict(value["receipt"]) if value else None

    def count(self):
        return len(self._read()["operations"])


def _paths(root):
    return root / "events.fvjr", root / "events.fvji"


def _crash_before_effect_event(root: Path):
    candidate = ActionCandidate.from_dict(
        json.loads((root / "candidate.json").read_text(encoding="utf-8"))
    )
    data, index = _paths(root)
    writer = JournalWriter(data, index, stride=1)
    artifacts = ArtifactStore(root / "artifacts")
    ledger = OperationLedger(writer, artifacts)
    lifecycle = ActionLifecycle(writer, ledger, candidate)
    lifecycle.admit(candidate.stamp, logical_time=1)
    lifecycle.request_dispatch("dispatch-1", logical_time=2)
    lifecycle.accept_dispatch("dispatch-1", {"receiver": "local-fixture", "accepted": True},
                              logical_time=3)
    checkpoint = writer.checkpoint()
    (root / "checkpoint.json").write_bytes(canonical_bytes(checkpoint.to_dict()))
    owner = FixtureEffectOwner(root / "owner.json")
    owner.commit(candidate, lifecycle.trace.operation_id)
    # A durable tail after the checkpoint must be discarded on resume.
    writer.append(99, {"kind": "uncommitted.fixture.tail"})
    os._exit(73)


class ActionLifecycleTests(unittest.TestCase):
    @unittest.skipIf(OperationLedger is None, "FileVisor installed by pinned cross-repository CI")
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pixel005-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data, self.index = _paths(self.root)
        self.writer = JournalWriter(self.data, self.index, stride=1)
        self.addCleanup(self.writer.close)
        self.artifacts = ArtifactStore(self.root / "artifacts")
        self.ledger = OperationLedger(self.writer, self.artifacts)
        self.candidate, self.stamp = fixture_candidate()
        self.lifecycle = ActionLifecycle(self.writer, self.ledger, self.candidate)

    def dispatch_accepted(self):
        self.lifecycle.admit(self.stamp, logical_time=1)
        self.lifecycle.request_dispatch("dispatch-1", logical_time=2)
        self.lifecycle.accept_dispatch(
            "dispatch-1", {"receiver": "test-sink", "accepted": True}, logical_time=3
        )

    def committed_receipt(self, after_revision=None):
        return EffectReceipt.create(
            operation_id=self.lifecycle.trace.operation_id,
            owner_id="test-owner",
            source_id=self.stamp.source_id,
            ground_version=self.stamp.ground_version,
            before_revision=self.stamp.source_revision,
            after_revision=after_revision if after_revision is not None else self.stamp.source_revision + 1,
            outcome="committed",
            result_digest="b" * 64,
        )

    def successor(self, revision):
        return SnapshotStamp(
            source_id=self.stamp.source_id,
            ground_version=self.stamp.ground_version,
            source_revision=revision,
            intention_id=self.stamp.intention_id,
            intention_revision=self.stamp.intention_revision,
            frame_digest="c" * 64,
        )

    def test_partial_effect_is_not_success_and_final_observation_is_required(self):
        self.dispatch_accepted()
        partial = EffectReceipt.create(
            operation_id=self.lifecycle.trace.operation_id,
            owner_id="test-owner",
            source_id=self.stamp.source_id,
            ground_version=self.stamp.ground_version,
            before_revision=self.stamp.source_revision,
            after_revision=self.stamp.source_revision + 1,
            outcome="partial",
            result_digest="d" * 64,
        )
        self.lifecycle.record_effect(partial, logical_time=4)
        self.assertEqual(self.lifecycle.trace.status, "partial")
        self.assertTrue(self.lifecycle.trace.requires_effect_owner_reconciliation)
        with self.assertRaises(ActionLifecycleError):
            self.lifecycle.observe_successor(self.successor(8), logical_time=5)

        final = self.committed_receipt(after_revision=self.stamp.source_revision + 2)
        self.lifecycle.record_effect(final, logical_time=6)
        self.assertEqual(self.lifecycle.trace.status, "effect_committed")
        self.lifecycle.observe_successor(self.successor(final.after_revision), logical_time=7)
        result = self.lifecycle.commit_result(logical_time=8)
        self.assertEqual(json.loads(result)["successor_stamp"]["source_revision"], 9)
        self.assertEqual(self.lifecycle.trace.status, "result_committed")
        self.lifecycle.publish(logical_time=11)
        self.assertEqual(self.lifecycle.trace.status, "published")
        self.assertEqual(self.lifecycle.publish(logical_time=12).status, "published")

    def test_effect_receipt_cannot_regress_owner_or_source_revision(self):
        self.dispatch_accepted()
        partial = EffectReceipt.create(
            operation_id=self.lifecycle.trace.operation_id,
            owner_id="test-owner",
            source_id=self.stamp.source_id,
            ground_version=self.stamp.ground_version,
            before_revision=self.stamp.source_revision,
            after_revision=self.stamp.source_revision + 2,
            outcome="partial",
            result_digest="d" * 64,
        )
        self.lifecycle.record_effect(partial, logical_time=4)
        regressive = EffectReceipt.create(
            operation_id=self.lifecycle.trace.operation_id,
            owner_id="test-owner",
            source_id=self.stamp.source_id,
            ground_version=self.stamp.ground_version,
            before_revision=self.stamp.source_revision,
            after_revision=self.stamp.source_revision + 1,
            outcome="committed",
            result_digest="e" * 64,
        )
        with self.assertRaises(ActionLifecycleError):
            self.lifecycle.record_effect(regressive, logical_time=5)
        self.assertEqual(self.lifecycle.trace.status, "partial")

    def test_successor_must_match_exact_effect_revision_and_intention(self):
        self.dispatch_accepted()
        self.lifecycle.record_effect(self.committed_receipt(after_revision=9), logical_time=4)
        with self.assertRaises(ActionLifecycleError):
            self.lifecycle.observe_successor(self.successor(8), logical_time=5)
        wrong_intention = SnapshotStamp(
            self.stamp.source_id, self.stamp.ground_version, 9,
            self.stamp.intention_id, self.stamp.intention_revision + 1, "c" * 64,
        )
        with self.assertRaises(ActionLifecycleError):
            self.lifecycle.observe_successor(wrong_intention, logical_time=5)
        self.assertEqual(self.lifecycle.trace.status, "effect_committed")

    def test_indeterminate_dispatch_requires_owner_reconciliation_before_retry(self):
        self.lifecycle.admit(self.stamp, logical_time=1)
        self.lifecycle.request_dispatch("dispatch-1", logical_time=2)
        self.lifecycle.mark_indeterminate("dispatch-1", "connection closed before response",
                                           logical_time=3)
        self.assertEqual(self.lifecycle.trace.status, "indeterminate")
        with self.assertRaises(ActionLifecycleError):
            self.lifecycle.request_dispatch("dispatch-2", logical_time=4)

        self.lifecycle.reconcile_absent(
            "test-owner", {"operation_id": self.lifecycle.trace.operation_id,
                           "owner_query": "authoritatively-not-found"},
            logical_time=4,
        )
        self.assertEqual(self.lifecycle.trace.status, "safe_to_retry")
        with self.assertRaises(ActionLifecycleError):
            self.lifecycle.request_dispatch("dispatch-1", logical_time=5)
        self.lifecycle.request_dispatch("dispatch-2", logical_time=5)
        self.lifecycle.accept_dispatch(
            "dispatch-2", {"receiver": "test-sink", "accepted": True}, logical_time=6
        )
        self.lifecycle.record_effect(self.committed_receipt(), logical_time=7)
        self.lifecycle.observe_successor(self.successor(8), logical_time=8)
        self.assertEqual(self.lifecycle.trace.status, "successor_observed")
        self.assertEqual(self.lifecycle.trace.dispatch_count, 2)

    def test_admission_refusal_writes_no_dispatch_event(self):
        stale = SnapshotStamp(
            self.stamp.source_id, self.stamp.ground_version,
            self.stamp.source_revision + 1, self.stamp.intention_id,
            self.stamp.intention_revision, self.stamp.frame_digest,
        )
        with self.assertRaises(ActionAdmissionRefused):
            self.lifecycle.admit(stale, logical_time=1)
        self.assertEqual(self.lifecycle.trace.status, "new")

    def test_effect_refusal_cannot_produce_successor(self):
        self.dispatch_accepted()
        refused = EffectReceipt.create(
            operation_id=self.lifecycle.trace.operation_id,
            owner_id="test-owner",
            source_id=self.stamp.source_id,
            ground_version=self.stamp.ground_version,
            before_revision=self.stamp.source_revision,
            after_revision=self.stamp.source_revision,
            outcome="refused",
            result_digest="e" * 64,
        )
        self.lifecycle.record_effect(refused, logical_time=4)
        self.assertEqual(self.lifecycle.trace.status, "refused")
        with self.assertRaises(ActionLifecycleError):
            self.lifecycle.observe_successor(self.successor(self.stamp.source_revision), logical_time=5)

    def test_publication_ack_can_be_repaired_after_ledger_publish(self):
        self.dispatch_accepted()
        self.lifecycle.record_effect(self.committed_receipt(), logical_time=4)
        self.lifecycle.observe_successor(self.successor(8), logical_time=5)
        self.lifecycle.commit_result(logical_time=6)
        result_id = self.lifecycle.trace.result_operation_id
        self.ledger.publish(result_id, logical_time=9)
        checkpoint = self.writer.checkpoint()
        self.writer.close()

        resumed = JournalWriter.resume(self.data, self.index, checkpoint)
        with JournalReader(self.data, self.index) as reader:
            recovered_ledger = OperationLedger.recover(reader, resumed, self.artifacts)
            trace = replay_action_state(reader, self.candidate.candidate_id)
        repaired = ActionLifecycle(resumed, recovered_ledger, self.candidate, trace)
        repaired.publish(logical_time=10)
        self.assertEqual(repaired.trace.status, "published")
        with JournalReader(self.data, self.index) as reader:
            self.assertEqual(replay_action_state(reader, self.candidate.candidate_id).status, "published")
        resumed.close()

    def test_hard_crash_after_effect_commit_is_reconciled_without_redispatch(self):
        # This test runs an actual child process and uses the effect owner's
        # operation-ID lookup after the child dies before recording its receipt.
        with tempfile.TemporaryDirectory(prefix="pixel005-crash-") as temporary:
            root = Path(temporary)
            candidate, stamp = fixture_candidate()
            (root / "candidate.json").write_bytes(canonical_bytes(candidate.to_dict()))
            env = dict(os.environ)
            repo_root = str(Path(__file__).resolve().parents[3])
            env["PYTHONPATH"] = repo_root + os.pathsep + env.get("PYTHONPATH", "")
            child = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "--crash-before-effect-event", str(root)],
                capture_output=True, text=True, timeout=20, env=env,
            )
            self.assertEqual(child.returncode, 73, child.stderr)

            data, index = _paths(root)
            checkpoint = JournalCheckpoint.from_dict(
                json.loads((root / "checkpoint.json").read_text(encoding="utf-8"))
            )
            resumed = JournalWriter.resume(data, index, checkpoint)
            artifacts = ArtifactStore(root / "artifacts")
            owner = FixtureEffectOwner(root / "owner.json")
            try:
                with JournalReader(data, index) as reader:
                    ledger = OperationLedger.recover(reader, resumed, artifacts)
                    trace = replay_action_state(reader, candidate.candidate_id)
                self.assertEqual(trace.status, "dispatched")
                self.assertTrue(trace.requires_effect_owner_reconciliation)

                receipt = owner.lookup(trace.operation_id)
                self.assertIsNotNone(receipt)
                lifecycle = ActionLifecycle(resumed, ledger, candidate, trace)
                lifecycle.record_effect(receipt, logical_time=4, reconciled=True)
                lifecycle.observe_successor(
                    SnapshotStamp(stamp.source_id, stamp.ground_version,
                                  receipt.after_revision, stamp.intention_id,
                                  stamp.intention_revision, "f" * 64),
                    logical_time=5,
                )
                lifecycle.commit_result(logical_time=6)
                lifecycle.publish(logical_time=9)
                duplicate, newly_committed = owner.commit(candidate, trace.operation_id)
                self.assertFalse(newly_committed)
                self.assertEqual(duplicate, receipt)
                self.assertEqual(owner.count(), 1)
                self.assertEqual(lifecycle.trace.status, "published")
            finally:
                resumed.close()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--crash-before-effect-event":
        _crash_before_effect_event(Path(sys.argv[2]))
    else:
        unittest.main()
