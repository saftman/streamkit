import unittest

from streamkit.bitrate import BitrateMonitor, parse_prometheus_samples, path_inbound_bytes


class TestBitrateMonitor(unittest.TestCase):
    def test_no_fabricated_value_before_two_samples(self):
        monitor = BitrateMonitor()
        self.assertIsNone(monitor.last_kbps)
        self.assertIsNone(monitor.update(10.0, 1000))
        self.assertIsNone(monitor.last_kbps)
        self.assertIsNone(monitor.update(10.0, 2000))
        self.assertIsNone(monitor.last_kbps)
        self.assertFalse(monitor.is_stale(10.5))
        self.assertTrue(monitor.is_stale(13.0))

    def test_computes_kbps_from_real_counter(self):
        monitor = BitrateMonitor(window_s=10.0, stale_after_s=3.0)
        self.assertIsNone(monitor.update(1000.0, 5000))
        kbps = monitor.update(1005.0, 630000)
        self.assertAlmostEqual(kbps, 1000.0, places=2)
        self.assertEqual(monitor.last_kbps, kbps)
        self.assertFalse(monitor.is_stale(1007.9))
        self.assertTrue(monitor.is_stale(1008.0))

    def test_zero_delta_is_a_real_zero_not_none(self):
        monitor = BitrateMonitor()
        monitor.update(0.0, 1000)
        self.assertEqual(monitor.update(1.0, 1000), 0.0)
        self.assertEqual(monitor.last_kbps, 0.0)

    def test_sliding_window_uses_recent_samples(self):
        monitor = BitrateMonitor(window_s=2.0, stale_after_s=5.0)
        self.assertIsNone(monitor.update(0.0, 0))
        self.assertAlmostEqual(monitor.update(1.0, 125000), 1000.0)
        self.assertEqual(monitor.sample_count, 2)
        self.assertAlmostEqual(monitor.update(3.0, 375000), 1000.0)
        self.assertEqual(monitor.sample_count, 2)
        self.assertEqual(monitor.last_sample_time, 3.0)
        self.assertAlmostEqual(monitor.update(3.0, 500000), 1500.0)

    def test_reset_clears_history_and_accepts_new_baseline(self):
        monitor = BitrateMonitor()
        monitor.update(0.0, 100000)
        monitor.update(1.0, 225000)
        monitor.reset()
        self.assertIsNone(monitor.last_kbps)
        self.assertEqual(monitor.sample_count, 0)
        self.assertTrue(monitor.is_stale(1.0))
        self.assertIsNone(monitor.update(2.0, 50))
        self.assertAlmostEqual(monitor.update(3.0, 125050), 1000.0)

    def test_rejects_backwards_counter_timestamp_and_bad_values(self):
        monitor = BitrateMonitor()
        monitor.update(5.0, 1000)
        with self.assertRaises(ValueError):
            monitor.update(4.9, 1100)
        with self.assertRaises(ValueError):
            monitor.update(6.0, 900)
        for bad_time in (float("nan"), float("inf"), True, "6"):
            with self.subTest(bad_time=bad_time):
                with self.assertRaises(ValueError):
                    monitor.update(bad_time, 1000)
        for bad_bytes in (-1, True, 1.5, "100"):
            with self.subTest(bad_bytes=bad_bytes):
                with self.assertRaises(ValueError):
                    monitor.update(7.0, bad_bytes)
        with self.assertRaises(ValueError):
            monitor.is_stale(float("nan"))

    def test_constructor_validation(self):
        for kwargs in (
            {"window_s": 0},
            {"window_s": -1},
            {"window_s": True},
            {"window_s": float("nan")},
            {"stale_after_s": 0},
            {"stale_after_s": float("inf")},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    BitrateMonitor(**kwargs)


class TestPrometheusMetrics(unittest.TestCase):
    SAMPLE = (
        "# HELP paths_bytes_received bytes received by a path\n"
        "# TYPE paths_bytes_received counter\n"
        'paths_bytes_received{name="main",state="ready"} 125000\n'
        'paths_bytes_received{name="backup",state="ready"} 250000\n'
        'paths_bytes_received{name="backup",state="notReady"} 1000\n'
        'paths_bytes_received{name="stale",state="notReady"} 40\n'
        'paths_bytes_received{name="stale",state="publishing"} 60\n'
        'paths_bytes_received{name="we\\"ird",state="ready"} 500\n'
        "paths_bytes_received_no_labels 77\n"
        "other_metric 42\n"
        "malformed line here\n"
    )

    def test_parses_labels_and_values(self):
        samples = parse_prometheus_samples(self.SAMPLE, "paths_bytes_received")
        self.assertEqual(len(samples), 6)
        self.assertEqual(samples[0], ({"name": "main", "state": "ready"}, 125000.0))
        self.assertEqual(samples[3], ({"name": "stale", "state": "notReady"}, 40.0))
        self.assertEqual(samples[4], ({"name": "stale", "state": "publishing"}, 60.0))
        self.assertEqual(samples[5][0]["name"], 'we"ird')

    def test_unknown_metric_returns_empty(self):
        self.assertEqual(parse_prometheus_samples(self.SAMPLE, "missing_metric"), [])
        self.assertEqual(parse_prometheus_samples("", "paths_bytes_received"), [])

    def test_parse_input_validation(self):
        with self.assertRaises(ValueError):
            parse_prometheus_samples(None, "paths_bytes_received")
        with self.assertRaises(ValueError):
            parse_prometheus_samples("", "")

    def test_path_inbound_bytes_prefers_ready_sample(self):
        self.assertEqual(path_inbound_bytes(self.SAMPLE, "main"), 125000)
        self.assertEqual(path_inbound_bytes(self.SAMPLE, "backup"), 250000)
        self.assertEqual(path_inbound_bytes(self.SAMPLE, "we\"ird"), 500)

    def test_path_inbound_bytes_sums_without_ready_and_returns_none_when_missing(self):
        self.assertEqual(path_inbound_bytes(self.SAMPLE, "stale"), 100)

        only_not_ready = 'paths_bytes_received{name="p",state="notReady"} 10\n'
        self.assertEqual(path_inbound_bytes(only_not_ready, "p"), 10)
        self.assertIsNone(path_inbound_bytes(self.SAMPLE, "unknown"))
        self.assertIsNone(path_inbound_bytes("", "main"))
        self.assertIsNone(
            path_inbound_bytes('paths_bytes_received{name="p",state="ready"} -5\n', "p")
        )

    def test_path_validation(self):
        with self.assertRaises(ValueError):
            path_inbound_bytes("", "")
        with self.assertRaises(ValueError):
            path_inbound_bytes(None, "main")


if __name__ == "__main__":
    unittest.main()
