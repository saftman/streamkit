import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from fake_services import FakeObsServer, unused_port  # noqa: E402

from streamkit.obs_probe import probe_obs, switch_obs_scene  # noqa: E402


class ObsProbeTests(unittest.TestCase):
    def test_probe_without_authentication_discovers_scenes(self):
        with FakeObsServer(scenes=["Live", "BRB", "Talking"], current_scene="Live") as obs:
            result = probe_obs("127.0.0.1", obs.port, timeout=5)
            self.assertTrue(result.ok, result.error)
            self.assertTrue(result.authenticated)
            self.assertEqual(result.obs_websocket_version, "5.5.0-test")
            self.assertEqual(result.rpc_version, 1)
            self.assertEqual(result.scenes, ("Live", "BRB", "Talking"))
            self.assertEqual(result.current_scene, "Live")
            data = result.to_dict()
            self.assertTrue(data["ok"])
            self.assertEqual(data["scenes"], ["Live", "BRB", "Talking"])
            self.assertIsNone(result.error)
            # The probe sent Identify and a GetSceneList request.
            self.assertEqual(obs.server.messages[0]["op"], 1)
            self.assertEqual(obs.server.messages[1]["op"], 6)
            self.assertEqual(obs.server.messages[1]["d"]["requestType"], "GetSceneList")

    def test_probe_with_authentication(self):
        with FakeObsServer(auth_password="secret-pass", scenes=["Only Scene"]) as obs:
            ok = probe_obs("127.0.0.1", obs.port, password="secret-pass", timeout=5)
            self.assertTrue(ok.ok, ok.error)
            self.assertEqual(ok.scenes, ("Only Scene",))
            missing = probe_obs("127.0.0.1", obs.port, password=None, timeout=5)
            self.assertFalse(missing.ok)
            self.assertEqual(missing.error_code, "auth_required")
            self.assertNotIn("secret-pass", missing.error or "")
            wrong = probe_obs("127.0.0.1", obs.port, password="wrong-pass", timeout=5)
            self.assertFalse(wrong.ok)
            self.assertEqual(wrong.error_code, "auth_failed")
            self.assertNotIn("wrong-pass", wrong.error or "")

    def test_probe_reports_request_and_protocol_failures(self):
        with FakeObsServer(fail_scene_list=True) as obs:
            failed = probe_obs("127.0.0.1", obs.port, timeout=5)
            self.assertFalse(failed.ok)
            self.assertEqual(failed.error_code, "request_failed")
            self.assertIn("GetSceneList", failed.error)
        with FakeObsServer(close_after_identify=True) as obs:
            closed = probe_obs("127.0.0.1", obs.port, timeout=5)
            self.assertFalse(closed.ok)
            self.assertEqual(closed.error_code, "connection_closed")

    def test_probe_connection_refused_and_validation(self):
        port = unused_port()
        refused = probe_obs("127.0.0.1", port, timeout=0.5)
        self.assertFalse(refused.ok)
        self.assertIn(refused.error_code, ("connection_refused", "timeout"))
        self.assertIn("OBS", refused.error)
        self.assertIn(str(port), refused.error)
        with self.assertRaises(ValueError):
            probe_obs("", 4455)
        with self.assertRaises(ValueError):
            probe_obs("ws://127.0.0.1", 4455)
        with self.assertRaises(ValueError):
            probe_obs("127.0.0.1", 0)
        with self.assertRaises(ValueError):
            probe_obs("127.0.0.1", 4455, timeout=0)
        with self.assertRaises(ValueError):
            probe_obs("127.0.0.1", 4455, password=5)

    def test_switch_scene_sends_request_and_updates_current_scene(self):
        with FakeObsServer(auth_password="secret-pass", scenes=["Live", "BRB"]) as obs:
            switched = switch_obs_scene(
                "127.0.0.1", obs.port, scene="BRB", password="secret-pass", timeout=5
            )
            self.assertTrue(switched.ok, switched.error)
            self.assertTrue(switched.authenticated)
            self.assertEqual(switched.current_scene, "BRB")
            self.assertEqual(obs.server.current_scene, "BRB")
            request = obs.server.messages[-1]["d"]
            self.assertEqual(request["requestType"], "SetCurrentProgramScene")
            self.assertEqual(request["requestData"], {"sceneName": "BRB"})
            self.assertNotIn("secret-pass", str(switched.to_dict()))

    def test_switch_scene_reports_rejection_unavailable_and_bad_input(self):
        with FakeObsServer(scenes=["Live", "BRB"]) as obs:
            missing = switch_obs_scene("127.0.0.1", obs.port, scene="Missing", timeout=5)
            self.assertFalse(missing.ok)
            self.assertEqual(missing.error_code, "request_failed")
            self.assertIn("SetCurrentProgramScene", missing.error)
        with FakeObsServer(scenes=["Live", "BRB"], fail_scene_switch=True) as obs:
            rejected = switch_obs_scene("127.0.0.1", obs.port, scene="BRB", timeout=5)
            self.assertFalse(rejected.ok)
            self.assertEqual(rejected.error_code, "request_failed")
        refused = switch_obs_scene("127.0.0.1", unused_port(), scene="BRB", timeout=0.5)
        self.assertFalse(refused.ok)
        self.assertIn(refused.error_code, ("connection_refused", "timeout"))
        for bad in ("", "   ", "x" * 257, "line\nbreak"):
            with self.subTest(scene=bad), self.assertRaises(ValueError):
                switch_obs_scene("127.0.0.1", 4455, scene=bad)
        with self.assertRaises(ValueError):
            switch_obs_scene("127.0.0.1", 4455, scene="BRB", password=5)


if __name__ == "__main__":
    unittest.main()
