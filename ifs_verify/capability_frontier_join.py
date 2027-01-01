"""Join source-anchored frontier findings to exact capability artifact evidence.

The join is conservative: lexical proximity never creates a binding. A source
finding is bound only when repository, checked-out revision, resolved path,
source digest, and (for callable artifacts) enclosing callable identity agree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

FRONTIER_SCHEMA = "vl.capability-frontier-snapshot.v1"
CONTRACT_SCHEMA = "vl.capability-contract-compatibility-graph.v1"
SCHEMA = "vl.capability-frontier-binding-audit.v1"
BOUND_STATUSES = {"BOUND", "BOUND_MODULE_CALLABLE", "BOUND_SUPPORT_ARTIFACT"}


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _callable_name(binding: Mapping[str, Any]) -> str | None:
    entrypoint = binding.get("entrypoint")
    kind = binding.get("kind")
    if not isinstance(entrypoint, str) or not entrypoint:
        return None
    if kind == "python_callable" and ":" in entrypoint:
        return entrypoint.rsplit(":", 1)[-1]
    if kind == "python_module" and ":" in entrypoint:
        return entrypoint.rsplit(":", 1)[-1]
    return None


def _bound_artifact_digests(manifest: Mapping[str, Any]) -> set[str]:
    bindings = manifest.get("artifact_bindings", [])
    if not isinstance(bindings, list):
        return set()
    digests = set()
    for binding in bindings:
        if not isinstance(binding, Mapping) or binding.get("status") not in BOUND_STATUSES:
            continue
        expected = binding.get("expected_sha256")
        observed = binding.get("observed_sha256")
        if isinstance(expected, str) and expected and expected == observed:
            digests.add(expected)
    return digests


def _matching_execution_evidence(edge: Mapping[str, Any]) -> dict[str, Any] | None:
    provider = edge.get("provider_manifest")
    consumer = edge.get("consumer_manifest")
    if not isinstance(provider, Mapping) or not isinstance(consumer, Mapping):
        return None
    if provider.get("contract_admitted") is False or consumer.get("contract_admitted") is False:
        return None
    provider_digests = _bound_artifact_digests(provider)
    consumer_digests = _bound_artifact_digests(consumer)
    if not provider_digests or not consumer_digests:
        return None
    provider_identity = edge.get("provider_identity")
    consumer_identity = edge.get("consumer_identity")
    provider_repository = provider.get("repository") or edge.get("provider_repository")
    consumer_repository = consumer.get("repository") or edge.get("consumer_repository")
    provider_revision = edge.get("provider_revision")
    consumer_revision = edge.get("consumer_revision")
    edge_kind = edge.get("edge_kind", "CONTRACT_COMPATIBILITY")
    schema = edge.get("schema")
    required_fields = set(edge.get("matched_fields", []))
    required_invariants = set(edge.get("preserved_invariants", []))

    for manifest in (consumer, provider):
        verification = manifest.get("verification_evidence")
        if not isinstance(verification, Mapping):
            continue
        records = verification.get("cross_repository_handoffs", [])
        if not isinstance(records, list):
            continue
        for record in records:
            if not isinstance(record, Mapping) or record.get("evidence_status") != "verified":
                continue
            evidence_id = record.get("evidence_id")
            if not isinstance(evidence_id, str) or not evidence_id:
                continue
            if record.get("edge_kind") != edge_kind:
                continue
            if record.get("provider_identity") != provider_identity or record.get("consumer_identity") != consumer_identity:
                continue
            if record.get("provider_repository") != provider_repository or record.get("consumer_repository") != consumer_repository:
                continue
            if record.get("provider_revision") != provider_revision or record.get("consumer_revision") != consumer_revision:
                continue
            if record.get("schema") != schema:
                continue
            if record.get("provider_artifact_sha256") not in provider_digests:
                continue
            if record.get("consumer_artifact_sha256") not in consumer_digests:
                continue
            fields = record.get("matched_fields", [])
            invariants = record.get("preserved_invariants", [])
            if not isinstance(fields, list) or not required_fields.issubset({x for x in fields if isinstance(x, str)}):
                continue
            if not isinstance(invariants, list) or not required_invariants.issubset({x for x in invariants if isinstance(x, str)}):
                continue
            run_id = record.get("workflow_run_id")
            run_url = record.get("workflow_run_url")
            run_repository = record.get("workflow_run_repository")
            if type(run_id) is not int or run_id <= 0:
                continue
            if record.get("workflow_run_conclusion") != "success":
                continue
            expected_prefix = f"https://github.com/{consumer_repository}/actions/runs/{run_id}"
            if not isinstance(run_url, str) or not run_url.startswith(expected_prefix):
                continue
            if run_repository != consumer_repository:
                continue
            test_suite = record.get("test_suite")
            test_case = record.get("test_case")
            if not isinstance(test_suite, str) or not test_suite or not isinstance(test_case, str) or not test_case:
                continue
            return {
                "evidence_id": record.get("evidence_id"),
                "workflow_run_id": run_id,
                "workflow_run_url": run_url,
                "workflow_run_conclusion": "success",
                "test_suite": test_suite,
                "test_case": test_case,
                "provider_artifact_sha256": record.get("provider_artifact_sha256"),
                "consumer_artifact_sha256": record.get("consumer_artifact_sha256"),
                "provider_revision": provider_revision,
                "consumer_revision": consumer_revision,
            }
    return None


def audit_frontier_bindings(frontier: Mapping[str, Any], contracts: Mapping[str, Any]) -> dict[str, Any]:
    if frontier.get("schema") != FRONTIER_SCHEMA:
        raise ValueError("unsupported capability frontier snapshot schema")
    if contracts.get("schema") != CONTRACT_SCHEMA:
        raise ValueError("unsupported capability contract graph schema")
    findings = frontier.get("items")
    bindings = contracts.get("artifact_bindings")
    edges = contracts.get("edges")
    dependency_edges = contracts.get("dependency_edges", [])
    if not isinstance(findings, list) or not isinstance(bindings, list) or not isinstance(edges, list) or not isinstance(dependency_edges, list):
        raise ValueError("frontier items, artifact bindings, contract edges, and dependency edges must be lists")
    all_edges = [
        {**edge, "edge_kind": edge.get("edge_kind", "CONTRACT_COMPATIBILITY")}
        for edge in edges + dependency_edges if isinstance(edge, Mapping)
    ]

    indexed: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for binding in bindings:
        if not isinstance(binding, Mapping):
            continue
        key = (str(binding.get("repository") or ""), str(binding.get("resolved_path") or ""),
               str(binding.get("observed_sha256") or ""))
        indexed.setdefault(key, []).append(binding)

    joined = []
    unmatched = []
    for finding in findings:
        if not isinstance(finding, Mapping):
            continue
        key = (str(finding.get("repository") or ""), str(finding.get("path") or ""),
               str(finding.get("source_sha256") or ""))
        candidates = indexed.get(key, [])
        result: dict[str, Any] = {
            "item_id": finding.get("item_id"),
            "repository": finding.get("repository"),
            "repository_revision": finding.get("repository_revision"),
            "path": finding.get("path"),
            "line": finding.get("line"),
            "enclosing_callables": finding.get("enclosing_callables", []),
            "file_callables": finding.get("file_callables", []),
            "stage": finding.get("stage"),
            "markers": finding.get("markers", []),
            "excerpt": finding.get("excerpt"),
            "source_sha256": finding.get("source_sha256"),
        }
        exact = []
        for binding in candidates:
            checkout = binding.get("checkout_revision")
            if finding.get("repository_revision") is not None and checkout != finding.get("repository_revision"):
                continue
            callable_name = _callable_name(binding)
            scopes = finding.get("enclosing_callables", [])
            if callable_name is not None and callable_name not in scopes:
                continue
            exact.append(binding)
        if exact and all(item.get("status") in BOUND_STATUSES for item in exact):
            result.update({
                "binding_status": "SOURCE_AND_CALLABLE_BOUND" if any(_callable_name(x) for x in exact) else "SOURCE_ARTIFACT_BOUND",
                "artifact_bindings": [{
                    "identity": item.get("identity"),
                    "manifest_path": item.get("manifest_path"),
                    "entrypoint": item.get("entrypoint"),
                    "status": item.get("status"),
                    "source_revision": item.get("source_revision"),
                    "checkout_revision": item.get("checkout_revision"),
                    "revision_matches_checkout": item.get("revision_matches_checkout"),
                    "revision_matches_source_checkout": item.get("revision_matches_source_checkout"),
                    "declared_source_repository": item.get("declared_source_repository"),
                    "source_repository_checkout_revision": item.get("source_repository_checkout_revision"),
                    "source_repository_checkout_resolved": item.get("source_repository_checkout_resolved"),
                } for item in exact],
            })
        elif exact:
            result["binding_status"] = "SOURCE_MATCH_ARTIFACT_NOT_QUALIFIED"
            result["candidate_artifact_statuses"] = sorted({str(x.get("status") or "UNKNOWN") for x in exact})
            unmatched.append(result)
        elif candidates:
            result["binding_status"] = "REVISION_OR_CALLABLE_MISMATCH"
            result["candidate_manifest_paths"] = sorted({str(x.get("manifest_path") or "") for x in candidates})
            unmatched.append(result)
        else:
            result["binding_status"] = "NO_EXACT_ARTIFACT_BINDING"
            unmatched.append(result)
        joined.append(result)

    # Contract edges are handoff hypotheses, never execution receipts.
    handoffs = []
    for edge in all_edges:
        provider = edge.get("provider_manifest") or {}
        consumer = edge.get("consumer_manifest") or {}
        provider_repository = provider.get("repository") or edge.get("provider_repository")
        consumer_repository = consumer.get("repository") or edge.get("consumer_repository")
        provider_bindings = provider.get("artifact_bindings", [])
        consumer_bindings = consumer.get("artifact_bindings", [])
        provider_statuses = [x.get("status") for x in provider_bindings]
        consumer_statuses = [x.get("status") for x in consumer_bindings]
        all_bindings = provider_bindings + consumer_bindings
        all_bound = bool(provider_statuses and consumer_statuses) and all(
            status in BOUND_STATUSES for status in provider_statuses + consumer_statuses
        )
        source_revision_matches_current_checkout = bool(all_bindings) and all(
            item.get("revision_matches_source_checkout") is True for item in all_bindings
        )
        source_checkout_resolved = bool(all_bindings) and all(
            item.get("source_repository_checkout_resolved") is True for item in all_bindings
        )
        execution_evidence = _matching_execution_evidence(edge)
        execution_verified = execution_evidence is not None
        if execution_verified:
            handoff_status = "EXECUTION_VERIFIED_PINNED_ARTIFACTS"
        elif all_bound and source_revision_matches_current_checkout:
            handoff_status = "ARTIFACTS_BOUND_BUT_EXECUTION_UNVERIFIED"
        elif all_bound and source_checkout_resolved:
            handoff_status = "ARTIFACTS_BOUND_SOURCE_REVISION_NOT_CURRENT_CHECKOUT"
        elif all_bound:
            handoff_status = "ARTIFACTS_BOUND_SOURCE_REVISION_UNRESOLVED"
        else:
            handoff_status = "CONTRACT_HYPOTHESIS_WITH_UNBOUND_ARTIFACTS"
        handoffs.append({
            "edge_kind": edge.get("edge_kind", "CONTRACT_COMPATIBILITY"),
            "provider_identity": edge.get("provider_identity"),
            "provider_repository": provider_repository,
            "provider_revision": edge.get("provider_revision"),
            "provider_version": edge.get("provider_version"),
            "provider_envelope_sha256": edge.get("provider_envelope_sha256"),
            "provider_manifest_path": provider.get("path"),
            "consumer_identity": edge.get("consumer_identity"),
            "consumer_repository": consumer_repository,
            "consumer_revision": edge.get("consumer_revision"),
            "consumer_version": edge.get("consumer_version"),
            "consumer_envelope_sha256": edge.get("consumer_envelope_sha256"),
            "consumer_manifest_path": consumer.get("path"),
            "schema": edge.get("schema"),
            "dependency_version_constraint": edge.get("dependency_version_constraint"),
            "dependency_optional": edge.get("dependency_optional"),
            "dependency_resolution": edge.get("dependency_resolution"),
            "matched_fields": edge.get("matched_fields", []),
            "preserved_invariants": edge.get("preserved_invariants", []),
            "status": handoff_status,
            "execution_verified": execution_verified,
            "execution_evidence": execution_evidence,
            "source_revision_matches_current_checkout": source_revision_matches_current_checkout,
            "source_repository_checkout_resolved": source_checkout_resolved,
            "provider_artifact_statuses": provider_statuses,
            "consumer_artifact_statuses": consumer_statuses,
        })

    manifests = contracts.get("manifest_count", 0)
    manifest_nodes: dict[tuple[str, str], dict[str, Any]] = {}
    manifest_records = contracts.get("manifests", [])
    if isinstance(manifest_records, list):
        for manifest in manifest_records:
            if not isinstance(manifest, Mapping):
                continue
            identity = manifest.get("identity")
            repository = manifest.get("repository")
            if isinstance(identity, str) and isinstance(repository, str):
                manifest_nodes[(repository, identity)] = {
                    "repository": repository, "identity": identity,
                    "incoming_handoffs": 0, "outgoing_handoffs": 0,
                }
    for edge in all_edges:
        for side in ("provider", "consumer"):
            identity = edge.get(f"{side}_identity")
            manifest = edge.get(f"{side}_manifest") or {}
            repository = manifest.get("repository") or edge.get(f"{side}_repository")
            if not isinstance(identity, str) or not isinstance(repository, str):
                continue
            node = manifest_nodes.setdefault((repository, identity), {
                "repository": repository, "identity": identity, "incoming_handoffs": 0, "outgoing_handoffs": 0,
            })
            node["outgoing_handoffs" if side == "provider" else "incoming_handoffs"] += 1

    result = {
        "schema": SCHEMA,
        "frontier_snapshot_sha256": frontier.get("snapshot_sha256"),
        "contract_graph_sha256": contracts.get("graph_sha256"),
        "finding_count": len(joined),
        "source_and_callable_bound_count": sum(x["binding_status"] == "SOURCE_AND_CALLABLE_BOUND" for x in joined),
        "source_artifact_bound_count": sum(x["binding_status"] == "SOURCE_ARTIFACT_BOUND" for x in joined),
        "unmatched_finding_count": len(unmatched),
        "manifest_count": manifests,
        "artifact_binding_count": len(bindings),
        "unbound_artifact_binding_count": sum(x.get("status") not in BOUND_STATUSES for x in bindings if isinstance(x, Mapping)),
        "candidate_handoff_count": len(handoffs),
        "contract_edge_count": len(edges),
        "declared_dependency_count": len(dependency_edges),
        "unresolved_dependency_count": len(contracts.get("unresolved_dependency_edges", [])),
        "execution_verified_handoff_count": sum(1 for item in handoffs if item["execution_verified"]),
        "isolated_manifest_identities": [
            {"repository": repository, "identity": identity}
            for (repository, identity), node in sorted(manifest_nodes.items())
            if node["incoming_handoffs"] == 0 and node["outgoing_handoffs"] == 0
        ],
        "findings": joined,
        "unmatched_findings": unmatched,
        "candidate_handoffs": handoffs,
        "promotion_boundary": "Static source and artifact binding alone is not runtime execution. EXECUTION_VERIFIED_PINNED_ARTIFACTS requires a matching successful CI receipt for the exact bound provider and consumer artifacts.",
    }
    result["audit_sha256"] = _digest(result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontier", type=Path, required=True)
    parser.add_argument("--contracts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    frontier = json.loads(args.frontier.read_text(encoding="utf-8"))
    contracts = json.loads(args.contracts.read_text(encoding="utf-8"))
    result = audit_frontier_bindings(frontier, contracts)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "schema": result["schema"],
        "finding_count": result["finding_count"],
        "source_and_callable_bound_count": result["source_and_callable_bound_count"],
        "unmatched_finding_count": result["unmatched_finding_count"],
        "candidate_handoff_count": result["candidate_handoff_count"],
        "audit_sha256": result["audit_sha256"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
