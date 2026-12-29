"""Versioned, non-secret configuration for StreamKit CLI tool defaults.

Precedence: explicit CLI flags, then environment variables, then the config
file, then built-in defaults. Secrets, URLs and unknown fields are rejected.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple, Union

from .recordings import DEFAULT_TEMPLATE as DEFAULT_RECORDINGS_TEMPLATE, validate_template

SCHEMA_VERSION = 1
ENV_CONFIG = "STREAMKIT_CONFIG"
ENV_WATCHDOG_DROP = "STREAMKIT_WATCHDOG_DROP_AFTER"
ENV_WATCHDOG_RECOVER = "STREAMKIT_WATCHDOG_RECOVER_AFTER"
ENV_PRESETS_MAX = "STREAMKIT_PRESETS_MAX_KBPS"
ENV_RECORDINGS_TEMPLATE = "STREAMKIT_RECORDINGS_TEMPLATE"

_SECRET_MARKERS = (
    "secret",
    "token",
    "password",
    "passphrase",
    "stream_key",
    "streamkey",
    "api_key",
    "apikey",
    "credential",
    "private_key",
    "access_key",
    "refresh_key",
)

BUILTIN_TOOLS: Dict[str, Dict[str, Any]] = {
    "watchdog": {"drop_after": 5.0, "recover_after": 3.0},
    "presets": {"max_kbps": None},
    "recordings": {"template": DEFAULT_RECORDINGS_TEMPLATE},
}
_ALLOWED_FIELDS = {
    "watchdog": {"drop_after", "recover_after"},
    "presets": {"max_kbps"},
    "recordings": {"template"},
}


@dataclass(frozen=True)
class LoadedConfig:
    path: Path
    explicit: bool
    exists: bool
    data: Dict[str, Any]


def default_config_path(
    environ: Optional[Mapping[str, str]] = None, platform: Optional[str] = None
) -> Path:
    """Return the platform config path without reading the filesystem."""
    env = os.environ if environ is None else environ
    plat = os.name if platform is None else platform
    if plat == "nt":
        appdata = env.get("APPDATA")
        base = Path(appdata) if appdata and appdata.strip() else Path.home() / "AppData" / "Roaming"
        return base / "StreamKit" / "config.json"
    xdg = env.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg and xdg.strip() else Path.home() / ".config"
    return base / "streamkit" / "config.json"


def resolve_config_path(
    explicit_path: Optional[Union[str, Path]] = None,
    environ: Optional[Mapping[str, str]] = None,
    platform: Optional[str] = None,
) -> Tuple[Path, bool]:
    """Resolve the config path and whether it was explicitly requested."""
    env = os.environ if environ is None else environ
    if explicit_path is not None and str(explicit_path).strip():
        return Path(explicit_path).expanduser(), True
    env_path = env.get(ENV_CONFIG)
    if env_path and env_path.strip():
        return Path(env_path.strip()).expanduser(), True
    return default_config_path(env, platform), False


def _config_error(path: Path, field: str, message: str) -> ValueError:
    prefix = f"{path}: " if path else ""
    location = f"{field}: " if field else ""
    return ValueError(f"{prefix}{location}{message}")


def _looks_secret(key: str) -> bool:
    normalized = str(key).lower().replace("-", "_")
    return any(marker in normalized for marker in _SECRET_MARKERS)


def _check_secret_keys(data: Any, path: Path, prefix: str = "") -> None:
    if isinstance(data, dict):
        for key, value in data.items():
            field = f"{prefix}.{key}" if prefix else str(key)
            if _looks_secret(key):
                raise _config_error(path, field, "secrets are not supported in config")
            _check_secret_keys(value, path, field)
    elif isinstance(data, list):
        for index, value in enumerate(data):
            _check_secret_keys(value, path, f"{prefix}[{index}]")


def _validate_number(value: Any, path: Path, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise _config_error(path, field, "must be a finite number")
    if value <= 0:
        raise _config_error(path, field, "must be positive")
    return float(value)


def _validate_max_kbps(value: Any, path: Path, field: str) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise _config_error(path, field, "must be a positive integer or null")
    if value <= 0:
        raise _config_error(path, field, "must be positive")
    return value


def _validate_template(value: Any, path: Path, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _config_error(path, field, "must be a non-empty string")
    if len(value) > 200:
        raise _config_error(path, field, "must be at most 200 characters")
    if "://" in value:
        raise _config_error(path, field, "URLs are not supported in config")
    try:
        validate_template(value)
    except ValueError as exc:
        raise _config_error(path, field, str(exc)) from None
    return value


def _validate_config_data(data: Any, path: Path) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise _config_error(path, "", "config must be a JSON object")
    _check_secret_keys(data, path)
    allowed_top = {"schema_version", "tools"}
    unknown_top = sorted(set(data) - allowed_top)
    if unknown_top:
        raise _config_error(path, str(unknown_top[0]), "unknown field")
    if "schema_version" not in data:
        raise _config_error(path, "schema_version", "missing required field")
    version = data["schema_version"]
    if isinstance(version, bool) or not isinstance(version, int):
        raise _config_error(path, "schema_version", "must be an integer")
    if version != SCHEMA_VERSION:
        raise _config_error(
            path, "schema_version", f"unsupported schema version {version} (supported: {SCHEMA_VERSION})"
        )
    tools_raw = data.get("tools", {})
    if not isinstance(tools_raw, dict):
        raise _config_error(path, "tools", "must be an object")

    normalized: Dict[str, Dict[str, Any]] = {
        tool: dict(defaults) for tool, defaults in BUILTIN_TOOLS.items()
    }
    for tool, section in tools_raw.items():
        tool_field = f"tools.{tool}"
        if tool not in _ALLOWED_FIELDS:
            raise _config_error(path, tool_field, "unknown tool section")
        if not isinstance(section, dict):
            raise _config_error(path, tool_field, "must be an object")
        unknown = sorted(set(section) - _ALLOWED_FIELDS[tool])
        if unknown:
            raise _config_error(path, f"{tool_field}.{unknown[0]}", "unknown field")
        for key, value in section.items():
            field = f"{tool_field}.{key}"
            if tool == "watchdog":
                normalized[tool][key] = _validate_number(value, path, field)
            elif tool == "presets":
                normalized[tool][key] = _validate_max_kbps(value, path, field)
            elif tool == "recordings":
                normalized[tool][key] = _validate_template(value, path, field)
    _check_string_values(normalized, path, "tools")
    return {"schema_version": SCHEMA_VERSION, "tools": normalized}


def _check_string_values(data: Any, path: Path, prefix: str) -> None:
    if isinstance(data, dict):
        for key, value in data.items():
            _check_string_values(value, path, f"{prefix}.{key}")
    elif isinstance(data, str) and "://" in data:
        raise _config_error(path, prefix, "URLs are not supported in config")


def load_config(
    explicit_path: Optional[Union[str, Path]] = None,
    environ: Optional[Mapping[str, str]] = None,
    platform: Optional[str] = None,
) -> LoadedConfig:
    """Load and validate config, filling built-in defaults for omitted values."""
    path, explicit = resolve_config_path(explicit_path, environ, platform)
    if not path.exists():
        if explicit:
            raise ValueError(f"config file not found: {path}")
        return LoadedConfig(path=path, explicit=False, exists=False, data=_validate_config_data({"schema_version": SCHEMA_VERSION}, path))
    if not path.is_file():
        raise ValueError(f"config path is not a file: {path}")
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{path}: config file is not valid UTF-8") from None
    except OSError as exc:
        raise ValueError(f"cannot read config file {path}: {exc.strerror or 'read error'}") from None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{path}: invalid JSON ({exc.msg}) at line {exc.lineno} column {exc.colno}"
        ) from None
    return LoadedConfig(path=path, explicit=explicit, exists=True, data=_validate_config_data(data, path))


def _env_number(raw: str, env_var: str) -> float:
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{env_var}: must be a finite positive number") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{env_var}: must be a finite positive number")
    return value


def _env_max_kbps(raw: str, env_var: str) -> int:
    text = raw.strip()
    if not (text.isascii() and text.isdigit()):
        raise ValueError(f"{env_var}: must be a positive integer")
    value = int(text)
    if value <= 0:
        raise ValueError(f"{env_var}: must be a positive integer")
    return value


def _env_template(raw: str, env_var: str) -> str:
    if len(raw) > 200:
        raise ValueError(f"{env_var}: invalid template: must be at most 200 characters")
    if "://" in raw:
        raise ValueError(f"{env_var}: invalid template: URLs are not supported")
    try:
        validate_template(raw)
    except ValueError as exc:
        raise ValueError(f"{env_var}: invalid template: {exc}") from None
    return raw


def resolve_setting(
    loaded: LoadedConfig,
    tool: str,
    key: str,
    *,
    cli_value: Any = None,
    env_var: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Any:
    """Resolve one setting with precedence CLI > environment > file > built-in."""
    if cli_value is not None:
        return cli_value
    env = os.environ if environ is None else environ
    if env_var is None:
        env_var = {
            ("watchdog", "drop_after"): ENV_WATCHDOG_DROP,
            ("watchdog", "recover_after"): ENV_WATCHDOG_RECOVER,
            ("presets", "max_kbps"): ENV_PRESETS_MAX,
            ("recordings", "template"): ENV_RECORDINGS_TEMPLATE,
        }.get((tool, key))
    raw = env.get(env_var) if env_var else None
    if raw is not None and raw.strip() != "":
        if tool == "watchdog":
            return _env_number(raw, env_var)
        if tool == "presets":
            return _env_max_kbps(raw, env_var)
        if tool == "recordings":
            return _env_template(raw, env_var)
        raise ValueError(f"no environment override for {tool}.{key}")
    return loaded.data["tools"][tool][key]
