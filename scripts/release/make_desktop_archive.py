"""Create a no-CLI StreamKit desktop archive for a built desktop app.

Usage:
    python scripts/release/make_desktop_archive.py --binary dist-desktop/StreamKit.exe \
        --tag v0.2.0-alpha --platform windows-x64 --out dist

Windows gets a ZIP with StreamKit.exe. Linux gets a .tar.gz with the StreamKit
executable, a desktop entry and the app icon. macOS gets a ZIP with
StreamKit.app. Every archive also includes the README, LICENSE, CHANGELOG,
release notes and the desktop quick-start guide.
"""

from __future__ import annotations

import argparse
import io
import plistlib
import re
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]

_DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=StreamKit
Comment=Local IRL streaming dashboard
Exec=sh -c 'cd "$(dirname "$1")" && exec ./StreamKit' dummy %k
Terminal=false
Categories=AudioVideo;Video;
StartupNotify=false
"""


def _docs(tag: str) -> List[Tuple[Path, str]]:
    notes = ROOT / "docs" / "releases" / f"{tag}.md"
    guide = ROOT / "docs" / "DESKTOP_GUIDE.md"
    for required in (notes, guide, ROOT / "README.md", ROOT / "LICENSE", ROOT / "CHANGELOG.md"):
        if not required.is_file():
            raise FileNotFoundError(f"required release file not found: {required}")
    return [
        (ROOT / "README.md", "README.md"),
        (ROOT / "LICENSE", "LICENSE"),
        (ROOT / "CHANGELOG.md", "CHANGELOG.md"),
        (notes, "RELEASE_NOTES.md"),
        (guide, "DESKTOP_GUIDE.md"),
    ]


def _icon_bytes() -> bytes:
    icon = ROOT / "streamkit" / "web" / "streamkit-logo.svg"
    if not icon.is_file():
        raise FileNotFoundError(f"desktop icon not found: {icon}")
    return icon.read_bytes()


def _zip_write(zf: zipfile.ZipFile, name: str, data: bytes, mode: int = 0o644) -> None:
    info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (mode & 0xFFFF) << 16
    zf.writestr(info, data)


def _tar_write(tf: tarfile.TarFile, name: str, data: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = mode
    info.mtime = 0
    tf.addfile(info, io.BytesIO(data))


def _macos_info(version: str, has_icon: bool) -> bytes:
    info: Dict[str, object] = {
        "CFBundleName": "StreamKit",
        "CFBundleDisplayName": "StreamKit",
        "CFBundleIdentifier": "io.github.saftman.streamkit",
        "CFBundleExecutable": "StreamKit",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": "10.13",
        "NSHighResolutionCapable": True,
    }
    if has_icon:
        info["CFBundleIconFile"] = "StreamKit"
    return plistlib.dumps(info, fmt=plistlib.FMT_XML)


def _macos_version(tag: str) -> str:
    match = re.match(r"^v(\d+\.\d+\.\d+)", tag.strip())
    return match.group(1) if match else tag.strip().lstrip("v")


def build_desktop_archive(
    binary: Path,
    tag: str,
    platform: str,
    out_dir: Path,
    icon: Optional[Path] = None,
) -> Path:
    if not binary.is_file():
        raise FileNotFoundError(f"desktop binary not found: {binary}")
    docs = _docs(tag)
    svg = _icon_bytes()
    stem = f"streamkit-{tag}-{platform}-desktop"
    out_dir.mkdir(parents=True, exist_ok=True)
    if platform.startswith("windows"):
        archive = out_dir / f"{stem}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            _zip_write(zf, "StreamKit.exe", binary.read_bytes(), 0o755)
            for source, name in docs:
                _zip_write(zf, name, source.read_bytes())
        with zipfile.ZipFile(archive) as zf:
            names = set(zf.namelist())
        expected = {"StreamKit.exe", *(name for _, name in docs)}
        missing = expected - names
        if missing:
            raise RuntimeError(f"archive {archive.name} is missing files: {sorted(missing)}")
        return archive
    elif platform.startswith("linux"):
        archive = out_dir / f"{stem}.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            _tar_write(tf, "StreamKit", binary.read_bytes(), 0o755)
            _tar_write(tf, "StreamKit.desktop", _DESKTOP_ENTRY.encode("utf-8"), 0o755)
            _tar_write(tf, "streamkit.svg", svg, 0o644)
            for source, name in docs:
                _tar_write(tf, name, source.read_bytes())
        with tarfile.open(archive) as tf:
            members = {m.name: m for m in tf.getmembers()}
        missing = {"StreamKit", "StreamKit.desktop", "streamkit.svg", *(name for _, name in docs)} - set(members)
        if missing:
            raise RuntimeError(f"archive {archive.name} is missing files: {sorted(missing)}")
        if members["StreamKit"].mode & 0o111 == 0 or members["StreamKit.desktop"].mode & 0o111 == 0:
            raise RuntimeError(f"archive {archive.name} launchers are not executable")
        return archive
    elif platform.startswith("macos"):
        archive = out_dir / f"{stem}.zip"
        icon_data: Optional[bytes] = None
        if icon is not None:
            if not icon.is_file():
                raise FileNotFoundError(f"macOS icon not found: {icon}")
            icon_data = icon.read_bytes()
        app = "StreamKit.app"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for directory in (app, f"{app}/Contents", f"{app}/Contents/MacOS", f"{app}/Contents/Resources"):
                _zip_write(zf, directory + "/", b"", 0o755)
            _zip_write(zf, f"{app}/Contents/MacOS/StreamKit", binary.read_bytes(), 0o755)
            _zip_write(zf, f"{app}/Contents/Info.plist", _macos_info(_macos_version(tag), icon_data is not None))
            _zip_write(zf, f"{app}/Contents/Resources/streamkit.svg", svg)
            if icon_data is not None:
                _zip_write(zf, f"{app}/Contents/Resources/StreamKit.icns", icon_data)
            for source, name in docs:
                _zip_write(zf, name, source.read_bytes())
        with zipfile.ZipFile(archive) as zf:
            names = set(zf.namelist())
        expected = {
            f"{app}/Contents/MacOS/StreamKit",
            f"{app}/Contents/Info.plist",
            f"{app}/Contents/Resources/streamkit.svg",
            *(name for _, name in docs),
        }
        if icon_data is not None:
            expected.add(f"{app}/Contents/Resources/StreamKit.icns")
        missing = expected - names
        if missing:
            raise RuntimeError(f"archive {archive.name} is missing files: {sorted(missing)}")
        return archive
    else:
        raise ValueError(f"unsupported platform: {platform}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build a no-CLI StreamKit desktop archive")
    parser.add_argument("--binary", required=True, help="path to the built desktop app/executable")
    parser.add_argument("--tag", required=True, help="release tag, for example v0.2.0-alpha")
    parser.add_argument("--platform", required=True, help="platform label, for example windows-x64")
    parser.add_argument("--out", default="dist", help="output directory")
    parser.add_argument("--icon", default=None, help="optional .icns icon for the macOS app bundle")
    args = parser.parse_args(argv)
    try:
        archive = build_desktop_archive(
            Path(args.binary),
            args.tag,
            args.platform,
            Path(args.out),
            Path(args.icon) if args.icon else None,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
