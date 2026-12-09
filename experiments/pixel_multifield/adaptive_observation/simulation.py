"""Deterministic virtual workloads for the PIX-009 adaptive-observation architecture."""
from __future__ import annotations

import heapq
import math
import statistics
from typing import Any, Mapping, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import digest
from .contracts import (
    IntentionSpec,
    LaneSpec,
    NoveltyReceipt,
    SchedulerBudget,
    SufficiencyStatus,
)
from .lanes import (
    FeatureRuleLane,
    ModelHypothesisLane,
    StructuralVisionNoveltyAdapter,
    SummerDeltaHintAdapter,
)
from .scheduler import AdaptiveObservationScheduler
from .tokenizer import AdaptiveTokenizer, TokenizerConfig
from .contracts import ObservationUnit


PREDICATES = (
    "appearance.energy",
    "edge.structure",
    "motion.event",
    "occlusion.state",
)


def make_intention(*, revision: int = 1, max_latency_ns: int = 2_000_000) -> IntentionSpec:
    return IntentionSpec(
        intention_id="inspect-visual-scene",
        revision=revision,
        ground_version="virtual-image-ground-v1",
        required_predicates=PREDICATES,
        critical_predicates=("motion.event", "occlusion.state"),
        predicate_weights={
            "appearance.energy": 0.8,
            "edge.structure": 1.0,
            "motion.event": 1.5,
            "occlusion.state": 1.5,
        },
        min_independent_witnesses=1,
        min_confidence_ppm=700_000,
        detail_threshold=0.62,
        max_latency_ns=max_latency_ns,
    )


def make_virtual_units(
    scenario: str,
    *,
    frame_count: int | None = None,
    patches_per_frame: int = 64,
) -> tuple[ObservationUnit, ...]:
    """Generate deterministic, source-linked patches for one virtual source."""
    if scenario not in {"quiet", "sparse_motion", "occlusion", "disagreement", "burst"}:
        raise ValueError("unknown virtual scenario")
    if patches_per_frame != 64:
        raise ValueError("the reference fixture currently uses an 8x8 patch grid")
    if frame_count is None:
        frame_count = 8 if scenario == "burst" else 3
    if type(frame_count) is not int or frame_count < 1:
        raise ValueError("frame_count must be positive")

    source_id = "virtual-source-" + scenario
    source_revision = 0
    source_revision_id = digest({
        "schema": "pixel.virtual-source-revision.v1",
        "source_id": source_id,
        "revision": source_revision,
        "scenario": scenario,
    })
    units: list[ObservationUnit] = []
    sequence = 0

    for frame_index in range(frame_count):
        for local_index in range(patches_per_frame):
            grid_y, grid_x = divmod(local_index, 8)
            luma = 0.28 + ((grid_x * 3 + grid_y * 5 + frame_index) % 13) / 100.0
            edge_energy = 0.12 + ((grid_x + 2 * grid_y) % 5) / 100.0
            motion_energy = 0.025
            occlusion_entropy = 0.12 + (grid_y % 3) / 100.0
            task_relevance = 0.18
            semantic_salience = 0.22
            texture_entropy = 0.30 + (grid_x % 4) / 100.0
            novelty = 0.04
            event_flags: tuple[str, ...] = ()

            if scenario in {"sparse_motion", "disagreement"}:
                if frame_index in {1, 2} and local_index in {18, 19, 26, 27}:
                    motion_energy = 0.94 if frame_index == 1 else 0.72
                    novelty = 0.91 if frame_index == 1 else 0.63
                    task_relevance = 0.95
                    semantic_salience = 0.88
                    event_flags = ("motion_onset",) if local_index == 18 else ()
            elif scenario == "burst":
                # A high-rate source with sparse urgent events embedded in a
                # large quiet field. The scheduler must protect these tokens
                # even while its lane budgets are saturated.
                if frame_index in {2, 5} and local_index in {18, 19, 26, 27}:
                    motion_energy = 0.99
                    novelty = 0.99
                    task_relevance = 1.0
                    semantic_salience = 0.99
                    edge_energy = 0.91
                    occlusion_entropy = 0.84
                    event_flags = (
                        ("critical_motion_onset",)
                        if local_index == 18
                        else ()
                    )
            elif scenario == "occlusion":
                if frame_index == 1 and 24 <= local_index <= 31:
                    occlusion_entropy = 0.96
                    edge_energy = 0.82
                    novelty = 0.89
                    task_relevance = 0.97
                    semantic_salience = 0.92
                    event_flags = ("occlusion_transition",) if local_index == 24 else ()
                elif frame_index == 2 and 24 <= local_index <= 31:
                    occlusion_entropy = 0.73
                    edge_energy = 0.62
                    novelty = 0.51
                    task_relevance = 0.88

            features = {
                "luma_mean": luma,
                "edge_energy": edge_energy,
                "motion_energy": motion_energy,
                "occlusion_entropy": occlusion_entropy,
                "texture_entropy": texture_entropy,
                "semantic_salience": semantic_salience,
                "task_relevance": task_relevance,
                "novelty": novelty,
            }
            frame_digest = digest({
                "schema": "pixel.virtual-frame-patch.v1",
                "source_revision_id": source_revision_id,
                "frame_index": frame_index,
                "local_index": local_index,
                "features": features,
                "grid_x": grid_x,
                "grid_y": grid_y,
            })
            units.append(ObservationUnit(
                unit_id=f"{scenario}:unit:{sequence:06d}",
                source_id=source_id,
                source_revision=source_revision,
                source_revision_id=source_revision_id,
                ground_version="virtual-image-ground-v1",
                intention_id="inspect-visual-scene",
                intention_revision=1,
                sequence=sequence,
                frame_index=frame_index,
                modality="image",
                kind="patch",
                evidence_ref=(
                    f"radiance://{source_id}/revision/{source_revision_id}"
                    f"/frame/{frame_index}/patch/{local_index}"
                ),
                frame_digest=frame_digest,
                features=features,
                position={
                    "grid_x": float(grid_x),
                    "grid_y": float(grid_y),
                    "x_norm": grid_x / 7.0,
                    "y_norm": grid_y / 7.0,
                },
                event_flags=event_flags,
                estimated_payload_bytes=32,
            ))
            sequence += 1
    return tuple(units)


