"""Authoritative dashboard state, command handling and event fan-out.

The local server is the single source of truth for dashboard clients. Clients
receive an initial snapshot and incremental events over SSE, send commands
with an expected revision and an optional command id, and recover from gaps by
requesting a fresh snapshot. Data that cannot be measured is reported as
unavailable with a reason; no values are invented.
"""

from __future__ import annotations

import copy
import json
import os
import queue
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Tuple, Union

from .alerts import AlertStore, AlertStoreError
from .health import get_health
from .ingest import mask_secret, parse_ingest
from .metrics import parse_mediamtx_paths
from .servers import ServerRegistry
from .setup import (
    SetupConfig,
    SetupStore,
    SetupStoreError,
    ingest_endpoints,
    public_setup_payload,
)

STREAM_TARGETS: Tuple[str, ...] = ("Twitch", "YouTube", "Custom RTMP/SRT")
AUTOMATION_OVERRIDES: Tuple[Optional[str], ...] = (None, "live", "brb")
STATE_VERSION = 1
EVENT_HISTORY = 96
ACTIVITY_HISTORY = 60
SSE_QUEUE_SIZE = 128


class StateError(ValueError):
    """Base class for dashboard state errors."""


class StateStoreError(StateError):
    """Raised when the persisted dashboard preference file is invalid."""


class StateConflict(StateError):
    """Raised when a command's expected revision is no longer current."""

    def __init__(self, message: str, current_revision: int, state: Dict[str, Any]) -> None:
        super().__init__(message)
        self.current_revision = current_revision
        self.state = state


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError(f"{name} must be finite")
    return number


def _default_ingests() -> List[Dict[str, str]]:
    return [{"name": f"Ingest {index}", "url": ""} for index in range(1, 4)]


