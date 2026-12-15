import unittest
from observer_kernel import byte_window_anomaly_index, git_blob_sha1, validate_strong_etag_range

class TestForgedByteDagObserver(unittest.TestCase):
    def test_etag_and_anomaly_attention(self) -> None:
        ok = validate_strong_etag_range('"v1"', 0, 127, 1024)
        self.assertTrue(ok["admitted"])
        self.assertEqual(ok["span_bytes"], 128)
        weak = validate_strong_etag_range('W/"v1"', 0, 127, 1024)
        self.assertFalse(weak["admitted"])
        payload = (b"A" * 32) + bytes(range(32, 64)) + (b"A" * 32)
        res = byte_window_anomaly_index(payload, window_size=32)
        self.assertEqual(res["top_window_index"], 1)
        self.assertEqual(res["git_blob_sha1"], git_blob_sha1(payload))

if __name__ == "__main__":
    unittest.main()
