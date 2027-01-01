"""Comprehensive unit, Experiment C, tamper, and challenge tests for Capability Inheritance."""
from __future__ import annotations

import copy
import json
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from ifs_verify.capability_inheritance import (
    CAPABILITY_ENVELOPE_SCHEMA,
    REQUIRED_CAPABILITY_FIELDS,
    CapabilityChallenge,
    CapabilityExchangeHub,
    CapabilityProtocolError,
    build_ifs_peer_envelopes,
    compute_envelope_sha256,
    evaluate_challenge,
    file_sha256,
    materialize_capability,
    seal_capability_envelope,
    validate_capability_envelope,
    _envelope_lineage_kind,
    _normalized_resource_requirements,
    validate_dependency_dag,
    _contracts_compose,
    _contract_view,
    _check_runtime_invariants,
    verify_payload_against_contract,
    write_canonical_json_lf,
)
from ifs_verify.cdcl_rup_solver import (
    compute_exact_q_evidence,
    solve_cnf_lrat_trimmed,
    solve_cnf_rup,
)
from ifs_verify.experiment_c import (
    EMERGENT_IDENTITY,
    build_coupled_affine_problem,
    run_experiment_c,
)
from ifs_verify.peer_capabilities import (
    PINNED_VL64_MICRO_PROOF_SHA256,
    PROOF_CANDIDATE_SCHEMA,
    _load_verified_vl64_micro_proof,
    solve_structured_cnf_v1_0,
    solve_structured_cnf_v1_1,
    verify_proof_candidate_via_vl64,
)

IFS_ROOT = Path(__file__).resolve().parent.parent
NC_ROOT = IFS_ROOT.parent / "Navigable-Compute-main"


def _make_php_cnf(pigeons: int, holes: int) -> str:
    """Construct exact DIMACS CNF for Pigeonhole Principle PHP(pigeons, holes)."""
    clauses: list[tuple[int, ...]] = []

    def var(p: int, h: int) -> int:
        return p * holes + h + 1

    # Each pigeon in at least one hole.
    for p in range(pigeons):
        clauses.append(tuple(var(p, h) for h in range(holes)))
    # No two pigeons share a hole.
    for h in range(holes):
        for p1 in range(pigeons):
            for p2 in range(p1 + 1, pigeons):
                clauses.append((-var(p1, h), -var(p2, h)))
    nvars = pigeons * holes
    lines = [f"p cnf {nvars} {len(clauses)}"]
    lines.extend(" ".join(str(x) for x in c) + " 0" for c in clauses)
    return "\n".join(lines) + "\n"


class LenientDependencyDiscoveryTests(unittest.TestCase):
    def test_missing_dependency_is_recorded_in_lenient_mode_and_rejected_in_strict_mode(self) -> None:
        envelopes = {
            "capability.present": {
                "identity": "capability.present",
                "version": "1.0.0",
                "dependencies": [{
                    "identity": "capability.missing",
                    "version_constraint": ">=1.0.0",
                }],
            }
        }
        unresolved: list[dict[str, str]] = []
        order = validate_dependency_dag(
            envelopes,
            allow_missing_dependencies=True,
            unresolved_dependencies=unresolved,
        )
        self.assertEqual(order, ["capability.present"])
        self.assertEqual(
            unresolved,
            [{"capability": "capability.present", "dependency": "capability.missing"}],
        )
        with self.assertRaisesRegex(CapabilityProtocolError, "missing dependency"):
            validate_dependency_dag(envelopes)

    def test_ingest_lenient_mode_retains_legacy_evidence_but_strict_mode_refuses(self) -> None:
        envelopes = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envelopes["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["verification_evidence"] = {
            "status": "verified",
            "protocol": "legacy-test-protocol",
            "suite": "legacy-suite",
            "failed_count": 0,
        }
        envelope = seal_capability_envelope(envelope)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.capability.json"
            path.write_text(json.dumps(envelope), encoding="utf-8")
            hub = CapabilityExchangeHub()
            record = hub.ingest_envelope_file(path, repo_root=IFS_ROOT, strict=False)
            self.assertIsNotNone(record)
            with self.assertRaisesRegex(CapabilityProtocolError, "verifier"):
                hub.ingest_envelope_file(path, repo_root=IFS_ROOT, strict=True)


