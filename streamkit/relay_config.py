"""Generate and validate MediaMTX configurations for SRT/RTMP IRL relays.

StreamKit does not reimplement SRT or RTMP. This module generates a small,
reviewable MediaMTX configuration that accepts SRT and RTMP publishers,
forwards selected paths to one or more destinations and exposes the local API
and Prometheus metrics for real bitrate and health monitoring.

The generated configuration may contain stream keys in forward destinations.
Write it only to a protected location; CLI summaries use redacted URLs.
"""

from __future__ import annotations

import ipaddress
import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .ingest import SECRET_PARAMS, mask_secret, mask_userinfo

_PATH_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_HOST_NAME = re.compile(r"^[A-Za-z0-9._:-]+$")
_FORWARD_SCHEMES = ("rtmp", "rtmps", "srt", "rtsp", "rtsps")
_RTMP_FORWARD_SCHEMES = ("rtmp", "rtmps", "rtsp", "rtsps")
_REDACT_SCHEMES = ("rtmp", "rtmps", "srt", "rtsp", "rtsps")


def _port(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not 1 <= value <= 65535:
        raise ValueError(f"{name} out of range: {value}")
    return value


def _host(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    if value != value.strip() or not _HOST_NAME.match(value):
        raise ValueError(f"{name} contains unsupported characters: {value!r}")
    return value


def _validate_passphrase(value: Any, name: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    if not 10 <= len(value) <= 79:
        raise ValueError(f"{name} must be 10 to 79 characters long")
    if any(ord(char) < 32 or ord(char) > 126 for char in value):
        raise ValueError(f"{name} must contain printable ASCII characters only")
    return value


def _validate_forward_url(url: Any, name: str) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f"{name} must be a non-empty URL string")
    if url != url.strip() or any(char.isspace() for char in url):
        raise ValueError(f"{name} must not contain whitespace or line breaks")
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in _FORWARD_SCHEMES:
        raise ValueError(f"{name} has unsupported forward scheme: {parts.scheme or '(none)'}")
    if not parts.hostname:
        raise ValueError(f"{name} has no host")
    try:
        port = parts.port
    except ValueError:
        raise ValueError(f"{name} has an invalid port") from None
    if port is not None and not 1 <= port <= 65535:
        raise ValueError(f"{name} has an invalid port")
    if scheme == "srt":
        params = dict(parse_qsl(parts.query, keep_blank_values=True))
        if not params.get("streamid"):
            raise ValueError(f"{name} SRT destination needs a streamid query parameter")
    else:
        if not parts.path.lstrip("/"):
            raise ValueError(f"{name} needs a non-empty path")
    if "#" in url and not parts.fragment:
        raise ValueError(f"{name} has an empty fragment after #")
    return url


def _host_port(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        return f"[{host}]:{port}"
    return f"{host}:{port}"


@dataclass(frozen=True)
class IngestPath:
    """One MediaMTX path that accepts publisher streams and optional forwards."""

    name: str
    forward: Tuple[str, ...] = ()
    srt_publish_passphrase: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _PATH_NAME.match(self.name):
            raise ValueError(
                "ingest name must start with a letter or digit and contain only "
                "letters, digits, underscore or hyphen (maximum 64 characters)"
            )
        if not isinstance(self.forward, (tuple, list)):
            raise ValueError("forward must be a list of destination URLs")
        cleaned = tuple(_validate_forward_url(url, "forward destination") for url in self.forward)
        if len(cleaned) > 16:
            raise ValueError("an ingest may have at most 16 forward destinations")
        object.__setattr__(self, "forward", cleaned)
        object.__setattr__(
            self,
            "srt_publish_passphrase",
            _validate_passphrase(self.srt_publish_passphrase, "srt_publish_passphrase"),
        )

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {"name": self.name}
        if self.forward:
            result["forward"] = list(self.forward)
        if self.srt_publish_passphrase is not None:
            result["srt_publish_passphrase"] = self.srt_publish_passphrase
        return result


@dataclass(frozen=True)
class RelayConfig:
    """Self-hosted SRT/RTMP relay description rendered to MediaMTX YAML."""

    advertise_host: str = "127.0.0.1"
    listen_host: str = "0.0.0.0"
    rtmp_port: int = 1935
    srt_port: int = 8890
    srt_min_latency_ms: int = 120
    api_port: int = 9997
    metrics_port: int = 9998
    ingest: Tuple[IngestPath, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        object.__setattr__(self, "advertise_host", _host(self.advertise_host, "advertise_host"))
        object.__setattr__(self, "listen_host", _host(self.listen_host, "listen_host"))
        object.__setattr__(self, "rtmp_port", _port(self.rtmp_port, "rtmp_port"))
        object.__setattr__(self, "srt_port", _port(self.srt_port, "srt_port"))
        object.__setattr__(self, "api_port", _port(self.api_port, "api_port"))
        object.__setattr__(self, "metrics_port", _port(self.metrics_port, "metrics_port"))
        if isinstance(self.srt_min_latency_ms, bool) or not isinstance(self.srt_min_latency_ms, int):
            raise ValueError("srt_min_latency_ms must be an integer")
        if not 1 <= self.srt_min_latency_ms <= 60000:
            raise ValueError("srt_min_latency_ms must be between 1 and 60000")
        if not isinstance(self.ingest, (tuple, list)) or not self.ingest:
            raise ValueError("ingest must contain at least one ingest path")
        if len(self.ingest) > 64:
            raise ValueError("too many ingest paths (maximum 64)")
        cleaned: List[IngestPath] = []
        names = set()
        for item in self.ingest:
            if isinstance(item, dict):
                item = ingest_path_from_dict(item)
            if not isinstance(item, IngestPath):
                raise ValueError("ingest entries must be IngestPath objects or objects")
            if item.name in names:
                raise ValueError(f"duplicate ingest name: {item.name!r}")
            names.add(item.name)
            cleaned.append(item)
        object.__setattr__(self, "ingest", tuple(cleaned))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "advertise_host": self.advertise_host,
            "listen_host": self.listen_host,
            "rtmp_port": self.rtmp_port,
            "srt_port": self.srt_port,
            "srt_min_latency_ms": self.srt_min_latency_ms,
            "api_port": self.api_port,
            "metrics_port": self.metrics_port,
            "ingest": [item.to_dict() for item in self.ingest],
        }


def ingest_path_from_dict(data: Dict[str, Any]) -> IngestPath:
    if not isinstance(data, dict):
        raise ValueError("ingest entry must be a JSON object")
    allowed = {"name", "forward", "srt_publish_passphrase"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"unknown ingest key(s): {', '.join(unknown)}")
    if "name" not in data:
        raise ValueError("ingest entry is missing name")
    forward = data.get("forward", [])
    if not isinstance(forward, list):
        raise ValueError("ingest forward must be a list")
    return IngestPath(
        name=data["name"],
        forward=tuple(forward),
        srt_publish_passphrase=data.get("srt_publish_passphrase"),
    )


def relay_config_from_dict(data: Dict[str, Any]) -> RelayConfig:
    """Build a validated :class:`RelayConfig` from a JSON object."""
    if not isinstance(data, dict):
        raise ValueError("relay spec must be a JSON object")
    allowed = {
        "advertise_host",
        "listen_host",
        "rtmp_port",
        "srt_port",
        "srt_min_latency_ms",
        "api_port",
        "metrics_port",
        "ingest",
    }
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"unknown relay spec key(s): {', '.join(unknown)}")
    payload = dict(data)
    ingest = payload.pop("ingest", None)
    if not isinstance(ingest, list):
        raise ValueError("relay spec must include an ingest list")
    config = RelayConfig(**payload, ingest=tuple(ingest))
    return config


def load_relay_spec(path: Union[str, Path]) -> RelayConfig:
    """Read and validate a JSON relay specification file."""
    spec_path = Path(path)
    try:
        text = spec_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"could not read relay spec: {exc}") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid relay spec JSON: {exc.msg} at line {exc.lineno}") from None
    return relay_config_from_dict(data)


def publish_endpoints(config: RelayConfig) -> List[Dict[str, Any]]:
    """Return publish URLs for OBS, Moblin, Larix and other encoders.

    The passphrase is never included in returned URLs. Callers can check
    ``srt_passphrase_required`` and ask the user to enter the configured value.
    """
    endpoints: List[Dict[str, Any]] = []
    rtmp_host = _host_port(config.advertise_host, config.rtmp_port)
    srt_host = _host_port(config.advertise_host, config.srt_port)
    for path in config.ingest:
        endpoints.append(
            {
                "name": path.name,
                "rtmp_url": f"rtmp://{rtmp_host}/{path.name}",
                "obs_rtmp_server": f"rtmp://{rtmp_host}/",
                "obs_stream_key": path.name,
                "srt_url": (
                    f"srt://{srt_host}?streamid=publish:{path.name}"
                    f"&latency={config.srt_min_latency_ms}"
                ),
                "srt_passphrase_required": path.srt_publish_passphrase is not None,
                "forward_destination_count": len(path.forward),
            }
        )
    return endpoints


def redact_forward_url(url: str) -> str:
    """Mask passwords, stream keys, streamid and passphrases in a forward URL."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in _REDACT_SCHEMES:
        return mask_secret(url)
    netloc = mask_userinfo(parts.netloc)
    query = urlencode(
        [
            (key, mask_secret(value) if key.lower() in SECRET_PARAMS else value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
        ],
        safe="*",
    )
    fragment = mask_secret(parts.fragment) if parts.fragment else ""
    if scheme in ("rtmp", "rtmps") and parts.fragment:
        # MediaMTX RTMP forward format is rtmp://host/app#streamKey.
        fragment = mask_secret(parts.fragment)
    return urlunsplit((parts.scheme, netloc, parts.path, query, fragment))


def relay_summary(config: RelayConfig) -> Dict[str, Any]:
    """Return a log-safe summary with publish endpoints and redacted forwards."""
    return {
        "advertise_host": config.advertise_host,
        "listen_host": config.listen_host,
        "api_url": f"http://{_host_port('127.0.0.1', config.api_port)}",
        "metrics_url": f"http://{_host_port('127.0.0.1', config.metrics_port)}",
        "ingest_count": len(config.ingest),
        "endpoints": publish_endpoints(config),
        "paths": [
            {
                "name": path.name,
                "forward_destinations": [redact_forward_url(url) for url in path.forward],
                "srt_passphrase_required": path.srt_publish_passphrase is not None,
            }
            for path in config.ingest
        ],
    }


def private_phone_ip(value: str) -> str:
    """Accept an exact LAN or private overlay endpoint, never a subnet or a public host."""
    if isinstance(value, str):
        try:
            address = ipaddress.ip_address(value.strip())
        except ValueError:
            pass
        else:
            ranges = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7")
            if "%" not in value and any(address in ipaddress.ip_network(net) for net in ranges):
                return str(address)
    raise ValueError("Enter one private Wi-Fi or VPN IP address for the phone.")


def build_mediamtx_config(config: RelayConfig, *, phone_ip: Optional[str] = None) -> Dict[str, Any]:
    """Return the MediaMTX configuration dictionary for ``config``."""
    listen = config.listen_host
    paths: Dict[str, Any] = {}
    for path in config.ingest:
        entry: Dict[str, Any] = {"source": "publisher"}
        if path.srt_publish_passphrase is not None:
            entry["srtPublishPassphrase"] = path.srt_publish_passphrase
        if path.forward:
            entry["forward"] = [{"dest": url} for url in path.forward]
        paths[path.name] = entry

    result = {
        "authMethod": "internal",
        "authInternalUsers": [
            {
                "user": "any",
                "pass": "",
                "ips": [],
                "permissions": [
                    {"action": "publish", "path": ""},
                    {"action": "read", "path": ""},
                ],
            },
            {
                "user": "any",
                "pass": "",
                "ips": ["127.0.0.1", "::1"],
                "permissions": [
                    {"action": "api"},
                    {"action": "metrics"},
                ],
            },
        ],
        "ui": False,
        "rtsp": False,
        "rtmp": True,
        "rtmpEncryption": "no",
        "rtmpAddress": _host_port(listen, config.rtmp_port),
        "hls": False,
        "webrtc": False,
        "srt": True,
        "srtAddress": _host_port(listen, config.srt_port),
        "srtMinLatency": f"{config.srt_min_latency_ms}ms",
        "moq": False,
        "playback": False,
        "api": True,
        "apiAddress": _host_port("127.0.0.1", config.api_port),
        "metrics": True,
        "metricsAddress": _host_port("127.0.0.1", config.metrics_port),
        "paths": paths,
    }

    if phone_ip is not None:
        sender = private_phone_ip(phone_ip)
        if any(path.forward for path in config.ingest):
            raise ValueError("The private phone profile does not forward streams.")
        if listen != "0.0.0.0":
            raise ValueError("Local OBS playback requires the default relay listener.")
        result["rtmp"] = False
        for entry in paths.values():
            entry["overridePublisher"] = False
        result["authInternalUsers"] = [
            {"user": "any", "pass": "", "ips": [sender], "permissions": [{"action": "publish", "path": ""}]},
            {"user": "any", "pass": "", "ips": ["127.0.0.1", "::1"],
             "permissions": [{"action": "read", "path": ""}, {"action": "api"}, {"action": "metrics"}]},
        ]
    return result


def _yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("YAML output does not support non-finite numbers")
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    raise ValueError(f"unsupported YAML value type: {type(value).__name__}")


def _yaml_lines(value: Any, indent: int, out: List[str]) -> None:
    pad = " " * indent
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or not re.match(r"^[A-Za-z0-9_.-]+$", key):
                raise ValueError(f"unsupported YAML key: {key!r}")
            if isinstance(item, dict):
                if item:
                    out.append(f"{pad}{key}:")
                    _yaml_lines(item, indent + 2, out)
                else:
                    out.append(f"{pad}{key}: {{}}")
            elif isinstance(item, list):
                if item:
                    out.append(f"{pad}{key}:")
                    _yaml_lines(item, indent + 2, out)
                else:
                    out.append(f"{pad}{key}: []")
            else:
                out.append(f"{pad}{key}: {_yaml_scalar(item)}")
        return
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                if not item:
                    out.append(f"{pad}- {{}}")
                    continue
                items = list(item.items())
                first_key, first_value = items[0]
                if not isinstance(first_key, str) or not re.match(r"^[A-Za-z0-9_.-]+$", first_key):
                    raise ValueError(f"unsupported YAML key: {first_key!r}")
                if isinstance(first_value, (dict, list)):
                    out.append(f"{pad}- {first_key}:")
                    _yaml_lines(first_value, indent + 4, out)
                else:
                    out.append(f"{pad}- {first_key}: {_yaml_scalar(first_value)}")
                for key, nested in items[1:]:
                    if not isinstance(key, str) or not re.match(r"^[A-Za-z0-9_.-]+$", key):
                        raise ValueError(f"unsupported YAML key: {key!r}")
                    if isinstance(nested, dict):
                        if nested:
                            out.append(f"{pad}  {key}:")
                            _yaml_lines(nested, indent + 4, out)
                        else:
                            out.append(f"{pad}  {key}: {{}}")
                    elif isinstance(nested, list):
                        if nested:
                            out.append(f"{pad}  {key}:")
                            _yaml_lines(nested, indent + 4, out)
                        else:
                            out.append(f"{pad}  {key}: []")
                    else:
                        out.append(f"{pad}  {key}: {_yaml_scalar(nested)}")
            elif isinstance(item, list):
                out.append(f"{pad}-")
                _yaml_lines(item, indent + 2, out)
            else:
                out.append(f"{pad}- {_yaml_scalar(item)}")
        return
    out.append(f"{pad}{_yaml_scalar(value)}")


def render_mediamtx_yaml(config: RelayConfig, *, phone_ip: Optional[str] = None) -> str:
    """Render a deterministic MediaMTX YAML configuration."""
    data = build_mediamtx_config(config, phone_ip=phone_ip)
    lines: List[str] = [
        "# Generated by StreamKit. Contains forward stream keys if configured.",
        "# Keep this file private and set permissions to 600 where supported.",
    ]
    _yaml_lines(data, 0, lines)
    return "\n".join(lines) + "\n"


def write_mediamtx_config(
    config: RelayConfig, path: Union[str, Path], force: bool = False, *, phone_ip: Optional[str] = None
) -> Path:
    """Write the generated MediaMTX YAML file, refusing to clobber by default."""
    target = Path(path)
    if target.exists() and not force:
        raise ValueError(f"refusing to overwrite existing file: {target} (use force to replace it)")
    if not target.parent.exists():
        raise ValueError(f"output directory does not exist: {target.parent}")
    content = render_mediamtx_yaml(config, phone_ip=phone_ip)
    fd, temp_name = tempfile.mkstemp(prefix=".streamkit-mediamtx-", suffix=".yml", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        try:
            os.chmod(temp_name, 0o600)
        except OSError:
            pass
        os.replace(temp_name, target)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return target
