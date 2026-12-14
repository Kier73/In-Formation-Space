"""Unit tests for the unified ifs_verify verification spine and CLI."""
from __future__ import annotations

import copy
import hashlib
import hmac
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

import ifs_verify as iv
from ifs_verify.cli import main as cli_main


def _make_hmac_vld_bundle() -> dict:
    pipeline_id = "ifs.verify.sample"
    initial_input = {"seed": 73, "mode": "spine"}
    members = ["q0", "q1", "q2"]
    secrets = {m: f"ifs-secret-{m}-0123456789abcdef" for m in members}
    mem_dg = iv.vld_domain_digest(
        "vld.quorum-membership.v1",
        {"lineage_id": "ifs.lin", "member_ids": members},
    )
    genesis_fp = iv.vld_domain_digest(
        "vld.pipeline-genesis.v1",
        {"input": initial_input, "pipeline_id": pipeline_id},
    )
    state_manifest = {
        "chunks": [{"byte_length": 10, "index": 0, "page_digest": "b" * 64}],
        "content_digest": "c" * 64,
        "kind": "vld.m1-manifest.v1",
        "manifest_digest": "d" * 64,
        "media_type": "application/json",
        "page_size": 4096,
        "schema_version": 1,
        "size_bytes": 10,
    }
    slot_dg = iv.vld_domain_digest(
        "vld.stage-slot.v1",
        {
            "pipeline_id": pipeline_id,
            "stage_id": "stage.0",
            "stage_index": 0,
            "state_manifest_digest": state_manifest["manifest_digest"],
        },
    )
    prop_body = {
        "lineage_id": "ifs.lin",
        "membership_digest": mem_dg,
        "operation_id": f"{pipeline_id}.stage.0",
        "predecessor_manifest_digest": iv.GENESIS_DIGEST,
        "proposer_id": "host.0",
        "schema": "vld.quorum-proposal.v1",
        "slot": 1,
        "state_manifest_digest": slot_dg,
        "term": 1,
    }
    prop_dg = iv.vld_domain_digest("vld.quorum-proposal.v1", prop_body)
    votes = []
    for vid in ("q0", "q1"):
        msg = iv.vld_canonical_bytes(
            {
                "domain": "vld.quorum-vote.v1",
                "lineage_id": "ifs.lin",
                "proposal_digest": prop_dg,
                "slot": 1,
                "term": 1,
                "voter_id": vid,
            }
        )
        sig = hmac.new(secrets[vid].encode("utf-8"), msg, hashlib.sha256).hexdigest()
        votes.append(
            {
                "lineage_id": "ifs.lin",
                "proposal_digest": prop_dg,
                "signature_hmac": sig,
                "slot": 1,
                "term": 1,
                "voter_id": vid,
            }
        )
    cert_body = {
        "membership": {
            "lineage_id": "ifs.lin",
            "member_ids": members,
            "membership_digest": mem_dg,
            "quorum_size": 2,
        },
        "proposal": {**prop_body, "proposal_digest": prop_dg},
        "schema": "vld.quorum-certificate.v1",
        "votes": votes,
    }
    cert_dg = iv.vld_domain_digest("vld.quorum-certificate.v1", cert_body)
    rcpt_body = {
        "clock_bridge_digest": None,
        "host_id": "host.0",
        "oracle_verdict": "PASS:stage.0|VERIFIED:independent_oracle_ok",
        "pipeline_id": pipeline_id,
        "prev_continuity_digest": iv.GENESIS_DIGEST,
        "quorum_cert_digest": cert_dg,
        "scheduler_id": "sched.0",
        "schema": "vld.cross-ground-continuity-receipt.v1",
        "source_ground_fingerprint": genesis_fp,
        "source_representation": "init",
        "stage_cost": {
            "bytes_moved": 64.0,
            "compute_ops": 8.0,
            "latency_ms": 0.5,
            "verification_ops": 2.0,
        },
        "stage_id": "stage.0",
        "stage_index": 0,
        "state_manifest": state_manifest,
        "target_ground_fingerprint": "a" * 64,
        "target_representation": "done",
        "temporal": {"clock": {"host.0": 1}, "epoch": 1, "scheduler_id": "sched.0"},
    }
    cont_dg = iv.vld_domain_digest("vld.cross-ground-continuity-receipt.v1", rcpt_body)
    rcpt = {**rcpt_body, "continuity_digest": cont_dg, "quorum_certificate": {**cert_body, "certificate_digest": cert_dg}}
    return {
        "initial_input": initial_input,
        "pipeline_id": pipeline_id,
        "quorum_member_ids": members,
        "quorum_member_secrets_utf8": secrets,
        "receipts": [rcpt],
    }


