"""Validate the exact release artifact manifest and write SHA256SUMS.txt.

Usage:
    python scripts/release/validate_manifest.py v0.3.0-alpha \
        --platform windows-x64 --platform linux-x64 --platform macos-x64 \
        release-assets

Expected filenames are derived from the release tag, the normalized PEP 440
package version and the platform matrix of the build jobs. The validator
rejects missing files, unexpected files, empty files and duplicate variants
before the checksum file is written or any asset is uploaded.

The checksum file lists every expected payload exactly once and excludes
itself. Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_meta  # noqa: E402

CHECKSUM_FILE = "SHA256SUMS.txt"
_PLATFORM_RE = re.compile(r"^(?P<os>windows|linux|macos)-(?P<arch>x64|arm64)$")
_STANDALONE_RE = re.compile(r"^streamkit-v.+-[a-z]+-(?:x64|arm64)$")


def _platform_os(platform: str) -> str:
    match = _PLATFORM_RE.match(platform)
    if not match:
        raise ValueError(
            f"invalid platform {platform!r}; expected windows|linux|macos followed by -x64 or -arm64"
        )
    return match["os"]


def expected_manifest(tag: str, version: str, platforms: Sequence[str]) -> List[str]:
    """Return the exact sorted-independent list of expected release payloads."""
    tag = tag.strip()
    normalized = release_meta.tag_to_version(tag)
    if version != normalized:
        raise ValueError(
            f"package version {version!r} does not match tag {tag!r} (expected {normalized!r})"
        )
    if not platforms:
        raise ValueError("at least one --platform is required")
    seen: Set[str] = set()
    for platform in platforms:
        _platform_os(platform)
        if platform in seen:
            raise ValueError(f"duplicate platform: {platform!r}")
        seen.add(platform)

    names = [
        f"streamkit-{version}-py3-none-any.whl",
        f"streamkit-{version}.tar.gz",
    ]
    for platform in platforms:
        os_name = _platform_os(platform)
        stem = f"streamkit-{tag}-{platform}"
        if os_name == "windows":
            names.append(f"{stem}.exe")
            names.append(f"{stem}-portable.zip")
            names.append(f"{stem}-desktop.zip")
        elif os_name == "linux":
            names.append(stem)
            names.append(f"{stem}-portable.tar.gz")
            names.append(f"{stem}-desktop.tar.gz")
        else:
            names.append(stem)
            names.append(f"{stem}-portable.tar.gz")
            names.append(f"{stem}-desktop.zip")
    return names


def _variant_aliases(name: str) -> Set[str]:
    """Return filenames that would be a duplicate variant of ``name``."""
    aliases: Set[str] = set()
    if name.endswith("-portable.zip"):
        aliases.add(name[: -len(".zip")] + ".tar.gz")
    elif name.endswith("-portable.tar.gz"):
        aliases.add(name[: -len(".tar.gz")] + ".zip")
    elif name.endswith("-desktop.zip"):
        aliases.add(name[: -len(".zip")] + ".tar.gz")
    elif name.endswith("-desktop.tar.gz"):
        aliases.add(name[: -len(".tar.gz")] + ".zip")
    elif name.endswith(".exe"):
        aliases.add(name[: -len(".exe")])
    elif _STANDALONE_RE.match(name):
        aliases.add(name + ".exe")
    for arch, other in (("-x64", "-arm64"), ("-arm64", "-x64")):
        if arch in name:
            aliases.add(name.replace(arch, other, 1))
    return aliases


class ManifestError(ValueError):
    """Raised when the release asset directory does not match the manifest."""

    def __init__(
        self,
        directory: Path,
        missing: Sequence[str],
        empty: Sequence[str],
        unexpected: Sequence[str],
        duplicates: Sequence[str],
    ) -> None:
        self.directory = directory
        self.missing = list(missing)
        self.empty = list(empty)
        self.unexpected = list(unexpected)
        self.duplicates = list(duplicates)
        lines = [f"release manifest check failed for {directory}"]
        if self.missing:
            lines.append("  missing: " + ", ".join(self.missing))
        if self.empty:
            lines.append("  empty: " + ", ".join(self.empty))
        if self.unexpected:
            lines.append("  unexpected: " + ", ".join(self.unexpected))
        if self.duplicates:
            lines.append("  duplicate variants: " + ", ".join(self.duplicates))
        super().__init__("\n".join(lines))


def validate_manifest(
    directory: Path, tag: str, version: str, platforms: Sequence[str]
) -> List[str]:
    """Check that ``directory`` contains exactly the expected release payloads."""
    expected = expected_manifest(tag, version, platforms)
    root = Path(directory)
    if not root.is_dir():
        raise ManifestError(root, ["<directory>"], [], [], [])

    entries: Dict[str, Path] = {}
    for entry in root.iterdir():
        if entry.name == CHECKSUM_FILE and entry.is_file() and not entry.is_symlink():
            continue
        entries[entry.name] = entry

    expected_set = set(expected)
    alias_map: Dict[str, Set[str]] = {}
    for name in expected:
        for alias in _variant_aliases(name):
            if alias not in expected_set:
                alias_map.setdefault(alias, set()).add(name)

    missing: List[str] = []
    empty: List[str] = []
    unexpected: List[str] = []
    duplicates: List[str] = []

    for name in expected:
        entry = entries.get(name)
        if entry is None:
            missing.append(name)
        elif not entry.is_file() or entry.is_symlink():
            unexpected.append(f"{name} (not a regular file)")
        elif entry.stat().st_size == 0:
            empty.append(name)

    for name in sorted(n for n in entries if n not in expected_set):
        if name in alias_map:
            duplicates.append(f"{name} (variant of {', '.join(sorted(alias_map[name]))})")
        else:
            unexpected.append(name)

    if missing or empty or unexpected or duplicates:
        raise ManifestError(root, missing, empty, unexpected, duplicates)
    return expected


def write_checksums(directory: Path, expected: Sequence[str]) -> Path:
    """Write SHA256SUMS.txt for the expected payloads only."""
    if CHECKSUM_FILE in expected:
        raise ValueError(f"checksum file must not include itself: {CHECKSUM_FILE}")
    if len(set(expected)) != len(expected):
        raise ValueError("expected manifest contains duplicate names")
    root = Path(directory)
    lines = []
    for name in sorted(expected):
        digest = hashlib.sha256((root / name).read_bytes()).hexdigest()
        lines.append(f"{digest}  {name}\n")
    target = root / CHECKSUM_FILE
    temporary = root / f".{CHECKSUM_FILE}.tmp"
    temporary.write_bytes("".join(lines).encode("utf-8"))
    temporary.replace(target)
    return target


def parse_checksums(path: Path) -> List[tuple]:
    """Return ``(digest, name)`` pairs from a SHA256SUMS.txt file."""
    entries = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, separator, name = line.partition("  ")
        if not separator or len(digest) != 64:
            raise ValueError(f"invalid checksum line: {line!r}")
        entries.append((digest, name))
    return entries


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate the exact release manifest and generate SHA256SUMS.txt"
    )
    parser.add_argument("tag", help="release tag, for example v0.3.0-alpha")
    parser.add_argument("directory", help="directory with downloaded release assets")
    parser.add_argument(
        "--platform",
        dest="platforms",
        action="append",
        required=True,
        help="platform label from the build matrix, for example windows-x64",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="normalized PEP 440 version; defaults to streamkit.__version__",
    )
    args = parser.parse_args(argv)
    try:
        version = args.version if args.version is not None else release_meta.package_version()
        expected = validate_manifest(Path(args.directory), args.tag, version, args.platforms)
        target = write_checksums(Path(args.directory), expected)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"validated {len(expected)} release files in {args.directory}")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
