#!/usr/bin/env python3
"""Build a strict, bounded-memory capability graph across the Kier73 peer mesh."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Iterable

try:
    from .capability_inheritance import CapabilityExchangeHub
except ImportError:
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
MIN_CAPABILITIES = 42
MIN_WCC_RATIO_PPM = 800_000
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


def enumerate_multi_hop_pipelines(graph: dict[str, Any]) -> list[list[str]]:
    adjacency: dict[str, set[str]] = {
        node["node_id"]: set() for node in graph.get("nodes", [])
    }
    for edge in graph.get("edges", []):
        if edge.get("src") in adjacency and edge.get("dst") in adjacency:
            adjacency[edge["src"]].add(edge["dst"])
    paths: list[list[str]] = []
    for start in sorted(adjacency):
        stack: list[list[str]] = [[start]]
        while stack and len(paths) < MAX_PIPELINES:
            path = stack.pop()
            if len(path) - 1 >= MAX_PIPELINE_HOPS:
                continue
            for target in sorted(adjacency[path[-1]], reverse=True):
                if target in path:
                    continue
                extended = path + [target]
                if len(extended) - 1 >= 2:
                    paths.append(extended)
                    if len(paths) >= MAX_PIPELINES:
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
) -> dict[str, Any]:
    components = weakly_connected_components(graph)
    node_count = int(graph.get("node_count", 0))
    edge_count = int(graph.get("edge_count", 0))
    largest = len(components[0]) if components else 0
    largest_ratio_ppm = (largest * 1_000_000) // node_count if node_count else 0
    current_paths = enumerate_multi_hop_pipelines(graph)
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

    strict_passed = strict_error is None and not rejected and not dependency_error
    exit_gate_passed = (
        strict_passed
        and not missing_repositories
        and node_count >= MIN_CAPABILITIES
        and largest_ratio_ppm >= MIN_WCC_RATIO_PPM
        and len(rejected) == 0
    )
    regression_reasons: list[str] = []
    if not strict_passed:
        regression_reasons.append("STRICT_DISCOVERY_FAILED")
    if rejected:
        regression_reasons.append("CAPABILITIES_QUARANTINED")
    if dependency_error:
        regression_reasons.append("DEPENDENCY_DAG_INVALID")
    if missing_repositories:
        regression_reasons.append("PEER_REPOSITORY_UNAVAILABLE")
    if node_count < MIN_CAPABILITIES:
        regression_reasons.append("CAPABILITY_COUNT_BELOW_42")
    if largest_ratio_ppm < MIN_WCC_RATIO_PPM:
        regression_reasons.append("LARGEST_WCC_BELOW_80_PERCENT")
    if previous_metrics:
        if node_count < int(previous_metrics.get("capability_count", 0)):
            regression_reasons.append("CAPABILITY_COUNT_REGRESSED")
        if edge_count < int(previous_metrics.get("edge_count", 0)):
            regression_reasons.append("EDGE_COUNT_REGRESSED")
        if largest_ratio_ppm < int(previous_metrics.get("largest_wcc_ratio_ppm", 0)):
            regression_reasons.append("WCC_COVERAGE_REGRESSED")
        if len(rejected) > int(previous_metrics.get("quarantined_count", 0)):
            regression_reasons.append("QUARANTINE_COUNT_REGRESSED")

    monotone_improvement = exit_gate_passed and not regression_reasons and (
        previous is None
        or node_count > int(previous_metrics.get("capability_count", 0))
        or edge_count > int(previous_metrics.get("edge_count", 0))
        or largest_ratio_ppm > int(previous_metrics.get("largest_wcc_ratio_ppm", 0))
        or bool(new_edges)
        or bool(new_paths)
    )
    if exit_gate_passed and not regression_reasons and not monotone_improvement:
        regression_reasons.append("NO_MONOTONE_IMPROVEMENT")
    metrics = {
        "capability_count": node_count,
        "edge_count": edge_count,
        "largest_wcc_count": largest,
        "largest_wcc_ratio_ppm": largest_ratio_ppm,
        "weakly_connected_component_count": len(components),
        "quarantined_count": len(rejected),
        "missing_repository_count": len(missing_repositories),
        "new_edge_count": len(new_edges),
        "new_multi_hop_pipeline_count": len(new_paths),
        "exit_gate_passed": exit_gate_passed,
        "monotone_improvement": monotone_improvement,
    }
    snapshot: dict[str, Any] = {
        "schema": "kier73.ecosystem-capability-graph.v1",
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "trigger": trigger,
        "source_repositories": REPOSITORIES,
        "strict_discovery": {
            "requested": True,
            "passed": strict_passed,
            "error": strict_error,
            "dependency_error": dependency_error,
        },
        "quarantined": rejected,
        "missing_repositories": missing_repositories,
        "graph": graph,
        "metrics": metrics,
        "weakly_connected_components": components,
        "multi_hop_pipelines": current_paths,
        "new_edges": new_edges,
        "new_multi_hop_pipelines": new_paths,
        "candidate_regression_refused": not monotone_improvement,
        "regression_reasons": sorted(set(regression_reasons)),
        "commit_eligible": monotone_improvement,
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
    if snapshot["missing_repositories"]:
        walls = list(walls) + [f"Unavailable peers: {len(snapshot['missing_repositories'])}"]
    lines = [
        f"\n## {snapshot['generated_at']} — Synaptic capability graph\n",
        f"- Trigger: {trigger.get('event', 'scheduled')} ({trigger.get('source_repository', 'ecosystem poll')})\n",
        f"- Capabilities: {metrics['capability_count']}\n",
        f"- Directed edges: {metrics['edge_count']}\n",
        f"- Largest weakly-connected component: {metrics['largest_wcc_count']}/{metrics['capability_count']} ({metrics['largest_wcc_ratio_ppm']} ppm)\n",
        f"- Weakly-connected components: {metrics['weakly_connected_component_count']}\n",
        f"- Quarantined: {metrics['quarantined_count']}\n",
        f"- Unavailable repositories: {metrics['missing_repository_count']}\n",
        f"- Exit gate (42 capabilities, 0 quarantined, >=800000 ppm WCC): {'PASS' if metrics['exit_gate_passed'] else 'FAIL'}\n",
        f"- Candidate regression refused: {snapshot['candidate_regression_refused']}\n",
        f"- New direct edges: {metrics['new_edge_count']}\n",
        f"- New multi-hop pipelines: {metrics['new_multi_hop_pipeline_count']}\n",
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
    try:
        hub.discover_from_repositories(roots, strict=True)
    except Exception as exc:  # strict failure is recorded; lenient pass gathers every wall.
        strict_error = f"{type(exc).__name__}: {exc}"
        hub = CapabilityExchangeHub()
        try:
            hub.discover_from_repositories(roots, strict=False)
        except Exception as lenient_exc:
            dependency_error = f"{type(lenient_exc).__name__}: {lenient_exc}"

    try:
        graph = hub.compute_capability_graph()
    except Exception as exc:
        dependency_error = dependency_error or f"{type(exc).__name__}: {exc}"
        graph = {"schema": "ifs.capability-compatibility-graph.v1", "node_count": 0, "edge_count": 0, "nodes": [], "edges": [], "graph_digest": ""}
    snapshot = build_snapshot(
        graph=graph,
        rejected=list(hub.rejected),
        strict_error=strict_error,
        dependency_error=dependency_error,
        missing_repositories=missing,
        previous=previous,
        trigger=read_trigger(),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    append_frontier_log(args.log, snapshot)
    print(json.dumps({"metrics": snapshot["metrics"], "commit_eligible": snapshot["commit_eligible"], "snapshot_digest": snapshot["snapshot_digest"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
