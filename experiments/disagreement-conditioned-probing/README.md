# DCP-001 — Disagreement-conditioned probing

**Status:** exact finite experiment, version 0.1. It establishes a counterexample to one proposed probe heuristic inside the supplied finite model. It does not establish a general optimal inquiry policy or any property of an external observer.

## Question

Does the candidate chart that creates the most raw disagreement with the current chart necessarily provide the most useful new measurement for a declared intention?

**Falsifiable hypothesis H1:** ranking probes by the number of state pairs they separate inside existing observation cells will always select a probe whose task value is at least as high as the other available probes.

DCP-001 is designed to falsify H1 with a finite counterexample, then compare a task-relative alternative.

## Fixture

There are sixteen equally likely states, represented by integers `0..15`, and two available actions `{0, 1}`. The current chart reveals state bit 0. The intention is to choose an action equal to a designated state bit.

Two candidate probes are offered:

| Probe | Information revealed | Declared cost |
|---|---|---:|
| `task_bit_1` | Bit 1 | 1 |
| `pair_bits_2_3` | Bits 2 and 3 | 2 |

The controller is a stationary deterministic mapping from current observation cells to actions. Its value is the exact fraction of the prior mass for which the selected action matches the intention. All policies are enumerated; no floating-point arithmetic is used.

For a candidate probe `q`, the report counts (a) all pairs that were previously indistinguishable but are split by `q`, and (b) pairs that require different task actions and are split by `q`. These are diagnostics, not substitutes for exact task value.

## Result

For the intention “choose action equal to bit 1”:

- Baseline chart value is `1/2`.
- `pair_bits_2_3` separates **48** previously indistinguishable pairs, more than the **32** separated by `task_bit_1`, but it separates **zero** task-conflict pairs. Its task value remains `1/2`.
- `task_bit_1` separates all **32** task-conflict pairs and raises task value to `1`.
- Raw disagreement therefore selects `pair_bits_2_3`; exact task-value gain per declared cost selects `task_bit_1`.

For the alternate intention “choose action equal to bit 2”, the same `pair_bits_2_3` probe becomes sufficient and the winner changes. This is the intended demonstration that relevance belongs to the intention/observer contract, not to a chart in isolation.

The counterexample rejects the inference “more chart disagreement implies more useful information.” It does not reject disagreement as a way to generate candidate probes. It says candidate ranking needs a declared task and an explicit sufficiency/value test.

## Reproduction

Run from this directory:

```sh
python run_experiment.py --target-bit 1 --output results.json
python run_experiment.py --target-bit 2 --output results-bit-2.json
python -m unittest -v test_experiment.py
```

The source uses only the Python standard library. `results.json` and `results-bit-2.json` are deterministic exact reports. `validate_report` rebuilds the report through the producer path; `audit_report.py` checks it with a separate majority-count decomposition rather than enumerating policies. Together they reject altered fields and support the exact finite result. The SHA-256 digest detects content changes only when compared with a trusted expected digest; it is not an authenticity or authority credential.

## Limits

- The state set and observation functions are fully supplied. No law is inferred from a finite trace. The producer and checker share the declared fixture definition, so this is independent calculation over a fixed known model, not an independent acquisition of source truth.
- The experiment has one decision and no state transitions; it does not test transition congruence, temporal return, or recovery.
- The controller class is stationary and deterministic. A memoryful, stochastic, or history-aware controller can have different value.
- Costs are declared symbolic units, not measured latency, bytes transferred, energy, or money.
- All probes are treated as available; there is no source identity, admission, cryptographic attestation, or real sensor independence.
- The exact policy enumeration is intentionally bounded to a small fixture.

## Interpretation and next gate

The useful next interface is not a scalar “surprise” score. It is a staged proposal:

1. use cross-chart disagreement to propose candidate distinctions;
2. ask whether each candidate separates states that the current intention requires the observer to distinguish;
3. evaluate the resulting representation under the declared controller/task class;
4. select subject to declared measurement and verification budgets;
5. keep unknown, unavailable, and unauthorized measurements distinct from negative observations.

The next experiment should add a finite transition system and test whether task sufficiency is enough for the requested operation, or whether a transition-congruent quotient is required for future navigation. This should reuse the existing Observation Equivalence bridge and GCI/RIV work rather than reimplement their proof machinery.
