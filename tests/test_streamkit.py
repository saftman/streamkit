import base64
import hashlib
from http.client import HTTPConnection
import json
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from streamkit import obs
from streamkit.ingest import Ingest, mask_ingest, mask_secret, parse_ingest
from streamkit.presets import (
    PORTRAIT_PRESETS,
    PRESETS,
    SQUARE_PRESETS,
    check_ceiling,
    recommend_portrait_preset,
    recommend_preset,
    recommend_square_preset,
)
from streamkit.watchdog import StreamWatchdog


class TestIngest(unittest.TestCase):
    def test_rtmp_default_port(self):
        got = parse_ingest("rtmp://live.example.com/app/secret-key")
        self.assertEqual(got, Ingest("rtmp", "live.example.com", 1935, "app/secret-key"))

    def test_rtmps_explicit_port_and_query_dropped(self):
        got = parse_ingest("RTMPS://live.example.com:443/live/key?token=abc")
        self.assertEqual(got.scheme, "rtmps")
        self.assertEqual(got.port, 443)
        self.assertEqual(got.target, "live/key")

    def test_srt_params(self):
        got = parse_ingest("srt://gw.example.com:6000?streamid=publish/live&latency=150&mode=listener")
        self.assertEqual(got.scheme, "srt")
        self.assertEqual(got.port, 6000)
        self.assertEqual(got.target, "publish/live")
        self.assertEqual(got.mode, "listener")
        self.assertEqual(got.latency_ms, 150)

    def test_srtla_defaults(self):
        got = parse_ingest("srtla://gw.example.com")
        self.assertEqual((got.scheme, got.port, got.mode, got.target), ("srtla", 5000, "caller", ""))

    def test_rejects_bad_urls(self):
        bad = [
            "",
            "http://example.com/live",
            "rtmp://",
            "rtmp://host",
            "rtmp://host:70000/live/key",
            "rtmp://host:abc/live/key",
            "srt://host?mode=invalid",
            "srt://host?latency=12.5",
        ]
        for url in bad:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    parse_ingest(url)

    def test_mask_secret(self):
        self.assertEqual(mask_secret(""), "")
        self.assertEqual(mask_secret("abcd"), "****")
        self.assertEqual(mask_secret("abcdefgh"), "****efgh")

    def test_mask_rtmp_hides_stream_key(self):
        masked = mask_ingest("rtmp://live.example.com/live/supersecretkey")
        self.assertEqual(masked, "rtmp://live.example.com/live/**********tkey")
        self.assertNotIn("supersecret", masked)
        self.assertTrue(masked.startswith("rtmp://live.example.com/live/"))
        self.assertTrue(masked.endswith("tkey"))

    def test_mask_hides_url_credentials(self):
        masked = mask_ingest("rtmp://alice:supersecretpw@live.example.com/live/key12345")
        self.assertNotIn("supersecretpw", masked)
        self.assertNotIn("key12345", masked)
        self.assertTrue(masked.startswith("rtmp://alice:"))
        self.assertIn("@live.example.com/live/", masked)
        srt = mask_ingest("srt://bob:anothersecret@gw.example.com:6000?streamid=abc12345")
        self.assertNotIn("anothersecret", srt)
        self.assertNotIn("abc12345", srt)

    def test_mask_srt_hides_streamid_and_passphrase(self):
        masked = mask_ingest("srt://gw.example.com:6000?streamid=publish/live&passphrase=hunter2hunter2&latency=100")
        self.assertNotIn("publish", masked)
        self.assertNotIn("hunter2", masked)
        self.assertIn("latency=100", masked)


