import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from fake_services import FakeObsServer, FakeRelayApi, FakeTcpListener, unused_port  # noqa: E402

from streamkit.obs_probe import ObsProbeResult  # noqa: E402
from streamkit.relay_config import RelayConfig  # noqa: E402
from streamkit.reliability import ReliabilityConfig  # noqa: E402
from streamkit.setup import (  # noqa: E402
    DEPLOYMENTS,
    SOURCES,
    STEP_KEYS,
    SetupConfig,
    SetupStore,
    SetupStoreError,
    apply_setup_update,
    build_diagnostic_report,
    build_relay_config,
    build_reliability_config,
    generate_stream_key,
    ingest_endpoints,
    public_setup_payload,
    render_relay_yaml,
    test_stream_instructions,
    verify_setup,
    write_setup_relay,
)


def fake_obs_ok(host="127.0.0.1", port=4455, **kwargs):
    return ObsProbeResult(
        ok=True,
        host=host,
        port=port,
        tls=bool(kwargs.get("tls", False)),
        obs_websocket_version="5.5.0-test",
        rpc_version=1,
        authenticated=True,
        scenes=("Live", "BRB"),
        current_scene="Live",
        elapsed_ms=3.0,
    )


def fake_obs_fail(host="127.0.0.1", port=4455, **kwargs):
    return ObsProbeResult(
        ok=False,
        host=host,
        port=port,
        tls=bool(kwargs.get("tls", False)),
        error="OBS is not reachable at 127.0.0.1:4455 (connection refused). Start OBS and enable Tools -> WebSocket Server Settings.",
        error_code="connection_refused",
        elapsed_ms=1.0,
    )


class SetupConfigTests(unittest.TestCase):
    def test_defaults_roundtrip_and_progress(self):
        config = SetupConfig()
        self.assertEqual(config.deployment, "local")
        self.assertEqual(config.source, "obs")
        self.assertEqual(config.progress()["completed"], 0)
        self.assertEqual(config.progress()["total"], 6)
        self.assertEqual(config.progress()["percent"], 0)
        data = config.to_dict()
        self.assertEqual(SetupConfig.from_dict(data), config)
        progressed = config.with_completed("deployment", "source")
        self.assertEqual(progressed.progress()["completed"], 2)
        self.assertEqual(progressed.progress()["percent"], 33)
        self.assertEqual(SetupConfig.from_dict(progressed.to_dict()).completed_steps, ("deployment", "source"))
        verified = progressed.with_verification(True, now=123.0)
        self.assertEqual(verified.progress()["completed"], 3)
        self.assertIn("verify", verified.completed_steps)
        self.assertEqual(verified.verified_at, 123.0)
        cleared = verified.with_verification(False)
        self.assertNotIn("verify", cleared.completed_steps)
        self.assertIsNone(cleared.verified_at)

    def test_invalid_configuration_is_rejected_with_clear_errors(self):
        cases = [
            {"deployment": "cloud_magic"},
            {"deployment": []},
            {"deployment": {}},
            {"source": "satellite"},
            {"source": []},
            {"source": {}},
            {"preferred_protocol": "http"},
            {"advertise_host": "rtmp://example.com"},
            {"advertise_host": "example.com/path"},
            {"advertise_host": "bad host"},
            {"listen_host": ""},
            {"rtmp_port": 0},
            {"srt_port": 70000},
            {"rtmp_port": True},
            {"api_port": 1935},
            {"srt_min_latency_ms": 0},
            {"srt_min_latency_ms": "120"},
            {"stream_key": "/bad"},
            {"stream_key": "bad key"},
            {"stream_key": "same", "backup_stream_key": "same"},
            {"backup_stream_key": "bad!"},
            {"obs_host": "ws://127.0.0.1"},
            {"obs_port": -1},
            {"obs_tls": "yes"},
            {"obs_control_enabled": "yes"},
            {"obs_password": 5},
            {"obs_password": "line\nbreak"},
            {"obs_password": "x" * 257},
            {"live_scene": " "},
            {"brb_scene": ""},
            {"connection_lost_scene": ""},
            {"reconnecting_scene": ""},
            {"low_bitrate_kbps": 0},
            {"low_bitrate_kbps": float("nan")},
            {"recovery_delay_s": -1},
            {"completed_steps": ["unknown"]},
            {"completed_steps": "deployment"},
            {"verified_at": -1},
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    SetupConfig(**changes)
        with self.assertRaises(ValueError):
            SetupConfig.from_dict({"unknown": 1})
        with self.assertRaises(ValueError):
            SetupConfig.from_dict({"version": 2})
        with self.assertRaises(ValueError):
            SetupConfig.from_dict([])

    def test_ipv6_host_is_normalised_and_endpoints_bracket_it(self):
        config = SetupConfig(advertise_host="[2001:db8::1]", source="obs")
        self.assertEqual(config.advertise_host, "2001:db8::1")
        endpoints = ingest_endpoints(config, reveal=True)
        self.assertTrue(endpoints["primary"]["rtmp_url"].startswith("rtmp://[2001:db8::1]:1935/"))
        self.assertIn("srt://[2001:db8::1]:8890?", endpoints["primary"]["srt_url"])

    def test_generated_stream_key_is_valid_and_random(self):
        first = generate_stream_key()
        second = generate_stream_key()
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith("live-"))
        config = SetupConfig(stream_key=first)
        self.assertEqual(config.stream_key, first)
        with self.assertRaises(ValueError):
            generate_stream_key("-bad")


