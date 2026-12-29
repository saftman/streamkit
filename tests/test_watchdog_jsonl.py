import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from streamkit.watchdog import (
    HeartbeatSample,
    StreamWatchdog,
    WatchRunSummary,
    parse_jsonl_heartbeat,
)

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, stdin=None):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


class WatchdogJsonlTests(unittest.TestCase):
    def write_log(self, directory, lines):
        path = Path(directory) / "heartbeats.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_jsonl_file_replay_with_json_events_and_summary(self):
        lines = [
            "",
            '{"timestamp": 0, "ok": true, "label": "start", "source": "phone"}',
            '{"timestamp": 6, "ok": false, "source": "phone"}',
            '{"timestamp": 11, "ok": false}',
            '{"timestamp": 12, "ok": true}',
            '{"timestamp": 15, "ok": true}',
            "",
        ]
        with tempfile.TemporaryDirectory() as td:
            path = self.write_log(td, lines)
            plain = run_cli("watchdog", "--heartbeats", str(path), "--drop-after", "5", "--recover-after", "3")
            self.assertEqual(plain.returncode, 0, plain.stderr)
            self.assertEqual(plain.stdout, "show_brb\nhide_brb\n")
            self.assertEqual(plain.stderr, "")

            res = run_cli(
                "watchdog", "--heartbeats", str(path),
                "--drop-after", "5", "--recover-after", "3", "--json",
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
            self.assertEqual(
                out["events"],
                [
                    {"action": "show_brb", "timestamp": 11.0, "line": 4, "label": None, "source": None},
                    {"action": "hide_brb", "timestamp": 15.0, "line": 6, "label": None, "source": None},
                ],
            )
            self.assertEqual(
                out["summary"],
                {
                    "total_samples": 5,
                    "up_count": 3,
                    "down_count": 2,
                    "transitions": 2,
                    "first_timestamp": 0.0,
                    "last_timestamp": 15.0,
                    "downtimes": [
                        {
                            "start": 6.0,
                            "end": 12.0,
                            "duration_s": 6.0,
                            "ongoing": False,
                            "label": None,
                            "source": "phone",
                        }
                    ],
                },
            )

    def test_stdin_jsonl_and_events_preserve_trigger_metadata(self):
        lines = "\n".join(
            [
                '{"timestamp": 1, "ok": false, "label": "drop", "source": "modem"}',
                '{"timestamp": 6, "ok": false}',
            ]
        ) + "\n"
        res = run_cli("watchdog", "--heartbeats", "-", "--drop-after", "5", "--json", stdin=lines)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out["events"][0]["action"], "show_brb")
        self.assertEqual(out["events"][0]["timestamp"], 6.0)
        self.assertEqual(out["events"][0]["line"], 2)
        summary = out["summary"]
        self.assertEqual(summary["total_samples"], 2)
        self.assertEqual(summary["up_count"], 0)
        self.assertEqual(summary["down_count"], 2)
        self.assertEqual(summary["transitions"], 0)
        self.assertEqual(summary["first_timestamp"], 1.0)
        self.assertEqual(summary["last_timestamp"], 6.0)
        self.assertEqual(
            summary["downtimes"],
            [
                {
                    "start": 1.0,
                    "end": None,
                    "duration_s": None,
                    "ongoing": True,
                    "label": "drop",
                    "source": "modem",
                }
            ],
        )

    def test_single_sample_and_empty_input_summaries(self):
        with tempfile.TemporaryDirectory() as td:
            path = self.write_log(td, ['{"timestamp": 42, "ok": true}'])
            res = run_cli("watchdog", "--heartbeats", str(path), "--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
            self.assertEqual(out["events"], [])
            self.assertEqual(
                out["summary"],
                {
                    "total_samples": 1,
                    "up_count": 1,
                    "down_count": 0,
                    "transitions": 0,
                    "first_timestamp": 42.0,
                    "last_timestamp": 42.0,
                    "downtimes": [],
                },
            )

            empty = self.write_log(td, [""])
            res = run_cli("watchdog", "--heartbeats", str(empty), "--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
            self.assertEqual(out["events"], [])
            self.assertEqual(
                out["summary"],
                {
                    "total_samples": 0,
                    "up_count": 0,
                    "down_count": 0,
                    "transitions": 0,
                    "first_timestamp": None,
                    "last_timestamp": None,
                    "downtimes": [],
                },
            )

    def test_alternating_counts_transitions_and_closed_downtime(self):
        with tempfile.TemporaryDirectory() as td:
            lines = [
                '{"timestamp": 0, "ok": true}',
                '{"timestamp": 1, "ok": false}',
                '{"timestamp": 2, "ok": true}',
                '{"timestamp": 4, "ok": false}',
                '{"timestamp": 5, "ok": false}',
                '{"timestamp": 9, "ok": true}',
            ]
            path = self.write_log(td, lines)
            res = run_cli("watchdog", "--heartbeats", str(path), "--drop-after", "100", "--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            summary = json.loads(res.stdout)["summary"]
            self.assertEqual(summary["total_samples"], 6)
            self.assertEqual((summary["up_count"], summary["down_count"]), (3, 3))
            self.assertEqual(summary["transitions"], 4)
            self.assertEqual(
                summary["downtimes"],
                [
                    {"start": 1.0, "end": 2.0, "duration_s": 1.0, "ongoing": False, "label": None, "source": None},
                    {"start": 4.0, "end": 9.0, "duration_s": 5.0, "ongoing": False, "label": None, "source": None},
                ],
            )

    def test_malformed_jsonl_reports_line_numbers_without_echoing_content(self):
        bad_lines = [
            ('{"timestamp": 0, "ok": true}\nsecret-broken', "secret-broken", "line 2: invalid JSON"),
            ("[1, 2]", None, "line 1: expected a JSON object"),
            ('{"ok": true}', None, "line 1: missing required field 'timestamp'"),
            ('{"timestamp": 0}', None, "line 1: missing required field 'ok'"),
            ('{"timestamp": "soon", "ok": true}', None, "line 1: field 'timestamp' must be a finite number"),
            ('{"timestamp": true, "ok": true}', None, "line 1: field 'timestamp' must be a finite number"),
            ('{"timestamp": NaN, "ok": true}', None, "line 1: field 'timestamp' must be a finite number"),
            ('{"timestamp": Infinity, "ok": true}', None, "line 1: field 'timestamp' must be a finite number"),
            ('{"timestamp": 0, "ok": "yes"}', None, "line 1: field 'ok' must be a boolean"),
            ('{"timestamp": 0, "ok": true, "label": 5}', None, "line 1: field 'label' must be a string"),
            ('{"timestamp": 0, "ok": true, "source": []}', None, "line 1: field 'source' must be a string"),
            ('{"timestamp": 0, "ok": true, "unknown": "secret-value"}', "secret-value", "line 1: unknown field"),
            ('{"timestamp": 0, "ok": true}\n{"timestamp": -1, "ok": true}', None, "line 2: timestamps must not go backwards"),
        ]
        for content, secret, expected in bad_lines:
            with self.subTest(content=content):
                with tempfile.TemporaryDirectory() as td:
                    path = Path(td) / "bad.jsonl"
                    path.write_text(content + "\n", encoding="utf-8")
                    res = run_cli("watchdog", "--heartbeats", str(path), "--json")
                    self.assertEqual(res.returncode, 2)
                    self.assertEqual(res.stdout, "")
                    self.assertIn(expected, res.stderr)
                    if secret:
                        self.assertNotIn(secret, res.stderr)

    def test_missing_and_directory_heartbeat_paths_and_incompatible_flags(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.jsonl"
            res = run_cli("watchdog", "--heartbeats", str(missing))
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("not found", res.stderr)
            res = run_cli("watchdog", "--heartbeats", td)
            self.assertEqual(res.returncode, 2)
            self.assertIn("not a file", res.stderr)
            path = self.write_log(td, ['{"timestamp": 0, "ok": true}'])
            res = run_cli("watchdog", "--heartbeats", str(path), "--silence-timeout", "1")
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("--silence-timeout", res.stderr)

    def test_text_input_json_output_and_existing_errors_unchanged(self):
        res = run_cli("watchdog", "--drop-after", "5", "--json", stdin="0 ok\n6 fail\n11 fail\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out["events"][0]["action"], "show_brb")
        self.assertEqual(out["events"][0]["line"], 3)
        self.assertIsNone(out["events"][0]["label"])
        self.assertEqual(out["summary"]["total_samples"], 3)
        self.assertEqual(out["summary"]["transitions"], 1)
        self.assertEqual(out["summary"]["downtimes"][0]["start"], 6.0)

        res = run_cli("watchdog", "--json", stdin="0 maybe\n")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(res.stdout, "")
        self.assertIn("error: line 1: invalid status 'maybe'", res.stderr)

        res = run_cli("watchdog", stdin="0 ok\n6 fail\n11 fail\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "show_brb\n")

    def test_library_helpers(self):
        sample = parse_jsonl_heartbeat('{"timestamp": 2, "ok": false, "label": "x"}', 3)
        self.assertEqual(sample, HeartbeatSample(2.0, False, 3, "x", None))
        self.assertIsNone(parse_jsonl_heartbeat("   \n", 1))
        summary = WatchRunSummary()
        dog = StreamWatchdog(drop_after_s=2, recover_after_s=1)
        actions = []
        for ts, ok in [(0, True), (1, False), (3, False), (4, True), (5, True)]:
            s = HeartbeatSample(float(ts), ok, ts + 1)
            summary.add(s)
            action = dog.update(s.timestamp, s.ok)
            if action:
                actions.append(action)
        self.assertEqual(actions, ["show_brb", "hide_brb"])
        data = summary.to_dict()
        self.assertEqual(data["total_samples"], 5)
        self.assertEqual(data["transitions"], 2)
        self.assertEqual(data["downtimes"][0]["duration_s"], 3.0)


if __name__ == "__main__":
    unittest.main()
