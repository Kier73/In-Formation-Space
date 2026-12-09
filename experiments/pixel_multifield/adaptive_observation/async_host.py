"""Asynchronous host-side lane lifecycle for native/CUDA observer plugins.

The host owns admission, request identity, deadlines, result validation, task
sufficiency and cancellation semantics. A runtime owns only its bounded lane
execution queue and model state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping, Protocol, Sequence, runtime_checkable

from experiments.pixel_multifield.affordance_replay.contracts import digest
from .contracts import (
    AdaptiveToken,
    IntentionSpec,
    LaneObservation,
    ScheduleDecision,
    SufficiencyReceipt,
)
from .lanes import evaluate_sufficiency


class LaneSubmitStatus(str, Enum):
    ACCEPTED = "accepted"
    QUEUE_FULL = "queue_full"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


class LaneRequestStatus(str, Enum):
    QUEUED = "queued"
    SUBMITTED = "submitted"
    PARTIAL = "partial"
    COMPLETED = "completed"
    CANCEL_REQUESTED = "cancel_requested"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    FAILED = "failed"


@dataclass(frozen=True)
class LaneBatchRequest:
    request_id: str
    plan_digest: str
    lane_id: str
    lane_contract_digest: str
    intention_id: str
    intention_revision: int
    ground_version: str
    deadline_ns: int
    tokens: tuple[AdaptiveToken, ...]
    predicates_by_token: Mapping[str, tuple[str, ...]]

    def __post_init__(self):
        if not self.request_id or not self.lane_id:
            raise ValueError("request_id and lane_id must be non-empty")
        for name in ("plan_digest", "lane_contract_digest"):
            value = getattr(self, name)
            if (
                not isinstance(value, str)
                or len(value) != 64
                or any(ch not in "0123456789abcdef" for ch in value)
            ):
                raise ValueError(name + " must be a lowercase SHA-256 digest")
        if type(self.deadline_ns) is not int or self.deadline_ns < 0:
            raise ValueError("deadline_ns must be non-negative")
        if not self.tokens:
            raise ValueError("lane batch must contain at least one token")
        token_ids = [token.token_id for token in self.tokens]
        if len(set(token_ids)) != len(token_ids):
            raise ValueError("lane batch token IDs must be unique")
        expected = set(token_ids)
        if set(self.predicates_by_token) != expected:
            raise ValueError("predicate map must cover exactly the batch token IDs")
        normalized = {}
        for token_id, predicates in self.predicates_by_token.items():
            values = tuple(sorted(set(predicates)))
            if not values or any(not isinstance(value, str) or not value for value in values):
                raise ValueError("each token must request valid predicates")
            normalized[token_id] = values
        object.__setattr__(self, "predicates_by_token", normalized)
        if any(not token.verify() for token in self.tokens):
            raise ValueError("lane batch contains an invalid adaptive token")
        for token in self.tokens:
            if (
                token.intention_id != self.intention_id
                or token.intention_revision != self.intention_revision
                or token.ground_version != self.ground_version
            ):
                raise ValueError("lane batch contains a stale Ground/Intention token")

    @property
    def body(self) -> dict:
        return {
            "schema": "pixel.async-lane-request.v1",
            "plan_digest": self.plan_digest,
            "lane_id": self.lane_id,
            "lane_contract_digest": self.lane_contract_digest,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "ground_version": self.ground_version,
            "deadline_ns": self.deadline_ns,
            "tokens": [
                {
                    "token_id": token.token_id,
                    "token_digest": token.token_digest,
                }
                for token in self.tokens
            ],
            "predicates_by_token": {
                key: list(value)
                for key, value in sorted(self.predicates_by_token.items())
            },
        }

    def verify(self) -> bool:
        return self.request_id == digest(self.body)


@dataclass(frozen=True)
class LaneCompletion:
    request_id: str
    observations: tuple[LaneObservation, ...] = ()
    complete: bool = True
    error: str | None = None
    service_ns: int = 0
    resident_bytes: int = 0

    def __post_init__(self):
        if not isinstance(self.request_id, str) or not self.request_id:
            raise ValueError("request_id must be non-empty")
        object.__setattr__(self, "observations", tuple(self.observations))
        if type(self.complete) is not bool:
            raise ValueError("complete must be a boolean")
        if self.error is not None and (not isinstance(self.error, str) or not self.error):
            raise ValueError("error must be None or non-empty")
        for name in ("service_ns", "resident_bytes"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(name + " must be non-negative")


@runtime_checkable
class AsyncLaneRuntime(Protocol):
    @property
    def lane_id(self) -> str: ...

    @property
    def contract_digest(self) -> str: ...

    @property
    def max_batch(self) -> int: ...

    def submit(self, request: LaneBatchRequest) -> LaneSubmitStatus: ...

    def poll(self, max_completions: int = 16) -> Sequence[LaneCompletion]: ...

    def cancel(self, request_id: str) -> bool: ...


@dataclass
class _RequestState:
    request: LaneBatchRequest
    status: LaneRequestStatus
    accepted: dict[tuple[str, str], LaneObservation] = field(default_factory=dict)
    rejected_results: int = 0
    last_error: str | None = None


@dataclass(frozen=True)
class AsyncPollReport:
    accepted_observations: tuple[LaneObservation, ...]
    completed_request_ids: tuple[str, ...]
    timed_out_request_ids: tuple[str, ...]
    cancelled_request_ids: tuple[str, ...]
    rejected_completions: tuple[tuple[str, str], ...]


class AsyncLaneHost:
    """Bounded submit/poll host with stale-result rejection and explicit retries."""

    STATE_VERSION = 1

    def __init__(
        self,
        runtimes: Sequence[AsyncLaneRuntime],
        *,
        max_outstanding_batches: int = 128,
    ):
        if type(max_outstanding_batches) is not int or max_outstanding_batches < 1:
            raise ValueError("max_outstanding_batches must be positive")
        runtimes = tuple(runtimes)
        self.runtimes = {runtime.lane_id: runtime for runtime in runtimes}
        if len(self.runtimes) != len(runtimes):
            raise ValueError("runtime lane IDs must be unique")
        if any(
            not isinstance(key, str) or not key
            or not isinstance(runtime.contract_digest, str)
            or len(runtime.contract_digest) != 64
            or type(runtime.max_batch) is not int
            or runtime.max_batch < 1
            or not callable(getattr(runtime, "submit", None))
            or not callable(getattr(runtime, "poll", None))
            or not callable(getattr(runtime, "cancel", None))
            for key, runtime in self.runtimes.items()
        ):
            raise TypeError("every runtime must expose identity, contract digest, submit/poll/cancel")
        self.max_outstanding_batches = max_outstanding_batches
        self._states: dict[str, _RequestState] = {}
        self._terminal: dict[str, LaneRequestStatus] = {}
        self._accepted: dict[tuple[str, str, str], LaneObservation] = {}
        self._current_intention: tuple[str, int, str] | None = None
        self._metrics = {
            "submitted": 0,
            "queue_full": 0,
            "completed": 0,
            "partial_completions": 0,
            "cancelled": 0,
            "timed_out": 0,
            "failed": 0,
            "rejected_results": 0,
            "late_completions": 0,
        }

    @property
    def pending_count(self) -> int:
        return sum(
            state.status in {
                LaneRequestStatus.QUEUED,
                LaneRequestStatus.SUBMITTED,
                LaneRequestStatus.PARTIAL,
                LaneRequestStatus.CANCEL_REQUESTED,
            }
            for state in self._states.values()
        )

    def _set_context(self, intention: IntentionSpec) -> None:
        current = (
            intention.intention_id,
            intention.revision,
            intention.ground_version,
        )
        if self._current_intention is not None and current != self._current_intention:
            self.cancel_all(reason="intention_context_changed")
        self._current_intention = current

    @staticmethod
    def _make_request(
        plan_digest: str,
        lane_id: str,
        lane_contract_digest: str,
        intention: IntentionSpec,
        deadline_ns: int,
        assignments,
        token_map,
    ) -> LaneBatchRequest:
        tokens = tuple(token_map[item.token_id] for item in assignments)
        predicates = {
            assignment.token_id: assignment.predicates
            for assignment in assignments
        }
        provisional = {
            "schema": "pixel.async-lane-request.v1",
            "plan_digest": plan_digest,
            "lane_id": lane_id,
            "lane_contract_digest": lane_contract_digest,
            "intention_id": intention.intention_id,
            "intention_revision": intention.revision,
            "ground_version": intention.ground_version,
            "deadline_ns": deadline_ns,
            "tokens": [
                {"token_id": token.token_id, "token_digest": token.token_digest}
                for token in tokens
            ],
            "predicates_by_token": {
                key: list(value) for key, value in sorted(predicates.items())
            },
        }
        return LaneBatchRequest(
            request_id=digest(provisional),
            plan_digest=plan_digest,
            lane_id=lane_id,
            lane_contract_digest=lane_contract_digest,
            intention_id=intention.intention_id,
            intention_revision=intention.revision,
            ground_version=intention.ground_version,
            deadline_ns=deadline_ns,
            tokens=tokens,
            predicates_by_token=predicates,
        )

    def dispatch(
        self,
        decision: ScheduleDecision,
        tokens: Sequence[AdaptiveToken],
        intention: IntentionSpec,
        *,
        now_ns: int,
    ) -> tuple[str, ...]:
        if type(now_ns) is not int or now_ns < 0:
            raise ValueError("now_ns must be non-negative")
        if not decision.verify():
            raise ValueError("schedule decision digest is invalid")
        if (
            decision.intention_id != intention.intention_id
            or decision.intention_revision != intention.revision
            or decision.ground_version != intention.ground_version
        ):
            raise ValueError("schedule belongs to a different Ground or Intention")
        self._set_context(intention)
        token_map = {token.token_id: token for token in tokens}
        if len(token_map) != len(tuple(tokens)):
            raise ValueError("token IDs must be unique")
        grouped: dict[str, list] = {}
        for assignment in decision.assignments:
            token = token_map.get(assignment.token_id)
            if token is None or not token.verify() or token.token_digest != assignment.token_digest:
                raise ValueError("assignment refers to missing or changed token")
            grouped.setdefault(assignment.lane_id, []).append(assignment)

        created = []
        for lane_id in sorted(grouped):
            runtime = self.runtimes.get(lane_id)
            if runtime is None:
                raise ValueError("schedule refers to an unregistered async lane")
            if runtime.contract_digest == "" or not runtime.contract_digest:
                raise ValueError("runtime lane contract digest is empty")
            if len(runtime.contract_digest) != 64:
                raise ValueError("runtime lane contract digest is invalid")
            if any(
                assignment.lane_contract_digest != runtime.contract_digest
                for assignment in grouped[lane_id]
            ):
                raise ValueError("scheduled lane implementation changed before async dispatch")
            assignments = sorted(grouped[lane_id], key=lambda item: (
                token_map[item.token_id].first_sequence, item.token_id
            ))
            for start in range(0, len(assignments), runtime.max_batch):
                group = assignments[start:start + runtime.max_batch]
                if self.pending_count >= self.max_outstanding_batches:
                    raise RuntimeError("async host outstanding-batch budget exceeded")
                request = self._make_request(
                    decision.plan_digest,
                    lane_id,
                    runtime.contract_digest,
                    intention,
                    now_ns + intention.max_latency_ns,
                    group,
                    token_map,
                )
                if request.request_id in self._states or request.request_id in self._terminal:
                    raise ValueError("duplicate async request identity")
                state = _RequestState(request, LaneRequestStatus.QUEUED)
                self._states[request.request_id] = state
                created.append(request.request_id)
                self._try_submit(runtime, state)
        return tuple(created)

    def _try_submit(self, runtime: AsyncLaneRuntime, state: _RequestState) -> None:
        status = runtime.submit(state.request)
        if status == LaneSubmitStatus.ACCEPTED:
            state.status = LaneRequestStatus.SUBMITTED
            self._metrics["submitted"] += 1
        elif status == LaneSubmitStatus.QUEUE_FULL:
            state.status = LaneRequestStatus.QUEUED
            self._metrics["queue_full"] += 1
        elif status == LaneSubmitStatus.UNSUPPORTED:
            state.status = LaneRequestStatus.FAILED
            state.last_error = "lane_unsupported"
            self._terminal[state.request.request_id] = state.status
            self._metrics["failed"] += 1
        else:
            state.status = LaneRequestStatus.FAILED
            state.last_error = "lane_submit_failed"
            self._terminal[state.request.request_id] = state.status
            self._metrics["failed"] += 1

    def retry_queued(self, *, now_ns: int) -> tuple[str, ...]:
        if type(now_ns) is not int or now_ns < 0:
            raise ValueError("now_ns must be non-negative")
        retried = []
        for request_id, state in sorted(self._states.items()):
            if state.status != LaneRequestStatus.QUEUED:
                continue
            if now_ns >= state.request.deadline_ns:
                state.status = LaneRequestStatus.TIMED_OUT
                state.last_error = "deadline_before_submit"
                self._terminal[request_id] = state.status
                self._metrics["timed_out"] += 1
                continue
            runtime = self.runtimes[state.request.lane_id]
            self._try_submit(runtime, state)
            retried.append(request_id)
        return tuple(retried)

    def _validate_observation(
        self,
        state: _RequestState,
        observation: LaneObservation,
    ) -> str | None:
        request = state.request
        token_map = {token.token_id: token for token in request.tokens}
        token = token_map.get(observation.token_id)
        if token is None:
            return "unrequested_token"
        if observation.predicate not in request.predicates_by_token[token.token_id]:
            return "unrequested_predicate"
        if (
            observation.lane_id != request.lane_id
            or observation.lane_contract_digest != request.lane_contract_digest
        ):
            return "lane_contract_mismatch"
        if (
            observation.token_digest != token.token_digest
            or observation.source_id != token.source_id
            or observation.source_revision != token.source_revision
            or observation.source_revision_id != token.source_revision_id
            or observation.ground_version != token.ground_version
            or observation.intention_id != request.intention_id
            or observation.intention_revision != request.intention_revision
            or observation.evidence_refs != token.evidence_refs
        ):
            return "stale_source_or_intention"
        return None

    def poll(self, *, now_ns: int, max_completions_per_lane: int = 16) -> AsyncPollReport:
        if type(now_ns) is not int or now_ns < 0:
            raise ValueError("now_ns must be non-negative")
        if type(max_completions_per_lane) is not int or max_completions_per_lane < 1:
            raise ValueError("max_completions_per_lane must be positive")
        accepted_now: list[LaneObservation] = []
        completed_now = []
        timed_out_now = []
        cancelled_now = []
        rejected = []

        # Deadline handling precedes polling: results completed after the
        # deadline never retroactively become admissible.
        for request_id, state in list(self._states.items()):
            if state.status in {
                LaneRequestStatus.QUEUED,
                LaneRequestStatus.SUBMITTED,
                LaneRequestStatus.PARTIAL,
            } and now_ns >= state.request.deadline_ns:
                runtime = self.runtimes[state.request.lane_id]
                runtime.cancel(request_id)
                state.status = LaneRequestStatus.TIMED_OUT
                state.last_error = "deadline_exceeded"
                self._terminal[request_id] = state.status
                self._metrics["timed_out"] += 1
                timed_out_now.append(request_id)

        for lane_id, runtime in sorted(self.runtimes.items()):
            for completion in runtime.poll(max_completions_per_lane):
                state = self._states.get(completion.request_id)
                if state is None:
                    self._metrics["late_completions"] += 1
                    rejected.append((completion.request_id, "unknown_request"))
                    continue
                if state.request.lane_id != lane_id:
                    rejected.append((completion.request_id, "wrong_runtime_lane"))
                    self._metrics["rejected_results"] += len(completion.observations) or 1
                    continue
                if state.status in {
                    LaneRequestStatus.CANCELLED,
                    LaneRequestStatus.TIMED_OUT,
                    LaneRequestStatus.FAILED,
                    LaneRequestStatus.COMPLETED,
                }:
                    self._metrics["late_completions"] += 1
                    rejected.append((completion.request_id, "terminal_request"))
                    continue
                if state.status == LaneRequestStatus.CANCEL_REQUESTED:
                    state.status = LaneRequestStatus.CANCELLED
                    self._terminal[completion.request_id] = state.status
                    self._metrics["cancelled"] += 1
                    cancelled_now.append(completion.request_id)
                    rejected.append((completion.request_id, "cancelled_request"))
                    continue
                if completion.error is not None:
                    state.status = LaneRequestStatus.FAILED
                    state.last_error = completion.error
                    self._terminal[completion.request_id] = state.status
                    self._metrics["failed"] += 1
                    rejected.append((completion.request_id, "lane_error"))
                    continue

                for observation in completion.observations:
                    reason = self._validate_observation(state, observation)
                    key = (observation.token_id, observation.predicate)
                    if reason is not None:
                        state.rejected_results += 1
                        self._metrics["rejected_results"] += 1
                        rejected.append((completion.request_id, reason))
                        continue
                    previous = state.accepted.get(key)
                    if previous is not None:
                        if previous.observation_digest != observation.observation_digest:
                            state.rejected_results += 1
                            self._metrics["rejected_results"] += 1
                            rejected.append((completion.request_id, "contradictory_duplicate_result"))
                        # Byte-identical duplicates are idempotent replay.
                        continue
                    state.accepted[key] = observation
                    accepted_now.append(observation)
                    self._accepted[(
                        observation.token_id,
                        observation.predicate,
                        observation.lane_id,
                    )] = observation

                if completion.complete:
                    state.status = LaneRequestStatus.COMPLETED
                    self._terminal[completion.request_id] = state.status
                    self._metrics["completed"] += 1
                    completed_now.append(completion.request_id)
                else:
                    state.status = LaneRequestStatus.PARTIAL
                    self._metrics["partial_completions"] += 1

        return AsyncPollReport(
            accepted_observations=tuple(accepted_now),
            completed_request_ids=tuple(completed_now),
            timed_out_request_ids=tuple(timed_out_now),
            cancelled_request_ids=tuple(cancelled_now),
            rejected_completions=tuple(rejected),
        )

    def cancel_all(self, *, reason: str = "cancelled") -> tuple[str, ...]:
        cancelled = []
        for request_id, state in self._states.items():
            if state.status in {
                LaneRequestStatus.QUEUED,
                LaneRequestStatus.SUBMITTED,
                LaneRequestStatus.PARTIAL,
            }:
                runtime = self.runtimes[state.request.lane_id]
                runtime.cancel(request_id)
                state.status = LaneRequestStatus.CANCEL_REQUESTED
                state.last_error = reason
                cancelled.append(request_id)
        return tuple(cancelled)

    def sufficiency(
        self,
        tokens: Sequence[AdaptiveToken],
        intention: IntentionSpec,
    ) -> Mapping[str, SufficiencyReceipt]:
        by_token: dict[str, list[LaneObservation]] = {
            token.token_id: [] for token in tokens
        }
        for observation in self._accepted.values():
            if observation.token_id in by_token:
                by_token[observation.token_id].append(observation)
        return {
            token.token_id: evaluate_sufficiency(
                token, intention, by_token[token.token_id]
            )
            for token in tokens
        }

    def state_manifest(self) -> dict:
        """Return a digest-bound host checkpoint manifest.

        Plugin-private model/queue state is exported separately by the runtime
        ABI. This manifest binds the host's pending requests and admitted
        observer-result digests to their lane contracts and Intention context.
        """
        body = {
            "schema": "pixel.async-lane-host-state.v1",
            "version": self.STATE_VERSION,
            "current_intention": (
                None if self._current_intention is None
                else {
                    "intention_id": self._current_intention[0],
                    "intention_revision": self._current_intention[1],
                    "ground_version": self._current_intention[2],
                }
            ),
            "runtime_contracts": {
                lane_id: runtime.contract_digest
                for lane_id, runtime in sorted(self.runtimes.items())
            },
            "requests": [
                {
                    "request_id": request_id,
                    "request_body": state.request.body,
                    "status": state.status.value,
                    "accepted_observations": [
                        {
                            "token_id": observation.token_id,
                            "predicate": observation.predicate,
                            "lane_id": observation.lane_id,
                            "observation_digest": observation.observation_digest,
                        }
                        for _key, observation in sorted(state.accepted.items())
                    ],
                    "rejected_results": state.rejected_results,
                    "last_error": state.last_error,
                }
                for request_id, state in sorted(self._states.items())
            ],
            "terminal": {
                key: value.value for key, value in sorted(self._terminal.items())
            },
            "accepted_results": [
                {
                    "token_id": observation.token_id,
                    "predicate": observation.predicate,
                    "lane_id": observation.lane_id,
                    "observation_digest": observation.observation_digest,
                }
                for _key, observation in sorted(self._accepted.items())
            ],
            "metrics": dict(self._metrics),
        }
        return {
            **body,
            "state_digest": digest(body),
        }

    def metrics(self) -> dict:
        return {
            **self._metrics,
            "pending": self.pending_count,
            "terminal_requests": len(self._terminal),
            "accepted_results": len(self._accepted),
            "request_states": {
                key: state.status.value
                for key, state in sorted(self._states.items())
            },
        }


__all__ = [
    "LaneSubmitStatus", "LaneRequestStatus", "LaneBatchRequest",
    "LaneCompletion", "AsyncLaneRuntime", "AsyncPollReport", "AsyncLaneHost",
]
