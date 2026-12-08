#!/usr/bin/env python3
"""Matched-backbone PyTorch ablation: independent vs conditional RGB heads.

Optional second stage for PIX-001. Requires PyTorch. It uses the same causal
Transformer backbone, training samples, minibatch schedule, optimizer, and seeds.
The conditional model teacher-forces R when predicting G and R,G when predicting B.
"""
from __future__ import annotations

import json
import math
import platform
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F

SEEDS = (7, 17, 27)
STEPS = 500
BATCH = 32
LEARNING_RATE = 0.003
SEQUENCE_LENGTH = 16
HIDDEN = 32
LAYERS = 1
HEADS = 4
INTERMEDIATE = 64
CHANNEL_EMBEDDING = 2
ALPHABET = 4


class CausalBlock(nn.Module):
    def __init__(self):
        super().__init__()
        self.norm1 = nn.LayerNorm(HIDDEN)
        self.attention = nn.MultiheadAttention(
            HIDDEN, HEADS, dropout=0.0, batch_first=True
        )
        self.norm2 = nn.LayerNorm(HIDDEN)
        self.feed_forward = nn.Sequential(
            nn.Linear(HIDDEN, INTERMEDIATE),
            nn.GELU(),
            nn.Linear(INTERMEDIATE, HIDDEN),
        )

    def forward(self, x, mask):
        normalized = self.norm1(x)
        attended, _ = self.attention(
            normalized, normalized, normalized, attn_mask=mask, need_weights=False
        )
        x = x + attended
        return x + self.feed_forward(self.norm2(x))


class PixelBackbone(nn.Module):
    def __init__(self):
        super().__init__()
        self.input_projection = nn.Linear(3, HIDDEN)
        self.position = nn.Embedding(SEQUENCE_LENGTH, HIDDEN)
        self.blocks = nn.ModuleList(CausalBlock() for _ in range(LAYERS))
        self.norm = nn.LayerNorm(HIDDEN)

    def encode(self, pixel_values):
        _batch, length, channels = pixel_values.shape
        if channels != 3 or length != SEQUENCE_LENGTH:
            raise ValueError("Expected [batch, 16, 3] context pixels")
        x = self.input_projection(pixel_values.float() / (ALPHABET - 1) * 2 - 1)
        positions = torch.arange(length, device=pixel_values.device)
        x = x + self.position(positions)[None]
        mask = torch.triu(
            torch.ones(length, length, device=x.device, dtype=torch.bool), diagonal=1
        )
        for block in self.blocks:
            x = block(x, mask)
        return self.norm(x)


class IndependentRGB(nn.Module):
    """Pixel-like output: three independent categorical channel heads."""
    def __init__(self):
        super().__init__()
        self.backbone = PixelBackbone()
        self.heads = nn.ModuleList(nn.Linear(HIDDEN, ALPHABET) for _ in range(3))

    def forward(self, pixel_values, targets=None):
        state = self.backbone.encode(pixel_values)
        return torch.stack([head(state) for head in self.heads], dim=2)


class ConditionalRGB(nn.Module):
    """Factorization P(R) P(G|R) P(B|R,G), using teacher-forced channels."""
    def __init__(self):
        super().__init__()
        self.backbone = PixelBackbone()
        self.channel_embedding = nn.Embedding(ALPHABET, CHANNEL_EMBEDDING)
        self.red_head = nn.Linear(HIDDEN, ALPHABET)
        self.green_head = nn.Linear(HIDDEN + CHANNEL_EMBEDDING, ALPHABET)
        self.blue_head = nn.Linear(HIDDEN + 2 * CHANNEL_EMBEDDING, ALPHABET)

    def forward(self, pixel_values, targets=None):
        if targets is None:
            raise ValueError("Conditional training/evaluation requires teacher-forced RGB targets")
        state = self.backbone.encode(pixel_values)
        red = targets[..., 0].long()
        green = targets[..., 1].long()
        red_embedding = self.channel_embedding(red)
        green_embedding = self.channel_embedding(green)
        red_logits = self.red_head(state)
        green_logits = self.green_head(torch.cat((state, red_embedding), dim=-1))
        blue_logits = self.blue_head(
            torch.cat((state, red_embedding, green_embedding), dim=-1)
        )
        return torch.stack((red_logits, green_logits, blue_logits), dim=2)


def build_data(kind: str, count: int, seed: int):
    generator = torch.Generator().manual_seed(seed)
    if kind == "correlated_grayscale":
        values = torch.randint(ALPHABET, (count, SEQUENCE_LENGTH + 1, 1), generator=generator)
        return values.expand(-1, -1, 3).clone()
    if kind == "independent_channels":
        return torch.randint(
            ALPHABET, (count, SEQUENCE_LENGTH + 1, 3), generator=generator
        )
    raise ValueError(f"Unknown source kind: {kind}")


