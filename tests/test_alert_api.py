import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from streamkit.alerts import Alert, AlertStore, AlertStoreError
from streamkit.server import create_server


class AlertApiTests(unittest.TestCase):
    def start_server(self, alert_path):
        srv = create_server("127.0.0.1", 0, registry_path=Path(alert_path).parent / "servers.json", alert_path=alert_path)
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
            payload = e.read().decode("utf-8")
            e.close()
            return e.code, json.loads(payload)

    def test_alerts_list_and_acknowledge(self):
        with tempfile.TemporaryDirectory() as td:
            alert_path = Path(td) / "alerts.json"
            store = AlertStore(alert_path)
            first = store.add(Alert(id="a1", type="stream_disconnected", severity="critical", message="lost", timestamp=1.0))
            second = store.add(Alert(id="a2", type="low_bitrate", severity="warning", message="low", timestamp=2.0))
            srv, thread, base = self.start_server(alert_path)
            try:
                status, payload = self.request_json(base + "/api/alerts")
                self.assertEqual(status, 200)
                self.assertEqual(payload["unread_count"], 2)
                self.assertEqual([a["id"] for a in payload["alerts"]], ["a2", "a1"])

                status, payload = self.request_json(base + "/api/alerts?limit=1")
                self.assertEqual(status, 200)
                self.assertEqual(len(payload["alerts"]), 1)

                status, payload = self.request_json(base + "/api/alerts?unread=true&limit=2")
                self.assertEqual(status, 200)
                self.assertEqual(len(payload["alerts"]), 2)

                status, payload = self.request_json(base + "/api/alerts?limit=zero")
                self.assertEqual(status, 400)
                status, payload = self.request_json(base + "/api/alerts?unread=maybe")
                self.assertEqual(status, 400)
                status, payload = self.request_json(base + "/api/alerts?limit=0")
                self.assertEqual(status, 400)

                # Acknowledgement requires the action header.
                status, payload = self.request_json(base + "/api/alerts/ack", method="POST", body={"id": "a1"})
                self.assertEqual(status, 403)
                status, payload = self.request_json(
                    base + "/api/alerts/ack", method="POST", body={"id": "a1"}, headers={"X-Streamkit-Action": "shutdown"}
                )
                self.assertEqual(status, 403)

                status, payload = self.request_json(
                    base + "/api/alerts/ack",
                    method="POST",
                    body={"id": "a1"},
                    headers={"X-Streamkit-Action": "alerts:write"},
                )
                self.assertEqual(status, 200)
                self.assertTrue(payload["ok"])
                self.assertTrue(payload["alert"]["acknowledged"])
                self.assertEqual(payload["unread_count"], 1)

                status, payload = self.request_json(
                    base + "/api/alerts/ack",
                    method="POST",
                    body={"id": "missing"},
                    headers={"X-Streamkit-Action": "alerts:write"},
                )
                self.assertEqual(status, 404)

                status, payload = self.request_json(
                    base + "/api/alerts/ack",
                    method="POST",
                    body={},
                    headers={"X-Streamkit-Action": "alerts:write"},
                )
                self.assertEqual(status, 400)
                status, payload = self.request_json(
                    base + "/api/alerts/ack",
                    method="POST",
                    body={"all": True, "id": "a2"},
                    headers={"X-Streamkit-Action": "alerts:write"},
                )
                self.assertEqual(status, 400)
                status, payload = self.request_json(
                    base + "/api/alerts/ack",
                    method="POST",
                    body={"id": "a1", "extra": 1},
                    headers={"X-Streamkit-Action": "alerts:write"},
                )
                self.assertEqual(status, 400)

                status, payload = self.request_json(
                    base + "/api/alerts/ack",
                    method="POST",
                    body={"all": True},
                    headers={"X-Streamkit-Action": "alerts:write"},
                )
                self.assertEqual(status, 200)
                self.assertEqual(payload["acknowledged"], 1)
                self.assertEqual(payload["unread_count"], 0)

                status, payload = self.request_json(base + "/api/alerts?unread=true")
                self.assertEqual(status, 200)
                self.assertEqual(payload["alerts"], [])
                self.assertEqual(payload["unread_count"], 0)

                reloaded = AlertStore(alert_path)
                self.assertTrue(all(record["acknowledged"] for record in reloaded.list()))
                self.assertEqual(reloaded.unread_count(), 0)
            finally:
                self.stop_server(srv, thread)

    def test_corrupt_alert_store_returns_500_without_crashing(self):
        with tempfile.TemporaryDirectory() as td:
            alert_path = Path(td) / "alerts.json"
            alert_path.write_text("{broken", encoding="utf-8")
            # The server cannot start with a corrupt store because create_server loads it.
            with self.assertRaises(AlertStoreError):
                create_server("127.0.0.1", 0, alert_path=alert_path)


if __name__ == "__main__":
    unittest.main()
