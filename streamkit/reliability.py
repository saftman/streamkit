"""IRL stream reliability engine: monitoring, state machine, failover and recovery.

The engine combines real metric adapters with a connection state machine,
failure thresholds, recovery delays, ingest source failover (not bonding),
scene fallback, restart policies, alerting and safe state restoration after an
application restart. It never switches state or alerts on unavailable or
estimated metrics.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from .alerts import Alert, AlertConfig, AlertDelivery, AlertManager, AlertStore
from .bitrate import BitrateMonitor
from .metrics import (
    ESTIMATED,
    MEASURED,
    METRIC_NAMES,
    UNAVAILABLE,
    FfmpegProgress,
    MediaMTXPathStatus,
    MediaMTXRTMPConn,
    MediaMTXSRTConn,
    MetricsSnapshot,
    SystemResourceSampler,
    mediamtx_path_counter,
    parse_ffmpeg_progress,
    parse_mediamtx_paths,
    parse_mediamtx_rtmp_conns,
    parse_mediamtx_srt_conns,
)

STOPPED = "stopped"
STARTING = "starting"
LIVE = "live"
DEGRADED = "degraded"
RECONNECTING = "reconnecting"
FAILOVER = "failover"
BRB = "brb"
STATES: Tuple[str, ...] = (STOPPED, STARTING, LIVE, DEGRADED, RECONNECTING, FAILOVER, BRB)

DEFAULT_SCENE_MAP: Dict[str, str] = {
    "starting": "Starting Soon",
    "live": "Ingest",
    "degraded": "Ingest Low-bitrate",
    "reconnecting": "Ingest Offline",
    "failover": "Ingest Backup",
    "brb": "BRB",
    "stopped": "Stream Ended",
}

_SOURCE_METRICS: Tuple[str, ...] = (
    "incoming_bitrate_kbps",
    "outgoing_bitrate_kbps",
    "frame_rate",
    "packet_loss_percent",
    "latency_ms",
    "jitter_ms",
    "dropped_frames",
)


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _non_negative(value: Any, name: str) -> float:
    number = _finite(value, name)
    if number < 0:
        raise ValueError(f"{name} must not be negative")
    return number


def _positive(value: Any, name: str) -> float:
    number = _finite(value, name)
    if number <= 0:
        raise ValueError(f"{name} must be positive")
    return number


def _optional_finite(value: Any, name: str) -> Optional[float]:
    if value is None:
        return None
    return _finite(value, name)


@dataclass(frozen=True)
class ReliabilityConfig:
    primary_source: str = "main"
    backup_sources: Tuple[str, ...] = ("backup",)
    low_bitrate_kbps: float = 1000.0
    low_bitrate_hysteresis_kbps: float = 150.0
    low_bitrate_delay_s: float = 5.0
    bitrate_recover_delay_s: float = 5.0
    no_data_timeout_s: float = 3.0
    failure_threshold_s: float = 1.0
    failover_delay_s: float = 5.0
    brb_delay_s: float = 10.0
    recovery_delay_s: float = 3.0
    failback_delay_s: float = 20.0
    failover_enabled: bool = True
    failback_enabled: bool = True
    service_failure_delay_s: float = 2.0
    high_cpu_percent: float = 90.0
    high_memory_percent: float = 90.0
    high_resource_delay_s: float = 5.0
    min_scene_interval_s: float = 5.0
    metric_stale_after_s: float = 5.0
    bitrate_window_s: float = 5.0
    scene_map: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SCENE_MAP))
    fallback_video: Optional[str] = None

    def __post_init__(self) -> None:
        primary = self.primary_source
        if not isinstance(primary, str) or not primary.strip():
            raise ValueError("primary_source must be a non-empty string")
        object.__setattr__(self, "primary_source", primary.strip())
        if isinstance(self.backup_sources, (str, bytes)) or not isinstance(self.backup_sources, (tuple, list)):
            raise ValueError("backup_sources must be a list or tuple of source names")
        backups: List[str] = []
        for item in self.backup_sources:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("backup source names must be non-empty strings")
            name = item.strip()
            if name == self.primary_source:
                raise ValueError("backup source must differ from primary_source")
            if name in backups:
                raise ValueError(f"duplicate backup source: {name!r}")
            backups.append(name)
        object.__setattr__(self, "backup_sources", tuple(backups))
        validated = {
            "low_bitrate_kbps": _positive(self.low_bitrate_kbps, "low_bitrate_kbps"),
            "low_bitrate_hysteresis_kbps": _non_negative(
                self.low_bitrate_hysteresis_kbps, "low_bitrate_hysteresis_kbps"
            ),
            "low_bitrate_delay_s": _non_negative(self.low_bitrate_delay_s, "low_bitrate_delay_s"),
            "bitrate_recover_delay_s": _non_negative(
                self.bitrate_recover_delay_s, "bitrate_recover_delay_s"
            ),
            "no_data_timeout_s": _positive(self.no_data_timeout_s, "no_data_timeout_s"),
            "failure_threshold_s": _non_negative(self.failure_threshold_s, "failure_threshold_s"),
            "failover_delay_s": _non_negative(self.failover_delay_s, "failover_delay_s"),
            "brb_delay_s": _non_negative(self.brb_delay_s, "brb_delay_s"),
            "recovery_delay_s": _non_negative(self.recovery_delay_s, "recovery_delay_s"),
            "failback_delay_s": _non_negative(self.failback_delay_s, "failback_delay_s"),
            "service_failure_delay_s": _non_negative(
                self.service_failure_delay_s, "service_failure_delay_s"
            ),
            "high_cpu_percent": _positive(self.high_cpu_percent, "high_cpu_percent"),
            "high_memory_percent": _positive(self.high_memory_percent, "high_memory_percent"),
            "high_resource_delay_s": _non_negative(self.high_resource_delay_s, "high_resource_delay_s"),
            "min_scene_interval_s": _non_negative(self.min_scene_interval_s, "min_scene_interval_s"),
            "metric_stale_after_s": _positive(self.metric_stale_after_s, "metric_stale_after_s"),
            "bitrate_window_s": _positive(self.bitrate_window_s, "bitrate_window_s"),
        }
        if validated["high_cpu_percent"] > 100:
            raise ValueError("high_cpu_percent must not exceed 100")
        if validated["high_memory_percent"] > 100:
            raise ValueError("high_memory_percent must not exceed 100")
        for key, value in validated.items():
            object.__setattr__(self, key, value)
        if self.failover_delay_s < self.failure_threshold_s:
            raise ValueError("failover_delay_s must be >= failure_threshold_s")
        if self.brb_delay_s < self.failure_threshold_s:
            raise ValueError("brb_delay_s must be >= failure_threshold_s")
        if not isinstance(self.failover_enabled, bool):
            raise ValueError("failover_enabled must be boolean")
        if not isinstance(self.failback_enabled, bool):
            raise ValueError("failback_enabled must be boolean")
        if not isinstance(self.scene_map, Mapping):
            raise ValueError("scene_map must be an object")
        merged = dict(DEFAULT_SCENE_MAP)
        for key, value in self.scene_map.items():
            if key not in STATES:
                raise ValueError(f"unknown scene state: {key!r}")
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"scene name for state {key!r} must be a non-empty string")
            merged[key] = value.strip()
        object.__setattr__(self, "scene_map", merged)
        if self.fallback_video is not None:
            if not isinstance(self.fallback_video, str):
                raise ValueError("fallback_video must be a string or None")
            cleaned = self.fallback_video.strip()
            object.__setattr__(self, "fallback_video", cleaned or None)

    @property
    def sources(self) -> Tuple[str, ...]:
        return (self.primary_source,) + tuple(self.backup_sources)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "primary_source": self.primary_source,
            "backup_sources": list(self.backup_sources),
            "low_bitrate_kbps": self.low_bitrate_kbps,
            "low_bitrate_hysteresis_kbps": self.low_bitrate_hysteresis_kbps,
            "low_bitrate_delay_s": self.low_bitrate_delay_s,
            "bitrate_recover_delay_s": self.bitrate_recover_delay_s,
            "no_data_timeout_s": self.no_data_timeout_s,
            "failure_threshold_s": self.failure_threshold_s,
            "failover_delay_s": self.failover_delay_s,
            "brb_delay_s": self.brb_delay_s,
            "recovery_delay_s": self.recovery_delay_s,
            "failback_delay_s": self.failback_delay_s,
            "failover_enabled": self.failover_enabled,
            "failback_enabled": self.failback_enabled,
            "service_failure_delay_s": self.service_failure_delay_s,
            "high_cpu_percent": self.high_cpu_percent,
            "high_memory_percent": self.high_memory_percent,
            "high_resource_delay_s": self.high_resource_delay_s,
            "min_scene_interval_s": self.min_scene_interval_s,
            "metric_stale_after_s": self.metric_stale_after_s,
            "bitrate_window_s": self.bitrate_window_s,
            "scene_map": dict(self.scene_map),
            "fallback_video": self.fallback_video,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ReliabilityConfig":
        if not isinstance(data, Mapping):
            raise ValueError("reliability config must be an object")
        allowed = set(cls.__dataclass_fields__.keys())
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise ValueError(f"unknown reliability config key(s): {', '.join(unknown)}")
        values = dict(data)
        if "backup_sources" in values and not isinstance(values["backup_sources"], (list, tuple)):
            raise ValueError("backup_sources must be a list or tuple")
        return cls(**values)


@dataclass(frozen=True)
class RestartPolicy:
    initial_delay_s: float = 1.0
    max_delay_s: float = 30.0
    multiplier: float = 2.0
    max_attempts: int = 5
    reset_after_s: float = 60.0

    def __post_init__(self) -> None:
        initial = _positive(self.initial_delay_s, "initial_delay_s")
        maximum = _positive(self.max_delay_s, "max_delay_s")
        if maximum < initial:
            raise ValueError("max_delay_s must be >= initial_delay_s")
        multiplier = _finite(self.multiplier, "multiplier")
        if multiplier < 1:
            raise ValueError("multiplier must be >= 1")
        if isinstance(self.max_attempts, bool) or not isinstance(self.max_attempts, int) or self.max_attempts < 1:
            raise ValueError("max_attempts must be a positive integer")
        reset = _non_negative(self.reset_after_s, "reset_after_s")
        object.__setattr__(self, "initial_delay_s", initial)
        object.__setattr__(self, "max_delay_s", maximum)
        object.__setattr__(self, "multiplier", multiplier)
        object.__setattr__(self, "reset_after_s", reset)

    def delay_for(self, attempt: int) -> float:
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
            raise ValueError("attempt must be a positive integer")
        return min(self.max_delay_s, self.initial_delay_s * (self.multiplier ** (attempt - 1)))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "initial_delay_s": self.initial_delay_s,
            "max_delay_s": self.max_delay_s,
            "multiplier": self.multiplier,
            "max_attempts": self.max_attempts,
            "reset_after_s": self.reset_after_s,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RestartPolicy":
        if not isinstance(data, Mapping):
            raise ValueError("restart policy must be an object")
        allowed = set(cls.__dataclass_fields__.keys())
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise ValueError(f"unknown restart policy key(s): {', '.join(unknown)}")
        return cls(**dict(data))


@dataclass(frozen=True)
class RestartDecision:
    action: str  # "restart", "give_up", "none"
    service: str
    attempt: int
    delay_s: Optional[float]
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "service": self.service,
            "attempt": self.attempt,
            "delay_s": self.delay_s,
            "reason": self.reason,
        }


class RestartTracker:
    """Backoff and give-up state for one supervised service."""

    def __init__(self, service: str, policy: Optional[RestartPolicy] = None) -> None:
        if not isinstance(service, str) or not service.strip():
            raise ValueError("service name must be a non-empty string")
        self.service = service.strip()
        self.policy = policy or RestartPolicy()
        self.attempts = 0
        self._healthy_since: Optional[float] = None
        self._last_now: Optional[float] = None

    def _check(self, now: float) -> float:
        timestamp = _finite(now, "now")
        if self._last_now is not None and timestamp < self._last_now:
            raise ValueError("timestamps must not go backwards")
        self._last_now = timestamp
        return timestamp

    def on_failure(self, now: float) -> RestartDecision:
        timestamp = self._check(now)
        self._healthy_since = None
        if self.attempts >= self.policy.max_attempts:
            return RestartDecision(
                action="give_up",
                service=self.service,
                attempt=self.attempts,
                delay_s=None,
                reason="max_attempts_reached",
            )
        self.attempts += 1
        delay = self.policy.delay_for(self.attempts)
        return RestartDecision(
            action="restart",
            service=self.service,
            attempt=self.attempts,
            delay_s=delay,
            reason=f"restart_attempt_{self.attempts}_of_{self.policy.max_attempts}",
        )

    def on_healthy(self, now: float) -> None:
        timestamp = self._check(now)
        if self._healthy_since is None:
            self._healthy_since = timestamp

    def tick(self, now: float) -> bool:
        timestamp = self._check(now)
        if (
            self.attempts > 0
            and self._healthy_since is not None
            and timestamp - self._healthy_since >= self.policy.reset_after_s
        ):
            self.attempts = 0
            self._healthy_since = timestamp
            return True
        return False

    def reset(self) -> None:
        self.attempts = 0
        self._healthy_since = None

    def export_state(self) -> Dict[str, Any]:
        return {
            "service": self.service,
            "attempts": self.attempts,
            "healthy_since": self._healthy_since,
            "policy": self.policy.to_dict(),
        }

    def restore_state(self, state: Mapping[str, Any]) -> None:
        if not isinstance(state, Mapping):
            raise ValueError("restart tracker state must be an object")
        if state.get("service") != self.service:
            raise ValueError("restart tracker service mismatch")
        attempts = state.get("attempts")
        if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 0:
            raise ValueError("restart tracker attempts must be a non-negative integer")
        healthy_since = _optional_finite(state.get("healthy_since"), "healthy_since")
        self.attempts = attempts
        self._healthy_since = healthy_since
        self._last_now = None


@dataclass(frozen=True)
class ReliabilityEvent:
    timestamp: float
    kind: str
    data: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {"timestamp": self.timestamp, "kind": self.kind, "data": dict(self.data)}


def _obs_request(scene_name: str, request_id: str) -> Dict[str, Any]:
    return {
        "op": 6,
        "d": {
            "requestType": "SetCurrentProgramScene",
            "requestId": request_id,
            "requestData": {"sceneName": scene_name},
        },
    }


class ReliabilityEngine:
    """Connection reliability, monitoring, failover and alert coordinator.

    Time is supplied by the caller in seconds and must not go backwards.
    For cooldown and restart recovery across process restarts, use a time base
    that continues across restarts (for example Unix time).
    """

    def __init__(
        self,
        config: Optional[ReliabilityConfig] = None,
        *,
        alerts: Optional[AlertManager] = None,
        restart_policy: Optional[RestartPolicy] = None,
        resource_sampler: Optional[SystemResourceSampler] = None,
        state_path: Optional[Union[str, Path]] = None,
    ) -> None:
        self.config = config or ReliabilityConfig()
        self.alerts = alerts or AlertManager(AlertConfig(), [])
        self.restart_policy = restart_policy
        self.resource_sampler = resource_sampler or SystemResourceSampler()
        self.state_path = Path(state_path) if state_path is not None else None
        self._sources: Dict[str, Dict[str, Any]] = {}
        self._state = STOPPED
        self._active_source: Optional[str] = None
        self._started_at: Optional[float] = None
        self._last_now: Optional[float] = None
        self._connected_since: Optional[float] = None
        self._fail_since: Optional[float] = None
        self._outage_disconnect_alerted = False
        self._low_active = False
        self._low_since: Optional[float] = None
        self._low_recover_since: Optional[float] = None
        self._reconnection_count = 0
        self._failback_since: Optional[float] = None
        self._manual_scene: Optional[str] = None
        self._manual_source: Optional[str] = None
        self._obs_available = True
        self._desired_scene: Optional[str] = None
        self._applied_scene: Optional[str] = None
        self._last_scene_change_at: Optional[float] = None
        self._scene_request_counter = 0
        self._services: Dict[str, Dict[str, Any]] = {}
        self._restart_trackers: Dict[str, RestartTracker] = {}
        self._resource_high_since: Dict[str, Optional[float]] = {"cpu": None, "memory": None}
        self._resource_alert_sent: Dict[str, bool] = {"cpu": False, "memory": False}
        self._metrics = MetricsSnapshot.all_unavailable("no measurement yet")
        self._inbound_monitors: Dict[str, BitrateMonitor] = {}
        self._outbound_monitors: Dict[str, BitrateMonitor] = {}
        self._events: Deque[ReliabilityEvent] = deque(maxlen=500)
        self._init_sources()

    # -- basic helpers ------------------------------------------------------
    @property
    def state(self) -> str:
        return self._state

    @property
    def active_source(self) -> Optional[str]:
        return self._active_source

    @property
    def events(self) -> List[ReliabilityEvent]:
        return list(self._events)

    def _init_sources(self) -> None:
        self._sources = {
            name: {
                "available": None,
                "explicit_unavailable": False,
                "evidence_time": None,
                "healthy_since": None,
                "last_kbps": None,
                "last_bitrate_time": None,
            }
            for name in self.config.sources
        }

    def _check_time(self, now: float) -> float:
        timestamp = _finite(now, "now")
        if self._last_now is not None and timestamp < self._last_now:
            raise ValueError("timestamps must not go backwards")
        self._last_now = timestamp
        return timestamp

    def _require_active(self, action: str) -> None:
        if self._state == STOPPED:
            raise ValueError(f"stream has not started; call start(now) before you {action}")

    def _record(self, now: float, kind: str, **data: Any) -> ReliabilityEvent:
        event = ReliabilityEvent(timestamp=now, kind=kind, data=data)
        self._events.append(event)
        return event

    def _source_names(self) -> Tuple[str, ...]:
        return self.config.sources

    def _validate_source(self, source: Any) -> str:
        if not isinstance(source, str) or source not in self._sources:
            raise ValueError(f"unknown ingest source: {source!r}")
        return source

    # -- public lifecycle ---------------------------------------------------
    def start(self, now: float, source: Optional[str] = None) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        if self._state != STOPPED:
            raise ValueError("stream is already active; call stop(now) first")
        start_source = self.config.primary_source if source is None else self._validate_source(source)
        events: List[ReliabilityEvent] = []
        self._active_source = start_source
        self._started_at = timestamp
        self._connected_since = None
        self._fail_since = None
        self._outage_disconnect_alerted = False
        self._low_active = False
        self._low_since = None
        self._low_recover_since = None
        self._reconnection_count = 0
        self._failback_since = None
        self._manual_scene = None
        self._manual_source = None
        self._desired_scene = None
        self._services = {}
        self._restart_trackers = {}
        self._resource_high_since = {"cpu": None, "memory": None}
        self._resource_alert_sent = {"cpu": False, "memory": False}
        self._metrics = MetricsSnapshot.all_unavailable("no measurement yet")
        self._inbound_monitors = {}
        self._outbound_monitors = {}
        self._init_sources()
        self._state = STARTING
        events.append(
            self._record(
                timestamp,
                "state_changed",
                previous_state=STOPPED,
                state=STARTING,
                reason="stream_started",
                source=start_source,
            )
        )
        events.extend(self._evaluate(timestamp))
        self._persist()
        return events

    def stop(self, now: float) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("stop the stream")
        events: List[ReliabilityEvent] = []
        previous = self._state
        self._state = STOPPED
        self._fail_since = None
        self._outage_disconnect_alerted = False
        self._low_active = False
        self._low_since = None
        self._low_recover_since = None
        self._failback_since = None
        self._connected_since = None
        self._metrics.mark_unavailable(
            "connection_duration_s", "stream stopped", source="reliability engine", timestamp=timestamp
        )
        self._metrics.mark_unavailable(
            "stream_available", "stream stopped", source="reliability engine", timestamp=timestamp
        )
        events.append(
            self._record(
                timestamp,
                "state_changed",
                previous_state=previous,
                state=STOPPED,
                reason="stream_stopped",
            )
        )
        self._sync_scene(timestamp, events, force=True)
        self._persist()
        return events

    # -- source and measurement inputs -------------------------------------
    def _apply_source_status(self, now: float, source: str, available: bool) -> None:
        state = self._sources[source]
        if available:
            if state["available"] is True:
                state["evidence_time"] = now
                if state["healthy_since"] is None:
                    state["healthy_since"] = now
                return
            state["available"] = True
            state["explicit_unavailable"] = False
            state["evidence_time"] = now
            state["healthy_since"] = now
        else:
            if state["available"] is False and state["explicit_unavailable"]:
                return
            state["available"] = False
            state["explicit_unavailable"] = True
            state["healthy_since"] = None
            if source == self._active_source and self._fail_since is None:
                self._fail_since = now

    def on_source_status(self, now: float, source: str, available: bool) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record a source status")
        source = self._validate_source(source)
        if not isinstance(available, bool):
            raise ValueError("available must be True or False")
        self._apply_source_status(timestamp, source, available)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def _apply_bitrate(self, now: float, source: str, kbps: float) -> None:
        state = self._sources[source]
        if state["explicit_unavailable"]:
            return
        if state["available"] is not True:
            state["available"] = True
            state["explicit_unavailable"] = False
            state["healthy_since"] = now
        state["evidence_time"] = now
        if state["healthy_since"] is None:
            state["healthy_since"] = now
        state["last_kbps"] = kbps
        state["last_bitrate_time"] = now
        if source == self._active_source:
            self._metrics.set_measured(
                "incoming_bitrate_kbps",
                kbps,
                source=f"real bitrate sample ({source})",
                timestamp=now,
            )

    def on_bitrate(
        self, now: float, kbps: float, source: Optional[str] = None
    ) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record a bitrate sample")
        active = self._active_source
        if active is None:
            raise ValueError("no active source")
        source = active if source is None else self._validate_source(source)
        bitrate = _non_negative(kbps, "kbps")
        self._apply_bitrate(timestamp, source, bitrate)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def _merge_snapshot(self, now: float, snapshot: MetricsSnapshot) -> None:
        if not isinstance(snapshot, MetricsSnapshot):
            raise ValueError("snapshot must be a MetricsSnapshot")
        for name in snapshot.provided_names():
            value = snapshot.get(name)
            if value is None:
                continue
            ts = value.timestamp if value.timestamp is not None else now
            if value.quality == UNAVAILABLE:
                self._metrics.mark_unavailable(
                    name, value.reason or "unavailable", source=value.source, timestamp=ts
                )
            else:
                self._metrics.set(
                    name,
                    value.value,
                    value.quality,
                    source=value.source,
                    timestamp=ts,
                    reason=value.reason,
                )

    def on_metrics(self, now: float, snapshot: MetricsSnapshot) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record metrics")
        if not isinstance(snapshot, MetricsSnapshot):
            raise ValueError("snapshot must be a MetricsSnapshot")
        self._merge_snapshot(timestamp, snapshot)
        active = self._active_source
        if active is not None:
            stream_value = snapshot.get("stream_available")
            if (
                stream_value is not None
                and stream_value.quality == MEASURED
                and isinstance(stream_value.value, bool)
            ):
                self._apply_source_status(timestamp, active, stream_value.value)
            incoming = snapshot.get("incoming_bitrate_kbps")
            if (
                incoming is not None
                and incoming.quality == MEASURED
                and incoming.value is not None
            ):
                state = self._sources[active]
                if not state["explicit_unavailable"]:
                    state["available"] = True
                    state["evidence_time"] = timestamp
                    if state["healthy_since"] is None:
                        state["healthy_since"] = timestamp
        events = self._evaluate(timestamp)
        self._persist()
        return events

    # -- MediaMTX / FFmpeg / resource adapters -----------------------------
    def _apply_mediamtx_paths(self, now: float, payload: Any) -> None:
        statuses = parse_mediamtx_paths(payload)
        for source in self._source_names():
            status = statuses.get(source)
            if status is not None:
                self._apply_source_status(now, source, status.ready)

    def on_mediamtx_paths(self, now: float, payload: Any) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record MediaMTX path status")
        self._apply_mediamtx_paths(timestamp, payload)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def _bitrate_monitor(self, source: str, direction: str) -> BitrateMonitor:
        monitors = self._inbound_monitors if direction == "inbound" else self._outbound_monitors
        if source not in monitors:
            monitors[source] = BitrateMonitor(window_s=self.config.bitrate_window_s)
        return monitors[source]

    def _apply_mediamtx_metrics(self, now: float, metrics_text: str) -> None:
        if not isinstance(metrics_text, str):
            raise ValueError("metrics_text must be a string")
        active = self._active_source
        for source in self._source_names():
            for direction, metric_name, counter_name in (
                ("inbound", "incoming_bitrate_kbps", "paths_bytes_received"),
                ("outbound", "outgoing_bitrate_kbps", "paths_bytes_sent"),
            ):
                total = mediamtx_path_counter(metrics_text, source, direction)
                if total is None:
                    continue
                monitor = self._bitrate_monitor(source, direction)
                reset = False
                try:
                    kbps = monitor.update(now, total)
                except ValueError:
                    monitor.reset()
                    monitor.update(now, total)
                    kbps = None
                    reset = True
                state = self._sources[source]
                if total > 0 and not state["explicit_unavailable"]:
                    state["available"] = True
                    state["evidence_time"] = now
                    if state["healthy_since"] is None:
                        state["healthy_since"] = now
                if source != active:
                    continue
                if kbps is not None:
                    self._metrics.set_measured(
                        metric_name,
                        kbps,
                        source=f"MediaMTX metrics {counter_name} ({source})",
                        timestamp=now,
                    )
                else:
                    reason = (
                        "MediaMTX byte counter reset; waiting for a fresh sample"
                        if reset
                        else "first MediaMTX byte sample; a second sample is needed"
                    )
                    self._metrics.mark_unavailable(
                        metric_name,
                        reason,
                        source=f"MediaMTX metrics {counter_name} ({source})",
                        timestamp=now,
                    )

    def on_mediamtx_metrics(self, now: float, metrics_text: str) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record MediaMTX metrics")
        self._apply_mediamtx_metrics(timestamp, metrics_text)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def _apply_mediamtx_srtconns(self, now: float, payload: Any) -> None:
        conns = parse_mediamtx_srt_conns(payload)
        active = self._active_source
        matching = [conn for conn in conns if conn.path == active and conn.state == "publish"]
        if not matching:
            for name in ("packet_loss_percent", "latency_ms", "jitter_ms"):
                self._metrics.mark_unavailable(
                    name,
                    "no SRT publish connection telemetry for the active source",
                    source="MediaMTX srtconns",
                    timestamp=now,
                )
            return
        conn = matching[0]
        loss = conn.packet_loss_percent
        if loss is None:
            self._metrics.mark_unavailable(
                "packet_loss_percent",
                "no SRT packets received yet",
                source="MediaMTX srtconns",
                timestamp=now,
            )
        else:
            self._metrics.set_measured(
                "packet_loss_percent",
                loss,
                source="MediaMTX srtconns packet counters",
                timestamp=now,
            )
        if conn.ms_receive_tsb_pd_delay is None:
            self._metrics.mark_unavailable(
                "latency_ms",
                "MediaMTX srtconns did not report msReceiveTsbPdDelay",
                source="MediaMTX srtconns",
                timestamp=now,
            )
        else:
            self._metrics.set_measured(
                "latency_ms",
                conn.ms_receive_tsb_pd_delay,
                source="MediaMTX srtconns msReceiveTsbPdDelay",
                timestamp=now,
            )
        self._metrics.mark_unavailable(
            "jitter_ms",
            "MediaMTX srtconns does not expose jitter",
            source="MediaMTX srtconns",
            timestamp=now,
        )
        if conn.mbps_receive_rate is not None:
            self._metrics.set_measured(
                "incoming_bitrate_kbps",
                conn.mbps_receive_rate * 1000.0,
                source="MediaMTX srtconns mbpsReceiveRate",
                timestamp=now,
            )
        if conn.outbound_frames_discarded is None:
            self._metrics.mark_unavailable(
                "dropped_frames",
                "MediaMTX srtconns did not report outboundFramesDiscarded",
                source="MediaMTX srtconns",
                timestamp=now,
            )
        else:
            self._metrics.set_measured(
                "dropped_frames",
                float(conn.outbound_frames_discarded),
                source="MediaMTX srtconns outboundFramesDiscarded",
                timestamp=now,
            )

    def on_mediamtx_srtconns(self, now: float, payload: Any) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record MediaMTX SRT connection telemetry")
        self._apply_mediamtx_srtconns(timestamp, payload)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def _apply_mediamtx_rtmpconns(self, now: float, payload: Any) -> None:
        conns = parse_mediamtx_rtmp_conns(payload)
        active = self._active_source
        matching = [conn for conn in conns if conn.path == active and conn.state == "publish"]
        if not matching:
            return
        conn = matching[0]
        self._metrics.mark_unavailable(
            "packet_loss_percent",
            "RTMP connections do not expose packet loss telemetry",
            source="MediaMTX rtmpconns",
            timestamp=now,
        )
        self._metrics.mark_unavailable(
            "latency_ms",
            "RTMP connections do not expose latency telemetry",
            source="MediaMTX rtmpconns",
            timestamp=now,
        )
        self._metrics.mark_unavailable(
            "jitter_ms",
            "RTMP connections do not expose jitter telemetry",
            source="MediaMTX rtmpconns",
            timestamp=now,
        )
        if conn.outbound_frames_discarded is None:
            self._metrics.mark_unavailable(
                "dropped_frames",
                "MediaMTX rtmpconns did not report outboundFramesDiscarded",
                source="MediaMTX rtmpconns",
                timestamp=now,
            )
        else:
            self._metrics.set_measured(
                "dropped_frames",
                float(conn.outbound_frames_discarded),
                source="MediaMTX rtmpconns outboundFramesDiscarded",
                timestamp=now,
            )

    def on_mediamtx_rtmpconns(self, now: float, payload: Any) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record MediaMTX RTMP connection telemetry")
        self._apply_mediamtx_rtmpconns(timestamp, payload)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def _apply_ffmpeg_progress(self, now: float, text: str) -> FfmpegProgress:
        progress = parse_ffmpeg_progress(text)
        if progress.fps is not None:
            self._metrics.set_measured(
                "frame_rate", progress.fps, source="ffmpeg progress fps", timestamp=now
            )
        else:
            self._metrics.mark_unavailable(
                "frame_rate",
                "FFmpeg progress did not report a numeric fps",
                source="ffmpeg progress",
                timestamp=now,
            )
        if progress.drop_frames is not None:
            self._metrics.set_measured(
                "dropped_frames",
                float(progress.drop_frames),
                source="ffmpeg progress drop_frames",
                timestamp=now,
            )
        else:
            self._metrics.mark_unavailable(
                "dropped_frames",
                "FFmpeg progress did not report drop_frames",
                source="ffmpeg progress",
                timestamp=now,
            )
        if progress.bitrate_kbps is not None:
            self._metrics.set_measured(
                "incoming_bitrate_kbps",
                progress.bitrate_kbps,
                source="ffmpeg progress bitrate",
                timestamp=now,
            )
        return progress

    def on_ffmpeg_progress(self, now: float, text: str) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record FFmpeg progress")
        self._apply_ffmpeg_progress(timestamp, text)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def on_mediamtx(
        self,
        now: float,
        *,
        metrics_text: Optional[str] = None,
        paths_payload: Any = None,
        srtconns_payload: Any = None,
        rtmpconns_payload: Any = None,
    ) -> List[ReliabilityEvent]:
        """Apply real MediaMTX responses together and evaluate once."""
        timestamp = self._check_time(now)
        self._require_active("record MediaMTX telemetry")
        if paths_payload is not None:
            self._apply_mediamtx_paths(timestamp, paths_payload)
        if metrics_text is not None:
            self._apply_mediamtx_metrics(timestamp, metrics_text)
        if srtconns_payload is not None:
            self._apply_mediamtx_srtconns(timestamp, srtconns_payload)
        if rtmpconns_payload is not None:
            self._apply_mediamtx_rtmpconns(timestamp, rtmpconns_payload)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def sample_resources(self, now: float) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("sample local resources")
        snapshot = self.resource_sampler.sample(timestamp)
        self._merge_snapshot(timestamp, snapshot)
        events = self._evaluate(timestamp)
        self._persist()
        return events

    # -- services and manual overrides -------------------------------------
    def on_service_status(self, now: float, service: str, available: bool) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("record service status")
        if not isinstance(service, str) or not service.strip():
            raise ValueError("service name must be a non-empty string")
        service = service.strip()
        if not isinstance(available, bool):
            raise ValueError("available must be True or False")
        state = self._services.setdefault(
            service, {"available": None, "fail_since": None, "alerted": False}
        )
        if available:
            if state["available"] is not True:
                state["available"] = True
                state["fail_since"] = None
                state["alerted"] = False
                tracker = self._restart_trackers.get(service)
                if tracker is not None:
                    tracker.on_healthy(timestamp)
        else:
            if state["available"] is not False:
                state["available"] = False
                state["fail_since"] = timestamp
                state["alerted"] = False
        if service == "obs":
            self._obs_available = available
        events = self._evaluate(timestamp)
        self._persist()
        return events

    def on_obs_status(self, now: float, available: bool) -> List[ReliabilityEvent]:
        return self.on_service_status(now, "obs", available)

    def _ensure_restart_tracker(self, service: str) -> Optional[RestartTracker]:
        if self.restart_policy is None:
            return None
        if service not in self._restart_trackers:
            self._restart_trackers[service] = RestartTracker(service, self.restart_policy)
        return self._restart_trackers[service]

    def report_restart_failed(self, now: float, service: str) -> RestartDecision:
        """Report that a requested service restart did not restore the service."""
        timestamp = self._check_time(now)
        self._require_active("report a failed service restart")
        if not isinstance(service, str) or service not in self._services:
            raise ValueError(f"unknown service: {service!r}")
        tracker = self._ensure_restart_tracker(service)
        if tracker is None:
            raise ValueError("no restart policy is configured")
        decision = tracker.on_failure(timestamp)
        self._record(
            timestamp, "restart_decision", service=service, decision=decision.to_dict()
        )
        self._persist()
        return decision

    def manual_override(
        self, now: float, *, scene: Optional[str] = None, source: Optional[str] = None
    ) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("apply a manual override")
        if scene is None and source is None:
            raise ValueError("manual_override needs a scene, a source, or both")
        if scene is not None and (not isinstance(scene, str) or not scene.strip()):
            raise ValueError("manual scene must be a non-empty string")
        if source is not None:
            source = self._validate_source(source)
        events: List[ReliabilityEvent] = []
        if scene is not None:
            self._manual_scene = scene.strip()
        if source is not None:
            if self._manual_source != source:
                self._manual_source = source
                self._fail_since = None
                self._outage_disconnect_alerted = False
                self._failback_since = None
                self._low_active = False
                self._low_since = None
                self._low_recover_since = None
                if source != self._active_source:
                    self._switch_active(timestamp, source, events, reason="manual_override")
                state = self._sources[source]
                if state["available"] is True:
                    self._connected_since = timestamp
                    target = LIVE if source == self.config.primary_source else FAILOVER
                    events = self._set_state(timestamp, target, "manual_source_override", events)
                else:
                    self._connected_since = None
                    self._fail_since = timestamp
                    events = self._set_state(
                        timestamp, RECONNECTING, "manual_source_unavailable", events
                    )
        events.extend(self._evaluate(timestamp))
        self._sync_scene(timestamp, events)
        self._persist()
        return events

    def resume_auto(self, now: float) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("resume automatic control")
        if self._manual_scene is None and self._manual_source is None:
            return []
        events: List[ReliabilityEvent] = []
        self._manual_scene = None
        self._manual_source = None
        self._failback_since = None
        events.append(self._record(timestamp, "manual_override_cleared"))
        events.extend(self._evaluate(timestamp))
        self._persist()
        return events

    # -- state helpers ------------------------------------------------------
    def _set_state(
        self, now: float, target: str, reason: str, events: List[ReliabilityEvent]
    ) -> List[ReliabilityEvent]:
        if target == self._state:
            return events
        previous = self._state
        self._state = target
        events.append(
            self._record(
                now,
                "state_changed",
                previous_state=previous,
                state=target,
                reason=reason,
                source=self._active_source,
            )
        )
        return events

    def _reset_source_metrics(self, now: float, source: str) -> None:
        for name in _SOURCE_METRICS:
            self._metrics.mark_unavailable(
                name,
                f"waiting for fresh measurements from source {source!r}",
                source="reliability engine source change",
                timestamp=now,
            )

    def _switch_active(
        self, now: float, source: str, events: List[ReliabilityEvent], reason: str
    ) -> List[ReliabilityEvent]:
        previous = self._active_source
        if previous == source:
            return events
        self._active_source = source
        self._failback_since = None
        self._reset_source_metrics(now, source)
        events.append(
            self._record(
                now,
                "source_changed",
                previous_source=previous,
                source=source,
                reason=reason,
            )
        )
        if self._sources[source]["healthy_since"] is None and self._sources[source]["available"] is True:
            self._sources[source]["healthy_since"] = now
        return events

    def _healthy_alternative(self, now: float, exclude: str) -> Optional[str]:
        cfg = self.config
        candidates: List[str] = []
        if exclude != cfg.primary_source:
            candidates.append(cfg.primary_source)
        for backup in cfg.backup_sources:
            if backup != exclude:
                candidates.append(backup)
        for candidate in candidates:
            state = self._sources[candidate]
            if (
                state["available"] is True
                and not state["explicit_unavailable"]
                and state["evidence_time"] is not None
                and now - state["evidence_time"] <= cfg.no_data_timeout_s
            ):
                return candidate
        return None

    def _fresh_active_bitrate(self, now: float) -> Optional[float]:
        value = self._metrics.get("incoming_bitrate_kbps")
        if value is None or value.quality != MEASURED or value.value is None:
            return None
        if value.timestamp is not None and now - value.timestamp > self.config.metric_stale_after_s:
            return None
        return float(value.value)

    def _resolved_metrics(self, now: float) -> MetricsSnapshot:
        view = self._metrics.resolve(now, stale_after_s=self.config.metric_stale_after_s)
        view.set_measured(
            "reconnection_count",
            float(self._reconnection_count),
            source="reliability engine observed reconnect events",
            timestamp=now,
        )
        active = self._active_source
        source_available: Optional[bool] = None
        if active is not None:
            state = self._sources[active]
            if state["available"] is not None:
                source_available = bool(state["available"])
        if self._state == STOPPED:
            view.set_measured(
                "stream_available",
                False,
                source="reliability engine state",
                timestamp=now,
            )
        elif source_available is not None:
            view.set_measured(
                "stream_available",
                source_available,
                source="observed ingest source availability",
                timestamp=now,
            )
        else:
            view.mark_unavailable(
                "stream_available",
                "no availability measurement for the active source yet",
                source="reliability engine",
                timestamp=now,
            )
        if self._state in (LIVE, DEGRADED, FAILOVER) and self._connected_since is not None:
            view.set_measured(
                "connection_duration_s",
                max(0.0, now - self._connected_since),
                source="reliability engine observed connection time",
                timestamp=now,
            )
        else:
            view.mark_unavailable(
                "connection_duration_s",
                "no active stream connection",
                source="reliability engine",
                timestamp=now,
            )
        return view

    def _measured_values(self, now: float) -> Dict[str, Union[float, bool]]:
        view = self._resolved_metrics(now)
        result: Dict[str, Union[float, bool]] = {}
        for name in METRIC_NAMES:
            value = view.get(name)
            if value is not None and value.quality == MEASURED and value.value is not None:
                result[name] = value.value
        return result

    # -- alerts -------------------------------------------------------------
    def _emit_alert(
        self,
        now: float,
        alert_type: str,
        message: str,
        events: List[ReliabilityEvent],
        *,
        source: Optional[str] = None,
        dedupe_key: Optional[str] = None,
        metrics: Optional[Mapping[str, Any]] = None,
    ) -> AlertDelivery:
        delivery = self.alerts.emit(
            now,
            alert_type,
            message,
            source=source,
            dedupe_key=dedupe_key,
            metrics=dict(metrics or {}),
        )
        if not delivery.suppressed:
            events.append(
                self._record(
                    now,
                    "alert",
                    type=alert_type,
                    alert=delivery.alert.to_dict(),
                    delivered_to=list(delivery.delivered_to),
                    errors=dict(delivery.errors),
                )
            )
        return delivery

    def _emit_disconnected(self, now: float, source: str, events: List[ReliabilityEvent]) -> None:
        self._emit_alert(
            now,
            "stream_disconnected",
            f"Stream source {source!r} disconnected",
            events,
            source=source,
            dedupe_key=source,
            metrics={
                "measured": self._measured_values(now),
                "state": self._state,
            },
        )

    def _emit_reconnected(
        self,
        now: float,
        source: str,
        state: str,
        previous_state: str,
        events: List[ReliabilityEvent],
    ) -> None:
        self._emit_alert(
            now,
            "reconnected",
            f"Stream reconnected via source {source!r}",
            events,
            source=source,
            dedupe_key=source,
            metrics={
                "previous_state": previous_state,
                "state": state,
                "reconnection_count": self._reconnection_count,
                "measured": self._measured_values(now),
            },
        )

    def _emit_low_bitrate(
        self, now: float, source: str, kbps: Optional[float], events: List[ReliabilityEvent]
    ) -> None:
        metrics: Dict[str, Any] = {
            "threshold_kbps": self.config.low_bitrate_kbps,
            "recovery_kbps": self.config.low_bitrate_kbps + self.config.low_bitrate_hysteresis_kbps,
        }
        if kbps is not None:
            metrics["bitrate_kbps"] = kbps
            metrics["quality"] = MEASURED
            message = (
                f"Low bitrate on source {source!r}: {kbps:.1f} kbps "
                f"below {self.config.low_bitrate_kbps:g} kbps"
            )
        else:
            message = f"Low bitrate on source {source!r}"
        self._emit_alert(
            now,
            "low_bitrate",
            message,
            events,
            source=source,
            dedupe_key=source,
            metrics=metrics,
        )

    def _evaluate_resource_alerts(self, now: float, events: List[ReliabilityEvent]) -> List[ReliabilityEvent]:
        cfg = self.config
        view = self._resolved_metrics(now)
        for key, name, threshold, label in (
            ("cpu", "server_cpu_percent", cfg.high_cpu_percent, "CPU"),
            ("memory", "server_memory_percent", cfg.high_memory_percent, "memory"),
        ):
            metric = view.get(name)
            high = (
                metric is not None
                and metric.quality == MEASURED
                and isinstance(metric.value, (int, float))
                and not isinstance(metric.value, bool)
                and float(metric.value) >= threshold
            )
            if high:
                if self._resource_high_since[key] is None:
                    self._resource_high_since[key] = now
                if (
                    not self._resource_alert_sent[key]
                    and self._resource_high_since[key] is not None
                    and now - self._resource_high_since[key] >= cfg.high_resource_delay_s
                ):
                    value = float(metric.value)
                    self._emit_alert(
                        now,
                        "high_resource_usage",
                        f"High {label} usage: {value:.1f}% (threshold {threshold:g}%)",
                        events,
                        source=name,
                        dedupe_key=name,
                        metrics={
                            "metric": name,
                            "value": value,
                            "threshold": threshold,
                            "quality": MEASURED,
                        },
                    )
                    self._resource_alert_sent[key] = True
            else:
                self._resource_high_since[key] = None
                self._resource_alert_sent[key] = False
        return events

    def _evaluate_services(self, now: float, events: List[ReliabilityEvent]) -> List[ReliabilityEvent]:
        cfg = self.config
        for service, state in self._services.items():
            if state["available"] is False and state["fail_since"] is not None:
                if not state["alerted"] and now - state["fail_since"] >= cfg.service_failure_delay_s:
                    self._emit_alert(
                        now,
                        "service_unavailable",
                        f"Service {service!r} is unavailable",
                        events,
                        source=service,
                        dedupe_key=service,
                        metrics={
                            "service": service,
                            "unavailable_for_s": now - state["fail_since"],
                            "measured": self._measured_values(now),
                        },
                    )
                    state["alerted"] = True
                    tracker = self._ensure_restart_tracker(service)
                    if tracker is not None:
                        decision = tracker.on_failure(now)
                        events.append(
                            self._record(
                                now,
                                "restart_decision",
                                service=service,
                                decision=decision.to_dict(),
                            )
                        )
            elif state["available"] is True:
                tracker = self._restart_trackers.get(service)
                if tracker is not None:
                    tracker.on_healthy(now)
                    tracker.tick(now)
        return events

    # -- scene handling -----------------------------------------------------
    def _sync_scene(
        self, now: float, events: List[ReliabilityEvent], *, force: bool = False
    ) -> List[ReliabilityEvent]:
        if self._manual_scene is not None:
            desired = self._manual_scene
        else:
            desired = self.config.scene_map.get(self._state)
        if desired is None:
            return events
        self._desired_scene = desired
        if not self._obs_available:
            return events
        if desired == self._applied_scene:
            return events
        if (
            not force
            and self._last_scene_change_at is not None
            and now - self._last_scene_change_at < self.config.min_scene_interval_s
        ):
            return events
        previous_scene = self._applied_scene
        self._applied_scene = desired
        self._last_scene_change_at = now
        self._scene_request_counter += 1
        request = _obs_request(desired, f"streamkit-reliability-{self._scene_request_counter}")
        events.append(
            self._record(
                now,
                "scene_changed",
                scene=desired,
                previous_scene=previous_scene,
                reason="manual_override" if force else "state_or_recovery",
                request=request,
            )
        )
        return events

    def _fallback_plan(self) -> Dict[str, Any]:
        scene = self.config.scene_map.get("brb")
        if self.config.fallback_video:
            return {
                "type": "backup_video",
                "scene": scene,
                "video_path": self.config.fallback_video,
                "active": self._state == BRB,
            }
        return {
            "type": "brb_scene",
            "scene": scene,
            "video_path": None,
            "active": self._state == BRB,
        }

    # -- core evaluation ----------------------------------------------------
    def _finish(self, now: float, events: List[ReliabilityEvent]) -> List[ReliabilityEvent]:
        self._evaluate_resource_alerts(now, events)
        self._evaluate_services(now, events)
        self._sync_scene(now, events)
        return events

    def _evaluate(self, now: float) -> List[ReliabilityEvent]:
        events: List[ReliabilityEvent] = []
        if self._state == STOPPED:
            return events
        cfg = self.config
        active = self._active_source
        if active is None:
            return events
        src = self._sources[active]

        # Watchdog: no fresh evidence from the active source.
        if (
            src["available"] is True
            and src["evidence_time"] is not None
            and now - src["evidence_time"] >= cfg.no_data_timeout_s
        ):
            timed_out_at = src["evidence_time"] + cfg.no_data_timeout_s
            src["available"] = False
            src["explicit_unavailable"] = False
            src["healthy_since"] = None
            if self._fail_since is None:
                self._fail_since = timed_out_at
            events.append(
                self._record(
                    now,
                    "watchdog_timeout",
                    source=active,
                    last_evidence=src["evidence_time"],
                    timeout_s=cfg.no_data_timeout_s,
                )
            )

        # Startup watchdog: no source became available after start.
        if (
            self._fail_since is None
            and self._state == STARTING
            and src["available"] is not True
            and self._started_at is not None
            and now - self._started_at >= cfg.failure_threshold_s
        ):
            self._fail_since = self._started_at
            src["healthy_since"] = None
            events.append(
                self._record(
                    now,
                    "watchdog_timeout",
                    reason="startup_timeout",
                    source=active,
                    started_at=self._started_at,
                    timeout_s=cfg.failure_threshold_s,
                )
            )

        # A short blip that recovered before the failure threshold must not change state.
        if (
            self._fail_since is not None
            and src["available"] is True
            and self._state in (STARTING, LIVE, DEGRADED, FAILOVER)
        ):
            if src["healthy_since"] is None:
                src["healthy_since"] = now
            self._fail_since = None

        if self._fail_since is not None:
            elapsed = now - self._fail_since

            # Confirm the loss once, without duplicate alerts on repeated ticks.
            if elapsed >= cfg.failure_threshold_s and not self._outage_disconnect_alerted:
                if self._state not in (RECONNECTING, BRB):
                    events = self._set_state(now, RECONNECTING, "connection_failed", events)
                self._outage_disconnect_alerted = True
                self._emit_disconnected(now, active, events)

            # Recover the active source after sustained healthy evidence.
            if src["available"] is True:
                if src["healthy_since"] is None:
                    src["healthy_since"] = now
                if (
                    elapsed >= cfg.failure_threshold_s
                    and src["healthy_since"] is not None
                    and now - src["healthy_since"] >= cfg.recovery_delay_s
                ):
                    previous_state = self._state
                    self._fail_since = None
                    self._outage_disconnect_alerted = False
                    self._failback_since = None
                    self._connected_since = now
                    self._reconnection_count += 1
                    fresh = self._fresh_active_bitrate(now)
                    low_now = fresh is not None and fresh < cfg.low_bitrate_kbps
                    self._low_active = bool(low_now)
                    self._low_since = now if low_now else None
                    self._low_recover_since = None
                    target = (
                        DEGRADED
                        if low_now
                        else (LIVE if active == cfg.primary_source else FAILOVER)
                    )
                    events = self._set_state(now, target, "source_recovered", events)
                    events.append(
                        self._record(
                            now,
                            "reconnected",
                            source=active,
                            previous_state=previous_state,
                            state=target,
                            reconnection_count=self._reconnection_count,
                        )
                    )
                    self._emit_reconnected(now, active, target, previous_state, events)
                    if low_now:
                        self._emit_low_bitrate(now, active, fresh, events)
                    return self._finish(now, events)

            # Ingest failover: switch to another healthy source. This is
            # source failover, not network bonding.
            if (
                elapsed >= cfg.failover_delay_s
                and cfg.failover_enabled
                and self._manual_source is None
            ):
                candidate = self._healthy_alternative(now, exclude=active)
                if candidate is not None:
                    previous_state = self._state
                    previous_source = active
                    events = self._switch_active(now, candidate, events, reason="failover")
                    self._fail_since = None
                    self._outage_disconnect_alerted = False
                    self._failback_since = None
                    self._connected_since = now
                    self._reconnection_count += 1
                    self._low_active = False
                    self._low_since = None
                    self._low_recover_since = None
                    target = LIVE if candidate == cfg.primary_source else FAILOVER
                    events = self._set_state(now, target, "failover", events)
                    events.append(
                        self._record(
                            now,
                            "failover",
                            from_source=previous_source,
                            to_source=candidate,
                            previous_state=previous_state,
                            state=target,
                            mode="source_failover",
                        )
                    )
                    events.append(
                        self._record(
                            now,
                            "reconnected",
                            source=candidate,
                            previous_state=previous_state,
                            state=target,
                            reconnection_count=self._reconnection_count,
                        )
                    )
                    self._emit_reconnected(now, candidate, target, previous_state, events)
                    return self._finish(now, events)

            if elapsed >= cfg.brb_delay_s and self._state != BRB:
                events = self._set_state(now, BRB, "fallback", events)
            return self._finish(now, events)

        # Normal operation: no pending outage.
        if src["available"] is True:
            fresh = self._fresh_active_bitrate(now)

            if self._low_active:
                if fresh is not None:
                    if fresh >= cfg.low_bitrate_kbps + cfg.low_bitrate_hysteresis_kbps:
                        if self._low_recover_since is None:
                            self._low_recover_since = now
                        if now - self._low_recover_since >= cfg.bitrate_recover_delay_s:
                            self._low_active = False
                            self._low_since = None
                            self._low_recover_since = None
                    else:
                        self._low_recover_since = None
            else:
                if fresh is not None and fresh < cfg.low_bitrate_kbps:
                    if self._low_since is None:
                        self._low_since = now
                    if now - self._low_since >= cfg.low_bitrate_delay_s:
                        self._low_active = True
                        self._low_recover_since = None
                elif fresh is not None and fresh >= cfg.low_bitrate_kbps:
                    self._low_since = None

            if self._low_active and self._state in (LIVE, STARTING):
                if self._connected_since is None:
                    self._connected_since = src["healthy_since"] or now
                events = self._set_state(now, DEGRADED, "low_bitrate", events)
                self._emit_low_bitrate(now, active, fresh, events)
            elif not self._low_active:
                if self._state == STARTING:
                    healthy_since = src["healthy_since"]
                    if (
                        healthy_since is not None
                        and now - healthy_since >= cfg.recovery_delay_s
                    ):
                        target = LIVE if active == cfg.primary_source else FAILOVER
                        self._connected_since = healthy_since
                        events = self._set_state(now, target, "stream_started", events)
                elif self._state == DEGRADED:
                    target = LIVE if active == cfg.primary_source else FAILOVER
                    if self._connected_since is None:
                        self._connected_since = now
                    events = self._set_state(now, target, "bitrate_recovered", events)
                elif (
                    self._state == FAILOVER
                    and active != cfg.primary_source
                    and self._manual_source is None
                    and cfg.failback_enabled
                ):
                    primary = self._sources[cfg.primary_source]
                    if (
                        primary["available"] is True
                        and not primary["explicit_unavailable"]
                        and primary["evidence_time"] is not None
                        and now - primary["evidence_time"] <= cfg.no_data_timeout_s
                    ):
                        if self._failback_since is None:
                            self._failback_since = now
                        if now - self._failback_since >= cfg.failback_delay_s:
                            previous_source = active
                            events = self._switch_active(
                                now, cfg.primary_source, events, reason="failback"
                            )
                            self._failback_since = None
                            self._connected_since = now
                            self._reconnection_count += 1
                            events = self._set_state(now, LIVE, "failback", events)
                            events.append(
                                self._record(
                                    now,
                                    "failback",
                                    from_source=previous_source,
                                    to_source=cfg.primary_source,
                                    state=LIVE,
                                )
                            )
                            events.append(
                                self._record(
                                    now,
                                    "reconnected",
                                    source=cfg.primary_source,
                                    previous_state=FAILOVER,
                                    state=LIVE,
                                    reconnection_count=self._reconnection_count,
                                )
                            )
                            self._emit_reconnected(
                                now, cfg.primary_source, LIVE, FAILOVER, events
                            )
                            self._low_active = False
                            self._low_since = None
                            self._low_recover_since = None
                    else:
                        self._failback_since = None
                elif active == cfg.primary_source:
                    self._failback_since = None

        return self._finish(now, events)

    def tick(self, now: float) -> List[ReliabilityEvent]:
        timestamp = self._check_time(now)
        self._require_active("advance the reliability engine")
        events = self._evaluate(timestamp)
        self._persist()
        return events

    # -- snapshot and persistence ------------------------------------------
    def snapshot(self, now: Optional[float] = None) -> Dict[str, Any]:
        if now is None:
            if self._last_now is None:
                raise ValueError("now is required before the first event")
            timestamp = self._last_now
        else:
            timestamp = _finite(now, "now")
        view = self._resolved_metrics(timestamp)
        services: Dict[str, Any] = {}
        for service, state in self._services.items():
            entry = {
                "available": state["available"],
                "fail_since": state["fail_since"],
                "alerted": state["alerted"],
            }
            tracker = self._restart_trackers.get(service)
            if tracker is not None:
                entry["restart"] = tracker.export_state()
            services[service] = entry
        sources = {
            name: {
                "available": state["available"],
                "evidence_time": state["evidence_time"],
                "healthy_since": state["healthy_since"],
                "last_kbps": state["last_kbps"],
                "last_bitrate_time": state["last_bitrate_time"],
            }
            for name, state in self._sources.items()
        }
        return {
            "state": self._state,
            "active_source": self._active_source,
            "started_at": self._started_at,
            "connected_since": self._connected_since,
            "low_bitrate": self._low_active,
            "reconnection_count": self._reconnection_count,
            "manual_override": {"scene": self._manual_scene, "source": self._manual_source},
            "obs_available": self._obs_available,
            "desired_scene": self._desired_scene,
            "applied_scene": self._applied_scene,
            "fallback_plan": self._fallback_plan(),
            "sources": sources,
            "services": services,
            "metrics": view.to_dict(),
            "events_recent": [event.to_dict() for event in list(self._events)[-20:]],
        }

    def export_state(self) -> Dict[str, Any]:
        if self._last_now is None:
            raise ValueError("nothing to save before start(now)")
        sources = {
            name: {
                "available": state["available"],
                "explicit_unavailable": state["explicit_unavailable"],
                "evidence_time": state["evidence_time"],
                "healthy_since": state["healthy_since"],
                "last_kbps": state["last_kbps"],
                "last_bitrate_time": state["last_bitrate_time"],
            }
            for name, state in self._sources.items()
        }
        return {
            "version": 1,
            "state": self._state,
            "active_source": self._active_source,
            "started_at": self._started_at,
            "last_now": self._last_now,
            "connected_since": self._connected_since,
            "fail_since": self._fail_since,
            "outage_disconnect_alerted": self._outage_disconnect_alerted,
            "low_active": self._low_active,
            "low_since": self._low_since,
            "low_recover_since": self._low_recover_since,
            "reconnection_count": self._reconnection_count,
            "failback_since": self._failback_since,
            "manual_scene": self._manual_scene,
            "manual_source": self._manual_source,
            "obs_available": self._obs_available,
            "desired_scene": self._desired_scene,
            "applied_scene": self._applied_scene,
            "last_scene_change_at": self._last_scene_change_at,
            "scene_request_counter": self._scene_request_counter,
            "sources": sources,
            "services": {
                name: {
                    "available": state["available"],
                    "fail_since": state["fail_since"],
                    "alerted": state["alerted"],
                }
                for name, state in self._services.items()
            },
            "restart_trackers": {
                service: tracker.export_state()
                for service, tracker in self._restart_trackers.items()
            },
            "resource_high_since": dict(self._resource_high_since),
            "resource_alert_sent": dict(self._resource_alert_sent),
            "metrics": self._metrics.to_dict(),
            "alerts": self.alerts.export_state(),
        }

    def restore_state(self, state: Mapping[str, Any]) -> None:
        """Restore state safely after an application restart.

        A saved live/failover stream is restored as ``reconnecting`` until
        fresh evidence and the recovery delay are met. Cooldowns, scene dwell
        time, manual overrides, counters and restart trackers are preserved;
        no events or alerts are emitted during restore itself.
        """
        if not isinstance(state, Mapping) or state.get("version") != 1:
            raise ValueError("unsupported reliability state version")
        saved_state = state.get("state")
        if saved_state not in STATES:
            raise ValueError(f"invalid saved reliability state: {saved_state!r}")
        active_source = state.get("active_source")
        if active_source is not None and active_source not in self._sources:
            raise ValueError(f"invalid saved active source: {active_source!r}")
        reconnection_count = state.get("reconnection_count")
        if (
            isinstance(reconnection_count, bool)
            or not isinstance(reconnection_count, int)
            or reconnection_count < 0
        ):
            raise ValueError("invalid saved reconnection_count")
        sources_data = state.get("sources")
        if not isinstance(sources_data, Mapping):
            raise ValueError("saved state is missing sources")
        saved_metrics = state.get("metrics")
        if not isinstance(saved_metrics, Mapping):
            raise ValueError("saved state is missing metrics")
        saved_alerts = state.get("alerts")
        if not isinstance(saved_alerts, Mapping):
            raise ValueError("saved state is missing alerts")
        saved_services = state.get("services", {})
        if not isinstance(saved_services, Mapping):
            raise ValueError("saved services must be an object")
        saved_trackers = state.get("restart_trackers", {})
        if not isinstance(saved_trackers, Mapping):
            raise ValueError("saved restart_trackers must be an object")

        last_now = _optional_finite(state.get("last_now"), "last_now")
        if saved_state != STOPPED and last_now is None:
            raise ValueError("saved active state is missing last_now")
        restored_metrics = MetricsSnapshot()
        for name in METRIC_NAMES:
            raw = saved_metrics.get(name)
            if raw is None:
                continue
            if not isinstance(raw, Mapping):
                raise ValueError(f"saved metric {name!r} must be an object")
            quality = raw.get("quality")
            if quality == UNAVAILABLE:
                restored_metrics.mark_unavailable(
                    name,
                    raw.get("reason") or "no measurement provided",
                    source=raw.get("source"),
                    timestamp=_optional_finite(raw.get("timestamp"), f"{name}.timestamp"),
                )
            else:
                restored_metrics.set(
                    name,
                    raw.get("value"),
                    quality,
                    source=raw.get("source"),
                    timestamp=_optional_finite(raw.get("timestamp"), f"{name}.timestamp"),
                    reason=raw.get("reason"),
                )
        restored_sources: Dict[str, Dict[str, Any]] = {}
        for name in self._source_names():
            raw = sources_data.get(name)
            if not isinstance(raw, Mapping):
                raise ValueError(f"saved state is missing source {name!r}")
            available = raw.get("available")
            if available is not None and not isinstance(available, bool):
                raise ValueError(f"saved source {name!r} availability must be boolean or null")
            explicit = raw.get("explicit_unavailable", False)
            if not isinstance(explicit, bool):
                raise ValueError("saved explicit_unavailable must be boolean")
            restored_sources[name] = {
                "available": available,
                "explicit_unavailable": explicit,
                "evidence_time": _optional_finite(raw.get("evidence_time"), "evidence_time"),
                "healthy_since": _optional_finite(raw.get("healthy_since"), "healthy_since"),
                "last_kbps": _optional_finite(raw.get("last_kbps"), "last_kbps"),
                "last_bitrate_time": _optional_finite(raw.get("last_bitrate_time"), "last_bitrate_time"),
            }
        saved_alert_manager = self.alerts
        saved_alert_manager.restore_state(saved_alerts)

        # Mutate only after validation succeeded.
        self._sources = restored_sources
        self._metrics = restored_metrics
        self._state = saved_state
        self._active_source = active_source
        self._started_at = _optional_finite(state.get("started_at"), "started_at")
        self._last_now = last_now
        self._connected_since = _optional_finite(state.get("connected_since"), "connected_since")
        self._fail_since = _optional_finite(state.get("fail_since"), "fail_since")
        self._outage_disconnect_alerted = bool(state.get("outage_disconnect_alerted", False))
        self._low_active = bool(state.get("low_active", False))
        self._low_since = _optional_finite(state.get("low_since"), "low_since")
        self._low_recover_since = _optional_finite(state.get("low_recover_since"), "low_recover_since")
        self._reconnection_count = reconnection_count
        self._failback_since = _optional_finite(state.get("failback_since"), "failback_since")
        self._manual_scene = state.get("manual_scene")
        if self._manual_scene is not None and not isinstance(self._manual_scene, str):
            raise ValueError("saved manual_scene must be a string or null")
        self._manual_source = state.get("manual_source")
        if self._manual_source is not None and self._manual_source not in self._sources:
            raise ValueError("saved manual_source is invalid")
        self._obs_available = bool(state.get("obs_available", True))
        self._desired_scene = state.get("desired_scene")
        self._applied_scene = state.get("applied_scene")
        self._last_scene_change_at = _optional_finite(
            state.get("last_scene_change_at"), "last_scene_change_at"
        )
        counter = state.get("scene_request_counter", 0)
        if isinstance(counter, bool) or not isinstance(counter, int) or counter < 0:
            raise ValueError("saved scene_request_counter is invalid")
        self._scene_request_counter = counter
        self._services = {}
        for service, raw in saved_services.items():
            if not isinstance(service, str) or not isinstance(raw, Mapping):
                raise ValueError("invalid saved service entry")
            available = raw.get("available")
            if available is not None and not isinstance(available, bool):
                raise ValueError("saved service availability must be boolean or null")
            self._services[service] = {
                "available": available,
                "fail_since": _optional_finite(raw.get("fail_since"), "fail_since"),
                "alerted": bool(raw.get("alerted", False)),
            }
        self._restart_trackers = {}
        for service, raw in saved_trackers.items():
            if not isinstance(service, str) or not isinstance(raw, Mapping):
                raise ValueError("invalid saved restart tracker")
            policy_data = raw.get("policy")
            tracker = RestartTracker(service, RestartPolicy.from_dict(policy_data) if policy_data is not None else self.restart_policy)
            tracker.restore_state(raw)
            self._restart_trackers[service] = tracker
        self._resource_high_since = {"cpu": None, "memory": None}
        self._resource_alert_sent = {"cpu": False, "memory": False}
        saved_high = state.get("resource_high_since", {})
        saved_sent = state.get("resource_alert_sent", {})
        if isinstance(saved_high, Mapping):
            for key in ("cpu", "memory"):
                self._resource_high_since[key] = _optional_finite(saved_high.get(key), "resource_high_since")
        if isinstance(saved_sent, Mapping):
            for key in ("cpu", "memory"):
                self._resource_alert_sent[key] = bool(saved_sent.get(key, False))
        self._inbound_monitors = {}
        self._outbound_monitors = {}
        self._events = deque(maxlen=500)

        # Safe recovery: never assume the old live connection is still healthy.
        if self._state in (LIVE, DEGRADED, FAILOVER):
            self._state = RECONNECTING
            if self._fail_since is None:
                self._fail_since = last_now
            if active_source is not None:
                self._sources[active_source]["healthy_since"] = None
            self._outage_disconnect_alerted = False
        elif self._state == RECONNECTING:
            if self._fail_since is None:
                self._fail_since = last_now
            if active_source is not None:
                self._sources[active_source]["healthy_since"] = None
            self._outage_disconnect_alerted = False
        elif self._state == BRB:
            if self._fail_since is None:
                self._fail_since = last_now
            if active_source is not None:
                self._sources[active_source]["healthy_since"] = None
        self._failback_since = None

    def save_state(self, path: Optional[Union[str, Path]] = None) -> Path:
        target = Path(path) if path is not None else self.state_path
        if target is None:
            raise ValueError("no state path configured")
        payload = self.export_state()
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".streamkit-state-", suffix=".json", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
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

    def load_state(self, path: Optional[Union[str, Path]] = None) -> None:
        target = Path(path) if path is not None else self.state_path
        if target is None:
            raise ValueError("no state path configured")
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read reliability state {target}: {exc}") from None
        self.restore_state(data)

    def _persist(self) -> None:
        if self.state_path is not None and self._last_now is not None:
            self.save_state(self.state_path)
