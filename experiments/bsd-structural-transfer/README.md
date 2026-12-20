# BSD-inspired structural evidence primitives (experiment)

This experiment extracts reusable *computational patterns* from the BSD proof
architecture and aligns them with existing work in Structural Vision,
Intelligent Emulation, E-CPU, FileVisor and R-CPU.

It is not a BSD implementation, and none of these utilities establishes a
number-theoretic theorem.

## Included

- Exact rank over Q using `fractions.Fraction`.
- Progressive filtrations with one-row innovation witnesses in the current
  right kernel.
- Global consistency checking for rational linear constraints.
- A sample-Gram second-moment participation ratio for comparing redundant
  versus diverse observation channels.
- Cumulative rank profiles for heterogeneous specialist channels.
- Rank-aware pixel-token feature analysis with explicit fixed-point quantization and source token IDs.

## Run

```sh
python -m unittest -v test_structural_evidence.py
```

## Mathematical boundaries

The exact rank and consistency outputs are algebraic facts about the supplied
finite rational matrices. They do not prove that a model of the world is
correct.

The participation ratio `tr(G)^2 / ||G||_F^2` is a descriptive effective-rank
proxy for a sample Gram matrix. It is not the exact matrix rank, a probability
bound, or a substitute for the BSD manuscript's specific second-moment
argument.

A pair of observation channels may each be internally consistent while their
union is inconsistent. The test suite includes a minimal three-equation
example illustrating why pairwise compatibility must not be promoted to
global consistency.

## Existing project connections

- Structural Vision: `formal/VLObserver/InnovationRank.lean` formalizes the
  relationship between row-span novelty and a nonzero witness in the right
  kernel. This experiment provides an executable rational-matrix counterpart.
- E-CPU: `mailcpu/recurrence_observer.py` explicitly limits recurrence
  verification to the observed finite window. Preserve that epistemic boundary
  when connecting recurrence predictors.
- Intelligent Emulation: byte-position predictors should distinguish a
  verified recurrence window from a future-state guarantee, and measure
  cross-lane independence rather than only per-lane fit.
- FileVisor: source-linked partial observations can be represented as
  constraints; contradictions should remain visible instead of being averaged
  away.
- R-CPU: phase-conditioned transition hypotheses can be treated as candidate
  constraints, but floating phase measurements must not be silently promoted
  to exact algebraic evidence.

## Next experiments

1. Compare independent, duplicated and correlated channels on synthetic
   observations.
2. Apply the profile to bit-predict lanes and pixel-token feature channels.
3. Carry source/revision provenance alongside every observation row.
4. Connect recurrence-window verdicts to prediction admission.
