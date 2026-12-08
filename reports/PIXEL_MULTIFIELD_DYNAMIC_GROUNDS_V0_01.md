# PIX-002 — Multifield Dynamic Visual Grounds

**Status:** Full 1,152-scene procedural evaluation completed locally. A 15-scene Chromium one-factor sweep covering every declared value completed locally (120 PNG frames). Actual pinned upstream package conformance is configured in CI and remains pending its first run.  
**Date:** 8 December 2026.  
**Research home:** In-Formation-Space, extending PIX-001.

## 1. Research step

PIX-002 composes colour, transparency, texture, shape, occlusion, motion, spatial relations, adaptive geometry, and temporal observation over one exact source sequence. The pipeline preserves source Ground; builds addressed/relational observations; allows each Intention to select a different projection; evaluates sufficiency on held-out scenes; retains transformation provenance; measures operators against baselines; separates encoded and decoded evidence; and rejects stale or out-of-order frames.

## 2. Multifield world

The source design is:

[
4\text{ palettes}\times4\text{ textures}\times3\text{ silhouettes}\times3\text{ opacity levels}\times4\text{ motions}\times2\text{ occlusion orders}=1,152.
]

Each scene is an eight-frame 48×48 RGBA sequence. Palettes are red/green/blue/gold; textures horizontal/vertical/diagonal/crosshatch; silhouettes disc/diamond/hexagon; panel opacity 0.28/0.52/0.78; marker motion four cardinal directions; panel ordering front/behind. Each scene is 73,728 decoded bytes; the factorial totals 84,934,656 bytes (~81 MiB) before PNG transport and metadata.

Two distinct Grounds are produced: deterministic NumPy rendering over all 1,152 configurations and Chromium HTML/CSS rendering over a 15-scene one-factor sweep (baseline plus every alternative value). This covers every declared field value but does **not** claim Chromium rendered all 1,152 interactions. The 120 PNG frames retain browser version, HTML/config digests, viewport, DPR, per-frame PNG and decoded-RGBA hashes, and campaign digests. The local run used Chromium 144.0.7559.96, 48×48 CSS viewport, DPR 1, sRGB, en-US, UTC, light scheme, reduced motion, and no network.

All six visual sensors achieved **100% accuracy on the 15 Chromium sweep scenes**, including every texture category. This qualifies these engineered sensors on this renderer and sweep, not general visual recognition.

## 3. Multifield observations and Intention-relative acquisition

Measurements use pixel evidence only: chromatic distance; spatial frequency and gradient orientation; silhouette descriptors; alpha samples; temporal centroids; time-aligned occlusion deviation. Construction labels do not enter measurement functions. Across all 1,152 procedural scenes, each single-sensor audit achieved 100% on its intended attribute.

The IFS-inspired greedy tree selects probes by mixed-label pair reduction divided by declared cost. It reaches 100% held-out accuracy on five tasks but only **71.0% on occlusion order**, showing that greedy value/cost can follow incidental correlations or choose a weak sequence.

A validation-qualified selector admits a projection only when exact on separate training and validation sets, then tests an untouched holdout (691 train, 230 validation, 231 held out). All six Intentions reach **100% held-out accuracy**: palette→chroma, texture→spectrum, shape→silhouette, opacity→alpha, motion→temporal, occlusion→occlusion trace. This conservative exact-sufficiency gate is not a universal active-sensing solver; the weaker greedy tree remains a comparator.

## 4. Structural-Vision temporal graph

The experiment constructs an RGBA-preserving, modality-neutral Observation rather than claiming the current Structural-Vision ImageAdapter is colour-aware. Nested 4×4, 8×8, and 16×16 charts give 336 units/frame and **2,688 units over eight frames**. Within-scale right/lower adjacency and cross-scale parent-child refinement produce 936 spatial relations/frame. There are 2,560 refinement edges and 2,352 temporal same-address edges, for **9,840 typed relations**.

The temporal edge means “same spatial address in the next frame,” not persistent object identity or tracking. The receipt bundle uses SourceRef, GroundSpec, RepresentationRef, ObserverIntention, RealizerSpec, ResourceVector, and ObservationReceipt. Receipt status is heuristic: it binds derived observations to source lineage, not exact image reconstruction. Actual upstream Structural-Vision object construction and contract verification are required in the pinned workflow; that package was not installed locally.

