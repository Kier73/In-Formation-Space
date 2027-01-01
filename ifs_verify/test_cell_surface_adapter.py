import tempfile
import unittest
from pathlib import Path

from ifs_verify.cell_surface_adapter import (
    CellSurfaceError,
    digest_payload,
    validate_cell_surface,
)


def write_json(root: Path, path: str, value: dict) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(__import__("json").dumps(value, sort_keys=True), encoding="utf-8")


def sealed(payload: dict, field: str, *, size: int = 32) -> dict:
    return {**payload, field: digest_payload(payload, size=size)}


def fixture(root: Path) -> None:
    agent = sealed({
        "schema": "intelligent_emulation.cell_surface.agent_card.v1",
        "cell_id": "cell0_test",
        "name": "Cell-0 test",
        "proof_policy": {
            "proof_index_digest": "proof-digest",
            "artifact_index_digest": "artifact-digest",
            "capability_atlas_digest": "atlas-digest",
            "agent_continuity_architecture_digest": "architecture-digest",
        },
    }, "descriptor_digest")
    mcp = sealed({
        "schema": "intelligent_emulation.cell_surface.mcp_card.v1",
        "cell_id": "cell0_test",
    }, "descriptor_digest")
    proofs = sealed({
        "schema": "intelligent_emulation.cell_surface.proof_index.v1",
        "proof_count": 1,
        "proofs": [{"claim_class": "exact_verified", "proof_id": "proof-1"}],
    }, "index_digest")
    artifacts = sealed({
        "schema": "intelligent_emulation.cell_surface.artifact_index.v1",
        "artifact_count": 1,
        "artifacts": [{"claim_class": "proof_bearing_artifact", "artifact_id": "artifact-1"}],
    }, "index_digest")
    capability_rows = [{
        "capability_id": "compute.byte_task_runtime",
        "subsystem": "runtime",
        "input_keys": ["payload"],
        "proof_keys": ["proof"],
        "tags": ["byte", "proof"],
        "purpose_digest": "purpose-1",
    }]
    source_rows = [{"source_ref": "src/runtime.py", "file_digest": "source-digest-1"}]
    atlas_payload = {
        "schema": "intelligent_emulation.system_capability_atlas.v1",
        "generated_at": "2026-12-31T00:00:00Z",
        "public_safe": True,
        "scan_summary": {"file_count": 1, "indexed_file_count": 1},
        "subsystems": [],
        "runtime_capabilities": {
            "status": "ok",
            "capability_count": 1,
            "capabilities": capability_rows,
            "capability_basis_digest": digest_payload(capability_rows),
        },
        "source_surfaces": source_rows,
        "source_surface_count": 1,
    }
    atlas_basis = {
        "schema": atlas_payload["schema"],
        "generated_at": atlas_payload["generated_at"],
        "public_safe": atlas_payload["public_safe"],
        "scan_summary": atlas_payload["scan_summary"],
        "subsystems": atlas_payload["subsystems"],
        "runtime_capability_digest": atlas_payload["runtime_capabilities"]["capability_basis_digest"],
        "source_surface_digests": ["source-digest-1"],
    }
    atlas = {**atlas_payload, "atlas_digest": digest_payload(atlas_basis)}
    architecture_payload = {
        "schema": "intelligent_emulation.agent_continuity_architecture.v1",
        "node_count": 2,
        "edge_count": 1,
        "edges": [{
            "from": "runtime",
            "relation": "publishes",
            "to": "cell0",
            "claim_class": "implemented_projection",
            "governing_math": "digest-bound projection",
            "proof_gate": "verify receipt",
            "edge_digest": "edge-1",
        }],
    }
    architecture = sealed(architecture_payload, "architecture_digest")
    event_payloads = [
        ("cell_descriptor_generated", {"cell_id": "cell0_test", "descriptor_digest": agent["descriptor_digest"]}),
        ("proof_index_generated", {"index_digest": proofs["index_digest"], "proof_count": 1}),
        ("artifact_index_generated", {"index_digest": artifacts["index_digest"], "artifact_count": 1}),
        ("capability_atlas_generated", {"atlas_digest": atlas["atlas_digest"], "source_surface_count": 1}),
        ("agent_continuity_architecture_generated", {
            "architecture_digest": architecture["architecture_digest"],
            "node_count": 2,
            "edge_count": 1,
        }),
    ]
    feed_events = [
        sealed({"type": event_type, "created_at": "2026-12-31T00:00:00Z", "payload": payload}, "event_digest", size=16)
        for event_type, payload in event_payloads
    ]
    feed = sealed({
        "schema": "intelligent_emulation.cell_surface.feed.v1",
        "generated_at": "2026-12-31T00:00:00Z",
        "events": feed_events,
    }, "feed_digest")
    cells = sealed({
        "schema": "intelligent_emulation.cell_surface.cells.v1",
        "generated_at": "2026-12-31T00:00:00Z",
        "cells": [],
        "edges": [{
            "from": "cell0_test",
            "to": "agent_continuity_architecture",
            "relation": "publishes",
            "descriptor_digest": architecture["architecture_digest"],
        }],
    }, "graph_digest")
    summary_payload = {
        "schema": "intelligent_emulation.cell_surface.v1",
        "generated_at": "2026-12-31T00:00:00Z",
        "agent_descriptor_digest": agent["descriptor_digest"],
        "mcp_descriptor_digest": mcp["descriptor_digest"],
        "proof_index_digest": proofs["index_digest"],
        "artifact_index_digest": artifacts["index_digest"],
        "capability_atlas_digest": atlas["atlas_digest"],
        "agent_continuity_architecture_digest": architecture["architecture_digest"],
        "feed_digest": feed["feed_digest"],
        "cells_graph_digest": cells["graph_digest"],
        "public_refs": {},
        "proof_count": 1,
        "artifact_count": 1,
        "source_surface_count": 1,
        "runtime_capability_count": 1,
    }
    agent["proof_policy"] = {
        "proof_index_digest": proofs["index_digest"],
        "artifact_index_digest": artifacts["index_digest"],
        "capability_atlas_digest": atlas["atlas_digest"],
        "agent_continuity_architecture_digest": architecture["architecture_digest"],
    }
    agent = sealed({key: value for key, value in agent.items() if key != "descriptor_digest"}, "descriptor_digest")
    feed_events[0]["payload"]["descriptor_digest"] = agent["descriptor_digest"]
    feed_events[0] = sealed(
        {key: value for key, value in feed_events[0].items() if key != "event_digest"},
        "event_digest",
        size=16,
    )
    feed_payload = {key: value for key, value in feed.items() if key != "feed_digest"}
    feed_payload["events"] = feed_events
    feed = sealed(feed_payload, "feed_digest")
    summary_payload["agent_descriptor_digest"] = agent["descriptor_digest"]
    summary_payload["feed_digest"] = feed["feed_digest"]
    summary = {**summary_payload, "surface_digest": digest_payload(summary_payload)}

    for path, value in (
        (".well-known/agent.json", agent),
        (".well-known/mcp.json", mcp),
        ("proofs/index.json", proofs),
        ("artifacts/index.json", artifacts),
        ("system/capability_atlas.json", atlas),
        ("system/agent_continuity_architecture.json", architecture),
        ("feed.json", feed),
        ("cells.json", cells),
        ("cell_surface_summary.json", summary),
    ):
        write_json(root, path, value)


