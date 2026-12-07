"""Independent DCP-001 report auditor.

This checker uses majority-count decomposition rather than the producer's
explicit enumeration of every observation-cell policy.
"""
from __future__ import annotations

import hashlib
import itertools
import json
from fractions import Fraction
from typing import Any

FORMAT = "in-formation.dcp001/0.1"
EXPECTED_STATES = list(range(16))
EXPECTED_ACTIONS = [0, 1]


def _fraction(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _feature(name: str, state: int):
    if name == "task_bit_1":
        return ((_bit(state, 1)),)
    if name == "pair_bits_2_3":
        return (_bit(state, 2), _bit(state, 3))
    raise ValueError("unknown DCP-001 probe")


def _bit(state: int, index: int) -> int:
    return (state >> index) & 1


def _digest(document: dict[str, Any]) -> str:
    body = {k: v for k, v in document.items() if k != "content_digest"}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(b"in-formation.dcp001.report.v1\x00" + raw).hexdigest()


def _groups(states: list[int], feature_name: str | None) -> list[tuple[list[int], tuple[Any, ...]]]:
    grouped: dict[tuple[Any, ...], list[int]] = {}
    for state in states:
        base = (_bit(state, 0),)
        key = base if feature_name is None else base + _feature(feature_name, state)
        grouped.setdefault(key, []).append(state)
    return [(grouped[key], key) for key in sorted(grouped)]


def _optimal_value_and_policy(groups, target_bit: int):
    # Since action choices for different observation cells do not interact,
    # the optimal policy takes the majority action independently in each cell.
    numerator = 0
    policy = []
    for states, _key in groups:
        n0 = sum(_bit(s, target_bit) == 0 for s in states)
        n1 = len(states) - n0
        action = 1 if n1 > n0 else 0
        numerator += max(n0, n1)
        policy.append({"states": states, "action": action})
    return Fraction(numerator, len(EXPECTED_STATES)), policy


def _pair_counts(probe_name: str, target_bit: int) -> dict[str, int]:
    separated = task_separated = task_remaining = 0
    for a, b in itertools.combinations(EXPECTED_STATES, 2):
        if _bit(a, 0) != _bit(b, 0):
            continue
        same_feature = _feature(probe_name, a) == _feature(probe_name, b)
        different_task = _bit(a, target_bit) != _bit(b, target_bit)
        if not same_feature:
            separated += 1
            task_separated += int(different_task)
        elif different_task:
            task_remaining += 1
    return {
        "all_pairs_separated": separated,
        "task_conflict_pairs_separated": task_separated,
        "task_conflict_pairs_remaining": task_remaining,
    }


def audit_report(document: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise ValueError("unsupported DCP-001 report")
    model = document.get("model")
    limits = document.get("limits")
    if not isinstance(model, dict) or not isinstance(limits, dict):
        raise ValueError("missing model or limits")
    target_bit = model.get("target_bit")
    if isinstance(target_bit, bool) or target_bit not in (1, 2):
        raise ValueError("invalid target bit")
    max_policies = limits.get("max_policies")
    if isinstance(max_policies, bool) or not isinstance(max_policies, int) or max_policies < 1:
        raise ValueError("invalid policy budget")
    if model.get("states") != EXPECTED_STATES or model.get("prior") != "uniform":
        raise ValueError("state domain or prior differs from the fixture")
    if model.get("actions") != EXPECTED_ACTIONS:
        raise ValueError("action set differs from the fixture")
    if model.get("baseline_observation") != "state bit 0":
        raise ValueError("baseline chart differs from the fixture")
    if model.get("intention") != f"choose action equal to state bit {target_bit}":
        raise ValueError("intention text differs from its target")
    if document.get("cost_model") != "positive declared symbolic units; not measured latency, energy, bandwidth, or money":
        raise ValueError("cost model label differs from the fixture")
    if limits.get("policy_class") != "stationary deterministic mapping from current observation cell to action":
        raise ValueError("policy class differs from the fixture")
    if limits.get("transition_model") != "one-decision classification/control fixture; no state transition is modeled":
        raise ValueError("transition scope differs from the fixture")

    base_groups = _groups(EXPECTED_STATES, None)
    base_policy_count = 2 ** len(base_groups)
    if base_policy_count > max_policies:
        raise ValueError("baseline exceeds declared policy cap")
    base_value, base_policy = _optimal_value_and_policy(base_groups, target_bit)
    expected_candidates = []
    costs = {"task_bit_1": 1, "pair_bits_2_3": 2}
    for name in sorted(costs):
        groups = _groups(EXPECTED_STATES, name)
        policy_count = 2 ** len(groups)
        if policy_count > max_policies:
            raise ValueError("candidate exceeds declared policy cap")
        value, policy = _optimal_value_and_policy(groups, target_bit)
        gain = value - base_value
        expected_candidates.append({
            "probe_id": name,
            "declared_cost_units": costs[name],
            "observation_cells": len(groups),
            "enumerated_policies": policy_count,
            "task_value": _fraction(value),
            "task_value_gain": _fraction(gain),
            "gain_per_declared_cost": _fraction(gain / costs[name]),
            "diagnostics": _pair_counts(name, target_bit),
            "optimal_policy": policy,
        })
    raw_winner = sorted(expected_candidates, key=lambda c: (-c["diagnostics"]["all_pairs_separated"], c["probe_id"]))[0]["probe_id"]
    task_winner = sorted(expected_candidates, key=lambda c: (
        -Fraction(c["gain_per_declared_cost"]["numerator"], c["gain_per_declared_cost"]["denominator"]),
        c["declared_cost_units"], c["probe_id"],
    ))[0]["probe_id"]
    expected = {
        "format": FORMAT,
        "model": model,
        "cost_model": document["cost_model"],
        "limits": limits,
        "baseline": {
            "observation_cells": len(base_groups),
            "enumerated_policies": base_policy_count,
            "task_value": _fraction(base_value),
            "optimal_policy": base_policy,
        },
        "candidates": expected_candidates,
        "selection": {
            "raw_disagreement_winner": raw_winner,
            "task_value_per_cost_winner": task_winner,
        },
    }
    expected["content_digest"] = _digest(expected)
    if document != expected:
        raise ValueError("report differs from independent majority-count reconstruction")
    return expected
