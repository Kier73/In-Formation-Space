# Adaptive Invariant Substrate for Procedural Measurement

**Version:** 0.02  
**Status:** Revised research specification. The terminology and architecture have been reconciled with existing Virtual Layer and In-Formation-Space work. DCP-001 is an executed, exact finite experiment supporting one narrow correction to the probe-selection rule. The broader framework remains a set of hypotheses and research contracts, not a validated universal theory.

## 1. Purpose

This specification describes a process for discovering useful measurements across multiple representations without confusing representational agreement with truth, compression with explanation, or a convenient state summary with a sufficient one.

The central proposal is:

> Use differences between representations to generate candidate distinctions; retain a distinction only when it is relevant to a declared intention, supported by admissible evidence, and preserved by the transformations needed for the intended operation.

The phrase **invariant substrate** names the structure that remains usable across a declared family of representations and operations. It does not assert that one universal, observer-independent substrate has been found. Operationally, the substrate is a collection of versioned Grounds, task-relative observation contracts, and independently checkable relationships between them.

The desired output is a **qualified measurement**: an observer projection or derived coordinate that contributes information needed by an explicit task, within stated cost and evidence boundaries. It need not be globally novel, invertible, or useful to every observer.

## 2. Premises and their status

| ID | Premise | Status and qualification |
|---|---|---|
| P1 | Relations such as distinguishability, transition, composition, and observation are often more portable than domain-specific labels. | **Working hypothesis.** Portability must be demonstrated by an explicit mapping and preserved property. |
| P2 | A representation can often be treated as a coordinate lens over a declared domain. | **Useful model, not universal identity.** Not every representation is an invertible coordinate system; projections can be partial, stateful, noisy, or lossy. |
| P3 | Different formalisms sometimes reconstruct equivalent computational structure. | **Empirically supported in bounded cases.** Independent implementations, source lineage, and the scope of each equivalence must be recorded. Similar notation alone is not independent convergence. |
| P4 | No representation is optimal for every task and environment. | **Accepted design constraint.** The intended task, observer, controller class, and resource model determine relevance. |
| P5 | A finite observer cannot generally enumerate an unbounded domain. | **Structural limitation.** Symbolic navigation can avoid replay when an admitted law or representation permits it; it does not make every unbounded problem compact or cheaply navigable. |

A finite trace can support a hypothesis or held-out prediction. It does not identify an unrestricted law unless the model family, completeness conditions, or an independent proof closes the alternatives. Unknown and ambiguous cases remain explicit outcomes.

## 3. Canonical vocabulary

The terms below align the specification with the existing Virtual Layer contract. They are intended to avoid creating a competing vocabulary for concepts already present in the repositories.

| Term | Meaning in this specification |
|---|---|
| **Intention** | A typed request: desired result or behavior, horizon, permitted operations and measurements, controller/realization constraints, evidence requirements, and resource budget. |
| **Ground** | A versioned domain contract containing its description grammar, state space, admitted transition relation, invariants, observer projections, cost model, supporting witnesses, and schema version. |
| **Ground version** | Identity of the domain/law/semantic contract. It changes when those semantics change, not on every ordinary state transition. |
| **State revision** | A particular committed state under a fixed Ground version. |
| **Coordinate** | A logical location within an admitted Ground, such as a byte offset, instruction coordinate, orbit index, or model position. |
| **Coordinate lens** | A declared encoding/decoding or projection between a source domain and a representation. It may be exact, partial, approximate, or lossy. |
| **Observer** | An entity with an admitted projection or query. The observer's identity and its mathematical projection are separate facts. |
| **Observation** | A scoped result of applying a projection/query to a source at a particular revision or epoch. |
| **Interpreter / realizer** | A concrete implementation that answers an observation or realizes an admitted transition. |
| **Translation / Ground morphism** | A typed map between representations or Grounds, with explicit preservation obligations. It is not presumed invertible. |
| **Structural memory** | An exact sufficient representation that retains the distinctions required by a declared observation or transition contract. |
| **Receipt / witness** | A scoped record supporting a claim about identity, revision, observation, effect, or verification. A digest alone is neither source authentication nor proof of arbitrary semantic equivalence. |
| **Admission** | Receiver-owned checks of capability, authority, preconditions, policy, and evidence before an operation or result is accepted. |
| **Pathway** | A typed communication route. Reachability over a pathway does not itself confer execution authority. |

### 3.1 Ground contract

Use the existing Virtual Layer shape:

