# SPN-001/002 — Phase-preserving spectral restriction and proof-carrying SAT navigation

**2026-11-21 · exact arithmetic · Python standard library · experimental research**

Companion to [PNG-001](../README.md), which implements an exact #SAT frontier/factor-elimination Ground. Here we study a *different representation*: signed Walsh characters of a fixed-width clause-violation energy. We ask whether exact transformations of that description can yield a witness or a separately checkable proof of exclusion, while explicitly charging for construction, branching and verification.

**No general polynomial-time SAT algorithm, P-vs-NP claim, or quantum speedup is established.** Conditional expectation and exhaustive proof branching are classical techniques; the experiment makes their evidence and costs explicit in the spectral/observer-ground framing.

## 1. Exact description and phase

For a 3-clause that is violated when bits on distinct indices `v=(i,j,k)` equal forbidden pattern `b=(b_i,b_j,b_k)`, its violation indicator is

\[
2^{-3}\prod_{v\in\{i,j,k\}}(1+(-1)^{b_v}\chi_{\{v\}}(x)),\qquad
\chi_S(x)=(-1)^{\sum_{i\in S}x_i}.
\]

Therefore \(E(x)=\sum_S \widehat E(S)\chi_S(x)\), and a representation as integer `c[S]=8*E_hat(S)` requires at most `8m` nonzero construction events for `m` three-literal clauses. Coefficient **signs** must be retained; squared magnitudes are not a complete observation.

### Finite counterexample: identical Fourier magnitudes, opposite SAT answers

All eight length-three clauses correspond to a unique forbidden assignment. Use the number of copies in each row as the clause multiplicity:

| Forbidden assignment (binary `x2 x1 x0`) | A | B |
|---|---:|---:|
| 000 | 0 | 1 |
| 001 | 1 | 1 |
| 010 | 1 | 1 |
| 011 | 2 | 1 |
| 100 | 1 | 1 |
| 101 | 2 | 1 |
| 110 | 2 | 1 |
| 111 | 1 | 3 |

Both have ten clauses, \(\widehat E(\varnothing)=5/4\), and \(|\widehat E(S)|=1/4\) for every nonempty `S`. Each has degree-wise power `(3/16, 3/16, 1/16)` and \(\kappa_2=6/7\). Nevertheless A is satisfiable (`000`) and B is unsatisfiable (`E_min=1`). The signed coefficients differ; the third centered moments are `-3/32` and `21/32` respectively. This is an exact, exhaustive finite counterexample to **power-only** sufficiency, not to using the full signed Fourier representation.

The general phase-sensitive cubic statistic is

\[
\mathbb E[(E-\mathbb E E)^3]
=\sum_{S,T:\,S,T,S\triangle T\ne\varnothing}
\widehat E(S)\widehat E(T)\widehat E(S\triangle T).
\]

It captures interactions between coefficients lost by degree-wise power. Its distinguishing ability here does **not** imply it decides arbitrary SAT.

### Correct interpretation of the random-width expectation

For independent uniformly signed random width-`k` clauses, \(\mathbb E[W_w]=m{ k \choose w}4^{-k}\); this raw expectation scales with clause count `m`. The *ratio of expectations* is \(\sum_{j=1}^w {k\choose j}/(2^k-1)\). It does not follow that an individual instance's low-degree power is statistically independent of its satisfiability.

## 2. Restrict without enumerating the hypercube

On fixing variable `i` to bit `b`, exact signed coefficients transform by

\[
\widehat E_{i=b}(S)=\widehat E(S)+(-1)^b\widehat E(S\cup\{i\}).
\]

This is an exact source-preserving transformation for all subsets `S` of remaining variables. It operates on at most `m*2^k` clause-generated terms (fixed-width `k`) without constructing the full `2^n` energy array. Repeated restrictions use a deterministic phase-preserving conditional-mean heuristic and directly verify the final assignment against the original clauses.

**Proposition (conditional expectation).** If a restricted energy has mean \(\mu\), choosing each next bit with no greater conditional mean returns a full assignment `x` with \(E(x)\leq\mu\). When \(\mu<1\), integer/nonnegative clause energies guarantee that assignment satisfies all clauses. When \(\mu\geq1\), a failed greedy path is *not* a proof of UNSAT.

**Proposition (spectral lower bound).** For every completion of a partial assignment `p`,

\[
E_p(x)\ge L_p:=\widehat E_p(\varnothing)
-\sum_{S\ne\varnothing}|\widehat E_p(S)|.
\]

