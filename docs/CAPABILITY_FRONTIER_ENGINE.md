# Capability Frontier Engine

**Schema:** vl.capability-frontier-snapshot.v1  
**Implementation:** ifs_verify/capability_frontier.py  
**Consumer:** TEMP tempsynth.capability_frontier

## Purpose

The engine scans active repository source trees for explicit unrealized-capability language and turns each occurrence into source-anchored discovery evidence. The output is a map of build opportunities, not a proof of absence or a declaration that a capability is safe to implement.

## Discovery record

Every finding carries:
- stable item ID derived from repository, path, line, source digest, and excerpt;
- repository, exact repository commit (when the scan root is a Git checkout), and relative source path and line;
- SHA-256 of the entire source file;
- N0–N5 stage classification;
- marker families that matched;
- callable names found in the source file, when Python AST parsing is available;
- the exact source excerpt.

The scan is bounded by file size, file count, suffix allowlist, and per-file finding count. Symlink/path escapes are excluded. Unreadable or non-UTF-8 files are skipped; missing repository roots are preserved as explicit scan failures.

For Python and Python stub files, each finding also carries `enclosing_callables`: the lexical function, async-function, and class scopes containing the exact source line (including decorator ranges). This is deliberately separate from `file_callables`, which remains a file-level symbol inventory. A TODO inside `pending_adapter()` therefore points to that exact callable rather than every unrelated callable in the file. For non-Python languages, lexical enclosing-symbol attribution is currently unavailable and the field is empty; it is not guessed from nearby text.

## Stages

| Stage | Meaning |
|---|---|
| N0 | Concept or explicit implementation gap |
| N1 | Contract or plan awaiting realization |
| N2 | Implementation not connected |
| N3 | Integration or independent qualification gap |
| N4 | Capability qualified only within a narrow envelope |
| N5 | Named dependency or blocker |

Classification is heuristic and intentionally conservative. It records marker evidence and never asserts that a callable found in the same file implements the described capability.

## Execution

The manual CLI accepts one or more repository roots:

    python -m ifs_verify.capability_frontier \
      --repo-root Kier73/In-Formation-Space=. \
      --repo-root Kier73/temp=../temp \
      --source-revision <commit> \
      --json-output CAPABILITY_FRONTIER.json \
      --markdown-output CAPABILITY_FRONTIER.md

The scheduled/manual GitHub Actions workflow performs bounded sparse checkouts of the active peer repositories, runs the scanner, and retains JSON and Markdown outputs as a 90-day artifact.

## TEMP consumer

TEMP verifies the snapshot digest and creates deterministic proposal records. Stage-to-action mapping is documented in TEMP's CAPABILITY_FRONTIER_INTAKE.md. Every proposal is marked DISCOVERY_ONLY and requires source review plus independent acceptance tests.

## Non-negotiable boundaries

1. The existing vl.capability-envelope.v1 remains exactly 15 top-level keys; the frontier snapshot is a separate discovery schema, not an exported capability envelope.
2. No capability is promoted from prose or lexical matches.
3. No source revision, artifact identity, dependency, or receipt is inferred when absent.
4. Zero-float capability-envelope validation remains fail-closed.
5. A scan failure is evidence of incomplete discovery, not evidence that a repository has no frontier items.
6. Candidate implementation must preserve original scope and explicit unsupported boundaries.


## Measured compatibility frontier — 2026-12-30

The first post-integration synaptic graph run executed successfully, but its initial promotion policy refused the snapshot:

- 20 capabilities admitted;
- 26 manifests quarantined;
- 13 directed compatibility edges;
- largest weakly connected component: 8/20 (400,000 ppm);
- 0 repositories unavailable;
- dependency closure failed because the VGI Belnap-4 proof-ground capability requires the quarantined E-CPU Byzantine DAG fabric capability.

The quarantine evidence reveals several distinct schema seams rather than one generic failure:

1. Some manifests use JSON-Schema-style contracts with properties/required/type but omit the canonical media_type, field_types, required_fields/provided_fields, or required/guaranteed invariant fields.
2. Some manifests omit an explicit contract schema identifier.
3. Some intention objects have a description but no goal field.
4. Some CLI/data artifacts use argv arrays or omit callable entrypoints, which must not be treated as executable callables.
5. Several manifests contain JSON floating-point values, which remain rejected by the zero-float envelope rule.

