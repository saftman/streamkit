import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from streamkit.encoders import get_encoder_profile
from streamkit.relay_config import load_relay_spec


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestRelayCli(unittest.TestCase):
    def write_spec(self, directory, data=None):
        if data is None:
            data = {
                "advertise_host": "relay.example.com",
                "listen_host": "0.0.0.0",
                "rtmp_port": 1935,
                "srt_port": 8890,
                "api_port": 9997,
                "metrics_port": 9998,
                "ingest": [
                    {"name": "main", "forward": ["rtmp://live.example.com/app#topsecretkey123"]},
                    {
                        "name": "backup",
                        "srt_publish_passphrase": "backup-passphrase-123",
                    },
                ],
            }
        spec = Path(directory) / "relay.json"
        spec.write_text(json.dumps(data), encoding="utf-8")
        return spec

    def test_relay_writes_config_and_prints_redacted_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = self.write_spec(tmp)
            out = Path(tmp) / "mediamtx.yml"
            res = run_cli("relay", str(spec), "--out", str(out))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn("topsecretkey123", res.stdout)
            self.assertNotIn("backup-passphrase-123", res.stdout)
            summary = json.loads(res.stdout)
            self.assertEqual(summary["config_path"], str(out))
            self.assertEqual(summary["endpoints"][0]["rtmp_url"], "rtmp://relay.example.com:1935/main")
            self.assertEqual(summary["endpoints"][0]["obs_stream_key"], "main")
            self.assertTrue(summary["endpoints"][1]["srt_passphrase_required"])
            self.assertEqual(summary["metrics_url"], "http://127.0.0.1:9998")
            text = out.read_text(encoding="utf-8")
            self.assertIn('rtmpAddress: "0.0.0.0:1935"', text)
            self.assertIn('srtMinLatency: "120ms"', text)
            self.assertIn("moq: false", text)
            self.assertIn('srtPublishPassphrase: "backup-passphrase-123"', text)
            self.assertIn("topsecretkey123", text)
            self.assertEqual(load_relay_spec(spec).ingest[0].forward[0], "rtmp://live.example.com/app#topsecretkey123")

            again = run_cli("relay", str(spec), "--out", str(out))
            self.assertEqual(again.returncode, 2)
            self.assertIn("refusing to overwrite", again.stderr)

            forced = run_cli("relay", str(spec), "--out", str(out), "--force")
            self.assertEqual(forced.returncode, 0, forced.stderr)

    def test_relay_errors_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "mediamtx.yml"
            missing = run_cli("relay", str(Path(tmp) / "missing.json"), "--out", str(out))
            self.assertEqual(missing.returncode, 2)
            self.assertFalse(out.exists())

            spec = self.write_spec(tmp, {"ingest": [], "unknown": True})
            bad_spec = run_cli("relay", str(spec), "--out", str(out))
            self.assertEqual(bad_spec.returncode, 2)
            self.assertIn("unknown relay spec key", bad_spec.stderr)
            self.assertFalse(out.exists())


class TestEncodersCli(unittest.TestCase):
    def test_list_all_profiles(self):
        res = run_cli("encoders")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertFalse(data["hardware_or_app_tested"])
        self.assertEqual(data["verified_on"], "2026-12-25")
        self.assertEqual(
            [profile["key"] for profile in data["profiles"]],
            ["obs", "moblin", "larix", "irlpro", "belabox", "generic-rtmp-srt"],
        )

    def test_single_profile_and_ingest_filter(self):
        res = run_cli("encoders", "Moblin")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout), get_encoder_profile("moblin").to_dict())
        res = run_cli("encoders", "--ingest", "srt")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["ingest"], "srt")
        keys = [profile["key"] for profile in data["profiles"]]
        self.assertEqual(keys, ["obs", "moblin", "larix", "irlpro", "generic-rtmp-srt"])
        self.assertNotIn("belabox", keys)
        res = run_cli("encoders", "--ingest", "srtla")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["profiles"], [])

    def test_encoder_errors_exit_2(self):
        for args in (
            ("encoders", "unknown"),
            ("encoders", "--ingest", "http"),
            ("encoders", "obs", "--ingest", "srt"),
        ):
            with self.subTest(args=args):
                res = run_cli(*args)
                self.assertEqual(res.returncode, 2)
                self.assertIn("error:", res.stderr)


if __name__ == "__main__":
    unittest.main()
