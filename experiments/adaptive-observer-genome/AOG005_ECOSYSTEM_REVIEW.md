# AOG-005 — Public Virtual Layer ecosystem review

**Review date:** 2026-12-13  
**Purpose:** Identify prior work that overlaps with representation equivalence, observer quotients, precision, coordinate transport, and intention-directed representation selection before extending AOG.  
**Change boundary:** This review is read-only with respect to every repository except In-Formation-Space. No code was copied from the other repositories.

## 1. Revised research conclusion

The initial AOG-005 proposal—another experiment for representation equivalence—would duplicate several mature capabilities already present in the public ecosystem.

The public work already includes:

- exact future-observation quotients and strong bisimulation;
- affine and nonlinear observer-native coordinates;
- character and one-hot finite-state representations;
- minimal auxiliary observation witnesses when an intention changes;
- exact and bounded numerical precision certificates;
- cross-realizer computational-law transport;
- exact semantic equivalence for finite Boolean domains and a restricted continuous ReLU family;
- adaptive selection among sparse and analytic representations;
- operator transport through changing mathematical frames.

AOG-005 is therefore revised into **Representation Atlas and Transport**. It does not try to replace these constructors. It tests a missing integration contract: whether distinct representation families can be treated as charts over one source Ground, with independently checked transition commutation, observer naturality, path independence, and intention-dependent selection after charging conversion and verification.

## 2. Public repository inventory

The linked account exposed 37 repositories under the owner. Repository metadata classified 24 as public and 13 as private. This review covers the public set; private repositories were not treated as public evidence.