Thus \(L_p>0\) gives a sound UNSAT certificate for that restricted branch. The triangle bound can be very weak; failure to obtain `L_p>0` is **UNKNOWN**.

## 3. SPN-002 typed receipts and independent checking

`produce_receipt` constructs a finite proof tree with four node kinds:

- `sat`: complete explicit witness, evaluated against the original clauses by the checker;
- `positive_lower_bound`: exact reduced rational lower bound, recomputed independently by expanding *residual original clauses*, not trusting the producer's stored Fourier coefficients;
- `split`: both assignments of one free variable are checked; only two UNSAT children entail UNSAT, while either SAT child proves SAT;
- `unknown`: valid explicit refusal when the search-node budget is exceeded.

A canonical, ordered source-formula digest binds a receipt to the intended CNF. Hash identity is conditional on collision resistance; it is not a proof of formula equivalence. The verifier never accepts a claimed status merely from the producer's label. A receipt can be checked with only the original clauses, integer/rational arithmetic, and clause evaluation; nevertheless the verifier and builder are in the same experimental codebase and have not undergone independent formal verification.

A certificate for B above requires **five producer nodes**: a split on the first variable, one already-positive branch, and another split whose two leaves are positive. A receives a direct verified witness.

**Complexity account:** constructing sparse coefficients costs `O(m*2^k)` arithmetic and space up to `O(m*2^k)` terms, fixed k; one restriction costs at most linear in the current term count. Proof-tree exploration can use exponentially many nodes. The independent checker re-expands original clauses for each positive leaf, at `O(m*2^k)` per such leaf, plus witness evaluation. Serialized receipts and proof construction are charged separately from the original CNF description. No global polynomial bound follows.

## 4. Reproduction

From this directory:

```sh
python walsh_phase_navigation_probe.py
python -m unittest -v test_spectral_receipts.py
python spectral_receipts.py
python campaign.py
```

All commands use the Python standard library (tested locally on Python 3.11+). In the initial exact probe, 300 seeded random `n=8,m=30` 3-SAT cases produced 279 SAT formulas under exhaustive truth-table verification; greedy navigation returned a witness for 250. This is a small seeded sample, not a runtime scaling claim.

The SPN-002 tests: **6 passed**; 135 additional random 3-SAT formulas (`n=5..7`) were compared against exhaustive SAT ground truth, with all 135 receiving correct SAT or UNSAT receipts at budget 512, and tampering/UNKNOWN controls passed. The seeded `campaign.py` experiment, with a 256-node budget, produced:

| n | m | samples | exhaustive SAT/UNSAT | receipt SAT/UNSAT/UNKNOWN | avg/max nodes visited |
|---:|---:|---:|---:|---:|---:|
| 8 | 34 | 40 | 31 / 9 | 31 / 9 / 0 | 7.58 / 31 |
| 10 | 43 | 40 | 26 / 14 | 26 / 14 / 0 | 20.48 / 71 |
| 12 | 51 | 40 | 33 / 7 | 33 / 7 / 0 | 24.48 / 137 |

A full reference enumeration was used only for these small tests. These are observations on sampled formulas, not proofs of average-case or worst-case efficiency. For large formulas, a budget miss MUST remain `UNKNOWN`, not `UNSAT`.

## 5. Research continuity

This work answers only a first finite step of the question:

> Can relations among spectral components determine a sequence of transformations that constructs a satisfying state—or produces a verifiable explanation of why none exists—without materializing the full state space?

1. **Established:** Fourier magnitudes alone cannot decide SAT, even at identical individual-coefficient magnitudes; signed coefficients can be exactly restricted; the receipt grammar is sound relative to the independent checker for this restricted width-three model.
2. **Observed:** the produced witnesses, bound leaves and split proofs check successfully on the small stated instances, including explicit negative controls and a budget refusal.
3. **Not demonstrated:** a polynomial bound on search-tree nodes, uniformly short UNSAT certificates, tight positivity bounds, high-width generality, independence from the implementer's code, or an efficient path for arbitrary SAT.
4. **Next experiments:** measure bound strength and branch-tree size against PNG-001 factor-frontier width on identical planted, random, XOR, and adversarial families; expose algebraic structures where direct phase relations and factor elimination produce smaller exact interfaces; design a standalone verifier executable in a separate language or proof assistant; then attempt source-hash-bound receipts across independent hosts. Account for all communication bytes and preprocessing.

### Spectral and adiabatic interpretation