class CDCLAndVL64PeerTests(unittest.TestCase):
    def test_php43_rup_and_trimmed_lrat_independently_verified_by_vl64(self) -> None:
        cnf = _make_php_cnf(4, 3)
        vl64_mp, mp_sha = _load_verified_vl64_micro_proof()
        self.assertEqual(mp_sha, PINNED_VL64_MICRO_PROOF_SHA256)

        res_rup = solve_cnf_rup(cnf)
        self.assertEqual(res_rup.verdict, "UNSAT")
        self.assertGreater(res_rup.conflicts, 1)
        self.assertIsNotNone(res_rup.proof_text)
        rcpt_rup = vl64_mp.verify_unsat_proof(cnf, res_rup.proof_text, fmt="rup")
        self.assertTrue(rcpt_rup["verified"], f"VL-64 rejected RUP: {rcpt_rup}")

        res_lrat = solve_cnf_lrat_trimmed(cnf)
        self.assertEqual(res_lrat.verdict, "UNSAT")
        self.assertIsNotNone(res_lrat.proof_text)
        self.assertLessEqual(res_lrat.emitted_steps, res_rup.emitted_steps)
        rcpt_lrat = vl64_mp.verify_unsat_proof(cnf, res_lrat.proof_text, fmt="lrat")
        self.assertTrue(rcpt_lrat["verified"], f"VL-64 rejected LRAT: {rcpt_lrat}")

        ev = compute_exact_q_evidence(ambient_width=12, quotient_dimension=4, solve_res=res_lrat)
        self.assertEqual(ev["quotient_compression_ratio"], {"num": 1, "den": 3})

    def test_peer3_vl64_verifier_rejects_tampered_rup_lrat_and_sat_witnesses(self) -> None:
        cnf = _make_php_cnf(4, 3)
        cnf_sha = hashlib.sha256(cnf.encode("ascii")).hexdigest()
        enc = {
            "schema": "vl.structured-cnf-encoding.v1",
            "problem_id": "php43",
            "ambient_width": 12,
            "quotient_dimension": 4,
            "dimacs_cnf": cnf,
            "cnf_sha256": cnf_sha,
            "encoding_digest": "a" * 64,
            "source_digest": "b" * 64,
            "quotient_digest": "c" * 64,
            "selector_vars": [],
            "fixed_word": None,
            "problem_spec": {"width": 12},
        }
        cand_rup = solve_structured_cnf_v1_0(enc)
        cert_rup = verify_proof_candidate_via_vl64(cand_rup)
        self.assertTrue(cert_rup["verified"])
        self.assertEqual(cert_rup["epistemic_status"], "WITNESS_GROUNDED")
        self.assertEqual(cert_rup["belnap_status"], "true")

        # Tamper RUP proof (drop empty clause / corrupt first line) -> VL-64 must reject!
        bad_rup = copy.deepcopy(cand_rup)
        bad_rup["proof_text"] = "1 0\n0\n"
        bad_rup["proof_sha256"] = hashlib.sha256(bad_rup["proof_text"].encode("ascii")).hexdigest()
        with self.assertRaises(ValueError):
            verify_proof_candidate_via_vl64(bad_rup)

        # Tamper LRAT hint -> VL-64 must reject!
        cand_lrat = solve_structured_cnf_v1_1(enc)
        cert_lrat = verify_proof_candidate_via_vl64(cand_lrat)
        self.assertTrue(cert_lrat["verified"])
        bad_lrat = copy.deepcopy(cand_lrat)
        bad_lrat["proof_text"] = "999 0 1 0\n"
        bad_lrat["proof_sha256"] = hashlib.sha256(bad_lrat["proof_text"].encode("ascii")).hexdigest()
        with self.assertRaises(ValueError):
            verify_proof_candidate_via_vl64(bad_lrat)

        # Forged SAT assignment falsifying a clause -> Peer 3 must reject!
        sat_cnf = "p cnf 2 2\n1 2 0\n-1 -2 0\n"
        sat_sha = hashlib.sha256(sat_cnf.encode("ascii")).hexdigest()
        forged_sat = {
            "schema": PROOF_CANDIDATE_SCHEMA,
            "problem_id": "forged-sat",
            "verdict": "SAT",
            "dimacs_cnf": sat_cnf,
            "cnf_sha256": sat_sha,
            "proof_format": "sat-witness",
            "proof_text": "",
            "proof_sha256": "0" * 64,
            "satisfying_assignment": {"1": True, "2": True},
            "decoded_control_word": [],
            "exact_q_evidence": {
                "schema": "ifs.exact-q-structural-evidence.v1",
                "quotient_compression_ratio": {"num": 1, "den": 2},
                "clause_to_var_ratio": {"num": 1, "den": 1},
                "core_clause_ratio": {"num": 1, "den": 1},
                "proof_step_retention_ratio": {"num": 0, "den": 1},
            },
            "encoding_digest": "a" * 64,
            "candidate_digest": "b" * 64,
            "source_digest": "c" * 64,
            "quotient_digest": "d" * 64,
            "ambient_width": 4,
            "quotient_dimension": 2,
        }
        with self.assertRaises(ValueError):
            verify_proof_candidate_via_vl64(forged_sat)