| Public repository | Relevance to this review |
|---|---|
| [Virtual-Layer-Dynamics](https://github.com/Kier73/Virtual-Layer-Dynamics) | Consolidated architecture; predictive quotients, bisimulation, interval analysis, observer orbits, proof-carrying precision. |
| [FileVisor](https://github.com/Kier73/FileVisor) | External source spaces, stream observations, resumable interpreter state and source revalidation. |
| [E-CPU](https://github.com/Kier73/E-CPU) | Computational Grounds, observer/path execution, durable DAGs and receiver-owned admission. |
| [Virtual-Ground-Interpreter](https://github.com/Kier73/Virtual-Ground-Interpreter) | Signal8 observer reframing, three-valued uncertainty and typed signal-state execution. |
| [In-Formation-Space](https://github.com/Kier73/In-Formation-Space) | Existing cross-representation, observation-equivalence, transport, precision, and adaptive-Ground experiments; AOG target. |
| [VL-64](https://github.com/Kier73/VL-64) | Byte-derived Grounds, future-observation quotient, active action selection and bounded runtime. |
| [VL-I](https://github.com/Kier73/VL-I) | Problem-formed interpreters, affine observer coordinates, minimal refinement witnesses and neural architecture observations. |
| [Navigable-Compute](https://github.com/Kier73/Navigable-Compute) | NCR-005 character/one-hot coordinates, NCR-006 symbolic affine quotients, NCR-007 nonlinear Koopman feature Grounds. |
| [P-NP](https://github.com/Kier73/P-NP) | Representation and language boundaries in exact complexity experiments; explicit accounting for constructing the representation. |
| [VL-K](https://github.com/Kier73/VL-K) | Portable execution and exact alternative realization of repeated instruction blocks. |
| [The-Virtual-Layer](https://github.com/Kier73/The-Virtual-Layer) | Multi-language platform, shareable key-state structures, native/WASM/browser realization and streaming structural vision. |
| [temp](https://github.com/Kier73/temp) | Public but empty at review time. |
| [Structural-Vision](https://github.com/Kier73/Structural-Vision) | Source-linked multimodal observation, multiple resolutions, Ground/Lens contracts, finite quotient and active attention. |
| [VL-Math](https://github.com/Kier73/VL-Math) | Formal mathematical programme separating structures, representations, observers, transformations, invariants and inference. |
| [R-CPU](https://github.com/Kier73/R-CPU) | Physical-signal observation, uncertainty-preserving phase features and reversible quaternion/Triplet reference language. |
| [math](https://github.com/Kier73/math) | Public mathematical manuscript and proof-artifact collection; not a direct AOG runtime dependency. |
| [formal-math](https://github.com/Kier73/formal-math) | Lean 4 formalizations and comparator-based checking; useful as a proof-quality reference, not a representation transport implementation. |
| [formal-papers](https://github.com/Kier73/formal-papers) | Lean formalization corpus and reusable PaperLib; includes explicit warnings that checked proofs do not guarantee informal/formal statement fidelity. |
| [Algosolve](https://github.com/Kier73/Algosolve) | Exact algebraic/Koopman elimination and geometry-guided solver routing; adjacent to invariant-derived representations. |
| [V.I.P](https://github.com/Kier73/V.I.P) | Procedural geometric model synthesis, local affine atlases, sheaf cleavage and external observation. |
| [S.A.V.C.E](https://github.com/Kier73/S.A.V.C.E) | Read-only review: event-driven mismatch gating, precision stratification, exact receipts, substrate-agnostic realization and PIX research. |
| [VLD-Genomic-Algebra](https://github.com/Kier73/VLD-Genomic-Algebra) | Read-only review: integer/fixed-point neural representation, algebraic sealing, codecs and measured fidelity/compression trade-offs. |
| [I_Star](https://github.com/Kier73/I_Star) | Read-only review: non-Abelian finite algebra, order-sensitive composition, reversible control and formal/RTL realization. |
| [vDNA-Lang](https://github.com/Kier73/vDNA-Lang) | Read-only review: immutable Genome IR, multiple ribosome realizers, zero-float execution and cross-substrate conformance. |

The four newer repositories—S.A.V.C.E, vDNA-Lang, VLD-Genomic-Algebra and I_Star—were not modified. Their concepts were considered only as read-only research context, as requested.

## 3. Existing work that directly overlaps AOG-005

### 3.1 Quotients, equivalence and transition preservation

- **VLD** defines predictive equivalence over all permitted action words, computes strong bisimulation by partition refinement, and can return a shortest distinguishing trace. Its source navigation gates also contain exact extended-rational interval abstract interpretation.
- **VL-64** has a finite future-observation quotient, with a strict distinction between a quotient that preserves exact reconstruction and one that preserves only the declared observable future. Its active action-ground experiment chooses discriminating observations from a candidate version space.
- **NCR-006** constructs the exact future-observer quotient for a fully declared binary-affine source without enumerating its 2^n states. It independently verifies the basis span, induced affine operators, decoder, and distant result against the original source operators.
- **In-Formation-Space's observation-equivalence bridge** already distinguishes current-output equivalence from transition congruence and refines finite partitions until they are transition stable.

**AOG consequence:** do not implement another general partition-refinement or bisimulation engine. Use a fully enumerated small Ground as the transparent oracle for transport.

### 3.2 Coordinate construction and feature spaces

- **NCR-005** constructs character coordinates when the observer quotient is a transitive elementary-abelian action, and uses an exact one-hot fallback for other supported finite actions. Its minimality claim is explicitly restricted to faithful affine representations of that group over an odd-characteristic field.
- **NCR-006** constructs an affine quotient coordinate z=Bx and induced operators BA_a=M_aB, c_a=Bb_a.
- **NCR-007** closes observer functions under exact Boolean Koopman pullbacks, producing nonlinear-source feature coordinates with q(T_a(x))=M_aq(x). It distinguishes linear feature rank from the number of realized quotient states.
- **VL-I PFI-001 / TDL-002** synthesize an affine processor from the observer's future-relevant row space and derive the minimum number of additional witness bits needed when a new intention cannot be reconstructed from old coordinates.
- **VLD observer-orbit code** computes prime-field commutants, simultaneous invariant blocks and cross-observer congruence.

**AOG consequence:** use existing representation families as conceptual references, but build a small self-contained cross-chart fixture. The new question is how their transport maps compose and remain operationally faithful together.

### 3.3 Numerical precision and uncertainty

- **VLD precision certification** propagates exact rational error enclosures using per-layer Lipschitz bounds and local perturbation radii, then certifies argmax invariance or selectively escalates precision.
- **VLD navigation gates** use sound interval abstraction and Kleene three-valued safety dispositions.
- **AOG-004** has a finite interval-valued observation model with nested precision cells and future-transition-aware escalation.
- **S.A.V.C.E T-31** reports an empirical precision floor that differs between discrete topological channels and continuous metric routing.
- **VLD-Genomic-Algebra** compares several fixed-point/integer codecs against a real pretrained-model oracle and reports task metrics separately from compression ratios.

**AOG consequence:** AOG-005 will keep its first transport atlas exact. Approximate transport should be a later extension carrying a VLD-style error certificate; a similarity score must never be substituted for exact commutation.

### 3.4 Cross-realizer and continuous semantic equivalence

- **WSP-001** compares VGI, E-CPU and two analytically constructed neural layouts on the complete two-input Boolean domain, including a semantic edit from XOR to AND.
- **CLT-001** discovers exact observer-conditioned charts between heterogeneous finite realizers, checks action/output commutation, and recursively forms a new law from a prior law.
- **COE-001/002** constructs exact rational piecewise-affine atlases for a restricted scalar-input ReLU network family and has a separate checker for complete activation-cell certificates. It includes a counterexample to equivalence inferred only from Boolean endpoints.
- **Structural Vision** defines source, representation, lens, Ground, intention, realizer, resource and observation-receipt contracts with explicit exact/partial/observational invertibility classes.

**AOG consequence:** do not repeat finite neural realization or scalar ReLU equivalence. Instead, define an explicit representation atlas over one shared Ground and test the composition laws of its chart transitions.

### 3.5 Adaptive choice and moving frames

- **TCN-005** already chooses between sparse orthonormal representations and an analytic phase carrier based on the requested observable, rank/error budgets and readout work.
- **TCN-006** transports nonquadratic phase generators through known quadratic evolution in moving Weyl frames, merging only aligned commuting generators and refusing unsupported noncommuting shortcuts.
- **TCN-007** performs inverse intervention navigation over finite symplectic orbits.
- **TCN-010** constructs observer-relative state quotients and chooses character or one-hot Grounds under declared host costs.
- **VGI** reframes signal values between observer coordinates with explicit uncertainty growth and indeterminate guards.

**AOG consequence:** the representation selector in AOG-005 must charge conversion, navigation, observation and verification costs. It should select different representations for different intentions, not merely choose the smallest state vector.

## 4. The AOG-005 experiment selected after review

AOG-005 uses one exact 4-bit Ground with sixteen source states and four permitted bit-flip actions. It defines four representations:

1. **binary:** the source bits (a,b,c,d).
2. **nonlinear:** the reversible cubic shear (a,b,c,e), where e=d XOR abc.
3. **character:** four sign coordinates in F_257, with each source bit encoded as +1 or -1.
4. **one-hot:** the exact sixteen-dimensional basis representation.

The nonlinear chart is deliberately chosen so that it is not merely a renamed coordinate vector. Its action operators must be transformed by conjugation. For example, flipping a changes the nonlinear coordinate e by bc; flipping b changes it by ac; and flipping c changes it by ab.

Three observer intentions are included:

- **sheared_bit:** d XOR abc, a direct coordinate in the nonlinear chart.
- **original_d:** d, a direct coordinate in the binary chart.
- **parity:** a XOR b XOR c XOR d, a third observer with different decoding costs.

This permits a direct test that the preferred representation depends on the intention.

### Required proof obligations

1. Each representation round-trips to the same sixteen source states.
2. Every pairwise transport preserves source identity.
3. Every permitted action commutes with every representation map.
4. Every observer is natural across all four representations.
5. Every two-hop transport agrees with the corresponding direct transport.
6. At least two intentions choose different representations after conversion and verification costs are charged.
7. An independent auditor reconstructs the entire report without importing the producer.
8. Invalid character and one-hot encodings, as well as insufficient budgets, fail closed.

The finite Ground is deliberately small enough for exhaustive checking. It is a proof-of-contract experiment, not a performance claim.

## 5. What AOG-005 does not claim

- It does not introduce a new general quotient or bisimulation algorithm.
- It does not prove arbitrary representations are mutually transportable.
- It does not infer an unknown external system's transition law.
- It does not claim symbolic operation counts are wall-time measurements.
- It does not establish a general minimum-dimensional representation.
- It does not yet support approximate maps, continuous spaces or unbounded state spaces.
- It does not modify or import code from the four newer repositories.

## 6. Next research questions

If the exact atlas succeeds, the next progression should be:

1. **Partial and observational charts:** allow lossy maps whose inverse exists only relative to a declared observer.
2. **Transport obstructions:** classify failed chart loops and distinguish true semantic inconsistency from missing evidence or a budget refusal.
3. **Approximate charts:** attach exact-rational error enclosures and task-margin certificates, reusing AOG-004's uncertainty policy and VLD's precision-certificate concepts.
4. **Nonlinear symbolic Grounds:** compare the exact finite atlas against NCR-007-style observer feature closures without requiring source-state enumeration.
5. **Dynamic representation selection:** let the active intention, action horizon and resource budget change over time, with conversion and recovery receipts retained.

The target is not a universal preferred representation. It is a space in which representations are selectable viewpoints, and their compatibility is an executable, independently checkable property.