\[
\mathcal G = (\mathcal L,\Sigma_{\mathcal G},\Delta_{\mathcal G},
\mathcal I_{\mathcal G},\mathcal O_{\mathcal G},\mathcal C_{\mathcal G},
\mathcal E_{\mathcal G},\nu_{\mathcal G}).
\]

Here \(\mathcal L\) is the typed description language; \(\Sigma_{\mathcal G}\) the described state space; \(\Delta_{\mathcal G}\) the admitted transition relation over typed actions; \(\mathcal I_{\mathcal G}\) the invariants; \(\mathcal O_{\mathcal G}\) the bounded observer projections; \(\mathcal C_{\mathcal G}\) the cost model; \(\mathcal E_{\mathcal G}\) the evidence and witness contract; and \(\nu_{\mathcal G}\) the schema version.

An Intention \(\mathcal T\) selects which parts of a Ground matter. A Ground can support multiple intentions; a particular observation quotient need not.

**Do not conflate Ground version and state revision.** A different state under the same transition law is normally a new state revision. A changed law, domain, or semantic contract requires a new Ground version and a migration/refinement relationship if continuity is claimed.

## 4. Representations, observations, and invariants

### 4.1 A chart is a typed lens, not automatically a bijection

A representation \(\Lambda\) should declare at least:

\[
\Lambda=(D_\Lambda,\Sigma_\Lambda,\operatorname{lift}_\Lambda,
\operatorname{lower}_\Lambda,\epsilon_\Lambda),
\]

where \(D_\Lambda\) is the admitted source domain, \(\Sigma_\Lambda\) is the representational space, and \(\epsilon_\Lambda\) records the error/loss contract when exact reconstruction is not promised.

For a lossless lens, require the exact round trip on its declared domain:

\[
\forall x\in D_\Lambda,\qquad
\operatorname{lower}_\Lambda(\operatorname{lift}_\Lambda(x))=x.
\]

For a partial or lossy lens, state the domain, retained observations, and reconstruction boundary. Do not call a lossy projection “faithful” merely because it round-trips a summary of itself.

### 4.2 Invariants are preservation claims with scope

A property \(P\) is invariant under a translation only relative to a declared source/target domain and map. For a state map \(\phi:\Sigma_A\to\Sigma_B\), a deterministic transition-preservation obligation may be written:

\[
\phi(\Delta_A(s,a))=\Delta_B(\phi(s),\alpha(a)),
\]

where \(\alpha\) is the declared action translation and both sides are defined. For partial transitions, the enabled-action sets must also be preserved. For nondeterministic transitions, compare the admitted successor sets or the stronger relation required by the task.

For an observation translation \(\rho\), require the corresponding observation diagram to commute:

\[
O_B(\phi(s))=\rho(O_A(s)).
\]

These are separate claims. A chart may preserve one observation while failing to preserve future behavior; it may preserve a task result while not preserving the full state.

### 4.3 The signature is a diagnostic, not a certificate

A finite chart signature can summarize useful features:

```text
Signature = {
  observation_partition,
  typed_actions_and_enabledness,
  transition_or_successor_structure,
  commuting_relations_where_defined,
  cycles_and_orbit_witnesses,
  bounded_reachability,
  task_relevant_outputs,
  evidence_scope
}
```

The signature is useful for candidate comparison and indexing. Isomorphism of two finite signatures is not, by itself, proof that two unknown systems are semantically equivalent. A verifier must check the underlying transition/observation contract or supply a complete proof for the declared finite domain. Budget exhaustion returns `unknown`, not `equivalent`.

## 5. Distinction, quotient, and task sufficiency

A chart's observation \(o:\Sigma_{\mathcal G}\to Y_o\) partitions states into fibers:

\[
s\sim_o t\quad\Longleftrightarrow\quad o(s)=o(t).
\]

The partition is meaningful only relative to what the observer is allowed to do and what the Intention asks it to determine.

### 5.1 Intention-relative sufficiency

Let \(T_{\mathcal T,h}(s)\) be the result required by intention \(\mathcal T\) at logical horizon \(h\). The observation \(o\) is sufficient for that intention/horizon when:

\[
\forall s,t\in\Sigma_{\mathcal G},\qquad
 o(s)=o(t)\;\Longrightarrow\;
 T_{\mathcal T,h}(s)=T_{\mathcal T,h}(t).
\]

For a partial Ground, quantify over the explicitly admitted reachable domain, and say so. This condition can hold even when \(o\) is not sufficient to reconstruct the full state or predict every possible next transition.

### 5.2 Transition congruence is a stronger, different obligation