class TestPresets(unittest.TestCase):
    def test_recommend(self):
        self.assertEqual(recommend_preset(720, 30).name, "720p30")
        self.assertEqual(recommend_preset(720, 60).name, "720p60")
        self.assertEqual(recommend_preset(900, 30).name, "900p30")
        self.assertEqual(recommend_preset(1080, 30).name, "1080p30")
        self.assertEqual(recommend_preset(1080, 60).name, "1080p60")
        self.assertEqual(recommend_preset(1080, 120).name, "1080p120")
        self.assertEqual(recommend_preset(1440, 30).name, "1440p30")
        self.assertEqual(recommend_preset(1500, 60).name, "2160p60")
        self.assertEqual(recommend_preset(480, 24).total_kbps, 3660)

    def test_builtin_presets_and_bitrates(self):
        by_name = {preset.name: preset for preset in PRESETS}
        expected = {
            "720p30": (1280, 720, 30, 3500),
            "720p60": (1280, 720, 60, 5000),
            "900p30": (1600, 900, 30, 4500),
            "1080p30": (1920, 1080, 30, 5000),
            "1080p60": (1920, 1080, 60, 7000),
            "1080p120": (1920, 1080, 120, 12000),
            "1440p30": (2560, 1440, 30, 8000),
            "1440p60": (2560, 1440, 60, 12000),
            "2160p60": (3840, 2160, 60, 24000),
        }
        for name, values in expected.items():
            preset = by_name[name]
            self.assertEqual((preset.width, preset.height, preset.fps, preset.video_kbps), values)
            self.assertEqual(preset.audio_kbps, 160)
            self.assertEqual(preset.total_kbps, values[3] + 160)
        names = [preset.name for preset in PRESETS]
        self.assertEqual(names, sorted(names, key=lambda name: (by_name[name].height, by_name[name].fps)))

    def test_recommend_rejects_non_positive(self):
        with self.assertRaises(ValueError):
            recommend_preset(0, 30)

    def test_ceiling(self):
        self.assertEqual(check_ceiling(7160, None), [])
        self.assertEqual(check_ceiling(7160, 8000), [])
        warnings = check_ceiling(7160, 7500)
        self.assertEqual(len(warnings), 1)
        self.assertIn("headroom", warnings[0])
        self.assertIn("exceeds", check_ceiling(7160, 6000)[0])

    def test_ceiling_headroom_bounds(self):
        self.assertEqual(check_ceiling(990, 1000, headroom_percent=1), [])
        self.assertEqual(
            check_ceiling(991, 1000, headroom_percent=1),
            ["991 kbps leaves less than 1% headroom under the 1000 kbps ceiling"],
        )
        self.assertEqual(check_ceiling(990, 1000, headroom_percent=1.0), [])
        self.assertEqual(check_ceiling(895, 1000, headroom_percent=10.5), [])
        self.assertEqual(len(check_ceiling(896, 1000, headroom_percent=10.5)), 1)
        warnings = check_ceiling(1, 1, headroom_percent=100)
        self.assertEqual(len(warnings), 1)
        self.assertIn("less than 100% headroom", warnings[0])

    def test_ceiling_rejects_invalid_headroom(self):
        for value in (0, -1, 101, True, False, float("nan"), float("inf"), float("-inf"), "10", None, 10j):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    check_ceiling(1000, 2000, headroom_percent=value)
        with self.assertRaises(ValueError):
            check_ceiling(1000, None, headroom_percent=0)


