# PIX-012 — Source-pinned multi-observer action admission

**Status:** integrated reference implementation added to the PIX multifield
workflow; CI evidence is pending for this branch revision.

## Research question

Can action admission be made compositional across observation modalities
without confusing modality diversity with independent truth, mixing source
states, or allowing a model to borrow a precondition from the wrong observer?

## Construction

PIX-012 turns PIX-011's next-frontier recommendation into an executable
pipeline:

1. PIX-011 captures one offline browser state.
2. A raster adapter derives target visibility and position from board PNG
   pixels, not JavaScript state or DOM attributes.
3. An accessibility adapter records role, accessible name, enabledness and
   operation candidate under the same SnapshotStamp.
4. Each adapter emits a typed PIX-006 ObserverReturn, pinned to the exact
   source revision, frame digest, Ground and Intention revision.
5. PIX-006 joins both returns, rejecting missing, stale, mixed, invalid or
   contradictory evidence. The actual FileVisor JoinSession retains observer
   artifacts and commits/publishes the joined result.
6. A separate verifier checks a versioned action-model contract. Each
   precondition is read from its designated projection. Only an admitted
   proposal can enter PIX-005's existing action/effect lifecycle.
7. A fresh successor observation is compared with the prediction. On
   injected drift, the effect remains committed and the residual is refined
   through PIX-009; the prediction is not silently corrected.

## Why this is a stronger composition

PIX-006's field join is reused rather than reimplemented. PIX-005's
effect-owner and publication semantics remain the action authority. FileVisor
remains the durable local record rather than being replaced by a prototype
ledger. This eliminates a second incompatible action lifecycle.

The verifier is deliberately not counted as a third observer. The two
projections share one browser acquisition and therefore are correlated at
the capture layer. Their distinct modalities are useful for task-specific
complementarity, but not evidence of independent hosts or independent truth.
Authenticity and independence require the existing E-CPU/VGI observer
authority work and are separate proof obligations.

## Acceptance and limits

The experiment requires every admitted proposal to have a published join,
both designated modalities, a matching current source pin, a versioned
action model, and a corresponding published PIX-005 lifecycle. Baseline
successors must match. A deterministic two-cell movement fault must be
detected against the one-cell prediction and localized for PIX-009 refinement.

The experiment is a bounded offline fixture. It does not establish general
browser automation, learned action semantics, remote effect exactly-once,
cryptographic observer authentication, physical measurement truth, or a
universal transition-congruence theorem.