When an observer quotient is itself to be used as a transition system for future navigation, it must preserve the transitions required by the contract. In the deterministic case, a sufficient condition is:

\[
s\sim_o t\Rightarrow
\operatorname{Enabled}(s)=\operatorname{Enabled}(t)
\quad\text{and}\quad
\Delta(s,a)\sim_o\Delta(t,a)
\]

for every admitted action \(a\). A nondeterministic or probabilistic Ground needs the corresponding successor-set or distribution condition.

Do not require transition congruence when the Intention only needs a particular result and task sufficiency is proved. Conversely, do not use task sufficiency as a license to execute arbitrary future actions from the quotient.

### 5.3 A distinction lattice is task-relative

Combining observations intersects their equivalence relations and refines the partition. More cells means greater distinguishability, not necessarily greater utility. A new observation can be:

- **task-effective:** it distinguishes states that require different results/actions;
- **task-redundant:** it distinguishes states that the current Intention treats identically;
- **structurally necessary:** it makes a transition quotient valid where it was not before;
- **insufficient:** some states remain indistinguishable despite requiring different outcomes;
- **unknown:** evidence or search budget does not decide the issue.

This is the main correction to raw “novelty by disagreement.” Distinction is not value by itself.

## 6. Composition, return, and nearness

The four primitives from v0.01 remain useful, but their mathematical strength must be qualified.

1. **Distinction.** Equivalence classes are induced by an explicit observation/task contract, not assumed to be globally intrinsic.
2. **Composition.** Operations compose when their typed input/output boundaries match. Associativity and identity produce a monoid. A group is justified only where every admitted move has a valid inverse on the declared domain.
3. **Return.** Cycles and orbits are useful when established by a complete finite exploration or a certified transition law. A repeated finite prefix alone does not prove a cycle in an unknown source.
4. **Nearness.** Reachability and path cost can be represented by a graph, preorder, topology, or metric when the Ground supplies one. Do not impose a metric when only reachability or a costed path is known.

Many useful transitions are **contracting** or many-to-one. Such operations erase distinctions; undo may require an event log, preimage witness, retained input, or may be impossible. External observations can also add information and change the system. A model that assumes all moves are reversible and closed will misdescribe both cases.

## 7. Roles and relations

Roles describe functions in one operation, not permanent object types.

| Role | Function | Output |
|---|---|---|
| **Measurement provider** | Supplies an observation under a declared source and capability contract. | Evidence-bearing observation or explicit unavailable/unknown status. |
| **Observer** | Applies an admitted projection/query to a Ground. | Typed observation with scope and coordinate. |
| **Interpreter / realizer** | Computes a result or realizes an admitted transition. | Result, state revision, or refusal. |
| **Translator** | Implements a typed map between chart/Ground representations. | Morphism plus preservation witnesses or counterexample. |
| **Evaluator** | Measures task value and resource costs under a declared model. | Exact value, estimate, or Pareto profile with scope. |
| **Inquiry planner** | Selects a permitted observation that may resolve a named uncertainty. | Probe intention, cost estimate, and expected distinction. |
| **Binder** | Names a verified recurring composite as a derived operation. | Versioned derived operator, not an unverified new primitive. |
| **Reflector** | Reviews counterexamples, model revisions, and scoring policies. | Append-only hypothesis/revision proposal. |

Core relations include `observes(observer, projection)`, `admits(receiver, operation)`, `translates(G_A → G_B)`, `refines(partition_A → partition_B)`, `factors(task, observer)`, `composes(op_1, op_2)`, `witnesses(claim, evidence)`, `contradicts(claim, counterexample)`, and `binds(sequence → derived_operator)`.

Self-description can be useful, but `contains(S, space)` is not a universal primitive and does not guarantee self-knowledge. A system may maintain a bounded model of itself, its current capabilities, and its own evidence lineage. The scope and blind spots of that model must be stated. A recursion theorem or the ability to encode a program's description does not establish complete self-observation.

## 8. The adaptive loop

The original fixed sequence is retained as a staged dependency order, not a claim that every operation must execute serially. Independent observations and verifications may run in parallel when their contracts permit it.

### Stage 0 — State the Intention and Ground

Declare the target result/behavior, horizon, controller/realizer class, domain, admissible actions, observer capabilities, evidence standard, and budgets. Pin the Ground version and relevant source revision. An intention change may require new distinctions even when the source Ground remains unchanged.

### Stage 1 — Instantiate candidate charts

