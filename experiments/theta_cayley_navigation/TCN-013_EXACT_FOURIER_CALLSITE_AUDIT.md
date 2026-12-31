# TCN-013 — Exact Fourier result: repository call-site audit

**Date:** 2026-12-31  
**Status:** inspected candidate inventory; no FFT/WHT backend replaced.

## External result and model

Josh Alman proves that the Fourier transform on every finite abelian group of order \(N\), including the DFT at every length, has a binary linear circuit over \(\mathbb C\) of size \(O(N\sqrt{\log N})\). The WHT construction uses rational coefficients. The proof uses triangular batches, Hamming-weight interval decomposition, sparse matrix applications, short products of commuting involutions, and a three-pass identity with nilpotent correction.

The companion Big O Speedrun result reports a uniform exact DFT program with \(O(N\sqrt{\log N})\) work in its stated RAM model, charging circuit construction, scalar preparation, indexing, and memory operations while supplying one root of unity at unit cost.

These are exact arithmetic/circuit bounds. They do not establish floating-point stability, practical speedup over optimized FFT libraries, or compatibility with every finite field.

## Highest-priority actual DFT candidate: TCN-001

File: `experiments/theta_cayley_navigation/theta_cayley.py`

Function: `_peak_scan(p, x, phasors)`

The function constructs a padded array of shape \(p\times p\), then calls:

```python
fourier = np.fft.fft(padded, axis=1)
```

This performs a batch of \(p\) independent length-\(p\) DFTs. The code scans all quadratic dechirps and linear frequencies, so it is a genuine full-transform call site, not merely a use of spectral terminology.

**Theoretical opportunity:** if the exact DFT circuit can be constructed and applied economically, the transform portion of the batched scan has a candidate gate-count change from \(O(p^2\log p)\) to \(O(p^2\sqrt{\log p})\), before accounting for the rest of the scan and any shared setup.

**Why not replace NumPy now:**

- Current observations are noisy floating-point complex phasors; the proof is exact over \(\mathbb C\).
- Numerical stability of the large rational/algebraic circuit coefficients is not established by the theorem.
- The circuit's constants, intermediate values, workspace, memory traffic and output materialization need measurement.
- The current tested range is small enough that optimized FFT constants are likely important.
- The input/output array itself has \(p^2\) entries; the transform improvement does not remove that storage or the full scan.

The first experiment should therefore compare an exact/high-precision reference on small primes, then a numerically controlled implementation against NumPy on increasing primes. Report transform setup separately from repeated batch execution.

## Additional actual FFT call sites

| File / function | Transform | Applicability |
|---|---|---|
| `experiments/quadratic_transfer_grounds/branch.py::fit_frame` | One length-\(p\) FFT after demodulation | Candidate exact DFT backend; one transform per fit, so setup amortization is weaker. |
| `experiments/quadratic_transfer_grounds/transfer.py::direct_transfer` | Repeated length-\(p\) inverse FFTs in a direct numerical reference | Candidate for controlled comparison only; it is an independent numerical reference and must not be replaced by the implementation it validates. |
| `experiments/quadratic_transfer_grounds/branch.py::dense_quadratic_reference` | Repeated length-\(p\) inverse FFTs | Preserve as a reference path; use a separate optimized execution path if ever tested. |
| `experiments/spectral-ground-navigation/navigator.py::cancellation_hint` | FFT of a histogram, default width 256 | Not a priority: small fixed transform, likely dominated by constants and data preparation. |

The TCN-001 batched scan is the first benchmark target because the same transform length is applied across many rows and setup may be amortized.

## WHT candidate and finite-field restriction

File: `experiments/quadratic_transfer_grounds/relational_ground.py::_walsh`

This is a complete normalized WHT over \(\mathbb F_p\) for odd primes and power-of-two vector lengths. It remains a direct candidate for the paper's WHT construction in terms of transform identity, but not yet in coefficient domain.

The published WHT circuit is rational. The proof uses finite exponential polynomials and chirp matrices with factors such as \(2^{-f}\); its nilpotent correction uses factorial denominators \(1/k!\). A rational circuit can be reduced modulo \(p\) only if **every denominator of every gate and output scalar** is a unit modulo \(p\). It is not enough that the final WHT matrix has entries \(\pm1\), or that \(p\) is odd.

The new `linear_circuit.py` evaluator implements this safety rule: it refuses any coefficient denominator that is not invertible modulo the target modulus. The current butterfly is the reference and fallback. No optimal rational WHT circuit has been imported, and no modular speedup is claimed.

The sparse clause-to-spectrum builder and conditional coefficient restriction are not full transforms. Keep them sparse; do not route them through a dense WHT.

## Candidate experiment protocol

1. **Freeze semantics.** Record transform length, sign convention, normalization, scalar domain, input ordering and output ordering.
2. **Establish exact reference.** For small lengths, compare candidate circuit output against the direct DFT/WHT matrix on every basis vector.
3. **Import circuit constants.** Record coefficient bit lengths, denominators, root-of-unity source, and circuit digest.
4. **Prove scalar-domain compatibility.** For modular arithmetic, check every denominator. For complex floating point, establish precision and error bounds; do not infer stability from exactness.
5. **Measure separately.** Circuit synthesis, constant preparation, repeated execution, output materialization, memory and peak workspace.
6. **Compare against the actual optimized baseline.** Use NumPy's FFT on the same shapes and data, with controlled BLAS/thread settings and repeated runs.
7. **Admit by measured threshold.** Keep the current FFT as default where it wins and as independent oracle/fallback. Never replace a reference with itself.
8. **Preserve evidence.** Store exact basis-vector parity, randomized differential checks, numerical error distributions, timings and the selected backend reason.

## Repository links and provenance

- [Alman, *Optimal-Size Linear Circuits for the Walsh-Hadamard Transform and all Finite Abelian Fourier Transforms*](https://hexagonmath.org/2612.12732v1).
- [Big O Speedrun exact DFT](https://bigospeedrun.com/exact-dft).
- [TCN-011 exact linear-circuit foundation](../quadratic_transfer_grounds/README.md).
- [TCN-001 source](theta_cayley.py).
- [TCN-002 source](../quadratic_transfer_grounds/transfer.py).

This audit identifies where the theorem may apply. It does not claim an implementation of the optimal circuit or a practical performance improvement.


## Complementary finite-field WHT result

The modular WHT path has a separate applicable optimization. Alman's 2023 lookup-table construction gives \(O(N\log N/\log\log N)\) bit operations for a fixed-size finite field. It does not require reducing the 2026 rational circuit modulo the field, so it avoids the latter's gate-denominator compatibility obstacle.

The bounded-memory implementation and exact parity tests are recorded in [TCN-014](../quadratic_transfer_grounds/README.md#tcn-014--finite-field-lookup-table-walsh-backend). It remains a selectable research backend with a strict table-size cap and butterfly fallback, not a global replacement. The theorem's asymptotic guarantee assumes a fixed field size; the implementation's odd-composite-modulus support is a correctness extension only.


## Exact DFT verification substrate

The TCN-001 DFT candidate now has a small-prime exact reference in [`cyclotomic_dft.py`](cyclotomic_dft.py). It represents \(\mathbb Q(\zeta_{4p})\) exactly, embeds complex floating inputs as exact binary rationals, and verifies a naive prime-length DFT circuit against the exact matrix. This provides a semantics oracle for future optimal-circuit imports and for comparing NumPy's floating output. The reference is quadratic-size and is not a performance backend.