These are not reasons to weaken validation. The next build is a versioned, lossless contract-dialect adapter: preserve the original envelope and digest, derive a canonical execution view only when every field can be mapped without ambiguity, and refuse ambiguous or floating-point contracts. The adapter must distinguish callable artifacts from CLI commands and data artifacts. Dependency closure is retried only after the provider capability is admitted.


## Contract-dialect adapter

The separate ifs_verify/capability_contract_adapter.py module now creates a lossless derived execution view for capability manifests that use different nested contract dialects. It preserves the exact source envelope and verifies its provenance digest before adaptation. It supports canonical typed contracts and conservative JSON-Schema object contracts, separates callable, CLI, and data artifacts, and maps intention.description to the derived goal field when a goal is absent.

Structured invariant records are retained by stable ID, and data/support-module artifacts are kept distinct from callable entrypoints. Neither envelope-wide invariants nor module names are promoted to execution guarantees. It refuses any floating-point value, JSON Schema number type, missing source digest, ambiguous artifact role, unsupported type, or top-level key drift. The original 15-key envelope is never rewritten. The adapter is now wired into the Synaptic graph as a parallel, non-authoritative discovery layer. It does not bypass strict admission, satisfy dependency closure, or promote a candidate into the executable capability graph. Contract-compatible edges remain hypotheses until a canonical envelope and independent execution evidence are admitted.

The adapter also exposes build_contract_compatibility_graph. It forms directed hypotheses only when normalized output/input schema IDs and media types match, all consumer-required fields are provided with compatible types, and required invariants are preserved. Every edge is labelled CONTRACT_COMPATIBLE_ONLY with execution_verified=false. Required invariants are matched only against invariants explicitly declared by the provider's output contract; envelope-wide invariants are not silently promoted to output guarantees. Refused envelopes remain in an explicit refusal register. This is a candidate-composition map, not a replacement for the strict ecosystem graph or an execution attestation.



The manifest scanner additionally audits each declared artifact against the checked-out peer source: safe relative path (manifest-relative first, then repository-root and a unique nested project root), raw file SHA-256, module/path correspondence, and Python callable presence where a python_callable is declared. Results are classified as BOUND, BOUND_MODULE_CALLABLE, BOUND_SUPPORT_ARTIFACT, DIGEST_MISMATCH, CALLABLE_NOT_FOUND, MODULE_PATH_MISMATCH, or an explicit missing/invalid state. Files above the 100 MB static-hash budget are marked ARTIFACT_TOO_LARGE_TO_HASH rather than loaded into memory. These are static bindings only; they do not prove runtime behavior or verification evidence.

The cross-repository discovery workflow now runs both source-text discovery and capability-manifest scanning. The latter emits CAPABILITY_CONTRACT_GRAPH.json, a directed graph of conservative contract-compatible hypotheses with exact provider/consumer manifest paths, plus an explicit refusal and scan-failure register. The workflow retains both outputs as artifacts. These candidate edges are not admitted into the strict execution graph until artifact binding, authority, dependency closure, and independent execution checks succeed.


## Frontier-to-implementation binding audit

`ifs_verify/capability_frontier_join.py` joins source findings to the contract graph only when repository, checked-out revision, resolved artifact path, full-file SHA-256, and callable identity agree. The contract scanner now records each resolved repository-relative artifact path, checkout revision, and whether the manifest's declared source revision matches that checkout. The join emits explicit `NO_EXACT_ARTIFACT_BINDING` and `REVISION_OR_CALLABLE_MISMATCH` states rather than guessing. It also retains the full manifest inventory so capabilities with no incoming or outgoing contract-compatible handoff can be identified as isolated candidates. Candidate handoffs remain unverified even when both endpoint artifacts are statically bound. The workflow emits `CAPABILITY_FRONTIER_BINDING_AUDIT.json`; static binding is not runtime execution or independent verification.


## First strict-envelope normalization pass

