"""Real bitrate measurement from monotonic byte counters and MediaMTX metrics.

This module never invents traffic values. ``BitrateMonitor`` returns ``None``
until at least two real byte-counter samples are available, and callers can
check whether the last sample is stale before showing a value.
"""

from __future__ import annotations

import math
import re
from collections import deque
from typing import Deque, Dict, List, Optional, Tuple


def _finite_number(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


class BitrateMonitor:
    """Compute kbps from a monotonically increasing total byte counter.

    The monitor keeps a sliding window of ``(timestamp, total_bytes)`` pairs.
    The result is the average bitrate over the retained window in kilobits per
    second (1 kbps = 1000 bits per second). Counter resets must be signalled
    with :meth:`reset`; backwards counters raise ``ValueError`` so a stale or
    buggy source cannot produce a fake value.
    """

    def __init__(self, window_s: float = 5.0, stale_after_s: float = 3.0) -> None:
        window = _finite_number(window_s, "window_s")
        stale = _finite_number(stale_after_s, "stale_after_s")
        if window <= 0:
            raise ValueError("window_s must be positive")
        if stale <= 0:
            raise ValueError("stale_after_s must be positive")
        self.window_s = window
        self.stale_after_s = stale
        self._samples: Deque[Tuple[float, int]] = deque()
        self._last_now: Optional[float] = None
        self._last_kbps: Optional[float] = None

    def reset(self) -> None:
        """Forget all samples, for example after a connection restarts."""
        self._samples.clear()
        self._last_now = None
        self._last_kbps = None

    def update(self, now: float, total_bytes: int) -> Optional[float]:
        """Add a real counter sample and return kbps, or ``None`` if not ready.

        ``total_bytes`` is the cumulative byte count reported by the source at
        timestamp ``now`` (seconds). Timestamps must not go backwards. At least
        two samples spanning a positive time are required before a value is
        returned.
        """
        timestamp = _finite_number(now, "timestamp")
        if isinstance(total_bytes, bool) or not isinstance(total_bytes, int):
            raise ValueError("total_bytes must be an integer")
        if total_bytes < 0:
            raise ValueError("total_bytes must not be negative")
        if self._last_now is not None and timestamp < self._last_now:
            raise ValueError("timestamps must not go backwards")

        if self._samples:
            previous_bytes = self._samples[-1][1]
            if total_bytes < previous_bytes:
                raise ValueError("byte counter went backwards; call reset() after a source reset")

        self._last_now = timestamp
        self._samples.append((timestamp, total_bytes))
        while self._samples and self._samples[0][0] < timestamp - self.window_s:
            self._samples.popleft()

        if len(self._samples) < 2:
            return None
        first_t, first_bytes = self._samples[0]
        delta_t = timestamp - first_t
        if delta_t <= 0:
            return None
        delta_bytes = total_bytes - first_bytes
        if delta_bytes < 0:
            return None
        kbps = (delta_bytes * 8.0 / 1000.0) / delta_t
        self._last_kbps = round(kbps, 2)
        return self._last_kbps

    def is_stale(self, now: float) -> bool:
        """Return True when there is no fresh real sample at timestamp ``now``."""
        timestamp = _finite_number(now, "timestamp")
        if not self._samples:
            return True
        return (timestamp - self._samples[-1][0]) >= self.stale_after_s

    @property
    def last_kbps(self) -> Optional[float]:
        return self._last_kbps

    @property
    def sample_count(self) -> int:
        return len(self._samples)

    @property
    def last_sample_time(self) -> Optional[float]:
        if not self._samples:
            return None
        return self._samples[-1][0]


_METRIC_LINE = re.compile(
    r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(.*)\})?\s+"
    r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)(?:\s+\d+)?\s*$"
)
_LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"((?:\\.|[^"\\])*)"')


def _unescape_label(value: str) -> str:
    return (
        value.replace("\\\\", "\\")
        .replace('\\"', '"')
        .replace("\\n", "\n")
    )


def parse_prometheus_samples(text: str, metric_name: str) -> List[Tuple[Dict[str, str], float]]:
    """Parse simple Prometheus text lines for one metric name.

    Returns a list of ``(labels, value)`` pairs. Lines in a format other than
    the standard simple text exposition format are ignored. This helper is
    intentionally small so it can parse MediaMTX metrics without adding a
    Prometheus client dependency.
    """
    if not isinstance(text, str):
        raise ValueError("metrics text must be a string")
    if not metric_name:
        raise ValueError("metric_name is empty")
    results: List[Tuple[Dict[str, str], float]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _METRIC_LINE.match(line)
        if not match or match.group(1) != metric_name:
            continue
        raw_labels = match.group(2) or ""
        labels: Dict[str, str] = {}
        for label_match in _LABEL.finditer(raw_labels):
            labels[label_match.group(1)] = _unescape_label(label_match.group(2))
        value = float(match.group(3))
        if math.isfinite(value):
            results.append((labels, value))
    return results


def path_inbound_bytes(metrics_text: str, path: str) -> Optional[int]:
    """Return measured inbound bytes for a MediaMTX path, or ``None``.

    MediaMTX exposes ``paths_bytes_received{name="...",state="..."}``. When
    several states exist for the same path, the ``ready`` sample is preferred;
    otherwise matching samples are summed. Missing data returns ``None`` rather
    than zero, so callers never display a fabricated measurement.
    """
    if not isinstance(path, str) or not path:
        raise ValueError("path is empty")
    samples = parse_prometheus_samples(metrics_text, "paths_bytes_received")
    matching = [(labels, value) for labels, value in samples if labels.get("name") == path]
    if not matching:
        return None
    ready = [value for labels, value in matching if labels.get("state", "ready") == "ready"]
    values = ready if ready else [value for _, value in matching]
    total = sum(values)
    if total < 0 or not math.isfinite(total):
        return None
    return int(round(total))