def tokenize_scenario(
    scenario: str,
    *,
    frame_count: int | None = None,
    config: TokenizerConfig | None = None,
):
    units = make_virtual_units(scenario, frame_count=frame_count)
    tokenizer = AdaptiveTokenizer(config or TokenizerConfig(
        max_units_per_token=8,
        split_complexity_threshold=0.62,
        feature_change_threshold=0.42,
        event_singletons=True,
    ))
    tokens = list(tokenizer.push_many(units))
    tokens.extend(tokenizer.flush())
    return units, tuple(tokens), tokenizer.metrics()


def make_lanes(*, scenario: str = "quiet", burst: bool = False) -> tuple[FeatureRuleLane, ...]:
    """Two independent lanes per task predicate; disagreement is injectable."""
    specs = (
        ("colour.fast", "appearance.energy", 18_000, 2, 930_000),
        ("colour.reference", "appearance.energy", 35_000, 1, 900_000),
        ("edge.fast", "edge.structure", 20_000, 2, 920_000),
        ("edge.geometry", "edge.structure", 42_000, 1, 910_000),
        ("motion.fast", "motion.event", 13_000, 2, 940_000),
        ("motion.phase", "motion.event", 31_000, 2, 910_000),
        ("occlusion.fast", "occlusion.state", 22_000, 2, 920_000),
        ("occlusion.topology", "occlusion.state", 55_000, 1, 900_000),
    )
    lanes = []
    for lane_id, predicate, service_ns, workers, confidence in specs:
        if scenario == "burst" and burst:
            workers = 1
            queue_capacity = 2
        else:
            queue_capacity = 128
        feature = {
            "appearance.energy": "luma_mean",
            "edge.structure": "edge_energy",
            "motion.event": "motion_energy",
            "occlusion.state": "occlusion_entropy",
        }[predicate]
        thresholds = {
            "edge.structure": 0.42,
            "motion.event": 0.50,
            "occlusion.state": 0.55,
        }
        # The disagreement fixture differs only on event-bearing patches:
        # one motion lane detects above 0.50, the second above 0.99. Quiet
        # regions should agree; motion/decay regions remain unresolved.
        if scenario == "disagreement" and lane_id == "motion.phase":
            thresholds["motion.event"] = 0.99
        invert = ()
        spec = LaneSpec(
            lane_id=lane_id,
            backend="python",
            modalities=("image",),
            predicates=(predicate,),
            worker_count=workers,
            max_batch=32,
            queue_capacity=queue_capacity,
            service_ns_per_unit=service_ns,
            memory_bytes_per_unit=512,
            confidence_hint_ppm=confidence,
            priority=0,
            deterministic=True,
        )
        lanes.append(FeatureRuleLane(
            spec,
            {predicate: feature},
            boolean_thresholds={key: value for key, value in thresholds.items() if key == predicate},
            invert_boolean=invert,
        ))
    return tuple(lanes)


