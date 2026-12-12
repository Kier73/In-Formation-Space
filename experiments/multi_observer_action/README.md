# PIX-012 — Multi-observer evidence admission and recoverable action identity

**Status:** prototype implemented; ten local unit tests and a six-scenario deterministic fixture executed. Not yet integrated with PIX-011's Playwright/FileVisor adapters.

## Question

Can visual, accessibility, and independent-verifier observations jointly admit a modeled action without treating correlated renderings as independent evidence, borrowing a missing precondition from another observer, or reusing stale evidence after the source, Ground, Intention, or frame changes?

## Design

The standard-library reference implementation adds immutable source/Ground/Intention/frame stamps; modality- and lineage-labelled observer evidence with normalized claims and SHA-256 integrity digests; explicit action-model preconditions and successor predicates; fail-closed decisions for stale evidence, missing modalities, correlated lineages, disagreement, and unmet preconditions; deterministic operation identity; and an effect state machine that reports unknown during recovery rather than blindly retrying.

Every required modality must independently witness every action precondition. Three modality labels do not establish independence: all acquisition lineage IDs must differ. This is a conservative fixture policy, not a universal theorem about observer independence.

## Run

```sh
python -m unittest discover -s experiments/multi_observer_action -p 'test_*.py' -v
python experiments/multi_observer_action/run_experiment.py --output /tmp/pix-012.json
```

## Result

Ten unit tests pass. The six-scenario fixture covers successful admission, same-renderer false plurality, stale Intention, conflicting observers, globally false preconditions, and missing modality. See `results.json`. This is local deterministic synthetic evidence, not browser or production verification.

## Mathematical connection (carefully scoped)

The geometric tensor cost for a shared index is `distance * log2(dimension)`. Here it is only an illustrative accounting function for a declared observer-to-observer relation. It is **not** claimed to be a lower bound on network traffic, evidence entropy, or computational work. The two-error tensor rank theorem motivates separating distinct error channels; this prototype does not implement that theorem or claim a rank certificate.

The operational transfer is structural: preserve exact identity and lineage while composing partial observations; do not assume a lossy or correlated representation preserves every task-relevant distinction; and keep the effect record separate from the predicted successor.

## Boundaries and next work

- Lineage IDs are asserted by the adapter, not cryptographically authenticated. Production integration must bind them to authenticated capture/provider receipts and model their dependency graph.
- The ledger is in-memory. Integration must reuse PIX-005/FileVisor's durable OperationLedger and effect-owner reconciliation.
- No browser action is executed. PIX-013 should connect admission to PIX-011's offline Playwright fixture, add a genuinely independent raster verifier, and retain visual/accessibility disagreement as a first-class residual.
- A later experiment should measure acquisition cost against task-relative information gain, keeping measured cost separate from the geometric proxy.
