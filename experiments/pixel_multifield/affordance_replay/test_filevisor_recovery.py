"""Hard-crash recovery test using the pinned FileVisor OperationLedger."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from filevisor import ArtifactStore, JournalCheckpoint, JournalReader, JournalWriter, OperationLedger, operation_identity
except ImportError:
    ArtifactStore=JournalCheckpoint=JournalReader=JournalWriter=None
    OperationLedger=operation_identity=None

from action_runtime import execute_or_recover
from contracts import ActionCandidate, SnapshotStamp, canonical_bytes


def atomic_json(path: Path, value):
    temporary=path.with_suffix(path.suffix+".tmp")
    with temporary.open("wb") as stream:
        stream.write(canonical_bytes(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary,path)


def crash_worker(root: Path):
    candidate=ActionCandidate.from_dict(json.loads((root/"candidate.json").read_text()))
    current=SnapshotStamp.from_dict(json.loads((root/"current.json").read_text()))
    data,index=root/"actions.fvjr",root/"actions.fvji"
    writer=JournalWriter(data,index,stride=1)
    artifacts=ArtifactStore(root/"artifacts")
    ledger=OperationLedger(writer,artifacts)

    def finite_transition(observed):
        # A deterministic finite-model result, not a remote click or external side effect.
        return canonical_bytes({
            "kind":"pixel.workspace-transition",
            "action":observed.operation,
            "candidate_id":observed.candidate_id,
            "source_revision_before":observed.stamp.source_revision,
            "source_revision_after":observed.stamp.source_revision+1,
            "rendered_view":"workspace-ready",
        })

    execution=execute_or_recover(ledger,candidate,current,finite_transition,logical_time=1)
    if execution.replayed or execution.status!="committed":
        raise AssertionError("fresh candidate did not produce one committed operation")
    atomic_json(root/"checkpoint.json",writer.checkpoint().to_dict())
    # The uncommitted tail proves that resume truncates beyond the selected durable cut.
    writer.append(99,{"kind":"uncommitted.publication-tail"})
    os._exit(73)


class FileVisorActionRecoveryTests(unittest.TestCase):
    @unittest.skipIf(OperationLedger is None,"FileVisor is installed by the cross-repository CI workflow")
    def test_commit_before_publication_survives_hard_process_death(self):
        with tempfile.TemporaryDirectory(prefix="pixel-004-") as temporary:
            root=Path(temporary)
            stamp=SnapshotStamp("pixel-offline-browser-fixture","pixel-affordance-ground-v1",
                                0,"navigate-visible-workspace",1,"c"*64)
            candidate=ActionCandidate(stamp,"advance","advance","button","Advance workspace",True)
            atomic_json(root/"candidate.json",candidate.to_dict())
            atomic_json(root/"current.json",stamp.to_dict())

            child=subprocess.run(
                [sys.executable,str(Path(__file__).resolve()),"--crash-worker",str(root)],
                capture_output=True,text=True,timeout=20)
            self.assertEqual(child.returncode,73,child.stderr)

            checkpoint=JournalCheckpoint.from_dict(json.loads((root/"checkpoint.json").read_text()))
            data,index=root/"actions.fvjr",root/"actions.fvji"
            resumed=JournalWriter.resume(data,index,checkpoint)
            artifacts=ArtifactStore(root/"artifacts")
            try:
                with JournalReader(data,index) as reader:
                    ledger=OperationLedger.recover(reader,resumed,artifacts)

                operation_id=operation_identity("pixel.visual-action",candidate.candidate_id)
                state=ledger.get_state(operation_id)
                self.assertIsNotNone(state)
                self.assertEqual(state.status,"committed")
                result=json.loads(ledger.read_committed_result(operation_id))
                self.assertEqual(result["source_revision_after"],1)
                self.assertEqual(result["rendered_view"],"workspace-ready")
                self.assertEqual(len(ledger.pending_publications()),1)

                # The effect has committed, so the original candidate is now stale.
                # Recovery is publication of its stored result, not a new dispatch.
                after=SnapshotStamp(stamp.source_id,stamp.ground_version,1,
                                    stamp.intention_id,stamp.intention_revision,"d"*64)
                def forbidden_reentry(_candidate):
                    raise AssertionError("committed transition was invoked again")
                replay=execute_or_recover(ledger,candidate,after,forbidden_reentry,logical_time=3)
                self.assertTrue(replay.replayed)
                self.assertEqual(replay.result,canonical_bytes(result))
                self.assertEqual(ledger.publish(operation_id,logical_time=4).status,"published")

                with JournalReader(data,index) as reader:
                    final=OperationLedger.recover(reader,resumed,artifacts)
                    self.assertEqual(reader.verify(),3)
                self.assertEqual(final.get_state(operation_id).status,"published")
            finally:
                resumed.close()


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--crash-worker":
        crash_worker(Path(sys.argv[2]))
    else:
        unittest.main()
