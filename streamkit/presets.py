"""Bitrate presets and ingest ceiling checks for live streams."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Union

AUDIO_KBPS = 160


@dataclass(frozen=True)
class Preset:
    name: str
    width: int
    height: int
    fps: int
    video_kbps: int
    audio_kbps: int = AUDIO_KBPS

    @property
    def total_kbps(self) -> int:
        return self.video_kbps + self.audio_kbps


# Ordered by ascending height, then frame rate. These are general encoder
# targets, not guarantees of what a platform accepts.
PRESETS = (
    Preset("720p30", 1280, 720, 30, 3500),
    Preset("720p60", 1280, 720, 60, 5000),
    Preset("900p30", 1600, 900, 30, 4500),
    Preset("1080p30", 1920, 1080, 30, 5000),
    Preset("1080p60", 1920, 1080, 60, 7000),
    Preset("1080p120", 1920, 1080, 120, 12000),
    Preset("1440p30", 2560, 1440, 30, 8000),
    Preset("1440p60", 2560, 1440, 60, 12000),
    Preset("2160p60", 3840, 2160, 60, 24000),
)


def recommend_preset(height: int, fps: int, max_kbps: Optional[int] = None) -> Preset:
    """Pick the smallest preset that covers the requested height and fps.

    When nothing covers the request, the largest matching-height preset (or
    the largest preset overall) is returned. ``max_kbps`` is applied by
    :func:`check_ceiling`, not here.
    """
    if height <= 0 or fps <= 0:
        raise ValueError("height and fps must be positive")
    for preset in PRESETS:
        if preset.height >= height and preset.fps >= fps:
            return preset
    return PRESETS[-1]


def _validated_headroom(headroom_percent: Union[int, float]) -> Union[int, float]:
    if (
        isinstance(headroom_percent, bool)
        or not isinstance(headroom_percent, (int, float))
        or not math.isfinite(headroom_percent)
        or not 1 <= headroom_percent <= 100
    ):
        raise ValueError("headroom_percent must be a finite number between 1 and 100")
    return headroom_percent


def check_ceiling(total_kbps: int, max_kbps: Optional[int], headroom_percent: Union[int, float] = 10) -> List[str]:
    """Return human-readable warnings when a stream exceeds an ingest ceiling.

    A warning is also returned when the total uses more than
    ``100 - headroom_percent`` of the ceiling, so bursts do not hit the limit.
    ``headroom_percent`` must be a finite number from 1 to 100 inclusive.
    """
    headroom_percent = _validated_headroom(headroom_percent)
    if total_kbps <= 0:
        raise ValueError("total_kbps must be positive")
    if max_kbps is None:
        return []
    if max_kbps <= 0:
        raise ValueError("max_kbps must be positive")
    if total_kbps > max_kbps:
        return [f"{total_kbps} kbps exceeds the {max_kbps} kbps ceiling"]
    safe_limit = max_kbps * (100 - headroom_percent) / 100
    if total_kbps > safe_limit:
        return [
            f"{total_kbps} kbps leaves less than {headroom_percent:g}% headroom "
            f"under the {max_kbps} kbps ceiling"
        ]
    return []


PORTRAIT_PRESETS = [
    Preset("1080p30-portrait", 1080, 1920, 30, 4500),
    Preset("1080p60-portrait", 1080, 1920, 60, 6500),
]


def recommend_portrait_preset(fps: int) -> Preset:
    """Pick the portrait preset for a phone-only stream at ``fps``."""
    if fps <= 0:
        raise ValueError("fps must be positive")
    if fps <= 30:
        return PORTRAIT_PRESETS[0]
    return PORTRAIT_PRESETS[1]


SQUARE_PRESETS = [
    Preset("1080p30-square", 1080, 1080, 30, 4000),
    Preset("1080p60-square", 1080, 1080, 60, 6000),
]


def recommend_square_preset(fps: int) -> Preset:
    """Pick the 1080 x 1080 square preset for a stream at ``fps``."""
    if fps <= 0:
        raise ValueError("fps must be positive")
    if fps <= 30:
        return SQUARE_PRESETS[0]
    return SQUARE_PRESETS[1]
