"""Detect stream drops from ingest heartbeats and decide when to show the BRB scene."""

from __future__ import annotations

import math
from typing import Optional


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
