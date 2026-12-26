"""Optional real streaming integration test for the generated MediaMTX relay.

Skipped by default. Set STREAMKIT_MEDIAMTX_BIN and STREAMKIT_FFMPEG_BIN to run.
It starts two local MediaMTX instances from generated configs, publishes
FFmpeg-generated RTMP and passphrase-protected SRT test streams into the first
relay, checks forwarding to the second relay, and computes bitrate from the
real MediaMTX metrics endpoint. This uses generated synthetic streams, not
physical encoders, phones or bonded cellular hardware.
"""

import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from streamkit.bitrate import BitrateMonitor, path_inbound_bytes
from streamkit.relay_config import IngestPath, RelayConfig, write_mediamtx_config

MEDIAMTX = os.environ.get("STREAMKIT_MEDIAMTX_BIN", "")
FFMPEG = os.environ.get("STREAMKIT_FFMPEG_BIN", "")


def _free_port(udp=False):
    kind = socket.SOCK_DGRAM if udp else socket.SOCK_STREAM
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _http_get(url, timeout=2):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read().decode("utf-8")


def _api_paths(port):
    try:
        data = json.loads(_http_get(f"http://127.0.0.1:{port}/v3/paths/list"))
    except Exception:
        return {}
    return {
        "count": data.get("itemCount"),
        "items": [
            {
                "name": item.get("name"),
                "ready": bool(item.get("ready")),
                "source": (item.get("source") or {}).get("type"),
            }
            for item in data.get("items", [])
        ],
    }


