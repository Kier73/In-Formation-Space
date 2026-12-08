# PIX-001 — Controlled pixel-token ablations (v0.1)

This experiment isolates three decisions that are often conflated:

1. **Grouping:** scalar channel values, RGB triplets, and addressed exact 2×2 tiles.
2. **Prediction factorization:** independent channel marginals versus the conditional chain \`P(R) P(G|R) P(B|R,G)\`.
3. **Spatial organization:** exact addressed samples versus histogram and pooled-tile summaries, tested under different Intentions.

## Standard-library experiment

The deterministic first stage uses only the Python standard library.

\`\`\`sh
python experiments/pixel_token_ablation/run_experiment.py
python -m unittest discover -s experiments/pixel_token_ablation -p 'test_*.py'
\`\`\`

The runner regenerates \`results.json\`. The five tests verify exact round trips, the position-count/payload distinction, conditional-information controls, spatial collisions, and Intention-dependent sufficiency.

## Optional PyTorch neural ablation

A second stage compares a Pixel-style independent RGB head against a conditional channel decoder on a matched causal Transformer backbone. It requires PyTorch.

\`\`\`sh
python experiments/pixel_token_ablation/train_channel_ablation.py
\`\`\`

This writes \`neural_results.json\`. Each model has the same initialized backbone, training data, batch schedule, and optimizer. Their parameter counts differ by 0.332%. Each position predicts the next pixel; the conditional decoder teacher-forces only the red and green channels of that target pixel when predicting later channels. The synthetic channel alphabet has four intensity levels, not 256.

## Interpretation boundary

The count predictor isolates conditional information without neural optimization. The PyTorch stage tests whether the same effect is learnable by a small causal Transformer. Neither is a real-image benchmark. The spatial cases are explicit sufficiency counterexamples, not general visual-understanding tests. Token counts omit coordinate, framing, serialization, and interpreter costs; exact encodings retain the same sample payload.

See \`../../reports/PIXEL_TOKEN_ABLATION_V0_01.md\` for the research interpretation and connection to PIX-001.