class CapabilityEnvelopeProtocolTests(unittest.TestCase):
    def test_14_fields_digest_tamper_and_dag_validation(self) -> None:
        self.assertEqual(len(REQUIRED_CAPABILITY_FIELDS), 14)
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        p2 = envs["ifs.rup-solver.exact-q-reducer@1.0.0"]
        p3 = envs["vl64.unsat-proof.independent-verifier@1.0.0"]

        for env in envs.values():
            self.assertEqual(env["schema"], CAPABILITY_ENVELOPE_SCHEMA)
            self.assertEqual(set(env.keys()) - {"schema"}, set(REQUIRED_CAPABILITY_FIELDS))
            self.assertEqual(env["provenance"]["envelope_sha256"], compute_envelope_sha256(env))
            validate_capability_envelope(env, artifact_root=IFS_ROOT, require_verified_evidence=True)

        # Missing every required top-level field individually fails closed.
        for field in sorted(REQUIRED_CAPABILITY_FIELDS | {"schema"}):
            with self.subTest(missing=field):
                broken = copy.deepcopy(p2)
                del broken[field]
                with self.assertRaises(CapabilityProtocolError):
                    validate_capability_envelope(broken, artifact_root=IFS_ROOT)

        # Float rejected.
        f_env = copy.deepcopy(p2)
        f_env["resource_requirements"]["max_time_ms"] = 10.5
        with self.assertRaises(CapabilityProtocolError):
            validate_capability_envelope(f_env, artifact_root=IFS_ROOT)

        # Cycle detection in dependency DAG.
        c1 = copy.deepcopy(p2)
        c2 = copy.deepcopy(p3)
        c1["dependencies"] = [{"identity": c2["identity"], "version_constraint": ">=1.0.0"}]
        c2["dependencies"] = [{"identity": c1["identity"], "version_constraint": ">=1.0.0"}]
        c1 = seal_capability_envelope(c1)
        c2 = seal_capability_envelope(c2)
        with self.assertRaises(CapabilityProtocolError):
            validate_dependency_dag({c1["identity"]: c1, c2["identity"]: c2})

    def test_lenient_discovery_retains_incomplete_legacy_evidence_without_strict_admission(self) -> None:
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envs["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["verification_evidence"] = {
            "status": "verified",
            "protocol": "legacy-test-protocol",
            "suite": "legacy-suite",
            "failed_count": 0,
        }
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "verifier"):
            validate_capability_envelope(envelope, require_verified_evidence=True)
        retained = validate_capability_envelope(
            envelope, require_verified_evidence=False
        )
        self.assertEqual(retained["verification_evidence"]["status"], "verified")
        with self.assertRaises(CapabilityProtocolError):
            materialize_capability(
                envelope=envelope,
                source_artifact_root=IFS_ROOT,
                target_repo_root=Path(tempfile.gettempdir()) / "ifs-legacy-evidence-must-not-materialize",
            )

    def test_nested_structured_format_metadata_does_not_raise_unhashable_type_error(self) -> None:
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envs["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["input_contract"]["format"] = {"kind": "structured-wire-metadata"}
        envelope = seal_capability_envelope(envelope)
        validate_capability_envelope(envelope, require_verified_evidence=True)

    def test_structured_intention_and_cli_argv_entrypoint_are_valid(self) -> None:
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envs["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["intention"] = {
            "domain": "test-domain",
            "goal": "Exercise a structured intention without changing the 15-key envelope.",
            "operations": ["test_operation"],
            "tags": ["test"],
        }
        envelope["executable_artifacts"].append({
            "artifact_id": "test-cli",
            "kind": "cli_command",
            "path": "ifs_verify/peer_capabilities.py",
            "entrypoint": ["{python}", "-m", "ifs_verify.peer_capabilities"],
            "sha256": "a" * 64,
        })
        envelope = seal_capability_envelope(envelope)
        self.assertEqual(len(envelope), 15)
        validate_capability_envelope(envelope, require_verified_evidence=True)

    def test_structured_intention_rejects_missing_goal_and_float_still_fails(self) -> None:
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envs["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["intention"] = {"domain": "test-domain", "operations": []}
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "intention.goal"):
            validate_capability_envelope(envelope)
        envelope["intention"] = {
            "domain": "test-domain", "goal": "float guard", "operations": [], "tags": []
        }
        envelope["intention"]["score"] = 0.5
        with self.assertRaises(CapabilityProtocolError):
            validate_capability_envelope(envelope)

    def test_contract_rejects_json_schema_number_wire_type(self) -> None:
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envs["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["input_contract"]["properties"] = {
            "threshold": {"type": "number", "minimum": 0}
        }
        envelope["input_contract"]["field_types"] = {"threshold": "any"}
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "floating-point wire type"):
            validate_capability_envelope(envelope, require_verified_evidence=True)

    def test_contract_rejects_float_field_type_even_when_optional(self) -> None:
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envs["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["input_contract"]["field_types"]["optional_ratio"] = "float"
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "unsupported type"):
            validate_capability_envelope(envelope, require_verified_evidence=True)

    def test_contract_rejects_union_that_includes_json_schema_number(self) -> None:
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envs["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["output_contract"]["properties"] = {
            "ratio": {"type": ["integer", "number"]}
        }
        envelope["output_contract"]["field_types"] = {"ratio": "any"}
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "floating-point wire type"):
            validate_capability_envelope(envelope, require_verified_evidence=True)

    def test_zero_input_and_void_output_contracts_are_valid(self) -> None:
        envs = build_ifs_peer_envelopes(IFS_ROOT)
        envelope = copy.deepcopy(envs["ifs.rup-solver.exact-q-reducer@1.0.0"])
        envelope["input_contract"] = {
            "schema": "demo.no-input.v1",
            "media_type": "application/json",
            "required_fields": [],
            "field_types": {},
            "required_invariants": [],
        }
        envelope["output_contract"] = {
            "schema": "demo.void-output.v1",
            "media_type": "application/json",
            "provided_fields": [],
            "field_types": {},
            "guaranteed_invariants": [],
        }
        envelope = seal_capability_envelope(envelope)
        validate_capability_envelope(envelope, require_verified_evidence=True)

    def test_empty_contracts_do_not_create_composition_without_evidence(self) -> None:
        provider = {
            "schema": "vl.contract.v1",
            "media_type": "application/json",
            "provided_fields": [],
            "field_types": {},
        }
        consumer = {
            "schema": "vl.contract.v1",
            "media_type": "application/json",
            "required_fields": [],
            "field_types": {},
            "required_invariants": [],
        }
        compatible, reason = _contracts_compose(provider, consumer, set())
        self.assertFalse(compatible)
        self.assertIn("no required fields or invariants", reason)

    def test_invariant_only_handoff_is_valid_for_zero_field_contracts(self) -> None:
        provider = {
            "schema": "vl.contract.v1",
            "media_type": "application/json",
            "provided_fields": [],
            "field_types": {},
        }
        consumer = {
            "schema": "vl.contract.v1",
            "media_type": "application/json",
            "required_fields": [],
            "field_types": {},
            "required_invariants": ["receipt_digest_verified"],
        }
        compatible, reason = _contracts_compose(
            provider, consumer, {"receipt_digest_verified"}
        )
        self.assertTrue(compatible, reason)

    def test_broken_contract_composition_refused_fail_closed(self) -> None:
        hub = CapabilityExchangeHub()
        hub.discover_from_repositories([NC_ROOT, IFS_ROOT], strict=True)
        # No single peer solves the composite intention alone.
        self.assertFalse(
            hub.can_single_peer_solve(
                input_schema="nc.affine-reachability-problem.v1",
                output_schema="vl.certified-reachability-verdict.v1",
                required_invariants=("zero_float", "independent_vl64_verified"),
            )
        )
        # Asking for an impossible output schema fails closed.
        with self.assertRaises(CapabilityProtocolError):
            hub.plan_composition(
                target_intention="nonexistent",
                input_schema="nc.affine-reachability-problem.v1",
                output_schema="vl.nonexistent-schema.v9",
            )
        # Asking for an invariant no peer provides fails closed.
        with self.assertRaises(CapabilityProtocolError):
            hub.plan_composition(
                target_intention="impossible_invariant",
                input_schema="nc.affine-reachability-problem.v1",
                output_schema="vl.certified-reachability-verdict.v1",
                required_invariants=("zero_float", "quantum_verified_by_magic"),
            )


