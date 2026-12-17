# GTN and adaptive observation composition

This note records how the GTN Forge, the adaptive byte-range experiment, PIX-009,
and Intelligent Emulation can cooperate without collapsing their evidence roles.

## Distinct responsibilities

- **Remote range planner** (experiments/adaptive_observation/): chooses bounded,
  source-revision-pinned byte ranges and records only bytes supplied by an
  independently admitted transport.
- **PIX-009** (experiments/pixel_multifield/adaptive_observation/): turns
  source-linked ObservationUnits into intention-relative tokens, selects
  observer lanes, and records sufficiency/conflict outcomes.
- **Structural Vision**: supplies modality-aware structural observations,
  predictive residuals, and attention priorities. Predictions remain distinct
  from acquired evidence.
- **GTN Forge** (gtn_forge/): generates bounded observer implementations
  under the repository's zero-float AST audit, sandboxed tests, canonical
  manifests, and append-only event ledger.
- **Intelligent Emulation GTN adapter**: independently parses the declared
  GTN container format and emits a candidate ModelEnvelope, source-linked
  ObservationEnvelope, and scope-limited VerificationRecord.

## Composition path

1. A transport pins a remote representation with a strong ETag and exact
   source length, and validates every response's status, Content-Range, and
   ETag before passing bytes to the range planner.
2. The planner emits only recorded windows as PIX-009 ObservationUnits.
3. PIX-009 tokenizes the units under the active Ground and Intention; its
   scheduler chooses the required measurement lanes and preserves deferrals.
4. Structural Vision may propose regions for additional inspection. Its
   predictions and attention rankings guide acquisition but are not silently
   inserted as observations.
5. GTN Forge can synthesize a bounded, deterministic observer or verifier for
   a declared representation. Its output is a candidate implementation until
   its sandboxed tests and independent checks pass.
6. Intelligent Emulation can import a GTN container as a model hypothesis and
   attach independent, explicitly scoped verification evidence.
7. Accepted results are retained with source, Ground, Intention, code, and
   verifier identities. A GTN seal, SHA digest, or passing finite test does
   not by itself authenticate a publisher or establish a universal theorem.

## Boundary rule

GTN generation, source observation, and model verification are separate
operations. A generated observer cannot certify its own interpretation merely
because it passes tests written alongside it. Prefer an independently
implemented verifier, held-out observations, counterexamples, and exact scope
statements. Never let a generated observer bypass source revision checks,
transport authority, resource budgets, or FileVisor retention policy.

## Immediate experiment

Compare a fixed-window baseline with the adaptive range planner on the same
revision-pinned synthetic and real test objects. Feed both sets of acquired
windows into the same PIX-009 tokenizer and task intention. Measure total
bytes, request count, useful boundary recall, token count, sufficiency,
conflicts, and time-to-first-useful-observation. Then use GTN Forge to generate
one candidate range-selection policy and compare it against the hand-written
reference using a separate test harness.

The comparison must preserve the same source revision and task contract.
An apparent efficiency gain is invalid if it drops a required distinction.
