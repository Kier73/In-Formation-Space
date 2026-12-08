"""PIX-007 analytic throughput and finite local benchmark tests."""
from __future__ import annotations

import unittest

from throughput import (
    FrameWorkload,
    ServiceStage,
    ThroughputModelError,
    pipeline_capacity,
    single_lane_ceiling,
    workload_feasibility,
)


class ThroughputMathTests(unittest.TestCase):
    def test_one_nanosecond_per_token_is_one_billion_tokens_per_second(self):
        result = single_lane_ceiling(1, 3)
        self.assertEqual(result["tokens_per_ns"], 1.0)
        self.assertEqual(result["tokens_per_second"], 1_000_000_000)
        self.assertEqual(result["input_bytes_per_second"], 3_000_000_000)

    def test_ten_nanoseconds_per_token_is_one_hundred_million_per_second(self):
        result = single_lane_ceiling(10)
        self.assertEqual(result["tokens_per_second"], 100_000_000)

    def test_pipeline_capacity_is_minimum_stage_capacity(self):
        result = pipeline_capacity((
            ServiceStage("input", 2, workers=1),
            ServiceStage("specialist-a", 10, workers=2),
            ServiceStage("specialist-b", 20, workers=2),
            ServiceStage("shared-memory", 5, workers=1, calls_per_token=4),
        ))
        self.assertAlmostEqual(result["tokens_per_second"], 50_000_000)
        self.assertEqual(result["bottleneck"], "shared-memory")

    def test_workload_rate_and_minimum_service_time(self):
        workload = FrameWorkload("1080p30", 1920, 1080, 30)
        self.assertEqual(workload.tokens_per_frame, 2_073_600)
        self.assertEqual(workload.required_tokens_per_second, 62_208_000)
        self.assertAlmostEqual(
            workload.maximum_single_lane_ns_per_token,
            1_000_000_000 / 62_208_000,
        )
        pipeline = pipeline_capacity((ServiceStage("only", 10),))
        result = workload_feasibility(workload, pipeline, rolling_cache_tokens=4096)
        self.assertFalse(result["sustainable"])
        self.assertAlmostEqual(result["speedup_over_realtime"], 100_000_000 / 62_208_000)

    def test_invalid_stage_fails_closed(self):
        with self.assertRaises(ValueError):
            ServiceStage("negative", -1)

    def test_invalid_pipeline_has_no_implicit_zero_capacity(self):
        with self.assertRaises(ThroughputModelError):
            pipeline_capacity(())


class MeasuredMicrobenchmarkTests(unittest.TestCase):
    def test_active_vision_benchmark_runs_and_reports_scope(self):
        from benchmark import benchmark_active_vision
        result = benchmark_active_vision(tokens_per_batch=16, repetitions=1, cache_tokens=4)
        self.assertGreater(result["median_ns_per_token"], 0)
        self.assertGreater(result["tokens_per_second_from_median"], 0)
        self.assertEqual(result["metrics"]["specialist_count"], 5)
        self.assertIn("excludes external I/O", result["measurement_scope"])


if __name__ == "__main__":
    unittest.main()
