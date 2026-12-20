"""Deterministic virtual experiment for structural rank and consistency."""
from __future__ import annotations

import json
from pathlib import Path

from pixel_token_evidence import analyze_quantized_token_features
from structural_evidence import (
    analyze_constraints, analyze_filtration, channel_rank_profile,
    second_moment_report,
)


def run():
    duplicate = [[1.0, 0.0, 0.0]] * 8
    independent = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    correlated = [[1.0, 0.0, 0.0], [0.9, 0.1, 0.0], [0.8, 0.2, 0.0]]
    pairwise = [
        ([[1, 0], [0, 1]], [0, 0]),
        ([[1, 0], [1, 1]], [0, 1]),
        ([[0, 1], [1, 1]], [0, 1]),
    ]
    global_constraints = analyze_constraints(
        [[1, 0], [0, 1], [1, 1]], [0, 0, 1]
    )
    result = {
        "format": "vl-structural-evidence-virtual-experiment/0.1",
        "claim_boundary": "synthetic finite fixtures only; no real-world or theorem-level inference",
        "channel_comparison": {
            "duplicate": second_moment_report(duplicate).__dict__,
            "independent": second_moment_report(independent).__dict__,
            "correlated": second_moment_report(correlated).__dict__,
        },
        "filtration": {
            "width": (filtration := analyze_filtration([
                [1, 0, 0], [2, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1]
            ])).width,
            "prefix_ranks": filtration.prefix_ranks,
            "innovative_indices": filtration.innovative_indices,
            "innovation_witnesses": [
                {"row_index": index, "kernel_vector": [str(value) for value in vector]}
                for index, vector in filtration.innovation_witnesses
            ],
        },
        "pairwise_global_consistency": {
            "each_pair_consistent": all(analyze_constraints(a, b).consistent for a, b in pairwise),
            "combined_consistent": global_constraints.consistent,
            "coefficient_rank": global_constraints.coefficient_rank,
            "augmented_rank": global_constraints.augmented_rank,
        },
        "pixel_token_channels": analyze_quantized_token_features(
            [
                {"token_id": "frame-0", "features": {"edge": 1.0, "boundary": 2.0, "motion": 0.0}},
                {"token_id": "frame-1", "features": {"edge": 2.0, "boundary": 4.0, "motion": 1.0}},
                {"token_id": "frame-2", "features": {"edge": 3.0, "boundary": 6.0, "motion": 0.0}},
            ],
            ["edge", "boundary", "motion"], scale=100,
        ),
        "specialist_channel_cumulative_rank": channel_rank_profile([
            [[1, 0, 0], [0, 1, 0]],
            [[1, 1, 0], [0, 0, 1]],
            [[2, 0, 0]],
        ]),
    }
    assert result["channel_comparison"]["duplicate"]["participation_ratio"] == 1.0
    assert result["channel_comparison"]["independent"]["participation_ratio"] == 3.0
    assert result["pairwise_global_consistency"]["each_pair_consistent"]
    assert not result["pairwise_global_consistency"]["combined_consistent"]
    assert result["specialist_channel_cumulative_rank"] == (0, 2, 3, 3)
    assert result["pixel_token_channels"]["innovative_features"] == ["edge", "motion"]
    return result


if __name__ == "__main__":
    report = run()
    output = Path(__file__).with_name("results.json")
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
