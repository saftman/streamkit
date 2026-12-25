import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from streamkit.server import create_server
from streamkit.servers import ServerRegistry


class ServerApiTests(unittest.TestCase):
    def start_server(self, registry_path):
        srv = create_server("127.0.0.1", 0, registry_path=registry_path)
        host, port = srv.server_address[:2]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        time.sleep(0.1)
        return srv, thread, f"http://{host}:{port}"

    def stop_server(self, srv, thread):
        srv.shutdown()
        thread.join(timeout=2)
        srv.server_close()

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
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8")
            e.close()
            return e.code, json.loads(body)

    def test_health_endpoint_returns_real_fields(self):
        with tempfile.TemporaryDirectory() as td:
            srv, thread, base = self.start_server(Path(td) / "servers.json")
            try:
                status, payload = self.request_json(base + "/api/health")
                self.assertEqual(status, 200)
                self.assertEqual(payload["status"], "ok")
                self.assertIn("version", payload)
                self.assertIn("uptime_seconds", payload)
                self.assertIn("pid", payload)
                self.assertIn("disk", payload)
                self.assertIn("total_bytes", payload["disk"])
            finally:
                self.stop_server(srv, thread)

    def test_servers_crud_requires_action_header(self):
        with tempfile.TemporaryDirectory() as td:
            srv, thread, base = self.start_server(Path(td) / "servers.json")
            try:
                status, payload = self.request_json(
                    base + "/api/servers",
                    method="POST",
                    body={"name": "OBS", "type": "obs", "host": "127.0.0.1", "port": 4455},
                )
                self.assertEqual(status, 403)

                status, payload = self.request_json(
                    base + "/api/servers",
                    method="POST",
                    body={"name": "OBS", "type": "obs", "host": "127.0.0.1", "port": 4455, "role": "encoder"},
                    headers={"X-Streamkit-Action": "servers:write"},
                )
                self.assertEqual(status, 201)
                server_id = payload["id"]
                self.assertEqual(payload["name"], "OBS")

                status, payload = self.request_json(base + "/api/servers")
                self.assertEqual(status, 200)
                self.assertEqual(len(payload["servers"]), 1)

                status, payload = self.request_json(base + f"/api/servers/{server_id}")
                self.assertEqual(status, 200)
                self.assertEqual(payload["id"], server_id)

                status, payload = self.request_json(
                    base + f"/api/servers/{server_id}",
                    method="PUT",
                    body={"name": "OBS Main", "port": 4456},
                    headers={"X-Streamkit-Action": "servers:write"},
                )
                self.assertEqual(status, 200)
                self.assertEqual(payload["name"], "OBS Main")
                self.assertEqual(payload["port"], 4456)
                self.assertEqual(payload["host"], "127.0.0.1")

                status, payload = self.request_json(
                    base + f"/api/servers/{server_id}",
                    method="PUT",
                    body={"port": 70000},
                    headers={"X-Streamkit-Action": "servers:write"},
                )
                self.assertEqual(status, 400)

                status, payload = self.request_json(
                    base + f"/api/servers/{server_id}",
                    method="DELETE",
                    headers={"X-Streamkit-Action": "servers:write"},
                )
                self.assertEqual(status, 200)
                self.assertTrue(payload["ok"])

                status, payload = self.request_json(base + "/api/servers")
                self.assertEqual(status, 200)
                self.assertEqual(payload["servers"], [])
            finally:
                self.stop_server(srv, thread)

    def test_registry_validation(self):
        with tempfile.TemporaryDirectory() as td:
            reg = ServerRegistry(Path(td) / "servers.json")
            with self.assertRaises(ValueError):
                reg.register({"name": "bad", "type": "nope", "host": "127.0.0.1", "port": 1234})
            with self.assertRaises(ValueError):
                reg.register({"name": "bad", "type": "obs", "host": "127.0.0.1", "port": 70000})


if __name__ == "__main__":
    unittest.main()
