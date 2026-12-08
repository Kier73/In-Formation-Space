import unittest

from run_experiment import (
    decode_channels, decode_exact_tiles, decode_pixels,
    encode_channels, encode_exact_tiles, encode_pixels,
    make_pair_patterns, pixel_histogram, raster_shape, run,
    tile_means,
)


class PixelTokenAblationTests(unittest.TestCase):
    def test_exact_groupings_round_trip(self):
        raster, _ = make_pair_patterns()
        h, w = raster_shape(raster)
        self.assertEqual(decode_channels(encode_channels(raster), h, w), raster)
        self.assertEqual(decode_pixels(encode_pixels(raster), h, w), raster)
        self.assertEqual(decode_exact_tiles(encode_exact_tiles(raster), h, w), raster)

    def test_exact_groupings_reduce_positions_not_sample_payload(self):
        result = run()["grouping"]
        enc = {x["name"]: x for x in result["encodings"]}
        self.assertEqual(enc["scalar_channel_sequence"]["token_count"], 192)
        self.assertEqual(enc["rgb_pixel_triplets"]["token_count"], 64)
        self.assertEqual(enc["addressed_exact_2x2_tiles"]["token_count"], 16)
        payloads = {
            enc[name]["payload_bits"] for name in (
                "scalar_channel_sequence", "rgb_pixel_triplets",
                "addressed_exact_2x2_tiles",
            )
        }
        self.assertEqual(len(payloads), 1)

    def test_conditional_chain_uses_correlated_channels(self):
        cases = run()["channel_factorization"]["cases"]
        correlated = cases["correlated_grayscale"]
        independent = cases["independent_channels"]
        self.assertGreater(correlated["conditional_advantage_bits_per_sample"], 3.5)
        self.assertAlmostEqual(
            independent["conditional_advantage_bits_per_sample"], 0.0, places=9
        )

    def test_spatial_summaries_can_collapse_different_patterns(self):
        horizontal, vertical = make_pair_patterns()
        self.assertNotEqual(encode_pixels(horizontal), encode_pixels(vertical))
        self.assertEqual(pixel_histogram(horizontal), pixel_histogram(vertical))
        self.assertEqual(tile_means(horizontal), tile_means(vertical))

    def test_same_ground_supports_different_intention_sufficiency(self):
        spatial = run()["spatial_structure"]
        presence = spatial["coarse_presence_intention"]["sufficient_representations_on_this_two_case_challenge"]
        orientation = spatial["orientation_intention"]["sufficient_representations_on_this_two_case_challenge"]
        self.assertTrue(presence["pixel_histogram"])
        self.assertFalse(orientation["pixel_histogram"])
        self.assertFalse(orientation["2x2_tile_means"])
        self.assertTrue(orientation["addressed_exact_tiles"])


if __name__ == "__main__":
    unittest.main()