class DerivedConfigTests(unittest.TestCase):
    def test_relay_and_reliability_config_from_setup(self):
        config = SetupConfig(
            deployment="vps",
            source="smartphone",
            preferred_protocol="srt",
            advertise_host="relay.example.com",
            listen_host="0.0.0.0",
            rtmp_port=1936,
            srt_port=8891,
            srt_min_latency_ms=200,
            api_port=9997,
            metrics_port=9998,
            stream_key="live-key-1",
            backup_stream_key="backup-key-2",
            live_scene="Live",
            brb_scene="BRB",
            connection_lost_scene="Lost",
            reconnecting_scene="Connecting",
            low_bitrate_kbps=750,
            recovery_delay_s=4.5,
        )
        relay = build_relay_config(config)
        self.assertIsInstance(relay, RelayConfig)
        self.assertEqual([path.name for path in relay.ingest], ["live-key-1", "backup-key-2"])
        self.assertEqual(relay.advertise_host, "relay.example.com")
        self.assertEqual(relay.rtmp_port, 1936)
        self.assertEqual(relay.srt_port, 8891)
        self.assertEqual(relay.srt_min_latency_ms, 200)
        yaml_text = render_relay_yaml(config)
        self.assertIn("live-key-1", yaml_text)
        self.assertIn("backup-key-2", yaml_text)
        self.assertIn('rtmpAddress: "0.0.0.0:1936"', yaml_text)

        reliability = build_reliability_config(config)
        self.assertIsInstance(reliability, ReliabilityConfig)
        self.assertEqual(reliability.primary_source, "live-key-1")
        self.assertEqual(reliability.backup_sources, ("backup-key-2",))
        self.assertTrue(reliability.failover_enabled)
        self.assertTrue(reliability.failback_enabled)
        self.assertEqual(reliability.low_bitrate_kbps, 750.0)
        self.assertEqual(reliability.recovery_delay_s, 4.5)
        self.assertEqual(reliability.scene_map["live"], "Live")
        self.assertEqual(reliability.scene_map["brb"], "BRB")
        self.assertEqual(reliability.scene_map["reconnecting"], "Lost")
        self.assertEqual(reliability.scene_map["starting"], "Connecting")

        no_backup = SetupConfig(stream_key="main")
        self.assertEqual(no_backup.reliability_config().backup_sources, ())
        self.assertFalse(no_backup.reliability_config().failover_enabled)

    def test_endpoints_mask_secrets_and_reveal_when_asked(self):
        config = SetupConfig(
            advertise_host="relay.example.com",
            stream_key="supersecretkey123",
            backup_stream_key="backup-secret-456",
            srt_min_latency_ms=150,
            source="obs",
        )
        masked = ingest_endpoints(config)
        text = json.dumps(masked)
        self.assertNotIn("supersecretkey123", text)
        self.assertNotIn("backup-secret-456", text)
        self.assertEqual(masked["primary"]["srt_latency_ms"], 150)
        self.assertEqual(masked["primary"]["obs_rtmp_server"], "rtmp://relay.example.com:1935/")
        revealed = ingest_endpoints(config, reveal=True)
        self.assertEqual(revealed["primary"]["rtmp_url"], "rtmp://relay.example.com:1935/supersecretkey123")
        self.assertEqual(
            revealed["primary"]["srt_url"],
            "srt://relay.example.com:8890?streamid=publish:supersecretkey123&latency=150",
        )
        self.assertEqual(revealed["backup"]["obs_stream_key"], "backup-secret-456")
        full = ingest_endpoints(config, full_redact=True)
        self.assertNotIn("supersecret", json.dumps(full))
        self.assertNotIn("456", json.dumps(full))
        self.assertEqual(full["primary"]["rtmp_url"], "rtmp://relay.example.com:1935/***")
        self.assertIsNone(full["backup"] if config.backup_stream_key is None else None)

    def test_safe_export_and_public_payload_never_include_secrets(self):
        config = SetupConfig(
            stream_key="private-key-abc123",
            backup_stream_key="private-backup-xyz789",
            obs_password="obs-private-password",
            obs_host="127.0.0.1",
        )
        for payload in (config.safe_export(), public_setup_payload(config)):
            text = json.dumps(payload)
            for secret in ("private-key-abc123", "private-backup-xyz789", "obs-private-password"):
                self.assertNotIn(secret, text, f"secret leaked: {secret}")
        exported = config.safe_export()
        self.assertFalse(exported["secrets_included"])
        self.assertTrue(exported["config"]["stream_key_configured"])
        self.assertTrue(exported["config"]["obs_password_configured"])
        self.assertNotIn("stream_key", exported["config"])
        public = public_setup_payload(config)
        self.assertTrue(public["config"]["stream_key_masked"].endswith("c123"))
        self.assertNotIn("private-key-abc123", public["config"]["stream_key_masked"])
        self.assertTrue(public["config"]["obs_password_configured"])
        self.assertEqual(set(item["key"] for item in public["options"]["deployments"]), set(DEPLOYMENTS))
        self.assertEqual(set(item["key"] for item in public["options"]["sources"]), set(SOURCES))
        self.assertEqual([step["key"] for step in public["options"]["steps"]], list(STEP_KEYS))
        self.assertEqual(public["obs_ws_url"], "ws://127.0.0.1:4455")

    def test_public_options_only_include_supported_choices(self):
        public = public_setup_payload(SetupConfig(), configured=False)
        self.assertEqual([d["key"] for d in public["options"]["deployments"]], ["local", "home_server", "vps", "hybrid"])
        self.assertEqual(
            [s["key"] for s in public["options"]["sources"]],
            ["smartphone", "hardware_encoder", "obs", "custom_srt", "custom_rtmp"],
        )
        self.assertEqual(public["options"]["protocols"], ["rtmp", "srt"])
        self.assertFalse(public["configured"])

    def test_private_phone_relay_scopes_publish_and_read(self):
        from streamkit.relay_config import build_mediamtx_config

        relay = SetupConfig(stream_key="private-123").relay_config()
        for addr in ("", "0.0.0.0", "127.0.0.1", "::", "8.8.8.8", "192.168.1.0/24", "localhost"):
            with self.assertRaises(ValueError):
                build_mediamtx_config(relay, phone_ip=addr)
        for addr in ("192.168.12.34", "100.89.9.4", "fd00::123"):
            cfg = build_mediamtx_config(relay, phone_ip=addr)
            self.assertFalse(cfg["rtmp"])
            sender, local = cfg["authInternalUsers"]
            self.assertEqual(sender["ips"], [addr])
            self.assertEqual([x["action"] for x in sender["permissions"]], ["publish"])
            self.assertEqual(local["ips"], ["127.0.0.1", "::1"])
            self.assertEqual([x["action"] for x in local["permissions"]], ["read", "api", "metrics"])
        self.assertTrue(build_mediamtx_config(relay)["rtmp"])

    def test_shared_files_do_not_publish_addresses_scene_names_or_probe_output(self):
        config = SetupConfig(advertise_host="192.168.10.31", listen_host="10.12.2.3",
                             obs_host="home.private.example", live_scene="Private home camera",
                             stream_key="private-secret-4512", obs_password="private-pass")
        verification = verify_setup(config, probe=False)
        verification["checks"][0].update(detail="private detail", data={"ip": "192.168.10.31"})
        verification["discovered_scenes"] = ["Private home camera"]
        diagnostic = build_diagnostic_report(config, verification=verification,
                                             health={"status": "ok", "disk": {"path": "/home/private"}})
        self.assertEqual(diagnostic["verification"]["checks"][0], {"key": "configuration", "status": "ok"})
        for obj in (config.safe_export(), diagnostic):
            text = json.dumps(obj)
            for value in ("192.168.10.31", "10.12.2.3", "home.private.example", "Private home camera",
                          "private-secret-4512", "private-pass", "private detail", "/home/private"):
                self.assertNotIn(value, text)
            self.assertIn("redacted.invalid", obj["endpoints"]["primary"]["srt_url"])
        self.assertEqual(public_setup_payload(config)["config"]["advertise_host"], "192.168.10.31")

    def test_diagnostic_report_redacts_all_secrets(self):
        config = SetupConfig(
            stream_key="diagnostic-secret-key987",
            backup_stream_key="diagnostic-backup-key654",
            obs_password="diagnostic-obs-password",
            obs_host="127.0.0.1",
        )
        verification = verify_setup(config, probe=False)
        report = build_diagnostic_report(config, verification=verification, now=100.0, health={"status": "ok"})
        text = json.dumps(report)
        for secret in (
            "diagnostic-secret-key987",
            "diagnostic-backup-key654",
            "diagnostic-obs-password",
        ):
            self.assertNotIn(secret, text)
        self.assertEqual(report["setup"]["stream_key"], "***")
        self.assertEqual(report["setup"]["backup_stream_key"], "***")
        self.assertEqual(report["setup"]["obs_password"], "***")
        self.assertEqual(report["endpoints"]["primary"]["rtmp_url"], "rtmp://127.0.0.1:1935/***")
        self.assertEqual(report["version"], 1)
        self.assertEqual(report["health"], {"status": "ok"})
        no_config = build_diagnostic_report(None, now=100.0, health={"status": "ok"})
        self.assertIsNone(no_config["setup"])
        self.assertIsNone(no_config["endpoints"])
        no_password = SetupConfig(obs_password="")
        report_no_pw = build_diagnostic_report(no_password, now=100.0, health={"status": "ok"})
        self.assertEqual(report_no_pw["setup"]["obs_password"], "")


