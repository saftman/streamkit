"""Tests for the no-CLI desktop launcher."""

import json
import os
import socket
import subprocess
import sys
import tempfile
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
    def __init__(self, port):
        self.server_address = ("127.0.0.1", port)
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
        servers = [FakeServer(8766)]

        def fake_create_server(host, port, **kwargs):
            if port == 8765:
                raise OSError("address already in use")
            return servers.pop(0)

        with mock.patch.object(desktop, "create_server", side_effect=fake_create_server) as create, mock.patch.object(
            desktop.threading, "Timer"
        ) as timer, mock.patch.object(desktop, "_announce"):
            self.assertEqual(desktop.main(["--port", "8765"]), 0)
        self.assertEqual([call.args[1] for call in create.call_args_list], [8765, 8766])
        self.assertEqual(create.call_args.kwargs, {"auto_monitor": True})
        timer.assert_called_once()
        self.assertEqual(timer.call_args.args, (0.35, desktop.open_browser))
        self.assertEqual(timer.call_args.kwargs, {"args": ("http://127.0.0.1:8766/",)})

    def test_no_browser_flag_skips_browser_and_env_does_too(self):
        with mock.patch.object(desktop, "create_server", return_value=FakeServer(8767)), mock.patch.object(
            desktop.threading, "Timer"
        ) as timer, mock.patch.object(desktop, "_announce"):
            self.assertEqual(desktop.main(["--port", "0", "--no-browser"]), 0)
            self.assertEqual(timer.call_count, 0)
            with mock.patch.dict(os.environ, {"STREAMKIT_NO_BROWSER": "1"}):
                self.assertEqual(desktop.main(["--port", "0"]), 0)
            self.assertEqual(timer.call_count, 0)

    def test_open_browser_uses_default_browser_and_never_raises(self):
        with mock.patch.object(desktop.webbrowser, "open") as opened:
            desktop.open_browser("http://127.0.0.1:8765/")
        opened.assert_called_once_with("http://127.0.0.1:8765/", new=2)
        with mock.patch.object(desktop.webbrowser, "open", side_effect=RuntimeError("no browser")):
            desktop.open_browser("http://127.0.0.1:8765/")

    def test_startup_failure_returns_clean_error(self):
        with mock.patch.object(desktop, "create_server", side_effect=OSError("no socket")), mock.patch.object(
            desktop, "_show_error"
        ) as show:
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
