"""Smoke-test a built streamkit executable without a Python installation.

Usage:
    python scripts/release/smoke_test.py path/to/streamkit[.exe]

Each check runs from a fresh temporary directory with a minimal environment
(no PYTHONPATH/PYTHONHOME and a system-only PATH), so the executable must work
on its own. The dashboard is started on a free loopback port and checked over
HTTP. Exits non-zero on the first failure.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parents[2]


def package_version() -> str:
    text = (ROOT / "streamkit" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    if not match:
        raise ValueError("__version__ not found in streamkit/__init__.py")
    return match.group(1)


def clean_env() -> Dict[str, str]:
    env: Dict[str, str] = {}
    for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "LANG", "LC_ALL"):
        if key in os.environ:
            env[key] = os.environ[key]
    if os.name == "nt":
        system32 = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")
        env["PATH"] = system32
    else:
        env["PATH"] = "/usr/bin:/bin"
    return env


def run(exe: Path, cwd: Path, args, stdin: Optional[str] = None, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(exe), *args],
        cwd=str(cwd),
        env=clean_env(),
        input=stdin,
        text=True,
        capture_output=True,
        check=False,
        timeout=timeout,
    )


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def check_dashboard(exe: Path, cwd: Path) -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [str(exe), "dashboard", "--host", "127.0.0.1", "--port", str(port),
         "--allowed-host", "dashboard.example"],
        cwd=str(cwd),
        env=clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        body = None
        for _ in range(200):
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(base + "/", timeout=1) as res:
                    body = res.read().decode("utf-8")
                    check(res.status == 200, f"dashboard / returned {res.status}")
                    break
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)
        if body is None:
            detail = proc.stderr.read() if proc.poll() is not None else "process still starting"
            raise AssertionError(f"dashboard did not start: {detail}")
        check("streamkit" in body and "Dashboard" in body, "dashboard HTML is missing expected markers")
        for asset in ("app.js", "styles.css"):
            with urllib.request.urlopen(f"{base}/{asset}", timeout=5) as res:
                check(res.status == 200, f"dashboard asset {asset} returned {res.status}")
                check(len(res.read()) > 500, f"dashboard asset {asset} is empty")
        aliased = urllib.request.Request(base + "/", headers={"Host": "dashboard.example"})
        with urllib.request.urlopen(aliased, timeout=5) as res:
            check(res.status == 200, f"allowed dashboard host returned {res.status}")
        foreign = urllib.request.Request(base + "/", headers={"Host": "unlisted.invalid"})
        try:
            urllib.request.urlopen(foreign, timeout=5).close()
            raise AssertionError("dashboard accepted an unlisted host")
        except urllib.error.HTTPError as exc:
            check(exc.code == 421, f"unlisted dashboard host returned {exc.code}")
            exc.close()
        no_header = urllib.request.Request(f"{base}/api/shutdown", data=b"", method="POST")
        try:
            urllib.request.urlopen(no_header, timeout=5)
            raise AssertionError("shutdown without X-Streamkit-Action header must be rejected")
        except urllib.error.HTTPError as exc:
            check(exc.code == 403, f"shutdown without header returned {exc.code}")
            exc.close()
        shutdown = urllib.request.Request(
            f"{base}/api/shutdown",
            data=b"",
            method="POST",
            headers={"X-Streamkit-Action": "shutdown"},
        )
        with urllib.request.urlopen(shutdown, timeout=5) as res:
            check(res.status == 200, f"shutdown returned {res.status}")
            check(json.loads(res.read()) == {"ok": True}, "unexpected shutdown response")
        proc.wait(timeout=15)
        check(proc.returncode == 0, f"dashboard exited with code {proc.returncode}")
        stderr = proc.stderr.read()
        check("Traceback" not in stderr, f"dashboard printed a traceback: {stderr}")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)


def check_desktop(exe: Path, cwd: Path) -> None:
    """Start the desktop app without a browser and verify it serves the dashboard."""
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = clean_env()
    env["HOME"] = str(cwd)
    env["USERPROFILE"] = str(cwd)
    env["STREAMKIT_NO_BROWSER"] = "1"
    env["STREAMKIT_DESKTOP_NO_DIALOG"] = "1"
    proc = subprocess.Popen(
        [str(exe), "--no-browser", "--port", str(port)],
        cwd=str(cwd),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        body = None
        for _ in range(200):
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(base + "/", timeout=1) as res:
                    body = res.read().decode("utf-8")
                    check(res.status == 200, f"desktop / returned {res.status}")
                    break
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)
        if body is None:
            log_file = cwd / ".streamkit" / "desktop.log"
            detail = log_file.read_text(encoding="utf-8") if log_file.is_file() else "process still starting"
            raise AssertionError(f"desktop app did not start: {detail}")
        check("streamkit" in body and "Dashboard" in body, "desktop HTML is missing expected markers")
        for asset in ("app.js", "styles.css"):
            with urllib.request.urlopen(f"{base}/{asset}", timeout=5) as res:
                check(res.status == 200, f"desktop asset {asset} returned {res.status}")
                check(len(res.read()) > 500, f"desktop asset {asset} is empty")
        with urllib.request.urlopen(f"{base}/api/state", timeout=5) as res:
            state = json.loads(res.read())
            check(res.status == 200 and isinstance(state.get("revision"), int), "desktop /api/state is invalid")
        shutdown = urllib.request.Request(
            f"{base}/api/shutdown",
            data=b"",
            method="POST",
            headers={"X-Streamkit-Action": "shutdown"},
        )
        with urllib.request.urlopen(shutdown, timeout=5) as res:
            check(res.status == 200, f"desktop shutdown returned {res.status}")
            check(json.loads(res.read()) == {"ok": True}, "unexpected desktop shutdown response")
        proc.wait(timeout=15)
        check(proc.returncode == 0, f"desktop app exited with code {proc.returncode}")
        log_file = cwd / ".streamkit" / "desktop.log"
        if log_file.is_file():
            check("Traceback" not in log_file.read_text(encoding="utf-8"), "desktop app logged a traceback")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a built streamkit executable")
    parser.add_argument("binary", help="path to the built streamkit executable or desktop app")
    parser.add_argument("--desktop", action="store_true", help="smoke-test the no-CLI desktop app")
    args = parser.parse_args(argv)
    exe = Path(args.binary).resolve()
    version = package_version()
    check(exe.is_file(), f"binary not found: {exe}")
    with tempfile.TemporaryDirectory(prefix="streamkit-smoke-") as tmpdir:
        cwd = Path(tmpdir)
        if args.desktop:
            check_desktop(exe, cwd)
            print(f"desktop smoke test passed: {exe} (streamkit {version})")
            return 0

        res = run(exe, cwd, ["--version"])
        check(res.returncode == 0, f"--version failed: {res.stderr}")
        check(f"streamkit {version}" in res.stdout, f"unexpected version output: {res.stdout!r}")

        res = run(exe, cwd, ["presets", "1080", "60", "--max-kbps", "7000"])
        check(res.returncode == 0, f"presets failed: {res.stderr}")
        preset = json.loads(res.stdout)
        check(preset["name"] == "1080p60" and len(preset["warnings"]) == 1, f"unexpected preset: {preset}")

        res = run(exe, cwd, ["presets", "1920", "30", "--portrait"])
        check(res.returncode == 0, f"portrait presets failed: {res.stderr}")
        check(json.loads(res.stdout)["name"] == "1080p30-portrait", "portrait preset name mismatch")

        res = run(exe, cwd, ["parse", "srt://gw.example.com:6000?streamid=publish/live&latency=150"])
        check(res.returncode == 0, f"parse failed: {res.stderr}")
        parsed = json.loads(res.stdout)
        check(parsed["port"] == 6000 and parsed["latency_ms"] == 150, f"unexpected parse output: {parsed}")

        res = run(exe, cwd, ["mask", "rtmp://live.example.com/live/topsecretkey"])
        check(res.returncode == 0, f"mask failed: {res.stderr}")
        check("topsecret" not in res.stdout, "mask leaked the stream key")

        res = run(exe, cwd, ["brb", "--text", "Be right back", "--out", "brb.json"])
        check(res.returncode == 0, f"brb failed: {res.stderr}")
        out_file = cwd / "brb.json"
        check(out_file.is_file(), "brb --out did not write a file")
        collection = json.loads(out_file.read_text(encoding="utf-8"))
        check(any(src.get("name") == "BRB" for src in collection["sources"]), "BRB scene missing")

        res = run(exe, cwd, ["watchdog", "--drop-after", "5"], stdin="0 ok\n6 fail\n11 fail\n")
        check(res.returncode == 0 and res.stdout == "show_brb\n", f"unexpected watchdog output: {res.stdout!r}")

        res = run(exe, cwd, ["parse", "not a url"])
        check(res.returncode == 2 and "error:" in res.stderr, "invalid input must exit 2 with error:")

        check_dashboard(exe, cwd)

    print(f"smoke test passed: {exe} (streamkit {version})")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"smoke test failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