Seed a pool with unlike but well-described coordinate lenses and observer projections: positional, residue/modular, spectral, graph, geometric, temporal, or domain-specific sensors. Diversity is useful for proposing alternative distinctions; it is not evidence that the sources are independent or that any chart is correct.

### Stage 2 — Acquire and preserve observations

Record the source identity/revision, observer identity, exact question, coordinates/epoch, result, transport evidence, and cost. Distinguish `pending`, `unavailable`, `unknown`, `conflicting`, and a valid observed value. A missing measurement is not a negative measurement.

### Stage 3 — Construct partitions and signatures

Derive observer partitions, transition structure, enabled actions, and bounded signatures. Keep finite-test equivalence distinct from a proof over the whole admitted Ground.

### Stage 4 — Attempt translations

For each relevant pair of charts, propose a typed morphism. Classify it as:

- `EXACT`: preservation proved on the declared domain;
- `CONDITIONAL`: preservation follows under an explicit source/law-family contract;
- `APPROXIMATE`: an explicit error/tolerance contract is checked;
- `REFUTED`: a counterexample violates the obligation;
- `UNKNOWN`: evidence or budget is insufficient.

Run exact round trips only where a genuine inverse is promised. For task-preserving lossy maps, test the required observation/task diagram instead of demanding full-state reconstruction.

### Stage 5 — Test task sufficiency

Ask whether the current observer partition determines the requested result at the required horizon. If the quotient will itself drive future navigation, separately test transition congruence. Retain a concrete pair of indistinguishable states as a counterexample whenever sufficiency fails.

### Stage 6 — Generate and choose probes

Use chart disagreement to *propose* candidate probes, not to rank them by raw size alone. For each probe, estimate or compute:

- which previously indistinguishable pairs it separates;
- which of those pairs are task-critical;
- the change in exact/estimated task value under the declared controller class;
- observation, execution, transport, verification, and retention costs;
- source/observer availability and admission requirements.

For a small finite offer set, solve the exact subset problem and independently verify the optimum. For larger sets, use an explicitly named approximation or bound; do not call a greedy choice globally optimal.

### Stage 7 — Validate the candidate

Use held-out observations or new contexts, counterexample-directed probes, and an independent verifier. A fitted law remains a hypothesis until the declared family and evidence requirements are met. A digest checks content identity, not source authenticity, physical independence, or authority.

### Stage 8 — Promote, bind, or refuse

Promote a distinction only when it improves or is required by the Intention and its evidence/admission boundary is satisfied. Bind recurring composites only when composition and preservation are verified. Otherwise retain as a proposal, mark `unknown`, or refuse the unsupported result.

### Stage 9 — Persist lineage and reflect

Record the Ground version separately from state revisions. Persist the observation/evidence ledger, operation identities, state commits, and a consistent checkpoint boundary where recovery is required. On resume, revalidate source revisions and current authority; replay committed-but-undelivered outputs without repeating committed effects. External side effects are only exactly-once where the actual effect owner provides a durable idempotency/commit contract.

Reflection updates hypotheses and policies append-only. Counterexamples revise a model; they do not silently rewrite the record of why an earlier version was accepted.

## 9. Evaluation: replace the universal scalar score

The v0.01 score

\[
R(c)\,G(c)-K(c)
\]

is not a stable general objective. It multiplies an informal count of domains by a description gain and subtracts a cost that may combine incompatible units. It can reward many weak domains, ignore the task, and make declared cost look measured.

Use a task value and an explicit cost profile instead. For a finite model and a declared policy class \(\Pi_{\mathcal T}\), one possible value is:

\[
V_{\mathcal T}(O)=\max_{\pi\in\Pi_{\mathcal T}}
\mathbb E[U_{\mathcal T}\mid O,\pi].
\]

In a deterministic survival task this can be an exact rational probability; other tasks require their own explicit utility/result contract. The marginal contribution of a candidate observation is:

\[
\Delta V_{\mathcal T}(q)=V_{\mathcal T}(O\cup q)-V_{\mathcal T}(O).
\]

Record costs as a vector, for example:

\[
\mathbf C(q)=(C_{\rm observe},C_{\rm compute},C_{\rm bytes},
C_{\rm transport},C_{\rm verify},C_{\rm recover},C_{\rm retain}).
\]

The dimensions must identify their units and whether each is declared, modeled, or measured. Apply hard budgets and Pareto comparison. A ratio such as \(\Delta V/C\) is justified only when \(C\) is one scalar cost with a declared common unit and the ratio matches the decision policy.

