# PIX-002 — Chromatic, Relational and Intervention-Aware Visual Grounds

**Status:** Executed on pinned cross-repository revisions; workflow run 48116736332 passed, with eight existing GSM tests and eleven PIX-002 integration tests successful.  
**Date:** 8 December 2026.  
**Research sequence:** PIX-001 conceptual proposal and controlled ablation, followed by this multi-repository dynamic visual experiment.

## 1. Why this is a different class of experiment

PIX-001 isolated token grouping, channel-prediction factorization, and Intention-relative spatial sufficiency. PIX-002 composes existing repository machinery around an actual changing, multi-channel raster sequence.

The objective is not to maximize image-feature sophistication. It is to test whether an observer can discover and compose useful visual measurements while retaining exact source lineage and respecting what its current observation cannot distinguish.

The fixture is deliberately chromatic and layered: an RGBA spectral field with four shifting phase geometries, multiple object shapes and colours, texture at different frequencies, a moving cyan target, a patterned violet occluder, and explicit changes in visibility and illumination.

## 2. Cross-repository composition

### 2.1 Universal byte Ground and frame evidence

The rendered sequence is serialized as exact RGBA bytes. VL-64's existing generic byte-fabric \`ground_for_capture\` supplies both a structural byte-Ground digest and a capture-specific observation digest. Its description remains \`opaque-bytes\`: the generic adapter does not claim to decode RGBA or reconstruct an image.

FileVisor's \`RangeObservation\` and immutable receipt contract are then applied to each frame's exact byte interval. This is a local synthetic fixture, not a live HTTP range transfer; the scope and evidence fields identify it accordingly.

### 2.2 Structural-Vision observation graph and contract

