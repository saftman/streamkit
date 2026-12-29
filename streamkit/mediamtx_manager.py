"""Install, configure and manage a local MediaMTX relay (stdlib only).

Downloads the official MediaMTX release from GitHub, verifies its SHA-256
checksum before extraction, writes the generated relay configuration and
starts/stops the process with a private PID file. No shell is used and no
configuration is changed outside the chosen data folder.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import signal
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
import tarfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from .netcheck import port_is_free, probe_http_json
from .setup import SetupConfig, write_setup_relay

MEDIAMTX_VERSION = "1.23.0"
MEDIAMTX_RELEASE_BASE = "https://github.com/bluenviron/mediamtx/releases/download"

# Official checksums from checksums.sha256 of v1.23.0 (validated in StreamKit).
MEDIAMTX_CHECKSUMS: Dict[str, str] = {
    "mediamtx_v1.23.0_darwin_amd64.tar.gz": "f40ff91d5ca13bc8e121e34b9f4c9bb77a813fbed42d00df801e195c7b5eb10d",
    "mediamtx_v1.23.0_darwin_arm64.tar.gz": "b1de2d7b13fa7c902c1bbd484f8ac90ff2b53cade58b1b893192aa734914b80a",
    "mediamtx_v1.23.0_linux_amd64.deb": "74b462f614346c5605d79557e5c3ce2a039959681dc4a2906b64b25461d7d433",
    "mediamtx_v1.23.0_linux_amd64.tar.gz": "cd82c51ba450f2a495a54e3a2780c63cfe06fc2686ef453171b71759f1c30bbc",
    "mediamtx_v1.23.0_linux_arm64.deb": "8160d009f29102d0222cb84651dcc67dc544165fd3e4a3512cb06cb53afd9d58",
    "mediamtx_v1.23.0_linux_arm64.tar.gz": "012019f4a4b63f3b6a0fded157ec849b0731e16a650e074ce0111f6769dbb8ef",
    "mediamtx_v1.23.0_linux_armhf.deb": "a79abae7e912832e6d3e3b3a4c1e5051d8e04a8c6c2011be35eaa4649110439d",
    "mediamtx_v1.23.0_linux_armv6.tar.gz": "46e6d17ab07e13557116c609568a67dedea674c17e5581faad1d6fd69b181e79",
    "mediamtx_v1.23.0_linux_armv7.tar.gz": "99cae568e3ea2002e3d08b46d0bba3a055007643ad32eab8d91e4d1c697b4e2b",
    "mediamtx_v1.23.0_windows_amd64.zip": "4bd2a2d5347c9644faa1479aacfb6bd7d376870f4b27a60de829ac8d3c5a1534",
}


class MediaMTXManagerError(RuntimeError):
    """Raised when installing, configuring or managing MediaMTX fails."""


def _platform_key(system: Optional[str] = None, machine: Optional[str] = None) -> str:
    import platform as _platform

    sys_name = (system or _platform.system()).lower()
    arch = (machine or _platform.machine()).lower()
    if sys_name == "windows":
        if arch in ("amd64", "x86_64"):
            return "windows_amd64.zip"
        raise MediaMTXManagerError(f"unsupported Windows architecture for MediaMTX: {arch}")
    if sys_name == "linux":
        if arch in ("x86_64", "amd64"):
            return "linux_amd64.tar.gz"
        if arch in ("aarch64", "arm64"):
            return "linux_arm64.tar.gz"
        if arch in ("armv7l", "armv7"):
            return "linux_armv7.tar.gz"
        if arch in ("armv6l", "armv6"):
            return "linux_armv6.tar.gz"
        raise MediaMTXManagerError(f"unsupported Linux architecture for MediaMTX: {arch}")
    if sys_name == "darwin":
        if arch in ("x86_64", "amd64"):
            return "darwin_amd64.tar.gz"
        if arch in ("arm64", "aarch64"):
            return "darwin_arm64.tar.gz"
        raise MediaMTXManagerError(f"unsupported macOS architecture for MediaMTX: {arch}")
    raise MediaMTXManagerError(f"unsupported operating system for MediaMTX: {sys_name}")


def asset_name(version: str = MEDIAMTX_VERSION, *, system: Optional[str] = None, machine: Optional[str] = None) -> str:
    suffix = _platform_key(system, machine)
    if not isinstance(version, str) or not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", version.strip()):
        raise ValueError("version must be a release number such as 1.23.0")
    return f"mediamtx_v{version.strip().lstrip('v')}_{suffix}"


def release_asset_url(asset: str, version: str = MEDIAMTX_VERSION) -> str:
    return f"{MEDIAMTX_RELEASE_BASE}/v{version.lstrip('v')}/{asset}"


def checksums_url(version: str = MEDIAMTX_VERSION) -> str:
    return f"{MEDIAMTX_RELEASE_BASE}/v{version.lstrip('v')}/checksums.sha256"


def _validate_url(url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        raise MediaMTXManagerError("download URL must not be empty")
    from urllib.parse import urlsplit

    parsed = urlsplit(url.strip())
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise MediaMTXManagerError("download URL must use https with a host")
    if parsed.scheme == "http" and parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise MediaMTXManagerError("insecure http download URL is only allowed for loopback tests")
    if parsed.username or parsed.password:
        raise MediaMTXManagerError("download URL must not embed credentials")
    return url.strip()


def _download(url: str, target: Path, *, timeout: float = 60.0, retries: int = 2) -> Path:
    clean = _validate_url(url)
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 1:
        raise MediaMTXManagerError("retries must be a positive integer")
    target.parent.mkdir(parents=True, exist_ok=True)
    last_error: Optional[BaseException] = None
    for _attempt in range(retries):
        tmp = target.with_suffix(target.suffix + ".part")
        try:
            req = urllib.request.Request(clean, headers={"User-Agent": "StreamKit-MediaMTX/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as response, tmp.open("wb") as handle:
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    handle.write(chunk)
            os.replace(tmp, target)
            return target
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_error = exc
            try:
                tmp.unlink()
            except OSError:
                pass
    if isinstance(last_error, urllib.error.URLError) and isinstance(
        getattr(last_error, "reason", None), ssl.SSLCertVerificationError
    ):
        raise MediaMTXManagerError(
            "TLS certificate verification failed while downloading MediaMTX. The download was refused. "
            "Update the operating system or Python certificate store, or point SSL_CERT_FILE to a CA bundle."
        )
    raise MediaMTXManagerError(f"failed to download {clean}: {last_error}")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_checksums(text: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, name = parts
        name = name.lstrip("*").strip()
        if len(digest) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in digest):
            result[Path(name).name] = digest.lower()
    return result


def _safe_member_name(name: str) -> str:
    if not name or "\x00" in name:
        raise MediaMTXManagerError("archive contains an invalid entry name")
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":" and normalized[0].isalpha()):
        raise MediaMTXManagerError("archive contains an absolute or drive path")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise MediaMTXManagerError("archive contains a parent-directory traversal entry")
    return "/".join(parts)


def _extract_binary(archive: Path, dest_dir: Path, binary_name: str) -> Path:
    """Extract only the MediaMTX executable from a verified archive."""
    target = dest_dir / binary_name
    if archive.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(archive) as zf:
                candidates = []
                for info in zf.infolist():
                    rel = _safe_member_name(info.filename)
                    mode = info.external_attr >> 16
                    if stat.S_ISLNK(mode):
                        raise MediaMTXManagerError("archive contains a symlink entry")
                    if Path(rel).name.lower() == binary_name.lower():
                        candidates.append((info, rel))
                if not candidates:
                    raise MediaMTXManagerError(f"archive does not contain {binary_name}")
                info, rel = candidates[0]
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as dst:
                    while True:
                        chunk = src.read(1024 * 64)
                        if not chunk:
                            break
                        dst.write(chunk)
        except zipfile.BadZipFile as exc:
            raise MediaMTXManagerError(f"invalid ZIP archive: {exc}") from exc
    else:
        try:
            with tarfile.open(archive, "r:gz") as tf:
                candidates = []
                for member in tf.getmembers():
                    rel = _safe_member_name(member.name)
                    if member.issym() or member.islnk():
                        raise MediaMTXManagerError("archive contains a link entry")
                    if member.isfile() and Path(rel).name.lower() == binary_name.lower():
                        candidates.append((member, rel))
                if not candidates:
                    raise MediaMTXManagerError(f"archive does not contain {binary_name}")
                member, _rel = candidates[0]
                extracted = tf.extractfile(member)
                if extracted is None:
                    raise MediaMTXManagerError(f"cannot read {binary_name} from archive")
                target.parent.mkdir(parents=True, exist_ok=True)
                with extracted, target.open("wb") as dst:
                    while True:
                        chunk = extracted.read(1024 * 64)
                        if not chunk:
                            break
                        dst.write(chunk)
        except tarfile.TarError as exc:
            raise MediaMTXManagerError(f"invalid tar archive: {exc}") from exc
    try:
        mode = target.stat().st_mode
        target.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass
    return target


def install_mediamtx(
    directory: Union[str, os.PathLike],
    *,
    version: str = MEDIAMTX_VERSION,
    force: bool = False,
    system: Optional[str] = None,
    machine: Optional[str] = None,
    timeout: float = 60.0,
    retries: int = 2,
    base_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Download, verify and extract MediaMTX into ``directory``.

    The asset hash is compared with the pinned official checksum (or the
    release's checksums.sha256 for another version) before extraction.
    """
    asset = asset_name(version, system=system, machine=machine)
    clean_version = version.strip().lstrip("v")
    binary_name = "mediamtx.exe" if asset.endswith(".zip") else "mediamtx"
    target_dir = Path(directory).expanduser()
    binary_path = target_dir / binary_name
    if target_dir.exists() and not target_dir.is_dir():
        raise MediaMTXManagerError(f"destination is not a directory: {target_dir}")
    if binary_path.exists() and not force:
        raise MediaMTXManagerError(
            f"MediaMTX is already installed at {binary_path} (pass force=True to replace it)"
        )
    target_dir.mkdir(parents=True, exist_ok=True)
    if base_url:
        asset_url = base_url.rstrip("/") + "/" + asset
        sums_url = base_url.rstrip("/") + "/checksums.sha256"
    else:
        asset_url = release_asset_url(asset, clean_version)
        sums_url = checksums_url(clean_version)

    expected = MEDIAMTX_CHECKSUMS.get(asset) if clean_version == MEDIAMTX_VERSION and not base_url else None
    with tempfile.TemporaryDirectory(prefix=".streamkit-mediamtx-", dir=str(target_dir)) as stage_name:
        stage = Path(stage_name)
        archive = _download(asset_url, stage / asset, timeout=timeout, retries=retries)
        if expected is None:
            sums_file = _download(sums_url, stage / "checksums.sha256", timeout=timeout, retries=retries)
            try:
                checksums = _parse_checksums(sums_file.read_text(encoding="utf-8", errors="replace"))
            except OSError as exc:
                raise MediaMTXManagerError(f"cannot read checksums: {exc}") from exc
            expected = checksums.get(asset)
            if not expected:
                raise MediaMTXManagerError(f"checksums.sha256 has no entry for {asset}")
        actual = _sha256_file(archive)
        if not hmac.compare_digest(actual, expected):
            raise MediaMTXManagerError(
                f"SHA-256 mismatch for {asset}: expected {expected}, got {actual}. The download was rejected."
            )
        stage_binary = _extract_binary(archive, stage, binary_name)
        os.replace(stage_binary, binary_path)
    return {
        "installed": True,
        "version": clean_version,
        "asset": asset,
        "binary": str(binary_path),
        "sha256": actual,
        "source": asset_url,
    }


