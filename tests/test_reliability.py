import tempfile
import unittest
from pathlib import Path

from streamkit.alerts import AlertConfig, AlertManager, InMemoryAlertChannel
from streamkit.metrics import MetricsSnapshot
from streamkit.reliability import (
    BRB,
    DEGRADED,
    FAILOVER,
    LIVE,
    RECONNECTING,
    STARTING,
    STOPPED,
    ReliabilityConfig,
    ReliabilityEngine,
    RestartPolicy,
    RestartTracker,
)


def config(**overrides):
    base = dict(
        primary_source="main",
        backup_sources=("backup",),
        low_bitrate_kbps=1000.0,
        low_bitrate_hysteresis_kbps=200.0,
        low_bitrate_delay_s=1.0,
        bitrate_recover_delay_s=1.0,
        no_data_timeout_s=3.0,
        failure_threshold_s=1.0,
        failover_delay_s=2.0,
        brb_delay_s=3.0,
        recovery_delay_s=1.0,
        failback_delay_s=2.0,
        failover_enabled=False,
        failback_enabled=True,
        service_failure_delay_s=1.0,
        high_cpu_percent=90.0,
        high_memory_percent=90.0,
        high_resource_delay_s=1.0,
        min_scene_interval_s=0.5,
        metric_stale_after_s=2.0,
        bitrate_window_s=5.0,
    )
    base.update(overrides)
    return ReliabilityConfig(**base)


class Harness:
    def __init__(self, cfg=None, *, cooldown_s=0.0, policy=None, resource_sampler=None):
        self.channel = InMemoryAlertChannel("memory")
        self.alerts = AlertManager(AlertConfig(cooldown_s=cooldown_s), [self.channel])
        self.engine = ReliabilityEngine(
            cfg or config(),
            alerts=self.alerts,
            restart_policy=policy,
            resource_sampler=resource_sampler,
        )

    def kinds(self, events=None):
        return [event.kind for event in (self.engine.events if events is None else events)]

    def alerts_of(self, alert_type):
        return [alert for alert in self.channel.alerts if alert.type == alert_type]

    def go_live(self, now=0.0, kbps=2000.0):
        self.engine.start(now)
        self.engine.on_bitrate(now, kbps)
        self.engine.tick(now + 1.0)
        assert self.engine.state == LIVE, self.engine.state


