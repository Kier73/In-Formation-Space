# Interpreter-native external intelligence

## Research objective

Investigate an intelligence architecture that does not begin with a domain-specific
Safetensors corpus or a central registry of world facts. External systems retain
the information and its persistence. The intelligence develops the operational
grammar by which it can address, observe, interpret, compare, predict, write,
and navigate those sources.

The proposal is **not** that the system has no prior structure. A minimal
bootstrap grammar is unavoidable. The research question is whether that grammar
can remain compact, explicit, composable, and extensible while the encountered
world supplies the domain information.

> Can a sufficiently expressive, invariant-preserving space of interpreters
> become a substrate for general-purpose intelligence, with external reality
> supplying information and interaction supplying the learning signal?

## Architectural separation

The system should not collapse I/O, interpretation, memory, prediction, and
authority into one model or one database.

| Layer | Responsibility | Existing project |
|---|---|---|
| Inquiry / intention | State what must be discovered or changed; supply source addresses when needed, without requiring a world-wide content catalogue | In-Formation-Space experiments and intention/Ground work |
| External address spaces | Resolve source identity, bounded reads, revision pins, ranges, explicit writes, and resumable I/O | FileVisor |
| Observation formation | Translate modality-specific data into source-linked units, features, relations, uncertainty, and active acquisition targets | Structural Vision |
| Interpreter construction | Compose typed operations, preserve exact contracts and receipts, search candidate interpreter graphs, and compare with independent oracles | TEMP |
| Operational emulation | Construct executable models of observed systems, predict held-out transitions, and retain verified invariants rather than raw traces | Intelligent Emulation |
| Durable execution | Schedule computation, record committed operations, bind authority, and recover without repeating effects | E-CPU |
| Cross-project inquiry | Compare experiments, preserve provenance, discover reusable structures, and expose unresolved questions | In-Formation-Space |

These are complementary variations, not competing implementations. A source
adapter should not become a second FileVisor. A structural observer should not
claim that its inferred features were present verbatim in the source. A TEMP
interpreter receipt should not claim semantic correctness merely because its
hash verifies. An E-CPU checkpoint should not become a second source-of-truth
for FileVisor's operation authority.

## First executable vertical slice

