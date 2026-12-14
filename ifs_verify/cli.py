"""CLI entry point for ifs_verify (`python -m ifs_verify`)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
from typing import Any

import ifs_verify as iv


def _run_selftest() -> dict[str, Any]:
    checks: dict[str, Any] = {}

    # 1. Canonical Metadata v1
    sample_doc = {"schema": "ifs.selftest.v1", "count": 7, "ok": True}
    raw = iv.canonical_metadata_bytes(sample_doc) + b"\n"
    decoded = iv.decode_canonical_document(raw)
    assert decoded == sample_doc
    checks["canonical_metadata_v1"] = {
        "status": "PASS",
        "digest": iv.canonical_metadata_digest(sample_doc),
    }

    # 2. Temporal Coordinate v2
    big_int = 1 << 96
    enc_int = iv.encode_temporal_integer(big_int)
    assert iv.decode_temporal_integer(enc_int) == big_int
    enc_f64 = iv.encode_temporal_binary64(-0.0)
    dec_f64 = iv.decode_temporal_binary64(enc_f64)
    assert str(dec_f64) == "-0.0"
    checks["temporal_coordinate_v2"] = {"status": "PASS"}

    # 3. Encounter Envelope & Causal Graph
    env: dict[str, Any] = {
        "format": "in-formation.encounter/0.1",
        "id": "selftest-env-1",
        "observed_at": "2026-12-14T00:00:00Z",
        "source": {"kind": "selftest", "location": "ifs_verify"},
        "payload": {"media_type": "application/json", "value": {"reading": 42}},
    }
    digest = iv.compute_payload_digest(env, "sha256", "json-sort-keys-utf8-v1")
    env["integrity"] = {
        "algorithm": "sha256",
        "canonicalization": "json-sort-keys-utf8-v1",
        "digest": digest,
    }
    is_valid, errors = iv.validate_encounter(env)
    assert is_valid and not errors, f"encounter validation failed: {errors}"
    integ_status, integ_detail = iv.verify_encounter_integrity(env)
    assert integ_status == "VERIFIED", f"integrity failed: {integ_status} ({integ_detail})"
    graph = iv.CausalEncounterGraph([env]).analyze()
    assert (not graph.has_cycle) and graph.linear_extension_count == 1
    checks["encounter_envelope"] = {"status": "PASS", "integrity": integ_status}

    # 4. VLD Independent Verifier (digest determinism + RFC 8032 §7.1 Test Vector 1)
    dg = iv.vld_domain_digest("vld.selftest.v1", {"k": 1})
    assert len(dg) == 64
    rfc8032_pk = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    rfc8032_sig = (
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
    )
    assert iv.verify_ed25519_signature(rfc8032_pk, b"", rfc8032_sig) is True
    assert iv.verify_ed25519_signature(rfc8032_pk, b"tampered", rfc8032_sig) is False
    checks["vld_independent_verifier"] = {
        "status": "PASS",
        "node_available": shutil.which("node") is not None,
    }

    # 5. AOG-007 committed report independent audit & event chain
    aog_report_path = (
        iv.REPO_ROOT / "experiments" / "adaptive-observer-genome" / "results" / "aog007.json"
    )
    if aog_report_path.is_file():
        report = json.loads(aog_report_path.read_text(encoding="utf-8"))
        chain_res = iv.verify_event_chain(
            report["event_history"],
            expected_head=report["accounting"]["event_head"],
        )
        assert iv.audit_aog007_report(report) is True
        checks["aog007_event_chain"] = {
            "status": "PASS",
            "event_count": chain_res["event_count"],
            "event_head": chain_res["event_head"],
        }
    else:
        checks["aog007_event_chain"] = {"status": "SKIPPED", "reason": "results/aog007.json absent"}

    return {"schema": "ifs.selftest-report.v1", "status": "PASS", "checks": checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ifs_verify",
        description="Unified zero-dependency verification spine for In-Formation-Space.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("registry", help="Emit the machine-readable contract registry JSON.")
    sub.add_parser("selftest", help="Run built-in verification checks across all contracts.")

    p_canon = sub.add_parser("canonical-check", help="Validate a Canonical Metadata v1 file.")
    p_canon.add_argument("path", type=Path)

    p_env = sub.add_parser("envelope", help="Validate an Encounter Envelope JSON file.")
    p_env.add_argument("path", type=Path)

    p_vld = sub.add_parser("vld-bundle", help="Verify a VLD continuity/quorum bundle JSON.")
    p_vld.add_argument("path", type=Path)
    p_vld.add_argument("--node", action="store_true", help="Also verify via Node.js verifier.")

    p_chain = sub.add_parser("event-chain", help="Verify an append-only event history JSON.")
    p_chain.add_argument("path", type=Path)

    args = parser.parse_args(argv)

    try:
        if args.command == "registry":
            print(json.dumps(iv.get_contract_registry(), indent=2, sort_keys=True))
            return 0

        if args.command == "selftest":
            res = _run_selftest()
            print(json.dumps(res, indent=2, sort_keys=True))
            return 0

        if args.command == "canonical-check":
            raw = args.path.read_bytes()
            doc = iv.decode_canonical_document(raw)
            out = {
                "status": "VERIFIED",
                "digest": iv.canonical_metadata_digest(doc),
                "keys": sorted(doc.keys()),
            }
            print(json.dumps(out, indent=2, sort_keys=True))
            return 0

        if args.command == "envelope":
            env = json.loads(args.path.read_text(encoding="utf-8"))
            is_valid, errors = iv.validate_encounter(env)
            if is_valid:
                integ_status, integ_detail = iv.verify_encounter_integrity(env)
            else:
                integ_status, integ_detail = "UNCHECKED", "envelope failed structural validation"
            ok = is_valid and integ_status in {"VERIFIED", "NOT_REQUESTED", "NOT_CHECKED"}
            out = {
                "status": "VERIFIED" if ok else "REJECTED",
                "errors": errors,
                "integrity": {"status": integ_status, "detail": integ_detail},
            }
            print(json.dumps(out, indent=2, sort_keys=True))
            return 0 if ok else 1

        if args.command == "vld-bundle":
            bundle = json.loads(args.path.read_text(encoding="utf-8"))
            sec_raw = bundle.get("quorum_member_secrets_utf8")
            sec_bytes = {k: v.encode("utf-8") for k, v in sec_raw.items()} if isinstance(sec_raw, dict) else None
            py_res = iv.verify_continuity_chain(
                bundle["receipts"],
                pipeline_id=bundle["pipeline_id"],
                initial_input=bundle["initial_input"],
                quorum_member_ids=bundle["quorum_member_ids"],
                quorum_member_secrets=sec_bytes,
                quorum_member_public_keys_hex=bundle.get("quorum_member_public_keys_hex"),
                require_verified_tag=True,
            )
            out: dict[str, Any] = {"python": py_res}
            if args.node:
                out["nodejs"] = iv.verify_vld_bundle_nodejs(args.path)
            print(json.dumps(out, indent=2, sort_keys=True))
            return 0

        if args.command == "event-chain":
            data = json.loads(args.path.read_text(encoding="utf-8"))
            events = data["event_history"] if isinstance(data, dict) else data
            expected_head = None
            if isinstance(data, dict) and isinstance(data.get("accounting"), dict):
                expected_head = data["accounting"].get("event_head")
            res = iv.verify_event_chain(events, expected_head=expected_head)
            print(json.dumps(res, indent=2, sort_keys=True))
            return 0
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "ERROR", "error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    return 1