class ExperimentCEndToEndAndChallengeTests(unittest.TestCase):
    def test_experiment_c_full_lifecycle_in_isolated_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = run_experiment_c(
                ifs_repo_root=IFS_ROOT,
                nc_repo_root=NC_ROOT,
                target_install_repo=root / "target_nc",
                emergent_export_dir=root / "emergent_ifs",
                write_peer_manifests=False,
            )
            self.assertFalse(report["single_peer_capable"])
            self.assertEqual(len(report["composed_stages"]), 3)
            self.assertEqual(
                [s["source_repository"] for s in report["composed_stages"]],
                ["Kier73/Navigable-Compute", "Kier73/In-Formation-Space", "Kier73/VL-64"],
            )
            # v1.0.0 unseen instances verified.
            v10 = {r["problem_id"]: r for r in report["v1_0_unseen_results"]}
            self.assertEqual(v10["expc-unseen-24b-unsat-h4"]["verdict"], "UNSAT")
            self.assertEqual(v10["expc-unseen-32b-unsat-h4"]["verdict"], "UNSAT")
            self.assertEqual(v10["expc-unseen-24b-sat-h4"]["verdict"], "SAT")
            self.assertTrue(v10["expc-unseen-24b-sat-h4"]["ambient_sat_verified"])
            self.assertTrue(all(r["verified"] for r in v10.values()))

            # Challenge promotion v1.0.0 -> v1.1.0 verified with real step + core reduction.
            promo = report["challenge_promotion"]
            self.assertTrue(promo["accepted"])
            self.assertEqual(promo["promoted_version"], "1.1.0")
            self.assertIn("lrat_hint_indexed_proof", promo["metrics"]["added_invariants"])
            self.assertGreater(promo["metrics"]["step_reduction"], 0)
            self.assertTrue(promo["metrics"]["core_clause_ratio_improved"])

            # v1.1.0 unseen + horizon-5 challenge instance verified in LRAT mode via VL-64.
            v11 = {r["problem_id"]: r for r in report["v1_1_unseen_results"]}
            self.assertEqual(v11["expc-challenge-32b-unsat-h5"]["verdict"], "UNSAT")
            self.assertEqual(v11["expc-challenge-32b-unsat-h5"]["proof_format"], "lrat")
            self.assertTrue(v11["expc-challenge-32b-unsat-h5"]["verified"])

            # Verify ledger continuity inside target_nc.
            if str(NC_ROOT) not in sys.path:
                sys.path.insert(0, str(NC_ROOT))
            from navigable_compute.capability_registry import verify_provenance_ledger

            ledger = (
                root
                / "target_nc"
                / "capabilities"
                / "inherited"
                / EMERGENT_IDENTITY
                / "provenance-ledger.jsonl"
            )
            entries = verify_provenance_ledger(ledger)
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["capability_version"], "1.0.0")
            self.assertEqual(entries[1]["capability_version"], "1.1.0")
            self.assertEqual(entries[1]["supersedes"], entries[0]["envelope_sha256"])

    def test_adversarial_challenges_all_rejected_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            hub = CapabilityExchangeHub()
            hub.discover_from_repositories([NC_ROOT, IFS_ROOT], strict=True)
            plan = hub.plan_composition(
                target_intention="certify_affine_reachability_obstruction",
                input_schema="nc.affine-reachability-problem.v1",
                output_schema="vl.certified-reachability-verdict.v1",
                required_invariants=("zero_float", "independent_vl64_verified"),
            )
            ref_unsat = build_coupled_affine_problem(
                problem_id="adv-ref-16b-unsat",
                width=16,
                horizon=3,
                initial_obs_bits=0b0000,
                target_observation=0b0001,
                latent_seed_bits=0x1230,
            )
            ref_sat = build_coupled_affine_problem(
                problem_id="adv-ref-16b-sat",
                width=16,
                horizon=3,
                initial_obs_bits=0b0000,
                target_observation=0b0110,
                latent_seed_bits=0x1230,
            )
            base_dir = t / "base"
            base_env, _ = hub.synthesize_emergent_capability(
                plan,
                emergent_identity=EMERGENT_IDENTITY,
                version="1.0.0",
                workspace_output_root=base_dir,
                verification_inputs=[ref_unsat, ref_sat],
            )

            # 1. Version downgrade -> INVALID_VERSION_PROGRESSION.
            down_env = copy.deepcopy(base_env)
            down_env["version"] = "0.9.0"
            down_env = seal_capability_envelope(down_env)
            out1 = evaluate_challenge(
                base_envelope=base_env,
                base_artifact_root=base_dir,
                challenge=CapabilityChallenge(
                    "Kier73/PeerX", "1" * 40, EMERGENT_IDENTITY, "1.0.0", down_env, base_dir, (), ()
                ),
                reference_inputs=[ref_unsat],
            )
            self.assertFalse(out1.accepted)
            self.assertEqual(out1.rejection_reason, "INVALID_VERSION_PROGRESSION")

            # 2. Same code bumped to 1.0.1 with no improvement -> NO_VERIFIED_IMPROVEMENT.
            noop_env = copy.deepcopy(base_env)
            noop_env["version"] = "1.0.1"
            noop_env = seal_capability_envelope(noop_env)
            out2 = evaluate_challenge(
                base_envelope=base_env,
                base_artifact_root=base_dir,
                challenge=CapabilityChallenge(
                    "Kier73/PeerX", "2" * 40, EMERGENT_IDENTITY, "1.0.0", noop_env, base_dir, (), ()
                ),
                reference_inputs=[ref_unsat],
            )
            self.assertFalse(out2.accepted)
            self.assertEqual(out2.rejection_reason, "NO_VERIFIED_IMPROVEMENT")

            # 3. Contract-breaking candidate -> CONTRACT_INCOMPATIBLE.
            bad_contract = copy.deepcopy(base_env)
            bad_contract["version"] = "1.1.0"
            bad_contract["output_contract"]["provided_fields"] = ["schema", "verdict"]
            bad_contract = seal_capability_envelope(bad_contract)
            out3 = evaluate_challenge(
                base_envelope=base_env,
                base_artifact_root=base_dir,
                challenge=CapabilityChallenge(
                    "Kier73/PeerX", "3" * 40, EMERGENT_IDENTITY, "1.0.0", bad_contract, base_dir, (), ()
                ),
                reference_inputs=[ref_unsat],
            )
            self.assertFalse(out3.accepted)
            self.assertEqual(out3.rejection_reason, "CONTRACT_INCOMPATIBLE")

            # 4. Real executable candidate emitting float -> VERIFICATION_FAILED.
            float_dir = t / "float_cand"
            (float_dir / "artifacts").mkdir(parents=True)
            float_py = float_dir / "artifacts" / "bad_float.py"
            float_py.write_bytes(
                b"def run_emergent_capability(payload):\n"
                b"    return {'schema': 'vl.certified-reachability-verdict.v1', 'score': 0.5}\n"
            )
            f_sha, f_sz = file_sha256(float_py)
            float_env = copy.deepcopy(base_env)
            float_env["version"] = "1.1.0"
            float_env["invariants"] = sorted({*float_env["invariants"], "extra_fake_inv"})
            float_env["executable_artifacts"] = [{
                "artifact_id": "bad-float",
                "kind": "python-module",
                "path": "artifacts/bad_float.py",
                "entrypoint": "run_emergent_capability",
                "sha256": f_sha,
                "size_bytes": f_sz,
            }]
            float_env = seal_capability_envelope(float_env)
            out4 = evaluate_challenge(
                base_envelope=base_env,
                base_artifact_root=base_dir,
                challenge=CapabilityChallenge(
                    "Kier73/PeerX", "4" * 40, EMERGENT_IDENTITY, "1.0.0", float_env, float_dir, (), ()
                ),
                reference_inputs=[ref_unsat],
            )
            self.assertFalse(out4.accepted)
            self.assertEqual(out4.rejection_reason, "VERIFICATION_FAILED")

            # 5. Real executable candidate forging SAT verdict on UNSAT input -> BEHAVIORAL_REGRESSION.
            flip_dir = t / "flip_cand"
            (flip_dir / "artifacts").mkdir(parents=True)
            flip_py = flip_dir / "artifacts" / "flip_verdict.py"
            flip_py.write_bytes(
                b"def run_emergent_capability(payload):\n"
                b"    return {\n"
                b"        'schema': 'vl.certified-reachability-verdict.v1',\n"
                b"        'problem_id': payload.get('problem_id', 'x'),\n"
                b"        'verdict': 'SAT',\n"
                b"        'verified': True,\n"
                b"        'epistemic_status': 'WITNESS_GROUNDED',\n"
                b"        'belnap_status': 'true',\n"
                b"        'proof_format': 'sat-witness',\n"
                b"        'proof_steps': 1,\n"
                b"        'cnf_sha256': '1'*64,\n"
                b"        'encoding_digest': '2'*64,\n"
                b"        'candidate_digest': '3'*64,\n"
                b"        'source_digest': '4'*64,\n"
                b"        'quotient_digest': '5'*64,\n"
                b"        'ambient_width': payload['width'],\n"
                b"        'quotient_dimension': 4,\n"
                b"        'decoded_control_word': [],\n"
                b"        'exact_q_evidence': {},\n"
                b"        'vl64_source_revision': '0'*40,\n"
                b"        'vl64_micro_proof_sha256': '6'*64,\n"
                b"        'vl64_receipt': {'status': 'VERIFIED', 'verified': True, 'format': 'sat-witness'},\n"
                b"        'receipt_digest': '7'*64,\n"
                b"    }\n"
            )
            fl_sha, fl_sz = file_sha256(flip_py)
            flip_env = copy.deepcopy(base_env)
            flip_env["version"] = "1.1.0"
            flip_env["invariants"] = sorted({*flip_env["invariants"], "extra_fake_inv"})
            flip_env["executable_artifacts"] = [{
                "artifact_id": "flip-verdict",
                "kind": "python-module",
                "path": "artifacts/flip_verdict.py",
                "entrypoint": "run_emergent_capability",
                "sha256": fl_sha,
                "size_bytes": fl_sz,
            }]
            flip_env = seal_capability_envelope(flip_env)
            out5 = evaluate_challenge(
                base_envelope=base_env,
                base_artifact_root=base_dir,
                challenge=CapabilityChallenge(
                    "Kier73/PeerX", "5" * 40, EMERGENT_IDENTITY, "1.0.0", flip_env, flip_dir, (), ()
                ),
                reference_inputs=[ref_unsat],
            )
            self.assertFalse(out5.accepted)
            self.assertEqual(out5.rejection_reason, "BEHAVIORAL_REGRESSION")

            # 6. Materialization rejects unverified envelope fail-closed.
            unv = copy.deepcopy(base_env)
            unv["verification_evidence"]["status"] = "UNVERIFIED"
            unv = seal_capability_envelope(unv)
            with self.assertRaises(CapabilityProtocolError):
                materialize_capability(
                    envelope=unv,
                    source_artifact_root=base_dir,
                    target_repo_root=t / "bad_target",
                )

    def test_lf_line_endings_preserved_across_all_new_ifs_files(self) -> None:
        checked = [
            IFS_ROOT / "ifs_verify" / "__init__.py",
            IFS_ROOT / "ifs_verify" / "cdcl_rup_solver.py",
            IFS_ROOT / "ifs_verify" / "peer_capabilities.py",
            IFS_ROOT / "ifs_verify" / "capability_inheritance.py",
            IFS_ROOT / "ifs_verify" / "experiment_c.py",
            IFS_ROOT / "ifs_verify" / "test_capability_inheritance.py",
            *sorted((IFS_ROOT / "capabilities").rglob("*.json")),
            *sorted((IFS_ROOT / "capabilities").rglob("*.py")),
        ]
        self.assertGreaterEqual(len(checked), 10)
        for path in checked:
            raw = path.read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"CRLF found in {path}")
            self.assertTrue(raw.endswith(b"\n"), f"missing trailing LF in {path}")

        # Also verify round-trip write_canonical_json_lf is LF-only.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "lf_check.json"
            write_canonical_json_lf(p, {"ok": True, "n": 42})
            b = p.read_bytes()
            self.assertEqual(b.count(b"\r\n"), 0)
            self.assertTrue(b.endswith(b"\n"))



