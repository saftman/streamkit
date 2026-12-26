import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamkit import cli
from streamkit.setup import SetupStore


def run_cli(*args, input_text=None):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        capture_output=True,
        text=True,
        check=False,
        input=input_text,
    )


ANSWERS = {
    "deployment": "local",
    "source": "obs",
    "preferred_protocol": "rtmp",
    "advertise_host": "127.0.0.1",
    "stream_key": "cli-secret-key-9876",
    "backup_stream_key": "cli-backup-key-5432",
    "obs_host": "127.0.0.1",
    "obs_port": 4455,
    "obs_password": "cli-obs-password",
    "live_scene": "Live Program",
    "brb_scene": "BRB",
    "connection_lost_scene": "Lost",
    "reconnecting_scene": "Waiting",
    "low_bitrate_kbps": 850,
    "recovery_delay_s": 4,
}


class SetupCliTests(unittest.TestCase):
    def test_non_interactive_setup_saves_config_masks_secrets_and_writes_relay(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            answers = td_path / "answers.json"
            answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
            config = td_path / "setup.json"
            relay = td_path / "mediamtx.yml"

            res = run_cli(
                "setup", "--config", str(config), "--answers", str(answers), "--relay-out", str(relay)
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            payload = json.loads(res.stdout)
            self.assertTrue(payload["configured"])
            self.assertEqual(payload["progress"]["completed"], 5)
            self.assertEqual(payload["config"]["live_scene"], "Live Program")
            self.assertEqual(payload["relay_path"], str(relay))
            for secret in ("cli-secret-key-9876", "cli-backup-key-5432", "cli-obs-password"):
                self.assertNotIn(secret, res.stdout)
                self.assertNotIn(secret, res.stderr)
            self.assertTrue(relay.is_file())
            yaml_text = relay.read_text(encoding="utf-8")
            self.assertIn("cli-secret-key-9876", yaml_text)
            self.assertIn("cli-backup-key-5432", yaml_text)
            stored = SetupStore(config).load()
            self.assertEqual(stored.stream_key, "cli-secret-key-9876")
            self.assertEqual(stored.obs_password, "cli-obs-password")

            res = run_cli("setup", "show", "--config", str(config))
            self.assertEqual(res.returncode, 0, res.stderr)
            shown = json.loads(res.stdout)
            self.assertNotIn("cli-secret-key-9876", res.stdout)
            self.assertNotIn("cli-obs-password", res.stdout)
            self.assertTrue(shown["config"]["stream_key_masked"].endswith("9876"))
            self.assertTrue(shown["test_stream"])

            res = run_cli("setup", "show", "--config", str(config), "--reveal")
            self.assertEqual(res.returncode, 0, res.stderr)
            revealed = json.loads(res.stdout)
            self.assertEqual(
                revealed["endpoints_revealed"]["primary"]["rtmp_url"],
                "rtmp://127.0.0.1:1935/cli-secret-key-9876",
            )
            self.assertEqual(revealed["endpoints_revealed"]["backup"]["obs_stream_key"], "cli-backup-key-5432")
            self.assertIn("cli-secret-key-9876", "\n".join(revealed["test_stream"]))

            res = run_cli("setup", "verify", "--config", str(config), "--no-probe")
            self.assertEqual(res.returncode, 0, res.stderr)
            report = json.loads(res.stdout)
            self.assertEqual(report["status"], "partial")
            self.assertTrue(report["config_valid"])
            self.assertNotIn("cli-secret-key-9876", res.stdout)
            self.assertNotIn("cli-obs-password", res.stdout)
            self.assertIsNone(SetupStore(config).load().verified_at)

            report_path = td_path / "diagnostic.json"
            res = run_cli("setup", "diagnose", "--config", str(config), "--out", str(report_path))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(report_path.is_file())
            report_text = report_path.read_text(encoding="utf-8")
            for secret in ("cli-secret-key-9876", "cli-backup-key-5432", "cli-obs-password"):
                self.assertNotIn(secret, report_text)
            report_data = json.loads(report_text)
            self.assertEqual(report_data["setup"]["stream_key"], "***")

            export_path = td_path / "export.json"
            res = run_cli("setup", "export", "--config", str(config), "--out", str(export_path))
            self.assertEqual(res.returncode, 0, res.stderr)
            export_text = export_path.read_text(encoding="utf-8")
            for secret in ("cli-secret-key-9876", "cli-backup-key-5432", "cli-obs-password"):
                self.assertNotIn(secret, export_text)
            self.assertFalse(json.loads(export_text)["secrets_included"])

            relay2 = td_path / "mediamtx2.yml"
            res = run_cli("setup", "relay", "--config", str(config), "--out", str(relay2))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(relay2.is_file())
            again = run_cli("setup", "relay", "--config", str(config), "--out", str(relay2))
            self.assertEqual(again.returncode, 2)
            self.assertIn("refusing to overwrite", again.stderr)
            forced = run_cli("setup", "relay", "--config", str(config), "--out", str(relay2), "--force")
            self.assertEqual(forced.returncode, 0, forced.stderr)

    def test_show_secrets_flag_reveals_ingest_url(self):
        with tempfile.TemporaryDirectory() as td:
            answers = Path(td) / "answers.json"
            answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
            config = Path(td) / "setup.json"
            res = run_cli(
                "setup", "--config", str(config), "--answers", str(answers), "--show-secrets"
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            payload = json.loads(res.stdout)
            self.assertIn("cli-secret-key-9876", payload["endpoints_revealed"]["primary"]["rtmp_url"])

    def test_setup_errors_exit_2_without_creating_files(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            config = td_path / "setup.json"
            for args in (
                ("setup", "show", "--config", str(config)),
                ("setup", "verify", "--config", str(config), "--no-probe"),
                ("setup", "relay", "--config", str(config), "--out", str(td_path / "m.yml")),
                ("setup", "export", "--config", str(config)),
            ):
                with self.subTest(args=args):
                    res = run_cli(*args)
                    self.assertEqual(res.returncode, 2)
                    self.assertIn("error:", res.stderr)
                    self.assertNotIn("Traceback", res.stderr)

            answers = td_path / "answers.json"
            answers.write_text(json.dumps({"unknown": True}), encoding="utf-8")
            res = run_cli("setup", "--config", str(config), "--answers", str(answers))
            self.assertEqual(res.returncode, 2)
            self.assertIn("unknown setup", res.stderr)
            self.assertFalse(config.exists())

            answers.write_text(json.dumps({**ANSWERS, "advertise_host": "rtmp://bad"}), encoding="utf-8")
            res = run_cli("setup", "--config", str(config), "--answers", str(answers))
            self.assertEqual(res.returncode, 2)
            self.assertIn("advertise_host", res.stderr)
            self.assertFalse(config.exists())

            answers.write_text("{broken", encoding="utf-8")
            res = run_cli("setup", "--config", str(config), "--answers", str(answers))
            self.assertEqual(res.returncode, 2)
            self.assertIn("invalid setup answers JSON", res.stderr)
            self.assertFalse(config.exists())

            answers.write_text("[]", encoding="utf-8")
            res = run_cli("setup", "--config", str(config), "--answers", str(answers))
            self.assertEqual(res.returncode, 2)

            res = run_cli("setup", "--config", str(config), "--answers", str(td_path / "missing.json"))
            self.assertEqual(res.returncode, 2)
            self.assertFalse(config.exists())

            relay = td_path / "existing.yml"
            relay.write_text("keep", encoding="utf-8")
            answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
            res = run_cli(
                "setup", "--config", str(config), "--answers", str(answers), "--relay-out", str(relay)
            )
            self.assertEqual(res.returncode, 2)
            self.assertIn("refusing to overwrite", res.stderr)
            self.assertEqual(relay.read_text(encoding="utf-8"), "keep")

    def test_interactive_wizard_saves_progress_and_summary(self):
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "setup.json"
            # deployment 1, source 3 (OBS), protocol 1 (rtmp), default ingest values,
            # keep key, no backup, defaults for OBS, no TLS, blank password, do not
            # test OBS, default scenes/thresholds/delay, skip verify, skip relay, skip secrets.
            answers = [
                "1",
                "3",
                "1",
                "",
                "",
                "",
                "",
                "",
                "n",
                "",
                "",
                "n",
                "n",
                "",
                "",
                "",
                "",
                "",
                "",
                "n",
                "n",
                "n",
            ]
            output = io.StringIO()
            with mock.patch("builtins.input", side_effect=answers), mock.patch(
                "streamkit.cli.getpass.getpass", return_value=""
            ), contextlib.redirect_stdout(output):
                code = cli.main(["setup", "init", "--config", str(config_path)])
            self.assertEqual(code, 0, output.getvalue())
            text = output.getvalue()
            self.assertIn("StreamKit setup wizard", text)
            self.assertIn("Step 1/6", text)
            self.assertIn("Progress saved:", text)
            stored = SetupStore(config_path).load()
            self.assertEqual(stored.deployment, "local")
            self.assertEqual(stored.source, "obs")
            self.assertEqual(stored.preferred_protocol, "rtmp")
            self.assertEqual(stored.live_scene, "Ingest")
            self.assertEqual(stored.stream_key, "main")
            self.assertIsNone(stored.backup_stream_key)
            self.assertEqual(
                stored.completed_steps,
                ("deployment", "source", "ingest", "obs", "automation"),
            )
            summary, _ = json.JSONDecoder().raw_decode(text[text.index("{\n  \"configured\"") :])
            self.assertEqual(summary["progress"]["completed"], 5)
            self.assertNotIn("endpoints_revealed", summary)


if __name__ == "__main__":
    unittest.main()
