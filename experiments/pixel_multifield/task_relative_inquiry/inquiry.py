"""PIX-013: choose visual probes by what an Intention needs to distinguish.

This composes PIX-010's rendered-pixel Ground with the existing exact
intervention-aware Trial-08 planner. The planner sees a bounded declared
transition model, never the measurement host's actual hidden state. The host
returns only raster/accessibility observations; a blind resolver reconstructs
the requested result over the surviving hypotheses.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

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
    shortest_distinguishing_word,
    transition,
)

ROOT = Path(__file__).resolve().parents[3]
_TRIAL08 = (
    ROOT
    / "experiments"
    / "description-to-realization"
    / "trials"
    / "trial-08-intervention-aware-attention"
)
if str(_TRIAL08) not in sys.path:
    sys.path.insert(0, str(_TRIAL08))

from intervention_attention import (  # noqa: E402
    build_intervention_attention_frontier,
    validate_intervention_attention_document,
)

SCHEMA = "ifs.pixel-task-relative-inquiry.v0.1"
VISUAL_OBSERVER = "pix013-raster"
ACCESSIBILITY_OBSERVER = "pix013-accessibility"
ACTIONS = ("reveal", "step")


class InquiryRefused(ValueError):
    """A requested visual result is not determined by the admitted probes."""


def state_id(state: WorldState) -> str:
    """Stable coordinate for one state in the finite visual Ground."""
    direction = "L" if state.direction < 0 else "R"
    return (
        f"d{direction}_p{int(state.present)}_x{state.x}_o{int(state.occluded)}"
    )


def _state_map() -> dict[str, WorldState]:
    return {state_id(state): state for state in make_state_universe()}


def _observation_record(state: WorldState) -> dict[str, Any]:
    """Return only declared observer projections, never latent state fields."""
    raster = render_rgb(state)
    step_enabled = bool(state.present and not state.occluded)
    return {
        "schema": "pix013.visual-accessibility-observation.v1",
        "visual": {
            "modality": VISUAL_OBSERVER,
            "frame_sha256": sha256(raster).hexdigest(),
            "frame_bytes": len(raster),
            "measurement": "rendered RGB bytes only",
        },
        "accessibility": {
            "modality": ACCESSIBILITY_OBSERVER,
            "controls": [
                {
                    "control_id": "reveal",
                    "role": "button",
                    "accessible_name": "Reveal target",
                    "enabled": True,
                },
                {
                    "control_id": "step",
                    "role": "button",
                    "accessible_name": "Step target",
                    "enabled": step_enabled,
                },
            ],
        },
    }


def _apply_probe(state: WorldState, probe_id: str) -> tuple[WorldState, dict[str, Any]]:
    if probe_id == "reveal":
        successor = transition(state, "reveal")
    elif probe_id == "step":
        # Step is a no-op until a present target is visible. The planner's
        # all-survivor admission gate prevents dispatch before that condition.
        successor = transition(state, "tick") if (
            state.present and not state.occluded
        ) else state
    else:
        raise ValueError("unsupported PIX-013 probe: " + str(probe_id))
    return successor, _observation_record(successor)


def build_probe_model() -> tuple[tuple[str, ...], tuple[dict[str, Any], ...]]:
    """Build exact outcome/transition tables over PIX-010's 64-state Ground."""
    states = _state_map()
    world_states = tuple(sorted(states))
    probes = []
    for probe_id in ACTIONS:
        transitions = {}
        for identifier, current in states.items():
            successor, observed = _apply_probe(current, probe_id)
            transitions[identifier] = {
                "outcome": digest(observed),
                "next_state": state_id(successor),
                # Exact symbolic intervention unit; not measured latency, risk
                # or physical energy.
                "intervention_cost": 1 if successor != current else 0,
                "admissible": (
                    True
                    if probe_id == "reveal"
                    else bool(current.present and not current.occluded)
                ),
            }
        probes.append({
            "probe_id": probe_id,
            "observation_cost": 1,
            "transitions": transitions,
        })
    return world_states, tuple(probes)


