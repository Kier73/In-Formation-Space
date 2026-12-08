"""PIX-005 append-only action lifecycle over FileVisor's existing journal/ledger."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping

from experiments.pixel_multifield.affordance_replay.contracts import ActionAdmission, ActionCandidate, SnapshotStamp, admit_action, canonical_bytes, digest

SCHEMA = "pixel.action.lifecycle.v1"
ACTION_NAMESPACE = "pixel.visual-action"
RESULT_NAMESPACE = "pixel.action.result"
EVENT_PREFIX = "pixel.action."


class ActionLifecycleError(ValueError):
    """Invalid action event, lifecycle transition, or evidence binding."""


class ActionAdmissionRefused(ActionLifecycleError):
    def __init__(self, admission: ActionAdmission):
        super().__init__(admission.reason)
        self.admission = admission


def _is_digest(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        c in "0123456789abcdef" for c in value
    )


@dataclass(frozen=True)
class EffectReceipt:
    """Owner-issued statement about one action; its digest is not authentication."""
    operation_id: str
    owner_id: str
    source_id: str
    ground_version: str
    before_revision: int
    after_revision: int
    outcome: str
    result_digest: str
    receipt_digest: str

    @staticmethod
    def _body(operation_id, owner_id, source_id, ground_version,
              before_revision, after_revision, outcome, result_digest):
        return {
            "schema": "pixel.effect-receipt.v1",
            "operation_id": operation_id, "owner_id": owner_id,
            "source_id": source_id, "ground_version": ground_version,
            "before_revision": before_revision, "after_revision": after_revision,
            "outcome": outcome, "result_digest": result_digest,
        }

    @classmethod
    def create(cls, *, operation_id, owner_id, source_id, ground_version,
               before_revision, after_revision, outcome, result_digest):
        body = cls._body(operation_id, owner_id, source_id, ground_version,
                         before_revision, after_revision, outcome, result_digest)
        fields = {k: v for k, v in body.items() if k != "schema"}
        return cls(**fields, receipt_digest=digest(body))

    def verify(self) -> bool:
        if not _is_digest(self.operation_id) or not _is_digest(self.result_digest):
            return False
        if not all(isinstance(x, str) and x for x in
                   (self.owner_id, self.source_id, self.ground_version)):
            return False
        if type(self.before_revision) is not int or self.before_revision < 0:
            return False
        if type(self.after_revision) is not int or self.after_revision < self.before_revision:
            return False
        if self.outcome not in {"partial", "committed", "refused"}:
            return False
        if self.outcome == "refused" and self.after_revision != self.before_revision:
            return False
        body = self._body(
            self.operation_id, self.owner_id, self.source_id, self.ground_version,
            self.before_revision, self.after_revision, self.outcome, self.result_digest,
        )
        return self.receipt_digest == digest(body)

    def to_dict(self):
        return {
            **self._body(
                self.operation_id, self.owner_id, self.source_id, self.ground_version,
                self.before_revision, self.after_revision, self.outcome, self.result_digest,
            ),
            "receipt_digest": self.receipt_digest,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]):
        expected = {
            "schema", "operation_id", "owner_id", "source_id", "ground_version",
            "before_revision", "after_revision", "outcome", "result_digest",
            "receipt_digest",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ActionLifecycleError("effect receipt schema mismatch")
        if value["schema"] != "pixel.effect-receipt.v1":
            raise ActionLifecycleError("unsupported effect receipt schema")
        result = cls(**{k: value[k] for k in expected if k != "schema"})
        if not result.verify():
            raise ActionLifecycleError("effect receipt failed verification")
        return result


@dataclass(frozen=True)
class ActionTrace:
    candidate_id: str
    status: str = "new"
    candidate_stamp: Mapping[str, Any] | None = None
    operation_id: str | None = None
    dispatch_count: int = 0
    dispatch_id: str | None = None
    effect_receipt: Mapping[str, Any] | None = None
    successor_stamp: Mapping[str, Any] | None = None
    result_operation_id: str | None = None
    result_digest: str | None = None

    @property
    def requires_effect_owner_reconciliation(self) -> bool:
        return self.status in {
            "dispatch_pending", "dispatched", "indeterminate", "partial"
        }


def reduce_action_event(trace: ActionTrace, event: Mapping[str, Any]) -> ActionTrace:
    """Pure, fail-closed reducer for the action lifecycle."""
    if not isinstance(event, Mapping) or event.get("schema") != SCHEMA:
        raise ActionLifecycleError("action lifecycle event schema mismatch")
    if event.get("candidate_id") != trace.candidate_id:
        raise ActionLifecycleError("event belongs to a different action candidate")
    kind = event.get("kind")

    if kind == "pixel.action.admitted":
        if trace.status != "new":
            raise ActionLifecycleError("action admission is not the first lifecycle event")
        stamp = event.get("candidate_stamp")
        operation_id = event.get("operation_id")
        if not isinstance(stamp, Mapping) or not _is_digest(operation_id):
            raise ActionLifecycleError("admission event lacks source stamp or operation identity")
        if event.get("candidate_digest") != trace.candidate_id:
            raise ActionLifecycleError("admission candidate digest mismatch")
        return replace(trace, status="admitted", candidate_stamp=dict(stamp),
                       operation_id=operation_id)

    if trace.status == "new":
        raise ActionLifecycleError("action event occurred before admission")

    if kind == "pixel.action.dispatch_requested":
        if trace.status not in {"admitted", "safe_to_retry"}:
            raise ActionLifecycleError("dispatch requires admission or proven absence")
        attempt = event.get("attempt")
        dispatch_id = event.get("dispatch_id")
        if type(attempt) is not int or attempt != trace.dispatch_count + 1:
            raise ActionLifecycleError("dispatch attempt number is not contiguous")
        if not isinstance(dispatch_id, str) or not dispatch_id:
            raise ActionLifecycleError("dispatch identity is missing")
        if dispatch_id == trace.dispatch_id:
            raise ActionLifecycleError("each dispatch attempt needs a fresh dispatch identity")
        return replace(trace, status="dispatch_pending", dispatch_count=attempt,
                       dispatch_id=dispatch_id)

    if kind in {"pixel.action.dispatch_accepted", "pixel.action.dispatch_indeterminate"}:
        if trace.status != "dispatch_pending" or event.get("dispatch_id") != trace.dispatch_id:
            raise ActionLifecycleError("dispatch result does not match pending request")
        if kind == "pixel.action.dispatch_accepted":
            if not _is_digest(event.get("receiver_receipt_digest")):
                raise ActionLifecycleError("accepted dispatch requires receiver receipt digest")
            return replace(trace, status="dispatched")
        reason = event.get("reason")
        if not isinstance(reason, str) or not reason:
            raise ActionLifecycleError("indeterminate dispatch requires a reason")
        return replace(trace, status="indeterminate")

    effect_kinds = {
        "pixel.action.effect_partial": "partial",
        "pixel.action.effect_committed": "committed",
        "pixel.action.effect_refused": "refused",
        "pixel.action.effect_reconciled": None,
    }
    if kind in effect_kinds:
        allowed = {
            "pixel.action.effect_partial": {"dispatched", "partial"},
            "pixel.action.effect_committed": {"dispatched", "partial"},
            "pixel.action.effect_refused": {"dispatched", "partial"},
            "pixel.action.effect_reconciled": {
                "dispatch_pending", "dispatched", "indeterminate", "partial"
            },
        }[kind]
        if trace.status not in allowed:
            raise ActionLifecycleError("effect receipt is not valid at this lifecycle stage")
        receipt = EffectReceipt.from_dict(event.get("effect_receipt"))
        if receipt.operation_id != trace.operation_id:
            raise ActionLifecycleError("effect receipt names a different operation")
        candidate_stamp = SnapshotStamp.from_dict(trace.candidate_stamp)
        if (
            receipt.source_id != candidate_stamp.source_id
            or receipt.ground_version != candidate_stamp.ground_version
            or receipt.before_revision != candidate_stamp.source_revision
        ):
            raise ActionLifecycleError("effect receipt does not continue admitted source pin")
        if trace.effect_receipt is not None:
            previous = EffectReceipt.from_dict(trace.effect_receipt)
            if receipt.owner_id != previous.owner_id:
                raise ActionLifecycleError("effect owner changed during one operation")
            if receipt.after_revision < previous.after_revision:
                raise ActionLifecycleError("effect receipt regressed the committed source revision")
        expected = effect_kinds[kind]
        if expected is not None and receipt.outcome != expected:
            raise ActionLifecycleError("effect event kind contradicts receipt outcome")
        next_status = {
            "partial": "partial", "committed": "effect_committed", "refused": "refused"
        }[receipt.outcome]
        return replace(trace, status=next_status, effect_receipt=receipt.to_dict())

    if kind == "pixel.action.effect_absent":
        if trace.status not in {"dispatch_pending", "dispatched", "indeterminate"}:
            raise ActionLifecycleError("absence proof is not valid at this lifecycle stage")
        if not isinstance(event.get("owner_id"), str) or not event["owner_id"]:
            raise ActionLifecycleError("absence proof must name its effect owner")
        if not _is_digest(event.get("proof_digest")):
            raise ActionLifecycleError("absence proof digest is invalid")
        return replace(trace, status="safe_to_retry")

    if kind == "pixel.action.successor_observed":
        if trace.status != "effect_committed" or trace.effect_receipt is None:
            raise ActionLifecycleError("successor observation requires committed effect")
        successor = SnapshotStamp.from_dict(event.get("successor_stamp"))
        candidate_stamp = SnapshotStamp.from_dict(trace.candidate_stamp)
        receipt = EffectReceipt.from_dict(trace.effect_receipt)
        if (
            successor.source_id != receipt.source_id
            or successor.ground_version != receipt.ground_version
            or successor.source_revision != receipt.after_revision
            or successor.intention_id != candidate_stamp.intention_id
            or successor.intention_revision != candidate_stamp.intention_revision
        ):
            raise ActionLifecycleError("successor is not pinned to committed effect")
        return replace(trace, status="successor_observed",
                       successor_stamp=successor.to_dict())

    if kind == "pixel.action.result_committed":
        if trace.status != "successor_observed":
            raise ActionLifecycleError("result commit requires successor observation")
        result_operation_id = event.get("result_operation_id")
        result_digest = event.get("result_digest")
        if not _is_digest(result_operation_id) or not _is_digest(result_digest):
            raise ActionLifecycleError("result commit requires valid operation and artifact digests")
        return replace(trace, status="result_committed",
                       result_operation_id=result_operation_id, result_digest=result_digest)

    if kind == "pixel.action.publication_acknowledged":
        if trace.status != "result_committed":
            raise ActionLifecycleError("publication acknowledgement requires committed result")
        if (
            event.get("result_operation_id") != trace.result_operation_id
            or event.get("result_digest") != trace.result_digest
        ):
            raise ActionLifecycleError("publication acknowledgement identifies another result")
        return replace(trace, status="published")

    raise ActionLifecycleError(f"unknown action lifecycle event: {kind!r}")


def replay_action_state(reader: Any, candidate_id: str) -> ActionTrace:
    """Verify and fold action events without executing their meaning."""
    if not _is_digest(candidate_id):
        raise ValueError("candidate_id must be a SHA-256 digest")
    reader.verify()
    trace = ActionTrace(candidate_id)
    for frame in reader.frames():
        payload = frame.payload
        if isinstance(payload, Mapping) and str(payload.get("kind", "")).startswith(EVENT_PREFIX):
            if payload.get("candidate_id") == candidate_id:
                trace = reduce_action_event(trace, payload)
    return trace


class ActionLifecycle:
    """Append action facts and publish only a verified successor result."""

    def __init__(self, writer: Any, operation_ledger: Any,
                 candidate: ActionCandidate, trace: ActionTrace | None = None):
        if not isinstance(candidate, ActionCandidate):
            raise TypeError("candidate must be an ActionCandidate")
        self.writer = writer
        self.operation_ledger = operation_ledger
        self.candidate = candidate
        self.trace = trace or ActionTrace(candidate.candidate_id)
        if self.trace.candidate_id != candidate.candidate_id:
            raise ActionLifecycleError("recovered trace belongs to another candidate")

    def _append(self, kind: str, payload: Mapping[str, Any], logical_time: int) -> ActionTrace:
        event = {
            "schema": SCHEMA, "kind": kind,
            "candidate_id": self.candidate.candidate_id, **dict(payload),
        }
        updated = reduce_action_event(self.trace, event)
        self.writer.append(logical_time, event)
        self.trace = updated
        return updated

    def admit(self, current: SnapshotStamp, *, logical_time: int) -> ActionTrace:
        admission = admit_action(self.candidate, current)
        if not admission.admitted:
            raise ActionAdmissionRefused(admission)
        from filevisor import operation_identity
        operation_id = operation_identity(ACTION_NAMESPACE, self.candidate.candidate_id)
        return self._append(
            "pixel.action.admitted",
            {
                "candidate_digest": self.candidate.candidate_id,
                "candidate_stamp": self.candidate.stamp.to_dict(),
                "operation_id": operation_id,
            },
            logical_time,
        )

    def request_dispatch(self, dispatch_id: str, *, logical_time: int) -> ActionTrace:
        return self._append(
            "pixel.action.dispatch_requested",
            {"attempt": self.trace.dispatch_count + 1, "dispatch_id": dispatch_id},
            logical_time,
        )

    def accept_dispatch(self, dispatch_id: str, receiver_receipt: Mapping[str, Any],
                        *, logical_time: int) -> ActionTrace:
        return self._append(
            "pixel.action.dispatch_accepted",
            {"dispatch_id": dispatch_id,
             "receiver_receipt_digest": digest(dict(receiver_receipt))},
            logical_time,
        )

    def mark_indeterminate(self, dispatch_id: str, reason: str,
                           *, logical_time: int) -> ActionTrace:
        return self._append(
            "pixel.action.dispatch_indeterminate",
            {"dispatch_id": dispatch_id, "reason": reason},
            logical_time,
        )

    def record_effect(self, receipt: EffectReceipt, *, logical_time: int,
                      reconciled: bool = False) -> ActionTrace:
        if not isinstance(receipt, EffectReceipt) or not receipt.verify():
            raise ActionLifecycleError("effect receipt is invalid")
        if type(reconciled) is not bool:
            raise TypeError("reconciled must be a boolean")
        kind = (
            "pixel.action.effect_reconciled" if reconciled else
            "pixel.action.effect_partial" if receipt.outcome == "partial" else
            "pixel.action.effect_committed" if receipt.outcome == "committed" else
            "pixel.action.effect_refused"
        )
        return self._append(kind, {"effect_receipt": receipt.to_dict()}, logical_time)

    def reconcile_absent(self, owner_id: str, proof: Mapping[str, Any],
                         *, logical_time: int) -> ActionTrace:
        if not isinstance(proof, Mapping) or not proof:
            raise ValueError("proof must be a non-empty mapping")
        return self._append(
            "pixel.action.effect_absent",
            {"owner_id": owner_id, "proof_digest": digest(dict(proof))},
            logical_time,
        )

    def observe_successor(self, successor: SnapshotStamp, *,
                          logical_time: int) -> ActionTrace:
        if not isinstance(successor, SnapshotStamp):
            raise TypeError("successor must be a SnapshotStamp")
        return self._append(
            "pixel.action.successor_observed",
            {"successor_stamp": successor.to_dict()},
            logical_time,
        )

    def commit_result(self, *, logical_time: int) -> bytes:
        """Commit result after successor evidence; safe to resume after a crash."""
        from filevisor import operation_identity
        if self.trace.status not in {"successor_observed", "result_committed"}:
            raise ActionLifecycleError("cannot commit result before successor observation")
        result_operation_id = operation_identity(RESULT_NAMESPACE, self.candidate.candidate_id)
        descriptor = {
            "schema": "pixel.action-result.v1",
            "candidate_id": self.candidate.candidate_id,
            "action_operation_id": self.trace.operation_id,
        }
        result = canonical_bytes({
            "schema": "pixel.action-result.v1",
            "candidate_id": self.candidate.candidate_id,
            "action_operation_id": self.trace.operation_id,
            "effect_receipt": self.trace.effect_receipt,
            "successor_stamp": self.trace.successor_stamp,
        })
        existing = self.operation_ledger.get_state(result_operation_id)
        if existing is None:
            self.operation_ledger.prepare(
                RESULT_NAMESPACE, self.candidate.candidate_id, descriptor,
                logical_time=logical_time,
            )
            self.operation_ledger.commit(
                result_operation_id, result, logical_time=logical_time + 1,
            )
        elif existing.status == "prepared":
            self.operation_ledger.commit(
                result_operation_id, result, logical_time=logical_time + 1,
            )
        else:
            stored = self.operation_ledger.read_committed_result(result_operation_id)
            if stored != result:
                raise ActionLifecycleError("recovered result differs from committed result")
        state = self.operation_ledger.get_state(result_operation_id)
        if self.trace.status == "successor_observed":
            self._append(
                "pixel.action.result_committed",
                {"result_operation_id": result_operation_id,
                 "result_digest": state.result.sha256},
                logical_time + 2,
            )
        return result

    def publish(self, *, logical_time: int) -> ActionTrace:
        """Publish or repair acknowledgement for an already committed result."""
        if self.trace.status == "published":
            return self.trace
        if self.trace.status != "result_committed":
            raise ActionLifecycleError("publication requires a committed action result")
        result_operation_id = self.trace.result_operation_id
        state = self.operation_ledger.get_state(result_operation_id)
        if state is None or state.status == "prepared":
            raise ActionLifecycleError("result operation is not committed")
        if state.status == "committed":
            state = self.operation_ledger.publish(result_operation_id, logical_time=logical_time)
        if state.status != "published" or state.result.sha256 != self.trace.result_digest:
            raise ActionLifecycleError("FileVisor publication does not match action result")
        return self._append(
            "pixel.action.publication_acknowledged",
            {"result_operation_id": result_operation_id,
             "result_digest": state.result.sha256},
            logical_time + 1,
        )