A source-preserving repair pass updated 22 capability manifests across 13 peer repositories: 19 missing input `media_type` declarations and their corresponding output `media_type` declarations were set to `application/json`; five missing input schema identifiers and their corresponding output schema identifiers were set to `vl.contract.v1`; two missing intention goals were copied from their existing descriptions; and one data-artifact entrypoint was set to its declared artifact path. No top-level envelope keys were added or removed, and no floating-point fields were rewritten. The 2027-01-01 live graph still reports 21 strictly admitted capabilities and 25 quarantined manifests. The parallel adapter scan now makes alternate contract dialects, refusal reasons, candidate edges, and artifact-binding outcomes visible without weakening the strict registry.

## Next integration

Join source-anchored frontier records to verified capability envelopes and graph edges using exact repository, revision, artifact path, callable identity, and receipt references. A candidate composition may be proposed only when typed contracts and invariant sets compose. Ambiguous joins remain unresolved.


## Evidence-linked opportunity proposals

`ifs_verify/opportunity_proposals.py` consumes only the versioned frontier-binding audit and emits a deterministic, digest-addressed proposal set. It currently distinguishes three non-authoritative classes:

- `CONTRACT_HANDOFF_EVALUATION`: a typed contract edge whose endpoint artifacts are statically bound, or whose evidence still contains unbound endpoint artifacts. Even a fully artifact-bound handoff remains execution-unverified.
- `ISOLATED_CAPABILITY_INTEGRATION_DISCOVERY`: a manifest with no incoming or outgoing compatibility edge in the observed graph. Isolation is a graph observation, not proof that a consumer exists.
- `SOURCE_EVIDENCE_BINDING_BACKLOG`: per-repository aggregation of findings with no exact artifact binding. These counts are workload indicators, not missing-capability counts.

Every proposal is `CANDIDATE_ONLY`, carries explicit next evidence requirements, and is deterministically identified. The workflow retains `CAPABILITY_OPPORTUNITY_PROPOSALS.json` alongside the source, contract, and binding snapshots. No proposal changes a capability envelope, creates an executable handoff, or passes the Synaptic promotion gate.


The join now preserves each finding's stage, marker family, source excerpt, and callable inventories. The opportunity proposer stratifies unbound evidence backlogs by repository, stage, and marker family, retaining the exact finding IDs in each group rather than collapsing all unresolved material into a repository-only count.

Handoff proposals also retain provider/consumer manifest paths, envelope digests, source revisions, matched fields, and preserved invariants. Static artifact digest binding is distinguished from source-revision agreement: a handoff whose artifact bytes are bound but whose manifest revision does not match the checkout is labelled `ARTIFACTS_BOUND_SOURCE_REVISION_DRIFT` and cannot receive the highest evaluation priority. Every handoff remains execution-unverified.


### Derived schema identity is collision-resistant by construction

When a JSON-object contract omits an explicit schema identifier, the adapter no longer assigns the shared generic identifier `vl.json-object.v1`. It derives `vl.derived-json-object.v1:<sha256-of-exact-source-contract>`. This prevents unrelated contracts with merely the same media type and superficially overlapping field names from becoming candidate-compatible by default. It is intentionally conservative: two independently authored but semantically equivalent contracts will remain disconnected until they declare a shared schema ID. A derived identifier is a temporary structural identity, not a substitute for a versioned producer-owned schema.


## Dynamic graph promotion — 2026-12-31

The original graph workflow required at least 42 admitted capabilities and a largest weakly connected component of at least 800,000 ppm before a snapshot could be promoted. These fixed topology targets have been removed. They were measurements of a particular development stage, not correctness properties of a capability graph.

The promotion decision now concerns evidence completeness:

- strict capability discovery and dependency closure must pass;
- every configured peer repository must be available for the snapshot;
- no capability may be quarantined.

Capability count, edge count, component structure, and multi-hop pipeline counts remain recorded. Their changes are visible in the snapshot and frontier log, but adding a disconnected capability, replacing a capability, or changing graph topology is not automatically rejected by a fixed size/density target. Growth is reported independently from snapshot eligibility.

