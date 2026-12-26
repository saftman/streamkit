"""Truthful metric values and parsers for real IRL stream telemetry.

Every value is classified as ``measured``, ``estimated`` or ``unavailable``.
Missing or stale data never becomes a number. Adapters parse real outputs from
MediaMTX (Prometheus metrics, path and connection APIs), FFmpeg ``-progress``
and local operating-system counters where StreamKit can read them directly.
"""

from __future__ import annotations

import json
import math
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple, Union

from .bitrate import parse_prometheus_samples

MEASURED = "measured"
ESTIMATED = "estimated"
UNAVAILABLE = "unavailable"
QUALITIES = (MEASURED, ESTIMATED, UNAVAILABLE)


@dataclass(frozen=True)
class MetricSpec:
    name: str
    unit: str
    kind: str  # "number" or "boolean"
    minimum: Optional[float] = None
    maximum: Optional[float] = None


METRIC_SPECS: Dict[str, MetricSpec] = {
    "incoming_bitrate_kbps": MetricSpec("incoming_bitrate_kbps", "kbps", "number", 0),
    "outgoing_bitrate_kbps": MetricSpec("outgoing_bitrate_kbps", "kbps", "number", 0),
    "stream_available": MetricSpec("stream_available", "boolean", "boolean"),
    "frame_rate": MetricSpec("frame_rate", "fps", "number", 0),
    "packet_loss_percent": MetricSpec("packet_loss_percent", "%", "number", 0, 100),
    "latency_ms": MetricSpec("latency_ms", "ms", "number", 0),
    "jitter_ms": MetricSpec("jitter_ms", "ms", "number", 0),
    "dropped_frames": MetricSpec("dropped_frames", "frames", "number", 0),
    "connection_duration_s": MetricSpec("connection_duration_s", "s", "number", 0),
    "reconnection_count": MetricSpec("reconnection_count", "count", "number", 0),
    "server_cpu_percent": MetricSpec("server_cpu_percent", "%", "number", 0, 100),
    "server_memory_percent": MetricSpec("server_memory_percent", "%", "number", 0, 100),
    "network_throughput_kbps": MetricSpec("network_throughput_kbps", "kbps", "number", 0),
}

METRIC_NAMES: Tuple[str, ...] = tuple(METRIC_SPECS)


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


@dataclass(frozen=True)
class MetricValue:
    """One metric reading with explicit provenance and quality."""

    name: str
    value: Optional[Union[float, bool]]
    unit: str
    quality: str
    source: Optional[str] = None
    timestamp: Optional[float] = None
    reason: Optional[str] = None

    def __post_init__(self) -> None:
        spec = METRIC_SPECS.get(self.name)
        if spec is None:
            raise ValueError(f"unknown metric: {self.name!r}")
        if self.unit != spec.unit:
            raise ValueError(f"metric {self.name!r} must use unit {spec.unit!r}")
        if self.quality not in QUALITIES:
            raise ValueError(f"unsupported metric quality: {self.quality!r}")
        if self.timestamp is not None:
            object.__setattr__(self, "timestamp", _finite(self.timestamp, "timestamp"))
        if self.source is not None and (not isinstance(self.source, str) or not self.source.strip()):
            raise ValueError("metric source must be a non-empty string or None")
        if self.reason is not None and not isinstance(self.reason, str):
            raise ValueError("metric reason must be a string or None")
        if self.quality == UNAVAILABLE:
            if self.value is not None:
                raise ValueError("unavailable metric must not have a value")
            return
        if self.value is None:
            raise ValueError(f"{self.quality} metric {self.name!r} needs a value")
        if spec.kind == "boolean":
            if not isinstance(self.value, bool):
                raise ValueError(f"metric {self.name!r} must be a boolean")
            return
        if isinstance(self.value, bool):
            raise ValueError(f"metric {self.name!r} must be a number, not a boolean")
        number = _finite(self.value, self.name)
        if spec.minimum is not None and number < spec.minimum:
            raise ValueError(f"metric {self.name!r} must be >= {spec.minimum}")
        if spec.maximum is not None and number > spec.maximum:
            raise ValueError(f"metric {self.name!r} must be <= {spec.maximum}")
        object.__setattr__(self, "value", number)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "quality": self.quality,
            "source": self.source,
            "timestamp": self.timestamp,
            "reason": self.reason,
        }


