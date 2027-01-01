"""Verified intake adapter for the Intelligent Emulation Cell-0 public surface.

This adapter preserves Cell-0's native descriptor dialect. It does not fabricate
vl.capability-envelope.v1 records or grant execution authority. It verifies the
published digest graph, then projects catalog and architecture entries as
source-pinned interop candidates for downstream contract matching.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

SCHEMA = "vl.cell-surface-interop-candidates.v1"
AGENT_SCHEMA = "intelligent_emulation.cell_surface.agent_card.v1"
MCP_SCHEMA = "intelligent_emulation.cell_surface.mcp_card.v1"
PROOF_SCHEMA = "intelligent_emulation.cell_surface.proof_index.v1"
ARTIFACT_SCHEMA = "intelligent_emulation.cell_surface.artifact_index.v1"
ATLAS_SCHEMA = "intelligent_emulation.system_capability_atlas.v1"
ARCHITECTURE_SCHEMA = "intelligent_emulation.agent_continuity_architecture.v1"
FEED_SCHEMA = "intelligent_emulation.cell_surface.feed.v1"
CELLS_SCHEMA = "intelligent_emulation.cell_surface.cells.v1"
SUMMARY_SCHEMA = "intelligent_emulation.cell_surface.v1"


class CellSurfaceError(ValueError):
    """Raised when the Cell-0 public surface is incomplete or inconsistent."""


def canonical_json(value: Any) -> str:
    """Match Cell-0's canonical JSON representation exactly."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=repr)


def digest_payload(value: Any, *, size: int = 32) -> str:
    """Match Cell-0's BLAKE2b descriptor digest width."""
    return hashlib.blake2b(canonical_json(value).encode("utf-8"), digest_size=size).hexdigest()


def _read(root: Path, relative: str) -> dict[str, Any]:
    path = root / relative
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CellSurfaceError(f"cannot read public descriptor {relative}: {exc}") from exc
    if not isinstance(value, dict):
        raise CellSurfaceError(f"public descriptor {relative} must be a JSON object")
    return value


def _verify_digest(document: Mapping[str, Any], field: str, *, size: int = 32) -> str:
    claimed = document.get(field)
    if not isinstance(claimed, str) or len(claimed) != size * 2:
        raise CellSurfaceError(f"{field} must be a {size * 2}-character digest")
    payload = {key: value for key, value in document.items() if key != field}
    actual = digest_payload(payload, size=size)
    if actual != claimed:
        raise CellSurfaceError(f"{field} mismatch: claimed {claimed}, computed {actual}")
    return actual


def _require_schema(document: Mapping[str, Any], expected: str, label: str) -> None:
    if document.get("schema") != expected:
        raise CellSurfaceError(f"{label} schema mismatch: expected {expected!r}")


def _verify_atlas_digest(atlas: Mapping[str, Any]) -> str:
    runtime = atlas.get("runtime_capabilities")
    source_surfaces = atlas.get("source_surfaces")
    subsystems = atlas.get("subsystems")
    scan_summary = atlas.get("scan_summary")
    if not isinstance(runtime, Mapping) or not isinstance(source_surfaces, list):
        raise CellSurfaceError("capability atlas runtime/source-surface collections are malformed")
    if not isinstance(subsystems, list) or not isinstance(scan_summary, Mapping):
        raise CellSurfaceError("capability atlas subsystem/scan summary is malformed")
    capabilities = runtime.get("capabilities")
    if not isinstance(capabilities, list):
        raise CellSurfaceError("runtime capability atlas must contain a capabilities list")
    runtime_digest = digest_payload(capabilities, size=32)
    if runtime.get("capability_basis_digest") != runtime_digest:
        raise CellSurfaceError("runtime capability basis digest mismatch")
    source_digests = []
    for row in source_surfaces:
        if not isinstance(row, Mapping):
            raise CellSurfaceError("capability atlas source-surface row is malformed")
        source_digests.append(row.get("file_digest", ""))
    basis = {
        "schema": atlas.get("schema"),
        "generated_at": atlas.get("generated_at"),
        "public_safe": atlas.get("public_safe"),
        "scan_summary": scan_summary,
        "subsystems": subsystems,
        "runtime_capability_digest": runtime_digest,
        "source_surface_digests": source_digests,
    }
    actual = digest_payload(basis, size=32)
    claimed = atlas.get("atlas_digest")
    if claimed != actual:
        raise CellSurfaceError(f"atlas_digest mismatch: claimed {claimed}, computed {actual}")
    return actual


