import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from streamkit.server import create_server
from streamkit.servers import ServerRegistry, ServerRegistryError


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

    def test_servers_reject_wrong_field_types(self):
        with tempfile.TemporaryDirectory() as td:
            srv, thread, base = self.start_server(Path(td) / "servers.json")
            headers = {"X-Streamkit-Action": "servers:write"}
            base_payload = {
                "name": "OBS",
                "type": "obs",
                "host": "127.0.0.1",
                "port": 4455,
                "role": "encoder",
            }
            try:
                for payload in (
                    {**base_payload, "port": {}},
                    {**base_payload, "port": []},
                    {**base_payload, "port": "4455"},
                    {**base_payload, "port": True},
                    {**base_payload, "enabled": "false"},
                    {**base_payload, "enabled": 1},
                    {**base_payload, "name": {"x": 1}},
                    {**base_payload, "type": []},
                    {**base_payload, "host": {}},
                    {**base_payload, "role": {}},
                    {**base_payload, "notes": {}},
                    {**base_payload, "id": {}},
                    {**base_payload, "extra": 1},
                ):
                    with self.subTest(payload=payload):
                        status, result = self.request_json(
                            base + "/api/servers", method="POST", body=payload, headers=headers
                        )
                        self.assertEqual(status, 400, result)
                        self.assertIn("error", result)

                status, result = self.request_json(base + "/api/servers")
                self.assertEqual(status, 200)
                self.assertEqual(result["servers"], [])

                status, created = self.request_json(
                    base + "/api/servers",
                    method="POST",
                    body={**base_payload, "enabled": False, "notes": "studio", "id": "obs-main"},
                    headers=headers,
                )
                self.assertEqual(status, 201, created)
                self.assertFalse(created["enabled"])
                self.assertEqual(created["id"], "obs-main")

                for update in (
                    {"port": {}},
                    {"port": True},
                    {"enabled": "true"},
                    {"name": {"x": 1}},
                    {"type": []},
                    {"host": {}},
                    {"role": {}},
                    {"notes": {}},
                    {"id": "renamed"},
                    {"unknown": 1},
                ):
                    with self.subTest(update=update):
                        status, result = self.request_json(
                            base + "/api/servers/obs-main",
                            method="PUT",
                            body=update,
                            headers=headers,
                        )
                        self.assertEqual(status, 400, result)
                        self.assertIn("error", result)

                status, result = self.request_json(base + "/api/servers/obs-main")
                self.assertEqual(status, 200)
                self.assertEqual(result["port"], 4455)
                self.assertFalse(result["enabled"])
                self.assertEqual(result["notes"], "studio")
            finally:
                self.stop_server(srv, thread)

    def test_corrupt_registry_returns_500_json_error(self):
        with tempfile.TemporaryDirectory() as td:
            registry_path = Path(td) / "servers.json"
            registry_path.write_text("{bad", encoding="utf-8")
            srv, thread, base = self.start_server(registry_path)
            headers = {"X-Streamkit-Action": "servers:write"}
            try:
                for method, path, body, request_headers in (
                    ("GET", "/api/servers", None, None),
                    ("GET", "/api/servers/missing", None, None),
                    (
                        "POST",
                        "/api/servers",
                        {"name": "OBS", "type": "obs", "host": "127.0.0.1", "port": 4455},
                        headers,
                    ),
                    ("PUT", "/api/servers/missing", {"name": "OBS"}, headers),
                    ("DELETE", "/api/servers/missing", None, headers),
                ):
                    with self.subTest(method=method, path=path):
                        status, result = self.request_json(
                            base + path, method=method, body=body, headers=request_headers
                        )
                        self.assertEqual(status, 500, result)
                        self.assertIn("error", result)

                self.assertEqual(registry_path.read_text(encoding="utf-8"), "{bad")
                status, result = self.request_json(base + "/api/health")
                self.assertEqual(status, 200)
                self.assertEqual(result["status"], "ok")
            finally:
                self.stop_server(srv, thread)

    def test_registry_validation(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "servers.json"
            reg = ServerRegistry(path)
            with self.assertRaises(ValueError):
                reg.register({"name": "bad", "type": "nope", "host": "127.0.0.1", "port": 1234})
            with self.assertRaises(ValueError):
                reg.register({"name": "bad", "type": "obs", "host": "127.0.0.1", "port": 70000})

            valid = {"name": "OBS", "type": "obs", "host": "127.0.0.1", "port": 4455}
            for payload in (
                {**valid, "port": {}},
                {**valid, "port": []},
                {**valid, "port": "4455"},
                {**valid, "port": True},
                {**valid, "name": {"x": 1}},
                {**valid, "type": []},
                {**valid, "host": {}},
                {**valid, "role": {}},
                {**valid, "enabled": "false"},
                {**valid, "notes": {}},
                {**valid, "id": {}},
                {**valid, "extra": 1},
            ):
                with self.subTest(payload=payload):
                    with self.assertRaises(ValueError):
                        reg.register(payload)

            self.assertEqual(reg.list(), [])
            self.assertFalse(path.exists())

            created = reg.register(
                {
                    "id": " custom-1 ",
                    "name": " Home OBS ",
                    "type": "OBS",
                    "host": " 127.0.0.1 ",
                    "port": 4455,
                    "role": "Encoder",
                    "enabled": False,
                    "notes": "studio",
                }
            )
            self.assertEqual(created["id"], "custom-1")
            self.assertEqual(created["name"], "Home OBS")
            self.assertEqual(created["type"], "obs")
            self.assertEqual(created["role"], "encoder")
            self.assertFalse(created["enabled"])

            with self.assertRaises(ValueError):
                reg.register({**valid, "id": "custom-1"})

            for update in (
                {"port": {}},
                {"enabled": "true"},
                {"name": {"x": 1}},
                {"type": []},
                {"host": {}},
                {"role": {}},
                {"notes": {}},
                {"id": "renamed"},
                {"extra": 1},
            ):
                with self.subTest(update=update):
                    with self.assertRaises(ValueError):
                        reg.update("custom-1", update)

            self.assertEqual(reg.get("custom-1")["port"], 4455)
            self.assertEqual(reg.get("custom-1")["name"], "Home OBS")

            for raw in ("{bad", "[]", '{"version": 1}', '{"servers": {}}', '{"servers": [1]}'):
                with self.subTest(raw=raw):
                    path.write_text(raw, encoding="utf-8")
                    with self.assertRaises(ServerRegistryError):
                        reg.list()
                    with self.assertRaises(ServerRegistryError):
                        reg.register(valid)
                    with self.assertRaises(ServerRegistryError):
                        reg.update("custom-1", {"name": "x"})
                    with self.assertRaises(ServerRegistryError):
                        reg.delete("custom-1")
                path.unlink()

    def test_concurrent_registrations_are_serialized(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "servers.json"
            reg = ServerRegistry(path)
            worker_count = 8
            barrier = threading.Barrier(worker_count)
            errors = []

            def worker(index):
                try:
                    barrier.wait(timeout=5)
                    reg.register(
                        {
                            "name": f"Server {index}",
                            "type": "obs",
                            "host": "127.0.0.1",
                            "port": 4455 + index,
                        }
                    )
                except Exception as exc:  # pragma: no cover - only runs on failure
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(worker_count)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
                self.assertFalse(thread.is_alive())

            self.assertEqual(errors, [])
            servers = reg.list()
            self.assertEqual(len(servers), worker_count)
            self.assertEqual(len({item["id"] for item in servers}), worker_count)
            self.assertEqual([item.name for item in path.parent.iterdir()], ["servers.json"])


if __name__ == "__main__":
    unittest.main()
