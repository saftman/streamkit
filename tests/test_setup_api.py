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

sys.path.insert(0, os.path.dirname(__file__))
from fake_services import FakeObsServer, FakeRelayApi, FakeTcpListener, unused_port  # noqa: E402

from streamkit.server import create_server  # noqa: E402
from streamkit.setup import SetupConfig, SetupStore  # noqa: E402


class SetupApiTests(unittest.TestCase):
    def start_server(self, setup_path):
        srv = create_server(
            "127.0.0.1",
            0,
            registry_path=Path(setup_path).parent / "servers.json",
            alert_path=Path(setup_path).parent / "alerts.json",
            setup_path=setup_path,
        )
        host, port = srv.server_address[:2]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        time.sleep(0.1)
        return srv, thread, f"http://{host}:{port}"

    def stop_server(self, srv, thread):
        srv.shutdown()
        thread.join(timeout=2)
        srv.server_close()

    def request_json(self, url, *, method="GET", body=None, headers=None, raw_body=None):
        data = None
        req_headers = dict(headers or {})
        if raw_body is not None:
            data = raw_body
            req_headers.setdefault("Content-Type", "application/json")
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, method=method, headers=req_headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            payload = e.read().decode("utf-8")
            e.close()
            return e.code, json.loads(payload)

    def test_setup_get_save_update_and_secret_masking(self):
        with tempfile.TemporaryDirectory() as td:
            setup_path = Path(td) / "setup.json"
            srv, thread, base = self.start_server(setup_path)
            try:
                status, payload = self.request_json(base + "/api/setup")
                self.assertEqual(status, 200)
                self.assertFalse(payload["configured"])
                self.assertEqual(payload["config"]["deployment"], "local")
                self.assertEqual(payload["progress"]["completed"], 0)
                options = payload["options"]
                self.assertEqual(
                    [item["key"] for item in options["sources"]],
                    ["smartphone", "hardware_encoder", "obs", "custom_srt", "custom_rtmp"],
                )

                body = {
                    "deployment": "vps",
                    "source": "smartphone",
                    "preferred_protocol": "srt",
                    "advertise_host": "relay.example.com",
                    "stream_key": "api-secret-key-1234",
                    "backup_stream_key": "api-backup-key-5678",
                    "obs_host": "127.0.0.1",
                    "obs_port": 4455,
                    "obs_password": "api-obs-password",
                    "live_scene": "Live Program",
                    "brb_scene": "BRB",
                    "connection_lost_scene": "Lost",
                    "reconnecting_scene": "Waiting",
                    "low_bitrate_kbps": 850,
                    "recovery_delay_s": 4,
                    "completed_steps": ["deployment", "source", "ingest", "obs", "automation"],
                }
                status, payload = self.request_json(base + "/api/setup", method="POST", body=body)
                self.assertEqual(status, 403)
                status, payload = self.request_json(
                    base + "/api/setup", method="POST", body=body, headers={"X-Streamkit-Action": "setup:read"}
                )
                self.assertEqual(status, 403)
                status, payload = self.request_json(
                    base + "/api/setup",
                    method="POST",
                    body=body,
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 200, payload)
                self.assertTrue(payload["configured"])
                self.assertEqual(payload["progress"]["completed"], 5)
                self.assertEqual(payload["config"]["live_scene"], "Live Program")
                self.assertTrue(payload["config"]["stream_key_masked"].endswith("1234"))
                self.assertTrue(payload["config"]["obs_password_configured"])
                text = json.dumps(payload)
                for secret in ("api-secret-key-1234", "api-backup-key-5678", "api-obs-password"):
                    self.assertNotIn(secret, text)

                stored = SetupStore(setup_path).load()
                self.assertEqual(stored.stream_key, "api-secret-key-1234")
                self.assertEqual(stored.backup_stream_key, "api-backup-key-5678")
                self.assertEqual(stored.obs_password, "api-obs-password")

                # Partial update keeps omitted secrets; explicit null disables backup; clear removes password.
                status, payload = self.request_json(
                    base + "/api/setup",
                    method="POST",
                    body={"low_bitrate_kbps": 900, "recovery_delay_s": 6},
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 200, payload)
                stored = SetupStore(setup_path).load()
                self.assertEqual(stored.stream_key, "api-secret-key-1234")
                self.assertEqual(stored.backup_stream_key, "api-backup-key-5678")
                self.assertEqual(stored.obs_password, "api-obs-password")
                self.assertEqual(stored.low_bitrate_kbps, 900.0)

                status, payload = self.request_json(
                    base + "/api/setup",
                    method="POST",
                    body={"backup_stream_key": None, "clear_obs_password": True},
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 200, payload)
                stored = SetupStore(setup_path).load()
                self.assertIsNone(stored.backup_stream_key)
                self.assertEqual(stored.obs_password, "")

                status, payload = self.request_json(base + "/api/setup")
                self.assertEqual(status, 200)
                self.assertTrue(payload["configured"])
                self.assertEqual(payload["progress"]["completed"], 5)
                self.assertNotIn("api-secret-key-1234", json.dumps(payload))
                self.assertTrue(payload["config"]["stream_key_masked"].endswith("1234"))

                for bad_body in (
                    {"advertise_host": "rtmp://bad"},
                    {"deployment": []},
                    {"deployment": {}},
                    {"source": []},
                    {"source": {}},
                    {"rtmp_port": 70000},
                    {"rtmp_port": 9997},
                    {"stream_key": "****1234"},
                    {"unknown_field": 1},
                    {"completed_steps": ["nope"]},
                    {"low_bitrate_kbps": -5},
                ):
                    with self.subTest(bad_body=bad_body):
                        status, payload = self.request_json(
                            base + "/api/setup",
                            method="POST",
                            body=bad_body,
                            headers={"X-Streamkit-Action": "setup:write"},
                        )
                        self.assertEqual(status, 400)
                        self.assertIn("error", payload)
                status, payload = self.request_json(
                    base + "/api/setup",
                    method="POST",
                    raw_body=b"[]",
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 400)
                status, payload = self.request_json(
                    base + "/api/setup",
                    method="POST",
                    raw_body=b"{bad json",
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 400)
            finally:
                self.stop_server(srv, thread)

    def test_reveal_diagnostic_export_relay_and_missing_setup(self):
        with tempfile.TemporaryDirectory() as td:
            setup_path = Path(td) / "setup.json"
            srv, thread, base = self.start_server(setup_path)
            try:
                for method, url, body in (
                    ("POST", "/api/setup/reveal", {"field": "ingest"}),
                    ("POST", "/api/setup/relay", None),
                    ("GET", "/api/setup/export", None),
                ):
                    status, _ = self.request_json(base + url, method=method, body=body)
                    if method == "POST":
                        self.assertEqual(status, 403)
                    else:
                        self.assertEqual(status, 404)
                for method, url, body in (
                    ("POST", "/api/setup/reveal", {"field": "ingest"}),
                    ("POST", "/api/setup/relay", None),
                    ("POST", "/api/setup/verify", None),
                    ("POST", "/api/setup/obs/test", {}),
                ):
                    status, _ = self.request_json(
                        base + url, method=method, body=body, headers={"X-Streamkit-Action": "setup:write"}
                    )
                    self.assertEqual(status, 404 if url != "/api/setup/obs/test" else 200)
                status, payload = self.request_json(base + "/api/setup/export")
                self.assertEqual(status, 404)

                config = SetupConfig(
                    stream_key="reveal-secret-key-1111",
                    backup_stream_key="reveal-backup-key-2222",
                    obs_password="reveal-obs-password",
                    advertise_host="127.0.0.1",
                    source="obs",
                    preferred_protocol="rtmp",
                )
                config = config.with_completed("deployment", "source", "ingest", "obs", "automation")
                SetupStore(setup_path).save(config)

                for field_name, expected in (
                    ("stream_key", "reveal-secret-key-1111"),
                    ("backup_stream_key", "reveal-backup-key-2222"),
                    ("obs_password", "reveal-obs-password"),
                ):
                    status, payload = self.request_json(
                        base + "/api/setup/reveal",
                        method="POST",
                        body={"field": field_name},
                        headers={"X-Streamkit-Action": "setup:write"},
                    )
                    self.assertEqual(status, 200)
                    self.assertEqual(payload[field_name], expected)
                status, payload = self.request_json(
                    base + "/api/setup/reveal",
                    method="POST",
                    body={"field": "ingest"},
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 200)
                self.assertEqual(payload["endpoints"]["primary"]["rtmp_url"], "rtmp://127.0.0.1:1935/reveal-secret-key-1111")
                self.assertEqual(payload["endpoints"]["backup"]["obs_stream_key"], "reveal-backup-key-2222")
                status, payload = self.request_json(
                    base + "/api/setup/reveal",
                    method="POST",
                    body={"field": "other"},
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 400)

                status, payload = self.request_json(base + "/api/setup/export")
                self.assertEqual(status, 200)
                self.assertFalse(payload["secrets_included"])
                text = json.dumps(payload)
                for secret in ("reveal-secret-key-1111", "reveal-backup-key-2222", "reveal-obs-password"):
                    self.assertNotIn(secret, text)
                status, payload = self.request_json(base + "/api/setup/diagnostic")
                self.assertEqual(status, 200)
                self.assertEqual(payload["setup"]["stream_key"], "***")
                self.assertEqual(payload["setup"]["obs_password"], "***")
                text = json.dumps(payload)
                for secret in ("reveal-secret-key-1111", "reveal-backup-key-2222", "reveal-obs-password"):
                    self.assertNotIn(secret, text)
                self.assertIsNone(payload["verification"])
                status, payload = self.request_json(base + "/api/setup/diagnostic?verify=maybe")
                self.assertEqual(status, 400)

                status, payload = self.request_json(
                    base + "/api/setup/relay", method="POST", headers={"X-Streamkit-Action": "setup:write"}
                )
                self.assertEqual(status, 200)
                self.assertEqual(payload["filename"], "mediamtx.yml")
                self.assertIn("rtmpAddress: \"0.0.0.0:1935\"", payload["yaml"])
                self.assertIn("reveal-secret-key-1111", payload["yaml"])
                self.assertIn("reveal-backup-key-2222", payload["yaml"])

                status, payload = self.request_json(
                    base + "/api/setup/unknown",
                    method="POST",
                    body={},
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 404)
            finally:
                self.stop_server(srv, thread)

    def test_obs_test_and_verify_endpoints(self):
        with tempfile.TemporaryDirectory() as td:
            setup_path = Path(td) / "setup.json"
            srv, thread, base = self.start_server(setup_path)
            try:
                with FakeObsServer(auth_password="obs-pass", scenes=["Live", "BRB"], current_scene="Live") as obs:
                    config = SetupConfig(
                        deployment="local",
                        source="obs",
                        preferred_protocol="rtmp",
                        advertise_host="127.0.0.1",
                        obs_host="127.0.0.1",
                        obs_port=obs.port,
                        obs_password="obs-pass",
                        stream_key="verify-key-3333",
                    )
                    config = config.with_completed("deployment", "source", "ingest", "obs", "automation")
                    SetupStore(setup_path).save(config)

                    status, payload = self.request_json(
                        base + "/api/setup/obs/test",
                        method="POST",
                        body={},
                        headers={"X-Streamkit-Action": "setup:write"},
                    )
                    self.assertEqual(status, 200)
                    self.assertTrue(payload["ok"], payload)
                    self.assertEqual(payload["scenes"], ["Live", "BRB"])
                    self.assertEqual(payload["current_scene"], "Live")
                    self.assertNotIn("obs-pass", json.dumps(payload))

                    status, payload = self.request_json(
                        base + "/api/setup/obs/test",
                        method="POST",
                        body={"password": "wrong-password"},
                        headers={"X-Streamkit-Action": "setup:write"},
                    )
                    self.assertEqual(status, 200)
                    self.assertFalse(payload["ok"])
                    self.assertEqual(payload["error_code"], "auth_failed")
                    self.assertNotIn("wrong-password", json.dumps(payload))

                    status, payload = self.request_json(
                        base + "/api/setup/obs/test",
                        method="POST",
                        body={"host": "ws://bad", "port": 4455},
                        headers={"X-Streamkit-Action": "setup:write"},
                    )
                    self.assertEqual(status, 400)
                    status, payload = self.request_json(
                        base + "/api/setup/obs/test",
                        method="POST",
                        body={"extra": 1},
                        headers={"X-Streamkit-Action": "setup:write"},
                    )
                    self.assertEqual(status, 400)

                    with FakeRelayApi([("verify-key-3333", True)]) as api:
                        status, payload = self.request_json(
                            base + "/api/setup",
                            method="POST",
                            body={"api_port": api.port},
                            headers={"X-Streamkit-Action": "setup:write"},
                        )
                        self.assertEqual(status, 200, payload)
                        with FakeTcpListener() as rtmp:
                            status, payload = self.request_json(
                                base + "/api/setup",
                                method="POST",
                                body={"rtmp_port": rtmp.port},
                                headers={"X-Streamkit-Action": "setup:write"},
                            )
                            self.assertEqual(status, 200, payload)
                            status, payload = self.request_json(
                                base + "/api/setup/verify",
                                method="POST",
                                headers={"X-Streamkit-Action": "setup:write"},
                            )
                            self.assertEqual(status, 200, payload)
                            report = payload["verification"]
                            self.assertEqual(report["status"], "ok", report)
                            self.assertTrue(payload["setup"]["config"]["verified_at"] is not None)
                            self.assertIn("verify", payload["setup"]["config"]["completed_steps"])
                            self.assertNotIn("verify-key-3333", json.dumps(payload))
                            stored = SetupStore(setup_path).load()
                            self.assertIsNotNone(stored.verified_at)

                            # Changing a setting invalidates verification.
                            status, payload = self.request_json(
                                base + "/api/setup",
                                method="POST",
                                body={"live_scene": "Live Changed"},
                                headers={"X-Streamkit-Action": "setup:write"},
                            )
                            self.assertEqual(status, 200)
                            self.assertIsNone(payload["config"]["verified_at"])
                            self.assertNotIn("verify", payload["config"]["completed_steps"])

                            # Verification failure clears verification state and returns hints.
                            status, payload = self.request_json(
                                base + "/api/setup",
                                method="POST",
                                body={"obs_port": unused_port(), "rtmp_port": unused_port()},
                                headers={"X-Streamkit-Action": "setup:write"},
                            )
                            self.assertEqual(status, 200)
                            status, payload = self.request_json(
                                base + "/api/setup/verify",
                                method="POST",
                                headers={"X-Streamkit-Action": "setup:write"},
                            )
                            self.assertEqual(status, 200, payload)
                            self.assertEqual(payload["verification"]["status"], "failed")
                            self.assertIsNone(payload["setup"]["config"]["verified_at"])
                            self.assertTrue(payload["verification"]["troubleshooting"])
                            self.assertNotIn("obs-pass", json.dumps(payload))
            finally:
                self.stop_server(srv, thread)

    def test_obs_scene_switching_requires_opt_in_and_valid_scene(self):
        with tempfile.TemporaryDirectory() as td:
            setup_path = Path(td) / "setup.json"
            srv, thread, base = self.start_server(setup_path)
            headers = {"X-Streamkit-Action": "setup:write"}
            try:
                status, payload = self.request_json(
                    base + "/api/setup/obs/scene",
                    method="POST",
                    body={"scene": "BRB"},
                    headers=headers,
                )
                self.assertEqual(status, 404)

                with FakeObsServer(auth_password="scene-pass", scenes=["Live", "BRB"]) as obs:
                    config = SetupConfig(
                        deployment="local",
                        source="obs",
                        obs_host="127.0.0.1",
                        obs_port=obs.port,
                        obs_password="scene-pass",
                        obs_control_enabled=False,
                    )
                    SetupStore(setup_path).save(config)

                    status, payload = self.request_json(
                        base + "/api/setup/obs/scene",
                        method="POST",
                        body={"scene": "BRB"},
                    )
                    self.assertEqual(status, 403)
                    status, payload = self.request_json(
                        base + "/api/setup/obs/scene",
                        method="POST",
                        body={"scene": "BRB"},
                        headers=headers,
                    )
                    self.assertEqual(status, 403)
                    self.assertIn("opt-in", payload["error"])
                    self.assertNotIn("scene-pass", json.dumps(payload))
                    self.assertEqual(obs.server.current_scene, "Live")

                    status, payload = self.request_json(
                        base + "/api/setup",
                        method="POST",
                        body={"obs_control_enabled": True},
                        headers=headers,
                    )
                    self.assertEqual(status, 200, payload)
                    self.assertTrue(payload["config"]["obs_control_enabled"])
                    stored = SetupStore(setup_path).load()
                    self.assertTrue(stored.obs_control_enabled)

                    status, payload = self.request_json(
                        base + "/api/setup/obs/scene",
                        method="POST",
                        body={"scene": "BRB", "extra": 1},
                        headers=headers,
                    )
                    self.assertEqual(status, 400)
                    status, payload = self.request_json(
                        base + "/api/setup/obs/scene",
                        method="POST",
                        body={"scene": "   "},
                        headers=headers,
                    )
                    self.assertEqual(status, 400)

                    status, payload = self.request_json(
                        base + "/api/setup/obs/scene",
                        method="POST",
                        body={"scene": "BRB"},
                        headers=headers,
                    )
                    self.assertEqual(status, 200, payload)
                    self.assertTrue(payload["ok"], payload)
                    self.assertEqual(payload["scene"], "BRB")
                    self.assertEqual(payload["current_scene"], "BRB")
                    self.assertEqual(obs.server.current_scene, "BRB")
                    request = obs.server.messages[-1]["d"]
                    self.assertEqual(request["requestType"], "SetCurrentProgramScene")
                    self.assertEqual(request["requestData"], {"sceneName": "BRB"})
                    self.assertNotIn("scene-pass", json.dumps(payload))

                    status, payload = self.request_json(
                        base + "/api/setup/obs/scene",
                        method="POST",
                        body={"scene": "Missing"},
                        headers=headers,
                    )
                    self.assertEqual(status, 200, payload)
                    self.assertFalse(payload["ok"])
                    self.assertEqual(payload["error_code"], "request_failed")
                    self.assertIn("SetCurrentProgramScene", payload["error"])
                    self.assertNotIn("scene-pass", json.dumps(payload))
            finally:
                self.stop_server(srv, thread)

    def test_corrupt_setup_file_returns_clean_500(self):
        with tempfile.TemporaryDirectory() as td:
            setup_path = Path(td) / "setup.json"
            setup_path.write_text("{broken", encoding="utf-8")
            srv, thread, base = self.start_server(setup_path)
            try:
                for url in ("/api/setup", "/api/setup/export", "/api/setup/diagnostic"):
                    status, payload = self.request_json(base + url)
                    self.assertEqual(status, 500)
                    self.assertIn("error", payload)
                status, payload = self.request_json(
                    base + "/api/setup",
                    method="POST",
                    body={"live_scene": "Live"},
                    headers={"X-Streamkit-Action": "setup:write"},
                )
                self.assertEqual(status, 500)
            finally:
                self.stop_server(srv, thread)


if __name__ == "__main__":
    unittest.main()
