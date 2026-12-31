# SPN-011 — Optimal-size Walsh circuits: applicability and field-safety gate

**Date:** 2026-12-31  
**Status:** research integration plan; no replacement implementation claimed.

## External result

Josh Alman's 2026 paper, [*Optimal-Size Linear Circuits for the Walsh-Hadamard Transform and all Finite Abelian Fourier Transforms*](https://hexagonmath.org/2612.12732v1), gives a binary linear circuit of size \(O(N\sqrt{\log N})\) for the WHT on \(N=2^k\) entries, using rational coefficients. It reduces the Fourier transform on every finite abelian group, including cyclic groups of every order, to WHT calls and linear gates. The [Big O Speedrun exact-DFT board](https://bigospeedrun.com/exact-dft) reports the corresponding uniform exact DFT program as Lean verified.

This is a circuit-complexity result, not a ready-made Python drop-in. The paper's construction, coefficient-generation algorithm, and model must be ported and tested before claiming an implementation-level improvement.

## First concrete call site

The function _walsh(values, p) in experiments/quadratic_transfer_grounds/relational_ground.py currently uses the standard in-place butterfly:

- input length is a power of two, \(N=2^r\);
- arithmetic is in \(\mathbb F_p\), for declared odd primes in the current bounded domain;
- the output is normalized by multiplying by \(N^{-1}\pmod p\);
- the operation costs \(O(N\log N)\) field operations.

This is the first candidate for an optimized WHT backend because it actually computes a complete Walsh transform. It is distinct from the SPN sparse coefficient path.

## Do not replace these operations

The following operations have different cost structures and semantics and should remain unchanged unless a separate proof establishes a benefit:

- spectral_phase_navigation/walsh_phase_navigation_probe.py::spectral_coefficients: sparse clause-to-spectrum construction directly emits at most eight terms per width-three clause.
- conditional_coefficients: exact restriction by \(c'[S]=c[S]+(-1)^b c[S\cup\{i\}]\), without a dense transform.
- rank_block_bounds.py: exact minimization over \(2^r\) parity coordinates for a rank-\(r\) support block.
- Receipt verification: independently reconstruct coefficients from the source formula and verify the bound. Never replace source recomputation with trust in a fast transform's cached output.

A full WHT is not a universal accelerator for sparse spectral construction, low-rank block minimization, or proof checking.

## Critical field-compatibility gate

The published WHT circuit uses rational coefficients. The current _walsh uses modular arithmetic over odd prime fields. A rational coefficient \(a/b\) can be mapped to \(\mathbb F_p\) only if \(b\not\equiv0\pmod p\).

Before a modular backend can use the circuit, it must:

1. Extract or generate the complete rational circuit, including all intermediate coefficients.
2. Canonicalize every coefficient as a reduced fraction.
3. Check that every denominator is invertible modulo the selected prime.
4. Prove that reduction commutes with every gate and that the resulting circuit computes the same unnormalized WHT matrix over \(\mathbb F_p\).
5. Apply the existing normalization \(N^{-1}\pmod p\) only after verifying that \(p\nmid N\), which holds for odd \(p\) and power-of-two \(N\).
6. Refuse the optimized backend for a prime if any denominator is noninvertible or any compatibility proof is unavailable.

Do not infer denominator safety merely from the statement “rational coefficients.” If a circuit's denominators are not admissible for a target prime, retain the existing butterfly.

## Expected benefit and honest cost model

For a complete WHT, the theoretical gate-count change is from \(O(N\log N)\) to \(O(N\sqrt{\log N})\). The theorem has unspecified constants. For small and moderate \(N\), the existing butterfly may remain faster and simpler.

A real implementation must charge:

- circuit synthesis and coefficient preparation;
- exact coefficient storage and arithmetic;
- modular denominator checks and conversion;
- gate execution and temporary memory;
- output normalization;
- validation and any fallback decision.

The Big O Speedrun exact-RAM result charges its own program construction and scalar/index work in its specified model. That does not automatically transfer to this Python implementation or its finite-field semantics.

## Validation plan

Build the optimized implementation as a separate backend; do not change _walsh until the following gates pass.

1. **Matrix identity:** compare the circuit matrix against the exact WHT matrix for all small powers of two.
2. **Basis-vector tests:** every standard basis vector must produce the corresponding exact WHT column.
3. **Differential tests:** compare against the existing butterfly on deterministic random vectors for each supported prime and dimension.
4. **Inverse/normalization:** verify the normalized transform followed by itself is the identity over each supported odd prime.
5. **Coefficient safety:** test primes that divide a deliberately introduced denominator and confirm explicit refusal; test admissible primes and confirm exact agreement.
6. **Adversarial inputs:** zeros, all-ones, alternating signs, single impulses, maximum residues, and vectors with repeated patterns.
7. **Cost evidence:** report circuit gates, coefficient bit lengths, synthesis work, execution work, and peak memory separately.
8. **Threshold selection:** benchmark crossover sizes. Keep the butterfly as the default below the measured threshold and as the mandatory fallback when proof or coefficient checks fail.

The reference implementation and the optimized implementation must remain independent enough for differential checking. The source of truth for existing relational-ground semantics remains the mathematical definition, not either implementation.

## Further candidate audit

Search for other actual full-transform call sites before expanding the integration:

- WHT/FFT routines that materialize all coefficients;
- finite-abelian Fourier transforms with explicit group coordinates;
- repeated transform workloads where a circuit can be reused and its setup cost amortized.

Do not classify Fourier terminology, sparse coefficient maps, spectral bounds, or phase-cycle scans as full transform call sites without inspecting the operation.

## Acceptance criteria

An optimization is admitted only when the field-specific circuit is exact, its setup and execution costs are measured, all existing semantic tests pass, and the independent reference continues to agree. Until then, the result is a research lead, not an activated capability.
