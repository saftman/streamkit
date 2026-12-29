"""Minimal obs-websocket 5 client using only the Python standard library.

Connects to an OBS WebSocket server, performs the Hello/Identify handshake
(including obs-websocket 5 authentication when requested) and either reads the
scene list or, when explicitly requested by the caller, switches the active
program scene. The setup probe itself never changes OBS state.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from .obs import identify_payload

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_FRAME_BYTES = 1024 * 1024


@dataclass(frozen=True)
class ObsProbeResult:
    ok: bool
    host: str
    port: int
    tls: bool
    obs_websocket_version: Optional[str] = None
    rpc_version: Optional[int] = None
    authenticated: bool = False
    scenes: Tuple[str, ...] = ()
    current_scene: Optional[str] = None
    error: Optional[str] = None
    error_code: Optional[str] = None
    elapsed_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "host": self.host,
            "port": self.port,
            "tls": self.tls,
            "obs_websocket_version": self.obs_websocket_version,
            "rpc_version": self.rpc_version,
            "authenticated": self.authenticated,
            "scenes": list(self.scenes),
            "current_scene": self.current_scene,
            "error": self.error,
            "error_code": self.error_code,
            "elapsed_ms": round(self.elapsed_ms, 1),
        }


class _ProbeFailure(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _validate_target(host: Any, port: Any) -> Tuple[str, int]:
    if not isinstance(host, str) or not host.strip():
        raise ValueError("OBS host must be a non-empty string")
    host = host.strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if any(char.isspace() for char in host) or "/" in host:
        raise ValueError("OBS host must not contain spaces or a URL scheme")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("OBS port must be an integer between 1 and 65535")
    return host, port


def _validate_timeout(timeout: Any) -> None:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("timeout must be a positive number")


def _validate_scene(scene: Any) -> str:
    if not isinstance(scene, str) or not scene.strip():
        raise ValueError("scene must be a non-empty string")
    if len(scene) > 256:
        raise ValueError("scene must be at most 256 characters")
    if any(char in scene for char in ("\r", "\n", "\x00")):
        raise ValueError("scene must not contain line breaks or null characters")
    return scene


class _Reader:
    """Buffered socket reader that keeps bytes received after the HTTP handshake."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.buffer = bytearray()

    def read_exact(self, count: int) -> bytes:
        while len(self.buffer) < count:
            try:
                chunk = self.sock.recv(max(4096, count - len(self.buffer)))
            except socket.timeout:
                raise _ProbeFailure("timeout", "Timed out waiting for OBS to respond") from None
            if not chunk:
                raise _ProbeFailure("connection_closed", "OBS closed the connection")
            self.buffer.extend(chunk)
        data = bytes(self.buffer[:count])
        del self.buffer[:count]
        return data

    def read_http_headers(self) -> str:
        marker = b"\r\n\r\n"
        while True:
            index = self.buffer.find(marker)
            if index != -1:
                header = bytes(self.buffer[:index])
                del self.buffer[: index + len(marker)]
                try:
                    return header.decode("iso-8859-1")
                except UnicodeDecodeError:
                    raise _ProbeFailure("protocol_error", "WebSocket handshake response is not valid text") from None
            if len(self.buffer) > 65536:
                raise _ProbeFailure("protocol_error", "WebSocket handshake response is too large")
            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                raise _ProbeFailure("timeout", "Timed out waiting for the OBS WebSocket handshake") from None
            if not chunk:
                raise _ProbeFailure("connection_closed", "OBS closed the connection during the WebSocket handshake")
            self.buffer.extend(chunk)