def _novelty_receipts(tokens, scenario: str) -> dict[str, NoveltyReceipt]:
    receipts = {}
    for token in tokens:
        score = int(round(token.novelty * 1_000_000))
        if score < 250_000 and not token.event_flags:
            continue
        route = "NOVEL" if score >= 750_000 else "INSPECT"
        receipts[token.token_id] = NoveltyReceipt(
            token_id=token.token_id,
            stream_id="virtual-" + scenario,
            sequence=token.last_sequence,
            route=route,
            residual=float(token.novelty),
            surprise_ratio=1.0 + 4.0 * token.novelty,
            novelty_ppm=score,
            settled=False,
            source_revision_id=token.source_revision_id,
            ground_version=token.ground_version,
            intention_id=token.intention_id,
            intention_revision=token.intention_revision,
        )
    return receipts


def simulate_lane_service(
    decision,
    tokens,
    lanes,
    *,
    unit_arrival_interval_ns: int = 5_000,
) -> dict[str, Any]:
    """Discrete-event, deterministic service model; not a hardware measurement."""
    if type(unit_arrival_interval_ns) is not int or unit_arrival_interval_ns < 1:
        raise ValueError("unit_arrival_interval_ns must be a positive integer")
    token_map = {token.token_id: token for token in tokens}
    lane_map = {lane.spec.lane_id: lane for lane in lanes}
    assignments = sorted(
        decision.assignments,
        key=lambda item: (
            token_map[item.token_id].last_sequence,
            item.lane_id,
            item.token_id,
        ),
    )
    workers: dict[str, list[int]] = {
        lane_id: [0] * lane.spec.worker_count
        for lane_id, lane in lane_map.items()
    }
    per_lane_service: dict[str, int] = {lane_id: 0 for lane_id in lane_map}
    completions = []
    total_service = 0
    for assignment in assignments:
        lane = lane_map[assignment.lane_id]
        token = token_map[assignment.token_id]
        available_heap = [(when, index) for index, when in enumerate(workers[lane.spec.lane_id])]
        heapq.heapify(available_heap)
        available_at, worker_index = heapq.heappop(available_heap)
        # A coalesced token is available only when its final member unit has
        # arrived; using first_sequence would understate queueing latency.
        arrival = token.last_sequence * unit_arrival_interval_ns
        started = max(arrival, available_at)
        service = lane.spec.service_ns_per_unit * token.resolution_units
        completed = started + service
        workers[lane.spec.lane_id][worker_index] = completed
        per_lane_service[lane.spec.lane_id] += service
        total_service += service
        completions.append({
            "lane_id": lane.spec.lane_id,
            "token_id": token.token_id,
            "first_sequence": token.first_sequence,
            "arrival_ns": arrival,
            "start_ns": started,
            "finish_ns": completed,
            "queue_delay_ns": started - arrival,
            "response_latency_ns": completed - arrival,
            "service_ns": service,
            "worker_index": worker_index,
        })

    finish_horizon = max((item["finish_ns"] for item in completions), default=0)
    latencies = [item["response_latency_ns"] for item in completions]
    queue_delays = [item["queue_delay_ns"] for item in completions]
    latencies_sorted = sorted(latencies)
    p95_latency = (
        latencies_sorted[max(0, math.ceil(0.95 * len(latencies_sorted)) - 1)]
        if latencies_sorted else 0
    )
    per_lane = {}
    for lane_id, total in per_lane_service.items():
        lane = lane_map[lane_id]
        per_lane[lane_id] = {
            "scheduled_tasks": sum(1 for item in completions if item["lane_id"] == lane_id),
            "workers": lane.spec.worker_count,
            "busy_service_ns": total,
            "utilization": (
                total / (lane.spec.worker_count * finish_horizon)
                if finish_horizon else 0.0
            ),
            "estimated_queue_capacity": lane.spec.queue_capacity,
        }
    return {
        "model": "deterministic-discrete-event-service-v1",
        "is_hardware_measurement": False,
        "scheduled_tasks": len(completions),
        "deferred_measurements": len(decision.deferred),
        "simulated_finish_horizon_ns": finish_horizon,
        "total_service_work_ns": total_service,
        "mean_response_latency_ns": statistics.fmean(latencies) if latencies else 0.0,
        "p95_response_latency_ns": p95_latency,
        "max_queue_delay_ns": max(queue_delays, default=0),
        "per_lane": per_lane,
        "trace": completions,
    }