def _summary_payload(summary: Mapping[str, Any]) -> dict[str, Any]:
    fields = (
        "schema", "generated_at", "agent_descriptor_digest", "mcp_descriptor_digest",
        "proof_index_digest", "artifact_index_digest", "capability_atlas_digest",
        "agent_continuity_architecture_digest", "feed_digest", "cells_graph_digest",
        "public_refs", "proof_count", "artifact_count", "source_surface_count",
        "runtime_capability_count",
    )
    missing = [field for field in fields if field not in summary]
    if missing:
        raise CellSurfaceError(f"summary missing digest-bound fields: {missing}")
    return {field: summary[field] for field in fields}


def validate_cell_surface(root: Path, *, source_repository: str, source_revision: str) -> dict[str, Any]:
    """Verify Cell-0's digest-linked public descriptors and emit non-authoritative candidates."""
    root = root.resolve()
    agent = _read(root, ".well-known/agent.json")
    mcp = _read(root, ".well-known/mcp.json")
    proofs = _read(root, "proofs/index.json")
    artifacts = _read(root, "artifacts/index.json")
    atlas = _read(root, "system/capability_atlas.json")
    architecture = _read(root, "system/agent_continuity_architecture.json")
    feed = _read(root, "feed.json")
    cells = _read(root, "cells.json")
    summary = _read(root, "cell_surface_summary.json")

    _require_schema(agent, AGENT_SCHEMA, "agent card")
    _require_schema(mcp, MCP_SCHEMA, "MCP card")
    _require_schema(proofs, PROOF_SCHEMA, "proof index")
    _require_schema(artifacts, ARTIFACT_SCHEMA, "artifact index")
    _require_schema(atlas, ATLAS_SCHEMA, "capability atlas")
    _require_schema(architecture, ARCHITECTURE_SCHEMA, "continuity architecture")
    _require_schema(feed, FEED_SCHEMA, "feed")
    _require_schema(cells, CELLS_SCHEMA, "cells graph")
    _require_schema(summary, SUMMARY_SCHEMA, "surface summary")

    digests = {
        "agent_descriptor_digest": _verify_digest(agent, "descriptor_digest"),
        "mcp_descriptor_digest": _verify_digest(mcp, "descriptor_digest"),
        "proof_index_digest": _verify_digest(proofs, "index_digest"),
        "artifact_index_digest": _verify_digest(artifacts, "index_digest"),
        "capability_atlas_digest": _verify_atlas_digest(atlas),
        "agent_continuity_architecture_digest": _verify_digest(architecture, "architecture_digest"),
        "feed_digest": _verify_digest(feed, "feed_digest"),
        "cells_graph_digest": _verify_digest(cells, "graph_digest"),
    }
    if digest_payload(_summary_payload(summary), size=32) != summary.get("surface_digest"):
        raise CellSurfaceError("surface_digest mismatch")
    if mcp.get("cell_id") != agent.get("cell_id"):
        raise CellSurfaceError("MCP card cell_id does not match agent card")

    expected_refs = {
        "agent_descriptor_digest": agent.get("descriptor_digest"),
        "mcp_descriptor_digest": mcp.get("descriptor_digest"),
        "proof_index_digest": proofs.get("index_digest"),
        "artifact_index_digest": artifacts.get("index_digest"),
        "capability_atlas_digest": atlas.get("atlas_digest"),
        "agent_continuity_architecture_digest": architecture.get("architecture_digest"),
        "feed_digest": feed.get("feed_digest"),
        "cells_graph_digest": cells.get("graph_digest"),
    }
    for key, value in expected_refs.items():
        if summary.get(key) != value:
            raise CellSurfaceError(f"summary cross-reference mismatch for {key}")

    proof_policy = agent.get("proof_policy", {})
    if not isinstance(proof_policy, Mapping):
        raise CellSurfaceError("agent proof_policy must be an object")
    for key in ("proof_index_digest", "artifact_index_digest", "capability_atlas_digest", "agent_continuity_architecture_digest"):
        if proof_policy.get(key) != expected_refs[key]:
            raise CellSurfaceError(f"agent proof_policy cross-reference mismatch for {key}")

    feed_events = feed.get("events")
    if not isinstance(feed_events, list):
        raise CellSurfaceError("feed events must be a list")
    observed_events: dict[str, list[Mapping[str, Any]]] = {}
    for index, event in enumerate(feed_events):
        if not isinstance(event, Mapping):
            raise CellSurfaceError(f"feed event {index} must be an object")
        _verify_digest(event, "event_digest", size=16)
        event_type = event.get("type")
        if isinstance(event_type, str):
            observed_events.setdefault(event_type, []).append(event)
    expected_events = {
        "cell_descriptor_generated": {
            "cell_id": agent.get("cell_id"),
            "descriptor_digest": agent.get("descriptor_digest"),
        },
        "proof_index_generated": {
            "index_digest": proofs.get("index_digest"),
            "proof_count": proofs.get("proof_count"),
        },
        "artifact_index_generated": {
            "index_digest": artifacts.get("index_digest"),
            "artifact_count": artifacts.get("artifact_count"),
        },
        "capability_atlas_generated": {
            "atlas_digest": atlas.get("atlas_digest"),
            "source_surface_count": atlas.get("source_surface_count"),
        },
        "agent_continuity_architecture_generated": {
            "architecture_digest": architecture.get("architecture_digest"),
            "node_count": architecture.get("node_count"),
            "edge_count": architecture.get("edge_count"),
        },
    }
    for event_type, expected_payload in expected_events.items():
        matches = observed_events.get(event_type, [])
        if len(matches) != 1 or matches[0].get("payload") != expected_payload:
            raise CellSurfaceError(f"feed event does not bind current descriptor: {event_type}")

    cell_edges = cells.get("edges")
    if not isinstance(cell_edges, list):
        raise CellSurfaceError("cells graph edges must be a list")
    architecture_links = []
    for edge in cell_edges:
        if not isinstance(edge, Mapping):
            raise CellSurfaceError("cells graph edge must be an object")
        if edge.get("to") == "agent_continuity_architecture":
            architecture_links.append(edge)
    if len(architecture_links) != 1 or architecture_links[0].get("descriptor_digest") != architecture.get("architecture_digest"):
        raise CellSurfaceError("cells graph does not uniquely bind the current continuity architecture")

    runtime = atlas.get("runtime_capabilities")
    if not isinstance(runtime, Mapping):
        raise CellSurfaceError("runtime capability atlas must contain a runtime_capabilities object")
    capabilities = runtime.get("capabilities")
    artifact_rows = artifacts.get("artifacts")
    proof_rows = proofs.get("proofs")
    if not isinstance(capabilities, list):
        raise CellSurfaceError("runtime capability atlas must contain a capabilities list")
    if not isinstance(artifact_rows, list) or not isinstance(proof_rows, list):
        raise CellSurfaceError("artifact and proof collections must be lists")
    if int(runtime.get("capability_count", len(capabilities))) != len(capabilities):
        raise CellSurfaceError("runtime capability count does not match capability rows")
    if int(artifacts.get("artifact_count", -1)) != len(artifact_rows):
        raise CellSurfaceError("artifact_count does not match artifact rows")
    if int(proofs.get("proof_count", -1)) != len(proof_rows):
        raise CellSurfaceError("proof_count does not match proof rows")
    if int(atlas.get("source_surface_count", -1)) != len(atlas.get("source_surfaces", [])):
        raise CellSurfaceError("source_surface_count does not match source-surface rows")
    if int(summary.get("source_surface_count", -1)) != int(atlas.get("source_surface_count", -2)):
        raise CellSurfaceError("summary source_surface_count does not match atlas")
    if int(summary.get("runtime_capability_count", -1)) != len(capabilities):
        raise CellSurfaceError("summary runtime_capability_count does not match atlas")
    if int(summary.get("artifact_count", -1)) != len(artifact_rows):
        raise CellSurfaceError("summary artifact_count does not match artifact index")
    if int(summary.get("proof_count", -1)) != len(proof_rows):
        raise CellSurfaceError("summary proof_count does not match proof index")
    architecture_edges = architecture.get("edges")
    if not isinstance(architecture_edges, list) or int(architecture.get("edge_count", -1)) != len(architecture_edges):
        raise CellSurfaceError("architecture edge_count does not match architecture edges")

    capability_candidates = []
    for row in capabilities:
        if not isinstance(row, Mapping) or not isinstance(row.get("capability_id"), str):
            raise CellSurfaceError("runtime capability row is malformed")
        for field in ("input_keys", "proof_keys", "tags"):
            values = row.get(field, [])
            if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
                raise CellSurfaceError(f"runtime capability {row['capability_id']} has invalid {field}")
        payload = {
            "source_repository": source_repository,
            "source_revision": source_revision,
            "cell_id": agent.get("cell_id"),
            "capability_id": row["capability_id"],
            "subsystem": row.get("subsystem"),
            "input_keys": sorted(row.get("input_keys", [])),
            "proof_keys": sorted(row.get("proof_keys", [])),
            "tags": sorted(row.get("tags", [])),
            "purpose_digest": row.get("purpose_digest"),
            "atlas_digest": atlas.get("atlas_digest"),
        }
        capability_candidates.append({
            **payload,
            "candidate_digest": digest_payload(payload),
            "state": "SURFACE_DECLARED_CANDIDATE",
            "execution_verified": False,
            "contract_admission": "NOT_ESTABLISHED_BY_CELL_SURFACE",
        })

    relations = []
    for edge in architecture.get("edges", []):
        if not isinstance(edge, Mapping):
            raise CellSurfaceError("continuity architecture edge is malformed")
        payload = {
            "source_repository": source_repository,
            "source_revision": source_revision,
            "architecture_digest": architecture.get("architecture_digest"),
            "from": edge.get("from"),
            "relation": edge.get("relation"),
            "to": edge.get("to"),
            "claim_class": edge.get("claim_class"),
            "governing_math": edge.get("governing_math"),
            "proof_gate": edge.get("proof_gate"),
            "edge_digest": edge.get("edge_digest"),
        }
        relations.append({
            **payload,
            "candidate_digest": digest_payload(payload),
            "state": "ARCHITECTURE_RELATION_CANDIDATE",
            "execution_verified": False,
        })

    result: dict[str, Any] = {
        "schema": SCHEMA,
        "source": {
            "repository": source_repository,
            "revision": source_revision,
            "cell_id": agent.get("cell_id"),
            "agent_name": agent.get("name"),
            "surface_generated_at": summary.get("generated_at"),
        },
        "source_digests": digests,
        "counts": {
            "runtime_capabilities": len(capability_candidates),
            "architecture_relations": len(relations),
            "public_artifacts": len(artifacts.get("artifacts", [])),
            "proof_rows": len(proofs.get("proofs", [])),
            "source_surfaces": summary.get("source_surface_count"),
        },
        "capability_candidates": capability_candidates,
        "architecture_relation_candidates": relations,
        "artifact_rows": artifact_rows,
        "proof_rows": proof_rows,
        "admission_boundary": {
            "native_cell_surface_digests_verified": True,
            "vl_capability_envelope_exported": False,
            "typed_contract_compatibility_established": False,
            "execution_receipts_created": False,
            "candidate_rows_are_authority": False,
        },
    }
    result["snapshot_digest"] = digest_payload(result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--surface-root", type=Path, required=True)
    parser.add_argument("--source-repository", required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = validate_cell_surface(
        args.surface_root,
        source_repository=args.source_repository,
        source_revision=args.source_revision,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"counts": result["counts"], "snapshot_digest": result["snapshot_digest"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
