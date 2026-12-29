"""Parse, validate and mask streaming ingest URLs (RTMP, RTMPS, SRT, SRTLA).

The parser is deliberately offline: it never opens a socket. It only checks
the shape of an ingest URL so that configuration files, OBS settings and
scripts can be validated and logged without leaking stream keys.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DEFAULT_PORTS = {"rtmp": 1935, "rtmps": 443, "srt": 6000, "srtla": 5000}
SRT_MODES = ("caller", "listener", "rendezvous")
SECRET_PARAMS = ("streamid", "passphrase", "key", "token")
# Exact, case-sensitive parameter names whose repetition is ambiguous.
KNOWN_SRT_PARAMS = ("mode", "latency", "streamid", "passphrase", "key", "token")


@dataclass(frozen=True)
class Ingest:
    """A validated ingest endpoint.

    For RTMP(S), ``target`` is ``app/stream_key``. For SRT/SRTLA it is the
    ``streamid`` value, or an empty string when none is set.
    """

    scheme: str
    host: str
    port: int
    target: str
    mode: Optional[str] = None
    latency_ms: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "scheme": self.scheme,
            "host": self.host,
            "port": self.port,
            "target": self.target,
            "mode": self.mode,
            "latency_ms": self.latency_ms,
        }


def _parse_port(raw_port: str, scheme: str) -> int:
    if raw_port == "":
        return DEFAULT_PORTS[scheme]
    if not (raw_port.isascii() and raw_port.isdigit()):
        raise ValueError("port must be a number between 1 and 65535")
    port = int(raw_port)
    if not 1 <= port <= 65535:
        raise ValueError(f"port out of range: {port}")
    return port


def parse_ingest(url: str) -> Ingest:
    """Parse an RTMP, RTMPS, SRT or SRTLA ingest URL.

    Raises ValueError for unknown schemes, missing hosts, bad ports, invalid
    SRT modes/latency values, duplicate known SRT/SRTLA query parameters, or
    RTMP URLs without an app/stream path. Error messages never echo query
    values or other user-supplied secrets.
    """
    if not isinstance(url, str) or not url.strip():
        raise ValueError("ingest URL is empty")
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        raise ValueError("invalid ingest URL") from None
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        raise ValueError(f"unsupported ingest scheme: {parts.scheme or '(none)'}")
    host = parts.hostname
    if not host:
        raise ValueError("ingest URL has no host")
    try:
        parsed_port = parts.port
    except ValueError:
        raise ValueError("port must be a number between 1 and 65535") from None
    port = _parse_port("" if parsed_port is None else str(parsed_port), scheme)

    if scheme in ("rtmp", "rtmps"):
        target = parts.path.lstrip("/")
        if not target:
            raise ValueError("rtmp ingest URL needs an app/stream-key path")
        return Ingest(scheme=scheme, host=host, port=port, target=target)

    pairs = parse_qsl(parts.query, keep_blank_values=True)
    seen_known = set()
    for key, _value in pairs:
        if key in KNOWN_SRT_PARAMS:
            if key in seen_known:
                raise ValueError(f"duplicate SRT query parameter: {key}")
            seen_known.add(key)
    params = dict(pairs)
    mode = params.get("mode", "caller").lower()
    if mode not in SRT_MODES:
        raise ValueError("invalid SRT mode (expected caller, listener or rendezvous)")
    latency_ms: Optional[int] = None
    if "latency" in params and params["latency"] != "":
        raw_latency = params["latency"]
        if raw_latency.startswith("-") and raw_latency[1:].isascii() and raw_latency[1:].isdigit():
            raise ValueError("latency must not be negative")
        if not (raw_latency.isascii() and raw_latency.isdigit()):
            raise ValueError("latency must be a whole number of milliseconds")
        latency_ms = int(raw_latency)
    return Ingest(
        scheme=scheme,
        host=host,
        port=port,
        target=params.get("streamid", ""),
        mode=mode,
        latency_ms=latency_ms,
    )


def mask_secret(value: str, keep: int = 4) -> str:
    """Hide most of a secret, keeping only the last ``keep`` characters."""
    if value == "":
        return ""
    if len(value) <= keep:
        return "*" * len(value)
    return "*" * (len(value) - keep) + value[-keep:]


def mask_userinfo(netloc: str) -> str:
    """Mask the password in ``user:password@host`` while keeping the host."""
    if "@" not in netloc:
        return netloc
    creds, hostpart = netloc.rsplit("@", 1)
    if ":" in creds:
        user, password = creds.split(":", 1)
        creds = user + ":" + mask_secret(password)
    else:
        creds = mask_secret(creds)
    return creds + "@" + hostpart


def _masked_query(query: str) -> str:
    pairs = parse_qsl(query, keep_blank_values=True)
    masked_pairs = [
        (key, mask_secret(value) if key.lower() in SECRET_PARAMS else value)
        for key, value in pairs
    ]
    return urlencode(masked_pairs)


def mask_ingest(url: str) -> str:
    """Return a log-safe copy of an ingest URL with keys masked.

    RTMP(S): the path after the first segment (the stream key) is masked.
    SRT/SRTLA: values of ``streamid``, ``passphrase``, ``key`` and ``token``
    query parameters are masked. URL credentials (``user:password@``) are
    masked for every scheme. Everything else is kept as written.
    """
    ingest = parse_ingest(url)
    parts = urlsplit(url.strip())
    netloc = mask_userinfo(parts.netloc)

    if ingest.scheme in ("rtmp", "rtmps"):
        segments = ingest.target.split("/", 1)
        app = segments[0]
        if len(segments) == 2:
            masked = app + "/" + mask_secret(segments[1])
        else:
            masked = mask_secret(app)
        return urlunsplit((parts.scheme, netloc, "/" + masked, _masked_query(parts.query), ""))

    pairs = parse_qsl(parts.query, keep_blank_values=True)
    masked_pairs = [
        (key, mask_secret(value) if key.lower() in SECRET_PARAMS else value)
        for key, value in pairs
    ]
    return urlunsplit((parts.scheme, netloc, parts.path, urlencode(masked_pairs), ""))
