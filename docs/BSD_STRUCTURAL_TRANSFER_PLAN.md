# BSD-inspired structural transfer: integration plan and evidence map

Date: 2026-12-20

## Purpose and claim boundary

This work extracts computational patterns suggested by the December 19 BSD
manuscript: multiple representations, filtration by constraints, exact
rank/independence, local-to-global consistency, second-moment diagnostics,
recurrence structure, and reconstruction from partial observations.

It does **not** implement the BSD proof, reproduce its number-theoretic
arguments, or transfer its theorem to software systems. The target is reusable
engineering machinery whose claims are limited to the supplied data and
explicit contracts.

## Repository reconnaissance

The current repositories already contain close relatives of much of the
proposed machinery. This plan therefore treats them as existing subsystems,
not greenfield projects.

| Repository | Existing source | Reusable capability | Gap to close |
|---|---|---|---|
| In-Formation-Space | `experiments/heterogeneous-evidence-accumulator` | Exact Bayesian evidence over heterogeneous sensor schedules | Cross-model structural rank and global constraint consistency |
| In-Formation-Space | `experiments/calibration-aware-joint-evidence` | Shared latent calibration and joint evidence | Explicit algebraic compatibility across arbitrary constraint families |
| In-Formation-Space | `experiments/evidence-accumulation-sufficient-statistic` | Exact sufficient-statistic analysis | Linear independence / innovation evidence for feature channels |
| In-Formation-Space | `experiments/pixel_multifield/adaptive_observation/tokenizer.py` | Source-preserving adaptive tokenization | Rank-aware admission of visual feature channels |
| Structural Vision | `formal/VLObserver/InnovationRank.lean` | Row-span novelty iff a nonzero right-kernel witness exists | Executable shared Python contract and cross-repo regression |
| Structural Vision | `formal/VLObserver/WeightedMatroidGreedy.lean` | Weighted selection under matroid-style independence | Feed exact innovation evidence into active acquisition |
| E-CPU | `mailcpu/recurrence_observer.py` | Exact finite-window recurrence inference with explicit epistemic boundary | Bind predictor admission to recurrence evidence and source lineage |
| Intelligent Emulation | `8bit Predict/byte_daemon_predict.py` | Per-byte recurrence fitting and held-out prediction comparison | Measure lane redundancy and separate fit from generalization |
| Intelligent Emulation | `General Bit Predict/holonomy_engine.py` | Time-varying orbit-key and phase analysis | Distinguish observed curvature diagnostics from predictive guarantees |
| FileVisor | `src/filevisor/observer.py`, `http_range.py` | Bounded partial reads and source/revision-bound receipts | Constraint composition over partial structural observations |
| R-CPU | `rcpu/triplet.py` | Exact binary-icosahedral arithmetic and phase-addressed instructions | Formal interface between phase hypotheses and evidence-qualified transitions |

## Stage 1 — Shared mathematical primitives

Implemented in `experiments/bsd-structural-transfer`:

1. Exact rational row rank.
2. Right-kernel basis.
3. Filtration report with per-observation rank increments.
4. Explicit innovation witness: a vector annihilated by all previous rows
   but not by the newly admitted row.
5. Global rational constraint consistency using coefficient rank versus
   augmented rank.
6. Sample-Gram participation ratio `tr(G)^2 / ||G||_F^2`.
7. Cumulative rank profile across specialist channels.

The implementation deliberately separates exact algebra from floating-point
second-moment diagnostics. Participation ratio is not exact rank and is not
a probability guarantee.

## Stage 2 — Virtual experiments

The deterministic runner compares:

- duplicated channels;
- orthogonal independent channels;
- correlated channels;
- rank growth as observations arrive;
- pairwise-consistent constraint pairs whose union is globally inconsistent;
- marginal rank contribution from specialist groups.

The experiment writes `results.json` and asserts only synthetic fixture
properties. The test suite is dependency-free and uses Python's standard
library.

## Stage 3 — Intelligent Emulation

Target integration:

- Treat each byte position as a temporal observation lane.
- Compute exact rank of the finite observed lane matrix.
- Report incremental lane innovations and redundant lanes.
- Compute participation ratio as a descriptive redundancy measure.
- Keep each daemon's in-window fit score separate from held-out accuracy.
- Never interpret finite-window recurrence fit as a future-state proof.

The existing E-CPU recurrence observer should remain the authority for
finite-window recurrence verdict semantics; do not reimplement or weaken its
`WINDOW_VERIFIED` boundary.

## Stage 4 — E-CPU and FileVisor

Evidence records should carry:

- source identity and revision;
- byte range / observation locator;
- representation and feature schema;
- exact constraint payload or digest;
- evidence scope and verification status;
- dependencies and contradiction references.

FileVisor's current partial-read receipts are the natural observation envelope.
E-CPU's append-only history and operation ledger are the natural persistence
and recovery envelope. A recovered interpretation must distinguish replaying
a committed operation from re-reading a remote source.

## Stage 5 — Structural Vision and pixel-token systems

For each modality or specialist channel:

1. Preserve source-linked observations.
2. Convert only declared features into a common coordinate schema.
3. Evaluate innovation against the current row span.
4. Admit a feature as structurally novel only with a witness.
5. Track global consistency separately from pairwise compatibility.
6. Use participation ratio to estimate redundancy, not as proof.
7. Select new observations by expected rank gain subject to acquisition cost.

This complements, rather than replaces, the existing adaptive tokenizer,
multifield pixel observations, active acquisition and observer-quotient work.

## Stage 6 — R-CPU / phase dynamics

Explore recurrence and phase as candidate transition models. Preserve three
separate layers:

- exact discrete state transitions where the algebra supports exactness;
- floating geometric estimates with explicit numerical tolerances;
- physical channel observations with freshness, SNR and drift limits.

A fitted phase recurrence is a hypothesis until independently validated on
held-out transitions or established by an exact transition law.

## Verification ladder

Every integration should state which level it reaches:

1. **Observed** — input values and provenance recorded.
2. **Finite-window checked** — all declared observed equations checked.
3. **Held-out tested** — predictions checked on data not used for fitting.
4. **Exact finite algebra** — rank/consistency proven for supplied rational data.
5. **Invariant proved** — a formal or mathematical argument covers the stated
   transition domain.
6. **Operationally qualified** — resource, revision, recovery and failure
   contracts tested in the target runtime.

Do not collapse these labels into a single confidence score.

## Immediate acceptance criteria

- All unit tests pass.
- Virtual experiment is deterministic.
- Duplicate channels have participation ratio 1.
- Three orthogonal channels have participation ratio 3.
- Pairwise consistency example is globally inconsistent.
- Every reported innovation has a machine-checkable right-kernel witness.
- No output claims universal rank, future recurrence, source truth or BSD
  theorem transfer.
