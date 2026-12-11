# PIX-010 — Predictive Adaptive Visual Language

**Status:** merged into main via PR #430; six PIX-010 regression tests, the
standalone experiment, and the integrated 1,152-scene workflow passed on
11 December 2026.
**Lineage:** PIX-001 exact visual tokens → PIX-003 action-conditioned sufficiency →
PIX-007 structural memory → PIX-008 Structural Radiance → PIX-009 Adaptive
Observation → PIX-010 predictive adaptive visual language.

## 1. Research question

Can the same source field produce different token boundaries and different
justified state distinctions under different declared Intentions, while
preserving exact source lineage and refusing distinctions that the available
actions and observations cannot establish?

PIX-010 composes two existing mechanisms rather than introducing competing
ones:

- PIX-009 ObservationUnit and AdaptiveTokenizer contracts provide
  source-linked, intention-bound adaptive tokenization.
- The repository's finite transition-congruence refiner determines whether
  current observational equivalence remains stable under the active
  Intention's action alphabet.

## 2. Deterministic visual world

The fixture renders an 8×8 RGB field. A target is located behind an opaque
screen. Four candidate initial states are supplied:

- target present and moving left;
- target present and moving right;
- target absent, with a left-labelled latent controller state;
- target absent, with a right-labelled latent controller state.

All four produce byte-identical initial RGB observations. The hidden
direction and presence fields are used only by the finite transition model
and test oracle. They are never included in ObservationUnit features,
evidence references, token identities, or observation signatures.

The finite transition universe contains 64 states: two direction values,
two presence values, eight target positions, and two occlusion states.
Transitions are closed and deterministic:

- tick advances the latent target position by its direction;
- reveal removes the occluder.

The renderer exposes only the resulting 8×8 RGB bytes. The observer's
measurement function hashes those bytes and has no interface for reading
latent fields.

## 3. One source, three Intentions

Each Intention has its own action alphabet and task-conditioned token view.

| Intention | Allowed actions | Required distinction |
|---|---|---|
| Current view | none | The four initially identical candidates remain one class |
| Presence inspection | reveal | Present and absent candidates separate; direction remains unresolved |
| Trajectory tracking | tick, reveal | Left-moving, right-moving and absent candidates form three classes |

The transition-congruence algorithm is run over the complete finite state
universe for each action alphabet. The report records the initial candidate
classes, stable candidate classes, full-universe stable classes, refinement
rounds, and transition evaluations.

The shortest distinguishing words are also independently found by
breadth-first search over pairs of fixture states:

- present versus absent: reveal;
- left versus right motion: tick, reveal;
- absent-left versus absent-right: no distinguishing word in the declared
  action/observation system.

The absent-state merge is important: latent labels do not justify a
distinction when no permitted observation can expose them.

## 4. Intention-conditioned visual tokenization

The exact same initial RGB frame is adapted into three source-linked token
views. The task-relevance field is an explicit part of each Intention's
measurement request, not hidden scene information:

- current view assigns uniform low relevance;
- presence inspection prioritizes the occlusion window;
- trajectory tracking prioritizes the visible motion corridor.

Each of the 64 RGB cells becomes an ObservationUnit bound to the same source
revision, Ground, Intention revision, rendered-frame digest, and radiance
evidence reference. The existing AdaptiveTokenizer coalesces quiet adjacent
cells and isolates high-relevance or visibly changed cells.

The experiment repeats this process over deterministic action traces:
initial view, reveal for presence inspection, and tick/reveal for trajectory
tracking. A changed rendered pixel produces a source-linked event witness.
Every generated token must verify its digest, and flattening all token member
IDs must reproduce the source-unit sequence exactly.

## 5. Measurements

For each Intention, the JSON artifact records:

- identical initial source-frame digest;
- source sample and frame counts;
- uniform dense observer dispatch count;
- adaptive token dispatch count;
- downstream dispatch reduction fraction;
- event-token count and token-kind distribution;
- mean source units per adaptive token;
- exact source-unit coverage;
- quotient classes, refinement rounds and shortest witnesses.

