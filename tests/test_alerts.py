import json
import tempfile
import unittest
from pathlib import Path

from streamkit.alerts import (
    ALERT_TYPES,
    Alert,
    AlertChannel,
    AlertConfig,
    AlertManager,
    AlertStore,
    AlertStoreError,
    CallbackAlertChannel,
    DashboardAlertChannel,
    InMemoryAlertChannel,
)


def make_alert(alert_id="a1", alert_type="stream_disconnected", timestamp=100.0, **kwargs):
    return Alert(
        id=alert_id,
        type=alert_type,
        severity=kwargs.pop("severity", "critical"),
        message=kwargs.pop("message", "stream lost"),
        timestamp=timestamp,
        **kwargs,
    )


class AlertModelTests(unittest.TestCase):
    def test_supported_alert_types_cover_requirements(self):
        self.assertEqual(
            set(ALERT_TYPES),
            {
                "stream_disconnected",
                "low_bitrate",
                "reconnected",
                "high_resource_usage",
                "service_unavailable",
            },
        )
        for alert_type in ALERT_TYPES:
            alert = make_alert(alert_type=alert_type)
            self.assertEqual(Alert.from_dict(alert.to_dict()).to_dict(), alert.to_dict())

    def test_invalid_alert_and_config_values_are_rejected(self):
        with self.assertRaises(ValueError):
            make_alert(alert_type="unknown")
        with self.assertRaises(ValueError):
            make_alert(severity="fatal")
        with self.assertRaises(ValueError):
            make_alert(message="  ")
        with self.assertRaises(ValueError):
            make_alert(metrics={"bad": float("nan")})
        with self.assertRaises(ValueError):
            AlertConfig(cooldown_s=-1)
        with self.assertRaises(ValueError):
            AlertConfig(cooldowns={"unknown": 5})
        with self.assertRaises(ValueError):
            AlertConfig(cooldowns={"low_bitrate": -1})
        config = AlertConfig(cooldown_s=30, cooldowns={"low_bitrate": 5})
        self.assertEqual(config.cooldown_for("low_bitrate"), 5)
        self.assertEqual(config.cooldown_for("reconnected"), 30)
        with self.assertRaises(ValueError):
            config.cooldown_for("unknown")


class AlertManagerTests(unittest.TestCase):
    def test_emit_delivers_to_all_channels_and_suppresses_duplicates(self):
        memory = InMemoryAlertChannel("memory")
        called = []
        callback = CallbackAlertChannel("callback", called.append)
        manager = AlertManager(AlertConfig(cooldown_s=30), [memory, callback])

        first = manager.emit(100, "stream_disconnected", "lost", source="main")
        self.assertFalse(first.suppressed)
        self.assertEqual(first.delivered_to, ("memory", "callback"))
        self.assertEqual(len(memory.alerts), 1)
        self.assertEqual(len(called), 1)

        duplicate = manager.emit(110, "stream_disconnected", "lost again", source="main")
        self.assertTrue(duplicate.suppressed)
        self.assertIn("cooldown", duplicate.reason)
        self.assertEqual(len(memory.alerts), 1)

        # A different dedupe key is independent.
        other = manager.emit(110, "stream_disconnected", "lost", source="main", dedupe_key="backup")
        self.assertFalse(other.suppressed)
        self.assertEqual(len(memory.alerts), 2)

        # Once the cooldown expires the same event is delivered again.
        later = manager.emit(131, "stream_disconnected", "lost", source="main")
        self.assertFalse(later.suppressed)
        self.assertEqual(len(memory.alerts), 3)

    def test_per_type_cooldown_and_all_alert_types(self):
        memory = InMemoryAlertChannel("memory")
        manager = AlertManager(AlertConfig(cooldown_s=60, cooldowns={"reconnected": 1}), [memory])
        for alert_type in ALERT_TYPES:
            delivery = manager.emit(10, alert_type, f"{alert_type} happened")
            self.assertFalse(delivery.suppressed)
            self.assertEqual(delivery.alert.severity in ("info", "warning", "critical"), True)
        again = manager.emit(12, "reconnected", "reconnected again")
        self.assertFalse(again.suppressed)
        blocked = manager.emit(12, "low_bitrate", "still low")
        self.assertTrue(blocked.suppressed)

    def test_channel_errors_are_isolated_and_names_are_unique(self):
        class Broken(AlertChannel):
            name = "broken"

            def send(self, alert):
                raise RuntimeError("integration down")

        memory = InMemoryAlertChannel("memory")
        manager = AlertManager(AlertConfig(cooldown_s=0), [Broken(), memory])
        delivery = manager.emit(1, "service_unavailable", "obs down", source="obs")
        self.assertFalse(delivery.suppressed)
        self.assertEqual(delivery.delivered_to, ("memory",))
        self.assertIn("broken", delivery.errors)
        self.assertIn("integration down", delivery.errors["broken"])
        self.assertEqual(len(memory.alerts), 1)
        with self.assertRaises(ValueError):
            manager.register_channel(InMemoryAlertChannel("memory"))
        with self.assertRaises(ValueError):
            AlertManager(max_history=0)

    def test_state_export_and_restore_preserve_cooldowns(self):
        channel = InMemoryAlertChannel("memory")
        manager = AlertManager(AlertConfig(cooldown_s=30), [channel])
        manager.emit(100, "low_bitrate", "low", source="main")
        state = manager.export_state()

        restored_channel = InMemoryAlertChannel("memory")
        restored = AlertManager(AlertConfig(cooldown_s=30), [restored_channel])
        restored.restore_state(state)
        suppressed = restored.emit(110, "low_bitrate", "low", source="main")
        self.assertTrue(suppressed.suppressed)
        allowed = restored.emit(131, "low_bitrate", "low", source="main")
        self.assertFalse(allowed.suppressed)
        self.assertEqual(len(restored_channel.alerts), 1)
        with self.assertRaises(ValueError):
            restored.restore_state({"version": 2})
        with self.assertRaises(ValueError):
            restored.restore_state({"version": 1, "last_emitted": [{"type": "bad", "key": "", "timestamp": 1}]})


