"""Discover and load trusted local StreamKit plugins.

Plugins are local Python code and run with the user's permissions. Nothing is
downloaded or installed automatically. A broken plugin is reported and skipped
without stopping discovery of other plugins.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

PLUGIN_API_VERSION = 1
MANIFEST_FILENAME = "plugin.json"
DEFAULT_ENTRY = "plugin.py"
_MANIFEST_REQUIRED = ("name", "version", "description", "api_version")
_MANIFEST_ALLOWED = {"name", "version", "description", "api_version", "author", "entry"}
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TOOL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class PluginError(ValueError):
    """Raised for invalid plugin manifests or plugin loading errors."""


def default_plugins_directory() -> Path:
    """Return the configured local plugin directory (no network lookup)."""
    override = os.environ.get("STREAMKIT_PLUGINS_DIR")
    if override and override.strip():
        return Path(override.strip()).expanduser()
    return Path.home() / ".streamkit" / "plugins"


def _validate_text(data: Dict[str, Any], field: str, *, required: bool, max_length: int) -> Optional[str]:
    if field not in data or data[field] is None:
        if required:
            raise PluginError(f"missing required field {field!r}")
        return None
    value = data[field]
    if not isinstance(value, str) or not value.strip():
        raise PluginError(f"field {field!r} must be a non-empty string")
    if value != value.strip():
        raise PluginError(f"field {field!r} must not have leading or trailing whitespace")
    if len(value) > max_length:
        raise PluginError(f"field {field!r} must be at most {max_length} characters")
    return value


def _validate_entry(entry: str, prefix: str = "") -> str:
    normalized = entry.replace("\\", "/")
    parts = normalized.split("/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise PluginError(prefix + "field 'entry' must be a relative path")
    if any(part in ("", ".", "..") for part in parts):
        raise PluginError(prefix + "field 'entry' must not contain '.', '..' or empty path segments")
    if not normalized.lower().endswith(".py"):
        raise PluginError(prefix + "field 'entry' must name a .py file")
    return normalized


def validate_manifest(data: Any, *, manifest_path: Optional[Path] = None) -> Dict[str, Any]:
    """Validate a plugin manifest object and return normalized values."""
    prefix = f"{manifest_path}: " if manifest_path is not None else ""
    if not isinstance(data, dict):
        raise PluginError(prefix + "manifest must be a JSON object")
    unknown = sorted(set(data) - _MANIFEST_ALLOWED)
    if unknown:
        raise PluginError(prefix + f"unknown field {unknown[0]!r}")
    for field in _MANIFEST_REQUIRED:
        if field not in data:
            raise PluginError(prefix + f"missing required field {field!r}")

    name = _validate_text(data, "name", required=True, max_length=64)
    assert name is not None
    if not _NAME_RE.match(name):
        raise PluginError(prefix + "field 'name' must use letters, digits, '.', '_' or '-' and start with a letter or digit")
    version = _validate_text(data, "version", required=True, max_length=32)
    description = _validate_text(data, "description", required=True, max_length=300)
    author = _validate_text(data, "author", required=False, max_length=100)
    entry = _validate_text(data, "entry", required=False, max_length=200) or DEFAULT_ENTRY
    entry = _validate_entry(entry, prefix)

    api_version = data["api_version"]
    if isinstance(api_version, bool) or not isinstance(api_version, int):
        raise PluginError(prefix + "field 'api_version' must be an integer")
    if api_version != PLUGIN_API_VERSION:
        raise PluginError(prefix + f"unsupported api_version {api_version} (supported: {PLUGIN_API_VERSION})")
    return {
        "name": name,
        "version": version,
        "description": description,
        "author": author,
        "entry": entry,
        "api_version": api_version,
    }


def _entry_path(plugin_dir: Path, entry: str) -> Path:
    normalized = _validate_entry(entry)
    root = plugin_dir.resolve()
    candidate = (plugin_dir / normalized).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        raise PluginError("field 'entry' must stay inside the plugin folder") from None
    if not candidate.exists():
        raise PluginError(f"entry file not found: {candidate}")
    if not candidate.is_file():
        raise PluginError(f"entry path is not a file: {candidate}")
    return candidate


class PluginAPI:
    """Minimal versioned API passed to a plugin's ``register(api)`` hook."""

    def __init__(self, plugin_name: str) -> None:
        self.plugin_name = plugin_name
        self.api_version = PLUGIN_API_VERSION
        self._tools: List[Dict[str, str]] = []

    def register_tool(self, tool_id: str, name: str, description: str) -> None:
        """Register read-only tool metadata for this plugin."""
        if not isinstance(tool_id, str) or not _TOOL_ID_RE.match(tool_id):
            raise PluginError("tool_id must start with a lowercase letter or digit and use lowercase letters, digits, '.', '_' or '-'")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise PluginError("tool name must be a non-empty string of at most 80 characters")
        if not isinstance(description, str) or not description.strip() or len(description.strip()) > 300:
            raise PluginError("tool description must be a non-empty string of at most 300 characters")
        if any(tool["id"] == tool_id for tool in self._tools):
            raise PluginError(f"duplicate tool id {tool_id!r}")
        self._tools.append({"id": tool_id, "name": name.strip(), "description": description.strip()})

    @property
    def tools(self) -> List[Dict[str, str]]:
        return [dict(tool) for tool in self._tools]