class MetricsSnapshot:
    """Collection of real or explicitly unavailable metric values."""

    def __init__(self) -> None:
        self._values: Dict[str, MetricValue] = {}

    def set(
        self,
        name: str,
        value: Any,
        quality: str = MEASURED,
        *,
        source: Optional[str] = None,
        timestamp: Optional[float] = None,
        reason: Optional[str] = None,
    ) -> MetricValue:
        spec = METRIC_SPECS.get(name)
        if spec is None:
            raise ValueError(f"unknown metric: {name!r}")
        metric = MetricValue(
            name=name,
            value=None if quality == UNAVAILABLE else value,
            unit=spec.unit,
            quality=quality,
            source=source,
            timestamp=timestamp,
            reason=reason,
        )
        self._values[name] = metric
        return metric

    def set_measured(self, name: str, value: Any, *, source: Optional[str] = None, timestamp: Optional[float] = None) -> MetricValue:
        return self.set(name, value, MEASURED, source=source, timestamp=timestamp)

    def set_estimated(self, name: str, value: Any, *, source: Optional[str] = None, timestamp: Optional[float] = None) -> MetricValue:
        return self.set(name, value, ESTIMATED, source=source, timestamp=timestamp)

    def mark_unavailable(
        self,
        name: str,
        reason: str,
        *,
        source: Optional[str] = None,
        timestamp: Optional[float] = None,
    ) -> MetricValue:
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("unavailable metric needs a reason")
        return self.set(name, None, UNAVAILABLE, source=source, timestamp=timestamp, reason=reason)

    def update_from(self, other: "MetricsSnapshot") -> None:
        if not isinstance(other, MetricsSnapshot):
            raise ValueError("other must be a MetricsSnapshot")
        self._values.update(other._values)

    def get(self, name: str) -> Optional[MetricValue]:
        if name not in METRIC_SPECS:
            raise ValueError(f"unknown metric: {name!r}")
        return self._values.get(name)

    def provided_names(self) -> Tuple[str, ...]:
        return tuple(name for name in METRIC_NAMES if name in self._values)

    def resolve(self, now: float, *, stale_after_s: float = 5.0) -> "MetricsSnapshot":
        """Return a copy with stale entries and missing metrics marked unavailable."""
        timestamp = _finite(now, "now")
        stale = _finite(stale_after_s, "stale_after_s")
        if stale <= 0:
            raise ValueError("stale_after_s must be positive")
        resolved = MetricsSnapshot()
        for name, spec in METRIC_SPECS.items():
            value = self._values.get(name)
            if value is None:
                resolved._values[name] = MetricValue(
                    name=name,
                    value=None,
                    unit=spec.unit,
                    quality=UNAVAILABLE,
                    reason="no measurement provided",
                )
                continue
            if (
                value.quality != UNAVAILABLE
                and value.timestamp is not None
                and timestamp - value.timestamp > stale
            ):
                age = timestamp - value.timestamp
                resolved._values[name] = MetricValue(
                    name=name,
                    value=None,
                    unit=spec.unit,
                    quality=UNAVAILABLE,
                    source=value.source,
                    timestamp=value.timestamp,
                    reason=f"stale measurement ({age:.2f}s old, limit {stale:g}s)",
                )
                continue
            resolved._values[name] = value
        return resolved

    def to_dict(self, *, now: Optional[float] = None, stale_after_s: float = 5.0) -> Dict[str, Dict[str, Any]]:
        view = self.resolve(now, stale_after_s=stale_after_s) if now is not None else self._filled_copy()
        return {name: view._values[name].to_dict() for name in METRIC_NAMES}

    def _filled_copy(self) -> "MetricsSnapshot":
        copy = MetricsSnapshot()
        for name, spec in METRIC_SPECS.items():
            copy._values[name] = self._values.get(name) or MetricValue(
                name=name,
                value=None,
                unit=spec.unit,
                quality=UNAVAILABLE,
                reason="no measurement provided",
            )
        return copy

    @classmethod
    def all_unavailable(cls, reason: str = "no measurement provided") -> "MetricsSnapshot":
        snapshot = cls()
        for name, spec in METRIC_SPECS.items():
            snapshot._values[name] = MetricValue(
                name=name, value=None, unit=spec.unit, quality=UNAVAILABLE, reason=reason
            )
        return snapshot


