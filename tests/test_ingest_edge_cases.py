import unittest

from streamkit.ingest import mask_ingest, parse_ingest


class ZeroPortTests(unittest.TestCase):
    def test_zero_port_is_rejected_for_all_schemes(self):
        urls = (
            "rtmp://live.example.com:0/live/key",
            "rtmps://live.example.com:0/live/key",
            "srt://gw.example.com:0?latency=100",
            "srtla://gw.example.com:0",
        )
        for url in urls:
            with self.subTest(url=url):
                with self.assertRaises(ValueError) as caught:
                    parse_ingest(url)
                self.assertIn("port out of range", str(caught.exception))

    def test_missing_port_still_uses_the_default(self):
        self.assertEqual(parse_ingest("rtmp://live.example.com/live/key").port, 1935)
        self.assertEqual(parse_ingest("rtmps://live.example.com/live/key").port, 443)
        self.assertEqual(parse_ingest("srt://gw.example.com?latency=100").port, 6000)
        self.assertEqual(parse_ingest("srtla://gw.example.com").port, 5000)

    def test_explicit_port_is_kept(self):
        self.assertEqual(parse_ingest("rtmp://live.example.com:1936/live/key").port, 1936)


class RtmpQueryMaskingTests(unittest.TestCase):
    def test_rtmp_keeps_query_and_masks_secrets(self):
        masked = mask_ingest(
            "rtmp://alice:pw123456@live.example.com/live/abcdef123456"
            "?token=supersecret&region=eu&key=anothersecret"
        )
        self.assertNotIn("pw123456", masked)
        self.assertNotIn("abcdef123456", masked)
        self.assertNotIn("supersecret", masked)
        self.assertNotIn("anothersecret", masked)
        self.assertIn("region=eu", masked)
        self.assertIn("@live.example.com/live/", masked)


if __name__ == "__main__":
    unittest.main()