def make_cases() -> tuple[dict[str, Any], ...]:
    """Three Intentions sharing the same initial visual evidence."""
    return (
        {
            "case_id": "presence",
            "query": "target presence in the initial hidden scene",
            "candidate_ids": ("left_present", "right_present", "absent_left", "absent_right"),
            "max_depth": 3,
            "description": "Resolve presence without paying to distinguish direction.",
        },
        {
            "case_id": "trajectory_direction",
            "query": "leftward versus rightward direction, conditioned on presence",
            "candidate_ids": ("left_present", "right_present"),
            "max_depth": 3,
            "description": "Find the next admitted observation after target reveal.",
        },
        {
            "case_id": "absent_direction",
            "query": "leftward versus rightward direction when the target is absent",
            "candidate_ids": ("absent_left", "absent_right"),
            "max_depth": 3,
            "description": "Refuse when no admitted visual action can expose this distinction.",
        },
    )


def _hypotheses(case: Mapping[str, Any], candidates: Mapping[str, WorldState]) -> tuple[dict[str, Any], ...]:
    candidate_ids = tuple(case["candidate_ids"])
    prior = f"1/{len(candidate_ids)}"
    rows = []
    for identifier in candidate_ids:
        state = candidates[identifier]
        if case["case_id"] == "presence":
            value = bool(state.present)
        else:
            value = bool(state.direction < 0)
        rows.append({
            "hypothesis_id": identifier,
            "initial_state": state_id(state),
            "query_value": value,
            "prior": prior,
        })
    return tuple(rows)


def plan_case(case: Mapping[str, Any]) -> dict[str, Any]:
    candidates = initial_candidates()
    world_states, probes = build_probe_model()
    document = build_intervention_attention_frontier(
        world_states=world_states,
        hypotheses=_hypotheses(case, candidates),
        probes=probes,
        max_depth=case["max_depth"],
        max_hypotheses=8,
        max_frontier=128,
        max_combinations=4096,
    )
    validate_intervention_attention_document(document)
    return document