The current grayscale image adapter is not treated as a colour observer. Instead, the experiment creates native multi-channel \`ObservationUnit\` records for 256 fine regions and 64 coarse regions, with RGB statistics, chroma, hue, channel covariance, texture, edge orientation, alpha, and spectral phase. Explicit adjacency and coarse-to-fine refinement relationships form the observation graph.

Canonical \`SourceRef\`, \`RepresentationRef\`, \`GroundSpec\`, \`ObserverIntention\`, \`RealizerSpec\`, \`ResourceVector\`, and \`ObservationReceipt\` bind the exact frame bytes to the derived observation.

### 2.3 Existing IFS address and interaction discovery

The 256 visible four-corner RGBA samples are fed to the original GSM-004 implementation. Its 105 candidate bit-pair geometries are fit on acquired training and validation coordinates; \`qualify\` checks the candidate against the full source, retaining exact residual overrides or refusing compact representation in favour of a dense source.

Two visible interior RGBA samples per patch form the GSM-005 source. Its active, rank-designed, and random policies receive the same 48-patch budget, with 16 initial observations and 32 adaptive reads. Their held-out interaction prediction is compared. No new interaction learner is substituted for GSM-005.

### 2.4 Existing V.I.P geometric and temporal operators

The 64 coarse regions become the input to the existing Allen–Cahn morphogen-warped distance operator. Its k-neighbour graph is reweighted by the trophic-floored H¹ sheaf cleavage. The resulting spatial distances feed the original Physarum backbone compiler under an explicit edge budget.

The phase field is recovered from visible colour samples. V.I.P's original \`KuramotoPLAM\` is asked to reconstruct it with a sparse, partly corrupted observation mask.

The global visual-state series is fitted with the existing \`WeakFormLocalRGAtlas\`. A source-declared 16-state transition system is passed through V.I.P's existing Structural-Vision bridge to obtain an independently replay-verified future-observation quotient. The original V.I.P five-gate synthetic dataset builder then uses the same atlas, quotient certificate, and frame receipts.

Finally, the existing \`BoundedSVStreamObserver\` consumes frame-to-frame state residuals and reports its exact route/novelty trace.

## 3. Two non-negotiable observation limits

### 3.1 Still frame does not imply velocity

The scene generator creates two states with the same target position, identical renderer inputs other than hidden velocity, and therefore byte-identical current RGBA frames. Their next positions differ under \`tick\`.

Structural-Vision's exact future-observation quotient should merge them under a present-only observer and separate them when the action-conditioned future observation is admitted. The expected shortest distinguishing word is one \`tick\` action.

This formalizes why a single image is insufficient for some temporal Intentions even when its pixel tokenization is exact.

### 3.2 An opaque image does not prove hidden object existence

A target-present state is rendered fully behind an opaque surface and compared with a state in which the target is absent. Both current rasters are byte-identical.

The passive observer quotient must merge the states. Under a declared \`reveal\` intervention, the hidden-target state becomes visibly distinct. The future-observation quotient can then separate them.

This is an explicit refusal boundary: no patch encoder, neural model, or colour statistic can recover information that the captured pixels do not contain.

## 4. What will be measured

The retained summary records:

- exact movie and frame byte digests, FileVisor receipts, VL-64 Ground/observation identities, Structural-Vision source/representation/receipt identities, and resource accounting;
- fine/coarse token and relationship counts;
- GSM-004 selected geometry, validation error, exact reconstruction, residual override count, and compact-versus-dense size;
- GSM-005 held-out error and fixed read budget for active, rank, and random acquisition;
- V.I.P morphogen graph, sheaf floor, Physarum edge budget and anchor connectivity;
- Kuramoto masked-phase recall overlaps, weak-form atlas residual and held-out one-step error, quotient certificate and five-gate dataset result;
- stream observer routes and the two intervention-based quotient witnesses.

The experiment will not treat one operator's fitted output as independent truth. The hidden scene state is used only as an oracle, while exact pixel bytes, future-observation replay, and admitted source receipts remain separate evidence channels.

## 5. Results from the pinned execution

**Verification:** [GitHub Actions run #48116736332](https://github.com/Kier73/In-Formation-Space/actions/runs/48116736332) completed successfully. It checked out the four external repositories at their declared commit pins, passed the eight existing GSM-004/005 tests, ran the scene/adapter pipeline, passed all eleven PIX-002 integration tests, and uploaded the retained JSON result as the \`pix-002-chromatic-dynamic-ground\` artifact.

### Exact Ground and structural observations

The RGBA movie contains 1,572,864 bytes (24 frames × 128 × 128 × 4). All 24 FileVisor-style in-memory frame-range receipts verify. VL-64 reports \`opaque-bytes\` with a full-resource digest; it does not decode the image. Structural-Vision binds the frame bytes and derived representation with a verified receipt and emits 320 observation units (256 fine + 64 coarse) and 736 spatial/refinement relationships.

The measured RGB channel standard deviations are approximately 43.45, 39.62, and 39.70 (8-bit levels); mean chroma is 49.86. This is a deliberately non-monochrome scene, not a grayscale proxy.

### GSM-004: exact address geometry discovered

The existing selector chooses the planted grouping \`[(0,2), (1,7), (3,4), (5,6)]\` from 105 candidates. Validation MSE is 0. The full 256-address descriptor matrix reconstructs exactly with zero residual overrides. Its qualified representation is 1,672 bytes versus 32,768 bytes for the dense descriptor matrix (about 19.6× smaller). This is a result for the synthetic descriptor family, not for the entire image or arbitrary images.

### GSM-005: relation found, active acquisition not superior here

Active, rank-designed, and random acquisition all select the planted pair interaction \`(0,2)\`, each using 48 of 256 patch addresses (16 initial + 32 adaptive). All three achieve held-out maximum absolute error below \(3.5\times10^{-13}\), within the declared \(10^{-10}\) numerical tolerance. The active policy does **not** outperform the rank or random baselines on this low-complexity fixture; their residual differences are floating-point-scale. Therefore this run verifies recovery of the interaction under the fixed budget, not an active-sensing efficiency advantage.

### V.I.P: geometry, phase recall, and a deliberate non-certification

- Allen–Cahn constructs an 8-neighbour geometry over 64 coarse regions. Sheaf reweighting sees 294 edges, flags 33 high-energy edges, and preserves the \(10^{-3}\) trophic floor.
- Physarum retains 88 edges under the 30% budget. The graph has 11 connected components; the six declared anchors are connected to one another, but the entire graph is not globally connected.
- Kuramoto recalls the correct phase template from 45.3% observed samples, including six corrupted observed samples. The selected template is index 2 with phase overlap about 0.705; the load ratio is about 0.244.
- The weak-form atlas uses eight charts, but its relative residual is 1.470 and its held-out one-step RMSE is 0.334. The V.I.P five-gate envelope therefore remains **\`HYPOTHESIS\`**, not \`CERTIFIED\`: Gate 1 fails because 1.470 exceeds its 0.400 threshold. Gates 2–5 pass, including exact quotient consistency and provenance for 96 generated records, with zero Gate-4 rejections.

The atlas refusal is substantive evidence. A single weak-form dynamical model does not adequately describe this piecewise scene trace under the current configuration. The other gates do not override Gate 1.

### Stream novelty and intervention sufficiency

The current stream observer confirms novelty at frames 1–5, 12–13, and 18–19. It flags the illumination transition at frame 12 and later phase-pattern changes, but it does **not** flag either declared occlusion change at frames 8 and 16. The early detections also show that this short initial sequence is not a calibrated false-positive benchmark. The detector is therefore an interesting residual observer here, not a qualified occlusion-change detector.

Both intervention counterfactuals pass in exact RGBA bytes and in the finite observer quotient:

- Opposite hidden target velocities produce identical current frames. The rendered \`tick\` successors differ; the current-only quotient has one class, while the future-observation quotient separates them with \`["tick"]\`.
- A hidden target and an absent target produce identical fully occluded frames. The rendered \`reveal\` successors differ; the passive quotient has one class, while the intervention-aware quotient has three and distinguishes the pair with \`["reveal"]\`.

The hidden-metadata blinding test also passes: changing the renderer's truth dictionary while preserving RGBA leaves the temporal descriptor bit-identical.

## 6. Scope and limitations

- This is a deterministic synthetic 128×128, 24-frame RGBA sequence, not a real-image benchmark.
- The FileVisor contract is exercised on in-memory frame ranges; live HTTPS source acquisition is not claimed.
- VL-64 describes the frame stream as exact bytes and opaque structure; this experiment does not add a PNG/JPEG decoder.
- The temporal state used by the atlas and stream observer is pixel-only; renderer truth is used solely for the explicit counterfactual equality oracle.
- A live headless browser/canvas capture adapter is not yet connected.
- V.I.P operators are reused at their pinned source revisions; their successful execution on this synthetic scene does not validate them for arbitrary real imagery.
- The weak-form atlas is a fitted dynamical model. Its residual and held-out forecast error remain measurements, not proof that the scene obeys its learned ODE.
- The five-gate certificate is scoped to the declared synthetic quotient and parent receipts.

The next extension should connect real headless Chromium frames through a pinned renderer profile and a FileVisor-backed local/remote observation path. Repeat the same Intention changes, visual token extraction and intervention witnesses against deterministic local pages; compare screenshot pixels with DOM/accessibility observations while retaining separate authority for read-only capture and state-changing actions.
