import unittest

from streamkit.encoders import (
    PROFILES,
    VERIFIED_ON,
    describe_profile,
    get_encoder_profile,
    list_encoder_profiles,
    profiles_for_ingest,
)


class TestEncoderProfiles(unittest.TestCase):
    def test_profile_keys_are_stable(self):
        profiles = list_encoder_profiles()
        self.assertEqual(
            [profile.key for profile in profiles],
            ["obs", "moblin", "larix", "irlpro", "belabox", "generic-rtmp-srt"],
        )
        self.assertEqual(profiles, list(PROFILES))

    def test_every_profile_is_documented_and_conservative(self):
        for profile in list_encoder_profiles():
            with self.subTest(profile=profile.key):
                self.assertTrue(profile.name)
                self.assertTrue(profile.platforms)
                self.assertTrue(profile.protocols)
                self.assertTrue(profile.notes)
                self.assertTrue(profile.sources)
                self.assertTrue(all(source.startswith("https://") for source in profile.sources))
                self.assertTrue(set(profile.relay_ingest).issubset(set(profile.protocols)))
                self.assertTrue(set(profile.relay_ingest).issubset({"rtmp", "srt"}))
                data = profile.to_dict()
                self.assertEqual(data["verified_on"], VERIFIED_ON)
                self.assertFalse(data["hardware_or_app_tested"])
                self.assertEqual(data["key"], profile.key)
                self.assertEqual(data["protocols"], list(profile.protocols))

    def test_get_profile_is_case_insensitive_and_rejects_unknown(self):
        self.assertEqual(get_encoder_profile(" OBS ").key, "obs")
        self.assertEqual(get_encoder_profile("Moblin").key, "moblin")
        for bad in ("", "unknown", None, 5):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    get_encoder_profile(bad)
        self.assertEqual(describe_profile("larix")["name"], "Larix Broadcaster")

    def test_profiles_for_direct_relay_ingest(self):
        rtmp = [profile.key for profile in profiles_for_ingest("RTMP")]
        self.assertEqual(rtmp, ["obs", "moblin", "larix", "irlpro", "generic-rtmp-srt"])
        srt = [profile.key for profile in profiles_for_ingest("srt")]
        self.assertEqual(srt, ["obs", "moblin", "larix", "irlpro", "generic-rtmp-srt"])
        self.assertEqual(profiles_for_ingest("srtla"), [])
        self.assertEqual(profiles_for_ingest("rtmps"), [])
        for bad in ("", "http", None, 5):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    profiles_for_ingest(bad)

    def test_specific_compatibility_claims(self):
        obs = get_encoder_profile("obs")
        self.assertIn("srt", obs.protocols)
        self.assertIn("rtmp", obs.protocols)
        self.assertTrue(any("obsproject.com" in source for source in obs.sources))

        moblin = get_encoder_profile("moblin")
        for protocol in ("rtmp", "rtmps", "srt", "srtla", "rist", "whip"):
            self.assertIn(protocol, moblin.protocols)
        self.assertEqual(moblin.relay_ingest, ("rtmp", "srt"))
        self.assertIn("SRTLA", moblin.notes)

        larix = get_encoder_profile("larix")
        for protocol in ("rtmp", "rtmps", "srt"):
            self.assertIn(protocol, larix.protocols)
        self.assertEqual(larix.relay_ingest, ("rtmp", "srt"))

        belabox = get_encoder_profile("belabox")
        self.assertEqual(belabox.relay_ingest, ())
        self.assertIn("srtla", belabox.protocols)
        self.assertIn("SRTLA receiver", belabox.notes)

        generic = get_encoder_profile("generic-rtmp-srt")
        self.assertEqual(generic.relay_ingest, ("rtmp", "srt"))


if __name__ == "__main__":
    unittest.main()