def _vip_morphogen_hypotheses(tokens) -> dict[str, Any]:
    """Run V.I.P's real Allen-Cahn morphogen operator as an unverified hypothesis lane."""
    try:
        import numpy as np
        from vip_gpm.morphogenesis import allen_cahn_morphogen_weights
    except ImportError as exc:
        return {
            "enabled": False,
            "reason": "optional V.I.P operator unavailable: " + str(exc),
        }

    tokens = tuple(tokens)
    if len(tokens) < 2:
        return {
            "enabled": False,
            "reason": "at least two adaptive tokens are required for a neighborhood hypothesis",
        }

    feature_names = (
        "luma_mean",
        "edge_energy",
        "motion_energy",
        "occlusion_entropy",
        "texture_entropy",
        "semantic_salience",
        "task_relevance",
        "novelty",
    )
    matrix = np.asarray([
        [float(token.features.get(name, 0.0)) for name in feature_names]
        for token in tokens
    ], dtype=np.float64)
    mean = matrix.mean(axis=0)
    std = matrix.std(axis=0)
    std[std < 1e-8] = 1.0
    x_std = (matrix - mean) / std
    phase = np.asarray([
        float(token.features.get("motion_energy", 0.0))
        - float(token.features.get("occlusion_entropy", 0.0))
        for token in tokens
    ], dtype=np.float64)
    k = min(8, len(tokens) - 1)
    knn_indices, warped_distances = allen_cahn_morphogen_weights(
        x_std,
        phase,
        k=k,
        steps=25,
    )

    proposals = {}
    for index, token in enumerate(tokens):
        distances = np.asarray(warped_distances[index], dtype=np.float64).copy()
        distances[index] = np.inf
        nearest = int(np.argmin(distances))
        distance = float(distances[nearest])
        proposals[token.token_id] = {
            "value": {
                "nearest_token_id": tokens[nearest].token_id,
                "morphogen_distance_ppm": max(
                    0, int(round(min(1_000_000.0, distance * 100_000.0)))
                ),
                "knn_candidate_count": int(len(knn_indices[index])),
            },
            "confidence_ppm": 800_000,
        }

    first = tokens[0]
    intention = IntentionSpec(
        intention_id=first.intention_id,
        revision=first.intention_revision,
        ground_version=first.ground_version,
        required_predicates=("morphogen.neighborhood",),
        min_independent_witnesses=1,
        min_confidence_ppm=700_000,
    )
    implementation_digest = digest({
        "repository": "Kier73/V.I.P",
        "commit": "797a56f83a38387efb5417b2e99b53aaf7554e5a",
        "operator": "vip_gpm.morphogenesis.allen_cahn_morphogen_weights",
        "parameters": {"k": k, "steps": 25},
    })
    spec = LaneSpec(
        lane_id="vip.allen-cahn-morphogen",
        backend="python",
        modalities=tuple(sorted({token.modality for token in tokens})),
        predicates=("morphogen.neighborhood",),
        worker_count=1,
        max_batch=64,
        queue_capacity=max(1, len(tokens)),
        service_ns_per_unit=1,
        memory_bytes_per_unit=64,
        confidence_hint_ppm=800_000,
        deterministic=True,
        implementation_digest=implementation_digest,
    )
    lane = ModelHypothesisLane(
        spec,
        lambda token, _predicate, _intention: proposals[token.token_id],
        model_contract_digest=implementation_digest,
    )
    results = lane.observe_batch(
        tokens,
        {token.token_id: ("morphogen.neighborhood",) for token in tokens},
        intention,
    )
    return {
        "enabled": True,
        "operator": "allen_cahn_morphogen_weights",
        "implementation_digest": implementation_digest,
        "hypothesis_count": len(results),
        "hypothesis_status_counts": {
            status: sum(item.status == status for item in results)
            for status in ("hypothesis", "verified", "observed")
        },
        "mean_neighbor_count": (
            sum(result.value["knn_candidate_count"] for result in results)
            / len(results)
        ),
        "role": "structural neighborhood hypotheses only; not admitted as facts",
    }


