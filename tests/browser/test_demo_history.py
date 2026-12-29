"""Exercise the shared History view in the static Pages demo."""

import os
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # The test-only browser dependency is installed in its own CI job.
    sync_playwright = None

from scripts.build_demo_site import build
from streamkit.analytics import summarize_sessions


class StaticSiteHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *args):
        pass


@unittest.skipUnless(sync_playwright, "playwright not installed (test-only dependency)")
class DemoHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name) / "streamkit"
        build(cls.site)
        handler = partial(StaticSiteHandler, directory=tmp.name)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop_server():
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()

        cls.addClassCleanup(stop_server)
        cls.url = f"http://127.0.0.1:{server.server_port}/streamkit/demo/"
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(
            executable_path=os.environ.get("STREAMKIT_CHROMIUM_PATH")
        )
        cls.addClassCleanup(cls.browser.close)

    def new_page(self, width=1440):
        page = self.browser.new_page(viewport={"width": width, "height": 844}, has_touch=width < 700)
        self.addCleanup(page.close)
        return page

    def load_demo(self, page):
        page.goto(self.url, wait_until="domcontentloaded")
        expect(page.get_by_text("Interactive StreamKit demo", exact=True)).to_be_visible()
        expect(page.locator("#sidebar-api-label")).to_have_text("Server connected")

    def open_history(self, page):
        if page.viewport_size["width"] < 700:
            page.locator("#hamburger").click()
        page.get_by_role("button", name="History", exact=True).click()

    def test_demo_connect_simulates_public_ip_without_requests(self):
        page = self.new_page(390)
        requests = []
        page.on("request", lambda r: requests.append(r.url) if "/api/" in r.url or "ipify" in r.url or "ifconfig.me" in r.url else None)
        self.load_demo(page)
        page.locator("#hamburger").click()
        page.get_by_role("button", name="Connect", exact=True).click()
        expect(page.locator(".connect-primary")).to_contain_text("192.168.1.20")
        page.select_option("#connect-scenario", "remote")
        page.get_by_role("button", name="Simulate IP check").click()
        expect(page.locator(".connect-primary")).to_contain_text("203.0.113.8")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.assertEqual(requests, [])

    def test_srtla_plan_is_local_and_copies_only_the_selected_host(self):
        page = self.new_page(360)
        page.add_init_script("""Object.defineProperty(navigator, "clipboard",
            { value: { writeText: async text => { window.copied = text; } } });""")
        self.load_demo(page)
        page.locator("#hamburger").click()
        page.get_by_role("button", name="Connect", exact=True).click()
        expect(page.locator(".connect-primary")).to_be_visible()
        requests = []
        page.on("request", lambda request: requests.append(request.url))
        page.select_option("#connect-scenario", "srtla")
        expect(page.locator("#connect-probe")).to_be_hidden()
        expect(page.locator("#connect-refresh")).to_be_hidden()
        expect(page.locator("#connect-result")).to_be_empty()
        result = page.locator("#plan-result")
        expect(result).to_contain_text("Enter all three")
        for field, value in (("mobile", "6"), ("down", "12"), ("up", "2.5")):
            page.locator("#plan-" + field).fill(value)
        expect(result).to_contain_text("OBS output 1875 kbps")
        expect(result).to_contain_text("Home upload is low")
        expect(result).not_to_contain_text("Phone upload is low")
        page.locator("#plan-up").fill("8")
        expect(result).to_contain_text("Both rates fit")
        page.locator("#plan-mobile").fill("0")
        page.locator("#plan-down").fill("3")
        expect(result).to_contain_text("Phone upload is low")
        expect(result).to_contain_text("Home download is low")
        for invalid in ("", "-1", "0", "100001"):
            page.locator("#plan-send").fill(invalid)
            expect(result).not_to_contain_text("Phone budget")
            expect(result).not_to_be_empty()
        expect(page.locator("#plan-copy")).to_be_disabled()
        page.select_option("#plan-host", "relay-uk.lols.gg")
        page.locator("#plan-copy").click()
        page.wait_for_function("window.copied === 'relay-uk.lols.gg'")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.assertEqual(requests, [])
        page.select_option("#connect-scenario", "local")
        expect(page.locator("#backup-plan")).to_be_hidden()
        expect(page.locator("#connect-refresh")).to_be_visible()
        expect(page.locator(".connect-primary")).to_be_visible()

    def test_synthetic_sessions_render_on_desktop_and_mobile_without_api_requests(self):
        for width in (1440, 390):
            with self.subTest(width=width):
                page = self.new_page(width)
                api_requests = []
                page.on("request", lambda request, seen=api_requests: seen.append(request.url) if "/api/" in request.url else None)
                self.load_demo(page)
                self.open_history(page)
                table = page.get_by_role("table")
                expect(table.get_by_role("cell", name="Demo: mobile relay walk")).to_be_visible()
                expect(table.get_by_role("cell", name="Demo: studio ingest check")).to_be_visible()
                expect(table.locator("tbody tr")).to_have_count(2)
                self.assertEqual(api_requests, [])
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth === innerWidth"))
                if width == 390:
                    scroll_area = page.get_by_role("region", name="Session history")
                    self.assertTrue(scroll_area.evaluate("area => area.scrollWidth > area.clientWidth"))
                    scroll_area.focus()
                    scroll_area.press("ArrowRight")
                    page.wait_for_function("document.activeElement.scrollLeft > 0")

    def test_history_route_uses_the_local_summary_and_limit_contract(self):
        page = self.new_page()
        self.load_demo(page)
        result = page.evaluate("""async () => {
          const all = await fetch('/api/history').then(response => response.json());
          const limited = await fetch('/api/history?limit=1').then(response => response.json());
          const badInteger = await fetch('/api/history?limit=1.5');
          const outOfBounds = await fetch('/api/history?limit=201');
          const write = await fetch('/api/history', { method: 'POST' });
          return { all, limited, errors: [badInteger.status, outOfBounds.status, write.status] };
        }""")
        self.assertEqual(result["errors"], [400, 400, 404])
        self.assertEqual(len(result["all"]["sessions"]), 2)
        self.assertEqual(result["limited"]["sessions"], result["all"]["sessions"][:1])
        for response in (result["all"], result["limited"]):
            self.assertEqual(response["summary"], summarize_sessions(response["sessions"]))

    def test_empty_fixture_renders_the_shared_empty_state(self):
        page = self.new_page()
        data_script = (self.site / "demo" / "demo-data.js").read_text(encoding="utf-8")
        page.route("**/demo-data.js", lambda route: route.fulfill(
            content_type="application/javascript",
            body=data_script + "\nwindow.STREAMKIT_DEMO_DATA.history = [];\n",
        ))
        self.load_demo(page)
        self.open_history(page)
        expect(page.get_by_text("No session records yet", exact=True)).to_be_visible()
        expect(page.get_by_text("Stored sessions will appear here once session recording is connected.")).to_be_visible()
        expect(page.get_by_role("table")).to_have_count(0)
        payload = page.evaluate("fetch('/api/history').then(response => response.json())")
        self.assertEqual(payload, {"sessions": [], "summary": summarize_sessions([])})

    def test_failure_fixture_renders_the_shared_error_state(self):
        page = self.new_page()
        self.load_demo(page)
        page.evaluate("""() => {
          const demoFetch = window.fetch;
          window.fetch = (input, options) => input.startsWith('/api/history?')
            ? Promise.resolve(new Response(JSON.stringify({ error: 'History fixture failed.' }), { status: 500 }))
            : demoFetch(input, options);
        }""")
        self.open_history(page)
        expect(page.get_by_text("Session history unavailable", exact=True)).to_be_visible()
        expect(page.get_by_text("History fixture failed.", exact=True)).to_be_visible()
        expect(page.get_by_role("table")).to_have_count(0)