class TestObs(unittest.TestCase):
    def test_ws_url(self):
        self.assertEqual(obs.ws_url("127.0.0.1"), "ws://127.0.0.1:4455")
        self.assertEqual(obs.ws_url("obs.local", 443, tls=True), "wss://obs.local:443")
        with self.assertRaises(ValueError):
            obs.ws_url("", 4455)

    def test_auth_string_matches_spec_algorithm(self):
        inner = base64.b64encode(hashlib.sha256(b"passwordsalt").digest()).decode()
        expected = base64.b64encode(hashlib.sha256((inner + "challenge").encode()).digest()).decode()
        self.assertEqual(obs.auth_string("password", "salt", "challenge"), expected)

    def test_identify_without_auth(self):
        msg = obs.identify_payload({"obsWebSocketVersion": "5.0.0", "rpcVersion": 1}, event_subscriptions=4)
        self.assertEqual(msg, {"op": 1, "d": {"rpcVersion": 1, "eventSubscriptions": 4}})

    def test_identify_with_auth_required(self):
        hello = {"rpcVersion": 1, "authentication": {"salt": "s", "challenge": "c"}}
        with self.assertRaises(ValueError):
            obs.identify_payload(hello)
        msg = obs.identify_payload(hello, password="pw")
        self.assertEqual(msg["d"]["authentication"], obs.auth_string("pw", "s", "c"))

    def test_identify_rejects_unexpected_password(self):
        with self.assertRaises(ValueError):
            obs.identify_payload({"rpcVersion": 1}, password="pw")

    def test_brb_collection(self):
        col = obs.brb_scene_collection(text="BRB", image_path="C:/overlay.png")
        names = [s["name"] for s in col["sources"]]
        self.assertEqual(names, ["Live", "BRB", "BRB Text", "BRB Image"])
        brb = col["sources"][1]
        self.assertEqual([i["sourceName"] for i in brb["settings"]["items"]], ["BRB Text", "BRB Image"])
        self.assertEqual(col["current_scene"], "Live")

    def test_brb_requires_content(self):
        with self.assertRaises(ValueError):
            obs.brb_scene_collection(text="  ")


class TestWatchdog(unittest.TestCase):
    def test_silence_uses_arrival_clock_and_recovers_on_heartbeat_timestamps(self):
        dog = StreamWatchdog(recover_after_s=3, silence_timeout_s=2)
        self.assertIsNone(dog.check_silence(100))
        dog.update(1_000, True, arrival_time=100)
        self.assertIsNone(dog.check_silence(101.9))
        self.assertEqual(dog.check_silence(102), "show_brb")
        self.assertIsNone(dog.check_silence(103))
        self.assertIsNone(dog.update(1_010, True, arrival_time=103))
        self.assertEqual(dog.update(1_013, True, arrival_time=104), "hide_brb")
        self.assertEqual(dog.check_silence(106), "show_brb")

    def test_silence_interrupts_recovery(self):
        dog = StreamWatchdog(recover_after_s=3, silence_timeout_s=2)
        dog.update(0, True)
        self.assertEqual(dog.check_silence(2), "show_brb")
        dog.update(3, True)
        self.assertIsNone(dog.check_silence(5))
        self.assertIsNone(dog.update(6, True))
        self.assertIsNone(dog.update(7, True))
        self.assertIsNone(dog.update(8, True))
        self.assertEqual(dog.update(9, True), "hide_brb")

    def test_silence_timeout_and_arrival_validation(self):
        for bad in (0, -1, float("nan"), float("inf")):
            with self.subTest(timeout=bad), self.assertRaisesRegex(ValueError, "silence timeout"):
                StreamWatchdog(silence_timeout_s=bad)
        dog = StreamWatchdog(silence_timeout_s=1)
        dog.update(10, True, arrival_time=2)
        with self.assertRaisesRegex(ValueError, "arrival time must not go backwards"):
            dog.update(11, True, arrival_time=1)
        with self.assertRaisesRegex(ValueError, "timestamp.*go backwards"):
            dog.update(9, True, arrival_time=3)
        with self.assertRaisesRegex(ValueError, "arrival time must be a finite number"):
            dog.check_silence(float("inf"))
        self.assertEqual(dog.check_silence(3), "show_brb")
        with self.assertRaisesRegex(ValueError, "arrival time must not go backwards"):
            dog.update(11, True, arrival_time=2.5)
        with self.assertRaisesRegex(ValueError, "arrival time must not go backwards"):
            dog.check_silence(2.5)

    def test_shows_brb_after_drop_delay_and_recovers(self):
        w = StreamWatchdog(drop_after_s=5, recover_after_s=3)
        self.assertIsNone(w.update(0, True))
        self.assertIsNone(w.update(3, False))
        self.assertIsNone(w.update(7.9, False))
        self.assertEqual(w.update(8, False), "show_brb")
        self.assertEqual(w.state, "brb")
        self.assertIsNone(w.update(9, True))
        self.assertIsNone(w.update(11.9, True))
        self.assertEqual(w.update(12, True), "hide_brb")
        self.assertEqual(w.state, "live")

    def test_short_drop_does_not_trigger(self):
        w = StreamWatchdog(drop_after_s=5)
        w.update(0, False)
        self.assertIsNone(w.update(4, True))
        self.assertIsNone(w.update(10, True))
        self.assertEqual(w.state, "live")

    def test_timestamps_must_increase_and_delays_positive(self):
        w = StreamWatchdog()
        w.update(5, True)
        with self.assertRaises(ValueError):
            w.update(4, True)
        with self.assertRaises(ValueError):
            w.update(float("nan"), True)
        for bad in (0, -1, float("nan"), float("inf")):
            with self.subTest(delay=bad):
                with self.assertRaises(ValueError):
                    StreamWatchdog(drop_after_s=bad)
                with self.assertRaises(ValueError):
                    StreamWatchdog(recover_after_s=bad)