def _cross_repository_attention(
    tokens,
    scenario: str,
    *,
    enabled: bool,
) -> tuple[dict[str, NoveltyReceipt], dict[str, int], dict[str, Any]]:
    """Run actual pinned Structural-Vision and SDA reference adapters when installed."""
    novelty = _novelty_receipts(tokens, scenario)
    priorities: dict[str, int] = {}
    status: dict[str, Any] = {
        "structural_vision": {"enabled": False, "reason": "disabled"},
        "summer_delta_attention": {"enabled": False, "reason": "disabled"},
        "vip_morphogen": {"enabled": False, "reason": "disabled"},
    }
    if not enabled:
        return novelty, priorities, status

    status["vip_morphogen"] = _vip_morphogen_hypotheses(tokens)

    try:
        sv = StructuralVisionNoveltyAdapter(
            dimension=32,
            stream_id="pixel009-virtual-" + scenario,
        )
        sv_receipts = [sv.observe(token) for token in tokens]
        route_rank = {"WARMUP": 0, "ROUTINE": 1, "INSPECT": 2, "NOVEL": 3}
        for token, receipt in zip(tokens, sv_receipts):
            previous = novelty.get(token.token_id)
            if previous is None:
                novelty[token.token_id] = receipt
                continue
            chosen_route = (
                previous.route
                if route_rank[previous.route] >= route_rank[receipt.route]
                else receipt.route
            )
            score = max(previous.novelty_ppm, receipt.novelty_ppm)
            novelty[token.token_id] = NoveltyReceipt(
                token_id=token.token_id,
                stream_id=receipt.stream_id,
                sequence=receipt.sequence,
                route=chosen_route,
                residual=receipt.residual,
                surprise_ratio=receipt.surprise_ratio,
                novelty_ppm=score,
                settled=receipt.settled,
                source_revision_id=token.source_revision_id,
                ground_version=token.ground_version,
                intention_id=token.intention_id,
                intention_revision=token.intention_revision,
            )
        route_counts: dict[str, int] = {}
        for receipt in sv_receipts:
            route_counts[receipt.route] = route_counts.get(receipt.route, 0) + 1
        sv_state = sv.state_dict()
        status["structural_vision"] = {
            "enabled": True,
            "observations": len(sv_receipts),
            "route_counts": route_counts,
            "settled_observations": sum(item.settled for item in sv_receipts),
            "state_digest": digest(sv_state),
            "role": "predictive novelty and inspection priority only",
        }
    except RuntimeError as exc:
        # Absence of the optional cross-repository package is an explicit
        # environment limitation. Other runtime defects are not swallowed.
        status["structural_vision"] = {
            "enabled": False,
            "reason": str(exc),
        }

    try:
        import numpy as np
        from summer_delta_attention import SummerDeltaAttention

        def encode(values: Mapping[str, float], dimension: int):
            vector = np.zeros(dimension, dtype=np.float64)
            for name, value in sorted(values.items()):
                feature_digest = digest({"feature": name})
                index = int(feature_digest[:16], 16) % dimension
                sign = 1.0 if int(feature_digest[16:17], 16) % 2 == 0 else -1.0
                vector[index] += sign * float(value)
            if not np.any(vector):
                vector[0] = 1.0
            return vector

        engine = SummerDeltaAttention(
            key_dim=16,
            value_dim=8,
            capacity=32,
            beta=0.05,
            threshold=0.78,
            seed=20261209,
            dtype=np.float64,
        )
        adapter = SummerDeltaHintAdapter(
            engine,
            key_encoder=lambda token: encode(token.features, 16),
            value_encoder=lambda token: encode(
                {key: value for key, value in token.features.items()
                 if key in {"luma_mean", "edge_energy", "motion_energy",
                            "occlusion_entropy", "texture_entropy",
                            "semantic_salience", "task_relevance", "novelty"}},
                8,
            ),
        )
        accepted = 0
        similarity_total = 0
        archive_size = 0
        for token in tokens:
            hint = adapter.query(token)  # query before write: online causal use
            archive_size = hint.archive_size
            similarity_total += hint.similarity_ppm
            if hint.accepted:
                accepted += 1
                priorities[token.token_id] = hint.similarity_ppm
            adapter.write(token)
        # One final query reports the bounded archive size after the final write.
        if tokens:
            archive_size = adapter.query(tokens[-1]).archive_size
        status["summer_delta_attention"] = {
            "enabled": True,
            "queries": len(tokens),
            "accepted_hints": accepted,
            "mean_similarity_ppm": (
                similarity_total // len(tokens) if tokens else 0
            ),
            "archive_capacity": engine.capacity,
            "archive_size": archive_size,
            "role": "advisory associative priority only; never evidence",
        }
    except ImportError as exc:
        status["summer_delta_attention"] = {
            "enabled": False,
            "reason": "optional package unavailable: " + str(exc),
        }
    return novelty, priorities, status


