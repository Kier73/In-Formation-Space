# Virtual Layer Synaptic Bus

The Synaptic Bus is the event-driven communication path for capability changes across the Virtual Layer repository network. It is a coordination fabric, not a central executor: repositories publish capability changes, ecosystem hubs receive the event, and consumers independently inspect the referenced source revision before deciding what they can use.

## Current implementation

The reusable GitHub Actions dispatcher is:

`.github/workflows/vl-synapse-dispatch-reusable.yml` in `Kier73/In-Formation-Space`.

It accepts:

- `source_repository` — canonical `owner/repository` identity;
- `source_sha` — exact source commit to inspect;
- `source_branch` — source branch label (informational; the SHA is authoritative);
- `changed_paths` — optional newline-delimited path list.

When `VL_SYNAPSE_TOKEN` is configured, it sends a `repository_dispatch` event of type `vl-capability-updated` to both `In-Formation-Space` and `The-Virtual-Layer`. The client payload includes the source identity, commit, branch, changed paths, event label, and dispatch timestamp. Without the token, the dispatcher records that no event was sent; the existing six-hour hub poll remains the fallback.

Producer repositories can call this reusable workflow from their own Actions workflows. The first producer callers include E-CPU and VL-64. Their caller workflows are path-filtered to capability-manifest changes, so ordinary code pushes do not automatically create capability-update events.

## Exchange lifecycle

A capability exchange should move through these distinct states:

1. **Published** — a producer commits a capability manifest or other declared capability artifact.
2. **Announced** — the producer sends the source repository and exact commit SHA to the bus.
3. **Discovered** — a hub records the event and locates the source artifact at that revision.
4. **Interpreted** — a consumer compares the capability's declared contract with its own needs and supported operations.
5. **Candidate** — a possible producer/consumer handoff is recorded. A candidate is not executable authority.
6. **Executed** — a consumer attempts the declared operation against the pinned producer artifact.
7. **Receipted** — the execution emits a content-addressed receipt with producer revision, consumer operation, and evidence references.
8. **Related** — semantic memory links the receipt to the candidate and explicitly compares revision and operation identity.
9. **Improved** — verified findings can update adapters, contracts, tests, capability manifests, and future discovery.

These states must not be collapsed. In particular, an announcement is not a capability verification; a candidate is not a successful handoff; a receipt from an older revision is not proof that the current candidate is equivalent; and matching identity fields do not by themselves attest that a runner executed the operation.

## Event envelope

The current dispatcher emits a GitHub repository-dispatch client payload with these fields:

| Field | Meaning |
| --- | --- |
| `source_repository` | Producer repository full name |
| `source_sha` | Exact producer commit SHA |
| `source_branch` | Producer branch at dispatch time |
| `changed_paths` | Optional changed paths; empty when caller does not supply them |
| `event` | `vl-capability-updated` |
| `dispatched_at` | UTC dispatch timestamp |

The Git commit is the immutable source reference. The branch name and timestamp are useful context, not substitutes for the commit. Consumers should fetch the manifest from the source repository at `source_sha`, calculate/verify its declared digest, and retain both the source URL and fetched content digest.

## Trust and execution boundaries

- Treat all repository-dispatch payload fields as untrusted input until validated.
- Validate repository identity against an explicit allowlist or registry; never construct arbitrary checkout targets from untrusted strings.
- Resolve the exact source commit, not the producer's moving default branch.
- Validate manifest schema, digest, producer identity, and declared capability contract before admitting a candidate.
- Keep discovery, interpretation, execution, and receipt authority separate.
- Preserve rejected, missing, stale, incompatible, and ambiguous outcomes as data. Do not turn absence of evidence into success.
- Keep credentials out of event payloads and artifacts. The dispatch token is a producer-side secret and should have only the repository permissions required to dispatch to the hubs.
- A hub poll is a recovery path for missed announcements, not evidence that an event-driven dispatch succeeded.

## Feedback loop

The network should learn from both successful and unsuccessful exchanges:

- **Success:** add a verified producer/consumer relation, record exact revisions and operation identities, and make the new capability discoverable.
- **Contract mismatch:** preserve the candidate and the exact mismatch; propose a translation adapter or a contract revision.
- **Execution failure:** retain the failure receipt and environment, distinguish transport, admission, operation, and verification failures, and create a focused regression.
- **Stale receipt:** retain it as historical evidence, but do not promote it to current-revision equivalence.
- **Repeated failure:** aggregate observations across runs and peers before changing a shared contract; keep each underlying event independently inspectable.

The Agent-Improv semantic index already distinguishes lexical/structural/contract/handoff candidates, verified capability receipts, and receipt-to-handoff relations. The latter preserves producer-commit and consumer-operation comparisons and explicitly keeps runner attestation separate. The Synaptic Bus should feed that evidence model rather than invent a parallel trust vocabulary.

## Immediate implementation sequence

1. Keep the reusable dispatcher as the single event contract and make producer callers consistent.
2. Add a hub receiver that validates the envelope, fetches the source manifest at the pinned SHA, and writes an append-only intake record.
3. Make the six-hour poll produce the same normalized intake record as the event receiver, so both paths converge without losing their different provenance.
4. Connect intake records to capability discovery and handoff-candidate generation.
5. Connect consumer execution to content-addressed receipts and the existing receipt-to-handoff relation index.
6. Add cross-repository contract tests for malformed events, unknown repositories, missing commits, digest mismatches, duplicate delivery, stale receipts, operation mismatch, and replay.
7. Let verified results generate targeted adapter and regression work, then publish updated capabilities back onto the bus.

## Operational questions to keep visible

- Dispatch credentials may be absent. In that case the system must report the fallback, not imply immediate delivery.
- GitHub repository dispatch is an announcement mechanism, not a durable queue. The hub needs idempotent intake and reconciliation against producer state.
- Duplicate events are expected and should be harmless. A natural deduplication key is producer repository + source SHA + capability-manifest digest.
- A source commit can change several capabilities. Consumers should retain path-level changes where available but verify the complete manifest at the pinned commit.
- Cross-repository execution must remain pinned and reproducible. A successful run is scoped to its declared environment and evidence, not generalized to every runtime.

## Design direction

The intended system is decentralized in capability and centralized only where shared coordination is useful. Producers own their capabilities. Consumers own their interpretations and execution decisions. Hubs make changes observable and navigable. Semantic memory relates evidence across time. The bus makes those relationships actionable.

The goal is not merely to keep repositories synchronized. It is to let each repository become a more capable participant in a shared, inspectable process of computation and improvement.
