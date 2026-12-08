# PIX-001 — Controlled pixel-token ablations (v0.1)

This experiment isolates three decisions that are often conflated:

1. **Grouping:** scalar channel values, RGB triplets, and addressed exact 2×2 tiles.
2. **Prediction factorization:** independent channel marginals versus the conditional chain \`P(R) P(G|R) P(B|R,G)\`.
3. **Spatial organization:** exact addressed samples versus histogram and pooled-tile summaries.

The experiment is deterministic and uses only the Python standard library.

## Run

From the repository root:

\`\`\`sh
python experiments/pixel_token_ablation/run_experiment.py
python -m unittest discover -s experiments/pixel_token_ablation -p 'test_*.py'
\`\`\`

The first command regenerates \`results.json\`. The tests verify exact round trips, the position-count/payload distinction, the conditional-information control, and two explicit spatial-sufficiency cases.

## Interpretation boundary

The channel predictor is an empirical categorical count model with Laplace smoothing. It is deliberately not a Transformer: it isolates what information a factorization can condition on, without mixing in optimizer, architecture, or training-budget effects. The spatial cases are counterexamples to the sufficiency of histograms and pooled tile means, not a benchmark of general visual understanding. Token counts omit coordinate and transport metadata; exact encodings retain the same sample payload.

See \`../../reports/PIXEL_TOKEN_ABLATION_V0_01.md\` for the research interpretation and connection to PIX-001.
