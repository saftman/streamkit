"""Local health/telemetry helpers (stdlib-only, truthful values only)."""

from __future__ import annotations

import os
import platform
import shutil
import sys
import time
from typing import Any, Dict

_STARTED_AT = time.time()


def get_health(*, path: str | None = None) -> Dict[str, Any]:
    """Return local process/host health information.

    Only directly measured values are included. No network probing is performed.
    """
    target = path or os.getcwd()
    disk: Dict[str, Any] = {"path": target}
    try:
        usage = shutil.disk_usage(target)
        disk.update(
            {
                "total_bytes": usage.total,
                "used_bytes": usage.used,
                "free_bytes": usage.free,
            }
        )
    except OSError as exc:
        disk["error"] = str(exc)

    return {
        "status": "ok",
        "version": _get_version(),
        "pid": os.getpid(),
        "uptime_seconds": round(time.time() - _STARTED_AT, 3),
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "disk": disk,
    }


def _get_version() -> str:
    try:
        from . import __version__

        return __version__
    except Exception:
        return "unknown"
