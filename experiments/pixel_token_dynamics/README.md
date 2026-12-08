# PIX-002 — Chromatic, relational and intervention-aware visual Grounds

This is the next-stage experiment after PIX-001. It deliberately moves beyond grayscale and static patch averages.

## Repositories and existing operators composed

| Repository | Existing implementation reused | Role in this experiment |
|---|---|---|
| Structural-Vision | \`ObservationUnit\`, \`Relationship\`, canonical Ground/Representation/Intention/Receipt contracts, \`FiniteObservationSystem\`, \`minimize_future_observer\` | Multi-scale chromatic patch graph, evidence binding, exact future-observation quotients |
| V.I.P | \`allen_cahn_morphogen_weights\`, \`resolve_sheaf_h1_cleavage\`, \`compile_physarum_backbone\`, \`KuramotoPLAM\`, \`WeakFormLocalRGAtlas\`, \`build_certified_synthetic_dataset\`, \`BoundedSVStreamObserver\` | Adaptive geometry, local consistency, sparse spatial backbone, phase recall, temporal dynamics, certified synthetic records, stream novelty |
| In-Formation-Space | GSM-004 \`geometry.select/qualify/reconstruct\`; GSM-005 \`interaction.learn\` | Learned address geometry with exact residual admission; active pair-interaction probing over measured patch samples |
| FileVisor | \`RangeObservation\`, immutable observation receipts, source/revision identities | Frame-wise bounded range evidence over the retained scene byte stream |
| VL-64 | Generic \`ground_for_capture\` and \`describe\` from the byte fabric | Universal byte identity separated from the optional RGBA interpretation |

The Structural-Vision grayscale \`ImageAdapter\` is intentionally not used. This experiment creates native RGBA features and units and uses the shared modality-neutral contracts.

## Visual world

The deterministic fixture is a 128×128, 24-frame RGBA8 sequence. It combines a spectral chroma field with four changing phase geometries, a rotating coral lozenge, a moving cyan target, a gold ring, a green landmark, a patterned violet occluder, texture at multiple frequencies, an occlusion transition, and a colour-temperature intervention.

Each 8×8 fine patch contains visible RGBA sample marks. Four corner samples form a 16-value address-geometry observation; two interior samples form an 8-value pair-interaction observation; another sample exposes the chromatic phase. The remaining pixels carry the rendered visual scene. Hidden masks, object position and velocity remain in the verification oracle, not the observation operators.

## Experiment pipeline

1. Render and pin the complete synthetic sequence. VL-64 records the byte Ground and observation digest; FileVisor-style frame ranges emit exact receipts.
2. Build Structural-Vision fine and coarse RGBA units, spatial adjacency, and parent/child refinement relations. Bind the source, representation, Ground, Intention, realizer and receipt.
3. Run GSM-004 over 256 measured patch addresses. Its learned compact model is admitted only with exact source reconstruction; mismatches become explicit residual overrides or trigger dense fallback.
4. Run GSM-005 active, rank-designed and random interaction probes under the same 48-patch read budget; compare held-out interaction prediction.
5. Run V.I.P morphogen-warped neighbourhood geometry, trophic-floored sheaf reweighting, and Physarum edge-budget construction over 64 coarse regions.
6. Recall a partially observed chromatic phase field with V.I.P Kuramoto memory; fit a weak-form local temporal atlas; classify synthetic trajectories only against a verified Structural-Vision future-observation quotient; retain the five-gate output without promoting a failed envelope.
7. Pass the scene trace through V.I.P's Structural-Vision-backed stream observer and record the exact routes and confirmed novelty events.

## The two decisive counterfactuals

**Motion without a still-frame cue.** Two source states render exactly the same pixels at the same target position but have opposite latent velocities. A current-only observer quotient merges them. A one-step future-observation quotient separates them with the action word \`tick\`.

**Existence behind an opaque surface.** A target-present state behind a fully opaque occluder and a target-absent state render identical pixels. A passive observer must leave these states unresolved. A declared \`reveal\` intervention creates a visible distinction, and the quotient separates the states.

These are not failures to be trained away. They establish a boundary on what the present observation can warrant and when a new intervention is worth acquiring.

## Measured results

The [pinned CI run](https://github.com/Kier73/In-Formation-Space/actions/runs/48116736332) passed: eight existing GSM tests and eleven PIX-002 integration tests. It retained the \`pix-002-chromatic-dynamic-ground\` JSON artifact.

- **Ground:** 24 RGBA frames, 1,572,864 bytes total; all 24 FileVisor-style range receipts verify. Structural-Vision emits 320 units and 736 relationships with a verified receipt. VL-64 identifies the source as opaque bytes and does not claim image decoding.
- **GSM-004:** selects the planted address geometry from 105 candidates, obtains zero validation MSE, and exactly reconstructs the complete 32,768-byte descriptor matrix using a 1,672-byte qualified representation with no residual overrides (about 19.6× smaller than this descriptor matrix, not the full image).
- **GSM-005:** active, rank-designed, and random acquisition all discover the planted pair relation using 48 patch reads. All held-out predictions are within \(10^{-10}\); active is not better than the rank or random baselines on this simple synthetic source.
- **V.I.P spatial graph:** 64 coarse nodes; 294 sheaf edges reweighted with a \(10^{-3}\) floor; Physarum retains 88 edges under the 30% budget. The six anchors remain connected, although the overall graph has 11 components.
- **Kuramoto:** selects the correct one of four phase templates from 45.3% observed samples, six of which are corrupted; overlap is about 0.705.
- **Weak-form atlas:** eight charts, relative residual 1.470, held-out one-step RMSE 0.334. Gate 1 fails its 0.400 threshold, so the five-gate envelope remains **HYPOTHESIS**, not certified. Gates 2–5 pass; 96 records are emitted with no Gate-4 rejections.
- **Stream novelty:** confirms frames 1–5, 12–13, and 18–19. It flags the lighting/phase transitions but misses both occlusion transitions at frames 8 and 16; this configuration is not a qualified occlusion-change detector.
- **Intention sufficiency:** same-pixel velocity twins diverge after \`tick\`; absent/hidden twins diverge after \`reveal\`. Both future distinctions are verified in rendered RGBA bytes and in the Structural-Vision quotient. The temporal descriptor is unchanged when hidden renderer metadata is blinded.

These results characterize the declared synthetic fixture only. They do not establish real-image accuracy, general-purpose visual understanding, or a general advantage for active sensing.

## Pinned source revisions

- In-Formation-Space: \`b623215fab2bf624f6cfaf0cc1dc7ae0830de527\`
- Structural-Vision: \`bbf236e870e2a857082f276fd79ff1966aa3c65a\`
- V.I.P: \`797a56f83a38387efb5417b2e99b53aaf7554e5a\`
- FileVisor: \`27064b36f96ab363adb40b50ba02d324a0febfb7\`
- VL-64: \`e3242bcf5cb51bd54b3b195f4b2148128169380d\`

## Reproduction

The CI workflow checks out those exact dependency revisions, installs NumPy, and adds their source trees to \`PYTHONPATH\`.

From the In-Formation-Space root:

\`\`\`sh
python experiments/pixel_token_dynamics/run_experiment.py
python -m unittest discover -s experiments/pixel_token_dynamics -p 'test_*.py' -v
\`\`\`

The deterministic summary is written to \`experiments/pixel_token_dynamics/results.json\` and uploaded as a CI artifact. The experiment uses synthetic RGBA data only. It does not yet connect to a live headless Chromium capture, decode arbitrary PNG/JPEG byte ranges, or claim real-world visual understanding.
