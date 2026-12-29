"""Tests for the static project site and synthetic interactive demo build."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DemoSiteTests(unittest.TestCase):
    def test_build_reuses_frontend_and_injects_demo_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "site"
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "build_demo_site.py"), str(output)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

            for name in (
                "index.html",
                "features.html",
                "downloads.html",
                "getting-started.html",
                "docs.html",
                "contributors.html",
                "changelog.html",
                "roadmap.html",
                "faq.html",
                "assets/css/site.css",
                "assets/js/site.js",
                "assets/js/contributors.js",
                "assets/icons.svg",
                "data/contributors.json",
                "sitemap.xml",
                "llms.txt",
                "preview.png",
                "dashboard.png",
                "favicon.svg",
            ):
                self.assertTrue((output / name).is_file(), name)
            self.assertFalse((output / "connection-overlay.html").exists())

            demo = output / "demo"
            for name in (
                "index.html",
                "styles.css",
                "app.js",
                "demo-data.js",
                "demo-shim.js",
                "demo.css",
                "favicon.svg",
                "alert-state-loading.svg",
                "connection-overlay.html",
                "connection-overlay.js",
            ):
                self.assertTrue((demo / name).is_file(), name)

            html = (demo / "index.html").read_text(encoding="utf-8")
            self.assertIn("<title>StreamKit interactive demo", html)
            self.assertIn('href="demo.css"', html)
            self.assertIn('<script src="demo-data.js"></script>', html)
            self.assertNotEqual(html.index("demo-data.js"), html.index("demo-shim.js"))
            self.assertLess(html.index("demo-shim.js"), html.index("app.js"))
            self.assertEqual(html.count("app.js"), 1)
            overlay = (demo / "connection-overlay.html").read_text(encoding="utf-8")
            self.assertIn('<script src="connection-overlay.js" defer></script>', overlay)
            self.assertNotIn('src="/connection-overlay.js"', overlay)

            banner = (demo / "demo.css").read_text(encoding="utf-8")
            self.assertIn(".demo-banner", banner)
            shim = (demo / "demo-shim.js").read_text(encoding="utf-8")
            for route in ("/api/state/command", "/api/events", "/api/alerts/ack", "/api/overlay", "/api/setup/verify"):
                self.assertIn(route, shim)
            self.assertIn("window.STREAMKIT_DEMO_DATA", (demo / "demo-data.js").read_text(encoding="utf-8"))

            landing = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="demo/"', landing)
            sitemap = (output / "sitemap.xml").read_text(encoding="utf-8")
            self.assertIn("https://saftman.github.io/streamkit/demo/", sitemap)
            llms = (output / "llms.txt").read_text(encoding="utf-8")
            self.assertIn("https://saftman.github.io/streamkit/demo/", llms)

    def test_demo_data_is_synthetic_and_has_no_secrets(self):
        data = (ROOT / "site" / "demo" / "demo-data.js").read_text(encoding="utf-8")
        for forbidden in ("C:\\\\Users", "Julian", "demo-obs-password", "demo-primary-key", "demo-backup-key"):
            self.assertNotIn(forbidden, data)
        self.assertIn("Synthetic demo", data)
        self.assertIn('"base_time":', data)

    def test_pages_workflow_uses_demo_build_script(self):
        workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        self.assertIn("python3 scripts/build_demo_site.py _site", workflow)
        self.assertIn("'streamkit/web/**'", workflow)
        self.assertIn("'scripts/build_demo_site.py'", workflow)
        self.assertNotIn("mkdir _site", workflow)


if __name__ == "__main__":
    unittest.main()
