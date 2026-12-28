"""Tests for the no-CLI desktop launcher."""

import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from streamkit import desktop

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


class FakeServer:
    def __init__(self, port, instance_id="instance-abc"):
        self.server_address = ("127.0.0.1", port)
        self.instance_id = instance_id
        self.served = False
        self.closed = False

    def serve_forever(self):
        self.served = True

    def server_close(self):
        self.closed = True


class DesktopLauncherTests(unittest.TestCase):
    def test_candidate_ports_starts_at_preferred_and_falls_back(self):
        self.assertEqual(desktop.candidate_ports(8765, attempts=3), [8765, 8766, 8767, 0])
        self.assertEqual(desktop.candidate_ports(0), [0])
        self.assertEqual(desktop.candidate_ports(65535, attempts=3), [65535, 0])
        self.assertEqual(desktop.candidate_ports(-1), [0])
        self.assertEqual(desktop.candidate_ports(70000), [0])

    def test_main_uses_next_free_port_when_preferred_is_busy(self):
        busy = {8765}

        def fake_free(host, port, kind="tcp"):
            return port not in busy

        with mock.patch.object(desktop, "create_server", return_value=FakeServer(8766)) as create, mock.patch.object(
            desktop, "port_is_free", side_effect=fake_free
        ), mock.patch.object(desktop.threading, "Thread") as thread, mock.patch.object(desktop, "_announce"):
            self.assertEqual(desktop.main(["--port", "8765"]), 0)
        self.assertEqual([call.args[1] for call in create.call_args_list], [8766])
        self.assertEqual(create.call_args.kwargs, {"auto_monitor": True})
        thread.assert_called_once()
        self.assertEqual(thread.call_args.kwargs["target"], desktop._open_when_ready)
        self.assertEqual(
            thread.call_args.kwargs["args"],
            ("http://127.0.0.1:8766/", "instance-abc"),
        )
        self.assertTrue(thread.return_value.start.called)

    def test_busy_port_is_never_bound_or_reused(self):
        with mock.patch.object(desktop, "port_is_free", return_value=False), mock.patch.object(
            desktop, "candidate_ports", return_value=[8765]
        ), mock.patch.object(desktop, "create_server") as create, mock.patch.object(
            desktop, "_show_error"
        ) as show, mock.patch.object(desktop, "_announce"):
            self.assertEqual(desktop.main(["--port", "8765", "--no-browser"]), 2)
        create.assert_not_called()
        self.assertIn("already in use", show.call_args.args[0])

    def test_no_browser_flag_skips_browser_and_env_does_too(self):
        with mock.patch.object(desktop, "create_server", return_value=FakeServer(8767)), mock.patch.object(
            desktop, "port_is_free", return_value=True
        ), mock.patch.object(desktop.threading, "Thread") as thread, mock.patch.object(desktop, "_announce"):
            self.assertEqual(desktop.main(["--port", "0", "--no-browser"]), 0)
            self.assertEqual(thread.call_count, 0)
            with mock.patch.dict(os.environ, {"STREAMKIT_NO_BROWSER": "1"}):
                self.assertEqual(desktop.main(["--port", "0"]), 0)
            self.assertEqual(thread.call_count, 0)

    def test_wait_for_own_dashboard_requires_matching_instance(self):
        calls = []

        def probe(url, timeout=1.0):
            calls.append(url)
            return {"service": "streamkit", "instance_id": "other"}

        clock = iter([0.0, 0.05, 0.2])
        self.assertFalse(
            desktop.wait_for_own_dashboard(
                "http://127.0.0.1:8765/",
                "expected",
                timeout=0.1,
                probe=probe,
                sleep=lambda _s: None,
                clock=lambda: next(clock),
            )
        )
        self.assertEqual(calls[0], "http://127.0.0.1:8765/api/health")
        self.assertFalse(desktop.wait_for_own_dashboard("http://127.0.0.1:8765/", ""))
        self.assertTrue(
            desktop.wait_for_own_dashboard(
                "http://127.0.0.1:8765/",
                "expected",
                timeout=0.1,
                probe=lambda url, timeout=1.0: {"service": "streamkit", "instance_id": "expected"},
                sleep=lambda _s: None,
                clock=lambda: 0.0,
            )
        )

    def test_foreign_dashboard_on_port_is_not_opened(self):
        class ForeignHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({"status": "ok", "service": "ossforge", "instance_id": "ours"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                return

        foreign = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ForeignHandler)
        thread = threading.Thread(target=foreign.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(foreign.server_close)
        self.addCleanup(foreign.shutdown)
        port = foreign.server_address[1]
        url = f"http://127.0.0.1:{port}/"
        self.assertFalse(
            desktop.wait_for_own_dashboard(url, "ours", timeout=0.3)
        )
        with mock.patch.object(desktop, "open_browser") as opened, mock.patch.object(desktop, "_announce"), mock.patch.object(
            desktop, "_log"
        ):
            desktop._open_when_ready(url, "ours")
        opened.assert_not_called()

    def test_open_when_ready_opens_only_matching_dashboard(self):
        with mock.patch.object(desktop, "wait_for_own_dashboard", return_value=True), mock.patch.object(
            desktop, "open_browser"
        ) as opened:
            desktop._open_when_ready("http://127.0.0.1:8766/", "ours")
        opened.assert_called_once_with("http://127.0.0.1:8766/")

    def test_open_browser_uses_default_browser_and_never_raises(self):
        with mock.patch.object(desktop.webbrowser, "open") as opened:
            desktop.open_browser("http://127.0.0.1:8765/")
        opened.assert_called_once_with("http://127.0.0.1:8765/", new=2)
        with mock.patch.object(desktop.webbrowser, "open", side_effect=RuntimeError("no browser")):
            desktop.open_browser("http://127.0.0.1:8765/")

    def test_startup_failure_returns_clean_error(self):
        with mock.patch.object(desktop, "create_server", side_effect=OSError("no socket")), mock.patch.object(
            desktop, "port_is_free", return_value=True
        ), mock.patch.object(desktop, "_show_error") as show:
            self.assertEqual(desktop.main(["--no-browser"]), 2)
        show.assert_called_once()
        self.assertIn("no socket", show.call_args.args[0])

    def test_launcher_runs_real_dashboard_without_cli_arguments(self):
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        with tempfile.TemporaryDirectory(prefix="streamkit-desktop-test-") as tmp:
            env = dict(os.environ)
            env["HOME"] = tmp
            env["USERPROFILE"] = tmp
            env["STREAMKIT_NO_BROWSER"] = "1"
            env["STREAMKIT_DESKTOP_NO_DIALOG"] = "1"
            proc = subprocess.Popen(
                [sys.executable, "-m", "streamkit.desktop", "--port", str(port)],
                cwd=str(ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                body = None
                for _ in range(150):
                    if proc.poll() is not None:
                        break
                    try:
                        with urllib.request.urlopen(base + "/", timeout=1) as res:
                            body = res.read().decode("utf-8")
                            break
                    except (urllib.error.URLError, OSError):
                        time.sleep(0.1)
                if body is None:
                    out, err = proc.communicate(timeout=5)
                    self.fail(f"desktop launcher did not start: {out} {err}")
                self.assertIn("streamkit", body.lower())
                self.assertIn("Dashboard", body)
                with urllib.request.urlopen(base + "/api/health", timeout=5) as res:
                    health = json.loads(res.read())
                self.assertEqual(health["service"], "streamkit")
                self.assertEqual(len(health["instance_id"]), 32)
                with urllib.request.urlopen(base + "/api/state", timeout=5) as res:
                    state = json.loads(res.read())
                self.assertGreaterEqual(state["revision"], 1)
                req = urllib.request.Request(
                    base + "/api/shutdown",
                    data=b"",
                    method="POST",
                    headers={"X-Streamkit-Action": "shutdown"},
                )
                with urllib.request.urlopen(req, timeout=5) as res:
                    self.assertEqual(json.loads(res.read()), {"ok": True})
                self.assertEqual(proc.wait(timeout=15), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=10)
                if proc.stdout is not None:
                    proc.stdout.close()
                if proc.stderr is not None:
                    proc.stderr.close()


if __name__ == "__main__":
    unittest.main()