class StartupAndMonitoringTests(unittest.TestCase):
    def test_startup_requires_healthy_evidence_then_live_with_truthful_metrics(self):
        h = Harness()
        events = h.engine.start(0)
        self.assertEqual(h.engine.state, STARTING)
        self.assertIn("state_changed", h.kinds(events))
        # Before any measurement, all non-engine metrics are unavailable with a reason.
        snap = h.engine.snapshot(0)
        self.assertEqual(snap["metrics"]["incoming_bitrate_kbps"]["quality"], "unavailable")
        self.assertIsNone(snap["metrics"]["incoming_bitrate_kbps"]["value"])
        self.assertTrue(snap["metrics"]["server_cpu_percent"]["reason"])

        h.engine.on_bitrate(0, 1234.5)
        self.assertEqual(h.engine.state, STARTING)
        h.engine.tick(1.0)
        self.assertEqual(h.engine.state, LIVE)
        snap = h.engine.snapshot(1.0)
        self.assertEqual(snap["metrics"]["incoming_bitrate_kbps"]["quality"], "measured")
        self.assertEqual(snap["metrics"]["incoming_bitrate_kbps"]["value"], 1234.5)
        self.assertEqual(snap["metrics"]["stream_available"]["value"], True)
        self.assertEqual(snap["metrics"]["stream_available"]["quality"], "measured")
        self.assertEqual(snap["metrics"]["connection_duration_s"]["value"], 1.0)
        self.assertEqual(snap["metrics"]["reconnection_count"]["value"], 0.0)

    def test_invalid_timestamps_and_premature_calls_are_rejected(self):
        h = Harness()
        with self.assertRaises(ValueError):
            h.engine.tick(0)
        h.engine.start(10)
        with self.assertRaises(ValueError):
            h.engine.tick(9)
        with self.assertRaises(ValueError):
            h.engine.on_bitrate(10, -5)
        with self.assertRaises(ValueError):
            h.engine.start(10)
        with self.assertRaises(ValueError):
            h.engine.on_source_status(10, "unknown", True)
        h.engine.stop(10)
        self.assertEqual(h.engine.state, STOPPED)
        self.assertEqual(h.engine.snapshot(10)["metrics"]["stream_available"]["value"], False)

    def test_mediamtx_ffmpeg_and_resource_adapters_never_invent_values(self):
        h = Harness()
        h.engine.start(0)
        h.engine.on_mediamtx(
            0,
            metrics_text='paths_bytes_received{name="main",state="ready"} 1000\npaths_bytes_sent{name="main",state="ready"} 2000\n',
            paths_payload={"items": [{"name": "main", "ready": True, "bytesReceived": 1000, "bytesSent": 2000}]},
        )
        snap = h.engine.snapshot(0)
        self.assertEqual(snap["metrics"]["incoming_bitrate_kbps"]["quality"], "unavailable")
        self.assertIn("second sample", snap["metrics"]["incoming_bitrate_kbps"]["reason"])
        self.assertEqual(snap["metrics"]["outgoing_bitrate_kbps"]["quality"], "unavailable")

        # Second sample 2s later: 1000 bytes / 2s = 4 kbps.
        h.engine.on_mediamtx(
            2,
            metrics_text='paths_bytes_received{name="main",state="ready"} 2000\npaths_bytes_sent{name="main",state="ready"} 4000\n',
            paths_payload={"items": [{"name": "main", "ready": True}]},
            srtconns_payload={
                "items": [
                    {
                        "id": "c1",
                        "path": "main",
                        "state": "publish",
                        "packetsReceivedUnique": 90,
                        "packetsReceivedLoss": 10,
                        "msReceiveTsbPdDelay": 120,
                        "outboundFramesDiscarded": 4,
                    }
                ]
            },
        )
        snap = h.engine.snapshot(2)
        self.assertAlmostEqual(snap["metrics"]["incoming_bitrate_kbps"]["value"], 4.0)
        self.assertEqual(snap["metrics"]["outgoing_bitrate_kbps"]["value"], 8.0)
        self.assertAlmostEqual(snap["metrics"]["packet_loss_percent"]["value"], 10.0)
        self.assertEqual(snap["metrics"]["latency_ms"]["value"], 120.0)
        self.assertEqual(snap["metrics"]["dropped_frames"]["value"], 4.0)
        self.assertEqual(snap["metrics"]["jitter_ms"]["quality"], "unavailable")
        self.assertIn("jitter", snap["metrics"]["jitter_ms"]["reason"])

        h.engine.on_mediamtx_srtconns(3, {"items": []})
        snap = h.engine.snapshot(3)
        self.assertEqual(snap["metrics"]["packet_loss_percent"]["quality"], "unavailable")
        self.assertEqual(snap["metrics"]["latency_ms"]["quality"], "unavailable")

        h.engine.on_ffmpeg_progress(4, "fps=30.00\nbitrate=2500.0kbits/s\ndrop_frames=2\nprogress=continue\n")
        snap = h.engine.snapshot(4)
        self.assertEqual(snap["metrics"]["frame_rate"]["value"], 30.0)
        self.assertEqual(snap["metrics"]["dropped_frames"]["value"], 2.0)
        self.assertEqual(snap["metrics"]["incoming_bitrate_kbps"]["value"], 2500.0)

        h.engine.on_metrics(4, MetricsSnapshot())
        snap = h.engine.snapshot(4)
        # Empty snapshot does not erase existing measurements.
        self.assertEqual(snap["metrics"]["frame_rate"]["value"], 30.0)

        snapshot = MetricsSnapshot()
        snapshot.set("server_cpu_percent", 55.0, "estimated", source="model", timestamp=5)
        h.engine.on_metrics(5, snapshot)
        snap = h.engine.snapshot(5)
        self.assertEqual(snap["metrics"]["server_cpu_percent"]["quality"], "estimated")
        self.assertEqual(h.alerts_of("high_resource_usage"), [])

    def test_estimated_or_unavailable_metrics_never_trigger_alerts_or_state_changes(self):
        h = Harness(config(high_cpu_percent=50.0))
        h.go_live(0)
        snapshot = MetricsSnapshot()
        snapshot.set("server_cpu_percent", 99.0, "estimated", source="guess", timestamp=1)
        snapshot.mark_unavailable("server_memory_percent", "no counter", timestamp=1)
        h.engine.on_metrics(1, snapshot)
        for t in (1.5, 2.0, 2.5):
            h.engine.on_metrics(t, snapshot)
            h.engine.tick(t)
        self.assertEqual(h.alerts_of("high_resource_usage"), [])
        self.assertEqual(h.engine.state, LIVE)


