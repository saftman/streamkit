"""Local web dashboard server for streamkit (stdlib only)."""

from __future__ import annotations

import argparse
import functools
import hmac
from ipaddress import IPv6Address, ip_address
import json
import os
import queue
import re
import secrets
import socket
import ssl
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

from .alerts import AlertStore, AlertStoreError
from .analytics import list_sessions, summarize_sessions
from .health import get_health
from .obs_probe import probe_obs, switch_obs_scene
from .overlays import render_overlay
from .servers import ServerRegistry, ServerRegistryError
from .state import DashboardState, StateConflict, StateError, StateStoreError
from .setup import (
    SetupConfig,
    SetupStore,
    SetupStoreError,
    apply_setup_update,
    build_diagnostic_report,
    generate_stream_key,
    ingest_endpoints,
    public_setup_payload,
    render_relay_yaml,
    verify_setup,
)

WEB_DIR = Path(__file__).resolve().parent / "web"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_AUTHORITY = re.compile(r"(\[[0-9a-fA-F:.]+\]|[A-Za-z0-9_.-]+)(?::([0-9]{1,5}))?")


def _host_name(value: str) -> str:
    """Normalize a host name or IP without resolving DNS."""
    try:
        address = ip_address(value)
    except ValueError:
        name = value.lower().removesuffix(".")
        if not re.fullmatch(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*", name):
            raise ValueError("expected a host name or IP address without a port") from None
        return name
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(address)


def _request_host(authority: str) -> str:
    match = _AUTHORITY.fullmatch(authority.strip(" \t"))
    if match is None:
        raise ValueError("invalid request authority")
    host, port = match.groups()
    if port is not None and not 1 <= int(port) <= 65535:
        raise ValueError("invalid request port")
    if host.startswith("["):
        host = str(IPv6Address(host[1:-1]))
    return _host_name(host)


class DashboardHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server that closes dashboard state and SSE clients cleanly."""

    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second process bind an owned port and
    # hijack traffic (for example another app on 8765). Bind exclusively there.
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.state_service: Optional[DashboardState] = None
        self.auth_token: Optional[str] = None
        self.overlay_token: Optional[str] = None
        self.allowed_hosts: frozenset[str] = frozenset()
        self.instance_id: str = ""

    def server_close(self) -> None:
        state = getattr(self, "state_service", None)
        if state is not None:
            try:
                state.close()
            except Exception:
                pass
        super().server_close()


class DashboardIPv6HTTPServer(DashboardHTTPServer):
    address_family = socket.AF_INET6


class DashboardHandler(SimpleHTTPRequestHandler):
    """Serve the static dashboard and local-only API endpoints."""

    server_registry: ServerRegistry

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        hosts = self.headers.get_all("Host", [])
        try:
            if len(hosts) != 1:
                raise ValueError("expected one Host header")
            host = _request_host(hosts[0])
            target = urlsplit(self.path)
            if target.scheme or target.netloc:
                if target.scheme not in {"http", "https"} or _request_host(target.netloc) != host:
                    raise ValueError("request target and Host disagree")
        except ValueError:
            self.send_error(400, "Invalid dashboard request authority")
            return False

        local_ip = _host_name(self.connection.getsockname()[0])
        if host in self.server.allowed_hosts or host == local_ip:
            return True
        if local_ip in _LOOPBACK_HOSTS and host in _LOOPBACK_HOSTS:
            return True
        self.send_error(421, "Unexpected dashboard host")
        return False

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

    def end_headers(self) -> None:  # noqa: N802 (stdlib naming)
        path = getattr(self, "path", "").partition("?")[0]
        if path == "/" or path.endswith((".html", ".js", ".css", ".svg", ".ico")):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _require_action_header(self, expected: str) -> bool:
        if self.headers.get("X-Streamkit-Action") != expected:
            self._send_json(403, {"error": "Missing or invalid X-Streamkit-Action header"})
            return False
        return True

    def _authorized(self) -> bool:
        token = getattr(self.server, "auth_token", None)
        if not token:
            return True
        header = self.headers.get("Authorization", "")
        supplied = header[7:].strip() if header.startswith("Bearer ") else self.headers.get("X-Streamkit-Token", "")
        return hmac.compare_digest(supplied.encode("utf-8"), str(token).encode("utf-8"))

    def _overlay_authorized(self) -> bool:
        token = getattr(self.server, "overlay_token", None)
        if not token:
            return False
        supplied = self.headers.get("X-Streamkit-Overlay-Token", "")
        return hmac.compare_digest(supplied.encode("utf-8"), str(token).encode("utf-8"))

    def _require_auth(self) -> bool:
        if self._authorized():
            return True
        body = json.dumps({"error": "Authentication required", "auth_required": True}).encode("utf-8")
        self.send_response(401)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("WWW-Authenticate", 'Bearer realm="streamkit"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return False

    @property
    def state_service(self) -> DashboardState:
        state = getattr(self.server, "state_service", None)
        if state is None:
            state = DashboardState(
                registry=self.registry,
                alert_store=self.alert_store,
                setup_store=self.setup_store,
                state_path=getattr(self.server, "state_path", None),
            )
            self.server.state_service = state  # type: ignore[attr-defined]
        return state

    def _write_sse(self, event: str, payload: Any, event_id: Optional[int] = None) -> None:
        lines: List[str] = []
        if event_id is not None:
            lines.append(f"id: {event_id}")
        lines.append(f"event: {event}")
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        lines.append(f"data: {encoded}")
        self.wfile.write(("\n".join(lines) + "\n\n").encode("utf-8"))
        self.wfile.flush()

    def _handle_events(self) -> None:
        state = self.state_service
        query = parse_qs(urlsplit(self.path).query)
        raw_since = self.headers.get("Last-Event-ID") or query.get("since", [""])[-1]
        since: Optional[int] = None
        if raw_since.strip().isdigit():
            since = int(raw_since.strip())
        try:
            initial, subscriber = state.subscribe(since)
        except Exception as exc:
            self._send_json(500, {"error": f"cannot subscribe to state events: {exc}"})
            return
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            for event, payload, event_id in initial:
                self._write_sse(event, payload, event_id)
            while not state.closed:
                try:
                    item = subscriber.get(timeout=state.heartbeat_seconds)
                except queue.Empty:
                    self._write_sse("heartbeat", {"revision": state.revision, "at": time.time()})
                    continue
                if item is None:
                    break
                event = item.get("event", "state")
                self._write_sse(event, item.get("data"), item.get("revision"))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            state.unsubscribe(subscriber)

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

    def _handle_history(self) -> None:
        query = parse_qs(urlsplit(self.path).query)
        try:
            limit = int(query.get("limit", ["50"])[-1])
        except ValueError:
            self._send_json(400, {"error": "limit must be an integer"})
            return
        if not 1 <= limit <= 200:
            self._send_json(400, {"error": "limit must be between 1 and 200"})
            return
        path = getattr(self.server, "analytics_path", None)
        if path is None or not Path(path).is_file():
            self._send_json(200, {"sessions": [], "summary": summarize_sessions([])})
            return
        try:
            sessions = list_sessions(path, limit=limit)
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
            return
        self._send_json(200, {"sessions": sessions, "summary": summarize_sessions(sessions)})

    def _connect_report(self, *, probe: bool = False) -> None:
        query = parse_qs(urlsplit(self.path).query)
        scenario = query.get("scenario", ["auto"])[-1]
        try:
            config = self._load_setup()
            from .connect import build_connect_report

            report = build_connect_report(config, scenario=scenario, probe_public_ip=probe)
            for tool in report["detected"]["dependencies"].values():
                tool.pop("path", None)
            self._send_json(200, report)
        except SetupStoreError as exc:
            self._send_json(500, {"error": "Could not read the saved setup."})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
        return

    def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path == "/api/overlay/connection":
            if not self._require_action_header("overlay:status"):
                return
            if not (self._authorized() or self._overlay_authorized()):
                self._require_auth()
                return
            self._send_json(200, self.state_service.connection_overlay())
            return
        if path.startswith("/api/") and not self._require_auth():
            return
        if path == "/api/state":
            try:
                self._send_json(200, self.state_service.snapshot())
            except StateStoreError as exc:
                self._send_json(500, {"error": str(exc)})
            return
        if path == "/api/events":
            self._handle_events()
            return
        if path == "/api/health":
            payload = get_health()
            payload["service"] = "streamkit"
            payload["instance_id"] = getattr(self.server, "instance_id", "")
            self._send_json(200, payload)
            return
        if path == "/api/connect":
            self._connect_report()
            return
        if path == "/api/servers":
            try:
                servers = self.registry.list()
            except (ServerRegistryError, OSError) as exc:
                self._send_json(500, {"error": str(exc)})
                return
            self._send_json(200, {"servers": servers})
            return
        if path.startswith("/api/servers/"):
            server_id = path.removeprefix("/api/servers/").strip("/")
            try:
                item = self.registry.get(server_id)
            except (ServerRegistryError, OSError) as exc:
                self._send_json(500, {"error": str(exc)})
                return
            if item is None:
                self._send_json(404, {"error": "server not found"})
                return
            self._send_json(200, item)
            return
        if path == "/api/history":
            self._handle_history()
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
        if path.startswith("/api/") and not self._require_auth():
            return
        if path == "/api/connect/public-ip":
            if not self._require_action_header("connect:probe"):
                return
            if self.headers.get("Content-Length", "0") != "0":
                self._send_json(400, {"error": "The public IP check takes no request body."})
                return
            self._connect_report(probe=True)
            return
        if path == "/api/overlay":
            if not self._require_action_header("overlay:render"):
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 4096:
                    raise ValueError("Overlay settings exceed the size limit.")
                options = self._read_json_body()
                if not isinstance(options, dict) or set(options) - {"kind", "text", "background"}:
                    raise ValueError("Provide overlay type, optional text and background.")
                html = render_overlay(options.get("kind"), options.get("text"), options.get("background"))
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, {"html": html})
            return
        if path == "/api/state/command":
            if not self._require_action_header("state:write"):
                return
            try:
                payload = self._read_json_body()
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                result = self.state_service.apply_command(payload)
            except StateConflict as exc:
                self._send_json(
                    409,
                    {
                        "error": str(exc),
                        "conflict": True,
                        "current_revision": exc.current_revision,
                        "state": exc.state,
                    },
                )
                return
            except StateStoreError as exc:
                self._send_json(500, {"error": str(exc)})
                return
            except (StateError, ValueError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, result)
            return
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
            except ServerRegistryError as exc:
                self._send_json(500, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self.state_service.external_update("servers.updated", f"Server added: {created.get('name', created.get('id', 'server'))}.")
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
                    if changed:
                        self.state_service.external_update("alerts.acknowledged", f"Acknowledged {changed} alert(s).")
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
            self.state_service.external_update("alerts.acknowledged", f"Alert acknowledged: {record.get('type', 'alert')}.")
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
                base = existing or SetupConfig(stream_key=generate_stream_key())
                updated = apply_setup_update(base, payload)
                self.setup_store.save(updated)
                self.state_service.external_update("setup.saved", "Setup settings saved.")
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
                message = (
                    "Setup verification passed."
                    if report["status"] == "ok"
                    else f"Setup verification finished with status {report['status']}."
                )
                self.state_service.external_update("setup.verify", message)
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
                self.state_service.record_obs_probe(result.to_dict())
                self._send_json(200, result.to_dict())
                return
            if action == "obs/scene":
                payload = self._read_json_body()
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                unknown = sorted(set(payload) - {"scene"})
                if unknown:
                    raise ValueError(f"unknown field(s): {', '.join(unknown)}")
                scene = payload.get("scene")
                if not isinstance(scene, str) or not scene.strip():
                    raise ValueError("scene must be a non-empty string")
                config = self._load_setup()
                if config is None:
                    self._send_json(404, {"error": "no saved setup"})
                    return
                if not config.obs_control_enabled:
                    self._send_json(
                        403,
                        {"error": "OBS scene switching is disabled. Enable the opt-in in setup first."},
                    )
                    return
                result = switch_obs_scene(
                    config.obs_host,
                    config.obs_port,
                    scene=scene,
                    password=config.obs_password or None,
                    tls=config.obs_tls,
                )
                outcome = result.to_dict()
                if result.ok:
                    outcome["scene"] = result.current_scene
                    self.state_service.external_update(
                        "obs.scene", f"OBS program scene set to {result.current_scene or scene}."
                    )
                self._send_json(200, outcome)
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
            if action in ("relay", "phone-relay"):
                config = self._load_setup()
                if config is None:
                    self._send_json(404, {"error": "no saved setup"})
                    return
                phone_ip = None
                if action == "phone-relay":
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 512 or config.deployment != "local":
                        raise ValueError("Use a local relay and supply one phone address.")
                    body = self._read_json_body()
                    if not isinstance(body, dict) or set(body) != {"phone_ip"} or not isinstance(body["phone_ip"], str):
                        raise ValueError("Provide the phone's Wi-Fi or VPN address.")
                    phone_ip = body["phone_ip"]
                self._send_json(
                    200,
                    {"filename": "mediamtx.yml", "yaml": render_relay_yaml(config, phone_ip=phone_ip)},
                )
                return
            self._send_json(404, {"error": "unknown setup endpoint"})
        except SetupStoreError as exc:
            self._send_json(500, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})

    def do_PUT(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path.startswith("/api/") and not self._require_auth():
            return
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
            except ServerRegistryError as exc:
                self._send_json(500, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self.state_service.external_update("servers.updated", f"Server updated: {updated.get('name', updated.get('id', 'server'))}.")
            self._send_json(200, updated)
            return
        self.send_error(404)

    def do_DELETE(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path.startswith("/api/") and not self._require_auth():
            return
        if path.startswith("/api/servers/"):
            if not self._require_action_header("servers:write"):
                return
            server_id = path.removeprefix("/api/servers/").strip("/")
            if not server_id:
                self._send_json(400, {"error": "server id is required"})
                return
            try:
                deleted = self.registry.delete(server_id)
            except (ServerRegistryError, OSError) as exc:
                self._send_json(500, {"error": str(exc)})
                return
            if not deleted:
                self._send_json(404, {"error": "server not found"})
                return
            self.state_service.external_update("servers.updated", "Server removed from the registry.")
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
    analytics_path: str | Path | None = None,
    setup_path: str | Path | None = None,
    state_path: str | Path | None = None,
    state_service: Optional[DashboardState] = None,
    monitor_probe: Any = None,
    monitor_interval: float = 2.0,
    auto_monitor: bool = False,
    heartbeat_seconds: float = 10.0,
    obs_stale_after: float = 30.0,
    auth_token: Optional[str] = None,
    overlay_token: Optional[str] = None,
    allowed_hosts: Iterable[str] = (),
) -> DashboardHTTPServer:
    """Create the dashboard HTTP server bound to host/port (port 0 = ephemeral)."""
    configured_hosts = {_host_name(value) for value in (host, *allowed_hosts)}
    configured_hosts.difference_update({"0.0.0.0", "::"})
    registry = ServerRegistry(registry_path)
    alert_store = AlertStore(alert_path)
    setup_store = SetupStore(setup_path)
    if state_service is None:
        if state_path is None and setup_path is not None:
            state_path = Path(setup_path).with_name("dashboard-state.json")
        state_service = DashboardState(
            registry=registry,
            alert_store=alert_store,
            setup_store=setup_store,
            state_path=state_path,
            monitor_probe=monitor_probe,
            heartbeat_seconds=heartbeat_seconds,
            obs_stale_after=obs_stale_after,
        )
    handler = functools.partial(DashboardHandler, directory=str(WEB_DIR))
    server_class = DashboardIPv6HTTPServer if ":" in host else DashboardHTTPServer
    server = server_class((host, port), handler)
    server.allowed_hosts = frozenset(configured_hosts)
    server.server_registry = registry  # type: ignore[attr-defined]
    server.alert_store = alert_store  # type: ignore[attr-defined]
    server.analytics_path = analytics_path  # type: ignore[attr-defined]
    server.setup_store = setup_store  # type: ignore[attr-defined]
    server.state_service = state_service  # type: ignore[attr-defined]
    server.auth_token = auth_token  # type: ignore[attr-defined]
    server.overlay_token = overlay_token  # type: ignore[attr-defined]
    if not server.instance_id:
        server.instance_id = secrets.token_hex(16)
    if auto_monitor:
        state_service.start_monitor(interval=monitor_interval)
    return server


def _default_analytics_path():
    try:
        return Path.home() / ".streamkit" / "analytics.db"
    except RuntimeError:
        return None


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="streamkit dashboard", description="Serve the local streamkit dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--allowed-host", action="append", default=[], metavar="HOST",
                        help="Accept an additional browser-facing host name or IP (repeatable, without port)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--registry-path", default=None, help="Path to local server registry JSON file")
    parser.add_argument("--alert-path", default=None, help="Path to local alert store JSON file")
    parser.add_argument("--analytics-path", default=None, help="Path to local session analytics SQLite database (default: ~/.streamkit/analytics.db)")
    parser.add_argument("--setup-path", default=None, help="Path to local setup config JSON file")
    parser.add_argument("--state-path", default=None, help="Path to local dashboard state JSON file")
    parser.add_argument("--tls-cert", default=None, help="TLS certificate PEM file for HTTPS")
    parser.add_argument("--tls-key", default=None, help="TLS private key PEM file for HTTPS")
    args = parser.parse_args(argv)
    if not WEB_DIR.is_dir():
        print(f"error: dashboard assets not found at {WEB_DIR}", file=sys.stderr)
        return 1
    auth_token = os.environ.get("STREAMKIT_DASHBOARD_TOKEN", "").strip() or None
    overlay_token = os.environ.get("STREAMKIT_OVERLAY_TOKEN", "").strip() or None
    non_loopback = args.host not in _LOOPBACK_HOSTS
    if auth_token is not None and len(auth_token) < 16:
        print("error: STREAMKIT_DASHBOARD_TOKEN must be at least 16 characters", file=sys.stderr)
        return 2
    if overlay_token is not None and len(overlay_token) < 16:
        print("error: STREAMKIT_OVERLAY_TOKEN must be at least 16 characters", file=sys.stderr)
        return 2
    if (
        overlay_token is not None
        and auth_token is not None
        and hmac.compare_digest(overlay_token.encode("utf-8"), auth_token.encode("utf-8"))
    ):
        print("error: STREAMKIT_OVERLAY_TOKEN must differ from STREAMKIT_DASHBOARD_TOKEN", file=sys.stderr)
        return 2
    if non_loopback and not auth_token:
        print(
            "error: binding the dashboard to a non-loopback host requires STREAMKIT_DASHBOARD_TOKEN (at least 16 characters)",
            file=sys.stderr,
        )
        return 2
    if bool(args.tls_cert) != bool(args.tls_key):
        print("error: --tls-cert and --tls-key must be used together", file=sys.stderr)
        return 2
    try:
        server = create_server(
            args.host,
            args.port,
            registry_path=args.registry_path,
            alert_path=args.alert_path,
            analytics_path=args.analytics_path or _default_analytics_path(),
            setup_path=args.setup_path,
            state_path=args.state_path,
            auto_monitor=True,
            auth_token=auth_token,
            overlay_token=overlay_token,
            allowed_hosts=args.allowed_host,
        )
        tls_enabled = False
        if args.tls_cert and args.tls_key:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certfile=args.tls_cert, keyfile=args.tls_key)
            server.socket = context.wrap_socket(server.socket, server_side=True)
            tls_enabled = True
    except (OSError, OverflowError, ValueError, ssl.SSLError) as exc:
        print(f"error: cannot start dashboard on {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 2
    host, port = server.server_address[:2]
    scheme = "https" if tls_enabled else "http"
    if tls_enabled:
        host = args.host
    if non_loopback and not tls_enabled:
        print(
            "warning: token authentication is enabled without TLS. Use --tls-cert/--tls-key or a TLS tunnel for remote connections.",
            file=sys.stderr,
            flush=True,
        )
    if ":" in host:
        host = f"[{host}]"
    print(f"streamkit dashboard: {scheme}://{host}:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
