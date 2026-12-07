# DCP-002 — Compositional procedural measurement formation

**Status:** exact finite experiment, version 0.1. It tests a finite Ground and a declared set of observer, composer, verifier, and receiver roles. It does not establish a general theory of measurement, external source truth, or physical observer independence.

## Question

Can a finite sequence of typed roles compose a new task-aligned measurement while preserving the distinction between:

1. information acquired from a source;
2. a new coordinate derived from already acquired observations;
3. sufficiency for one requested result; and
4. suitability as a reusable transition state?

DCP-002 is the transition-aware continuation of [DCP-001](../disagreement-conditioned-probing/README.md). It reuses the repository's [Observation Equivalence bridge](../../bridges/observation-equivalence/README.md), especially its finite transition-congruence contract, and the intention-relative factoring demonstrated by [GCI-003](../cross-ground-continuity/gci003/README.md). It does not duplicate those implementations as a general library; the experiment carries a small self-contained fixture and a separate auditor so it can be reproduced independently.

## Finite Ground

The state is a three-bit tuple `s = (x,p,r)` over `S = {0,1}^3`. Two total actions are declared:

```text
advance:      (x,p,r) -> (x XOR p, p, r)
toggle_phase: (x,p,r) -> (x, p XOR 1, r)
```

All eight states and both actions are explicitly included; every transition remains in the finite Ground. The initial source observer `A` measures `x`. Candidate source observers `B` and `C` measure `p` and `r`, each at one declared symbolic cost unit.

Three intentions are supplied:

| Intention | Required result | Minimum added measurements |
|---|---|---|
| `current_x` | `x` now | none |
| `next_x` | `x XOR p`, the `x` coordinate after `advance` | `B` |
| `mixed_next` | `x XOR p XOR r` | `B` and `C` |

The planner enumerates every subset of the two offered measurements and selects the minimum tuple `(declared cost, number of measurements, lexical IDs)` that makes the requested result constant in every remaining observation fiber. Each failure has a concrete pair of indistinguishable states that require different results.

## The role composition

The executable path for `next_x` is:

```text
Intention(next_x)
  -> pinned Ground (S, actions, transition)
  -> current Observer A(x)
  -> identify sufficiency obstruction
  -> Measurement Provider B(p)
  -> Composer XOR(A, B)
  -> derived coordinate D = x XOR p
  -> Verifier: D == requested result for all 8 states
  -> Receiver: admit for this task
```

For `mixed_next`, the sequence extends with `Measurement Provider C(r)` and a second XOR composition:

```text
D = XOR(A, B)
M = XOR(D, C) = x XOR p XOR r
```

The test also checks the alternate parenthesization `A XOR (B XOR C)` over the entire finite Ground.

## Main result: task sufficiency is not transition congruence

The same derived measurement can be valid for a narrow intention and unsafe as a general state abstraction.

- `A` is sufficient for `current_x`, but its partition is not transition-congruent: two states with the same `x` can take `advance` to different observed `x` values because their `p` values differ.
- `D = A XOR B` exactly equals the result requested by `next_x` on all eight states. Thus `D` is task-sufficient. It is not transition-congruent under the declared actions, so it must not be reused as a general navigation state.
- The joint observation `AB = (x,p)` is transition-congruent for both declared actions. It is the richer representation that safely supports repeated navigation for this finite Ground.
- `M = D XOR C` exactly answers `mixed_next`, but its one-bit quotient is likewise not transition-congruent.

This creates two distinct receiver decisions: **admit a result for the named task** and **admit a representation as a reusable transition state**. One does not imply the other.

## Novelty: information versus derived coordinate

DCP-002 names three different outcomes:

- **Information novelty:** acquiring `B` refines the current `A` partition from two cells to four. Acquiring `C` after `AB` refines the joint partition from four to eight.
- **Derived-coordinate novelty:** `D` is a new task-aligned coordinate, but it is computed from `A` and `B`. It creates no new source distinctions beyond those inputs. The same applies to `M` relative to `A`, `B`, and `C`.
- **Operational novelty:** the composition chain makes an intention result available that the current observer alone could not determine. `next_x` becomes computable after acquiring `B`; `mixed_next` becomes computable after acquiring both `B` and `C`.

This distinction is important: an algebraically new expression is not automatically new information. It may still be a valuable new instrument for a task, provided its scope is explicit.

## Negative control

The candidate `WRONG_XOR = x XOR r` is not sufficient for `next_x`. The report retains a concrete counterexample pair. The independent auditor rejects an altered claim that it is sufficient. This prevents a composer from being admitted merely because it has the right shape or operator label.

## Reproduction

From this directory, using Python 3 standard library only:

```sh
python run_experiment.py --output results.json
python -m unittest -v test_experiment.py
python audit_report.py results.json
```

The producer enumerates all eight states, every observation fiber, all pairs in each fiber, and every action. The independent auditor does not import the producer; it reconstructs partitions and checks pairs directly. The producer additionally verifies that the serialized report exactly matches deterministic reconstruction. The report digest is a content-integrity identifier, not a signature or authority credential.

## Verification scope and limits

- The model is finite, deterministic, closed, and fully supplied.
- The candidate observer projections and costs are local fixture capabilities, not authenticated remote sources.
- Costs are declared symbolic units, not measured latency, bandwidth, energy, or monetary prices.
- The controller has no hidden state; there is no stochasticity, partial action enabledness, asynchronous acquisition, transport, or recovery in this experiment.
- The result proves only the stated claims over all eight states and two declared actions.
- The algebraic result does not show that all measurement formation can be reduced to XOR, finite-state systems, or deterministic observers.

## Relation to current research

- DCP-001 tests that raw chart disagreement is not a sufficient probe-ranking rule.
- The Observation Equivalence bridge already distinguishes current-output equality from transition congruence and supplies finite witness/refinement logic.
- GCI-003 already studies task-relative sufficiency, additional observer measurements, and refusal when permitted evidence is inadequate.
- RIV-001 measures task-value loss under finite representation ablation.
- TDL-001–006 and TRACE-002 study minimal information deficits, cost-aware observation acquisition, and observer identity/admission.

DCP-002's contribution is their small compositional joining experiment: a measurement provider extends an observer; a composer creates a derived task coordinate; a verifier checks its meaning; and a receiver separates task admission from general navigation admission.

## Next gate — DCP-003

Add one controlled intervention and one asynchronous measurement provider. Then test whether the role graph can preserve causal order, evidence identity, and state revision when measurement changes the source or arrives after the intention has been revised. The next implementation should reuse the existing Evidence-gated Observation Path, append-only hypothesis revision, E-CPU authority lineage, and FileVisor operation/effect journal rather than create new transport or authority subsystems.

