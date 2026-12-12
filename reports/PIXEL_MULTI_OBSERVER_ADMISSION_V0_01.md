# PIX-012 — Multi-observer evidence admission

**Status:** implementation committed on `pixel-012-multi-observer-admission`; ten local unit tests and six deterministic scenarios passed before publication. GitHub Actions verification is pending.

## Motivation

PIX-011's next frontier called for composing visual, accessibility, and verifier observations while preserving source/Ground/Intention lineage and refusing unsupported actions. This experiment implements that admission boundary as a standalone standard-library prototype.

## What was built

See [the implementation](../experiments/multi_observer_action/README.md).

The admission contract requires:
1. Exact source, source revision, Ground revision, Intention identity/revision, and frame digest equality.
2. Evidence payload integrity against its SHA-256 digest.
3. Visual, accessibility, and verifier modalities.
4. Distinct acquisition-lineage identifiers; different modality labels alone do not count as independent evidence.
5. Agreement on overlapping claims.
6. Independent observation of every action-model precondition by every required modality.

An admitted action receives a deterministic operation identity derived from the stamp, model revision, and evidence digests. A small effect state machine preserves an unknown outcome during recovery rather than retrying blindly.

## Local verification

- `python -m unittest -v`: 10/10 passed.
- `python run_experiment.py --output /tmp/pix-012.json`: 6/6 deterministic scenarios passed.
- Cases: successful admission; same-renderer false plurality; stale Intention; observer disagreement; false precondition; missing accessibility evidence.
- Illustrative geometric shared-index accounting: distance 2 and alphabet size 8 gives (2\log_2 8=6) bits.

These are local synthetic tests, not browser, remote-effect, production, or theorem-level verification.

## Mathematical bridge and limits

The geometric tensor functional suggests a cost of distance times the logarithm of shared alphabet size. The prototype exposes this as an explicit accounting proxy, not as a proven lower bound on real transport, evidence entropy, or computational cost. The two-error rank theorem suggests preserving distinct error channels; this prototype does not implement its rank estimate.

## Open obligations

- Authenticate observer lineage and capture receipts; current lineage IDs are adapter assertions.
- Replace the in-memory reference ledger with the existing durable PIX-005/FileVisor operation ledger and effect-owner reconciliation.
- Connect to PIX-011's Playwright fixture and independently decode the successor raster.
- Measure acquisition cost against intention-relative information gain without conflating measured costs and theoretical proxies.
