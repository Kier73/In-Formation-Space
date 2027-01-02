#!/usr/bin/env python3
"""Build a strict, bounded-memory capability graph across the Kier73 peer mesh."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:
    from .capability_contract_adapter import scan_capability_manifest_roots
    from .capability_inheritance import CapabilityExchangeHub
except ImportError:
    from capability_contract_adapter import scan_capability_manifest_roots
    from capability_inheritance import CapabilityExchangeHub

REPOSITORIES = [
    "Kier73/The-Virtual-Layer",
    "Kier73/E-CPU",
    "Kier73/R-CPU",
    "Kier73/VL-K",
    "Kier73/VL-I",
    "Kier73/VL-64",
    "Kier73/Virtual-Ground-Interpreter",
    "Kier73/vDNA-Lang",
    "Kier73/VLD-Genomic-Algebra",
    "Kier73/Virtual-Layer-Observer",
    "Kier73/V.I.P",
    "Kier73/FileVisor",
    "Kier73/Structural-Vision",
    "Kier73/Algosolve",
    "Kier73/I_Star",
    "Kier73/S.A.V.C.E",
    "Kier73/In-Formation-Space",
    "Kier73/Navigable-Compute",
    "Kier73/Virtual-Layer-Dynamics",
    "Kier73/P-NP",
    "Kier73/VL-Math",
    "Kier73/temp",
    "Kier73/Intelligent-Emulation",
    "Kier73/Agent-Improv",
    "Kier73/formal-papers",
    "Kier73/math",
    "Kier73/formal-math",
    "Kier73/rea",
]
MAX_PIPELINE_HOPS = 4
MAX_PIPELINES = 256


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def digest(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def _run(command: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        check=False,
        timeout=600,
    )


def _manifest_artifact_paths(repo_root: Path) -> list[str]:
    """Return repository-relative artifact paths for root and nested capability roots."""
    paths: set[str] = set()
    for manifest_path in sorted(repo_root.rglob("*.capability.json")):
        if manifest_path.parent.name != "capabilities":
            continue
        capability_root = manifest_path.parent.parent
        prefix = capability_root.relative_to(repo_root).as_posix()
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for artifact in manifest.get("executable_artifacts", []):
            artifact_path = artifact.get("path") if isinstance(artifact, dict) else None
            if not isinstance(artifact_path, str) or not artifact_path:
                continue
            normalized = artifact_path.replace("\\", "/")
            if normalized.startswith("/") or ".." in normalized.split("/"):
                continue
            paths.add(f"{prefix}/{normalized}" if prefix != "." else normalized)
    return sorted(paths)


def _capability_roots(repo_root: Path) -> list[Path]:
    roots = {
        manifest_path.parent.parent.resolve()
        for manifest_path in repo_root.rglob("*.capability.json")
        if manifest_path.parent.name == "capabilities"
    }
    return sorted(roots)


def clone_peer_repositories(peer_root: Path) -> tuple[list[Path], list[dict[str, str]]]:
    """Sparse-clone capability manifests and only their declared artifact paths."""
    peer_root.mkdir(parents=True, exist_ok=True)
    roots: list[Path] = [Path.cwd().resolve()]
    failures: list[dict[str, str]] = []
    for repository in REPOSITORIES:
        if repository.lower() == "kier73/in-formation-space":
            continue
        name = repository.split("/", 1)[1]
        destination = peer_root / name
        clone = _run([
            "git", "clone", "--depth=1", "--filter=blob:none", "--sparse",
            f"https://github.com/{repository}.git", str(destination),
        ])
        if clone.returncode != 0:
            failures.append({"repository": repository, "reason": (clone.stderr or clone.stdout)[-1200:]})
            continue
        sparse = _run(["git", "sparse-checkout", "set", "--no-cone", "capabilities/**", "**/capabilities/**"], cwd=destination)
        if sparse.returncode != 0:
            failures.append({"repository": repository, "reason": f"sparse capabilities checkout failed: {sparse.stderr[-800:]}"})
            continue
        artifact_paths = _manifest_artifact_paths(destination)
        if artifact_paths:
            add = _run(["git", "sparse-checkout", "add", *artifact_paths], cwd=destination)
            if add.returncode != 0:
                failures.append({"repository": repository, "reason": f"sparse artifact checkout failed: {add.stderr[-800:]}"})
                continue
        roots.extend(_capability_roots(destination))
    return roots, failures


def _contract_scan_roots(roots: list[Path], peer_root: Path) -> list[tuple[str, Path]]:
    """Label capability roots for parallel, non-authoritative contract-dialect discovery."""
    peer_root = peer_root.resolve()
    working_root = Path.cwd().resolve()
    labelled: list[tuple[str, Path]] = []
    for root in roots:
        resolved = root.resolve()
        if resolved == working_root:
            repository = "Kier73/In-Formation-Space"
        else:
            try:
                relative = resolved.relative_to(peer_root)
                repository_name = relative.parts[0] if relative.parts else resolved.name
            except ValueError:
                repository_name = resolved.name
            repository = f"Kier73/{repository_name}"
        labelled.append((repository, resolved))
    return labelled


def weakly_connected_components(graph: dict[str, Any]) -> list[list[str]]:
    nodes = {node["node_id"] for node in graph.get("nodes", [])}
    adjacency = {node_id: set() for node_id in nodes}
    for edge in graph.get("edges", []):
        source, target = edge.get("src"), edge.get("dst")
        if source in adjacency and target in adjacency:
            adjacency[source].add(target)
            adjacency[target].add(source)
    components: list[list[str]] = []
    unseen = set(nodes)
    while unseen:
        start = min(unseen)
        stack = [start]
        component: set[str] = set()
        while stack:
            current = stack.pop()
            if current in component:
                continue
            component.add(current)
            unseen.discard(current)
            stack.extend(sorted(adjacency[current] - component, reverse=True))
        components.append(sorted(component))
    return sorted(components, key=lambda item: (-len(item), item))


def enumerate_multi_hop_pipelines(
    graph: dict[str, Any],
    *,
    max_hops: int | None = MAX_PIPELINE_HOPS,
    max_pipelines: int | None = MAX_PIPELINES,
) -> list[list[str]]:
    """Enumerate acyclic multi-hop capability pipelines; pass None to lift hop/count caps."""
    adjacency: dict[str, set[str]] = {
        node["node_id"]: set() for node in graph.get("nodes", [])
    }
    for edge in graph.get("edges", []):
        if edge.get("src") in adjacency and edge.get("dst") in adjacency:
            adjacency[edge["src"]].add(edge["dst"])
    paths: list[list[str]] = []
    for start in sorted(adjacency):
        stack: list[list[str]] = [[start]]
        while stack and (max_pipelines is None or len(paths) < max_pipelines):
            path = stack.pop()
            if max_hops is not None and len(path) - 1 >= max_hops:
                continue
            for target in sorted(adjacency[path[-1]], reverse=True):
                if target in path:
                    continue
                extended = path + [target]
                if len(extended) - 1 >= 2:
                    paths.append(extended)
                    if max_pipelines is not None and len(paths) >= max_pipelines:
                        break
                stack.append(extended)
    return paths


def _edge_key(edge: dict[str, Any]) -> tuple[str, str, str, str]:
    return (edge.get("src", ""), edge.get("dst", ""), edge.get("edge_kind", ""), edge.get("schema", ""))


def build_snapshot(
    *,
    graph: dict[str, Any],
    rejected: list[dict[str, str]],
    strict_error: str | None,
    dependency_error: str | None,
    missing_repositories: list[dict[str, str]],
    previous: dict[str, Any] | None,
    trigger: dict[str, Any],
    contract_graph: dict[str, Any] | None = None,
    max_hops: int | None = MAX_PIPELINE_HOPS,
    max_pipelines: int | None = MAX_PIPELINES,
) -> dict[str, Any]:
    components = weakly_connected_components(graph)
    contract_graph = contract_graph or {
        "schema": "vl.capability-contract-compatibility-graph.v1",
        "manifest_count": 0,
        "adapted_count": 0,
        "refused_count": 0,
        "candidate_edge_count": 0,
        "refused": [],
        "edges": [],
        "scan_failures": [],
        "artifact_binding_counts": {},
    }
    binding_counts = contract_graph.get("artifact_binding_counts", {})
    if not isinstance(binding_counts, dict):
        binding_counts = {}
    artifact_bindings = contract_graph.get("artifact_bindings", [])
    source_revision_mismatch_count = sum(
        1
        for binding in artifact_bindings
        if isinstance(binding, dict)
        and binding.get("source_repository_checkout_resolved") is True
        and binding.get("revision_matches_checkout") is False
    )
    contract_metrics = {
        "contract_manifest_count": int(contract_graph.get("manifest_count", 0)),
        "contract_adapted_count": int(contract_graph.get("adapted_count", 0)),
        "contract_refused_count": int(contract_graph.get("refused_count", 0)),
        "contract_candidate_edge_count": int(contract_graph.get("candidate_edge_count", 0)),
        "contract_scan_failure_count": len(contract_graph.get("scan_failures", [])),
        "contract_artifact_bound_count": int(binding_counts.get("BOUND", 0)) + int(binding_counts.get("BOUND_MODULE_CALLABLE", 0)),
        "contract_artifact_digest_mismatch_count": int(binding_counts.get("DIGEST_MISMATCH", 0)),
        "source_revision_mismatch_count": source_revision_mismatch_count,
    }
    node_count = int(graph.get("node_count", 0))
    edge_count = int(graph.get("edge_count", 0))
    largest = len(components[0]) if components else 0
    largest_ratio_ppm = (largest * 1_000_000) // node_count if node_count else 0
    current_paths = enumerate_multi_hop_pipelines(
        graph,
        max_hops=max_hops,
        max_pipelines=max_pipelines,
    )
    previous_graph = (previous or {}).get("graph", {})
    previous_edges = {_edge_key(edge) for edge in previous_graph.get("edges", [])}
    current_edges = {_edge_key(edge) for edge in graph.get("edges", [])}
    new_edges = [
        {"src": src, "dst": dst, "edge_kind": kind, "schema": schema}
        for src, dst, kind, schema in sorted(current_edges - previous_edges)
    ]
    previous_paths = {tuple(path) for path in (previous or {}).get("multi_hop_pipelines", [])}
    new_paths = [path for path in current_paths if tuple(path) not in previous_paths]
    previous_metrics = (previous or {}).get("metrics", {})

    unresolved_dependencies = list(graph.get("unresolved_dependencies", []))
    unresolved_dependency_count = len(unresolved_dependencies)
    strict_passed = (
        strict_error is None
        and not rejected
        and not dependency_error
        and unresolved_dependency_count == 0
    )
    # Promotion is an evidence-completeness decision, not a topology target.
    # Capability count and connectivity remain measured metrics; they are not
    # minimum-size or minimum-density requirements.
    contract_scan_failure_count = contract_metrics["contract_scan_failure_count"]
    # A partial contract-dialect scan cannot support an evidence-complete
    # ecosystem snapshot. Keep strict discovery status separate, but refuse
    # promotion until every declared scan root was inspected successfully.
    contract_scan_complete = contract_scan_failure_count == 0
    exit_gate_passed = strict_passed and not missing_repositories and contract_scan_complete
    regression_reasons: list[str] = []
    if not strict_passed:
        regression_reasons.append("STRICT_DISCOVERY_FAILED")
    if rejected:
        regression_reasons.append("CAPABILITIES_QUARANTINED")
    if dependency_error:
        regression_reasons.append("DEPENDENCY_DAG_INVALID")
    if unresolved_dependency_count:
        regression_reasons.append("UNRESOLVED_DEPENDENCIES")
    if missing_repositories:
        regression_reasons.append("PEER_REPOSITORY_UNAVAILABLE")
    if not contract_scan_complete:
        regression_reasons.append("CONTRACT_SCAN_INCOMPLETE")
    # Growth is reported separately from eligibility. A valid graph snapshot
    # can improve by adding, replacing, or removing capabilities; topology
    # changes are observations for review, not automatic rejection criteria.
    monotone_improvement = previous is None or (
        node_count > int(previous_metrics.get("capability_count", 0))
        or edge_count > int(previous_metrics.get("edge_count", 0))
        or largest_ratio_ppm > int(previous_metrics.get("largest_wcc_ratio_ppm", 0))
        or bool(new_edges)
        or bool(new_paths)
    )
    metrics = {
        "capability_count": node_count,
        "edge_count": edge_count,
        "largest_wcc_count": largest,
        "largest_wcc_ratio_ppm": largest_ratio_ppm,
        "weakly_connected_component_count": len(components),
        "quarantined_count": len(rejected),
        "unresolved_dependency_count": unresolved_dependency_count,
        "missing_repository_count": len(missing_repositories),
        "new_edge_count": len(new_edges),
        "new_multi_hop_pipeline_count": len(new_paths),
        "exit_gate_passed": exit_gate_passed,
        "monotone_improvement": monotone_improvement,
        **contract_metrics,
    }
    snapshot: dict[str, Any] = {
        "schema": "kier73.ecosystem-capability-graph.v1",
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "trigger": trigger,
        "source_repositories": REPOSITORIES,
        "strict_discovery": {
            "requested": True,
            "passed": strict_passed,
            "error": strict_error,
            "dependency_error": dependency_error,
        },
        "quarantined": rejected,
        "unresolved_dependencies": unresolved_dependencies,
        "missing_repositories": missing_repositories,
        "graph": graph,
        "contract_compatibility": contract_graph,
        "metrics": metrics,
        "weakly_connected_components": components,
        "multi_hop_pipelines": current_paths,
        "new_edges": new_edges,
        "new_multi_hop_pipelines": new_paths,
        "candidate_regression_refused": not exit_gate_passed,
        "regression_reasons": sorted(set(regression_reasons)),
        "commit_eligible": exit_gate_passed,
    }
    snapshot["snapshot_digest"] = digest(snapshot)
    return snapshot


def append_frontier_log(path: Path, snapshot: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("# Compounding Frontier Log\n\nAppend-only capability graph and build evidence.\n", encoding="utf-8")
    metrics = snapshot["metrics"]
    trigger = snapshot.get("trigger", {})
    walls = snapshot.get("regression_reasons", [])
    if snapshot["strict_discovery"].get("error"):
        walls = list(walls) + [snapshot["strict_discovery"]["error"]]
    if snapshot["strict_discovery"].get("dependency_error"):
        walls = list(walls) + [snapshot["strict_discovery"]["dependency_error"]]
    if snapshot.get("unresolved_dependencies"):
        walls = list(walls) + [f"Unresolved dependency edges: {len(snapshot['unresolved_dependencies'])}"]
    if snapshot["missing_repositories"]:
        walls = list(walls) + [f"Unavailable peers: {len(snapshot['missing_repositories'])}"]
    lines = [
        f"\n## {snapshot['generated_at']} — Synaptic capability graph\n",
        f"- Trigger: {trigger.get('event', 'scheduled')} ({trigger.get('source_repository', 'ecosystem poll')})\n",
        f"- Capabilities: {metrics['capability_count']}\n",
        f"- Directed edges: {metrics['edge_count']}\n",
        f"- Unresolved dependency edges: {metrics.get('unresolved_dependency_count', 0)}\n",
        f"- Stale source revision bindings: {metrics.get('source_revision_mismatch_count', 0)}\n",
        f"- Largest weakly-connected component: {metrics['largest_wcc_count']}/{metrics['capability_count']} ({metrics['largest_wcc_ratio_ppm']} ppm)\n",
        f"- Weakly-connected components: {metrics['weakly_connected_component_count']}\n",
        f"- Quarantined: {metrics['quarantined_count']}\n",
        f"- Unavailable repositories: {metrics['missing_repository_count']}\n",
        f"- Evidence-complete snapshot gate (strict discovery, dependency closure, complete peer and contract scans, 0 quarantined): {'PASS' if metrics['exit_gate_passed'] else 'FAIL'}\n",
        f"- Candidate regression refused: {snapshot['candidate_regression_refused']}\n",
        f"- New direct edges: {metrics['new_edge_count']}\n",
        f"- New multi-hop pipelines: {metrics['new_multi_hop_pipeline_count']}\n",
        f"- Contract-dialect manifests: {metrics['contract_adapted_count']}/{metrics['contract_manifest_count']} adapted; {metrics['contract_refused_count']} refused\n",
        f"- Contract-compatible candidate edges (not execution verified): {metrics['contract_candidate_edge_count']}\n",
        f"- Contract artifact bindings: {metrics['contract_artifact_bound_count']} bound; {metrics['contract_artifact_digest_mismatch_count']} digest mismatches\n",
        f"- Contract scan failures: {metrics['contract_scan_failure_count']}\n",
        f"- Graph digest: {snapshot['graph'].get('graph_digest', '')}\n",
        f"- Snapshot digest: {snapshot['snapshot_digest']}\n",
    ]
    if walls:
        lines.append("- Failure walls:\n")
        lines.extend(f"  - {wall}\n" for wall in walls)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.writelines(lines)


def read_trigger() -> dict[str, Any]:
    trigger: dict[str, Any] = {"event": os.environ.get("GITHUB_EVENT_NAME", "manual")}
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path and Path(event_path).is_file():
        try:
            event = json.loads(Path(event_path).read_text(encoding="utf-8"))
            payload = event.get("client_payload", {})
            trigger.update({
                "source_repository": payload.get("source_repository", ""),
                "source_sha": payload.get("source_sha", ""),
                "source_branch": payload.get("source_branch", ""),
                "changed_paths": payload.get("changed_paths", []),
            })
        except (OSError, json.JSONDecodeError):
            trigger["event_payload_error"] = "could_not_parse_github_event"
    return trigger


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clone-peers", action="store_true")
    parser.add_argument("--peer-root", type=Path, default=Path("peer-repositories"))
    parser.add_argument("--output", type=Path, default=Path("ECOSYSTEM_CAPABILITY_GRAPH.json"))
    parser.add_argument("--log", type=Path, default=Path("COMPOUNDING_FRONTIER_LOG.md"))
    parser.add_argument("--repo-root", action="append", type=Path, default=[])
    parser.add_argument(
        "--max-hops",
        type=int,
        default=MAX_PIPELINE_HOPS,
        help="Maximum hops per enumerated pipeline (<= 0 lifts the cap to full acyclic depth).",
    )
    parser.add_argument(
        "--max-pipelines",
        type=int,
        default=MAX_PIPELINES,
        help="Maximum enumerated multi-hop pipelines (<= 0 lifts the cap).",
    )
    args = parser.parse_args()

    previous = None
    if args.output.is_file():
        try:
            previous = json.loads(args.output.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = None

    missing: list[dict[str, str]] = []
    roots = [Path(root).resolve() for root in args.repo_root]
    if args.clone_peers:
        roots, missing = clone_peer_repositories(args.peer_root)
    elif not roots:
        roots = [Path.cwd().resolve()]

    hub = CapabilityExchangeHub()
    strict_error: str | None = None
    dependency_error: str | None = None
    _DISCOVERY_ERRORS = (ValueError, TypeError, KeyError, LookupError, OSError, RuntimeError, ImportError)
    try:
        hub.discover_from_repositories(roots, strict=True)
    except _DISCOVERY_ERRORS as exc:  # strict failure is recorded; lenient pass gathers every wall.
        strict_error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
        hub = CapabilityExchangeHub()
        try:
            hub.discover_from_repositories(roots, strict=False)
        except _DISCOVERY_ERRORS as lenient_exc:
            dependency_error = f"{type(lenient_exc).__name__}: {lenient_exc}\n{traceback.format_exc()}"

    try:
        graph = hub.compute_capability_graph()
    except _DISCOVERY_ERRORS as exc:
        dependency_error = dependency_error or f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
        graph = {"schema": "ifs.capability-compatibility-graph.v1", "node_count": 0, "edge_count": 0, "nodes": [], "edges": [], "graph_digest": ""}
    contract_graph: dict[str, Any]
    try:
        contract_graph = scan_capability_manifest_roots(
            _contract_scan_roots(roots, args.peer_root)
        )
    except _DISCOVERY_ERRORS as exc:
        contract_graph = {
            "schema": "vl.capability-contract-compatibility-graph.v1",
            "manifest_count": 0,
            "adapted_count": 0,
            "refused_count": 0,
            "candidate_edge_count": 0,
            "refused": [],
            "edges": [],
            "scan_failures": [{"repository": "ecosystem", "reason": f"{type(exc).__name__}: {exc}"}],
            "artifact_binding_counts": {},
            "scan_error": f"{type(exc).__name__}: {exc}",
        }

    snapshot = build_snapshot(
        graph=graph,
        rejected=list(hub.rejected),
        strict_error=strict_error,
        dependency_error=dependency_error,
        missing_repositories=missing,
        previous=previous,
        trigger=read_trigger(),
        contract_graph=contract_graph,
        max_hops=None if args.max_hops <= 0 else args.max_hops,
        max_pipelines=None if args.max_pipelines <= 0 else args.max_pipelines,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    append_frontier_log(args.log, snapshot)
    artifact_binding_failures = [
        {
            "repository": item.get("repository"),
            "identity": item.get("identity"),
            "manifest_path": item.get("manifest_path"),
            "path": item.get("path"),
            "entrypoint": item.get("entrypoint"),
            "status": item.get("status"),
            "details": item.get("details", []),
            "expected_sha256": item.get("expected_sha256"),
            "observed_sha256": item.get("observed_sha256"),
        }
        for item in contract_graph.get("artifact_bindings", [])
        if item.get("status") not in {"BOUND", "BOUND_MODULE_CALLABLE", "BOUND_SUPPORT_ARTIFACT"}
    ]
    refusal_details = [
        {
            "identity": item.get("identity"),
            "reason": item.get("reason"),
            "repository": (item.get("manifest") or {}).get("repository"),
            "manifest_path": (item.get("manifest") or {}).get("path"),
        }
        for item in contract_graph.get("refused", [])
    ]
    print(json.dumps({
        "metrics": snapshot["metrics"],
        "strict_discovery": snapshot["strict_discovery"],
        "quarantined": snapshot["quarantined"],
        "contract_graph": {
            "adapted_count": contract_graph.get("adapted_count", 0),
            "refused_count": contract_graph.get("refused_count", 0),
            "refused": refusal_details,
            "candidate_edge_count": contract_graph.get("candidate_edge_count", 0),
            "artifact_binding_counts": contract_graph.get("artifact_binding_counts", {}),
            "artifact_binding_failures": artifact_binding_failures,
        },
        "commit_eligible": snapshot["commit_eligible"],
        "snapshot_digest": snapshot["snapshot_digest"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
