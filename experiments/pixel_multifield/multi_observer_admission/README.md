# PIX-012 — Source-pinned multi-observer action admission

PIX-012 advances PIX-011's next-frontier proposal: action models are no longer
admitted from a single affordance projection. A visual-raster return and an
accessibility-tree return must first join under PIX-006's exact source,
Ground, and Intention contract. Only then does a separate model verifier test
the operation's required preconditions and produce a versioned proposal.

## Composition

- **PIX-011** supplies the offline browser fixture, raster-only marker
  measurement, observed control affordances, allow-listed action models,
  prediction, and fresh successor comparison.
- **PIX-006** supplies typed ObserverReturn, JoinIntention, SourcePin,
  join_observations, and FileVisor-backed JoinSession.
- **PIX-005** supplies dispatch/effect/successor/result/publication lifecycle.
- **PIX-009** supplies selective token refinement after a localized
  prediction residual.
- **FileVisor** retains observer-return artifacts, joined results, and action
  lifecycle results in its actual local journal and operation ledger.

The join requires both observers. It refuses mixed source revisions,
Intention revisions, invalid receipts, missing returns, and contradictory
overlapping fields. The model verifier then checks that every declared
precondition is supplied by its designated modality. For example, step
requires the visual lane to report a visible target and the accessibility
lane to report an enabled Step target button. One lane cannot substitute for
the other.

## Critical interpretation boundary

The raster and accessibility observations are complementary projections of
the same offline browser acquisition. They are **not** claimed to be
independent authenticated witnesses, separate physical observers, or a
quorum. A future multi-host observer fabric must bind authenticated origins
and acquisition dependencies before independence can be claimed.

The action model registry remains explicit and versioned; it is not a learned
semantics engine. The model verifier is separate from the observer join. A
joined measurement is not automatically a transition proof: only the exact
declared fixture preconditions and successor predicates are checked.

## Reproduce

With the pinned cross-repository dependencies installed by
.github/workflows/pixel-multifield.yml:

~~~sh
python -m unittest discover \\
  -s experiments/pixel_multifield/multi_observer_admission \\
  -p 'test_*.py' -v

python experiments/pixel_multifield/multi_observer_admission/run_experiment.py \\
  --output /tmp/pixel-012-multi-observer-action-admission.json
~~~

The deterministic run performs baseline and fault-injected interactions.
Each admitted model follows a published FileVisor observer join, then the
existing PIX-005 lifecycle. The drift trial verifies that the action effect
can commit while its prediction is wrong; PIX-009 refines only the residual
region.
