"""End-to-end VLO observation -> Intelligent Emulation synthesis handoff test."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path


def _resolve_peer_root(env_var: str, sibling_names: tuple[str, ...]) -> Path:
    raw = os.environ.get(env_var)
    if raw:
        return Path(raw).resolve()
    workspace_root = Path(__file__).resolve().parents[2]
    for name in sibling_names:
        cand = (workspace_root / name).resolve()
        if cand.is_dir():
            return cand
    raise FileNotFoundError(
        f"Set {env_var} or place sibling checkout {sibling_names} under {workspace_root}"
    )


VLO_ROOT = _resolve_peer_root("VLO_SRC_DIR", ("Virtual Layer Observer", "Virtual-Layer-Observer"))
IE_ROOT = _resolve_peer_root("IE_SRC_DIR", ("Intelligent-Emulation-main", "Intelligent-Emulation"))
sys.path.insert(0, str(VLO_ROOT))
sys.path.insert(0, str(IE_ROOT))

from intelligent_emulation.experiment_b import capability_run_adaptive_synthesis
from vl_observer.contracts import ObservationPacket, ObservationTrace
from vl_observer.probe_adapter import build_probe_request


class VLOToIntelligentEmulationHandoffTests(unittest.TestCase):
    def test_observation_sidecar_drives_registry_free_interpreter_synthesis(self) -> None:
        source_uri = "https://example.invalid/unknown-isa.bin"
        metadata = {
            "source_revision": "fixture-revision-1",
            "observation_purpose": "unknown_isa",
        }
        packet = {
            "packet_id": 0,
            "modality": "HTTP206_SURFACE",
            "source_uri": source_uri,
            "etag_sha256": "a" * 64,
            "byte_range": [0, 128],
            "observer_frame_id": 7,
            "payload": {"secret_raw_payload": "must-not-cross-the-boundary"},
        }
        trace = ObservationTrace(
            trace_id="vl-2027-handoff-001",
            modality="HTTP206_SURFACE",
            target_name="unknown_isa",
            source_uri=source_uri,
            remote_total_bytes=1024,
            probed_bytes=128,
            packets=[
                ObservationPacket(
                    packet_id=0,
                    modality="HTTP206_SURFACE",
                    source_uri=source_uri,
                    etag_sha256="a" * 64,
                    byte_range=(0, 128),
                    observer_frame_id=7,
                    payload={"secret_raw_payload": "must-not-cross-the-boundary"},
                )
            ],
            metadata=metadata,
        )
        request = build_probe_request(
            trace_id=trace.trace_id,
            modality=trace.modality,
            target_name=trace.target_name,
            source_uri=trace.source_uri,
            remote_total_bytes=trace.remote_total_bytes,
            probed_bytes=trace.probed_bytes,
            probe_fraction_ppm=trace.probe_fraction_ppm(),
            packet_count=1,
            provenance_hash=trace.provenance_hash(),
            metadata=metadata,
            packets=[packet],
            system="unknown_isa",
            max_probe_bytes=128,
        )

        context = request["probe_context"]
        self.assertFalse(context["raw_payload_forwarded"])
        self.assertEqual(context["packet_count"], 1)
        self.assertTrue(all("payload" not in relation for relation in context["packet_relations"]))
        self.assertNotIn("secret_raw_payload", json.dumps(context, sort_keys=True))

        result = capability_run_adaptive_synthesis(request)
        self.assertTrue(result["all_converged"])
        self.assertEqual(result["systems"].keys(), {"unknown_isa"})
        self.assertEqual(result["observation_context_sha256"], context["context_sha256"])
        self.assertEqual(result["observation_context"], context)
        self.assertEqual(result["probe_budget_bytes"], 128)
        self.assertFalse(result["observation_context"]["raw_payload_forwarded"])


if __name__ == "__main__":
    unittest.main()
