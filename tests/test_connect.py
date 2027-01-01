"""Tests for StreamKit Connect diagnostics and encoder URLs."""

import contextlib
import http.client
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from streamkit import connect, netcheck
from streamkit.cli import main
from streamkit.server import create_server
from streamkit.setup import SetupConfig, SetupStore


def make_config(**overrides):
    data = {
        "deployment": "local",
        "source": "smartphone",
        "preferred_protocol": "srt",
        "advertise_host": "192.168.1.20",
        "stream_key": "live-testkey123456",
        "srt_port": 8890,
        "rtmp_port": 1935,
    }
    data.update(overrides)
    return SetupConfig(**data)


ADDRESSES = {"ipv4": ["192.168.1.20"], "ipv6": ["2001:db8:1::20"]}


class NetcheckTests(unittest.TestCase):
    def test_port_is_free_finds_busy_tcp_port(self):
        import socket

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        port = sock.getsockname()[1]
        self.addCleanup(sock.close)
        self.assertFalse(netcheck.port_is_free("127.0.0.1", port))
        pass

    def test_port_is_free_on_unused_ephemeral_port(self):
        import socket

        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        self.assertTrue(netcheck.port_is_free("127.0.0.1", port))

    def test_port_validation(self):
        for bad in (0, 70000, -1, True, "80"):
            with self.assertRaises(ValueError):
                netcheck.port_is_free("127.0.0.1", bad)
        with self.assertRaises(ValueError):
            netcheck.port_is_free("127.0.0.1", 1234, kind="sctp")

    def test_loopback_detection(self):
        for host in ("127.0.0.1", "localhost", "::1", "[::1]", "127.0.0.2"):
            self.assertTrue(netcheck.is_loopback_host(host), host)
        for host in ("192.168.1.20", "stream.example.org", "2001:db8::1"):
            self.assertFalse(netcheck.is_loopback_host(host), host)
        with self.assertRaises(ValueError):
            netcheck.is_loopback_host(" ")

    def test_detect_local_addresses_returns_only_usable_addresses(self):
        result = netcheck.detect_local_addresses()
        self.assertEqual(set(result), {"ipv4", "ipv6"})
        for value in result["ipv4"]:
            self.assertFalse(value.startswith("127."))
        for value in result["ipv6"]:
            self.assertNotEqual(value, "::1")
            self.assertFalse(value.lower().startswith("fe80"))


class PublicIpAndNatTests(unittest.TestCase):
    def test_detect_public_ip_validates_and_falls_back(self):
        calls = []

        def fetcher(url, timeout):
            calls.append(url)
            if "first" in url:
                raise OSError("network down")
            return "8.8.4.4\n"

        result = netcheck.detect_public_ip(
            providers=["https://first.invalid/ip", "https://second.invalid/ip"],
            fetcher=fetcher,
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["address"], "8.8.4.4")
        self.assertEqual(result["source"], "https://second.invalid/ip")
        self.assertEqual(len(calls), 2)

        # Test documentation ranges are not global; private IPs are rejected too.
        for raw in ("192.168.1.1", "not-an-ip", "10.0.0.5"):
            bad = netcheck.detect_public_ip(providers=["https://x.invalid"], fetcher=lambda url, timeout, raw=raw: raw)
            self.assertEqual(bad["status"], "unavailable")
            self.assertIsNone(bad["address"])

    def test_detect_public_ip_real_global_address(self):
        result = netcheck.detect_public_ip(
            providers=["https://example.invalid/ip"], fetcher=lambda url, timeout: "8.8.8.8"
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["version"], 4)

    def test_cgnat_echo_address_is_detected(self):
        result = netcheck.detect_public_ip(
            providers=["https://example.invalid/ip"], fetcher=lambda url, timeout: "100.64.1.9"
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["address"], "100.64.1.9")
        nat = connect.classify_nat(result["address"], ADDRESSES)
        self.assertTrue(nat["suspected_cgnat"])

    def test_classify_nat_cgnat_and_unknown(self):
        cgnat = connect.classify_nat("100.64.10.5", ADDRESSES)
        self.assertTrue(cgnat["suspected_cgnat"])
        normal = connect.classify_nat("8.8.8.8", ADDRESSES)
        self.assertFalse(normal["suspected_cgnat"])
        self.assertIsNone(normal["ds_lite_possible"])
        unknown = connect.classify_nat(None, ADDRESSES)
        self.assertIsNone(unknown["suspected_cgnat"])
        self.assertIn("not checked", unknown["reasons"][0].lower())
        with self.assertRaises(ValueError):
            connect.classify_nat("not-ip", ADDRESSES)

    def test_check_dependency_reports_missing_tool(self):
        with mock.patch("streamkit.connect.shutil.which", return_value=None):
            self.assertEqual(connect.check_dependency("wg")["status"], "missing")
        with mock.patch("streamkit.connect.shutil.which", return_value="/usr/bin/wg"):
            self.assertEqual(connect.check_dependency("wg")["path"], "/usr/bin/wg")


