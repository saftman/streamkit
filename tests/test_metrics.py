import json
import unittest

from streamkit.metrics import (
    ESTIMATED,
    MEASURED,
    METRIC_NAMES,
    UNAVAILABLE,
    MetricValue,
    MetricsSnapshot,
    SystemResourceSampler,
    mediamtx_path_counter,
    parse_ffmpeg_progress,
    parse_mediamtx_paths,
    parse_mediamtx_rtmp_conns,
    parse_mediamtx_srt_conns,
)


class MetricValueTests(unittest.TestCase):
    def test_measured_estimated_and_unavailable_are_distinct(self):
        measured = MetricValue("incoming_bitrate_kbps", 1500, "kbps", MEASURED, source="test", timestamp=10)
        estimated = MetricValue("incoming_bitrate_kbps", 1400, "kbps", ESTIMATED, source="fallback model", timestamp=10)
        unavailable = MetricValue("incoming_bitrate_kbps", None, "kbps", UNAVAILABLE, reason="no counter", timestamp=10)
        self.assertEqual(measured.quality, "measured")
        self.assertEqual(estimated.quality, "estimated")
        self.assertEqual(unavailable.quality, "unavailable")
        self.assertIsNone(unavailable.value)
        self.assertEqual(unavailable.reason, "no counter")
        self.assertEqual(set(measured.to_dict()), {"name", "value", "unit", "quality", "source", "timestamp", "reason"})

    def test_invalid_metric_values_are_rejected(self):
        with self.assertRaises(ValueError):
            MetricValue("incoming_bitrate_kbps", None, "kbps", MEASURED)
        with self.assertRaises(ValueError):
            MetricValue("incoming_bitrate_kbps", 100, "kbps", UNAVAILABLE)
        with self.assertRaises(ValueError):
            MetricValue("packet_loss_percent", 101, "%", MEASURED)
        with self.assertRaises(ValueError):
            MetricValue("stream_available", 1, "boolean", MEASURED)
        with self.assertRaises(ValueError):
            MetricValue("incoming_bitrate_kbps", 100, "kbps", "guessed")
        with self.assertRaises(ValueError):
            MetricValue("unknown_metric", 1, "kbps", MEASURED)
        with self.assertRaises(ValueError):
            MetricValue("incoming_bitrate_kbps", float("nan"), "kbps", MEASURED)
        with self.assertRaises(ValueError):
            MetricValue("incoming_bitrate_kbps", 1, "kbps", MEASURED, source="  ")

    def test_snapshot_sets_quality_and_resolves_missing_and_stale(self):
        snapshot = MetricsSnapshot()
        snapshot.set_measured("incoming_bitrate_kbps", 1500, timestamp=100)
        snapshot.set_estimated("latency_ms", 80, timestamp=100)
        snapshot.mark_unavailable("jitter_ms", "not exposed", timestamp=100)
        with self.assertRaises(ValueError):
            snapshot.mark_unavailable("latency_ms", " ")
        with self.assertRaises(ValueError):
            snapshot.set("latency_ms", 1, "made_up")

        fresh = snapshot.resolve(102, stale_after_s=5)
        self.assertEqual(fresh.get("incoming_bitrate_kbps").quality, MEASURED)
        self.assertEqual(fresh.get("latency_ms").quality, ESTIMATED)
        self.assertEqual(fresh.get("jitter_ms").quality, UNAVAILABLE)
        missing = fresh.get("frame_rate")
        self.assertEqual(missing.quality, UNAVAILABLE)
        self.assertIsNone(missing.value)
        self.assertEqual(missing.reason, "no measurement provided")

        stale = snapshot.resolve(110, stale_after_s=5)
        incoming = stale.get("incoming_bitrate_kbps")
        self.assertEqual(incoming.quality, UNAVAILABLE)
        self.assertIsNone(incoming.value)
        self.assertIn("stale", incoming.reason)

    def test_snapshot_to_dict_contains_all_thirteen_metrics(self):
        snapshot = MetricsSnapshot()
        snapshot.set_measured("stream_available", True, timestamp=5)
        payload = snapshot.to_dict(now=5)
        self.assertEqual(len(payload), 13)
        self.assertEqual(set(payload), set(METRIC_NAMES))
        self.assertEqual(sum(1 for item in payload.values() if item["quality"] == UNAVAILABLE), 12)
        self.assertTrue(payload["stream_available"]["value"])
        json.dumps(payload)
        self.assertEqual(MetricsSnapshot.all_unavailable("none").get("frame_rate").reason, "none")