class OutageAndRecoveryTests(unittest.TestCase):
    def test_sudden_network_interruption_detects_once_and_recovers(self):
        h = Harness()
        h.go_live(0)
        h.engine.on_source_status(1.0, "main", False)
        h.engine.tick(1.5)
        self.assertEqual(h.engine.state, LIVE)
        self.assertEqual(h.alerts_of("stream_disconnected"), [])

        events = h.engine.tick(2.0)
        self.assertEqual(h.engine.state, RECONNECTING)
        self.assertEqual(len(h.alerts_of("stream_disconnected")), 1)
        self.assertIn("alert", h.kinds(events))

        # Repeated ticks during the outage never duplicate the alert.
        h.engine.tick(2.4)
        h.engine.tick(2.6)
        self.assertEqual(len(h.alerts_of("stream_disconnected")), 1)

        h.engine.on_source_status(2.6, "main", True)
        h.engine.tick(3.0)
        self.assertEqual(h.engine.state, RECONNECTING)
        h.engine.tick(3.6)
        self.assertEqual(h.engine.state, LIVE)
        self.assertEqual(h.alerts_of("reconnected")[0].type, "reconnected")
        self.assertEqual(len(h.alerts_of("reconnected")), 1)
        self.assertEqual(len(h.alerts_of("stream_disconnected")), 1)
        snap = h.engine.snapshot(3.6)
        self.assertEqual(snap["reconnection_count"], 1)
        self.assertEqual(snap["metrics"]["reconnection_count"]["value"], 1.0)
        recovery_events = [e for e in h.engine.events if e.kind == "reconnected"]
        self.assertEqual(recovery_events[-1].data["previous_state"], RECONNECTING)

    def test_short_blip_below_threshold_does_not_change_state_or_alert(self):
        h = Harness()
        h.go_live(0)
        h.engine.on_source_status(1.0, "main", False)
        h.engine.on_source_status(1.5, "main", True)
        events = h.engine.tick(1.6)
        self.assertEqual(h.engine.state, LIVE)
        self.assertEqual(h.alerts_of("stream_disconnected"), [])
        self.assertFalse(any(e.kind in ("state_changed", "alert") for e in events))

    def test_watchdog_timeout_without_data_triggers_failure(self):
        h = Harness()
        h.engine.start(0)
        h.engine.on_bitrate(0, 2000)
        h.engine.tick(1)
        self.assertEqual(h.engine.state, LIVE)
        events = h.engine.tick(3.0)
        self.assertEqual(h.engine.state, LIVE)
        self.assertIn("watchdog_timeout", h.kinds(events))
        timeout = [e for e in events if e.kind == "watchdog_timeout"][0]
        self.assertEqual(timeout.data["source"], "main")
        self.assertEqual(timeout.data["timeout_s"], 3.0)
        h.engine.tick(4.0)
        self.assertEqual(h.engine.state, RECONNECTING)
        self.assertEqual(len(h.alerts_of("stream_disconnected")), 1)

    def test_repeated_reconnects_increment_count_and_alert_each_outage(self):
        h = Harness(cooldown_s=0.0, cfg=config(brb_delay_s=10.0, failover_delay_s=10.0, failover_enabled=False))
        h.go_live(0)
        now = 1.0
        for cycle in range(1, 4):
            h.engine.on_source_status(now, "main", False)
            h.engine.tick(now + 1.0)
            self.assertEqual(h.engine.state, RECONNECTING)
            h.engine.on_source_status(now + 1.2, "main", True)
            h.engine.tick(now + 2.2)
            self.assertEqual(h.engine.state, LIVE)
            snap = h.engine.snapshot(now + 2.2)
            self.assertEqual(snap["reconnection_count"], cycle)
            now += 3.0
        self.assertEqual(len(h.alerts_of("stream_disconnected")), 3)
        self.assertEqual(len(h.alerts_of("reconnected")), 3)


class BitrateTests(unittest.TestCase):
    def test_unstable_bitrate_debounces_low_state_with_hysteresis(self):
        h = Harness()
        h.go_live(0)
        h.engine.on_bitrate(2.0, 800.0)
        events = h.engine.tick(2.5)
        self.assertEqual(h.engine.state, LIVE)
        self.assertEqual(h.alerts_of("low_bitrate"), [])
        h.engine.tick(3.0)
        self.assertEqual(h.engine.state, DEGRADED)
        self.assertEqual(len(h.alerts_of("low_bitrate")), 1)
        self.assertEqual(h.alerts_of("low_bitrate")[0].metrics["quality"], "measured")

        # Still above the alert threshold but below recovery threshold + hysteresis.
        h.engine.on_bitrate(3.5, 1100.0)
        h.engine.tick(4.5)
        self.assertEqual(h.engine.state, DEGRADED)
        self.assertEqual(len(h.alerts_of("low_bitrate")), 1)

        h.engine.on_bitrate(5.0, 1250.0)
        h.engine.tick(5.5)
        self.assertEqual(h.engine.state, DEGRADED)
        h.engine.tick(6.0)
        self.assertEqual(h.engine.state, LIVE)
        self.assertEqual(len(h.alerts_of("low_bitrate")), 1)

    def test_estimated_low_bitrate_never_degrades_stream(self):
        h = Harness()
        h.go_live(0)
        snapshot = MetricsSnapshot()
        snapshot.set("incoming_bitrate_kbps", 10.0, "estimated", source="guess", timestamp=1)
        h.engine.on_metrics(1, snapshot)
        for t in (1.5, 2.0, 2.5):
            h.engine.on_metrics(t, snapshot)
            h.engine.tick(t)
        self.assertEqual(h.engine.state, LIVE)
        self.assertEqual(h.alerts_of("low_bitrate"), [])


