# DCP-003 — Intervention-aware asynchronous measurement and recovery boundary

**Status:** exact finite conformance experiment, version 0.1.  
**Question:** Can a measurement path remain correct when the source changes while evidence is in flight, the Intention is revised, returns arrive out of order, and the executing process dies after committing an effect but before publishing its result?

## Result in one sentence

A measurement is not simply "fresh" or "stale": it is evidence about an exact source identity, Ground version, state revision, and Intention revision; whether it may answer a query depends on the query's declared temporal scope, while committed effects must be replayed by operation identity rather than re-executed.

## What this experiment composes

DCP-003 is deliberately a narrow conformance fixture, not another general runtime. It adapts the following existing contracts without copying their implementations:

| Existing work | Contract reused here |
|---|---|
| In-Formation-Space [Evidence-gated Observation Path](../../bridges/observation-path/README.md) | Plan, dispatch, receiver admission, returned evidence, authority, interpretation, and query resolution are distinct lifecycle stages. Rejection, no-result, refusal, and unadmitted returns are not sensor outcomes. |
| In-Formation-Space [Transition Conformance](../../bridges/observation-path/transition_conformance.py) | A mismatch is a proposal, not an automatic model update; state witnesses and performance evidence remain separate. |
| In-Formation-Space [Append-only Hypothesis Revision](../../bridges/hypothesis-revision/README.md) | Only a correctly admitted and interpreted out-of-model observation can propose a candidate; proposed candidates are not active until explicit validation and activation. |
| In-Formation-Space [Trial 08: Intervention-aware Attention](../description-to-realization/trials/trial-08-intervention-aware-attention/README.md) | An observation can intervene on the system being observed; later probes operate on the post-intervention state. |
| FileVisor [Operation Ledger](https://github.com/Kier73/FileVisor/blob/55989103a8f9818d4870dcb85be3612f87bd6860/src/filevisor/operations.py) and [Headless Runtime / Recovery](https://github.com/Kier73/FileVisor/blob/55989103a8f9818d4870dcb85be3612f87bd6860/docs/HEADLESS_RUNTIME_AND_RECOVERY.md) | Operation identity, prepare/commit/publish separation, exact source revision pins, and replay of committed-but-unpublished results without backend re-entry. |
| E-CPU [Quorum-anchored Recovery Lineage](https://github.com/Kier73/E-CPU/blob/32e7e84db8123277b5df2d7d567cbbdccdf4f8c6/docs/RECOVERY_LINEAGE.md) | A content digest is not a latest-state authority. Distributed restore needs a separately protected quorum high-water mark. |
| E-CPU [Stateful Transition Trajectory](https://github.com/Kier73/E-CPU/blob/32e7e84db8123277b5df2d7d567cbbdccdf4f8c6/docs/STATEFUL_TRANSITION_TRAJECTORY.md) | Runtime transition events, generic journal projection, and trajectory receipts are distinct integrity views; a model revision may occur without advancing logical state time. |
| VL-K [Ground Contract](https://github.com/Kier73/VL-K/blob/283c8cb0381a4e5491b5b47e8fabf573bfa44593/docs/VL_CONTRACT.md) | Ground version and committed state revision are different identity dimensions. |

The source snapshots inspected for this experiment were In-Formation-Space `cf84341a1500530dec39d941e05677ee13608d31`, FileVisor `55989103a8f9818d4870dcb85be3612f87bd6860`, E-CPU `32e7e84db8123277b5df2d7d567cbbdccdf4f8c6`, and VL-K `283c8cb0381a4e5491b5b47e8fabf573bfa44593`. These are review pins, not claims that all cross-repository integration suites were run together.

## Finite fixture

The fixture has one source with a value in \(\mathbb{Z}/4\mathbb{Z}\). Its transition Ground is fixed at `ground-v1`; each committed intervention increments the source's monotonic state revision and advances the value modulo four.

Three independent revisions are tracked:

1. **Ground version** — which admitted transition/observation law governs the source.
2. **State revision** — which committed source state a reading describes.
3. **Intention revision** — which query contract the receiver is currently being asked to satisfy.

An observation receipt binds all three relevant identities: source identity, Ground version and state revision, plus intention identity/revision and query identity. Payload and event digests detect internal alteration; they are not signatures or authority credentials.

## Executed scenarios

### 1. A historical observation may remain valid

A `snapshot` Intention pins state revision 0. The provider captures the value at revision 0, but delivery is delayed. While it is in flight, the source advances to revision 1. After the return, authorization, and interpretation stages, the receiver may still answer the original snapshot query from revision 0. The evidence has not become false merely because the live source moved on.

The same receipt cannot be silently re-labelled to satisfy a newer Intention revision. That is a separate refusal: `intention revision changed`.

### 2. Current-state queries reject stale returns

A `current` query captures evidence at revision 1. The source advances to revision 2 before that evidence is returned. The receipt remains internally valid historical evidence, but it cannot answer the current-state query: the receiver returns `source revision changed`.

A fresh measurement against revision 2 satisfies the same current-state query. The receiver compares exact source pins, not completion order.

### 3. Out-of-order completion does not reverse source history

Two attempts capture at revisions 0 and 1. The newer attempt is delivered first and is accepted against revision 1. The older attempt is delivered afterward and is refused as stale. Arrival order cannot overwrite the source's revision order.

### 4. Intention and Ground changes are different refusals

A receipt from Intention revision 1 cannot be used to answer revision 2, even when the source pin happens to match. A receipt from `ground-v1` cannot be interpreted under `ground-v2`. Neither condition is treated as a negative reading or a model-mismatch discovery.

### 5. Only a genuine model mismatch enters hypothesis revision

The fixture creates a fully returned, receiver-admitted, evidence-authorized and interpreted value outside the declared prediction set. It reaches `unresolved` with the exact model-mismatch reason expected by the existing hypothesis-revision bridge. The integration tests pass that exact attempt into `HypothesisRevisionLedger.propose_from_unresolved_attempt()`.

The candidate remains proposed. Only after a separate `supported` validation result and explicit activation does it enter a new immutable hypothesis-set revision. A stale result, timeout/no-result, rejection, or unadmitted return cannot be used to propose the same candidate.

### 6. Hard process death after commit, before publication

The subprocess commits one source intervention and its idempotent operation receipt in one atomic local owner-store replacement, then terminates itself with exit code `73` before publication. A fresh process reopens the store and retries the same operation identity.

Observed result:

- source state revision after crash: `1`;
- source state revision after retry: `1`;
- operation ledger entries: `1`;
- retry created a new source effect: `false`;
- publication after recovery: `published`.

This tests the committed-but-unpublished cut. It does not claim that a local journal can make arbitrary remote side effects exactly-once. In a deployed system the effect owner must provide an atomic/idempotent commit boundary; FileVisor's operation ledger separates semantic commit from publication, and E-CPU's recovery lineage is needed when state authority spans independent hosts.

## Core rule

The measurement-admission predicate is intention-relative:

\[
\operatorname{Admit}(e,I,S) =
  \operatorname{Integrity}(e)
  \land \operatorname{IntentionMatch}(e,I)
  \land \operatorname{GroundMatch}(e,I)
  \land \operatorname{Freshness}(e,I,S)
  \land \operatorname{Predicted}(e,I)
\]

For a snapshot Intention, `Freshness` means the evidence pin equals the exact requested snapshot pin; the live source may since have advanced. For a current-state Intention, it means the evidence pin exactly equals the receiver's currently admitted source pin. This prevents a blanket "latest only" rule from destroying legitimate historical evidence, while also preventing stale observations from satisfying current-state requests.

`Predicted` is task/model-relative. A correctly acquired, admitted, interpreted value outside the supplied prediction model is a model mismatch. A timeout, denial, transport failure, stale pin, or changed Intention is not.

## Reproduction

From the repository root, Python 3.10 or newer, standard library only:

```sh
python -m unittest discover -s experiments/intervention-aware-asynchronous-measurement -p 'test_*.py' -v
python experiments/intervention-aware-asynchronous-measurement/experiment.py --output experiments/intervention-aware-asynchronous-measurement/results.json
python experiments/intervention-aware-asynchronous-measurement/audit_report.py experiments/intervention-aware-asynchronous-measurement/results.json
python -m py_compile experiments/intervention-aware-asynchronous-measurement/*.py
```

The tests directly import the existing `bridges/hypothesis-revision` implementation when run from an In-Formation-Space checkout. The focused workflow runs all tests in that checkout, including the three cross-bridge handoff tests.

## Evidence and limits

- The source and all observation values are generated by a supplied, closed, finite fixture. No external sensor or law is inferred.
- The effect owner is single-writer and stores source state plus operation receipt in one atomic local file replacement. Concurrent writers, remote effect owners, network partitions, authority revocation, malicious storage, and power-loss semantics are outside this experiment.
- The hard-kill test is a real child-process termination at the selected commit/publication cut. It is not a distributed two-host recovery test.
- There is no real network delay or scheduler race; out-of-order delivery is deterministically controlled by the fixture.
- Content digests provide integrity checks against the stored bytes but do not prove identity, authority, freshness, anti-rollback, or independent execution.
- No E-CPU quorum protocol or full FileVisor `OperationLedger` is reimplemented or claimed as exercised. Their exact contracts are reviewed and mapped; DCP-003 tests the finite adapter boundary.
- The experiment does not establish that every asynchronous provider exposes a strong source revision. Weak or unknown source pins require separate admission policy and must not be silently treated as strong.

## Next frontier

**DCP-004 — Concurrent observer-host joins and source-lineage arbitration.** Extend from one source owner to two or more independently revisioned providers. Make partial results arrive from different Ground versions and authority epochs; test whether a join can construct a measurement only when its component evidence has a valid common lineage or an explicit cross-Ground transport proof. Include concurrent updates, quorum-supported high-water selection, crash during partial join, and refusal of mixed/stale evidence. Reuse E-CPU recovery lineage, trajectory receipts, In-Formation-Space context/transition evidence, and FileVisor's independent source pins and operation journal rather than building parallel authorities.
