"""No-terminal desktop launcher for the StreamKit dashboard.

Double-clicking the desktop build starts the local dashboard and opens the
default browser. All server settings use the same local defaults as
``streamkit dashboard``; no command line arguments are required.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import traceback
import webbrowser
from typing import List, Optional

from .server import WEB_DIR, create_server

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
PORT_ATTEMPTS = 11


def candidate_ports(preferred: int = DEFAULT_PORT, attempts: int = PORT_ATTEMPTS) -> List[int]:
    """Return ports to try in order, ending with an ephemeral port (0)."""
    start = int(preferred)
    if start == 0:
        return [0]
    if start < 0 or start > 65535:
        return [0]
    ports = list(range(start, min(65536, start + max(1, attempts))))
    ports.append(0)
    return ports


def _append_log(message: str) -> None:
    try:
        log_dir = os.path.join(os.path.expanduser("~"), ".streamkit")
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, "desktop.log"), "a", encoding="utf-8") as handle:
            handle.write(time.strftime("%Y-%m-%d %H:%M:%S ") + message + "\n")
    except OSError:
        pass


def _log(message: str) -> None:
    try:
        if sys.stderr is not None:
            print(message, file=sys.stderr, flush=True)
    except (OSError, AttributeError, ValueError):
        pass
    _append_log(message)


def _announce(message: str) -> None:
    """Print to stdout when available (not available in Windows windowed builds)."""
    try:
        if sys.stdout is not None:
            print(message, flush=True)
    except (OSError, AttributeError, ValueError):
        pass
    _append_log(message)


def _show_error(message: str) -> None:
    _log("error: " + message)
    if os.name == "nt" and getattr(sys, "frozen", False) and os.environ.get("STREAMKIT_DESKTOP_NO_DIALOG") != "1":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, "StreamKit", 0x10)
        except Exception:
            pass


def open_browser(url: str) -> None:
    """Open the dashboard URL in the default browser. Never raises."""
    try:
        webbrowser.open(url, new=2)
    except Exception as exc:  # pragma: no cover - depends on desktop environment
        _log(f"could not open the browser automatically ({exc}). Open {url} manually.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="StreamKit",
        description="Start the local StreamKit dashboard and open it in your browser",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="preferred local port (default: 8765; the next free port is used when busy)",
    )
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if not WEB_DIR.is_dir():
        _show_error(f"dashboard assets not found at {WEB_DIR}")
        return 1
    server = None
    last_error: Optional[BaseException] = None
    for port in candidate_ports(args.port):
        try:
            server = create_server(HOST, port, auto_monitor=True)
            break
        except (OSError, OverflowError, ValueError) as exc:
            last_error = exc
    if server is None:
        _show_error(f"cannot start the local dashboard: {last_error}")
        return 2
    host, port = server.server_address[:2]
    url = f"http://{host}:{port}/"
    _announce(f"StreamKit dashboard: {url}")
    _announce("Keep StreamKit open while you use the dashboard. Close this window or press Ctrl+C to stop.")
    if not args.no_browser and os.environ.get("STREAMKIT_NO_BROWSER") != "1":
        timer = threading.Timer(0.35, open_browser, args=(url,))
        timer.daemon = True
        timer.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        _log(traceback.format_exc())
        _show_error(f"StreamKit stopped with an error: {exc}")
        return 1
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
