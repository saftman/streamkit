import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamkit.config import (
    BUILTIN_TOOLS,
    ENV_PRESETS_MAX,
    ENV_RECORDINGS_TEMPLATE,
    ENV_WATCHDOG_DROP,
    default_config_path,
    load_config,
    resolve_config_path,
    resolve_setting,
)

import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, stdin=None, env=None):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def clean_env(extra=None):
    env = dict(os.environ)
    for key in ("STREAMKIT_CONFIG", ENV_PRESETS_MAX, ENV_RECORDINGS_TEMPLATE, ENV_WATCHDOG_DROP, "STREAMKIT_WATCHDOG_RECOVER_AFTER"):
        env.pop(key, None)
    if extra:
        env.update(extra)
    return env


def write_config(path: Path, data) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class ConfigTests(unittest.TestCase):
    def test_platform_default_paths_and_precedence_of_path(self):
        env = {"APPDATA": r"C:\Users\Example\AppData\Roaming"}
        self.assertEqual(
            default_config_path(env, platform="nt"),
            Path(r"C:\Users\Example\AppData\Roaming") / "StreamKit" / "config.json",
        )
        home_env = {"HOME": "/home/example"}
        with mock.patch("streamkit.config.Path.home", return_value=Path("/home/example")):
            self.assertEqual(default_config_path({"XDG_CONFIG_HOME": "/xdg"}, platform="posix"), Path("/xdg/streamkit/config.json"))
            self.assertEqual(default_config_path({}, platform="posix"), Path("/home/example/.config/streamkit/config.json"))
            self.assertEqual(default_config_path({"XDG_CONFIG_HOME": ""}, platform="posix"), Path("/home/example/.config/streamkit/config.json"))
        path, explicit = resolve_config_path("/tmp/explicit.json", environ={"STREAMKIT_CONFIG": "/tmp/env.json"})
        self.assertEqual((path, explicit), (Path("/tmp/explicit.json"), True))
        path, explicit = resolve_config_path(None, environ={"STREAMKIT_CONFIG": "/tmp/env.json"}, platform="posix")
        self.assertEqual((path, explicit), (Path("/tmp/env.json"), True))
        path, explicit = resolve_config_path(None, environ={}, platform="posix")
        self.assertFalse(explicit)
        self.assertTrue(str(path).endswith("streamkit/config.json") or str(path).endswith("streamkit\\config.json"))

    def test_load_missing_default_and_explicit_missing(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "config.json"
            loaded = load_config(None, environ={}, platform="posix")
            self.assertTrue(str(loaded.path).endswith(("streamkit/config.json", "streamkit\\config.json")))
            self.assertFalse(loaded.exists)
            self.assertEqual(loaded.data, {"schema_version": 1, "tools": BUILTIN_TOOLS})
            with self.assertRaisesRegex(ValueError, "not found"):
                load_config(missing)
            with self.assertRaisesRegex(ValueError, "not found"):
                load_config(None, environ={"STREAMKIT_CONFIG": str(missing)})
            with self.assertRaisesRegex(ValueError, "not a file"):
                load_config(td)

    def test_valid_config_merges_defaults_and_env_precedence(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_config(
                Path(td) / "config.json",
                {
                    "schema_version": 1,
                    "tools": {
                        "watchdog": {"drop_after": 9, "recover_after": 2.5},
                        "presets": {"max_kbps": 7000},
                        "recordings": {"template": "{year}/{stem}{ext}"},
                    },
                },
            )
            loaded = load_config(path)
            self.assertTrue(loaded.exists)
            self.assertTrue(loaded.explicit)
            self.assertEqual(loaded.data["tools"]["watchdog"], {"drop_after": 9.0, "recover_after": 2.5})
            self.assertEqual(loaded.data["tools"]["presets"]["max_kbps"], 7000)
            self.assertEqual(loaded.data["tools"]["recordings"]["template"], "{year}/{stem}{ext}")

            self.assertEqual(resolve_setting(loaded, "watchdog", "drop_after"), 9.0)
            self.assertEqual(
                resolve_setting(loaded, "watchdog", "drop_after", environ={ENV_WATCHDOG_DROP: "7"}),
                7.0,
            )
            self.assertEqual(
                resolve_setting(
                    loaded, "watchdog", "drop_after", cli_value=5.0, environ={ENV_WATCHDOG_DROP: "7"}
                ),
                5.0,
            )
            self.assertEqual(
                resolve_setting(loaded, "presets", "max_kbps", environ={ENV_PRESETS_MAX: "8000"}),
                8000,
            )
            self.assertEqual(
                resolve_setting(
                    loaded, "recordings", "template", environ={ENV_RECORDINGS_TEMPLATE: "{month}/{stem}{ext}"}
                ),
                "{month}/{stem}{ext}",
            )

    def test_partial_config_keeps_builtin_values(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_config(Path(td) / "config.json", {"schema_version": 1, "tools": {"watchdog": {"drop_after": 4}}})
            loaded = load_config(path)
            self.assertEqual(loaded.data["tools"]["watchdog"], {"drop_after": 4.0, "recover_after": 3.0})
            self.assertIsNone(loaded.data["tools"]["presets"]["max_kbps"])
            self.assertEqual(loaded.data["tools"]["recordings"]["template"], "{date}/{stem}{ext}")

    def test_strict_validation_errors_include_path_and_field_without_secret_values(self):
        cases = [
            ("not json", None, "invalid JSON"),
            ("[]", None, "JSON object"),
            ({"tools": {}}, None, "schema_version"),
            ({"schema_version": 2}, None, "unsupported schema version"),
            ({"schema_version": "1"}, None, "schema_version"),
            ({"schema_version": 1, "extra": 1}, None, "extra"),
            ({"schema_version": 1, "tools": []}, None, "tools"),
            ({"schema_version": 1, "tools": {"unknown": {}}}, None, "tools.unknown"),
            ({"schema_version": 1, "tools": {"watchdog": []}}, None, "tools.watchdog"),
            ({"schema_version": 1, "tools": {"watchdog": {"extra": 1}}}, None, "tools.watchdog.extra"),
            ({"schema_version": 1, "tools": {"watchdog": {"drop_after": True}}}, None, "tools.watchdog.drop_after"),
            ({"schema_version": 1, "tools": {"watchdog": {"drop_after": 0}}}, None, "tools.watchdog.drop_after"),
            ({"schema_version": 1, "tools": {"watchdog": {"recover_after": "5"}}}, None, "tools.watchdog.recover_after"),
            ({"schema_version": 1, "tools": {"presets": {"max_kbps": 0}}}, None, "tools.presets.max_kbps"),
            ({"schema_version": 1, "tools": {"presets": {"max_kbps": "7000"}}}, None, "tools.presets.max_kbps"),
            ({"schema_version": 1, "tools": {"recordings": {"template": "../escape"}}}, None, "tools.recordings.template"),
            ({"schema_version": 1, "tools": {"recordings": {"template": "https://example.com/{stem}"}}}, None, "tools.recordings.template"),
            ({"schema_version": 1, "tools": {"watchdog": {"token": "secret-token-value"}}}, "secret-token-value", "tools.watchdog.token"),
            ({"schema_version": 1, "tools": {"watchdog": {"stream_key": "secret-key-value"}}}, "secret-key-value", "tools.watchdog.stream_key"),
            ({"schema_version": 1, "password": "secret-password-value"}, "secret-password-value", "password"),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            for content, secret, expected in cases:
                with self.subTest(expected=expected, content=content):
                    if isinstance(content, str):
                        path.write_text(content, encoding="utf-8")
                    else:
                        write_config(path, content)
                    with self.assertRaises(ValueError) as ctx:
                        load_config(path)
                    message = str(ctx.exception)
                    self.assertIn(str(path), message)
                    self.assertIn(expected, message)
                    if secret:
                        self.assertNotIn(secret, message)
            path.write_bytes(b"\xff\xfe")
            with self.assertRaisesRegex(ValueError, "UTF-8"):
                load_config(path)

    def test_env_override_validation(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_config(Path(td) / "config.json", {"schema_version": 1})
            loaded = load_config(path)
            for env_var, value, tool, key in (
                (ENV_WATCHDOG_DROP, "nan", "watchdog", "drop_after"),
                (ENV_WATCHDOG_DROP, "-1", "watchdog", "drop_after"),
                (ENV_PRESETS_MAX, "12.5", "presets", "max_kbps"),
                (ENV_PRESETS_MAX, "0", "presets", "max_kbps"),
                (ENV_RECORDINGS_TEMPLATE, "../escape", "recordings", "template"),
            ):
                with self.subTest(env_var=env_var, value=value):
                    with self.assertRaises(ValueError) as ctx:
                        resolve_setting(loaded, tool, key, environ={env_var: value})
                    self.assertIn(env_var, str(ctx.exception))

    def test_cli_config_commands_and_safe_output(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_config(
                Path(td) / "config.json",
                {"schema_version": 1, "tools": {"watchdog": {"drop_after": 9}, "presets": {"max_kbps": 7000}}},
            )
            env = clean_env({"STREAMKIT_CONFIG": str(path)})
            res = run_cli("config", "path", env=env)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip(), str(path))
            res = run_cli("config", "path", "--json", env=env)
            self.assertEqual(json.loads(res.stdout), {"path": str(path), "explicit": True, "exists": True})
            res = run_cli("config", "show", "--json", env=env)
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertTrue(data["exists"])
            self.assertEqual(data["config"]["tools"]["watchdog"]["drop_after"], 9.0)
            self.assertEqual(data["config"]["tools"]["watchdog"]["recover_after"], 3.0)
            human = run_cli("config", "show", env=env)
            self.assertEqual(human.returncode, 0, human.stderr)
            self.assertIn("watchdog.drop_after: 9.0", human.stdout)
            self.assertIn("presets.max_kbps: 7000", human.stdout)
            res = run_cli("config", "validate", "--json", env=env)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(json.loads(res.stdout)["valid"])
            human_valid = run_cli("config", "validate", env=env)
            self.assertIn("Config is valid", human_valid.stdout)

            # Explicit path from global option and missing default file.
            res = run_cli("--config", str(path), "config", "validate", env=clean_env())
            self.assertEqual(res.returncode, 0, res.stderr)
            missing_default = Path(td) / "missing-default.json"
            env_missing = clean_env({"STREAMKIT_CONFIG": str(missing_default)})
            res = run_cli("config", "validate", "--json", env=env_missing)
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("not found", res.stderr)
            # Default missing path (no env override) is valid with defaults.
            with mock.patch("streamkit.config.default_config_path", return_value=Path(td) / "absent.json"):
                # Process-level CLI cannot see the patch; exercise library instead.
                pass
            loaded = load_config(None, environ={"XDG_CONFIG_HOME": str(Path(td) / "no-config")}, platform="posix")
            self.assertFalse(loaded.exists)
            self.assertEqual(loaded.data["tools"]["presets"]["max_kbps"], None)

            bad = Path(td) / "bad.json"
            bad.write_text('{"schema_version": 1, "tools": {"watchdog": {"drop_after": "slow"}}}', encoding="utf-8")
            res = run_cli("--config", str(bad), "config", "validate", env=clean_env())
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("tools.watchdog.drop_after", res.stderr)
            self.assertNotIn("Traceback", res.stderr)

    def test_cli_precedence_for_watchdog_presets_and_recordings(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_config(
                Path(td) / "config.json",
                {
                    "schema_version": 1,
                    "tools": {
                        "watchdog": {"drop_after": 9, "recover_after": 3},
                        "presets": {"max_kbps": 7000},
                        "recordings": {"template": "{year}/{stem}{ext}"},
                    },
                },
            )
            env = clean_env({"STREAMKIT_CONFIG": str(path)})
            # Watchdog: config drop_after 9 means 6 seconds down is too early; env 3 overrides; CLI 12 overrides env.
            feed = "0 ok\n6 fail\n9 fail\n"
            res = run_cli("watchdog", stdin=feed, env=env)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout, "")
            env_drop = clean_env({"STREAMKIT_CONFIG": str(path), ENV_WATCHDOG_DROP: "3"})
            res = run_cli("watchdog", stdin=feed, env=env_drop)
            self.assertEqual(res.stdout, "show_brb\n")
            res = run_cli("watchdog", "--drop-after", "12", stdin=feed, env=env_drop)
            self.assertEqual(res.stdout, "")

            # Presets: config max_kbps 7000 emits exceeds warning; CLI overrides to 8000.
            res = run_cli("presets", "1080", "60", env=env)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("exceeds the 7000 kbps ceiling", res.stdout)
            res = run_cli("presets", "1080", "60", "--max-kbps", "8000", env=env)
            self.assertEqual(json.loads(res.stdout)["warnings"], [])
            env_max = clean_env({"STREAMKIT_CONFIG": str(path), ENV_PRESETS_MAX: "8000"})
            res = run_cli("presets", "1080", "60", env=env_max)
            self.assertEqual(json.loads(res.stdout)["warnings"], [])

            # Recordings: config template shapes dry-run destination; CLI overrides.
            source = Path(td) / "src"
            source.mkdir()
            clip = source / "clip.mkv"
            clip.write_bytes(b"x")
            stamp = __import__("datetime").datetime(2026, 3, 5, 12, 0, 0).timestamp()
            os.utime(clip, (stamp, stamp))
            res = run_cli("recordings", "organize", str(source), "--dest", str(Path(td) / "out"), "--json", env=env)
            data = json.loads(res.stdout)
            self.assertEqual(Path(data["files"][0]["destination"]).relative_to((Path(td) / "out").resolve()).parts[0], "2026")
            env_template = clean_env({"STREAMKIT_CONFIG": str(path), ENV_RECORDINGS_TEMPLATE: "{month}/{stem}{ext}"})
            res = run_cli("recordings", "organize", str(source), "--dest", str(Path(td) / "out"), "--json", env=env_template)
            rel = Path(json.loads(res.stdout)["files"][0]["destination"]).relative_to((Path(td) / "out").resolve()).as_posix()
            self.assertTrue(rel.startswith("03/"), rel)
            res = run_cli(
                "recordings", "organize", str(source), "--dest", str(Path(td) / "out"),
                "--template", "{stem}{ext}", "--json", env=env_template,
            )
            rel = Path(json.loads(res.stdout)["files"][0]["destination"]).relative_to((Path(td) / "out").resolve()).as_posix()
            self.assertEqual(rel, "clip.mkv")


if __name__ == "__main__":
    unittest.main()