PROMETHEUS = """
# HELP paths_bytes_received Bytes received by path
paths_bytes_received{name="main",state="ready"} 120000
paths_bytes_received{name="main",state="idle"} 500
paths_bytes_received{name="backup",state="ready"} 90000
paths_bytes_sent{name="main",state="ready"} 60000
"""


class MediaMTXParserTests(unittest.TestCase):
    def test_path_counter_prefers_ready_state_and_returns_none_when_missing(self):
        self.assertEqual(mediamtx_path_counter(PROMETHEUS, "main", "inbound"), 120000)
        self.assertEqual(mediamtx_path_counter(PROMETHEUS, "main", "outbound"), 60000)
        self.assertEqual(mediamtx_path_counter(PROMETHEUS, "backup"), 90000)
        self.assertIsNone(mediamtx_path_counter(PROMETHEUS, "missing"))
        with self.assertRaises(ValueError):
            mediamtx_path_counter(PROMETHEUS, "main", "sideways")
        with self.assertRaises(ValueError):
            mediamtx_path_counter(PROMETHEUS, "")

    def test_parse_paths_uses_real_fields(self):
        payload = {
            "itemCount": 2,
            "items": [
                {
                    "name": "main",
                    "ready": True,
                    "available": True,
                    "online": True,
                    "bytesReceived": 1000,
                    "bytesSent": 500,
                    "readerCount": 1,
                    "inboundFramesInError": 2,
                    "source": {"type": "srtConn"},
                    "tracks": ["H264", "AAC"],
                    "onlineTime": "2026-12-26T10:00:00Z",
                },
                {"name": "backup", "ready": False, "bytesReceived": 0, "bytesSent": 0},
            ],
        }
        statuses = parse_mediamtx_paths(json.dumps(payload))
        self.assertEqual(list(statuses), ["main", "backup"])
        self.assertTrue(statuses["main"].ready)
        self.assertEqual(statuses["main"].bytes_received, 1000)
        self.assertEqual(statuses["main"].tracks, ("H264", "AAC"))
        self.assertEqual(statuses["main"].source_type, "srtConn")
        self.assertFalse(statuses["backup"].ready)
        with self.assertRaises(ValueError):
            parse_mediamtx_paths({"items": [{"name": "main"}]})
        with self.assertRaises(ValueError):
            parse_mediamtx_paths({"items": [{"name": "main", "ready": True}, {"name": "main", "ready": True}]})
        with self.assertRaises(ValueError):
            parse_mediamtx_paths("not json")

    def test_parse_srt_conns_measures_loss_and_keeps_missing_fields_optional(self):
        payload = {
            "items": [
                {
                    "id": "conn1",
                    "path": "main",
                    "state": "publish",
                    "remoteAddr": "10.0.0.2:5000",
                    "packetsReceived": 100,
                    "packetsReceivedUnique": 90,
                    "packetsReceivedLoss": 10,
                    "packetsReceivedDrop": 0,
                    "packetsRetrans": 2,
                    "packetsReceivedRetrans": 1,
                    "bytesReceived": 50000,
                    "bytesSent": 1000,
                    "msRTT": 42.5,
                    "msReceiveTsbPdDelay": 120,
                    "msReceiveBuf": 300,
                    "mbpsReceiveRate": 2.5,
                    "mbpsSendRate": 2.4,
                }
            ]
        }
        conns = parse_mediamtx_srt_conns(payload)
        self.assertEqual(len(conns), 1)
        conn = conns[0]
        self.assertEqual(conn.ms_rtt, 42.5)
        self.assertAlmostEqual(conn.packet_loss_percent, 10.0)
        self.assertIsNone(conn.outbound_frames_discarded)
        self.assertIsNone(conn.to_dict()["outbound_frames_discarded"])
        with self.assertRaises(ValueError):
            parse_mediamtx_srt_conns({"items": [{"id": "x", "path": "main", "state": "publish", "packetsReceivedLoss": -1}]})
        with self.assertRaises(ValueError):
            parse_mediamtx_srt_conns({"items": [{"id": "x", "path": "main"}]})

    def test_parse_rtmp_conns_keeps_optional_discarded_frames(self):
        payload = {
            "items": [
                {"id": "r1", "path": "main", "state": "publish", "bytesReceived": 10, "bytesSent": 20},
                {"id": "r2", "path": "main", "state": "publish", "outboundFramesDiscarded": 3},
            ]
        }
        conns = parse_mediamtx_rtmp_conns(payload)
        self.assertIsNone(conns[0].outbound_frames_discarded)
        self.assertEqual(conns[1].outbound_frames_discarded, 3)
        with self.assertRaises(ValueError):
            parse_mediamtx_rtmp_conns({"items": [{"id": "r1", "path": "main"}]})
        with self.assertRaises(ValueError):
            parse_mediamtx_rtmp_conns({"items": "nope"})