class TestCli(unittest.TestCase):
    def run_cli(self, *args, stdin=None):
        return subprocess.run(
            [sys.executable, "-m", "streamkit", *args],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_parse_mask_preserves_fields_and_default_output(self):
        for scheme in ("rtmp", "rtmps", "srt", "srtla"):
            with self.subTest(scheme=scheme):
                suffix = ("/live/private-key" if scheme.startswith("rtmp") else
                          "?streamid=private%2Dkey&mode=caller&latency=150&passphrase=private-pass")
                url = f"{scheme}://user:private-password@example.org:6000{suffix}"
                plain = self.run_cli("parse", url)
                self.assertEqual(plain.returncode, 0, plain.stderr)
                self.assertEqual(json.loads(plain.stdout), parse_ingest(url).to_dict())
                self.assertIn("private-key", plain.stdout)
                masked = self.run_cli("parse", "--mask", url)
                self.assertEqual(masked.returncode, 0, masked.stderr)
                self.assertNotIn("private", masked.stdout + masked.stderr)
                expected = json.loads(plain.stdout)
                expected["target"] = expected["target"].replace("private-key", "*******-key")
                self.assertEqual(json.loads(masked.stdout), expected)

    def test_overlay_renders_three_offline_presets(self):
        presets = {"brb": "Be right back", "offline": "Stream offline", "lowbitrate": "Low Bitrate"}
        for kind, headline in presets.items():
            with self.subTest(kind=kind):
                result = self.run_cli("overlay", kind)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"<h1>{headline}</h1>", result.stdout)
                if kind == "lowbitrate":
                    self.assertIn("background: transparent", result.stdout)
                    self.assertIn("bottom: 7.5%", result.stdout)
                    self.assertNotIn("<main>", result.stdout)
                for external in ("http://", "https://", "<script", "url("):
                    self.assertNotIn(external, result.stdout)

    def test_overlay_escapes_text_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "local overlay.html"
            args = ("overlay", "brb", "--text", "<b>A & B</b>", "--background", "transparent", "--out", str(path))
            result = self.run_cli(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = path.read_text(encoding="utf-8")
            self.assertIn("&lt;b&gt;A &amp; B&lt;/b&gt;", saved)
            self.assertIn("background: transparent", saved)
            self.assertEqual(self.run_cli("overlay", "offline", "--out", str(path)).returncode, 2)
            self.assertEqual(path.read_text(encoding="utf-8"), saved)
        self.assertEqual(self.run_cli("overlay", "unknown").returncode, 2)
        self.assertEqual(self.run_cli("overlay", "brb", "--text", "x" * 101).returncode, 2)

    def test_parse_mask_invalid_url_keeps_diagnostics_private(self):
        for url in ("not a url", "srt://example.org?mode=private-value", "rtmp://example.org:private/key"):
            result = self.run_cli("parse", "--mask", url)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr.startswith("error:"))
            self.assertNotIn("private", result.stderr)

    def test_parse_and_mask(self):
        res = self.run_cli("parse", "srt://gw.example.com?streamid=abc&latency=80")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["latency_ms"], 80)
        res = self.run_cli("mask", "rtmp://live.example.com/live/topsecretkey")
        self.assertEqual(res.returncode, 0)
        self.assertNotIn("topsecret", res.stdout)

    def test_presets_and_errors(self):
        res = self.run_cli("presets", "1080", "60", "--max-kbps", "7000")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["name"], "1080p60")
        self.assertEqual(len(json.loads(res.stdout)["warnings"]), 1)
        res = self.run_cli("presets", "720", "60")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["name"], "720p60")
        res = self.run_cli("presets", "1080", "120")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["name"], "1080p120")
        res = self.run_cli("presets", "1080", "30", "--square")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["name"], "1080p30-square")
        res = self.run_cli("presets", "1080", "30", "--portrait", "--square")
        self.assertEqual(res.returncode, 2)
        res = self.run_cli("parse", "not a url")
        self.assertEqual(res.returncode, 2)
        self.assertIn("error:", res.stderr)

    def test_watchdog_drop_and_recover(self):
        res = self.run_cli("watchdog", "--drop-after", "5", stdin="0 ok\n6 fail\n11 fail\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "show_brb\n")

        log = "\n0 true\n\n2 0\n5 false\n7 0\n9 1\n10 ok\n12 TRUE\n"
        res = self.run_cli("watchdog", "--drop-after", "5", "--recover-after", "3", stdin=log)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "show_brb\nhide_brb\n")

    def test_watchdog_no_action_exits_quietly(self):
        res = self.run_cli("watchdog", stdin="0 ok\n2 fail\n4 ok\n\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "")

    def test_watchdog_live_silence_and_recovery(self):
        command = [
            sys.executable, "-m", "streamkit", "watchdog",
            "--silence-timeout", "0.5", "--recover-after", "3",
        ]
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True,
        ) as process:
            actions = queue.Queue()

            def read_actions():
                for line in process.stdout:
                    actions.put(line.strip())

            reader = threading.Thread(target=read_actions, daemon=True)
            reader.start()
            try:
                # The input stays open, and the record timestamps never advance
                # until after the arrival timer has already produced a BRB.
                process.stdin.write("1000 ok\n\n")
                process.stdin.flush()
                self.assertEqual(actions.get(timeout=10), "show_brb")
                process.stdin.write("1001 ok\n1004 ok\n")
                process.stdin.flush()
                self.assertEqual(actions.get(timeout=10), "hide_brb")
                process.stdin.close()
                self.assertEqual(process.wait(timeout=10), 0, process.stderr.read())
                reader.join(timeout=10)
                self.assertFalse(reader.is_alive())
                self.assertTrue(actions.empty())
            finally:
                if process.poll() is None:
                    process.kill()

    def test_watchdog_silence_mode_does_not_treat_eof_as_a_drop(self):
        result = subprocess.run(
            [sys.executable, "-m", "streamkit", "watchdog", "--silence-timeout", "600"],
            input="0 ok\n1 fail\n", capture_output=True, text=True, timeout=10, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_watchdog_malformed_input_and_bad_flags(self):
        bad_inputs = [
            "only_one_field\n",
            "0 ok extra\n",
            "notanumber ok\n",
            "nan ok\n",
            "10 maybe\n",
            "10 ok\n5 ok\n",
        ]
        for text in bad_inputs:
            with self.subTest(stdin=text):
                res = self.run_cli("watchdog", stdin=text)
                self.assertEqual(res.returncode, 2)
                self.assertIn("error:", res.stderr)
        for flag in ("--drop-after", "--recover-after", "--silence-timeout"):
            for value in ("0", "-1", "nan", "inf"):
                with self.subTest(flag=flag, value=value):
                    res = self.run_cli("watchdog", flag, value, stdin="0 ok\n")
                    self.assertEqual(res.returncode, 2)
                    self.assertIn("error:", res.stderr)

    def test_brb_out_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "brb.json"
            res = self.run_cli("brb", "--text", "BRB", "--out", str(out_path))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout, "")
            self.assertTrue(out_path.is_file())
            data = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)

        bad = self.run_cli("brb", "--text", "  ")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("error:", bad.stderr)

        img = self.run_cli("brb", "--text", "BRB", "--image", "overlay.png")
        self.assertEqual(img.returncode, 0, img.stderr)
        payload = json.loads(img.stdout)
        sources = {s["name"]: s for s in payload.get("sources", [])}
        self.assertIn("BRB Image", sources)
        self.assertEqual(sources["BRB Image"]["settings"]["file"], "overlay.png")


