import unittest

from pixel_token_evidence import analyze_quantized_token_features


class PixelTokenEvidenceTests(unittest.TestCase):
    def test_detects_redundant_and_independent_feature_channels(self):
        tokens = [
            {"token_id": "f0", "features": {"edge": 1.0, "boundary": 2.0, "motion": 0.0}},
            {"token_id": "f1", "features": {"edge": 2.0, "boundary": 4.0, "motion": 1.0}},
            {"token_id": "f2", "features": {"edge": 3.0, "boundary": 6.0, "motion": 0.0}},
        ]
        report = analyze_quantized_token_features(
            tokens, ["edge", "boundary", "motion"], scale=100
        )
        self.assertEqual(report["exact_quantized_feature_rank"], 2)
        self.assertEqual(report["innovative_features"], ["edge", "motion"])
        self.assertEqual(report["redundant_features"], ["boundary"])
        self.assertEqual(report["token_ids"], ["f0", "f1", "f2"])
        self.assertEqual(report["quantization_scale"], 100)

    def test_quantization_scope_is_explicit(self):
        report = analyze_quantized_token_features(
            [{"features": {"x": 0.12345}}, {"features": {"x": 0.23456}}],
            ["x"], scale=100,
        )
        self.assertIn("quantized", report["scope"])

    def test_rejects_nonfinite_and_missing_features(self):
        with self.assertRaises(ValueError):
            analyze_quantized_token_features(
                [{"features": {"x": float("nan")}}], ["x"]
            )
        with self.assertRaises(ValueError):
            analyze_quantized_token_features([{"features": {}}], ["x"])


if __name__ == "__main__":
    unittest.main()