class FailoverAndFallbackTests(unittest.TestCase):
    def test_ingest_source_failover_then_failback_is_not_bonding(self):
        h = Harness(config(failover_enabled=True, failover_delay_s=2.0, failback_delay_s=2.0, no_data_timeout_s=10.0))
        h.engine.start(0)
        h.engine.on_source_status(0, "backup", True)
        h.engine.on_bitrate(0, 2000)
        h.engine.tick(1.0)
        self.assertEqual(h.engine.state, LIVE)

        h.engine.on_source_status(1.5, "main", False)
        h.engine.on_source_status(2.0, "backup", True)
        h.engine.tick(2.5)
        self.assertEqual(h.engine.state, RECONNECTING)
        self.assertEqual(len(h.alerts_of("stream_disconnected")), 1)

        events = h.engine.tick(3.5)
        self.assertEqual(h.engine.state, FAILOVER)
        self.assertEqual(h.engine.active_source, "backup")
        failovers = [e for e in events if e.kind == "failover"]
        self.assertEqual(len(failovers), 1)
        self.assertEqual(failovers[0].data["mode"], "source_failover")
        self.assertEqual(failovers[0].data["from_source"], "main")
        self.assertEqual(failovers[0].data["to_source"], "backup")
        self.assertEqual(len(h.alerts_of("reconnected")), 1)
        snap = h.engine.snapshot(3.5)
        self.assertEqual(snap["state"], FAILOVER)
        self.assertEqual(snap["active_source"], "backup")

        # Primary returns; failback waits for the failback delay.
        h.engine.on_source_status(4.0, "main", True)
        h.engine.tick(5.5)
        self.assertEqual(h.engine.state, FAILOVER)
        h.engine.tick(6.0)
        self.assertEqual(h.engine.state, LIVE)
        self.assertEqual(h.engine.active_source, "main")
        failbacks = [e for e in h.engine.events if e.kind == "failback"]
        self.assertEqual(len(failbacks), 1)
        self.assertEqual(failbacks[0].data["from_source"], "backup")
        self.assertEqual(failbacks[0].data["to_source"], "main")

    def test_no_failover_to_stale_or_unavailable_backup_then_brb_with_backup_video(self):
        h = Harness(config(failover_enabled=True, brb_delay_s=3.0, fallback_video="C:/streamkit/brb.mp4"))
        h.engine.start(0)
        h.engine.on_source_status(0, "backup", True)
        h.engine.on_bitrate(0, 2000)
        h.engine.tick(1.0)
        self.assertEqual(h.engine.state, LIVE)

        h.engine.on_source_status(1.2, "main", False)
        # Backup was last seen at t=0 and goes stale by t=3.0 (no_data_timeout 3).
        h.engine.tick(3.3)
        self.assertEqual(h.engine.state, RECONNECTING)
        h.engine.tick(4.3)
        self.assertEqual(h.engine.state, BRB)
        self.assertEqual(h.engine.active_source, "main")
        snap = h.engine.snapshot(4.3)
        self.assertEqual(snap["fallback_plan"]["type"], "backup_video")
        self.assertEqual(snap["fallback_plan"]["active"], True)
        self.assertEqual(snap["fallback_plan"]["video_path"], "C:/streamkit/brb.mp4")
        self.assertEqual(snap["applied_scene"], "BRB")
        self.assertEqual([e for e in h.engine.events if e.kind == "failover"], [])

    def test_backup_video_plan_without_failover_uses_brb_scene(self):
        h = Harness(config(failover_enabled=False, brb_delay_s=2.0))
        h.go_live(0)
        h.engine.on_source_status(1.0, "main", False)
        h.engine.tick(2.0)
        h.engine.tick(3.0)
        self.assertEqual(h.engine.state, BRB)
        snap = h.engine.snapshot(3.0)
        self.assertEqual(snap["fallback_plan"]["type"], "brb_scene")
        self.assertIsNone(snap["fallback_plan"]["video_path"])


