# PIX-004 — Affordance-derived actions and revision-bound replay

**Status:** implementation staged on branch pixel-004-affordance-replay; verification pending the pinned cross-repository CI workflow.  
**Date:** 8 December 2026.  
**Lineage:** PIX-001 exact representation → PIX-002 multifield dynamic Grounds → PIX-003 action-conditioned sufficiency → PIX-004 affordance-derived action and recovery contract.

## 1. Question

Can a visual observer form candidate actions from what an interface actually
exposes, while ensuring that an action cannot outlive the source state and
Intention revision that justified it?

PIX-003 established that a current frame can alias states with different
futures. Its next step called for accessible-control action formation,
preconditions, observed-action journaling, stale-frame handling, and recovery.
PIX-004 takes the first bounded step: derive candidates from visible
accessible controls, pin them to exact evidence/source identities, and use
FileVisor's operation ledger to exercise commit-before-publication recovery.

## 2. Candidate formation

The offline browser fixture exposes three visible controls: an enabled native
button, a disabled native button, and a custom role-button without an
enabled-state declaration. A fourth button is hidden. Only visible, named
controls with a declared action mapping become candidates.

A candidate preserves the control identity, role, accessible name, operation
mapping, and three-state enabled contract. Unknown is not coerced to enabled.

## 3. Evidence and freshness

A visual-frame digest commits to three independently captured channels:
exact PNG bytes, DOM outerHTML, and an accessibility snapshot. The action
candidate further binds that evidence to source identity/revision, Ground
version, and Intention identity/revision.

The fixture advances a private source revision without changing any captured
channel. PNG, DOM, accessibility, and frame digest remain identical, but the
old candidate is refused as stale. Thus pixel equality is not a freshness test
and does not grant action authority.

## 4. Commit and recovery

The experiment imports the actual FileVisor OperationLedger, ArtifactStore,
JournalWriter, and JournalReader from the parent workflow's pinned FileVisor
revision.

The transition is a deterministic finite-model operation. Its result is
committed as an immutable artifact. The child process writes a journal
checkpoint, appends a post-checkpoint tail, then terminates with a deliberate
hard exit before publication. The parent resumes at the committed checkpoint,
verifies and reconstructs the operation ledger, discards the uncommitted tail,
reads the committed result, and publishes it.

The recovery check uses the original now-stale action candidate and a
transition callback that raises if invoked. The committed result is published
without transition re-entry. This does not make an external browser action or
arbitrary side effect transactional; a real sink must provide its own
idempotency or atomic commit boundary.

## 5. Cross-repository insight

- Structural-Vision: preserve pixels, DOM, and accessibility as distinct
  channels; bind navigation sufficiency to the action Intention.
- V.I.P: bounded residuals and confirmation gates can nominate surprising
  regions for inspection, but novelty is a probe-selection signal, not action
  authority.
- FileVisor: immutable source pins, content-addressed results, and distinct
  prepared/committed/published states provide the operation lifecycle.
- E-CPU: quorum-anchored recovery lineage remains a distinct requirement;
  a local hash chain is not a protected high-water mark.
- SummerDeltaAttention: a later experiment can compare fast delta state plus
  confidence-gated archive retrieval against Structural-Vision stream memory.
  Its public benchmark is a synthetic associative-memory study with a visible
  memory/accuracy tradeoff, not evidence of a visual-memory advantage.
- Summer110622/Pixel: the upstream README treats RGB triplets as reversible
  UTF-8 byte grouping. Its three-seed controlled template comparison reports
  lower held-out bits-per-byte and perfect exact-suffix results for byte/BPE
  baselines than for RGB, so RGB should remain an exact representation
  baseline rather than be promoted as a better language-model token.

## 6. Verification boundary

The staged tests cover exact evidence/pin binding, visually unchanged but
source-stale controls, disabled and unknown preconditions, hidden-control
exclusion, hard process death after commit, checkpoint restoration, suffix
truncation, and replay without transition re-entry.

The fixture is finite, synthetic, local, and single-writer. Its digests and
journal receipts are integrity evidence, not distributed anti-rollback
authority or a universal proof about live applications. No result is marked
verified until the pinned CI run completes.

## 7. Next frontier

PIX-005 should model action-specific partial completion and indeterminate
outcomes: accepted control activation, source transition, visual update, and
publication are distinct events. It should then join independently revisioned
observers only where their source pins and Intention scopes are compatible.
Any real browser executor should require a receiver-admitted, idempotent
effect owner before acting outside the finite fixture.
