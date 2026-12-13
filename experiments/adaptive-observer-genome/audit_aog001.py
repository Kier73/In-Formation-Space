"""Independent result auditor for AOG-001; does not import aog001.py."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re


def canonical_digest(value) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def audit(path: Path) -> dict:
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["experiment"] == "AOG-001"
    outputs = report["outputs"]
    assert len(outputs) == 16 == report["states_checked"]

    seen = set()
    calculated_reads = 0
    for row in outputs:
        name = row["state"]
        assert name not in seen
        seen.add(name)
        # Parse the fixed four-field identifier without importing the producer.
        match = re.fullmatch(r"s-x([01])p([01])r([01])m([01])", name)
        assert match, name
        x, p, r, mode = (int(v) for v in match.groups())
        expected = x ^ (p if mode == 0 else r)
        assert row["expected"] == expected
        assert row["result"] == expected
        required = ["mode", "p", "x"] if mode == 0 else ["mode", "r", "x"]
        assert row["fields_observed"] == required
        assert row["field_reads"] == 3
        assert len(row["receipt_digest"]) == 64
        calculated_reads += row["field_reads"]

    metrics = report["adaptive"]
    assert metrics["source_field_reads"] == calculated_reads == 48
    assert metrics["eager_full_observation_field_reads"] == 64
    assert metrics["field_read_reduction_vs_eager_ppm"] == 250000
    assert metrics["suspensions_on_missing_field"] == 1
    assert metrics["incorrect_outputs"] == 0
    assert metrics["all_outputs_match_reference"] is True
    assert report["genome_unchanged_across_overlay_activation"] is True
    cert_specs = (
        ("mode0_certificate", 0, report["initial_overlay_digest"]),
        ("mode1_certificate", 1, report["expanded_overlay_digest"]),
    )
    for key, mode, expected_overlay_digest in cert_specs:
        cert = report[key]
        assert cert["ground_version"] == "aog-ground-v1"
        assert cert["intention_id"] == "predict-next-x"
        assert cert["intention_revision"] == "intention-v1"
        assert cert["overlay_digest"] == expected_overlay_digest
        assert cert["scope_mode"] == mode
        assert cert["states_checked"] == 8
        assert cert["all_match"] is True
        # Independently reconstruct every row covered by the scoped promotion certificate.
        certificate_rows = []
        for x in (0, 1):
            for p in (0, 1):
                for r in (0, 1):
                    state_name = f"s-x{x}p{p}r{r}m{mode}"
                    expected = x ^ (p if mode == 0 else r)
                    certificate_rows.append([state_name, expected])
        assert cert["result_digest"] == canonical_digest(certificate_rows)
    assert report["initial_overlay_digest"] != report["expanded_overlay_digest"]
    pending = report["first_suspension_receipt"]
    assert pending["status"] == "NEED_OBSERVATION"
    assert pending["requested_field"] == "r"
    assert pending["checkpoint_pc"] == 3
    assert len(pending["receipt_digest"]) == 64

    return {
        "status": "PASS",
        "states": len(seen),
        "field_reads": calculated_reads,
        "eager_baseline_reads": 64,
        "reduction_ppm": 250000,
        "bad_outputs": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.report), indent=2))


if __name__ == "__main__":
    main()
