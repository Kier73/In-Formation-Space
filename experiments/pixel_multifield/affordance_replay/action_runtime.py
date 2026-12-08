"""FileVisor-backed pure-action commit/replay adapter for PIX-004."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
from contracts import ActionAdmission, ActionCandidate, SnapshotStamp, admit_action


class ActionRefused(ValueError):
    def __init__(self, admission: ActionAdmission):
        super().__init__(admission.reason)
        self.admission = admission


@dataclass(frozen=True)
class ActionExecution:
    operation_id: str
    result: bytes
    replayed: bool
    status: str


def operation_descriptor(candidate: ActionCandidate) -> dict:
    return {
        "schema": "pixel.affordance-operation.v1",
        "candidate_id": candidate.candidate_id,
        "candidate": candidate.to_dict(),
        "effect_boundary": "deterministic-finite-model-transition",
    }


def execute_or_recover(ledger, candidate: ActionCandidate, current: SnapshotStamp,
                       transition: Callable[[ActionCandidate], bytes],
                       *, logical_time: int) -> ActionExecution:
    """Commit a finite model result once; replay committed bytes without re-entry.

    Committed records are resolved before checking live freshness. After a crash,
    the source may already have advanced. Recovery republishes that old result;
    it does not authorize a second dispatch from the stale candidate.
    """
    from filevisor import operation_identity
    descriptor = operation_descriptor(candidate)
    operation_id = operation_identity("pixel.visual-action", candidate.candidate_id)
    state = ledger.prepare("pixel.visual-action", candidate.candidate_id,
                           descriptor, logical_time=logical_time)
    if state.status in ("committed", "published"):
        return ActionExecution(operation_id, ledger.read_committed_result(operation_id),
                               True, state.status)
    admission = admit_action(candidate, current)
    if not admission.admitted:
        raise ActionRefused(admission)
    if not callable(transition):
        raise TypeError("transition must be callable")
    result = transition(candidate)
    if not isinstance(result, bytes):
        raise TypeError("transition must return committed result bytes")
    state = ledger.commit(operation_id, result, logical_time=logical_time + 1)
    return ActionExecution(operation_id, ledger.read_committed_result(operation_id),
                           False, state.status)
