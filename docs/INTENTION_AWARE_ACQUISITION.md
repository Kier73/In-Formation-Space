# Intention-aware acquisition and recursive resource scheduling

**Status:** design contract and integration plan; no learned policy or multi-source runtime claim is made here.

## Why this layer is next

The adaptive byte observer currently optimizes a single implicit utility: structural contrast and gap refinement, with Structural Vision novelty as an advisory modifier. The synthetic equal-budget results already show why that cannot be treated as universal: boundary recall and broad region coverage diverge on the offset-boundary fixture.

The acquisition objective must therefore be explicit, versioned, and bound into each plan. An Intention is not merely a label attached after acquisition; it defines which distinctions are worth spending the next observation budget to resolve.

## Objective families

The first implementation should remain deterministic and integer-only:

- **boundary-inspection** — prioritize unresolved gaps between observations with high structural contrast; report boundary-adjacent recall and false boundary indications.
- **coverage-survey** — prioritize spatially under-observed regions; report distinct ground-truth regions, coverage dispersion, and time-to-first-region.
- **classification-survey** — prioritize windows whose observed byte signatures are unlike already observed signatures, while retaining spatial coverage; report signature-cluster coverage separately from semantic accuracy.
- **task-predicate** — defer until a PIX-009 Ground/Intention predicate can expose a machine-readable marginal sufficiency or unresolved-predicate signal. Do not infer task success from novelty alone.

The first three are acquisition heuristics, not semantic classifiers. The fourth must be driven by explicit task contracts, not invented by the range planner.

Every objective is identified by `objective_id` and positive `objective_revision`. The canonical objective definition (including integer weights and tie-break rules) is hashed. A range plan binds that digest, source revision, Ground, Intention revision, byte budget, and any Structural Vision hint digest. Replaying a plan under changed objective inputs must fail verification just as a stale source revision does.

## Epistemic and execution boundaries

1. FileVisor remains the authority for source identity, range admission, revalidation, retained reads, and actual byte/request accounting.
2. The byte observer records only exact acquired ranges. No objective score, predicted feature, or Structural Vision novelty receipt becomes an observation.
3. Structural Vision may rank already observed evidence as predictive attention. It cannot satisfy a PIX-009 predicate or create evidence for an unobserved range.
4. PIX-009 Ground and Intention predicates define what counts as sufficient for a task. The acquisition objective only proposes where to spend remaining observation budget.
5. An objective change creates a new plan identity. It does not retroactively reinterpret old observations; old observations remain source-pinned evidence and may be re-evaluated under a new Ground/Intention revision where that contract permits it.

## E-CPU composition: many sources, one bounded observer fabric

E-CPU FAB-014 already provides the right primitive for allocating observation work across recursive scopes. Its `mailcpu/attention.py` planner is sparse, deterministic, advisory, and digest-bound. It allocates a four-dimensional integer vector:

- scheduler quanta,
- resident mappings,
- communication/message units,
- observation units.

Offers bind a recursive machine/process scope, revision, upstream evidence digest, readiness, and indivisible resource demand. The planner enforces componentwise limits at every ancestor and uses least-served selection with stable ties. It explicitly does not confer permission, commit work, or supply durable service history.

The In-Formation-Space integration should adapt each eligible FileVisor source-session round into one E-CPU offer. Suggested scope:

`machine_scope(source_machine_id, "filevisor", source_session_id, "observe")`

The observation demand is the proposed byte/window quantum normalized to a declared observation unit; communication demand is the expected range-request count; resident mapping demand is the temporary interpreter working-set reservation; scheduler quanta are the bounded processing allowance. The exact mapping must be versioned and measured rather than silently treating bytes, pages, and CPU quanta as interchangeable.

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
2. Add a canonical `ObservationObjective` value object and bind its digest/revision into `AdaptiveRangePlan`.
3. Implement the three deterministic objective scorers; preserve the current scorer as the baseline.
4. Add held-out equal-budget benchmarks that report both boundary and coverage outcomes.
5. Add a multi-source adapter that creates E-CPU FAB-014 offers and independently validates grants before FileVisor I/O.
6. Add restart tests proving completed observation work is replayed from verified receipts when valid and re-read only when revalidation requires it.

## Source references

- E-CPU `docs/FAB_013_NATIVE_ATTENTION_COMPOSITION.md`
- E-CPU `docs/FAB_014_RECURSIVE_ATTENTION.md`
- E-CPU `mailcpu/attention.py`
- In-Formation-Space `experiments/adaptive_observation/adaptive_observer.py`
- In-Formation-Space `experiments/adaptive_observation/filevisor_bridge.py`
- Structural Vision bridge `experiments/adaptive_observation/structural_vision_bridge.py`
