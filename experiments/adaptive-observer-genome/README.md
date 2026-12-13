# AOG — Adaptive Observer Genome

**Project:** AOG-001, immutable observer program with gated, resumable measurement  
**Status:** AOG-001 through AOG-007 implemented; AOG-007 adds revision-aware streaming observations, committed-result replay, mixed-revision refusal, and a real child-process crash/recovery test. Combined CI independently audits AOG-001, AOG-005, AOG-006 and AOG-007.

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
python experiments/adaptive-observer-genome/run_experiment.py --output experiments/adaptive-observer-genome/results/aog001.json
python experiments/adaptive-observer-genome/audit_aog001.py experiments/adaptive-observer-genome/results/aog001.json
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
| **AOG-001 — done** | Can an immutable program suspend on a missing field and resume under a verified overlay? | Exact finite fixture; stale Ground/source/Intention rejection; separate result auditor. |
| **AOG-002 — done** | When does an activated observer become a reusable state representation rather than a task-sufficient output? | Exact finite partition refinement and a nontrivial behavioural quotient. |
| **AOG-003 — done** | Does the same genome retain semantics across independent realizers? | Independent JavaScript realizer and cross-runtime checkpoint continuation. |
| **AOG-004 — done** | Can approximate/compressed numeric observers adapt without losing task properties? | Nested interval precision; future-transition-aware refinement; exact-oracle checks. |
| **AOG-005 — done** | Can distinct representations form an intention-directed operational atlas? | Binary, nonlinear, character and one-hot charts; transition/observer commutation; path independence; costed selection; independent audit. |
| **AOG-006 — done** | Can lossy and partial representations participate in a verified atlas? | Observer-relative partial chart, explicit counterexample witnesses, minimal missing-bit recovery, and distinct semantic/evidence/resource refusal states. |
| **AOG-007 — done** | Can this become a streaming observer with durable recovery? | Revision-pinned field streams, append-only receipts, committed/unpublished replay, source-change invalidation, mixed-revision refusal, and child-process termination/recovery. |
| **AOG-008 — next** | Can the same observer plan adaptively negotiate source capabilities, access rights, and resource budgets across real source adapters? | Typed source-adapter contract, current-authority revalidation, bounded reads, and explicit retention/artifact references. |

## AOG-006 — observer-relative partial charts

AOG-006 deliberately forgets one source coordinate. The exact four-bit Ground is projected to the three-bit chart (a,b,c); each chart value denotes two possible source states differing only in d. This chart is not globally invertible, but it is exact for the observer parity_abc = a XOR b XOR c and for all four coordinate-flip transitions after projection. The flip_d action becomes the identity on the quotient.

A second intention, bit_d = d, exposes the limit. Both members of every chart fibre have the same retained representation but different outputs. The system returns an explicit obstruction pair and identifies d as the one missing witness bit. It never selects one fibre member by convention. Supplying a verified d observation upgrades the chart to the exact four-bit state.

The result protocol keeps three failure meanings separate: a semantic obstruction means the available representation provably merges states the intention distinguishes; insufficient evidence means the fibre claim was not verified; budget refusal means the requested check was not admitted by the resource budget. Neither evidence nor budget refusal is reported as semantic impossibility.

**Exhaustive result:** 16/16 observer checks, 64/64 transition commutation checks, 8/8 fibre obstruction witnesses, and 16/16 witness upgrades. The independent auditor reconstructs the finite fixture without importing the producer. This is a finite exact result, not a general theorem for arbitrary lossy encoders.

[AOG-006 specification](./AOG006.md) · [Implementation](./aog006.py) · [Independent auditor](./audit_aog006.py) · [Recorded result](./results/aog006.json)


## AOG-007 — revision-aware streaming observer and recovery

AOG-007 turns the partial-observer result into a small recoverable streaming runtime. The source is external to the session; the session retains revision-pinned field receipts, an append-only hash-chained event history, semantic operation commits, a stream cursor, and a bounded checkpoint. The source bytes/snapshot are not copied into the checkpoint.

The fixture begins at source revision r1 with (a,b,c,d) = (1,0,1,0). It streams only a,b,c for parity_abc, commits the result, and checkpoints at the committed-but-unpublished cut. While suspended, the external source advances to r2 = (0,1,1,1).

On restore, the checkpoint and event prefix are verified before continuation. Revalidation marks the old a,b,c observations stale but retains them as historical evidence. The already-committed r1 result is replayed with zero backend entries and can be published only with an explicit historical marker. A changed bit_d intention then acquires only d from r2. When a later intention requires all four fields, an attempted join of r1 a,b,c and r2 d is refused; the runtime acquires current r2 a,b,c and reuses current r2 d instead.

**Exhaustive fixture accounting:** 3 r1 field reads, 4 r2 field reads, 3 semantic commits, and no backend re-entry for the replay. The complete AOG suite now passes 70 unit tests; the AOG-007 set includes an actual child-process kill and checkpoint restore. The final r2 parity is 1. The independent auditor reconstructs the event chain and operation identities without importing the producer.

The suite also launches a real child interpreter, waits for it to fsync a checkpoint after commit and before publication, kills it, and restores the committed-but-unpublished state. This is an OS-process termination test on a local filesystem, not a power-loss or authenticated remote-storage proof.

[AOG-007 specification](./AOG007.md) · [Implementation](./aog007.py) · [Independent auditor](./audit_aog007.py) · [Crash worker](./aog007_crash_worker.py) · [Recorded result](./results/aog007.json)

## Boundaries and next stage

AOG-007 composes the AOG-006 partial-chart obstruction with revision-aware observation and the E-CPU/FileVisor recovery pattern. The next step is to replace the fixture's source registry with a typed adapter contract: source validators, current capability checks, bounded read plans, explicit evidence retention, and adapter-specific recovery semantics. A digest is still only an integrity check; production needs authenticated authority and anti-rollback controls.

The four read-only repositories S.A.V.C.E, vDNA-Lang, VLD-Genomic-Algebra and I_Star remain unchanged.
