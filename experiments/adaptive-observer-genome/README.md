# AOG — Adaptive Observer Genome

**Project:** AOG-001, immutable observer program with gated, resumable measurement  
**Status:** AOG-001 through AOG-005 implemented; 46 unit tests pass, AOG-001 and AOG-005 independent audits pass, and the combined GitHub Actions workflow is green.  
**Location:** In-Formation-Space / experiments / adaptive-observer-genome

## Research question

Can an intention-specific measurement program remain immutable while the observations it is permitted to perform are activated adaptively—and can that program resume under a changed activation policy without changing the meaning of its result?

AOG studies the adaptive program boundary between a measurement description, its permission state, a concrete interpreter, and the evidence produced by execution. It is not another general-purpose VM, image tokenizer, or model codec.

The key objects are:

- **Observer genome:** immutable, content-addressed instructions plus their typed Intention.
- **Activation overlay:** separately versioned policy listing currently admitted source fields or operations.
- **Realizer / ribosome:** a concrete host interpreter executing the same genome under the overlay and a resource contract.
- **Observation receipt:** evidence binding a result to Ground, source revision, Intention revision, genome, overlay, observations, and costs.

An adaptive update should normally revise the overlay, not rewrite the genome. A new genome is a semantic program revision and needs its own qualification. A digest is an identity/fingerprint, not source authentication or authority to execute.

## What the four new repositories contribute

These projects were examined read-only at the commit-pinned revisions below. Their README/specification claims and verification reports were examined; their complete test suites were not rerun, and no source code was copied into AOG.

