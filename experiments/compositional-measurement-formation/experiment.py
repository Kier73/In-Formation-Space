"""DCP-002: compositional procedural measurement formation.

An exact finite experiment over S = {0,1}^3. The model separates:
- source observations (x, p, r),
- task outputs that can be composed from observations,
- observation sufficiency for one intention, and
- transition congruence for reusable navigation.

The experiment is a finite contract check, not a claim about an external
sensor, host, or unrestricted system.
"""
from __future__ import annotations

import hashlib
import itertools
import json
from typing import Any

FORMAT = "in-formation.dcp002/0.1"
STATES = tuple(itertools.product((0, 1), repeat=3))
ACTIONS = ("advance", "toggle_phase")
INTENTIONS = ("current_x", "next_x", "mixed_next")
OFFERS = {"B": 1, "C": 1}


def transition(state: tuple[int, int, int], action: str) -> tuple[int, int, int]:
    x, p, r = state
    if action == "advance":
        return (x ^ p, p, r)
    if action == "toggle_phase":
        return (x, p ^ 1, r)
    raise ValueError(f"unknown action: {action}")


def task_value(state: tuple[int, int, int], intention: str) -> int:
    x, p, r = state
    if intention == "current_x":
        return x
    if intention == "next_x":
        return x ^ p
    if intention == "mixed_next":
        return x ^ p ^ r
    raise ValueError(f"unknown intention: {intention}")


def observe(state: tuple[int, int, int], observer: str) -> tuple[int, ...]:
    x, p, r = state
    if observer == "A":
        return (x,)
    if observer == "B":
        return (p,)
    if observer == "C":
        return (r,)
    if observer == "AB":
        return (x, p)
    if observer == "ABC":
        return (x, p, r)
    if observer == "D_AB":
        return (x ^ p,)
    if observer == "M_ABC":
        return (x ^ p ^ r,)
    if observer == "A_C":
        return (x, r)
    if observer == "WRONG_XOR":
        return (x ^ r,)
    raise ValueError(f"unknown observer: {observer}")


