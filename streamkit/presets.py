"""Bitrate presets and ingest ceiling checks for live streams."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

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


_PROFILE_TOP_KEYS = {"presets"}
_PROFILE_KEYS = {
    "name",
    "width",
    "height",
    "fps",
    "bitrate_kbps",
    "min_bitrate_kbps",
    "max_bitrate_kbps",
    "headroom_percent",
}
_PROFILE_REQUIRED = ("name", "width", "height", "fps", "bitrate_kbps")


@dataclass(frozen=True)
class PresetProfile:
    """A validated, user-defined encoder target from a JSON profiles file."""

    name: str
    width: int
    height: int
    fps: int
    bitrate_kbps: int
    min_bitrate_kbps: Optional[int] = None
    max_bitrate_kbps: Optional[int] = None
    headroom_percent: Union[int, float] = 10
    source: str = "custom"

    @property
    def total_kbps(self) -> int:
        return self.bitrate_kbps + AUDIO_KBPS

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "bitrate_kbps": self.bitrate_kbps,
            "min_bitrate_kbps": self.min_bitrate_kbps,
            "max_bitrate_kbps": self.max_bitrate_kbps,
            "headroom_percent": self.headroom_percent,
            "total_kbps": self.total_kbps,
            "source": self.source,
        }


def preset_catalog_entry(preset: Preset, source: str = "built-in") -> Dict[str, Any]:
    """Return the listing shape for a built-in or portrait/square preset."""
    return {
        "name": preset.name,
        "width": preset.width,
        "height": preset.height,
        "fps": preset.fps,
        "video_kbps": preset.video_kbps,
        "audio_kbps": preset.audio_kbps,
        "total_kbps": preset.total_kbps,
        "source": source,
    }


def _profile_int(entry_label: str, data: Dict[str, Any], field: str, *, required: bool = True) -> Optional[int]:
    value = data.get(field)
    if value is None:
        if required:
            raise ValueError(f"{entry_label}: missing required field {field!r}")
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{entry_label}: field {field!r} must be an integer")
    if value <= 0:
        raise ValueError(f"{entry_label}: field {field!r} must be a positive integer")
    if field in ("width", "height") and value > 16384:
        raise ValueError(f"{entry_label}: field {field!r} must be at most 16384")
    if field == "fps" and value > 1000:
        raise ValueError(f"{entry_label}: field {field!r} must be at most 1000")
    if field in ("bitrate_kbps", "min_bitrate_kbps", "max_bitrate_kbps") and value > 1_000_000:
        raise ValueError(f"{entry_label}: field {field!r} must be at most 1000000")
    return value


def load_profiles(path: Union[str, Path]) -> List[PresetProfile]:
    """Load and strictly validate user-defined presets from a JSON file.

    The file must contain an object with a ``presets`` array. Every entry is
    validated; invalid input raises ``ValueError`` naming the entry and field
    without echoing unrelated file contents. Custom names may not duplicate
    each other or any built-in preset name (case-insensitive).
    """
    profiles_path = Path(path)
    if not profiles_path.exists():
        raise ValueError(f"profiles file not found: {profiles_path}")
    if not profiles_path.is_file():
        raise ValueError(f"profiles path is not a file: {profiles_path}")
    try:
        raw = profiles_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError("profiles file is not valid UTF-8") from None
    except OSError as exc:
        raise ValueError(f"cannot read profiles file {profiles_path}: {exc.strerror or 'read error'}") from None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"invalid profiles JSON: {exc.msg} at line {exc.lineno} column {exc.colno}"
        ) from None
    if not isinstance(data, dict):
        raise ValueError("profiles file must contain a JSON object")
    unknown_top = sorted(set(data) - _PROFILE_TOP_KEYS)
    if unknown_top:
        raise ValueError(f"profiles file has unknown top-level field {unknown_top[0]!r}")
    if "presets" not in data:
        raise ValueError("profiles file is missing the 'presets' array")
    entries = data["presets"]
    if not isinstance(entries, list):
        raise ValueError("profiles field 'presets' must be an array")

    builtin_names = {
        preset.name.casefold() for preset in (*PRESETS, *PORTRAIT_PRESETS, *SQUARE_PRESETS)
    }
    seen_names = set()
    profiles: List[PresetProfile] = []
    for index, entry in enumerate(entries):
        label = f"presets[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{label}: entry must be an object")
        unknown = sorted(set(entry) - _PROFILE_KEYS)
        if unknown:
            raise ValueError(f"{label}: unknown field {unknown[0]!r}")
        for field in _PROFILE_REQUIRED:
            if field not in entry:
                raise ValueError(f"{label}: missing required field {field!r}")
        name = entry["name"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{label}: field 'name' must be a non-empty string")
        if name != name.strip():
            raise ValueError(f"{label}: field 'name' must not have leading or trailing whitespace")
        if len(name) > 64:
            raise ValueError(f"{label}: field 'name' must be at most 64 characters")
        folded = name.casefold()
        if folded in builtin_names:
            raise ValueError(f"{label}: duplicate preset name {name!r} conflicts with a built-in preset")
        if folded in seen_names:
            raise ValueError(f"{label}: duplicate preset name {name!r}")
        seen_names.add(folded)

        width = _profile_int(label, entry, "width")
        height = _profile_int(label, entry, "height")
        fps = _profile_int(label, entry, "fps")
        bitrate = _profile_int(label, entry, "bitrate_kbps")
        min_bitrate = _profile_int(label, entry, "min_bitrate_kbps", required=False)
        max_bitrate = _profile_int(label, entry, "max_bitrate_kbps", required=False)
        assert width is not None and height is not None and fps is not None and bitrate is not None
        if min_bitrate is not None and min_bitrate > bitrate:
            raise ValueError(f"{label}: field 'min_bitrate_kbps' must not exceed 'bitrate_kbps'")
        if max_bitrate is not None and max_bitrate < bitrate:
            raise ValueError(f"{label}: field 'max_bitrate_kbps' must not be below 'bitrate_kbps'")

        headroom_raw = entry.get("headroom_percent", 10)
        try:
            headroom = _validated_headroom(headroom_raw)
        except ValueError:
            raise ValueError(
                f"{label}: field 'headroom_percent' must be a finite number between 1 and 100"
            ) from None
        profiles.append(
            PresetProfile(
                name=name,
                width=width,
                height=height,
                fps=fps,
                bitrate_kbps=bitrate,
                min_bitrate_kbps=min_bitrate,
                max_bitrate_kbps=max_bitrate,
                headroom_percent=headroom,
            )
        )
    return profiles