class ConnectReportTests(unittest.TestCase):
    def report(self, config=None, **kwargs):
        kwargs.setdefault("local_addresses", ADDRESSES)
        kwargs.setdefault("dependencies", {"mediamtx": "/bin/mediamtx", "ffmpeg": None, "wg": None})
        return connect.build_connect_report(config or make_config(), **kwargs)

    def mode(self, report, name):
        return next(item for item in report["modes"] if item["mode"] == name)

    def test_lan_mode_uses_lan_address_and_masks_key(self):
        report = self.report()
        lan = self.mode(report, "lan")
        self.assertEqual(lan["status"], "available")
        self.assertEqual(lan["host"], "192.168.1.20")
        self.assertIn("192.168.1.20", lan["encoder"]["srt_url"])
        self.assertNotIn("127.0.0.1", lan["encoder"]["srt_url"])
        self.assertNotIn("localhost", lan["encoder"]["srt_url"])
        self.assertNotIn("live-testkey123456", json.dumps(report))
        self.assertTrue(report["configured"])
        self.assertFalse(report["secrets_included"])

    def test_reveal_includes_real_stream_key(self):
        report = self.report(reveal=True)
        lan = self.mode(report, "lan")
        self.assertIn("live-testkey123456", lan["encoder"]["srt_url"])
        self.assertTrue(report["secrets_included"])

    def test_local_mode_flags_phone_limitation(self):
        local = self.mode(self.report(), "local")
        self.assertEqual(local["status"], "available")
        self.assertIn("127.0.0.1", local["encoder"]["srt_url"])
        self.assertIn("phone", local["reason"].lower())

    def test_direct_with_public_host_never_uses_localhost(self):
        report = self.report(public_host="home.example.org", scenario="remote")
        direct = self.mode(report, "direct")
        self.assertEqual(direct["status"], "needs_setup")
        self.assertIn("home.example.org", direct["encoder"]["srt_url"])
        self.assertNotIn("127.0.0.1", direct["encoder"]["srt_url"])
        self.assertNotIn("localhost", direct["encoder"]["srt_url"])
        self.assertEqual(report["recommended"], "direct")
        self.assertTrue(any("port" in step.lower() for step in report["next_steps"]))

    def test_loopback_listener_does_not_offer_phone_urls(self):
        report = self.report(config=make_config(listen_host="127.0.0.1"), scenario="lan")
        for mode in ("lan", "direct", "vpn"):
            self.assertIsNone(self.mode(report, mode)["encoder"])
        self.assertNotIn("using None", str(report["next_steps"]))

    def test_direct_unavailable_with_cgnat(self):
        report = self.report(
            probe_public_ip=True,
            scenario="remote",
            fetcher=lambda url, timeout: "100.64.1.9",
        )
        direct = self.mode(report, "direct")
        self.assertEqual(direct["status"], "unavailable")
        self.assertIsNone(direct["encoder"])
        self.assertTrue(report["detected"]["nat"]["suspected_cgnat"])
        self.assertEqual(report["recommended"], "relay")

    def test_public_ip_lookup_is_opt_in(self):
        with mock.patch("streamkit.connect.detect_public_ip") as lookup:
            report = self.report()
        lookup.assert_not_called()
        self.assertEqual(report["detected"]["public_ip"]["status"], "not_checked")

    def test_public_ip_lookup_runs_when_requested(self):
        report = self.report(probe_public_ip=True, scenario="remote", fetcher=lambda url, timeout: "8.8.8.8")
        public = report["detected"]["public_ip"]
        self.assertEqual(public["status"], "ok")
        direct = self.mode(report, "direct")
        self.assertEqual(direct["status"], "needs_setup")
        self.assertEqual(direct["host"], "8.8.8.8")
        self.assertNotIn("127.0.0.1", direct["encoder"]["srt_url"])

    def test_loopback_remote_hosts_are_rejected(self):
        for value in ("127.0.0.1", "localhost", "::1", "https://example.org", "localhost:1935", "127.1", "0.0.0.0", "::",
                      "[::ffff:127.0.0.1]", "localhost.", "stream.example:443", "user@example.org"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.report(public_host=value)
                with self.assertRaises(ValueError):
                    self.report(vpn_host=value)
                with self.assertRaises(ValueError):
                    self.report(relay_host=value)

    def test_vpn_and_relay_need_explicit_reachable_host(self):
        report = self.report(scenario="remote")
        self.assertEqual(self.mode(report, "vpn")["status"], "needs_setup")
        self.assertIsNone(self.mode(report, "vpn")["encoder"])
        self.assertEqual(self.mode(report, "relay")["status"], "needs_setup")
        vpn = self.mode(self.report(vpn_host="vpn.example.net"), "vpn")
        self.assertIn("vpn.example.net", vpn["encoder"]["srt_url"])
        relay = self.mode(self.report(relay_host="relay.example.net"), "relay")
        self.assertIn("relay.example.net", relay["encoder"]["srt_url"])

    def test_lan_unavailable_without_local_address(self):
        report = self.report(local_addresses={"ipv4": [], "ipv6": []}, scenario="lan")
        lan = self.mode(report, "lan")
        self.assertEqual(lan["status"], "unavailable")
        self.assertIsNone(lan["encoder"])
        self.assertEqual(report["recommended"], "local")

    def test_unconfigured_report_asks_for_setup(self):
        report = connect.build_connect_report(
            None, local_addresses=ADDRESSES, dependencies={"mediamtx": None, "ffmpeg": None, "wg": None}
        )
        self.assertFalse(report["configured"])
        self.assertEqual(report["recommended"], "local")
        routes = [mode for mode in report["modes"] if mode["mode"] == "local"][0]
        self.assertEqual(routes["status"], "needs_setup")
        self.assertTrue(report["next_steps"])

    def test_ports_and_scenario_validation(self):
        with mock.patch("streamkit.connect.port_is_free", side_effect=lambda host, port, kind="tcp": port != 1935):
            report = self.report()
        ports = {item["name"]: item for item in report["detected"]["ports"]}
        self.assertEqual(ports["rtmp"]["status"], "in_use")
        self.assertEqual(ports["srt"]["status"], "free")
        with self.assertRaises(ValueError):
            connect.build_connect_report(make_config(), scenario="teleport", local_addresses=ADDRESSES)

    def test_ports_follow_configured_listener_and_keep_control_ports_local(self):
        config = make_config(listen_host="::1")
        with mock.patch("streamkit.connect.port_is_free", return_value=True) as probe:
            report = self.report(config)
        probe.assert_has_calls([
            mock.call("::1", config.rtmp_port, kind="tcp"),
            mock.call("::1", config.srt_port, kind="udp"),
            mock.call("127.0.0.1", config.api_port, kind="tcp"),
            mock.call("127.0.0.1", config.metrics_port, kind="tcp"),
        ])
        self.assertEqual(len(report["detected"]["ports"]), 4)

    def test_remote_relay_does_not_probe_local_relay_ports(self):
        config = make_config(deployment="vps")
        with mock.patch("streamkit.connect.port_is_free") as probe:
            report = self.report(config)
        probe.assert_not_called()
        self.assertEqual(report["detected"]["ports"], [])

    def test_report_has_security_notes_and_no_secrets(self):
        report = self.report(public_host="home.example.org", scenario="remote")
        text = json.dumps(report)
        self.assertNotIn("live-testkey123456", text)
        self.assertTrue(report["security"])
        self.assertTrue(any("127.0.0.1" in note for note in report["security"]))


class ConnectCliAndApiTests(unittest.TestCase):
    def test_cli_connect_json_and_human_output(self):
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "setup.json"
            SetupStore(config_path).save(make_config())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["connect", "--config", str(config_path), "--json"])
            self.assertEqual(code, 0)
            report = json.loads(out.getvalue())
            self.assertEqual(report["recommended"], "lan")
            self.assertNotIn("live-testkey123456", out.getvalue())
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                code = main(["connect", "--config", str(config_path)])
            self.assertEqual(code, 0)
            self.assertIn("Recommended mode: lan", text.getvalue())
            self.assertNotIn("live-testkey123456", text.getvalue())

    def test_cli_connect_rejects_missing_config_and_loopback_public_host(self):
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["connect", "--config", str(Path(td) / "missing.json")])
        self.assertEqual(code, 2)
        self.assertIn("error:", err.getvalue())

    def test_api_connect_returns_report_and_rejects_bad_scenario(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            SetupStore(root / "setup.json").save(make_config())
            server = create_server(
                "127.0.0.1",
                0,
                setup_path=root / "setup.json",
                state_path=root / "state.json",
                registry_path=root / "servers.json",
                alert_path=root / "alerts.json",
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            port = server.server_address[1]

            def get(path):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request("GET", path)
                    response = conn.getresponse()
                    return response.status, json.loads(response.read().decode("utf-8"))
                finally:
                    conn.close()

            with mock.patch("streamkit.connect.detect_public_ip") as lookup:
                status, report = get("/api/connect?probe_public_ip=true&reveal=true")
                lookup.assert_not_called()
            for tool in report["detected"]["dependencies"].values():
                self.assertNotIn("path", tool)
            self.assertFalse(report["secrets_included"])
            self.assertEqual(status, 200)
            self.assertEqual(report["schema_version"], 1)
            self.assertEqual(len(report["modes"]), 5)
            self.assertNotIn("live-testkey123456", json.dumps(report))
            status, error = get("/api/connect?scenario=nope")
            self.assertEqual(status, 400)
            self.assertIn("error", error)

            with mock.patch("streamkit.connect.detect_public_ip") as lookup:
                for headers, body, expected in (({}, None, 403), ({"X-Streamkit-Action": "connect:probe"}, "{}", 400)):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        conn.request("POST", "/api/connect/public-ip", headers=headers, body=body)
                        self.assertEqual(conn.getresponse().status, expected)
                    finally:
                        conn.close()
                lookup.assert_not_called()

            status, health = get("/api/health")
            self.assertEqual(status, 200)
            self.assertEqual(health["service"], "streamkit")
            self.assertEqual(health["instance_id"], server.instance_id)
            self.assertEqual(len(server.instance_id), 32)


if __name__ == "__main__":
    unittest.main()