The companion conversation also studied \(H(s)=(1-s)H_B+sH_P\). For a degenerate final ground set of size `d>1`, the quantity \(\lambda_d-\lambda_0\) is not automatically the spectral gap controlling a unique-state adiabatic theorem; determining `d` can itself require counting. Nothing in this experiment uses a physical quantum Hamiltonian or infers a quantum acceleration from the positivity of a chosen indexed spectral separation.


## 6. Continued spectral-phase research (SPN-003 through SPN-006)

The initial SPN-001/002 source-derived Fourier engine has four additional,
standalone reproducible research stages:

- [SPN-003: three-term frustrated-phase certificates](SPN-003_PHASE_CYCLE_CERTIFICATES.md) — XOR triangle inequalities and source-recomputed receipt checks.
- [SPN-004: rank-bounded parity Grounds](SPN-004_RANK_GROUNDS.md) — exact `2^r` local minimization, term-disjoint decomposition, and witness lifting.
- [SPN-005: nonlocal rank-three discovery](SPN-005_NONLOCAL_RANK_GROUNDS.md) — exact four-term dependencies crossing source-clause scopes, with pair-scan budgets and explicit discovery costs.
- [SPN-006: Gaussian parity obstructions and realizable Grounds](SPN-006_PARITY_OBSTRUCTION_GROUNDS.md) — reconstruct exact minimizers when all signed term preferences agree; otherwise extract contradictory parity circuits and source-check their lower bounds.

All stages use pure standard-library Python, preserve `UNKNOWN` when a bounded
search cannot establish a claim, and count proof search separately from
coordinate discovery and checking. The parity constraints exploit a special
algebraic structure: **none of these experiments settles general P versus NP**.

Run the current regression suite from this directory:

```sh
python -m unittest -v test_spectral_receipts.py test_phase_cycle_bounds.py test_rank_block_bounds.py test_nonlocal_rank_grounds.py test_parity_obstruction_grounds.py
python nonlocal_rank_campaign.py
python parity_obstruction_campaign.py
```


## 7. SPN-007 — Goal-aware compilation and source-checked direct-sum Grounds

[SPN-007 research and proofs](SPN-007_ADAPTIVE_DIRECT_SUM_GROUNDS.md) add an exact
Fourier direct-sum decomposition based on independently verified GF(2) rank
additivity. Each low-rank Ground is minimized separately; lifting reconstructs
one global witness. The result certifies **exact minimum energy and ground-state
multiplicity**, not merely SAT/UNSAT. A connected source constraint graph need
not imply a connected Fourier parity space.

The [adaptive compiler](adaptive_ground_compiler.py) chooses between a SAT
witness, compatible-sign exact Ground, bounded direct-sum exact Ground, and the
prior proof-search engines. Its [JSON checker](verify_adaptive_json.py) verifies
receipts in a separate process, still sharing the existing Python trust base.
The [campaign](adaptive_ground_campaign.py) and [results](adaptive_ground_results.json)
retain the important **negative control**: on matched dense random 3-SAT, the
new compiler's extra discovery and checking costs outweighed reduced proof
search. The [tests](test_direct_sum_grounds.py) and
[adaptive tests](test_adaptive_ground_compiler.py) plus
[transport tests](test_adaptive_transport.py) expand the full suite to 59.
No general SAT complexity improvement is claimed.


## 8. SPN-008 — Direct SAT and proof-admitted language selection

[SPN-008 research note](SPN-008_DIRECT_SAT_AND_PNP.md) makes the question
**direct SAT**: given ordinary width-3 DIMACS CNF, can the observer return a
source-certified witness or source-certified refutation? A small DPLL engine
returns checked two-branch contradiction trees, a complete XOR parser
recognizes tractable parity languages by truth-table equivalence, and an
optional SPN-007 fallback can be invoked when the direct search budget fails.
Source checks recompute XOR truth tables separately from the producer parser;
`UNKNOWN` is preserved whenever search or compilation refuses.

Use [direct_sat_cli.py](direct_sat_cli.py),
[implementation](direct_sat_compiler.py),
[direct tests](test_direct_sat_compiler.py),
[CLI/transport tests](test_direct_sat_cli.py),
[matched campaign](direct_sat_campaign.py), and
[near-density bounded campaign](direct_sat_hardness.py).
The [matched results](direct_sat_results.json) compare the **same 121** source
instances against PNG-001's factor elimination, SPN-007, and exhaustive
references. The [bounded stress results](direct_sat_hardness_results.json)
cover increasing-size random 3-SAT with explicit unproved cases.
The benchmark outcome on dense random SAT continues to favor direct clauses
in this small local implementation; discovering a complex Ground is not free.
**Nothing here proves a uniform polynomial-time algorithm for arbitrary SAT.**


