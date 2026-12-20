# BSD structural transfer process log

## 2026-12-20 — Initial cross-repository implementation

### Source reconnaissance

Reviewed the current trees and representative implementation files in:

- In-Formation-Space
- Intelligent-Emulation
- Structural-Vision
- E-CPU
- FileVisor
- R-CPU

The investigation found existing implementations for heterogeneous and
calibration-aware evidence, adaptive pixel tokenization, formal innovation
rank, finite-window recurrence inference, partial range observation,
source/revision receipts, and exact quaternionic state operations. The build
therefore adds bridges and missing shared primitives rather than cloning
those systems.

### Shared engine

Added `experiments/bsd-structural-transfer/structural_evidence.py`:

- exact rational row rank;
- right-kernel basis;
- filtration rank profile;
- explicit innovation witnesses;
- global constraint consistency via coefficient/augmented rank;
- sample-Gram participation ratio;
- cumulative channel rank.

The Gram accumulation was reviewed and corrected to count off-diagonal
symmetric terms twice. Exact algebra rejects floats; approximate second
moments are a separate descriptive path.

### Virtual experiments

Added tests for exact rank, nullspace, innovation witnesses, pairwise versus
global consistency, rational input enforcement, and redundant/orthogonal
channels. Added a deterministic runner and a pixel-token feature experiment
with explicit fixed-point quantization and token IDs.

### Cross-repository bridges

- Intelligent-Emulation: byte-lane rank adapter and
  `ByteDaemonPredictor.structural_lane_evidence()`; generalized adapter for
  General Bit Predict.
- Structural Vision: exact innovation candidate oracle with witness output,
  aligned with but not claimed to be formally verified by
  `InnovationRank.lean`.
- E-CPU: recurrence-window and constraint-consistency composition. A verified
  finite window remains a finite-window result.
- FileVisor: constraint evidence bound to source ID, revision ID, locator
  digest and constraint digest. Core range I/O remains unchanged.
- R-CPU: exact finite phase-bin/state transition lookup, ambiguity retention,
  and held-out evaluation against a state-only baseline.

### Verification observed

Focused GitHub Actions workflows passed for:
- shared structural engine and virtual experiment (multiple revisions);
- Intelligent-Emulation bridge;
- Structural Vision innovation bridge;
- Structural Vision main CI, Lean CI and native conformance;
- E-CPU recurrence/constraint composition;
- FileVisor structural constraints and standard unit suite.

At the time of this log, E-CPU's broader verification matrix and R-CPU's new
phase workflow were still running. Some unrelated repository workflows also
reported failures; those are tracked separately and must not be represented as
failures of the focused additions without inspecting their failing steps.

### Claim boundaries retained

- No BSD theorem is claimed for any software repository.
- Exact rank applies only to supplied rational/quantized matrices.
- Participation ratio is not exact rank or a confidence bound.
- Pairwise compatibility does not imply global consistency.
- Finite recurrence fit does not prove future recurrence.
- Source-linked constraints do not establish source truth.
- Phase-conditioned lookup is an empirical finite-window model, not physical
  phase computation.


## 2026-12-20 — Merge and integration status

Merged:
- In-Formation-Space structural engine and virtual experiments: PR #446.
- In-Formation-Space Gram symmetry hardening and alias regression: PR #447.
- Intelligent-Emulation byte/general bit-prediction bridges: PR #34.
- Intelligent-Emulation dependency pin refresh: PR #35.
- Structural Vision innovation bridge: PR #1.
- Structural Vision dependency pin refresh: PR #2.
- FileVisor source-bound constraint integration: PR #2.
- FileVisor dependency pin refresh: PR #3.
- R-CPU finite phase-conditioned transition model and tests: PR #1.

All focused workflows for these merged changes passed. Structural Vision's complete CI, Lean CI and native conformance passed. FileVisor's full standard test suite, integration bridges, live range smoke and browser PDF smoke passed. R-CPU tests passed across Python 3.10–3.13.

E-CPU's recurrence/constraint composition workflow passed. Its broader verification matrix remained in progress at this log update, while the separate Scheduler and HeadlessOS state-relations workflow reported a failure in its existing multi-area test step. E-CPU PR #267 remains open pending review of that broader verification result; no claim is made that the unrelated workflow failure is caused by this change.
