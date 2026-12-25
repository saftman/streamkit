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
    """

    def __init__(self, drop_after_s: float = 5.0, recover_after_s: float = 3.0) -> None:
        if not (math.isfinite(drop_after_s) and math.isfinite(recover_after_s)):
            raise ValueError("delays must be finite numbers")
        if drop_after_s <= 0 or recover_after_s <= 0:
            raise ValueError("delays must be positive")
        self.drop_after_s = float(drop_after_s)
        self.recover_after_s = float(recover_after_s)
        self.state = "live"
        self._last_ok: Optional[float] = None
        self._down_since: Optional[float] = None
        self._up_since: Optional[float] = None
        self._last_now: Optional[float] = None

    def update(self, now: float, ok: bool) -> Optional[str]:
        if not math.isfinite(now):
            raise ValueError("timestamp must be a finite number")
        if self._last_now is not None and now < self._last_now:
            raise ValueError("timestamps must not go backwards")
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

    @property
    def last_ok(self) -> Optional[float]:
        return self._last_ok
