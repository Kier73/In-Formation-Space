"""PIX-006 compatibility, disagreement, snapshot and recovery tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes, digest
from filevisor import ArtifactStore, JournalCheckpoint, JournalReader, JournalWriter, OperationLedger, operation_identity

from join_contract import (
    GroundMorphism,
    JoinIntention,
    ObserverReturn,
    SourcePin,
    join_observations,
)
from join_session import JoinSession


def pin(revision=5, *, state="a"):
    return SourcePin(
        source_id="pixel-source-A",
        revision=revision,
        state_digest=digest({"source": "pixel-source-A", "revision": revision, "state": state}),
    )


def intention(*, freshness="current", revision=2, snapshot_pin=None):
    return JoinIntention(
        intention_id="render-and-structure",
        revision=revision,
        source_id="pixel-source-A",
        target_ground="pixel-joint-ground-v1",
        freshness=freshness,
        snapshot_pin=snapshot_pin,
    )


def visual_return(source_pin=None, *, intention_revision=2, frame="frame:abc"):
    return ObserverReturn.create(
        observer_id="visual",
        modality="rgba",
        observer_contract_digest=digest("pixel-visual-observer-v1"),
        source_pin=source_pin or pin(),
        observation_ground="pixel-joint-ground-v1",
        intention_id="render-and-structure",
        intention_revision=intention_revision,
        observer_epoch="visual-stream-epoch-7",
        sequence=10,
        fields={"anchor.frame": frame, "visual.mean_luma": 0.42},
    )


def structural_return(
    source_pin=None,
    *,
    intention_revision=2,
    frame="frame:abc",
    observation_ground="structure-ground-v1",
    button_count=2,
):
    fields = {"anchor.frame": frame, "dom.button_count": button_count}
    return ObserverReturn.create(
        observer_id="structure",
        modality="dom-accessibility",
        observer_contract_digest=digest("pixel-structure-observer-v1"),
        source_pin=source_pin or pin(),
        observation_ground=observation_ground,
        intention_id="render-and-structure",
        intention_revision=intention_revision,
        observer_epoch="dom-stream-epoch-3",
        sequence=6,
        fields=fields,
    )


def structure_morphism(button_counts=(2,)):
    return GroundMorphism.create(
        morphism_id="dom-controls-to-pixel-structure-v1",
        source_ground="structure-ground-v1",
        target_ground="pixel-joint-ground-v1",
        field_map={
            "anchor.frame": "anchor.frame",
            "dom.button_count": "structure.button_count",
        },
        witnessed_values={
            "anchor.frame": ["frame:abc"],
            "dom.button_count": list(button_counts),
        },
    )


def write_atomic(path: Path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(canonical_bytes(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def paths(root: Path):
    return root / "join.fvjr", root / "join.fvji"


def crash_worker(root: Path):
    candidate_pin = pin()
    join_intention = intention()
    data_path, index_path = paths(root)
    writer = JournalWriter(data_path, index_path, stride=1)
    artifacts = ArtifactStore(root / "objects")
    ledger = OperationLedger(writer, artifacts)
    session = JoinSession.begin(
        writer, artifacts, ledger,
        join_id="pixel-006-crash-cut",
        intention=join_intention,
        required_observers=("visual", "structure"),
        logical_time=1,
    )
    session.record_return(visual_return(candidate_pin), logical_time=2)
    # A durable receipt exists for visual before the process dies. The provider
    # invocation counter is deliberately stored outside the action/join journal.
    (root / "visual-provider-calls").write_text("1", encoding="utf-8")
    checkpoint = writer.checkpoint()
    write_atomic(root / "checkpoint.json", checkpoint.to_dict())
    writer.append(99, {"kind": "uncommitted.pixel006.tail"})
    os._exit(73)


class ObserverJoinContractTests(unittest.TestCase):
    def setUp(self):
        self.pin = pin()
        self.current = self.pin
        self.intention = intention()
        self.morphism = structure_morphism()

    def test_compatible_visual_and_structural_returns_join(self):
        result = join_observations(
            self.intention,
            (visual_return(self.pin), structural_return(self.pin)),
            required_observers=("visual", "structure"),
            current_pin=self.current,
            morphisms=(self.morphism,),
        )
        self.assertEqual(result.status, "joined")
        self.assertEqual(
            result.fields,
            {
                "anchor.frame": "frame:abc",
                "visual.mean_luma": 0.42,
                "structure.button_count": 2,
            },
        )
        self.assertEqual(result.contributors, ("structure", "visual"))
        self.assertEqual(result.morphism_digests, (self.morphism.morphism_digest,))

    def test_snapshot_join_remains_valid_after_source_advances(self):
        snapshot_pin = pin(5)
        snapshot_intention = intention(freshness="snapshot", snapshot_pin=snapshot_pin)
        current_pin = pin(6, state="advanced")
        result = join_observations(
            snapshot_intention,
            (visual_return(snapshot_pin), structural_return(snapshot_pin)),
            required_observers=("visual", "structure"),
            current_pin=current_pin,
            morphisms=(self.morphism,),
        )
        self.assertEqual(result.status, "joined")
        self.assertEqual(result.source_pin["revision"], 5)

    def test_current_join_refuses_historical_returns(self):
        old = pin(5)
        current = pin(6, state="advanced")
        result = join_observations(
            intention(), (visual_return(old), structural_return(old)),
            required_observers=("visual", "structure"),
            current_pin=current, morphisms=(self.morphism,),
        )
        self.assertEqual(result.status, "refused")
        self.assertIn("stale for current Intention", result.reason)

    def test_mixed_source_revisions_are_not_joined(self):
        result = join_observations(
            self.intention,
            (visual_return(pin(5)), structural_return(pin(4, state="prior"))),
            required_observers=("visual", "structure"),
            current_pin=self.current, morphisms=(self.morphism,),
        )
        self.assertEqual(result.status, "refused")
        self.assertIn("mixed source revisions", result.reason)

    def test_changed_intention_revision_is_refused(self):
        result = join_observations(
            self.intention,
            (visual_return(self.pin), structural_return(self.pin, intention_revision=3)),
            required_observers=("visual", "structure"),
            current_pin=self.current, morphisms=(self.morphism,),
        )
        self.assertEqual(result.status, "refused")
        self.assertIn("Intention identity or revision mismatch", result.reason)

    def test_conflicting_overlap_refuses_without_selecting_a_winner(self):
        result = join_observations(
            self.intention,
            (visual_return(self.pin, frame="frame:left"),
             structural_return(
                 self.pin, frame="frame:right",
                 observation_ground="pixel-joint-ground-v1",
             )),
            required_observers=("visual", "structure"),
            current_pin=self.current,
        )
        self.assertEqual(result.status, "refused")
        self.assertEqual(result.reason, "conflicting overlapping observer measurements")
        self.assertEqual(result.fields, {})
        self.assertEqual(result.conflicts[0]["field"], "anchor.frame")

    def test_partial_join_preserves_missing_observer(self):
        result = join_observations(
            self.intention, (visual_return(self.pin),),
            required_observers=("visual", "structure"),
            current_pin=self.current,
        )
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.missing_observers, ("structure",))

    def test_cross_ground_translation_requires_a_value_witness(self):
        wrong_witness = structure_morphism(button_counts=(3,))
        result = join_observations(
            self.intention,
            (visual_return(self.pin), structural_return(self.pin)),
            required_observers=("visual", "structure"),
            current_pin=self.current,
            morphisms=(wrong_witness,),
        )
        self.assertEqual(result.status, "refused")
        self.assertIn("finite preservation witness", result.reason)

    def test_missing_cross_ground_morphism_is_refused(self):
        result = join_observations(
            self.intention,
            (visual_return(self.pin), structural_return(self.pin)),
            required_observers=("visual", "structure"),
            current_pin=self.current,
        )
        self.assertEqual(result.status, "refused")
        self.assertEqual(result.reason, "missing or ambiguous Ground morphism")

    def test_duplicate_observer_identity_is_refused(self):
        result = join_observations(
            self.intention,
            (visual_return(self.pin), visual_return(self.pin)),
            required_observers=("visual", "structure"),
            current_pin=self.current,
        )
        self.assertEqual(result.status, "refused")
        self.assertEqual(result.reason, "duplicate observer identity")


class FileVisorJoinSessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pixel006-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data_path, self.index_path = paths(self.root)
        self.writer = JournalWriter(self.data_path, self.index_path, stride=1)
        self.addCleanup(self.writer.close)
        self.artifacts = ArtifactStore(self.root / "objects")
        self.ledger = OperationLedger(self.writer, self.artifacts)
        self.pin = pin()
        self.intent = intention()
        self.morphism = structure_morphism()
        self.session = JoinSession.begin(
            self.writer, self.artifacts, self.ledger,
            join_id="pixel-006-complete",
            intention=self.intent,
            required_observers=("visual", "structure"),
            logical_time=1,
        )

    def test_filevisor_retains_join_and_publication_is_idempotent(self):
        self.session.record_return(visual_return(self.pin), logical_time=2)
        self.session.record_return(structural_return(self.pin), logical_time=3)
        result = self.session.compose(
            current_pin=self.pin, morphisms=(self.morphism,), logical_time=4
        )
        self.assertTrue(result.joined)
        self.assertEqual(self.session.status, "result_committed")
        self.session.publish(logical_time=7)
        self.assertEqual(self.session.status, "published")
        self.session.publish(logical_time=9)
        self.assertEqual(self.session.status, "published")

    def test_hard_crash_after_first_return_resumes_without_reacquiring_it(self):
        with tempfile.TemporaryDirectory(prefix="pixel006-crash-") as temporary:
            root = Path(temporary)
            env = dict(os.environ)
            repo_root = str(Path(__file__).resolve().parents[3])
            env["PYTHONPATH"] = repo_root + os.pathsep + env.get("PYTHONPATH", "")
            child = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "--crash-after-first-return", str(root)],
                capture_output=True, text=True, timeout=20, env=env,
            )
            self.assertEqual(child.returncode, 73, child.stderr)
            self.assertEqual((root / "visual-provider-calls").read_text(), "1")

            data_path, index_path = paths(root)
            checkpoint = JournalCheckpoint.from_dict(
                json.loads((root / "checkpoint.json").read_text(encoding="utf-8"))
            )
            resumed = JournalWriter.resume(data_path, index_path, checkpoint)
            artifacts = ArtifactStore(root / "objects")
            try:
                with JournalReader(data_path, index_path) as reader:
                    ledger = OperationLedger.recover(reader, resumed, artifacts)
                    session = JoinSession.restore(
                        reader, resumed, artifacts, ledger,
                        join_id="pixel-006-crash-cut",
                    )
                    self.assertEqual(reader.verify(), 2)

                self.assertEqual(session.status, "partial")
                self.assertEqual(session.missing_observers, ("structure",))
                self.assertEqual(set(session.returns), {"visual"})

                # Reuse the retained visual artifact. Only the missing provider
                # is invoked after the source pin is revalidated.
                calls = {"visual": 1, "structure": 0}
                def obtain_structure(current_pin):
                    self.assertEqual(current_pin, self.pin)
                    calls["structure"] += 1
                    return structural_return(current_pin)

                structure = obtain_structure(self.pin)
                session.record_return(structure, logical_time=3)
                result = session.compose(
                    current_pin=self.pin, morphisms=(self.morphism,), logical_time=4
                )
                self.assertTrue(result.joined)
                session.publish(logical_time=7)
                self.assertEqual(session.status, "published")
                self.assertEqual(calls, {"visual": 1, "structure": 1})

                with JournalReader(data_path, index_path) as reader:
                    recovered_ledger = OperationLedger.recover(reader, resumed, artifacts)
                    restored = JoinSession.restore(
                        reader, resumed, artifacts, recovered_ledger,
                        join_id="pixel-006-crash-cut",
                    )
                    self.assertEqual(reader.verify(), 8)
                self.assertEqual(restored.status, "published")
                op_id = operation_identity("pixel.observer.join", "pixel-006-crash-cut")
                self.assertEqual(recovered_ledger.get_state(op_id).status, "published")
            finally:
                resumed.close()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--crash-after-first-return":
        crash_root = Path(sys.argv[2])
        crash_root.mkdir(parents=True, exist_ok=True)
        worker_pin = pin()
        writer = JournalWriter(*paths(crash_root), stride=1)
        artifact_store = ArtifactStore(crash_root / "objects")
        operation_ledger = OperationLedger(writer, artifact_store)
        join = JoinSession.begin(
            writer, artifact_store, operation_ledger,
            join_id="pixel-006-crash-cut",
            intention=intention(),
            required_observers=("visual", "structure"),
            logical_time=1,
        )
        join.record_return(visual_return(worker_pin), logical_time=2)
        (crash_root / "visual-provider-calls").write_text("1", encoding="utf-8")
        checkpoint = writer.checkpoint()
        write_atomic(crash_root / "checkpoint.json", checkpoint.to_dict())
        writer.append(99, {"kind": "uncommitted.pixel006.tail"})
        os._exit(73)
    else:
        unittest.main()
