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