Minimum-description-length (MDL), sparsity, and compression remain useful diagnostics. They must be evaluated on held-out data under a fixed coding convention. Compression does not prove that the inferred law is true, source-complete, or useful to the requested operation.

“Transfer to two domains” is not a universal admission rule. Transfer is a separately evidenced claim: pin the second Ground, specify the mapping, and test the relevant preservation/task property there. Count neither domains nor observers as independent merely because their labels differ.

## 10. Novelty and promotion test

A candidate measurement is **qualified for an Intention** when the applicable conditions below hold. Not every application requires every item; the chosen subset must be declared before evaluation.

1. **Task contribution or necessity.** It increases task value, resolves a proved sufficiency obstruction, or enables a required transition-congruent quotient.
2. **Typed preservation.** Its Ground morphism states whether the claim is exact, conditional, or approximate, and carries the corresponding witness/error bound.
3. **Evidence provenance.** The measurement is bound to the relevant source revision, observer identity, question, epoch, and receiver admission. Record consistency is not source authentication.
4. **Falsifiability.** Held-out cases, counterexample search, or a complete finite proof can refute it. Budget exhaustion is `unknown`.
5. **Cost acceptability.** Its full declared/measured cost profile stays within the Intention's budget and is not Pareto-dominated by an admitted alternative.
6. **Transfer, when claimed.** It passes the appropriate test on another pinned Ground; domain count alone is not evidence.

Non-isomorphism of a signature is a candidate-generation condition, not sufficient novelty. A chart that creates more cells but no new task-relevant distinction is not promoted just for being finer.

## 11. Executed discriminating experiment: DCP-001

**Question:** Does the candidate chart that creates the most raw disagreement with an existing chart necessarily provide the most useful measurement for a declared Intention?

DCP-001 is an exact finite fixture in [`experiments/disagreement-conditioned-probing/`](experiments/disagreement-conditioned-probing/README.md). It uses sixteen equally likely states, two actions, a baseline observation of bit 0, and candidate probes revealing either bit 1 or the pair of bits 2 and 3. The policy class is a stationary deterministic mapping from observation cells to actions. The task is to choose an action matching a declared state bit.

For the intention “choose action equal to bit 1”:

| Measurement | Previously indistinguishable pairs separated | Task-conflict pairs separated | Exact task value |
|---|---:|---:|---:|
| Baseline chart (bit 0) | — | — | `1/2` |
| Probe `pair_bits_2_3` | 48 | 0 | `1/2` |
| Probe `task_bit_1` | 32 | 32 | `1` |

Raw disagreement ranks `pair_bits_2_3` first because it splits more pairs. Exact task-value gain per declared cost selects `task_bit_1`, the smaller sufficient measurement. When the Intention changes to “choose action equal to bit 2”, the winner changes to `pair_bits_2_3`.

**Result:** the experiment falsifies the general heuristic “largest chart disagreement is the highest-value probe” in this finite model. It supports the narrower architecture: disagreement can generate probes, but task-relative sufficiency/value must rank them. Costs are declared symbolic units, not measured latency, energy, bandwidth, or money. The fixture contains no state transitions, real sensors, observer authentication, or external source law; it does not test transition congruence or general inquiry optimality.

Reproduce both exact task settings and the test suite with the commands in the experiment README. The committed JSON outputs carry deterministic content digests; those digests are not authority credentials.

### DCP-002 — Compositional procedural measurement formation

[DCP-002](../experiments/compositional-measurement-formation/README.md) extends the DCP-001 probe experiment with a finite transition Ground and an explicit sequence of Intention, Ground, observer, measurement-provider, composer, verifier, and receiver roles.

The fixture uses states $(x,p,r)\in\{0,1\}^3$, with `advance: (x,p,r)\mapsto(x\oplus p,p,r)` and `toggle_phase: (x,p,r)\mapsto(x,p\oplus1,r)`. The current observer `A` supplies $x$; candidate providers `B` and `C` supply $p$ and $r$. Exhaustive subset selection finds that `current_x` needs no additional measurement, `next_x` needs `B`, and `mixed_next` needs both `B` and `C`, under the declared unit costs.

The derived coordinate $D=A\oplus B$ exactly answers `next_x`, yet its observation quotient is not transition-congruent. The joint observation $(A,B)$ is transition-congruent for both declared actions. Likewise, $M=(A\oplus B)\oplus C$ answers `mixed_next` but is not a reusable transition state. A wrong composition $A\oplus C$ is rejected with a concrete counterexample.

