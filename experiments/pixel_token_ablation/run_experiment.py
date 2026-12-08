#!/usr/bin/env python3
"""PIX-001 controlled ablations for grouping, channel factorization, and space.

Uses only the Python standard library. The predictor is an empirical count model,
not a neural network; this isolates conditional-information availability from
neural optimization and architecture effects.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Sequence

Pixel = tuple[int, int, int]
Raster = tuple[tuple[Pixel, ...], ...]
LEVELS = (0, 85, 170, 255)
ALPHA = 0.5


def make_pair_patterns() -> tuple[Raster, Raster]:
    """Two 8x8 rasters with equal histograms and equal 2x2 means."""
    h = w = 8
    black: Pixel = (0, 0, 0)
    white: Pixel = (255, 255, 255)

    def build(points: set[tuple[int, int]]) -> Raster:
        return tuple(
            tuple(white if (y, x) in points else black for x in range(w))
            for y in range(h)
        )

    return build({(0, 0), (0, 1)}), build({(0, 0), (1, 0)})


def raster_shape(raster: Raster) -> tuple[int, int]:
    if not raster or not raster[0]:
        raise ValueError("Raster must be non-empty")
    width = len(raster[0])
    if any(len(row) != width for row in raster):
        raise ValueError("Raster rows must have equal width")
    if any(len(pixel) != 3 or any(not 0 <= c <= 255 for c in pixel)
           for row in raster for pixel in row):
        raise ValueError("Expected RGB pixels with 8-bit channels")
    return len(raster), width


def encode_channels(raster: Raster) -> tuple[int, ...]:
    raster_shape(raster)
    return tuple(channel for row in raster for pixel in row for channel in pixel)


def decode_channels(values: Sequence[int], height: int, width: int) -> Raster:
    if len(values) != height * width * 3:
        raise ValueError("Channel stream length does not match raster shape")
    out = []
    i = 0
    for _y in range(height):
        row = []
        for _x in range(width):
            row.append((int(values[i]), int(values[i + 1]), int(values[i + 2])))
            i += 3
        out.append(tuple(row))
    return tuple(out)


def encode_pixels(raster: Raster) -> tuple[Pixel, ...]:
    raster_shape(raster)
    return tuple(pixel for row in raster for pixel in row)


def decode_pixels(values: Sequence[Pixel], height: int, width: int) -> Raster:
    if len(values) != height * width:
        raise ValueError("Pixel sequence length does not match raster shape")
    return tuple(tuple(values[y * width:(y + 1) * width]) for y in range(height))


def encode_exact_tiles(raster: Raster, tile_h: int = 2, tile_w: int = 2):
    height, width = raster_shape(raster)
    if height % tile_h or width % tile_w:
        raise ValueError("Raster dimensions must be divisible by tile dimensions")
    tiles = []
    for ty in range(0, height, tile_h):
        for tx in range(0, width, tile_w):
            samples = tuple(raster[y][x]
                            for y in range(ty, ty + tile_h)
                            for x in range(tx, tx + tile_w))
            tiles.append((ty // tile_h, tx // tile_w, samples))
    return tuple(tiles)


def decode_exact_tiles(tiles, height: int, width: int,
                       tile_h: int = 2, tile_w: int = 2) -> Raster:
    if height % tile_h or width % tile_w:
        raise ValueError("Raster dimensions must be divisible by tile dimensions")
    result: list[list[Pixel | None]] = [[None for _ in range(width)] for _ in range(height)]
    expected = (height // tile_h) * (width // tile_w)
    if len(tiles) != expected:
        raise ValueError("Tile count does not match raster shape")
    seen = set()
    for tile_y, tile_x, samples in tiles:
        key = (tile_y, tile_x)
        if key in seen or not (0 <= tile_y < height // tile_h and 0 <= tile_x < width // tile_w):
            raise ValueError("Duplicate or out-of-range tile address")
        seen.add(key)
        if len(samples) != tile_h * tile_w:
            raise ValueError("Tile sample count is invalid")
        i = 0
        for dy in range(tile_h):
            for dx in range(tile_w):
                result[tile_y * tile_h + dy][tile_x * tile_w + dx] = samples[i]
                i += 1
    if any(pixel is None for row in result for pixel in row):
        raise ValueError("Tile coverage is incomplete")
    return tuple(tuple(pixel for pixel in row if pixel is not None) for row in result)


def pixel_histogram(raster: Raster):
    counts = Counter(pixel for row in raster for pixel in row)
    return tuple(sorted((pixel, count) for pixel, count in counts.items()))


def tile_means(raster: Raster, tile_h: int = 2, tile_w: int = 2):
    height, width = raster_shape(raster)
    if height % tile_h or width % tile_w:
        raise ValueError("Raster dimensions must be divisible by tile dimensions")
    result = []
    for ty in range(0, height, tile_h):
        for tx in range(0, width, tile_w):
            values = [raster[y][x] for y in range(ty, ty + tile_h)
                      for x in range(tx, tx + tile_w)]
            mean = tuple(sum(pixel[c] for pixel in values) / len(values) for c in range(3))
            result.append((ty // tile_h, tx // tile_w, mean))
    return tuple(result)


def make_channel_corpora():
    """Balanced, deterministic four-level sources with and without correlation."""
    grayscale_train = [(v, v, v) for v in range(4) for _ in range(64)]
    grayscale_test = [(v, v, v) for v in range(4) for _ in range(32)]
    independent_train = [(r, g, b)
                         for r in range(4) for g in range(4) for b in range(4)
                         for _ in range(16)]
    independent_test = [(r, g, b)
                        for r in range(4) for g in range(4) for b in range(4)
                        for _ in range(8)]
    return ((grayscale_train, grayscale_test), (independent_train, independent_test))


def _nll_independent(train, test, alpha: float) -> float:
    counts = [Counter(sample[c] for sample in train) for c in range(3)]
    support = len(LEVELS)
    total = len(train)
    loss = 0.0
    for sample in test:
        for c, value in enumerate(sample):
            p = (counts[c][value] + alpha) / (total + alpha * support)
            loss -= math.log2(p)
    return loss / len(test)


def _nll_conditional_chain(train, test, alpha: float) -> float:
    r_counts = Counter(r for r, _g, _b in train)
    rg_counts = Counter((r, g) for r, g, _b in train)
    rgb_counts = Counter(train)
    support = len(LEVELS)
    total = len(train)
    loss = 0.0
    for r, g, b in test:
        p_r = (r_counts[r] + alpha) / (total + alpha * support)
        p_g_given_r = (rg_counts[(r, g)] + alpha) / (r_counts[r] + alpha * support)
        p_b_given_rg = (rgb_counts[(r, g, b)] + alpha) / (rg_counts[(r, g)] + alpha * support)
        loss -= math.log2(p_r) + math.log2(p_g_given_r) + math.log2(p_b_given_rg)
    return loss / len(test)


def channel_factorization_results():
    cases = {}
    for name, (train, test) in zip(("correlated_grayscale", "independent_channels"),
                                   make_channel_corpora()):
        independent = _nll_independent(train, test, ALPHA)
        conditional = _nll_conditional_chain(train, test, ALPHA)
        cases[name] = {
            "train_samples": len(train),
            "test_samples": len(test),
            "alphabet_per_channel": list(LEVELS),
            "independent_bits_per_rgb_sample": independent,
            "conditional_chain_bits_per_rgb_sample": conditional,
            "conditional_advantage_bits_per_sample": independent - conditional,
        }
    return cases


def spatial_results():
    horizontal, vertical = make_pair_patterns()
    same_histogram = pixel_histogram(horizontal) == pixel_histogram(vertical)
    same_tile_means = tile_means(horizontal) == tile_means(vertical)
    same_exact_pixels = encode_pixels(horizontal) == encode_pixels(vertical)
    same_exact_tiles = encode_exact_tiles(horizontal) == encode_exact_tiles(vertical)
    coarse_presence = lambda r: any(pixel != (0, 0, 0) for row in r for pixel in row)
    orientation = lambda r: "horizontal" if r[0][1] == (255, 255, 255) else "vertical"
    presence_same = coarse_presence(horizontal) == coarse_presence(vertical)
    orientation_same = orientation(horizontal) == orientation(vertical)

    def sufficient(representation_equal: bool, answer_equal: bool) -> bool:
        # On this finite two-case challenge, equal representations must not
        # collapse cases that have different answers.
        return (not representation_equal) or answer_equal

    presence_sufficiency = {
        "pixel_histogram": sufficient(same_histogram, presence_same),
        "2x2_tile_means": sufficient(same_tile_means, presence_same),
        "exact_pixel_sequence": sufficient(same_exact_pixels, presence_same),
        "addressed_exact_tiles": sufficient(same_exact_tiles, presence_same),
    }
    orientation_sufficiency = {
        "pixel_histogram": sufficient(same_histogram, orientation_same),
        "2x2_tile_means": sufficient(same_tile_means, orientation_same),
        "exact_pixel_sequence": sufficient(same_exact_pixels, orientation_same),
        "addressed_exact_tiles": sufficient(same_exact_tiles, orientation_same),
    }
    return {
        "shape": [8, 8],
        "foreground_samples_per_case": 2,
        "histograms_equal": same_histogram,
        "2x2_tile_means_equal": same_tile_means,
        "exact_pixel_sequences_equal": same_exact_pixels,
        "exact_tile_encodings_equal": same_exact_tiles,
        "coarse_presence_intention": {
            "horizontal_result": coarse_presence(horizontal),
            "vertical_result": coarse_presence(vertical),
            "same_answer": presence_same,
            "sufficient_representations_on_this_two_case_challenge": presence_sufficiency,
        },
        "orientation_intention": {
            "horizontal_result": orientation(horizontal),
            "vertical_result": orientation(vertical),
            "histogram_sufficient": sufficient(same_histogram, orientation_same),
            "pooled_tile_means_sufficient": sufficient(same_tile_means, orientation_same),
            "exact_pixel_sequence_distinguishes": not same_exact_pixels,
            "exact_tiles_distinguish": not same_exact_tiles,
            "sufficient_representations_on_this_two_case_challenge": orientation_sufficiency,
        },
    }


def run() -> dict:
    horizontal, _vertical = make_pair_patterns()
    height, width = raster_shape(horizontal)
    source_bits = height * width * 3 * 8

    channels = encode_channels(horizontal)
    pixels = encode_pixels(horizontal)
    tiles = encode_exact_tiles(horizontal)
    assert decode_channels(channels, height, width) == horizontal
    assert decode_pixels(pixels, height, width) == horizontal
    assert decode_exact_tiles(tiles, height, width) == horizontal

    grouping = {
        "source_shape": [height, width],
        "source_payload_bits_excluding_address_metadata": source_bits,
        "encodings": [
            {"name": "scalar_channel_sequence", "token_count": len(channels),
             "lossless": True, "round_trip_verified": True, "payload_bits": source_bits},
            {"name": "rgb_pixel_triplets", "token_count": len(pixels),
             "lossless": True, "round_trip_verified": True, "payload_bits": source_bits},
            {"name": "addressed_exact_2x2_tiles", "token_count": len(tiles),
             "lossless": True, "round_trip_verified": True, "payload_bits": source_bits},
            {"name": "2x2_tile_channel_means", "token_count": len(tile_means(horizontal)),
             "lossless": False, "round_trip_verified": False, "payload_bits": None},
            {"name": "pixel_histogram", "token_count": len(pixel_histogram(horizontal)),
             "lossless": False, "round_trip_verified": False, "payload_bits": None},
        ],
        "interpretation": (
            "Exact groupings reduce sequence positions while retaining the same sample payload. "
            "The count excludes shape, coordinate, and serialization metadata. Pooled summaries "
            "have no exact reconstruction guarantee."
        ),
    }

    return {
        "experiment": "PIX-001 grouping, channel-factorization, and spatial-structure ablation",
        "version": "0.1.0",
        "deterministic": True,
        "dependencies": "Python standard library only",
        "grouping": grouping,
        "channel_factorization": {
            "predictor": "empirical categorical counts with symmetric Laplace smoothing",
            "smoothing_alpha": ALPHA,
            "factorizations": {
                "independent": "P(R) P(G) P(B)",
                "conditional_chain": "P(R) P(G|R) P(B|R,G)",
            },
            "cases": channel_factorization_results(),
            "interpretation": (
                "This tests whether within-sample channel dependence is available to the "
                "prediction factorization. It is not a neural-training or architecture benchmark."
            ),
        },
        "spatial_structure": spatial_results(),
        "limitations": [
            "Synthetic 8x8, 8-bit RGB rasters; no real image corpus.",
            "The conditional predictor is a transparent empirical count model, not a Transformer.",
            "Sequence token counts omit coordinate, framing, and transport overhead.",
            "The measured tasks are deliberately simple sufficiency counterexamples, not general visual understanding.",
            "No V.I.P geometric operator or Structural-Vision patch encoder is evaluated here.",
        ],
    }


def main() -> None:
    result = run()
    output = Path(__file__).with_name("results.json")
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
