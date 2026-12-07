"""Independent DCP-002 auditor using direct equivalence-class checks.

This module deliberately does not import the producer. It reconstructs the
finite Ground, transition table, task functions, partitions and witnesses
from its own small definitions.
"""
from __future__ import annotations

import hashlib
import itertools
import json
from typing import Any

FORMAT = "in-formation.dcp002/0.1"
DOMAIN = list(itertools.product((0, 1), repeat=3))
MOVES = ("advance", "toggle_phase")
TASKS = ("current_x", "next_x", "mixed_next")


def _out(s, action):
    x, p, r = s
    if action == "advance":
        return (x ^ p, p, r)
    if action == "toggle_phase":
        return (x, p ^ 1, r)
    raise ValueError("invalid action")


def _target(s, task):
    x, p, r = s
    return {"current_x": x, "next_x": x ^ p, "mixed_next": x ^ p ^ r}[task]


def _read(s, name):
    x, p, r = s
    return {
        "A": (x,), "B": (p,), "C": (r,), "AB": (x, p),
        "ABC": (x, p, r), "D_AB": (x ^ p,), "M_ABC": (x ^ p ^ r,),
        "A_C": (x, r), "WRONG_XOR": (x ^ r,),
    }[name]


def _obs_key(s, names):
    return tuple(v for name in names for v in _read(s, name))


def _factor_counterexample(names, task):
    groups = {}
    for state in DOMAIN:
        groups.setdefault(_obs_key(state, names), []).append(state)
    for key, group in groups.items():
        values = {_target(state, task) for state in group}
        if len(values) > 1:
            a = next(state for state in group if _target(state, task) == min(values))
            b = next(state for state in group if _target(state, task) == max(values))
            return {
                "left_state": list(a), "right_state": list(b),
                "shared_observation": list(key),
                "left_required_result": _target(a, task),
                "right_required_result": _target(b, task),
            }
    return None


def _congruence_counterexample(name):
    # Compare every pair in every observation fiber, not merely one representative.
    for a, b in itertools.combinations(DOMAIN, 2):
        if _read(a, name) != _read(b, name):
            continue
        for action in MOVES:
            sa, sb = _out(a, action), _out(b, action)
            if _read(sa, name) != _read(sb, name):
                return {
                    "left_state": list(a), "right_state": list(b),
                    "shared_observation": list(_read(a, name)), "action": action,
                    "left_successor": list(sa), "right_successor": list(sb),
                    "left_successor_observation": list(_read(sa, name)),
                    "right_successor_observation": list(_read(sb, name)),
                }
    return None


def _partition(name):
    groups = {}
    for state in DOMAIN:
        groups.setdefault(_read(state, name), []).append(list(state))
    return [groups[k] for k in sorted(groups)]


def _joint_partition(names):
    groups = {}
    for state in DOMAIN:
        groups.setdefault(_obs_key(state, names), []).append(list(state))
    return [groups[k] for k in sorted(groups)]


def _derived_adds_no_distinctions(source_name, derived_name):
    # A derived output may merge source classes, but cannot split a class
    # whose complete inputs are identical.
    for a, b in itertools.combinations(DOMAIN, 2):
        if _read(a, source_name) == _read(b, source_name) and _read(a, derived_name) != _read(b, derived_name):
            return False
    return True


def _digest(doc):
    body = {k: v for k, v in doc.items() if k != "content_digest"}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(b"in-formation.dcp002.report.v1\x00" + raw).hexdigest()


def _plan(task):
    offers = {"B": 1, "C": 1}
    options = []
    for n in range(3):
        for picks in itertools.combinations(("B", "C"), n):
            names = ("A",) + picks
            witness = _factor_counterexample(names, task)
            options.append({
                "selected_offers": list(picks),
                "declared_cost_units": sum(offers[p] for p in picks),
                "sufficient": witness is None,
                "counterexample": witness,
                "observation_cell_count": len(_joint_partition(names)),
            })
    feasible = [o for o in options if o["sufficient"]]
    chosen = min(feasible, key=lambda z: (z["declared_cost_units"], len(z["selected_offers"]), z["selected_offers"])) if feasible else None
    return {"candidates": options, "selected": chosen}


def audit_report(doc: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError("unsupported DCP-002 report")
    if doc.get("ground", {}).get("states") != [list(x) for x in DOMAIN]:
        raise ValueError("wrong state universe")
    if doc.get("ground", {}).get("actions") != list(MOVES):
        raise ValueError("wrong action set")
    expected_profiles = {}
    ids = ("A", "B", "C", "AB", "ABC", "D_AB", "M_ABC", "A_C", "WRONG_XOR")
    for name in ids:
        expected_profiles[name] = {
            "partition": _partition(name), "cell_count": len(_partition(name)),
            "task_sufficiency": {task: _factor_counterexample((name,), task) is None for task in TASKS},
            "task_counterexamples": {task: _factor_counterexample((name,), task) for task in TASKS},
            "transition_congruent": _congruence_counterexample(name) is None,
            "transition_counterexample": _congruence_counterexample(name),
        }
    if doc.get("observer_profiles") != expected_profiles:
        raise ValueError("observer profile or witness mismatch")

    expected_plans = {task: _plan(task) for task in TASKS}
    expected_intentions = {
        "current_x": {"result": "x", "plans": expected_plans["current_x"]},
        "next_x": {"result": "x XOR p after one advance", "plans": expected_plans["next_x"]},
        "mixed_next": {"result": "x XOR p XOR r", "plans": expected_plans["mixed_next"]},
    }
    if doc.get("intentions") != expected_intentions:
        raise ValueError("measurement selection, cost, or sufficiency mismatch")

    checks = {
        "D_AB_equals_next_x_for_all_states": all(_read(s, "D_AB")[0] == _target(s, "next_x") for s in DOMAIN),
        "M_ABC_equals_mixed_next_for_all_states": all(_read(s, "M_ABC")[0] == _target(s, "mixed_next") for s in DOMAIN),
        "xor_associativity_holds_for_all_states": all((s[0] ^ s[1]) ^ s[2] == s[0] ^ (s[1] ^ s[2]) for s in DOMAIN),
        "derived_D_adds_no_distinctions_beyond_AB": _derived_adds_no_distinctions("AB", "D_AB"),
        "derived_M_adds_no_distinctions_beyond_ABC": _derived_adds_no_distinctions("ABC", "M_ABC"),
        "wrong_xor_is_not_sufficient_for_next_x": _factor_counterexample(("WRONG_XOR",), "next_x") is not None,
    }
    if doc.get("composition_checks") != checks:
        raise ValueError("composition law or negative-control claim mismatch")
    if doc.get("content_digest") != _digest(doc):
        raise ValueError("content digest mismatch")
    return {"valid": True, "scope": "all 8 states x 2 actions x supplied observer/task contracts", "checked_observers": len(ids), "checked_intentions": len(TASKS)}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("report", nargs="?", default="results.json")
    args = parser.parse_args()
    with open(args.report, "r", encoding="utf-8") as f:
        result = audit_report(json.load(f))
    print(json.dumps(result, sort_keys=True))

