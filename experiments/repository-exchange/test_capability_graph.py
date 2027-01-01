import json
import tempfile
import unittest
from pathlib import Path

from ifs_verify.ecosystem_capability_graph import (
    _capability_roots,
    _contract_scan_roots,
    _manifest_artifact_paths,
    build_snapshot,
    enumerate_multi_hop_pipelines,
    weakly_connected_components,
)


def graph(node_count, edges):
    nodes = [{"node_id": f"cap-{index}@1.0.0"} for index in range(node_count)]
    return {
        "schema": "ifs.capability-compatibility-graph.v1",
        "node_count": node_count,
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": [
            {"src": f"cap-{source}@1.0.0", "dst": f"cap-{target}@1.0.0",
             "edge_kind": "contract_compatible", "schema": "vl.contract.v1"}
            for source, target in edges
        ],
        "graph_digest": "a" * 64,
    }


class EcosystemCapabilityGraphTests(unittest.TestCase):
    def test_nested_capability_roots_and_artifact_paths_are_discovered(self):
        with tempfile.TemporaryDirectory() as temporary:
            repository_root = Path(temporary)
            capability_root = repository_root / "The Virtual Layer"
            capability_dir = capability_root / "capabilities"
            capability_dir.mkdir(parents=True)
            manifest = {
                "executable_artifacts": [
                    {"path": "python/vl/capability_protocol.py"}
                ]
            }
            (capability_dir / "nested.capability.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )
            self.assertEqual(_capability_roots(repository_root), [capability_root.resolve()])
            self.assertEqual(
                _manifest_artifact_paths(repository_root),
                ["The Virtual Layer/python/vl/capability_protocol.py"],
            )

    def test_weak_components_are_computed_as_undirected_connectivity(self):
        current = graph(5, [(0, 1), (1, 2), (3, 4)])
        components = weakly_connected_components(current)
        self.assertEqual([len(component) for component in components], [3, 2])

    def test_multi_hop_pipeline_enumeration_is_directed_and_acyclic(self):
        current = graph(4, [(0, 1), (1, 2), (2, 3), (0, 3)])
        paths = enumerate_multi_hop_pipelines(current)
        self.assertIn(
            ["cap-0@1.0.0", "cap-1@1.0.0", "cap-2@1.0.0"],
            paths,
        )
        self.assertTrue(all(len(path) == len(set(path)) for path in paths))

    def test_evidence_complete_small_disconnected_graph_is_eligible(self):
        current = graph(3, [])
        snapshot = build_snapshot(
            graph=current,
            rejected=[],
            strict_error=None,
            dependency_error=None,
            missing_repositories=[],
            previous=None,
            trigger={"event": "unit-test"},
        )
        self.assertTrue(snapshot["metrics"]["exit_gate_passed"])
        self.assertTrue(snapshot["commit_eligible"])
        self.assertFalse(snapshot["candidate_regression_refused"])
        self.assertEqual(snapshot["metrics"]["largest_wcc_ratio_ppm"], 333_333)

    def test_valid_topology_replacement_is_eligible_without_monotone_growth(self):
        current = graph(3, [])
        previous = {
            "metrics": {
                "capability_count": 3,
                "edge_count": 1,
                "largest_wcc_ratio_ppm": 666_666,
                "quarantined_count": 0,
            },
            "graph": {"edges": []},
            "multi_hop_pipelines": [],
        }
        snapshot = build_snapshot(
            graph=current,
            rejected=[],
            strict_error=None,
            dependency_error=None,
            missing_repositories=[],
            previous=previous,
            trigger={"event": "unit-test"},
        )
        self.assertTrue(snapshot["metrics"]["exit_gate_passed"])
        self.assertTrue(snapshot["commit_eligible"])
        self.assertFalse(snapshot["metrics"]["monotone_improvement"])
        self.assertFalse(snapshot["candidate_regression_refused"])

    def test_parallel_contract_candidates_are_visible_but_never_promoted(self):
        candidate = {
            "schema": "vl.capability-contract-compatibility-graph.v1",
            "manifest_count": 2,
            "adapted_count": 2,
            "refused_count": 0,
            "candidate_edge_count": 1,
            "refused": [],
            "edges": [{
                "provider_identity": "demo.provider",
                "consumer_identity": "demo.consumer",
                "status": "CONTRACT_COMPATIBLE_ONLY",
                "execution_verified": False,
            }],
            "scan_failures": [],
            "artifact_binding_counts": {"BOUND": 2},
        }
        snapshot = build_snapshot(
            graph=graph(0, []),
            rejected=[{"path": "capabilities/source.capability.json", "reason": "canonical contract admission pending"}],
            strict_error="strict registry requires canonical contract dialect",
            dependency_error=None,
            missing_repositories=[],
            previous=None,
            trigger={"event": "unit-test"},
            contract_graph=candidate,
        )
        self.assertEqual(snapshot["metrics"]["contract_candidate_edge_count"], 1)
        self.assertEqual(snapshot["metrics"]["contract_artifact_bound_count"], 2)
        self.assertEqual(snapshot["contract_compatibility"]["edges"][0]["status"], "CONTRACT_COMPATIBLE_ONLY")
        self.assertFalse(snapshot["contract_compatibility"]["edges"][0]["execution_verified"])
        self.assertEqual(snapshot["graph"]["edge_count"], 0)
        self.assertFalse(snapshot["commit_eligible"])

    def test_contract_scan_roots_keep_nested_project_and_repository_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            peer_root = Path(temporary)
            nested = peer_root / "The-Virtual-Layer" / "The Virtual Layer"
            nested.mkdir(parents=True)
            labelled = _contract_scan_roots([Path.cwd(), nested], peer_root)
        self.assertEqual(labelled[0][0], "Kier73/In-Formation-Space")
        self.assertEqual(labelled[1][0], "Kier73/The-Virtual-Layer")
        self.assertEqual(labelled[1][1], nested.resolve())

    def test_quarantine_refuses_candidate_but_topology_delta_is_not_a_gate(self):
        current = graph(3, [(0, 1)])
        previous = {
            "metrics": {
                "capability_count": 3,
                "edge_count": 0,
                "largest_wcc_ratio_ppm": 333_333,
                "quarantined_count": 0,
            },
            "graph": {"edges": []},
            "multi_hop_pipelines": [],
        }
        snapshot = build_snapshot(
            graph=current,
            rejected=[{"path": "capabilities/bad.capability.json", "reason": "digest mismatch"}],
            strict_error="strict resolver rejected an envelope",
            dependency_error=None,
            missing_repositories=[],
            previous=previous,
            trigger={"event": "unit-test"},
        )
        self.assertFalse(snapshot["commit_eligible"])
        self.assertTrue(snapshot["candidate_regression_refused"])
        self.assertIn("CAPABILITIES_QUARANTINED", snapshot["regression_reasons"])


if __name__ == "__main__":
    unittest.main()