def _short_error(exc: BaseException) -> str:
    message = f"{type(exc).__name__}: {exc}"
    message = " ".join(message.split())
    return message[:240]


def _plugin_entry(name: str, plugin_dir: Path, manifest_path: Path) -> Dict[str, Any]:
    return {
        "name": name,
        "version": None,
        "description": None,
        "api_version": None,
        "author": None,
        "entry": None,
        "path": str(plugin_dir),
        "manifest_path": str(manifest_path),
        "status": "invalid",
        "error": None,
        "tools": [],
    }


def _load_one(plugin_dir: Path) -> Dict[str, Any]:
    manifest_path = plugin_dir / MANIFEST_FILENAME
    entry = _plugin_entry(plugin_dir.name, plugin_dir, manifest_path)
    try:
        try:
            raw = manifest_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise PluginError(f"{manifest_path}: manifest is not valid UTF-8") from None
        except OSError as exc:
            raise PluginError(f"cannot read manifest {manifest_path}: {exc.strerror or 'read error'}") from None
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise PluginError(
                f"{manifest_path}: invalid JSON ({exc.msg}) at line {exc.lineno} column {exc.colno}"
            ) from None
        manifest = validate_manifest(data, manifest_path=manifest_path)
        entry.update(
            {
                "name": manifest["name"],
                "version": manifest["version"],
                "description": manifest["description"],
                "api_version": manifest["api_version"],
                "author": manifest["author"],
                "entry": manifest["entry"],
            }
        )
        try:
            entry_file = _entry_path(plugin_dir, manifest["entry"])
        except PluginError as exc:
            raise PluginError(f"{manifest_path}: {exc}") from None
        module_key = "_streamkit_plugin_" + hashlib.sha256(str(entry_file).encode("utf-8")).hexdigest()[:16]
        try:
            spec = importlib.util.spec_from_file_location(module_key, str(entry_file))
            if spec is None or spec.loader is None:
                raise PluginError(f"cannot load module from {entry_file}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_key] = module
            try:
                spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(module_key, None)
                raise
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            raise PluginError(f"{entry_file}: {_short_error(exc)}") from None
        register = getattr(module, "register", None)
        if not callable(register):
            raise PluginError(f"{entry_file}: plugin must define callable register(api)")
        api = PluginAPI(manifest["name"])
        try:
            register(api)
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            raise PluginError(f"{entry_file}: register(api) failed: {_short_error(exc)}") from None
        entry["tools"] = api.tools
        entry["status"] = "loaded"
        entry["error"] = None
    except PluginError as exc:
        entry["status"] = "invalid"
        entry["error"] = str(exc)
        entry["tools"] = []
    return entry


def discover_plugins(directory: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """Discover plugins in a local directory without letting failures escape."""
    root = Path(directory).expanduser() if directory is not None else default_plugins_directory()
    result: Dict[str, Any] = {
        "directory": str(root),
        "api_version": PLUGIN_API_VERSION,
        "plugins": [],
        "loaded": 0,
        "skipped": 0,
    }
    if not root.exists():
        return result
    if not root.is_dir():
        raise ValueError(f"plugins path is not a directory: {root}")
    try:
        directories = sorted(
            (item for item in root.iterdir() if item.is_dir()),
            key=lambda item: (item.name.casefold(), item.name),
        )
    except OSError as exc:
        raise ValueError(f"cannot read plugins directory {root}: {exc.strerror or 'read error'}") from None

    loaded_paths: Dict[str, str] = {}
    for plugin_dir in directories:
        manifest_path = plugin_dir / MANIFEST_FILENAME
        if not manifest_path.is_file():
            continue
        entry = _load_one(plugin_dir)
        if entry["status"] == "loaded":
            key = entry["name"].casefold()
            if key in loaded_paths:
                entry["status"] = "invalid"
                entry["error"] = (
                    f"duplicate plugin name {entry['name']!r}: already loaded from {loaded_paths[key]}"
                )
                entry["tools"] = []
            else:
                loaded_paths[key] = str(plugin_dir)
        result["plugins"].append(entry)
    result["loaded"] = sum(1 for plugin in result["plugins"] if plugin["status"] == "loaded")
    result["skipped"] = sum(1 for plugin in result["plugins"] if plugin["status"] != "loaded")
    return result


def format_plugin_table(result: Dict[str, Any]) -> str:
    """Format discovered plugins as a compact human-readable table."""
    lines = [f"Plugins directory: {result['directory']}"]
    plugins = result["plugins"]
    if not plugins:
        lines.append("No plugins found.")
        lines.append("Install trusted local plugins as subfolders with a plugin.json manifest.")
        return "\n".join(lines)
    rows = [("NAME", "VERSION", "STATUS", "PATH / ERROR")]
    for plugin in plugins:
        path_text = plugin["path"]
        if plugin["error"]:
            path_text += f" - {plugin['error']}"
        rows.append(
            (
                str(plugin["name"]),
                str(plugin["version"] or "-"),
                str(plugin["status"]),
                path_text,
            )
        )
    widths = [max(len(row[index]) for row in rows) for index in range(4)]
    for row in rows:
        lines.append(
            f"{row[0].ljust(widths[0])}  {row[1].ljust(widths[1])}  "
            f"{row[2].ljust(widths[2])}  {row[3]}"
        )
    lines.append(f"Loaded: {result['loaded']}  Skipped: {result['skipped']}")
    return "\n".join(lines)
