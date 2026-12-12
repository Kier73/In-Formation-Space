"""PIX-014: bind measured operation spans to task-relative inquiry costs.

Measurement cost is an empirical property of a named synchronous callable
boundary. It is not an observation outcome, proof of correctness, safety
authorization, or intervention cost. The latter remains a separate exact
dimension in the Trial-08 Pareto frontier.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import sys
import time
from typing import Any, Callable, Mapping
from uuid import uuid4

from experiments.pixel_multifield.affordance_replay.contracts import digest
from experiments.pixel_multifield.predictive_adaptive_language.pix010 import (
    GROUND_VERSION,
    SOURCE_ID,
    SOURCE_REVISION,
    SOURCE_REVISION_ID,
    WorldState,
    initial_candidates,
    make_state_universe,
    render_rgb,
    transition,
)

ROOT = Path(__file__).resolve().parents[3]
_OBSERVATION_PATH = ROOT / "bridges" / "observation-path"
_TRIAL08 = ROOT / "experiments" / "description-to-realization" / "trials" / "trial-08-intervention-aware-attention"
for candidate_path in (_OBSERVATION_PATH, _TRIAL08):
    if str(candidate_path) not in sys.path:
        sys.path.insert(0, str(candidate_path))

from operation_spans import (  # noqa: E402
    OperationSpanRecorder,
    build_operation_cost_profiles,
)
from empirical_probe_costs import (  # noqa: E402
    EmpiricalProbeCostModel,
    ProbeCostBinding,
)
from intervention_attention import (  # noqa: E402
    build_intervention_attention_frontier,
    validate_intervention_attention_document,
)

SCHEMA = "ifs.pixel-inquiry-economics.v0.1"
METHODS = ("reveal", "step_full", "step_roi")
OPERATION_IDS = {
    "reveal": "pixel.inquiry.reveal.full_rgb",
    "step_full": "pixel.inquiry.step.full_rgb",
    "step_roi": "pixel.inquiry.step.roi_rgb",
}
CLOCK_ACTOR_ID = "pix014-local-measurement-host"
MINIMUM_SAMPLES = 5
ROI_ROW = 3
ROI_X_START = 2
ROI_X_END = 7


def state_id(state: WorldState) -> str:
    direction = "L" if state.direction < 0 else "R"
    return f"d{direction}_p{int(state.present)}_x{state.x}_o{int(state.occluded)}"


def _state_map() -> dict[str, WorldState]:
    return {state_id(state): state for state in make_state_universe()}


def _capture(state: WorldState, mode: str) -> dict[str, Any]:
    """Capture full RGB or a fixed task-relevant ROI using rendered bytes only."""
    frame = render_rgb(state)
    if mode == "full":
        measured = frame
        scope = "all 8x8 RGB pixels"
    elif mode == "roi":
        row_start = ROI_ROW * 8 * 3
        measured = frame[
            row_start + ROI_X_START * 3:
            row_start + ROI_X_END * 3
        ]
        scope = "RGB row 3, columns 2 through 6 inclusive"
    else:
        raise ValueError("unknown capture mode")
    return {
        "schema": "pix014.visual-accessibility-observation.v1",
        "visual": {
            "modality": "raster",
            "capture_mode": mode,
            "sample_sha256": sha256(measured).hexdigest(),
            "sample_bytes": len(measured),
            "measurement_scope": scope,
        },
        "accessibility": {
            "step_enabled": bool(state.present and not state.occluded),
        },
    }


def _perform_probe(state: WorldState, method_id: str) -> tuple[WorldState, dict[str, Any]]:
    if method_id == "reveal":
        successor = transition(state, "reveal")
        mode = "full"
    elif method_id == "step_full":
        if not (state.present and not state.occluded):
            raise ValueError("step_full is not admitted in this state")
        successor = transition(state, "tick")
        mode = "full"
    elif method_id == "step_roi":
        if not (state.present and not state.occluded):
            raise ValueError("step_roi is not admitted in this state")
        successor = transition(state, "tick")
        mode = "roi"
    else:
        raise ValueError("unknown PIX-014 measurement method: " + method_id)
    return successor, _capture(successor, mode)


def measure_costs(
    *,
    samples: int = 9,
    clock_ns: Callable[[], int] | None = None,
    clock_actor_id: str = CLOCK_ACTOR_ID,
    clock_segment_id: str | None = None,
) -> dict[str, Any]:
    """Measure each explicit callable boundary and calibrate its p90 cost.

    The default clock is time.perf_counter_ns in this process. A test may inject
    a deterministic monotonic clock. All compared methods use the same actor,
    segment, percentile, and successful-sample threshold.
    """
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < MINIMUM_SAMPLES:
        raise ValueError(f"samples must be an integer >= {MINIMUM_SAMPLES}")
    segment = clock_segment_id or ("pix014-run-" + uuid4().hex)
    clock = clock_ns or time.perf_counter_ns
    recorder = OperationSpanRecorder(
        clock_actor_id=clock_actor_id,
        clock_segment_id=segment,
        clock_ns=clock,
    )
    initial = initial_candidates()
    states = {
        "reveal": (
            initial["left_present"],
            initial["right_present"],
            initial["absent_left"],
            initial["absent_right"],
        ),
        "step_full": (
            WorldState(-1, True, 4, False),
            WorldState(1, True, 4, False),
        ),
        "step_roi": (
            WorldState(-1, True, 4, False),
            WorldState(1, True, 4, False),
        ),
    }
    for method_id in METHODS:
        for index in range(samples):
            state = states[method_id][index % len(states[method_id])]
            recorder.measure(
                attempt_id=f"{method_id}-sample-{index}",
                span_id=f"{method_id}-span-{index}",
                operation_id=OPERATION_IDS[method_id],
                operation=lambda state=state, method_id=method_id: _perform_probe(state, method_id),
                context={
                    "experiment": "PIX-014",
                    "method_id": method_id,
                    "sample_index": index,
                    "scope": "one local synchronous renderer/transition adapter call",
                },
            )
    spans = list(recorder.spans)
    if len(spans) != len(METHODS) * samples:
        raise ValueError(
            "not every calibration call produced a measured operation span; "
            "refuse to invent or impute missing cost"
        )
    profile = build_operation_cost_profiles(spans, minimum_samples=MINIMUM_SAMPLES)
    bindings = tuple(
        ProbeCostBinding(
            method_id=method_id,
            operation_id=OPERATION_IDS[method_id],
            clock_actor_id=clock_actor_id,
            clock_segment_id=segment,
            statistic="p90_ns",
        )
        for method_id in METHODS
    )
    model = EmpiricalProbeCostModel(
        spans,
        profile,
        bindings,
        minimum_samples=MINIMUM_SAMPLES,
    )
    provenance = {
        method_id: model.provenance_for(method_id)
        for method_id in METHODS
    }
    costs = {
        method_id: provenance[method_id]["cost_value_ns"]
        for method_id in METHODS
    }
    if any(value <= 0 for value in costs.values()):
        raise ValueError("measured costs must be positive; do not substitute a synthetic value")
    return {
        "clock_actor_id": clock_actor_id,
        "clock_segment_id": segment,
        "statistic": "p90_ns",
        "minimum_samples": MINIMUM_SAMPLES,
        "sample_count_per_method": samples,
        "spans": spans,
        "profile": profile,
        "model": model.to_dict(),
        "provenance": provenance,
        "costs_ns": costs,
    }


def build_probe_model(costs_ns: Mapping[str, int]) -> tuple[tuple[str, ...], tuple[dict[str, Any], ...]]:
    """Build exact PIX-010 transitions with measured probe acquisition costs."""
    if set(costs_ns) != set(METHODS):
        raise ValueError("one calibrated cost is required for every declared method")
    states = _state_map()
    world_states = tuple(sorted(states))
    probes = []
    for method_id in METHODS:
        value = costs_ns[method_id]
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{method_id} measured cost must be a positive integer ns")
        transitions = {}
        for identifier, current in states.items():
            if method_id == "reveal":
                successor = transition(current, "reveal")
                mode = "full"
                admissible = True
            else:
                admissible = bool(current.present and not current.occluded)
                successor = (
                    transition(current, "tick")
                    if admissible
                    else current
                )
                mode = "full" if method_id == "step_full" else "roi"
            observation = _capture(successor, mode)
            transitions[identifier] = {
                "outcome": digest(observation),
                "next_state": state_id(successor),
                # Remains an explicit symbolic transition/intervention unit.
                # It is never inferred from measured elapsed nanoseconds.
                "intervention_cost": 1 if successor != current else 0,
                "admissible": admissible,
            }
        probes.append({
            "probe_id": method_id,
            "observation_cost": {"numerator": value, "denominator": 1},
            "transitions": transitions,
        })
    return world_states, tuple(probes)


def _case(case_id: str) -> dict[str, Any]:
    cases = {
        "presence": {
            "case_id": "presence",
            "candidate_ids": ("left_present", "right_present", "absent_left", "absent_right"),
            "max_depth": 3,
        },
        "trajectory_direction": {
            "case_id": "trajectory_direction",
            "candidate_ids": ("left_present", "right_present"),
            "max_depth": 3,
        },
        "absent_direction": {
            "case_id": "absent_direction",
            "candidate_ids": ("absent_left", "absent_right"),
            "max_depth": 3,
        },
    }
    return cases[case_id]


def _plan_case(case_id: str, costs_ns: Mapping[str, int]) -> dict[str, Any]:
    case = _case(case_id)
    candidates = initial_candidates()
    hypotheses = []
    prior = f"1/{len(case['candidate_ids'])}"
    for identifier in case["candidate_ids"]:
        state = candidates[identifier]
        query_value = (
            bool(state.present)
            if case_id == "presence"
            else bool(state.direction < 0)
        )
        hypotheses.append({
            "hypothesis_id": identifier,
            "initial_state": state_id(state),
            "query_value": query_value,
            "prior": prior,
        })
    world_states, probes = build_probe_model(costs_ns)
    plan = build_intervention_attention_frontier(
        world_states=world_states,
        hypotheses=hypotheses,
        probes=probes,
        max_depth=case["max_depth"],
        max_hypotheses=8,
        max_frontier=128,
        max_combinations=4096,
    )
    validate_intervention_attention_document(plan)
    return plan


def execute_policy(
    plan: Mapping[str, Any],
    actual_hypothesis_id: str,
) -> dict[str, Any]:
    """Execute the selected policy in a measurement host; return observations."""
    initial = initial_candidates()
    if actual_hypothesis_id not in initial:
        raise ValueError("unknown hypothesis")
    if plan["status"] == "unresolved_within_depth" or not plan["frontier"]:
        raise ValueError("no complete policy")
    states = _state_map()
    lookup = {
        item["probe_id"]: item
        for item in plan["model"]["probes"]
    }
    current = state_id(initial[actual_hypothesis_id])
    node = plan["frontier"][0]["policy"]
    events = []
    while node["probe_id"] is not None:
        method_id = node["probe_id"]
        transition_row = lookup[method_id]["transitions"][current]
        if transition_row["admissible"] is not True:
            raise ValueError("planner selected a method unavailable in the actual state")
        expected = transition_row["next_state"]
        successor = states[expected]
        mode = "full" if method_id in {"reveal", "step_full"} else "roi"
        observation = _capture(successor, mode)
        event = {
            "method_id": method_id,
            "observation": observation,
            "outcome": digest(observation),
        }
        if event["outcome"] != transition_row["outcome"]:
            raise ValueError("measurement host outcome differs from pinned model")
        events.append(event)
        current = expected
        branch = next(
            (item for item in node["branches"] if item["outcome"] == event["outcome"]),
            None,
        )
        if branch is None:
            raise ValueError("measurement outcome is not represented by the policy")
        node = branch["child"]
    return {"events": events, "hidden_state_disclosed": False}


def resolve_policy(
    plan: Mapping[str, Any],
    events: list[Mapping[str, Any]],
) -> dict[str, Any]:
    """Blindly resolve the initial query from the returned observations."""
    validate_intervention_attention_document(plan)
    if plan["status"] == "unresolved_within_depth" or not plan["frontier"]:
        raise ValueError("inquiry remains unresolved under the admitted probes")
    candidates = {
        item["hypothesis_id"]: item["initial_state"]
        for item in plan["model"]["hypotheses"]
    }
    hypotheses = {
        item["hypothesis_id"]: item
        for item in plan["model"]["hypotheses"]
    }
    lookup = {item["probe_id"]: item for item in plan["model"]["probes"]}
    node = plan["frontier"][0]["policy"]
    consumed = 0
    while node["probe_id"] is not None:
        if consumed >= len(events):
            raise ValueError("observation sequence ended before query resolution")
        event = events[consumed]
        method_id = node["probe_id"]
        if set(event) != {"method_id", "observation", "outcome"}:
            raise ValueError("unexpected observation event fields")
        if event["method_id"] != method_id:
            raise ValueError("observation method differs from pinned policy")
        if digest(event["observation"]) != event["outcome"]:
            raise ValueError("observation digest mismatch")
        next_candidates = {}
        rows = lookup[method_id]["transitions"]
        for identifier, current in candidates.items():
            row = rows[current]
            if row["admissible"] and row["outcome"] == event["outcome"]:
                next_candidates[identifier] = row["next_state"]
        if not next_candidates:
            raise ValueError("observation is inconsistent with all hypotheses")
        branch = next(
            (item for item in node["branches"] if item["outcome"] == event["outcome"]),
            None,
        )
        if branch is None:
            raise ValueError("observation is not an admitted policy branch")
        declared = {
            item["hypothesis_id"]: item["current_state"]
            for item in branch["next_candidate_states"]
        }
        if declared != next_candidates:
            raise ValueError("policy branch candidates do not reconstruct")
        candidates = next_candidates
        node = branch["child"]
        consumed += 1
    if consumed != len(events):
        raise ValueError("extra observations after a resolved query")
    values = {hypotheses[identifier]["query_value"] for identifier in candidates}
    if len(values) != 1:
        raise ValueError("remaining hypotheses disagree on the query")
    return {
        "status": "resolved",
        "result": next(iter(values)),
        "remaining_hypotheses": sorted(candidates),
        "observation_count": consumed,
        "hidden_state_disclosed": False,
    }


def _fraction(value: Mapping[str, int]) -> int:
    return value["numerator"] // value["denominator"]


def run_experiment(*, samples: int = 9, clock_ns: Callable[[], int] | None = None) -> dict[str, Any]:
    """Calibrate costs, build measured-cost frontiers, and audit resolution."""
    calibration = measure_costs(samples=samples, clock_ns=clock_ns)
    costs = calibration["costs_ns"]
    plans = {
        case_id: _plan_case(case_id, costs)
        for case_id in ("presence", "trajectory_direction", "absent_direction")
    }
    initial = initial_candidates()
    runs: dict[str, Any] = {}
    for case_id, plan in plans.items():
        record = {
            "status": plan["status"],
            "plan_digest": plan["plan_digest"],
            "frontier": plan["frontier"],
            "host_runs": [],
        }
        if plan["status"] != "unresolved_within_depth":
            for hypothesis_id in _case(case_id)["candidate_ids"]:
                returned = execute_policy(plan, hypothesis_id)
                resolved = resolve_policy(plan, returned["events"])
                expected = (
                    initial[hypothesis_id].present
                    if case_id == "presence"
                    else initial[hypothesis_id].direction < 0
                )
                if resolved["result"] is not bool(expected):
                    raise AssertionError("blind calibrated-policy resolution disagrees with source audit")
                record["host_runs"].append({
                    "hypothesis_id": hypothesis_id,
                    "events": returned["events"],
                    "resolution": resolved,
                    "independent_source_audit": {"matches": True},
                })
        runs[case_id] = record

    direction_policy = runs["trajectory_direction"]["frontier"][0]["policy"]
    chosen_step = direction_policy["branches"][0]["child"]["probe_id"]
    cheapest_step = min(
        ("step_full", "step_roi"),
        key=lambda method_id: (costs[method_id], method_id),
    )
    expected_intervention = _fraction(
        runs["trajectory_direction"]["frontier"][0]["costs"]["expected_intervention"]
    )
    expected_observation = _fraction(
        runs["trajectory_direction"]["frontier"][0]["costs"]["expected_observation"]
    )
    acceptance = {
        "all_methods_have_minimum_successful_samples": all(
            calibration["provenance"][method]["measured_sample_count"] >= MINIMUM_SAMPLES
            and calibration["provenance"][method]["outcome"] == "succeeded"
            for method in METHODS
        ),
        "all_costs_share_clock_and_exact_p90": (
            len({(item["clock_actor_id"], item["clock_segment_id"]) for item in calibration["provenance"].values()}) == 1
            and all(item["statistic"] == "p90_ns" for item in calibration["provenance"].values())
        ),
        "every_cost_has_source_span_digests": all(
            len(calibration["provenance"][method]["source_span_digests"])
            == calibration["provenance"][method]["measured_sample_count"]
            for method in METHODS
        ),
        "direction_uses_empirically_cheapest_admissible_capture": chosen_step == cheapest_step,
        "measured_observation_cost_does_not_replace_intervention_cost": (
            expected_intervention == 2
            and expected_observation == costs["reveal"] + costs[chosen_step]
        ),
        "presence_resolves_without_direction_capture": (
            runs["presence"]["frontier"][0]["policy"]["probe_id"] == "reveal"
            and all(item["resolution"]["observation_count"] == 1 for item in runs["presence"]["host_runs"])
        ),
        "absent_direction_remains_unresolved": (
            runs["absent_direction"]["status"] == "unresolved_within_depth"
            and not runs["absent_direction"]["host_runs"]
        ),
        "all_ready_calibrated_runs_blindly_resolve": all(
            item["resolution"]["hidden_state_disclosed"] is False
            for case_id in ("presence", "trajectory_direction")
            for item in runs[case_id]["host_runs"]
        ),
        "all_measured_costs_are_positive": all(value > 0 for value in costs.values()),
        "all_plans_reconstruct_from_embedded_models": all(
            validate_intervention_attention_document(plan) == plan
            for plan in plans.values()
        ),
    }
    if not all(acceptance.values()):
        raise AssertionError("PIX-014 acceptance conditions failed: " + repr(acceptance))

    body = {
        "schema": SCHEMA,
        "experiment": "PIX-014 — Empirical inquiry economics",
        "deterministic_model": True,
        "measured_costs": calibration,
        "plans": runs,
        "selected_direction_capture": chosen_step,
        "cheapest_direction_capture": cheapest_step,
        "acceptance": acceptance,
        "source": {
            "source_id": SOURCE_ID,
            "source_revision": SOURCE_REVISION,
            "source_revision_id": SOURCE_REVISION_ID,
            "ground_version": GROUND_VERSION,
            "finite_state_count": len(make_state_universe()),
        },
        "interpretation_limits": [
            "Durations are measured around one local synchronous renderer/transition callable boundary; they are not hardware sensor or browser end-to-end latency.",
            "Only successful measured spans on one clock actor and segment enter p90 calibration.",
            "The operation-to-method binding is explicit; no mapping is inferred from names or outcomes.",
            "Measured observation duration changes only the observation-cost coordinate.",
            "Intervention cost remains a separately supplied symbolic transition cost.",
            "A cost profile is not evidence that an observation is truthful, useful, safe, or authorized.",
            "The finite visual Ground and deterministic transition tables remain declared model assumptions.",
        ],
    }
    body["result_digest"] = digest(body)
    return body
