"""Prepare an isolated portable OBS Studio instance on Windows x64.

Uses an official versioned OBS Studio Windows x64 ZIP (or an already
downloaded local ZIP), verifies its SHA-256 checksum before extraction,
extracts safely into an isolated folder with ``portable_mode.txt``, and writes
a disposable StreamKit profile and scene collection (Live, Low bitrate, BRB)
without touching existing OBS settings or storing stream keys/credentials.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import urlsplit

from .obs import brb_scene_collection
from .overlays import render_overlay

OBS_PORTABLE_VERSION = "33.0.3"
OBS_PORTABLE_ZIP_NAME = f"OBS-Studio-{OBS_PORTABLE_VERSION}-Windows-x64.zip"
OBS_PORTABLE_ZIP_URL = (
    f"https://github.com/obsproject/obs-studio/releases/download/"
    f"{OBS_PORTABLE_VERSION}/{OBS_PORTABLE_ZIP_NAME}"
)
OBS_PORTABLE_SHA256 = "18a68c325adbda6f6082d5281021a8d1e35a6432842800618e8690b71925c107"

PORTABLE_PROFILE_NAME = "StreamKit"
PORTABLE_COLLECTION_NAME = "StreamKit"
DEFAULT_DASHBOARD_URL = "http://127.0.0.1:8765"


class PortableObsError(ValueError):
    """Raised when downloading, verifying, extracting, or launching portable OBS fails."""


def _validate_sha256_hex(expected: str) -> str:
    if not isinstance(expected, str):
        raise PortableObsError("expected_sha256 must be a 64-character hex string")
    cleaned = expected.strip().lower()
    if len(cleaned) != 64 or any(ch not in "0123456789abcdef" for ch in cleaned):
        raise PortableObsError("expected_sha256 must be a 64-character hex SHA-256 digest")
    return cleaned


def compute_sha256(path: Union[str, os.PathLike]) -> str:
    """Compute the lowercase hex SHA-256 digest of ``path``."""
    target = Path(path)
    if not target.is_file():
        raise PortableObsError(f"archive does not exist: {target}")
    digest = hashlib.sha256()
    with target.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Union[str, os.PathLike], expected_sha256: str) -> str:
    """Verify ``path`` against ``expected_sha256`` before extraction."""
    expected = _validate_sha256_hex(expected_sha256)
    actual = compute_sha256(path)
    if actual != expected:
        raise PortableObsError(
            f"SHA-256 mismatch for {Path(path).name}: expected {expected[:12]}..., got {actual[:12]}..."
        )
    return actual


def _validate_download_url(url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        raise PortableObsError("download URL must not be empty")
    parsed = urlsplit(url.strip())
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise PortableObsError("download URL must use http or https with a host")
    if parsed.username or parsed.password:
        raise PortableObsError("download URL must not embed credentials")
    if parsed.scheme == "http" and parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise PortableObsError("insecure http download URL is only allowed for loopback tests")
    return url.strip()


def download_archive(
    url: str,
    dest_file: Union[str, os.PathLike],
    *,
    timeout: float = 60.0,
    retries: int = 2,
) -> Path:
    """Download ``url`` to ``dest_file`` with retries and partial-file cleanup."""
    clean_url = _validate_download_url(url)
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 1:
        raise PortableObsError("retries must be a positive integer")
    target = Path(dest_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    last_exc: Optional[Exception] = None

    for _attempt in range(retries):
        tmp_path = target.with_suffix(target.suffix + ".part")
        try:
            request = urllib.request.Request(clean_url, headers={"User-Agent": "StreamKit-PortableOBS/1.0"})
            with urllib.request.urlopen(request, timeout=timeout) as response, tmp_path.open("wb") as handle:
                shutil.copyfileobj(response, handle, length=1024 * 1024)
            os.replace(tmp_path, target)
            return target
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_exc = exc
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
    raise PortableObsError(f"failed to download OBS archive after {retries} attempt(s): {last_exc}")


def _validate_zip_member_name(name: str) -> Path:
    if not name or "\x00" in name:
        raise PortableObsError(f"unsafe archive entry name: {name!r}")
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":" and normalized[0].isalpha()):
        raise PortableObsError(f"archive entry uses an absolute or drive path: {name!r}")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise PortableObsError(f"archive entry traverses parent directories: {name!r}")
    if not parts:
        return Path(".")
    return Path(*parts)


def safe_extract_zip(
    zip_path: Union[str, os.PathLike],
    dest_dir: Union[str, os.PathLike],
    *,
    force: bool = False,
) -> Path:
    """Safely extract ``zip_path`` into an isolated ``dest_dir``.

    Rejects unsafe member paths (absolute, drive-prefixed, ``..`` traversal)
    and symlinks, refuses non-empty ``dest_dir`` unless ``force=True``, and
    stages extraction so partial failures leave ``dest_dir`` clean.
    """
    archive_path = Path(zip_path)
    target = Path(dest_dir).resolve()

    if target.exists():
        if not target.is_dir():
            raise PortableObsError(f"destination exists and is not a directory: {target}")
        if any(target.iterdir()) and not force:
            raise PortableObsError(
                f"destination directory is not empty: {target} (pass --force to replace)"
            )

    try:
        zf_ctx = zipfile.ZipFile(archive_path, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise PortableObsError(f"invalid ZIP archive {archive_path}: {exc}") from exc

    target.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=".streamkit-obs-stage-", dir=str(target.parent)))
    try:
        with zf_ctx as zf:
            members: List[Tuple[zipfile.ZipInfo, Path]] = []
            for info in zf.infolist():
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise PortableObsError(f"archive contains unsupported symlink entry: {info.filename!r}")
                rel = _validate_zip_member_name(info.filename)
                resolved = (stage_dir / rel).resolve()
                if resolved != stage_dir and stage_dir not in resolved.parents:
                    raise PortableObsError(f"archive entry escapes destination: {info.filename!r}")
                members.append((info, rel))

            for info, rel in members:
                out_path = stage_dir / rel
                if info.is_dir() or rel == Path("."):
                    out_path.mkdir(parents=True, exist_ok=True)
                    continue
                out_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, out_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 64)

        if target.exists():
            shutil.rmtree(target)
        os.replace(stage_dir, target)
        return target
    except Exception:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise


def _sanitize_dashboard_url(dashboard_url: str) -> str:
    if not isinstance(dashboard_url, str) or not dashboard_url.strip():
        raise PortableObsError("dashboard_url must not be empty")
    parsed = urlsplit(dashboard_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise PortableObsError("dashboard_url must be a valid http or https URL")
    if parsed.username or parsed.password:
        raise PortableObsError("dashboard_url must not embed credentials")
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise PortableObsError("portable OBS Browser Source only targets a local dashboard URL (127.0.0.1/localhost)")
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")


def build_portable_scene_collection(
    *,
    dashboard_url: str = DEFAULT_DASHBOARD_URL,
    fallback_overlay_path: Optional[Union[str, os.PathLike]] = None,
    live_scene: str = "Live",
    low_bitrate_scene: str = "Low bitrate",
    brb_scene: str = "BRB",
    text_source_id: str = "text_gdiplus_v2",
) -> Dict[str, Any]:
    """Build a portable OBS scene collection reusing ``brb_scene_collection``."""
    base_url = _sanitize_dashboard_url(dashboard_url)
    overlay_url = f"{base_url}/connection-overlay.html"

    # Reuse #162's brb_scene_collection generator for Live + BRB compatibility.
    collection = brb_scene_collection(
        text="Be right back",
        live_scene=live_scene,
        brb_scene=brb_scene,
        text_source_id=text_source_id,
    )

    overlay_source_name = "StreamKit Connection Overlay"
    low_text_name = "Low Bitrate Notice"
    overlay_source = {
        "name": overlay_source_name,
        "id": "browser_source",
        "settings": {
            "url": overlay_url,
            "width": 1920,
            "height": 1080,
            "shutdown": False,
            "restart_when_active": False,
        },
    }
    low_text_source = {
        "name": low_text_name,
        "id": text_source_id,
        "settings": {
            "text": "Low Bitrate",
            "font": {"face": "Arial", "size": 43, "flags": 1},
            "outline": True,
            "outline_size": 2,
            "outline_color": 0,
            "bk_opacity": 0,
        },
    }

    live_overlay_item = {
        "name": overlay_source_name,
        "sourceName": overlay_source_name,
        "visible": True,
        "id": 1,
        "align": 5,  # OBS top left, full canvas
        "pos": {"x": 0.0, "y": 0.0},
        "scale": {"x": 1.0, "y": 1.0},
        "rot": 0.0,
    }
    low_items = [
        {
            "name": low_text_name,
            "sourceName": low_text_name,
            "visible": True,
            "id": 1,
            "align": 8,  # OBS bottom center
            "pos": {"x": 960.0, "y": 999.0},
            "scale": {"x": 1.0, "y": 1.0},
            "rot": 0.0,
        },
    ]

    for source in collection["sources"]:
        if source.get("id") == "scene" and source.get("name") == live_scene:
            source["settings"] = {"id_counter": 2, "items": [live_overlay_item]}

    collection["scene_order"].insert(1, {"name": low_bitrate_scene})
    collection["sources"].extend(
        [
            {
                "name": low_bitrate_scene,
                "id": "scene",
                "settings": {"id_counter": len(low_items) + 1, "items": low_items},
            },
            overlay_source,
            low_text_source,
        ]
    )
    if fallback_overlay_path is not None:
        collection["streamkit_overlay_fallback_html"] = str(fallback_overlay_path)
    return collection


def _write_lf(path: Path, content: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def write_portable_obs_config(
    dest_dir: Union[str, os.PathLike],
    *,
    dashboard_url: str = DEFAULT_DASHBOARD_URL,
    obs_ws_port: int = 4455,
) -> Dict[str, str]:
    """Write ``portable_mode.txt``, a disposable profile, and scenes into ``dest_dir``."""
    target = Path(dest_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    if isinstance(obs_ws_port, bool) or not isinstance(obs_ws_port, int) or not 1 <= obs_ws_port <= 65535:
        raise PortableObsError("obs_ws_port must be an integer between 1 and 65535")

    portable_marker = target / "portable_mode.txt"
    _write_lf(
        portable_marker,
        "StreamKit portable OBS mode marker. Keep this file next to bin/64bit/obs64.exe.\n",
    )

    config_root = target / "config" / "obs-studio"
    profile_dir = config_root / "basic" / "profiles" / PORTABLE_PROFILE_NAME
    scenes_dir = config_root / "basic" / "scenes"
    profile_dir.mkdir(parents=True, exist_ok=True)
    scenes_dir.mkdir(parents=True, exist_ok=True)

    fallback_html_path = config_root / "StreamKit-overlay-fallback.html"
    _write_lf(
        fallback_html_path,
        render_overlay("offline", text="StreamKit Telemetry Offline — waiting for local StreamKit dashboard"),
    )

    global_ini = config_root / "global.ini"
    _write_lf(
        global_ini,
        "\n".join(
            [
                "[Basic]",
                f"Profile={PORTABLE_PROFILE_NAME}",
                f"ProfileDir={PORTABLE_PROFILE_NAME}",
                f"SceneCollection={PORTABLE_COLLECTION_NAME}",
                f"SceneCollectionFile={PORTABLE_COLLECTION_NAME}",
                "",
                "[General]",
                "FirstRun=false",
                "",
                "[OBSWebSocket]",
                "ServerEnabled=false",
                f"ServerPort={obs_ws_port}",
                "AuthRequired=true",
                "",
            ]
        ),
    )

    basic_ini = profile_dir / "basic.ini"
    _write_lf(
        basic_ini,
        "\n".join(
            [
                "[General]",
                f"Name={PORTABLE_PROFILE_NAME}",
                "",
                "[Output]",
                "Mode=Simple",
                "",
                "[Video]",
                "BaseCX=1920",
                "BaseCY=1080",
                "OutputCX=1920",
                "OutputCY=1080",
                "FPSType=0",
                "FPSCommon=60",
                "",
            ]
        ),
    )

    scene_path = scenes_dir / f"{PORTABLE_COLLECTION_NAME}.json"
    collection = build_portable_scene_collection(
        dashboard_url=dashboard_url,
        fallback_overlay_path=fallback_html_path,
    )
    _write_lf(scene_path, json.dumps(collection, indent=2) + "\n")

    return {
        "portable_marker": str(portable_marker),
        "global_ini": str(global_ini),
        "profile_ini": str(basic_ini),
        "scene_collection": str(scene_path),
        "fallback_overlay_html": str(fallback_html_path),
    }


def portable_obs_executable(dest_dir: Union[str, os.PathLike]) -> Path:
    """Return the expected ``obs64.exe`` path inside a portable Windows x64 folder."""
    return Path(dest_dir).resolve() / "bin" / "64bit" / "obs64.exe"


def launch_portable_obs(
    dest_dir: Union[str, os.PathLike],
    *,
    confirm: bool = False,
) -> subprocess.Popen:
    """Intentionally launch portable OBS without starting any broadcast or login."""
    if not confirm:
        raise PortableObsError("launch_portable_obs requires confirm=True as an explicit user action")
    target = Path(dest_dir).resolve()
    marker = target / "portable_mode.txt"
    if not marker.is_file():
        raise PortableObsError(f"missing portable_mode.txt in {target}")
    exe = portable_obs_executable(target)
    if not exe.is_file():
        raise PortableObsError(f"portable OBS executable not found: {exe}")
    return subprocess.Popen(
        [str(exe), "--portable"],
        cwd=str(exe.parent),
    )


def prepare_portable_obs(
    dest_dir: Union[str, os.PathLike],
    *,
    zip_path: Optional[Union[str, os.PathLike]] = None,
    download_url: str = OBS_PORTABLE_ZIP_URL,
    expected_sha256: str = OBS_PORTABLE_SHA256,
    dashboard_url: str = DEFAULT_DASHBOARD_URL,
    force: bool = False,
    retries: int = 2,
    timeout: float = 60.0,
) -> Dict[str, Any]:
    """Verify, safely extract, and configure an isolated portable OBS instance."""
    target = Path(dest_dir).resolve()
    expected = _validate_sha256_hex(expected_sha256)

    if zip_path is not None:
        archive_path = Path(zip_path).resolve()
        actual_sha = verify_sha256(archive_path, expected)
        source_kind = "local_zip"
        safe_extract_zip(archive_path, target, force=force)
    else:
        with tempfile.TemporaryDirectory(prefix="streamkit-obs-dl-") as dl_dir:
            downloaded = Path(dl_dir) / OBS_PORTABLE_ZIP_NAME
            download_archive(download_url, downloaded, timeout=timeout, retries=retries)
            actual_sha = verify_sha256(downloaded, expected)
            source_kind = "official_release"
            safe_extract_zip(downloaded, target, force=force)

    written = write_portable_obs_config(target, dashboard_url=dashboard_url)
    exe = portable_obs_executable(target)
    return {
        "version": OBS_PORTABLE_VERSION,
        "source": source_kind,
        "sha256": actual_sha,
        "dest_dir": str(target),
        "executable": str(exe),
        "executable_present": exe.is_file(),
        "files": written,
        "restore_note": (
            "If you move this portable OBS folder to a new path, keep portable_mode.txt next to "
            "bin/64bit/obs64.exe and verify the StreamKit Connection Overlay browser source still "
            "points to your local StreamKit dashboard URL (or StreamKit-overlay-fallback.html when offline)."
        ),
    }