class FfmpegProgressTests(unittest.TestCase):
    def test_parse_real_progress_block(self):
        text = (
            "frame=300\n"
            "fps=30.00\n"
            "bitrate=1150.4kbits/s\n"
            "total_size=7200000\n"
            "out_time_us=10000000\n"
            "out_time_ms=10000000\n"
            "out_time=00:00:10.000000\n"
            "dup_frames=2\n"
            "drop_frames=1\n"
            "speed=1.01x\n"
            "progress=continue\n"
        )
        progress = parse_ffmpeg_progress(text)
        self.assertEqual(progress.fps, 30.0)
        self.assertEqual(progress.bitrate_kbps, 1150.4)
        self.assertEqual(progress.total_size_bytes, 7200000)
        self.assertEqual(progress.out_time_s, 10.0)
        self.assertEqual(progress.dup_frames, 2)
        self.assertEqual(progress.drop_frames, 1)
        self.assertEqual(progress.speed, 1.01)

    def test_non_numeric_fields_are_ignored_and_missing_raises(self):
        text = "fps=N/A\nbitrate=N/A\nout_time=00:01:02.500000\nspeed=N/A\nprogress=end\n"
        progress = parse_ffmpeg_progress(text)
        self.assertIsNone(progress.fps)
        self.assertIsNone(progress.bitrate_kbps)
        self.assertIsNone(progress.speed)
        self.assertAlmostEqual(progress.out_time_s, 62.5)
        with self.assertRaises(ValueError):
            parse_ffmpeg_progress("no progress fields")
        self.assertEqual(parse_ffmpeg_progress("bitrate=500bits/s\nprogress=continue\n").bitrate_kbps, 0.5)


class FakeResourceSampler(SystemResourceSampler):
    def __init__(self, *, cpu=None, memory=None, network=None):
        super().__init__()
        self.cpu = list(cpu or [])
        self.memory = list(memory or [])
        self.network = list(network or [])

    def _read_cpu_times(self):
        return self.cpu.pop(0) if self.cpu else None

    def _read_memory(self):
        return self.memory.pop(0) if self.memory else None

    def _read_network_bytes(self):
        return self.network.pop(0) if self.network else None


class SystemResourceSamplerTests(unittest.TestCase):
    def test_unavailable_counters_report_reason_and_no_value(self):
        sampler = FakeResourceSampler()
        snapshot = sampler.sample(now=10)
        for name in ("server_cpu_percent", "server_memory_percent", "network_throughput_kbps"):
            metric = snapshot.get(name)
            self.assertEqual(metric.quality, UNAVAILABLE)
            self.assertIsNone(metric.value)
            self.assertTrue(metric.reason)

    def test_sampler_requires_two_samples_and_measures_real_deltas(self):
        sampler = FakeResourceSampler(
            cpu=[(100.0, 1000.0), (110.0, 1100.0)],
            memory=[(42.0, 1000, 580)],
            network=[1000, 2000],
        )
        first = sampler.sample(now=10)
        self.assertEqual(first.get("server_cpu_percent").quality, UNAVAILABLE)
        self.assertEqual(first.get("network_throughput_kbps").quality, UNAVAILABLE)
        self.assertEqual(first.get("server_memory_percent").quality, MEASURED)
        self.assertEqual(first.get("server_memory_percent").value, 42.0)

        second = sampler.sample(now=12)
        self.assertAlmostEqual(second.get("server_cpu_percent").value, 10.0)
        self.assertEqual(second.get("server_cpu_percent").quality, MEASURED)
        # 500 bytes/s * 8 / 1000 = 4 kbps over the two-second interval
        self.assertAlmostEqual(second.get("network_throughput_kbps").value, 4.0)

    def test_counter_reset_marks_metric_unavailable(self):
        sampler = FakeResourceSampler(
            cpu=[(100.0, 1000.0), (110.0, 1100.0)],
            network=[2000, 1000],
        )
        sampler.sample(now=0)
        second = sampler.sample(now=2)
        self.assertEqual(second.get("network_throughput_kbps").quality, UNAVAILABLE)
        self.assertIn("did not advance", second.get("network_throughput_kbps").reason)


if __name__ == "__main__":
    unittest.main()
