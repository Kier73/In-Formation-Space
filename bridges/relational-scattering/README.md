# Relational Scattering Computation

**Research coordination bridge · 2027-01-01**

This bridge coordinates the first Relational Scattering Computation experiment
across E-CPU and VL-MATH. It is a research index and contract map, not a claim
that the proposed architecture has been physically realized.

## Central question

Can a system discover and navigate computational capacity already present in
a composition of information-bearing relations, then translate exact or
bounded observations into symbolic operations without hiding the cost of
observation, decoding, storage or verification?

The programme separates four objects:

1. **Ground:** the declared state space and its semantic distinctions.
2. **Path:** an ordered set of admissible relations between states or observers.
3. **Observation:** evidence about a path, including coverage, uncertainty and
   provenance.
4. **Interpreter:** the operation that turns observations into a symbolic
   description or a next navigation decision.

## Current implementation anchors

| Repository | Artifact | Role |
|---|---|---|
| E-CPU | mailcpu/latent_path_capacity.py | Recognizes a finite affine law across opaque path realizers; full-domain verification and snapshot-scoped evidence. |
| E-CPU | mailcpu/relational_scattering.py | Composes finite path relations; separates semantic Ground identity from path evidence; checks reversibility. |
| E-CPU | mailcpu/relational_observation.py | Joins finite observer partitions, measures exact distinguishability, and selects a minimum observer family with an explicit search receipt. |
| E-CPU | functional_spectral_moments / decode_cycle_profile | Exact trace moments and Mobius inversion recover cycle-length counts for a finite deterministic transition map. |
| VL-MATH | VLMath/Core/RelationalScattering.lean | Formalizes path composition, fixed-point invariance under relabeling, and joint-observer separation properties. |
| VGI | virtual_ground_interpreter/vgi/relational_observation.py | Executes state-preserving observer actions and exports/imports the shared finite-observation manifest. |

Feature and integration revisions:
- E-CPU REL-SCATTER-001 merged: 6508a03ea7df887c5049617f3edf35509eeaa648
- E-CPU REL-OBS-001 open branch: 1d31c66d6886428b39ded261b5733e5bf7b0f926
- VL-MATH formalization merged: 4bc98ae78222258eb8b6d92617ee24ad298ec91b
- VGI state-preserving observer adapter merged: dc33e245d56026a79f0ccfae69cbf236a0a9333d
- VGI shared-observer interchange merged: f804717b3ca8edab951c4d49e4d129ae621ca0
- IFS coordination bridge update merged: ad047e83db1ab52e9a0ae21de90bfeb011d75737

REL-SCATTER-001, VL-MATH and both VGI components are on main. REL-OBS-001
remains an open E-CPU proposal; its branch is being reconciled with the newer
mainline before integration.

## Spectral-to-symbolic seed

For a deterministic map \(f:X\to X\) on a finite Ground, define the
functional-graph adjacency matrix by \(A_{ij}=1\) exactly when \(f(i)=j\).
Then

\[
\operatorname{tr}(A^k)=|\{x\in X:f^k(x)=x\}|.
\]

The trace moments are exact integers. Möbius inversion recovers the number of
cycles of each length. This is a useful example of a spectral representation
that can be translated into symbolic structure without floating-point
eigenvalue estimation.

The recovered cycle profile is intentionally incomplete: it does not recover
transient trees, state labels, or the full transition table. It is an invariant
for a particular question, not a lossless description of the whole system.

## Evidence and cost discipline

Every experiment should account separately for:

- source acquisition and path observation;
- calibration and uncertainty;
- number of observations and domain coverage;
- transformation/composition work;
- representation and decoder complexity;
- certificate verification;
- memory and persistence;
- physical propagation time versus logical navigation time.

A materialized composite lookup table may amortize repeated stage evaluation,
but its construction and storage are costs. A spectral invariant may answer a
specific structural question with less information than the full transition
table, but it cannot be treated as a complete program description.

## Next experiments

1. **Typed partial relations:** model unknown, ambiguous and refused outcomes,
   rather than forcing every path into a total deterministic function.
2. **Product Grounds and joins:** compose independent observer views and test
   whether their joint information resolves distinctions neither view can
   resolve alone.
3. **Observer projections:** measure what each observer can distinguish and
   formalize the information lost under quotienting.
4. **Cross-repository observer execution:** feed the minimum-family manifest
   from E-CPU into the merged VGI adapter; preserve source digest, Ground
   identity, coverage, refusal states and exact replay evidence.
5. **Spectral family:** test which invariants survive state relabeling,
   representation changes and controlled perturbations; keep exact and
   approximate evidence types separate.
6. **Resource comparison:** compare explicit execution, cached composition,
   symbolic navigation and partial-observation inference under equal accounting.

## Claim-status rule

A passing finite test suite establishes only the tested implementation
behavior. A Lean theorem establishes only its formal statement and imported
assumptions. A simulated path is not a physical path. A physical measurement
is not an authorized state transition. An exact invariant is not necessarily
a complete encoding.

The objective is to discover useful computational capacity while preserving
these boundaries.


## Integration status

