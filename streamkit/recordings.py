"""Organize local recording files into a date-based folder structure.

The organizer is offline and standard-library only. It scans one source
folder (not recursively), renders destination paths from a small template and
moves files only when ``apply=True``. Existing files are never overwritten,
symlinks are never followed, and cross-device moves copy to an exclusive new
file before removing the source.
"""

from __future__ import annotations

import datetime as dt
import errno
import os
import re
import shutil
import string
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VIDEO_EXTENSIONS = (".mkv", ".mp4", ".flv", ".mov", ".ts")
DEFAULT_TEMPLATE = "{date}/{stem}{ext}"
TEMPLATE_TOKENS = ("date", "year", "month", "day", "time", "stem", "ext")
DATE_GROUPS = ("year", "month", "day")

_INVALID_COMPONENT_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_WINDOWS_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def validate_template(template: str) -> List[str]:
    """Validate a destination template and return its path segments.

    Both ``/`` and ``\\`` separate directories. The template must be relative:
    empty segments, ``.``, ``..``, drive prefixes and unknown or formatted
    tokens are rejected before any file is scanned.
    """
    if not isinstance(template, str) or not template.strip():
        raise ValueError("template must not be empty")
    if "\x00" in template:
        raise ValueError("template must not contain NUL characters")
    normalized = template.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ValueError("template must be a relative path")
    segments = normalized.split("/")
    if any(segment == "" for segment in segments):
        raise ValueError("template must not contain empty path segments")
    if any(segment in (".", "..") for segment in segments):
        raise ValueError("template must not contain '.' or '..' path segments")

    formatter = string.Formatter()
    validated: List[str] = []
    for segment in segments:
        try:
            parsed = list(formatter.parse(segment))
        except ValueError as exc:
            raise ValueError(f"invalid template syntax: {exc}") from None
        for _literal, field_name, format_spec, conversion in parsed:
            if field_name is None:
                continue
            if conversion is not None or format_spec:
                raise ValueError("template tokens do not support conversions or format specifications")
            if field_name not in TEMPLATE_TOKENS:
                raise ValueError(f"unknown template token: {{{field_name}}}")
        validated.append(segment)
    return validated


def compile_date_pattern(pattern: Optional[str]) -> Optional[re.Pattern]:
    """Compile an optional filename date pattern with year/month/day groups."""
    if pattern is None:
        return None
    if not isinstance(pattern, str) or not pattern:
        raise ValueError("date pattern must not be empty")
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"invalid date pattern: {exc.msg}") from None
    missing = [name for name in DATE_GROUPS if name not in compiled.groupindex]
    if missing:
        raise ValueError("date pattern must define named groups year, month and day")
    return compiled


def _sanitize_component(component: str) -> str:
    cleaned = _INVALID_COMPONENT_CHARS.sub("_", component)
    cleaned = cleaned.rstrip(" .")
    if not cleaned:
        cleaned = "_"
    if cleaned.split(".", 1)[0].upper() in _RESERVED_WINDOWS_NAMES:
        cleaned = "_" + cleaned
    return cleaned


def _render_segments(validated_segments: List[str], values: Dict[str, str]) -> List[str]:
    rendered = []
    for segment in validated_segments:
        try:
            text = segment.format(**values)
        except (KeyError, ValueError, IndexError) as exc:
            raise ValueError(f"invalid template: {exc}") from None
        rendered.append(_sanitize_component(text))
    return rendered


def _resolve_datetime(
    path: Path, mtime: float, date_pattern: Optional[re.Pattern]
) -> Tuple[Optional[dt.datetime], str, Optional[str]]:
    try:
        modified = dt.datetime.fromtimestamp(mtime)
    except (OverflowError, OSError, ValueError):
        return None, "", "invalid modification time"
    if date_pattern is not None:
        match = date_pattern.search(path.name)
        if match:
            groups = match.groupdict()
            try:
                year = int(groups["year"])
                month = int(groups["month"])
                day = int(groups["day"])
                chosen = modified.replace(year=year, month=month, day=day)
            except (TypeError, ValueError):
                return None, "", "invalid date in filename"
            return chosen, "filename", None
    return modified, "mtime", None


