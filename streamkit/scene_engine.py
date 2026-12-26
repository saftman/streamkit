"""Configurable IRL scene-switching engine driven by real measurements.

The engine maps stream states (starting soon, live, low bitrate, connection
lost, reconnecting, BRB, stream ended) to OBS scene names. It only reacts to
explicit connection events and real bitrate samples; it never invents a
bitrate value. Thresholds, hysteresis, delays and manual overrides are
configurable.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

STATES = (
    "starting_soon",
    "live",
    "low_bitrate",
    "connection_lost",
    "reconnecting",
    "brb",
    "stream_ended",
)

DEFAULT_SCENE_MAP: Dict[str, str] = {
    "starting_soon": "Starting Soon",
    "live": "Ingest",
    "low_bitrate": "Ingest Low-bitrate",
    "connection_lost": "Ingest Offline",
    "reconnecting": "Ingest Offline",
    "brb": "BRB",
    "stream_ended": "Stream Ended",
}


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _non_negative(value: Any, name: str) -> float:
    number = _number(value, name)
    if number < 0:
        raise ValueError(f"{name} must not be negative")
    return number


def _positive(value: Any, name: str) -> float:
    number = _number(value, name)
    if number <= 0:
        raise ValueError(f"{name} must be positive")
    return number


def _validate_scene_map(scene_map: Optional[Dict[str, str]]) -> Dict[str, str]:
    merged = dict(DEFAULT_SCENE_MAP)
    if scene_map is None:
        return merged
    if not isinstance(scene_map, dict):
        raise ValueError("scene_map must be an object mapping state names to OBS scene names")
    for key, value in scene_map.items():
        if key not in STATES:
            raise ValueError(f"unknown scene state: {key!r}")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"scene name for state {key!r} must be a non-empty string")
        merged[key] = value.strip()
    return merged


@dataclass
class SceneSwitcherConfig:
    """Thresholds and scene mappings for :class:`SceneSwitcher`."""

    scene_map: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SCENE_MAP))
    low_bitrate_kbps: float = 1000.0
    hysteresis_kbps: float = 150.0
    low_bitrate_delay_s: float = 5.0
    low_bitrate_recover_delay_s: float = 5.0
    no_data_timeout_s: float = 3.0
    connection_lost_delay_s: float = 1.0
    reconnecting_delay_s: float = 5.0
    brb_delay_s: float = 15.0
    recovery_delay_s: float = 5.0
    starting_soon_min_s: float = 0.0

    def __post_init__(self) -> None:
        self.scene_map = _validate_scene_map(self.scene_map)
        self.low_bitrate_kbps = _positive(self.low_bitrate_kbps, "low_bitrate_kbps")
        self.hysteresis_kbps = _non_negative(self.hysteresis_kbps, "hysteresis_kbps")
        self.low_bitrate_delay_s = _non_negative(self.low_bitrate_delay_s, "low_bitrate_delay_s")
        self.low_bitrate_recover_delay_s = _non_negative(
            self.low_bitrate_recover_delay_s, "low_bitrate_recover_delay_s"
        )
        self.no_data_timeout_s = _positive(self.no_data_timeout_s, "no_data_timeout_s")
        self.connection_lost_delay_s = _non_negative(
            self.connection_lost_delay_s, "connection_lost_delay_s"
        )
        self.reconnecting_delay_s = _non_negative(self.reconnecting_delay_s, "reconnecting_delay_s")
        self.brb_delay_s = _non_negative(self.brb_delay_s, "brb_delay_s")
        self.recovery_delay_s = _non_negative(self.recovery_delay_s, "recovery_delay_s")
        self.starting_soon_min_s = _non_negative(self.starting_soon_min_s, "starting_soon_min_s")
        if self.connection_lost_delay_s > self.reconnecting_delay_s:
            raise ValueError("connection_lost_delay_s must not exceed reconnecting_delay_s")
        if self.reconnecting_delay_s > self.brb_delay_s:
            raise ValueError("reconnecting_delay_s must not exceed brb_delay_s")

    @property
    def recovery_bitrate_kbps(self) -> float:
        """Bitrate required to recover from low bitrate (threshold + hysteresis)."""
        return self.low_bitrate_kbps + self.hysteresis_kbps

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scene_map": dict(self.scene_map),
            "low_bitrate_kbps": self.low_bitrate_kbps,
            "hysteresis_kbps": self.hysteresis_kbps,
            "low_bitrate_delay_s": self.low_bitrate_delay_s,
            "low_bitrate_recover_delay_s": self.low_bitrate_recover_delay_s,
            "no_data_timeout_s": self.no_data_timeout_s,
            "connection_lost_delay_s": self.connection_lost_delay_s,
            "reconnecting_delay_s": self.reconnecting_delay_s,
            "brb_delay_s": self.brb_delay_s,
            "recovery_delay_s": self.recovery_delay_s,
            "starting_soon_min_s": self.starting_soon_min_s,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SceneSwitcherConfig":
        if not isinstance(data, dict):
            raise ValueError("scene config must be a JSON object")
        allowed = set(cls.__dataclass_fields__.keys())
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise ValueError(f"unknown scene config key(s): {', '.join(unknown)}")
        return cls(**data)


def load_scene_config(path: Union[str, Path]) -> SceneSwitcherConfig:
    """Load and validate a JSON scene-switcher configuration file."""
    config_path = Path(path)
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"could not read scene config: {exc}") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid scene config JSON: {exc.msg} at line {exc.lineno}") from None
    return SceneSwitcherConfig.from_dict(data)


@dataclass(frozen=True)
class SceneTransition:
    """One logical state change and its optional OBS scene switch."""

    timestamp: float
    from_state: str
    to_state: str
    from_scene: Optional[str]
    to_scene: Optional[str]
    reason: str

    @property
    def scene_changed(self) -> bool:
        return self.to_scene is not None and self.to_scene != self.from_scene

    def obs_request(self, request_id: str = "streamkit-scene") -> Optional[Dict[str, Any]]:
        """Return an obs-websocket 5 SetCurrentProgramScene request, if needed."""
        if not self.scene_changed:
            return None
        if not isinstance(request_id, str) or not request_id:
            raise ValueError("request_id must be a non-empty string")
        return {
            "op": 6,
            "d": {
                "requestType": "SetCurrentProgramScene",
                "requestId": request_id,
                "requestData": {"sceneName": self.to_scene},
            },
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "from_state": self.from_state,
            "to_state": self.to_state,
            "from_scene": self.from_scene,
            "to_scene": self.to_scene,
            "scene_changed": self.scene_changed,
            "reason": self.reason,
        }


class SceneSwitcher:
    """State machine that decides which OBS scene to show for an IRL stream.

    Feed real measurements with :meth:`on_bitrate`, explicit connection changes
    with :meth:`on_connection`, and periodic time progression with :meth:`tick`.
    Call :meth:`start` before feeding events. Every method returns the new
    :class:`SceneTransition` if the state changed, otherwise ``None``.
    """

    def __init__(self, config: Optional[SceneSwitcherConfig] = None) -> None:
        self.config = config or SceneSwitcherConfig()
        self._state = "starting_soon"
        self._scene: Optional[str] = None
        self._active = False
        self._ended = False
        self._last_now: Optional[float] = None
        self._started_at: Optional[float] = None
        self._connected: Optional[bool] = None
        self._disconnected_explicit = False
        self._disconnected_since: Optional[float] = None
        self._last_bitrate_time: Optional[float] = None
        self._last_kbps: Optional[float] = None
        self._low_since: Optional[float] = None
        self._low_recover_since: Optional[float] = None
        self._recovery_since: Optional[float] = None
        self._manual_scene: Optional[str] = None
        self._history: List[SceneTransition] = []

    @property
    def state(self) -> str:
        return self._state

    @property
    def scene(self) -> Optional[str]:
        return self._scene

    @property
    def manual_override_active(self) -> bool:
        return self._manual_scene is not None

    @property
    def manual_scene(self) -> Optional[str]:
        return self._manual_scene

    @property
    def active(self) -> bool:
        return self._active

    @property
    def last_kbps(self) -> Optional[float]:
        """Last real bitrate sample, or ``None`` if no real data arrived."""
        return self._last_kbps

    @property
    def history(self) -> List[SceneTransition]:
        return list(self._history)

    def snapshot(self) -> Dict[str, Any]:
        return {
            "state": self._state,
            "scene": self._scene,
            "active": self._active,
            "manual_override_active": self.manual_override_active,
            "manual_scene": self._manual_scene,
            "connected": self._connected,
            "last_kbps": self._last_kbps,
            "last_bitrate_time": self._last_bitrate_time,
            "recovery_bitrate_kbps": self.config.recovery_bitrate_kbps,
            "history": [item.to_dict() for item in self._history],
        }

    # -- validation helpers -------------------------------------------------
    def _check_now(self, now: float) -> float:
        timestamp = _number(now, "timestamp")
        if self._last_now is not None and timestamp < self._last_now:
            raise ValueError("timestamps must not go backwards")
        return timestamp

    def _require_active(self, action: str) -> None:
        if not self._active:
            if self._ended:
                raise ValueError(f"stream has ended; cannot {action} until start(now)")
            raise ValueError(f"stream has not started; call start(now) before you {action}")

    # -- transitions --------------------------------------------------------
    def _target_scene(self, state: str) -> Optional[str]:
        return self.config.scene_map.get(state)

    def _change_state(self, now: float, new_state: str, reason: str) -> Optional[SceneTransition]:
        if new_state == self._state:
            return None
        old_state = self._state
        old_scene = self._scene
        new_scene = self._target_scene(new_state)
        self._state = new_state
        if self._manual_scene is None:
            self._scene = new_scene
        transition = SceneTransition(
            timestamp=now,
            from_state=old_state,
            to_state=new_state,
            from_scene=old_scene,
            to_scene=new_scene if self._manual_scene is None else self._manual_scene,
            reason=reason,
        )
        if self._manual_scene is not None:
            transition = SceneTransition(
                timestamp=now,
                from_state=old_state,
                to_state=new_state,
                from_scene=old_scene,
                to_scene=old_scene,
                reason=reason + " (manual override active)",
            )
        self._history.append(transition)
        return transition if transition.scene_changed or transition.to_state != transition.from_state else None

    # -- public lifecycle ---------------------------------------------------
    def start(self, now: float) -> Optional[SceneTransition]:
        """Start a new session in ``starting_soon``."""
        timestamp = self._check_now(now)
        if self._active:
            raise ValueError("stream is already active; call end_stream(now) first")
        self._last_now = timestamp
        self._active = True
        self._ended = False
        self._started_at = timestamp
        self._connected = None
        self._disconnected_explicit = False
        self._disconnected_since = None
        self._last_bitrate_time = None
        self._last_kbps = None
        self._low_since = None
        self._low_recover_since = None
        self._recovery_since = None
        self._manual_scene = None
        previous_state = self._state
        previous_scene = self._scene
        self._state = "starting_soon"
        self._scene = self._target_scene("starting_soon")
        transition = SceneTransition(
            timestamp=timestamp,
            from_state=previous_state,
            to_state="starting_soon",
            from_scene=previous_scene,
            to_scene=self._scene,
            reason="stream_started",
        )
        self._history.append(transition)
        return transition if transition.scene_changed or transition.to_state != transition.from_state else None

    def end_stream(self, now: float) -> Optional[SceneTransition]:
        """End the session and switch to the configured stream-ended scene."""
        timestamp = self._check_now(now)
        self._require_active("end the stream")
        self._last_now = timestamp
        self._active = False
        self._ended = True
        self._disconnected_since = None
        self._low_since = None
        self._low_recover_since = None
        self._recovery_since = None
        self._manual_scene = None
        return self._change_state(timestamp, "stream_ended", "stream_ended")

    def manual_override(self, now: float, scene: str) -> Optional[SceneTransition]:
        """Pause automatic switching and jump to a manually chosen OBS scene."""
        timestamp = self._check_now(now)
        self._require_active("apply a manual override")
        if not isinstance(scene, str) or not scene.strip():
            raise ValueError("manual scene must be a non-empty string")
        scene = scene.strip()
        self._last_now = timestamp
        previous_state = self._state
        previous_scene = self._scene
        self._manual_scene = scene
        self._scene = scene
        transition = SceneTransition(
            timestamp=timestamp,
            from_state=previous_state,
            to_state=previous_state,
            from_scene=previous_scene,
            to_scene=scene,
            reason="manual_override",
        )
        self._history.append(transition)
        return transition if transition.scene_changed else None

    def resume_auto(self, now: float) -> Optional[SceneTransition]:
        """Clear a manual override and switch to the automatic scene immediately."""
        timestamp = self._check_now(now)
        self._require_active("resume automatic switching")
        self._last_now = timestamp
        if self._manual_scene is None:
            return None
        previous_state = self._state
        previous_scene = self._scene
        self._manual_scene = None
        target_scene = self._target_scene(self._state)
        self._scene = target_scene
        transition = SceneTransition(
            timestamp=timestamp,
            from_state=previous_state,
            to_state=previous_state,
            from_scene=previous_scene,
            to_scene=target_scene,
            reason="manual_override_cleared",
        )
        self._history.append(transition)
        return transition if transition.scene_changed else None

    # -- measurements -------------------------------------------------------
    def on_bitrate(self, now: float, kbps: float) -> Optional[SceneTransition]:
        """Feed a real measured bitrate sample in kbps."""
        timestamp = self._check_now(now)
        self._require_active("record a bitrate sample")
        bitrate = _non_negative(kbps, "kbps")
        self._last_now = timestamp

        # Process time-based transitions for the interval before this sample.
        transition = self._advance(timestamp)
        if transition is not None:
            # Keep the first transition of this call and continue state updates.
            pending = transition
        else:
            pending = None

        # If an explicit disconnect is active, ignore late/buffered samples until
        # on_connection(now, True) reconnects the source.
        if self._disconnected_explicit:
            return pending

        # A real sample is evidence of a connection when no explicit state exists,
        # or when the previous loss came from a no-data timeout.
        self._last_bitrate_time = timestamp
        self._last_kbps = bitrate
        if self._connected is None:
            self._connected = True
        if self._disconnected_since is not None and not self._disconnected_explicit:
            self._disconnected_since = None
            self._low_since = None
            self._low_recover_since = None
            self._recovery_since = None
            self._connected = True
            changed = self._change_state(timestamp, "reconnecting", "data_after_timeout")
            if pending is None:
                pending = changed

        changed = self._advance(timestamp)
        if pending is None:
            pending = changed
        return pending

    def on_connection(self, now: float, connected: bool) -> Optional[SceneTransition]:
        """Feed an explicit connection state event from a real monitor."""
        timestamp = self._check_now(now)
        self._require_active("record a connection event")
        if not isinstance(connected, bool):
            raise ValueError("connected must be True or False")
        self._last_now = timestamp
        pending = self._advance(timestamp)
        if connected:
            self._connected = True
            self._disconnected_explicit = False
            if self._state in ("connection_lost", "reconnecting", "brb"):
                self._disconnected_since = None
                self._low_since = None
                self._low_recover_since = None
                self._recovery_since = None
                # Samples from before the outage must not count as fresh data.
                self._last_bitrate_time = None
                changed = self._change_state(timestamp, "reconnecting", "source_reconnected")
                if pending is None:
                    pending = changed
            else:
                # A short blip that recovered before the loss delay must not
                # change state or scene.
                self._disconnected_since = None
        else:
            if self._state != "starting_soon" or self._connected is True:
                self._connected = False
                self._disconnected_explicit = True
                if self._disconnected_since is None:
                    self._disconnected_since = timestamp
                self._low_since = None
                self._low_recover_since = None
                self._recovery_since = None
                self._last_bitrate_time = None
                changed = self._advance(timestamp)
                if pending is None:
                    pending = changed
        return pending

    def tick(self, now: float) -> Optional[SceneTransition]:
        """Advance timers at timestamp ``now`` without adding a new sample."""
        timestamp = self._check_now(now)
        self._require_active("advance the scene switcher")
        self._last_now = timestamp
        return self._advance(timestamp)

    # -- evaluation ---------------------------------------------------------
    def _fresh_bitrate(self, now: float) -> Optional[float]:
        if self._last_bitrate_time is None or self._last_kbps is None:
            return None
        if (now - self._last_bitrate_time) >= self.config.no_data_timeout_s:
            return None
        return self._last_kbps

    def _advance(self, now: float) -> Optional[SceneTransition]:
        if not self._active or self._state == "stream_ended":
            return None
        cfg = self.config
        first_transition: Optional[SceneTransition] = None

        # Detect a stalled real measurement stream once it was running.
        if (
            self._disconnected_since is None
            and self._state not in ("starting_soon",)
            and self._last_bitrate_time is not None
            and (now - self._last_bitrate_time) >= cfg.no_data_timeout_s
        ):
            self._connected = False
            self._disconnected_explicit = False
            self._disconnected_since = self._last_bitrate_time + cfg.no_data_timeout_s
            self._low_since = None
            self._low_recover_since = None
            self._recovery_since = None

        if self._disconnected_since is not None:
            elapsed = now - self._disconnected_since
            if elapsed >= cfg.brb_delay_s:
                target = "brb"
            elif elapsed >= cfg.reconnecting_delay_s:
                target = "reconnecting"
            elif elapsed >= cfg.connection_lost_delay_s:
                target = "connection_lost"
            else:
                target = self._state
            if target != self._state:
                changed = self._change_state(now, target, "connection_lost")
                if first_transition is None:
                    first_transition = changed
            return first_transition

        if self._connected is False:
            return first_transition

        if self._state == "starting_soon":
            fresh = self._fresh_bitrate(now)
            if fresh is None or self._connected is None:
                return first_transition
            if self._started_at is not None and (now - self._started_at) < cfg.starting_soon_min_s:
                return first_transition
            if fresh < cfg.low_bitrate_kbps:
                if self._low_since is None:
                    self._low_since = now
                if now - self._low_since >= cfg.low_bitrate_delay_s:
                    changed = self._change_state(now, "low_bitrate", "stream_started_low_bitrate")
                    if first_transition is None:
                        first_transition = changed
            else:
                self._low_since = None
                changed = self._change_state(now, "live", "first_real_bitrate")
                if first_transition is None:
                    first_transition = changed
            return first_transition

        if self._state == "live":
            fresh = self._fresh_bitrate(now)
            if fresh is None:
                return first_transition
            if fresh < cfg.low_bitrate_kbps:
                if self._low_since is None:
                    self._low_since = now
                if now - self._low_since >= cfg.low_bitrate_delay_s:
                    changed = self._change_state(now, "low_bitrate", "low_bitrate_threshold")
                    if first_transition is None:
                        first_transition = changed
                    self._low_recover_since = None
            else:
                self._low_since = None
            return first_transition

        if self._state == "low_bitrate":
            fresh = self._fresh_bitrate(now)
            if fresh is None:
                return first_transition
            if fresh >= cfg.recovery_bitrate_kbps:
                if self._low_recover_since is None:
                    self._low_recover_since = now
                if now - self._low_recover_since >= cfg.low_bitrate_recover_delay_s:
                    changed = self._change_state(now, "live", "bitrate_recovered")
                    if first_transition is None:
                        first_transition = changed
                    self._low_since = None
                    self._low_recover_since = None
            else:
                self._low_recover_since = None
            return first_transition

        # connection_lost, reconnecting, or brb with a live connection that has
        # reconnected: require sustained healthy real measurements before live.
        if self._state in ("connection_lost", "reconnecting", "brb"):
            if self._connected is True and self._disconnected_since is None:
                fresh = self._fresh_bitrate(now)
                if fresh is not None and fresh >= cfg.recovery_bitrate_kbps:
                    if self._recovery_since is None:
                        self._recovery_since = now
                    if now - self._recovery_since >= cfg.recovery_delay_s:
                        changed = self._change_state(now, "live", "recovered")
                        if first_transition is None:
                            first_transition = changed
                        self._low_since = None
                        self._low_recover_since = None
                        self._recovery_since = None
                else:
                    self._recovery_since = None
            return first_transition

        return first_transition