def _validate_ingests(raw: Any, existing: Optional[List[Dict[str, str]]] = None) -> List[Dict[str, str]]:
    if raw is None:
        return copy.deepcopy(existing) if existing is not None else _default_ingests()
    if not isinstance(raw, list) or len(raw) != 3:
        raise ValueError("settings.ingests must contain exactly three ingests")
    validated: List[Dict[str, str]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            raise ValueError(f"Ingest {index + 1} settings must be an object")
        name = item.get("name", "")
        if not isinstance(name, str):
            raise ValueError(f"Ingest {index + 1} name must be text")
        name = name.strip()
        if not name or len(name) > 80 or any(ord(char) < 32 for char in name):
            raise ValueError(f"Ingest {index + 1} name must be 1 to 80 characters")
        url = item.get("url", "")
        if url is None:
            url = ""
        if not isinstance(url, str):
            raise ValueError(f"Ingest {index + 1} URL must be text")
        url = url.strip()
        if not url and existing is not None and not item.get("clear_url"):
            url = existing[index].get("url", "")
        if url:
            if len(url) > 2048:
                raise ValueError(f"Ingest {index + 1} URL is too long")
            try:
                parse_ingest(url)
            except ValueError as exc:
                raise ValueError(f"Ingest {index + 1} URL is invalid: {exc}") from exc
        validated.append({"name": name, "url": url})
    return validated


def _public_ingests(ingests: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    public: List[Dict[str, Any]] = []
    for index, item in enumerate(ingests):
        url = item.get("url", "")
        parsed = parse_ingest(url) if url else None
        public.append({
            "id": f"ingest-{index + 1}",
            "name": item.get("name", f"Ingest {index + 1}"),
            "configured": bool(url),
            "masked_url": f"{parsed.scheme}://{parsed.host}:{parsed.port}/****" if parsed else "",
            "scheme": parsed.scheme if parsed else "",
            "host": parsed.host if parsed else "",
        })
    return public


def _default_prefs() -> Dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "automation": {"enabled": True, "manual_override": None, "updated_at": None},
        "settings": {
            "ingests": _default_ingests(),"stream_target": STREAM_TARGETS[0], "updated_at": None},
    }


def _validate_prefs(data: Any) -> Dict[str, Any]:
    if not isinstance(data, Mapping):
        raise StateStoreError("dashboard state file must contain a JSON object")
    if data.get("version", STATE_VERSION) != STATE_VERSION:
        raise StateStoreError("unsupported dashboard state file version")
    prefs = _default_prefs()
    automation = data.get("automation", {})
    if not isinstance(automation, Mapping):
        raise StateStoreError("automation state must be an object")
    enabled = automation.get("enabled", True)
    if not isinstance(enabled, bool):
        raise StateStoreError("automation.enabled must be true or false")
    override = automation.get("manual_override")
    if override not in AUTOMATION_OVERRIDES:
        raise StateStoreError("automation.manual_override must be null, 'live' or 'brb'")
    updated = automation.get("updated_at")
    if updated is not None:
        updated = _finite(updated, "automation.updated_at")
    prefs["automation"] = {"enabled": enabled, "manual_override": override, "updated_at": updated}
    settings = data.get("settings", {})
    if not isinstance(settings, Mapping):
        raise StateStoreError("settings must be an object")
    target = settings.get("stream_target", STREAM_TARGETS[0])
    if not isinstance(target, str) or target not in STREAM_TARGETS:
        raise StateStoreError("settings.stream_target is not supported")
    s_updated = settings.get("updated_at")
    if s_updated is not None:
        s_updated = _finite(s_updated, "settings.updated_at")
    try:
        ingests = _validate_ingests(settings.get("ingests"))
    except ValueError as exc:
        raise StateStoreError(str(exc)) from exc
    prefs["settings"] = {"stream_target": target, "ingests": ingests, "updated_at": s_updated}
    return prefs


def _unavailable_monitoring(note: str, *, api_url: Optional[str] = None, error_code: Optional[str] = None) -> Dict[str, Any]:
    return {
        "status": "unavailable",
        "note": note,
        "api_url": api_url,
        "paths": [],
        "primary_ready": False,
        "backup_ready": False,
        "bitrate_kbps": None,
        "outgoing_bitrate_kbps": None,
        "quality": {"status": "unavailable", "label": "Unavailable", "basis": "No measured bitrate is available."},
        "started_at": None,
        "uptime_seconds": None,
        "active_ingest": None,
        "error_code": error_code,
        "updated_at": None,
    }


class RelayMonitor:
    """Read real MediaMTX path/byte counters from the local relay API."""

    def __init__(self, *, timeout: float = 0.8) -> None:
        self.timeout = timeout
        self._previous: Dict[str, Tuple[float, int, int]] = {}

    def probe(self, config: Optional[SetupConfig], now: float) -> Dict[str, Any]:
        if config is None:
            return _unavailable_monitoring("Complete setup to connect MediaMTX monitoring.")
        api_url = f"http://127.0.0.1:{config.api_port}/v3/paths/list"
        if config.deployment != "local":
            return _unavailable_monitoring(
                "This dashboard runs at a different location than the relay. The MediaMTX API listens on loopback on the relay host.",
                api_url=api_url,
                error_code="remote_relay",
            )
        try:
            request = urllib.request.Request(api_url, headers={"Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            paths = parse_mediamtx_paths(payload)
        except (urllib.error.URLError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            self._previous.clear()
            return _unavailable_monitoring(
                f"Cannot reach the MediaMTX API at {api_url}: {exc}",
                api_url=api_url,
                error_code="api_unreachable",
            )

        for name in self._previous.keys() - paths.keys():
            del self._previous[name]

        mono = time.monotonic()
        rows: List[Dict[str, Any]] = []
        active_name: Optional[str] = None
        primary = paths.get(config.stream_key)
        backup = paths.get(config.backup_stream_key) if config.backup_stream_key else None
        if primary is not None and primary.ready:
            active_name = config.stream_key
        elif backup is not None and backup.ready:
            active_name = config.backup_stream_key

        for raw_name, status in paths.items():
            role = "primary" if raw_name == config.stream_key else "other"
            if config.backup_stream_key and raw_name == config.backup_stream_key:
                role = "backup"
            rate_in, rate_out = self._update_rate(raw_name, status, mono)
            rows.append(
                {
                    "name": mask_secret(raw_name),
                    "role": role,
                    "ready": status.ready,
                    "available": status.available,
                    "bytes_received": status.bytes_received,
                    "bytes_sent": status.bytes_sent,
                    "reader_count": status.reader_count,
                    "inbound_frames_in_error": status.inbound_frames_in_error,
                    "source_type": status.source_type,
                    "tracks": list(status.tracks),
                    "incoming_bitrate_kbps": rate_in,
                    "outgoing_bitrate_kbps": rate_out,
                    "is_active": raw_name == active_name,
                }
            )

        active = primary if active_name == config.stream_key else backup if active_name else None
        rate_in: Optional[float] = None
        rate_out: Optional[float] = None
        if active is not None:
            active_role = "primary" if active_name == config.stream_key else "backup"
            active_row = next((row for row in rows if row["role"] == active_role), None)
            if active_row is not None:
                rate_in = active_row["incoming_bitrate_kbps"]
                rate_out = active_row["outgoing_bitrate_kbps"]

        quality = self._quality(rate_in, active is not None, config.low_bitrate_kbps)
        started_at: Optional[str] = None
        uptime_seconds: Optional[float] = None
        if active is not None and active.online_time:
            started_at = active.online_time
            try:
                parsed = datetime.fromisoformat(active.online_time.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                uptime_seconds = max(0.0, round(now - parsed.timestamp(), 1))
            except ValueError:
                uptime_seconds = None

        active_ingest: Optional[str] = None
        if active is not None:
            source_type = (active.source_type or "").lower()
            if "rtmp" in source_type:
                active_ingest = "RTMP"
            elif "srt" in source_type:
                active_ingest = "SRT"
            else:
                active_ingest = config.preferred_protocol.upper()

        if active is not None:
            note = "Measured from the local MediaMTX API."
        elif paths:
            note = "MediaMTX API is reachable, but no configured ingest path is publishing."
        else:
            note = "MediaMTX API is reachable, but it reports no paths."

        return {
            "status": "measured",
            "note": note,
            "api_url": api_url,
            "paths": rows,
            "primary_ready": bool(primary is not None and primary.ready),
            "backup_ready": bool(backup is not None and backup.ready),
            "bitrate_kbps": rate_in if active is not None else None,
            "outgoing_bitrate_kbps": rate_out if active is not None else None,
            "quality": quality,
            "started_at": started_at,
            "uptime_seconds": uptime_seconds,
            "active_ingest": active_ingest,
            "error_code": None,
            "updated_at": now,
        }

    def _update_rate(self, raw_name: str, status: Any, mono: float) -> Tuple[Optional[float], Optional[float]]:
        if not status.ready:
            self._previous.pop(raw_name, None)
            return None, None
        previous = self._previous.get(raw_name)
        self._previous[raw_name] = (mono, status.bytes_received, status.bytes_sent)
        if previous is None:
            return None, None
        old_mono, old_in, old_out = previous
        elapsed = mono - old_mono
        if elapsed <= 0 or status.bytes_received < old_in or status.bytes_sent < old_out:
            return None, None
        rate_in = round(((status.bytes_received - old_in) * 8.0 / 1000.0) / elapsed, 1)
        rate_out = round(((status.bytes_sent - old_out) * 8.0 / 1000.0) / elapsed, 1)
        return rate_in, rate_out

    @staticmethod
    def _quality(rate_in: Optional[float], active: bool, low_threshold: float) -> Dict[str, Any]:
        if not active:
            return {"status": "offline", "label": "Offline", "basis": "No configured ingest path is ready."}
        if rate_in is None:
            return {"status": "measuring", "label": "Measuring", "basis": "Waiting for two byte-counter samples."}
        if rate_in < low_threshold:
            return {
                "status": "low",
                "label": "Low bitrate",
                "basis": f"Measured {rate_in:.0f} kbps is below the configured {low_threshold:.0f} kbps threshold.",
            }
        return {
            "status": "stable",
            "label": "Stable",
            "basis": f"Measured {rate_in:.0f} kbps is above the configured {low_threshold:.0f} kbps threshold.",
        }


class DashboardState:
    """Thread-safe authoritative state for the dashboard and its clients."""

    def __init__(
        self,
        *,
        registry: ServerRegistry,
        alert_store: AlertStore,
        setup_store: SetupStore,
        state_path: Optional[Union[str, os.PathLike]] = None,
        health_provider: Callable[[], Dict[str, Any]] = get_health,
        monitor_probe: Optional[Callable[[Optional[SetupConfig], float], Dict[str, Any]]] = None,
        monitor_timeout: float = 0.8,
        heartbeat_seconds: float = 10.0,
        obs_stale_after: float = 30.0,
    ) -> None:
        self.registry = registry
        self.alert_store = alert_store
        self.setup_store = setup_store
        self.path = Path(state_path) if state_path is not None else Path.home() / ".streamkit" / "dashboard-state.json"
        self._health_provider = health_provider
        self._relay_monitor = RelayMonitor(timeout=monitor_timeout)
        self._monitor_probe = monitor_probe or self._relay_monitor.probe
        self.heartbeat_seconds = max(0.05, float(heartbeat_seconds))
        self._obs_stale_after = max(1.0, float(obs_stale_after))
        self._lock = threading.RLock()
        self._revision = 0
        self._prefs = self._load_prefs()
        self._monitoring: Optional[Dict[str, Any]] = None
        self._obs: Optional[Dict[str, Any]] = None
        self._activity: Deque[Dict[str, Any]] = deque(maxlen=ACTIVITY_HISTORY)
        self._events: Deque[Dict[str, Any]] = deque(maxlen=EVENT_HISTORY)
        self._subscribers: set[queue.Queue] = set()
        self._idempotency: Dict[str, Dict[str, Any]] = {}
        self._idempotency_order: Deque[str] = deque()
        self._closed = False
        self._monitor_stop = threading.Event()
        self._monitor_thread: Optional[threading.Thread] = None

    # -- persistence --------------------------------------------------------
    def _load_prefs(self) -> Dict[str, Any]:
        if not self.path.exists():
            return _default_prefs()
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StateStoreError(f"cannot read dashboard state file {self.path}: {exc}") from None
        return _validate_prefs(data)

    def _write_prefs(self, prefs: Dict[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix=".streamkit-state-", suffix=".json", dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    json.dump(prefs, handle, ensure_ascii=False, indent=2)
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
        except OSError as exc:
            raise StateStoreError(f"cannot write dashboard state file {self.path}: {exc}") from None

    # -- public properties --------------------------------------------------
    @property
    def revision(self) -> int:
        with self._lock:
            return self._revision

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    # -- monitoring ---------------------------------------------------------
    def poll_monitoring(self, now: Optional[float] = None) -> Dict[str, Any]:
        now_ts = time.time() if now is None else _finite(now, "now")
        config: Optional[SetupConfig]
        try:
            config = self.setup_store.load()
        except SetupStoreError as exc:
            config = None
            result = _unavailable_monitoring(f"Cannot load setup: {exc}", error_code="setup_error")
        else:
            try:
                result = dict(self._monitor_probe(config, now_ts))
                if result.get("status") not in ("measured", "unavailable"):
                    raise ValueError("monitor probe returned an unsupported status")
            except Exception as exc:  # never crash the poller on a provider error
                result = _unavailable_monitoring(f"Monitoring probe failed: {exc}", error_code="probe_error")
        result["updated_at"] = now_ts
        with self._lock:
            self._monitoring = result
            return self._commit_locked("monitoring", None, now=now_ts, activity=False)

    def start_monitor(self, interval: float = 2.0) -> None:
        with self._lock:
            if self._monitor_thread is not None and self._monitor_thread.is_alive():
                return
            self._monitor_stop.clear()
            try:
                self.poll_monitoring()
            except Exception:
                pass

            def loop() -> None:
                while not self._monitor_stop.wait(max(0.1, float(interval))):
                    if self.closed:
                        break
                    try:
                        self.poll_monitoring()
                    except Exception:
                        continue

            self._monitor_thread = threading.Thread(target=loop, name="streamkit-state-monitor", daemon=True)
            self._monitor_thread.start()

    def stop_monitor(self) -> None:
        self._monitor_stop.set()

    # -- snapshots ----------------------------------------------------------
    def snapshot(self, now: Optional[float] = None) -> Dict[str, Any]:
        now_ts = time.time() if now is None else _finite(now, "now")
        with self._lock:
            return self._build_snapshot_locked(now_ts)

    def connection_overlay(self, now: Optional[float] = None) -> Dict[str, Any]:
        """Expose current ingest quality without any connection details."""
        now_ts = time.time() if now is None else _finite(now, "now")
        with self._lock:
            monitoring = self._monitoring or {}
            stream = self._build_stream(None, monitoring, now_ts)
            if not stream["measured"] or stream["stale"]:
                return {"status": "unavailable", "bitrate_kbps": None}
            return {
                "status": stream["quality"]["status"],
                "bitrate_kbps": stream["bitrate_kbps"],
            }

    def _build_snapshot_locked(self, now: float) -> Dict[str, Any]:
        setup_config: Optional[SetupConfig] = None
        setup_error: Optional[str] = None
        try:
            setup_config = self.setup_store.load()
        except SetupStoreError as exc:
            setup_error = str(exc)

        try:
            setup_public = public_setup_payload(setup_config or SetupConfig(), configured=setup_config is not None)
            if setup_error:
                setup_public["error"] = setup_error
                setup_public["configured"] = False
        except ValueError as exc:
            setup_public = None
            setup_error = str(exc)

        try:
            alerts = self.alert_store.list(limit=100)
            unread_count = self.alert_store.unread_count()
            alerts_payload: Dict[str, Any] = {"items": alerts, "unread_count": unread_count, "error": None}
        except (AlertStoreError, ValueError) as exc:
            alerts_payload = {"items": [], "unread_count": 0, "error": str(exc)}

        try:
            servers = self.registry.list()
            servers_error = None
        except (OSError, ValueError) as exc:
            servers = []
            servers_error = str(exc)

        try:
            health = self._health_provider()
        except Exception as exc:
            health = {"status": "error", "error": str(exc)}

        monitoring = copy.deepcopy(self._monitoring) if self._monitoring is not None else _unavailable_monitoring(
            "Monitoring has not collected a sample yet."
        )
        monitoring["updated_at"] = monitoring.get("updated_at")
        stream = self._build_stream(setup_config, monitoring, now)
        obs = self._build_obs(now)
        automation = self._build_automation(setup_config, now)
        sources = self._build_sources(setup_config, monitoring)
        settings = self._build_settings()

        return {
            "version": STATE_VERSION,
            "revision": self._revision,
            "generated_at": now,
            "authoritative": "streamkit-local-server",
            "sync": {
                "transport": "sse",
                "events_path": "/api/events",
                "heartbeat_seconds": self.heartbeat_seconds,
            },
            "health": health,
            "setup": setup_public,
            "setup_error": setup_error,
            "servers": servers,
            "servers_error": servers_error,
            "alerts": alerts_payload,
            "monitoring": monitoring,
            "stream": stream,
            "obs": obs,
            "automation": automation,
            "sources": sources,
            "settings": settings,
            "recordings": {
                "status": "unavailable",
                "items": [],
                "note": "No recordings source is connected yet. Recording control is not available in this build.",
            },
            "plugins": {
                "status": "planned",
                "items": [],
                "note": "The plugin system is not implemented yet. External integrations remain extension points for contributors.",
            },
            "activity": list(reversed(self._activity)),
        }

    @staticmethod
    def _build_stream(
        config: Optional[SetupConfig], monitoring: Mapping[str, Any], now: float
    ) -> Dict[str, Any]:
        updated_at = monitoring.get("updated_at")
        if monitoring.get("status") != "measured":
            return {
                "status": "unavailable",
                "status_label": "Status unavailable",
                "measured": False,
                "source": "MediaMTX API",
                "note": monitoring.get("note") or "No measured data is available.",
                "bitrate_kbps": None,
                "outgoing_bitrate_kbps": None,
                "active_source": None,
                "active_ingest": None,
                "started_at": None,
                "uptime_seconds": None,
                "quality": {"status": "unavailable", "label": "Unavailable", "basis": "No measured data is available."},
                "last_updated": updated_at,
                "stale": updated_at is None or (now - float(updated_at)) > max(10.0, 3 * 2.0),
            }
        primary_ready = bool(monitoring.get("primary_ready"))
        backup_ready = bool(monitoring.get("backup_ready"))
        if primary_ready:
            status, label = "live", "Live"
            active_source = mask_secret(config.stream_key) if config is not None else "Primary"
        elif backup_ready:
            status, label = "degraded", "Backup source live"
            active_source = mask_secret(config.backup_stream_key) if config is not None and config.backup_stream_key else "Backup"
        else:
            status, label = "offline", "Offline"
            active_source = None
        quality = monitoring.get("quality") or {"status": "unavailable", "label": "Unavailable", "basis": ""}
        return {
            "status": status,
            "status_label": label,
            "measured": True,
            "source": "MediaMTX API",
            "note": monitoring.get("note") or "",
            "bitrate_kbps": monitoring.get("bitrate_kbps"),
            "outgoing_bitrate_kbps": monitoring.get("outgoing_bitrate_kbps"),
            "active_source": active_source,
            "active_ingest": monitoring.get("active_ingest") if status != "offline" else None,
            "started_at": monitoring.get("started_at") if status != "offline" else None,
            "uptime_seconds": monitoring.get("uptime_seconds") if status != "offline" else None,
            "quality": quality,
            "last_updated": updated_at,
            "stale": updated_at is None or (now - float(updated_at)) > max(10.0, 3 * 2.0),
        }

    def _build_obs(self, now: float) -> Dict[str, Any]:
        if not self._obs:
            return {
                "connected": None,
                "status": "unknown",
                "status_label": "Not checked",
                "scenes": [],
                "current_scene": None,
                "version": None,
                "checked_at": None,
                "stale": False,
                "error": None,
                "error_code": None,
                "control_supported": False,
                "note": "Run an OBS connection test to discover scenes. Live scene switching is not connected yet.",
            }
        checked_at = float(self._obs["checked_at"])
        result = self._obs["result"]
        stale = (now - checked_at) > self._obs_stale_after
        if result.get("ok"):
            note = "Connected when last checked. Live scene switching is not connected yet."
            if stale:
                note = "Last OBS check is stale. Run the test again to refresh the scene list."
            return {
                "connected": True,
                "status": "connected",
                "status_label": "Connected" if not stale else "Connected (check stale)",
                "scenes": list(result.get("scenes") or []),
                "current_scene": result.get("current_scene"),
                "version": result.get("obs_websocket_version"),
                "checked_at": checked_at,
                "stale": stale,
                "error": None,
                "error_code": None,
                "control_supported": False,
                "note": note,
            }
        return {
            "connected": False,
            "status": "failed",
            "status_label": "Connection failed",
            "scenes": [],
            "current_scene": None,
            "version": None,
            "checked_at": checked_at,
            "stale": stale,
            "error": result.get("error"),
            "error_code": result.get("error_code"),
            "control_supported": False,
            "note": "OBS connection test failed. Check OBS WebSocket settings and test again.",
        }

    def _build_automation(self, config: Optional[SetupConfig], now: float) -> Dict[str, Any]:
        automation = self._prefs["automation"]
        enabled = bool(automation["enabled"])
        override = automation["manual_override"]
        if override == "brb":
            status, label = "manual_brb", "Manual BRB override"
        elif override == "live":
            status, label = "manual_live", "Manual live override"
        elif not enabled:
            status, label = "disabled", "Disabled"
        else:
            status, label = "automatic", "Armed"
        scene_map: Dict[str, str] = {}
        thresholds: Dict[str, Any] = {"low_bitrate_kbps": None, "recovery_delay_s": None}
        if config is not None:
            try:
                scene_map = dict(config.reliability_config().scene_map)
                thresholds = {
                    "low_bitrate_kbps": config.low_bitrate_kbps,
                    "recovery_delay_s": config.recovery_delay_s,
                }
            except ValueError:
                scene_map = {}
        return {
            "enabled": enabled,
            "manual_override": override,
            "status": status,
            "status_label": label,
            "scene_map": scene_map,
            "thresholds": thresholds,
            "transport_connected": False,
            "note": "Automation settings and manual overrides are synced. Live OBS scene switching is not connected yet.",
            "updated_at": automation.get("updated_at"),
        }

    def _build_sources(self, config: Optional[SetupConfig], monitoring: Mapping[str, Any]) -> List[Dict[str, Any]]:
        if config is None:
            return []
        try:
            endpoints = ingest_endpoints(config, reveal=False)
        except ValueError:
            return []
        rows: List[Dict[str, Any]] = []
        primary = endpoints["primary"]
        rows.append(
            {
                "id": "primary",
                "label": "Primary ingest",
                "source_type": config.source,
                "protocol": config.preferred_protocol,
                "rtmp_url": primary["rtmp_url"],
                "srt_url": primary["srt_url"],
                "obs_rtmp_server": primary["obs_rtmp_server"],
                "obs_stream_key": primary["obs_stream_key"],
                "ready": monitoring.get("primary_ready") if monitoring.get("status") == "measured" else None,
            }
        )
        backup = endpoints.get("backup")
        if backup:
            rows.append(
                {
                    "id": "backup",
                    "label": "Backup ingest",
                    "source_type": config.source,
                    "protocol": config.preferred_protocol,
                    "rtmp_url": backup["rtmp_url"],
                    "srt_url": backup["srt_url"],
                    "obs_rtmp_server": backup["obs_rtmp_server"],
                    "obs_stream_key": backup["obs_stream_key"],
                    "ready": monitoring.get("backup_ready") if monitoring.get("status") == "measured" else None,
                }
            )
        return rows

    def _build_settings(self) -> Dict[str, Any]:
        settings = self._prefs["settings"]
        return {
            "stream_target": settings["stream_target"],
            "available_targets": list(STREAM_TARGETS),
            "ingests": _public_ingests(settings.get("ingests") or _default_ingests()),
            "updated_at": settings.get("updated_at"),
        }

    # -- events and subscriptions ------------------------------------------
    def subscribe(self, since: Optional[int] = None) -> Tuple[List[Tuple[str, Dict[str, Any], Optional[int]]], queue.Queue]:
        now = time.time()
        with self._lock:
            subscriber: queue.Queue = queue.Queue(maxsize=SSE_QUEUE_SIZE)
            self._subscribers.add(subscriber)
            initial: List[Tuple[str, Dict[str, Any], Optional[int]]] = []
            rev = self._revision
            if since is None or since > rev or (self._events and since < self._events[0]["revision"] - 1):
                initial.append(("snapshot", self._build_snapshot_locked(now), rev))
            elif since < rev:
                for event in self._events:
                    if event["revision"] > since:
                        initial.append(("state", copy.deepcopy(event["data"]), event["revision"]))
            else:
                initial.append(("heartbeat", {"revision": rev, "at": now}, None))
            return initial, subscriber

    def unsubscribe(self, subscriber: queue.Queue) -> None:
        with self._lock:
            self._subscribers.discard(subscriber)

    def _broadcast_locked(self, event: Dict[str, Any]) -> None:
        for subscriber in list(self._subscribers):
            try:
                subscriber.put_nowait(event)
            except queue.Full:
                try:
                    subscriber.get_nowait()
                except queue.Empty:
                    pass
                try:
                    subscriber.put_nowait(event)
                except queue.Full:
                    pass

    def _commit_locked(
        self,
        reason: str,
        message: Optional[str],
        *,
        now: float,
        activity: bool = True,
    ) -> Dict[str, Any]:
        self._revision += 1
        if activity and message:
            self._activity.append({"revision": self._revision, "at": now, "type": reason, "message": message})
        snapshot = self._build_snapshot_locked(now)
        event = {"event": "state", "revision": self._revision, "at": now, "data": snapshot}
        self._events.append(event)
        self._broadcast_locked(event)
        return snapshot

    def external_update(self, reason: str, message: str, *, now: Optional[float] = None) -> Dict[str, Any]:
        now_ts = time.time() if now is None else _finite(now, "now")
        with self._lock:
            return self._commit_locked(reason, message, now=now_ts)

    # -- OBS probe recording -----------------------------------------------
    def record_obs_probe(self, result: Mapping[str, Any], *, now: Optional[float] = None) -> Dict[str, Any]:
        if not isinstance(result, Mapping):
            raise ValueError("OBS probe result must be an object")
        safe = _safe_obs_result(result)
        now_ts = time.time() if now is None else _finite(now, "now")
        with self._lock:
            self._obs = {"checked_at": now_ts, "result": safe}
            message = "OBS connection test succeeded." if safe["ok"] else "OBS connection test failed."
            return self._commit_locked("obs.probe", message, now=now_ts)

    # -- commands -----------------------------------------------------------
    def apply_command(self, payload: Mapping[str, Any], *, now: Optional[float] = None) -> Dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise ValueError("command must be a JSON object")
        unknown = sorted(set(payload) - {"type", "payload", "expected_revision", "command_id"})
        if unknown:
            raise ValueError(f"unknown command field(s): {', '.join(unknown)}")
        command_type = payload.get("type")
        if not isinstance(command_type, str) or not command_type.strip():
            raise ValueError("type must be a non-empty string")
        args = payload.get("payload", {})
        if not isinstance(args, Mapping):
            raise ValueError("payload must be an object")
        expected = payload.get("expected_revision")
        if expected is not None:
            if isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
                raise ValueError("expected_revision must be a non-negative integer")
        command_id = payload.get("command_id")
        if command_id is not None:
            if not isinstance(command_id, str) or not command_id.strip() or len(command_id) > 128:
                raise ValueError("command_id must be a non-empty string of at most 128 characters")
            command_id = command_id.strip()
        now_ts = time.time() if now is None else _finite(now, "now")

        with self._lock:
            if command_id and command_id in self._idempotency:
                cached = self._idempotency[command_id]
                return {
                    "ok": True,
                    "duplicate": True,
                    "command_id": command_id,
                    "revision": cached["revision"],
                    "result": copy.deepcopy(cached["result"]),
                    "state": self._build_snapshot_locked(now_ts),
                }
            if expected is not None and expected != self._revision:
                raise StateConflict(
                    "State changed on another client. The latest state has been sent; review and try again.",
                    self._revision,
                    self._build_snapshot_locked(now_ts),
                )
            candidate = copy.deepcopy(self._prefs)
            if command_type == "automation.set":
                result, message = self._apply_automation_command(candidate, args, now_ts)
            elif command_type == "settings.update":
                result, message = self._apply_settings_command(candidate, args, now_ts)
            else:
                raise ValueError(f"unsupported command type: {command_type!r}")
            self._write_prefs(candidate)
            self._prefs = candidate
            snapshot = self._commit_locked(command_type, message, now=now_ts)
            if command_id:
                self._idempotency[command_id] = {"revision": self._revision, "result": copy.deepcopy(result)}
                self._idempotency_order.append(command_id)
                while len(self._idempotency_order) > 128:
                    old = self._idempotency_order.popleft()
                    self._idempotency.pop(old, None)
            return {
                "ok": True,
                "duplicate": False,
                "command_id": command_id,
                "revision": self._revision,
                "result": result,
                "state": snapshot,
            }

    @staticmethod
    def _apply_automation_command(
        candidate: Dict[str, Any], args: Mapping[str, Any], now: float
    ) -> Tuple[Dict[str, Any], str]:
        unknown = sorted(set(args) - {"enabled", "manual_override"})
        if unknown:
            raise ValueError(f"unknown automation field(s): {', '.join(unknown)}")
        if not args:
            raise ValueError("automation.set needs enabled and/or manual_override")
        current = candidate["automation"]
        enabled = args.get("enabled", current["enabled"])
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be true or false")
        override = args.get("manual_override", current["manual_override"])
        if override not in AUTOMATION_OVERRIDES:
            raise ValueError("manual_override must be null, 'live' or 'brb'")
        current["enabled"] = enabled
        current["manual_override"] = override
        current["updated_at"] = now
        if override == "brb":
            message = "Automation manual override set to BRB."
        elif override == "live":
            message = "Automation manual override set to Live."
        else:
            message = f"Automation {'enabled' if enabled else 'disabled'}; automatic mode."
        return {"enabled": enabled, "manual_override": override}, message

    @staticmethod
    def _apply_settings_command(
        candidate: Dict[str, Any], args: Mapping[str, Any], now: float
    ) -> Tuple[Dict[str, Any], str]:
        unknown = sorted(set(args) - {"stream_target", "ingests"})
        if unknown:
            raise ValueError(f"unknown settings field(s): {', '.join(unknown)}")
        if "stream_target" not in args and "ingests" not in args:
            raise ValueError("settings.update requires stream_target or ingests")
        target = args.get("stream_target", candidate["settings"].get("stream_target"))
        if not isinstance(target, str) or target not in STREAM_TARGETS:
            raise ValueError(f"stream_target must be one of: {', '.join(STREAM_TARGETS)}")
        candidate["settings"]["stream_target"] = target
        if "ingests" in args:
            candidate["settings"]["ingests"] = _validate_ingests(
                args.get("ingests"), candidate["settings"].get("ingests") or _default_ingests()
            )
        candidate["settings"]["updated_at"] = now
        message = "Ingest settings saved." if "ingests" in args else f"Stream target set to {target}."
        return {"stream_target": target, "ingests": _public_ingests(candidate["settings"].get("ingests") or _default_ingests())}, message

    # -- lifecycle ----------------------------------------------------------
    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._monitor_stop.set()
            for subscriber in list(self._subscribers):
                try:
                    subscriber.put_nowait(None)
                except queue.Full:
                    try:
                        subscriber.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        subscriber.put_nowait(None)
                    except queue.Full:
                        pass


def _safe_obs_result(result: Mapping[str, Any]) -> Dict[str, Any]:
    scenes: List[str] = []
    raw_scenes = result.get("scenes")
    if isinstance(raw_scenes, (list, tuple)):
        scenes = [scene for scene in raw_scenes if isinstance(scene, str)][:200]
    version = result.get("obs_websocket_version")
    current = result.get("current_scene")
    error = result.get("error")
    error_code = result.get("error_code")
    rpc = result.get("rpc_version")
    elapsed = result.get("elapsed_ms")
    return {
        "ok": bool(result.get("ok")),
        "host": result.get("host") if isinstance(result.get("host"), str) else None,
        "port": result.get("port") if isinstance(result.get("port"), int) and not isinstance(result.get("port"), bool) else None,
        "tls": bool(result.get("tls", False)),
        "obs_websocket_version": version if isinstance(version, str) else None,
        "rpc_version": rpc if isinstance(rpc, int) and not isinstance(rpc, bool) else None,
        "authenticated": bool(result.get("authenticated", False)),
        "scenes": scenes,
        "current_scene": current if isinstance(current, str) else None,
        "error": error if isinstance(error, str) else None,
        "error_code": error_code if isinstance(error_code, str) else None,
        "elapsed_ms": elapsed if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) else None,
    }

