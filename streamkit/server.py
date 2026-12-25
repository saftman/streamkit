"""Local web dashboard server for streamkit (stdlib only)."""

from __future__ import annotations

import argparse
import functools
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List, Optional, Tuple

WEB_DIR = Path(__file__).resolve().parent / "web"


class DashboardHandler(SimpleHTTPRequestHandler):
    """Serve the static dashboard and a small /api/shutdown endpoint."""

    def do_POST(self) -> None:  # noqa: N802 (stdlib naming)
        if self.path.split("?", 1)[0] == "/api/shutdown":
            # Require a custom header so another website cannot stop the server
            # with a cross-origin form or fetch (which cannot add this header).
            if self.headers.get("X-Streamkit-Action") != "shutdown":
                self.send_error(403, "Missing X-Streamkit-Action header")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create the dashboard HTTP server bound to host/port (port 0 = ephemeral)."""
    handler = functools.partial(DashboardHandler, directory=str(WEB_DIR))
    return ThreadingHTTPServer((host, port), handler)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="streamkit dashboard", description="Serve the local streamkit dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    if not WEB_DIR.is_dir():
        print(f"error: dashboard assets not found at {WEB_DIR}", file=sys.stderr)
        return 1
    try:
        server = create_server(args.host, args.port)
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
