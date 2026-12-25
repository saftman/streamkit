import unittest

from streamkit import obs


class ObsWsUrlTests(unittest.TestCase):
    def test_plain_host(self):
        self.assertEqual(obs.ws_url("obs.local"), "ws://obs.local:4455")
        self.assertEqual(obs.ws_url("obs.local", 443, tls=True), "wss://obs.local:443")

    def test_ipv6_literal_is_bracketed(self):
        self.assertEqual(obs.ws_url("::1"), "ws://[::1]:4455")
        self.assertEqual(obs.ws_url("::1", 4455, tls=True), "wss://[::1]:4455")
        self.assertEqual(obs.ws_url("[::1]"), "ws://[::1]:4455")

    def test_empty_host(self):
        for host in ("", "   "):
            with self.subTest(host=host):
                with self.assertRaises(ValueError):
                    obs.ws_url(host)


class IdentifyAuthenticationValidationTests(unittest.TestCase):
    def test_incomplete_authentication_raises_value_error(self):
        bad_hellos = (
            {"rpcVersion": 1, "authentication": {}},
            {"rpcVersion": 1, "authentication": {"salt": "s"}},
            {"rpcVersion": 1, "authentication": {"challenge": "c"}},
            {"rpcVersion": 1, "authentication": {"salt": "", "challenge": "c"}},
            {"rpcVersion": 1, "authentication": "required"},
        )
        for hello in bad_hellos:
            with self.subTest(hello=hello):
                with self.assertRaises(ValueError):
                    obs.identify_payload(hello, password="pw")

    def test_valid_authentication_still_works(self):
        hello = {"rpcVersion": 1, "authentication": {"salt": "s", "challenge": "c"}}
        msg = obs.identify_payload(hello, password="pw")
        self.assertEqual(msg["d"]["authentication"], obs.auth_string("pw", "s", "c"))


if __name__ == "__main__":
    unittest.main()
