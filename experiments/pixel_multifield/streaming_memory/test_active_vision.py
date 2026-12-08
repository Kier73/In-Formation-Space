"""PIX-007 rolling-cache, specialist pooling, and structural-memory tests."""
from __future__ import annotations

import unittest

from experiments.pixel_multifield.affordance_replay.contracts import digest
from experiments.pixel_multifield.observer_join.join_contract import SourcePin
from active_vision import (
    ActiveVisionInterpreter,
    MemoryContractError,
    PixelToken,
    RollingSensoryCache,
    SpecialistRule,
    StructuralClaim,
    StructuralMemory,
    default_specialists,
)


def source_pin(revision=0):
    return SourcePin(
        "cache-source", revision,
        digest({"source": "cache-source", "revision": revision}),
    )


def token(
    sequence,
    *,
    frame=None,
    features=None,
    payload=b"\x01\x02\x03",
    entity="entity-1",
    ground="pixel-ground-v1",
    source_revision=0,
):
    return PixelToken(
        sequence=sequence,
        source_pin=source_pin(source_revision),
        ground_version=ground,
        evidence_ref="external-fixture://source/frame/" + str(sequence),
        frame_index=sequence if frame is None else frame,
        frame_digest=digest({"sequence": sequence, "payload": payload.hex()}),
        entity_id=entity,
        intention_id="track-object",
        intention_revision=1,
        payload=payload,
        features=features or {
            "colour": "red",
            "aspect_ratio": 1.4,
            "position_x": float(sequence),
            "occluded": False,
            "object_class": "vehicle",
        },
    )


class RollingCacheTests(unittest.TestCase):
    def test_cache_is_bounded_and_overwrites_oldest(self):
        cache = RollingSensoryCache(3)
        for i in range(5):
            cache.append(token(i))
        self.assertEqual([x.sequence for x in cache.latest()], [2, 3, 4])
        self.assertEqual(cache.retained_tokens, 3)
        self.assertEqual(cache.overwritten, 2)
        self.assertEqual(cache.get(0), None)
        self.assertEqual(cache.get(4).evidence_ref, "external-fixture://source/frame/4")

    def test_sequence_gap_is_not_silently_smoothed(self):
        cache = RollingSensoryCache(4)
        cache.append(token(0))
        with self.assertRaises(MemoryContractError):
            cache.append(token(2))

    def test_total_feature_and_token_byte_budget_is_enforced(self):
        cache = RollingSensoryCache(4, payload_budget_bytes=4)
        with self.assertRaises(MemoryContractError):
            cache.append(token(0))

    def test_rolling_cache_keeps_only_recent_payload_and_features(self):
        cache = RollingSensoryCache(2)
        cache.append(token(0))
        cache.append(token(1))
        cache.append(token(2))
        self.assertEqual(cache.retained_tokens, 2)
        self.assertGreater(cache.payload_bytes, 6)
        self.assertLessEqual(cache.payload_bytes, sum(
            len(x.payload) + len(__import__("json").dumps(
                dict(x.features), sort_keys=True, separators=(",", ":")
            ).encode())
            for x in cache.latest()
        ))