class TestIFSVerifySpine(unittest.TestCase):
    def test_contract_registry_structure(self) -> None:
        reg = iv.get_contract_registry()
        self.assertEqual(reg["schema"], "ifs.contract-registry.v1")
        self.assertTrue(reg["zero_external_dependencies"])
        ids = {c["id"] for c in reg["contracts"]}
        self.assertEqual(
            ids,
            {
                "canonical-metadata-v1",
                "temporal-coordinate-v2",
                "encounter-envelope",
                "vld-independent-verifier",
                "aog007-event-chain",
            },
        )

    def test_canonical_metadata_v1_and_reject_float(self) -> None:
        doc = {"a": 1, "b": "ok"}
        raw = iv.canonical_metadata_bytes(doc) + b"\n"
        self.assertEqual(iv.decode_canonical_document(raw), doc)
        with self.assertRaises(iv.CanonicalMetadataError):
            iv.canonical_metadata_bytes({"bad": 1.5})

    def test_temporal_coordinate_v2_roundtrip(self) -> None:
        huge = (1 << 128) - 1
        self.assertEqual(iv.decode_temporal_integer(iv.encode_temporal_integer(huge)), huge)
        val = iv.decode_temporal_binary64(iv.encode_temporal_binary64(3.125))
        self.assertEqual(val, 3.125)

    def test_encounter_envelope_and_causal_graph(self) -> None:
        env = {
            "format": "in-formation.encounter/0.1",
            "id": "env-001",
            "observed_at": "2026-12-14T00:00:00Z",
            "source": {"kind": "sensor", "location": "node-1"},
            "payload": {"media_type": "application/json", "value": {"x": 7}},
        }
        dg = iv.compute_payload_digest(env, "sha256", "json-sort-keys-utf8-v1")
        env["integrity"] = {
            "algorithm": "sha256",
            "canonicalization": "json-sort-keys-utf8-v1",
            "digest": dg,
        }
        is_valid, errors = iv.validate_encounter(env)
        self.assertTrue(is_valid)
        self.assertEqual(errors, [])
        status, _ = iv.verify_encounter_integrity(env)
        self.assertEqual(status, "VERIFIED")
        report = iv.CausalEncounterGraph([env]).analyze()
        self.assertFalse(report.has_cycle)
        self.assertEqual(report.linear_extension_count, 1)

    def test_vld_continuity_chain_and_nodejs_parity(self) -> None:
        bundle = _make_hmac_vld_bundle()
        sec_bytes = {k: v.encode("utf-8") for k, v in bundle["quorum_member_secrets_utf8"].items()}
        res = iv.verify_continuity_chain(
            bundle["receipts"],
            pipeline_id=bundle["pipeline_id"],
            initial_input=bundle["initial_input"],
            quorum_member_ids=bundle["quorum_member_ids"],
            quorum_member_secrets=sec_bytes,
            require_verified_tag=True,
        )
        self.assertEqual(res["status"], "VERIFIED")

        if shutil.which("node") is not None:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "bundle.json"
                path.write_text(json.dumps(bundle), encoding="utf-8")
                node_res = iv.verify_vld_bundle_nodejs(path)
                self.assertEqual(node_res["status"], "VERIFIED_NODEJS")

    def test_aog007_event_chain_and_tamper_rejection(self) -> None:
        report_path = iv.REPO_ROOT / "experiments" / "adaptive-observer-genome" / "results" / "aog007.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        res = iv.verify_event_chain(
            report["event_history"],
            expected_head=report["accounting"]["event_head"],
        )
        self.assertEqual(res["status"], "VERIFIED")
        self.assertTrue(iv.audit_aog007_report(report))

        tampered = copy.deepcopy(report["event_history"])
        tampered[2]["payload"]["field"] = "corrupted"
        with self.assertRaises(iv.EventChainError):
            iv.verify_event_chain(tampered)

    def test_cli_selftest_registry_and_event_chain(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["selftest"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["status"], "PASS")

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = cli_main(["registry"])
        self.assertEqual(rc2, 0)
        self.assertEqual(json.loads(buf2.getvalue())["schema"], "ifs.contract-registry.v1")

        report_path = iv.REPO_ROOT / "experiments" / "adaptive-observer-genome" / "results" / "aog007.json"
        buf3 = io.StringIO()
        with redirect_stdout(buf3):
            rc3 = cli_main(["event-chain", str(report_path)])
        self.assertEqual(rc3, 0)
        self.assertEqual(json.loads(buf3.getvalue())["status"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()
