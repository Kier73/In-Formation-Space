"""Rank-aware analysis of quantized pixel-token feature channels.

Pixel features are commonly floating measurements. This adapter makes the
quantization explicit before applying exact rational rank. Results are exact
for the quantized feature matrix, not for the unquantized visual signal.
"""
from __future__ import annotations

import math
from typing import Mapping, Sequence

from structural_evidence import analyze_filtration, second_moment_report


def analyze_quantized_token_features(
    tokens: Sequence[Mapping], feature_names: Sequence[str], *, scale: int = 1_000_000,
) -> dict:
    if not isinstance(tokens, (list, tuple)) or not tokens:
        raise ValueError("tokens must be a non-empty sequence")
    if not isinstance(feature_names, (list, tuple)) or not feature_names:
        raise ValueError("feature_names must be a non-empty sequence")
    if type(scale) is not int or scale < 1:
        raise ValueError("scale must be a positive integer")
    names = list(feature_names)
    if any(not isinstance(name, str) or not name for name in names) or len(set(names)) != len(names):
        raise ValueError("feature_names must be unique non-empty strings")

    token_ids = []
    columns = [[] for _ in names]
    for index, token in enumerate(tokens):
        if not isinstance(token, Mapping) or not isinstance(token.get("features"), Mapping):
            raise ValueError("each token must contain a features mapping")
        token_id = token.get("token_id", str(index))
        if not isinstance(token_id, str) or not token_id:
            raise ValueError("token_id must be non-empty text")
        token_ids.append(token_id)
        for column, name in zip(columns, names):
            value = token["features"].get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ValueError(f"feature {name!r} must be a finite real number")
            column.append(int(round(float(value) * scale)))

    filtration = analyze_filtration(columns)
    moments = second_moment_report(columns)
    innovative = set(filtration.innovative_indices)
    return {
        "scope": "exact rank of explicitly quantized feature channels over these tokens only",
        "token_ids": token_ids,
        "feature_names": names,
        "quantization_scale": scale,
        "exact_quantized_feature_rank": filtration.prefix_ranks[-1],
        "innovative_features": [names[i] for i in filtration.innovative_indices],
        "redundant_features": [names[i] for i in range(len(names)) if i not in innovative],
        "rank_after_each_feature": list(filtration.prefix_ranks),
        "innovation_witnesses": [
            {
                "feature": names[index],
                "token_combination": [str(value) for value in vector],
            }
            for index, vector in filtration.innovation_witnesses
        ],
        "participation_ratio": moments.participation_ratio,
        "participation_ratio_interpretation": moments.interpretation,
    }