class CellSurfaceAdapterTests(unittest.TestCase):
    def test_valid_surface_projects_candidates_without_exporting_native_envelopes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture(root)
            result = validate_cell_surface(
                root,
                source_repository="Kier73/Intelligent-Emulation",
                source_revision="a" * 40,
            )
        self.assertEqual(result["counts"]["runtime_capabilities"], 1)
        self.assertEqual(result["counts"]["architecture_relations"], 1)
        self.assertEqual(result["capability_candidates"][0]["state"], "SURFACE_DECLARED_CANDIDATE")
        self.assertFalse(result["capability_candidates"][0]["execution_verified"])
        self.assertFalse(result["admission_boundary"]["vl_capability_envelope_exported"])
        self.assertEqual(result["architecture_relation_candidates"][0]["claim_class"], "implemented_projection")

    def test_tampered_atlas_is_refused_before_candidate_projection(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture(root)
            path = root / "system/capability_atlas.json"
            import json
            atlas = json.loads(path.read_text(encoding="utf-8"))
            atlas["source_surfaces"][0]["file_digest"] = "tampered.digest"
            path.write_text(json.dumps(atlas), encoding="utf-8")
            with self.assertRaisesRegex(CellSurfaceError, "atlas_digest mismatch"):
                validate_cell_surface(
                    root,
                    source_repository="Kier73/Intelligent-Emulation",
                    source_revision="a" * 40,
                )

    def test_feed_event_with_valid_digest_but_stale_descriptor_reference_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture(root)
            import json
            feed_path = root / "feed.json"
            feed = json.loads(feed_path.read_text(encoding="utf-8"))
            event = feed["events"][0]
            event["payload"]["descriptor_digest"] = "stale"
            payload = {key: value for key, value in event.items() if key != "event_digest"}
            event["event_digest"] = digest_payload(payload, size=16)
            feed_payload = {key: value for key, value in feed.items() if key != "feed_digest"}
            feed["feed_digest"] = digest_payload(feed_payload)
            feed_path.write_text(json.dumps(feed), encoding="utf-8")
            summary_path = root / "cell_surface_summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["feed_digest"] = feed["feed_digest"]
            summary_payload = {key: value for key, value in summary.items() if key != "surface_digest"}
            summary["surface_digest"] = digest_payload(summary_payload)
            summary_path.write_text(json.dumps(summary), encoding="utf-8")
            with self.assertRaisesRegex(CellSurfaceError, "feed event does not bind current descriptor"):
                validate_cell_surface(
                    root,
                    source_repository="Kier73/Intelligent-Emulation",
                    source_revision="a" * 40,
                )

    def test_agent_cross_reference_mismatch_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture(root)
            path = root / ".well-known/agent.json"
            import json
            agent = json.loads(path.read_text(encoding="utf-8"))
            agent["proof_policy"]["artifact_index_digest"] = "wrong"
            payload = {key: value for key, value in agent.items() if key != "descriptor_digest"}
            agent["descriptor_digest"] = digest_payload(payload)
            path.write_text(json.dumps(agent), encoding="utf-8")
            feed_path = root / "feed.json"
            feed = json.loads(feed_path.read_text(encoding="utf-8"))
            feed_event = feed["events"][0]
            feed_event["payload"]["descriptor_digest"] = agent["descriptor_digest"]
            event_payload = {key: value for key, value in feed_event.items() if key != "event_digest"}
            feed_event["event_digest"] = digest_payload(event_payload, size=16)
            feed_payload = {key: value for key, value in feed.items() if key != "feed_digest"}
            feed["feed_digest"] = digest_payload(feed_payload)
            feed_path.write_text(json.dumps(feed), encoding="utf-8")
            summary_path = root / "cell_surface_summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["agent_descriptor_digest"] = agent["descriptor_digest"]
            summary["feed_digest"] = feed["feed_digest"]
            summary_payload = {key: value for key, value in summary.items() if key != "surface_digest"}
            summary["surface_digest"] = digest_payload(summary_payload)
            summary_path.write_text(json.dumps(summary), encoding="utf-8")
            with self.assertRaisesRegex(CellSurfaceError, "proof_policy cross-reference mismatch"):
                validate_cell_surface(
                    root,
                    source_repository="Kier73/Intelligent-Emulation",
                    source_revision="a" * 40,
                )


if __name__ == "__main__":
    unittest.main()
