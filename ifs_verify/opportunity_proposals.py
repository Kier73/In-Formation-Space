"""Deterministic, discovery-only opportunity proposals from frontier binding audits.

Proposals are leads for human/automated evaluation, never executable authority.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

INPUT_SCHEMA = "vl.capability-frontier-binding-audit.v1"
SCHEMA = "vl.capability-opportunity-proposals.v1"


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def propose_opportunities(audit: Mapping[str, Any]) -> dict[str, Any]:
    if audit.get("schema") != INPUT_SCHEMA:
        raise ValueError("unsupported capability frontier binding audit schema")
    handoffs = audit.get("candidate_handoffs")
    isolated = audit.get("isolated_manifest_identities")
    findings = audit.get("findings")
    if not all(isinstance(value, list) for value in (handoffs, isolated, findings)):
        raise ValueError("candidate_handoffs, isolated_manifest_identities, and findings must be lists")

    proposals: list[dict[str, Any]] = []
    for handoff in handoffs:
        if not isinstance(handoff, Mapping):
            continue
        provider = handoff.get("provider_identity")
        consumer = handoff.get("consumer_identity")
        if not isinstance(provider, str) or not isinstance(consumer, str):
            continue
        evidence = {
            "edge_kind": handoff.get("edge_kind", "CONTRACT_COMPATIBILITY"),
            "provider_repository": handoff.get("provider_repository"),
            "consumer_repository": handoff.get("consumer_repository"),
            "schema": handoff.get("schema"),
            "provider_revision": handoff.get("provider_revision"),
            "provider_envelope_sha256": handoff.get("provider_envelope_sha256"),
            "provider_manifest_path": handoff.get("provider_manifest_path"),
            "consumer_revision": handoff.get("consumer_revision"),
            "consumer_envelope_sha256": handoff.get("consumer_envelope_sha256"),
            "consumer_manifest_path": handoff.get("consumer_manifest_path"),
            "matched_fields": sorted(handoff.get("matched_fields", [])),
            "preserved_invariants": sorted(handoff.get("preserved_invariants", [])),
            "source_revision_matches_current_checkout": handoff.get("source_revision_matches_current_checkout") is True,
            "source_repository_checkout_resolved": handoff.get("source_repository_checkout_resolved") is True,
            "provider_artifact_statuses": sorted(handoff.get("provider_artifact_statuses", [])),
            "consumer_artifact_statuses": sorted(handoff.get("consumer_artifact_statuses", [])),
            "execution_verified": handoff.get("execution_verified") is True,
            "execution_evidence": handoff.get("execution_evidence"),
        }
        execution_verified = handoff.get("execution_verified") is True
        proposals.append({
            "proposal_id": _digest(["handoff", provider, consumer, evidence]),
            "kind": "CONTRACT_HANDOFF_EVALUATION",
            "provider_identity": provider,
            "consumer_identity": consumer,
            "evidence": evidence,
            "priority": "P0" if execution_verified else ("P1" if handoff.get("status") == "ARTIFACTS_BOUND_BUT_EXECUTION_UNVERIFIED" and handoff.get("source_revision_matches_current_checkout") is True else "P2"),
            "state": "EXECUTION_VERIFIED" if execution_verified else "CANDIDATE_ONLY",
            "required_next_evidence": [] if execution_verified else [
                "resolve exact provider and consumer entrypoints",
                "define an executable cross-boundary integration test",
                "verify schema and invariant preservation independently",
            ],
        })

    for manifest in isolated:
        if not isinstance(manifest, Mapping):
            continue
        repository, identity = manifest.get("repository"), manifest.get("identity")
        if not isinstance(repository, str) or not isinstance(identity, str):
            continue
        proposals.append({
            "proposal_id": _digest(["isolated-manifest", repository, identity]),
            "kind": "ISOLATED_CAPABILITY_INTEGRATION_DISCOVERY",
            "repository": repository,
            "identity": identity,
            "evidence": {"manifest_isolated_in_observed_graph": True},
            "priority": "P2",
            "state": "CANDIDATE_ONLY",
            "required_next_evidence": [
                "inspect declared inputs and outputs",
                "search for a compatible consumer or provider contract",
                "add a contract edge only after typed compatibility is demonstrated",
            ],
        })

    backlog_groups: dict[tuple[str, str, tuple[str, ...]], list[str]] = {}
    for finding in findings:
        if not isinstance(finding, Mapping) or finding.get("binding_status") != "NO_EXACT_ARTIFACT_BINDING":
            continue
        repository = finding.get("repository")
        if not isinstance(repository, str):
            continue
        stage = finding.get("stage") if isinstance(finding.get("stage"), str) else "UNCLASSIFIED"
        markers = finding.get("markers") if isinstance(finding.get("markers"), list) else []
        marker_key = tuple(sorted(item for item in markers if isinstance(item, str)))
        backlog_groups.setdefault((repository, stage, marker_key), []).append(str(finding.get("item_id") or ""))

    for (repository, stage, markers), item_ids in sorted(backlog_groups.items()):
        proposals.append({
            "proposal_id": _digest(["unbound-frontier-backlog", repository, stage, list(markers), sorted(item_ids)]),
            "kind": "SOURCE_EVIDENCE_BINDING_BACKLOG",
            "repository": repository,
            "stage": stage,
            "markers": list(markers),
            "finding_count": len(item_ids),
            "finding_item_ids": sorted(item_ids),
            "evidence": {"binding_status": "NO_EXACT_ARTIFACT_BINDING"},
            "priority": "P3",
            "state": "CANDIDATE_ONLY",
            "required_next_evidence": [
                "identify source findings with concrete implementation intent",
                "bind each selected finding to exact revision, path, digest, and callable",
                "avoid treating descriptive frontier text as implemented capability",
            ],
        })

    proposals.sort(key=lambda item: (item["priority"], item["kind"], item.get("repository", ""), item.get("provider_identity", ""), item.get("consumer_identity", ""), item["proposal_id"]))
    result = {
        "schema": SCHEMA,
        "input_audit_sha256": audit.get("audit_sha256"),
        "proposal_count": len(proposals),
        "kind_counts": {
            kind: sum(item["kind"] == kind for item in proposals)
            for kind in sorted({item["kind"] for item in proposals})
        },
        "proposals": proposals,
        "promotion_boundary": "Candidate proposals remain discovery-only. EXECUTION_VERIFIED handoffs attest only to the exact pinned artifacts and successful referenced CI test; they do not establish general correctness, universal compatibility, or authority.",
    }
    result["proposal_set_sha256"] = _digest(result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    audit = json.loads(args.audit.read_text(encoding="utf-8"))
    result = propose_opportunities(audit)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"proposal_count": result["proposal_count"], "kind_counts": result["kind_counts"], "proposal_set_sha256": result["proposal_set_sha256"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
