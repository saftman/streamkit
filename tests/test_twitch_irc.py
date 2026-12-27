"""Tests for the offline Twitch IRC parser."""

from __future__ import annotations

import unittest
from pathlib import Path

from streamkit.twitch_irc import IrcParseError, parse_irc, parse_privmsg, unescape_tag

FIXTURES = Path(__file__).parent / "fixtures" / "twitch_irc"


class TagParsingTests(unittest.TestCase):
    def test_unescape_tag_handles_twitch_escapes(self) -> None:
        self.assertEqual(unescape_tag(r"a\sb\:c\\d\re\nf"), "a b;c\\d\re\nf")
        self.assertEqual(unescape_tag(r"keep\qunknown"), r"keep\qunknown")
        self.assertEqual(unescape_tag("trailing\\"), "trailing\\")

    def test_parses_tags_prefix_command_params_and_trailing(self) -> None:
        line = (
            "@display-name=Alice;color=#FF0000;badges=moderator/1 :alice!alice@alice.tmi.twitch.tv "
            "PRIVMSG #mychannel :hello world"
        )
        msg = parse_irc(line)
        self.assertEqual(msg.tags["display-name"], "Alice")
        self.assertEqual(msg.tags["color"], "#FF0000")
        self.assertEqual(msg.prefix, "alice!alice@alice.tmi.twitch.tv")
        self.assertEqual(msg.nick, "alice")
        self.assertEqual(msg.command, "PRIVMSG")
        self.assertEqual(msg.params, ("#mychannel",))
        self.assertEqual(msg.trailing, "hello world")

    def test_parses_ping_and_numeric_lines(self) -> None:
        ping = parse_irc("PING :tmi.twitch.tv")
        self.assertEqual(ping.command, "PING")
        self.assertEqual(ping.params, ())
        self.assertEqual(ping.trailing, "tmi.twitch.tv")

        numeric = parse_irc(":tmi.twitch.tv 001 viewer42 :Welcome, GLHF!")
        self.assertEqual(numeric.prefix, "tmi.twitch.tv")
        self.assertEqual(numeric.command, "001")
        self.assertEqual(numeric.params, ("viewer42",))
        self.assertEqual(numeric.trailing, "Welcome, GLHF!")

    def test_empty_lines_and_malformed_tags_raise_clear_errors(self) -> None:
        for bad in ("", "   ", "\r\n", "@a=b", "@a :x PRIVMSG #c :hi", ":", ":prefix", "@=b :x PRIVMSG #c :hi"):
            with self.subTest(line=bad), self.assertRaises(IrcParseError):
                parse_irc(bad)
        with self.assertRaises(IrcParseError):
            parse_irc(None)  # type: ignore[arg-type]


class PrivmsgTests(unittest.TestCase):
    def test_fixture_line_normalizes_to_chat_fields(self) -> None:
        line = (FIXTURES / "privmsg.txt").read_text(encoding="utf-8")
        msg = parse_privmsg(line)
        assert msg is not None
        self.assertEqual(msg.channel, "testchannel")
        self.assertEqual(msg.user, "viewer42")
        self.assertEqual(msg.display_name, "Viewer Name")
        self.assertEqual(msg.badges, {"broadcaster": "1", "subscriber": "12"})
        self.assertEqual(msg.message, "Kappa Keepo Kappa; hi there")
        self.assertEqual(msg.emotes, ["25", "1902"])

    def test_missing_optional_tags_and_missing_fields(self) -> None:
        msg = parse_privmsg(":bob!bob@bob.tmi.twitch.tv PRIVMSG #chan :hi")
        assert msg is not None
        self.assertEqual((msg.channel, msg.user, msg.display_name), ("chan", "bob", None))
        self.assertEqual((msg.badges, msg.message, msg.emotes), ({}, "hi", []))

        empty_message = parse_privmsg(":bob!bob@bob.tmi.twitch.tv PRIVMSG #chan :")
        assert empty_message is not None
        self.assertEqual(empty_message.message, "")

        self.assertEqual(parse_privmsg(":bob!bob@bob.tmi.twitch.tv PRIVMSG #chan :a :b"), parse_privmsg(":bob!bob@bob.tmi.twitch.tv PRIVMSG #chan :a :b"))
        self.assertEqual(parse_privmsg(":bob!bob@bob.tmi.twitch.tv PRIVMSG #chan :a :b").message, "a :b")  # type: ignore[union-attr]

    def test_non_privmsg_lines_return_none(self) -> None:
        lines = (FIXTURES / "server_lines.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines)
        for line in lines:
            with self.subTest(line=line):
                self.assertIsNone(parse_privmsg(line))

    def test_malformed_privmsg_raises_clear_error(self) -> None:
        bad_lines = [
            "PRIVMSG #chan :no prefix",
            ":bob!bob@bob.tmi.twitch.tv PRIVMSG :no channel",
            ":bob!bob@bob.tmi.twitch.tv PRIVMSG #chan",
            ":bob!bob@bob.tmi.twitch.tv PRIVMSG chan :missing hash",
            ":bob!bob@bob.tmi.twitch.tv PRIVMSG # :empty channel",
        ]
        for line in bad_lines:
            with self.subTest(line=line), self.assertRaises(IrcParseError):
                parse_privmsg(line)


if __name__ == "__main__":
    unittest.main()
