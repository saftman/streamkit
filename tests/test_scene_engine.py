import json
import tempfile
import unittest
from pathlib import Path

from streamkit.scene_engine import (
    DEFAULT_SCENE_MAP,
    SceneSwitcher,
    SceneSwitcherConfig,
    load_scene_config,
)


def short_config(**overrides):
    values = dict(
        low_bitrate_kbps=1000.0,
        hysteresis_kbps=150.0,
        low_bitrate_delay_s=2.0,
        low_bitrate_recover_delay_s=2.0,
        no_data_timeout_s=3.0,
        connection_lost_delay_s=1.0,
        reconnecting_delay_s=3.0,
        brb_delay_s=6.0,
        recovery_delay_s=2.0,
        starting_soon_min_s=0.0,
    )
    values.update(overrides)
    return SceneSwitcherConfig(**values)


def live_switcher(**overrides):
    switcher = SceneSwitcher(short_config(**overrides))
    switcher.start(0.0)
    switcher.on_bitrate(1.0, 2000.0)
    assert switcher.state == "live"
    return switcher


class TestSceneSwitcherConfig(unittest.TestCase):
    def test_defaults_and_partial_scene_map(self):
        config = SceneSwitcherConfig(scene_map={"live": "On Air"})
        self.assertEqual(config.scene_map["live"], "On Air")
        self.assertEqual(config.scene_map["brb"], DEFAULT_SCENE_MAP["brb"])
        self.assertEqual(config.recovery_bitrate_kbps, 1150.0)

    def test_roundtrip_and_load(self):
        config = SceneSwitcherConfig(
            scene_map={"live": "On Air"},
            low_bitrate_kbps=800,
            low_bitrate_delay_s=4,
            brb_delay_s=20,
            reconnecting_delay_s=5,
        )
        self.assertEqual(SceneSwitcherConfig.from_dict(config.to_dict()).to_dict(), config.to_dict())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scenes.json"
            path.write_text(json.dumps(config.to_dict()), encoding="utf-8")
            loaded = load_scene_config(path)
            self.assertEqual(loaded.to_dict(), config.to_dict())

    def test_bad_configs(self):
        bad_values = [
            {"scene_map": {"unknown": "Scene"}},
            {"scene_map": {"live": "   "}},
            {"scene_map": []},
            {"low_bitrate_kbps": 0},
            {"low_bitrate_kbps": float("nan")},
            {"low_bitrate_kbps": True},
            {"hysteresis_kbps": -1},
            {"low_bitrate_delay_s": -1},
            {"no_data_timeout_s": 0},
            {"connection_lost_delay_s": 5, "reconnecting_delay_s": 4},
            {"reconnecting_delay_s": 7, "brb_delay_s": 6},
            {"starting_soon_min_s": -2},
        ]
        for kwargs in bad_values:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    SceneSwitcherConfig(**kwargs)

    def test_bad_files_and_unknown_keys(self):
        with self.assertRaises(ValueError):
            SceneSwitcherConfig.from_dict({"low_bitrate_kbps": 800, "extra": 1})
        with self.assertRaises(ValueError):
            SceneSwitcherConfig.from_dict([])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_scene_config(path)
            with self.assertRaises(ValueError):
                load_scene_config(Path(tmp) / "missing.json")


