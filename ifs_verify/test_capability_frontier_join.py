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

    def test_schema_mismatch_is_rejected(self):
        frontier, contracts = self.fixtures()
        frontier["schema"] = "unknown"
        with self.assertRaises(ValueError):
            audit_frontier_bindings(frontier, contracts)


if __name__ == "__main__":
    unittest.main()
