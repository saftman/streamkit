"""Detect stream drops from ingest heartbeats and decide when to show the BRB scene."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class HeartbeatSample:
    """One parsed heartbeat record with optional metadata."""

    timestamp: float
    ok: bool
    line: int
    label: Optional[str] = None
    source: Optional[str] = None


@dataclass(frozen=True)
class WatchEvent:
    """A watchdog action emitted during a run."""

    action: str
    timestamp: Optional[float] = None
    line: Optional[int] = None
    label: Optional[str] = None
    source: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "timestamp": self.timestamp,
            "line": self.line,
            "label": self.label,
            "source": self.source,
        }


def parse_jsonl_heartbeat(line: str, lineno: int) -> Optional[HeartbeatSample]:
    """Parse one JSON Lines heartbeat record; return None for a blank line.

    Errors identify the line and field without echoing the line contents.
    """
    stripped = line.strip()
    if not stripped:
        return None
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ValueError(f"line {lineno}: invalid JSON ({exc.msg})") from None
    if not isinstance(data, dict):
        raise ValueError(f"line {lineno}: expected a JSON object")
    allowed = {"timestamp", "ok", "label", "source"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"line {lineno}: unknown field {unknown[0]!r}")
    for field in ("timestamp", "ok"):
        if field not in data:
            raise ValueError(f"line {lineno}: missing required field {field!r}")
    timestamp = data["timestamp"]
    if (
        isinstance(timestamp, bool)
        or not isinstance(timestamp, (int, float))
        or not math.isfinite(timestamp)
    ):
        raise ValueError(f"line {lineno}: field 'timestamp' must be a finite number")
    ok = data["ok"]
    if not isinstance(ok, bool):
        raise ValueError(f"line {lineno}: field 'ok' must be a boolean")
    label = data.get("label")
    if label is not None and not isinstance(label, str):
        raise ValueError(f"line {lineno}: field 'label' must be a string")
    source = data.get("source")
    if source is not None and not isinstance(source, str):
        raise ValueError(f"line {lineno}: field 'source' must be a string")
    return HeartbeatSample(
        timestamp=float(timestamp),
        ok=ok,
        line=lineno,
        label=label,
        source=source,
    )


class WatchRunSummary:
    """Streaming summary of heartbeat samples and measured downtimes."""

    def __init__(self) -> None:
        self.total_samples = 0
        self.up_count = 0
        self.down_count = 0
        self.transitions = 0
        self.first_timestamp: Optional[float] = None
        self.last_timestamp: Optional[float] = None
        self._downtimes: List[Dict[str, Any]] = []
        self._previous_ok: Optional[bool] = None
        self._down_start: Optional[float] = None
        self._down_label: Optional[str] = None
        self._down_source: Optional[str] = None

    def add(self, sample: HeartbeatSample) -> None:
        timestamp = sample.timestamp
        if self.last_timestamp is not None and timestamp < self.last_timestamp:
            raise ValueError("timestamps must not go backwards")
        if self.first_timestamp is None:
            self.first_timestamp = timestamp
        self.last_timestamp = timestamp
        if self._previous_ok is not None and sample.ok != self._previous_ok:
            self.transitions += 1
        self._previous_ok = sample.ok
        if sample.ok:
            self.up_count += 1
            if self._down_start is not None:
                self._downtimes.append(
                    {
                        "start": self._down_start,
                        "end": timestamp,
                        "duration_s": timestamp - self._down_start,
                        "ongoing": False,
                        "label": self._down_label,
                        "source": self._down_source,
                    }
                )
                self._down_start = None
                self._down_label = None
                self._down_source = None
        else:
            self.down_count += 1
            if self._down_start is None:
                self._down_start = timestamp
                self._down_label = sample.label
                self._down_source = sample.source
        self.total_samples += 1

    def to_dict(self) -> Dict[str, Any]:
        downtimes = list(self._downtimes)
        if self._down_start is not None:
            downtimes.append(
                {
                    "start": self._down_start,
                    "end": None,
                    "duration_s": None,
                    "ongoing": True,
                    "label": self._down_label,
                    "source": self._down_source,
                }
            )
        return {
            "total_samples": self.total_samples,
            "up_count": self.up_count,
            "down_count": self.down_count,
            "transitions": self.transitions,
            "first_timestamp": self.first_timestamp,
            "last_timestamp": self.last_timestamp,
            "downtimes": downtimes,
        }


class StreamWatchdog:
    """Small state machine for a drop/recover watchdog.

    Feed it timestamps (seconds, monotonically increasing) and whether the
    ingest heartbeat was healthy. ``update`` returns ``"show_brb"`` once the
    stream has been down for ``drop_after_s`` seconds, ``"hide_brb"`` once it
    has been healthy again for ``recover_after_s`` seconds, and ``None`` when
    nothing should change.

    With ``silence_timeout_s``, each heartbeat starts a deadline.
    Call ``check_silence`` with the same clock used for ``arrival_time``.
    When ``arrival_time`` is omitted, the heartbeat timestamp supplies it.
    """

    def __init__(
        self,
        drop_after_s: float = 5.0,
        recover_after_s: float = 3.0,
        *,
        silence_timeout_s: float | None = None,
    ) -> None:
        if not (math.isfinite(drop_after_s) and math.isfinite(recover_after_s)):
            raise ValueError("delays must be finite numbers")
        if drop_after_s <= 0 or recover_after_s <= 0:
            raise ValueError("delays must be positive")
        if silence_timeout_s is not None and (
            not math.isfinite(silence_timeout_s) or silence_timeout_s <= 0
        ):
            raise ValueError("silence timeout must be a finite positive number")
        self.drop_after_s = float(drop_after_s)
        self.recover_after_s = float(recover_after_s)
        self.silence_timeout_s = silence_timeout_s
        self.state = "live"
        self._last_ok: Optional[float] = None
        self._down_since: Optional[float] = None
        self._up_since: Optional[float] = None
        self._last_now: Optional[float] = None
        self._arrival_clock: float | None = None
        self._silence_deadline: float | None = None

    def update(
        self, now: float, ok: bool, *, arrival_time: float | None = None
    ) -> Optional[str]:
        if not math.isfinite(now):
            raise ValueError("timestamp must be a finite number")
        if self._last_now is not None and now < self._last_now:
            raise ValueError("timestamps must not go backwards")
        if self.silence_timeout_s is not None:
            arrival = now if arrival_time is None else arrival_time
            self._advance_arrival_clock(arrival)
            self._silence_deadline = arrival + self.silence_timeout_s
        self._last_now = now

        if ok:
            self._last_ok = now
            self._down_since = None
            if self._up_since is None:
                self._up_since = now
            elif now - self._up_since >= self.recover_after_s and self.state == "brb":
                self.state = "live"
                return "hide_brb"
            if self.state == "live":
                self._up_since = None
            return None

        self._up_since = None
        if self._down_since is None:
            self._down_since = now
        if self.state == "live" and now - self._down_since >= self.drop_after_s:
            self.state = "brb"
            self._down_since = None
            return "show_brb"
        return None

    def _advance_arrival_clock(self, now: float) -> None:
        if not math.isfinite(now):
            raise ValueError("arrival time must be a finite number")
        if self._arrival_clock is not None and now < self._arrival_clock:
            raise ValueError("arrival time must not go backwards")
        self._arrival_clock = now

    def check_silence(self, now: float) -> str | None:
        """Check the heartbeat arrival clock without advancing record timestamps."""
        self._advance_arrival_clock(now)
        if self._silence_deadline is None or now < self._silence_deadline:
            return None

        self._silence_deadline = None
        self._down_since = None
        self._up_since = None
        if self.state == "live":
            self.state = "brb"
            return "show_brb"
        return None

    @property
    def silence_deadline(self) -> float | None:
        """Return the next pending silence deadline, if armed."""
        return self._silence_deadline

    @property
    def last_ok(self) -> Optional[float]:
        return self._last_ok