The first implementation and its follow-on refinements are merged:
- [TEMP PR #27 — External interpreter substrate](https://github.com/Kier73/temp/pull/27)
- [TEMP PR #28 — FileVisor transport authority](https://github.com/Kier73/temp/pull/28)
- [TEMP PR #29 — Source-grounded epistemic evidence ledger](https://github.com/Kier73/temp/pull/29)
- [TEMP PR #30 — Bounded typed interpreter composition search](https://github.com/Kier73/temp/pull/30)
- [TEMP PR #31 — Source revision confidence and content identity](https://github.com/Kier73/temp/pull/31)
- [TEMP PR #32 — Information-gain active observation planning](https://github.com/Kier73/temp/pull/32)
- [TEMP PR #33 — FileVisor-backed active acquisition](https://github.com/Kier73/temp/pull/33)
- [TEMP PR #34 — Structural Vision exact acquisition to FileVisor](https://github.com/Kier73/temp/pull/34)
- [TEMP PR #37 — Build and challenge a model from selected external ranges](https://github.com/Kier73/temp/pull/37)
- [TEMP PR #38 — Probe remote revision anchors and bounded range support](https://github.com/Kier73/temp/pull/38)
- [TEMP PR #39 — Move polynomial model acquisition to remote revision-pinned sources](https://github.com/Kier73/temp/pull/39)
- [Intelligent Emulation PR #69 — Import verified TEMP polynomial models](https://github.com/Kier73/Intelligent-Emulation/pull/69)
- [TEMP PR #40 — Add capability-scoped durable external writes](https://github.com/Kier73/temp/pull/40)
- [FileVisor PR #4 — Add durable local file CAS writable address space](https://github.com/Kier73/FileVisor/pull/4)
- [TEMP PR #41 — Integrate durable writes with FileVisor local CAS](https://github.com/Kier73/temp/pull/41)

Mainline now separates pre-read source addresses, post-read content identity,
typed operation composition, epistemic status, and challenge-bound
adjudication. It searches trusted interpreter specifications for bounded typed
paths and binds plans to exact registry fingerprints. The live interpretation
cycle uses that planner rather than a hardcoded operation chain. A second live
cycle now selects one external byte range by expected information gain per
byte, acquires it through FileVisor, and binds the interpreted outcome to a
source-address and evidence receipt.

Current implementation boundaries:

- TEMP `tempsynth.external`: source references, transient snapshots, typed
  interpreter operations, per-step input/output digests, and explicit
  compare-and-swap write receipts.
- FileVisor `RemoteHTTPSource`: HTTPS host admission, public-IP validation and
  pinning, redirect refusal, bounded exact ranges, source revision checks, and
  resource budgets. TEMP consumes its verified range observations.
- A live arXiv Atom metadata probe: bounded FileVisor read, strict UTF-8
  decode, bounded typed composition search, Atom metadata interpretation,
  source-linked observed claims, and compact receipt without retaining the
  source body.
- TEMP epistemic records: proposed, observed, inferred, predicted, challenged,
  verified, refuted, and unknown states. The live measurements remain observed;
  the parser does not certify its own semantic correctness.
- TEMP composition planner: bounded path search over explicitly registered
  operations, deterministic candidate ordering, registry/spec fingerprints,
  and refusal after registry drift. The current planner only composes
  empty-configuration operations.
- TEMP source identity: pre-read `SourceAddress` is distinct from post-read
  `SourceRef`; revision strength is explicit, and content fingerprints remain
  stable when the same bytes are reacquired under a new unversioned session.
- TEMP active acquisition: candidate reads carry a hypothesis prior and
  predicted outcome likelihoods. The planner ranks them by expected
  information gain per byte, selects one read, and records the observed
  outcome and posterior update.
- FileVisor-backed active read: the live workflow performs a HEAD description
  and exactly one bounded range read, then retains only the compact plan,
  source, range digest, posterior, and epistemic receipt.
- Structural Vision exact acquisition: its polynomial and linear acquisition
  engines can produce replay-verifiable, minimum-cost query sets over a
  declared candidate set. TEMP now maps selected logical action/state queries
  to explicit byte ranges and executes them through a FileVisor-compatible
  range source. It preserves the optimizer's declared optimality scope and
  refuses multi-range plans when revision strength is unknown.
- Structural Vision's existing DataGround and modality adapters: next-stage
  formation of common observations from source bytes, text, JSON, HTML, tables,
  images, and other modalities.
- Intelligent Emulation's existing range-first sensing, external Ground
  adapters, trace/byte/bit predictors, and structural memory: next-stage
  operational prediction and source-bound hypothesis verification.
- E-CPU's existing computation DAG and recovery authority: next-stage
  durable execution and resumable multi-step inquiry.

The first live probe is a plumbing, composition, and provenance experiment.
It successfully interpreted 20 Atom records from a 47,272-byte source using
two candidate typed interpreter paths.

The second live probe selected a 64-byte closing-tag range from two candidate
observations. It transferred 64 bytes in two HTTP requests (one HEAD and one
range GET), observed the feed closing marker, and updated the declared
hypothesis prior to approximately 0.895 for Atom and 0.105 for non-Atom. The
likelihoods were hand-declared and uncalibrated. This is evidence that the
active acquisition control path works, not that its probabilities are
accurate or that a semantic claim has been verified.

The third experiment now runs against remote, revision-pinned sources.
Both the compact range index and the eight-record transition log are fetched
through FileVisor from immutable raw GitHub commit URLs. FileVisor observes a
strong HTTP revision validator, allowing the seed, selected training ranges,
and held-out challenge to share one pinned source session.

From one 55-byte seed observation, Structural Vision selected three
rank-completing transition records (165 bytes). TEMP mapped those logical
action/state queries through the remote sidecar index, and FileVisor read only
the selected ranges. The reconstructed affine polynomial model became unique
within the declared degree-one hypothesis class over `GF(2)^3`. It predicted
a withheld state; FileVisor then acquired the 55-byte held-out transition,
and an independent equality challenge matched the prediction. The claim was
adjudicated `verified` against that held-out transition.

Measured transfer:
- Transition data: 275 bytes from a 440-byte source.
- Remote sidecar index: 582 bytes.
- Combined: 857 bytes across eight HTTP requests.
- No raw source body was retained in the experiment receipt.

The verified coefficients, training range digests, source identity, and
challenge-bound verification receipt are exported as a data-only model
envelope. Intelligent Emulation imports that envelope, validates its
fingerprints and verification status, and compiles the affine GF(2) model into
trusted `set_literal` and `xor` Genome operations. CI checks all eight states
in the finite `GF(2)^3` space against a separate polynomial evaluator: zero
mismatches. No imported source code is executed.

This is a controlled remote-source proof of the acquisition → model
construction → prediction → external challenge → verified model transfer
path. The range index is still supplied, the model family is declared in
advance, and only one transition is used as the independent external
challenge. Exhaustive eight-state interoperability checks translation
fidelity, not independent external generalization. The live arXiv source
continues to report revision strength `unknown`; revisits to that source must
reacquire and compare content rather than assume URL stability. A timeout is
reported as a failed acquisition, never as a successful interpretation.
None of these experiments establishes general intelligence or an advantage
over trained models.

## Experiment sequence

### EIX-001 — Source-addressed interpretation

**Implemented foundation:** FileVisor descriptors now produce a pre-read
`SourceAddress`; acquired ranges produce a content-bound `SourceRef`. The
address identity is distinct from the exact content identity. Strong, weak,
and unknown revision strength are recorded separately. The live probe
demonstrates one range acquisition without retaining the range body.

1. Receive an intention and one or more externally supplied locators.
2. Admit the requested source operations and byte/query budget.
3. Read only the required regions through FileVisor.
4. Translate verified observations into Structural Vision units and relations.
5. Compose TEMP interpreters from declared typed operations.
6. Retain source/revision/range identities, interpreter identities, receipts,
   verified relations, and unresolved obligations.
7. Discard transient source bodies unless the task explicitly requires retention.

### EIX-002 — Interpreter composition and refinement

**Implemented foundation:** TEMP now enumerates bounded paths through registered
typed operations and executes a plan only against the exact registry snapshot
used to construct it. Operation order is no longer hardcoded in the live
probe.

**Remaining work:** score candidate compositions using explicit task oracles.
Construct a bounded space of candidate interpreter compositions from declared
operators. Each candidate must declare its input/output types, configuration
contract, preconditions, postconditions, loss profile, and resource bounds.

Use held-out sources and independently written challenge oracles. A candidate
may be admitted only when it:
- improves a declared task metric;
- preserves all required source and representation invariants;
- does not leak validation/challenge evidence into construction;
- reports uncertainty and unsupported cases;
- has a reproducible identity and exact parent lineage.

Failure should produce a counterexample or an explicit unknown, not a guessed
semantic rule. A new interpreter implementation must enter through code review
and tests; a workflow must not execute source-supplied code or silently rewrite
its own trusted interpreter.

### EIX-003 — Cross-source relation formation

Supply two unrelated source addresses under one intention. Ask the system to
discover a relation that is not declared in advance. The relation must be
reconstructed from source-linked observations and tested against an independent
oracle or a separately acquired discriminating observation.

Lexical similarity is only a candidate generator. Shared names, words, fields,
or byte patterns are not evidence of shared semantics.

### EIX-004 — Recovery and source drift

Terminate an inquiry after a verified operation commit. Resume from the
checkpoint with transient source bodies absent. The system must:
- replay committed pure results without repeating external effects;
- revalidate a source before new reads;
- reacquire observations when the source revision or scope has changed;
- preserve the distinction between observed, inferred, predicted, and verified;
- reconstruct the same accepted structural result or explicitly refuse.

### EIX-005 — External-data-first comparison

Compare against at least:
- full materialization followed by conventional parsing;
- retrieval-augmented interpretation with an equivalent source budget;
- a fixed interpreter pipeline;
- an adaptive, evidence-gated interpreter composition.

Use the same source revisions, tasks, and held-out challenge cases. Measure
end-to-end cost rather than only interpreter latency.

### EIX-006 — Active observation and information acquisition

**Implemented foundation:** TEMP now supports two distinct acquisition
objectives. Its probabilistic planner computes expected information gain per
byte from explicit hypothesis priors and outcome-likelihood matrices.
Structural Vision's exact polynomial and linear acquisition engines select
minimum-cost rank-completing measurements within a declared candidate set.
TEMP maps replay-verified selections to FileVisor ranges and preserves source,
revision, range, selection, and execution receipts.

The remote polynomial experiment closes the controlled loop: FileVisor fetches
both a sidecar index and transition source from immutable remote commit URLs;
the source provides a strong revision validator; Structural Vision selects
three rank-completing training observations; TEMP constructs and verifies a
unique affine model over GF(2)^3; a withheld transition is predicted and
separately acquired; and the resulting data-only verified model is imported
into Intelligent Emulation. The combined transfer was 857 bytes (275 bytes of
transition data and 582 bytes of index) across eight HTTP requests. Intelligent
Emulation's compiled genome matched a separate polynomial evaluator over all
eight states.

**Remaining work:**
- Replace hand-declared likelihoods with calibrated predictors and report
  calibration separately from expected information gain.
- Generate source range indexes from Structural Vision observations or
  bounded index-building operations, rather than supplying a sidecar manually.
- Transfer the same acquisition/model pipeline to a different transition
  family, higher-degree models, multiple actions, and non-polynomial sources.
- Add active intervention: choose an action, write through an explicit
  capability, observe the result, and compare it with the predicted effect.
- Bind writes and other external effects to E-CPU's idempotent operation
  ledger, compare-and-swap authority, and recovery checkpoints.
- Test recovery after transient source bodies and working state are discarded.
- Compare adaptive acquisition with sequential scans and fixed sampling.
  Likelihood calibration, exact rank completion, transfer success, and actual
  task value must remain separate metrics.

### EIX-007 — Interpreter and model capability transfer

The first controlled model handoff now exists: Structural Vision's verified
affine GF(2) model is exported by TEMP and imported into Intelligent
Emulation's allowlisted Genome primitives. The import validates source
identity, training evidence digests, and the held-out verification receipt.
The compiled genome matches the source model's polynomial evaluator across
the complete finite state space.

This is a model-family handoff, not yet proof of general interpreter transfer.
The next test must construct an interpreter or model on one source family and
apply it to a different family that shares only a declared structural
invariant. Measure what transfers, what fails, and which assumptions were
source-specific. A reusable interpreter is not established by matching field
names; it must preserve the target domain's invariants and pass held-out
challenges.

### EIX-008 — Capability-scoped external writes and recovery

**Implemented protocol and local sink:** TEMP distinguishes read access
from explicit write authority. A `WriteCapability` is scoped to an exact
source-address fingerprint, permitted operations, and a maximum payload
size. Writes require a strong or weak revision-bound address and
compare-and-swap against the expected revision. The receipt binds source
identity, previous/new revision, payload digest, capability fingerprint, and
stable operation ID.

`write_external_durable` coordinates the write with FileVisor's real
prepare/commit/publish OperationLedger. FileVisor now also provides
`LocalFileCASAddressSpace`: a root-confined local writer with content-addressed
strong revisions, whole-file atomic replacement, and a durable per-operation
idempotency journal. It rejects path traversal, symlinks, stale revisions,
and idempotency-key reuse with different content.

TEMP's integration test composes its capability and durable coordinator with
the actual FileVisor local writer and OperationLedger. It verifies the
revision change, reads the written content back, confirms publication, and
replays the published operation without another write. FileVisor tests also
simulate crashes before and after atomic target replacement; TEMP tests cover
the sink-effect/ledger-commit and ledger-commit/publish crash windows.

**Boundary:** the local writer supports existing files and whole-object
replacement; it is not yet a remote HTTP writer. Its lock coordinates
cooperating FileVisor writers, so its root must be controlled against
unrelated processes. The current `WriteCapability` is an explicit in-process
authority contract, not an unforgeable security token. Production capability
issuance must be controlled by a trusted authority. Exactly-once effect
semantics require the sink itself to deduplicate operation IDs; the ledger
alone cannot provide that guarantee.

**Next:** implement a real remote writable address space or external service
connector with conditional writes and sink-side idempotency. Then compose it
with E-CPU's execution ledger so a multi-step action can be prepared, written,
observed, verified, checkpointed, and safely resumed across systems.

## Metrics

- source bytes requested / source bytes available;
- number and cost of remote reads, retries, and revalidations;
- retained raw bytes versus retained structural bytes;
- interpreter count, graph size, and operation count;
- exact parse/transform fidelity where a reference exists;
- task success, calibration, uncertainty, and refusal quality;
- independently verified cross-source relations;
- recovery cost and number of replayed versus re-executed operations;
- verified capability gained per unit of persistent information and compute.

Do not infer memory efficiency from a zero-byte raw cache if the system retains
large derived structures elsewhere. Report all retained artifacts and their
provenance.

## Persistence model

1. **External persistence:** original documents, files, streams, services,
   physical sources, and their own revision histories.
2. **Structural persistence:** interpreter definitions, type contracts,
   verified relations, invariants, source references, and evidence receipts.
3. **Active persistence:** intention, current inquiry frontier, unresolved
   distinctions, resource budget, and verified checkpoint lineage.

Raw observations may be cached temporarily, but their retention must be an
explicit policy decision. A digest proves identity of bytes already observed;
it cannot reconstruct bytes that were discarded.

## Initial source revisions and provenance

- TEMP initial substrate: `Kier73/temp`, first merged base
  `a4cb7658b6d3e546308d5286686e3820a492de35`.
- TEMP epistemic ledger: PR #29 merge commit
  `2deb1d318da68724a7c24aa9601ed7ca080f2f5b`.
- TEMP typed composition planner: PR #30 merge commit
  `452e30b3110e0a055dfc9bd77fb5c99c91ee7cfc`.
- TEMP live-cycle timeout and transport-measurement refinement:
  `26f44c95625da1d18c2920df94b3c8706bd5890c`.
- TEMP source revision/content identity: PR #31 merge commit
  `a5ec98776bcdafe0d8a7d443626fd1b85c4668ed`.
- TEMP information-gain acquisition planner: PR #32 merge commit
  `5f75d1fda8ce5eb73922433b5d198b6d8fa3a3d4`.
- TEMP FileVisor active-acquisition vertical slice: PR #33 merge commit
  `a3ed92e946f4fc86636373359fdf644eb5436d14`.
- TEMP Structural Vision exact acquisition bridge: PR #34 merge commit
  `4075a9d27d48cca0bf9b3b9ea2eb4a6536f1ecdc`.
- TEMP polynomial active acquisition and held-out challenge: PR #37 merge
  commit `b093e71ac0a4e8c9cac99f94380d385819c4fe87`.
- TEMP remote revision-pinned acquisition and model export: PR #39 merge
  commit `9aa0c57069409ca0714c3aee9c6acc2ce405bc7a`.
- Intelligent Emulation verified polynomial importer: PR #69 merge commit
  `91bd9b6e9262689376190fb0dc33961954111e70`.
- Live active-acquisition PR validation run:
  `https://github.com/Kier73/temp/actions/runs/51507551996`.
- FileVisor transport pin:
  `Kier73/FileVisor@84b1f313e3820c10d59a4dadf3baeb0efa8dc905`.
- FileVisor local CAS writable address space: merge commit
  `Kier73/FileVisor@080eb1fd1a0ef4359a8e4c94d68c5b474bbdc2c9`.
- Structural Vision reference at study start:
  `Kier73/Structural-Vision@1be9afce35aa5fb5d8bb3beb3ea174b86d8c6836`.
- Intelligent Emulation reference at study start:
  `Kier73/Intelligent-Emulation@b046dd4292fd338bdc4f75f23c3bf03540e2b443`.
  This HEAD was marked WIP/unverified; treat it as exploratory, not a stable
  integration pin.
- E-CPU reference at study start:
  `Kier73/E-CPU@3542183c0a4a82c20e5626929bca6a241ee6a1a5`.

Recheck source revisions before any code-level integration. Public availability
does not itself establish license compatibility, semantic equivalence, or
authority to copy. Prefer narrow adapters and exact revision pins.

## Current conclusion

The repositories already contain much of the required machinery, but in
specialized forms: FileVisor external address spaces, Structural Vision
source-linked observation, TEMP typed model composition and independent
verification, Intelligent Emulation operational prediction, and E-CPU durable
navigation/recovery. The new work is to make the handoffs explicit and test
whether their composition yields a useful interpreter-native learning loop.

The next meaningful milestone is a single end-to-end task in which a fresh
external source is acquired under budget, a useful interpreter is selected or
constructed, a structural relation is discovered, an independent challenge
distinguishes it from plausible alternatives, and the result is later
reconstructed after transient source bytes have been discarded.

The strategic gap is now clearer. The repositories already provide much of
the infrastructure for external grounding, structural observation, bounded
computation, synthesis, counterexample-guided refinement, and recovery. What
remains is to connect these into one closed learning loop:

**intention → active observation → interpreter composition → structural model
→ prediction → action or query → independent challenge → refinement →
structural persistence → recovery.**

The critical research question is whether this loop can improve its own
interpretive capability while keeping domain facts externally grounded and
its claims epistemically accountable. The system must learn not just a model
of a source, but when and how to build a better interpreter for the next source.