The dense baseline dispatches one downstream observer request per source
cell. The adaptive baseline dispatches one request per AdaptiveToken.

**Important accounting boundary:** the reference tokenizer still examines
every source cell to decide whether to coalesce or split it. The reported
reduction is in downstream observer dispatches, not camera reads, source
bytes, pixel acquisition, wall-clock latency, or total computation. The
experiment does not claim that adaptive preprocessing is free.

## 5.1 Verified run and measured results

The branch-head integrated workflow passed on 11 December 2026:

- [GitHub Actions run #48718976020](https://github.com/Kier73/In-Formation-Space/actions/runs/48718976020):
  PIX-001 through PIX-010, the full 1,152-scene Chromium regression, and
  evidence retention all completed successfully.
- PIX-010 regression suite: 6 tests passed.
- PIX-010 experiment result digest:
  4e479b899148c6b8a1ebb3c446fd11d76b1f36834db6fb524c82bcfb652c2237.
- Combined evidence artifact:
  pixel-multifield-ground-run, 841,328 bytes,
  SHA-256 663dea9e354579b053ebe6442a9e9806b944d2a40f5940126a6ac1894ee014b7.

| Intention | Candidate stable classes | Dense dispatches | Adaptive dispatches | Downstream dispatch reduction |
|---|---:|---:|---:|---:|
| Current view | 1 | 64 | 8 | 87.50% |
| Presence inspection | 2 | 256 | 144 | 43.75% |
| Trajectory tracking | 3 | 576 | 143 | 75.17% |

These are reference-experiment counts, not measured wall-clock improvements.
All source cells were still extracted and inspected by the tokenizer. The
reduction applies only to the number of downstream observer dispatches.

## 6. Acceptance conditions

The runner fails unless all of the following hold:

1. All four candidate hidden states have identical initial rendered bytes.
2. Current-view, presence-inspection, and trajectory-tracking produce
   respectively 1, 2, and 3 stable classes over the candidate initial states.
3. Presence is distinguished by reveal.
4. Opposite present-target trajectories are distinguished by tick then reveal.
5. Absent states with different hidden direction remain observationally merged.
6. Every adaptive token verifies and all source-unit IDs are retained exactly
   once and in order.
7. Every Intention receives the same initial visual source digest.

## 7. Interpretation and limits

PIX-010 is a finite, deterministic proof-of-contract experiment. It
demonstrates task-relative state distinctions and token boundaries on its
declared 64-state world. It does not establish general-purpose visual
understanding, learned planning, camera integration, native/GPU execution,
real-time performance, or accuracy on natural images.

The fixture uses a single RGB observation channel and a small, supplied action
alphabet. Its transition table is an oracle for action semantics; it is not an
observer input. The quotient result is exact only for the supplied finite
states, actions and rendered-byte test.

Most importantly, fewer adaptive tokens do not mean fewer source measurements.
PIX-010 currently demonstrates reduced downstream dispatch with evidence
preservation. A later native experiment must measure whether that saving
exceeds the actual cost of feature extraction, refinement, and memory updates.

## 8. Reproduction

From the repository root:

~~~sh
python -m unittest discover \\
  -s experiments/pixel_multifield/predictive_adaptive_language \\
  -p 'test_*.py' -v

python experiments/pixel_multifield/predictive_adaptive_language/run_experiment.py \\
  --output /tmp/pixel-010-predictive-adaptive-language.json
~~~

The integrated PIX multifield workflow runs PIX-010 tests and the deterministic
experiment, retaining its JSON artifact alongside the established PIX-001
through PIX-009 evidence.

## 9. Next experiment

The next useful extension is to replace the supplied finite action words with
candidate affordances extracted from a rendered interface, then admit an
action only when its preconditions, execution receipt, and successor visual
evidence are bound to the same source/Ground/Intention revision.

That experiment should also measure end-to-end work: source acquisition,
feature extraction, tokenization, observer dispatch, refinement, evidence
admission, and structural-memory update. Only that accounting can establish
whether the adaptive representation improves total system efficiency.