class TestDashboard(unittest.TestCase):
    def test_dashboard_host_policy_applies_before_routing(self):
        from streamkit.server import create_server

        server = create_server("127.0.0.1", 0, allowed_hosts=["dashboard.example"])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for hosts, method, path, status in (
                (["localhost:8765"], "GET", "/", 200),
                (["Dashboard.Example."], "GET", "/", 200),
                (["unlisted.invalid"], "GET", "/app.js", 421),
                (["unlisted.invalid"], "HEAD", "/", 421),
                (["unlisted.invalid"], "POST", "/api/shutdown", 421),
                (["localhost", "dashboard.example"], "GET", "/", 400),
                ([], "GET", "/", 400),
                (["localhost:65536"], "GET", "/", 400),
                (["localhost"], "GET", "http://unlisted.invalid/", 400),
                (["[::1]:8765"], "GET", "/", 200),
            ):
                with self.subTest(hosts=hosts, method=method, path=path):
                    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        connection.putrequest(method, path, skip_host=True)
                        for host in hosts:
                            connection.putheader("Host", host)
                        if method == "POST":
                            connection.putheader("X-Streamkit-Action", "shutdown")
                            connection.putheader("Content-Length", "0")
                        connection.endheaders()
                        with connection.getresponse() as response:
                            self.assertEqual(response.status, status)
                            response.read()
                    finally:
                        connection.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_dashboard_serves_ipv6_loopback(self):
        from streamkit.server import create_server

        try:
            server = create_server("::1", 0)
        except OSError as exc:
            self.skipTest(f"IPv6 loopback unavailable: {exc}")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connection = HTTPConnection("::1", server.server_port, timeout=5)
            try:
                connection.request("GET", "/")
                with connection.getresponse() as response:
                    self.assertEqual(response.status, 200)
            finally:
                connection.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_web_assets_exist(self):
        web = Path(obs.__file__).resolve().parent / "web"
        for name in ("index.html", "styles.css", "app.js", "favicon.svg", "favicon.ico"):
            self.assertTrue((web / name).is_file(), name)
        html = (web / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="favicon.svg"', html)
        self.assertIn('href="favicon.ico"', html)
        for marker in (
            "card-stream",
            "card-ingests",
            "card-scene",
            "card-preview",
            "card-bitrate",
            "page-keys",
            "shortcuts-btn",
            "shortcuts-dialog",
            "shortcuts-close",
        ):
            self.assertIn(marker, html)
        self.assertNotIn("irltoolkit", html.lower())
        js = (web / "app.js").read_text(encoding="utf-8")
        for token in ("handleShortcutKeydown", "isEditableTarget", "shortcuts-dialog", 'key === "?"'):
            self.assertIn(token, js)

    def test_shared_confirm_dialog_is_accessible_and_migrated(self):
        web = Path(obs.__file__).resolve().parent / "web"
        html = (web / "index.html").read_text(encoding="utf-8")
        js = (web / "app.js").read_text(encoding="utf-8")
        for marker in (
            'id="confirm-dialog"',
            'role="alertdialog"',
            'aria-modal="true"',
            'aria-labelledby="confirm-title"',
            'aria-describedby="confirm-desc"',
            'id="confirm-title"',
            'id="confirm-desc"',
            'id="confirm-cancel"',
            'id="confirm-ok"',
            'id="confirm-close"',
        ):
            self.assertIn(marker, html)
        for marker in (
            "function confirmDialog",
            "function closeConfirmDialog",
            "function handleConfirmKeydown",
            "function isConfirmOpen",
            'event.key === "Escape"',
            'event.key !== "Tab"',
            "opener.focus()",
            "title: \"Remove component\"",
            "title: \"Shutdown local server\"",
        ):
            self.assertIn(marker, js)
        self.assertNotIn("window.confirm", js)

    def test_setup_phone_layout_hides_dock_and_scrolls_error_into_view(self):
        web = Path(obs.__file__).resolve().parent / "web"
        css = (web / "styles.css").read_text(encoding="utf-8")
        js = (web / "app.js").read_text(encoding="utf-8")
        self.assertIn("body:has(#page-setup:not([hidden])) .mobile-dock", css)
        self.assertRegex(css, r"\.setup-error\s*\{[^}]*scroll-margin-block-start:\s*60px")
        self.assertIn('el.scrollIntoView({ block: "nearest" });', js)

    def test_server_serves_dashboard_and_shutdown(self):
        from streamkit.server import WEB_DIR, create_server

        self.assertTrue(WEB_DIR.is_dir())
        server = create_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as res:
                self.assertEqual(res.status, 200)
                body = res.read().decode("utf-8")
            self.assertIn("streamkit", body)
            self.assertIn("Dashboard", body)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/app.js") as res:
                self.assertEqual(res.status, 200)
            # Without the custom header the shutdown endpoint refuses the request.
            without_header = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/shutdown", data=b"", method="POST"
            )
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(without_header)
            self.assertEqual(caught.exception.code, 403)
            caught.exception.close()
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/shutdown",
                data=b"",
                method="POST",
                headers={"X-Streamkit-Action": "shutdown"},
            )
            with urllib.request.urlopen(req) as res:
                self.assertEqual(res.status, 200)
                self.assertEqual(json.loads(res.read()), {"ok": True})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


