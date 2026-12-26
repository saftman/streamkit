"""Optional real reliability test with MediaMTX, FFmpeg and the reliability engine.

Skipped by default. Set STREAMKIT_MEDIAMTX_BIN and STREAMKIT_FFMPEG_BIN to run.
It publishes two generated FFmpeg streams (RTMP main and SRT backup) into a
local MediaMTX instance, feeds real MediaMTX telemetry into ReliabilityEngine,
kills the main encoder to simulate a sudden network interruption, and measures
how long real failover and recovery take. It uses synthetic local streams, not
physical encoders, phones, bonded cellular networks or production traffic.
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

from streamkit.alerts import AlertConfig, AlertManager, InMemoryAlertChannel
from streamkit.reliability import LIVE, FAILOVER, RECONNECTING, ReliabilityConfig, ReliabilityEngine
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


def _stop(process):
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


@unittest.skipUnless(
    MEDIAMTX and FFMPEG and Path(MEDIAMTX).is_file() and Path(FFMPEG).is_file(),
    "set STREAMKIT_MEDIAMTX_BIN and STREAMKIT_FFMPEG_BIN to run the real reliability test",
)
class ReliabilityIntegrationTests(unittest.TestCase):
    def test_real_source_failover_and_recovery_with_mediamtx(self):
        rtmp_port = _free_port()
        srt_port = _free_port(udp=True)
        api_port = _free_port()
        metrics_port = _free_port()
        processes = []
        logs = []
        with tempfile.TemporaryDirectory(prefix="streamkit-reliability-test-") as tmp:
            tmp_path = Path(tmp)
            relay = RelayConfig(
                advertise_host="127.0.0.1",
                listen_host="127.0.0.1",
                rtmp_port=rtmp_port,
                srt_port=srt_port,
                api_port=api_port,
                metrics_port=metrics_port,
                ingest=(IngestPath("main"), IngestPath("backup")),
            )
            conf = write_mediamtx_config(relay, tmp_path / "mediamtx.yml")

            def start(args, name):
                handle = open(tmp_path / name, "wb")
                logs.append(handle)
                process = subprocess.Popen(
                    args, stdout=handle, stderr=subprocess.STDOUT, cwd=str(tmp_path)
                )
                processes.append(process)
                return process

            def publish_main():
                return start(
                    [
                        FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "warning",
                        "-re", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                        "-t", "120",
                        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                        "-pix_fmt", "yuv420p", "-g", "30", "-b:v", "600k",
                        "-c:a", "aac", "-b:a", "64k",
                        "-f", "flv", f"rtmp://127.0.0.1:{rtmp_port}/main",
                    ],
                    "ffmpeg-main.log",
                )

            def publish_backup():
                return start(
                    [
                        FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "warning",
                        "-re", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30",
                        "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000",
                        "-t", "120",
                        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                        "-pix_fmt", "yuv420p", "-g", "30", "-b:v", "500k",
                        "-c:a", "aac", "-b:a", "64k",
                        "-f", "mpegts",
                        f"srt://127.0.0.1:{srt_port}?streamid=publish:backup&latency=120&pkt_size=1316",
                    ],
                    "ffmpeg-backup.log",
                )

            config = ReliabilityConfig(
                primary_source="main",
                backup_sources=("backup",),
                no_data_timeout_s=2.0,
                failure_threshold_s=1.0,
                failover_delay_s=2.0,
                failback_delay_s=2.0,
                recovery_delay_s=1.0,
                brb_delay_s=30.0,
                min_scene_interval_s=0.5,
                metric_stale_after_s=5.0,
                bitrate_window_s=5.0,
            )
            channel = InMemoryAlertChannel("memory")
            alerts = AlertManager(AlertConfig(cooldown_s=0.0), [channel])
            engine = ReliabilityEngine(config, alerts=alerts)
            missing = object()

            def poll(now):
                paths = json.loads(_http_get(f"http://127.0.0.1:{api_port}/v3/paths/list"))
                metrics = _http_get(f"http://127.0.0.1:{metrics_port}/metrics")
                try:
                    srt = json.loads(_http_get(f"http://127.0.0.1:{api_port}/v3/srtconns/list"))
                except Exception:
                    srt = None
                engine.on_mediamtx(
                    now,
                    metrics_text=metrics,
                    paths_payload=paths,
                    srtconns_payload=srt,
                )
                return engine.snapshot(now)

            def wait_for(label, predicate, timeout=30.0, interval=0.2):
                start = time.monotonic()
                last = missing
                while time.monotonic() - start < timeout:
                    snapshot = poll(time.monotonic())
                    last = snapshot
                    if predicate(snapshot):
                        return time.monotonic(), snapshot
                    time.sleep(interval)
                self.fail(f"timeout waiting for {label}; last state={last.get('state')!r}")

            main = None
            backup = None
            try:
                start([MEDIAMTX, str(conf)], "mediamtx.log")
                wait_until_api = time.monotonic()
                while time.monotonic() - wait_until_api < 20:
                    try:
                        if json.loads(_http_get(f"http://127.0.0.1:{api_port}/v3/paths/list")).get("itemCount") == 2:
                            break
                    except Exception:
                        pass
                    time.sleep(0.2)
                else:
                    self.fail("MediaMTX API did not become ready")

                main = publish_main()
                backup = publish_backup()
                paths_ready = json.loads(_http_get(f"http://127.0.0.1:{api_port}/v3/paths/list"))
                while not all(item["ready"] for item in paths_ready.get("items", [])):
                    time.sleep(0.2)
                    paths_ready = json.loads(_http_get(f"http://127.0.0.1:{api_port}/v3/paths/list"))

                engine.start(time.monotonic())
                live_at, live_snapshot = wait_for(
                    "live state with measured bitrate",
                    lambda snap: snap["state"] == LIVE
                    and snap["metrics"]["incoming_bitrate_kbps"]["quality"] == "measured",
                )
                self.assertGreater(live_snapshot["metrics"]["incoming_bitrate_kbps"]["value"], 0.0)

                # Sudden interruption: kill the primary encoder.
                interrupted_at = time.monotonic()
                _stop(main)
                disconnected_at, disconnected_snapshot = wait_for(
                    "disconnect detection", lambda snap: snap["state"] == RECONNECTING
                )
                self.assertTrue(any(a.type == "stream_disconnected" for a in channel.alerts))
                self.assertIsNone(disconnected_snapshot["metrics"]["connection_duration_s"]["value"])

                failover_at, failover_snapshot = wait_for(
                    "failover to backup", lambda snap: snap["state"] == FAILOVER
                )
                self.assertEqual(failover_snapshot["active_source"], "backup")
                self.assertTrue(any(a.type == "reconnected" for a in channel.alerts))

                # The backup SRT path must produce real telemetry while it carries the stream.
                backup_at, backup_snapshot = wait_for(
                    "backup telemetry",
                    lambda snap: snap["state"] == FAILOVER
                    and snap["metrics"]["latency_ms"]["quality"] == "measured"
                    and snap["metrics"]["incoming_bitrate_kbps"]["quality"] == "measured",
                )
                self.assertGreater(backup_snapshot["metrics"]["latency_ms"]["value"], 0.0)
                self.assertGreater(backup_snapshot["metrics"]["incoming_bitrate_kbps"]["value"], 0.0)

                # Primary returns; engine fails back after recovery and failback delays.
                recovered_at = time.monotonic()
                main = publish_main()
                failback_at, failback_snapshot = wait_for(
                    "failback to primary", lambda snap: snap["state"] == LIVE and snap["active_source"] == "main"
                )
                self.assertGreaterEqual(failback_snapshot["reconnection_count"], 2)
                self.assertTrue(any(a.type == "reconnected" for a in channel.alerts))
                self.assertEqual(
                    [e.data["mode"] for e in engine.events if e.kind == "failover"],
                    ["source_failover"],
                )
                # Measured, not benchmarked: these are observations from this run.
                print(
                    "measured recovery: disconnect_detect=%.2fs failover=%.2fs backup_telemetry=%.2fs failback_after_restart=%.2fs"
                    % (
                        disconnected_at - interrupted_at,
                        failover_at - interrupted_at,
                        backup_at - failover_at,
                        failback_at - recovered_at,
                    )
                )
            finally:
                if main is not None:
                    _stop(main)
                if backup is not None:
                    _stop(backup)
                for process in processes:
                    _stop(process)
                for handle in logs:
                    handle.close()


if __name__ == "__main__":
    unittest.main()
