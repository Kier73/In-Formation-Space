# Intention-aware acquisition and recursive resource scheduling

**Status:** design contract and integration plan; no learned policy or multi-source runtime claim is made here.

## Why this layer is next

The adaptive byte observer currently optimizes a single implicit utility: structural contrast and gap refinement, with Structural Vision novelty as an advisory modifier. The synthetic equal-budget results already show why that cannot be treated as universal: boundary recall and broad region coverage diverge on the offset-boundary fixture.

The acquisition objective must therefore be explicit, versioned, and bound into each plan. An Intention is not merely a label attached after acquisition; it defines which distinctions are worth spending the next observation budget to resolve. Importantly, this repository already has a stronger starting point than a new hand-built objective scorer: PIX-013 (task-relative inquiry) and PIX-014 (empirical inquiry economics) are implemented and exercised in the same CI workflow. The acquisition layer should adapt those systems, not clone their planning logic.

## Objective families

The first implementation should reuse the existing PIX inquiry stack:

- **PIX-013 / Trial-08** already builds an exact intervention-aware Pareto frontier over a bounded visual Ground. It chooses probe policies by what the Intention needs to distinguish, checks action admissibility across surviving hypotheses, and can explicitly refuse an unresolved task. Its cost dimensions keep observation and intervention separate.
- **PIX-014** binds measured operation spans to task-relative probe costs. It requires repeated successful samples, records the clock actor/segment and p90 provenance, and refuses to invent missing cost values. Measured nanoseconds remain separate from symbolic intervention units.
- **E-CPU IOS-001 / intention_sufficiency.py** supplies an exact finite-Ground minimum-cost sufficient feature set, while **IOS-002 / intention_observer_bridge.py** binds selected features to native observer contracts and receiver-admitted receipts. Those are useful contracts for translating task sufficiency into acquisition predicates, but their bounded finite model and receiver requirements must be preserved.

The initial range-acquisition adaptation should remain deterministic and integer-only:

- **boundary-inspection** — prioritize unresolved gaps between observations with high structural contrast; report boundary-adjacent recall and false boundary indications.
- **coverage-survey** — prioritize spatially under-observed regions; report distinct ground-truth regions, coverage dispersion, and time-to-first-region.
- **classification-survey** — prioritize windows whose observed byte signatures are unlike already observed signatures, while retaining spatial coverage; report signature-cluster coverage separately from semantic accuracy.
- **task-predicate** — defer until a PIX-009 Ground/Intention predicate can expose a machine-readable marginal sufficiency or unresolved-predicate signal. Do not infer task success from novelty alone.

The first three are acquisition heuristics, not semantic classifiers. The fourth must be driven by explicit task contracts, not invented by the range planner. For PIX-013/014, boundary, coverage, and classification probes should be treated as *candidate measurement operators* whose utility is determined by the actual Intention's surviving-hypothesis partition and empirically bound cost—not by hard-coded names alone.

Every objective is identified by `objective_id` and positive `objective_revision`. The canonical objective definition (including integer weights and tie-break rules) is hashed. A range plan binds that digest, source revision, Ground, Intention revision, byte budget, and any Structural Vision hint digest. Replaying a plan under changed objective inputs must fail verification just as a stale source revision does.

## Epistemic and execution boundaries

1. FileVisor remains the authority for source identity, range admission, revalidation, retained reads, and actual byte/request accounting.
2. The byte observer records only exact acquired ranges. No objective score, predicted feature, or Structural Vision novelty receipt becomes an observation.
3. Structural Vision may rank already observed evidence as predictive attention. It cannot satisfy a PIX-009 predicate or create evidence for an unobserved range.
4. PIX-009 Ground and Intention predicates define what counts as sufficient for a task. PIX-013's finite inquiry frontier and PIX-014's measured probe-cost model should determine which visual distinction is worth acquiring; the byte-range objective only translates that into candidate remote ranges. E-CPU IOS-001/002 is the reference for a separate exact sufficiency and native observer-receipt path.
5. An objective change creates a new plan identity. It does not retroactively reinterpret old observations; old observations remain source-pinned evidence and may be re-evaluated under a new Ground/Intention revision where that contract permits it.

## E-CPU composition: many sources, one bounded observer fabric

E-CPU already contains a more complete intention-aware Internet ranking primitive than the first design pass accounted for: **INTERNET-008** (`mailcpu/internet_distinguishability_attention.py`). It composes actual VGI `score_partial_probe` counterfactual distinguishability with native E-CPU `plan_sufficiency` over a receiver-supplied finite Ground. It ranks only already-qualified native candidates; it binds the exact Ground/context and local authority digest; and its tests demonstrate that the structurally broadest first probe can differ from the probe that best resolves the Intention. It also explicitly keeps expected-gain estimates out of ranking when the VGI scenario weights do not support them. This is the preferred upstream candidate-ranking engine for source selection, subject to its bounded hypothetical-model and receiver-owned capability limits. Do not rebuild its VGI/E-CPU sufficiency logic inside FileVisor.

The intended composition is now three distinct decisions:

1. **Which source/operation should be inspected next?** Reuse INTERNET-008's receiver-installed VGI + E-CPU sufficiency ranking over already-qualified candidate offers, where its finite Ground and offer contracts accurately model the source task.
2. **Which byte ranges inside that source are most useful?** Use PIX-013's task-relative inquiry frontier and PIX-014's empirically bound measurement costs to select a probe, then translate its declared evidence partition into candidate range priorities. Structural Vision may contribute advisory local attention only from already observed windows.
3. **When may the next source-session round consume resources?** Use FAB-014's recursive least-served allocation over the source-session offers.