def run_scenario(
    scenario: str,
    *,
    use_cross_repository_adapters: bool = True,
) -> dict[str, Any]:
    is_burst = scenario == "burst"
    units, tokens, tokenizer_metrics = tokenize_scenario(
        scenario,
        frame_count=8 if is_burst else 3,
    )
    intention = make_intention()
    lanes = make_lanes(scenario=scenario, burst=is_burst)
    if is_burst:
        budget = SchedulerBudget(
            max_assignments=36,
            max_service_ns=3_000_000,
            max_memory_bytes=1_000_000,
            max_queue_tokens_per_lane=2,
        )
    else:
        budget = SchedulerBudget(
            max_assignments=1024,
            max_service_ns=40_000_000,
            max_memory_bytes=32_000_000,
            max_queue_tokens_per_lane=128,
        )
    scheduler = AdaptiveObservationScheduler(detail_witness_threshold=2)
    novelty, associative_priority, adapter_status = _cross_repository_attention(
        tokens, scenario, enabled=use_cross_repository_adapters
    )
    decision = scheduler.plan(
        tokens,
        intention,
        lanes,
        novelty_receipts=novelty,
        budget=budget,
        associative_priority_ppm=associative_priority,
    )
    execution = scheduler.execute(decision, tokens, intention, lanes)
    service = simulate_lane_service(decision, tokens, lanes)

    sufficiency_counts = {
        status.value: sum(
            1 for receipt in execution.sufficiency.values()
            if receipt.status == status
        )
        for status in SufficiencyStatus
    }
    deferred_reasons: dict[str, int] = {}
    for item in decision.deferred:
        deferred_reasons[item.reason] = deferred_reasons.get(item.reason, 0) + 1
    event_token_ids = {
        token.token_id for token in tokens
        if token.event_flags or token.complexity >= intention.detail_threshold
    }
    assigned_token_ids = {
        assignment.token_id for assignment in decision.assignments
    }
    deferred_token_ids = {
        item.token_id for item in decision.deferred
    }
    assigned_event_ids = event_token_ids.intersection(assigned_token_ids)
    deferred_event_ids = event_token_ids.intersection(deferred_token_ids)
    scenario_body = {
        "schema": "pixel009.virtual-scenario.v1",
        "scenario": scenario,
        "unit_count": len(units),
        "token_count": len(tokens),
        "tokenizer": tokenizer_metrics,
        "cross_repository_adapters": adapter_status,
        "novelty_receipt_count": len(novelty),
        "associative_priority_count": len(associative_priority),
        "assignment_count": len(decision.assignments),
        "deferred_count": len(decision.deferred),
        "event_measurement": {
            "event_token_count": len(event_token_ids),
            "assigned_event_token_count": len(assigned_event_ids),
            "deferred_event_token_count": len(deferred_event_ids),
            "event_token_coverage_ratio": (
                len(assigned_event_ids) / len(event_token_ids)
                if event_token_ids else 1.0
            ),
        },
        "assignment_token_ids": sorted(assigned_token_ids),
        "deferred_token_ids": sorted(deferred_token_ids),
        "deferred_reasons": deferred_reasons,
        "sufficiency_counts": sufficiency_counts,
        "conflicting_token_count": sum(
            receipt.status.value == "conflict"
            for receipt in execution.sufficiency.values()
        ),
        "schedule_digest": decision.plan_digest,
        "service": {
            key: value for key, value in service.items() if key != "trace"
        },
        "lane_contract_digests": {
            lane.spec.lane_id: lane.contract_digest
            for lane in lanes
        },
    }
    scenario_body["service_trace"] = service["trace"]
    scenario_body["result_digest"] = digest(scenario_body)
    return scenario_body


