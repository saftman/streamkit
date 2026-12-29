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

    def test_connect_keeps_keys_masked_and_probes_only_on_click(self):
        from unittest.mock import patch
        from streamkit.setup import SetupConfig, SetupStore

        base = f"http://127.0.0.1:{self.port}"
        with sync_playwright() as playwright, patch("streamkit.connect.detect_public_ip") as lookup:
            lookup.return_value = {"status": "ok", "address": "203.0.113.8", "version": 4}
            browser = playwright.chromium.launch(executable_path=os.environ.get("STREAMKIT_CHROMIUM_PATH"))
            try:
                page = browser.new_page(viewport={"width": 360, "height": 780})
                page.add_init_script("""Object.defineProperty(navigator, "clipboard",
                  { value: { writeText: async value => { window.copied = value; } } });""")
                page.goto(base + "/#connect", wait_until="domcontentloaded")
                expect(page.locator("#connect-result")).to_contain_text("Save your ingest")
                SetupStore(Path(self._tmp.name) / "setup.json").save(SetupConfig(stream_key="test-key-123456"))
                page.select_option("#connect-scenario", "local")
                expect(page.locator("#connect-result article")).to_have_count(5)
                page.locator('[data-connect-copy="rtmp"]').click()
                page.wait_for_function("window.copied === 'rtmp://127.0.0.1:1935/test-key-123456'")
                expect(page.locator("#connect-result")).not_to_contain_text("test-key-123456")
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                page.select_option("#connect-scenario", "remote")
                expect(page.locator(".connect-primary")).to_contain_text("Self-hosted relay")
                expect(page.locator(".connect-endpoint")).to_have_count(0)
                lookup.assert_not_called()
                page.locator("#connect-probe").click()
                expect(page.locator(".connect-primary")).to_contain_text("203.0.113.8")
                page.locator('[data-connect-copy="srt"]').click()
                page.wait_for_function("window.copied === 'srt://203.0.113.8:8890?streamid=publish:test-key-123456&latency=120'")
                expect(page.locator("#connect-result")).not_to_contain_text("test-key-123456")
                page.locator("#connect-refresh").click()
                expect(page.locator("#connect-message")).to_contain_text("Local checks only")
                lookup.assert_called_once()
            finally:
                browser.close()

    def test_private_phone_qr_and_obs_input(self):
        from unittest.mock import patch
        from streamkit.setup import SetupConfig, SetupStore

        base = f"http://127.0.0.1:{self.port}"
        SetupStore(Path(self._tmp.name) / "setup.json").save(SetupConfig(stream_key="test-key-123456"))
        addresses = {"ipv4": ["192.168.10.12", "100.102.1.3"], "ipv6": []}
        with sync_playwright() as playwright, patch("streamkit.connect.detect_local_addresses", return_value=addresses), \
                patch("streamkit.connect.detect_public_ip") as lookup:
            browser = playwright.chromium.launch(executable_path=os.environ.get("STREAMKIT_CHROMIUM_PATH"))
            try:
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.set_default_timeout(6000)
                page.add_init_script("""Object.defineProperty(navigator, "clipboard",
                  { value: { writeText: async value => { window.copied = value; } } });""")
                page.goto(base + "/#connect", wait_until="domcontentloaded")
                page.select_option("#connect-scenario", "phone")
                expect(page.locator("#connect-probe")).to_be_hidden()
                page.select_option("#phone-host", "100.102.1.3")
                page.locator("#phone-ip").fill("100.102.1.9")
                with page.expect_download() as downloaded:
                    page.locator("#phone-relay button").click()
                yaml = downloaded.value.path().read_text(encoding="utf-8")
                self.assertIn("100.102.1.9", yaml)
                self.assertIn("rtmp: false", yaml)
                self.assertIn("127.0.0.1", yaml)
                page.locator("#phone-show").click()
                qr = page.locator("#phone-qr")
                expect(qr).to_be_visible()
                self.assertGreater(qr.evaluate("el => el.width"), 100)
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                page.locator('[data-phone-action="srt"]').click()
                expect(qr).to_be_hidden()
                page.wait_for_function("window.copied === 'srt://100.102.1.3:8890?streamid=publish:test-key-123456&latency=120'")
                page.locator('[data-phone-action="obs"]').click()
                page.wait_for_function("window.copied === 'srt://127.0.0.1:8890?streamid=read:test-key-123456'")
                expect(page.locator("#connect-result")).not_to_contain_text("test-key-123456")
                lookup.assert_not_called()
            finally:
                browser.close()

    def test_connection_overlay_layout_and_private_preview(self) -> None:
        base = f"http://127.0.0.1:{self.port}"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ.get("STREAMKIT_CHROMIUM_PATH"))
            try:
                page = browser.new_page()
                page.goto(base, wait_until="domcontentloaded")
                page.locator('button.nav-link[data-page="overlays"]').click()
                page.locator("#connection-overlay-token").fill("demo-only")
                page.locator("#connection-overlay-mode").select_option("always")
                url = page.locator("#connection-overlay-url").input_value()
                self.assertEqual(url, base + "/connection-overlay.html?mode=always#token=demo-only")
                preview = page.locator("#connection-overlay-preview").get_attribute("src")
                self.assertNotIn("demo-only", preview)
                self.assertIn("preview=low", preview)
                page.locator('#overlay-form select[name="kind"]').select_option("lowbitrate")
                expect(page.locator('#overlay-form select[name="background"]')).to_have_value("transparent")
                exported = page.frame_locator("#overlay-preview")
                expect(exported.locator("h1")).to_have_text("Low Bitrate")
                expect(exported.locator("body")).to_have_css("background-color", "rgba(0, 0, 0, 0)")
                card = page.locator("#connection-card")
                for width, height in ((1920, 1080), (1080, 1920), (400, 100), (390, 219)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.goto(base + "/connection-overlay.html?preview=low")
                    expect(card).to_have_text("Low Bitrate")
                    expect(page.locator("#connection-bitrate")).to_be_hidden()
                    expect(card.locator("svg")).to_have_count(0)
                    for locator in [page.locator("body"), card, card.locator("h1")]:
                        expect(locator).to_have_css("background-color", "rgba(0, 0, 0, 0)")
                    title = card.locator("h1").bounding_box()
                    self.assertAlmostEqual(title["x"] + title["width"] / 2, width / 2, delta=1)
                    self.assertGreater(title["y"], height * .63)
                    self.assertLess(title["y"] + title["height"], height * .96)
                page.goto(preview)
                expect(page.locator("#connection-bitrate")).to_have_text("(640 kbps)")
                page.goto(base + "/connection-overlay.html?preview=offline")
                expect(card).to_have_text("No Signal")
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
