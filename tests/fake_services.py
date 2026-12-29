"""Small local fake services for setup/OBS probe tests."""

import base64
import hashlib
import json
import socket
import socketserver
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from streamkit.obs import auth_string

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def recv_exact(sock, count):
    chunks = []
    remaining = count
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("closed")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def send_ws_text(conn, payload):
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    header = bytearray([0x81])
    length = len(data)
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    conn.sendall(bytes(header) + data)


def send_ws_close(conn, code, reason=""):
    payload = struct.pack("!H", code) + reason.encode("utf-8")
    header = bytearray([0x88, len(payload)])
    conn.sendall(bytes(header) + payload)


def read_ws_json(conn):
    first = recv_exact(conn, 2)
    opcode = first[0] & 0x0F
    masked = bool(first[1] & 0x80)
    length = first[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", recv_exact(conn, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", recv_exact(conn, 8))[0]
    mask = recv_exact(conn, 4) if masked else b""
    payload = recv_exact(conn, length) if length else b""
    if masked:
        payload = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
    if opcode == 0x8:
        return None, None
    return opcode, json.loads(payload.decode("utf-8"))


class _ObsHandler(socketserver.BaseRequestHandler):
    def handle(self):
        conn = self.request
        conn.settimeout(15)
        try:
            raw = b""
            while b"\r\n\r\n" not in raw:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                raw += chunk
            header = raw.split(b"\r\n\r\n", 1)[0].decode("iso-8859-1")
            headers = {}
            for line in header.split("\r\n")[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            key = headers.get("sec-websocket-key", "")
            accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
            response = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
            )
            conn.sendall(response.encode("ascii"))

            server = self.server
            hello_d = {
                "obsWebSocketVersion": server.obs_version,
                "rpcVersion": 1,
            }
            if server.auth_password is not None:
                hello_d["authentication"] = {
                    "challenge": server.challenge,
                    "salt": server.salt,
                }
            send_ws_text(conn, {"op": 0, "d": hello_d})

            opcode, message = read_ws_json(conn)
            if opcode is None:
                return
            server.messages.append(message)
            if message.get("op") != 1:
                return
            if server.auth_password is not None:
                expected = auth_string(server.auth_password, server.salt, server.challenge)
                given = (message.get("d") or {}).get("authentication")
                if given != expected:
                    send_ws_close(conn, 4009, "Authentication failed")
                    return
            send_ws_text(conn, {"op": 2, "d": {"negotiatedRpcVersion": 1}})

            while True:
                opcode, request = read_ws_json(conn)
                if opcode is None:
                    return
                server.messages.append(request)
                data = request.get("d") or {}
                request_id = data.get("requestId", "x")
                request_type = data.get("requestType")
                if server.close_after_identify:
                    send_ws_close(conn, 1000, "bye")
                    return
                if request_type == "GetSceneList":
                    if server.fail_scene_list:
                        send_ws_text(
                            conn,
                            {
                                "op": 7,
                                "d": {
                                    "requestType": request_type,
                                    "requestId": request_id,
                                    "requestStatus": {"result": False, "code": 600, "comment": "Not supported"},
                                },
                            },
                        )
                        continue
                    send_ws_text(
                        conn,
                        {
                            "op": 7,
                            "d": {
                                "requestType": "GetSceneList",
                                "requestId": request_id,
                                "requestStatus": {"result": True, "code": 100},
                                "responseData": {
                                    "currentProgramSceneName": server.current_scene,
                                    "currentPreviewSceneName": None,
                                    "scenes": [
                                        {"sceneName": name, "sceneIndex": index}
                                        for index, name in enumerate(server.scenes)
                                    ],
                                },
                            },
                        },
                    )
                    continue
                if request_type == "SetCurrentProgramScene":
                    requested = (data.get("requestData") or {}).get("sceneName")
                    if server.fail_scene_switch or requested not in server.scenes:
                        send_ws_text(
                            conn,
                            {
                                "op": 7,
                                "d": {
                                    "requestType": request_type,
                                    "requestId": request_id,
                                    "requestStatus": {
                                        "result": False,
                                        "code": 600,
                                        "comment": "Scene not found",
                                    },
                                },
                            },
                        )
                        continue
                    server.current_scene = requested
                    send_ws_text(
                        conn,
                        {
                            "op": 7,
                            "d": {
                                "requestType": request_type,
                                "requestId": request_id,
                                "requestStatus": {"result": True, "code": 100},
                                "responseData": {},
                            },
                        },
                    )
                    continue
                send_ws_text(
                    conn,
                    {
                        "op": 7,
                        "d": {
                            "requestType": request_type,
                            "requestId": request_id,
                            "requestStatus": {"result": False, "code": 600, "comment": "Not supported"},
                        },
                    },
                )
        except (ConnectionError, OSError, ValueError):
            return


class _ObsServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class FakeObsServer:
    def __init__(self, *, auth_password=None, scenes=None, current_scene="Live", fail_scene_list=False, close_after_identify=False, fail_scene_switch=False):
        self.server = _ObsServer(("127.0.0.1", 0), _ObsHandler)
        self.server.auth_password = auth_password
        self.server.salt = "testsalt"
        self.server.challenge = "testchallenge"
        self.server.scenes = list(scenes or ["Live", "BRB", "Ingest Offline"])
        self.server.current_scene = current_scene
        self.server.fail_scene_list = fail_scene_list
        self.server.close_after_identify = close_after_identify
        self.server.fail_scene_switch = fail_scene_switch
        self.server.obs_version = "5.5.0-test"
        self.server.messages = []
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def port(self):
        return self.server.server_address[1]

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()


class FakeRelayApi:
    """Small fake MediaMTX /v3/paths/list endpoint."""

    def __init__(self, paths):
        self.paths = list(paths)
        paths_holder = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/v3/paths/list":
                    self.send_response(404)
                    self.end_headers()
                    return
                items = [
                    {"name": name, "ready": ready}
                    for name, ready in (p if isinstance(p, tuple) else (p, True) for p in paths_holder.paths)
                ]
                body = json.dumps({"itemCount": len(items), "items": items}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def port(self):
        return self.server.server_address[1]

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()


class FakeTcpListener:
    """Accepts TCP connections on 127.0.0.1 for ingest reachability tests."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        self.sock.settimeout(0.2)
        while not self.stop_event.is_set():
            try:
                conn, _ = self.sock.accept()
                conn.close()
            except socket.timeout:
                continue
            except OSError:
                break

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop_event.set()
        self.sock.close()
        self.thread.join(timeout=2)


def unused_port(udp=False):
    kind = socket.SOCK_DGRAM if udp else socket.SOCK_STREAM
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