class NativeVirtualLayerEnvelopeDialectTests(unittest.TestCase):
    def _native_envelope(self) -> dict[str, Any]:
        envelope = {
            "schema": CAPABILITY_ENVELOPE_SCHEMA,
            "identity": "vl.native-envelope-test",
            "version": "1.0.0",
            "source_repository": "Kier73/The-Virtual-Layer",
            "source_revision": "a" * 40,
            "intention": "exercise native Virtual Layer envelope interoperability",
            "input_contract": {
                "schema": "vl.contract.v1",
                "media_type": "application/json",
                "required_fields": ["input"],
                "field_types": {"input": "int"},
                "required_invariants": ["zero_float"],
            },
            "output_contract": {
                "schema": "vl.contract.v1",
                "media_type": "application/json",
                "provided_fields": ["result"],
                "field_types": {"result": "int"},
                "guaranteed_invariants": ["zero_float"],
            },
            "invariants": ["zero_float", "deterministic"],
            "dependencies": [],
            "executable_artifacts": [{
                "kind": "python_callable",
                "path": "python/example.py",
                "entrypoint": "example:run",
                "sha256": "b" * 64,
            }],
            "verification_evidence": {
                "failed_count": 0,
                "passed": True,
                "protocol": "native-vl-test-protocol",
                "status": "verified",
                "suite": "tests/test_native_capability.py",
            },
            "resource_requirements": {
                "deterministic": True,
                "max_bytes_transferred": 4096,
                "max_memory_bytes": 1_500_000,
                "max_wall_seconds": 2,
                "network_policy": "loopback_only",
            },
            "compatibility": {
                "envelope_schema": CAPABILITY_ENVELOPE_SCHEMA,
                "platforms": ["linux", "windows"],
                "python": ">=3.11",
            },
            "provenance": {
                "author": "The Virtual Layer",
                "created_at": "2027-01-01T00:00:00Z",
                "digest_algorithm": "sha256",
                "parent_capabilities": ["vl.parent-capability"],
                "producer": "native-vl-test",
            },
        }
        return seal_capability_envelope(envelope)

    def test_native_vl_envelope_is_admitted_without_rewriting_source_evidence(self) -> None:
        envelope = self._native_envelope()
        validated = validate_capability_envelope(envelope, require_verified_evidence=True)
        self.assertEqual(validated, envelope)
        self.assertEqual(_envelope_lineage_kind(validated), "composed_emergent")
        profile = _normalized_resource_requirements(validated["resource_requirements"])
        self.assertEqual(profile["max_memory_bytes"], 1_500_000)
        self.assertEqual(profile["max_time_ms"], 2_000)
        self.assertTrue(profile["network_required"])
        self.assertEqual(profile["max_bytes_transferred"], 4_096)

    def test_structured_invariants_are_checked_against_runtime_output(self) -> None:
        envelope = self._native_envelope()
        envelope["invariants"] = [
            {
                "id": "inv.status_verified",
                "description": "Output status is verified",
                "field": "status",
                "op": "eq",
                "value": "verified",
            },
            {
                "id": "inv.observed_bytes_bounded",
                "description": "Observed bytes do not exceed total bytes",
                "field": "observed_bytes",
                "op": "field_le_field",
                "other_field": "total_bytes",
            },
            {
                "id": "inv.receipt_sha256",
                "description": "Receipt digest is a SHA-256 value",
                "field": "receipt_sha256",
                "op": "sha256_hex",
            },
            "legacy-symbolic-invariant",
        ]
        envelope = seal_capability_envelope(envelope)
        validate_capability_envelope(envelope, require_verified_evidence=True)
        valid_output = {
            "status": "verified",
            "observed_bytes": 5,
            "total_bytes": 10,
            "receipt_sha256": "a" * 64,
        }
        _check_runtime_invariants(envelope, valid_output)
        with self.assertRaisesRegex(CapabilityProtocolError, "inv.observed_bytes_bounded"):
            _check_runtime_invariants(envelope, {**valid_output, "observed_bytes": 11})
        with self.assertRaisesRegex(CapabilityProtocolError, "inv.receipt_sha256"):
            _check_runtime_invariants(envelope, {**valid_output, "receipt_sha256": "not-a-digest"})

    def test_structured_invariants_reject_unknown_operations_and_duplicate_ids(self) -> None:
        envelope = self._native_envelope()
        envelope["invariants"] = [
            {
                "id": "inv.unknown",
                "description": "Unsupported operation",
                "field": "result",
                "op": "approximately_equal",
                "value": 1,
            }
        ]
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "unsupported"):
            validate_capability_envelope(envelope, require_verified_evidence=True)

        duplicate = self._native_envelope()
        duplicate["invariants"] = [
            "inv.duplicate",
            {
                "id": "inv.duplicate",
                "description": "Duplicate identity",
                "field": "result",
                "op": "eq",
                "value": "ok",
            },
        ]
        duplicate = seal_capability_envelope(duplicate)
        with self.assertRaisesRegex(CapabilityProtocolError, "duplicate identity"):
            validate_capability_envelope(duplicate, require_verified_evidence=True)

    def test_cli_argv_and_data_artifacts_without_entrypoints_are_valid(self) -> None:
        envelope = self._native_envelope()
        envelope["executable_artifacts"].extend([
            {
                "id": "fixture_cli",
                "kind": "cli_command",
                "path": "python/runner.py",
                "entrypoint": ["{python}", "{artifact_path}"],
                "sha256": "b" * 64,
            },
            {
                "id": "fixture_data",
                "kind": "data_artifact",
                "path": "python/runner.mjs",
                "sha256": "c" * 64,
            },
        ])
        envelope = seal_capability_envelope(envelope)
        validated = validate_capability_envelope(envelope, require_verified_evidence=True)
        self.assertEqual(validated["executable_artifacts"][1]["entrypoint"], ["{python}", "{artifact_path}"])
        self.assertNotIn("entrypoint", validated["executable_artifacts"][2])

    def test_json_schema_contracts_and_commit_bound_provenance_are_admitted(self) -> None:
        envelope = self._native_envelope()
        envelope["input_contract"] = {
            "schema": "vl.contract.v1",
            "type": "object",
            "properties": {
                "input": {"type": "integer"},
                "optional_note": {"type": ["string", "null"]},
                "data": {"type": "any"},
            },
            "required": ["input"],
        }
        envelope["output_contract"] = {
            "schema": "vl.contract.v1",
            "type": "object",
            "properties": {
                "result": {"type": "integer"},
                "note": {"type": ["string", "null"]},
            },
            "required": ["result", "note"],
        }
        envelope["source_repository"] = "Structural-Vision-main"
        envelope["source_revision"] = "c" * 40
        envelope["provenance"] = {
            "publisher": "Structural-Vision-main",
            "digest_algorithm": "sha256",
            "source_repository": "Structural-Vision-main",
            "source_revision": "c" * 40,
        }
        envelope = seal_capability_envelope(envelope)
        validated = validate_capability_envelope(envelope, require_verified_evidence=True)
        self.assertEqual(validated, envelope)

        input_view = _contract_view(envelope["input_contract"], is_output=False)
        output_view = _contract_view(envelope["output_contract"], is_output=True)
        self.assertEqual(input_view["media_type"], "application/json")
        self.assertEqual(input_view["required_fields"], ["input"])
        self.assertEqual(input_view["field_types"]["input"], "int")
        self.assertEqual(input_view["field_types"]["data"], "any")
        self.assertIn("optional_note", input_view["nullable_fields"])
        self.assertIn("note", output_view["nullable_fields"])

        verify_payload_against_contract(
            {"schema": "vl.contract.v1", "input": 7, "data": {"tokens": [1, 2, 3]}},
            envelope["input_contract"],
            is_output=False,
        )
        with self.assertRaisesRegex(CapabilityProtocolError, "optional_note"):
            verify_payload_against_contract(
                {"schema": "vl.contract.v1", "input": 7, "optional_note": 9},
                envelope["input_contract"],
                is_output=False,
            )
        with self.assertRaisesRegex(CapabilityProtocolError, "zero_float"):
            verify_payload_against_contract(
                {"schema": "vl.contract.v1", "input": 7, "data": {"value": 1.5}},
                envelope["input_contract"],
                is_output=False,
            )
        verify_payload_against_contract(
            {"schema": "vl.contract.v1", "result": 9, "note": None},
            envelope["output_contract"],
            is_output=True,
        )

    def test_json_schema_handoff_rejects_nullable_provider_for_nonnullable_consumer(self) -> None:
        provider = {
            "schema": "vl.contract.v1",
            "type": "object",
            "properties": {"result": {"type": "integer"}, "note": {"type": ["string", "null"]}},
            "required": ["result", "note"],
        }
        nonnullable_consumer = {
            "schema": "vl.contract.v1",
            "type": "object",
            "properties": {"result": {"type": "integer"}, "note": {"type": "string"}},
            "required": ["result", "note"],
        }
        ok, reason = _contracts_compose(provider, nonnullable_consumer, {"zero_float"})
        self.assertFalse(ok)
        self.assertIn("may be null", reason)

        nullable_consumer = copy.deepcopy(nonnullable_consumer)
        nullable_consumer["properties"]["note"]["type"] = ["string", "null"]
        ok, reason = _contracts_compose(provider, nullable_consumer, {"zero_float"})
        self.assertTrue(ok, reason)

    def test_json_schema_number_type_is_rejected_under_zero_float_contracts(self) -> None:
        envelope = self._native_envelope()
        envelope["input_contract"] = {
            "schema": "vl.contract.v1",
            "type": "object",
            "properties": {"measurement": {"type": "number"}},
            "required": ["measurement"],
        }
        envelope["provenance"].pop("envelope_sha256", None)
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "floating-point wire type"):
            validate_capability_envelope(envelope, require_verified_evidence=True)

    def test_native_vl_evidence_rejects_failed_or_incomplete_suites(self) -> None:
        envelope = self._native_envelope()
        envelope["verification_evidence"]["passed"] = False
        envelope["provenance"].pop("envelope_sha256", None)
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "passed=true"):
            validate_capability_envelope(envelope, require_verified_evidence=True)

        envelope = self._native_envelope()
        envelope["verification_evidence"]["failed_count"] = 1
        envelope["provenance"].pop("envelope_sha256", None)
        envelope = seal_capability_envelope(envelope)
        with self.assertRaisesRegex(CapabilityProtocolError, "failed_count"):
            validate_capability_envelope(envelope, require_verified_evidence=True)


if __name__ == "__main__":
    unittest.main()
