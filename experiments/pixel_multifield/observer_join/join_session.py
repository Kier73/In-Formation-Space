"""FileVisor-backed partial-join persistence and replay for PIX-006."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any, Mapping, Sequence

from filevisor import ArtifactRef, ArtifactStore, OperationLedger, operation_identity
from filevisor.journal import JournalReader, JournalWriter

from experiments.pixel_multifield.affordance_replay.contracts import digest

from join_contract import (
    JoinIntention,
    JoinResult,
    ObserverJoinError,
    ObserverReturn,
    SourcePin,
    GroundMorphism,
    join_observations,
)

EVENT_SCHEMA = "pixel.observer.join-event.v1"
JOIN_NAMESPACE = "pixel.observer.join"


class JoinJournalError(ValueError):
    """Invalid join journal, artifact reference, or result transition."""


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


@dataclass
class JoinSession:
    writer: JournalWriter
    artifacts: ArtifactStore
    operation_ledger: OperationLedger
    join_id: str
    intention: JoinIntention
    required_observers: tuple[str, ...]
    returns: dict[str, ObserverReturn] = field(default_factory=dict)
    result_operation_id: str | None = None
    result_digest: str | None = None
    published: bool = False

    @property
    def missing_observers(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.required_observers) - set(self.returns)))

    @property
    def status(self) -> str:
        if self.published:
            return "published"
        if self.result_operation_id is not None:
            return "result_committed"
        return "partial" if self.missing_observers else "ready_to_join"

    @classmethod
    def begin(
        cls,
        writer: JournalWriter,
        artifacts: ArtifactStore,
        operation_ledger: OperationLedger,
        *,
        join_id: str,
        intention: JoinIntention,
        required_observers: Sequence[str],
        logical_time: int,
    ) -> "JoinSession":
        if not isinstance(writer, JournalWriter):
            raise TypeError("writer must be a FileVisor JournalWriter")
        if not isinstance(artifacts, ArtifactStore):
            raise TypeError("artifacts must be a FileVisor ArtifactStore")
        if not isinstance(operation_ledger, OperationLedger):
            raise TypeError("operation_ledger must be a FileVisor OperationLedger")
        if not isinstance(join_id, str) or not join_id:
            raise ValueError("join_id must be non-empty")
        if not isinstance(intention, JoinIntention):
            raise TypeError("intention must be a JoinIntention")
        required = tuple(sorted(set(required_observers)))
        if not required or any(not isinstance(x, str) or not x for x in required):
            raise ValueError("required_observers must be unique non-empty names")
        session = cls(
            writer, artifacts, operation_ledger, join_id, intention, required
        )
        session._append(
            "pixel.observer.join.started",
            {
                "intention": intention.to_dict(),
                "required_observers": list(required),
            },
            logical_time,
        )
        return session

    @classmethod
    def restore(
        cls,
        reader: JournalReader,
        writer: JournalWriter,
        artifacts: ArtifactStore,
        operation_ledger: OperationLedger,
        *,
        join_id: str,
    ) -> "JoinSession":
        """Restore retained returns and publication state without querying providers."""
        if not isinstance(reader, JournalReader):
            raise TypeError("reader must be a FileVisor JournalReader")
        reader.verify()
        start = None
        returns: dict[str, ObserverReturn] = {}
        result_operation_id = None
        result_digest = None
        published = False

        for frame in reader.frames():
            event = frame.payload
            if not isinstance(event, Mapping) or event.get("schema") != EVENT_SCHEMA:
                continue
            if event.get("join_id") != join_id:
                continue
            kind = event.get("kind")
            if kind == "pixel.observer.join.started":
                if start is not None:
                    raise JoinJournalError("duplicate join start event")
                start = event
                continue
            if start is None:
                raise JoinJournalError("join event occurred before start")
            if kind == "pixel.observer.join.observer_returned":
                observer_id = event.get("observer_id")
                if not isinstance(observer_id, str) or not observer_id:
                    raise JoinJournalError("observer return event lacks identity")
                ref = ArtifactRef.from_dict(event.get("artifact_ref"))
                raw = artifacts.get(ref)
                try:
                    record = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise JoinJournalError("retained observer artifact is invalid JSON") from exc
                returned = ObserverReturn.from_dict(record)
                if returned.observer_id != observer_id:
                    raise JoinJournalError("artifact observer does not match journal event")
                if returned.payload_digest != event.get("payload_digest"):
                    raise JoinJournalError("artifact digest does not match journal receipt")
                previous = returns.get(observer_id)
                if previous is not None and previous.payload_digest != returned.payload_digest:
                    raise JoinJournalError("conflicting returns for one observer identity")
                returns[observer_id] = returned
            elif kind == "pixel.observer.join.result_committed":
                if result_operation_id is not None:
                    if (
                        result_operation_id != event.get("operation_id")
                        or result_digest != event.get("result_digest")
                    ):
                        raise JoinJournalError("conflicting join result commit events")
                result_operation_id = event.get("operation_id")
                result_digest = event.get("result_digest")
            elif kind == "pixel.observer.join.published":
                if result_operation_id is None:
                    raise JoinJournalError("join publication occurred before result commit")
                if (
                    event.get("operation_id") != result_operation_id
                    or event.get("result_digest") != result_digest
                ):
                    raise JoinJournalError("publication event identifies a different join result")
                published = True
            else:
                raise JoinJournalError("unknown observer join event: " + str(kind))

        if start is None:
            raise JoinJournalError("join start event not found")
        intention = JoinIntention.from_dict(start.get("intention"))
        required = start.get("required_observers")
        if (
            not isinstance(required, list)
            or not required
            or any(not isinstance(x, str) or not x for x in required)
            or required != sorted(set(required))
        ):
            raise JoinJournalError("join required-observer set is invalid")
        if set(returns) - set(required):
            raise JoinJournalError("journal contains an unrequested observer return")

        restored = cls(
            writer, artifacts, operation_ledger, join_id, intention,
            tuple(required), returns, result_operation_id, result_digest, published,
        )
        if result_operation_id is not None:
            state = operation_ledger.get_state(result_operation_id)
            if state is None or state.status not in {"committed", "published"}:
                raise JoinJournalError("join result journal event has no committed FileVisor result")
            if state.result.sha256 != result_digest:
                raise JoinJournalError("join result artifact digest mismatch")
        return restored

    def _append(self, kind: str, payload: Mapping[str, Any], logical_time: int):
        event = {
            "schema": EVENT_SCHEMA,
            "kind": kind,
            "join_id": self.join_id,
            **dict(payload),
        }
        self.writer.append(logical_time, event)

    def record_return(self, returned: ObserverReturn, *, logical_time: int) -> None:
        if not isinstance(returned, ObserverReturn) or not returned.verify():
            raise JoinJournalError("observer return failed verification")
        if returned.observer_id not in self.required_observers:
            raise JoinJournalError("observer is not required by this join")
        if (
            returned.intention_id != self.intention.intention_id
            or returned.intention_revision != self.intention.revision
        ):
            raise JoinJournalError("observer return belongs to a different Intention revision")
        previous = self.returns.get(returned.observer_id)
        if previous is not None:
            if previous.payload_digest == returned.payload_digest:
                return
            raise JoinJournalError("observer identity already supplied a different return")
        if self.result_operation_id is not None:
            raise JoinJournalError("cannot add observations after join result commit")
        artifact = self.artifacts.put(_canonical(returned.to_dict()))
        self._append(
            "pixel.observer.join.observer_returned",
            {
                "observer_id": returned.observer_id,
                "payload_digest": returned.payload_digest,
                "artifact_ref": artifact.to_dict(),
            },
            logical_time,
        )
        self.returns[returned.observer_id] = returned

    def compose(
        self,
        *,
        current_pin: SourcePin | None,
        morphisms: Sequence[GroundMorphism] = (),
        logical_time: int,
    ) -> JoinResult:
        result = join_observations(
            self.intention,
            tuple(self.returns.values()),
            required_observers=self.required_observers,
            current_pin=current_pin,
            morphisms=morphisms,
        )
        if not result.joined:
            return result

        result_bytes = _canonical(result.to_dict())
        operation_id = operation_identity(JOIN_NAMESPACE, self.join_id)
        descriptor = {
            "schema": "pixel.observer-join-operation.v1",
            "join_id": self.join_id,
            "intention_digest": self.intention_digest,
            "observer_return_digests": {
                observer: returned.payload_digest
                for observer, returned in sorted(self.returns.items())
            },
            "morphism_digests": list(result.morphism_digests),
        }
        state = self.operation_ledger.get_state(operation_id)
        if state is None:
            self.operation_ledger.prepare(
                JOIN_NAMESPACE, self.join_id, descriptor,
                logical_time=logical_time,
            )
            state = self.operation_ledger.commit(
                operation_id, result_bytes, logical_time=logical_time + 1,
            )
        elif state.status == "prepared":
            state = self.operation_ledger.commit(
                operation_id, result_bytes, logical_time=logical_time + 1,
            )
        else:
            stored = self.operation_ledger.read_committed_result(operation_id)
            if stored != result_bytes:
                raise JoinJournalError("recomposed join differs from committed result")
        if self.result_operation_id is None:
            self._append(
                "pixel.observer.join.result_committed",
                {
                    "operation_id": operation_id,
                    "result_digest": state.result.sha256,
                    "intention_digest": self.intention_digest,
                },
                logical_time + 2,
            )
            self.result_operation_id = operation_id
            self.result_digest = state.result.sha256
        return result

    @property
    def intention_digest(self) -> str:
        return digest(self.intention.to_dict())

    def publish(self, *, logical_time: int) -> None:
        if self.published:
            return
        if self.result_operation_id is None or self.result_digest is None:
            raise JoinJournalError("cannot publish before a joined result is committed")
        state = self.operation_ledger.get_state(self.result_operation_id)
        if state is None or state.status == "prepared":
            raise JoinJournalError("FileVisor join result is not committed")
        if state.status == "committed":
            state = self.operation_ledger.publish(
                self.result_operation_id, logical_time=logical_time
            )
        if state.status != "published" or state.result.sha256 != self.result_digest:
            raise JoinJournalError("FileVisor publication does not match join result")
        self._append(
            "pixel.observer.join.published",
            {
                "operation_id": self.result_operation_id,
                "result_digest": self.result_digest,
            },
            logical_time + 1,
        )
        self.published = True
