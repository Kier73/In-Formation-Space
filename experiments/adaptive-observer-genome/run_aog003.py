from __future__ import annotations
import json
import subprocess
from pathlib import Path

from aog001 import (
    EXPANDED_OVERLAY, GENOME, INITIAL_OVERLAY, NeedObservation,
    all_states, execute_genome, genome_digest, overlay_digest, state_id,
    verify_overlay_for_mode, admit_overlay,
)

ROOT = Path(__file__).resolve().parent
REALIZER = ROOT / "aog003_realizer.mjs"

def _genome_payload():
    return {
        "instructions": [{"op": ins.op, "args": list(ins.args)} for ins in GENOME.instructions],
        "digest": genome_digest(GENOME),
        "source_revision": "aog003-cross-realizer-source-v1",
        "intention_revision": "intention-v1",
    }

def run() -> dict:
    states = all_states()
    genome = _genome_payload()
    cases = []
    python_receipts = {}
    for s in states:
        key = state_id(s)
        receipt = execute_genome(s, EXPANDED_OVERLAY, "aog003-cross-realizer-source-v1", "intention-v1")
        python_receipts[key] = receipt
        cases.append({"id": key, "state": {"x":s.x,"p":s.p,"r":s.r,"mode":s.mode},
                      "overlay": {"version":EXPANDED_OVERLAY.version,
                                  "active_fields":list(EXPANDED_OVERLAY.active_fields)}})

    # A second case family verifies that the JS interpreter suspends instead of guessing.
    pending = []
    for s in states:
        if s.mode == 1:
            try:
                execute_genome(s, INITIAL_OVERLAY, "aog003-cross-realizer-source-v1", "intention-v1")
            except NeedObservation as request:
                pending.append({
                    "id": state_id(s) + "-pending",
                    "state": {"x":s.x,"p":s.p,"r":s.r,"mode":s.mode},
                    "overlay": {"version":INITIAL_OVERLAY.version,
                                "active_fields":list(INITIAL_OVERLAY.active_fields)}
                })
    payload = {"genome": genome, "cases": cases + pending}
    proc = subprocess.run(["node", str(REALIZER)], input=json.dumps(payload), text=True,
                          capture_output=True, check=True)
    js_results = {row["id"]: row["result"] for row in json.loads(proc.stdout)}

    for key, expected in python_receipts.items():
        actual = js_results[key]
        assert actual["status"] == "COMPLETE", (key, actual)
        assert actual["result"] == expected.result, (key, actual, expected)
        assert tuple(actual["fields_observed"]) == expected.fields_observed
        assert actual["field_reads"] == expected.field_reads

    for item in pending:
        actual = js_results[item["id"]]
        assert actual["status"] == "NEED_OBSERVATION"
        assert actual["requested_field"] == "r"
        assert actual["checkpoint_pc"] == 3
        assert dict(actual["observed"]) == {"mode":1, "x":item["state"]["x"]}

    # Cross-runtime checkpoint continuation: Python creates the suspended checkpoint;
    # JS resumes it after the exact expanded overlay has been independently certified.
    sample = next(s for s in states if s.mode == 1)
    try:
        execute_genome(sample, INITIAL_OVERLAY, "aog003-cross-realizer-source-v1", "intention-v1")
    except NeedObservation as request:
        cert = verify_overlay_for_mode(EXPANDED_OVERLAY, 1)
        admit_overlay(cert, EXPANDED_OVERLAY, 1)
        cp = request.checkpoint
        checkpoint = {
            "ground_version": cp.ground_version,
            "source_revision": cp.source_revision,
            "intention_revision": cp.intention_revision,
            "genome_digest": cp.genome_digest,
            "overlay_digest": cp.overlay_digest,
            "pc": cp.pc,
            "registers": [list(x) for x in cp.registers],
            "observed": [list(x) for x in cp.observed],
            "field_reads": cp.field_reads,
            "instruction_count": cp.instruction_count,
        }
        resume_payload = {
            "genome": genome,
            "cases": [{
                "id": "cross-runtime-resume",
                "state": {"x":sample.x,"p":sample.p,"r":sample.r,"mode":sample.mode},
                "overlay": {"version":EXPANDED_OVERLAY.version,
                            "active_fields":list(EXPANDED_OVERLAY.active_fields)},
                "checkpoint": checkpoint,
                "activation_verified": True
            }]
        }
        resumed = subprocess.run(["node", str(REALIZER)], input=json.dumps(resume_payload),
                                  text=True, capture_output=True, check=True)
        js_resume = json.loads(resumed.stdout)[0]["result"]
        py_resume = execute_genome(sample, EXPANDED_OVERLAY, "aog003-cross-realizer-source-v1",
                                   "intention-v1", checkpoint=cp,
                                   activation_certificate=cert)
        assert js_resume["status"] == "COMPLETE"
        assert js_resume["result"] == py_resume.result
        assert tuple(js_resume["fields_observed"]) == py_resume.fields_observed
        assert js_resume["field_reads"] == py_resume.field_reads

    return {
        "experiment": "AOG-003",
        "states_cross_checked": len(states),
        "complete_outputs_matching": len(states),
        "restricted_mode1_suspensions": len(pending),
        "cross_runtime_checkpoint_resume": "PASS",
        "python_javascript_semantic_matches": True,
        "scope_limit": "Finite Boolean genome and reference JS interpreter only; no performance, adversarial sandbox, or production runtime claim."
    }

if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