class SceneControlTests(unittest.TestCase):
    def test_scene_switching_respects_min_interval_and_uses_obs_payload(self):
        h = Harness(
            config(
                min_scene_interval_s=5.0,
                failure_threshold_s=0.1,
                failover_delay_s=0.1,
                brb_delay_s=10.0,
                recovery_delay_s=0.0,
                failover_enabled=False,
                no_data_timeout_s=20.0,
            )
        )
        events = h.engine.start(0)
        scene_events = [e for e in events if e.kind == "scene_changed"]
        self.assertEqual(len(scene_events), 1)
        self.assertEqual(scene_events[0].data["scene"], "Starting Soon")
        request = scene_events[0].data["request"]
        self.assertEqual(request["op"], 6)
        self.assertEqual(request["d"]["requestType"], "SetCurrentProgramScene")
        self.assertEqual(request["d"]["requestData"], {"sceneName": "Starting Soon"})

        h.engine.on_bitrate(0.2, 2000)
        self.assertEqual(h.engine.state, LIVE)
        # Scene change is queued, not sent while inside the dwell window.
        h.engine.tick(1.0)
        h.engine.tick(4.9)
        snap = h.engine.snapshot(4.9)
        self.assertEqual(snap["desired_scene"], "Ingest")
        self.assertEqual(snap["applied_scene"], "Starting Soon")
        self.assertEqual(len([e for e in h.engine.events if e.kind == "scene_changed"]), 1)

        h.engine.tick(5.2)
        scene_events = [e for e in h.engine.events if e.kind == "scene_changed"]
        self.assertEqual(len(scene_events), 2)
        self.assertEqual(scene_events[1].data["scene"], "Ingest")
        request_ids = [e.data["request"]["d"]["requestId"] for e in scene_events]
        self.assertEqual(len(set(request_ids)), 2)

        h.engine.on_source_status(5.3, "main", False)
        h.engine.tick(5.4)
        self.assertEqual(h.engine.state, RECONNECTING)
        h.engine.tick(5.5)
        h.engine.tick(10.1)
        self.assertEqual(len([e for e in h.engine.events if e.kind == "scene_changed"]), 2)
        h.engine.tick(10.3)
        scene_events = [e for e in h.engine.events if e.kind == "scene_changed"]
        self.assertEqual(len(scene_events), 3)
        self.assertEqual(scene_events[2].data["scene"], "Ingest Offline")
        self.assertTrue(all(
            b.timestamp - a.timestamp >= 5.0 for a, b in zip(scene_events, scene_events[1:])
        ))

    def test_manual_scene_and_source_override_then_resume_auto(self):
        h = Harness(config(failover_enabled=True, failover_delay_s=2.0))
        h.engine.start(0)
        h.engine.on_source_status(0, "backup", True)
        h.engine.on_bitrate(0, 2000)
        h.engine.tick(1.0)
        self.assertEqual(h.engine.state, LIVE)

        events = h.engine.manual_override(2.0, scene="Interview", source="backup")
        self.assertEqual(h.engine.state, FAILOVER)
        self.assertEqual(h.engine.active_source, "backup")
        self.assertTrue(any(e.kind == "manual_override_cleared" for e in h.engine.resume_auto(2.1)))
        self.assertEqual(h.engine.snapshot(2.1)["manual_override"], {"scene": None, "source": None})

        # After clearing the source override, failover logic sees no outage so the
        # engine stays on the backup source until a state transition/failback.
        h.engine.manual_override(4.0, scene="Starting Soon")
        snap = h.engine.snapshot(4.0)
        self.assertEqual(snap["manual_override"]["scene"], "Starting Soon")
        h.engine.resume_auto(4.1)
        with self.assertRaises(ValueError):
            h.engine.manual_override(4.2)

    def test_scene_not_sent_while_obs_is_unavailable(self):
        h = Harness(config(min_scene_interval_s=0.1))
        h.go_live(0)
        scene_count = len([e for e in h.engine.events if e.kind == "scene_changed"])
        self.assertEqual(h.engine.snapshot(1.0)["applied_scene"], "Ingest")

        h.engine.on_obs_status(1.1, False)
        self.assertEqual(h.engine.snapshot(1.1)["obs_available"], False)
        h.engine.on_source_status(1.2, "main", False)
        h.engine.tick(2.2)
        self.assertEqual(h.engine.state, RECONNECTING)
        self.assertEqual(len([e for e in h.engine.events if e.kind == "scene_changed"]), scene_count)
        self.assertEqual(h.engine.snapshot(2.2)["applied_scene"], "Ingest")

        events = h.engine.on_obs_status(2.3, True)
        scene_events = [e for e in events if e.kind == "scene_changed"]
        h.engine.tick(2.4)
        self.assertEqual(len(scene_events), 1)
        self.assertEqual(scene_events[0].data["scene"], "Ingest Offline")