def _canonical_digest(document: dict[str, Any]) -> str:
    payload = {k: v for k, v in document.items() if k != "content_digest"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(b"in-formation.dcp002.report.v1\x00" + encoded).hexdigest()


def _partition(observer: str) -> list[list[list[int]]]:
    buckets: dict[tuple[int, ...], list[list[int]]] = {}
    for state in STATES:
        buckets.setdefault(observe(state, observer), []).append(list(state))
    return [buckets[key] for key in sorted(buckets)]


def _joint_partition(observers: tuple[str, ...]) -> list[list[list[int]]]:
    buckets: dict[tuple[int, ...], list[list[int]]] = {}
    for state in STATES:
        key = tuple(v for name in observers for v in observe(state, name))
        buckets.setdefault(key, []).append(list(state))
    return [buckets[key] for key in sorted(buckets)]


def _sufficiency_witness(observers: tuple[str, ...], intention: str) -> dict[str, Any] | None:
    for left, right in itertools.combinations(STATES, 2):
        key_left = tuple(v for name in observers for v in observe(left, name))
        key_right = tuple(v for name in observers for v in observe(right, name))
        if key_left == key_right and task_value(left, intention) != task_value(right, intention):
            return {
                "left_state": list(left), "right_state": list(right),
                "shared_observation": list(key_left),
                "left_required_result": task_value(left, intention),
                "right_required_result": task_value(right, intention),
            }
    return None


def _congruence_witness(observer: str) -> dict[str, Any] | None:
    for left, right in itertools.combinations(STATES, 2):
        if observe(left, observer) != observe(right, observer):
            continue
        for action in ACTIONS:
            ls, rs = transition(left, action), transition(right, action)
            if observe(ls, observer) != observe(rs, observer):
                return {
                    "left_state": list(left), "right_state": list(right),
                    "shared_observation": list(observe(left, observer)),
                    "action": action,
                    "left_successor": list(ls), "right_successor": list(rs),
                    "left_successor_observation": list(observe(ls, observer)),
                    "right_successor_observation": list(observe(rs, observer)),
                }
    return None


def _derived_adds_no_distinctions(source_observer: str, derived_observer: str) -> bool:
    # If source observations agree, a deterministic derived coordinate must agree.
    # The derived partition may be coarser; equality of partitions is not required.
    for a, b in itertools.combinations(STATES, 2):
        if observe(a, source_observer) == observe(b, source_observer) and observe(a, derived_observer) != observe(b, derived_observer):
            return False
    return True


def _select_measurements(intention: str, base: tuple[str, ...] = ("A",)) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    names = tuple(sorted(OFFERS))
    for n in range(len(names) + 1):
        for subset in itertools.combinations(names, n):
            selected = tuple(subset)
            observer_roles = base + selected
            witness = _sufficiency_witness(observer_roles, intention)
            candidates.append({
                "selected_offers": list(selected),
                "declared_cost_units": sum(OFFERS[x] for x in selected),
                "sufficient": witness is None,
                "counterexample": witness,
                "observation_cell_count": len(_joint_partition(observer_roles)),
            })
    feasible = [c for c in candidates if c["sufficient"]]
    winner = min(feasible, key=lambda c: (c["declared_cost_units"], len(c["selected_offers"]), c["selected_offers"])) if feasible else None
    return {"candidates": candidates, "selected": winner}


def build_report() -> dict[str, Any]:
    observer_ids = ("A", "B", "C", "AB", "ABC", "D_AB", "M_ABC", "A_C", "WRONG_XOR")
    profiles: dict[str, Any] = {}
    for observer in observer_ids:
        profiles[observer] = {
            "partition": _partition(observer),
            "cell_count": len(_partition(observer)),
            "task_sufficiency": {name: _sufficiency_witness((observer,), name) is None for name in INTENTIONS},
            "task_counterexamples": {name: _sufficiency_witness((observer,), name) for name in INTENTIONS},
            "transition_congruent": _congruence_witness(observer) is None,
            "transition_counterexample": _congruence_witness(observer),
        }

    plans = {name: _select_measurements(name) for name in INTENTIONS}
    composition_checks = {
        "D_AB_equals_next_x_for_all_states": all(observe(s, "D_AB")[0] == task_value(s, "next_x") for s in STATES),
        "M_ABC_equals_mixed_next_for_all_states": all(observe(s, "M_ABC")[0] == task_value(s, "mixed_next") for s in STATES),
        "xor_associativity_holds_for_all_states": all(
            ((s[0] ^ s[1]) ^ s[2]) == (s[0] ^ (s[1] ^ s[2])) for s in STATES
        ),
        "derived_D_adds_no_distinctions_beyond_AB": _derived_adds_no_distinctions("AB", "D_AB"),
        "derived_M_adds_no_distinctions_beyond_ABC": _derived_adds_no_distinctions("ABC", "M_ABC"),
        "wrong_xor_is_not_sufficient_for_next_x": _sufficiency_witness(("WRONG_XOR",), "next_x") is not None,
    }

    report: dict[str, Any] = {
        "format": FORMAT,
        "scope": "exact enumeration over the supplied closed finite Ground S={0,1}^3 and two total actions",
        "ground": {
            "version": "dcp002.ground.v1",
            "states": [list(s) for s in STATES],
            "state_coordinates": ["x", "p", "r"],
            "actions": list(ACTIONS),
            "transitions": {
                "advance": "(x,p,r) -> (x XOR p,p,r)",
                "toggle_phase": "(x,p,r) -> (x,p XOR 1,r)",
            },
            "enabled_actions": "all declared actions enabled in every state",
        },
        "roles": {
            "intention": "declares one requested result function over the pinned Ground",
            "ground_authority": "defines the finite state domain and total transition contract for this fixture",
            "measurement_provider": "offers a named projection and declared symbolic cost",
            "observer": "maps a Ground state to a typed finite value",
            "composer": "combines observed values using a declared deterministic operator",
            "verifier": "checks task factoring, composition identities and transition congruence",
            "receiver": "admits only results satisfying the selected intention's proof obligations",
        },
        "source_observers": {
            "A": {"projection": "x", "cost_units": 0, "role": "current observation"},
            "B": {"projection": "p", "cost_units": OFFERS["B"], "role": "candidate measurement"},
            "C": {"projection": "r", "cost_units": OFFERS["C"], "role": "candidate measurement"},
        },
        "intentions": {
            "current_x": {"result": "x", "plans": plans["current_x"]},
            "next_x": {"result": "x XOR p after one advance", "plans": plans["next_x"]},
            "mixed_next": {"result": "x XOR p XOR r", "plans": plans["mixed_next"]},
        },
        "observer_profiles": profiles,
        "compositions": {
            "D_AB": {"expression": "A XOR B", "input_observers": ["A", "B"], "output_observer": "D_AB", "intention": "next_x"},
            "M_ABC": {"expression": "(A XOR B) XOR C", "input_observers": ["A", "B", "C"], "output_observer": "M_ABC", "intention": "mixed_next"},
            "alternate_M_ABC": {"expression": "A XOR (B XOR C)", "output_observer": "M_ABC", "same_result_for_all_states": composition_checks["xor_associativity_holds_for_all_states"]},
        },
        "composition_checks": composition_checks,
        "admission_decisions": {
            "A_for_current_x": {"admit_for_requested_task": True, "admit_as_general_transition_state": False, "reason": "task-sufficient for current_x but not transition-congruent"},
            "D_AB_for_next_x": {"admit_for_requested_task": True, "admit_as_general_transition_state": False, "reason": "exactly computes next_x but is not transition-congruent"},
            "AB_for_navigation": {"admit_for_requested_task": True, "admit_as_general_transition_state": True, "reason": "joint (x,p) observer is transition-congruent for the declared actions"},
            "M_ABC_for_mixed_next": {"admit_for_requested_task": True, "admit_as_general_transition_state": False, "reason": "exactly computes mixed_next but is not transition-congruent"},
        },
        "interpretation": {
            "information_novelty": "a source measurement that refines the current observation partition",
            "derived_coordinate": "a new task-aligned output computed from already acquired observations; it adds no source distinctions beyond its inputs",
            "operational_novelty": "a previously unavailable intention result made computable by an admitted measurement/composition chain",
            "non_equivalence": "task sufficiency does not imply transition congruence",
        },
        "limits": [
            "all states, actions, source projections and offer costs are supplied by the fixture",
            "declared costs are symbolic units, not measured latency, bandwidth, energy or money",
            "observer offers are local fixture capabilities, not authenticated physical providers",
            "no stochasticity, partial actions, asynchronous evidence, remote I/O or crash recovery is modeled",
            "results are exhaustive only over this finite Ground and these two actions",
        ],
    }
    report["content_digest"] = _canonical_digest(report)
    return report


def validate_report(document: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise ValueError("unsupported DCP-002 report")
    expected = build_report()
    if document != expected:
        raise ValueError("report differs from exact DCP-002 reconstruction")
    if document.get("content_digest") != _canonical_digest(document):
        raise ValueError("content digest mismatch")
    return expected


if __name__ == "__main__":
    print(json.dumps(build_report(), indent=2, sort_keys=True))

