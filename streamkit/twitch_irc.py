"""Parse Twitch IRC lines into structured messages (offline, no sockets).

Twitch chat uses IRCv3 tags plus the server's own tag escaping. This module only
turns one line of text into data; it never connects, authenticates or logs
message content.
"""

from __future__ import annotations

from dataclasses import dataclass, field

TAG_ESCAPES = {
    "s": " ",
    ":": ";",
    "\\": "\\",
    "r": "\r",
    "n": "\n",
}


class IrcParseError(ValueError):
    """Raised when a line is not a valid Twitch IRC message."""


@dataclass(frozen=True)
class IrcMessage:
    """One parsed IRC line: tags, optional prefix, command, params and trailing text."""

    tags: dict[str, str] = field(default_factory=dict)
    prefix: str | None = None
    command: str = ""
    params: tuple[str, ...] = ()
    trailing: str | None = None

    @property
    def nick(self) -> str | None:
        if not self.prefix or "!" not in self.prefix:
            return None
        return self.prefix.split("!", 1)[0] or None


@dataclass(frozen=True)
class Privmsg:
    """Normalized Twitch chat message."""

    channel: str
    user: str
    display_name: str | None
    badges: dict[str, str]
    message: str
    emotes: list[str]


def unescape_tag(value: str) -> str:
    """Decode Twitch IRCv3 tag escapes (\\s, \\:, \\\\, \\r, \\n)."""
    out: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            escaped = TAG_ESCAPES.get(value[index + 1])
            if escaped is not None:
                out.append(escaped)
                index += 2
                continue
        out.append(char)
        index += 1
    return "".join(out)


def _parse_tags(raw: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    if raw == "":
        raise IrcParseError("empty IRC tag section")
    for entry in raw.split(";"):
        if not entry:
            continue
        if "=" not in entry:
            raise IrcParseError(f"IRC tag without '=': {entry!r}")
        key, value = entry.split("=", 1)
        if not key:
            raise IrcParseError("IRC tag with an empty key")
        tags[key] = unescape_tag(value)
    return tags


def parse_irc(line: str) -> IrcMessage:
    """Parse one Twitch IRC line.

    Leading/trailing CR/LF are ignored. Empty lines, a missing command, or a
    malformed tag section raise IrcParseError.
    """
    if not isinstance(line, str):
        raise IrcParseError("IRC line must be text")
    text = line.rstrip("\r\n")
    if not text.strip():
        raise IrcParseError("empty IRC line")

    tags: dict[str, str] = {}
    rest = text
    if rest.startswith("@"):
        head, sep, rest = rest[1:].partition(" ")
        if not sep:
            raise IrcParseError("IRC tags are not followed by a command")
        tags = _parse_tags(head)

    prefix: str | None = None
    rest = rest.lstrip(" ")
    if rest.startswith(":"):
        head, sep, rest = rest[1:].partition(" ")
        if not sep or not head:
            raise IrcParseError("IRC prefix is not followed by a command")
        prefix = head

    rest = rest.lstrip(" ")
    if not rest:
        raise IrcParseError("IRC line has no command")

    trailing: str | None = None
    marker = " :"
    if marker in rest:
        head, trailing = rest.split(marker, 1)
    elif rest.startswith(":"):
        head, trailing = "", rest[1:]
    else:
        head = rest

    tokens = head.split()
    if not tokens:
        raise IrcParseError("IRC line has no command")
    command = tokens[0].upper()
    params = tuple(tokens[1:])
    return IrcMessage(tags=tags, prefix=prefix, command=command, params=params, trailing=trailing)


def _parse_badges(value: str) -> dict[str, str]:
    badges: dict[str, str] = {}
    for entry in value.split(","):
        if not entry:
            continue
        if "/" in entry:
            name, version = entry.split("/", 1)
        else:
            name, version = entry, "1"
        if name:
            badges[name] = version
    return badges


def _parse_emotes(value: str) -> list[str]:
    ids: list[str] = []
    for entry in value.split("/"):
        if not entry:
            continue
        emote_id = entry.split(":", 1)[0]
        if emote_id and emote_id not in ids:
            ids.append(emote_id)
    return ids


def parse_privmsg(line: str) -> Privmsg | None:
    """Return a normalized PRIVMSG, or None for any other IRC command.

    Malformed lines and PRIVMSG lines missing the user prefix, channel or
    trailing message raise IrcParseError.
    """
    message = parse_irc(line)
    if message.command != "PRIVMSG":
        return None
    user = message.nick
    if not user:
        raise IrcParseError("PRIVMSG without a user prefix")
    if not message.params:
        raise IrcParseError("PRIVMSG without a channel")
    channel = message.params[0]
    if not channel.startswith("#") or len(channel) < 2:
        raise IrcParseError("PRIVMSG channel must start with '#'")
    if message.trailing is None:
        raise IrcParseError("PRIVMSG without a message")
    tags = message.tags
    display_name = tags.get("display-name") or None
    return Privmsg(
        channel=channel[1:],
        user=user,
        display_name=display_name,
        badges=_parse_badges(tags.get("badges", "")),
        message=message.trailing,
        emotes=_parse_emotes(tags.get("emotes", "")),
    )
