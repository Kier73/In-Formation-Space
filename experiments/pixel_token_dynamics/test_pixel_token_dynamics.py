"""Integration checks for PIX-002; the deterministic runner writes results.json first."""
from __future__ import annotations

import json
import math
from pathlib import Path
import unittest

from run_experiment import _build_intervention_witnesses


HERE = Path(__file__).resolve().parent


class PixelTokenDynamicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = HERE / "results.json"
        if not path.is_file():
            raise RuntimeError("Run run_experiment.py before the integration tests")
        cls.results = json.loads(path.read_text(encoding="utf-8"))

    def test_universal_byte_ground_and_filevisor_receipts(self):
        ground = self.results["ground"]
        byte_ground = self.results["vl64_byte_ground"]
        self.assertEqual(byte_ground["kind"], "opaque-bytes")
        self.assertEqual(byte_ground["digest_scope"], "full-resource")
        self.assertEqual(len(byte_ground["ground_digest"]), 64)
        self.assertEqual(len(byte_ground["observation_digest"]), 64)
        self.assertEqual(ground["range_receipts"], 24)
        self.assertTrue(ground["all_filevisor_receipts_verified"])

    def test_structural_vision_multiscale_receipt(self):
        ground = self.results["ground"]
        self.assertTrue(ground["structural_vision_receipt_verified"])
        self.assertEqual(ground["observation_units"], 320)
        self.assertGreater(ground["observation_relationships"], 700)
        self.assertEqual(ground["frame_resources"]["bytes_read"], 128 * 128 * 4)

    def test_scene_is_full_colour_and_dynamic(self):
        visual = self.results["visual_world"]
        channels = visual["colour_evidence"]["channel_std"]
        self.assertEqual(len(channels), 3)
        self.assertTrue(all(value > 0.02 for value in channels))
        self.assertEqual(visual["sample_format"], "RGBA8")
        self.assertEqual(visual["phase_pattern_sequence"], [
            0, 0, 0, 0, 0, 0,
            1, 1, 1, 1, 1, 1,
            2, 2, 2, 2, 2, 2,
            3, 3, 3, 3, 3, 3,
        ])

    def test_gsm004_uses_exact_residual_admission(self):
        item = self.results["gsm"]["gsm004_geometry"]
        self.assertEqual(item["candidate_geometries"], 105)
        self.assertTrue(item["exact_full_source_reconstruction"])
        self.assertGreater(item["dense_bytes"], 0)
        self.assertGreater(item["compact_bytes"], 0)
        self.assertIn(item["admission_mode"], ("ground", "dense"))

    def test_gsm005_reads_only_its_declared_patch_budget(self):
        rows = self.results["gsm"]["gsm005_active_interaction_learning"]
        self.assertEqual(set(rows), {"active", "rank", "random"})
        for row in rows.values():
            self.assertEqual(row["patch_reads"], 48)
            self.assertEqual(row["initial_reads"], 16)
            self.assertEqual(row["adaptive_reads"], 32)
            self.assertGreaterEqual(row["heldout_mse"], 0.0)
            self.assertTrue(row["heldout_within_1e_10"])

    def test_vip_graph_operators_preserve_declared_invariants(self):
        graph = self.results["vip"]["spatial_operators"]
        self.assertEqual(graph["nodes"], 64)
        self.assertEqual(graph["morphogen_knn"], 8)
        self.assertGreater(graph["sheaf_original_edges"], 0)
        self.assertGreaterEqual(graph["sheaf_min_positive_weight"], 1e-3 - 1e-12)
        self.assertGreater(graph["physarum_edges"], 0)

    def test_kuramoto_memory_has_bounded_load_and_finite_overlap(self):
        memory = self.results["vip"]["kuramoto_phase_memory"]
        self.assertLessEqual(memory["load_ratio"], 0.30)
        self.assertEqual(len(memory["overlaps"]), 4)
        self.assertTrue(all(math.isfinite(value) and 0.0 <= value <= 1.0
                            for value in memory["overlaps"]))
        self.assertIn(memory["selected_template"], range(4))

    def test_vip_weakform_and_synthetic_dataset_are_receipt_bound(self):
        dynamic = self.results["vip"]["temporal_atlas_and_certification"]
        atlas = dynamic["weakform_atlas"]
        self.assertEqual(atlas["charts"], 8)
        self.assertTrue(math.isfinite(atlas["relative_residual"]))
        self.assertTrue(math.isfinite(atlas["heldout_one_step_rmse"]))
        quotient = dynamic["observer_quotient"]
        self.assertTrue(quotient["verified"])
        self.assertEqual(quotient["raw_states"], 16)
        self.assertEqual(quotient["quotient_states"], 4)
        dataset = dynamic["vip_synthetic_dataset"]
        self.assertGreater(dataset["record_count"], 0)
        self.assertTrue(dataset["all_records_gate4_exact"])
        certificate = dataset["certificate"]
        self.assertEqual(certificate["certification_status"], "HYPOTHESIS")
        self.assertGreater(certificate["gate1_residual_ppm"], certificate["gate1_threshold_ppm"])
        gates = certificate["gate_results"]
        self.assertFalse(gates["gate1_residual"])
        self.assertTrue(gates["gate2_tail_and_anchor"])
        self.assertTrue(gates["gate3_rank_floor"])
        self.assertTrue(gates["gate4_exact_quotient"])
        self.assertTrue(gates["gate5_provenance"])

    def test_intervention_witnesses(self):
        observed = self.results["intention_sufficiency"]
        self.assertTrue(observed["same_raster_different_velocity"])
        self.assertTrue(observed["tick_produces_different_future_rasters"])
        self.assertTrue(observed["same_raster_hidden_target_vs_absent"])
        self.assertTrue(observed["reveal_produces_different_future_rasters"])
        witnesses = _build_intervention_witnesses()
        velocity = witnesses["velocity_twins"]
        self.assertTrue(velocity["same_current_raster"])
        self.assertEqual(velocity["current_only_quotient_classes"], 1)
        self.assertEqual(velocity["future_quotient_classes"], 4)
        self.assertEqual(velocity["distinguishing_action_word"], ["tick"])
        hidden = witnesses["opaque_target_twins"]
        self.assertTrue(hidden["same_current_raster"])
        self.assertEqual(hidden["passive_quotient_classes"], 1)
        self.assertEqual(hidden["intervention_quotient_classes"], 3)
        self.assertEqual(hidden["distinguishing_action_word"], ["reveal"])

    def test_temporal_measurements_do_not_read_hidden_scene_metadata(self):
        self.assertTrue(self.results["intention_sufficiency"]["temporal_state_uses_rgba_only"])

    def test_online_observer_records_a_full_stream(self):
        novelty = self.results["vip"]["online_stream_novelty"]
        self.assertEqual(novelty["observations"], 24)
        self.assertEqual(len(novelty["routes"]), 24)


if __name__ == "__main__":
    unittest.main()