class TestSceneSwitcher(unittest.TestCase):
    def test_starting_soon_to_live_on_first_real_bitrate(self):
        switcher = SceneSwitcher(short_config())
        with self.assertRaises(ValueError):
            switcher.tick(0.0)
        started = switcher.start(0.0)
        self.assertEqual(started.to_state, "starting_soon")
        self.assertEqual(started.to_scene, "Starting Soon")
        self.assertEqual(started.reason, "stream_started")
        self.assertEqual(switcher.last_kbps, None)
        self.assertIsNone(switcher.on_connection(0.2, True))
        self.assertEqual(switcher.state, "starting_soon")
        went_live = switcher.on_bitrate(1.0, 2000.0)
        self.assertIsNotNone(went_live)
        self.assertEqual((went_live.from_state, went_live.to_state), ("starting_soon", "live"))
        self.assertEqual(went_live.to_scene, "Ingest")
        self.assertEqual(went_live.obs_request(), {
            "op": 6,
            "d": {
                "requestType": "SetCurrentProgramScene",
                "requestId": "streamkit-scene",
                "requestData": {"sceneName": "Ingest"},
            },
        })

    def test_starting_soon_min_delay(self):
        switcher = SceneSwitcher(short_config(starting_soon_min_s=5.0, no_data_timeout_s=10.0))
        switcher.start(0.0)
        self.assertIsNone(switcher.on_bitrate(1.0, 2000.0))
        self.assertEqual(switcher.state, "starting_soon")
        self.assertIsNone(switcher.on_bitrate(4.0, 2000.0))
        self.assertEqual(switcher.state, "starting_soon")
        transition = switcher.on_bitrate(5.0, 2000.0)
        self.assertEqual(transition.to_state, "live")

    def test_low_bitrate_requires_delay_and_hysteresis(self):
        switcher = live_switcher(no_data_timeout_s=10.0)
        self.assertIsNone(switcher.on_bitrate(2.0, 900.0))
        self.assertEqual(switcher.state, "live")
        self.assertIsNone(switcher.tick(3.9))
        self.assertEqual(switcher.state, "live")
        # A brief dip that recovers before the delay must not switch.
        switcher2 = live_switcher(no_data_timeout_s=10.0)
        switcher2.on_bitrate(2.0, 900.0)
        self.assertIsNone(switcher2.on_bitrate(3.5, 1050.0))
        self.assertEqual(switcher2.state, "live")

        low = switcher.on_bitrate(4.0, 900.0)
        self.assertIsNotNone(low)
        self.assertEqual((low.from_state, low.to_state), ("live", "low_bitrate"))
        self.assertEqual(low.to_scene, "Ingest Low-bitrate")

        # 1050 is below threshold + hysteresis (1150), so still low.
        self.assertIsNone(switcher.on_bitrate(5.0, 1050.0))
        self.assertIsNone(switcher.tick(7.0))
        self.assertEqual(switcher.state, "low_bitrate")
        # Recovery bitrate must also be sustained for the recovery delay.
        self.assertIsNone(switcher.on_bitrate(8.0, 1200.0))
        self.assertIsNone(switcher.tick(9.5))
        self.assertEqual(switcher.state, "low_bitrate")
        recovered = switcher.tick(10.0)
        self.assertIsNotNone(recovered)
        self.assertEqual((recovered.from_state, recovered.to_state), ("low_bitrate", "live"))
        self.assertEqual(recovered.to_scene, "Ingest")

    def test_connection_loss_reconnecting_brb_chain(self):
        switcher = live_switcher()
        self.assertIsNone(switcher.on_connection(2.0, False))
        self.assertIsNone(switcher.tick(2.9))
        lost = switcher.tick(3.0)
        self.assertEqual(lost.to_state, "connection_lost")
        self.assertEqual(lost.to_scene, "Ingest Offline")
        self.assertIsNone(switcher.tick(4.9))
        reconnecting = switcher.tick(5.0)
        self.assertEqual(reconnecting.to_state, "reconnecting")
        self.assertFalse(reconnecting.scene_changed)
        self.assertEqual(reconnecting.to_scene, "Ingest Offline")
        self.assertIsNone(reconnecting.obs_request())
        brb = switcher.tick(8.0)
        self.assertEqual(brb.to_state, "brb")
        self.assertEqual(brb.to_scene, "BRB")
        self.assertEqual(brb.obs_request()["d"]["requestData"], {"sceneName": "BRB"})
        self.assertEqual(switcher.last_kbps, 2000.0)

    def test_reconnect_requires_sustained_healthy_bitrate(self):
        switcher = live_switcher()
        switcher.on_connection(2.0, False)
        switcher.tick(3.0)
        switcher.tick(5.0)
        self.assertEqual(switcher.state, "reconnecting")
        self.assertIsNone(switcher.on_connection(5.5, True))
        self.assertEqual(switcher.state, "reconnecting")
        self.assertIsNone(switcher.on_bitrate(6.0, 1300.0))
        self.assertIsNone(switcher.tick(7.5))
        self.assertEqual(switcher.state, "reconnecting")
        recovered = switcher.tick(8.0)
        self.assertEqual((recovered.from_state, recovered.to_state), ("reconnecting", "live"))
        self.assertEqual(recovered.to_scene, "Ingest")

    def test_short_disconnect_does_not_switch(self):
        switcher = live_switcher()
        self.assertIsNone(switcher.on_connection(2.0, False))
        self.assertIsNone(switcher.tick(2.5))
        self.assertEqual(switcher.state, "live")
        self.assertIsNone(switcher.on_connection(2.6, True))
        self.assertEqual(switcher.state, "live")
        self.assertEqual(switcher.scene, "Ingest")
        self.assertEqual(switcher.history[-1].to_state, "live")

    def test_no_data_timeout_detects_connection_loss_without_events(self):
        switcher = live_switcher()
        self.assertIsNone(switcher.tick(4.0))
        self.assertEqual(switcher.state, "live")
        lost = switcher.tick(5.0)
        self.assertEqual(lost.to_state, "connection_lost")
        reconnected = switcher.on_bitrate(5.5, 2000.0)
        self.assertIsNotNone(reconnected)
        self.assertEqual(reconnected.to_state, "reconnecting")
        self.assertIsNone(switcher.tick(7.0))
        self.assertEqual(switcher.state, "reconnecting")
        live = switcher.tick(7.5)
        self.assertEqual(live.to_state, "live")

    def test_explicit_disconnect_ignores_buffered_bitrate_samples(self):
        switcher = SceneSwitcher(short_config(connection_lost_delay_s=0.0))
        switcher.start(0.0)
        switcher.on_bitrate(1.0, 2000.0)
        lost = switcher.on_connection(2.0, False)
        self.assertEqual(lost.to_state, "connection_lost")
        self.assertIsNone(switcher.on_bitrate(2.1, 2000.0))
        self.assertEqual(switcher.state, "connection_lost")
        self.assertEqual(switcher.last_kbps, 2000.0)
        reconnect = switcher.on_connection(3.0, True)
        self.assertEqual(reconnect.to_state, "reconnecting")
        self.assertEqual(switcher.last_kbps, 2000.0)

    def test_manual_override_pauses_scene_changes_but_tracks_state(self):
        switcher = live_switcher(no_data_timeout_s=10.0)
        override = switcher.manual_override(5.0, "Custom Camera")
        self.assertEqual(override.to_scene, "Custom Camera")
        self.assertTrue(switcher.manual_override_active)
        self.assertEqual(switcher.scene, "Custom Camera")
        self.assertIsNone(switcher.manual_override(5.5, "Custom Camera"))
        switcher.on_bitrate(6.0, 500.0)
        low = switcher.tick(8.0)
        self.assertEqual(low.to_state, "low_bitrate")
        self.assertFalse(low.scene_changed)
        self.assertEqual(low.to_scene, "Custom Camera")
        self.assertIsNone(low.obs_request())
        self.assertEqual(switcher.scene, "Custom Camera")
        resumed = switcher.resume_auto(8.5)
        self.assertFalse(switcher.manual_override_active)
        self.assertEqual(resumed.to_scene, "Ingest Low-bitrate")
        self.assertEqual(resumed.reason, "manual_override_cleared")
        self.assertIsNone(switcher.resume_auto(8.6))
        with self.assertRaises(ValueError):
            switcher.manual_override(8.7, "  ")
        with self.assertRaises(ValueError):
            switcher.manual_override(8.7, 5)

    def test_manual_override_uses_current_state_for_resume_and_does_not_auto_clear(self):
        switcher = live_switcher()
        switcher.manual_override(2.0, "BRB Manual")
        switcher.end_stream(3.0)
        self.assertFalse(switcher.manual_override_active)
        self.assertEqual(switcher.state, "stream_ended")
        self.assertEqual(switcher.scene, "Stream Ended")

    def test_end_and_restart(self):
        switcher = live_switcher()
        ended = switcher.end_stream(10.0)
        self.assertEqual((ended.from_state, ended.to_state), ("live", "stream_ended"))
        self.assertEqual(ended.to_scene, "Stream Ended")
        self.assertEqual(switcher.scene, "Stream Ended")
        with self.assertRaises(ValueError):
            switcher.tick(11.0)
        with self.assertRaises(ValueError):
            switcher.on_bitrate(11.0, 2000.0)
        with self.assertRaises(ValueError):
            switcher.end_stream(11.0)
        with self.assertRaises(ValueError):
            switcher.manual_override(11.0, "X")
        restarted = switcher.start(12.0)
        self.assertEqual(restarted.to_state, "starting_soon")
        self.assertEqual(restarted.to_scene, "Starting Soon")
        self.assertIsNotNone(restarted.obs_request())
        with self.assertRaises(ValueError):
            switcher.start(13.0)

    def test_end_from_starting_soon_before_any_data(self):
        switcher = SceneSwitcher(short_config())
        switcher.start(0.0)
        self.assertIsNone(switcher.last_kbps)
        ended = switcher.end_stream(1.0)
        self.assertEqual(ended.to_scene, "Stream Ended")
        self.assertEqual(switcher.last_kbps, None)

    def test_input_validation_and_monotonic_time(self):
        switcher = live_switcher()
        with self.assertRaises(ValueError):
            switcher.tick(0.5)
        with self.assertRaises(ValueError):
            switcher.on_bitrate(1.5, -1)
        with self.assertRaises(ValueError):
            switcher.on_bitrate(1.5, float("nan"))
        with self.assertRaises(ValueError):
            switcher.on_bitrate(1.5, True)
        with self.assertRaises(ValueError):
            switcher.on_connection(1.5, 1)
        with self.assertRaises(ValueError):
            switcher.end_stream(float("inf"))

    def test_custom_scene_map_and_reconnecting_scene(self):
        switcher = live_switcher(
            scene_map={
                "starting_soon": "Wait",
                "live": "On Air",
                "low_bitrate": "Bad Signal",
                "connection_lost": "Signal Lost",
                "reconnecting": "Reconnecting",
                "brb": "Away",
                "stream_ended": "Bye",
            },
            connection_lost_delay_s=0.0,
            reconnecting_delay_s=2.0,
            brb_delay_s=4.0,
        )
        lost = switcher.on_connection(2.0, False)
        self.assertEqual(lost.to_state, "connection_lost")
        self.assertEqual(lost.to_scene, "Signal Lost")
        recon = switcher.on_connection(2.5, True)
        self.assertEqual(recon.to_scene, "Reconnecting")
        self.assertEqual(recon.obs_request()["d"]["requestData"], {"sceneName": "Reconnecting"})

    def test_history_and_snapshot_are_copies(self):
        switcher = live_switcher()
        snapshot = switcher.snapshot()
        self.assertEqual(snapshot["state"], "live")
        self.assertEqual(snapshot["scene"], "Ingest")
        self.assertEqual(snapshot["recovery_bitrate_kbps"], 1150.0)
        self.assertEqual(len(snapshot["history"]), 2)
        history = switcher.history
        history.clear()
        self.assertEqual(len(switcher.history), 2)
        self.assertEqual(switcher.history[-1].to_dict()["to_scene"], "Ingest")
        with self.assertRaises(ValueError):
            switcher.history[-1].obs_request("")


if __name__ == "__main__":
    unittest.main()
