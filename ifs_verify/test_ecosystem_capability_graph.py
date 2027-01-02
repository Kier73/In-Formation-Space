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

    def test_contract_scan_failure_blocks_promotion_without_corrupting_strict_status(self) -> None:
        graph = {
            "schema": "ifs.capability-compatibility-graph.v1",
            "node_count": 0,
            "edge_count": 0,
            "nodes": [],
            "edges": [],
            "unresolved_dependencies": [],
            "unresolved_dependency_count": 0,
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
                "scan_failures": [{"repository": "Kier73/example", "reason": "checkout unavailable"}],
                "artifact_binding_counts": {},
            },
        )
        self.assertTrue(snapshot["strict_discovery"]["passed"])
        self.assertEqual(snapshot["metrics"]["contract_scan_failure_count"], 1)
        self.assertFalse(snapshot["metrics"]["exit_gate_passed"])
        self.assertFalse(snapshot["commit_eligible"])
        self.assertIn("CONTRACT_SCAN_INCOMPLETE", snapshot["regression_reasons"])

    def test_complete_contract_scan_does_not_add_an_extra_promotion_blocker(self) -> None:
        graph = {
            "schema": "ifs.capability-compatibility-graph.v1",
            "node_count": 0,
            "edge_count": 0,
            "nodes": [],
            "edges": [],
            "unresolved_dependencies": [],
            "unresolved_dependency_count": 0,
        }
        snapshot = build_snapshot(
            graph=graph,
            rejected=[],
            strict_error=None,
            dependency_error=None,
            missing_repositories=[],
            previous=None,
            trigger={"event": "test"},
            contract_graph={"scan_failures": [], "artifact_binding_counts": {}},
        )
        self.assertTrue(snapshot["strict_discovery"]["passed"])
        self.assertTrue(snapshot["metrics"]["exit_gate_passed"])
        self.assertTrue(snapshot["commit_eligible"])

    def test_lifted_max_hops_enumerates_deep_acyclic_pipelines(self) -> None:
        from ifs_verify.ecosystem_capability_graph import enumerate_multi_hop_pipelines

        # 7-node chain (6 hops): exceeds default MAX_PIPELINE_HOPS = 4
        nodes = [{"node_id": f"cap.n{i}@1.0.0"} for i in range(7)]
        edges = [
            {"src": f"cap.n{i}@1.0.0", "dst": f"cap.n{i+1}@1.0.0", "edge_kind": "contract_compatible", "schema": "s"}
            for i in range(6)
        ]
        graph = {"nodes": nodes, "edges": edges}
        bounded = enumerate_multi_hop_pipelines(graph)
        unbounded = enumerate_multi_hop_pipelines(graph, max_hops=None, max_pipelines=None)
        self.assertEqual(max(len(p) - 1 for p in bounded), 4)
        self.assertEqual(max(len(p) - 1 for p in unbounded), 6)
        self.assertGreater(len(unbounded), len(bounded))


if __name__ == "__main__":
    unittest.main()