def _handshake(reader: _Reader, host: str, port: int) -> None:
    sock = reader.sock
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    host_header = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    request = (
        "GET / HTTP/1.1\r\n"
        f"Host: {host_header}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    )
    sock.sendall(request.encode("ascii"))
    response = reader.read_http_headers()
    lines = response.split("\r\n")
    status = lines[0] if lines else ""
    parts = status.split()
    if len(parts) < 2 or parts[1] != "101":
        raise _ProbeFailure("protocol_error", f"OBS did not accept a WebSocket connection ({status or 'no status'})")
    headers: Dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            name, value = line.split(":", 1)
            headers[name.strip().lower()] = value.strip()
    expected = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
    if headers.get("sec-websocket-accept") != expected:
        raise _ProbeFailure("protocol_error", "OBS sent an invalid WebSocket handshake response")


def _send_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    mask = os.urandom(4)
    header.extend(mask)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    sock.sendall(bytes(header) + masked)


def _send_json(sock: socket.socket, payload: Dict[str, Any]) -> None:
    _send_frame(sock, 0x1, json.dumps(payload, separators=(",", ":")).encode("utf-8"))


def _read_message(reader: _Reader) -> Dict[str, Any]:
    sock = reader.sock
    fragments: List[bytes] = []
    while True:
        first = reader.read_exact(2)
        fin = bool(first[0] & 0x80)
        opcode = first[0] & 0x0F
        masked = bool(first[1] & 0x80)
        length = first[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", reader.read_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", reader.read_exact(8))[0]
        if length > _MAX_FRAME_BYTES:
            raise _ProbeFailure("protocol_error", "OBS sent a WebSocket frame that is too large")
        mask = reader.read_exact(4) if masked else b""
        payload = reader.read_exact(length) if length else b""
        if masked:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        if opcode == 0x8:  # close
            code = None
            reason = ""
            if len(payload) >= 2:
                code = struct.unpack("!H", payload[:2])[0]
                reason = payload[2:].decode("utf-8", errors="replace")
            if code == 4009:
                raise _ProbeFailure("auth_failed", "OBS rejected the WebSocket password")
            detail = f"OBS closed the connection ({code})" if code is not None else "OBS closed the connection"
            if reason:
                detail += f": {reason}"
            raise _ProbeFailure("connection_closed", detail)
        if opcode == 0x9:  # ping
            _send_frame(sock, 0xA, payload)
            continue
        if opcode == 0xA:  # pong
            continue
        if opcode in (0x1, 0x0):
            fragments.append(payload)
            if not fin:
                continue
            try:
                data = json.loads(b"".join(fragments).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise _ProbeFailure("protocol_error", "OBS sent invalid JSON") from None
            if not isinstance(data, dict) or "op" not in data:
                raise _ProbeFailure("protocol_error", "OBS sent an unexpected WebSocket message")
            return data
        if opcode == 0x2:
            raise _ProbeFailure("protocol_error", "OBS sent an unexpected binary WebSocket message")


class _ObsSession:
    """Connected and identified obs-websocket 5 session."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        password: Optional[str],
        tls: bool,
        timeout: float,
    ) -> None:
        self.host = host
        self.port = port
        self.password = password
        self.tls = bool(tls)
        self.timeout = timeout
        self.sock: Optional[socket.socket] = None
        self.reader: Optional[_Reader] = None
        self.deadline = 0.0
        self.version: Optional[str] = None
        self.rpc_version: Optional[int] = None
        self.authenticated = False

    def __enter__(self) -> "_ObsSession":
        try:
            try:
                raw = socket.create_connection((self.host, self.port), timeout=self.timeout)
            except socket.timeout:
                raise _ProbeFailure(
                    "timeout",
                    f"Timed out connecting to OBS at {self.host}:{self.port}. Check that OBS is running and the WebSocket server is enabled.",
                ) from None
            except ConnectionRefusedError:
                raise _ProbeFailure(
                    "connection_refused",
                    f"OBS is not reachable at {self.host}:{self.port} (connection refused). Start OBS and enable Tools -> WebSocket Server Settings.",
                ) from None
            except socket.gaierror:
                raise _ProbeFailure("host_not_found", f"Could not resolve OBS host {self.host!r}.") from None
            except OSError as exc:
                raise _ProbeFailure(
                    "connection_error", f"Could not connect to OBS at {self.host}:{self.port}: {exc}"
                ) from None
            raw.settimeout(self.timeout)
            if self.tls:
                try:
                    context = ssl.create_default_context()
                    self.sock = context.wrap_socket(raw, server_hostname=self.host)
                except ssl.SSLCertVerificationError:
                    raw.close()
                    raise _ProbeFailure(
                        "tls_error",
                        "OBS TLS certificate is not trusted. Use ws:// with a trusted setup or install a trusted certificate.",
                    ) from None
                except ssl.SSLError as exc:
                    raw.close()
                    raise _ProbeFailure("tls_error", f"TLS connection to OBS failed: {exc}") from None
            else:
                self.sock = raw
            self.reader = _Reader(self.sock)
            try:
                _handshake(self.reader, self.host, self.port)
                hello = _read_message(self.reader)
                if hello.get("op") != 0 or not isinstance(hello.get("d"), dict):
                    raise _ProbeFailure("protocol_error", "OBS did not send a valid Hello message")
                hello_d = hello["d"]
                if isinstance(hello_d.get("obsWebSocketVersion"), str):
                    self.version = hello_d["obsWebSocketVersion"]
                if isinstance(hello_d.get("rpcVersion"), int):
                    self.rpc_version = hello_d["rpcVersion"]
                authentication = hello_d.get("authentication")
                identify_password: Optional[str]
                if isinstance(authentication, dict):
                    if not self.password:
                        raise _ProbeFailure(
                            "auth_required",
                            "OBS requires a WebSocket password. Enter the password from OBS -> Tools -> WebSocket Server Settings.",
                        )
                    identify_password = self.password
                else:
                    identify_password = None
                try:
                    identify = identify_payload(hello_d, password=identify_password)
                except ValueError as exc:
                    raise _ProbeFailure("protocol_error", str(exc)) from None
                _send_json(self.sock, identify)

                self.deadline = time.monotonic() + max(self.timeout * 2, 2.0)
                identified = False
                while not identified:
                    if time.monotonic() > self.deadline:
                        raise _ProbeFailure("timeout", "Timed out waiting for OBS to accept the Identify message")
                    message = _read_message(self.reader)
                    op = message.get("op")
                    if op == 2:
                        identified = True
                        self.authenticated = True
                    elif op == 5:  # event, ignore
                        continue
                    else:
                        raise _ProbeFailure(
                            "protocol_error",
                            f"OBS sent an unexpected message (op {op!r}) during authentication",
                        )
            except socket.timeout:
                raise _ProbeFailure(
                    "timeout",
                    f"Timed out talking to OBS at {self.host}:{self.port}. Check the OBS WebSocket server settings.",
                ) from None
            except _ProbeFailure:
                raise
            except OSError as exc:
                raise _ProbeFailure(
                    "connection_error", f"OBS connection error at {self.host}:{self.port}: {exc}"
                ) from None
            return self
        except Exception:
            self.close()
            raise

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def request(
        self,
        request_type: str,
        request_data: Optional[Dict[str, Any]] = None,
        *,
        request_id: str,
    ) -> Dict[str, Any]:
        if self.sock is None or self.reader is None:
            raise _ProbeFailure("connection_closed", "OBS connection is not open")
        payload: Dict[str, Any] = {"requestType": request_type, "requestId": request_id}
        if request_data is not None:
            payload["requestData"] = request_data
        try:
            _send_json(self.sock, {"op": 6, "d": payload})
            while True:
                if time.monotonic() > self.deadline:
                    raise _ProbeFailure("timeout", f"Timed out waiting for the OBS {request_type} response")
                message = _read_message(self.reader)
                op = message.get("op")
                if op == 5:
                    continue
                if op != 7 or not isinstance(message.get("d"), dict):
                    continue
                data = message["d"]
                if data.get("requestId") != request_id:
                    continue
                status = data.get("requestStatus")
                if not isinstance(status, dict) or not status.get("result"):
                    comment = ""
                    if isinstance(status, dict):
                        comment = str(status.get("comment") or status.get("code") or "")
                    raise _ProbeFailure(
                        "request_failed",
                        f"OBS rejected {request_type}{': ' + comment if comment else ''}",
                    )
                response = data.get("responseData")
                return response if isinstance(response, dict) else {}
        except socket.timeout:
            raise _ProbeFailure(
                "timeout",
                f"Timed out talking to OBS at {self.host}:{self.port}. Check the OBS WebSocket server settings.",
            ) from None
        except _ProbeFailure:
            raise
        except OSError as exc:
            raise _ProbeFailure(
                "connection_error", f"OBS connection error at {self.host}:{self.port}: {exc}"
            ) from None


def probe_obs(
    host: str,
    port: int = 4455,
    *,
    password: Optional[str] = None,
    tls: bool = False,
    timeout: float = 2.0,
    request_id: str = "streamkit-setup-1",
) -> ObsProbeResult:
    """Connect to OBS WebSocket 5 and read the scene list without changing OBS."""
    host, port = _validate_target(host, port)
    _validate_timeout(timeout)
    if password is not None and not isinstance(password, str):
        raise ValueError("password must be a string or None")
    started = time.monotonic()
    session: Optional[_ObsSession] = None
    try:
        session = _ObsSession(host, port, password=password, tls=tls, timeout=timeout)
        with session:
            response = session.request("GetSceneList", request_id=request_id)
            if not isinstance(response, dict):
                raise _ProbeFailure("protocol_error", "OBS returned an empty scene list response")
            scenes: List[str] = []
            raw_scenes = response.get("scenes")
            if isinstance(raw_scenes, list):
                for item in raw_scenes:
                    if isinstance(item, dict) and isinstance(item.get("sceneName"), str):
                        scenes.append(item["sceneName"])
            current_name = response.get("currentProgramSceneName")
            current = current_name if isinstance(current_name, str) else None
            return ObsProbeResult(
                ok=True,
                host=host,
                port=port,
                tls=bool(tls),
                obs_websocket_version=session.version,
                rpc_version=session.rpc_version,
                authenticated=session.authenticated,
                scenes=tuple(scenes),
                current_scene=current,
                elapsed_ms=(time.monotonic() - started) * 1000.0,
            )
    except _ProbeFailure as failure:
        return ObsProbeResult(
            ok=False,
            host=host,
            port=port,
            tls=bool(tls),
            obs_websocket_version=session.version if session else None,
            rpc_version=session.rpc_version if session else None,
            authenticated=session.authenticated if session else False,
            error=failure.message,
            error_code=failure.code,
            elapsed_ms=(time.monotonic() - started) * 1000.0,
        )


def switch_obs_scene(
    host: str,
    port: int = 4455,
    *,
    scene: str,
    password: Optional[str] = None,
    tls: bool = False,
    timeout: float = 2.0,
    request_id: str = "streamkit-scene-1",
) -> ObsProbeResult:
    """Switch the active OBS program scene through obs-websocket 5.

    The caller must enforce the user's explicit opt-in before calling this
    function. Authentication failures and OBS rejections are returned as a
    failed result; the password is never included in error messages.
    """
    host, port = _validate_target(host, port)
    _validate_timeout(timeout)
    if password is not None and not isinstance(password, str):
        raise ValueError("password must be a string or None")
    target = _validate_scene(scene)
    started = time.monotonic()
    session: Optional[_ObsSession] = None
    try:
        session = _ObsSession(host, port, password=password, tls=tls, timeout=timeout)
        with session:
            session.request(
                "SetCurrentProgramScene",
                {"sceneName": target},
                request_id=request_id,
            )
            return ObsProbeResult(
                ok=True,
                host=host,
                port=port,
                tls=bool(tls),
                obs_websocket_version=session.version,
                rpc_version=session.rpc_version,
                authenticated=session.authenticated,
                current_scene=target,
                elapsed_ms=(time.monotonic() - started) * 1000.0,
            )
    except _ProbeFailure as failure:
        return ObsProbeResult(
            ok=False,
            host=host,
            port=port,
            tls=bool(tls),
            obs_websocket_version=session.version if session else None,
            rpc_version=session.rpc_version if session else None,
            authenticated=session.authenticated if session else False,
            error=failure.message,
            error_code=failure.code,
            elapsed_ms=(time.monotonic() - started) * 1000.0,
        )
