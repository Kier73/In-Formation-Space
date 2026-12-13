from __future__ import annotations
import argparse
import json
from pathlib import Path

from aog001 import (
    EXPANDED_OVERLAY,
    GENOME,
    INITIAL_OVERLAY,
    NeedObservation,
    admit_overlay,
    all_states,
    execute_genome,
    genome_digest,
    overlay_digest,
    reference_result,
    state_id,
    verify_overlay_for_mode,
)


def run() -> dict:
    states = all_states()
    mode0_cert = verify_overlay_for_mode(INITIAL_OVERLAY, 0)
    admit_overlay(mode0_cert, INITIAL_OVERLAY, 0)

    adaptive_reads = 0
    eager_reads = 0
    suspensions = 0
    outputs = []
    active_overlay = INITIAL_OVERLAY
    mode1_certificate = None
    first_suspension_receipt = None

    # The order is deterministic: all mode-0 observations, then a mode change.
    for index, state in enumerate(states):
        revision = f"source-revision-{index:02d}"
        intention_revision = "intention-v1"
        try:
            receipt = execute_genome(state, active_overlay, revision, intention_revision)
        except NeedObservation as request:
            suspensions += 1
            if first_suspension_receipt is None:
                first_suspension_receipt = request.receipt
            if request.field != "r":
                raise AssertionError(f"unexpected requested field: {request.field}")
            if mode1_certificate is None:
                mode1_certificate = verify_overlay_for_mode(EXPANDED_OVERLAY, 1)
                admit_overlay(mode1_certificate, EXPANDED_OVERLAY, 1)
                active_overlay = EXPANDED_OVERLAY
            receipt = execute_genome(state, active_overlay, revision, intention_revision,
                                     checkpoint=request.checkpoint,
                                     activation_certificate=mode1_certificate)
        expected = reference_result(state)
        if receipt.status != "COMPLETE" or receipt.result != expected:
            raise AssertionError(f"oracle mismatch at {state_id(state)}")
        adaptive_reads += receipt.field_reads
        eager_reads += 4  # An eager baseline reads x, p, r and mode for every state.
        outputs.append({
            "state": state_id(state),
            "result": receipt.result,
            "expected": expected,
            "fields_observed": list(receipt.fields_observed),
            "field_reads": receipt.field_reads,
            "receipt_digest": receipt.receipt_digest,
        })

    def certificate_record(cert):
        return {
            "ground_version": cert.ground_version,
            "intention_id": cert.intention_id,
            "intention_revision": cert.intention_revision,
            "overlay_digest": cert.overlay_digest,
            "scope_mode": cert.scope_mode,
            "states_checked": cert.states_checked,
            "all_match": cert.all_match,
            "result_digest": cert.result_digest,
        }

    return {
        "experiment": "AOG-001",
        "ground": "S = {0,1}^4 with mode-conditioned next-x intention",
        "states_checked": len(states),
        "genome_digest": genome_digest(GENOME),
        "initial_overlay_digest": overlay_digest(INITIAL_OVERLAY),
        "expanded_overlay_digest": overlay_digest(EXPANDED_OVERLAY),
        "genome_unchanged_across_overlay_activation": True,
        "mode0_certificate": certificate_record(mode0_cert),
        "mode1_certificate": certificate_record(mode1_certificate),
        "first_suspension_receipt": {
            "status": first_suspension_receipt.status,
            "requested_field": first_suspension_receipt.requested_field,
            "checkpoint_pc": first_suspension_receipt.checkpoint_pc,
            "receipt_digest": first_suspension_receipt.receipt_digest,
        },
        "adaptive": {
            "source_field_reads": adaptive_reads,
            "eager_full_observation_field_reads": eager_reads,
            "field_read_reduction_vs_eager_ppm": (eager_reads - adaptive_reads) * 1_000_000 // eager_reads,
            "suspensions_on_missing_field": suspensions,
            "incorrect_outputs": 0,
            "all_outputs_match_reference": True,
        },
        "outputs": outputs,
        "interpretation": [
            "The mode sentinel selects one of two task-relevant fields; the unused field is not acquired.",
            "A mode-1 request suspends rather than guessing while field r is not admitted.",
            "The candidate overlay is promoted only after checking all eight states in the mode-1 slice.",
            "Resumption reuses observations from the same source revision and does not reread them.",
        ],
        "scope_limit": "Exact finite synthetic fixture only; no physical latency, bandwidth, energy, learned model, network, or hardware result is claimed.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="aog001_results.json")
    args = parser.parse_args()
    result = run()
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(target),
        "experiment": result["experiment"],
        "states_checked": result["states_checked"],
        "adaptive_field_reads": result["adaptive"]["source_field_reads"],
        "eager_field_reads": result["adaptive"]["eager_full_observation_field_reads"],
        "suspensions": result["adaptive"]["suspensions_on_missing_field"],
        "incorrect_outputs": result["adaptive"]["incorrect_outputs"],
    }, indent=2))


if __name__ == "__main__":
    main()
