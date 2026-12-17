from __future__ import annotations

import unittest

from experiments.adaptive_observation.adaptive_observer import AdaptiveByteObserver
from experiments.adaptive_observation.pixel009_bridge import to_pixel009_observation_units
from experiments.adaptive_observation.structural_vision_bridge import (
    build_window_priority_hints,
)
from experiments.pixel_multifield.adaptive_observation.lanes import (
    StructuralVisionNoveltyAdapter,
)
from experiments.pixel_multifield.adaptive_observation.tokenizer import AdaptiveTokenizer


class StructuralVisionRuntimeRangeAttentionTests(unittest.TestCase):
    def test_real_online_observer_guides_only_later_unobserved_ranges(self):
        try:
            from structural_vision.streaming import OnlineObserver
        except ImportError:
            self.skipTest("Structural-Vision optional dependency is not installed")

        payload = b"".join((
            bytes([24]) * (8 * 64),
            bytes([61]) * (8 * 64),
            bytes([98]) * (8 * 64),
            bytes([135]) * (8 * 64),
        ))
        planner = AdaptiveByteObserver(
            source_etag='"sv-runtime-v1"',
            source_length=len(payload),
            window_size=64,
        )
        first = planner.plan(budget_bytes=128)
        for index in first.selected_windows:
            start = index * 64
            planner.record(
                plan=first,
                index=index,
                data=payload[start:start + 64],
                response_etag='"sv-runtime-v1"',
            )

        units = to_pixel009_observation_units(
            planner,
            source_id="sv-runtime-range-source",
            source_revision=2,
            ground_version="byte-ground-v1",
            intention_id="inspect-byte-boundaries",
            intention_revision=5,
        )
        tokenizer = AdaptiveTokenizer()
        tokens = tokenizer.push_many(units) + tokenizer.flush()
        self.assertEqual(len(tokens), 2)

        adapter = StructuralVisionNoveltyAdapter(
            observer=OnlineObserver(dimension=32, stream_id="adaptive-range-ci")
        )
        receipts = tuple(adapter.observe(token) for token in tokens)
        hints = build_window_priority_hints(tokens, receipts, window_size=64)
        self.assertTrue(hints.verify())
        self.assertTrue(any(receipt.novelty_ppm > 0 for receipt in receipts))

        guided = planner.plan(
            budget_bytes=128,
            attention_hints=hints.as_mapping(),
            attention_hint_digest=hints.hint_digest,
        )
        self.assertTrue(guided.verify())
        self.assertEqual(guided.attention_hint_digest, hints.hint_digest)
        self.assertTrue(
            any(
                abs(candidate - observed_index) <= 1
                for candidate in guided.selected_windows
                for observed_index, priority in hints.priorities
                if priority == max(value for _index, value in hints.priorities)
            )
        )


if __name__ == "__main__":
    unittest.main()
