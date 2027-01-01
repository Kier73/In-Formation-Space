import unittest

from ifs_verify.capability_frontier_join import (
    CONTRACT_SCHEMA, FRONTIER_SCHEMA, SCHEMA, audit_frontier_bindings,
)


class CapabilityFrontierJoinTests(unittest.TestCase):
    def fixtures(self):
        source_sha = "a" * 64
        frontier = {
            "schema": FRONTIER_SCHEMA,
            "snapshot_sha256": "b" * 64,
            "items": [{
                "item_id": "c" * 64,
                "repository": "Kier73/demo",
                "repository_revision": "d" * 40,
                "path": "src/worker.py",
                "line": 8,
                "source_sha256": source_sha,
                "enclosing_callables": ["run"],
                "file_callables": ["run", "helper"],
                "stage": "N2",
                "markers": ["integration_gap"],
                "excerpt": "not yet connected",
            }],
        }
        binding = {
            "repository": "Kier73/demo",
            "source_revision": "d" * 40,
            "checkout_revision": "d" * 40,
            "resolved_path": "src/worker.py",
            "observed_sha256": source_sha,
            "kind": "python_callable",
            "entrypoint": "src.worker:run",
            "identity": "demo.worker",
            "manifest_path": "capabilities/worker.capability.json",
            "status": "BOUND",
            "revision_matches_checkout": True,
        }
        contracts = {
            "schema": CONTRACT_SCHEMA,
            "graph_sha256": "e" * 64,
            "manifest_count": 2,
            "manifests": [
                {"repository": "Kier73/demo", "identity": "demo.worker", "artifact_bindings": [binding]},
                {"repository": "Kier73/other", "identity": "other.isolated", "artifact_bindings": []},
            ],
            "artifact_bindings": [binding],
            "edges": [],
        }
        return frontier, contracts

    def test_exact_source_revision_path_digest_and_callable_join(self):
        frontier, contracts = self.fixtures()
        result = audit_frontier_bindings(frontier, contracts)
        self.assertEqual(result["schema"], SCHEMA)
        self.assertEqual(result["source_and_callable_bound_count"], 1)
        self.assertEqual(result["unmatched_finding_count"], 0)
        self.assertEqual(result["findings"][0]["stage"], "N2")
        self.assertEqual(result["findings"][0]["markers"], ["integration_gap"])
        self.assertEqual(result["findings"][0]["excerpt"], "not yet connected")
        self.assertEqual(result["isolated_manifest_identities"], [
            {"repository": "Kier73/demo", "identity": "demo.worker"},
            {"repository": "Kier73/other", "identity": "other.isolated"},
        ])

    def test_revision_mismatch_does_not_create_binding(self):
        frontier, contracts = self.fixtures()
        contracts["artifact_bindings"][0]["checkout_revision"] = "f" * 40
        result = audit_frontier_bindings(frontier, contracts)
        self.assertEqual(result["source_and_callable_bound_count"], 0)
        self.assertEqual(result["unmatched_findings"][0]["binding_status"], "REVISION_OR_CALLABLE_MISMATCH")

    def test_callable_mismatch_does_not_create_binding(self):
        frontier, contracts = self.fixtures()
        frontier["items"][0]["enclosing_callables"] = ["different"]
        result = audit_frontier_bindings(frontier, contracts)
        self.assertEqual(result["unmatched_findings"][0]["binding_status"], "REVISION_OR_CALLABLE_MISMATCH")

    def test_digest_mismatch_status_cannot_be_promoted_by_matching_observed_bytes(self):
        frontier, contracts = self.fixtures()
        contracts["artifact_bindings"][0]["status"] = "DIGEST_MISMATCH"
        result = audit_frontier_bindings(frontier, contracts)
        self.assertEqual(
            result["unmatched_findings"][0]["binding_status"],
            "SOURCE_MATCH_ARTIFACT_NOT_QUALIFIED",
        )

    def test_handoff_preserves_manifest_provenance_and_flags_revision_drift(self):
        frontier, contracts = self.fixtures()
        provider_binding = dict(contracts["artifact_bindings"][0])
        provider_binding["revision_matches_checkout"] = False
        provider_binding["source_repository_checkout_resolved"] = True
        provider_binding["revision_matches_source_checkout"] = False
        consumer_binding = dict(contracts["artifact_bindings"][0])
        consumer_binding["repository"] = "Kier73/other"
        consumer_binding["revision_matches_checkout"] = False
        consumer_binding["source_repository_checkout_resolved"] = True
        consumer_binding["revision_matches_source_checkout"] = False
        contracts["edges"] = [{
            "provider_identity": "demo.worker",
            "provider_repository": "Kier73/demo",
            "provider_revision": "d" * 40,
            "provider_envelope_sha256": "1" * 64,
            "provider_manifest": {"path": "capabilities/provider.capability.json", "artifact_bindings": [provider_binding]},
            "consumer_identity": "other.worker",
            "consumer_repository": "Kier73/other",
            "consumer_revision": "e" * 40,
            "consumer_envelope_sha256": "2" * 64,
            "consumer_manifest": {"path": "capabilities/consumer.capability.json", "artifact_bindings": [consumer_binding]},
            "schema": "vl.contract.v1",
            "matched_fields": ["payload"],
            "preserved_invariants": ["zero_float"],
        }]
        result = audit_frontier_bindings(frontier, contracts)
        handoff = result["candidate_handoffs"][0]
        self.assertEqual(handoff["status"], "ARTIFACTS_BOUND_SOURCE_REVISION_NOT_CURRENT_CHECKOUT")
        self.assertFalse(handoff["source_revision_matches_current_checkout"])
        self.assertEqual(handoff["provider_manifest_path"], "capabilities/provider.capability.json")
        self.assertEqual(handoff["matched_fields"], ["payload"])

    def test_schema_mismatch_is_rejected(self):
        frontier, contracts = self.fixtures()
        frontier["schema"] = "unknown"
        with self.assertRaises(ValueError):
            audit_frontier_bindings(frontier, contracts)



    def _execution_edge(self, edge_kind="CONTRACT_COMPATIBILITY"):
        provider_digest = "a" * 64
        consumer_digest = "f" * 64
        provider_binding = {
            "status": "BOUND",
            "expected_sha256": provider_digest,
            "observed_sha256": provider_digest,
        }
        consumer_binding = {
            "status": "BOUND",
            "expected_sha256": consumer_digest,
            "observed_sha256": consumer_digest,
        }
        schema = "vl.dependency.v1" if edge_kind == "DECLARED_DEPENDENCY" else "vl.contract.v1"
        edge = {
            "edge_kind": edge_kind,
            "provider_identity": "provider.a",
            "provider_repository": "A",
            "provider_revision": "b" * 40,
            "provider_envelope_sha256": "c" * 64,
            "provider_manifest": {
                "repository": "Kier73/A",
                "path": "capabilities/provider.capability.json",
                "artifact_bindings": [provider_binding],
            },
            "consumer_identity": "consumer.b",
            "consumer_repository": "B",
            "consumer_revision": "d" * 40,
            "consumer_envelope_sha256": "e" * 64,
            "consumer_manifest": {
                "repository": "Kier73/B",
                "path": "capabilities/consumer.capability.json",
                "artifact_bindings": [consumer_binding],
                "verification_evidence": {
                    "cross_repository_handoffs": [{
                        "evidence_id": "handoff-test-1",
                        "evidence_status": "verified",
                        "edge_kind": edge_kind,
                        "provider_identity": "provider.a",
                        "provider_repository": "Kier73/A",
                        "provider_revision": "b" * 40,
                        "provider_artifact_sha256": provider_digest,
                        "consumer_identity": "consumer.b",
                        "consumer_repository": "Kier73/B",
                        "consumer_revision": "d" * 40,
                        "consumer_artifact_sha256": consumer_digest,
                        "schema": schema,
                        "matched_fields": ["payload"],
                        "preserved_invariants": ["zero_float"],
                        "workflow_run_id": 12345,
                        "workflow_run_repository": "Kier73/B",
                        "workflow_run_url": "https://github.com/Kier73/B/actions/runs/12345",
                        "workflow_run_conclusion": "success",
                        "test_suite": "tests/test_bridge.py",
                        "test_case": "test_provider_to_consumer",
                    }],
                },
            },
            "schema": schema,
            "matched_fields": [] if edge_kind == "DECLARED_DEPENDENCY" else ["payload"],
            "preserved_invariants": [] if edge_kind == "DECLARED_DEPENDENCY" else ["zero_float"],
        }
        return edge

    def test_exact_pinned_artifact_and_successful_ci_receipt_promote_handoff(self):
        frontier, contracts = self.fixtures()
        contracts["edges"] = [self._execution_edge()]
        result = audit_frontier_bindings(frontier, contracts)
        handoff = result["candidate_handoffs"][0]
        self.assertTrue(handoff["execution_verified"])
        self.assertEqual(handoff["status"], "EXECUTION_VERIFIED_PINNED_ARTIFACTS")
        self.assertEqual(handoff["provider_repository"], "Kier73/A")
        self.assertEqual(handoff["consumer_repository"], "Kier73/B")
        self.assertEqual(handoff["execution_evidence"]["workflow_run_id"], 12345)
        self.assertEqual(result["execution_verified_handoff_count"], 1)

    def test_execution_evidence_fails_closed_on_artifact_or_run_mismatch(self):
        frontier, contracts = self.fixtures()
        edge = self._execution_edge()
        record = edge["consumer_manifest"]["verification_evidence"]["cross_repository_handoffs"][0]
        record["provider_artifact_sha256"] = "0" * 64
        contracts["edges"] = [edge]
        result = audit_frontier_bindings(frontier, contracts)
        self.assertFalse(result["candidate_handoffs"][0]["execution_verified"])

        record["provider_artifact_sha256"] = "a" * 64
        record["workflow_run_conclusion"] = "failure"
        result = audit_frontier_bindings(frontier, contracts)
        self.assertFalse(result["candidate_handoffs"][0]["execution_verified"])

    def test_declared_dependency_edges_are_joined_and_can_be_verified(self):
        frontier, contracts = self.fixtures()
        contracts["edges"] = []
        contracts["dependency_edges"] = [self._execution_edge("DECLARED_DEPENDENCY")]
        result = audit_frontier_bindings(frontier, contracts)
        self.assertEqual(result["declared_dependency_count"], 1)
        self.assertEqual(result["candidate_handoff_count"], 1)
        self.assertTrue(result["candidate_handoffs"][0]["execution_verified"])
        self.assertEqual(result["candidate_handoffs"][0]["edge_kind"], "DECLARED_DEPENDENCY")

if __name__ == "__main__":
    unittest.main()
