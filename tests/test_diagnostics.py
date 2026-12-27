import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamkit.cli import main
from streamkit.diagnostics import build_installation_report


class InstallationDiagnosticsTests(unittest.TestCase):
    def run_diagnose(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(["diagnose", *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_json_is_offline_and_does_not_read_saved_setup(self):
        with (
            patch.dict(os.environ, {"STREAMKIT_DASHBOARD_TOKEN": "private-token-sentinel",
                                    "OBS_PASSWORD": "private-password-sentinel"}),
            patch("streamkit.setup.SetupStore.load", side_effect=AssertionError("setup read")),
            patch("socket.socket.connect", side_effect=AssertionError("network connection")),
        ):
            code, out, err = self.run_diagnose("--json")
        self.assertEqual((code, err), (0, ""))
        report = json.loads(out)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["status"], "ok")
        self.assertIn({"kind": "asset", "name": "web/index.html", "status": "ok"}, report["checks"])
        self.assertNotIn("private-", out)

    def test_human_report_identifies_scope(self):
        code, out, err = self.run_diagnose()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("[OK] module streamkit.server", out)
        self.assertIn("[OK] asset web/app.js", out)
        self.assertIn("Scope: installation only.", out)

    def test_missing_and_empty_assets_give_actionable_failure(self):
        with tempfile.TemporaryDirectory(prefix="private-folder-sentinel-") as directory:
            root = Path(directory)
            (root / "web").mkdir()
            (root / "web" / "app.js").touch()
            with patch("streamkit.diagnostics.__file__", str(root / "diagnostics.py")):
                code, out, err = self.run_diagnose("--json")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("error:"))
        self.assertIn("Reinstall", err)
        self.assertNotIn("private-folder-sentinel", out + err)
        report = json.loads(out)
        self.assertEqual(report["status"], "failed")
        for name in ("web/index.html", "web/app.js"):
            self.assertIn({"kind": "asset", "name": name, "status": "failed"}, report["checks"])

    def test_broken_import_does_not_publish_exception_details(self):
        with patch("streamkit.diagnostics.importlib.import_module",
                   side_effect=ImportError("private-import-path-sentinel")):
            report = build_installation_report()
        self.assertEqual(report["status"], "failed")
        self.assertIn({"kind": "module", "name": "streamkit.server", "status": "failed"}, report["checks"])
        self.assertNotIn("private-import-path-sentinel", json.dumps(report))
