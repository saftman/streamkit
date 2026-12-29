import json
import subprocess
import sys
import unittest
from pathlib import Path

from streamkit.ingest import Ingest, mask_ingest, mask_secret, parse_ingest

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


class IngestHardeningTests(unittest.TestCase):
    def test_latency_zero_valid_and_invalid_values_are_secret_safe(self):
        self.assertEqual(parse_ingest("srt://relay.example.com?latency=0").latency_ms, 0)
        self.assertEqual(parse_ingest("srt://relay.example.com?latency=150").latency_ms, 150)
        self.assertIsNone(parse_ingest("srt://relay.example.com?latency=").latency_ms)
        cases = {
            "latency=-1": "latency must not be negative",
            "latency=-150": "latency must not be negative",
            "latency=12.5": "latency must be a whole number of milliseconds",
            "latency=fast": "latency must be a whole number of milliseconds",
            "latency=nan": "latency must be a whole number of milliseconds",
            "latency=NaN": "latency must be a whole number of milliseconds",
            "latency=inf": "latency must be a whole number of milliseconds",
            "latency=-inf": "latency must be a whole number of milliseconds",
            "latency=Infinity": "latency must be a whole number of milliseconds",
            "latency=1e3": "latency must be a whole number of milliseconds",
            "latency=%2B10": "latency must be a whole number of milliseconds",
        }
        for query, expected in cases.items():
            url = f"srt://relay.example.com?streamid=private-stream-key&{query}"
            with self.subTest(query=query):
                with self.assertRaises(ValueError) as ctx:
                    parse_ingest(url)
                self.assertIn(expected, str(ctx.exception))
                self.assertNotIn("private-stream-key", str(ctx.exception))
                self.assertNotIn(query.split("=", 1)[1], str(ctx.exception))

    def test_duplicate_known_parameters_rejected_while_unknown_are_preserved(self):
        known = [
            "mode=caller&mode=listener",
            "latency=100&latency=150",
            "streamid=one&streamid=two",
            "passphrase=one&passphrase=two",
            "key=one&key=two",
            "token=one&token=two",
        ]
        for query in known:
            url = f"srt://relay.example.com?{query}"
            with self.subTest(query=query):
                with self.assertRaisesRegex(ValueError, "duplicate SRT query parameter") as ctx:
                    parse_ingest(url)
                self.assertNotIn("one", str(ctx.exception))
                self.assertNotIn("two", str(ctx.exception))
                with self.assertRaises(ValueError):
                    mask_ingest(url)

        # Unknown parameters (repeated or not) do not change parse output and
        # are preserved by mask.
        parsed = parse_ingest("srt://relay.example.com?streamid=abc&foo=1&foo=2&mode=listener")
        self.assertEqual(parsed, Ingest("srt", "relay.example.com", 6000, "abc", "listener", None))
        masked = mask_ingest("srt://relay.example.com?streamid=abc12345&foo=1&foo=2&mode=listener")
        self.assertIn("foo=1&foo=2", masked)
        self.assertIn("mode=listener", masked)
        self.assertNotIn("abc12345", masked)
        # Parameter names stay case-sensitive: an upper-case duplicate-looking
        # unknown key is left alone and does not override the lower-case key.
        parsed = parse_ingest("srt://relay.example.com?streamid=abc&MODE=listener")
        self.assertEqual(parsed.mode, "caller")
        self.assertEqual(parsed.target, "abc")

        # RTMP query is not interpreted by parse; duplicate secret keys are
        # still masked by mask.
        rtmp = "rtmp://live.example.com/app/private-key?token=abc12345&token=def67890"
        self.assertEqual(parse_ingest(rtmp).target, "app/private-key")
        masked = mask_ingest(rtmp)
        self.assertNotIn("abc12345", masked)
        self.assertNotIn("def67890", masked)
        self.assertEqual(masked.count("token="), 2)

    def test_ipv6_bracketed_hosts_and_zone_identifiers(self):
        parsed = parse_ingest("srt://[2001:db8::1]:6000?streamid=abc&latency=80")
        self.assertEqual(parsed, Ingest("srt", "2001:db8::1", 6000, "abc", "caller", 80))
        self.assertEqual(parse_ingest("rtmp://[2001:db8::1]/live/key").host, "2001:db8::1")
        self.assertEqual(parse_ingest("srtla://[2001:db8::1]?streamid=x").port, 5000)

        zoned = "srt://[fe80::1%25eth0]:6000?streamid=private-key-123&latency=150"
        parsed = parse_ingest(zoned)
        self.assertEqual(parsed.scheme, "srt")
        self.assertEqual(parsed.host, "fe80::1%25eth0")
        self.assertEqual(parsed.port, 6000)
        self.assertEqual(parsed.target, "private-key-123")
        masked = mask_ingest(zoned)
        self.assertNotIn("private-key-123", masked)
        self.assertTrue(masked.startswith("srt://[fe80::1%25eth0]:6000?"))
        self.assertIn("latency=150", masked)
        self.assertIn("streamid=", masked)

        # A raw percent sign in the zone ID is tolerated by the URL splitter
        # and preserved by parse/mask instead of crashing.
        raw_zone = "srt://[fe80::1%eth0]:6000?streamid=abc123"
        self.assertEqual(parse_ingest(raw_zone).host, "fe80::1%eth0")
        self.assertTrue(mask_ingest(raw_zone).startswith("srt://[fe80::1%eth0]:6000"))

        for bad in (
            "rtmp://[2001:db8::1/live/key",
            "srt://[2001:db8::1",
            "srt://[2001:db8::1]:0?streamid=x",
            "srt://[2001:db8::1]:70000?streamid=x",
        ):
            with self.subTest(url=bad):
                with self.assertRaises(ValueError):
                    parse_ingest(bad)

    def test_percent_encoded_keys_and_reserved_characters_round_trip(self):
        rtmp = "rtmp://live.example.com/app/key%2Fwith%20space%3F%26%3D"
        parsed = parse_ingest(rtmp)
        self.assertEqual(parsed.target, "app/key%2Fwith%20space%3F%26%3D")
        masked = mask_ingest(rtmp)
        self.assertNotIn("key%2Fwith", masked)
        self.assertTrue(masked.startswith("rtmp://live.example.com/app/"))
        self.assertEqual(parse_ingest(masked).target, masked.split("rtmp://live.example.com/", 1)[1])

        srt = "srt://relay.example.com:8890?streamid=publish%3Alive%2Fdemo%26x%3D1&latency=150&mode=caller"
        parsed = parse_ingest(srt)
        self.assertEqual(parsed.target, "publish:live/demo&x=1")
        masked = mask_ingest(srt)
        self.assertNotIn("live%2Fdemo", masked)
        self.assertIn("latency=150", masked)
        self.assertIn("mode=caller", masked)
        # Re-parsing the masked URL keeps a valid shape and a masked target.
        reparsed = parse_ingest(masked)
        self.assertEqual(reparsed.target, mask_secret("publish:live/demo&x=1"))
        self.assertEqual(reparsed.latency_ms, 150)

    def test_port_mode_and_url_errors_never_echo_raw_values(self):
        cases = [
            ("rtmp://example.org:privateport/app/private-key", "privateport", "port must be a number between 1 and 65535"),
            ("srt://example.org:privateport?streamid=private-key", "privateport", "port must be a number between 1 and 65535"),
            ("srt://example.org:70000?streamid=private-key", "private-key", "port must be a number between 1 and 65535"),
            ("srt://example.org?mode=private-value&streamid=private-key", "private-value", "invalid SRT mode (expected caller, listener or rendezvous)"),
            ("rtmp://[2001:db8::1/live/private-key", "private-key", "invalid ingest URL"),
        ]
        for url, secret, expected in cases:
            with self.subTest(url=url):
                with self.assertRaises(ValueError) as ctx:
                    parse_ingest(url)
                message = str(ctx.exception)
                self.assertIn(expected, message)
                self.assertNotIn(secret, message)
                self.assertNotIn("private-key", message)

        # port 0 behavior from #59 is unchanged.
        with self.assertRaisesRegex(ValueError, r"port out of range: 0"):
            parse_ingest("srt://host:0?streamid=x")

    def test_cli_masked_parse_stays_private(self):
        for url in (
            "srt://example.org?latency=-1&streamid=private-key",
            "srt://example.org?streamid=a&streamid=private-key",
            "srt://example.org?mode=private-value&streamid=private-key",
            "rtmp://example.org:private-port/app/private-key",
        ):
            with self.subTest(url=url):
                res = run_cli("parse", "--mask", url)
                self.assertEqual(res.returncode, 2)
                self.assertEqual(res.stdout, "")
                self.assertNotIn("private", res.stderr)

        res = run_cli("parse", "srt://relay.example.com?streamid=abc&latency=0")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["latency_ms"], 0)
        res = run_cli("parse", "srt://relay.example.com?streamid=abc&latency=-1")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(res.stdout, "")
        self.assertIn("latency must not be negative", res.stderr)
        self.assertNotIn("abc", res.stderr)


if __name__ == "__main__":
    unittest.main()