- E-CPU finite relational-scattering algebra: [PR #283 merged](https://github.com/Kier73/E-CPU/pull/283). The state-relation tests passed; the refreshed mainline verification continues independently.
- E-CPU finite observer joins and minimum-family search: [PR #285 open](https://github.com/Kier73/E-CPU/pull/285). Its first matrix run exposed a surrogate-test construction error, stale link-resolution assumptions and two underlying runtime defects; repairs are now on the branch and a fresh matrix is running.
- VL-MATH formalization: [PR #26 merged](https://github.com/Kier73/VL-Math/pull/26). Lean and Python exact-kernel workflows passed after proof repairs.
- VGI state-preserving adapter and shared manifest interchange: [PR #40](https://github.com/Kier73/Virtual-Ground-Interpreter/pull/40) and [PR #42](https://github.com/Kier73/Virtual-Ground-Interpreter/pull/42) merged; VGI main validation passed.
- IFS bridge update: [PR #520 merged](https://github.com/Kier73/In-Formation-Space/pull/520).

The E-CPU documentation audit remains strict and available, but its pre-existing
documentation debt is now reported separately as advisory in functional CI.
This avoids blocking runtime integration on legacy docstrings while retaining
the complete strict audit and its findings.


## Relational observation joins (REL-OBS-001)

The E-CPU REL-OBS-001 branch adds an exact finite model for joining incomplete
observer partitions in mailcpu.relational_observation.

For observers \(o_i:X\to\Sigma_i\), define their joint observation

\[
J(x)=(o_1(x),\ldots,o_m(x)).
\]

Two states remain indistinguishable exactly when every observer assigns the
same symbol. This is the common refinement (partition join). A joint
observation is injective precisely when the observer family collectively
separates every pair of distinct states.

A minimal four-state witness uses two binary observers:

| State | Observer A | Observer B | Joint |
|---:|---|---|---|
| 0 | 0 | 0 | (0,0) |
| 1 | 0 | 1 | (0,1) |
| 2 | 1 | 0 | (1,0) |
| 3 | 1 | 1 | (1,1) |

Neither observer identifies the state alone; the joint observation does.
This is an exact example of relational information gain. It does not imply
that either observer's data is costless, that the observer labels are
authenticated, or that the underlying physical process is thereby computed.

The E-CPU API exposes class counts, class-size profiles, pairwise separation,
and a strict synergy predicate. distinguishability_gain is a finite
combinatorial statistic, not Shannon entropy or an energy measure.

VL-MATH adds the generic pair-observation map and proves:
- any distinction made by one observer survives the joint map;
- joint injectivity is equivalent to collective separation of every state pair;
- if either observer is already injective, the joint map remains injective.

This gives us a formal base for scaling from pairs of observers to networks,
then measuring how much each additional communication path refines the
current partition.


## Minimum observer-family selection

The E-CPU REL-OBS-001 branch also adds an exact minimum-cardinality
observer-family search. Each observer contributes a bit mask over unordered
state pairs that it distinguishes. The search is a finite set-cover problem:
it enumerates candidate subsets by increasing cardinality and returns the
first subset covering every pair.

The result includes the number of combinations examined and an evidence
digest. The search has explicit Ground, observer-count and combination-budget
limits. Exhausting the budget raises a refusal; it never masquerades as proof
that no distinguishing family exists. This turns the conceptual question
"which communication paths should be combined?" into a concrete, measurable
selection problem.



## State-preserving VGI observer execution

VGI's state-preserving observer adapter (PR #40) is now merged to main. It
turns each finite symbolic observer into an action that emits a base-8 code
while returning to the same Ground state. A sequence of such actions
accumulates a joint observation trace without allowing the first observer to
collapse the state space before later observers run.

The merged adapter preserves codebooks and source digests in Ground metadata
and marks physical realization as unclaimed. Its main-branch tests compare
direct interpretation with the compiled Signal8 IR execution path.

This establishes a useful separation:
- E-CPU computes the join and searches for a minimum observer family.
- VL-MATH proves the separation and redundancy properties.
- VGI executes observer actions while preserving the underlying state.


## Shared observer interchange contract

The E-CPU REL-OBS-001 branch and VGI main now implement the same strict
manifest schema: mailcpu.finite-observation.v1. A manifest contains the observer identifier,
the complete ordered symbolic label vector, and a SHA-256 digest over the
canonical schema/identity/labels tuple.

Both repositories pin the same known-answer digest in their tests and reject
tampered label vectors. E-CPU can therefore select a minimum observer family,
serialize its observer maps, and hand them to VGI for state-preserving
execution without a repository-specific in-memory dependency.

Integration links:
- E-CPU observer join and minimum-family search: https://github.com/Kier73/E-CPU/pull/285 (open)
- VGI manifest interoperability: https://github.com/Kier73/Virtual-Ground-Interpreter/pull/42 (merged)
- VL-MATH composition and joint-separation proofs: https://github.com/Kier73/VL-Math/pull/26 (merged)

VGI's implementation and known-answer tests are merged and passing. The
E-CPU producer-side observer branch remains under validation; the shared
contract is not considered fully integrated until that producer branch is
merged and a cross-repository round trip is exercised.