class PooledStructuralMemoryTests(unittest.TestCase):
    def test_multiple_specialists_pool_into_one_shared_model(self):
        memory = StructuralMemory()
        interpreter = ActiveVisionInterpreter(
            cache=RollingSensoryCache(4),
            memory=memory,
            specialists=default_specialists(),
        )
        summary = interpreter.process(token(0))
        self.assertEqual(summary["claims_emitted"], 5)
        self.assertEqual(memory.claim_count, 5)
        self.assertEqual(memory.fact_count, 5)
        # Five specialist claims over one captured frame share one evidence row.
        self.assertEqual(memory.model_view()["evidence_count"], 1)
        self.assertEqual(summary["claims_emitted"], interpreter.metrics()["structural_memory"]["unique_frame_evidence_records"] * 5)
        self.assertEqual(interpreter.metrics()["structural_memory"]["evidence_records_per_claim"], 0.2)
        self.assertEqual(
            {row["supporting_specialists"][0] for row in memory.facts()},
            {"colour", "geometry", "motion", "occlusion", "identity"},
        )

    def test_repeated_observations_compact_into_structural_episode(self):
        memory = StructuralMemory()
        interpreter = ActiveVisionInterpreter(
            cache=RollingSensoryCache(3),
            memory=memory,
            specialists=(default_specialists()[0],),
        )
        for i in range(100):
            # Simulate frame bytes much larger than their retained evidence pointers.
            interpreter.process(token(
                i, payload=b"\x01" * 4096, features={"colour": "red"}
            ))
        rows = memory.query("entity-1", "surface.colour")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["start_frame"], 0)
        self.assertEqual(rows[0]["end_frame"], 99)
        self.assertEqual(rows[0]["support_count"], 100)
        self.assertEqual(rows[0]["support_ranges"], {"colour": [[0, 99]]})
        self.assertEqual(len(memory.evidence_for_episode(rows[0])), 100)
        self.assertLess(memory.payload_bytes(), 100 * 4096)

    def test_same_fact_compacts_across_source_revisions_and_keeps_each_external_pin(self):
        memory = StructuralMemory()
        interpreter = ActiveVisionInterpreter(
            cache=RollingSensoryCache(2),
            memory=memory,
            specialists=(default_specialists()[0],),
        )
        for i in range(3):
            interpreter.process(token(
                i, source_revision=i, features={"colour": "red"}
            ))
        rows = memory.query("entity-1", "surface.colour")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["start_frame"], 0)
        self.assertEqual(rows[0]["end_frame"], 2)
        self.assertEqual(
            [item["source_pin"]["revision"] for item in memory.evidence_for_episode(rows[0])],
            [0, 1, 2],
        )
        self.assertEqual(
            [item["evidence_ref"] for item in memory.evidence_for_episode(rows[0])],
            [
                "external-fixture://source/frame/0",
                "external-fixture://source/frame/1",
                "external-fixture://source/frame/2",
            ],
        )

    def test_out_of_order_claims_merge_adjacent_same_value_episodes(self):
        memory = StructuralMemory()
        for frame in (0, 2, 1):
            claim = StructuralClaim.create(
                entity_id="entity-1",
                predicate="surface.colour",
                value="red",
                frame_index=frame,
                source_pin=source_pin(frame),
                ground_version="pixel-ground-v1",
                evidence_ref="external-fixture://source/frame/" + str(frame),
                frame_digest=digest({"frame": frame}),
                intention_id="track-object",
                intention_revision=1,
                specialist_id="colour",
                confidence=0.95,
                modality="visual-colour",
            )
            memory.ingest(claim)
        episodes = memory.query("entity-1", "surface.colour")
        self.assertEqual(len(episodes), 1)
        self.assertEqual(episodes[0]["start_frame"], 0)
        self.assertEqual(episodes[0]["end_frame"], 2)
        self.assertEqual(episodes[0]["support_ranges"], {"colour": [[0, 2]]})
        self.assertEqual(
            [item["frame_index"] for item in memory.evidence_for_episode(episodes[0])],
            [0, 1, 2],
        )

    def test_external_evidence_is_referenced_not_copied_into_long_term_memory(self):
        memory = StructuralMemory()
        interpreter = ActiveVisionInterpreter(
            cache=RollingSensoryCache(2),
            memory=memory,
            specialists=(default_specialists()[0],),
        )
        payload = b"\xff\x00\x7f"
        interpreter.process(token(0, payload=payload, features={"colour": "amber"}))
        view = memory.model_view()
        encoded = str(view)
        self.assertNotIn(payload.hex(), encoded)
        self.assertIn("external-fixture://source/frame/0", encoded)
        self.assertEqual(interpreter.metrics()["structural_memory"]["raw_sensory_payload_bytes"], 0)

    def test_identical_values_from_different_grounds_do_not_compact_together(self):
        memory = StructuralMemory()
        interpreter = ActiveVisionInterpreter(
            cache=RollingSensoryCache(4),
            memory=memory,
            specialists=(default_specialists()[0],),
        )
        interpreter.process(token(0, frame=7, ground="ground-alpha", features={"colour": "red"}))
        interpreter.process(token(1, frame=7, ground="ground-beta", features={"colour": "red"}))
        episodes = memory.query("entity-1", "surface.colour", frame_index=7)
        self.assertEqual(len(episodes), 2)
        self.assertEqual(
            {episode["ground_version"] for episode in episodes},
            {"ground-alpha", "ground-beta"},
        )
        self.assertEqual(memory.conflict_count, 0)

    def test_conflicting_specialists_are_retained_not_majority_voted(self):
        rules = (
            SpecialistRule(
                "colour-a", "visual", "colour_a", "surface.colour",
                lambda value, _cache: value, 0.9,
            ),
            SpecialistRule(
                "colour-b", "visual", "colour_b", "surface.colour",
                lambda value, _cache: value, 0.9,
            ),
        )
        memory = StructuralMemory()
        interpreter = ActiveVisionInterpreter(
            cache=RollingSensoryCache(2), memory=memory, specialists=rules,
        )
        interpreter.process(token(0, features={"colour_a": "red", "colour_b": "blue"}))
        self.assertEqual(memory.conflict_count, 1)
        self.assertEqual(len(memory.query("entity-1", "surface.colour")), 2)
        self.assertEqual(memory.conflicts()[0]["resolution"], "unresolved")

    def test_intention_activates_only_relevant_specialists(self):
        interpreter = ActiveVisionInterpreter(
            cache=RollingSensoryCache(2),
            memory=StructuralMemory(),
            specialists=default_specialists(),
        )
        active = interpreter.activate_for_predicates(
            ("surface.colour", "motion.horizontal")
        )
        self.assertEqual(active, ("colour", "motion"))


if __name__ == "__main__":
    unittest.main()
