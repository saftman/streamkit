import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(__file__))
from fake_services import FakeObsServer  # noqa: E402

from streamkit.alerts import Alert, AlertStore  # noqa: E402
from streamkit.server import create_server, main  # noqa: E402
from streamkit.setup import SetupConfig, SetupStore  # noqa: E402


def monitor_result(config, now):
    return {
        "status": "unavailable",
        "note": "test probe",
        "api_url": None,
        "paths": [],
        "primary_ready": False,
        "backup_ready": False,
        "bitrate_kbps": None,
        "outgoing_bitrate_kbps": None,
        "quality": {"status": "unavailable", "label": "Unavailable", "basis": "test probe"},
        "started_at": None,
        "uptime_seconds": None,
        "active_ingest": None,
        "error_code": None,
        "updated_at": now,
    }


class SSEClient:
    def __init__(self, base, headers=None, since=None):
        parsed = urlsplit(base)
        self.conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
        request_headers = {"Accept": "text/event-stream"}
        request_headers.update(headers or {})
        path = "/api/events" + (f"?since={since}" if since is not None else "")
        self.conn.request("GET", path, headers=request_headers)
        self.resp = self.conn.getresponse()
        self.status = self.resp.status
        self.headers = dict(self.resp.getheaders())

    def next_event(self, timeout=3.0):
        if self.conn.sock is not None:
            self.conn.sock.settimeout(timeout)
        event = None
        data = []
        event_id = None
        while True:
            raw = self.resp.readline()
            if not raw:
                raise EOFError("SSE stream closed")
            line = raw.decode("utf-8").rstrip("\r\n")
            if line == "":
                if event is not None:
                    payload = json.loads("\n".join(data)) if data else None
                    return {"event": event, "data": payload, "id": event_id}
                continue
            if line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            if value.startswith(" "):
                value = value[1:]
            if field == "event":
                event = value
            elif field == "data":
                data.append(value)
            elif field == "id":
                event_id = int(value) if value.isdigit() else value
            elif field == "retry":
                continue

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


class StateApiTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.setup_path = self.root / "setup.json"
        self.state_path = self.root / "dashboard-state.json"
        self.alert_path = self.root / "alerts.json"
        self.registry_path = self.root / "servers.json"
        self.servers = []
        self.sse_clients = []

    def tearDown(self):
        for client in self.sse_clients:
            client.close()
        for srv, thread in self.servers:
            srv.shutdown()
            thread.join(timeout=2)
            srv.server_close()
        self.td.cleanup()

    def start_server(self, **kwargs):
        options = dict(
            registry_path=self.registry_path,
            alert_path=self.alert_path,
            setup_path=self.setup_path,
            state_path=self.state_path,
            monitor_probe=monitor_result,
        )
        options.update(kwargs)
        srv = create_server("127.0.0.1", 0, **options)
        host, port = srv.server_address[:2]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        time.sleep(0.1)
        self.servers.append((srv, thread))
        return srv, f"http://{host}:{port}"

    def request_json(self, url, *, method="GET", body=None, headers=None):
        data = None
        req_headers = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, method=method, headers=req_headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode("utf-8")
            exc.close()
            return exc.code, json.loads(payload)

    def command(self, base, payload, headers=None):
        merged = {"X-Streamkit-Action": "state:write"}
        merged.update(headers or {})
        return self.request_json(base + "/api/state/command", method="POST", body=payload, headers=merged)

    def open_sse(self, base, headers=None, since=None):
        client = SSEClient(base, headers=headers, since=since)
        self.sse_clients.append(client)
        return client

    def test_connection_overlay_returns_only_fresh_ingest_quality(self):
        def measured(config, now):
            result = monitor_result(config, now)
            result.update(
                status="measured", primary_ready=True, bitrate_kbps=649.5,
                note="internal relay address and identifiers",
                quality={"status": "low", "label": "Low bitrate", "basis": "raw path details"},
            )
            return result

        server, base = self.start_server(monitor_probe=measured)
        url = base + "/api/overlay/connection"
        headers = {"X-Streamkit-Action": "overlay:status"}

        self.assertEqual(self.request_json(url)[0], 403)
        self.assertEqual(self.request_json(url, headers=headers), (200, {
            "status": "unavailable", "bitrate_kbps": None,
        }))
        server.state_service.poll_monitoring(now=time.time())
        self.assertEqual(self.request_json(url, headers=headers), (200, {
            "status": "low", "bitrate_kbps": 649.5,
        }))
        server.state_service.poll_monitoring(now=time.time() - 11)
        self.assertEqual(self.request_json(url, headers=headers), (200, {
            "status": "unavailable", "bitrate_kbps": None,
        }))

    def test_connection_overlay_respects_dashboard_authentication(self):
        _, base = self.start_server(auth_token="synthetic-dashboard-token")
        url = base + "/api/overlay/connection"
        headers = {"X-Streamkit-Action": "overlay:status"}
        self.assertEqual(self.request_json(url, headers=headers)[0], 401)
        headers["Authorization"] = "Bearer synthetic-dashboard-token"
        self.assertEqual(self.request_json(url, headers=headers)[0], 200)

    def test_overlay_token_allows_only_read_only_status_when_dashboard_auth_enabled(self):
        dashboard_token = "synthetic-dashboard-token"
        overlay_token = "synthetic-overlay-token-123456"
        self.setup_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "deployment": "local",
                    "stream_key": "overlay-secret-stream-key",
                    "obs_password": "overlay-obs-secret",
                }
            ),
            encoding="utf-8",
        )

        def measured(config, now):
            result = monitor_result(config, now)
            result.update(
                status="measured", primary_ready=True, bitrate_kbps=649.5,
                note="internal relay address and identifiers",
                quality={"status": "low", "label": "Low bitrate", "basis": "raw path details"},
            )
            return result

        server, base = self.start_server(
            auth_token=dashboard_token,
            overlay_token=overlay_token,
            monitor_probe=measured,
        )
        server.state_service.poll_monitoring(now=time.time())
        url = base + "/api/overlay/connection"
        overlay_headers = {
            "X-Streamkit-Action": "overlay:status",
            "X-Streamkit-Overlay-Token": overlay_token,
        }
        self.assertEqual(
            self.request_json(url, headers=overlay_headers),
            (200, {"status": "low", "bitrate_kbps": 649.5}),
        )

        for headers in (
            {"X-Streamkit-Action": "overlay:status"},
            {"X-Streamkit-Action": "overlay:status", "X-Streamkit-Overlay-Token": "wrong-overlay-token-123456"},
        ):
            status, payload = self.request_json(url, headers=headers)
            self.assertEqual(status, 401)
            self.assertEqual(payload, {"error": "Authentication required", "auth_required": True})

        status, _ = self.request_json(url, headers={"X-Streamkit-Overlay-Token": overlay_token})
        self.assertEqual(status, 403)

        status, _ = self.request_json(
            url,
            headers={"X-Streamkit-Action": "overlay:status", "Authorization": f"Bearer {dashboard_token}"},
        )
        self.assertEqual(status, 200)

        for path in ("/api/state", "/api/events", "/api/health", "/api/setup", "/api/alerts", "/api/servers"):
            status, payload = self.request_json(
                base + path,
                headers={"X-Streamkit-Overlay-Token": overlay_token},
            )
            self.assertEqual(status, 401, path)
            self.assertEqual(payload, {"error": "Authentication required", "auth_required": True})

        command = {"type": "automation.set", "payload": {"manual_override": "brb"}, "expected_revision": 0}
        status, _ = self.request_json(
            base + "/api/state/command",
            method="POST",
            body=command,
            headers={"X-Streamkit-Action": "state:write", "X-Streamkit-Overlay-Token": overlay_token},
        )
        self.assertEqual(status, 401)
        status, _ = self.request_json(
            base + "/api/overlay",
            method="POST",
            body={"kind": "brb"},
            headers={"X-Streamkit-Action": "overlay:render", "X-Streamkit-Overlay-Token": overlay_token},
        )
        self.assertEqual(status, 401)

        server.state_service.poll_monitoring(now=time.time())
        status, payload = self.request_json(url, headers=overlay_headers)
        self.assertEqual(status, 200)
        self.assertEqual(set(payload), {"status", "bitrate_kbps"})
        serialized = json.dumps(payload)
        for secret in (dashboard_token, overlay_token, "overlay-secret-stream-key", "overlay-obs-secret"):
            self.assertNotIn(secret, serialized)

    def test_overlay_access_is_disabled_without_overlay_token(self):
        server, base = self.start_server(auth_token="synthetic-dashboard-token")
        server.state_service.poll_monitoring(now=time.time())
        url = base + "/api/overlay/connection"
        status, payload = self.request_json(
            url,
            headers={
                "X-Streamkit-Action": "overlay:status",
                "X-Streamkit-Overlay-Token": "synthetic-overlay-token-123456",
            },
        )
        self.assertEqual(status, 401)
        self.assertEqual(payload, {"error": "Authentication required", "auth_required": True})
        status, _ = self.request_json(
            url,
            headers={"X-Streamkit-Action": "overlay:status", "Authorization": "Bearer synthetic-dashboard-token"},
        )
        self.assertEqual(status, 200)

    def test_overlay_client_reads_token_from_fragment_and_sends_restricted_header(self):
        web = Path(__file__).resolve().parents[1] / "streamkit" / "web"
        overlay_js = (web / "connection-overlay.js").read_text(encoding="utf-8")
        overlay_html = (web / "connection-overlay.html").read_text(encoding="utf-8")
        app_js = (web / "app.js").read_text(encoding="utf-8")
        self.assertIn("location.hash", overlay_js)
        self.assertNotIn('params.get("token")', overlay_js)
        self.assertIn("X-Streamkit-Overlay-Token", overlay_js)
        self.assertIn('url.hash = "token="', app_js)
        self.assertIn('name="referrer" content="no-referrer"', overlay_html)

    def test_snapshot_command_conflict_and_idempotency(self):
        self.setup_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "deployment": "local",
                    "stream_key": "api-state-secret-4321",
                    "obs_password": "api-obs-secret",
                }
            ),
            encoding="utf-8",
        )
        srv, base = self.start_server()
        status, payload = self.request_json(base + "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(payload["revision"], 0)
        self.assertEqual(payload["stream"]["status"], "unavailable")
        self.assertNotIn("api-state-secret-4321", json.dumps(payload))
        self.assertNotIn("api-obs-secret", json.dumps(payload))

        status, payload = self.request_json(
            base + "/api/state/command",
            method="POST",
            body={"type": "automation.set", "payload": {"manual_override": "brb"}, "expected_revision": 0},
        )
        self.assertEqual(status, 403)
        status, payload = self.command(
            base,
            {"type": "automation.set", "payload": {"manual_override": "brb"}, "expected_revision": 0},
            headers={"X-Streamkit-Action": "alerts:write"},
        )
        self.assertEqual(status, 403)
        status, payload = self.command(base, {"type": "unknown.command", "payload": {}})
        self.assertEqual(status, 400)
        status, payload = self.command(base, {"type": "automation.set", "payload": {"manual_override": "brb"}, "expected_revision": "zero"})
        self.assertEqual(status, 400)

        command = {
            "type": "automation.set",
            "payload": {"manual_override": "brb"},
            "expected_revision": 0,
            "command_id": "api-cmd-1",
        }
        status, payload = self.command(base, command)
        self.assertEqual(status, 200, payload)
        self.assertFalse(payload["duplicate"])
        self.assertEqual(payload["revision"], 1)
        self.assertEqual(payload["state"]["automation"]["status"], "manual_brb")
        self.assertTrue(self.state_path.is_file())

        status, duplicate = self.command(base, command)
        self.assertEqual(status, 200)
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["revision"], 1)

        status, conflict = self.command(base, {"type": "settings.update", "payload": {"stream_target": "YouTube"}, "expected_revision": 0})
        self.assertEqual(status, 409)
        self.assertTrue(conflict["conflict"])
        self.assertEqual(conflict["current_revision"], 1)
        self.assertEqual(conflict["state"]["revision"], 1)

        status, payload = self.command(
            base,
            {"type": "settings.update", "payload": {"stream_target": "YouTube"}, "expected_revision": 1},
        )
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["revision"], 2)
        self.assertEqual(payload["state"]["settings"]["stream_target"], "YouTube")

        status, payload = self.request_json(base + "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(payload["revision"], 2)
        self.assertEqual(payload["settings"]["stream_target"], "YouTube")

    def test_sse_snapshot_broadcast_ordering_replay_heartbeat_and_reconnect(self):
        srv, base = self.start_server(heartbeat_seconds=0.25)
        c1 = self.open_sse(base)
        c2 = self.open_sse(base)
        self.assertEqual(c1.status, 200)
        self.assertIn("text/event-stream", c1.headers.get("Content-Type", ""))
        first1 = c1.next_event()
        first2 = c2.next_event()
        self.assertEqual(first1["event"], "snapshot")
        self.assertEqual(first1["data"]["revision"], 0)
        self.assertEqual(first2["event"], "snapshot")

        status, payload = self.command(base, {"type": "automation.set", "payload": {"manual_override": "brb"}, "expected_revision": 0})
        self.assertEqual(status, 200)
        e1 = c1.next_event()
        e2 = c2.next_event()
        self.assertEqual(e1["event"], "state")
        self.assertEqual(e1["id"], 1)
        self.assertEqual(e1["data"]["revision"], 1)
        self.assertEqual(e2["data"]["revision"], 1)
        self.assertEqual(e2["data"]["automation"]["status"], "manual_brb")
        self.assertEqual(e2["data"]["activity"][0]["message"], "Automation manual override set to BRB.")

        # Two concurrent commands from different clients are ordered by revision.
        status, payload = self.command(base, {"type": "automation.set", "payload": {"manual_override": "live"}, "expected_revision": 1})
        self.assertEqual(status, 200)
        status, payload = self.command(base, {"type": "settings.update", "payload": {"stream_target": "YouTube"}, "expected_revision": 2})
        self.assertEqual(status, 200)
        c1_events = [c1.next_event() for _ in range(2)]
        c2_events = [c2.next_event() for _ in range(2)]
        self.assertEqual([event["data"]["revision"] for event in c1_events], [2, 3])
        self.assertEqual([event["data"]["revision"] for event in c2_events], [2, 3])
        self.assertEqual([event["id"] for event in c1_events], [2, 3])
        self.assertEqual(c1_events[1]["data"]["settings"]["stream_target"], "YouTube")

        # Heartbeat arrives when idle and reports the current revision.
        idle_start = time.time()
        for _ in range(3):
            beat = c1.next_event(timeout=2)
            if beat["event"] == "heartbeat":
                break
        self.assertEqual(beat["event"], "heartbeat")
        self.assertEqual(beat["data"]["revision"], 3)
        self.assertGreaterEqual(idle_start, 0)

        # A reconnect with Last-Event-ID receives only missed events, then live updates.
        c3 = self.open_sse(base, headers={"Last-Event-ID": "2"})
        replay = c3.next_event()
        self.assertEqual(replay["event"], "state")
        self.assertEqual(replay["id"], 3)
        self.assertEqual(replay["data"]["revision"], 3)
        status, payload = self.command(
            base,
            {"type": "automation.set", "payload": {"enabled": False, "manual_override": None}, "expected_revision": 3},
        )
        self.assertEqual(status, 200)
        live = c3.next_event()
        self.assertEqual(live["data"]["revision"], 4)
        self.assertEqual(live["data"]["automation"]["status"], "disabled")

        # A client that missed too much gets a fresh snapshot instead of partial history.
        c4 = self.open_sse(base, since=-1)
        snap = c4.next_event()
        self.assertEqual(snap["event"], "snapshot")
        self.assertEqual(snap["data"]["revision"], 4)
        # A client at the current revision gets a heartbeat, not a snapshot.
        c5 = self.open_sse(base, since=4)
        same = c5.next_event(timeout=2)
        self.assertEqual(same["event"], "heartbeat")

        # Closing one SSE client does not affect the other.
        c1.close()
        status, payload = self.command(base, {"type": "automation.set", "payload": {"manual_override": "brb"}, "expected_revision": 4})
        self.assertEqual(status, 200)
        for _ in range(6):
            final = c2.next_event()
            if final["event"] == "state" and final["data"]["revision"] >= 5:
                break
        self.assertEqual(final["event"], "state")
        self.assertEqual(final["data"]["revision"], 5)
        self.assertEqual(final["data"]["automation"]["status"], "manual_brb")
        c2.close()
        c3.close()
        c4.close()
        c5.close()

    def test_auth_for_api_sse_commands_and_static_assets(self):
        token = "dashboard-token-1234567890"
        srv, base = self.start_server(auth_token=token)
        status, payload = self.request_json(base + "/api/state")
        self.assertEqual(status, 401)
        self.assertTrue(payload["auth_required"])
        self.assertEqual(payload["error"], "Authentication required")
        status, payload = self.request_json(base + "/api/state", headers={"X-Streamkit-Token": "wrong-token-1234567890"})
        self.assertEqual(status, 401)
        status, payload = self.request_json(base + "/api/state", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(status, 200)
        status, payload = self.request_json(base + "/api/state", headers={"X-Streamkit-Token": token})
        self.assertEqual(status, 200)

        anonymous_sse = self.open_sse(base)
        self.assertEqual(anonymous_sse.status, 401)
        anonymous_sse.close()
        authed = self.open_sse(base, headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(authed.status, 200)
        self.assertEqual(authed.next_event()["event"], "snapshot")
        authed.close()

        command = {"type": "automation.set", "payload": {"manual_override": "brb"}, "expected_revision": 0}
        status, payload = self.command(base, command)
        self.assertEqual(status, 401)
        status, payload = self.command(base, command, headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["revision"], 1)

        # Static dashboard assets load without a token so the UI can show its sign-in prompt.
        with urllib.request.urlopen(base + "/", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Cache-Control"), "no-cache")
            self.assertIn(b"StreamKit", resp.read())
        with urllib.request.urlopen(base + "/app.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Cache-Control"), "no-cache")

    def test_existing_endpoint_hooks_update_synced_state(self):
        AlertStore(self.alert_path).add(
            Alert(id="alert-state-1", type="low_bitrate", severity="warning", message="Low bitrate", timestamp=1.0)
        )
        srv, base = self.start_server()
        status, payload = self.request_json(base + "/api/state")
        self.assertEqual(payload["alerts"]["unread_count"], 1)

        status, payload = self.request_json(
            base + "/api/alerts/ack",
            method="POST",
            body={"id": "alert-state-1"},
            headers={"X-Streamkit-Action": "alerts:write"},
        )
        self.assertEqual(status, 200)
        status, payload = self.request_json(base + "/api/state")
        self.assertEqual(payload["alerts"]["unread_count"], 0)
        self.assertEqual(payload["activity"][0]["type"], "alerts.acknowledged")

        status, payload = self.request_json(
            base + "/api/servers",
            method="POST",
            body={"name": "Home OBS", "type": "obs", "host": "127.0.0.1", "port": 4455, "role": "encoder"},
            headers={"X-Streamkit-Action": "servers:write"},
        )
        self.assertEqual(status, 201, payload)
        server_id = payload["id"]
        status, payload = self.request_json(base + "/api/state")
        self.assertTrue(any(item["id"] == server_id for item in payload["servers"]))
        self.assertEqual(payload["activity"][0]["type"], "servers.updated")

        status, payload = self.request_json(
            base + "/api/setup",
            method="POST",
            body={"stream_key": "hook-secret-0000", "live_scene": "Live Program", "low_bitrate_kbps": 900},
            headers={"X-Streamkit-Action": "setup:write"},
        )
        self.assertEqual(status, 200, payload)
        status, payload = self.request_json(base + "/api/state")
        self.assertEqual(payload["activity"][0]["type"], "setup.saved")
        self.assertEqual(payload["sources"][0]["label"], "Primary ingest")
        self.assertNotIn("hook-secret-0000", json.dumps(payload))

        with FakeObsServer(auth_password="obs-hook-pass", scenes=["Live Program", "BRB"], current_scene="Live Program") as obs:
            status, payload = self.request_json(
                base + "/api/setup/obs/test",
                method="POST",
                body={"host": "127.0.0.1", "port": obs.port, "password": "obs-hook-pass"},
                headers={"X-Streamkit-Action": "setup:write"},
            )
            self.assertEqual(status, 200, payload)
            self.assertTrue(payload["ok"])
        status, payload = self.request_json(base + "/api/state")
        self.assertEqual(payload["obs"]["status"], "connected")
        self.assertEqual(payload["obs"]["current_scene"], "Live Program")
        self.assertEqual(payload["obs"]["scenes"], ["Live Program", "BRB"])
        self.assertFalse(payload["obs"]["control_supported"])
        self.assertNotIn("obs-hook-pass", json.dumps(payload))

    def test_auto_monitor_updates_snapshot_without_requests(self):
        self.setup_path.write_text(json.dumps({"version": 1, "deployment": "local", "stream_key": "auto-key-4444"}), encoding="utf-8")
        srv, base = self.start_server(auto_monitor=True, monitor_interval=0.05)
        deadline = time.time() + 3
        revision = 0
        while time.time() < deadline:
            status, payload = self.request_json(base + "/api/state")
            revision = payload["revision"]
            if revision >= 1:
                break
            time.sleep(0.05)
        self.assertGreaterEqual(revision, 1)
        self.assertEqual(payload["monitoring"]["status"], "unavailable")
        self.assertEqual(payload["stream"]["status"], "unavailable")

    def test_cli_validates_overlay_token(self):
        with mock.patch.dict(os.environ, {"STREAMKIT_OVERLAY_TOKEN": "short"}, clear=True):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(["--host", "127.0.0.1", "--port", "0"])
            self.assertEqual(code, 2)
            self.assertIn("STREAMKIT_OVERLAY_TOKEN", stderr.getvalue())
            self.assertIn("at least 16", stderr.getvalue())

        token = "same-token-1234567890"
        with mock.patch.dict(
            os.environ,
            {"STREAMKIT_DASHBOARD_TOKEN": token, "STREAMKIT_OVERLAY_TOKEN": token},
            clear=True,
        ):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(["--host", "127.0.0.1", "--port", "0"])
            self.assertEqual(code, 2)
            self.assertIn("must differ", stderr.getvalue())
            self.assertNotIn(token, stderr.getvalue())

    def test_cli_refuses_unsafe_remote_configuration(self):
        env = dict(os.environ)
        env.pop("STREAMKIT_DASHBOARD_TOKEN", None)
        with mock.patch.dict(os.environ, env, clear=True):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(["--host", "0.0.0.0", "--port", "0"])
            self.assertEqual(code, 2)
            self.assertIn("STREAMKIT_DASHBOARD_TOKEN", stderr.getvalue())

        with mock.patch.dict(os.environ, {"STREAMKIT_DASHBOARD_TOKEN": "short"}, clear=False):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(["--host", "127.0.0.1", "--port", "0"])
            self.assertEqual(code, 2)
            self.assertIn("at least 16", stderr.getvalue())

        with mock.patch.dict(os.environ, {}, clear=False) as patched:
            patched.pop("STREAMKIT_DASHBOARD_TOKEN", None)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(["--host", "127.0.0.1", "--port", "0", "--tls-cert", "cert.pem"])
            self.assertEqual(code, 2)
            self.assertIn("--tls-cert and --tls-key", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