## 9. SPN-009 — Choosing the language for direct SAT and exact #SAT

[SPN-009 research note](SPN-009_PROBLEM_FORMED_LANGUAGE_SELECTION.md)
introduces a source-bound goal-sensitive compiler over SPN-008 direct CNF,
SPN-007 signed Fourier direct sums, PNG-001 exact factor frontiers, and an
optional proof-carrying SFI-001 formed interpreter. Declared intentions are
`decision` (SAT/UNSAT/UNKNOWN) and `count` (exact #SAT/UNKNOWN), not silently
interchangeable. The compiler pays for source XOR recognition, bounded direct
pilots, Fourier rank discovery, factor-cell estimation, interpreter creation,
proof generation and source verification. It refuses to treat budget misses as
refutations.

The [implementation](language_choice_sat.py), [portable DIMACS CLI](language_choice_cli.py),
[tests](test_language_choice_sat.py), [CLI tests](test_language_choice_cli.py),
[campaign](language_choice_campaign.py) and [measured summary](language_choice_summary.json)
are reproducible in the existing Python environment. The new test stages pass
locally; the SFI-001 path requires the sibling files present in the full GitHub
checkout. The empirical **negative control** is retained: on ordinary SAT
decision the added selection costs generally exceed fixed DPLL's wall time.
On exact counting, finite algebraic or factor Grounds can produce source-checked
integer counts without using an existence-only witness as counting evidence.

Run `python language_choice_cli.py examples/three_var_sat.cnf --goal count`
for an end-to-end executable demonstration. This is an algorithm portfolio
experiment, not a P versus NP resolution.

## 10. SPN-010 — Use the existing system to improve its own construction

[SPN-010 research note](SPN-010_SELF_USE_GROUND_COMPILATION.md) puts the
existing proof-carrying SPN-008 and SPN-009 solvers **inside their own
improvement cycle**: source-bound paired experiments -> a small meta-SAT
policy-selection problem -> verifier-checked candidates -> a validation gate
-> a frozen final evaluation. Its independently checked outcome includes a
**negative control**: a learned structural policy was *rejected* because it
increased work without increasing decisions. The system does not equate a
verified answer with an optimization success.

The profiler also identified duplicated source-XOR recognition and wasted
spectral conversion calls inside earlier code. The existing SPN-008/009
implementations now avoid those operations while retaining the independent
source-proof verifier; the [overhead probe](self_use_overhead.py) and
[new tests](test_self_use_cycle.py) preserve that regression evidence.
Run `python self_use_campaign.py` and `python self_use_overhead.py` to
reconstruct the evidence. **No universal solver, proof of P=NP or
self-modifying authority is claimed.**


## 11. GRC-001 — Reuse a verified Ground across source revisions (experimental)

[GRC-001](GRC-001_SOURCE_REFINEMENT_CONTINUITY.md) cross-checks
SFI-003 self-revision, VL-I PFI-004 SAT execution, E-CPU IPS-003–006
generated-Ground recovery and VGI evidence admission **before** proposing a
new integration. Its source-bound theorem supports CNF *strengthening*: an
old UNSAT proof remains valid, a SAT witness needs source rechecking, and
an old exact count may be adjusted by independently verified lost-model
counts or preserved by a checked entailment. Unavailable proof budgets yield
UNKNOWN. It does not transfer E-CPU authority, and delta counting is often
slower than fresh counting. See
`ground_revision_continuity.py`, `test_ground_revision_continuity.py`,
`verify_ground_revision_json.py`, `ground_revision_campaign.py` and
`ground_revision_results.json`.


## 12. SPN-011 — Optimal-size Walsh circuits and finite-field compatibility

[SPN-011 research note](SPN-011_OPTIMAL_WALSH_CIRCUITS.md) evaluates the new \(O(N\\sqrt{\\log N})\) rational-coefficient Walsh-Hadamard circuit result against actual call sites. The first candidate is the complete butterfly transform in the quadratic-transfer relational Ground's \_walsh routine. The note explicitly preserves sparse clause-to-spectrum construction, conditional restriction, rank-bounded minimization, and source-recomputed receipt verification.

A modular implementation is **not** admitted merely because the external circuit has rational coefficients: every denominator must be shown invertible in the target prime field, and the reduced circuit must be checked against the existing transform. The ordinary butterfly remains the reference and fallback until a separately validated backend demonstrates exactness and measured benefit. No optimized implementation or practical speedup is claimed yet.