## 5. V.I.P geometry and dynamics: including negative results

The 8×8 graph uses a 20-dimensional descriptor: RGB means/variation, alpha, chromatic opponency, edge-orientation histograms, spectral responses, and diagonal features. DOM ownership is evaluation-only and excluded from features and operator fitting.

- **Allen–Cahn:** same-owner fraction in an 8-nearest-neighbour graph changed 90.234%→90.247% (+0.013 percentage points); 11 scenes improved, 3 degraded, 1 unchanged. Mean effect is negligible.
- **Sheaf H¹:** mean same-owner/cross-owner edge-weight ratio 2.326; approximately 11.9 of 112 edges softened on average; ratio above one in 10/15 cases. Positive floor (w_{min}=10^{-3}) is retained. This is reweighting, not semantic boundary certification.
- **Physarum:** sparse edge budgets create fragmented graphs. At 15%, mean 17 edges and 47 components (0/15 connected); at 80%, mean 89 edges and 1.33 components, with only 12/15 connected. Navigation must require connectivity or use component-aware refusal.
- **WeakFormLocalRGAtlas:** predicts a 3D descriptor (marker centroid x/y, panel centroid x). Trained on 806 scenes, tested on 346. Weak-form residual 0.6005; one-step MSE 0.0983 versus persistence 0.2127 and linear extrapolation 0.0814. It beats persistence but loses to linear; it is not full-frame prediction.
- **KuramotoPLAM:** image-derived first-harmonic patch occupancy phase, four direction templates, 320 cases, 45% observed phases and 12% corruption. Direction recall 90.31%, mean phase overlap 0.9606, load ratio 0.1647. Direct masked-phase nearest-template baseline scores 94.69%, so Kuramoto does not win.

Local V.I.P evaluation used pinned-source reference ports. A separate conformance test compares the ports to the actual pinned package in CI.

## 6. FileVisor and VL-64 evidence path

An append-only ledger binds all 120 Chromium PNG frames to the campaign revision, predecessor digest, scene ID, and frame index; it rejects duplicate, skipped, or predecessor-mismatched positions. PNG chunks are passed as exact ranges through FileVisor’s `observe_range` plan/evidence/result/receipt lifecycle using deterministic in-memory transport. The observer reports cumulative transferred bytes; the test compares this with the sum of all frame lengths, not the request count. This is not a remote network run. The local FileVisor package was unavailable; actual API conformance is required by the pinned workflow.

VL-64’s Generic Byte Fabric receives complete encoded PNG bytes with source/transport provenance. Its safe PNG recognizer remains header-only: width/height and `PNG-IHDR-not-verified-image-decode`. Pillow separately decodes the same PNG to RGBA and hashes the samples. Tests distinguish same-content source-independent Ground identity from capture-specific observation digest, and keep PNG bytes distinct from raster identity. No VL-64 pixel decoder is claimed. Direct pinned VL-64 imports are required in CI.

## 7. Implications and limitations

The experiment separates source Ground, observation chart, spatial/temporal relations, Intention, acquisition policy, realizer, and receipt/replay. A representation is not merely an embedding: it is a chart over a pinned Ground with explicit coordinates, relationships, transformations, sufficiency evidence, and recovery lineage.

Limits:
- Synthetic world and engineered sensors, not a foundation vision model.
- Chromium covers 15 one-factor scenes, not all 1,152 interactions.
- Local capture only; no camera, public website, account, or remote rendering.
- Browser renderer/version/viewport/DPR/CSS/profile are pinned; cross-version invariance is not established.
- DOM hit-testing is evaluation-only evidence, not pixel input.
- Several V.I.P operators lose to simple baselines or disconnect the graph.
- Actual Structural-Vision, FileVisor, and V.I.P package paths, plus VL-64 Generic Byte Ground checks, await the first pinned CI run.

The next frontier is browser scenes with held-out factor interactions, non-axis-aligned motion and richer transparency, transition congruence under actions, connected/component-aware graph navigation, and a sequential acquisition policy with a measured stopping rule.

## 8. Reproduction

See [experiment README](../experiments/pixel_multifield/README.md). The CI workflow runs the pinned cross-repository checks and retains complete JSON plus Chromium PNGs as a workflow artifact.