def _stop(process):
    """Stop a process and its children (Windows shims can spawn a real child)."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
            timeout=15,
        )
    else:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _wait_until(label, predicate, timeout=20.0, interval=0.2):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = predicate()
            if last:
                return last
        except Exception as exc:
            last = exc
        time.sleep(interval)
    raise AssertionError(f"timeout waiting for {label}; last={last!r}")


@unittest.skipUnless(
    MEDIAMTX and FFMPEG and Path(MEDIAMTX).is_file() and Path(FFMPEG).is_file(),
    "set STREAMKIT_MEDIAMTX_BIN and STREAMKIT_FFMPEG_BIN to run the real relay test",
)
class TestMediaMTXRelayIntegration(unittest.TestCase):
    def test_rtmp_and_srt_publish_forward_metrics_and_disconnect(self):
        a_rtmp, a_srt = _free_port(), _free_port(udp=True)
        a_api, a_metrics = _free_port(), _free_port()
        b_rtmp, b_srt = _free_port(), _free_port(udp=True)
        b_api, b_metrics = _free_port(), _free_port()
        processes = []
        logs = []
        with tempfile.TemporaryDirectory(prefix="streamkit-relay-test-") as tmp:
            tmp_path = Path(tmp)
            config_a = RelayConfig(
                advertise_host="127.0.0.1",
                listen_host="127.0.0.1",
                rtmp_port=a_rtmp,
                srt_port=a_srt,
                api_port=a_api,
                metrics_port=a_metrics,
                ingest=(
                    IngestPath("main", (f"rtmp://127.0.0.1:{b_rtmp}/relayed",)),
                    IngestPath(
                        "backup",
                        (f"srt://127.0.0.1:{b_srt}?streamid=publish:relayed-srt",),
                        srt_publish_passphrase="backup-passphrase-123",
                    ),
                ),
            )
            config_b = RelayConfig(
                advertise_host="127.0.0.1",
                listen_host="127.0.0.1",
                rtmp_port=b_rtmp,
                srt_port=b_srt,
                api_port=b_api,
                metrics_port=b_metrics,
                ingest=(IngestPath("relayed"), IngestPath("relayed-srt")),
            )
            conf_a = write_mediamtx_config(config_a, tmp_path / "a.yml")
            conf_b = write_mediamtx_config(config_b, tmp_path / "b.yml")
            for conf in (conf_a, conf_b):
                checked = subprocess.run(
                    [MEDIAMTX, f"--validate-conf={conf}"],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

            def start(args, name):
                handle = open(tmp_path / name, "wb")
                logs.append(handle)
                process = subprocess.Popen(
                    args,
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    cwd=str(tmp_path),
                )
                processes.append(process)
                return process

            def publish_rtmp():
                return start(
                    [
                        FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "warning",
                        "-re", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                        "-t", "60",
                        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                        "-pix_fmt", "yuv420p", "-g", "30", "-b:v", "900k",
                        "-maxrate", "900k", "-bufsize", "1800k",
                        "-c:a", "aac", "-b:a", "96k",
                        "-f", "flv", f"rtmp://127.0.0.1:{a_rtmp}/main",
                    ],
                    "ffmpeg-rtmp.log",
                )

            def publish_srt():
                return start(
                    [
                        FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "warning",
                        "-re", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
                        "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000",
                        "-t", "60",
                        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                        "-pix_fmt", "yuv420p", "-g", "30", "-b:v", "700k",
                        "-maxrate", "700k", "-bufsize", "1400k",
                        "-c:a", "aac", "-b:a", "64k",
                        "-f", "mpegts",
                        f"srt://127.0.0.1:{a_srt}?streamid=publish:backup&latency=120"
                        "&passphrase=backup-passphrase-123&pkt_size=1316",
                    ],
                    "ffmpeg-srt.log",
                )

            try:
                start([MEDIAMTX, str(conf_a)], "relay-a.log")
                start([MEDIAMTX, str(conf_b)], "relay-b.log")
                _wait_until("relay APIs", lambda: _api_paths(a_api).get("count") == 2
                            and _api_paths(b_api).get("count") == 2)
                self.assertEqual(
                    {item["name"] for item in _api_paths(a_api)["items"]},
                    {"main", "backup"},
                )

                rtmp = publish_rtmp()
                _wait_until(
                    "RTMP publish and forward",
                    lambda: any(i["ready"] and i["name"] == "main" for i in _api_paths(a_api).get("items", []))
                    and any(i["ready"] and i["name"] == "relayed" for i in _api_paths(b_api).get("items", [])),
                )
                srt = publish_srt()
                _wait_until(
                    "SRT publish and forward",
                    lambda: any(i["ready"] and i["name"] == "backup" for i in _api_paths(a_api).get("items", []))
                    and any(i["ready"] and i["name"] == "relayed-srt" for i in _api_paths(b_api).get("items", [])),
                )
                main_source = next(i["source"] for i in _api_paths(a_api)["items"] if i["name"] == "main")
                backup_source = next(i["source"] for i in _api_paths(a_api)["items"] if i["name"] == "backup")
                self.assertEqual(main_source, "rtmpConn")
                self.assertEqual(backup_source, "srtConn")

                monitors = {
                    "main": BitrateMonitor(window_s=10.0, stale_after_s=5.0),
                    "backup": BitrateMonitor(window_s=10.0, stale_after_s=5.0),
                }
                start_time = time.monotonic()
                for _ in range(4):
                    metrics_text = _http_get(f"http://127.0.0.1:{a_metrics}/metrics")
                    now = time.monotonic() - start_time
                    for name, monitor in monitors.items():
                        total = path_inbound_bytes(metrics_text, name)
                        self.assertIsNotNone(total, f"no inbound byte counter for {name}")
                        monitor.update(now, total)
                    time.sleep(1.0)
                for name, monitor in monitors.items():
                    self.assertIsNotNone(monitor.last_kbps, name)
                    self.assertGreater(monitor.last_kbps, 50.0, name)
                    self.assertFalse(monitor.is_stale(time.monotonic() - start_time))

                b_text = _http_get(f"http://127.0.0.1:{b_metrics}/metrics")
                self.assertGreater(path_inbound_bytes(b_text, "relayed") or 0, 0)
                self.assertGreater(path_inbound_bytes(b_text, "relayed-srt") or 0, 0)

                for process in (rtmp, srt):
                    _stop(process)
                _wait_until(
                    "paths offline after encoder stops",
                    lambda: _api_paths(a_api).get("count") == 2
                    and all(not item["ready"] for item in _api_paths(a_api)["items"]),
                )
            finally:
                for process in processes:
                    _stop(process)
                for handle in logs:
                    handle.close()


if __name__ == "__main__":
    unittest.main()
