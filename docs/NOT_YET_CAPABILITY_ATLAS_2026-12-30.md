# Not-Yet Capability Atlas — 2026-12-30

**Purpose.** Treat statements such as “not yet implemented”, “not a runtime”, “planned”, “future adapter”, “not independently verified”, and “does not yet” as structured build evidence. This is a first-pass, source-linked atlas—not a claim that every source file or callable in every active repository has been exhaustively classified.

## 1. Classification: what kind of “not yet” is it?

Each observation should be classified before it becomes a task:

- **N0 — Concept only:** the capability is named or motivated, but no executable contract exists.
- **N1 — Contracted:** inputs, outputs, invariants, and intended boundary are described; implementation is absent or partial.
- **N2 — Implemented in isolation:** a function/module exists, but is not wired into the intended execution path.
- **N3 — Integrated, not qualified:** connected, but missing independent tests, hosted execution, real-source coverage, or required environmental evidence.
- **N4 — Qualified within a narrow envelope:** works under declared bounds; the “not yet” is the next envelope expansion, not a defect.
- **N5 — Blocked by a named dependency:** progress depends on a specific missing adapter, authority, source, test environment, or upstream capability.

Do not collapse these states into a generic TODO. A bounded, honest refusal can be a valuable frontier marker.

## 2. First-pass source observations

### E-CPU — execution, admission, translation, and fabric

- `docs/GLOSSARY.md`: a *stage boundary* is explicitly a capability with a defined build-order position that is not connected to the active execution path. This is the clearest existing vocabulary for the atlas.
- `docs/NAVIGATION_ADMISSION.md`: admission does not yet consume grants or execute `TransitionRule` values against a backend. Next seam: verify journal provenance, live PID/resource rights, expiry, and starting-state witness, then execute through an admitted backend.
- `docs/SEMANTIC_TRANSLATION.md`: individual translation edges and paired checks exist; translation paths are not yet built or executed. Opportunity: path composition with exact representation identity, compatible preconditions/invariants, resource budgets, authority and replay semantics.
- `docs/TRANSIT_COMPUTE.md`: bounded hosted operation exists; general RPC shell, persistent multi-tenant pool, and external connector gateway do not.
- `docs/TRANSIT_PATH_MODES.md` / `TRANSIT_PATH_BINDING.md`: local path-state and same-process loopback bindings exist; automatic live instrumentation, path arbitration, and multi-host deployment remain distinct qualification steps.
- `docs/NEURAL_GRAPH_BRIDGE.md`: graph projection preserves typed dependencies, but does not execute neural operations or reproduce model outputs.
- `docs/COMPUTATIONAL_HOSTING.md`: artifact auto-discovery and hardware attestation remain outside the current milestone.
- `docs/VIRTUAL_LAYER_WORKLOAD.md`: goal is descriptive; arbitrary goal predicates are not interpreted or proven by the executor.

**Build opportunities:** a verified translation-path executor; grant-to-backend execution; capability-bound remote host discovery; neural graph execution with independent output oracles; goal semantics and result verification. These should reuse existing authority and evidence machinery rather than create parallel ledgers.

### VL-K — kernel and host substrate

- `docs/ROADMAP.md` labels E-CPU transport, VGI certificate verification, IFS persistent authority, VL-64 compact evaluator, and VL-I candidate compiler as future adapters.
- `docs/PRODUCTION_ROADMAP.md` distinguishes the current restricted RV32/Linux subset from a general application environment. Staged loading, fuller memory/syscall semantics, process isolation, scheduling, pipes, exec/wait, independent boot, persistent storage, and upstream workload qualification are explicit milestones.

**Build opportunities:** finish independently booted execution and atomic loader replacement; separate shared storage from per-process descriptor state; qualify an upstream libc application before broader runtime claims; then attach E-CPU and observer adapters against stable contracts.

### VL-I and VL-64 — description-native intelligence and model execution

- `VL-I/docs/RESEARCH_PLAN.md` defines DNO-001 through DNO-004: interactive model-description Ground, parameter/function generation from metadata, alternate inference mathematics, and description-native multi-turn intelligence. It explicitly treats these as research experiments, not completed capabilities.
- `VL-I/docs/LARGE_MODEL_PARITY_FRONTIER.md` names missing tokenizer/template parity, prompt-dependent embeddings, complete attention/FFN layers, causal state, full logits, multi-token decoding, and verified task outputs. Existing partial pretrained subgraphs and B1 control-plane responses do not establish full-model parity.
- `VL-64/docs/RESEARCH_GOALS.md` and `VIRTUAL_INTERNET_RUNTIME_PLAN.md` describe the path from finite observed Grounds to typed Internet operations, freshness semantics, intention-directed path search, and independent checking.

