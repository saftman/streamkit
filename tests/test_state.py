import json
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from streamkit.alerts import AlertStore
from streamkit.servers import ServerRegistry
from streamkit.setup import SetupConfig, SetupStore
from streamkit.state import (
    DashboardState,
    RelayMonitor,
    StateConflict,
    StateStoreError,
)
from fake_services import FakeObsServer, unused_port


def make_monitor(status="unavailable", note="test monitor", **overrides):
    data = {
        "status": status,
        "note": note,
        "api_url": "http://127.0.0.1:9997/v3/paths/list",
        "paths": [],
        "primary_ready": False,
        "backup_ready": False,
        "bitrate_kbps": None,
        "outgoing_bitrate_kbps": None,
        "quality": {"status": "unavailable", "label": "Unavailable", "basis": "test"},
        "started_at": None,
        "uptime_seconds": None,
        "active_ingest": None,
        "error_code": None,
        "updated_at": None,
    }
    data.update(overrides)
    return data


class StateFixture(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.setup_store = SetupStore(self.root / "setup.json")
        self.alert_store = AlertStore(self.root / "alerts.json")
        self.registry = ServerRegistry(self.root / "servers.json")
        self.state_path = self.root / "dashboard-state.json"
        self.probe_calls = []

    def tearDown(self):
        self.td.cleanup()

    def make_state(self, monitor_result=None, **kwargs):
        def probe(config, now):
            self.probe_calls.append((config, now))
            if callable(monitor_result):
                return monitor_result(config, now)
            return make_monitor(**(monitor_result or {}))

        return DashboardState(
            registry=self.registry,
            alert_store=self.alert_store,
            setup_store=self.setup_store,
            state_path=self.state_path,
            monitor_probe=probe,
            **kwargs,
        )


class StateTests(StateFixture):
    def test_initial_snapshot_is_honest_and_secret_free(self):
        self.setup_store.save(SetupConfig(stream_key="state-secret-key-9876", obs_password="obs-secret-pass"))
        state = self.make_state()
        snap = state.snapshot(now=100.0)
        self.assertEqual(snap["revision"], 0)
        self.assertEqual(snap["authoritative"], "streamkit-local-server")
        self.assertEqual(snap["stream"]["status"], "unavailable")
        self.assertFalse(snap["stream"]["measured"])
        self.assertIsNone(snap["stream"]["bitrate_kbps"])
        self.assertEqual(snap["monitoring"]["status"], "unavailable")
        self.assertEqual(snap["obs"]["status"], "unknown")
        self.assertFalse(snap["obs"]["control_supported"])
        self.assertEqual(snap["automation"]["status"], "automatic")
        self.assertEqual(snap["sources"][0]["label"], "Primary ingest")
        self.assertEqual(snap["settings"]["stream_target"], "Twitch")
        self.assertEqual(snap["recordings"]["status"], "unavailable")
        self.assertEqual(snap["plugins"]["status"], "planned")
        text = json.dumps(snap)
        self.assertNotIn("state-secret-key-9876", text)
        self.assertNotIn("obs-secret-pass", text)
        self.assertIn("****9876", text)

    def test_monitor_updates_revision_and_stream_state(self):
        self.setup_store.save(SetupConfig(stream_key="stream-key-123456"))
        calls = {"n": 0}

        def result(config, now):
            calls["n"] += 1
            if calls["n"] == 1:
                return make_monitor("measured", primary_ready=True, bitrate_kbps=None, active_ingest="RTMP")
            return make_monitor(
                "measured",
                primary_ready=True,
                bitrate_kbps=3500.0,
                outgoing_bitrate_kbps=1200.0,
                quality={"status": "stable", "label": "Stable", "basis": "measured"},
                started_at="2026-12-26T10:00:00Z",
                uptime_seconds=120.0,
                active_ingest="RTMP",
            )

        state = self.make_state(result)
        first = state.poll_monitoring(now=100.0)
        self.assertEqual(first["revision"], 1)
        self.assertEqual(first["stream"]["status"], "live")
        self.assertTrue(first["stream"]["measured"])
        self.assertIsNone(first["stream"]["bitrate_kbps"])
        second = state.poll_monitoring(now=102.0)
        self.assertEqual(second["revision"], 2)
        self.assertEqual(second["stream"]["status"], "live")
        self.assertEqual(second["stream"]["bitrate_kbps"], 3500.0)
        self.assertEqual(second["stream"]["outgoing_bitrate_kbps"], 1200.0)
        self.assertEqual(second["stream"]["uptime_seconds"], 120.0)
        self.assertEqual(second["stream"]["quality"]["status"], "stable")
        self.assertNotIn("stream-key-123456", json.dumps(second))

    def test_monitor_offline_and_backup_status(self):
        self.setup_store.save(SetupConfig(stream_key="main-key-0001", backup_stream_key="backup-key-0002"))
        state = self.make_state(make_monitor("measured", primary_ready=False, backup_ready=True, active_ingest="SRT"))
        snap = state.poll_monitoring(now=50.0)
        self.assertEqual(snap["stream"]["status"], "degraded")
        self.assertTrue(snap["stream"]["active_source"].endswith("0002"))
        self.assertTrue(snap["stream"]["active_source"].startswith("*"))
        self.assertNotIn("backup-key-0002", json.dumps(snap))
        state2 = self.make_state(make_monitor("measured", primary_ready=False, backup_ready=False))
        snap2 = state2.poll_monitoring(now=51.0)
        self.assertEqual(snap2["stream"]["status"], "offline")
        self.assertIsNone(snap2["stream"]["active_source"])

    def test_monitor_probe_exception_is_reported_as_unavailable(self):
        def broken(config, now):
            raise RuntimeError("boom")

        state = self.make_state(broken)
        snap = state.poll_monitoring(now=10.0)
        self.assertEqual(snap["monitoring"]["status"], "unavailable")
        self.assertEqual(snap["monitoring"]["error_code"], "probe_error")
        self.assertIn("boom", snap["monitoring"]["note"])
        self.assertEqual(snap["stream"]["status"], "unavailable")

    def test_obs_probe_recording_and_staleness(self):
        state = self.make_state()
        result = {
            "ok": True,
            "host": "127.0.0.1",
            "port": 4455,
            "tls": False,
            "obs_websocket_version": "5.5.0",
            "rpc_version": 1,
            "authenticated": True,
            "scenes": ["Live", "BRB"],
            "current_scene": "Live",
            "error": None,
            "error_code": None,
            "elapsed_ms": 3.0,
            "password": "should-not-be-stored",
        }
        snap = state.record_obs_probe(result, now=100.0)
        self.assertEqual(snap["obs"]["status"], "connected")
        self.assertTrue(snap["obs"]["connected"])
        self.assertEqual(snap["obs"]["scenes"], ["Live", "BRB"])
        self.assertFalse(snap["obs"]["stale"])
        self.assertNotIn("should-not-be-stored", json.dumps(snap))
        later = state.snapshot(now=200.0)
        self.assertTrue(later["obs"]["stale"])
        self.assertIn("stale", later["obs"]["note"].lower())
        failed = state.record_obs_probe(
            {"ok": False, "host": "127.0.0.1", "port": 4455, "error": "auth failed", "error_code": "auth_failed"},
            now=201.0,
        )
        self.assertEqual(failed["obs"]["status"], "failed")
        self.assertFalse(failed["obs"]["connected"])
        self.assertEqual(failed["obs"]["error_code"], "auth_failed")

    def test_automation_commands_sync_idempotency_conflict_and_persistence(self):
        state = self.make_state()
        first = state.apply_command(
            {
                "type": "automation.set",
                "payload": {"manual_override": "brb"},
                "expected_revision": 0,
                "command_id": "cmd-1",
            },
            now=100.0,
        )
        self.assertTrue(first["ok"])
        self.assertFalse(first["duplicate"])
        self.assertEqual(first["revision"], 1)
        self.assertEqual(first["result"]["manual_override"], "brb")
        self.assertEqual(first["state"]["automation"]["status"], "manual_brb")
        self.assertEqual(first["state"]["activity"][0]["message"], "Automation manual override set to BRB.")
        self.assertTrue(self.state_path.is_file())

        duplicate = state.apply_command(
            {
                "type": "automation.set",
                "payload": {"manual_override": "brb"},
                "expected_revision": 0,
                "command_id": "cmd-1",
            },
            now=101.0,
        )
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["revision"], 1)
        self.assertEqual(state.revision, 1)

        with self.assertRaises(StateConflict) as ctx:
            state.apply_command(
                {"type": "automation.set", "payload": {"enabled": False}, "expected_revision": 0},
                now=102.0,
            )
        self.assertEqual(ctx.exception.current_revision, 1)
        self.assertEqual(ctx.exception.state["revision"], 1)

        second = state.apply_command(
            {"type": "automation.set", "payload": {"enabled": False, "manual_override": None}, "expected_revision": 1},
            now=103.0,
        )
        self.assertEqual(second["state"]["automation"]["status"], "disabled")
        third = state.apply_command(
            {"type": "automation.set", "payload": {"manual_override": "live"}, "expected_revision": 2},
            now=104.0,
        )
        self.assertEqual(third["state"]["automation"]["status"], "manual_live")

        reloaded = self.make_state()
        snap = reloaded.snapshot(now=200.0)
        self.assertFalse(snap["automation"]["enabled"])
        self.assertEqual(snap["automation"]["manual_override"], "live")

    def test_settings_update_and_command_validation(self):
        state = self.make_state()
        res = state.apply_command(
            {"type": "settings.update", "payload": {"stream_target": "YouTube"}, "expected_revision": 0},
            now=20.0,
        )
        self.assertEqual(res["state"]["settings"]["stream_target"], "YouTube")
        for bad in (
            [],
            {"type": "nope", "payload": {}},
            {"type": "automation.set", "payload": {"unknown": 1}},
            {"type": "automation.set", "payload": {}},
            {"type": "automation.set", "payload": {"enabled": "yes"}},
            {"type": "automation.set", "payload": {"manual_override": "off"}},
            {"type": "settings.update", "payload": {"stream_target": "TikTok"}},
            {"type": "settings.update", "payload": {"stream_target": "Twitch", "x": 1}},
            {"type": "automation.set", "payload": {"enabled": True}, "expected_revision": -1},
            {"type": "automation.set", "payload": {"enabled": True}, "expected_revision": True},
            {"type": "automation.set", "payload": {"enabled": True}, "command_id": ""},
            {"type": "automation.set", "payload": {"enabled": True}, "extra": 1},
            {"type": "automation.set", "payload": []},
            {"type": "", "payload": {}},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, StateConflict)):
                    state.apply_command(bad)

    def test_corrupt_or_invalid_state_file_is_rejected(self):
        self.state_path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(StateStoreError):
            self.make_state()
        self.state_path.write_text(json.dumps({"version": 99}), encoding="utf-8")
        with self.assertRaises(StateStoreError):
            self.make_state()
        self.state_path.write_text(json.dumps({"version": 1, "automation": {"enabled": "yes"}}), encoding="utf-8")
        with self.assertRaises(StateStoreError):
            self.make_state()

    def test_ingest_settings_persist_masked_and_validate(self):
        state = self.make_state()
        initial = state.snapshot()["settings"]["ingests"]
        self.assertEqual(len(initial), 3)
        self.assertFalse(any(item["configured"] for item in initial))
        result = state.apply_command({"type": "settings.update", "payload": {"ingests": [{"name": "Main", "url": "rtmp://ingest.example.com/live/secretkey"}, {"name": "Backup", "url": "srt://backup.example.com:8890?streamid=abc"}, {"name": "Ingest 3", "url": ""}]}}, now=100.0)
        self.assertTrue(result["result"]["ingests"][0]["configured"])
        self.assertEqual(result["result"]["ingests"][0]["masked_url"], "rtmp://ingest.example.com:1935/****")
        self.assertNotIn("secretkey", json.dumps(result))
        self.assertNotIn("secretkey", json.dumps(state.snapshot()))
        reloaded = self.make_state()
        self.assertEqual(reloaded.snapshot()["settings"]["ingests"][0]["name"], "Main")
        self.assertTrue(reloaded.snapshot()["settings"]["ingests"][1]["configured"])
        with self.assertRaises(ValueError):
            reloaded.apply_command({"type": "settings.update", "payload": {"ingests": [{"name": "Main", "url": "https://example.com/live"}, {"name": "Backup", "url": ""}, {"name": "Ingest 3", "url": ""}]}}, now=101.0)
        self.assertTrue(reloaded.snapshot()["settings"]["ingests"][0]["configured"])
        reloaded.apply_command({"type": "settings.update", "payload": {"ingests": [{"name": "Main", "url": "", "clear_url": True}, {"name": "Backup", "url": ""}, {"name": "Ingest 3", "url": ""}]}}, now=102.0)
        cleared = reloaded.snapshot()["settings"]["ingests"]
        self.assertFalse(cleared[0]["configured"])
        self.assertTrue(cleared[1]["configured"])

    def test_subscribe_initial_snapshot_replay_gap_and_close(self):
        state = self.make_state()
        initial, sub = state.subscribe()
        self.assertEqual(initial[0][0], "snapshot")
        self.assertEqual(initial[0][1]["revision"], 0)
        state.apply_command({"type": "settings.update", "payload": {"stream_target": "YouTube"}}, now=100.0)
        event = sub.get(timeout=1)
        self.assertEqual(event["event"], "state")
        self.assertEqual(event["revision"], 1)
        state.apply_command({"type": "automation.set", "payload": {"manual_override": "brb"}}, now=101.0)
        event2 = sub.get(timeout=1)
        self.assertEqual(event2["revision"], 2)
        state.unsubscribe(sub)

        # Replay from revision 1 sends only the newer event.
        replay, sub2 = state.subscribe(1)
        self.assertEqual([item[0] for item in replay], ["state"])
        self.assertEqual(replay[0][2], 2)
        state.unsubscribe(sub2)

        same, sub3 = state.subscribe(2)
        self.assertEqual(same[0][0], "heartbeat")
        state.unsubscribe(sub3)

        # Unknown old revision falls back to a fresh snapshot.
        snapshot_only, sub4 = state.subscribe(999)
        self.assertEqual(snapshot_only[0][0], "snapshot")
        state.unsubscribe(sub4)
        old_snapshot, sub5 = state.subscribe(-5)
        self.assertEqual(old_snapshot[0][0], "snapshot")
        state.close()
        self.assertIsNone(sub5.get(timeout=1))
        state.unsubscribe(sub5)


