from __future__ import annotations

from dataclasses import replace
import unittest

from experiments.adaptive_observation.adaptive_observer import (
    AdaptiveByteObserver,
    ObservationError,
)
from experiments.adaptive_observation.pixel009_bridge import (
    to_pixel009_observation_units,
)
from experiments.adaptive_observation.structural_vision_bridge import (
    _window_index,
    build_window_priority_hints,
)
from experiments.pixel_multifield.adaptive_observation.contracts import NoveltyReceipt
from experiments.pixel_multifield.adaptive_observation.tokenizer import AdaptiveTokenizer


class StructuralVisionRangeAttentionTests(unittest.TestCase):
    def make_observer_and_tokens(self):
        payload = b"".join((
            bytes([61]) * (8 * 64),
            bytes([98]) * (16 * 64),
            bytes([135]) * (8 * 64),
        ))
        observer = AdaptiveByteObserver(
            source_etag='"sv-range-v1"',
            source_length=len(payload),
            window_size=64,
        )
        first = observer.plan(budget_bytes=128)
        self.assertEqual(first.selected_windows, (8, 24))
        for index in first.selected_windows:
            start = index * 64
            observer.record(
                plan=first,
                index=index,
                data=payload[start:start + 64],
                response_etag='"sv-range-v1"',
            )
        units = to_pixel009_observation_units(
            observer,
            source_id="sv-range-source",
            source_revision=7,
            ground_version="byte-ground-v2",
            intention_id="inspect-structural-transitions",
            intention_revision=3,
        )
        tokenizer = AdaptiveTokenizer()
        tokens = tokenizer.push_many(units) + tokenizer.flush()
        self.assertEqual(len(tokens), 2)
        return observer, tokens

    @staticmethod
    def receipt(token, novelty_ppm):
        return NoveltyReceipt(
            token_id=token.token_id,
            stream_id="structural-vision-byte-stream",
            sequence=token.last_sequence + 1,
            route="NOVEL" if novelty_ppm >= 750_000 else "ROUTINE",
            residual=0.8 if novelty_ppm else 0.0,
            surprise_ratio=4.2 if novelty_ppm else 1.0,
            novelty_ppm=novelty_ppm,
            settled=False,
            source_revision_id=token.source_revision_id,
            ground_version=token.ground_version,
            intention_id=token.intention_id,
            intention_revision=token.intention_revision,
        )

    def test_novelty_receipts_prioritize_nearby_unobserved_windows(self):
        observer, tokens = self.make_observer_and_tokens()
        hints = build_window_priority_hints(
            tokens,
            (self.receipt(tokens[0], 1_000_000), self.receipt(tokens[1], 0)),
            window_size=64,
        )
        self.assertTrue(hints.verify())
        self.assertEqual(dict(hints.priorities), {8: 1_000_000, 24: 0})

        baseline = observer.plan(budget_bytes=128)
        guided = observer.plan(
            budget_bytes=128,
            attention_hints=hints.as_mapping(),
            attention_hint_digest=hints.hint_digest,
        )
        self.assertTrue(baseline.verify())
        self.assertTrue(guided.verify())
        self.assertEqual(guided.attention_hint_digest, hints.hint_digest)
        self.assertTrue(
            any(abs(index - 8) <= 1 for index in guided.selected_windows)
        )
        self.assertNotEqual(guided.selected_windows, baseline.selected_windows)

    def test_stale_novelty_receipt_cannot_cross_intention_revision(self):
        _observer, tokens = self.make_observer_and_tokens()
        stale = replace(
            self.receipt(tokens[0], 900_000),
            intention_revision=tokens[0].intention_revision + 1,
        )
        with self.assertRaisesRegex(ValueError, "context differs"):
            build_window_priority_hints(
                tokens, (stale,), window_size=64
            )

    def test_hints_cannot_reference_unobserved_windows(self):
        observer, _tokens = self.make_observer_and_tokens()
        with self.assertRaisesRegex(ObservationError, "already observed"):
            observer.plan(
                budget_bytes=128,
                attention_hints={7: 1_000_000},
                attention_hint_digest="a" * 64,
            )

    def test_evidence_locator_must_match_token_source_id(self):
        with self.assertRaisesRegex(ValueError, "another source"):
            _window_index(
                "source-range://different-source/etag/\\\"v1\\\"/bytes/512/64",
                64,
                "sv-range-source",
            )

    def test_hint_digest_is_required_and_bound_into_plan(self):
        observer, _tokens = self.make_observer_and_tokens()
        with self.assertRaisesRegex(ObservationError, "require a lowercase SHA-256"):
            observer.plan(budget_bytes=128, attention_hints={8: 500_000})
        with self.assertRaisesRegex(ObservationError, "requires attention_hints"):
            observer.plan(budget_bytes=128, attention_hint_digest="a" * 64)


if __name__ == "__main__":
    unittest.main()
