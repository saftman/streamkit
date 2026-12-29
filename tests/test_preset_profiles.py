import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from streamkit.presets import (
    PORTRAIT_PRESETS,
    PRESETS,
    SQUARE_PRESETS,
    PresetProfile,
    load_profiles,
)

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


class PresetProfileTests(unittest.TestCase):
    def write_profile(self, directory, data):
        path = Path(directory) / "profiles.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_load_profiles_valid_with_defaults_and_full_entry(self):
        with tempfile.TemporaryDirectory() as td:
            path = self.write_profile(
                td,
                {
                    "presets": [
                        {
                            "name": "venue-900p48",
                            "width": 1600,
                            "height": 900,
                            "fps": 48,
                            "bitrate_kbps": 4600,
                        },
                        {
                            "name": "backup-720p30",
                            "width": 1280,
                            "height": 720,
                            "fps": 30,
                            "bitrate_kbps": 3000,
                            "min_bitrate_kbps": 2200,
                            "max_bitrate_kbps": 3500,
                            "headroom_percent": 15,
                        },
                    ]
                },
            )
            before = (tuple(PRESETS), tuple(PORTRAIT_PRESETS), tuple(SQUARE_PRESETS))
            profiles = load_profiles(path)
            self.assertEqual(len(profiles), 2)
            first = profiles[0]
            self.assertEqual(
                (first.name, first.width, first.height, first.fps, first.bitrate_kbps),
                ("venue-900p48", 1600, 900, 48, 4600),
            )
            self.assertIsNone(first.min_bitrate_kbps)
            self.assertIsNone(first.max_bitrate_kbps)
            self.assertEqual(first.headroom_percent, 10)
            self.assertEqual(first.total_kbps, 4760)
            self.assertEqual(profiles[1].min_bitrate_kbps, 2200)
            self.assertEqual(profiles[1].max_bitrate_kbps, 3500)
            self.assertEqual(profiles[1].headroom_percent, 15)
            self.assertEqual(first.source, "custom")
            self.assertEqual(first.to_dict()["source"], "custom")
            self.assertEqual(
                (tuple(PRESETS), tuple(PORTRAIT_PRESETS), tuple(SQUARE_PRESETS)), before
            )

    def test_missing_and_malformed_files(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.json"
            with self.assertRaisesRegex(ValueError, "not found"):
                load_profiles(missing)
            with self.assertRaisesRegex(ValueError, "not a file"):
                load_profiles(td)
            bad = Path(td) / "bad.json"
            bad.write_text('{"presets": [ "secret-free-but-broken"', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid profiles JSON") as ctx:
                load_profiles(bad)
            self.assertIn("line 1", str(ctx.exception))
            bad.write_bytes(b"\xff\xfe")
            with self.assertRaisesRegex(ValueError, "UTF-8"):
                load_profiles(bad)

    def test_schema_and_range_errors_name_entry_and_field_without_leaking_values(self):
        cases = [
            ({"presets": [], "extra": "private-note"}, "top-level"),
            ({}, "presets"),
            ({"presets": {}}, "array"),
            ({"presets": ["private-note"]}, "presets[0]"),
            ({"presets": [{"name": "a", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000, "unknown": "private-note"}]}, "unknown field"),
            ({"presets": [{"width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000}]}, "name"),
            ({"presets": [{"name": "", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000}]}, "name"),
            ({"presets": [{"name": " padded ", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000}]}, "whitespace"),
            ({"presets": [{"name": "x" * 65, "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000}]}, "64"),
            ({"presets": [{"name": "ok", "width": 0, "height": 1, "fps": 30, "bitrate_kbps": 1000}]}, "width"),
            ({"presets": [{"name": "ok", "width": 16385, "height": 1, "fps": 30, "bitrate_kbps": 1000}]}, "width"),
            ({"presets": [{"name": "ok", "width": True, "height": 1, "fps": 30, "bitrate_kbps": 1000}]}, "width"),
            ({"presets": [{"name": "ok", "width": 1, "height": 1, "fps": 1001, "bitrate_kbps": 1000}]}, "fps"),
            ({"presets": [{"name": "ok", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": "1000"}]}, "bitrate_kbps"),
            ({"presets": [{"name": "ok", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000, "min_bitrate_kbps": 1001}]}, "min_bitrate_kbps"),
            ({"presets": [{"name": "ok", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000, "max_bitrate_kbps": 999}]}, "max_bitrate_kbps"),
            ({"presets": [{"name": "ok", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000, "min_bitrate_kbps": 0}]}, "min_bitrate_kbps"),
            ({"presets": [{"name": "ok", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000, "headroom_percent": True}]}, "headroom_percent"),
            ({"presets": [{"name": "ok", "width": 1, "height": 1, "fps": 30, "bitrate_kbps": 1000, "headroom_percent": 0}]}, "headroom_percent"),
        ]
        with tempfile.TemporaryDirectory() as td:
            for data, needle in cases:
                with self.subTest(needle=needle, data=data):
                    path = self.write_profile(td, data)
                    with self.assertRaises(ValueError) as ctx:
                        load_profiles(path)
                    self.assertIn(needle, str(ctx.exception))
                    self.assertNotIn("private-note", str(ctx.exception))

    def test_duplicate_names_against_builtins_and_each_other(self):
        base = {"width": 1600, "height": 900, "fps": 30, "bitrate_kbps": 1000}
        cases = [
            [{"name": "1080P60", **base}],
            [{"name": "1080p30-portrait", **base}],
            [{"name": "1080p30-square", **base}],
            [{"name": "my-preset", **base}, {"name": "MY-PRESET", **base}],
        ]
        with tempfile.TemporaryDirectory() as td:
            for entries in cases:
                with self.subTest(entries=entries):
                    path = self.write_profile(td, {"presets": entries})
                    with self.assertRaisesRegex(ValueError, "duplicate"):
                        load_profiles(path)

    def test_cli_lists_builtin_and_custom_with_source(self):
        with tempfile.TemporaryDirectory() as td:
            path = self.write_profile(
                td,
                {
                    "presets": [
                        {
                            "name": "venue-900p48",
                            "width": 1600,
                            "height": 900,
                            "fps": 48,
                            "bitrate_kbps": 4600,
                        }
                    ]
                },
            )
            res = run_cli("presets", "--profiles", str(path))
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
            self.assertEqual(out["profiles_path"], str(path))
            by_name = {entry["name"]: entry for entry in out["presets"]}
            self.assertEqual(by_name["720p30"]["source"], "built-in")
            self.assertEqual(by_name["1080p60"]["source"], "built-in")
            self.assertEqual(by_name["1080p30-portrait"]["source"], "built-in")
            custom = by_name["venue-900p48"]
            self.assertEqual(custom["source"], "custom")
            self.assertEqual(custom["bitrate_kbps"], 4600)
            self.assertEqual(custom["total_kbps"], 4760)
            self.assertEqual(custom["headroom_percent"], 10)

    def test_cli_errors_and_existing_behavior(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.json"
            res = run_cli("presets", "--profiles", str(missing))
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("error:", res.stderr)

            bad = Path(td) / "bad.json"
            bad.write_text('{"presets": [{"name": "1080p60"}]}', encoding="utf-8")
            res = run_cli("presets", "--profiles", str(bad))
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("missing required field", res.stderr)

            valid = self.write_profile(
                td,
                {"presets": [{"name": "custom", "width": 1, "height": 1, "fps": 1, "bitrate_kbps": 1}]},
            )
            for args in (
                ("presets", "--profiles", str(valid), "1080", "60"),
                ("presets", "--profiles", str(valid), "--portrait"),
                ("presets", "--profiles", str(valid), "--max-kbps", "5000"),
                ("presets",),
                ("presets", "1080", "60", "--profiles", str(missing)),
            ):
                with self.subTest(args=args):
                    res = run_cli(*args)
                    self.assertEqual(res.returncode, 2)
                    self.assertEqual(res.stdout, "")

            res = run_cli("presets", "1080", "60")
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
            self.assertEqual(out["name"], "1080p60")
            self.assertEqual(
                set(out),
                {"name", "width", "height", "fps", "video_kbps", "audio_kbps", "total_kbps", "warnings"},
            )


if __name__ == "__main__":
    unittest.main()