This distinction matters: a valid snapshot can describe a structurally sparse or evolving graph. The system should expose that structure and let later composition/execution evidence improve it, rather than refuse to record it because it has not reached an arbitrary global density. Invalid envelopes, unresolved dependency closure, missing peers, and failed strict discovery remain hard evidence failures.

The workflow's concurrency group now queues runs instead of cancelling an in-progress graph build when another event arrives. Repository-dispatch events are announcements rather than a durable queue, so retaining runs and relying on the scheduled reconciliation path remain important.


## Parallel contract-dialect discovery

The Synaptic graph now runs two deliberately separate views over the same pinned peer roots:

1. **Strict capability admission** remains authoritative for executable graph nodes, dependency closure, composition, and promotion. The exact 15-key source envelope, zero-float rule, canonical typed contract, artifact SHA-256, and verified evidence requirements remain unchanged.
2. **Contract-dialect discovery** uses `scan_capability_manifest_roots` and the lossless adapter to inspect the exact source envelope, verify its source digest, normalize supported JSON-Schema-style object contracts into a derived typed view, and bind declared artifacts to exact paths, bytes, and callable identities.

The snapshot now contains a separate `contract_compatibility` graph with adapted/refused counts, candidate edges, source manifest references, and artifact-binding outcomes. The frontier log reports these measurements independently from strict capability count and graph edges.

This is intentionally not a promotion shortcut. A contract-compatible edge is labelled `CONTRACT_COMPATIBLE_ONLY` and `execution_verified=false`. It cannot satisfy a missing dependency in the strict DAG, cannot be materialized as an executable capability, and cannot pass the promotion gate. Floating-point contracts, ambiguous numeric types, source digest drift, unsupported artifact roles, and unknown contract semantics remain explicit refusals.

The purpose is to make the latent communication structure observable while giving the network a concrete repair queue: canonicalize a producer's source contract where possible, add an explicit schema identity where needed, preserve zero-float semantics, and independently test the resulting provider/consumer handoff. The original source manifest is never rewritten by the adapter.


## Contract candidate edge quality

The parallel contract graph no longer emits an edge merely because an empty set of required fields is a subset of every provider's output. A candidate now requires at least one explicit required-field match or an explicit required-invariant match, plus matching schema/media type and compatible field types. Providers must actually declare output fields when field matching is used.

Each edge records its `match_basis` and whether its schema identity is `GENERIC` (for example, `vl.contract.v1`) or `EXPLICIT_OR_DERIVED`. Generic schema IDs alone never establish compatibility. An empty-input, empty-invariant contract is a valid producer/consumer contract, but it does not create an arbitrary connection to every other capability.

These edges remain hypotheses, with `execution_verified=false`. This refinement reduces false-positive connectivity while retaining meaningful invariant-only handoffs where a provider explicitly guarantees the invariant a consumer requires.


## Zero-input and void-output capability contracts

Strict typed contracts now permit an explicitly declared empty `required_fields` list or empty `provided_fields` list. This represents a genuine zero-input operation or a void/side-effect operation; schema identity, media type, field-type mapping, top-level invariants, provenance, artifact binding, and verification evidence remain required.

An empty required-field set is not evidence of a handoff. The strict composition checker now requires at least one required field or required invariant before connecting a provider to a consumer. The parallel contract adapter applies the same rule. Invariant-only handoffs remain possible when the provider explicitly guarantees every invariant the consumer requires.

This removes an arbitrary non-empty-field restriction without reintroducing the empty-subset false-positive problem.


## Operational capability connections — 2027-01-01

A focused integration pass moved several previously implicit or underused relationships into explicit capability contracts and executable CI.

### FileVisor → Virtual Layer observation

- The FileVisor capability `filevisor.range-bus-session` now declares both input and output media types as `application/json`; its original artifact digest remains the source of truth.
- The The-Virtual-Layer capability `vl.intention-observer` now declares a required dependency on `filevisor.range-bus-session` with version constraint `>=1.0.0,<2.0.0`.
- The runtime relationship is grounded in `vl.intention_runtime`, which imports FileVisor's typed range, revision-pin, and receipt interfaces and refuses initialization when the FileVisor package cannot be resolved.
- The Stage 32 integration suite now loads the actual FileVisor capability manifest and registers its exact artifact, then checks the resolver's dependency plan for both direct intention observation and the composed remote-proof observer.
- The resulting dependency order is FileVisor range-bus session → intention observer → RUP verifier → remote-proof observer.
- The Virtual Layer's focused CI ran the live HTTP-206, capability-DAG, and receipt-verification suite successfully after this integration was added.

