"""Independent DCP-003 summary auditor; does not import the producer."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

FORMAT = "in-formation.dcp003.report/0.1"
MODEL_MISMATCH_REASON = "interpreted observation value was not predicted by the policy"


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(domain: str, value: Any) -> str:
    return hashlib.sha256(domain.encode("utf-8") + b"\x00" + canonical(value).encode("utf-8")).hexdigest()


def audit_report(document: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise ValueError("unsupported DCP-003 report")
    core = {key: value for key, value in document.items() if key != "content_digest"}
    if document.get("content_digest") != digest("dcp003.report.v1", core):
        raise ValueError("report content digest mismatch")
    invariants = document.get("invariants")
    if not isinstance(invariants, dict) or not invariants or any(value is not True for value in invariants.values()):
        raise ValueError("one or more producer invariants are false")

    scenario = document.get("scenario")
    if not isinstance(scenario, dict):
        raise ValueError("missing scenario")
    initial = scenario["initial_pin"]
    final = scenario["source_final_pin"]
    if initial["source_id"] != final["source_id"] or initial["ground_version"] != final["ground_version"]:
        raise ValueError("state evolution changed source or Ground identity unexpectedly")
    if initial["state_revision"] >= final["state_revision"]:
        raise ValueError("source state revision did not advance")

    snapshot = scenario["snapshot_result_after_source_advanced"]
    if snapshot.get("status") != "query_determined" or snapshot["source_pin"]["state_revision"] != 0:
        raise ValueError("historical pinned snapshot was not retained")
    if scenario["same_receipt_against_new_intention"].get("reason") != "intention revision changed":
        raise ValueError("changed intention was not distinguished")
    if scenario["delayed_receipt_after_source_transition"].get("reason") != "source revision changed":
        raise ValueError("stale current-state observation was not rejected")
    fresh = scenario["fresh_receipt"]
    if fresh.get("status") != "query_determined" or fresh["source_pin"] != final:
        raise ValueError("fresh measurement does not match final source pin")
    if scenario["old_intention_receipt_against_revised_intention"].get("reason") != "intention revision changed":
        raise ValueError("query-contract revision was not enforced")

    mismatch = scenario["unpredicted_value"]
    if mismatch["path_status"] != "unresolved" or mismatch["resolution"].get("reason") != MODEL_MISMATCH_REASON:
        raise ValueError("unpredicted value not retained as an explicit model mismatch")
    attempt = mismatch["attempt"]
    stages = [event.get("stage") for event in attempt.get("events", [])]
    expected_order = ["planned", "dispatched", "admitted", "returned", "evidence_authorized", "interpreted", "unresolved"]
    if stages != expected_order:
        raise ValueError("model-mismatch attempt lifecycle differs from the admitted path")
    returned = next(event for event in attempt["events"] if event["stage"] == "returned")
    if not returned.get("evidence_ref") or not returned["details"].get("payload_digest"):
        raise ValueError("model-mismatch attempt lacks returned evidence provenance")

    crash = document.get("crash_recovery")
    if not isinstance(crash, dict):
        raise ValueError("missing crash-recovery result")
    if crash.get("worker_exit_code") != 73 or crash.get("source_revision_after_crash") != 1:
        raise ValueError("worker did not stop after durable commit")
    if crash.get("source_revision_after_replay") != 1 or crash.get("retry_created_new_effect") is not False:
        raise ValueError("recovery repeated a committed effect")
    if crash.get("operation_count") != 1 or crash.get("publication_status_after_resume") != "published":
        raise ValueError("committed-but-unpublished result was not replayed")

    return {
        "valid": True,
        "content_digest": document["content_digest"],
        "checks": 11,
        "observed_event_stages": stages,
        "crash_recovery": "committed effect replayed and published without reapplication",
        "scope": "supplied finite model and single-writer local effect-owner fixture",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    result = audit_report(json.loads(args.report.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
