"""Release metadata helper for the release workflow.

Maps a git release tag to its PEP 440 package version and checks that the
package version and release notes file match the tag.

Usage:
    python scripts/release/release_meta.py v0.1.0-alpha

Prints ``key=value`` lines for GitHub Actions outputs:
    version=<PEP 440 version>
    prerelease=<true|false>
    notes_file=<repo-relative path>

Exits with code 1 if the tag is invalid, the package version does not match,
or the release notes file is missing.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAG_RE = re.compile(
    r"^v(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<pre>alpha|beta|rc)(?:\.(?P<pre_n>0|[1-9]\d*))?)?$"
)
_PRE_PREFIX = {"alpha": "a", "beta": "b", "rc": "rc"}
_VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)


def tag_to_version(tag: str) -> str:
    """Return the PEP 440 version for a release tag like ``v0.1.0-alpha``."""
    match = TAG_RE.match(tag.strip())
    if not match:
        raise ValueError(
            f"invalid release tag {tag!r}; expected vMAJOR.MINOR.PATCH[-alpha|beta|rc[.N]]"
        )
    base = f"{int(match['major'])}.{int(match['minor'])}.{int(match['patch'])}"
    if match["pre"]:
        number = match["pre_n"] if match["pre_n"] is not None else "0"
        return f"{base}{_PRE_PREFIX[match['pre']]}{number}"
    return base


def is_prerelease(tag: str) -> bool:
    """Return True when the tag has an alpha, beta or rc suffix."""
    tag_to_version(tag)
    match = TAG_RE.match(tag.strip())
    return bool(match and match["pre"])


def notes_path(tag: str) -> Path:
    """Return the release notes file for ``tag``."""
    return ROOT / "docs" / "releases" / f"{tag}.md"


def package_version(root: Path = ROOT) -> str:
    """Read ``__version__`` from ``streamkit/__init__.py`` without importing it."""
    init = root / "streamkit" / "__init__.py"
    match = _VERSION_RE.search(init.read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"__version__ not found in {init}")
    return match.group(1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check release tag, version and notes")
    parser.add_argument("tag", help="release tag, for example v0.1.0-alpha")
    args = parser.parse_args(argv)
    try:
        tag = args.tag.strip()
        version = tag_to_version(tag)
        current = package_version()
        if current != version:
            raise ValueError(
                f"package version {current!r} does not match tag {tag!r} (expected {version!r})"
            )
        notes = notes_path(tag)
        if not notes.is_file():
            raise ValueError(f"release notes file not found: {notes.relative_to(ROOT).as_posix()}")
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"version={version}")
    print(f"prerelease={'true' if is_prerelease(tag) else 'false'}")
    print(f"notes_file={notes.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
