# PIX-005 — Partial action lifecycle and effect reconciliation

**Status:** verified by pinned GitHub Actions workflow run #48144377385 on 8 December 2026. All eight PIX-005 lifecycle tests passed; the parent PIX-001–004 gates, full 1,152-scene PIX-002 run, and evidence-artifact upload also passed.  
**Date:** 8 December 2026.  
**Lineage:** PIX-003 action-conditioned sufficiency → PIX-004 affordance-derived candidates and revision-bound replay → PIX-005 effect lifecycle and reconciliation.

## 1. Research question

Can an action remain correctly described when dispatch acknowledgement, effect
commit, visual successor observation, and publication occur at different
times—and when the process dies between any two of them?

PIX-004 binds a candidate action to its source, Ground, Intention, and captured
visual evidence. It does not collapse later events into a single success
flag. PIX-005 adds the protocol states needed to distinguish what the caller
requested, what a receiver accepted, what an effect owner committed, what an
observer subsequently saw, and what a recipient actually received.

## 2. Core correction

An action's lifecycle is not one Boolean. The relevant evidence is layered:

1. Admission: candidate was valid for a particular source revision, Ground
   version, Intention revision, and frame.
2. Dispatch: request identity and receiver acknowledgement are recorded
   separately.
3. Effect: an effect-owner receipt reports partial, committed, or refused.
   A timeout or process death without such a receipt remains indeterminate.
4. Successor observation: a new observation is admitted only against the
   exact source revision committed by the effect owner and the same Intention.
5. Result publication: immutable output is committed and acknowledged as
   two separate FileVisor journal events.

The reducer has no browser-execution capability. It records protocol facts;
the external effect owner remains authoritative for its own committed state.

## 3. Recovery paths

### Ambiguous dispatch

A dispatch request followed by timeout becomes indeterminate, not refused.
A new attempt is blocked until an effect-owner query or equivalent
authoritative proof resolves the old operation. A verified absence allows an
explicit retry using the same stable operation identity; unknown lookup remains
unknown and does not grant permission to retry.

### Partial completion

An effect receipt can report partial. That state cannot accept a successor
observation or publish a successful result. A later cumulative receipt from
the same effect owner may report committed, but it cannot regress the
source revision relative to an earlier partial receipt.

### Process death after external commit

The crash fixture launches a child process that:
- admits the candidate and journals dispatch request/acceptance;
- persists a checkpoint;
- commits the operation in an independent atomic local effect owner;
- appends an uncommitted tail and terminates with exit code 73 before recording
  the effect receipt in the action journal.

A fresh process resumes from the checkpoint, verifies/replays the FileVisor
journal, queries the effect owner by the original operation identity, records
the recovered receipt, observes the exact successor, and publishes. Repeating
the same owner request returns the original receipt without creating another
effect. This tests one local commit-before-journal cut; it does not establish
distributed exactly-once delivery.

### Process death after result publication

A separate test publishes the FileVisor result operation, then reconstructs
the lifecycle before the action-level publication acknowledgement is appended.
Recovery observes the already-published immutable result and repairs the
acknowledgement without publishing a different result.

## 4. Invariants

- A dispatch cannot start before exact PIX-004 candidate admission.
- An indeterminate dispatch cannot be retried without a caller-supplied
  owner-specific absence proof.
- Partial effects are not successful actions.
- Effect receipts remain bound to one operation, one owner, one source, and
  one Ground; resulting source revisions cannot move backwards.
- A successor observation must match the effect receipt's resulting source
  revision and the candidate's original Intention.
- Result publication follows committed successor evidence.
- Journal replay is observational; it does not execute the action.
- Operation result replay uses FileVisor's immutable result artifact rather
  than invoking the transition function again.

## 5. Cross-repository composition and limits

The build directly imports PIX-004's ActionCandidate and SnapshotStamp.
It uses the pinned FileVisor JournalWriter, JournalReader, OperationLedger,
and ArtifactStore rather than copying those implementations. E-CPU's
quorum-anchored recovery lineage is retained as a separate future integration
requirement; this local test does not impersonate it.

The fixture does not authenticate effect owners. EffectReceipt uses a
content digest to detect internal modification, not a cryptographic
signature. The absence-proof entry point similarly expects the caller to
authenticate the evidence before supplying it. Production use must bind
receiver identity and operation authority to an independently admitted
transport/owner identity.

The source is a finite synthetic browser Ground, one local effect owner, and
one writer. A real external browser operation, concurrent effect owner,
cross-host rollback, changing Ground, or partially reversible physical
operation requires additional contracts.

## 6. Verification command

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/action_lifecycle \
  -p 'test_*.py' -v
~~~

No result should be called verified until the pinned cross-repository workflow
passes. The expected assertions are local conformance checks, not claims about
arbitrary live interfaces.

## 7. Verification record

The pinned workflow checked out Structural-Vision, V.I.P, FileVisor, and
VL-64 at the revisions declared by the PIX-002 workflow. Results:

- PIX-001 baseline: 5 tests passed.
- PIX-002 cross-repository conformance and browser/action suites: passed.
- PIX-003 action-conditioned sufficiency: passed.
- PIX-004 affordance and FileVisor recovery: 9 tests passed.
- PIX-005 lifecycle and reconciliation: 8 tests passed in 0.093 seconds.
- Full PIX-002 procedural scene run: all 1,152 scenes completed.
- Retained artifact: [pixel-multifield-ground-run](https://github.com/Kier73/In-Formation-Space/actions/runs/48144377385/artifacts/16205553796)
  (788,752 bytes; SHA-256
  11b01bb69e11d808d373342f547b6f965f408393a101de48c76cd85ad3808b28).

Workflow: https://github.com/Kier73/In-Formation-Space/actions/runs/48144377385

The eight lifecycle tests exercised partial completion, refusal, indeterminate
dispatch, retry after an absence proof, effect revision monotonicity, exact
successor pinning, publication acknowledgement repair, and hard-crash
reconciliation without redispatch.

## 8. Next frontier

PIX-006 should investigate a compatible multi-observer join. Let two
independently revisioned observers contribute visual, structural, or temporal
evidence. A composed measurement is admissible only when source identity,
Ground version, Intention revision, and relevant epochs agree—or when an
explicit Ground morphism supplies a checkable translation. Include mixed
revision, delayed return, conflicting overlap, changed Intention, and partial
join recovery.

Keep the SummerDeltaAttention memory comparison as a separate experiment:
evaluate its fast delta state plus bounded archive against Structural-Vision
stream memory using matched memory budgets, repeated visual events, occlusion,
and action-conditioned recall. The published SDA prototype documents that
archive memory grows with capacity and that exact retrieval applies only to
stored keys; it is not a constant-memory exact-recall solution.