def _windows_process(pid: int, *, stop_token: Optional[str] = None) -> Optional[str]:
    """Check the creation time and image on the very handle used for termination."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    access = 0x1000 | (0x0001 if stop_token else 0)  # QUERY_LIMITED_INFORMATION, TERMINATE
    handle = wintypes.HANDLE(kernel.OpenProcess(access, False, wintypes.DWORD(pid)))
    if not handle:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        size = wintypes.DWORD(32768)
        image = ctypes.create_unicode_buffer(size.value)
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return None
        if not kernel.QueryFullProcessImageNameW(handle, 0, image, ctypes.byref(size)):
            return None
        if times[1].dwHighDateTime or times[1].dwLowDateTime:
            return None
        token = f"{times[0].dwHighDateTime}:{times[0].dwLowDateTime}:{os.path.normcase(image.value)}"
        if stop_token is not None and token == stop_token:
            if not kernel.TerminateProcess(handle, 1):
                raise ctypes.WinError(ctypes.get_last_error())
        return token
    finally:
        kernel.CloseHandle(handle)


def _process_token(pid: int) -> Optional[str]:
    """Pair the executable path with the OS start time to detect PID reuse."""
    if type(pid) is not int or not 1 < pid <= 0x7FFFFFFF or pid == os.getpid():
        return None
    try:
        if os.name == "nt":
            return _windows_process(pid)
        if sys.platform.startswith("linux"):
            proc = Path("/proc") / str(pid)
            fields = (proc / "stat").read_bytes().rsplit(b") ", 1)[1].split()
            # Fields start at state (#3). Field #22 is the process start tick.
            if fields[0] == b"Z":
                return None
            return f"{fields[19].decode()}:{os.readlink(proc / 'exe')}"
        result = subprocess.run(
            ["/bin/ps", "-ww", "-p", str(pid), "-o", "lstart=", "-o", "comm="],
            capture_output=True, text=True, timeout=2, env={"LC_ALL": "C", "TZ": "UTC"},
        )
        return result.stdout.strip() or None
    except (OSError, UnicodeError, IndexError, subprocess.SubprocessError):
        return None


def _read_record(path: Path) -> Dict[str, Any]:
    try:
        if path.is_symlink() or path.stat().st_size > 65536:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and type(data.get("pid")) is int and isinstance(data.get("process_token"), str):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _matches_binary(token: str, binary: str) -> bool:
    if not isinstance(binary, str) or not Path(binary).is_absolute():
        return False
    if Path(binary).name.lower() not in ("mediamtx", "mediamtx.exe"):
        return False
    separator = ":" if os.name == "nt" or sys.platform.startswith("linux") else " "
    return token.endswith(separator + os.path.normcase(binary))


def _managed(data: Dict[str, Any]) -> bool:
    token = data.get("process_token")
    return bool(token and _matches_binary(token, data.get("binary", "")) and token == _process_token(data["pid"]))


def stop_mediamtx(pid_file: Union[str, os.PathLike], *, timeout: float = 5.0) -> Dict[str, Any]:
    """Only stop a recorded instance. Leave unrecognized files untouched."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be positive and finite")
    path = Path(pid_file).expanduser()
    if not path.is_file():
        return {"stopped": False, "reason": "not running"}
    data = _read_record(path)
    if not _managed(data):
        return {"stopped": False, "reason": "cannot verify managed process; not stopping"}
    pid = data["pid"]
    try:
        if os.name == "nt":
            _windows_process(pid, stop_token=data["process_token"])
        elif hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
            fd = os.pidfd_open(pid)
            try:
                if _managed(data):
                    signal.pidfd_send_signal(fd, signal.SIGTERM)
            finally:
                os.close(fd)
        elif _managed(data):
            os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        raise MediaMTXManagerError(f"cannot stop MediaMTX pid {pid}: {exc}") from exc
    deadline = time.monotonic() + timeout
    while _managed(data):
        if time.monotonic() >= deadline:
            raise MediaMTXManagerError(f"MediaMTX pid {pid} did not exit within {timeout}s")
        time.sleep(0.1)
    if _read_record(path) == data:
        path.unlink(missing_ok=True)
    return {"stopped": True, "pid": pid}


