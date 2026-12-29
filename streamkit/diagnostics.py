"""Offline checks for a StreamKit installation."""

from __future__ import annotations

import importlib
from pathlib import Path
import platform

from . import __version__


_CORE_MODULES = ("streamkit.ingest", "streamkit.obs_probe", "streamkit.watchdog", "streamkit.server")
_DASHBOARD_ASSETS = (
    "index.html", "app.js", "qrcodegen.js", "styles.css", "favicon.svg", "favicon.ico", "streamkit-logo.svg",
    "connection-overlay.html", "connection-overlay.js",
)


def build_installation_report() -> dict:
    """Report only version, platform and whether essential resources work."""
    checks = []
    for name in _CORE_MODULES:
        try:
            importlib.import_module(name)
        except (ImportError, OSError, SyntaxError):
            checks.append({"kind": "module", "name": name, "status": "failed"})
        else:
            checks.append({"kind": "module", "name": name, "status": "ok"})

    web = Path(__file__).with_name("web")
    for name in _DASHBOARD_ASSETS:
        try:
            path = web / name
            readable = False
            if path.is_file():
                with path.open("rb") as asset:
                    readable = bool(asset.read(1))
        except OSError:
            readable = False
        checks.append({
            "kind": "asset", "name": f"web/{name}", "status": "ok" if readable else "failed",
        })

    return {
        "schema_version": 1,
        "status": "ok" if all(check["status"] == "ok" for check in checks) else "failed",
        "streamkit_version": __version__,
        "python_version": platform.python_version(),
        "os": {
            "name": platform.system(),
            "release": platform.release(),
            "architecture": platform.machine(),
        },
        "checks": checks,
    }