This is a declared and tested dependency path. It does not imply that every FileVisor endpoint or every remote source is automatically trusted; the existing strong-ETag, range, budget, and receipt checks remain in force.

### P-NP → VL-Math proof handoff

- VL-Math now checks out the pinned P-NP proof-emitting cascade producer at revision `68defbbb4d2c1e1cc2ba9ebe9dcc2aeebedd23a9`.
- A reproducible PHP(2,1) UNSAT fixture is emitted through P-NP's public capability entrypoint.
- The resulting DIMACS and LRAT bytes are checked against their SHA-256 values and passed to the VL-Math LRAT-to-Lean compiler.
- The generated theorem is required to pass the Lean kernel check.
- The first P-NP-to-Lean handoff passed its dedicated GitHub Actions workflow and was merged into VL-Math.

A follow-up integration adds an explicit VL-64 independent LRAT verification between the P-NP producer and Lean compiler. Until that follow-up's checks pass, the independent three-stage chain remains a pending strengthening rather than a completed claim.

### Capability-envelope admission repairs

Three source-preserving metadata corrections were merged:

- The Virtual Layer's four exported envelopes received the missing non-empty producer identity and freshly sealed canonical envelope digests.
- FileVisor's range-bus session contract received explicit JSON media types.
- V.I.P's modular connectome input required-field declaration was aligned with its existing `density_ppm` field.

The Virtual Layer strict envelope audit, FileVisor tests and integration bridges, and V.I.P capability/test gates passed for these changes. These repairs restore admission metadata; they do not independently certify new runtime behavior.

### Remaining graph work

The latest January 1 frontier artifact still reports 39 isolated capability identities and 12 contract-compatible candidate edges. The new operational links above should be remeasured in the next full peer snapshot. The graph promotion boundary remains unchanged: static contract compatibility and dependency declarations are not execution receipts.

The immediate next work is to expand exact, independently tested handoffs from the remaining isolated capabilities, especially where an implementation already imports or calls a peer system but its manifest or integration tests do not yet expose that relationship.


## Cross-repository execution evidence and declared dependencies

The binding audit now distinguishes three different things that were previously conflated:

1. **Contract compatibility edges** — typed producer/consumer hypotheses.
2. **Declared dependency edges** — explicit manifest dependencies resolved to one unique provider identity.
3. **Execution-verified handoffs** — a successful CI test receipt that binds both sides to exact executable artifact digests and declared source revisions.

A declared dependency is not automatically a compatible data handoff. It is retained as its own edge kind so runtime relationships that do not share a direct JSON field schema are not lost.

A consumer capability can attach a `verification_evidence.cross_repository_handoffs` record with:

- Exact provider and consumer identities, repositories, and source revisions.
- Provider and consumer executable artifact SHA-256 values.
- Edge kind and schema.
- Matched fields and preserved invariants for contract edges.
- Successful GitHub Actions run ID, URL, repository, test suite, and test case.
- `evidence_status: verified`.

The joiner promotes a record only when both manifests are admitted, both referenced artifact digests are currently bound, the identities/revisions/schema/edge kind match, the evidence covers the edge's required fields and invariants, and the referenced CI run reports success. A branch-head mismatch does not invalidate a pinned-artifact handoff when the exact artifact bytes and tested revisions are still bound.

The promotion label is deliberately scoped: `EXECUTION_VERIFIED_PINNED_ARTIFACTS` means that the exact recorded handoff test passed for those artifacts. It does not certify every input, every version, or the full general correctness of either capability.

This closes an important feedback loop: a successful cross-repository integration test can become durable graph evidence rather than disappearing into a separate CI history. It also allows the opportunity proposer to distinguish a still-candidate connection from one with recorded execution evidence.