class TestPortraitPresets(unittest.TestCase):
    def test_presets_are_portrait(self):
        for preset in PORTRAIT_PRESETS:
            self.assertLess(preset.width, preset.height)

    def test_recommend_30(self):
        preset = recommend_portrait_preset(30)
        self.assertEqual(preset.name, "1080p30-portrait")
        self.assertEqual(preset.video_kbps, 4500)

    def test_recommend_60(self):
        preset = recommend_portrait_preset(60)
        self.assertEqual(preset.name, "1080p60-portrait")
        self.assertEqual(preset.video_kbps, 6500)

    def test_cli_portrait(self):
        res = TestCli().run_cli("presets", "1920", "30", "--portrait")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["name"], "1080p30-portrait")


class TestSquarePresets(unittest.TestCase):
    def test_presets_are_square(self):
        for preset in SQUARE_PRESETS:
            self.assertEqual(preset.width, 1080)
            self.assertEqual(preset.height, 1080)

    def test_recommend_30(self):
        preset = recommend_square_preset(30)
        self.assertEqual(preset.name, "1080p30-square")
        self.assertEqual(preset.video_kbps, 4000)

    def test_recommend_60(self):
        preset = recommend_square_preset(60)
        self.assertEqual(preset.name, "1080p60-square")
        self.assertEqual(preset.video_kbps, 6000)

    def test_reject_non_positive(self):
        with self.assertRaises(ValueError):
            recommend_square_preset(0)

    def test_cli_square(self):
        res = TestCli().run_cli("presets", "1080", "60", "--square")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["name"], "1080p60-square")
        self.assertEqual(data["width"], 1080)
        self.assertEqual(data["height"], 1080)