This gives three non-interchangeable notions of novelty: **information novelty** (a source measurement refines an observation partition), **derived-coordinate novelty** (a new task-aligned coordinate computed from existing observations, without adding source distinctions), and **operational novelty** (a previously unavailable intention result becomes computable). A deterministic composition cannot distinguish states that its complete inputs fail to distinguish, though it may merge distinctions. The experiment passed 14 local tests and a separate auditor over all eight states, two actions, nine observer profiles, and three intentions. Costs are symbolic and observer offers are fixture capabilities; no physical provider, transport, or recovery is claimed.

### DCP-003 — Intervention-aware asynchronous measurement and recovery boundary

[DCP-003](../experiments/intervention-aware-asynchronous-measurement/README.md) composes the existing Evidence-gated Observation Path, Transition Conformance, append-only Hypothesis Revision, Trial 08 intervention-aware planner, FileVisor operation/source-revision contracts, and E-CPU recovery lineage. It is a finite conformance fixture, not a second general execution or recovery runtime.

The fixture separates **Ground version**, **source state revision**, and **Intention revision**. A provider captures a reading at one pinned state, the source advances while delivery is delayed, and the receiver then decides whether the evidence answers the original snapshot Intention or a current-state Intention. The same historic receipt remains valid for its exact snapshot while being refused for a later current-state request or a revised query contract. An out-of-order older return is not allowed to overwrite a newer source revision.

A fully admitted, authorized, and interpreted observation outside the supplied prediction set enters the existing hypothesis-revision bridge only as a proposed candidate. The experiment's integration tests require explicit validation and activation; stale, rejected, unadmitted, and no-result paths cannot create a model-mismatch proposal.

The recovery fixture atomically commits one source transition with its operation receipt, terminates a child process before publication, and reopens under the same operation identity. It observes a single source revision before and after replay and a transition from `committed` to `published` without a second effect. Fourteen tests passed locally; the three direct hypothesis-ledger integration tests were skipped because the standalone test runtime did not contain the repository checkout. The dedicated repository workflow runs those three tests in the checkout context. The independent auditor passed eleven report checks.

This validates only the supplied \(\mathbb{Z}/4\mathbb{Z}\) source and single-writer atomic local effect-owner fixture. It does not exercise actual FileVisor `OperationLedger` storage, E-CPU quorum recovery, network transport, independent hosts, or arbitrary external effects. Those components are reviewed and their interface boundaries are mapped, not claimed as end-to-end integrated.

## 12. Research map and next experiments

The revised specification is a synthesis and interface proposal, not a replacement for active implementations. The following existing work already addresses important parts of the original draft:

