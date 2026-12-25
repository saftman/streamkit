"""Create a portable archive for a built streamkit binary.

Usage:
    python scripts/release/make_portable.py --binary dist/streamkit.exe \
        --tag v0.1.0-alpha --platform windows-x64 --out dist

Windows gets a ZIP archive, other platforms get a .tar.gz archive. Each archive
contains the executable, README.md, LICENSE, CHANGELOG.md and RELEASE_NOTES.md.
"""

from __future__ import annotations

import argparse
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parents[2]


def _files(binary: Path, tag: str, platform: str) -> Tuple[str, List[Tuple[Path, str]]]:
    notes = ROOT / "docs" / "releases" / f"{tag}.md"
    if not notes.is_file():
        raise FileNotFoundError(f"release notes not found: {notes}")
    arcname = "streamkit.exe" if platform.startswith("windows") else "streamkit"
    contents = [
        (binary, arcname),
        (ROOT / "README.md", "README.md"),
        (ROOT / "LICENSE", "LICENSE"),
        (ROOT / "CHANGELOG.md", "CHANGELOG.md"),
        (notes, "RELEASE_NOTES.md"),
    ]
    return arcname, contents


def build_archive(binary: Path, tag: str, platform: str, out_dir: Path) -> Path:
    if not binary.is_file():
        raise FileNotFoundError(f"binary not found: {binary}")
    _, contents = _files(binary, tag, platform)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"streamkit-{tag}-{platform}-portable"
    if platform.startswith("windows"):
        archive = out_dir / f"{stem}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for source, name in contents:
                zf.write(source, name)
        with zipfile.ZipFile(archive) as zf:
            names = set(zf.namelist())
    else:
        archive = out_dir / f"{stem}.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            for source, name in contents:
                info = tf.gettarinfo(str(source), arcname=name)
                if name == "streamkit":
                    info.mode = 0o755
                with source.open("rb") as handle:
                    tf.addfile(info, handle)
        with tarfile.open(archive) as tf:
            names = set(tf.getnames())
    expected = {name for _, name in contents}
    missing = expected - names
    if missing:
        raise RuntimeError(f"archive {archive.name} is missing files: {sorted(missing)}")
    return archive


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a portable streamkit archive")
    parser.add_argument("--binary", required=True, help="path to the built executable")
    parser.add_argument("--tag", required=True, help="release tag, for example v0.1.0-alpha")
    parser.add_argument("--platform", required=True, help="platform label, for example windows-x64")
    parser.add_argument("--out", default="dist", help="output directory")
    args = parser.parse_args(argv)
    try:
        archive = build_archive(Path(args.binary), args.tag, args.platform, Path(args.out))
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
