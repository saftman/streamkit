import base64
import hashlib
import http.client
import re
import tempfile
import threading
import unittest
from pathlib import Path

from streamkit.overlays import BACKGROUNDS, OVERLAYS, render_overlay
from streamkit.server import WEB_DIR, create_server


def directives(policy):
    return {name: values for name, *values in (part.split() for part in policy.split(";"))}


class ServerSecurityHeaderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.server = create_server(
            "127.0.0.1",
            0,
            registry_path=root / "servers.json",
            alert_path=root / "alerts.json",
            setup_path=root / "setup.json",
            auth_token="test-token-1234567890",
        )
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()

        def stop():
            self.server.shutdown()
            thread.join(timeout=5)
            self.server.server_close()

        self.addCleanup(stop)

    def headers(self, path, *, method="GET", host="127.0.0.1", token=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            headers = {"Host": host}
            if token:
                headers["Authorization"] = "Bearer test-token-1234567890"
            conn.request(method, path, headers=headers)
            # Only headers are read: the event stream never ends.
            response = conn.getresponse()
            return response.status, response.headers
        finally:
            conn.close()

    def test_every_response_has_the_security_headers_once(self):
        for path, options, status in (
            ("/", {}, 200),
            ("/", {"method": "HEAD"}, 200),
            ("/app.js", {}, 200),
            ("/missing", {}, 404),
            ("/", {"host": "unlisted.invalid"}, 421),
            ("/", {"host": "bad host"}, 400),
            ("/api/health", {}, 200),
            ("/api/health", {"token": False}, 401),
            ("/api/shutdown", {"method": "POST"}, 403),
            ("/api/events", {}, 200),
        ):
            with self.subTest(path=path, options=options):
                got, headers = self.headers(path, **options)
                self.assertEqual(got, status)
                self.assertEqual(headers.get_all("X-Frame-Options"), ["DENY"])
                self.assertEqual(headers.get_all("X-Content-Type-Options"), ["nosniff"])
                self.assertEqual(headers.get_all("Referrer-Policy"), ["no-referrer"])
                self.assertEqual(len(headers.get_all("Content-Security-Policy")), 1)
                policy = directives(headers["Content-Security-Policy"])
                self.assertEqual(policy["default-src"], ["'self'"])
                self.assertEqual(policy["frame-ancestors"], ["'none'"])
                self.assertNotIn("unsafe", headers["Content-Security-Policy"])

    def test_api_responses_are_never_stored(self):
        for path, options in (
            ("/api/health", {}),
            ("/api/health", {"token": False}),
            ("/api/missing", {}),
            ("/api/health", {"host": "unlisted.invalid"}),
            ("/api/events", {}),
        ):
            with self.subTest(path=path, options=options):
                values = self.headers(path, **options)[1].get_all("Cache-Control")
                self.assertEqual(len(values), 1)
                self.assertIn("no-store", values[0])

    def test_generated_overlay_styles_are_allowed_in_the_preview(self):
        styles = directives(self.headers("/")[1]["Content-Security-Policy"])["style-src"]
        for kind in OVERLAYS:
            for background in BACKGROUNDS:
                with self.subTest(kind=kind, background=background):
                    html = render_overlay(kind, "</style><style>custom", background)
                    found = re.findall(r"<style>(.*?)</style>", html, re.S)
                    self.assertEqual(len(found), 1)
                    digest = base64.b64encode(hashlib.sha256(found[0].encode("utf-8")).digest()).decode("ascii")
                    self.assertIn(f"'sha256-{digest}'", styles)

    def test_connection_overlay_allows_obs_css_and_same_origin_framing(self):
        status, headers = self.headers("/connection-overlay.html?mode=always", token=False)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_all("X-Frame-Options"), ["SAMEORIGIN"])
        policy = directives(headers["Content-Security-Policy"])
        self.assertEqual(policy["frame-ancestors"], ["'self'"])
        self.assertEqual(policy["style-src"], ["'unsafe-inline'"])
        self.assertEqual(policy["script-src"], ["'self'"])

    def test_dashboard_files_have_no_inline_code_blocked_by_the_policy(self):
        for name in ("index.html", "app.js"):
            text = (WEB_DIR / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertNotRegex(text, r"\sstyle=[\"']")
                self.assertNotRegex(text, r"<style\b")
                self.assertNotRegex(text, r"\son[a-z]+=[\"']")
                self.assertNotRegex(text, r"<script(?![^>]*\bsrc=)[^>]*>")


if __name__ == "__main__":
    unittest.main()
