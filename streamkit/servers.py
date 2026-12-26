"""Local server registry for StreamKit (JSON-backed).

Stores user-owned infrastructure profiles locally. No remote access is performed.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ALLOWED_SERVER_TYPES = {"obs", "mediamtx", "srt", "rtmp", "custom"}
ALLOWED_ROLES = {"primary", "backup", "encoder", "ingest", "monitor", "custom"}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _default_store_path() -> Path:
    # Local user config location; callers may override.
    return Path.home() / ".streamkit" / "servers.json"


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
        if not self.id or not isinstance(self.id, str):
            raise ValueError("id is required")
        if not self.name or not isinstance(self.name, str):
            raise ValueError("name is required")
        if self.type not in ALLOWED_SERVER_TYPES:
            raise ValueError(f"unsupported server type: {self.type!r}")
        if self.role not in ALLOWED_ROLES:
            raise ValueError(f"unsupported server role: {self.role!r}")
        if not self.host or not isinstance(self.host, str):
            raise ValueError("host is required")
        if not isinstance(self.port, int) or not (1 <= self.port <= 65535):
            raise ValueError("port must be an integer between 1 and 65535")
        if not isinstance(self.enabled, bool):
            raise ValueError("enabled must be a boolean")
        if not isinstance(self.notes, str):
            raise ValueError("notes must be a string")


class ServerRegistry:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else _default_store_path()

    def _load(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "servers": []}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "servers" not in data or not isinstance(data["servers"], list):
            raise ValueError("invalid server registry file")
        data.setdefault("version", 1)
        return data

    def _save(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def list(self) -> List[Dict[str, Any]]:
        return list(self._load()["servers"])

    def get(self, server_id: str) -> Optional[Dict[str, Any]]:
        for item in self.list():
            if item.get("id") == server_id:
                return item
        return None

    def register(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = self._load()
        now = _utc_now_iso()
        server = ServerProfile(
            id=str(payload.get("id") or secrets.token_hex(8)),
            name=str(payload.get("name", "")).strip(),
            type=str(payload.get("type", "")).strip().lower(),
            host=str(payload.get("host", "")).strip(),
            port=int(payload.get("port", 0)),
            role=str(payload.get("role", "custom")).strip().lower(),
            enabled=bool(payload.get("enabled", True)),
            notes=str(payload.get("notes", "")),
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
        data = self._load()
        for idx, item in enumerate(data["servers"]):
            if item.get("id") == server_id:
                merged = dict(item)
                for key in ("name", "type", "host", "port", "role", "enabled", "notes"):
                    if key in payload:
                        merged[key] = payload[key]
                if "type" in merged:
                    merged["type"] = str(merged["type"]).strip().lower()
                if "role" in merged:
                    merged["role"] = str(merged["role"]).strip().lower()
                if "name" in merged:
                    merged["name"] = str(merged["name"]).strip()
                if "host" in merged:
                    merged["host"] = str(merged["host"]).strip()
                if "port" in merged:
                    merged["port"] = int(merged["port"])
                merged["updated_at"] = _utc_now_iso()
                server = ServerProfile(**{k: merged[k] for k in ServerProfile.__annotations__.keys()})
                server.validate()
                data["servers"][idx] = asdict(server)
                self._save(data)
                return data["servers"][idx]
        raise KeyError(server_id)

    def delete(self, server_id: str) -> bool:
        data = self._load()
        before = len(data["servers"])
        data["servers"] = [s for s in data["servers"] if s.get("id") != server_id]
        if len(data["servers"]) == before:
            return False
        self._save(data)
        return True
