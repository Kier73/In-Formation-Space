from __future__ import annotations

import hashlib
import unittest

from adaptive_observer import (
    AdaptiveByteObserver,
    ObservationError,
    describe_bytes,
)
from pixel009_bridge import to_pixel009_observation_units
from experiments.pixel_multifield.adaptive_observation.tokenizer import AdaptiveTokenizer


class AdaptiveByteObserverTests(unittest.TestCase):
    def test_integer_signature_is_deterministic_and_bounded(self) -> None:
        first = describe_bytes(b"AAAA")
        self.assertEqual(first, describe_bytes(b"AAAA"))
        self.assertEqual(first.unique_values, 1)
        self.assertEqual(first.mean_q8, ord("A") * 256)
        self.assertEqual(first.printable_ppm, 1_000_000)
        self.assertEqual(first.transition_ppm, 0)

    def test_initial_plan_is_stratified_and_source_bound(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"revision-1"', source_length=4096, window_size=512
        )
        plan = observer.plan(budget_bytes=1024)
        self.assertTrue(plan.verify())
        self.assertEqual(len(plan.selected_windows), 2)
        self.assertEqual(plan.strategy, "stratified-initial")
        self.assertEqual(plan.planned_bytes, 1024)
        self.assertEqual(plan.source_etag, '"revision-1"')

    def test_budget_respects_short_tail_window(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"tail-v1"', source_length=10, window_size=4
        )
        plan = observer.plan(budget_bytes=8)
        self.assertTrue(plan.verify())
        self.assertEqual(plan.planned_bytes, 6)
        self.assertLessEqual(plan.planned_bytes, 8)
        self.assertEqual(plan.selected_windows, (0, 2))

        tail_only = AdaptiveByteObserver(
            source_etag='"tail-v1"', source_length=10, window_size=4
        ).plan(budget_bytes=2)
        self.assertEqual(tail_only.selected_windows, (2,))
        self.assertEqual(tail_only.planned_bytes, 2)

    def test_record_binds_exact_range_revision_and_digest(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"revision-2"', source_length=12, window_size=4
        )
        plan = observer.plan(budget_bytes=4)
        index = plan.selected_windows[0]
        payload = bytes([index + 1]) * 4
        item = observer.record(
            plan=plan, index=index, data=payload, response_etag='"revision-2"'
        )
        self.assertEqual(item.offset, index * 4)
        self.assertEqual(item.length, 4)
        self.assertEqual(item.sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual(observer.receipt()["observed_bytes"], 4)

    def test_changed_or_weak_etag_is_rejected(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"revision-3"', source_length=8, window_size=4
        )
        plan = observer.plan(budget_bytes=4)
        index = plan.selected_windows[0]
        with self.assertRaisesRegex(ObservationError, "ETag changed"):
            observer.record(
                plan=plan, index=index, data=b"data", response_etag='"revision-4"'
            )
        with self.assertRaisesRegex(ObservationError, "strong ETag"):
            AdaptiveByteObserver(
                source_etag='W/"weak"', source_length=8, window_size=4
            )

    def test_wrong_length_and_unplanned_window_are_rejected(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"revision-5"', source_length=12, window_size=4
        )
        plan = observer.plan(budget_bytes=4)
        index = plan.selected_windows[0]
        with self.assertRaisesRegex(ObservationError, "exactly cover"):
            observer.record(
                plan=plan, index=index, data=b"short", response_etag='"revision-5"'
            )
        unselected = next(i for i in range(observer.window_count) if i not in plan.selected_windows)
        with self.assertRaisesRegex(ObservationError, "not selected"):
            observer.record(
                plan=plan, index=unselected, data=b"data", response_etag='"revision-5"'
            )

    def test_second_round_uses_observed_contrast_and_gap(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"revision-6"', source_length=64, window_size=8
        )
        first = observer.plan(budget_bytes=16)
        for index in first.selected_windows:
            payload = (b"A" * 8) if index < 4 else bytes(range(8))
            observer.record(
                plan=first, index=index, data=payload, response_etag='"revision-6"'
            )
        second = observer.plan(budget_bytes=16)
        self.assertTrue(second.verify())
        self.assertEqual(second.strategy, "residual-and-gap-refinement")
        self.assertTrue(set(second.selected_windows).isdisjoint(first.selected_windows))
        self.assertLessEqual(second.planned_bytes, 16)

    def test_plan_tampering_and_conflicting_observation_fail_closed(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"revision-7"', source_length=8, window_size=4
        )
        plan = observer.plan(budget_bytes=4)
        index = plan.selected_windows[0]
        from dataclasses import replace
        tampered = replace(plan, planned_bytes=plan.planned_bytes + 1)
        with self.assertRaisesRegex(ObservationError, "plan digest"):
            observer.record(
                plan=tampered, index=index, data=b"data", response_etag='"revision-7"'
            )
        observer.record(
            plan=plan, index=index, data=b"AAAA", response_etag='"revision-7"'
        )
        with self.assertRaisesRegex(ObservationError, "conflicting observation"):
            observer.record(
                plan=plan, index=index, data=b"BBBB", response_etag='"revision-7"'
            )


    def test_bridge_emits_only_acquired_source_linked_pixel009_units(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"pixel-source-v1"', source_length=32, window_size=8
        )
        plan = observer.plan(budget_bytes=16)
        for index in plan.selected_windows:
            observer.record(
                plan=plan,
                index=index,
                data=bytes([65 + index]) * 8,
                response_etag='"pixel-source-v1"',
            )
        units = to_pixel009_observation_units(
            observer,
            source_id="remote-pixel-stream",
            source_revision=3,
            ground_version="image-byte-ground-v1",
            intention_id="inspect-structure",
            intention_revision=2,
        )
        self.assertEqual(len(units), len(observer.observations))
        self.assertTrue(all(unit.modality == "bytes" for unit in units))
        self.assertTrue(all(unit.kind == "byte-window" for unit in units))
        self.assertTrue(all(unit.source_revision == 3 for unit in units))
        self.assertTrue(all(unit.intention_revision == 2 for unit in units))
        self.assertEqual(
            {unit.frame_digest for unit in units},
            {item.sha256 for item in observer.observations},
        )
        self.assertEqual(
            {unit.sequence for unit in units},
            {item.index for item in observer.observations},
        )
        tokenizer = AdaptiveTokenizer()
        tokens = tokenizer.push_many(units) + tokenizer.flush()
        self.assertEqual(sum(token.resolution_units for token in tokens), len(units))
        self.assertTrue(all(token.verify() for token in tokens))

    def test_bridge_requires_explicit_ground_and_intention_identity(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"pixel-source-v2"', source_length=8, window_size=4
        )
        with self.assertRaisesRegex(ObservationError, "ground_version"):
            to_pixel009_observation_units(
                observer,
                source_id="remote-pixel-stream",
                source_revision=1,
                ground_version=" ",
                intention_id="inspect",
                intention_revision=1,
            )



    def test_high_contrast_interior_gap_outranks_unobserved_edges(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"edge-priority-v1"',
            source_length=32 * 64,
            window_size=64,
        )
        first = observer.plan(budget_bytes=128)
        self.assertEqual(first.selected_windows, (8, 24))
        observer.record(
            plan=first,
            index=8,
            data=bytes([61]) * 64,
            response_etag='"edge-priority-v1"',
        )
        observer.record(
            plan=first,
            index=24,
            data=bytes([98]) * 64,
            response_etag='"edge-priority-v1"',
        )

        second = observer.plan(budget_bytes=128)
        self.assertEqual(second.strategy, "residual-and-gap-refinement")
        self.assertTrue(second.selected_windows)
        self.assertTrue(all(8 < index < 24 for index in second.selected_windows))
        self.assertNotIn(0, second.selected_windows)
        self.assertNotIn(31, second.selected_windows)
        self.assertTrue(second.verify())

    def test_refinement_prefers_midpoint_of_high_contrast_observed_gap(self) -> None:
        observer = AdaptiveByteObserver(
            source_etag='"midpoint-v1"', source_length=56, window_size=8
        )
        first = observer.plan(budget_bytes=16)
        self.assertEqual(first.selected_windows, (1, 5))
        observer.record(
            plan=first, index=1, data=b"A" * 8, response_etag='"midpoint-v1"'
        )
        observer.record(
            plan=first, index=5, data=bytes(range(8)), response_etag='"midpoint-v1"'
        )

        second = observer.plan(budget_bytes=8)
        self.assertEqual(second.selected_windows, (3,))
        self.assertEqual(second.strategy, "residual-and-gap-refinement")
        self.assertTrue(second.verify())


    def test_synthetic_benchmark_compares_equal_budgets_without_universal_claim(self) -> None:
        from benchmark_adaptive_observation import run_benchmark

        result = run_benchmark()
        self.assertEqual(
            result["schema"],
            "ifs.adaptive-observation.synthetic-benchmark.v1",
        )
        self.assertEqual(len(result["fixtures"]), 4)
        for fixture in result["fixtures"].values():
            self.assertTrue(fixture["equal_byte_budget"])
            self.assertEqual(fixture["adaptive"]["bytes_observed"], 512)
            self.assertEqual(fixture["fixed_uniform"]["bytes_observed"], 512)
        aligned = result["fixtures"]["aligned_three_boundaries"]
        self.assertGreater(
            aligned["adaptive"]["boundary_recall_ppm"],
            aligned["fixed_uniform"]["boundary_recall_ppm"],
        )
        offset = result["fixtures"]["offset_three_boundaries"]
        self.assertNotEqual(
            offset["adaptive"]["boundary_recall_ppm"],
            aligned["adaptive"]["boundary_recall_ppm"],
        )
        self.assertIn("not", result["claim_boundary"])

    def test_invalid_inputs_are_rejected(self) -> None:
        with self.assertRaises(ObservationError):
            AdaptiveByteObserver(source_etag='W/"weak"', source_length=10)
        with self.assertRaises(ObservationError):
            AdaptiveByteObserver(source_etag='"ok"', source_length=0)
        with self.assertRaises(ObservationError):
            AdaptiveByteObserver(source_etag='"ok"', source_length=10, window_size=0)
        observer = AdaptiveByteObserver(source_etag='"ok"', source_length=10)
        with self.assertRaises(ObservationError):
            observer.plan(budget_bytes=0)
        with self.assertRaises(ObservationError):
            describe_bytes(b"")


if __name__ == "__main__":
    unittest.main()