class FakeMediaMTXApi:
    def __init__(self):
        self.payload = {"items": []}
        self.fail = False
        holder = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if holder.fail:
                    self.send_response(503)
                    self.end_headers()
                    return
                body = json.dumps(holder.payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def port(self):
        return self.server.server_address[1]

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()


class RelayMonitorTests(unittest.TestCase):
    def config(self, port, **kwargs):
        return SetupConfig(
            deployment="local",
            stream_key="primary-secret-key",
            backup_stream_key="backup-secret-key",
            api_port=port,
            **kwargs,
        )

    def test_measured_paths_bytes_rates_and_masking(self):
        with FakeMediaMTXApi() as api:
            monitor = RelayMonitor(timeout=2)
            config = self.config(api.port)
            start = time.time() - 100.0
            online = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start))
            api.payload = {
                "items": [
                    {
                        "name": "primary-secret-key",
                        "ready": True,
                        "available": True,
                        "online": True,
                        "bytesReceived": 1000,
                        "bytesSent": 500,
                        "readerCount": 0,
                        "inboundFramesInError": 0,
                        "source": {"type": "rtmpConn"},
                        "tracks": ["H264"],
                        "onlineTime": online,
                    },
                    {"name": "other-path", "ready": False, "available": False, "online": False},
                ]
            }
            with mock.patch("streamkit.state.time.monotonic", return_value=500.0):
                first = monitor.probe(config, time.time())
            self.assertEqual(first["status"], "measured")
            self.assertTrue(first["primary_ready"])
            self.assertIsNone(first["bitrate_kbps"])
            self.assertEqual(first["quality"]["status"], "measuring")
            self.assertEqual(first["active_ingest"], "RTMP")
            self.assertIsNotNone(first["uptime_seconds"])
            self.assertGreater(first["uptime_seconds"], 50)
            text = json.dumps(first)
            self.assertNotIn("primary-secret-key", text)
            self.assertNotIn("backup-secret-key", text)
            self.assertNotIn("other-path", text)

            # Simulate 100 kB received and 50 kB sent over one second of monotonic time.
            api.payload["items"][0]["bytesReceived"] = 101000
            api.payload["items"][0]["bytesSent"] = 50500
            with mock.patch("streamkit.state.time.monotonic", return_value=501.0):
                second = monitor.probe(config, time.time())
            self.assertEqual(second["bitrate_kbps"], 800.0)
            self.assertEqual(second["outgoing_bitrate_kbps"], 400.0)
            self.assertEqual(second["quality"]["status"], "low")
            self.assertIn("below the configured", second["quality"]["basis"])

            # Low bitrate below configured threshold is labelled from measured data.
            monitor_low = RelayMonitor(timeout=2)
            config_low = SetupConfig(deployment="local", stream_key="primary-secret-key", api_port=api.port, low_bitrate_kbps=5000)
            api.payload["items"] = [api.payload["items"][0]]
            api.payload["items"][0]["bytesReceived"] = 1000
            api.payload["items"][0]["bytesSent"] = 500
            with mock.patch("streamkit.state.time.monotonic", return_value=700.0):
                monitor_low.probe(config_low, time.time())
            api.payload["items"][0]["bytesReceived"] = 51000
            api.payload["items"][0]["bytesSent"] = 50500
            with mock.patch("streamkit.state.time.monotonic", return_value=701.0):
                low = monitor_low.probe(config_low, time.time())
            self.assertEqual(low["bitrate_kbps"], 400.0)
            self.assertEqual(low["quality"]["status"], "low")

    def test_returning_path_requires_new_samples(self):
        with FakeMediaMTXApi() as api:
            monitor = RelayMonitor(timeout=2)
            config = self.config(api.port, low_bitrate_kbps=300)
            primary = {"name": config.stream_key, "ready": True, "bytesReceived": 50000}
            backup = {"name": config.backup_stream_key, "ready": True, "bytesReceived": 10000}
            api.payload = {"items": [primary, backup]}

            with mock.patch("streamkit.state.time.monotonic", return_value=10.0):
                monitor.probe(config, 10.0)
            api.payload["items"] = [backup]
            backup["bytesReceived"] = 30000
            with mock.patch("streamkit.state.time.monotonic", return_value=12.0):
                failover = monitor.probe(config, 12.0)
            self.assertEqual(failover["bitrate_kbps"], 80.0)

            primary["bytesReceived"] = 130000
            api.payload["items"] = [primary, backup]
            with mock.patch("streamkit.state.time.monotonic", return_value=14.0):
                returned = monitor.probe(config, 14.0)
            self.assertEqual(returned["quality"]["status"], "measuring")
            self.assertIsNone(returned["bitrate_kbps"])

            primary["bytesReceived"] = 210000
            with mock.patch("streamkit.state.time.monotonic", return_value=16.0):
                measured = monitor.probe(config, 16.0)
            self.assertEqual(measured["bitrate_kbps"], 320.0)
            self.assertEqual(measured["quality"]["status"], "stable")

    def test_offline_backup_remote_and_unreachable(self):
        with FakeMediaMTXApi() as api:
            monitor = RelayMonitor(timeout=1)
            config = self.config(api.port)
            api.payload = {"items": [{"name": "primary-secret-key", "ready": False, "available": False, "online": False}]}
            offline = monitor.probe(config, 100.0)
            self.assertEqual(offline["status"], "measured")
            self.assertFalse(offline["primary_ready"])
            self.assertIsNone(offline["bitrate_kbps"])
            self.assertEqual(offline["quality"]["status"], "offline")
            api.payload = {
                "items": [
                    {"name": "primary-secret-key", "ready": False},
                    {"name": "backup-secret-key", "ready": True, "available": True, "online": True, "source": {"type": "srtConn"}},
                ]
            }
            backup = monitor.probe(config, 101.0)
            self.assertFalse(backup["primary_ready"])
            self.assertTrue(backup["backup_ready"])
            self.assertEqual(backup["active_ingest"], "SRT")
            api.fail = True
            failed = monitor.probe(config, 102.0)
            self.assertEqual(failed["status"], "unavailable")
            self.assertEqual(failed["error_code"], "api_unreachable")
            remote = RelayMonitor(timeout=1).probe(SetupConfig(deployment="vps"), 103.0)
            self.assertEqual(remote["status"], "unavailable")
            self.assertEqual(remote["error_code"], "remote_relay")
            no_setup = RelayMonitor(timeout=1).probe(None, 104.0)
            self.assertEqual(no_setup["status"], "unavailable")
            closed = RelayMonitor(timeout=0.2).probe(SetupConfig(deployment="local", api_port=unused_port()), 105.0)
            self.assertEqual(closed["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
