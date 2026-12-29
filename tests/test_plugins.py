import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamkit.plugins import (
    PluginAPI,
    PluginError,
    default_plugins_directory,
    discover_plugins,
    format_plugin_table,
    validate_manifest,
)

import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
GOOD_CODE = """\ndef register(api):\n    api.register_tool("hello", "Hello tool", "Read-only sample tool.")\n"""


def run_cli(*args, env=None):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def make_plugin(root: Path, folder: str, manifest: dict, code: str = GOOD_CODE) -> Path:
    plugin_dir = root / folder
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    if code is not None:
        (plugin_dir / "plugin.py").write_text(code, encoding="utf-8")
    return plugin_dir


def manifest(name="sample", **overrides):
    data = {
        "name": name,
        "version": "0.1.0",
        "description": "Synthetic test plugin.",
        "api_version": 1,
    }
    data.update(overrides)
    return data


class PluginDiscoveryTests(unittest.TestCase):
    def test_valid_plugin_loads_with_tool_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plugin_dir = make_plugin(root, "sample", manifest(author="Tester", entry="plugin.py"))
            result = discover_plugins(root)
            self.assertEqual((result["loaded"], result["skipped"]), (1, 0))
            entry = result["plugins"][0]
            self.assertEqual(entry["status"], "loaded")
            self.assertEqual(entry["name"], "sample")
            self.assertEqual(entry["version"], "0.1.0")
            self.assertEqual(entry["author"], "Tester")
            self.assertEqual(entry["path"], str(plugin_dir))
            self.assertIsNone(entry["error"])
            self.assertEqual(
                entry["tools"],
                [{"id": "hello", "name": "Hello tool", "description": "Read-only sample tool."}],
            )
            self.assertEqual(plugin_dir.name, "sample")

    def test_example_plugin_loads_through_library_and_cli(self):
        example = ROOT / "examples" / "plugins"
        result = discover_plugins(example)
        self.assertEqual(result["loaded"], 1, result)
        self.assertEqual(result["plugins"][0]["name"], "hello")
        self.assertEqual(result["plugins"][0]["tools"][0]["id"], "hello")

        res = run_cli("plugins", "list", "--dir", str(example), "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["loaded"], 1)
        self.assertEqual(data["plugins"][0]["status"], "loaded")
        human = run_cli("plugins", "list", "--dir", str(example))
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn("hello", human.stdout)
        self.assertIn("0.1.0", human.stdout)
        self.assertIn("loaded", human.stdout)
        self.assertIn(str(example / "hello"), human.stdout)

    def test_invalid_manifests_are_reported_without_tracebacks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = make_plugin(root, "bad", manifest(name="bad"))
            (bad / "plugin.json").write_text('{"name": "bad",', encoding="utf-8")
            missing = make_plugin(root, "missing", manifest(name="missing"))
            (missing / "plugin.json").write_text(json.dumps({"name": "missing"}), encoding="utf-8")
            unknown = make_plugin(root, "unknown", manifest(name="unknown", extra="private-value"))
            array = make_plugin(root, "array", manifest(name="array"))
            (array / "plugin.json").write_text("[]", encoding="utf-8")
            bad_type = make_plugin(root, "badtype", manifest(name="badtype", api_version="1"))
            old_api = make_plugin(root, "oldapi", manifest(name="oldapi", api_version=2))
            make_plugin(root, "missing-entry", manifest(name="missingentry"), code=None)
            escape = make_plugin(root, "escape", manifest(name="escape", entry="../outside.py"))
            not_py = make_plugin(root, "notpy", manifest(name="notpy", entry="plugin.txt"))
            result = discover_plugins(root)
            self.assertEqual(result["loaded"], 0)
            self.assertEqual(result["skipped"], 9)
            by_name = {p["name"]: p for p in result["plugins"]}
            self.assertIn("invalid JSON", by_name["bad"]["error"])
            self.assertIn("plugin.json", by_name["bad"]["error"])
            self.assertIn("missing required field", by_name["missing"]["error"])
            self.assertIn("unknown field", by_name["unknown"]["error"])
            self.assertNotIn("private-value", by_name["unknown"]["error"])
            self.assertIn("JSON object", by_name["array"]["error"])
            self.assertIn("api_version", by_name["badtype"]["error"])
            self.assertIn("unsupported api_version", by_name["oldapi"]["error"])
            self.assertIn("entry file not found", by_name["missingentry"]["error"])
            self.assertIn("entry", by_name["escape"]["error"])
            self.assertIn(".py", by_name["notpy"]["error"])
            for entry in result["plugins"]:
                self.assertEqual(entry["status"], "invalid")
                self.assertTrue(entry["error"])
                self.assertNotIn("Traceback", entry["error"])

    def test_crashing_plugins_are_isolated_and_good_plugins_still_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_plugin(root, "a-broken", manifest(name="broken"), code="raise RuntimeError('boom')\n")
            make_plugin(root, "b-noregister", manifest(name="noregister"), code="VALUE = 1\n")
            make_plugin(root, "c-notcallable", manifest(name="notcallable"), code="register = 5\n")
            make_plugin(
                root,
                "d-crashregister",
                manifest(name="crashregister"),
                code="def register(api):\n    raise ValueError('register failed')\n",
            )
            make_plugin(
                root,
                "e-badtool",
                manifest(name="badtool"),
                code="def register(api):\n    api.register_tool('Bad ID', 'x', 'y')\n",
            )
            make_plugin(root, "f-good", manifest(name="good"))
            result = discover_plugins(root)
            self.assertEqual(result["loaded"], 1)
            self.assertEqual(result["skipped"], 5)
            by_name = {p["name"]: p for p in result["plugins"]}
            self.assertEqual(by_name["good"]["status"], "loaded")
            self.assertIn("RuntimeError: boom", by_name["broken"]["error"])
            self.assertIn("plugin.py", by_name["broken"]["error"])
            self.assertIn("register(api)", by_name["noregister"]["error"])
            self.assertIn("register(api)", by_name["notcallable"]["error"])
            self.assertIn("register(api) failed", by_name["crashregister"]["error"])
            self.assertIn("tool_id", by_name["badtool"]["error"])
            for entry in result["plugins"]:
                if entry["status"] == "invalid":
                    self.assertEqual(entry["tools"], [])
                    self.assertNotIn("Traceback", entry["error"])

    def test_duplicate_names_and_existing_env_secret_not_leaked(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            first = make_plugin(root, "a-first", manifest(name="Same"))
            second = make_plugin(root, "b-second", manifest(name="same"))
            result = discover_plugins(root)
            self.assertEqual(result["loaded"], 1)
            self.assertEqual(result["skipped"], 1)
            by_path = {p["path"]: p for p in result["plugins"]}
            self.assertEqual(by_path[str(first)]["status"], "loaded")
            self.assertEqual(by_path[str(second)]["status"], "invalid")
            self.assertIn("duplicate plugin name", by_path[str(second)]["error"])
            self.assertIn(str(first), by_path[str(second)]["error"])

            env = dict(os.environ)
            env["STREAMKIT_SECRET_VALUE"] = "env-secret-should-not-appear"
            res = run_cli("plugins", "list", "--dir", str(root), "--json", env=env)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn("env-secret-should-not-appear", res.stdout + res.stderr)

    def test_missing_directory_file_path_and_env_override(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            missing = root / "does-not-exist"
            result = discover_plugins(missing)
            self.assertEqual(result["plugins"], [])
            self.assertEqual((result["loaded"], result["skipped"]), (0, 0))
            not_dir = root / "file.txt"
            not_dir.write_text("x", encoding="utf-8")
            with self.assertRaises(ValueError):
                discover_plugins(not_dir)
            with mock.patch.dict(os.environ, {"STREAMKIT_PLUGINS_DIR": str(missing)}):
                self.assertEqual(default_plugins_directory(), missing)
            with mock.patch.dict(os.environ, {"STREAMKIT_PLUGINS_DIR": ""}):
                self.assertEqual(default_plugins_directory(), Path.home() / ".streamkit" / "plugins")

        with tempfile.TemporaryDirectory() as td2:
            ignored_root = Path(td2)
            (ignored_root / "not-a-plugin").mkdir()
            self.assertEqual(discover_plugins(ignored_root)["plugins"], [])

    def test_api_validation_and_manifest_validation_direct(self):
        api = PluginAPI("x")
        api.register_tool("tool.one", " Tool ", " Description ")
        self.assertEqual(api.tools, [{"id": "tool.one", "name": "Tool", "description": "Description"}])
        with self.assertRaises(PluginError):
            api.register_tool("tool.one", "Dup", "Dup")
        with self.assertRaises(PluginError):
            validate_manifest([])
        with self.assertRaises(PluginError):
            validate_manifest(manifest(name="bad name"))
        with self.assertRaises(PluginError):
            validate_manifest(manifest(entry="sub/../escape.py"))
        self.assertEqual(validate_manifest(manifest())["entry"], "plugin.py")

    def test_format_empty_table_and_cli_invalid_directory(self):
        with tempfile.TemporaryDirectory() as td:
            text = format_plugin_table({"directory": td, "plugins": [], "loaded": 0, "skipped": 0})
            self.assertIn("No plugins found", text)
            res = run_cli("plugins", "list", "--dir", str(Path(td) / "missing"))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("No plugins found", res.stdout)
            file_path = Path(td) / "not-dir"
            file_path.write_text("x", encoding="utf-8")
            res = run_cli("plugins", "list", "--dir", str(file_path))
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("not a directory", res.stderr)


if __name__ == "__main__":
    unittest.main()
