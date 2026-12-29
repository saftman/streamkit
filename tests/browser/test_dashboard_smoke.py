"""First real-Chromium dashboard smoke test (issue #39).

Loopback only, ephemeral port, disposable temp state, no encoder/OBS/account.
Test-only dependency: playwright (see requirements-browser.txt). The required
Python checks do not install it, so this module skips there; CI runs it in
the separate ``browser-smoke`` job.

Run:
    python -m pip install -r requirements-browser.txt
    python -m playwright install chromium
    python -m unittest tests.browser.test_dashboard_smoke -v

Set STREAMKIT_CHROMIUM_PATH to use an existing Chromium/Chrome binary
instead of the Playwright-downloaded one.
"""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # required Python checks run without test-only deps
    expect = None
    sync_playwright = None

from streamkit.server import create_server


@unittest.skipUnless(sync_playwright, "playwright not installed (test-only dependency)")
class DashboardSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.server = create_server(
            "127.0.0.1",
            0,
            registry_path=root / "servers.json",
            alert_path=root / "alerts.json",
            setup_path=root / "setup.json",
            state_path=root / "dashboard-state.json",
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()

    def test_connection_overlay_layout_and_private_preview(self) -> None:
        base = f"http://127.0.0.1:{self.port}"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ.get("STREAMKIT_CHROMIUM_PATH"))
            try:
                page = browser.new_page()
                page.goto(base, wait_until="domcontentloaded")
                page.locator('button.nav-link[data-page="overlays"]').click()
                page.locator("#connection-overlay-token").fill("demo-only")
                page.locator("#connection-overlay-style").select_option("compact")
                page.locator("#connection-overlay-mode").select_option("always")
                url = page.locator("#connection-overlay-url").input_value()
                self.assertEqual(url, base + "/connection-overlay.html?mode=always&style=compact#token=demo-only")
                preview = page.locator("#connection-overlay-preview").get_attribute("src")
                self.assertNotIn("demo-only", preview)
                self.assertIn("style=compact", preview)
                self.assertIn("preview=low", preview)
                card = page.locator("#connection-card")
                for width in (400, 260):
                    page.set_viewport_size({"width": width, "height": width // 4})
                    page.goto(base + "/connection-overlay.html?preview=low")
                    expect(card).to_have_attribute("data-state", "low")
                    expect(page.locator("#connection-bitrate")).to_have_text("640 kbps")
                    normal = card.bounding_box()
                    self.assertLessEqual(normal["width"], width)
                    self.assertLessEqual(normal["height"], width // 4)
                    self.assertTrue(card.evaluate("e => e.scrollWidth <= e.clientWidth"))
                    page.goto(preview)
                    expect(card).to_have_class("compact")
                    self.assertLess(card.bounding_box()["width"], normal["width"])
                page.goto(base + "/connection-overlay.html?style=compact&preview=offline")
                expect(page.locator("#connection-title")).to_have_text("No signal")
                expect(page.locator("#connection-bitrate")).to_be_hidden()
                page.goto(base + "/connection-overlay.html?preview=good")
                expect(page.locator("#preview-note")).to_be_visible()
                expect(card).to_be_hidden()
                page.goto(base + "/connection-overlay.html?preview=good&mode=always")
                expect(page.locator("#connection-bitrate")).to_have_text("3,200 kbps")
            finally:
                browser.close()

    def test_overview_navigation_and_shortcuts_dialog(self) -> None:
        launch_kwargs = {}
        chromium_path = os.environ.get("STREAMKIT_CHROMIUM_PATH")
        if chromium_path:
            launch_kwargs["executable_path"] = chromium_path
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(**launch_kwargs)
            try:
                page = browser.new_page()
                page.goto(
                    f"http://127.0.0.1:{self.port}/", wait_until="domcontentloaded"
                )

                # Startup: Overview renders and the local server connection
                # state reaches "Server connected".
                expect(page.locator("#page-overview")).to_be_visible()
                expect(page.locator("#topbar-title")).to_have_text("Overview")
                expect(page.locator("#sidebar-api-label")).to_have_text(
                    "Server connected", timeout=10_000
                )

                # Navigation away and back.
                page.locator('button.nav-link[data-page="live"]').click()
                expect(page.locator("#topbar-title")).to_have_text("Live Control")
                expect(
                    page.locator('button.nav-link[data-page="live"]')
                ).to_have_class("nav-link active")
                page.locator('button.nav-link[data-page="overview"]').click()
                expect(page.locator("#topbar-title")).to_have_text("Overview")
                expect(
                    page.locator('button.nav-link[data-page="overview"]')
                ).to_have_class("nav-link active")

                # Shortcuts dialog opens with ? and closes with Escape.
                page.keyboard.press("?")
                expect(page.locator("#shortcuts-dialog")).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.locator("#shortcuts-dialog")).to_be_hidden()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
