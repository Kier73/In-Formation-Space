# In-Formation-Space

In-Formation-Space implements the Virtual Layer Synaptic Bus capability-exchange verifier, cross-repo capability contract graph scanner, and Wall-1 polynomial ER-LRAT affine-hull prover.
It maps capability envelopes (`vl.capability-envelope.v1`) and layered DIMACS CNF obstructions to audited dependency graphs, challenge verdicts, and independent LRAT UNSAT proofs across Python standard-library modules.

Part of the Virtual Layer (VL-E) stack. Sits between `P-NP-main`, `VL-64-main`, and `Navigable-Compute-main` (upstream proof and solver capabilities) and `The Virtual Layer`, `E-CPU-main`, `FileVisor-main`, `VL-I-main`, `temp-main`, and `Intelligent-Emulation-main` (downstream dual-validator conformance and Synaptic Bus consumers).

## Quick Start

Runtime: Python >= 3.11 (stdlib-only `ifs_verify/`; optional Node.js or Lean 4 in `experiments/`).

```bash
# Run the full ifs_verify test suite (observed: 109 passed, 21 subtests passed, 0 failed)
python -m pytest ifs_verify -q

# Inspect the local capability graph CLI options
python -m ifs_verify.ecosystem_capability_graph --help
```

Pass explicit `--output <json_path> --log <md_path>` flags when running `ifs_verify.ecosystem_capability_graph --repo-root . --max-hops 0 --max-pipelines 0` to keep tracked files unchanged.

## Contracts and Invariants

- **Determinism:** Capability envelope hashing (`seal_capability_envelope`), challenge evaluation (`evaluate_challenge`), and Wall-1 basis-compressed ER-LRAT proof generation produce canonical SHA-256 digests and deterministic proof streams.
- **Numeric policy:** All `vl.capability-envelope.v1` manifests, structured-invariant entailment rules, and ER-LRAT proof certificates use exact integers and `*_ppm` ratios with zero IEEE-754 floats on the wire (`zero_float_wire: true`).
- **Failure mode:** Strict discovery, DAG validation, artifact SHA-256 checks, structured-invariant entailment (`_structured_invariant_entails`), and `max_pullback_invariants` bounds fail closed (`CapabilityProtocolError`, `INVARIANT_REGRESSION`, or `ValueError`).
- **Data boundary:** Discovery scans declared manifests read-only and grants no implicit execution authority. Local test passes do not attest external peer repositories, remote git branches, or unexecuted runtime claims.

## Codebase Map

- `ifs_verify/`: Core verification and capability-exchange package:
  - `capability_inheritance.py`: Envelope sealing, strict DAG validation (with optional cross-repo dependencies), challenge evaluation, and sound structured-invariant entailment.
  - `capability_contract_adapter.py`: Contract compatibility graph scanner and artifact binding auditor.
  - `ecosystem_capability_graph.py`: Synaptic Bus multi-repo capability graph and pipeline enumerator.
  - `layer_inductive_lrat.py`: Wall-1 layered inductive and $O(H \cdot m \cdot d^3)$ basis-compressed affine-hull ER-LRAT prover (`solve_affine_hull_lrat`).
  - `peer_capabilities.py`, `experiment_c.py`, and `test_*.py`: Cross-repo handoff helpers and pytest/unittest suites.
- `capabilities/`: Sealed peer (`ifs.rup-solver.exact-q-reducer`, `vl64.unsat-proof.independent-verifier`), proposal, and emergent (`ifs.emergent.certified-affine-reachability`) manifests.
- `bridges/`: Synaptic Bus (`bridges/synaptic-bus/`) and Cell-0 (`bridges/cell0/`) integration bridges.
- `experiments/`: Research investigations including `bsd-structural-transfer/`.
- `gtn_forge/`, `exchange-ledger/`, `formats/`, `maps/`, `notes/`, `questions/`, `reports/`: Research workspace directories and ledgers.

## Component Status

| Component | Status | Verification |
| --- | --- | --- |
| `ifs_verify` capability exchange & entailment | Verified | `python -m pytest ifs_verify -q` (109 passed, 21 subtests) |
| Wall-1 basis-compressed affine-hull ER-LRAT (`d > 10`) | Verified | `ifs_verify/test_wall1_er_inductive_lrat.py` + `VL-64-main` LRAT check |
| Synaptic Bus graph builder (`ecosystem_capability_graph`) | Verified | Local `--repo-root .` strict pass (`quarantined = 0`, `refused = 0`) |
| Workspace dual-validator integration (`The Virtual Layer`) | Verified | Workspace audit `EXIT 0` (`47/47` capabilities, `wcc_count = 1`, `60` edges) |
| `experiments/` (`bsd-structural-transfer`, etc.) | Open research | Per-experiment scripts; not part of `ifs_verify` core gate |

## Documentation

- [Theory, Claim Vocabulary, and Collaboration Model](docs/THEORY.md): open-ended workspace philosophy, claim status definitions, and cross-project provenance norms.
- [Status, Active Explorations, and Verification Ledger](docs/STATUS.md): Round 1-3 engineering log, bridge index, and verified metrics.
- [Capability Frontier Engine](docs/CAPABILITY_FRONTIER_ENGINE.md) and [Intention-Aware Acquisition](docs/INTENTION_AWARE_ACQUISITION.md).
- [BSD Structural Transfer Plan](docs/BSD_STRUCTURAL_TRANSFER_PLAN.md) and [Not-Yet Capability Atlas](docs/NOT_YET_CAPABILITY_ATLAS_2026-12-30.md).
- [Synaptic Bus Bridge](bridges/synaptic-bus/README.md) and [Cell-0 Bridge](bridges/cell0/README.md).
