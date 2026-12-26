"""Local web dashboard server for streamkit (stdlib only)."""

from __future__ import annotations

import argparse
import functools
import json
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

from .alerts import AlertStore, AlertStoreError
from .health import get_health
from .obs_probe import probe_obs
from .servers import ServerRegistry
from .setup import (
    SetupConfig,
    SetupStore,
    SetupStoreError,
    apply_setup_update,
    build_diagnostic_report,
    ingest_endpoints,
    public_setup_payload,
    render_relay_yaml,
    verify_setup,
)

WEB_DIR = Path(__file__).resolve().parent / "web"


class DashboardHandler(SimpleHTTPRequestHandler):
    """Serve the static dashboard and local-only API endpoints."""

    server_registry: ServerRegistry

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> Any:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid JSON body: {exc}") from exc

    def _require_action_header(self, expected: str) -> bool:
        if self.headers.get("X-Streamkit-Action") != expected:
            self._send_json(403, {"error": "Missing or invalid X-Streamkit-Action header"})
            return False
        return True

    @property
    def registry(self) -> ServerRegistry:
        reg = getattr(self.server, "server_registry", None)
        if reg is None:
            reg = ServerRegistry()
        return reg

    @property
    def alert_store(self) -> AlertStore:
        store = getattr(self.server, "alert_store", None)
        if store is None:
            store = AlertStore(getattr(self.server, "alert_path", None))
            self.server.alert_store = store  # type: ignore[attr-defined]
        return store

    @property
    def setup_store(self) -> SetupStore:
        store = getattr(self.server, "setup_store", None)
        if store is None:
            store = SetupStore(getattr(self.server, "setup_path", None))
            self.server.setup_store = store  # type: ignore[attr-defined]
        return store

    def _load_setup(self) -> Optional[SetupConfig]:
        return self.setup_store.load()

    def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path == "/api/health":
            self._send_json(200, get_health())
            return
        if path == "/api/servers":
            self._send_json(200, {"servers": self.registry.list()})
            return
        if path.startswith("/api/servers/"):
            server_id = path.removeprefix("/api/servers/").strip("/")
            item = self.registry.get(server_id)
            if item is None:
                self._send_json(404, {"error": "server not found"})
                return
            self._send_json(200, item)
            return
        if path == "/api/alerts":
            query = parse_qs(urlsplit(self.path).query)
            raw_unread = query.get("unread", ["false"])[-1].lower()
            if raw_unread not in ("true", "false", "1", "0"):
                self._send_json(400, {"error": "unread must be true or false"})
                return
            unread_only = raw_unread in ("true", "1")
            raw_limit = query.get("limit", ["100"])[-1]
            try:
                limit = int(raw_limit)
            except ValueError:
                self._send_json(400, {"error": "limit must be an integer"})
                return
            try:
                store = self.alert_store
                alerts = store.list(unread_only=unread_only, limit=limit)
                unread_count = store.unread_count()
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except AlertStoreError as exc:
                self._send_json(500, {"error": str(exc)})
                return
            self._send_json(200, {"alerts": alerts, "unread_count": unread_count})
            return
        if path == "/api/setup":
            try:
                config = self._load_setup()
            except SetupStoreError as exc:
                self._send_json(500, {"error": str(exc)})
                return
            configured = config is not None
            self._send_json(200, public_setup_payload(config or SetupConfig(), configured=configured))
            return
        if path == "/api/setup/diagnostic":
            query = parse_qs(urlsplit(self.path).query)
            raw_verify = query.get("verify", ["false"])[-1].lower()
            if raw_verify not in ("true", "false", "1", "0"):
                self._send_json(400, {"error": "verify must be true or false"})
                return
            try:
                config = self._load_setup()
                verification = None
                if config is not None and raw_verify in ("true", "1"):
                    verification = verify_setup(config, probe=True)
            except SetupStoreError as exc:
                self._send_json(500, {"error": str(exc)})
                return
            self._send_json(200, build_diagnostic_report(config, verification=verification))
            return
        if path == "/api/setup/export":
            try:
                config = self._load_setup()
            except SetupStoreError as exc:
                self._send_json(500, {"error": str(exc)})
                return
            if config is None:
                self._send_json(404, {"error": "no saved setup"})
                return
            self._send_json(200, config.safe_export())
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path == "/api/shutdown":
            # Require a custom header so another website cannot stop the server
            # with a cross-origin form or fetch (which cannot add this header).
            if not self._require_action_header("shutdown"):
                return
            self._send_json(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if path == "/api/servers":
            if not self._require_action_header("servers:write"):
                return
            try:
                payload = self._read_json_body()
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                created = self.registry.register(payload)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(201, created)
            return
        if path == "/api/alerts/ack":
            if not self._require_action_header("alerts:write"):
                return
            try:
                payload = self._read_json_body()
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                unknown = sorted(set(payload) - {"id", "all"})
                if unknown:
                    raise ValueError(f"unknown field(s): {', '.join(unknown)}")
                ack_all = payload.get("all", False)
                if not isinstance(ack_all, bool):
                    raise ValueError("all must be a boolean")
                if ack_all:
                    if "id" in payload:
                        raise ValueError("use either id or all, not both")
                    changed = self.alert_store.acknowledge_all()
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "acknowledged": changed,
                            "unread_count": self.alert_store.unread_count(),
                        },
                    )
                    return
                alert_id = payload.get("id")
                if not isinstance(alert_id, str) or not alert_id.strip():
                    raise ValueError("id is required unless all is true")
                record = self.alert_store.acknowledge(alert_id)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except AlertStoreError as exc:
                self._send_json(500, {"error": str(exc)})
                return
            if record is None:
                self._send_json(404, {"error": "alert not found"})
                return
            self._send_json(
                200,
                {
                    "ok": True,
                    "alert": record,
                    "unread_count": self.alert_store.unread_count(),
                },
            )
            return
        if path.startswith("/api/setup"):
            self._post_setup(path)
            return
        self.send_error(404)

    def _post_setup(self, path: str) -> None:
        if not self._require_action_header("setup:write"):
            return
        action = path.removeprefix("/api/setup").strip("/")
        try:
            if action == "":
                payload = self._read_json_body()
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                existing = self._load_setup()
                base = existing or SetupConfig()
                updated = apply_setup_update(base, payload)
                self.setup_store.save(updated)
                self._send_json(200, public_setup_payload(updated, configured=True))
                return
            if action == "verify":
                config = self._load_setup()
                if config is None:
                    self._send_json(404, {"error": "no saved setup"})
                    return
                report = verify_setup(config, probe=True)
                updated = config.with_verification(report["status"] == "ok", time.time())
                if updated != config:
                    self.setup_store.save(updated)
                self._send_json(
                    200,
                    {
                        "verification": report,
                        "setup": public_setup_payload(updated, configured=True),
                    },
                )
                return
            if action == "obs/test":
                payload = self._read_json_body()
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                unknown = sorted(set(payload) - {"host", "port", "tls", "password"})
                if unknown:
                    raise ValueError(f"unknown field(s): {', '.join(unknown)}")
                saved = self._load_setup() or SetupConfig()
                host = payload.get("host", saved.obs_host)
                port = payload.get("port", saved.obs_port)
                tls = payload.get("tls", saved.obs_tls)
                if not isinstance(tls, bool):
                    raise ValueError("tls must be a boolean")
                password = payload.get("password")
                if password is None or password == "":
                    password = saved.obs_password or None
                elif not isinstance(password, str):
                    raise ValueError("password must be a string")
                result = probe_obs(host, port, password=password, tls=tls)
                self._send_json(200, result.to_dict())
                return
            if action == "reveal":
                payload = self._read_json_body()
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                unknown = sorted(set(payload) - {"field"})
                if unknown:
                    raise ValueError(f"unknown field(s): {', '.join(unknown)}")
                field_name = payload.get("field")
                if field_name not in ("ingest", "stream_key", "backup_stream_key", "obs_password"):
                    raise ValueError("field must be one of: ingest, stream_key, backup_stream_key, obs_password")
                config = self._load_setup()
                if config is None:
                    self._send_json(404, {"error": "no saved setup"})
                    return
                if field_name == "ingest":
                    self._send_json(200, {"endpoints": ingest_endpoints(config, reveal=True)})
                elif field_name == "stream_key":
                    self._send_json(200, {"stream_key": config.stream_key})
                elif field_name == "backup_stream_key":
                    self._send_json(200, {"backup_stream_key": config.backup_stream_key})
                else:
                    self._send_json(200, {"obs_password": config.obs_password})
                return
            if action == "relay":
                config = self._load_setup()
                if config is None:
                    self._send_json(404, {"error": "no saved setup"})
                    return
                self._send_json(
                    200,
                    {"filename": "mediamtx.yml", "yaml": render_relay_yaml(config)},
                )
                return
            self._send_json(404, {"error": "unknown setup endpoint"})
        except SetupStoreError as exc:
            self._send_json(500, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})

    def do_PUT(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path.startswith("/api/servers/"):
            if not self._require_action_header("servers:write"):
                return
            server_id = path.removeprefix("/api/servers/").strip("/")
            if not server_id:
                self._send_json(400, {"error": "server id is required"})
                return
            try:
                payload = self._read_json_body()
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                updated = self.registry.update(server_id, payload)
            except KeyError:
                self._send_json(404, {"error": "server not found"})
                return
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, updated)
            return
        self.send_error(404)

    def do_DELETE(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path.startswith("/api/servers/"):
            if not self._require_action_header("servers:write"):
                return
            server_id = path.removeprefix("/api/servers/").strip("/")
            if not server_id:
                self._send_json(400, {"error": "server id is required"})
                return
            deleted = self.registry.delete(server_id)
            if not deleted:
                self._send_json(404, {"error": "server not found"})
                return
            self._send_json(200, {"ok": True, "id": server_id})
            return
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    registry_path: str | Path | None = None,
    alert_path: str | Path | None = None,
    setup_path: str | Path | None = None,
) -> ThreadingHTTPServer:
    """Create the dashboard HTTP server bound to host/port (port 0 = ephemeral)."""
    registry = ServerRegistry(registry_path)
    alert_store = AlertStore(alert_path)
    setup_store = SetupStore(setup_path)
    handler = functools.partial(DashboardHandler, directory=str(WEB_DIR))
    server = ThreadingHTTPServer((host, port), handler)
    server.server_registry = registry  # type: ignore[attr-defined]
    server.alert_store = alert_store  # type: ignore[attr-defined]
    server.setup_store = setup_store  # type: ignore[attr-defined]
    return server


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="streamkit dashboard", description="Serve the local streamkit dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--registry-path", default=None, help="Path to local server registry JSON file")
    parser.add_argument("--alert-path", default=None, help="Path to local alert store JSON file")
    parser.add_argument("--setup-path", default=None, help="Path to local setup config JSON file")
    args = parser.parse_args(argv)
    if not WEB_DIR.is_dir():
        print(f"error: dashboard assets not found at {WEB_DIR}", file=sys.stderr)
        return 1
    try:
        server = create_server(
            args.host,
            args.port,
            registry_path=args.registry_path,
            alert_path=args.alert_path,
            setup_path=args.setup_path,
        )
    except (OSError, OverflowError, ValueError) as exc:
        print(f"error: cannot start dashboard on {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 2
    host, port = server.server_address[:2]
    print(f"streamkit dashboard: http://{host}:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