def _api_url(host: str, port: int) -> str:
    if host not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("API host must be loopback")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("api_port must be between 1 and 65535")
    address = "[::1]" if host == "::1" else "127.0.0.1"
    return f"http://{address}:{port}/v3/paths/list"


def _api_ready(url: str, timeout: float) -> bool:
    payload = probe_http_json(url, timeout=timeout)
    return isinstance(payload, dict) and isinstance(payload.get("items"), list)


def _log_hint(path: Path) -> str:
    # Relay logs can contain credentials. Only surface recognized diagnostics.
    try:
        with path.open("rb") as handle:
            handle.seek(max(0, handle.seek(0, os.SEEK_END) - 2048))
            tail = handle.read(2048).lower()
        for hint in ("address already in use", "permission denied", "unknown field", "invalid configuration"):
            if hint.encode() in tail:
                return f" ({hint})"
    except OSError:
        pass
    return ""


def start_mediamtx(
    binary: Union[str, os.PathLike],
    config_path: Union[str, os.PathLike],
    *,
    pid_file: Union[str, os.PathLike],
    log_file: Union[str, os.PathLike],
    api_port: int = 9997,
    host: str = "127.0.0.1",
    startup_timeout: float = 8.0,
    command: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Start MediaMTX detached and wait until its local API answers."""
    binary_path = Path(binary).expanduser().resolve()
    config = Path(config_path).expanduser().resolve()
    pid_path = Path(pid_file).expanduser().absolute()
    log_path = Path(log_file).expanduser().resolve()
    if len({binary_path, config, pid_path.resolve(), log_path}) != 4:
        raise MediaMTXManagerError("binary, config, PID and log paths must be distinct")
    api_url = _api_url(host, api_port)
    if not math.isfinite(startup_timeout) or startup_timeout <= 0:
        raise ValueError("startup_timeout must be positive and finite")
    if command is None and not binary_path.is_file():
        raise MediaMTXManagerError(f"MediaMTX binary not found: {binary_path}")
    if not config.is_file():
        raise MediaMTXManagerError(f"MediaMTX config not found: {config}")
    if pid_path.exists() or pid_path.is_symlink():
        if _managed(_read_record(pid_path)):
            raise MediaMTXManagerError("MediaMTX is already running")
        raise MediaMTXManagerError(f"Unverified PID file. Check for an existing relay before moving {pid_path}")
    if not port_is_free(host, api_port):
        raise MediaMTXManagerError(f"Local API port {api_port} is busy")
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = list(command) if command is not None else [str(binary_path), str(config)]
    creationflags = 0
    popen_kwargs: Dict[str, Any] = {}
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        popen_kwargs["creationflags"] = creationflags
    else:
        popen_kwargs["start_new_session"] = True
    try:
        with os.fdopen(os.open(log_path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600), "ab") as log_handle:
            proc = subprocess.Popen(
                cmd,
                cwd=str(config.parent),
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                close_fds=True,
                **popen_kwargs,
            )
    except OSError as exc:
        raise MediaMTXManagerError(f"cannot start MediaMTX: {exc}") from exc
    info = {
        "pid": proc.pid,
        "binary": str(binary_path),
        "config": str(config),
        "api_port": api_port,
        "started_at": time.time(),
        "log_file": str(log_path),
    }
    try:
        deadline = time.monotonic() + startup_timeout
        while time.monotonic() < deadline and proc.poll() is None:
            if _api_ready(api_url, 0.5) and proc.poll() is None:
                token = _process_token(proc.pid)
                if not token or not _matches_binary(token, str(binary_path)):
                    raise MediaMTXManagerError("Cannot verify the relay process identity")
                info["process_token"] = token
                # Exclusive creation prevents concurrent starts from taking ownership.
                fd = os.open(pid_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as handle:
                        json.dump(info, handle, indent=2)
                except BaseException:
                    pid_path.unlink(missing_ok=True)
                    raise
                # Reap the detached child if the parent is a long-lived dashboard.
                threading.Thread(target=proc.wait, daemon=True).start()
                return {**info, "ready": True, "api_url": api_url}
            time.sleep(0.15)
        code = proc.poll()
        detail = f"process exited with code {code}" if code is not None else "local API did not answer"
        raise MediaMTXManagerError(f"MediaMTX did not become ready: {detail}{_log_hint(log_path)}. Log: {log_path}")
    except BaseException:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        raise


def mediamtx_status(
    pid_file: Union[str, os.PathLike],
    *,
    api_port: Optional[int] = None,
    host: str = "127.0.0.1",
    timeout: float = 1.0,
) -> Dict[str, Any]:
    """Report only the recorded process and its own loopback API."""
    path = Path(pid_file).expanduser()
    data = _read_record(path)
    running = _managed(data)
    if api_port is None:
        api_port = data.get("api_port", 9997) if running else 9997
    api_url = _api_url(host, api_port)
    return {
        "running": running,
        "pid": data["pid"] if running else None,
        "api_reachable": running and _api_ready(api_url, timeout),
        "api_url": api_url,
        "pid_file": str(path),
    }


def configure_mediamtx(config: SetupConfig, path: Union[str, os.PathLike], *, force: bool = False) -> Path:
    """Write the generated MediaMTX relay config from a saved setup."""
    return write_setup_relay(config, path, force=force)