def _probe_lookup(document: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {item["probe_id"]: item for item in document["model"]["probes"]}


def execute_measurement_host(
    document: Mapping[str, Any],
    actual_hypothesis_id: str,
) -> dict[str, Any]:
    """Execute one policy in a source-owning host; return observations only."""
    candidates = initial_candidates()
    if actual_hypothesis_id not in candidates:
        raise ValueError("unknown measurement-host hypothesis")
    if document["status"] == "unresolved_within_depth" or not document["frontier"]:
        raise InquiryRefused("no complete policy exists within the declared depth")
    policy = document["frontier"][0]["policy"]
    states = _state_map()
    current = state_id(candidates[actual_hypothesis_id])
    lookup = _probe_lookup(document)
    events = []
    node = policy
    while node["probe_id"] is not None:
        probe_id = node["probe_id"]
        if probe_id not in lookup:
            raise ValueError("policy names an unregistered observation probe")
        table = lookup[probe_id]["transitions"][current]
        if table["admissible"] is not True:
            raise InquiryRefused("policy attempted a probe that is not admitted in this state")
        next_state = table["next_state"]
        observed = _observation_record(states[next_state])
        if probe_id == "step":
            enabled = next(
                item["enabled"]
                for item in observed["accessibility"]["controls"]
                if item["control_id"] == "step"
            )
            if not enabled:
                raise InquiryRefused("policy attempted Step before its accessibility precondition")
        event = {
            "probe_id": probe_id,
            "observation": observed,
            "outcome": digest(observed),
        }
        events.append(event)
        current = next_state
        branch = next(
            (item for item in node["branches"] if item["outcome"] == event["outcome"]),
            None,
        )
        if branch is None:
            raise InquiryRefused("observed outcome is outside the policy's declared branches")
        node = branch["child"]
    return {
        "schema": "pix013.observation-return.v1",
        "events": events,
        "hidden_state_disclosed": False,
    }


def resolve_observations(
    document: Mapping[str, Any],
    initial_events: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve the query from public observations over surviving hypotheses."""
    validate_intervention_attention_document(document)
    if document["status"] == "unresolved_within_depth" or not document["frontier"]:
        raise InquiryRefused("the admitted Ground does not determine this Intention within depth")
    policy = document["frontier"][0]["policy"]
    hypotheses = document["model"]["hypotheses"]
    candidates = {
        item["hypothesis_id"]: item["initial_state"]
        for item in hypotheses
    }
    probe_lookup = _probe_lookup(document)
    node = policy
    consumed = 0

    while node["probe_id"] is not None:
        if consumed >= len(initial_events):
            raise InquiryRefused("observation return ended before the policy resolved")
        event = initial_events[consumed]
        probe_id = node["probe_id"]
        if not isinstance(event, Mapping) or set(event) != {
            "probe_id", "observation", "outcome"
        }:
            raise InquiryRefused("observation return has an unexpected shape")
        if event["probe_id"] != probe_id:
            raise InquiryRefused("observation method differs from the admitted policy")
        if digest(event["observation"]) != event["outcome"]:
            raise InquiryRefused("observation digest does not match returned fields")
        next_candidates = {}
        for identifier, current_state in candidates.items():
            transition_row = probe_lookup[probe_id]["transitions"][current_state]
            if transition_row["admissible"] is not True:
                continue
            if transition_row["outcome"] == event["outcome"]:
                next_candidates[identifier] = transition_row["next_state"]
        if not next_candidates:
            raise InquiryRefused("observation is inconsistent with every admitted hypothesis")
        branch = next(
            (item for item in node["branches"] if item["outcome"] == event["outcome"]),
            None,
        )
        if branch is None:
            raise InquiryRefused("observation is not represented by the policy")
        declared = {
            item["hypothesis_id"]: item["current_state"]
            for item in branch["next_candidate_states"]
        }
        if declared != next_candidates:
            raise InquiryRefused("policy branch candidates do not reconstruct")
        candidates = next_candidates
        node = branch["child"]
        consumed += 1

    if consumed != len(initial_events):
        raise InquiryRefused("extra observations follow a resolved query")
    values = {
        item["query_value"]
        for item in hypotheses
        if item["hypothesis_id"] in candidates
    }
    if len(values) != 1:
        raise InquiryRefused("remaining hypotheses disagree on the requested result")
    result = next(iter(values))
    return {
        "status": "resolved",
        "result": result,
        "remaining_hypotheses": sorted(candidates),
        "observation_count": consumed,
        "hidden_state_disclosed": False,
    }


def run_experiment() -> dict[str, Any]:
    """Plan, execute at the measurement host, and blindly resolve each Intention."""
    initial = initial_candidates()
    initial_frames = {
        sha256(render_rgb(state)).hexdigest()
        for state in initial.values()
    }
    if len(initial_frames) != 1:
        raise AssertionError("initial hypotheses do not share exact rendered RGB bytes")

    rows: dict[str, Any] = {}
    cases = make_cases()
    documents = {}
    for case in cases:
        document = plan_case(case)
        documents[case["case_id"]] = document
        record: dict[str, Any] = {
            "description": case["description"],
            "query": case["query"],
            "status": document["status"],
            "model_digest": document["model_digest"],
            "plan_digest": document["plan_digest"],
            "frontier": document["frontier"],
            "explored_dynamic_program_states": document["explored_dynamic_program_states"],
            "host_runs": [],
        }
        if document["status"] != "unresolved_within_depth":
            for hypothesis_id in case["candidate_ids"]:
                returned = execute_measurement_host(document, hypothesis_id)
                resolved = resolve_observations(document, returned["events"])
                expected = (
                    initial[hypothesis_id].present
                    if case["case_id"] == "presence"
                    else initial[hypothesis_id].direction < 0
                )
                if resolved["result"] is not bool(expected):
                    raise AssertionError("blind resolution disagrees with independent source audit")
                record["host_runs"].append({
                    "actual_hypothesis_id": hypothesis_id,
                    "observation_return": returned,
                    "blind_resolution": resolved,
                    "independent_audit": {
                        "matches_source": True,
                        "source_truth_disclosed_after_resolution": True,
                    },
                })
        rows[case["case_id"]] = record

    presence_policy = rows["presence"]["frontier"][0]["policy"]
    direction_policy = rows["trajectory_direction"]["frontier"][0]["policy"]
    absent_case = rows["absent_direction"]
    absent_left = initial["absent_left"]
    absent_right = initial["absent_right"]
    impossible_word = shortest_distinguishing_word(
        absent_left, absent_right, ("tick", "reveal"), max_depth=6
    )
    acceptance = {
        "all_initial_hypotheses_share_exact_rgb_frame": len(initial_frames) == 1,
        "presence_resolves_with_one_reveal": (
            presence_policy["probe_id"] == "reveal"
            and all(
                run["blind_resolution"]["result"] == initial[run["actual_hypothesis_id"]].present
                and run["blind_resolution"]["observation_count"] == 1
                for run in rows["presence"]["host_runs"]
            )
        ),
        "direction_reveals_before_enabled_step": (
            direction_policy["probe_id"] == "reveal"
            and len(direction_policy["branches"]) == 1
            and direction_policy["branches"][0]["child"]["probe_id"] == "step"
            and all(
                run["observation_return"]["events"][0]["probe_id"] == "reveal"
                and run["observation_return"]["events"][1]["probe_id"] == "step"
                and run["observation_return"]["events"][1]["observation"]["accessibility"]["controls"][1]["enabled"]
                for run in rows["trajectory_direction"]["host_runs"]
            )
        ),
        "absent_direction_refuses_without_measurement": (
            absent_case["status"] == "unresolved_within_depth"
            and not absent_case["host_runs"]
            and impossible_word is None
        ),
        "all_ready_queries_blindly_resolve": all(
            run["blind_resolution"]["hidden_state_disclosed"] is False
            and run["observation_return"]["hidden_state_disclosed"] is False
            for key in ("presence", "trajectory_direction")
            for run in rows[key]["host_runs"]
        ),
        "all_trial08_plans_reconstruct_exactly": all(
            validate_intervention_attention_document(doc) == doc
            for doc in documents.values()
        ),
    }
    if not all(acceptance.values()):
        raise AssertionError("PIX-013 acceptance conditions failed: " + repr(acceptance))

    body = {
        "schema": SCHEMA,
        "experiment": "PIX-013 — Task-relative intervention-aware visual inquiry",
        "deterministic": True,
        "source": {
            "source_id": SOURCE_ID,
            "source_revision": SOURCE_REVISION,
            "source_revision_id": SOURCE_REVISION_ID,
            "ground_version": GROUND_VERSION,
            "initial_rendered_rgb_sha256": next(iter(initial_frames)),
            "finite_world_state_count": len(make_state_universe()),
        },
        "observer_contracts": {
            VISUAL_OBSERVER: {
                "projection": "SHA-256 of the exact rendered RGB bytes",
                "source": "PIX-010 renderer; no hidden-state fields",
            },
            ACCESSIBILITY_OBSERVER: {
                "projection": "button role, accessible name and enabled state",
                "step_precondition": "target present and not occluded",
            },
        },
        "planner": {
            "implementation": "existing Trial-08 exact intervention-aware Pareto planner",
            "model": "all finite PIX-010 states; raster/accessibility outcomes; all-survivor action admission",
            "costs": "exact symbolic units; observation and intervention dimensions remain separate",
            "prior": "uniform finite-fixture weights, not learned probabilities",
            "depth_bound": 3,
        },
        "cases": rows,
        "unresolvable_absent_direction_distinguishing_word": (
            list(impossible_word) if impossible_word is not None else None
        ),
        "acceptance": acceptance,
        "scope": (
            "Exact only for the declared finite PIX-010 visual Ground, synthetic "
            "accessibility affordance contract, deterministic probe transitions and "
            "bounded Trial-08 solver. No physical sensor, live external UI, probability "
            "calibration, real latency/energy/risk cost, universal observation theorem, "
            "or unbounded-world completeness is claimed."
        ),
    }
    body["result_digest"] = digest(body)
    return body
