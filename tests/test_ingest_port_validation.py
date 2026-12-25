import unittest

from streamkit.ingest import parse_ingest


class IngestPortValidationTests(unittest.TestCase):
    def test_port_zero_is_rejected(self) -> None:
        urls = [
            "rtmp://host:0/app/key",
            "rtmps://host:0/app/key",
            "srt://host:0?streamid=x",
            "srtla://host:0?streamid=x",
        ]
        for url in urls:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    parse_ingest(url)

    def test_missing_port_uses_scheme_default(self) -> None:
        self.assertEqual(parse_ingest("rtmp://host/app/key").port, 1935)
        self.assertEqual(parse_ingest("rtmps://host/app/key").port, 443)
        self.assertEqual(parse_ingest("srt://host?streamid=x").port, 6000)
        self.assertEqual(parse_ingest("srtla://host?streamid=x").port, 5000)


if __name__ == "__main__":
    unittest.main()