def bits_per_rgb_sample(model, rows):
    model.eval()
    with torch.no_grad():
        context = rows[:, :-1]
        targets = rows[:, 1:]
        logits = model(context.float(), targets)
        total_nats = F.cross_entropy(
            logits.reshape(-1, ALPHABET), targets.long().reshape(-1), reduction="sum"
        )
    return float(total_nats / (len(rows) * SEQUENCE_LENGTH * math.log(2)))


def train_one(model, train_rows, test_rows, batch_indices):
    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE)
    initial = bits_per_rgb_sample(model, test_rows)
    for indices in batch_indices:
        model.train()
        batch = train_rows[indices]
        optimizer.zero_grad(set_to_none=True)
        context = batch[:, :-1]
        targets = batch[:, 1:]
        logits = model(context.float(), targets)
        loss = F.cross_entropy(logits.reshape(-1, ALPHABET), targets.long().reshape(-1))
        loss.backward()
        optimizer.step()
    final = bits_per_rgb_sample(model, test_rows)
    return {"initial_bits_per_rgb_sample": initial, "final_bits_per_rgb_sample": final}


def run():
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    results = {
        "experiment": "PIX-001 matched-backbone conditional RGB channel ablation",
        "version": "0.1.0",
        "seed_set": list(SEEDS),
        "steps": STEPS,
        "batch_size": BATCH,
        "learning_rate": LEARNING_RATE,
        "context_length_pixels": SEQUENCE_LENGTH,
        "target_offset_pixels": 1,
        "train_sequences": 2048,
        "test_sequences": 1024,
        "backbone": {
            "hidden_size": HIDDEN,
            "layers": LAYERS,
            "attention_heads": HEADS,
            "feed_forward_width": INTERMEDIATE,
        },
        "conditional_channel_embedding": CHANNEL_EMBEDDING,
        "alphabet": ALPHABET,
        "python": platform.python_version(),
        "torch": torch.__version__,
        "runs": [],
    }
    for kind in ("correlated_grayscale", "independent_channels"):
        for seed in SEEDS:
            train_rows = build_data(kind, 2048, seed)
            test_rows = build_data(kind, 1024, seed + 10_000)
            sampler = torch.Generator().manual_seed(seed + 20_000)
            batches = [
                torch.randint(len(train_rows), (BATCH,), generator=sampler)
                for _ in range(STEPS)
            ]

            torch.manual_seed(seed)
            independent = IndependentRGB()
            independent_state = {
                key: value.detach().clone()
                for key, value in independent.backbone.state_dict().items()
            }
            independent_count = sum(p.numel() for p in independent.parameters())
            independent_metrics = train_one(
                independent, train_rows, test_rows, batches
            )

            torch.manual_seed(seed + 1)
            conditional = ConditionalRGB()
            conditional.backbone.load_state_dict(independent_state)
            conditional_count = sum(p.numel() for p in conditional.parameters())
            parameter_delta = 100 * (conditional_count - independent_count) / independent_count
            if abs(parameter_delta) > 1.0:
                raise AssertionError(
                    f"Output variants exceed 1% parameter mismatch: {parameter_delta:.3f}%"
                )
            conditional_metrics = train_one(
                conditional, train_rows, test_rows, batches
            )

            results["runs"].append({
                "source": kind,
                "seed": seed,
                "independent_parameters": independent_count,
                "conditional_parameters": conditional_count,
                "parameter_difference_percent": parameter_delta,
                "independent": independent_metrics,
                "conditional": conditional_metrics,
                "conditional_gain_bits_per_rgb_sample": (
                    independent_metrics["final_bits_per_rgb_sample"]
                    - conditional_metrics["final_bits_per_rgb_sample"]
                ),
            })
    summary = {}
    for kind in ("correlated_grayscale", "independent_channels"):
        rows = [row for row in results["runs"] if row["source"] == kind]
        summary[kind] = {
            "independent_final_mean": sum(
                row["independent"]["final_bits_per_rgb_sample"] for row in rows
            ) / len(rows),
            "conditional_final_mean": sum(
                row["conditional"]["final_bits_per_rgb_sample"] for row in rows
            ) / len(rows),
            "conditional_gain_mean": sum(
                row["conditional_gain_bits_per_rgb_sample"] for row in rows
            ) / len(rows),
        }
    results["summary"] = summary
    results["interpretation_boundary"] = (
        "Matched causal Transformer backbones, initialization, training samples, and minibatch schedules; output heads differ. "
        "Each position predicts the next pixel. Conditional likelihood is teacher-forced only within that target RGB sample. "
        "Synthetic four-level sources only; this is not a real-image benchmark."
    )
    return results


def main():
    results = run()
    output = Path(__file__).with_name("neural_results.json")
    output.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
