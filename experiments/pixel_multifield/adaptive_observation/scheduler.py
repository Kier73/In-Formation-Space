"""Adaptive, budgeted dispatch across interchangeable observer lanes."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import digest
from .contracts import (
    AdaptiveToken,
    DeferredMeasurement,
    IntentionSpec,
    LaneObservation,
    LaneSpec,
    NoveltyReceipt,
    ScheduleAssignment,
    ScheduleDecision,
    SchedulerBudget,
    SufficiencyReceipt,
)
from .lanes import ObservationLane, evaluate_sufficiency


@dataclass(frozen=True)
class SchedulerExecution:
    plan_digest: str
    observations: tuple[LaneObservation, ...]
    sufficiency: Mapping[str, SufficiencyReceipt]
    executed_batches: int
    executed_lanes: tuple[str, ...]


class AdaptiveObservationScheduler:
    """Plans task-relative measurements subject to service and memory budgets.

    The reference scheduler is deterministic. It chooses the lowest estimated
    service-cost lane for each required predicate, adds independent witnesses
    for critical or high-surprise tokens, and explicitly defers work when queue,
    service, or memory limits are reached. It never silently discards a token.
    """

    def __init__(
        self,
        *,
        detail_witness_threshold: int = 2,
        novelty_witness_ppm: int = 500_000,
    ):
        if type(detail_witness_threshold) is not int or detail_witness_threshold < 1:
            raise ValueError("detail_witness_threshold must be positive")
        if type(novelty_witness_ppm) is not int or not 0 <= novelty_witness_ppm <= 1_000_000:
            raise ValueError("novelty_witness_ppm must be in [0, 1,000,000]")
        self.detail_witness_threshold = detail_witness_threshold
        self.novelty_witness_ppm = novelty_witness_ppm

    @staticmethod
    def _token_context(token: AdaptiveToken, intention: IntentionSpec) -> bool:
        return (
            token.ground_version == intention.ground_version
            and token.intention_id == intention.intention_id
            and token.intention_revision == intention.revision
        )

    @staticmethod
    def _priority_ppm(
        token: AdaptiveToken,
        predicate: str,
        intention: IntentionSpec,
        novelty: NoveltyReceipt | None,
        associative_priority_ppm: int = 0,
    ) -> int:
        task_relevance = min(
            1.0,
            max(
                0.0,
                float(token.features.get("task_relevance", 0.0)),
            ),
        )
        novelty_score = token.novelty
        if novelty is not None:
            novelty_score = max(novelty_score, novelty.novelty_ppm / 1_000_000.0)
        # Keep the three sources separate in the token. This score is a
        # scheduling priority, not a calibrated probability of correctness.
        if type(associative_priority_ppm) is not int or not 0 <= associative_priority_ppm <= 1_000_000:
            raise ValueError("associative_priority_ppm must be in [0, 1,000,000]")
        base = (
            0.30 * token.complexity
            + 0.35 * novelty_score
            + 0.20 * task_relevance
            + 0.15 * (associative_priority_ppm / 1_000_000.0)
        )
        weight = float(intention.predicate_weights.get(predicate, 1.0))
        return max(0, min(1_000_000, int(round(base * weight * 1_000_000))))

    @staticmethod
    def _validate_novelty(
        token: AdaptiveToken,
        intention: IntentionSpec,
        receipt: NoveltyReceipt | None,
    ) -> None:
        if receipt is None:
            return
        if (
            receipt.token_id != token.token_id
            or receipt.source_revision_id != token.source_revision_id
            or receipt.ground_version != token.ground_version
            or receipt.intention_id != intention.intention_id
            or receipt.intention_revision != intention.revision
        ):
            raise ValueError("novelty receipt is stale or bound to another token context")

    @staticmethod
    def _lane_candidates(
        token: AdaptiveToken,
        predicate: str,
        lanes: Sequence[ObservationLane],
    ) -> tuple[ObservationLane, ...]:
        candidates = [
            lane for lane in lanes
            if predicate in lane.spec.predicates
            and ("*" in lane.spec.modalities or "any" in lane.spec.modalities
                 or token.modality in lane.spec.modalities)
            and lane.spec.confidence_hint_ppm > 0
        ]
        return tuple(sorted(
            candidates,
            key=lambda lane: (
                lane.spec.service_ns_per_unit / lane.spec.worker_count
                * 1_000_000 / lane.spec.confidence_hint_ppm,
                -lane.spec.priority,
                lane.spec.lane_id,
            ),
        ))

    def plan(
        self,
        tokens: Sequence[AdaptiveToken],
        intention: IntentionSpec,
        lanes: Sequence[ObservationLane],
        *,
        novelty_receipts: Mapping[str, NoveltyReceipt] | None = None,
        budget: SchedulerBudget | None = None,
        associative_priority_ppm: Mapping[str, int] | None = None,
    ) -> ScheduleDecision:
        tokens = tuple(tokens)
        lanes = tuple(lanes)
        budget = budget or SchedulerBudget()
        novelty_receipts = dict(novelty_receipts or {})
        associative_priority_ppm = dict(associative_priority_ppm or {})
        if len({lane.spec.lane_id for lane in lanes}) != len(lanes):
            raise ValueError("observer lane IDs must be unique")
        if any(not isinstance(lane, ObservationLane) for lane in lanes):
            raise TypeError("lanes must implement the ObservationLane protocol")
        if len({token.token_id for token in tokens}) != len(tokens):
            raise ValueError("token IDs must be unique within a scheduling batch")

        # Draft work is grouped by (lane, token), so one lane invocation can
        # emit several predicates from the same token without rereading it.
        drafts: dict[tuple[str, str], dict[str, object]] = {}
        deferred: list[DeferredMeasurement] = []

        for token in tokens:
            if not isinstance(token, AdaptiveToken) or not token.verify():
                raise ValueError("scheduler received an invalid adaptive token")
            if not self._token_context(token, intention):
                raise ValueError("scheduler cannot dispatch a stale Ground or Intention token")
            novelty = novelty_receipts.get(token.token_id)
            self._validate_novelty(token, intention, novelty)
            detail_requested = (
                token.complexity >= intention.detail_threshold
                or bool(token.event_flags)
                or (
                    novelty is not None
                    and (
                        novelty.route in {"INSPECT", "NOVEL"}
                        or novelty.novelty_ppm >= self.novelty_witness_ppm
                    )
                )
            )

            for predicate in intention.required_predicates:
                needed = intention.witnesses_for(predicate)
                if detail_requested:
                    needed = max(needed, self.detail_witness_threshold)
                associative_priority = associative_priority_ppm.get(token.token_id, 0)
                priority = self._priority_ppm(
                    token, predicate, intention, novelty, associative_priority
                )
                candidates = self._lane_candidates(token, predicate, lanes)
                deadline_candidates = tuple(
                    lane for lane in candidates
                    if math.ceil(
                        lane.spec.service_ns_per_unit * token.resolution_units
                    ) <= intention.max_latency_ns
                )
                selected = deadline_candidates[:needed]
                if not selected:
                    deferred.append(DeferredMeasurement(
                        token_id=token.token_id,
                        token_digest=token.token_digest,
                        predicate=predicate,
                        reason="latency_budget" if candidates else "no_capable_lane",
                        priority_ppm=priority,
                    ))
                    continue
                if len(selected) < needed:
                    deferred.append(DeferredMeasurement(
                        token_id=token.token_id,
                        token_digest=token.token_digest,
                        predicate=predicate,
                        reason="insufficient_independent_lanes",
                        priority_ppm=priority,
                    ))
                for lane in selected:
                    key = (lane.spec.lane_id, token.token_id)
                    if key not in drafts:
                        units = token.resolution_units
                        # Per-task latency is independent of worker count;
                        # worker count changes throughput, not one token's
                        # individual service duration.
                        service_ns = max(
                            1,
                            math.ceil(lane.spec.service_ns_per_unit * units),
                        )
                        memory_bytes = max(
                            1,
                            lane.spec.memory_bytes_per_unit * units + token.estimated_bytes,
                        )
                        drafts[key] = {
                            "lane": lane,
                            "token": token,
                            "predicates": set(),
                            "priority": 0,
                            "service_ns": service_ns,
                            "memory_bytes": memory_bytes,
                        }
                    draft = drafts[key]
                    draft["predicates"].add(predicate)
                    draft["priority"] = max(
                        int(draft["priority"]),
                        priority,
                    )

        ordered = sorted(
            drafts.values(),
            key=lambda item: (
                -int(item["priority"]),
                int(item["service_ns"]),
                item["lane"].spec.lane_id,
                item["token"].first_sequence,
                item["token"].token_id,
            ),
        )
        assignments: list[ScheduleAssignment] = []
        used_per_lane: dict[str, int] = {}
        total_service = 0
        total_memory = 0

        for draft in ordered:
            lane = draft["lane"]
            lane_id = lane.spec.lane_id
            service_ns = int(draft["service_ns"])
            memory_bytes = int(draft["memory_bytes"])
            lane_limit = min(lane.spec.queue_capacity, budget.max_queue_tokens_per_lane)
            if used_per_lane.get(lane_id, 0) >= lane_limit:
                reason = "lane_queue_full"
            elif len(assignments) >= budget.max_assignments:
                reason = "scheduler_assignment_budget"
            elif total_service + service_ns > budget.max_service_ns:
                reason = "scheduler_service_budget"
            elif total_memory + memory_bytes > budget.max_memory_bytes:
                reason = "scheduler_memory_budget"
            else:
                token = draft["token"]
                assignments.append(ScheduleAssignment(
                    lane_id=lane_id,
                    token_id=token.token_id,
                    token_digest=token.token_digest,
                    lane_contract_digest=lane.contract_digest,
                    predicates=tuple(sorted(draft["predicates"])),
                    priority_ppm=int(draft["priority"]),
                    estimated_service_ns=service_ns,
                    estimated_memory_bytes=memory_bytes,
                ))
                used_per_lane[lane_id] = used_per_lane.get(lane_id, 0) + 1
                total_service += service_ns
                total_memory += memory_bytes
                continue

            for predicate in sorted(draft["predicates"]):
                deferred.append(DeferredMeasurement(
                    token_id=draft["token"].token_id,
                    token_digest=draft["token"].token_digest,
                    predicate=predicate,
                    reason=reason,
                    priority_ppm=int(draft["priority"]),
                ))

        # A plan is independently reproducible from its assignments and
        # deferrals; no current worker state is mutated by planning.
        assignments_tuple = tuple(assignments)
        deferred_tuple = tuple(sorted(
            deferred,
            key=lambda item: (-item.priority_ppm, item.token_id, item.predicate, item.reason),
        ))
        plan_body = {
            "schema": "pixel.adaptive-schedule.v1",
            "intention_id": intention.intention_id,
            "intention_revision": intention.revision,
            "ground_version": intention.ground_version,
            "assignments": [item.to_dict() for item in assignments_tuple],
            "deferred": [item.to_dict() for item in deferred_tuple],
            "estimated_service_ns": total_service,
            "estimated_memory_bytes": total_memory,
        }
        return ScheduleDecision(
            intention_id=intention.intention_id,
            intention_revision=intention.revision,
            ground_version=intention.ground_version,
            assignments=assignments_tuple,
            deferred=deferred_tuple,
            estimated_service_ns=total_service,
            estimated_memory_bytes=total_memory,
            plan_digest=digest(plan_body),
        )

    def execute(
        self,
        decision: ScheduleDecision,
        tokens: Sequence[AdaptiveToken],
        intention: IntentionSpec,
        lanes: Sequence[ObservationLane],
    ) -> SchedulerExecution:
        """Run the deterministic reference path through the declared lane API.

        Production native/CUDA executors can consume the same assignments
        asynchronously; this method intentionally executes synchronously so
        virtual experiments remain reproducible and easy to audit.
        """
        if not decision.verify():
            raise ValueError("schedule decision digest verification failed")
        if (
            decision.intention_id != intention.intention_id
            or decision.intention_revision != intention.revision
            or decision.ground_version != intention.ground_version
        ):
            raise ValueError("schedule decision belongs to another Ground or Intention")
        token_map = {token.token_id: token for token in tokens}
        lane_map = {lane.spec.lane_id: lane for lane in lanes}
        by_lane: dict[str, list[ScheduleAssignment]] = {}
        seen_assignments = set()
        for assignment in decision.assignments:
            if assignment.token_id not in token_map or assignment.lane_id not in lane_map:
                raise ValueError("schedule refers to an unregistered token or lane")
            if lane_map[assignment.lane_id].contract_digest != assignment.lane_contract_digest:
                raise ValueError("schedule lane implementation digest mismatch")
            token = token_map[assignment.token_id]
            if not token.verify() or token.token_digest != assignment.token_digest:
                raise ValueError("schedule assignment token digest mismatch")
            key = (assignment.lane_id, assignment.token_id)
            if key in seen_assignments:
                raise ValueError("schedule contains a duplicate lane/token assignment")
            seen_assignments.add(key)
            by_lane.setdefault(assignment.lane_id, []).append(assignment)

        observations: list[LaneObservation] = []
        executed_batches = 0
        for lane_id in sorted(by_lane):
            lane = lane_map[lane_id]
            assignments = sorted(
                by_lane[lane_id],
                key=lambda item: (token_map[item.token_id].first_sequence, item.token_id),
            )
            for start in range(0, len(assignments), lane.spec.max_batch):
                group = assignments[start:start + lane.spec.max_batch]
                group_tokens = [token_map[item.token_id] for item in group]
                predicates = {
                    item.token_id: item.predicates for item in group
                }
                returned = tuple(lane.observe_batch(group_tokens, predicates, intention))
                executed_batches += 1
                allowed = {
                    (item.token_id, predicate)
                    for item in group
                    for predicate in item.predicates
                }
                seen = set()
                for result in returned:
                    key = (result.token_id, result.predicate)
                    if key not in allowed:
                        raise ValueError("observer lane returned an unrequested token predicate")
                    if result.lane_id != lane_id or result.lane_contract_digest != lane.contract_digest:
                        raise ValueError("observer lane result contract identity mismatch")
                    if key in seen:
                        raise ValueError("observer lane returned a duplicate token predicate")
                    seen.add(key)
                    observations.append(result)

        by_token: dict[str, list[LaneObservation]] = {token.token_id: [] for token in tokens}
        for result in observations:
            by_token[result.token_id].append(result)
        sufficiency = {
            token.token_id: evaluate_sufficiency(
                token, intention, by_token[token.token_id]
            )
            for token in tokens
        }
        return SchedulerExecution(
            plan_digest=decision.plan_digest,
            observations=tuple(observations),
            sufficiency=sufficiency,
            executed_batches=executed_batches,
            executed_lanes=tuple(sorted(by_lane)),
        )


__all__ = ["AdaptiveObservationScheduler", "SchedulerExecution"]
