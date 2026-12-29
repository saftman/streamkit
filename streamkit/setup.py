"""Guided first-run setup for StreamKit IRL streaming.

Defines a validated setup configuration, builds a MediaMTX relay config and a
ReliabilityConfig from it, generates copyable ingest instructions, verifies the
setup with real local probes, and exports secret-free configuration/diagnostic
reports. It never invents connectivity results or puts private stream keys or
passwords into public URLs, safe exports or diagnostic reports.
"""

from __future__ import annotations

import json
import math
import os
import platform
import secrets
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from . import __version__
from .health import get_health
from .ingest import mask_secret
from .obs import ws_url
from .obs_probe import ObsProbeResult, probe_obs
from .relay_config import (
    IngestPath,
    RelayConfig,
    publish_endpoints,
    render_mediamtx_yaml,
    write_mediamtx_config,
)
from .reliability import ReliabilityConfig, DEFAULT_SCENE_MAP

DEPLOYMENTS: Dict[str, Dict[str, Any]] = {
    "local": {
        "label": "Run on this computer",
        "description": "Install MediaMTX and StreamKit on the computer you use for streaming.",
        "default_advertise_host": "127.0.0.1",
        "default_listen_host": "0.0.0.0",
        "guide": "docs/guides/windows-home-hosting.md",
        "notes": [
            "A phone or hardware encoder on the same Wi-Fi needs this computer's LAN address, for example 192.168.1.20, not 127.0.0.1.",
            "Allow the RTMP and SRT ports in the firewall on this computer.",
        ],
    },
    "home_server": {
        "label": "Home server",
        "description": "Run MediaMTX on a home server or small computer on your network.",
        "default_advertise_host": "192.168.1.20",
        "default_listen_host": "0.0.0.0",
        "guide": "docs/guides/windows-home-hosting.md",
        "notes": [
            "Use the home server's LAN address for devices on the same network.",
            "For remote encoders, set up port forwarding on your router and use a dynamic DNS name or public address. StreamKit does not configure your router.",
        ],
    },
    "vps": {
        "label": "VPS or cloud server",
        "description": "Run MediaMTX on a Linux VPS with a public address.",
        "default_advertise_host": "relay.example.com",
        "default_listen_host": "0.0.0.0",
        "guide": "docs/guides/linux-vps-hosting.md",
        "notes": [
            "Open the RTMP and SRT ports in the VPS firewall or cloud security group.",
            "Keep the MediaMTX API and metrics ports on loopback and use SSH tunneling if you need them from another computer.",
        ],
    },
    "hybrid": {
        "label": "Hybrid setup",
        "description": "Run MediaMTX on a server or home server and stream with OBS on another computer.",
        "default_advertise_host": "relay.example.com",
        "default_listen_host": "0.0.0.0",
        "guide": "docs/guides/first-stream.md",
        "notes": [
            "The relay address must be reachable from the encoder and from OBS.",
            "Keep the OBS WebSocket host on 127.0.0.1 when OBS and StreamKit run on the same computer.",
        ],
    },
}

SOURCES: Dict[str, Dict[str, Any]] = {
    "smartphone": {
        "label": "Smartphone",
        "description": "Use IRL Pro, Moblin, Larix Broadcaster or another phone encoder with RTMP or SRT.",
        "encoder_profiles": ["moblin", "larix", "generic-rtmp-srt"],
        "default_protocol": "srt",
        "guide": "docs/guides/smartphone-encoder.md",
        "notes": [
            "SRT is recommended for mobile networks. RTMP is simpler and works on more apps.",
            "SRTLA needs a separate SRTLA receiver that outputs SRT; this generated relay does not terminate SRTLA directly.",
        ],
    },
    "hardware_encoder": {
        "label": "Hardware encoder",
        "description": "Use a dedicated hardware encoder that supports RTMP or SRT.",
        "encoder_profiles": ["generic-rtmp-srt"],
        "default_protocol": "srt",
        "guide": "docs/guides/smartphone-encoder.md",
        "notes": [
            "Check the encoder manual for RTMP or SRT support before you enter the ingest address.",
        ],
    },
    "obs": {
        "label": "OBS Studio",
        "description": "Send OBS Studio to the relay with a Custom RTMP or SRT output.",
        "encoder_profiles": ["obs"],
        "default_protocol": "rtmp",
        "guide": "docs/guides/obs-configuration.md",
        "notes": [
            "In OBS use Settings -> Stream -> Service: Custom with the RTMP server URL and stream key.",
            "Enable Tools -> WebSocket Server Settings so StreamKit can test the OBS connection and discover scenes.",
        ],
    },
    "custom_srt": {
        "label": "Custom SRT source",
        "description": "Use any encoder that accepts an srt:// publish URL.",
        "encoder_profiles": ["generic-rtmp-srt"],
        "default_protocol": "srt",
        "guide": "docs/guides/smartphone-encoder.md",
        "notes": ["Use the SRT URL with streamid=publish:<stream key> exactly as shown."],
    },
    "custom_rtmp": {
        "label": "Custom RTMP source",
        "description": "Use any encoder that accepts an rtmp:// server URL and stream key.",
        "encoder_profiles": ["generic-rtmp-srt"],
        "default_protocol": "rtmp",
        "guide": "docs/guides/obs-configuration.md",
        "notes": ["Use the RTMP server URL and stream key as two fields, or the full RTMP URL."],
    },
}