# -- MediaMTX parsers -------------------------------------------------------


def mediamtx_path_counter(metrics_text: str, path: str, direction: str = "inbound") -> Optional[int]:
    """Read ``paths_bytes_received`` or ``paths_bytes_sent`` for one path."""
    if not isinstance(metrics_text, str):
        raise ValueError("metrics_text must be a string")
    if not isinstance(path, str) or not path:
        raise ValueError("path is empty")
    if direction == "inbound":
        metric_name = "paths_bytes_received"
    elif direction == "outbound":
        metric_name = "paths_bytes_sent"
    else:
        raise ValueError("direction must be 'inbound' or 'outbound'")
    samples = parse_prometheus_samples(metrics_text, metric_name)
    matching = [(labels, value) for labels, value in samples if labels.get("name") == path]
    if not matching:
        return None
    ready = [value for labels, value in matching if labels.get("state", "ready") == "ready"]
    values = ready if ready else [value for _, value in matching]
    total = sum(values)
    if total < 0 or not math.isfinite(total):
        return None
    return int(round(total))


def mediamtx_metric_samples(metrics_text: str, metric_name: str) -> List[Tuple[Dict[str, str], float]]:
    """Expose labelled MediaMTX samples (for diagnostics and adapters)."""
    return parse_prometheus_samples(metrics_text, metric_name)


def _load_json_payload(payload: Any, label: str) -> Dict[str, Any]:
    if isinstance(payload, Mapping):
        return dict(payload)
    if isinstance(payload, (str, bytes, bytearray)):
        try:
            data = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid {label} JSON: {exc}") from None
        if isinstance(data, dict):
            return data
    raise ValueError(f"{label} payload must be a JSON object or mapping")


