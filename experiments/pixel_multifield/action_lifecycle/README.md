# PIX-005 — Partial action lifecycle and effect reconciliation

PIX-005 extends PIX-004 from action-candidate formation to the lifecycle of
one admitted action. Dispatch acceptance, effect outcome, successor
observation, result commitment, and publication acknowledgement are distinct
events. A missing return is not a refusal, a partial effect is not success,
and a current screenshot is not proof that an action committed.

## Lifecycle

| Event | Meaning |
| --- | --- |
| admitted | Exact source, Ground, Intention, frame, and enabledness checks passed |
| dispatch_requested | A uniquely identified attempt was sent to the receiver |
| dispatch_accepted | Receiver acknowledged acceptance with a receipt digest |
| dispatch_indeterminate | The caller cannot determine whether the receiver accepted the attempt |
| effect_partial | The effect owner reports an incomplete cumulative effect |
| effect_committed | The effect owner reports that the operation committed |
| effect_refused | The effect owner explicitly refused the operation without changing the source revision |
| effect_reconciled | Recovery queried the effect owner and found a committed, partial, or refused outcome |
| effect_absent | The caller has an owner-specific proof that the operation was not applied |
| successor_observed | A fresh observation matches the committed effect's exact resulting source revision and the original Intention |
| result_committed | FileVisor retained the immutable result artifact and recorded its commit |
| publication_acknowledged | FileVisor recorded publication acknowledgement for that exact result artifact |

The reducer preserves these states:

~~~text
new -> admitted -> dispatch_pending
dispatch_pending -> dispatched | indeterminate
dispatched -> partial | effect_committed | refused
partial -> partial | effect_committed | refused
indeterminate -> effect_reconciled | safe_to_retry
effect_committed -> successor_observed -> result_committed -> published
~~~

A recovery process treats a pending or acknowledged dispatch without a
recorded effect outcome as requiring effect-owner reconciliation. It does not
repeat the dispatch merely because the caller did not receive a response.

A retry is permitted only after the caller supplies an owner-specific
not-applied proof. The reducer retains its digest and owner label, but does not
authenticate the proof; the deployed receiver must authenticate that evidence
and establish that the source/effect owner is authoritative.

## Effect and observation identities

Every effect receipt binds:
- the stable FileVisor operation identity;
- effect-owner identity;
- source identity and Ground version;
- the original source revision and cumulative resulting revision;
- partial, committed, or refused outcome;
- a digest of the resulting effect state.

Subsequent receipts for the same operation must keep the same effect owner
and cannot move the source revision backwards. A partial outcome is never
sufficient to publish a successful result.

A successor observation must match the effect receipt's exact source,
Ground, and resulting revision, while retaining the original Intention
identity and revision. A changed Ground version requires a separately
declared translation/refinement proof and is intentionally not admitted here.

## Reuse

- PIX-004's ActionCandidate, SnapshotStamp, and exact source/Ground/Intention/
  frame admission contract are imported directly.
- FileVisor's actual JournalWriter/JournalReader and OperationLedger/ArtifactStore
  provide append-only journal verification, immutable result retention,
  prepared/committed/published operation states, and committed-result replay.
- The independent effect owner is a small atomic local fixture used only by
  tests. The production lifecycle module does not execute external effects or
  claim that FileVisor can make arbitrary external systems exactly-once.
- E-CPU's recovery-lineage work remains the distinct requirement for protected
  high-water authority across hosts. A local receipt chain is not an anti-
  rollback quorum.

## Reproduce

From the In-Formation-Space repository root, after installing the pinned
cross-repository dependencies from the PIX-002 workflow:

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/action_lifecycle \
  -p 'test_*.py' -v
~~~

The suite tests partial and refused outcomes, ambiguous dispatch, explicit
absence before retry, monotonic effect-owner lineage, exact successor
revision/Intention matching, publication-ack repair, and a real child-process
termination after the effect owner commits but before the journal records the
receipt. Recovery resolves the same operation identity and does not
redispatch.

## Evidence boundary

This is a deterministic local fixture with one process writer and one atomic
file-backed effect owner. It is not a distributed transaction protocol,
remote browser executor, cryptographic receiver-authentication scheme,
quorum lineage implementation, or proof of exactly-once external effects.
Effect receipt digests establish content consistency relative to trusted
bytes; they do not authenticate an owner. The source fixture models one
committed state revision per action. Partial then committed receipts are
cumulative statements about the same operation, not independently committed
arbitrary side effects.

The next step is a two-observer join experiment: require both observer returns
to resolve to compatible source/Ground/Intention lineage before composing a
successor measurement, and preserve a counterexample when they do not.