**Build opportunities:** connect FileVisor's pinned observations to VL-I description-native Ground formation; use VGI for interpretable transition construction; use TEMP/Intelligent-Emulation for candidate synthesis and evaluation; keep pretrained parity as a separate, independently qualified track.

### FileVisor — headless I/O

- `docs/IMPLEMENTATION_PLAN.md`: R0–R4 and initial process-boundary recovery slices exist. Explicit remaining work includes interpreter-owned state schemas/migrations, PDF session adapter, durable checkpoint discovery, encryption/access control, expiry/deletion, cross-process quota/GC authority, and later runtime API phases.
- `docs/HEADLESS_RUNTIME_AND_RECOVERY.md`: the complete headless runtime is a design contract, not an implemented general OS. R5 calls for typed describe/read/stream/query/navigate/retain/checkpoint/resume/export operations, initially local/loopback and read-only.

**Build opportunities:** define the first end-to-end interpreter adapter and session-state schema; implement R5 as a narrow, typed read-only slice; add durable checkpoint discovery; then test recovery across interpreter and source-revision changes.

### In-Formation-Space — acquisition and ecosystem capability graph

- `docs/INTENTION_AWARE_ACQUISITION.md`: task-relative inquiry and measured probe economics exist; general online active measurement, multi-source runtime integration, and task-predicate acquisition remain open. It explicitly says novelty is not task success.
- `COMPOUNDING_FRONTIER_LOG.md`: the 2026-12-30 synaptic graph builder import-path failure was corrected and the fail-closed gate was made unconditional; the graph run must be repeated before its snapshot is promoted.
- Recent exchange ledgers expose capability handoffs, receipts, and receipt relations. The next step is not merely more exchange volume: establish implementation-bound manifests and prove that advertised capability, callable, dependencies, and receipt all identify the same revision.

**Build opportunities:** rerun and promote the synaptic graph only after green evidence; add implementation-bound manifests; classify orphan descriptions, unfulfilled handoffs, and receipt-less implementations; connect intention-aware acquisition to live FileVisor ranges.

### Structural-Vision and Virtual-Layer-Observer — active observation

- `Structural-Vision/docs/roadmap.md`: hierarchical parent/child observation, queryable regions/ranges, budgeted observation control, counterexample-guided refinement, learned encoders, adaptive representations, structural memory, and task-facing review remain roadmap items.
- `Virtual-Layer-Observer/frontier_multimodal/README.md`: the current audio/video suite is synthetic and deterministic; it does not establish general speech recognition, image classification, or video understanding. Next step is parameterized disjoint training/validation/challenge cases and cross-modal transfer on unseen combinations.

**Build opportunities:** connect typed range/region queries to FileVisor; make the observation controller intention- and cost-aware using IFS inquiry; build held-out multimodal transfer tests before widening semantic claims.

### R-CPU — reversible and physical-signal computation

- `docs/PSA_RCPU_SPEC.md`: scalar feature/state operations are a reference software layer; automatic multi-rate alignment, advanced filters/features, and physical sensor attestation are not supplied by the first contract.
- `docs/TRIPLET_0_1.md`: exact finite 2I branching-program evaluation exists, but automatic synthesis from arbitrary Boolean circuits and a general NC1 compilation pipeline do not. The physical medium has not been shown to execute quaternion instructions.

**Build opportunities:** build the circuit-to-2I compiler with independent equivalence checks; add explicit multi-rate alignment that preserves timestamps/missing intervals; keep software simulation, sensor observation, and physical computation as separate evidence classes.

### TEMP, Intelligent-Emulation, and VGI — synthesis and interpreters

- TEMP's `docs/RESEARCH_AND_BUILD_PLAN.md` marks lazy evaluation/memoization, cancellation/parallel scheduling, E-CPU retry-event binding, and durable execution-authority integration as open.
- TEMP's `docs/CROSS_REPO_SYNTHESIS.md` explicitly describes its synthesis lab as a finite-case experiment runner, not yet an autonomous model-building agent.
- VGI's build history and `NOTES_NEXT.md`-style artifacts should be treated as candidate transition evidence, not as current capability unless a present implementation and test are linked.

**Build opportunities:** connect TEMP's proposal/adversary/verifier/evaluator lifecycle to E-CPU's durable authority; add lazy memoization and cancellation; promote bounded search to adaptive search only with counterexample-guided coverage and independent verification. For Intelligent-Emulation, bind genome/primitive descriptions to executable interpreter evidence and held-out behavior.

