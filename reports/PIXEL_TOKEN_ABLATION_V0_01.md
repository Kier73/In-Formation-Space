# PIX-001 — Controlled Pixel-Token Ablations (v0.1)

**Status:** Executed deterministic synthetic experiments: five standard-library regression tests pass, and the optional PyTorch ablation completed across three seeds. These are controlled results, not real-image benchmarks.  
**Date:** 8 December 2026.  
**Research home:** In-Formation-Space, linked to the PIX-001 conceptual proposal and PR #419.

## 1. Question

The external \`Summer110622/Pixel\` repository supplied a useful distinction: grouping three UTF-8 bytes into one RGB triplet is reversible, but its Transformer predicts the three channel values independently from preceding triplets. The encoding and the prediction factorization are separate choices.

This experiment isolates three axes:

1. Does grouping reduce sequence positions, or does it reduce the source information?
2. Does conditioning later channels on earlier channels matter when the channel values are statistically dependent?
3. Which spatial distinctions are retained by exact samples, histograms, and pooled patches—and which distinctions are required by different Intentions?

The source implementation and paper that motivated the ablation are available in [Pixel's encoder](https://github.com/Summer110622/Pixel/blob/main/pixel/encoding.py), [model](https://github.com/Summer110622/Pixel/blob/main/pixel/modeling_pixel.py), and [paper](https://github.com/Summer110622/Pixel/blob/main/paper/pixel.tex). This work does not modify that external repository.

## 2. Method

The standard-library executable is \`experiments/pixel_token_ablation/run_experiment.py\`. It writes the retained \`results.json\` beside itself.

### 2.1 Grouping axis

A deterministic 8×8 RGB raster is encoded in three exact forms:

- scalar channel sequence: 192 positions;
- RGB pixel triplets: 64 positions;
- addressed exact 2×2 tiles: 16 positions.

All three round-trip to the identical raster and retain 1,536 sample-payload bits. The bit count excludes raster shape, coordinate, and serialization metadata. Exact tiles keep their local row-major sample order and tile address.

Two lossy alternatives are also recorded: 2×2 channel means (16 summaries) and a pixel histogram (two colour-count entries).

### 2.2 Empirical channel-factorization control

The first prediction comparison uses an empirical categorical estimator with symmetric Laplace smoothing (\`alpha = 0.5\`). It deliberately avoids a neural model so the conditional-information question is not mixed with optimizer, architecture, or compute-budget effects.

\`\`\`text
Independent:       P(R) P(G) P(B)
Conditional chain: P(R) P(G | R) P(B | R, G)
\`\`\`

Two balanced four-level datasets are evaluated:

- correlated grayscale: channel values are always equal;
- independent control: all 4×4×4 channel combinations occur uniformly.

Training and test rows are disjoint repetitions of the same declared source distributions. The result is a finite empirical prediction comparison, not a claim about generalization by a trained Transformer.

### 2.3 Matched-backbone neural ablation

The optional second-stage executable is \`experiments/pixel_token_ablation/train_channel_ablation.py\`; it requires PyTorch. It compares:

- three independent categorical channel heads, matching the relevant Pixel output factorization;
- a conditional decoder with \`P(R) P(G|R) P(B|R,G)\`, using a small learned embedding for preceding channels.

Both use the same causal Transformer backbone, same initial backbone weights, same generated training/test corpora, same minibatch schedule, and same AdamW settings. The models have 9,644 and 9,676 parameters respectively, a 0.332% difference. Each position predicts the *next* pixel from the preceding context. The conditional model receives the true R and G values only as within-target teacher-forcing inputs for predicting G and B; the shared causal backbone does not see the target pixel.

The neural experiment uses a four-value intensity alphabet (0–3, representing four ordered levels), 2,048 training sequences and 1,024 test sequences per condition, sequence context length 16, batch size 32, 500 updates, learning rate 0.003, and three seeds (7, 17, 27). It is a small controlled model, not a reproduction of the external repository's 256-way full-byte benchmark.

### 2.4 Spatial-structure axis

Two 8×8 rasters each contain exactly two white samples in the upper-left 2×2 tile. One pair is horizontal; the other is vertical. They therefore have:

- identical pixel histograms;
- identical 2×2 tile channel means;
- different exact row-major pixel sequences;
- different addressed exact-tile encodings.

Two Intentions are tested on this two-case challenge:

- coarse presence: is any non-background marker present?
- orientation: is the pair horizontal or vertical?

A representation is marked sufficient on this finite challenge when equal representations do not collapse cases with different answers. This is a deliberately narrow witness, not a general sufficiency theorem.

## 3. Results

### 3.1 Grouping changes sequence length, not sample payload

| Encoding | Token positions | Exact round-trip | Sample payload |
|---|---:|---|---:|
| Scalar channel sequence | 192 | Yes | 1,536 bits |
| RGB pixel triplets | 64 | Yes | 1,536 bits |
| Addressed exact 2×2 tiles | 16 | Yes | 1,536 bits |
| 2×2 tile channel means | 16 | No | lossy summary |
| Pixel histogram | 2 | No | lossy summary |

The exact encodings demonstrate a 12× reduction in token positions from scalar channels to 2×2 tiles without reducing sample payload. This is not a 12× storage or compute claim: coordinate/framing overhead and the costs of consuming each token are not measured.

### 3.2 Conditional channels matter when channels are dependent

**Empirical count predictor:**

| Synthetic source | Independent bits / RGB sample | Conditional-chain bits / RGB sample | Conditional advantage |
|---|---:|---:|---:|
| Correlated grayscale | 6.000 | 2.066 | 3.934 bits |
| Independent channels | 6.000 | 6.000 | 0.000 bits |

**Matched-backbone PyTorch model (three-seed mean):**

| Synthetic source | Independent-head bits / RGB sample | Conditional-head bits / RGB sample | Conditional advantage |
|---|---:|---:|---:|
| Correlated grayscale | 6.013 | 2.130 | 3.884 bits |
| Independent channels | 6.012 | 6.012 | -0.0002 bits |

The neural result is consistent across all three seeds on the correlated source: the conditional model's per-seed advantage is approximately 3.877–3.888 bits per RGB sample. On the independent control, the models are effectively tied. The conditional decoder therefore helps when within-pixel channels contain exploitable dependencies; it does not provide a universal advantage.

The correlated source has an ideal joint entropy of 2 bits per RGB sample because each pixel selects one of four equally likely grayscale levels. The conditional model's 2.130-bit result approaches that limit; the independent factorization must spend probability on channel combinations that do not occur.

This supports a narrow architectural lesson: a parallel independent output factorization can make cross-channel dependencies unavailable at prediction time, even when the input unit groups those channels together. The result is still limited to a synthetic four-level alphabet and a small model.

### 3.3 Spatial sufficiency depends on Intention

| Representation | Coarse presence | Horizontal vs vertical |
|---|---|---|
| Pixel histogram | Sufficient on this challenge | Insufficient |
| 2×2 tile means | Sufficient on this challenge | Insufficient |
| Exact pixel sequence | Sufficient | Sufficient |
| Addressed exact 2×2 tiles | Sufficient | Sufficient |

The histogram and pooled tile means map two differently oriented rasters to identical representations. They therefore cannot distinguish the orientation task. Yet both answer the coarse presence task on these same examples.

The Ground did not change. The distinctions required by the Intention changed.

## 4. Interpretation for the Virtual Layer

The experiment gives us evidence for keeping five operations distinct:

1. **Ground acquisition:** identify the source and obtain exact samples.
2. **Grouping:** choose which samples share a token position.
3. **Representation:** decide which attributes, addresses, and relationships remain explicit.
4. **Prediction or measurement:** define what each operation can condition on.
5. **Intention sufficiency:** determine whether the resulting representation preserves the answer distinctions required by the task.

A token count is not a sufficient description of a representation. A useful contract should also state its source coverage, invertibility or error bound, coordinate frame, conditional dependencies available to the consumer, and the task family over which it has been shown sufficient.

For Structural-Vision, this argues for retaining exact raster Ground and treating grayscale summaries, edges, patches, and adaptive region graphs as derived observations with explicit coverage and loss contracts.

For VL-64, source bytes, decoded-raster identity, and renderer/capture identity remain separate. This experiment begins after decoding and does not implement image decoding.

For FileVisor and headless browsing, the browser capture observer should pin its rendering context and emit an observation receipt before a visual tokenization or model operation consumes the frame.

For V.I.P, the next question is not to apply geometry directly to a flattened pixel string. It is to build an addressed spatial graph and then test one candidate operator against exact-lattice and simple-neighbourhood baselines. No V.I.P operator is evaluated here.

## 5. Limitations and next discriminating tests

- Only synthetic 8×8, four-level RGB patterns are used; no real image corpus is included.
- The neural model is small and the conditional output alphabet has four levels, not the 256 values per channel used by the external Pixel repository.
- The spatial examples are sufficiency counterexamples, not a visual benchmark.
- Token-position counts exclude coordinate, framing, serialization, and interpreter costs.
- No Structural-Vision patch encoder, VL-64 decoder, FileVisor capture, or V.I.P geometric operator is integrated.

The next experiment should move from these synthetic witnesses to deterministic rendered frames and small real raster samples. Compare exact sample lattices, Structural-Vision's current grayscale summaries, exact tiles, and adaptive region graphs on one-pixel markers, boundary shifts, crop/scale changes, and same-histogram patterns with different neighbourhood relations. Only after those baselines should one adaptive V.I.P operator be introduced and measured. A headless-browser capture adapter should preserve the renderer/source pins and observation lineage from FileVisor.

## 6. Reproduction and verification

From the repository root:

\`\`\`sh
python experiments/pixel_token_ablation/run_experiment.py
python -m unittest discover -s experiments/pixel_token_ablation -p 'test_*.py'
python experiments/pixel_token_ablation/train_channel_ablation.py
\`\`\`

The first two commands use only the Python standard library; the third requires PyTorch. Five standard-library tests pass. The neural experiment completed six matched model runs (two source conditions × three seeds) with deterministic algorithms enabled. Its retained output is \`experiments/pixel_token_ablation/neural_results.json\`.

The retained JSON files are reproducibility records, not independent proof certificates. They should not be described as evidence of general visual understanding or real-image performance.
