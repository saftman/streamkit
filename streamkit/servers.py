"""Local server registry for StreamKit (JSON-backed).

Stores user-owned infrastructure profiles locally. No remote access is performed.
"""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

ALLOWED_SERVER_TYPES = {"obs", "mediamtx", "srt", "rtmp", "custom"}
ALLOWED_ROLES = {"primary", "backup", "encoder", "ingest", "monitor", "custom"}
_REGISTER_FIELDS = frozenset(
    ("id", "name", "type", "host", "port", "role", "enabled", "notes")
)
_UPDATE_FIELDS = frozenset(("name", "type", "host", "port", "role", "enabled", "notes"))


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _default_store_path() -> Path:
    # Local user config location; callers may override.
    return Path.home() / ".streamkit" / "servers.json"


def _text_field(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    return value


class ServerRegistryError(ValueError):
    """Raised when the local server registry cannot be read or written."""


@dataclass
class ServerProfile:
    id: str
    name: str
    type: str
    host: str
    port: int
    role: str = "custom"
    enabled: bool = True
    notes: str = ""
    created_at: str = ""
    updated_at: str = ""

    def validate(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("id must be a non-empty string")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")
        if not isinstance(self.type, str) or self.type not in ALLOWED_SERVER_TYPES:
            raise ValueError(f"unsupported server type: {self.type!r}")
        if not isinstance(self.role, str) or self.role not in ALLOWED_ROLES:
            raise ValueError(f"unsupported server role: {self.role!r}")
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("host must be a non-empty string")
        if isinstance(self.port, bool) or not isinstance(self.port, int) or not (1 <= self.port <= 65535):
            raise ValueError("port must be an integer between 1 and 65535")
        if not isinstance(self.enabled, bool):
            raise ValueError("enabled must be a boolean")
        if not isinstance(self.notes, str):
            raise ValueError("notes must be a string")


class ServerRegistry:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else _default_store_path()
        self._lock = threading.RLock()

    def _load(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "servers": []}
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ServerRegistryError(f"cannot read server registry {self.path}: {exc}") from None
        if not isinstance(data, dict) or "servers" not in data or not isinstance(data["servers"], list):
            raise ServerRegistryError("invalid server registry file")
        if any(not isinstance(item, dict) for item in data["servers"]):
            raise ServerRegistryError("server registry records must be objects")
        data.setdefault("version", 1)
        return data

    def _save(self, data: Dict[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(
                prefix=".streamkit-servers-", suffix=".json", dir=str(self.path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    json.dump(data, handle, ensure_ascii=False, indent=2)
                    handle.write("\n")
                try:
                    os.chmod(temp_name, 0o600)
                except OSError:
                    pass
                os.replace(temp_name, self.path)
            except Exception:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise
        except OSError as exc:
            raise ServerRegistryError(f"cannot write server registry {self.path}: {exc}") from None

    def list(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._load()["servers"])

    def get(self, server_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            for item in self.list():
                if item.get("id") == server_id:
                    return item
            return None

    def register(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise ValueError("server payload must be an object")
        unknown = sorted(set(payload) - _REGISTER_FIELDS)
        if unknown:
            raise ValueError(f"unknown field(s): {', '.join(unknown)}")
        with self._lock:
            data = self._load()
            now = _utc_now_iso()
            raw_id = payload.get("id")
            if raw_id is None:
                server_id = secrets.token_hex(8)
            else:
                server_id = _text_field(raw_id, "id").strip()
            server = ServerProfile(
                id=server_id,
                name=_text_field(payload.get("name", ""), "name").strip(),
                type=_text_field(payload.get("type", ""), "type").strip().lower(),
                host=_text_field(payload.get("host", ""), "host").strip(),
                port=payload.get("port", 0),
                role=_text_field(payload.get("role", "custom"), "role").strip().lower(),
                enabled=payload.get("enabled", True),
                notes=_text_field(payload.get("notes", ""), "notes"),
                created_at=now,
                updated_at=now,
            )
            server.validate()
            if any(s.get("id") == server.id for s in data["servers"]):
                raise ValueError(f"server id already exists: {server.id}")
            record = asdict(server)
            data["servers"].append(record)
            self._save(data)
            return record

    def update(self, server_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise ValueError("server payload must be an object")
        unknown = sorted(set(payload) - _UPDATE_FIELDS)
        if unknown:
            raise ValueError(f"unknown field(s): {', '.join(unknown)}")
        with self._lock:
            data = self._load()
            for idx, item in enumerate(data["servers"]):
                if item.get("id") == server_id:
                    merged = dict(item)
                    for key in _UPDATE_FIELDS:
                        if key in payload:
                            merged[key] = payload[key]
                    for key in ("name", "type", "host", "role"):
                        if key in merged:
                            merged[key] = _text_field(merged[key], key).strip()
                    if "type" in merged:
                        merged["type"] = merged["type"].lower()
                    if "role" in merged:
                        merged["role"] = merged["role"].lower()
                    if "notes" in merged:
                        _text_field(merged["notes"], "notes")
                    merged["updated_at"] = _utc_now_iso()
                    server = ServerProfile(**{k: merged[k] for k in ServerProfile.__annotations__.keys()})
                    server.validate()
                    data["servers"][idx] = asdict(server)
                    self._save(data)
                    return data["servers"][idx]
            raise KeyError(server_id)

    def delete(self, server_id: str) -> bool:
        with self._lock:
            data = self._load()
            before = len(data["servers"])
            data["servers"] = [s for s in data["servers"] if s.get("id") != server_id]
            if len(data["servers"]) == before:
                return False
            self._save(data)
            return True