def _scan_source(source: Path) -> Tuple[List[Path], List[Dict[str, Any]]]:
    videos: List[Path] = []
    skipped: List[Dict[str, Any]] = []
    try:
        with os.scandir(source) as iterator:
            entries = sorted(iterator, key=lambda entry: entry.name)
    except OSError as exc:
        raise ValueError(f"cannot read source folder {source}: {exc.strerror or 'read error'}") from None
    for entry in entries:
        path = Path(entry.path)
        if path.suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        try:
            if entry.is_symlink():
                skipped.append(
                    {
                        "source": str(path),
                        "destination": None,
                        "status": "skipped",
                        "reason": "symlink not followed",
                        "date_source": None,
                    }
                )
                continue
            if not entry.is_file(follow_symlinks=False):
                continue
        except OSError as exc:
            skipped.append(
                {
                    "source": str(path),
                    "destination": None,
                    "status": "error",
                    "reason": f"cannot inspect file: {exc.strerror or 'read error'}",
                    "date_source": None,
                }
            )
            continue
        videos.append(path)
    return videos, skipped


def _same_path(first: Path, second: Path) -> bool:
    return os.path.normcase(str(first.resolve())) == os.path.normcase(str(second.resolve()))


def move_no_overwrite(source: Path, destination: Path) -> None:
    """Move ``source`` to ``destination`` without replacing an existing file.

    Uses an atomic rename on the same filesystem. On a cross-device move it
    creates the destination exclusively (``xb``), copies data and metadata,
    and removes the source only after the copy succeeds. A failed copy removes
    the partial destination and leaves the source in place.
    """
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(errno.EEXIST, "destination already exists", str(destination))
    try:
        os.rename(source, destination)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise

    created = False
    try:
        with source.open("rb") as source_handle, destination.open("xb") as destination_handle:
            created = True
            shutil.copyfileobj(source_handle, destination_handle, length=1024 * 1024)
        shutil.copystat(source, destination)
    except BaseException:
        if created:
            try:
                destination.unlink()
            except OSError:
                pass
        raise
    try:
        source.unlink()
    except OSError:
        try:
            destination.unlink()
        except OSError:
            pass
        raise


def _summary(files: List[Dict[str, Any]]) -> Dict[str, int]:
    def count(status: str) -> int:
        return sum(1 for entry in files if entry["status"] == status)

    return {
        "total": len(files),
        "planned": count("planned") + count("moved"),
        "moved": count("moved"),
        "skipped": count("skipped"),
        "conflicts": count("conflict"),
        "errors": count("error"),
    }