def run_advisory_ablation(
    scenarios: Sequence[str] = ("sparse_motion", "occlusion", "burst"),
) -> dict[str, Any]:
    """Compare the same scenario with and without cross-repository hints.

    This is a scheduling ablation, not a classifier-accuracy experiment. It
    compares budgeted assignments, event-token coverage, conflicts and
    deferrals while leaving source units, tokenizer and lane costs unchanged.
    """
    comparisons = []
    for scenario in scenarios:
        advisory = run_scenario(
            scenario,
            use_cross_repository_adapters=True,
        )
        reference = run_scenario(
            scenario,
            use_cross_repository_adapters=False,
        )
        comparisons.append({
            "scenario": scenario,
            "advisory": {
                "event_measurement": advisory["event_measurement"],
                "assignment_count": advisory["assignment_count"],
                "deferred_count": advisory["deferred_count"],
                "deferred_reasons": advisory["deferred_reasons"],
                "conflicting_token_count": advisory["conflicting_token_count"],
                "cross_repository_adapters": advisory["cross_repository_adapters"],
            },
            "reference_only": {
                "event_measurement": reference["event_measurement"],
                "assignment_count": reference["assignment_count"],
                "deferred_count": reference["deferred_count"],
                "deferred_reasons": reference["deferred_reasons"],
                "conflicting_token_count": reference["conflicting_token_count"],
            },
            "delta": {
                "assigned_event_tokens": (
                    advisory["event_measurement"]["assigned_event_token_count"]
                    - reference["event_measurement"]["assigned_event_token_count"]
                ),
                "event_coverage_ratio": (
                    advisory["event_measurement"]["event_token_coverage_ratio"]
                    - reference["event_measurement"]["event_token_coverage_ratio"]
                ),
                "assignments": advisory["assignment_count"] - reference["assignment_count"],
                "deferrals": advisory["deferred_count"] - reference["deferred_count"],
            },
        })
    body = {
        "schema": "pixel009.advisory-ablation.v1",
        "scenarios": comparisons,
        "interpretation": (
            "Changes in assignment/coverage show scheduling influence only. "
            "They do not establish improved semantic accuracy or truth."
        ),
    }
    body["result_digest"] = digest(body)
    return body


def run_virtual_experiments(
    scenarios: Sequence[str] = (
        "quiet", "sparse_motion", "occlusion", "disagreement", "burst",
    ),
    *,
    use_cross_repository_adapters: bool = True,
    include_advisory_ablation: bool = True,
) -> dict[str, Any]:
    results = [
        run_scenario(scenario, use_cross_repository_adapters=use_cross_repository_adapters)
        for scenario in scenarios
    ]
    report = {
        "schema": "pixel009.virtual-experiment-suite.v1",
        "experiment": "adaptive-resolution-and-observer-scheduling",
        "scenario_count": len(results),
        "scenario_results": results,
        "advisory_ablation": (
            run_advisory_ablation()
            if include_advisory_ablation and use_cross_repository_adapters
            else None
        ),
        "boundaries": {
            "execution": "deterministic Python reference lanes",
            "timing": "discrete-event model from declared service_ns_per_unit and worker_count",
            "hardware": "no native/CUDA hardware measurements",
            "semantics": "synthetic image-like features; not image classifier accuracy",
            "memory": "structural sufficiency receipts are synthetic task-relative witnesses",
            "cross_repository_adapters": (
                "Structural-Vision predictive novelty and SummerDeltaAttention bounded "
                "similarity hints are advisory only; they are not source facts"
            ),
        },
    }
    report["result_digest"] = digest(report)
    return report


__all__ = [
    "PREDICATES", "make_intention", "make_virtual_units",
    "tokenize_scenario", "make_lanes", "simulate_lane_service",
    "run_scenario", "run_advisory_ablation", "run_virtual_experiments",
]