def _payload_items(payload: Any, label: str) -> List[Mapping[str, Any]]:
    data = _load_json_payload(payload, label)
    items = data.get("items")
    if not isinstance(items, list):
        raise ValueError(f"{label} payload must contain an items list")
    result: List[Mapping[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise ValueError(f"{label} items must be objects")
        result.append(item)
    return result


def _nonneg_int(value: Any, name: str, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _optional_nonneg_int(value: Any, name: str) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _opt_number(value: Any, name: str, *, minimum: Optional[float] = None) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number) or (minimum is not None and number < minimum):
        raise ValueError(f"{name} is out of range")
    return number


def _opt_str(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


@dataclass(frozen=True)
class MediaMTXPathStatus:
    name: str
    ready: bool
    available: bool
    online: bool
    bytes_received: int
    bytes_sent: int
    reader_count: int
    inbound_frames_in_error: int
    source_type: Optional[str]
    tracks: Tuple[str, ...]
    online_time: Optional[str]
    available_time: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "ready": self.ready,
            "available": self.available,
            "online": self.online,
            "bytes_received": self.bytes_received,
            "bytes_sent": self.bytes_sent,
            "reader_count": self.reader_count,
            "inbound_frames_in_error": self.inbound_frames_in_error,
            "source_type": self.source_type,
            "tracks": list(self.tracks),
            "online_time": self.online_time,
            "available_time": self.available_time,
        }


def parse_mediamtx_paths(payload: Any) -> Dict[str, MediaMTXPathStatus]:
    """Parse MediaMTX ``/v3/paths/list`` into per-path measured status."""
    result: Dict[str, MediaMTXPathStatus] = {}
    for item in _payload_items(payload, "MediaMTX paths"):
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("MediaMTX path item is missing a name")
        if name in result:
            raise ValueError(f"duplicate MediaMTX path: {name!r}")
        ready = item.get("ready")
        if not isinstance(ready, bool):
            raise ValueError(f"MediaMTX path {name!r} is missing boolean ready")
        available = item.get("available", ready)
        online = item.get("online", ready)
        if not isinstance(available, bool) or not isinstance(online, bool):
            raise ValueError(f"MediaMTX path {name!r} availability flags must be booleans")
        bytes_received = item.get("bytesReceived", item.get("inboundBytes", 0))
        bytes_sent = item.get("bytesSent", item.get("outboundBytes", 0))
        reader_count = item.get("readerCount", 0)
        frames_in_error = item.get("inboundFramesInError", 0)
        source = item.get("source")
        source_type = source.get("type") if isinstance(source, Mapping) else None
        if source_type is not None and not isinstance(source_type, str):
            raise ValueError(f"MediaMTX path {name!r} has an invalid source type")
        tracks: List[str] = []
        raw_tracks = item.get("tracks")
        if isinstance(raw_tracks, list):
            tracks = [track for track in raw_tracks if isinstance(track, str)]
        elif isinstance(item.get("tracks2"), list):
            for track in item["tracks2"]:
                if isinstance(track, Mapping) and isinstance(track.get("codec"), str):
                    tracks.append(track["codec"])
        result[name] = MediaMTXPathStatus(
            name=name,
            ready=ready,
            available=available,
            online=online,
            bytes_received=_nonneg_int(bytes_received, f"paths.{name}.bytesReceived"),
            bytes_sent=_nonneg_int(bytes_sent, f"paths.{name}.bytesSent"),
            reader_count=_nonneg_int(reader_count, f"paths.{name}.readerCount"),
            inbound_frames_in_error=_nonneg_int(frames_in_error, f"paths.{name}.inboundFramesInError"),
            source_type=source_type,
            tracks=tuple(tracks),
            online_time=_opt_str(item.get("onlineTime")),
            available_time=_opt_str(item.get("availableTime")),
        )
    return result


@dataclass(frozen=True)
class MediaMTXSRTConn:
    id: str
    path: str
    state: str
    remote_addr: Optional[str]
    created: Optional[str]
    packets_received: int
    packets_received_unique: int
    packets_received_loss: int
    packets_received_drop: int
    packets_retrans: int
    packets_received_retrans: int
    bytes_received: int
    bytes_sent: int
    ms_rtt: Optional[float]
    ms_receive_tsb_pd_delay: Optional[float]
    ms_receive_buf: Optional[float]
    mbps_receive_rate: Optional[float]
    mbps_send_rate: Optional[float]
    outbound_frames_discarded: Optional[int]

    @property
    def packet_loss_percent(self) -> Optional[float]:
        """Loss from real counters: lost / (unique received + lost)."""
        total = self.packets_received_unique + self.packets_received_loss
        if total <= 0:
            return None
        return self.packets_received_loss * 100.0 / total

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "state": self.state,
            "remote_addr": self.remote_addr,
            "created": self.created,
            "packets_received": self.packets_received,
            "packets_received_unique": self.packets_received_unique,
            "packets_received_loss": self.packets_received_loss,
            "packets_received_drop": self.packets_received_drop,
            "packets_retrans": self.packets_retrans,
            "packets_received_retrans": self.packets_received_retrans,
            "bytes_received": self.bytes_received,
            "bytes_sent": self.bytes_sent,
            "ms_rtt": self.ms_rtt,
            "ms_receive_tsb_pd_delay": self.ms_receive_tsb_pd_delay,
            "ms_receive_buf": self.ms_receive_buf,
            "mbps_receive_rate": self.mbps_receive_rate,
            "mbps_send_rate": self.mbps_send_rate,
            "outbound_frames_discarded": self.outbound_frames_discarded,
            "packet_loss_percent": self.packet_loss_percent,
        }


def parse_mediamtx_srt_conns(payload: Any) -> List[MediaMTXSRTConn]:
    """Parse MediaMTX ``/v3/srtconns/list`` into measured SRT telemetry."""
    conns: List[MediaMTXSRTConn] = []
    for item in _payload_items(payload, "MediaMTX SRT connections"):
        conn_id = item.get("id")
        path = item.get("path")
        state = item.get("state")
        if not isinstance(conn_id, str) or not conn_id:
            raise ValueError("MediaMTX SRT connection is missing id")
        if not isinstance(path, str) or not path:
            raise ValueError(f"MediaMTX SRT connection {conn_id!r} is missing path")
        if not isinstance(state, str) or not state:
            raise ValueError(f"MediaMTX SRT connection {conn_id!r} is missing state")
        conns.append(
            MediaMTXSRTConn(
                id=conn_id,
                path=path,
                state=state,
                remote_addr=_opt_str(item.get("remoteAddr")),
                created=_opt_str(item.get("created")),
                packets_received=_nonneg_int(item.get("packetsReceived"), "packetsReceived"),
                packets_received_unique=_nonneg_int(item.get("packetsReceivedUnique"), "packetsReceivedUnique"),
                packets_received_loss=_nonneg_int(item.get("packetsReceivedLoss"), "packetsReceivedLoss"),
                packets_received_drop=_nonneg_int(item.get("packetsReceivedDrop"), "packetsReceivedDrop"),
                packets_retrans=_nonneg_int(item.get("packetsRetrans"), "packetsRetrans"),
                packets_received_retrans=_nonneg_int(item.get("packetsReceivedRetrans"), "packetsReceivedRetrans"),
                bytes_received=_nonneg_int(item.get("bytesReceived"), "bytesReceived"),
                bytes_sent=_nonneg_int(item.get("bytesSent"), "bytesSent"),
                ms_rtt=_opt_number(item.get("msRTT"), "msRTT", minimum=0),
                ms_receive_tsb_pd_delay=_opt_number(
                    item.get("msReceiveTsbPdDelay"), "msReceiveTsbPdDelay", minimum=0
                ),
                ms_receive_buf=_opt_number(item.get("msReceiveBuf"), "msReceiveBuf", minimum=0),
                mbps_receive_rate=_opt_number(item.get("mbpsReceiveRate"), "mbpsReceiveRate", minimum=0),
                mbps_send_rate=_opt_number(item.get("mbpsSendRate"), "mbpsSendRate", minimum=0),
                outbound_frames_discarded=_optional_nonneg_int(
                    item.get("outboundFramesDiscarded"), "outboundFramesDiscarded"
                ),
            )
        )
    return conns


@dataclass(frozen=True)
class MediaMTXRTMPConn:
    id: str
    path: str
    state: str
    remote_addr: Optional[str]
    created: Optional[str]
    bytes_received: int
    bytes_sent: int
    outbound_frames_discarded: Optional[int]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "state": self.state,
            "remote_addr": self.remote_addr,
            "created": self.created,
            "bytes_received": self.bytes_received,
            "bytes_sent": self.bytes_sent,
            "outbound_frames_discarded": self.outbound_frames_discarded,
        }


