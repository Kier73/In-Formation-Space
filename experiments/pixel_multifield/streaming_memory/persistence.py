"""FileVisor-backed immutable snapshots for PIX structural memory."""
from __future__ import annotations

import json
from typing import Any, Mapping

from filevisor import OperationLedger, operation_identity

from experiments.pixel_multifield.affordance_replay.contracts import canonical_bytes, digest
from active_vision import MemoryContractError, StructuralMemory

SNAPSHOT_NAMESPACE = "pixel.structural-memory.snapshot"
SNAPSHOT_SCHEMA = "pixel.structural-memory-checkpoint.v1"


class StructuralMemoryPersistenceError(ValueError):
    """Invalid or conflicting structural-memory checkpoint."""


class StructuralMemoryCheckpointStore:
    """Persist immutable structural snapshots without retaining sensory payloads.

    FileVisor stores the committed snapshot artifact and its operation receipt.
    The caller owns the verified JournalReader/recovery boundary and the
    external source replay policy for observations newer than the latest cut.
    """

    def __init__(self, operation_ledger: OperationLedger):
        if not isinstance(operation_ledger, OperationLedger):
            raise TypeError("operation_ledger must be a FileVisor OperationLedger")
        self.operation_ledger = operation_ledger

    @staticmethod
    def operation_id(memory_id: str, revision: int) -> str:
        if not isinstance(memory_id, str) or not memory_id:
            raise ValueError("memory_id must be non-empty")
        if type(revision) is not int or revision < 0:
            raise ValueError("revision must be a non-negative integer")
        return operation_identity(
            SNAPSHOT_NAMESPACE, memory_id + "/revision/" + str(revision)
        )

    def checkpoint(self, memory: StructuralMemory, *, logical_time: int) -> dict[str, Any]:
        if not isinstance(memory, StructuralMemory):
            raise TypeError("memory must be a StructuralMemory")
        if type(logical_time) is not int or logical_time < 0:
            raise ValueError("logical_time must be a non-negative integer")
        snapshot = memory.model_view()
        result_bytes = canonical_bytes(snapshot)
        operation_id = self.operation_id(memory.memory_id, memory.revision)
        descriptor = {
            "schema": SNAPSHOT_SCHEMA,
            "memory_id": memory.memory_id,
            "revision": memory.revision,
            "model_digest": snapshot["model_digest"],
            "evidence_payloads_retained": False,
        }
        state = self.operation_ledger.get_state(operation_id)
        if state is None:
            self.operation_ledger.prepare(
                SNAPSHOT_NAMESPACE,
                memory.memory_id + "/revision/" + str(memory.revision),
                descriptor,
                logical_time=logical_time,
            )
            state = self.operation_ledger.commit(
                operation_id, result_bytes, logical_time=logical_time + 1
            )
        elif state.status == "prepared":
            if dict(state.descriptor) != descriptor:
                raise StructuralMemoryPersistenceError(
                    "prepared checkpoint descriptor does not match current snapshot"
                )
            state = self.operation_ledger.commit(
                operation_id, result_bytes, logical_time=logical_time + 1
            )
        else:
            if dict(state.descriptor) != descriptor:
                raise StructuralMemoryPersistenceError(
                    "checkpoint operation identity was reused for another model state"
                )
            stored = self.operation_ledger.read_committed_result(operation_id)
            if stored != result_bytes:
                raise StructuralMemoryPersistenceError(
                    "committed structural snapshot differs from current model"
                )
        if state.status not in {"committed", "published"} or state.result is None:
            raise StructuralMemoryPersistenceError(
                "FileVisor did not commit the structural snapshot artifact"
            )
        return {
            "schema": SNAPSHOT_SCHEMA,
            "memory_id": memory.memory_id,
            "revision": memory.revision,
            "operation_id": operation_id,
            "model_digest": snapshot["model_digest"],
            "artifact_digest": state.result.sha256,
            "status": state.status,
        }

    def restore_latest(self, memory_id: str) -> tuple[StructuralMemory, dict[str, Any]]:
        """Restore the highest committed revision for one exact memory identity."""
        if not isinstance(memory_id, str) or not memory_id:
            raise ValueError("memory_id must be non-empty")
        candidates = []
        for state in self.operation_ledger.projection():
            descriptor = state.get("descriptor", {})
            if (
                isinstance(descriptor, Mapping)
                and descriptor.get("schema") == SNAPSHOT_SCHEMA
                and descriptor.get("memory_id") == memory_id
                and state.get("status") in {"committed", "published"}
            ):
                revision = descriptor.get("revision")
                if type(revision) is not int or revision < 0:
                    raise StructuralMemoryPersistenceError(
                        "committed structural checkpoint has invalid revision"
                    )
                candidates.append((revision, state))
        if not candidates:
            raise StructuralMemoryPersistenceError(
                "no committed structural checkpoint exists for " + memory_id
            )
        revision, state = max(candidates, key=lambda pair: pair[0])
        operation_id = self.operation_id(memory_id, revision)
        if state.get("operation_id") != operation_id:
            raise StructuralMemoryPersistenceError(
                "checkpoint descriptor and stable operation identity disagree"
            )
        try:
            snapshot_bytes = self.operation_ledger.read_committed_result(operation_id)
            snapshot = json.loads(snapshot_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StructuralMemoryPersistenceError(
                "committed structural snapshot is not canonical UTF-8 JSON"
            ) from exc
        try:
            memory = StructuralMemory.from_model_view(snapshot)
        except (MemoryContractError, TypeError, ValueError, KeyError) as exc:
            raise StructuralMemoryPersistenceError(
                "committed structural snapshot failed independent reconstruction"
            ) from exc
        if memory.memory_id != memory_id or memory.revision != revision:
            raise StructuralMemoryPersistenceError(
                "restored structural snapshot has the wrong identity or revision"
            )
        if state["descriptor"].get("model_digest") != snapshot["model_digest"]:
            raise StructuralMemoryPersistenceError(
                "FileVisor operation descriptor does not bind the restored model"
            )
        receipt = {
            "schema": SNAPSHOT_SCHEMA,
            "memory_id": memory_id,
            "revision": revision,
            "operation_id": operation_id,
            "model_digest": snapshot["model_digest"],
            "artifact_digest": state["result"]["sha256"],
            "status": state["status"],
        }
        return memory, receipt
