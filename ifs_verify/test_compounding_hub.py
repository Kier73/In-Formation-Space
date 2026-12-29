"""Tests for multi-pipeline Pareto routing, graph analysis, and recursive Gen1->Gen2 compounding in IFS."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from ifs_verify.capability_inheritance import (
    CAPABILITY_ENVELOPE_SCHEMA,
    CapabilityExchangeHub,
    canonical_sha256,
    file_sha256,
    materialize_capability,
    seal_capability_envelope,
    write_canonical_json_lf,
)
from ifs_verify.experiment_c import build_coupled_affine_problem

IFS_ROOT = Path(__file__).resolve().parent.parent
NC_ROOT = IFS_ROOT.parent / "Navigable-Compute-main"


class CompoundingExchangeHubTests(unittest.TestCase):
    def test_multi_pipeline_discovery_and_pareto_selection_via_navigable_compute(self) -> None:
        hub = CapabilityExchangeHub()
        hub.discover_from_repositories([NC_ROOT, IFS_ROOT], strict=True)
        # Also ingest Peer 2 v1.1.0 trimmed-LRAT proposal so TWO distinct verified pipelines exist!
        prop_path = IFS_ROOT / "capabilities" / "proposals" / "ifs.rup-solver.exact-q-reducer.v1_1_0.capability.json"
        hub.ingest_envelope_file(prop_path, repo_root=IFS_ROOT, strict=True)

        graph = hub.compute_capability_graph(include_all_versions=True)
        self.assertGreaterEqual(graph["node_count"], 5)
        self.assertGreaterEqual(graph["edge_count"], 4)
        self.assertEqual(len(graph["graph_digest"]), 64)

        plans = hub.plan_all_compositions(
            target_intention="certify_affine_reachability_obstruction",
            input_schema="nc.affine-reachability-problem.v1",
            output_schema="vl.certified-reachability-verdict.v1",
            required_invariants=(
                "content_addressed",
                "deterministic",
                "fail_closed",
                "independent_vl64_verified",
                "zero_float",
            ),
            include_all_versions=True,
        )
        self.assertEqual(len(plans), 2)
        self.assertFalse(plans[0].single_peer_capable)

        bench_inputs = [
            build_coupled_affine_problem(
                problem_id="hub-bench-16b-unsat",
                width=16,
                horizon=3,
                initial_obs_bits=0b0000,
                target_observation=0b0001,
                latent_seed_bits=0x5A30,
            ),
            build_coupled_affine_problem(
                problem_id="hub-bench-24b-unsat-h4",
                width=24,
                horizon=4,
                initial_obs_bits=0b0000,
                target_observation=0b0111,
                latent_seed_bits=0xABCDE0,
            ),
        ]

        static_winner, static_sel = hub.select_pareto_composition(
            plans=plans,
            benchmark_inputs=bench_inputs,
            strategy="static-shortest-hop",
            objectives=("proof_steps", "proof_bytes", "bytes_observed", "hop_count"),
        )
        pareto_winner, pareto_sel = hub.select_pareto_composition(
            plans=plans,
            benchmark_inputs=bench_inputs,
            strategy="pareto-empirical-cost",
            objectives=("proof_steps", "proof_bytes", "bytes_observed", "hop_count"),
        )
        # Static shortest-hop picks v1.0.0 RUP; Pareto empirical picks v1.1.0 trimmed LRAT!
        self.assertEqual(static_winner.stages[1].version, "1.0.0")
        self.assertEqual(pareto_winner.stages[1].version, "1.1.0")
        self.assertTrue(pareto_sel["semantic_agreement"])
        self.assertLess(
            pareto_sel["selected_record"]["total_cost"]["proof_steps"],
            static_sel["selected_record"]["total_cost"]["proof_steps"],
        )
        self.assertIn("lrat_hint_indexed_proof", pareto_winner.preserved_invariants)

    def test_gen1_fed_back_into_pool_enables_depth_bounded_gen2_nested_synthesis(self) -> None:
        """Prove Gen1 fed back collapses a 5-hop Gen2 task into a 3-hop nested emergent capability."""
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            hub = CapabilityExchangeHub()
            hub.discover_from_repositories([NC_ROOT, IFS_ROOT], strict=True)
            prop_path = (
                IFS_ROOT / "capabilities" / "proposals" / "ifs.rup-solver.exact-q-reducer.v1_1_0.capability.json"
            )
            hub.ingest_envelope_file(prop_path, repo_root=IFS_ROOT, strict=True)

            # Create two lightweight wrapper peers: Stage-0 adapter (wrapped_req -> affine_problem)
            # and Stage-4 auditor (certified_verdict -> audited_verdict).
            ext_repo = t / "ext_peers"
            (ext_repo / "src").mkdir(parents=True)
            pre_py = ext_repo / "src" / "pre_adapter.py"
            pre_py.write_bytes(
                b"def unwrap_problem(payload):\n"
                b"    out = dict(payload['problem'])\n"
                b"    out['schema'] = 'nc.affine-reachability-problem.v1'\n"
                b"    return out\n"
            )
            pre_sha, pre_sz = file_sha256(pre_py)
            post_py = ext_repo / "src" / "post_auditor.py"
            post_py.write_bytes(
                b"import hashlib, json\n"
                b"def seal_audit(payload):\n"
                b"    if payload.get('verified') is not True:\n"
                b"        raise ValueError('unverified')\n"
                b"    out = {\n"
                b"        'schema': 'vl.test-audited-verdict.v1',\n"
                b"        'problem_id': payload['problem_id'],\n"
                b"        'verdict': payload['verdict'],\n"
                b"        'verified': True,\n"
                b"        'proof_format': payload['proof_format'],\n"
                b"        'proof_steps': payload['proof_steps'],\n"
                b"        'inner_receipt_digest': payload['receipt_digest'],\n"
                b"        'vl64_micro_proof_sha256': payload['vl64_micro_proof_sha256'],\n"
                b"        'vl64_receipt': dict(payload['vl64_receipt']),\n"
                b"    }\n"
                b"    raw = json.dumps(out, sort_keys=True, separators=(',', ':')).encode('utf-8')\n"
                b"    out['audit_digest'] = hashlib.sha256(raw).hexdigest()\n"
                b"    return out\n"
            )
            post_sha, post_sz = file_sha256(post_py)

            pre_env = seal_capability_envelope({
                "schema": CAPABILITY_ENVELOPE_SCHEMA,
                "identity": "test.pre-unwrapper",
                "version": "1.0.0",
                "source_repository": "Test/ExtPeers",
                "source_revision": "1" * 40,
                "intention": "unwrap_problem_for_gen2",
                "input_contract": {
                    "schema": "vl.test-wrapped-request.v1",
                    "media_type": "application/json",
                    "required_fields": ["schema", "problem"],
                    "field_types": {"schema": "str", "problem": "dict"},
                    "required_invariants": ["zero_float"],
                },
                "output_contract": {
                    "schema": "nc.affine-reachability-problem.v1",
                    "media_type": "application/json",
                    "provided_fields": [
                        "generators", "horizon", "initial_state", "observer_rows",
                        "schema", "target_observation", "width",
                    ],
                    "field_types": {
                        "generators": "list", "horizon": "int", "initial_state": "int",
                        "observer_rows": "list", "schema": "str",
                        "target_observation": "int", "width": "int",
                    },
                    "guaranteed_invariants": ["content_addressed", "deterministic", "fail_closed", "zero_float"],
                },
                "invariants": ["content_addressed", "deterministic", "fail_closed", "zero_float"],
                "dependencies": [],
                "executable_artifacts": [{
                    "id": "pre-py", "artifact_id": "pre-py", "kind": "python_module",
                    "path": "src/pre_adapter.py", "entrypoint": "unwrap_problem",
                    "sha256": pre_sha, "size_bytes": pre_sz,
                }],
                "verification_evidence": {
                    "status": "VERIFIED", "verifier": "unittest",
                    "evidence_digest": hashlib.sha256(b"pre").hexdigest(),
                    "checks_passed": 1, "test_vectors": [{"name": "pre"}],
                },
                "resource_requirements": {
                    "max_memory_mb": 16, "max_time_ms": 500, "network_required": False, "external_packages": [],
                },
                "compatibility": {
                    "python_min": "3.10", "platforms": ["linux", "macos", "windows"],
                    "zero_float_wire": True, "protocol_version": CAPABILITY_ENVELOPE_SCHEMA,
                },
                "provenance": {
                    "producer": "Test/ExtPeers", "created_by": "unittest",
                    "parent_capabilities": [], "lineage_kind": "atomic_peer", "supersedes": None,
                },
            })
            post_env = seal_capability_envelope({
                "schema": CAPABILITY_ENVELOPE_SCHEMA,
                "identity": "test.post-auditor",
                "version": "1.0.0",
                "source_repository": "Test/ExtPeers",
                "source_revision": "1" * 40,
                "intention": "audit_certified_verdict",
                "input_contract": {
                    "schema": "vl.certified-reachability-verdict.v1",
                    "media_type": "application/json",
                    "required_fields": [
                        "schema", "problem_id", "verdict", "verified", "proof_format",
                        "proof_steps", "receipt_digest", "vl64_micro_proof_sha256", "vl64_receipt",
                    ],
                    "field_types": {
                        "schema": "str", "problem_id": "str", "verdict": "str", "verified": "bool",
                        "proof_format": "str", "proof_steps": "int", "receipt_digest": "str",
                        "vl64_micro_proof_sha256": "str", "vl64_receipt": "dict",
                    },
                    "required_invariants": ["independent_vl64_verified", "zero_float"],
                },
                "output_contract": {
                    "schema": "vl.test-audited-verdict.v1",
                    "media_type": "application/json",
                    "provided_fields": [
                        "schema", "problem_id", "verdict", "verified", "proof_format", "proof_steps",
                        "inner_receipt_digest", "vl64_micro_proof_sha256", "vl64_receipt", "audit_digest",
                    ],
                    "field_types": {
                        "schema": "str", "problem_id": "str", "verdict": "str", "verified": "bool",
                        "proof_format": "str", "proof_steps": "int", "inner_receipt_digest": "str",
                        "vl64_micro_proof_sha256": "str", "vl64_receipt": "dict", "audit_digest": "str",
                    },
                    "guaranteed_invariants": ["content_addressed", "deterministic", "fail_closed", "zero_float"],
                },
                "invariants": ["content_addressed", "deterministic", "fail_closed", "zero_float"],
                "dependencies": [],
                "executable_artifacts": [{
                    "id": "post-py", "artifact_id": "post-py", "kind": "python_module",
                    "path": "src/post_auditor.py", "entrypoint": "seal_audit",
                    "sha256": post_sha, "size_bytes": post_sz,
                }],
                "verification_evidence": {
                    "status": "VERIFIED", "verifier": "unittest",
                    "evidence_digest": hashlib.sha256(b"post").hexdigest(),
                    "checks_passed": 1, "test_vectors": [{"name": "post"}],
                },
                "resource_requirements": {
                    "max_memory_mb": 16, "max_time_ms": 500, "network_required": False, "external_packages": [],
                },
                "compatibility": {
                    "python_min": "3.10", "platforms": ["linux", "macos", "windows"],
                    "zero_float_wire": True, "protocol_version": CAPABILITY_ENVELOPE_SCHEMA,
                },
                "provenance": {
                    "producer": "Test/ExtPeers", "created_by": "unittest",
                    "parent_capabilities": [], "lineage_kind": "atomic_peer", "supersedes": None,
                },
            })
            write_canonical_json_lf(ext_repo / "pre.capability.json", pre_env)
            write_canonical_json_lf(ext_repo / "post.capability.json", post_env)
            hub.ingest_envelope_file(ext_repo / "pre.capability.json", repo_root=ext_repo, strict=True)
            hub.ingest_envelope_file(ext_repo / "post.capability.json", repo_root=ext_repo, strict=True)

            # BEFORE Gen1 exists: Gen2 task is UNSOLVABLE within max_depth=3 (needs 5 hops)!
            self.assertFalse(
                hub.can_solve_within_depth(
                    input_schema="vl.test-wrapped-request.v1",
                    output_schema="vl.test-audited-verdict.v1",
                    required_invariants=("zero_float", "independent_vl64_verified"),
                    max_depth=3,
                )
            )

            # Synthesize Gen1 via Pareto-optimal LRAT plan & feed Gen1 BACK into hub!
            gen1_plans = hub.plan_all_compositions(
                target_intention="certify_affine_reachability_obstruction",
                input_schema="nc.affine-reachability-problem.v1",
                output_schema="vl.certified-reachability-verdict.v1",
                required_invariants=("zero_float", "independent_vl64_verified"),
            )
            cal = [
                build_coupled_affine_problem(
                    problem_id="g1-cal-16b",
                    width=16,
                    horizon=3,
                    initial_obs_bits=0b0000,
                    target_observation=0b0001,
                    latent_seed_bits=0x5A30,
                )
            ]
            gen1_winner, _ = hub.select_pareto_composition(plans=gen1_plans, benchmark_inputs=cal)
            gen1_dir = t / "gen1"
            gen1_env, gen1_path = hub.synthesize_emergent_capability(
                gen1_winner,
                emergent_identity="ifs.emergent.gen1-affine",
                version="1.0.0",
                workspace_output_root=gen1_dir,
                verification_inputs=cal,
            )
            hub.register_synthesized_capability(gen1_env, artifact_root=gen1_dir, envelope_path=gen1_path)

            # AFTER Gen1 enters pool: Gen2 becomes SOLVABLE in 3 hops using Gen1 as stage 1!
            self.assertTrue(
                hub.can_solve_within_depth(
                    input_schema="vl.test-wrapped-request.v1",
                    output_schema="vl.test-audited-verdict.v1",
                    required_invariants=("zero_float", "independent_vl64_verified"),
                    max_depth=3,
                )
            )
            gen2_plans = hub.plan_all_compositions(
                target_intention="wrapped_audited_reachability",
                input_schema="vl.test-wrapped-request.v1",
                output_schema="vl.test-audited-verdict.v1",
                required_invariants=("zero_float", "independent_vl64_verified"),
                max_depth=3,
            )
            self.assertEqual(len(gen2_plans), 1)
            self.assertEqual(
                [s.identity for s in gen2_plans[0].stages],
                ["test.pre-unwrapper", "ifs.emergent.gen1-affine", "test.post-auditor"],
            )

            # Synthesize & materialize Gen2 with nested Gen1 artifacts, then execute natively!
            gen2_dir = t / "gen2"
            gen2_cal = [{"schema": "vl.test-wrapped-request.v1", "problem": cal[0]}]
            gen2_env, _ = hub.synthesize_emergent_capability(
                gen2_plans[0],
                emergent_identity="ifs.emergent.gen2-nested",
                version="1.0.0",
                workspace_output_root=gen2_dir,
                verification_inputs=gen2_cal,
            )
            mat = materialize_capability(
                envelope=gen2_env,
                source_artifact_root=gen2_dir,
                target_repo_root=t / "target_repo",
                event_kind="GEN2_COMPOUNDED",
            )
            # Load & run materialized Gen2 on an UNSEEN 24-bit problem via Navigable-Compute registry!
            from navigable_compute.capability_registry import (
                InheritedCapabilityRegistry,
            )

            reg = InheritedCapabilityRegistry(t / "target_repo")
            reg.load_inherited()
            unseen = {
                "schema": "vl.test-wrapped-request.v1",
                "problem": build_coupled_affine_problem(
                    problem_id="g2-unseen-24b",
                    width=24,
                    horizon=4,
                    initial_obs_bits=0b0101,
                    target_observation=0b1110,
                    latent_seed_bits=0x112230,
                ),
            }
            rcpt = reg.execute("ifs.emergent.gen2-nested", unseen)
            self.assertTrue(rcpt.verified)
            self.assertEqual(rcpt.output["verdict"], "UNSAT")
            self.assertEqual(rcpt.output["proof_format"], "lrat")
            self.assertEqual(len(canonical_sha256(rcpt.output)), 64)
            self.assertGreaterEqual(mat.pinned_file_count, 7)

    def test_lf_only_on_new_hub_files(self) -> None:
        for p in (
            IFS_ROOT / "ifs_verify" / "capability_inheritance.py",
            IFS_ROOT / "ifs_verify" / "test_compounding_hub.py",
            IFS_ROOT / ".gitattributes",
        ):
            raw = p.read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"CRLF found in {p}")


if __name__ == "__main__":
    unittest.main()