def parse_mediamtx_rtmp_conns(payload: Any) -> List[MediaMTXRTMPConn]:
    """Parse MediaMTX ``/v3/rtmpconns/list``."""
    conns: List[MediaMTXRTMPConn] = []
    for item in _payload_items(payload, "MediaMTX RTMP connections"):
        conn_id = item.get("id")
        path = item.get("path")
        state = item.get("state")
        if not isinstance(conn_id, str) or not conn_id:
            raise ValueError("MediaMTX RTMP connection is missing id")
        if not isinstance(path, str) or not path:
            raise ValueError(f"MediaMTX RTMP connection {conn_id!r} is missing path")
        if not isinstance(state, str) or not state:
            raise ValueError(f"MediaMTX RTMP connection {conn_id!r} is missing state")
        conns.append(
            MediaMTXRTMPConn(
                id=conn_id,
                path=path,
                state=state,
                remote_addr=_opt_str(item.get("remoteAddr")),
                created=_opt_str(item.get("created")),
                bytes_received=_nonneg_int(item.get("bytesReceived"), "bytesReceived"),
                bytes_sent=_nonneg_int(item.get("bytesSent"), "bytesSent"),
                outbound_frames_discarded=_optional_nonneg_int(
                    item.get("outboundFramesDiscarded"), "outboundFramesDiscarded"
                ),
            )
        )
    return conns