class ServiceAndResourceTests(unittest.TestCase):
    def test_obs_unavailable_alerts_once_and_respects_restart_policy(self):
        policy = RestartPolicy(initial_delay_s=1.0, max_delay_s=10.0, multiplier=2.0, max_attempts=3, reset_after_s=60.0)
        h = Harness(config(), policy=policy)
        h.go_live(0)
        h.engine.on_bitrate(2.0, 2000)
        h.engine.on_obs_status(2.0, False)
        h.engine.tick(2.5)
        self.assertEqual(h.alerts_of("service_unavailable"), [])
        events = h.engine.tick(3.0)
        self.assertEqual(len(h.alerts_of("service_unavailable")), 1)
        self.assertEqual(h.alerts_of("service_unavailable")[0].metrics["service"], "obs")
        decisions = [e for e in events if e.kind == "restart_decision"]
        self.assertEqual(decisions[-1].data["decision"]["action"], "restart")
        self.assertEqual(decisions[-1].data["decision"]["attempt"], 1)
        self.assertEqual(decisions[-1].data["decision"]["delay_s"], 1.0)

        h.engine.tick(4.0)
        self.assertEqual(len(h.alerts_of("service_unavailable")), 1)

        second = h.engine.report_restart_failed(5.0, "obs")
        self.assertEqual((second.action, second.attempt, second.delay_s), ("restart", 2, 2.0))
        third = h.engine.report_restart_failed(6.0, "obs")
        self.assertEqual((third.action, third.attempt, third.delay_s), ("restart", 3, 4.0))
        gave_up = h.engine.report_restart_failed(7.0, "obs")
        self.assertEqual(gave_up.action, "give_up")
        self.assertEqual(gave_up.reason, "max_attempts_reached")
        self.assertEqual(third.service, "obs")
        with self.assertRaises(ValueError):
            h.engine.report_restart_failed(8.0, "unknown")

        # Recovery resets the tracker only after the reset window.
        h.engine.on_obs_status(10.0, True)
        h.engine.tick(20.0)
        h.engine.on_obs_status(20.0, False)
        events = h.engine.tick(21.0)
        decisions = [e for e in events if e.kind == "restart_decision"]
        self.assertEqual(decisions[-1].data["decision"]["attempt"], 3)
        self.assertEqual(len(h.alerts_of("service_unavailable")), 2)

        # Without a policy, no restart decision is made.
        plain = Harness(config())
        plain.go_live(0)
        plain.engine.on_bitrate(2.0, 2000)
        plain.engine.on_obs_status(2.0, False)
        events = plain.engine.tick(3.0)
        self.assertFalse(any(e.kind == "restart_decision" for e in events))

    def test_restart_tracker_backoff_and_reset(self):
        tracker = RestartTracker("obs", RestartPolicy(initial_delay_s=2, max_delay_s=6, multiplier=2, max_attempts=3, reset_after_s=5))
        self.assertEqual(tracker.on_failure(0).delay_s, 2)
        self.assertEqual(tracker.on_failure(1).delay_s, 4)
        self.assertEqual(tracker.on_failure(2).delay_s, 6)
        self.assertEqual(tracker.on_failure(3).action, "give_up")
        tracker.on_healthy(10)
        self.assertFalse(tracker.tick(14))
        self.assertEqual(tracker.attempts, 3)
        self.assertTrue(tracker.tick(15))
        self.assertEqual(tracker.attempts, 0)
        with self.assertRaises(ValueError):
            tracker.on_failure(14)
        with self.assertRaises(ValueError):
            RestartPolicy(initial_delay_s=5, max_delay_s=1)
        with self.assertRaises(ValueError):
            RestartPolicy(max_attempts=0)
        with self.assertRaises(ValueError):
            RestartPolicy(multiplier=0.5)
        with self.assertRaises(ValueError):
            RestartPolicy(initial_delay_s=1).delay_for(0)

    def test_high_cpu_and_memory_alerts_require_measured_values_and_debounce(self):
        h = Harness(config())
        h.go_live(0)

        def feed(now, cpu=None, memory=None):
            snap = MetricsSnapshot()
            if cpu is not None:
                snap.set_measured("server_cpu_percent", cpu, source="fake", timestamp=now)
            if memory is not None:
                snap.set_measured("server_memory_percent", memory, source="fake", timestamp=now)
            h.engine.on_metrics(now, snap)

        feed(1.0, cpu=95.0, memory=50.0)
        h.engine.tick(1.5)
        self.assertEqual(h.alerts_of("high_resource_usage"), [])
        h.engine.tick(2.0)
        alerts = h.alerts_of("high_resource_usage")
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].metrics["metric"], "server_cpu_percent")
        self.assertEqual(alerts[0].metrics["quality"], "measured")
        feed(2.1, cpu=95.0, memory=50.0)
        h.engine.tick(3.0)
        self.assertEqual(len(h.alerts_of("high_resource_usage")), 1)

        feed(3.1, cpu=40.0, memory=50.0)
        h.engine.tick(3.2)
        feed(4.0, cpu=40.0, memory=96.0)
        h.engine.tick(5.0)
        alerts = h.alerts_of("high_resource_usage")
        self.assertEqual(len(alerts), 2)
        self.assertEqual(alerts[1].metrics["metric"], "server_memory_percent")

        # Stale high sample must not keep alerting.
        feed(6.0, cpu=95.0, memory=40.0)
        h.engine.tick(7.0)
        self.assertEqual(len(h.alerts_of("high_resource_usage")), 3)
        h.engine.tick(9.5)
        self.assertEqual(len(h.alerts_of("high_resource_usage")), 3)