### vDNA-Lang, VLD-Genomic-Algebra, V.I.P, I_Star, SAVCE

These repositories expose substantial typed, zero-float, algebraic, and sealed execution surfaces. Their next-build inventory must distinguish:
1. a declared format/profile from an implemented decoder;
2. a compiler from an interpreter/runtime that executes its output;
3. local bit-exact parity from cross-host parity;
4. a cryptographic/content seal from semantic correctness;
5. a capability envelope from an implementation-bound, independently exercised callable.

**Build opportunity:** establish one cross-repository conformance matrix for shared Genome IR, algebraic seals, receipt semantics, and host execution. Each row should name the exact source revision, callable, envelope, tests, and unsupported scope. Do not infer a missing implementation merely because the current code-search index does not expose it.

### VL-Math, Algosolve, P-NP, formal-papers

- VL-Math's frontier programme distinguishes source manuscripts, formal statements, and comparator-verified proofs. Its imported BSD material includes explicit scope boundaries; placeholders in Challenge files are not proof coverage.
- P-NP's research obligations distinguish measured restricted-language obstructions from universal complexity claims. The next target is automatic composition of restricted languages under arbitrary source renamings and held-out nonlinear SAT instances.
- Algosolve's architecture includes a provisional obstruction taxonomy; a provisional or hypothesized record is not a certified theorem.
- formal-papers should retain the distinction between a paper's stated result, extracted formal statement, compiled Lean theorem, and independently checked dependency closure.

**Build opportunities:** generate theorem/definition/assumption/dependency manifests from source documents; link mathematical claims to exact Lean declarations and build receipts; translate selected verified operators into executable VL capabilities without broadening theorem scope.

## 3. Cross-repository opportunity clusters

1. **Description → implementation → evidence closure.** Build one manifest that binds a description to schema, callable, implementation digest, source commit, dependencies, invocation contract, tests, and receipts. Detect orphan descriptions and unadvertised callables.
2. **Composition from existing capabilities.** E-CPU semantic edges + IFS capability graph + TEMP candidate DAGs + VL-K/VGI interpreters can turn isolated operations into verified paths.
3. **Observation-to-intelligence loop.** FileVisor pinned ranges → Structural-Vision typed observations → IFS intention-aware acquisition → VL-I/VGI Ground formation → TEMP/Intelligent-Emulation synthesis → independent task evaluation.
4. **Runtime and host realization.** VL-K provides conventional execution; E-CPU supplies admission, durable authority, and transit; R-CPU/vDNA provide reversible/algebraic operators. The integration gap is shared contracts and independent parity, not another parallel runtime.
5. **Mathematical claim-to-capability translation.** formal-papers/VL-Math/Algosolve/P-NP produce scoped formal artifacts; a translator emits executable capability candidates only where assumptions, domains, and proof evidence survive.

## 4. Required record for every “not yet” item

Each item should contain:

- `item_id`, repository, source path, source commit, exact excerpt/anchor;
- capability statement and current stage (N0–N5);
- implemented callable(s), if any, and implementation digest;
- missing relation, dependency, evidence, or execution seam;
- smallest next build that changes the stage;
- falsifiable acceptance test and negative control;
- cross-repository providers/consumers;
- cost/risk/authority boundaries;
- disposition: candidate, blocked, superseded, intentionally out-of-scope, or closed.

**Promotion rule:** an item leaves the active frontier only when the exact missing relation is implemented and the stated acceptance test passes. Documentation edits alone do not close implementation gaps. A narrower verified result may close only the narrower claim.

## 5. First execution order

1. Repeat the IFS synaptic graph run and require a complete green receipt.
2. Build the implementation-bound capability manifest and orphan/handoff detector.
3. Close E-CPU's semantic translation path and navigation-admission-to-execution seams using existing authority.
4. Implement FileVisor R5's first read-only interpreter adapter and checkpoint schema.
5. Connect FileVisor → Structural-Vision → IFS intention-aware acquisition as a measured observation loop.
6. Build TEMP/Intelligent-Emulation composition over those pinned observations with independent evaluation.
7. Expand VL-I description-native tasks and full-model parity as separate evaluation lanes.
8. Continue VL-K, R-CPU, vDNA/VLD, and formal-math integrations only through explicit conformance contracts and independently checked evidence.

This sequence prioritizes reusable infrastructure that turns many “not yet” statements into testable build opportunities, rather than creating a separate implementation for each one.
