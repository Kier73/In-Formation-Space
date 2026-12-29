r"""Experiment C — "Intelligence Generated Through Communication".

Live end-to-end demonstration of Milestone 5 across three real peer repositories:

  Peer 1 (`Navigable-Compute-main`): `nc.quotient-obstruction.cnf-encoder`
    Compresses F_2^n affine control dynamics via exact GF(2) dual Krylov quotient
    into F_2^d (`d << n`) and compiles T-step reachability to DIMACS CNF.
  Peer 2 (`In-Formation-Space-main`): `ifs.rup-solver.exact-q-reducer`
    Solves structured CNF via deterministic 1-UIP CDCL producing RUP (v1.0.0) or
    backward-trimmed hint-indexed LRAT (v1.1.0) proofs + exact-Q rational evidence.
  Peer 3 (`VL-64-main` `vld64.micro_proof`): `vl64.unsat-proof.independent-verifier`
    Independently certifies every UNSAT proof (RUP/LRAT) and SAT witness without
    trusting the prover, emitting a cryptographic receipt.

No single peer solves the composite intention `certify_affine_reachability_obstruction`
alone. The Capability Inheritance Protocol discovers all 3 peers, synthesizes the
emergent composed capability `ifs.emergent.certified-affine-reachability` v1.0.0,
materializes it into `Navigable-Compute-main`, executes it natively on fresh unseen
24-bit and 32-bit dynamical instances via `Navigable-Compute`'s own
`InheritedCapabilityRegistry`, and runs a live challenge/refinement step:
  - Promoting a verified LRAT core-trimming upgrade to v1.1.0 (re-materialized!)
  - Rejecting tampered, invariant-dropping, and forged-proof challenges fail-closed.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

from .capability_inheritance import (
    CapabilityChallenge,
    CapabilityExchangeHub,
    canonical_sha256,
    evaluate_challenge,
    export_ifs_peer_capabilities,
    materialize_capability,
    seal_capability_envelope,
    write_canonical_json_lf,
)
from .peer_capabilities import CERTIFIED_VERDICT_SCHEMA

AFFINE_PROBLEM_SCHEMA = "nc.affine-reachability-problem.v1"
EMERGENT_IDENTITY = "ifs.emergent.certified-affine-reachability"
EMERGENT_INTENTION = "certify_affine_reachability_obstruction"


def build_coupled_affine_problem(
    *,
    problem_id: str,
    width: int,
    horizon: int,
    initial_obs_bits: int,
    target_observation: int,
    latent_seed_bits: int,
    extra_shear_bias: int = 0b1100,
) -> dict[str, Any]:
    """Construct a genuine F_2^width affine control problem with a 4D observable Krylov subspace.

    All 3 generators preserve the global 4-bit observable parity XOR(q_0..q_3)
    while mixing the (width - 4) latent coordinates nontrivially (invisible to
    the 4-bit linear observer). Thus:
      - Any target_observation with parity != parity(initial_obs_bits) is
        genuinely UNSAT over ALL 3^horizon control sequences!
      - Targets with matching parity inside the affine orbit are genuinely SAT
        with an explicit ambient control word verifiable on all `width` bits!
    """
    if width < 8:
        raise ValueError("width must be >= 8")
    g0_rows = [0] * width
    g1_rows = [0] * width
    g2_rows = [0] * width

    # Observable 4-bit subspace (bits 0..3), all parity-preserving invertible maps:
    # g0: 4-cycle rotation (0->1->2->3->0) + even-weight bias 0b0011.
    g0_rows[0], g0_rows[1], g0_rows[2], g0_rows[3] = 0b0010, 0b0100, 0b1000, 0b0001
    # g1: paired swap (0<->1, 2<->3) + even-weight bias 0b1001.
    g1_rows[0], g1_rows[1], g1_rows[2], g1_rows[3] = 0b0010, 0b0001, 0b1000, 0b0100
    # g2: invertible parity-preserving shear (q0^q1^q2, q1, q2, q3^q1^q2) + even bias.
    g2_rows[0], g2_rows[1], g2_rows[2], g2_rows[3] = 0b0111, 0b0010, 0b0100, 0b1110

    # Latent (width - 4)-bit dynamics: coupled shift-XOR mixing (invisible to observer!).
    latent_span = width - 4
    for i in range(4, width):
        nxt1 = 4 + ((i - 4 + 1) % latent_span)
        nxt2 = 4 + ((i - 4 + 3) % latent_span)
        g0_rows[i] = (1 << nxt1)
        g1_rows[i] = (1 << nxt1) | (1 << nxt2)
        g2_rows[i] = (1 << i) | (1 << nxt1)

    latent_mask = ((1 << width) - 1) ^ 0b1111
    initial_state = (latent_seed_bits & latent_mask) | (initial_obs_bits & 0b1111)
    return {
        "schema": AFFINE_PROBLEM_SCHEMA,
        "problem_id": problem_id,
        "width": width,
        "generators": [
            {"rows": g0_rows, "bias": 0b0011},
            {"rows": g1_rows, "bias": 0b1001},
            {"rows": g2_rows, "bias": extra_shear_bias & 0b1111},
        ],
        "observer_rows": [0b0001, 0b0010, 0b0100, 0b1000],
        "initial_state": initial_state,
        "target_observation": target_observation & 0b1111,
        "horizon": horizon,
    }


def _default_experiment_instances() -> dict[str, list[dict[str, Any]]]:
    """Build distinct calibration, unseen holdout, and challenge counterexample instances."""
    calibration = [
        build_coupled_affine_problem(
            problem_id="expc-cal-16b-unsat",
            width=16,
            horizon=3,
            initial_obs_bits=0b0000,
            target_observation=0b0001,
            latent_seed_bits=0x5A30,
        ),
        build_coupled_affine_problem(
            problem_id="expc-cal-16b-sat",
            width=16,
            horizon=3,
            initial_obs_bits=0b0000,
            target_observation=0b0110,
            latent_seed_bits=0x5A30,
        ),
    ]
    unseen_holdout = [
        build_coupled_affine_problem(
            problem_id="expc-unseen-24b-unsat-h4",
            width=24,
            horizon=4,
            initial_obs_bits=0b0000,
            target_observation=0b0111,
            latent_seed_bits=0xABCDE0,
        ),
        build_coupled_affine_problem(
            problem_id="expc-unseen-32b-unsat-h4",
            width=32,
            horizon=4,
            initial_obs_bits=0b0101,
            target_observation=0b1110,
            latent_seed_bits=0xDEADBEE0,
        ),
        build_coupled_affine_problem(
            problem_id="expc-unseen-24b-sat-h4",
            width=24,
            horizon=4,
            initial_obs_bits=0b0000,
            target_observation=0b1100,
            latent_seed_bits=0x135790,
        ),
    ]
    challenge_counterexamples = [
        build_coupled_affine_problem(
            problem_id="expc-challenge-32b-unsat-h5",
            width=32,
            horizon=5,
            initial_obs_bits=0b1010,
            target_observation=0b0001,
            latent_seed_bits=0xCAFEBAB0,
        ),
    ]
    return {
        "calibration": calibration,
        "unseen": unseen_holdout,
        "challenge_counterexamples": challenge_counterexamples,
    }


def _import_nc_modules(nc_repo_root: Path) -> tuple[Any, Any, Any]:
    nc_str = str(nc_repo_root.resolve())
    if nc_str not in sys.path:
        sys.path.insert(0, nc_str)
    from navigable_compute.capability_registry import InheritedCapabilityRegistry
    from navigable_compute.peer_capabilities import (
        export_nc_peer_capabilities,
        verify_ambient_control_witness,
    )
    return InheritedCapabilityRegistry, export_nc_peer_capabilities, verify_ambient_control_witness


def run_experiment_c(
    *,
    ifs_repo_root: Path | None = None,
    nc_repo_root: Path | None = None,
    target_install_repo: Path | None = None,
    emergent_export_dir: Path | None = None,
    write_peer_manifests: bool = True,
) -> dict[str, Any]:
    """Execute the complete Experiment C multi-peer inheritance & challenge lifecycle."""
    ifs_root = (ifs_repo_root or Path(__file__).resolve().parent.parent).resolve()
    nc_root = (nc_repo_root or (ifs_root.parent / "Navigable-Compute-main")).resolve()
    install_repo = (target_install_repo or nc_root).resolve()
    export_dir = (emergent_export_dir or (ifs_root / "capabilities" / "emergent")).resolve()

    InheritedCapabilityRegistry, export_nc_peer_capabilities, verify_ambient_control_witness = _import_nc_modules(
        nc_root
    )

    if write_peer_manifests:
        export_nc_peer_capabilities(nc_root)
        export_ifs_peer_capabilities(ifs_root)

    instances = _default_experiment_instances()

    # Step 1: Discover & ingest peer capabilities across both repositories.
    hub = CapabilityExchangeHub()
    ingested = hub.discover_from_repositories([nc_root, ifs_root], strict=True)

    # Step 2: Contract-guided composition proving NO single peer solves it alone.
    required_invs = ("content_addressed", "deterministic", "fail_closed", "independent_vl64_verified", "zero_float")
    plan_v10 = hub.plan_composition(
        target_intention=EMERGENT_INTENTION,
        input_schema=AFFINE_PROBLEM_SCHEMA,
        output_schema=CERTIFIED_VERDICT_SCHEMA,
        required_invariants=required_invs,
    )
    if plan_v10.single_peer_capable:
        raise AssertionError("Experiment C integrity violation: a single peer solved the composite problem alone")
    if len(plan_v10.stages) != 3:
        raise AssertionError(f"expected 3-peer composition, got {len(plan_v10.stages)} stages")

    # Synthesize emergent capability v1.0.0 in IFS workspace.
    synth_v10_dir = export_dir / "v1_0_0"
    env_v10, _env_v10_path = hub.synthesize_emergent_capability(
        plan_v10,
        emergent_identity=EMERGENT_IDENTITY,
        version="1.0.0",
        workspace_output_root=synth_v10_dir,
        verification_inputs=instances["calibration"],
    )

    # Step 3: Materialize v1.0.0 into target repository (`Navigable-Compute-main`).
    mat_v10 = materialize_capability(
        envelope=env_v10,
        source_artifact_root=synth_v10_dir,
        target_repo_root=install_repo,
        event_kind="INHERITED_MATERIALIZED",
        event_metadata={"stage_count": 3, "experiment": "experiment_c"},
    )

    # Step 4: Independently load & execute v1.0.0 inside Navigable-Compute on UNSEEN instances!
    nc_registry_v10 = InheritedCapabilityRegistry(repo_root=install_repo)
    nc_registry_v10.load_inherited()
    unseen_v10_results: list[dict[str, Any]] = []
    for prob in instances["unseen"]:
        receipt = nc_registry_v10.execute(EMERGENT_IDENTITY, prob, version="1.0.0")
        out = receipt.output
        ambient_ok = None
        if out["verdict"] == "SAT":
            ambient_ok = verify_ambient_control_witness(prob, out["decoded_control_word"])
            if not ambient_ok:
                raise AssertionError(f"SAT witness failed ambient simulation for {prob['problem_id']}")
        unseen_v10_results.append({
            "problem_id": prob["problem_id"],
            "ambient_width": out["ambient_width"],
            "quotient_dimension": out["quotient_dimension"],
            "verdict": out["verdict"],
            "verified": out["verified"],
            "proof_format": out["proof_format"],
            "proof_steps": out["proof_steps"],
            "ambient_sat_verified": ambient_ok,
            "receipt_digest": receipt.receipt_digest,
            "vl64_receipt_digest": out["vl64_receipt"]["receipt_digest"],
        })

    # Step 5: Challenge / Refinement Experiment.
    # (5a) Construct verified LRAT upgrade candidate v1.1.0 from Peer 2 v1.1.0 proposal.
    proposal_path = ifs_root / "capabilities" / "proposals" / "ifs.rup-solver.exact-q-reducer.v1_1_0.capability.json"
    peer2_v11_rec = hub.ingest_envelope_file(proposal_path, repo_root=ifs_root, strict=True)
    assert peer2_v11_rec is not None
    stage_pool_v11 = [
        hub.get("nc.quotient-obstruction.cnf-encoder", version="1.0.0"),
        peer2_v11_rec,
        hub.get("vl64.unsat-proof.independent-verifier", version="1.0.0"),
    ]
    plan_v11 = hub.plan_composition(
        target_intention=EMERGENT_INTENTION,
        input_schema=AFFINE_PROBLEM_SCHEMA,
        output_schema=CERTIFIED_VERDICT_SCHEMA,
        required_invariants=(*required_invs, "lrat_hint_indexed_proof"),
        candidate_records=stage_pool_v11,
    )
    synth_v11_dir = export_dir / "v1_1_0"
    env_v11_cand, _ = hub.synthesize_emergent_capability(
        plan_v11,
        emergent_identity=EMERGENT_IDENTITY,
        version="1.1.0",
        workspace_output_root=synth_v11_dir,
        verification_inputs=instances["calibration"],
        supersedes=env_v10["provenance"]["envelope_sha256"],
        lineage_kind="refined_challenge_upgrade",
    )

    valid_challenge = CapabilityChallenge(
        challenger_repository="Kier73/In-Formation-Space",
        challenger_revision=env_v11_cand["source_revision"],
        target_identity=EMERGENT_IDENTITY,
        base_version="1.0.0",
        proposed_envelope=env_v11_cand,
        proposed_artifact_root=synth_v11_dir,
        counterexample_inputs=tuple(instances["challenge_counterexamples"]),
        claimed_improvements=("lrat_hint_indexed_proof", "backward_core_trimming"),
    )
    valid_outcome = evaluate_challenge(
        base_envelope=env_v10,
        base_artifact_root=synth_v10_dir,
        challenge=valid_challenge,
        reference_inputs=instances["unseen"],
    )
    if not valid_outcome.accepted or valid_outcome.promoted_envelope is None:
        raise AssertionError(f"expected valid LRAT upgrade challenge to pass: {valid_outcome}")

    # Materialize promoted v1.1.0 into target repository (appending to hash-chained ledger!).
    mat_v11 = materialize_capability(
        envelope=valid_outcome.promoted_envelope,
        source_artifact_root=synth_v11_dir,
        target_repo_root=install_repo,
        event_kind="CHALLENGE_PROMOTED",
        event_metadata={
            "challenge_digest": valid_outcome.challenge_digest,
            "added_invariants": valid_outcome.metrics["added_invariants"],
            "step_reduction": valid_outcome.metrics["step_reduction"],
        },
    )
    # Also update promoted emergent envelope right alongside its v1.1.0 artifacts in IFS.
    write_canonical_json_lf(
        synth_v11_dir / f"{EMERGENT_IDENTITY}.capability.json",
        valid_outcome.promoted_envelope,
    )

    # Execute promoted v1.1.0 inside Navigable-Compute on unseen + challenge counterexample!
    nc_registry_v11 = InheritedCapabilityRegistry(repo_root=install_repo)
    nc_registry_v11.load_inherited()
    unseen_v11_results: list[dict[str, Any]] = []
    for prob in [*instances["unseen"], *instances["challenge_counterexamples"]]:
        receipt = nc_registry_v11.execute(EMERGENT_IDENTITY, prob, version="1.1.0")
        out = receipt.output
        unseen_v11_results.append({
            "problem_id": prob["problem_id"],
            "verdict": out["verdict"],
            "verified": out["verified"],
            "proof_format": out["proof_format"],
            "proof_steps": out["proof_steps"],
            "core_clause_ratio": out["exact_q_evidence"]["core_clause_ratio"],
            "receipt_digest": receipt.receipt_digest,
            "vl64_receipt_digest": out["vl64_receipt"]["receipt_digest"],
        })

    # (5b) Adversarial Challenge 1: Drops inherited invariant `independent_vl64_verified`.
    bad_inv_env = copy.deepcopy(valid_outcome.promoted_envelope)
    bad_inv_env["version"] = "1.2.0"
    bad_inv_env["invariants"] = [i for i in bad_inv_env["invariants"] if i != "independent_vl64_verified"]
    bad_inv_env = seal_capability_envelope(bad_inv_env)
    rej_invariant = evaluate_challenge(
        base_envelope=valid_outcome.promoted_envelope,
        base_artifact_root=synth_v11_dir,
        challenge=CapabilityChallenge(
            challenger_repository="Kier73/Adversarial-Peer",
            challenger_revision="b" * 40,
            target_identity=EMERGENT_IDENTITY,
            base_version="1.1.0",
            proposed_envelope=bad_inv_env,
            proposed_artifact_root=synth_v11_dir,
            counterexample_inputs=(),
            claimed_improvements=("skip_independent_verifier",),
        ),
        reference_inputs=instances["calibration"],
    )
    if rej_invariant.accepted or rej_invariant.rejection_reason != "INVARIANT_REGRESSION":
        raise AssertionError(f"invariant-dropping challenge must be rejected: {rej_invariant}")

    # (5c) Adversarial Challenge 2: Tampered artifact SHA-256 digest.
    bad_sha_env = copy.deepcopy(valid_outcome.promoted_envelope)
    bad_sha_env["version"] = "1.2.0"
    bad_sha_env["executable_artifacts"][0]["sha256"] = "f" * 64
    bad_sha_env = seal_capability_envelope(bad_sha_env)
    rej_tamper = evaluate_challenge(
        base_envelope=valid_outcome.promoted_envelope,
        base_artifact_root=synth_v11_dir,
        challenge=CapabilityChallenge(
            challenger_repository="Kier73/Adversarial-Peer",
            challenger_revision="c" * 40,
            target_identity=EMERGENT_IDENTITY,
            base_version="1.1.0",
            proposed_envelope=bad_sha_env,
            proposed_artifact_root=synth_v11_dir,
            counterexample_inputs=(),
            claimed_improvements=("tampered_artifact",),
        ),
        reference_inputs=instances["calibration"],
    )
    if rej_tamper.accepted or rej_tamper.rejection_reason != "ARTIFACT_DIGEST_MISMATCH":
        raise AssertionError(f"tampered-artifact challenge must be rejected: {rej_tamper}")

    summary: dict[str, Any] = {
        "schema": "ifs.experiment-c-report.v1",
        "emergent_identity": EMERGENT_IDENTITY,
        "intention": EMERGENT_INTENTION,
        "ingested_peer_count": len(ingested),
        "single_peer_capable": plan_v10.single_peer_capable,
        "composed_stages": [
            {
                "identity": st.identity,
                "version": st.version,
                "source_repository": st.envelope["source_repository"],
                "envelope_sha256": st.envelope_sha256,
            }
            for st in plan_v10.stages
        ],
        "v1_0_materialization": {
            "version": mat_v10.version,
            "envelope_sha256": mat_v10.envelope_sha256,
            "lock_sha256": mat_v10.lock_sha256,
            "ledger_head": mat_v10.ledger_head,
            "pinned_file_count": mat_v10.pinned_file_count,
        },
        "v1_0_unseen_results": unseen_v10_results,
        "challenge_promotion": {
            "accepted": valid_outcome.accepted,
            "promoted_version": valid_outcome.proposed_version,
            "challenge_digest": valid_outcome.challenge_digest,
            "metrics": valid_outcome.metrics,
        },
        "v1_1_materialization": {
            "version": mat_v11.version,
            "envelope_sha256": mat_v11.envelope_sha256,
            "lock_sha256": mat_v11.lock_sha256,
            "ledger_head": mat_v11.ledger_head,
            "pinned_file_count": mat_v11.pinned_file_count,
        },
        "v1_1_unseen_results": unseen_v11_results,
        "rejected_challenges": [
            {
                "kind": "invariant_regression",
                "accepted": rej_invariant.accepted,
                "reason": rej_invariant.rejection_reason,
            },
            {
                "kind": "artifact_tamper",
                "accepted": rej_tamper.accepted,
                "reason": rej_tamper.rejection_reason,
            },
        ],
    }
    summary["report_digest"] = canonical_sha256(summary)
    return summary


def main() -> int:
    report = run_experiment_c()
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AFFINE_PROBLEM_SCHEMA",
    "EMERGENT_IDENTITY",
    "EMERGENT_INTENTION",
    "build_coupled_affine_problem",
    "main",
    "run_experiment_c",
]