# -- FFmpeg progress parser -------------------------------------------------


@dataclass(frozen=True)
class FfmpegProgress:
    fps: Optional[float] = None
    bitrate_kbps: Optional[float] = None
    total_size_bytes: Optional[int] = None
    out_time_s: Optional[float] = None
    dup_frames: Optional[int] = None
    drop_frames: Optional[int] = None
    speed: Optional[float] = None
    raw: Mapping[str, str] = field(default_factory=dict, compare=False, repr=False)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fps": self.fps,
            "bitrate_kbps": self.bitrate_kbps,
            "total_size_bytes": self.total_size_bytes,
            "out_time_s": self.out_time_s,
            "dup_frames": self.dup_frames,
            "drop_frames": self.drop_frames,
            "speed": self.speed,
        }


def parse_ffmpeg_progress_blocks(text: str) -> List[Dict[str, str]]:
    """Split FFmpeg ``-progress`` output into key/value blocks."""
    if not isinstance(text, str):
        raise ValueError("FFmpeg progress text must be a string")
    blocks: List[Dict[str, str]] = []
    current: Dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        current[key] = value.strip()
        if key == "progress":
            blocks.append(current)
            current = {}
    if current:
        blocks.append(current)
    return blocks


_BITRATE_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)\s*([kKmMgG]?)bits/s$")
_TIME_RE = re.compile(r"^(\d+):(\d+):(\d+(?:\.\d+)?)$")


def _parse_optional_float(value: Optional[str]) -> Optional[float]:
    if value is None or value in ("", "N/A", "nan"):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _parse_optional_int(value: Optional[str]) -> Optional[int]:
    number = _parse_optional_float(value)
    if number is None:
        return None
    return int(number)


def _parse_bitrate_kbps(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    match = _BITRATE_RE.match(value.strip())
    if not match:
        return None
    number = float(match.group(1))
    prefix = match.group(2).lower()
    scale = {"": 0.001, "k": 1.0, "m": 1000.0, "g": 1000000.0}[prefix]
    result = number * scale
    return result if math.isfinite(result) and result >= 0 else None


def parse_ffmpeg_progress(text: str) -> FfmpegProgress:
    """Parse the last FFmpeg ``-progress`` block. Non-numeric fields are ignored."""
    blocks = parse_ffmpeg_progress_blocks(text)
    if not blocks:
        raise ValueError("no FFmpeg progress fields found")
    block = blocks[-1]
    out_time_s: Optional[float] = None
    if "out_time_us" in block:
        micros = _parse_optional_float(block.get("out_time_us"))
        if micros is not None:
            out_time_s = micros / 1_000_000.0
    if out_time_s is None and "out_time_ms" in block:
        # FFmpeg calls this field out_time_ms, but recent versions report microseconds.
        micros = _parse_optional_float(block.get("out_time_ms"))
        if micros is not None:
            out_time_s = micros / 1_000_000.0
    if out_time_s is None and "out_time" in block:
        match = _TIME_RE.match(block.get("out_time", ""))
        if match:
            out_time_s = int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))
    speed: Optional[float] = None
    raw_speed = block.get("speed")
    if raw_speed and raw_speed.endswith("x"):
        speed = _parse_optional_float(raw_speed[:-1])
    return FfmpegProgress(
        fps=_parse_optional_float(block.get("fps")),
        bitrate_kbps=_parse_bitrate_kbps(block.get("bitrate")),
        total_size_bytes=_parse_optional_int(block.get("total_size")),
        out_time_s=out_time_s,
        dup_frames=_parse_optional_int(block.get("dup_frames")),
        drop_frames=_parse_optional_int(block.get("drop_frames")),
        speed=speed,
        raw=dict(block),
    )


