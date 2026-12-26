"""Extensible alert engine with cooldowns, duplicate suppression and local storage.

Built-in channels cover local dashboard notifications and in-memory or callback
delivery. External integrations (webhooks, email, chat, mobile push) are
deliberately left out so they can be added as separate channels without
changing the core. All timestamps use the caller's time base; use Unix time if
cooldowns must survive an application restart.
"""

from __future__ import annotations

import json
import math
import os
import secrets
import tempfile
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Sequence, Tuple

ALERT_TYPES: Tuple[str, ...] = (
    "stream_disconnected",
    "low_bitrate",
    "reconnected",
    "high_resource_usage",
    "service_unavailable",
)
SEVERITIES: Tuple[str, ...] = ("info", "warning", "critical")
DEFAULT_SEVERITY: Dict[str, str] = {
    "stream_disconnected": "critical",
    "low_bitrate": "warning",
    "reconnected": "info",
    "high_resource_usage": "warning",
    "service_unavailable": "critical",
}


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _optional_text(value: Any, name: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string or None")
    stripped = value.strip()
    return stripped or None


@dataclass(frozen=True)
class Alert:
    id: str
    type: str
    severity: str
    message: str
    timestamp: float
    source: Optional[str] = None
    dedupe_key: Optional[str] = None
    metrics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("alert id must be a non-empty string")
        if self.type not in ALERT_TYPES:
            raise ValueError(f"unsupported alert type: {self.type!r}")
        if self.severity not in SEVERITIES:
            raise ValueError(f"unsupported alert severity: {self.severity!r}")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("alert message must be a non-empty string")
        object.__setattr__(self, "timestamp", _finite(self.timestamp, "timestamp"))
        object.__setattr__(self, "source", _optional_text(self.source, "source"))
        object.__setattr__(self, "dedupe_key", _optional_text(self.dedupe_key, "dedupe_key"))
        if not isinstance(self.metrics, Mapping):
            raise ValueError("alert metrics must be a mapping")
        copied = dict(self.metrics)
        try:
            json.dumps(copied, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"alert metrics must be JSON-serializable: {exc}") from None
        object.__setattr__(self, "metrics", copied)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "severity": self.severity,
            "message": self.message,
            "timestamp": self.timestamp,
            "source": self.source,
            "dedupe_key": self.dedupe_key,
            "metrics": dict(self.metrics),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Alert":
        if not isinstance(data, Mapping):
            raise ValueError("alert data must be an object")
        try:
            return cls(
                id=data["id"],
                type=data["type"],
                severity=data["severity"],
                message=data["message"],
                timestamp=data["timestamp"],
                source=data.get("source"),
                dedupe_key=data.get("dedupe_key"),
                metrics=data.get("metrics", {}),
            )
        except KeyError as exc:
            raise ValueError(f"alert data is missing field {exc.args[0]!r}") from None


@dataclass(frozen=True)
class AlertConfig:
    """Default cooldown and optional per-type cooldown overrides (seconds)."""

    cooldown_s: float = 30.0
    cooldowns: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        cooldown = _finite(self.cooldown_s, "cooldown_s")
        if cooldown < 0:
            raise ValueError("cooldown_s must not be negative")
        object.__setattr__(self, "cooldown_s", cooldown)
        if not isinstance(self.cooldowns, Mapping):
            raise ValueError("cooldowns must be a mapping of alert type to seconds")
        cleaned: Dict[str, float] = {}
        for key, value in self.cooldowns.items():
            if key not in ALERT_TYPES:
                raise ValueError(f"unknown alert type in cooldowns: {key!r}")
            seconds = _finite(value, f"cooldowns[{key!r}]")
            if seconds < 0:
                raise ValueError(f"cooldown for {key!r} must not be negative")
            cleaned[key] = seconds
        object.__setattr__(self, "cooldowns", cleaned)

    def cooldown_for(self, alert_type: str) -> float:
        if alert_type not in ALERT_TYPES:
            raise ValueError(f"unsupported alert type: {alert_type!r}")
        return self.cooldowns.get(alert_type, self.cooldown_s)


class AlertChannel:
    """Base class for alert delivery channels."""

    name: str = "channel"

    def send(self, alert: Alert) -> None:  # pragma: no cover - interface method
        raise NotImplementedError


class InMemoryAlertChannel(AlertChannel):
    """Keep delivered alerts in memory (useful for tests and previews)."""

    def __init__(self, name: str = "memory") -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("channel name must be a non-empty string")
        self.name = name
        self.alerts: List[Alert] = []

    def send(self, alert: Alert) -> None:
        self.alerts.append(alert)


class CallbackAlertChannel(AlertChannel):
    """Deliver alerts to a caller-provided callback."""

    def __init__(self, name: str, callback: Callable[[Alert], None]) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("channel name must be a non-empty string")
        if not callable(callback):
            raise ValueError("callback must be callable")
        self.name = name
        self.callback = callback

    def send(self, alert: Alert) -> None:
        self.callback(alert)


class AlertStoreError(ValueError):
    """Raised when the local alert store is invalid or cannot be read."""


class AlertStore:
    """Local JSON alert store used by dashboard notifications.

    Records persist across restarts and support acknowledgement. Writes are
    atomic and private where file permissions are supported.
    """

    def __init__(self, path: Optional[os.PathLike | str] = None, *, max_alerts: int = 200) -> None:
        if isinstance(max_alerts, bool) or not isinstance(max_alerts, int) or max_alerts < 1:
            raise ValueError("max_alerts must be a positive integer")
        self.path = Path(path) if path is not None else Path.home() / ".streamkit" / "alerts.json"
        self.max_alerts = max_alerts
        self._lock = threading.RLock()
        self._records: List[Dict[str, Any]] = self._load()

    def _load(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AlertStoreError(f"cannot read alert store {self.path}: {exc}") from None
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("alerts"), list):
            raise AlertStoreError(f"invalid alert store file: {self.path}")
        records: List[Dict[str, Any]] = []
        for item in data["alerts"]:
            if not isinstance(item, dict):
                raise AlertStoreError("alert store records must be objects")
            try:
                alert = Alert.from_dict(item)
            except ValueError as exc:
                raise AlertStoreError(f"invalid alert record: {exc}") from None
            acknowledged = item.get("acknowledged", False)
            acknowledged_at = item.get("acknowledged_at")
            if not isinstance(acknowledged, bool):
                raise AlertStoreError("alert acknowledged flag must be boolean")
            if acknowledged_at is not None and not isinstance(acknowledged_at, str):
                raise AlertStoreError("alert acknowledged_at must be a string or null")
            record = alert.to_dict()
            record["acknowledged"] = acknowledged
            record["acknowledged_at"] = acknowledged_at
            records.append(record)
        return records[-self.max_alerts :]

    def _save_locked(self) -> None:
        payload = {"version": 1, "alerts": self._records}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".streamkit-alerts-", suffix=".json", dir=str(self.path.parent))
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

    @staticmethod
    def _copy(record: Mapping[str, Any]) -> Dict[str, Any]:
        copied = dict(record)
        copied["metrics"] = dict(record.get("metrics", {}))
        return copied

    def add(self, alert: Alert) -> Dict[str, Any]:
        if not isinstance(alert, Alert):
            raise ValueError("alert must be an Alert")
        with self._lock:
            record = alert.to_dict()
            record["acknowledged"] = False
            record["acknowledged_at"] = None
            self._records.append(record)
            self._records = self._records[-self.max_alerts :]
            self._save_locked()
            return self._copy(record)

    def list(self, *, unread_only: bool = False, limit: int = 100) -> List[Dict[str, Any]]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("limit must be an integer between 1 and 500")
        with self._lock:
            records = [
                self._copy(record)
                for record in reversed(self._records)
                if not unread_only or not record.get("acknowledged")
            ]
            return records[:limit]

    def unread_count(self) -> int:
        with self._lock:
            return sum(1 for record in self._records if not record.get("acknowledged"))

    def acknowledge(self, alert_id: str) -> Optional[Dict[str, Any]]:
        if not isinstance(alert_id, str) or not alert_id.strip():
            raise ValueError("alert id must be a non-empty string")
        with self._lock:
            for record in self._records:
                if record.get("id") == alert_id:
                    if not record.get("acknowledged"):
                        record["acknowledged"] = True
                        record["acknowledged_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
                        self._save_locked()
                    return self._copy(record)
            return None

    def acknowledge_all(self) -> int:
        with self._lock:
            now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            changed = 0
            for record in self._records:
                if not record.get("acknowledged"):
                    record["acknowledged"] = True
                    record["acknowledged_at"] = now
                    changed += 1
            if changed:
                self._save_locked()
            return changed


class DashboardAlertChannel(AlertChannel):
    """Persist alerts for dashboard notifications via :class:`AlertStore`."""

    name = "dashboard"

    def __init__(self, store: AlertStore) -> None:
        if not isinstance(store, AlertStore):
            raise ValueError("store must be an AlertStore")
        self.store = store

    def send(self, alert: Alert) -> None:
        self.store.add(alert)


@dataclass(frozen=True)
class AlertDelivery:
    alert: Alert
    suppressed: bool
    reason: Optional[str]
    delivered_to: Tuple[str, ...]
    errors: Mapping[str, str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "alert": self.alert.to_dict(),
            "suppressed": self.suppressed,
            "reason": self.reason,
            "delivered_to": list(self.delivered_to),
            "errors": dict(self.errors),
        }


class AlertManager:
    """Emits alerts with duplicate suppression and per-type cooldowns."""

    def __init__(
        self,
        config: Optional[AlertConfig] = None,
        channels: Sequence[AlertChannel] = (),
        *,
        max_history: int = 200,
    ) -> None:
        if isinstance(max_history, bool) or not isinstance(max_history, int) or max_history < 1:
            raise ValueError("max_history must be a positive integer")
        self.config = config or AlertConfig()
        self._channels: List[AlertChannel] = []
        for channel in channels:
            self.register_channel(channel)
        self._last_emitted: Dict[Tuple[str, str], float] = {}
        self._history: Deque[AlertDelivery] = deque(maxlen=max_history)

    @property
    def channels(self) -> Tuple[AlertChannel, ...]:
        return tuple(self._channels)

    def register_channel(self, channel: AlertChannel) -> None:
        if not isinstance(channel, AlertChannel):
            raise ValueError("channel must be an AlertChannel")
        if not isinstance(channel.name, str) or not channel.name.strip():
            raise ValueError("channel name must be a non-empty string")
        if any(existing.name == channel.name for existing in self._channels):
            raise ValueError(f"duplicate alert channel name: {channel.name!r}")
        self._channels.append(channel)

    def _new_alert(
        self,
        alert_type: str,
        message: str,
        severity: str,
        timestamp: float,
        source: Optional[str],
        dedupe_key: Optional[str],
        metrics: Optional[Mapping[str, Any]],
    ) -> Alert:
        return Alert(
            id=secrets.token_hex(8),
            type=alert_type,
            severity=severity,
            message=message,
            timestamp=timestamp,
            source=source,
            dedupe_key=dedupe_key,
            metrics=dict(metrics or {}),
        )

    def emit(
        self,
        now: float,
        alert_type: str,
        message: str,
        *,
        severity: Optional[str] = None,
        source: Optional[str] = None,
        dedupe_key: Optional[str] = None,
        metrics: Optional[Mapping[str, Any]] = None,
    ) -> AlertDelivery:
        timestamp = _finite(now, "now")
        if alert_type not in ALERT_TYPES:
            raise ValueError(f"unsupported alert type: {alert_type!r}")
        chosen_severity = DEFAULT_SEVERITY[alert_type] if severity is None else severity
        if chosen_severity not in SEVERITIES:
            raise ValueError(f"unsupported alert severity: {chosen_severity!r}")
        if not isinstance(message, str) or not message.strip():
            raise ValueError("alert message must be a non-empty string")
        source = _optional_text(source, "source")
        dedupe_key = _optional_text(dedupe_key, "dedupe_key")
        key = (alert_type, dedupe_key or source or "")
        alert = self._new_alert(
            alert_type, message, chosen_severity, timestamp, source, dedupe_key, metrics
        )
        cooldown = self.config.cooldown_for(alert_type)
        last = self._last_emitted.get(key)
        if last is not None and timestamp - last < cooldown:
            delivery = AlertDelivery(
                alert=alert,
                suppressed=True,
                reason=f"cooldown active for {alert_type} ({timestamp - last:.2f}s < {cooldown:g}s)",
                delivered_to=(),
                errors={},
            )
            self._history.append(delivery)
            return delivery
        self._last_emitted[key] = timestamp
        delivered: List[str] = []
        errors: Dict[str, str] = {}
        for channel in self._channels:
            try:
                channel.send(alert)
                delivered.append(channel.name)
            except Exception as exc:  # A broken integration must not stop other channels.
                errors[channel.name] = f"{type(exc).__name__}: {exc}"
        delivery = AlertDelivery(
            alert=alert,
            suppressed=False,
            reason=None,
            delivered_to=tuple(delivered),
            errors=errors,
        )
        self._history.append(delivery)
        return delivery

    def recent(self, limit: int = 50) -> List[AlertDelivery]:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        items = list(self._history)
        items.reverse()
        return items[:limit]

    def export_state(self) -> Dict[str, Any]:
        return {
            "version": 1,
            "last_emitted": [
                {"type": alert_type, "key": key, "timestamp": timestamp}
                for (alert_type, key), timestamp in sorted(self._last_emitted.items())
            ],
        }

    def restore_state(self, state: Mapping[str, Any]) -> None:
        if not isinstance(state, Mapping) or state.get("version") != 1:
            raise ValueError("unsupported alert manager state")
        entries = state.get("last_emitted")
        if not isinstance(entries, list):
            raise ValueError("alert manager state is missing last_emitted")
        restored: Dict[Tuple[str, str], float] = {}
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise ValueError("alert manager last_emitted entries must be objects")
            alert_type = entry.get("type")
            key = entry.get("key")
            if alert_type not in ALERT_TYPES:
                raise ValueError(f"unsupported alert type in state: {alert_type!r}")
            if not isinstance(key, str):
                raise ValueError("alert manager cooldown key must be a string")
            timestamp = _finite(entry.get("timestamp"), "timestamp")
            restored[(alert_type, key)] = timestamp
        self._last_emitted = restored

    def clear_cooldowns(self) -> None:
        self._last_emitted.clear()