These decisions must not be collapsed into one opaque score. Their separate digests, cost dimensions, and evidence grades remain visible in the combined plan.

E-CPU FAB-014 already provides the right primitive for allocating observation work across recursive scopes. Its `mailcpu/attention.py` planner is sparse, deterministic, advisory, and digest-bound. It allocates a four-dimensional integer vector:

- scheduler quanta,
- resident mappings,
- communication/message units,
- observation units.

Offers bind a recursive machine/process scope, revision, upstream evidence digest, readiness, and indivisible resource demand. The planner enforces componentwise limits at every ancestor and uses least-served selection with stable ties. It explicitly does not confer permission, commit work, or supply durable service history.

The In-Formation-Space integration should adapt each eligible FileVisor source-session round into one E-CPU offer. Suggested scope (after collision-checked receiver-side identity allocation):

`machine_scope(machine_id_24, "filevisor", "session_<stable-id>", "observe")`

The observation demand is the proposed byte/window quantum normalized to a declared observation unit; communication demand is the expected range-request count; resident mapping demand is the temporary interpreter working-set reservation; scheduler quanta are the bounded processing allowance. The exact mapping must be versioned and measured rather than silently treating bytes, pages, and CPU quanta as interchangeable.

The existing `machine_scope()` API does **not** accept arbitrary source strings: it requires a receiver-assigned 24-bit integer identity, then appends bounded path labels matching `[A-Za-z0-9_-]`. FileVisor therefore needs a collision-checked identity registry that maps `(source_id, session_id)` to stable machine IDs; do not truncate or hash source IDs into 24 bits without collision resolution. Use a prefix-free leaf such as `machine_scope(machine_id, "filevisor", "session_<stable-id>", "observe")`. Each offer's `revision` is the monotone session-round revision, and `evidence` is the SHA-256 digest of a canonical snapshot binding the FileVisor source pin, Ground/Intention revision, objective digest, current session receipt, and readiness. `epoch` is the scheduling round. `service` is computed from completed, independently verified observation receipts at each scope; it is not incremented merely because an offer was granted. `verify_plan()` must be called with the exact same offers, capacities, limits, epoch, and service snapshot before acting on the advisory grants.

The offer's evidence digest should bind the current FileVisor revision pin, session receipt, Ground/Intention revision, objective digest, and readiness evidence. E-CPU's allocator then chooses among ready source rounds subject to root and prefix limits. FileVisor still independently admits each selected read. A returned E-CPU grant is not a capability and does not authorize I/O.

Completed service counts must be derived from actual committed work receipts, not from a replayed plan. If a process restarts, the E-CPU execution ledger/DAG should distinguish an already committed observation operation from re-delivery of its result; the source should only be reread when its revision or retained evidence cannot be revalidated.

## Evaluation protocol

Compare at least these policies under identical total bytes, request ceilings, and wall-clock budgets:

1. fixed uniform sampling,
2. current structural contrast/gap refinement,
3. boundary-inspection objective,
4. coverage-survey objective,
5. classification-survey objective,
6. E-CPU least-served multi-source allocation with each of 2–5 as the per-source policy.

Use deterministic synthetic fixtures first, then revision-pinned real sources with independently declared ground truth. Hold out fixture families from objective-weight tuning. Report both task utility and acquisition cost: byte count, range requests, distinct regions, boundary recall, coverage dispersion, objective-specific predicate progress, time-to-first-useful-observation, and starvation/fairness debt across sources. Publish failures and mixed outcomes rather than selecting only favorable fixtures.

## Immediate hardening completed in this branch

The Structural Vision evidence locator parser now requires the locator's source path to match the source ID carried by its PIX-009 token. Previously it checked only the generic `source-range://` prefix and byte-coordinate alignment; a token with a mismatched source path could therefore be projected onto a window index from the wrong source namespace. This check is an integrity constraint, not publisher authentication.

## Implementation sequence

1. Land the source-identity locator hardening and regression test.
2. Add a canonical acquisition-intention binding that carries the PIX-013 model/plan digest, PIX-014 cost-profile digest, PIX-009 Ground/Intention revision, and the selected range objective into `AdaptiveRangePlan`.
3. Build a probe-to-range adapter: project PIX-013's surviving-hypothesis distinctions and PIX-014's measured costs into candidate range priorities. Do not duplicate the Trial-08 frontier or convert nanoseconds into observation bytes without an explicit calibrated mapping.
4. Add held-out equal-budget benchmarks that report both task-resolution progress and structural coverage/boundary outcomes.
5. Add a multi-source adapter that creates E-CPU FAB-014 offers and independently validates grants before FileVisor I/O.
6. Add restart tests proving completed observation work is replayed from verified receipts when valid and re-read only when revalidation requires it.

## Source references

- E-CPU `docs/FAB_013_NATIVE_ATTENTION_COMPOSITION.md`
- E-CPU `docs/FAB_014_RECURSIVE_ATTENTION.md`
- E-CPU `mailcpu/intention_sufficiency.py` and `mailcpu/intention_observer_bridge.py`
- E-CPU `mailcpu/internet_distinguishability_attention.py` (INTERNET-008)
- E-CPU `mailcpu/attention.py`
- In-Formation-Space `experiments/adaptive_observation/adaptive_observer.py`
- In-Formation-Space `experiments/adaptive_observation/filevisor_bridge.py`
- Structural Vision bridge `experiments/adaptive_observation/structural_vision_bridge.py`
