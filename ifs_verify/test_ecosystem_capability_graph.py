"""Tests for non-promotable but observable ecosystem graph states."""
from __future__ import annotations

import unittest

from ifs_verify.ecosystem_capability_graph import build_snapshot


class EcosystemGraphAdmissionTests(unittest.TestCase):
    def test_unresolved_dependency_is_reported_and_blocks_promotion(self) -> None:
        graph = {
            "schema": "ifs.capability-compatibility-graph.v1",
            "node_count": 0,
            "edge_count": 0,
            "nodes": [],
            "edges": [],
            "unresolved_dependencies": [
                {"capability": "vgi.proof-ground", "dependency": "ecpu.byzantine-dag-fabric"}
            ],
            "unresolved_dependency_count": 1,
        }
        snapshot = build_snapshot(
            graph=graph,
            rejected=[],
            strict_error=None,
            dependency_error=None,
            missing_repositories=[],
            previous=None,
            trigger={"event": "test"},
            contract_graph={
                "artifact_bindings": [
                    {
                        "source_repository_checkout_resolved": True,
                        "revision_matches_checkout": False,
                    }
                ]
            },
        )
        self.assertEqual(snapshot["metrics"]["unresolved_dependency_count"], 1)
        self.assertEqual(snapshot["metrics"]["source_revision_mismatch_count"], 1)
        self.assertFalse(snapshot["strict_discovery"]["passed"])
        self.assertFalse(snapshot["commit_eligible"])
        self.assertIn("UNRESOLVED_DEPENDENCIES", snapshot["regression_reasons"])


if __name__ == "__main__":
    unittest.main()