class AlertStoreTests(unittest.TestCase):
    def test_dashboard_channel_persists_and_acknowledges(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "alerts.json"
            store = AlertStore(path, max_alerts=3)
            channel = DashboardAlertChannel(store)
            manager = AlertManager(AlertConfig(cooldown_s=0), [channel])
            manager.emit(1, "stream_disconnected", "lost", source="main")
            manager.emit(2, "low_bitrate", "low", source="main")
            manager.emit(3, "reconnected", "back", source="main")
            self.assertEqual(store.unread_count(), 3)
            records = store.list()
            self.assertEqual([r["type"] for r in records], ["reconnected", "low_bitrate", "stream_disconnected"])
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["version"], 1)
            self.assertEqual(len(payload["alerts"]), 3)

            first_id = records[0]["id"]
            acked = store.acknowledge(first_id)
            self.assertTrue(acked["acknowledged"])
            self.assertIsNotNone(acked["acknowledged_at"])
            self.assertEqual(store.unread_count(), 2)
            self.assertEqual(len(store.list(unread_only=True)), 2)
            self.assertIsNone(store.acknowledge("missing"))

            reloaded = AlertStore(path, max_alerts=3)
            self.assertEqual(reloaded.unread_count(), 2)
            changed = reloaded.acknowledge_all()
            self.assertEqual(changed, 2)
            self.assertEqual(reloaded.unread_count(), 0)
            self.assertEqual(reloaded.acknowledge_all(), 0)

            store = AlertStore(path, max_alerts=3)
            manager = AlertManager(AlertConfig(cooldown_s=0), [DashboardAlertChannel(store)])
            manager.emit(4, "service_unavailable", "obs down")
            self.assertEqual(AlertStore(path, max_alerts=3).unread_count(), 1)
            with self.assertRaises(ValueError):
                AlertStore(path, max_alerts=3).list(limit=0)
            with self.assertRaises(ValueError):
                AlertStore(path, max_alerts=0)
            with self.assertRaises(ValueError):
                AlertStore(path).acknowledge(" ")

    def test_corrupt_store_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "alerts.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(AlertStoreError):
                AlertStore(path)
            path.write_text('{"version": 1, "alerts": [{"id": "x"}]}', encoding="utf-8")
            with self.assertRaises(AlertStoreError):
                AlertStore(path)


if __name__ == "__main__":
    unittest.main()