| Source | Research contribution | AOG question |
|---|---|---|
| [S.A.V.C.E](https://github.com/Kier73/S.A.V.C.E/tree/7b256c5d42188e4eaf596835047e73c04c2e402c) | Passive compiled structure, event-driven mismatch gates, bounded refinement, held-out certification, exact receipts. | Can a structural trigger request additional observation without silently changing the current answer, and can a policy update be promoted only after scoped verification? |
| [vDNA-Lang](https://github.com/Kier73/vDNA-Lang/tree/e8c95e13b7c3d92fba735c8ecca016efabca2dd5) | Immutable Genome IR separated from host ribosomes; multiple execution profiles; bounded resources; typed refusal; checkpoint/restore; external regulation. | Can one observer program resume under a changed overlay and later target distinct interpreters while preserving semantics? |
| [VLD-Genomic-Algebra](https://github.com/Kier73/VLD-Genomic-Algebra/tree/7a9ea0d83d7590b96309d03f317ed4fe46e2d329) | Representation codecs, exact integer realizations, tensor transforms, precision tiers, empirical task/quality/cost tradeoffs. | Do task-specific error and sufficiency contracts survive a codec change? High cosine or compression alone is not equivalence. |
| [I_Star](https://github.com/Kier73/I_Star/tree/4eaa07793fe673d1637840aca4abd2d3b974022c) | Data/control-plane separation, order-sensitive composition, causal sequence witnesses, explicit policy/rollback boundaries. | When is a causal DAG or typed trace enough, and when is an order-sensitive algebraic witness useful? The 2I register is not treated as a cryptographic digest, MAC, or semantic proof. |

The shared idea is not to merge these systems wholesale. It is to test a layered mechanism: passive measurement first; a bounded trigger when the current view is insufficient; a stable program identity; a separately controlled activation policy; then verification before promotion.

## Relationship to existing In-Formation-Space work

AOG extends rather than duplicates:

- [Adaptive Invariant Substrate v0.02](../../reports/ADAPTIVE_INVARIANT_SUBSTRATE_V0_02.md): Ground, Intention, observer, task-relative sufficiency, and transition congruence.
- [DCP-002](../compositional-measurement-formation/README.md): separates acquired information, derived coordinates, task sufficiency, and reusable transition state.
- [DCP-003](../intervention-aware-asynchronous-measurement/README.md): binds delayed evidence to source/Intention revisions and preserves committed work across a crash boundary.
- [Portable Realization Capsule](../portable-realization-capsule/README.md): carries exact realization bytes and evidence across processes.
- [Semantic-to-neural compilation](../semantic_neural_compilation/README.md): constructs a realization from semantic description with a separate receiver checker.
- [Pixel token dynamics](../pixel_token_dynamics/README.md) and [multifield visual Grounds](../pixel_multifield/README.md): richer future workloads for active, chromatic, spatial, temporal, and intervention-aware observation.

The niche is the **adaptive program boundary**: immutable measurement description + external activation policy + resumable observation + scoped promotion. Existing Grounds, evidence paths, and transport should be reused where possible.

## AOG-001 — finite reference experiment

The Ground contains all states (x, p, r, m) in {0,1}⁴. The task is to predict the next x under a mode-conditioned transition:

- mode 0: y = x XOR p
- mode 1: y = x XOR r

The genome contains both branches. The initial overlay admits x, p, and mode, but not r. Mode 0 completes. Mode 1 reaches LOAD r and returns NEED_OBSERVATION; it must not guess or emit a result. A candidate overlay adds r. The promotion routine exhaustively checks all eight states in the mode-1 slice against the task law. The same genome resumes at the suspended instruction with mode and x already observed.

### Results

| Measure | Result |
|---|---:|
| Complete Ground states checked | 16 / 16 |
| Mode-0 scope | 8 / 8 exact |
| Mode-1 before overlay admission | Refused at missing field r |
| Mode-1 expanded overlay | 8 / 8 exact |
| Incorrect admitted outputs | 0 |
| Suspensions | 1 |
| Source-field reads | 48 |
| Eager all-four-fields baseline | 64 |
| Read reduction vs eager baseline | 25% |
| Unit tests | 12 passed |
| Independent report audit | PASS |

The 25% comparison is against an intentionally eager baseline that reads all four fields for every state. A static mode-aware observer permitted to access both conditional fields could also read three fields per state; AOG-001 does **not** demonstrate a read-count advantage over that stronger baseline. The result demonstrates narrower initial permission, fail-closed refusal at the exact missing-field boundary, scoped activation, and continuation without re-reading values already bound to that source revision.

The independent auditor does not import the producer. It reconstructs all 16 task outputs, both eight-state certificate scopes and their result digests, observed field sets, and aggregate read counts from the serialized report. The local overlay-admission function remains a reference implementation, not a cryptographic authority service.

### Reproduce

From the repository root:

```bash
python -m unittest discover -s experiments/adaptive-observer-genome -p 'test_*.py' -v
python experiments/adaptive-observer-genome/run_experiment.py \
  --output experiments/adaptive-observer-genome/results/aog001.json
python experiments/adaptive-observer-genome/audit_aog001.py \
  experiments/adaptive-observer-genome/results/aog001.json
```

The experiment uses only Python's standard library.

## Research contracts

A later system should keep these distinct: versioned Ground and transition law; typed Intention; immutable genome; activation overlay at an epoch; host realizer; resource/precision contract; evidence and verification context.

A result should be bound to all of them, not merely to a numerical value. Promotion should check:

1. **Intention binding:** exact task and revision.
2. **Ground/source binding:** compatible Ground version and source revision.
3. **Task sufficiency:** the requested result is constant on every relevant indistinguishability fibre.
4. **Transition safety:** reusable navigation state separately satisfies transition congruence; task sufficiency alone is not enough.
5. **Realizer conformance:** each backend preserves typed semantics, refusal behaviour, and bounded resources.
6. **Precision qualification:** approximate numeric realizations carry task-specific error bounds or abstain.
7. **Causal/authority boundary:** order, provenance, receiver admission, and authentication remain separate obligations. A non-Abelian witness does not replace signatures, hashes, authorization, or independent semantic checks.
8. **Recovery identity:** checkpoint resumption requires compatible genome, overlay policy, Ground/source revision, and Intention revision.

## Research programme

| Stage | Question | Deliverable / falsifier |
|---|---|---|
| **AOG-001 — done** | Can an immutable program suspend on a missing field and resume under a verified overlay? | Exact 16-state fixture; stale Ground/source/Intention rejection; separate result auditor. |
| **AOG-002 — done** | When does an activated observer become a reusable state representation rather than a task-sufficient output? | Exact finite partition refinement; eight stable two-state classes; transition-congruence counterexample. |
| **AOG-003 — done** | Does the same genome retain semantics across independent realizers? | Independent JavaScript realizer; 16/16 conformance, 8/8 restricted suspensions, checkpoint continuation. |
| **AOG-004 — done** | Can approximate/compressed numeric observers adapt without losing task properties? | Nested interval precision; future-transition-aware refinement; exact-oracle checks. |
| **AOG-005 — done** | Can distinct representations form an intention-directed operational atlas? | Binary, nonlinear, character and one-hot charts; transition/observer commutation; path independence; costed selection; independent audit. |
| **AOG-006 — next** | Can lossy and partial representations participate in a verified atlas? | Observationally partial chart maps, transport obstructions, bounded precision certificates and refusal witnesses. |\n| **AOG-007** | Can this become a streaming observer with durable recovery? | Reuse FileVisor/E-CPU evidence, operation-ledger, and checkpoint contracts; distinguish replay from re-reading changed source. |

## Boundaries

AOG-001 is a finite synthetic Boolean fixture; its exhaustive result applies only to the declared 16 states and Intention. The checkpoint is in-memory; crash durability, remote transport, and exactly-once external effects are not tested. No vDNA binary codons, VLD model container, SAVCE hardware detector, or I-Star algebra table is used yet; these remain possible future adapters. Zero-float exactness is not automatically superior to approximate realization. Neural cosine, compression ratio, group invariant, and cryptographic digest are different evidence types. The fixture does not establish a universal adaptive observer theorem.

## Revisions reviewed on 2026-12-13

- S.A.V.C.E: `7b256c5d42188e4eaf596835047e73c04c2e402c`
- vDNA-Lang: `e8c95e13b7c3d92fba735c8ecca016efabca2dd5`
- VLD-Genomic-Algebra: `7a9ea0d83d7590b96309d03f317ed4fe46e2d329`
- I_Star: `4eaa07793fe673d1637840aca4abd2d3b974022c`
- In-Formation-Space base reviewed: `ef35cf12cd635d914c33b9d9d2e919a98a059432`

All four source repositories were left unchanged.


### AOG-002 interpretation refinement — a surviving symmetry

The computed stable quotient is **eight classes of two states**, not sixteen singletons. The paired states have identical mode and differ by complementing x, p, and r together. This transformation preserves the task output and commutes with each coordinate-flip action at the quotient level. It therefore survives as a nontrivial behavioural symmetry.

This is a more useful result than a singleton quotient: transition-safe compression is possible here, but only after refining away distinctions that affect future behaviour while retaining the global complement symmetry. The two-state classes are equivalence classes, not evidence that the hidden concrete state can always be recovered.


### Continuous verification record

The repository workflow `.github/workflows/adaptive-observer-genome.yml` runs the combined unit suite, rebuilds and independently audits the AOG-001 report, and executes AOG-002. The run for commit `c3aede63b0320974757ba06cae9708917cd04a54` completed successfully: 20 tests passed, AOG-001 audit PASS, AOG-002 runner PASS. [Workflow run](https://github.com/Kier73/In-Formation-Space/actions/runs/49126460143).


## AOG-003 — independent realizer conformance

AOG-003 adds a second implementation of the AOG-001 instruction semantics in JavaScript, independent of the Python interpreter. The Python harness supplies the immutable instruction stream and all 16 Ground states to the JavaScript realizer, then compares result values, observed fields, and field-read counts against the Python reference.

It also checks all eight mode-1 restricted-overlay cases: the JavaScript interpreter must suspend at the missing `r` observation rather than guess. Finally, Python creates a suspended checkpoint, verifies the expanded overlay, and the JavaScript interpreter resumes from that checkpoint. The resumed result and observation accounting must match the Python continuation.

**Result:** 16/16 complete states match; 8/8 restricted mode-1 states suspend correctly; cross-runtime checkpoint continuation passes. The GitHub Actions run completed successfully with 21 unit tests, the independent AOG-001 report audit, AOG-002, and AOG-003 all passing.

[Open AOG-003 source](./aog003_realizer.mjs) · [Open Python cross-realizer harness](./run_aog003.py) · [Successful workflow run](https://github.com/Kier73/In-Formation-Space/actions/runs/49126594554)

This is semantic conformance on one finite Boolean genome. It does not establish equivalent performance, security isolation, malicious-input safety, general language compatibility, or production readiness. The JavaScript harness trusts the Python-side overlay verification result for this experiment; a production receiver must independently validate the certificate and its authority.


## AOG-004 — adaptive precision and representation fidelity

AOG-004 introduces interval-valued observations over a finite 8-bit Ground. Precision tiers (1, 2, 4, 8 bits) produce nested cells, not falsely exact point estimates. A task answer is emitted only when the entire interval agrees. Planned saturating shifts are propagated through the interval; if any future state crosses the task boundary, the observer escalates precision before proceeding.

The key fixture is source value 100 with offsets (0,+40) and task x >= 128. The coarse 1-bit cell [0,127] answers the present task safely as false, but its shifted enclosure [40,167] is ambiguous. At 4 bits, [96,111] shifts to [136,151], allowing the complete plan to answer false then true. This demonstrates that current task sufficiency does not imply future transition sufficiency, and makes uncertainty an explicit REFINE instruction.

The suite checks cell containment and nesting across all 256 values, all single-step answers, and every two-step plan from offsets {-40,-1,0,1,40}, comparing against an exact oracle. It also tests saturation, negative shifts, invalid inputs, and a case that must refine to exact precision.

[Experiment specification](./AOG004.md) · [Implementation](./aog004.py) · [Result generator](./run_aog004.py)

AOG-004 is a finite monotone interval experiment. It does not yet establish correctness for arbitrary nonlinear transforms, vector codecs, learned representations, or continuous domains. The next stage should test coupled vector transforms and distinguish task equivalence, transition congruence, bounded approximation, and representation identity.


AOG-004's trajectory semantics are sequential: each offset is applied to the state produced by the preceding offset. The exact oracle follows the same cumulative path. Saturation clamps both interval endpoints into the Ground, including trajectories wholly beyond either boundary.


## AOG-005 — representation atlas and transport

The initial proposal was revised after examining the public Virtual Layer ecosystem. Existing projects already implement strong bisimulation, future-observer quotients, affine and nonlinear observer coordinates, character/one-hot representations, exact precision certificates, cross-realizer law transport, and intention-relative representation selection. AOG-005 therefore tests their missing common integration contract rather than duplicating another constructor.

The fixture has sixteen source states and four bit-flip actions. It exposes the same Ground through four exact representations: binary source bits; a reversible nonlinear chart e = d XOR (a AND b AND c); sign characters over F_257; and a sixteen-dimensional one-hot basis. Three observer intentions have different readout complexity. The nonlinear chart makes one task a direct coordinate, while the binary chart makes another task a direct coordinate.

The experiment exhaustively checks:
- 16 source-state round trips in each of four representations;
- 256 pairwise transport identities;
- 256 action/representation commutation identities;
- 192 observer naturality identities;
- 1,024 two-hop path-independence identities.

All checks pass. The symbolic cost selector chooses the nonlinear chart for the sheared-bit observer, but the binary chart for the original-d observer. This is the intended result: there is no single universally preferred representation in the fixture. Costs include conversion, transition, readout and a fixed symbolic verification charge; they are not wall-time measurements.

[Public ecosystem review and revised research plan](./AOG005_ECOSYSTEM_REVIEW.md) · [Specification/implementation](./aog005.py) · [Independent auditor](./audit_aog005.py) · [Recorded result](./results/aog005.json) · [Successful workflow run](https://github.com/Kier73/In-Formation-Space/actions/runs/49130518127)

The independent auditor does not import the producer. It reconstructs all states, representation maps, action laws, observers, path identities and cost selections from the declared experiment. The result is exact for this finite fixture; it is not a universal representation-selection theorem or a hardware benchmark.
