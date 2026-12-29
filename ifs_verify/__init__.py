"""ifs_verify: Unified zero-dependency verification spine for In-Formation-Space.

Consolidates the strongest shared wire-format codecs and clean-room verifiers
from In-Formation-Space into one importable Python package and CLI:

  1. Canonical Metadata Profile v1 (`formats/canonical_metadata_v1.py`)
  2. Temporal Coordinate Wire Format v2 (`formats/temporal_coordinate_v2.py`)
  3. Encounter Envelope & Causal Graph (`formats/encounter-envelope/`)
  4. VLD Independent Cross-Language Verifier (`bridges/vld-independent-verifier/`)
  5. Append-Only Event-Chain & AOG-007 Auditor (`experiments/adaptive-observer-genome/`)

Governing invariants:
  - Canonical v1 domain: safe integers (|n| <= 2^53 - 1), zero floats, ASCII keys.
  - Quorum continuity: g_0 = H(id, x_0), 2|V_k| > |M|, independent oracle tag.
  - Event hash chain: h_0 = 0^64, h_k = SHA256(canon({seq: k, kind, payload, prev: h_{k-1}})).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ifs_verify._loader import REPO_ROOT, load_repo_module
from ifs_verify.capability_inheritance import (
    CAPABILITY_ENVELOPE_SCHEMA,
    INHERITANCE_LOCK_SCHEMA,
    PROVENANCE_LEDGER_SCHEMA,
    REQUIRED_CAPABILITY_FIELDS,
    CapabilityChallenge,
    CapabilityExchangeHub,
    CapabilityProtocolError,
    ChallengeOutcome,
    CompositionPlan,
    MaterializedPackage,
    PeerCapabilityRecord,
    build_ifs_peer_envelopes,
    compute_envelope_sha256,
    evaluate_challenge,
    export_ifs_peer_capabilities,
    materialize_capability,
    seal_capability_envelope,
    validate_capability_envelope,
    validate_dependency_dag,
)
from ifs_verify.cdcl_rup_solver import (
    CDCLSolveResult,
    compute_exact_q_evidence,
    exact_q_dict,
    solve_cnf_lrat_trimmed,
    solve_cnf_rup,
)

_canon = load_repo_module("_ifs_canonical_metadata_v1", "formats/canonical_metadata_v1.py")
_temp = load_repo_module("_ifs_temporal_coordinate_v2", "formats/temporal_coordinate_v2.py")
_env = load_repo_module("_ifs_encounter_validate", "formats/encounter-envelope/validate_envelope.py")
_causal = load_repo_module("_ifs_encounter_causal", "formats/encounter-envelope/causal_graph.py")
_vld = load_repo_module(
    "_ifs_vld_standalone_verifier",
    "bridges/vld-independent-verifier/vld_standalone_verifier.py",
)
_aog007 = load_repo_module(
    "_ifs_audit_aog007",
    "experiments/adaptive-observer-genome/audit_aog007.py",
)

# --- 1. Canonical Metadata Profile v1 ---
MAX_SAFE_INTEGER: int = _canon.MAX_SAFE_INTEGER
CanonicalMetadataError = _canon.CanonicalMetadataError
validate_canonical_value = _canon.validate_value
canonical_metadata_bytes = _canon.canonical_bytes
canonical_metadata_digest = _canon.canonical_digest
decode_canonical_document = _canon.decode_canonical_document

# --- 2. Temporal Coordinate Wire Format v2 ---
TemporalCoordinateError = _temp.TemporalCoordinateError
encode_temporal_integer = _temp.encode_integer
decode_temporal_integer = _temp.decode_integer
encode_temporal_binary64 = _temp.encode_binary64
decode_temporal_binary64 = _temp.decode_binary64
encode_temporal_frame = _temp.encode_temporal_frame
decode_temporal_frame = _temp.decode_temporal_frame
encode_operation_span_v2 = _temp.encode_operation_span_v2
decode_operation_span_v2 = _temp.decode_operation_span_v2

# --- 3. Encounter Envelope & Causal Graph ---
parse_iso8601 = _env.parse_iso8601
validate_encounter = _env.validate_encounter
compute_payload_digest = _env.compute_payload_digest
verify_encounter_integrity = _env.verify_integrity
TimestampOrderConflict = _causal.TimestampOrderConflict
CausalGraphReport = _causal.CausalGraphReport
CausalEncounterGraph = _causal.CausalEncounterGraph

# --- 4. VLD Independent Cross-Language Verifier (VIV-001 / VIV-002) ---
GENESIS_DIGEST: str = _vld.GENESIS_DIGEST
VerificationError = _vld.VerificationError
verify_ed25519_signature = _vld.verify_ed25519_signature
vld_canonical_bytes = _vld.canonical_bytes
parse_strict_json = _vld.parse_strict_json
vld_domain_digest = _vld.domain_digest
verify_quorum_certificate = _vld.verify_quorum_certificate
verify_continuity_chain = _vld.verify_continuity_chain
verify_snc_1d_capsule = _vld.verify_snc_1d_capsule
verify_precision_decision_bundle = _vld.verify_precision_decision_bundle

VLD_NODE_VERIFIER_PATH: Path = (
    REPO_ROOT / "bridges" / "vld-independent-verifier" / "vld_standalone_verifier.mjs"
)

# --- 5. Append-Only Hash-Chained Event History & AOG-007 Auditor ---
ZERO_HASH = "0" * 64


class EventChainError(ValueError):
    """Raised when an append-only event history hash chain fails verification."""


def _event_canon_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_event_chain(
    events: Sequence[Mapping[str, Any]],
    *,
    expected_head: str | None = None,
) -> dict[str, Any]:
    """Independently verify a 1-indexed append-only hash-chained event history.

    Verifies:
      h_0 = 0^64
      h_k = SHA256(canon({seq: k, kind, payload, prev: h_{k-1}}))
    """
    if not isinstance(events, Sequence) or isinstance(events, (str, bytes)):
        raise EventChainError("event history must be a sequence of event objects")
    previous = ZERO_HASH
    for idx, event in enumerate(events, 1):
        if not isinstance(event, Mapping):
            raise EventChainError(f"event[{idx}] must be a mapping")
        body = {
            "seq": event.get("seq"),
            "kind": event.get("kind"),
            "payload": event.get("payload"),
            "prev": event.get("prev"),
        }
        if body["seq"] != idx:
            raise EventChainError(f"event[{idx}] seq mismatch: got {body['seq']!r}")
        if body["prev"] != previous:
            raise EventChainError(f"event[{idx}] prev hash mismatch")
        expected_digest = _event_canon_sha256(body)
        if event.get("digest") != expected_digest:
            raise EventChainError(f"event[{idx}] digest mismatch")
        previous = expected_digest

    if expected_head is not None and previous != expected_head:
        raise EventChainError(f"event head mismatch: got {previous}, expected {expected_head}")

    return {
        "status": "VERIFIED",
        "event_count": len(events),
        "event_head": previous,
    }


def audit_aog007_report(report: Mapping[str, Any]) -> bool:
    """Run the clean-room AOG-007 streaming observer recovery auditor."""
    return bool(_aog007.audit(dict(report)))


def verify_vld_bundle_nodejs(bundle_path: str | Path) -> dict[str, Any]:
    """Run the independent Node.js (`node:crypto`) VLD bundle verifier if Node is available."""
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("node executable not found on PATH")
    proc = subprocess.run(
        [node, str(VLD_NODE_VERIFIER_PATH), str(bundle_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise VerificationError(f"Node.js VLD verifier rejected bundle: {detail}")
    return json.loads(proc.stdout)


def get_contract_registry() -> dict[str, Any]:
    """Return the machine-readable In-Formation-Space verification contract registry."""
    return {
        "schema": "ifs.contract-registry.v1",
        "repository": "Kier73/In-Formation-Space",
        "zero_external_dependencies": True,
        "contracts": [
            {
                "id": "canonical-metadata-v1",
                "module": "formats/canonical_metadata_v1.py",
                "schemas": ["in-formation.canonical-metadata/1.0"],
                "invariants": ["zero-float", "safe-int-53", "ascii-keys", "single-trailing-lf"],
            },
            {
                "id": "temporal-coordinate-v2",
                "module": "formats/temporal_coordinate_v2.py",
                "schemas": [
                    _temp.NUMERIC_SCHEMA,
                    _temp.FRAME_SCHEMA,
                    _temp.SPAN_SCHEMA,
                ],
                "invariants": ["lossless-arbitrary-int", "ieee754-binary64-be-hex"],
            },
            {
                "id": "encounter-envelope",
                "module": "formats/encounter-envelope/validate_envelope.py",
                "companion": "formats/encounter-envelope/causal_graph.py",
                "schemas": [_env.SCHEMA_FORMAT],
                "invariants": ["observation-interpretation-separation", "causal-dag-anachronism-check"],
            },
            {
                "id": "vld-independent-verifier",
                "module": "bridges/vld-independent-verifier/vld_standalone_verifier.py",
                "cross_language_verifier": "bridges/vld-independent-verifier/vld_standalone_verifier.mjs",
                "schemas": [
                    "vld.quorum-certificate.v1",
                    "vld.cross-ground-continuity-receipt.v1",
                    "vld.certified-decision-bundle.v1",
                ],
                "invariants": [
                    "zero-producer-imports",
                    "strict-majority-2q-gt-N",
                    "ed25519-rfc8032",
                    "hmac-sha256",
                    "genesis-and-spec-bound",
                ],
            },
            {
                "id": "aog007-event-chain",
                "module": "experiments/adaptive-observer-genome/audit_aog007.py",
                "schemas": ["aog.streaming-observer-report.v1"],
                "invariants": [
                    "append-only-sha256-chain",
                    "no-mixed-revision-derivation",
                    "historical-replay-isolation",
                ],
            },
        ],
    }


__all__ = [
    "CAPABILITY_ENVELOPE_SCHEMA",
    "GENESIS_DIGEST",
    "INHERITANCE_LOCK_SCHEMA",
    "MAX_SAFE_INTEGER",
    "PROVENANCE_LEDGER_SCHEMA",
    "REPO_ROOT",
    "REQUIRED_CAPABILITY_FIELDS",
    "VLD_NODE_VERIFIER_PATH",
    "ZERO_HASH",
    "CDCLSolveResult",
    "CanonicalMetadataError",
    "CapabilityChallenge",
    "CapabilityExchangeHub",
    "CapabilityProtocolError",
    "CausalEncounterGraph",
    "CausalGraphReport",
    "ChallengeOutcome",
    "CompositionPlan",
    "EventChainError",
    "MaterializedPackage",
    "PeerCapabilityRecord",
    "TemporalCoordinateError",
    "TimestampOrderConflict",
    "VerificationError",
    "audit_aog007_report",
    "build_ifs_peer_envelopes",
    "canonical_metadata_bytes",
    "canonical_metadata_digest",
    "compute_envelope_sha256",
    "compute_exact_q_evidence",
    "compute_payload_digest",
    "decode_canonical_document",
    "decode_operation_span_v2",
    "decode_temporal_binary64",
    "decode_temporal_frame",
    "decode_temporal_integer",
    "encode_operation_span_v2",
    "encode_temporal_binary64",
    "encode_temporal_frame",
    "encode_temporal_integer",
    "evaluate_challenge",
    "exact_q_dict",
    "export_ifs_peer_capabilities",
    "get_contract_registry",
    "materialize_capability",
    "parse_iso8601",
    "parse_strict_json",
    "seal_capability_envelope",
    "solve_cnf_lrat_trimmed",
    "solve_cnf_rup",
    "validate_canonical_value",
    "validate_capability_envelope",
    "validate_dependency_dag",
    "validate_encounter",
    "verify_continuity_chain",
    "verify_ed25519_signature",
    "verify_encounter_integrity",
    "verify_event_chain",
    "verify_precision_decision_bundle",
    "verify_quorum_certificate",
    "verify_snc_1d_capsule",
    "verify_vld_bundle_nodejs",
    "vld_canonical_bytes",
    "vld_domain_digest",
]
