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

The first implementation is merged in
[TEMP PR #27](https://github.com/Kier73/temp/pull/27), with a transport
refinement in progress in [TEMP PR #28](https://github.com/Kier73/temp/pull/28).

Current implementation boundaries:

- TEMP `tempsynth.external`: source references, transient snapshots, typed
  interpreter operations, per-step input/output digests, and explicit
  compare-and-swap write receipts.
- FileVisor `RemoteHTTPSource`: HTTPS host admission, public-IP validation and
  pinning, redirect refusal, bounded exact ranges, source revision checks, and
  resource budgets. TEMP consumes its verified range observations.
- A live arXiv Atom metadata probe: bounded read, strict UTF-8 decode, typed
  Atom metadata interpretation, compact receipt, no retained feed body.
- Structural Vision's existing DataGround and modality adapters: next-stage
  formation of common observations from source bytes, text, JSON, HTML, tables,
  images, and other modalities.
- Intelligent Emulation's existing range-first sensing, external Ground
  adapters, trace/byte/bit predictors, and structural memory: next-stage
  operational prediction and source-bound hypothesis verification.
- E-CPU's existing computation DAG and recovery authority: next-stage
  durable execution and resumable multi-step inquiry.

The first live probe is a plumbing and provenance experiment. It does not
establish semantic understanding, general intelligence, or an advantage over
trained models.

## Experiment sequence

### EIX-001 — Source-addressed interpretation

1. Receive an intention and one or more externally supplied locators.
2. Admit the requested source operations and byte/query budget.
3. Read only the required regions through FileVisor.
4. Translate verified observations into Structural Vision units and relations.
5. Compose TEMP interpreters from declared typed operations.
6. Retain source/revision/range identities, interpreter identities, receipts,
   verified relations, and unresolved obligations.
7. Discard transient source bodies unless the task explicitly requires retention.

### EIX-002 — Interpreter composition and refinement

Construct a bounded space of candidate interpreter compositions from declared
operators. Each candidate must declare its input/output types, preconditions,
postconditions, loss profile, and resource bounds.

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

- TEMP substrate: `Kier73/temp`, merge commit
  `6f17b2de14b0a51c71a908b2b1550fa75b0ee0f9`.
- FileVisor transport pin:
  `Kier73/FileVisor@84b1f313e3820c10d59a4dadf3baeb0efa8dc905`.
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

The next meaningful milestone is not a larger model. It is one end-to-end task
where a fresh external source is acquired under budget, interpreted through a
newly composed operation graph, independently verified, and later reconstructed
from structural evidence after the original bytes have been discarded.