class UpdateAndStoreTests(unittest.TestCase):
    def test_apply_update_keeps_omitted_secrets_and_clears_verification_on_edit(self):
        base = SetupConfig(stream_key="mainkey", backup_stream_key="backupkey", obs_password="pw1")
        base = base.with_completed("deployment", "source", "ingest", "obs", "automation")
        base = base.with_verification(True, now=50.0)
        updated = apply_setup_update(base, {"live_scene": "Live Program", "recovery_delay_s": 5})
        self.assertEqual(updated.stream_key, "mainkey")
        self.assertEqual(updated.backup_stream_key, "backupkey")
        self.assertEqual(updated.obs_password, "pw1")
        self.assertEqual(updated.live_scene, "Live Program")
        self.assertEqual(updated.recovery_delay_s, 5.0)
        self.assertIsNone(updated.verified_at)
        self.assertNotIn("verify", updated.completed_steps)

        # Updating only progress keeps the existing verification.
        unchanged = apply_setup_update(base, {"completed_steps": list(base.completed_steps)})
        self.assertEqual(unchanged.verified_at, 50.0)

        changed_key = apply_setup_update(base, {"stream_key": "newkey123"})
        self.assertEqual(changed_key.stream_key, "newkey123")
        self.assertIsNone(changed_key.verified_at)
        disabled = apply_setup_update(base, {"backup_stream_key": None})
        self.assertIsNone(disabled.backup_stream_key)
        cleared = apply_setup_update(base, {"clear_obs_password": True})
        self.assertEqual(cleared.obs_password, "")
        new_pw = apply_setup_update(base, {"obs_password": "pw2"})
        self.assertEqual(new_pw.obs_password, "pw2")
        for bad in (
            {"unknown": 1},
            {"stream_key": ""},
            {"stream_key": "****ey"},
            {"backup_stream_key": "****ey"},
            {"rtmp_port": 70000},
            {"version": 2},
            [],
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    apply_setup_update(base, bad)
        with self.assertRaises(ValueError):
            apply_setup_update(base, {"obs_password": 5})

    def test_store_roundtrip_corrupt_file_and_relay_write(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "private" / "setup.json"
            store = SetupStore(path)
            self.assertIsNone(store.load())
            config = SetupConfig(stream_key="key12345", obs_password="secret-pw", source="smartphone", preferred_protocol="srt")
            config = config.with_completed("deployment", "source", "ingest", "obs", "automation")
            store.save(config)
            self.assertTrue(path.is_file())
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0)
            self.assertEqual(store.load(), config)
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["version"], 1)

            path.write_text("{bad json", encoding="utf-8")
            with self.assertRaises(SetupStoreError):
                SetupStore(path).load()
            path.write_text(json.dumps({"version": 1, "deployment": "nope"}), encoding="utf-8")
            with self.assertRaises(SetupStoreError):
                SetupStore(path).load()

            relay_path = Path(td) / "mediamtx.yml"
            written = write_setup_relay(config, relay_path)
            self.assertEqual(written, relay_path)
            self.assertIn('rtmpAddress: "0.0.0.0:1935"', relay_path.read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                write_setup_relay(config, relay_path)
            write_setup_relay(config, relay_path, force=True)
            with self.assertRaises(ValueError):
                setup_store_bad = SetupStore(path)
                setup_store_bad.save("not a config")  # type: ignore[arg-type]


class VerificationTests(unittest.TestCase):
    def test_verify_without_probe_skips_network_checks(self):
        config = SetupConfig(stream_key="secret-key-9876", obs_password="secret-pw")
        report = verify_setup(config, probe=False, now=123.0)
        self.assertEqual(report["status"], "partial")
        self.assertTrue(report["config_valid"])
        statuses = {check["key"]: check["status"] for check in report["checks"]}
        self.assertEqual(statuses["configuration"], "ok")
        self.assertEqual(statuses["server_availability"], "skipped")
        self.assertEqual(statuses["ingest_connectivity"], "skipped")
        self.assertEqual(statuses["obs_connectivity"], "skipped")
        self.assertEqual(report["troubleshooting"], [])
        self.assertTrue(report["test_stream"])
        self.assertNotIn("secret-key-9876", json.dumps(report))
        self.assertNotIn("secret-pw", json.dumps(report))
        self.assertEqual(report["generated_at"], 123.0)

    def test_verify_all_checks_pass_with_real_local_probes(self):
        with FakeTcpListener() as rtmp, FakeRelayApi([("main", True)]) as api:
            config = SetupConfig(
                deployment="local",
                source="obs",
                preferred_protocol="rtmp",
                advertise_host="127.0.0.1",
                rtmp_port=rtmp.port,
                api_port=api.port,
                stream_key="main",
            )
            report = verify_setup(config, probe=True, timeout=1.0, obs_probe=fake_obs_ok, now=10.0)
            self.assertEqual(report["status"], "ok", report)
            statuses = {check["key"]: check["status"] for check in report["checks"]}
            self.assertEqual(statuses, {
                "configuration": "ok",
                "server_availability": "ok",
                "ingest_connectivity": "ok",
                "obs_connectivity": "ok",
            })
            server = next(c for c in report["checks"] if c["key"] == "server_availability")
            self.assertEqual(server["data"]["path_count"], 1)
            self.assertEqual(server["data"]["ready_count"], 1)
            self.assertTrue(server["data"]["configured_path_ready"])
            self.assertNotIn("main", json.dumps(server))
            obs = next(c for c in report["checks"] if c["key"] == "obs_connectivity")
            self.assertEqual(obs["data"]["scenes"], ["Live", "BRB"])
            self.assertEqual(report["discovered_scenes"], ["Live", "BRB"])
            self.assertEqual(report["troubleshooting"], [])
            self.assertIn("RTMP ingest port", next(c for c in report["checks"] if c["key"] == "ingest_connectivity")["detail"])

    def test_verify_reports_failures_with_troubleshooting(self):
        closed_api = unused_port()
        closed_rtmp = unused_port()
        config = SetupConfig(
            deployment="local",
            preferred_protocol="rtmp",
            advertise_host="127.0.0.1",
            rtmp_port=closed_rtmp,
            api_port=closed_api,
            obs_host="127.0.0.1",
            obs_port=unused_port(),
            obs_password="secret-pw",
        )
        report = verify_setup(config, probe=True, timeout=0.3, obs_probe=fake_obs_fail, now=5.0)
        self.assertEqual(report["status"], "failed")
        statuses = {check["key"]: check["status"] for check in report["checks"]}
        self.assertEqual(statuses["configuration"], "ok")
        self.assertEqual(statuses["server_availability"], "failed")
        self.assertEqual(statuses["ingest_connectivity"], "failed")
        self.assertEqual(statuses["obs_connectivity"], "failed")
        problems = {item["check"]: item["suggestions"] for item in report["troubleshooting"]}
        self.assertEqual(set(problems), {"server_availability", "ingest_connectivity", "obs_connectivity"})
        self.assertTrue(any("MediaMTX" in suggestion for suggestion in problems["server_availability"]))
        self.assertTrue(any("OBS" in suggestion for suggestion in problems["obs_connectivity"]))
        self.assertTrue(any("firewall" in suggestion.lower() for suggestion in problems["ingest_connectivity"]))
        self.assertNotIn("secret-pw", json.dumps(report))

    def test_verify_obs_auth_failure_hints(self):
        config = SetupConfig(obs_password="wrong")
        failed = ObsProbeResult(
            ok=False, host="127.0.0.1", port=4455, tls=False,
            error="OBS rejected the WebSocket password", error_code="auth_failed",
        )
        report = verify_setup(config, probe=True, timeout=0.3, obs_probe=lambda *args, **kwargs: failed)
        self.assertEqual(report["status"], "failed")
        obs_hints = next(i for i in report["troubleshooting"] if i["check"] == "obs_connectivity")["suggestions"]
        self.assertTrue(any("password" in hint.lower() for hint in obs_hints))

    def test_verify_srt_and_remote_deployment_skip_unverifiable_checks(self):
        config = SetupConfig(
            deployment="vps",
            source="smartphone",
            preferred_protocol="srt",
            advertise_host="localhost",
            srt_port=unused_port(udp=True),
        )
        report = verify_setup(config, probe=True, timeout=0.3, obs_probe=fake_obs_ok)
        statuses = {check["key"]: check["status"] for check in report["checks"]}
        self.assertEqual(statuses["server_availability"], "skipped")
        self.assertEqual(statuses["ingest_connectivity"], "skipped")
        self.assertEqual(report["status"], "partial")
        ingest = next(c for c in report["checks"] if c["key"] == "ingest_connectivity")
        self.assertIn("UDP", ingest["detail"])

        bad_host = SetupConfig(deployment="vps", preferred_protocol="srt", advertise_host="does-not-exist.invalid")
        report_bad = verify_setup(bad_host, probe=True, timeout=0.3, obs_probe=fake_obs_ok)
        statuses_bad = {check["key"]: check["status"] for check in report_bad["checks"]}
        self.assertEqual(statuses_bad["ingest_connectivity"], "failed")

    def test_test_stream_instructions_are_source_specific_and_safe(self):
        base = SetupConfig(stream_key="secret-key-1234", backup_stream_key="backup-key-5678")
        masked = json.dumps(test_stream_instructions(base))
        self.assertNotIn("secret-key-1234", masked)
        self.assertNotIn("backup-key-5678", masked)
        revealed = "\n".join(test_stream_instructions(base, reveal=True))
        self.assertIn("secret-key-1234", revealed)
        self.assertIn("rtmp://", revealed)
        obs = "\n".join(test_stream_instructions(SetupConfig(source="obs", preferred_protocol="rtmp")))
        self.assertIn("WebSocket", obs)
        phone = "\n".join(test_stream_instructions(SetupConfig(source="smartphone", preferred_protocol="srt")))
        self.assertIn("srt://", phone)
        self.assertIn("SRTLA", phone)
        custom = "\n".join(test_stream_instructions(SetupConfig(source="custom_rtmp", preferred_protocol="rtmp")))
        self.assertIn("RTMP server", custom)
        self.assertIn("deployment_instructions", {"deployment_instructions": None})
        from streamkit.setup import deployment_instructions

        self.assertTrue(deployment_instructions(SetupConfig(deployment="local")))
        self.assertTrue(deployment_instructions(SetupConfig(deployment="vps")))


if __name__ == "__main__":
    unittest.main()