def organize_recordings(
    source: os.PathLike | str,
    destination: os.PathLike | str,
    *,
    template: str = DEFAULT_TEMPLATE,
    apply: bool = False,
    date_pattern: Optional[str] = None,
) -> Dict[str, Any]:
    """Plan or move recordings from ``source`` into ``destination``.

    Dry-run is the default. ``apply=True`` moves planned files only when the
    plan has no per-file errors; conflicts and same-folder skips never
    overwrite or delete files. Raises ``ValueError`` for invalid arguments,
    missing source folders or a destination that is not a folder.
    """
    validated_segments = validate_template(template)
    compiled_pattern = compile_date_pattern(date_pattern)
    source_path = Path(source)
    destination_path = Path(destination)
    if not source_path.exists():
        raise ValueError(f"source folder not found: {source_path}")
    if not source_path.is_dir():
        raise ValueError(f"source path is not a folder: {source_path}")
    if destination_path.exists() and not destination_path.is_dir():
        raise ValueError(f"destination path is not a folder: {destination_path}")

    source_resolved = source_path.resolve()
    destination_resolved = destination_path.resolve()
    videos, files = _scan_source(source_resolved)

    planned_keys = set()
    for video in videos:
        source_display = str(video.resolve())
        try:
            file_stat = os.stat(video, follow_symlinks=False)
        except OSError as exc:
            files.append(
                {
                    "source": source_display,
                    "destination": None,
                    "status": "error",
                    "reason": f"cannot read file metadata: {exc.strerror or 'read error'}",
                    "date_source": None,
                }
            )
            continue
        chosen, date_source, date_error = _resolve_datetime(video, file_stat.st_mtime, compiled_pattern)
        if chosen is None:
            files.append(
                {
                    "source": source_display,
                    "destination": None,
                    "status": "error",
                    "reason": date_error or "invalid date",
                    "date_source": None,
                }
            )
            continue
        values = {
            "date": chosen.strftime("%Y-%m-%d"),
            "year": chosen.strftime("%Y"),
            "month": chosen.strftime("%m"),
            "day": chosen.strftime("%d"),
            "time": chosen.strftime("%H-%M-%S"),
            "stem": video.stem,
            "ext": video.suffix.lower(),
        }
        try:
            rendered_segments = _render_segments(validated_segments, values)
        except ValueError as exc:
            files.append(
                {
                    "source": source_display,
                    "destination": None,
                    "status": "error",
                    "reason": str(exc),
                    "date_source": date_source,
                }
            )
            continue
        target = destination_resolved.joinpath(*rendered_segments)
        try:
            target.resolve().relative_to(destination_resolved)
        except (OSError, ValueError):
            files.append(
                {
                    "source": source_display,
                    "destination": str(target),
                    "status": "error",
                    "reason": "destination escapes destination folder",
                    "date_source": date_source,
                }
            )
            continue
        entry = {
            "source": source_display,
            "destination": str(target),
            "status": "planned",
            "reason": None,
            "date_source": date_source,
        }
        if _same_path(video.parent, target.parent):
            entry["status"] = "skipped"
            entry["reason"] = "same folder"
            files.append(entry)
            continue
        target_key = os.path.normcase(str(target.resolve()))
        if target_key in planned_keys:
            entry["status"] = "conflict"
            entry["reason"] = "duplicate destination in plan"
            files.append(entry)
            continue
        if target.exists() or target.is_symlink():
            entry["status"] = "conflict"
            entry["reason"] = "target exists"
            files.append(entry)
            continue
        planned_keys.add(target_key)
        files.append(entry)

    planning_errors = any(entry["status"] == "error" for entry in files)
    aborted = bool(apply and planning_errors)
    if apply and not aborted:
        for entry in files:
            if entry["status"] != "planned":
                continue
            target = Path(entry["destination"])
            video = Path(entry["source"])
            try:
                if target.exists() or target.is_symlink():
                    raise FileExistsError(errno.EEXIST, "destination already exists", str(target))
                target.parent.mkdir(parents=True, exist_ok=True)
                move_no_overwrite(video, target)
            except OSError as exc:
                entry["status"] = "error"
                entry["reason"] = f"move failed: {exc.strerror or exc}"
            else:
                entry["status"] = "moved"

    summary = _summary(files)
    return {
        "source": str(source_resolved),
        "destination": str(destination_resolved),
        "template": template,
        "date_pattern": date_pattern,
        "apply": apply,
        "dry_run": not apply,
        "aborted": aborted,
        "files": files,
        "summary": summary,
        "ok": summary["errors"] == 0 and summary["conflicts"] == 0 and not aborted,
    }


def format_recordings_plan(result: Dict[str, Any]) -> str:
    """Format an organize result as a concise human-readable plan."""
    lines: List[str] = []
    if not result["apply"]:
        lines.append("Dry run: no files changed. Use --apply to move files.")
    elif result["aborted"]:
        lines.append("Apply aborted: the plan has errors, so no files were moved.")
    else:
        lines.append("Apply: moving planned files.")
    lines.append(f"Source: {result['source']}")
    lines.append(f"Destination: {result['destination']}")
    lines.append(f"Template: {result['template']}")
    root = Path(result["destination"])
    labels = {
        "planned": "PLANNED",
        "moved": "MOVED",
        "skipped": "SKIP",
        "conflict": "CONFLICT",
        "error": "ERROR",
    }
    for entry in result["files"]:
        name = Path(entry["source"]).name
        destination = entry.get("destination")
        target_text = ""
        if destination:
            try:
                target_text = str(Path(destination).relative_to(root)).replace("\\", "/")
            except ValueError:
                target_text = destination
        action = labels.get(entry["status"], entry["status"].upper())
        line = f"{action} {name}"
        if target_text:
            line += f" -> {target_text}"
        if entry.get("reason"):
            line += f" ({entry['reason']})"
        lines.append(line)
    summary = result["summary"]
    lines.append(
        "Summary: {planned} planned, {moved} moved, {skipped} skipped, "
        "{conflicts} conflicts, {errors} errors".format(**summary)
    )
    if result["aborted"]:
        lines.append("No files were moved because the plan has errors.")
    return "\n".join(lines)