PROTOCOLS = ("rtmp", "srt")
STEP_KEYS: Tuple[str, ...] = ("deployment", "source", "ingest", "obs", "automation", "verify")
STEP_TITLES: Dict[str, str] = {
    "deployment": "Choose deployment type",
    "source": "Choose streaming source",
    "ingest": "Configure ingest",
    "obs": "Connect OBS",
    "automation": "Configure automation",
    "verify": "Verify setup",
}

_PATH_RE = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
_HOST_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:-")
_SECRET_FIELDS = ("stream_key", "backup_stream_key", "obs_password")


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _port(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not 1 <= value <= 65535:
        raise ValueError(f"{name} must be between 1 and 65535")
    return value


def _host(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    cleaned = value.strip()
    if cleaned != value:
        raise ValueError(f"{name} must not start or end with spaces")
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    if not cleaned or any(char not in _HOST_CHARS for char in cleaned):
        raise ValueError(
            f"{name} must be a hostname or IP address without a URL scheme, path or spaces"
        )
    if "://" in value or "/" in value:
        raise ValueError(f"{name} must be a hostname or IP address without a URL scheme or path")
    return cleaned


def _path_name(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    import re

    if not re.match(_PATH_RE, value):
        raise ValueError(
            f"{name} must start with a letter or digit and contain only letters, digits, underscore or hyphen (maximum 64 characters)"
        )
    return value


def _text(value: Any, name: str, *, max_len: int = 128) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"{name} must be at most {max_len} characters")
    return cleaned


def _host_port(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        return f"[{host}]:{port}"
    return f"{host}:{port}"


def generate_stream_key(prefix: str = "live") -> str:
    """Generate a random valid ingest path name (used as the stream key)."""
    if not isinstance(prefix, str) or not prefix or not prefix[0].isalnum():
        raise ValueError("prefix must start with a letter or digit")
    key = f"{prefix}-{secrets.token_hex(8)}"
    return _path_name(key, "generated stream key")


@dataclass(frozen=True)
class SetupConfig:
    deployment: str = "local"
    source: str = "obs"
    preferred_protocol: str = "rtmp"
    advertise_host: str = "127.0.0.1"
    listen_host: str = "0.0.0.0"
    rtmp_port: int = 1935
    srt_port: int = 8890
    srt_min_latency_ms: int = 120
    api_port: int = 9997
    metrics_port: int = 9998
    tunnel_monitoring: bool = False
    tunnel_api_port: Optional[int] = None
    stream_key: str = "main"
    backup_stream_key: Optional[str] = None
    obs_host: str = "127.0.0.1"
    obs_port: int = 4455
    obs_tls: bool = False
    obs_password: str = ""
    obs_control_enabled: bool = False
    live_scene: str = "Ingest"
    brb_scene: str = "BRB"
    connection_lost_scene: str = "Ingest Offline"
    reconnecting_scene: str = "Reconnecting"
    low_bitrate_kbps: float = 1000.0
    recovery_delay_s: float = 3.0
    completed_steps: Tuple[str, ...] = ()
    verified_at: Optional[float] = None
    _obs_password_set: bool = field(default=False, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.deployment, str) or self.deployment not in DEPLOYMENTS:
            raise ValueError(
                f"unsupported deployment type: {self.deployment!r} (choose from {', '.join(DEPLOYMENTS)})"
            )
        if not isinstance(self.source, str) or self.source not in SOURCES:
            raise ValueError(
                f"unsupported streaming source: {self.source!r} (choose from {', '.join(SOURCES)})"
            )
        protocol = self.preferred_protocol
        if not isinstance(protocol, str) or protocol.strip().lower() not in PROTOCOLS:
            raise ValueError("preferred_protocol must be 'rtmp' or 'srt'")
        object.__setattr__(self, "preferred_protocol", protocol.strip().lower())
        object.__setattr__(self, "advertise_host", _host(self.advertise_host, "advertise_host"))
        object.__setattr__(self, "listen_host", _host(self.listen_host, "listen_host"))
        object.__setattr__(self, "rtmp_port", _port(self.rtmp_port, "rtmp_port"))
        object.__setattr__(self, "srt_port", _port(self.srt_port, "srt_port"))
        object.__setattr__(self, "api_port", _port(self.api_port, "api_port"))
        object.__setattr__(self, "metrics_port", _port(self.metrics_port, "metrics_port"))
        if not isinstance(self.tunnel_monitoring, bool):
            raise ValueError("tunnel_monitoring must be true or false")
        if self.tunnel_api_port is not None:
            object.__setattr__(self, "tunnel_api_port", _port(self.tunnel_api_port, "tunnel_api_port"))
        if self.tunnel_monitoring and self.tunnel_api_port is None:
            raise ValueError("tunnel_api_port is required when tunnel_monitoring is enabled")
        if isinstance(self.srt_min_latency_ms, bool) or not isinstance(self.srt_min_latency_ms, int):
            raise ValueError("srt_min_latency_ms must be an integer")
        if not 1 <= self.srt_min_latency_ms <= 60000:
            raise ValueError("srt_min_latency_ms must be between 1 and 60000")
        relay_ports = [self.rtmp_port, self.srt_port, self.api_port, self.metrics_port]
        if len(set(relay_ports)) != len(relay_ports):
            raise ValueError("rtmp_port, srt_port, api_port and metrics_port must be different")
        object.__setattr__(self, "stream_key", _path_name(self.stream_key, "stream_key"))
        backup = self.backup_stream_key
        if backup is not None and backup == "":
            backup = None
        if backup is not None:
            backup = _path_name(backup, "backup_stream_key")
            if backup == self.stream_key:
                raise ValueError("backup_stream_key must differ from stream_key")
        object.__setattr__(self, "backup_stream_key", backup)
        object.__setattr__(self, "obs_host", _host(self.obs_host, "obs_host"))
        object.__setattr__(self, "obs_port", _port(self.obs_port, "obs_port"))
        if not isinstance(self.obs_tls, bool):
            raise ValueError("obs_tls must be true or false")
        if not isinstance(self.obs_password, str):
            raise ValueError("obs_password must be a string")
        if len(self.obs_password) > 256:
            raise ValueError("obs_password must be at most 256 characters")
        if any(char in self.obs_password for char in ("\r", "\n")):
            raise ValueError("obs_password must not contain line breaks")
        if not isinstance(self.obs_control_enabled, bool):
            raise ValueError("obs_control_enabled must be true or false")
        object.__setattr__(self, "live_scene", _text(self.live_scene, "live_scene"))
        object.__setattr__(self, "brb_scene", _text(self.brb_scene, "brb_scene"))
        object.__setattr__(
            self, "connection_lost_scene", _text(self.connection_lost_scene, "connection_lost_scene")
        )
        object.__setattr__(
            self, "reconnecting_scene", _text(self.reconnecting_scene, "reconnecting_scene")
        )
        low = _finite(self.low_bitrate_kbps, "low_bitrate_kbps")
        if low <= 0:
            raise ValueError("low_bitrate_kbps must be positive")
        recovery = _finite(self.recovery_delay_s, "recovery_delay_s")
        if recovery < 0:
            raise ValueError("recovery_delay_s must not be negative")
        object.__setattr__(self, "low_bitrate_kbps", low)
        object.__setattr__(self, "recovery_delay_s", recovery)
        steps = self.completed_steps
        if isinstance(steps, str) or not isinstance(steps, (tuple, list)):
            raise ValueError("completed_steps must be a list of step names")
        cleaned_steps: List[str] = []
        for step in steps:
            if not isinstance(step, str) or step not in STEP_KEYS:
                raise ValueError(f"unknown setup step: {step!r}")
            if step not in cleaned_steps:
                cleaned_steps.append(step)
        object.__setattr__(self, "completed_steps", tuple(cleaned_steps))
        if self.verified_at is not None:
            verified = _finite(self.verified_at, "verified_at")
            if verified < 0:
                raise ValueError("verified_at must not be negative")
            object.__setattr__(self, "verified_at", verified)
            if "verify" not in cleaned_steps:
                object.__setattr__(self, "completed_steps", tuple(cleaned_steps + ["verify"]))
        object.__setattr__(self, "_obs_password_set", bool(self.obs_password))

    # -- serialization ------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": 1,
            "deployment": self.deployment,
            "source": self.source,
            "preferred_protocol": self.preferred_protocol,
            "advertise_host": self.advertise_host,
            "listen_host": self.listen_host,
            "rtmp_port": self.rtmp_port,
            "srt_port": self.srt_port,
            "srt_min_latency_ms": self.srt_min_latency_ms,
            "api_port": self.api_port,
            "metrics_port": self.metrics_port,
            "tunnel_monitoring": self.tunnel_monitoring,
            "tunnel_api_port": self.tunnel_api_port,
            "stream_key": self.stream_key,
            "backup_stream_key": self.backup_stream_key,
            "obs_host": self.obs_host,
            "obs_port": self.obs_port,
            "obs_tls": self.obs_tls,
            "obs_password": self.obs_password,
            "obs_control_enabled": self.obs_control_enabled,
            "live_scene": self.live_scene,
            "brb_scene": self.brb_scene,
            "connection_lost_scene": self.connection_lost_scene,
            "reconnecting_scene": self.reconnecting_scene,
            "low_bitrate_kbps": self.low_bitrate_kbps,
            "recovery_delay_s": self.recovery_delay_s,
            "completed_steps": list(self.completed_steps),
            "verified_at": self.verified_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SetupConfig":
        if not isinstance(data, Mapping):
            raise ValueError("setup config must be a JSON object")
        allowed = set(cls.__dataclass_fields__) - {"_obs_password_set"} | {"version"}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise ValueError(f"unknown setup config key(s): {', '.join(unknown)}")
        if "version" in data and data["version"] != 1:
            raise ValueError(f"unsupported setup config version: {data['version']!r}")
        payload = dict(data)
        payload.pop("version", None)
        completed = payload.get("completed_steps", ())
        if isinstance(completed, list):
            payload["completed_steps"] = tuple(completed)
        return cls(**payload)

    # -- secret-free views --------------------------------------------------
    def safe_export(self) -> Dict[str, Any]:
        """Share setup choices without disclosing keys, addresses or scene names."""
        summary = _redacted_config_summary(self)
        for key in ("stream_key", "backup_stream_key", "obs_password"):
            summary[key + "_configured"] = bool(summary.pop(key))
        return {
            "version": 1,
            "secrets_included": False,
            "note": "Shareable summary only. Re-enter addresses, scene names and credentials locally.",
            "config": summary,
            "endpoints": redacted_endpoints(self),
        }

    def with_completed(self, *steps: str) -> "SetupConfig":
        merged = list(self.completed_steps)
        for step in steps:
            if step not in STEP_KEYS:
                raise ValueError(f"unknown setup step: {step!r}")
            if step not in merged:
                merged.append(step)
        return replace(self, completed_steps=tuple(merged))

    def with_verification(self, ok: bool, now: Optional[float] = None) -> "SetupConfig":
        if ok:
            timestamp = time.time() if now is None else _finite(now, "now")
            return replace(self, completed_steps=tuple(dict.fromkeys(self.completed_steps + ("verify",))), verified_at=timestamp)
        cleared = tuple(step for step in self.completed_steps if step != "verify")
        return replace(self, completed_steps=cleared, verified_at=None)

    # -- derived configuration ---------------------------------------------
    def relay_config(self) -> RelayConfig:
        paths = [IngestPath(name=self.stream_key)]
        if self.backup_stream_key is not None:
            paths.append(IngestPath(name=self.backup_stream_key))
        return RelayConfig(
            advertise_host=self.advertise_host,
            listen_host=self.listen_host,
            rtmp_port=self.rtmp_port,
            srt_port=self.srt_port,
            srt_min_latency_ms=self.srt_min_latency_ms,
            api_port=self.api_port,
            metrics_port=self.metrics_port,
            ingest=tuple(paths),
        )

    def reliability_config(self) -> ReliabilityConfig:
        scene_map = dict(DEFAULT_SCENE_MAP)
        scene_map.update(
            {
                "starting": self.reconnecting_scene,
                "reconnecting": self.connection_lost_scene,
                "live": self.live_scene,
                "failover": self.live_scene,
                "brb": self.brb_scene,
                "degraded": "Ingest Low-bitrate",
                "stopped": "Stream Ended",
            }
        )
        backups: Tuple[str, ...] = (self.backup_stream_key,) if self.backup_stream_key else ()
        return ReliabilityConfig(
            primary_source=self.stream_key,
            backup_sources=backups,
            low_bitrate_kbps=self.low_bitrate_kbps,
            recovery_delay_s=self.recovery_delay_s,
            failover_enabled=bool(backups),
            failback_enabled=bool(backups),
            scene_map=scene_map,
        )

    def obs_ws_url(self) -> str:
        return ws_url(self.obs_host, self.obs_port, tls=self.obs_tls)

    def progress(self) -> Dict[str, Any]:
        steps = [
            {"key": key, "title": STEP_TITLES[key], "complete": key in self.completed_steps}
            for key in STEP_KEYS
        ]
        completed = sum(1 for step in steps if step["complete"])
        return {
            "steps": steps,
            "completed": completed,
            "total": len(steps),
            "percent": round(completed * 100.0 / len(steps)),
        }


# -- endpoints and instructions --------------------------------------------


def ingest_endpoints(
    config: SetupConfig, *, reveal: bool = False, full_redact: bool = False
) -> Dict[str, Any]:
    """Build RTMP/SRT ingest endpoints. Secrets are masked unless reveal=True."""
    if not isinstance(config, SetupConfig):
        raise ValueError("config must be a SetupConfig")
    rtmp_host = _host_port(config.advertise_host, config.rtmp_port)
    srt_host = _host_port(config.advertise_host, config.srt_port)

    def key_text(key: str) -> str:
        if reveal:
            return key
        if full_redact:
            return "***"
        return mask_secret(key)

    def one(name: str) -> Dict[str, Any]:
        shown = key_text(name)
        return {
            "name": name if reveal else shown,
            "rtmp_url": f"rtmp://{rtmp_host}/{shown}",
            "obs_rtmp_server": f"rtmp://{rtmp_host}/",
            "obs_stream_key": shown,
            "srt_url": f"srt://{srt_host}?streamid=publish:{shown}&latency={config.srt_min_latency_ms}",
            "srt_host": config.advertise_host,
            "srt_port": config.srt_port,
            "srt_latency_ms": config.srt_min_latency_ms,
            "rtmp_port": config.rtmp_port,
        }

    primary = one(config.stream_key)
    backup = one(config.backup_stream_key) if config.backup_stream_key is not None else None
    return {"primary": primary, "backup": backup}


def redacted_endpoints(config: SetupConfig) -> Dict[str, Any]:
    safe = replace(config, advertise_host=_shared_host(config.advertise_host))
    return ingest_endpoints(safe, reveal=False, full_redact=True)


def test_stream_instructions(config: SetupConfig, *, reveal: bool = False) -> List[str]:
    """Return short test-stream steps. Never includes secrets unless reveal=True."""
    endpoints = ingest_endpoints(config, reveal=reveal)
    primary = endpoints["primary"]
    source_info = SOURCES[config.source]
    steps: List[str] = [
        "Start MediaMTX with the generated config on the relay host: mediamtx mediamtx.yml",
    ]
    if config.source == "obs":
        steps.append(
            "In OBS open Settings -> Stream, choose Service: Custom, enter server "
            f"{primary['obs_rtmp_server']} and stream key {primary['obs_stream_key']}."
        )
        steps.append(
            "In OBS open Tools -> WebSocket Server Settings, enable the WebSocket server, and use the same host, port and password in StreamKit."
        )
    elif config.source in ("smartphone", "hardware_encoder"):
        if config.preferred_protocol == "srt":
            steps.append(
                f"Open {source_info['label']} stream settings and enter the SRT URL {primary['srt_url']}."
            )
        else:
            steps.append(
                f"Open {source_info['label']} stream settings and enter RTMP server {primary['obs_rtmp_server']} with stream key {primary['obs_stream_key']}."
            )
        if config.source == "smartphone":
            steps.append(
                "For IRL Pro, Moblin or Larix choose SRT or RTMP. Use a private LAN or VPN. BELABOX and SRTLA need a separate SRTLA receiver that sends SRT to this relay."
            )
    else:
        if config.preferred_protocol == "srt":
            steps.append(f"Enter this SRT publish URL in your encoder: {primary['srt_url']}")
        else:
            steps.append(
                f"Enter RTMP server {primary['obs_rtmp_server']} and stream key {primary['obs_stream_key']} in your encoder."
            )
    steps.extend(
        [
            "Start a short test stream from the encoder.",
            f"Check the relay API on the relay host: http://127.0.0.1:{config.api_port}/v3/paths/list. "
            f"The configured path {primary['name'] if reveal else '(stream key hidden)'} should show ready: true.",
            "Run StreamKit setup verify again to confirm ingest, OBS and server checks pass.",
        ]
    )
    return steps


def public_setup_payload(config: SetupConfig, *, configured: bool = True) -> Dict[str, Any]:
    """Return the secret-free setup state used by the dashboard API."""
    if not isinstance(config, SetupConfig):
        raise ValueError("config must be a SetupConfig")
    return {
        "configured": bool(configured),
        "config": {
            "deployment": config.deployment,
            "source": config.source,
            "preferred_protocol": config.preferred_protocol,
            "advertise_host": config.advertise_host,
            "listen_host": config.listen_host,
            "rtmp_port": config.rtmp_port,
            "srt_port": config.srt_port,
            "srt_min_latency_ms": config.srt_min_latency_ms,
            "api_port": config.api_port,
            "metrics_port": config.metrics_port,
            "tunnel_monitoring": config.tunnel_monitoring,
            "tunnel_api_port": config.tunnel_api_port,
            "stream_key_masked": mask_secret(config.stream_key),
            "stream_key_configured": True,
            "backup_stream_key_masked": (
                mask_secret(config.backup_stream_key) if config.backup_stream_key is not None else None
            ),
            "obs_host": config.obs_host,
            "obs_port": config.obs_port,
            "obs_tls": config.obs_tls,
            "obs_password_configured": bool(config.obs_password),
            "obs_control_enabled": config.obs_control_enabled,
            "live_scene": config.live_scene,
            "brb_scene": config.brb_scene,
            "connection_lost_scene": config.connection_lost_scene,
            "reconnecting_scene": config.reconnecting_scene,
            "low_bitrate_kbps": config.low_bitrate_kbps,
            "recovery_delay_s": config.recovery_delay_s,
            "completed_steps": list(config.completed_steps),
            "verified_at": config.verified_at,
        },
        "progress": config.progress(),
        "endpoints": ingest_endpoints(config, reveal=False),
        "obs_ws_url": config.obs_ws_url(),
        "deployment_instructions": deployment_instructions(config),
        "options": {
            "deployments": [
                {
                    "key": key,
                    "label": info["label"],
                    "description": info["description"],
                    "guide": info["guide"],
                }
                for key, info in DEPLOYMENTS.items()
            ],
            "sources": [
                {
                    "key": key,
                    "label": info["label"],
                    "description": info["description"],
                    "default_protocol": info["default_protocol"],
                    "encoder_profiles": list(info["encoder_profiles"]),
                    "guide": info["guide"],
                }
                for key, info in SOURCES.items()
            ],
            "protocols": list(PROTOCOLS),
            "steps": [{"key": key, "title": STEP_TITLES[key]} for key in STEP_KEYS],
        },
    }


def deployment_instructions(config: SetupConfig) -> List[str]:
    info = DEPLOYMENTS[config.deployment]
    steps: List[str] = []
    if config.deployment == "local":
        steps.append("Install MediaMTX on this computer and start it with the generated mediamtx.yml.")
        steps.append(
            "The dashboard is local only. Keep it on 127.0.0.1; do not expose port 8765 to the internet."
        )
    elif config.deployment == "home_server":
        steps.append("Run MediaMTX on the home server with the generated mediamtx.yml.")
        steps.append("Allow RTMP and SRT in the home server firewall, and use the server's LAN address.")
    elif config.deployment == "vps":
        steps.append("Copy the generated mediamtx.yml to the VPS and start MediaMTX there.")
        steps.append("Allow RTMP and SRT in the VPS firewall or cloud security group.")
        steps.append("Keep the MediaMTX API and metrics ports on loopback and use an SSH tunnel if needed.")
    else:
        steps.append("Run MediaMTX on the server and start it with the generated mediamtx.yml.")
        steps.append("Make sure the encoder and OBS computer can reach the relay address.")
    return steps + list(info.get("notes", []))


# -- safe updates and storage ----------------------------------------------


_NON_SECRET_UPDATE_FIELDS = {
    "deployment",
    "source",
    "preferred_protocol",
    "advertise_host",
    "listen_host",
    "rtmp_port",
    "srt_port",
    "srt_min_latency_ms",
    "api_port",
    "metrics_port",
    "tunnel_monitoring",
    "tunnel_api_port",
    "obs_host",
    "obs_port",
    "obs_tls",
    "obs_control_enabled",
    "live_scene",
    "brb_scene",
    "connection_lost_scene",
    "reconnecting_scene",
    "low_bitrate_kbps",
    "recovery_delay_s",
}


def apply_setup_update(base: SetupConfig, payload: Mapping[str, Any]) -> SetupConfig:
    """Apply a partial edit from the API/UI. Omitted secrets keep their saved value."""
    if not isinstance(payload, Mapping):
        raise ValueError("setup update must be a JSON object")
    allowed = _NON_SECRET_UPDATE_FIELDS | {
        "stream_key",
        "backup_stream_key",
        "obs_password",
        "clear_obs_password",
        "completed_steps",
        "version",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown setup field(s): {', '.join(unknown)}")
    if "version" in payload and payload["version"] != 1:
        raise ValueError("unsupported setup config version")
    data = base.to_dict()
    data.pop("version", None)
    for key in _NON_SECRET_UPDATE_FIELDS:
        if key in payload:
            data[key] = payload[key]
    if "stream_key" in payload:
        value = payload["stream_key"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError("stream_key must be a non-empty string")
        if "*" in value:
            raise ValueError("stream_key must be a real key, not a masked value")
        data["stream_key"] = value.strip()
    if "backup_stream_key" in payload:
        value = payload["backup_stream_key"]
        if value is None or value == "":
            data["backup_stream_key"] = None
        else:
            if not isinstance(value, str) or "*" in value:
                raise ValueError("backup_stream_key must be a real key or null")
            data["backup_stream_key"] = value.strip()
    if "obs_password" in payload:
        value = payload["obs_password"]
        if value is None:
            data["obs_password"] = ""
        elif not isinstance(value, str):
            raise ValueError("obs_password must be a string")
        else:
            data["obs_password"] = value
    if payload.get("clear_obs_password") is True:
        data["obs_password"] = ""
    if "completed_steps" in payload:
        data["completed_steps"] = payload["completed_steps"]
    elif "completed_steps" not in payload:
        data["completed_steps"] = list(base.completed_steps)
    updated = SetupConfig.from_dict(data)
    # Editing any setting invalidates an earlier successful verification.
    settings_changed = any(
        getattr(updated, field_name) != getattr(base, field_name)
        for field_name in data
        if field_name in _NON_SECRET_UPDATE_FIELDS or field_name in _SECRET_FIELDS
    )
    if settings_changed:
        updated = updated.with_verification(False)
    elif base.verified_at is not None and updated.verified_at is None:
        updated = replace(updated, verified_at=base.verified_at)
    return updated


class SetupStoreError(ValueError):
    """Raised when the local setup file is invalid or cannot be read."""


class SetupStore:
    """Private JSON storage for setup state, with atomic writes."""

    def __init__(self, path: Optional[Union[os.PathLike, str]] = None) -> None:
        self.path = Path(path) if path is not None else Path.home() / ".streamkit" / "setup.json"
        self._lock = threading.RLock()

    def load(self) -> Optional[SetupConfig]:
        with self._lock:
            if not self.path.exists():
                return None
            try:
                raw = self.path.read_text(encoding="utf-8")
                data = json.loads(raw)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SetupStoreError(f"cannot read setup file {self.path}: {exc}") from None
            try:
                return SetupConfig.from_dict(data)
            except ValueError as exc:
                raise SetupStoreError(f"invalid setup file {self.path}: {exc}") from None

    def save(self, config: SetupConfig) -> None:
        if not isinstance(config, SetupConfig):
            raise ValueError("config must be a SetupConfig")
        with self._lock:
            payload = config.to_dict()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(
                prefix=".streamkit-setup-", suffix=".json", dir=str(self.path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    json.dump(payload, handle, ensure_ascii=False, indent=2)
                    handle.write("\n")
                try:
                    os.chmod(temp_name, 0o600)
                except OSError:
                    pass
                os.replace(temp_name, self.path)
            except Exception:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise


# -- derived config helpers -------------------------------------------------


def build_relay_config(config: SetupConfig) -> RelayConfig:
    return config.relay_config()


def build_reliability_config(config: SetupConfig) -> ReliabilityConfig:
    return config.reliability_config()


def render_relay_yaml(config: SetupConfig, *, phone_ip: Optional[str] = None) -> str:
    return render_mediamtx_yaml(config.relay_config(), phone_ip=phone_ip)


def write_setup_relay(config: SetupConfig, path: Union[str, Path], force: bool = False) -> Path:
    return write_mediamtx_config(config.relay_config(), path, force=force)


# -- verification -----------------------------------------------------------


def _check(key: str, label: str, status: str, detail: str, data: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "status": status,
        "detail": detail,
        "data": dict(data or {}),
    }


def _tcp_probe(host: str, port: int, timeout: float) -> Tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "connected"
    except socket.timeout:
        return False, f"timed out connecting to {_host_port(host, port)}"
    except ConnectionRefusedError:
        return False, f"connection refused at {_host_port(host, port)}"
    except socket.gaierror:
        return False, f"host {host!r} could not be resolved"
    except OSError as exc:
        return False, f"{_host_port(host, port)}: {exc}"


def _probe_relay_api(
    port: int, timeout: float, expected_paths: Sequence[str] = ()
) -> Tuple[bool, str, Dict[str, Any]]:
    url = f"http://127.0.0.1:{port}/v3/paths/list"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return False, f"cannot reach the MediaMTX API at {url}: {exc}", {}
    if not isinstance(data, dict):
        return False, f"MediaMTX API at {url} returned an unexpected response", {}
    items = data.get("items", [])
    if not isinstance(items, list):
        return False, f"MediaMTX API at {url} returned an unexpected response", {}
    names = [item.get("name") for item in items if isinstance(item, dict) and isinstance(item.get("name"), str)]
    ready = [item.get("name") for item in items if isinstance(item, dict) and item.get("ready") is True]
    # Never return raw path names: path names are stream keys treated as secrets.
    data_out: Dict[str, Any] = {
        "path_count": len(items),
        "ready_count": len(ready),
    }
    detail = f"MediaMTX API responded with {len(items)} path(s); {len(ready)} ready."
    if expected_paths:
        configured_ready = any(name in ready for name in expected_paths)
        data_out["configured_path_present"] = any(name in names for name in expected_paths)
        data_out["configured_path_ready"] = configured_ready
        detail += " The configured ingest path is ready." if configured_ready else " The configured ingest path is not ready yet."
    return True, detail, data_out


def _troubleshooting_for(check: Dict[str, Any], config: SetupConfig) -> List[str]:
    key = check["key"]
    code = (check.get("data") or {}).get("error_code")
    hints: List[str] = []
    if key == "configuration":
        hints.append("Run 'streamkit setup show --config <file>' to inspect the saved values.")
        hints.append("Check host names and ports: ports must be between 1 and 65535 and must not clash.")
    elif key == "server_availability":
        hints.append("Install MediaMTX and start it with the generated mediamtx.yml on the relay host.")
        hints.append("Check that MediaMTX is running and the API port in the setup matches the config.")
        hints.append("On a remote server run the check on the server itself or use an SSH tunnel to the loopback API port.")
    elif key == "ingest_connectivity":
        if config.preferred_protocol == "srt":
            hints.append("SRT uses UDP. Allow the SRT port in the firewall and test with a real encoder stream.")
            hints.append("Confirm the encoder uses the same host, SRT port and streamid=publish:<stream key>.")
        else:
            hints.append("Check that MediaMTX is running on the relay host and RTMP is enabled in the generated config.")
            hints.append("Allow the RTMP port in the firewall or cloud security group.")
            hints.append("If the encoder is on another device, use the relay's LAN or public address, not 127.0.0.1.")
    elif key == "obs_connectivity":
        if code in ("auth_required", "auth_failed"):
            hints.append("Open OBS -> Tools -> WebSocket Server Settings and check the password.")
            hints.append("Enter the same password in StreamKit and test again.")
        elif code == "connection_refused":
            hints.append("Start OBS and enable Tools -> WebSocket Server Settings -> Enable WebSocket server.")
            hints.append("Check the OBS host and port (default 4455). OBS and StreamKit must be able to reach each other.")
        elif code == "host_not_found":
            hints.append("Check the OBS host name or IP address. Use 127.0.0.1 when OBS runs on this computer.")
        elif code == "timeout":
            hints.append("Check that OBS is running and not blocked by a firewall or VPN.")
            hints.append("Confirm OBS listens on the selected WebSocket port.")
        elif code == "tls_error":
            hints.append("OBS uses a self-signed certificate by default. Use ws:// unless you installed a trusted certificate, or enable wss only with a trusted certificate.")
        else:
            hints.append("Open OBS -> Tools -> WebSocket Server Settings and enable the WebSocket server.")
            hints.append("Check the OBS host, port and password, then test again.")
    if not hints:
        hints.append("Review the check detail and the troubleshooting guide at docs/guides/troubleshooting.md.")
    return hints


def verify_setup(
    config: SetupConfig,
    *,
    probe: bool = True,
    timeout: float = 1.5,
    now: Optional[float] = None,
    obs_probe: Callable[..., ObsProbeResult] = probe_obs,
) -> Dict[str, Any]:
    """Run setup checks. Real network probes are used unless probe=False."""
    if not isinstance(config, SetupConfig):
        raise ValueError("config must be a SetupConfig")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("timeout must be a positive number")
    timestamp = time.time() if now is None else _finite(now, "now")
    checks: List[Dict[str, Any]] = []

    # 1. Configuration validation.
    try:
        relay = config.relay_config()
        config.reliability_config()
        yaml_text = render_mediamtx_yaml(relay)
        preview = publish_endpoints(relay)
        checks.append(
            _check(
                "configuration",
                "Configuration validation",
                "ok",
                f"Configuration is valid. {len(preview)} ingest path(s) and {len(yaml_text)} bytes of MediaMTX YAML can be generated.",
            )
        )
    except ValueError as exc:
        checks.append(
            _check("configuration", "Configuration validation", "failed", f"Configuration is invalid: {exc}")
        )

    # 2. Server availability (MediaMTX API on relay host).
    if not probe:
        checks.append(
            _check(
                "server_availability",
                "Server availability",
                "skipped",
                "Network probing is disabled.",
            )
        )
    elif config.deployment == "local":
        expected_paths = [config.stream_key]
        if config.backup_stream_key is not None:
            expected_paths.append(config.backup_stream_key)
        ok, detail, data = _probe_relay_api(config.api_port, timeout, expected_paths)
        checks.append(
            _check(
                "server_availability",
                "Server availability",
                "ok" if ok else "failed",
                detail,
                data,
            )
        )
    elif config.tunnel_monitoring and config.tunnel_api_port is not None:
        expected_paths = [config.stream_key]
        if config.backup_stream_key is not None:
            expected_paths.append(config.backup_stream_key)
        ok, detail, data = _probe_relay_api(config.tunnel_api_port, timeout, expected_paths)
        if ok:
            detail = f"{detail} (via local loopback tunnel)"
        else:
            detail = f"{detail}. Check that your SSH tunnel is running on 127.0.0.1:{config.tunnel_api_port}."
        checks.append(
            _check(
                "server_availability",
                "Server availability",
                "ok" if ok else "failed",
                detail,
                data,
            )
        )
    else:
        checks.append(
            _check(
                "server_availability",
                "Server availability",
                "skipped",
                "The relay API listens on 127.0.0.1 on the relay host, so StreamKit cannot check it from here. Run verification on the relay host or use a test stream.",
            )
        )

    # 3. Ingest connectivity.
    if not probe:
        checks.append(
            _check("ingest_connectivity", "Ingest connectivity", "skipped", "Network probing is disabled.")
        )
    elif config.preferred_protocol == "rtmp":
        ok, detail = _tcp_probe(config.advertise_host, config.rtmp_port, timeout)
        if ok:
            detail = f"Connected to the RTMP ingest port at {_host_port(config.advertise_host, config.rtmp_port)}."
        else:
            detail = f"Cannot reach the RTMP ingest port: {detail}."
        checks.append(
            _check("ingest_connectivity", "Ingest connectivity", "ok" if ok else "failed", detail)
        )
    else:
        try:
            socket.getaddrinfo(config.advertise_host, config.srt_port)
            resolved = True
        except socket.gaierror:
            resolved = False
        if not resolved:
            checks.append(
                _check(
                    "ingest_connectivity",
                    "Ingest connectivity",
                    "failed",
                    f"Server address {config.advertise_host!r} could not be resolved.",
                )
            )
        else:
            checks.append(
                _check(
                    "ingest_connectivity",
                    "Ingest connectivity",
                    "skipped",
                    "SRT uses UDP and StreamKit cannot confirm UDP reachability. Use the test stream instructions from the encoder.",
                    {"protocol": "srt", "host": config.advertise_host, "port": config.srt_port},
                )
            )

    # 4. OBS connectivity and scene discovery.
    discovered_scenes: List[str] = []
    if not probe:
        checks.append(
            _check("obs_connectivity", "OBS connectivity", "skipped", "Network probing is disabled.")
        )
    else:
        result = obs_probe(
            config.obs_host,
            config.obs_port,
            password=config.obs_password or None,
            tls=config.obs_tls,
            timeout=timeout,
        )
        if result.ok:
            discovered_scenes = list(result.scenes)
            scene_text = ", ".join(discovered_scenes) if discovered_scenes else "no scenes reported"
            checks.append(
                _check(
                    "obs_connectivity",
                    "OBS connectivity",
                    "ok",
                    f"Connected to OBS WebSocket {result.obs_websocket_version or 'unknown version'}; found {len(discovered_scenes)} scene(s): {scene_text}.",
                    {
                        "obs_websocket_version": result.obs_websocket_version,
                        "current_scene": result.current_scene,
                        "scenes": discovered_scenes,
                    },
                )
            )
        else:
            checks.append(
                _check(
                    "obs_connectivity",
                    "OBS connectivity",
                    "failed",
                    result.error or "Could not connect to OBS.",
                    {"error_code": result.error_code},
                )
            )

    any_failed = any(check["status"] == "failed" for check in checks)
    any_skipped = any(check["status"] == "skipped" for check in checks)
    if any_failed:
        overall = "failed"
    elif any_skipped:
        overall = "partial"
    else:
        overall = "ok"
    troubleshooting = []
    for check in checks:
        if check["status"] == "failed":
            troubleshooting.append(
                {
                    "check": check["key"],
                    "problem": check["detail"],
                    "suggestions": _troubleshooting_for(check, config),
                }
            )
    return {
        "status": overall,
        "generated_at": timestamp,
        "config_valid": checks[0]["status"] == "ok",
        "checks": checks,
        "discovered_scenes": discovered_scenes,
        "troubleshooting": troubleshooting,
        "test_stream": test_stream_instructions(config, reveal=False),
        "deployment": deployment_instructions(config),
    }


# -- diagnostic report ------------------------------------------------------


def _shared_host(host: str) -> str:
    if host in ("127.0.0.1", "::1", "localhost", "0.0.0.0", "::"):
        return host
    return "redacted.invalid"


def _redacted_config_summary(config: SetupConfig) -> Dict[str, Any]:
    data = config.to_dict()
    for key in ("advertise_host", "listen_host", "obs_host"):
        data[key] = _shared_host(data[key])
    for key in ("live_scene", "brb_scene", "connection_lost_scene", "reconnecting_scene"):
        data[key] = "***"
    data["stream_key"] = "***"
    data["backup_stream_key"] = "***" if config.backup_stream_key is not None else None
    data["obs_password"] = "***" if config.obs_password else ""
    return data


def _shared_verification(report: Mapping[str, Any]) -> Dict[str, Any]:
    # Probe errors, scene lists and instructions can all contain user input.
    keys = ("configuration", "server_availability", "ingest_connectivity", "obs_connectivity")
    checks = [
        {"key": check["key"], "status": check["status"]}
        for check in report.get("checks", [])
        if isinstance(check, Mapping) and check.get("key") in keys
        and check.get("status") in ("ok", "failed", "skipped")
    ]
    status = report.get("status")
    return {"status": status if status in ("ok", "failed", "partial") else "unknown", "checks": checks}


def build_diagnostic_report(
    config: Optional[SetupConfig] = None,
    *,
    verification: Optional[Mapping[str, Any]] = None,
    now: Optional[float] = None,
    health: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a shareable diagnostic report with all secrets removed."""
    timestamp = time.time() if now is None else _finite(now, "now")
    health_status = (health if health is not None else get_health()).get("status")
    payload: Dict[str, Any] = {
        "version": 1,
        "generated_at": timestamp,
        "streamkit_version": __version__,
        "python_version": platform.python_version(),
        "platform": platform.system(),
        "setup": _redacted_config_summary(config) if config is not None else None,
        "endpoints": redacted_endpoints(config) if config is not None else None,
        "health": {"status": health_status if health_status in ("ok", "failed", "error") else "unknown"},
        "verification": _shared_verification(verification) if verification is not None else None,
        "notes": [
            "Private hosts, scene names, paths, raw probe details and credentials are omitted.",
            "No connectivity result is included unless setup verification was run explicitly.",
        ],
    }
    return payload