class RestartRecoveryTests(unittest.TestCase):
    def test_saved_live_state_restores_reconnecting_and_recovers_safely(self):
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "state.json"
            cfg = config(failover_enabled=False, brb_delay_s=30.0)
            base = 1_700_000_000.0
            first = Harness(cfg, cooldown_s=30.0)
            first.engine = ReliabilityEngine(
                cfg, alerts=first.alerts, state_path=state_path
            )
            first.engine.start(base)
            first.engine.on_bitrate(base, 2000)
            first.engine.tick(base + 1.0)
            self.assertEqual(first.engine.state, LIVE)
            first.engine.on_source_status(base + 1.0, "main", False)
            first.engine.tick(base + 2.0)
            self.assertEqual(first.engine.state, RECONNECTING)
            self.assertEqual(len(first.alerts_of("stream_disconnected")), 1)
            saved = first.engine.export_state()
            self.assertEqual(saved["state"], RECONNECTING)

            second = Harness(cfg, cooldown_s=30.0)
            second.engine.load_state(state_path)
            self.assertEqual(second.engine.state, RECONNECTING)
            self.assertEqual(second.engine.active_source, "main")
            self.assertEqual(second.alerts_of("stream_disconnected"), [], "restore emits no alerts")
            self.assertEqual(second.engine.snapshot(base + 2.0)["reconnection_count"], 0)

            # Cooldown survives restart: ticking during the outage does not re-alert.
            second.alerts.restore_state(second.engine.export_state()["alerts"])
            second.engine.tick(base + 3.0)
            self.assertEqual(second.alerts_of("stream_disconnected"), [])

            second.engine.on_source_status(base + 4.0, "main", True)
            second.engine.tick(base + 4.5)
            self.assertEqual(second.engine.state, RECONNECTING)
            second.engine.tick(base + 5.0)
            self.assertEqual(second.engine.state, LIVE)
            self.assertEqual(len(second.alerts_of("reconnected")), 1)
            self.assertEqual(second.engine.snapshot(base + 5.0)["reconnection_count"], 1)

    def test_restoring_live_state_never_assumes_connection_is_still_healthy(self):
        cfg = config(failover_enabled=False, brb_delay_s=30.0)
        base = 2_000_000.0
        first = Harness(cfg)
        first.engine.start(base)
        first.engine.on_bitrate(base, 2000)
        first.engine.tick(base + 1.0)
        self.assertEqual(first.engine.state, LIVE)
        state = first.engine.export_state()

        second = Harness(cfg)
        second.engine.restore_state(state)
        self.assertEqual(second.engine.state, RECONNECTING)
        self.assertEqual(second.engine.events, [])
        self.assertEqual(second.alerts_of("stream_disconnected"), [])
        self.assertEqual(second.engine.snapshot(base + 1.0)["state"], RECONNECTING)

        # Without fresh evidence the disconnect is confirmed once.
        second.engine.tick(base + 2.0)
        self.assertEqual(len(second.alerts_of("stream_disconnected")), 1)
        second.engine.tick(base + 3.0)
        self.assertEqual(len(second.alerts_of("stream_disconnected")), 1)

    def test_invalid_configuration_and_state_are_rejected(self):
        with self.assertRaises(ValueError):
            ReliabilityConfig(primary_source=" ")
        with self.assertRaises(ValueError):
            ReliabilityConfig(primary_source="main", backup_sources=("main",))
        with self.assertRaises(ValueError):
            ReliabilityConfig(backup_sources=("backup", "backup"))
        with self.assertRaises(ValueError):
            ReliabilityConfig(backup_sources="backup")
        with self.assertRaises(ValueError):
            ReliabilityConfig(failure_threshold_s=5, failover_delay_s=1)
        with self.assertRaises(ValueError):
            ReliabilityConfig(failure_threshold_s=5, brb_delay_s=1)
        with self.assertRaises(ValueError):
            ReliabilityConfig(low_bitrate_kbps=0)
        with self.assertRaises(ValueError):
            ReliabilityConfig(high_cpu_percent=120)
        with self.assertRaises(ValueError):
            ReliabilityConfig(failover_enabled="yes")
        with self.assertRaises(ValueError):
            ReliabilityConfig(scene_map={"unknown": "Scene"})
        with self.assertRaises(ValueError):
            ReliabilityConfig.from_dict({"unknown_key": 1})
        with self.assertRaises(ValueError):
            ReliabilityConfig.from_dict({"backup_sources": "backup"})
        config().to_dict()

        h = Harness()
        for bad in (
            {"version": 2},
            {"version": 1, "state": "live", "active_source": "main", "reconnection_count": 0},
            {
                "version": 1,
                "state": "wrong",
                "active_source": "main",
                "reconnection_count": 0,
                "sources": {},
                "metrics": {},
                "alerts": {"version": 1, "last_emitted": []},
            },
            {
                "version": 1,
                "state": "stopped",
                "active_source": "missing",
                "reconnection_count": 0,
                "sources": {"main": {}, "backup": {}},
                "metrics": {},
                "alerts": {"version": 1, "last_emitted": []},
            },
            {
                "version": 1,
                "state": "stopped",
                "active_source": "main",
                "reconnection_count": -1,
                "sources": {"main": {}, "backup": {}},
                "metrics": {},
                "alerts": {"version": 1, "last_emitted": []},
            },
        ):
            with self.assertRaises(ValueError):
                h.engine.restore_state(bad)
        self.assertEqual(h.engine.state, STOPPED)

    def test_corrupt_state_file_and_missing_path_raise(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            path.write_text("{broken", encoding="utf-8")
            h = Harness()
            with self.assertRaises(ValueError):
                h.engine.load_state(path)
            h = Harness()
            with self.assertRaises(ValueError):
                h.engine.load_state(Path(td) / "missing.json")
            with self.assertRaises(ValueError):
                h.engine.export_state()


class SimultaneousFailureTests(unittest.TestCase):
    def test_source_obs_and_service_failures_together_emit_one_alert_each(self):
        policy = RestartPolicy(initial_delay_s=1, max_delay_s=4, multiplier=2, max_attempts=2, reset_after_s=60)
        h = Harness(config(brb_delay_s=3.0, failover_enabled=False, failover_delay_s=2.0), policy=policy)
        h.engine.start(0)
        h.engine.on_source_status(0, "backup", True)
        h.engine.on_bitrate(0, 2000)
        h.engine.tick(1.0)
        self.assertEqual(h.engine.state, LIVE)

        # Everything fails at the same moment.
        h.engine.on_source_status(1.5, "main", False)
        h.engine.on_source_status(1.5, "backup", False)
        h.engine.on_obs_status(1.5, False)
        h.engine.on_service_status(1.5, "mediamtx", False)
        h.engine.tick(2.0)
        self.assertEqual(h.engine.state, LIVE)
        h.engine.tick(2.5)
        self.assertEqual(h.engine.state, RECONNECTING)
        self.assertEqual(h.engine.snapshot(2.5)["obs_available"], False)
        self.assertEqual(len(h.alerts_of("stream_disconnected")), 1)
        self.assertEqual(len(h.alerts_of("service_unavailable")), 2)
        services = sorted(alert.metrics["service"] for alert in h.alerts_of("service_unavailable"))
        self.assertEqual(services, ["mediamtx", "obs"])

        for t in (2.6, 3.0, 3.5):
            h.engine.tick(t)
        self.assertEqual(h.engine.state, RECONNECTING)
        h.engine.tick(5.0)
        self.assertEqual(h.engine.state, BRB)
        h.engine.tick(6.0)
        self.assertEqual(len(h.alerts_of("stream_disconnected")), 1)
        self.assertEqual(len(h.alerts_of("service_unavailable")), 2)
        # No scene request was emitted while OBS was unavailable.
        self.assertTrue(all(e.data.get("scene") is None for e in h.engine.events if e.kind == "scene_changed" and e.timestamp >= 1.5))

        # OBS comes back; queued BRB scene is eventually applied.
        h.engine.on_obs_status(7.0, True)
        h.engine.tick(7.1)
        self.assertEqual(h.engine.snapshot(7.1)["applied_scene"], "BRB")


if __name__ == "__main__":
    unittest.main()