| Research question | Existing In-Formation-Space work | Connection to this specification |
|---|---|---|
| When are two states indistinguishable under future behavior? | [Observation Equivalence bridge](https://github.com/Kier73/In-Formation-Space/tree/main/bridges/observation-equivalence) | Finite-test equivalence, transition congruence, refinement, and distinguishing continuations. |
| Can one Intention survive changes of Ground/observer? | [GCI-001](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/cross-ground-continuity/gci001), [GCI-002](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/cross-ground-continuity/gci002) | Cross-Ground continuity and a concrete lossy-observer refusal. |
| When does a partial observation suffice for one requested result? | [GCI-003](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/cross-ground-continuity/gci003), [RIV-001](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/task-relative-representation-relevance) | Task factoring and exact finite task value; distinguishes task sufficiency from full state reconstruction. |
| Does retained history matter after current observation loses a distinction? | [RIV-002](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/history-dependent-representation-relevance) | Separates reactive, time-aware, and history-dependent policies. |
| How can roles compose a task-sufficient measurement without mistaking it for a safe transition state? | [DCP-002](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/compositional-measurement-formation) | Intention-conditioned observer acquisition, compositional derived coordinates, task admission versus transition-state admission, and explicit counterexamples. |
| Can asynchronous evidence remain valid across source interventions, Intention revision, out-of-order delivery, and process recovery? | [DCP-003](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/intervention-aware-asynchronous-measurement) | Snapshot versus current freshness, distinct Ground/state/Intention revisions, append-only model mismatch handoff, and committed-effect replay. |\n| How should missing information be acquired? | [TDL-001–006](https://github.com/Kier73/In-Formation-Space/tree/main/reports) and [TRACE-002](https://github.com/Kier73/Virtual-Layer-Dynamics/blob/main/docs/TRACE_002_ACTIVE_OBSERVER_INQUIRY.md) | Minimum information deficit, offered measurement cost, rank-aware probing, receiver admission, and authenticated observer identity. |
| Can candidate laws be selected without mistaking a conditional fit for source truth? | [CLT-002](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/active_ground_discovery) | Active version-space inquiry with an explicit hidden-mutation counterexample and source-family admission boundary. |
| How can intended behavior define a minimal state-space? | [IGC-001](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/intention-ground-construction) | Constructive finite Ground synthesis with distinguishing witnesses and explicit capacity obstruction. |
| How do observer loops expose incompatibility? | [Contextual Ground Sections](https://github.com/Kier73/In-Formation-Space/tree/main/experiments/contextual-ground-sections) | Sheaf/gluing and non-gluable observer-loop witnesses; a stronger treatment than informal pairwise chart comparison. |
| How should source state, operations, and recovery remain continuous? | [FileVisor headless runtime/recovery contract](https://github.com/Kier73/FileVisor/blob/main/docs/HEADLESS_RUNTIME_AND_RECOVERY.md), [VL-K Ground contract](https://github.com/Kier73/VL-K/blob/main/docs/VL_CONTRACT.md) | Ground version versus state revision; source revalidation, operation/effect identity, consistent checkpoints, and bounded replay. |

### Proposed next gates

1. **DCP-004 — concurrent observer-host joins and source-lineage arbitration.** Extend from one source owner to multiple independently revisioned providers. Test whether a composed measurement has a valid common lineage or an explicit cross-Ground transport proof; include competing updates, quorum high-water selection, partial-join crash recovery, and refusal of mixed/stale evidence.
2. **Atlas composition and holonomy.** Compose three or more chart translations around a loop. Compare pairwise round-trip success with global cocycle/gluing consistency; produce a minimal inconsistent-cycle witness where the translations disagree. Reuse the Contextual Ground Sections work rather than creating another authority or sheaf implementation.
3. **Intention succession under Ground revision.** Reuse the existing TDL/VL-I refinement work to quantify the additional information needed when the Intention changes while the source Ground remains fixed. Bind each acquired feature to the exact question, source revision, observer identity, and epoch.
4. **Recovery under partial acquisition.** Kill a measurement host after some but not all observation commits. Resume only missing evidence under fresh authority/epoch checks, without duplicating committed semantic effects. Reuse E-CPU's existing lineage and FileVisor's operation/effect distinction.
5. **Empirical cost calibration.** Bind declared probe costs to independently reconstructed operation spans and real receiver-admitted paths. Keep bytes, latency, compute, verification, and recovery as distinct dimensions.

## 13. Stopping conditions

Stop or pause when:

- **Qualified fixed point:** no new candidate meets the declared task, evidence, preservation, and cost requirements over the chosen search budget.
- **Budget exhaustion:** a resource limit is reached; retain the best supported result and mark unresolved claims `unknown`.
- **Source/observer insufficiency:** no currently admitted provider can resolve a task-critical distinction.
- **Contradiction:** a verified counterexample refutes the candidate; retain the counterexample and open a new hypothesis revision rather than erasing history.
- **Representation collapse:** charts produce no new useful distinctions. Do not inject arbitrary novelty automatically; add a structurally different chart only with an explicit reason and preserve the previous pool.

The pool need not maximize diversity. It needs enough diversity to expose useful alternatives without treating disagreement itself as success.

## 14. Known limits

- There is no universal best chart or task-independent novelty metric.
- MDL and compression are coding- and distribution-dependent and can reward memorization.
- Finite observations do not establish unrestricted source laws without a declared completeness/model contract.
- Translation may be partial, one-way, approximate, or nonexistent.
- A lossy quotient may be sufficient for a particular task but unsafe as a general execution state.
- Cost estimates can be assumptions rather than measurements; report them honestly.
- Cryptographic digests detect content changes relative to a trusted value but do not establish source identity, authenticity, freshness, physical independence, or authorization.
- Exact-once recovery of arbitrary external effects cannot be supplied by a local journal alone.
- Self-modeling is bounded; reflection does not remove undecidability or guarantee complete self-knowledge.
- A symbolic coordinate or closed-form jump is useful only when the law is admitted and the cost of discovery, verification, and fallback is accounted for.

## 15. Illustrative application hypothesis: factor structure in integers

The v0.01 factorization example remains a useful *candidate domain*, not a result. The task must be stated precisely—for example, produce a nontrivial factorization of a composite integer with a verifiable certificate, under a declared input distribution and resource budget.

Possible chart families include:

- **Positional:** base-\(b\) digit and carry structure.
- **Residue:** reductions and channels modulo selected moduli.
- **Spectral:** additive characters and periodic correlations over declared finite domains.
- **Multiplicative:** unit groups, orders, and characters where the modulus and coprimality domain make those objects well-defined.

The original proposal was to probe regions where these views disagree—for example, when a value appears unstructured in one chart but exhibits a sparse or periodic relation in another. Under v0.02 this disagreement only generates candidate measurements. A candidate must then show that it helps the declared factorization task, not merely that it yields a different partition or compresses the training sample.

A discriminating experiment should:

1. Pin the integer domain, modulus family, input distribution, and factorization success criterion before chart search.
2. Compare each candidate against strong established baselines at matched input sizes and resource limits.
3. Keep discovery, measurement, factor extraction, and certificate verification costs separate.
4. Use held-out composite families and adversarial controls to detect memorized instances, distribution leakage, and chart-specific artifacts.
5. Verify every proposed factorization independently and report unresolved cases as `unknown` or `budget_exhausted`.
6. Record whether a chart was derived from the same source data used to score it; do not count two related charts as independent corroboration.

No claim is made here that the proposed chart composition beats established factorization methods, that Dirichlet characters expose a general shortcut, or that a compressible representation implies a factorization algorithm. This application is an open experimental direction.

## 16. Source and adaptation notes

This revision preserves the original v0.01 motivation and four structural themes, but replaces its unqualified “substrate/signature/round-trip/score” language with contracts already used in the active Virtual Layer work.

The following public source snapshots were studied on 2026-12-07. Their terminology/contracts were adapted; no source code was copied into this specification, DCP-001, or DCP-003:

- [Virtual-Layer-Dynamics](https://github.com/Kier73/Virtual-Layer-Dynamics/tree/afe54804bc15ea14b1c51766757edef3aac96817), especially [`MATHEMATICAL_FOUNDATIONS.md`](https://github.com/Kier73/Virtual-Layer-Dynamics/blob/afe54804bc15ea14b1c51766757edef3aac96817/docs/MATHEMATICAL_FOUNDATIONS.md), [TRACE-001](https://github.com/Kier73/Virtual-Layer-Dynamics/blob/afe54804bc15ea14b1c51766757edef3aac96817/docs/TRACE_001_MULTI_OBSERVER_LAW_NAVIGATION.md), and [TRACE-002](https://github.com/Kier73/Virtual-Layer-Dynamics/blob/afe54804bc15ea14b1c51766757edef3aac96817/docs/TRACE_002_ACTIVE_OBSERVER_INQUIRY.md). Commit: `afe54804bc15ea14b1c51766757edef3aac96817`.
- [The Virtual Layer](https://github.com/Kier73/The-Virtual-Layer/tree/47152ba905a568f99e129650c0814d780b692e53), including its Ground, external-space, structural-vision, and portable key-state contracts. Commit: `47152ba905a568f99e129650c0814d780b692e53`.
- [VL-K terminology and Ground contract](https://github.com/Kier73/VL-K/blob/283c8cb0381a4e5491b5b47e8fabf573bfa44593/docs/VL_CONTRACT.md). Commit: `283c8cb0381a4e5491b5b47e8fabf573bfa44593`.
- [FileVisor headless runtime and recovery](https://github.com/Kier73/FileVisor/blob/55989103a8f9818d4870dcb85be3612f87bd6860/docs/HEADLESS_RUNTIME_AND_RECOVERY.md). Commit: `55989103a8f9818d4870dcb85be3612f87bd6860`. This is an architecture/design contract; it is not represented here as a fully implemented production runtime.
- [In-Formation-Space](https://github.com/Kier73/In-Formation-Space/tree/225944bf45d785d59f31e53af9d83cddc195d44c), especially its existing Observation Equivalence, GCI, RIV, TDL, CLT, IGC, and Contextual Ground Sections work. Base commit reviewed for the initial synthesis: `225944bf45d785d59f31e53af9d83cddc195d44c`; the DCP-002 experiment was added as a later contribution.

The experiments DCP-001, DCP-002, and DCP-003 are Python standard-library finite fixtures. DCP-001's seven tests and two reports, DCP-002's fourteen tests and independent nine-observer/three-intention audit, and DCP-003's fourteen locally executable tests plus independent eleven-check audit were run during their respective contributions. DCP-003's three tests that directly import the existing hypothesis-revision ledger are exercised by its repository workflow; they were skipped in the standalone local runtime because the checkout was not mounted there. No broader cross-repository suite is claimed to have run as one integrated system.