# -- local resource sampler -------------------------------------------------


class SystemResourceSampler:
    """Measure local host CPU, memory and network where OS counters are readable.

    Linux counters come from ``/proc``. Windows CPU and memory come from
    ``GetSystemTimes`` and ``GlobalMemoryStatusEx``. Unsupported counters are
    returned as ``unavailable`` with a reason; they are never estimated.
    """

    def __init__(self) -> None:
        self._prev_cpu: Optional[Tuple[float, float]] = None
        self._prev_cpu_time: Optional[float] = None
        self._prev_net_bytes: Optional[int] = None
        self._prev_net_time: Optional[float] = None

    def sample(self, now: Optional[float] = None) -> MetricsSnapshot:
        if now is None:
            import time

            timestamp = time.monotonic()
        else:
            timestamp = _finite(now, "now")
        snapshot = MetricsSnapshot()

        cpu = self._read_cpu_times()
        if cpu is None:
            snapshot.mark_unavailable(
                "server_cpu_percent",
                "CPU counters are not available on this platform",
                source=self._platform_name(),
                timestamp=timestamp,
            )
            self._prev_cpu = None
            self._prev_cpu_time = None
        elif self._prev_cpu is None or self._prev_cpu_time is None:
            self._prev_cpu = cpu
            self._prev_cpu_time = timestamp
            snapshot.mark_unavailable(
                "server_cpu_percent",
                "first CPU sample; a second sample is needed",
                source=self._cpu_source(),
                timestamp=timestamp,
            )
        else:
            busy_delta = cpu[0] - self._prev_cpu[0]
            total_delta = cpu[1] - self._prev_cpu[1]
            self._prev_cpu = cpu
            self._prev_cpu_time = timestamp
            if total_delta <= 0 or busy_delta < 0:
                snapshot.mark_unavailable(
                    "server_cpu_percent",
                    "CPU counters did not advance",
                    source=self._cpu_source(),
                    timestamp=timestamp,
                )
            else:
                percent = max(0.0, min(100.0, busy_delta * 100.0 / total_delta))
                snapshot.set_measured(
                    "server_cpu_percent",
                    percent,
                    source=self._cpu_source(),
                    timestamp=timestamp,
                )

        memory = self._read_memory()
        if memory is None:
            snapshot.mark_unavailable(
                "server_memory_percent",
                "memory counters are not available on this platform",
                source=self._platform_name(),
                timestamp=timestamp,
            )
        else:
            snapshot.set_measured(
                "server_memory_percent",
                memory[0],
                source=self._memory_source(),
                timestamp=timestamp,
            )

        net_bytes = self._read_network_bytes()
        if net_bytes is None:
            snapshot.mark_unavailable(
                "network_throughput_kbps",
                self._network_unavailable_reason(),
                source=self._platform_name(),
                timestamp=timestamp,
            )
            self._prev_net_bytes = None
            self._prev_net_time = None
        elif self._prev_net_bytes is None or self._prev_net_time is None:
            self._prev_net_bytes = net_bytes
            self._prev_net_time = timestamp
            snapshot.mark_unavailable(
                "network_throughput_kbps",
                "first network counter sample; a second sample is needed",
                source=self._network_source(),
                timestamp=timestamp,
            )
        else:
            dt = timestamp - self._prev_net_time
            delta = net_bytes - self._prev_net_bytes
            self._prev_net_bytes = net_bytes
            self._prev_net_time = timestamp
            if dt <= 0 or delta < 0:
                snapshot.mark_unavailable(
                    "network_throughput_kbps",
                    "network counters did not advance",
                    source=self._network_source(),
                    timestamp=timestamp,
                )
            else:
                snapshot.set_measured(
                    "network_throughput_kbps",
                    (delta * 8.0 / 1000.0) / dt,
                    source=self._network_source(),
                    timestamp=timestamp,
                )
        return snapshot

    # Methods below are small and replaceable in tests.
    def _platform_name(self) -> str:
        return sys.platform

    def _cpu_source(self) -> str:
        if sys.platform.startswith("linux"):
            return "linux:/proc/stat"
        if sys.platform == "win32":
            return "win32:GetSystemTimes"
        return sys.platform

    def _memory_source(self) -> str:
        if sys.platform.startswith("linux"):
            return "linux:/proc/meminfo"
        if sys.platform == "win32":
            return "win32:GlobalMemoryStatusEx"
        return sys.platform

    def _network_source(self) -> str:
        if sys.platform.startswith("linux"):
            return "linux:/proc/net/dev (rx+tx)"
        return sys.platform

    def _network_unavailable_reason(self) -> str:
        if sys.platform.startswith("linux"):
            return "network counters could not be read from /proc/net/dev"
        if sys.platform == "win32":
            return "network byte counters are not implemented for win32 yet"
        return "network throughput counters are not available on this platform"

    def _read_cpu_times(self) -> Optional[Tuple[float, float]]:
        """Return cumulative (busy, total) CPU time units, or None."""
        if sys.platform.startswith("linux"):
            try:
                with open("/proc/stat", "r", encoding="ascii") as handle:
                    first = handle.readline().split()
            except OSError:
                return None
            if len(first) < 5 or first[0] != "cpu":
                return None
            try:
                values = [float(part) for part in first[1:9]]
            except ValueError:
                return None
            while len(values) < 8:
                values.append(0.0)
            idle = values[3] + values[4]
            total = sum(values[:8])
            return max(0.0, total - idle), total
        if sys.platform == "win32":
            return self._windows_cpu_times()
        return None

    @staticmethod
    def _windows_cpu_times() -> Optional[Tuple[float, float]]:
        try:
            import ctypes

            class FILETIME(ctypes.Structure):
                _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]

            idle = FILETIME()
            kernel = FILETIME()
            user = FILETIME()
            ok = ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
            )
            if not ok:
                return None

            def as_int(value: Any) -> int:
                return (int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)

            idle_ticks = as_int(idle)
            total = as_int(kernel) + as_int(user)
            # Kernel time includes idle time.
            return float(max(0, total - idle_ticks)), float(total)
        except Exception:
            return None

    def _read_memory(self) -> Optional[Tuple[float, int, int]]:
        """Return (used_percent, total_bytes, available_bytes) or None."""
        if sys.platform.startswith("linux"):
            try:
                values: Dict[str, int] = {}
                with open("/proc/meminfo", "r", encoding="ascii") as handle:
                    for line in handle:
                        if ":" not in line:
                            continue
                        key, raw = line.split(":", 1)
                        parts = raw.strip().split()
                        if parts and parts[0].isdigit():
                            values[key] = int(parts[0]) * 1024
                total = values.get("MemTotal")
                if not total:
                    return None
                available = values.get("MemAvailable")
                if available is None:
                    available = (
                        values.get("MemFree", 0)
                        + values.get("Buffers", 0)
                        + values.get("Cached", 0)
                    )
                used = max(0, total - available)
                return used * 100.0 / total, total, available
            except (OSError, ValueError):
                return None
        if sys.platform == "win32":
            try:
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                status = MEMORYSTATUSEX()
                status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
                if not ok or not status.ullTotalPhys:
                    return None
                total = int(status.ullTotalPhys)
                available = int(status.ullAvailPhys)
                return float(status.dwMemoryLoad), total, available
            except Exception:
                return None
        return None

    def _read_network_bytes(self) -> Optional[int]:
        """Return cumulative received+transmitted bytes across non-loopback interfaces."""
        if not sys.platform.startswith("linux"):
            return None
        try:
            with open("/proc/net/dev", "r", encoding="ascii") as handle:
                lines = handle.readlines()[2:]
        except OSError:
            return None
        total = 0
        for line in lines:
            if ":" not in line:
                continue
            name, raw = line.split(":", 1)
            if name.strip() == "lo":
                continue
            parts = raw.split()
            if len(parts) < 9:
                continue
            try:
                total += int(parts[0]) + int(parts[8])
            except ValueError:
                continue
        return total if total > 0 else None
