"""DCP-001: exact finite test of task-relative chart disagreement.

The fixture has sixteen equally likely states, two available actions, a
baseline observation of bit 0, and an intention whose correct action is a
selected state bit. Candidate probes either reveal bit 1 or reveal bits 2 and
3 together. All calculations are exact and use only the Python standard lib.

This is a finite model experiment, not a sensor, authority, or performance
claim about an external system.
"""
from __future__ import annotations

import hashlib
import itertools
import json
from fractions import Fraction
from typing import Any, Callable

FORMAT = "in-formation.dcp001/0.1"
STATES = tuple(range(16))
ACTIONS = (0, 1)


def _bit(state: int, index: int) -> int:
    return (state >> index) & 1


def baseline_observation(state: int) -> tuple[int, ...]:
    return (_bit(state, 0),)


def candidate_features() -> dict[str, tuple[Callable[[int], Any], int]]:
    """Return candidate probes and declared symbolic costs."""
    return {
        "task_bit_1": (lambda s: (_bit(s, 1),), 1),
        "pair_bits_2_3": (lambda s: (_bit(s, 2), _bit(s, 3)), 2),
    }


def _fraction(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _digest(document: dict[str, Any]) -> str:
    body = {k: v for k, v in document.items() if k != "content_digest"}
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(b"in-formation.dcp001.report.v1\x00" + encoded).hexdigest()


def _cells(states: tuple[int, ...], features: tuple[Callable[[int], Any], ...]) -> list[list[int]]:
    groups: dict[str, list[int]] = {}
    for state in states:
        key = json.dumps([feature(state) for feature in features], separators=(",", ":"), sort_keys=True)
        groups.setdefault(key, []).append(state)
    return [groups[key] for key in sorted(groups)]


def _policy_value(cells: list[list[int]], target_bit: int, max_policies: int) -> tuple[Fraction, list[dict[str, Any]], int]:
    policy_count = len(ACTIONS) ** len(cells)
    if policy_count > max_policies:
        raise ValueError(f"policy enumeration requires {policy_count}, cap is {max_policies}")
    best = Fraction(-1, 1)
    best_policy: list[dict[str, Any]] | None = None
    denominator = len(STATES)
    # Deterministic tie-breaking: product order gives action 0 before action 1.
    for choices in itertools.product(ACTIONS, repeat=len(cells)):
        correct = sum(1 for group, action in zip(cells, choices) for state in group if action == _bit(state, target_bit))
        value = Fraction(correct, denominator)
        if value > best:
            best = value
            best_policy = [
                {"states": group, "action": action}
                for group, action in zip(cells, choices)
            ]
    assert best_policy is not None
    return best, best_policy, policy_count


def _pair_diagnostics(target_bit: int, probe: Callable[[int], Any]) -> dict[str, int]:
    total_split = 0
    task_split = 0
    remaining_task_conflicts = 0
    for left, right in itertools.combinations(STATES, 2):
        if baseline_observation(left) != baseline_observation(right):
            continue
        same_probe = probe(left) == probe(right)
        same_task_action = _bit(left, target_bit) == _bit(right, target_bit)
        if not same_probe:
            total_split += 1
            if not same_task_action:
                task_split += 1
        elif not same_task_action:
            remaining_task_conflicts += 1
    return {
        "all_pairs_separated": total_split,
        "task_conflict_pairs_separated": task_split,
        "task_conflict_pairs_remaining": remaining_task_conflicts,
    }


def build_report(*, target_bit: int = 1, max_policies: int = 100_000) -> dict[str, Any]:
    if isinstance(target_bit, bool) or target_bit not in (1, 2):
        raise ValueError("target_bit must be 1 or 2 for this experiment")
    if isinstance(max_policies, bool) or not isinstance(max_policies, int) or max_policies < 1:
        raise ValueError("max_policies must be a positive integer")

    base_cells = _cells(STATES, (baseline_observation,))
    base_value, base_policy, base_count = _policy_value(base_cells, target_bit, max_policies)
    candidates: list[dict[str, Any]] = []
    for name, (probe, declared_cost) in sorted(candidate_features().items()):
        if isinstance(declared_cost, bool) or not isinstance(declared_cost, int) or declared_cost <= 0:
            raise ValueError(f"invalid declared cost for {name}")
        cells = _cells(STATES, (baseline_observation, probe))
        value, policy, policy_count = _policy_value(cells, target_bit, max_policies)
        gain = value - base_value
        diagnostics = _pair_diagnostics(target_bit, probe)
        candidates.append({
            "probe_id": name,
            "declared_cost_units": declared_cost,
            "observation_cells": len(cells),
            "enumerated_policies": policy_count,
            "task_value": _fraction(value),
            "task_value_gain": _fraction(gain),
            "gain_per_declared_cost": _fraction(gain / declared_cost),
            "diagnostics": diagnostics,
            "optimal_policy": policy,
        })

    # Raw disagreement deliberately ignores task semantics and cost.
    raw_rank = sorted(candidates, key=lambda x: (-x["diagnostics"]["all_pairs_separated"], x["probe_id"]))
    task_rank = sorted(candidates, key=lambda x: (
        -Fraction(x["gain_per_declared_cost"]["numerator"], x["gain_per_declared_cost"]["denominator"]),
        x["declared_cost_units"],
        x["probe_id"],
    ))
    report: dict[str, Any] = {
        "format": FORMAT,
        "model": {
            "states": list(STATES),
            "prior": "uniform",
            "actions": list(ACTIONS),
            "baseline_observation": "state bit 0",
            "intention": f"choose action equal to state bit {target_bit}",
            "target_bit": target_bit,
        },
        "cost_model": "positive declared symbolic units; not measured latency, energy, bandwidth, or money",
        "limits": {
            "max_policies": max_policies,
            "policy_class": "stationary deterministic mapping from current observation cell to action",
            "transition_model": "one-decision classification/control fixture; no state transition is modeled",
        },
        "baseline": {
            "observation_cells": len(base_cells),
            "enumerated_policies": base_count,
            "task_value": _fraction(base_value),
            "optimal_policy": base_policy,
        },
        "candidates": candidates,
        "selection": {
            "raw_disagreement_winner": raw_rank[0]["probe_id"],
            "task_value_per_cost_winner": task_rank[0]["probe_id"],
        },
    }
    report["content_digest"] = _digest(report)
    return report


def validate_report(document: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct every field from the declared fixture and reject tampering."""
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise ValueError("unsupported DCP-001 report")
    target_bit = document.get("model", {}).get("target_bit")
    max_policies = document.get("limits", {}).get("max_policies")
    expected = build_report(target_bit=target_bit, max_policies=max_policies)
    if document != expected:
        raise ValueError("report differs from exact reconstruction")
    if document.get("content_digest") != _digest(document):
        raise ValueError("content digest mismatch")
    return expected