class BatchCliTests(unittest.TestCase):
    def run_cli(self, *args, stdin=None):
        return subprocess.run(
            [sys.executable, "-m", "streamkit", *args],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_parse_batch_file_skips_blanks_and_masks_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "urls.txt"
            path.write_text(
                "rtmp://live.example.com/live/supersecretkey\n"
                "\n"
                "not a url\n"
                "srt://gw.example.com:6000?streamid=publish%2Fprivate&latency=150\n",
                encoding="utf-8",
            )
            result = self.run_cli("parse", "--batch", str(path))

        self.assertEqual(result.returncode, 1, result.stderr)
        entries = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([entry["line"] for entry in entries], [1, 3, 4])
        self.assertEqual([entry["ok"] for entry in entries], [True, False, True])
        self.assertEqual(entries[0]["data"]["host"], "live.example.com")
        self.assertEqual(entries[0]["data"]["target"], "live/**********tkey")
        self.assertEqual(entries[2]["data"]["target"], "***********vate")
        self.assertEqual(entries[2]["data"]["latency_ms"], 150)
        self.assertEqual(entries[1]["error"], "invalid ingest URL")
        self.assertNotIn("supersecret", result.stdout + result.stderr)
        self.assertNotIn("publish/private", result.stdout + result.stderr)
        self.assertIn("batch: 2 ok, 1 failed", result.stderr)

    def test_batch_errors_do_not_echo_invalid_line_details(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "urls.txt"
            path.write_text(
                "rtmp://example.org:privateport/live/key\n"
                "srt://example.org?mode=private-value\n",
                encoding="utf-8",
            )
            result = self.run_cli("parse", "--batch", str(path))

        self.assertEqual(result.returncode, 1)
        self.assertNotIn("private", result.stdout + result.stderr)
        entries = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([entry["error"] for entry in entries], ["invalid ingest URL", "invalid ingest URL"])

    def test_mask_batch_from_stdin_returns_masked_urls(self):
        urls = (
            "rtmp://live.example.com/live/topsecretkey\n"
            "\n"
            "srt://gw.example.com:6000?streamid=abc12345&passphrase=hunter2hunter2\n"
        )
        result = self.run_cli("mask", "--batch", "-", stdin=urls)

        self.assertEqual(result.returncode, 0, result.stderr)
        entries = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([(entry["line"], entry["ok"]) for entry in entries], [(1, True), (3, True)])
        self.assertTrue(entries[0]["masked"].startswith("rtmp://live.example.com/live/"))
        self.assertTrue(entries[1]["masked"].startswith("srt://gw.example.com:6000?"))
        self.assertNotIn("topsecret", result.stdout + result.stderr)
        self.assertNotIn("abc12345", result.stdout + result.stderr)
        self.assertNotIn("hunter2", result.stdout + result.stderr)

    def test_batch_all_valid_exits_zero_and_parse_mask_flag_is_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "urls.txt"
            path.write_text("rtmp://live.example.com/live/key12345\n", encoding="utf-8")
            plain = self.run_cli("parse", "--batch", str(path))
            flagged = self.run_cli("parse", "--mask", "--batch", str(path))

        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertEqual(flagged.returncode, 0, flagged.stderr)
        self.assertEqual(plain.stdout, flagged.stdout)
        self.assertNotIn("key12345", plain.stdout)

    def test_batch_missing_file_and_argument_errors_exit_2(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.txt"
            result = self.run_cli("parse", "--batch", str(missing))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("cannot read batch input", result.stderr)

        both = self.run_cli("parse", "rtmp://live.example.com/live/key", "--batch", "-")
        self.assertEqual(both.returncode, 2)
        self.assertIn("provide an ingest URL or --batch FILE", both.stderr)
        for command in ("parse", "mask"):
            neither = self.run_cli(command)
            self.assertEqual(neither.returncode, 2)
            self.assertIn("provide an ingest URL or --batch FILE", neither.stderr)

    def test_single_url_output_is_unchanged(self):
        result = self.run_cli("parse", "rtmp://live.example.com/live/key12345")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("key12345", result.stdout)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
