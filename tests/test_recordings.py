import datetime
import errno
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamkit.recordings import (
    format_recordings_plan,
    move_no_overwrite,
    organize_recordings,
    validate_template,
)

ROOT = Path(__file__).resolve().parents[1]
FIXED_DT = datetime.datetime(2026, 3, 5, 14, 30, 5)
FIXED_TS = FIXED_DT.timestamp()


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "streamkit", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def make_file(path: Path, content: bytes = b"video-data", mtime: float = FIXED_TS) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.utime(path, (mtime, mtime))
    return path


class RecordingsOrganizerTests(unittest.TestCase):
    def test_dry_run_is_default_and_changes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "recordings"
            dest = root / "organized"
            first = make_file(source / "Session A.MKV", b"first")
            second = make_file(source / "clip.mp4", b"second")
            notes = make_file(source / "notes.txt", b"notes")
            res = run_cli("recordings", "organize", str(source), "--dest", str(dest), "--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertTrue(data["dry_run"])
            self.assertFalse(data["apply"])
            self.assertFalse(data["aborted"])
            self.assertTrue(data["ok"])
            self.assertFalse(dest.exists())
            self.assertEqual((first.read_bytes(), second.read_bytes(), notes.read_bytes()), (b"first", b"second", b"notes"))
            self.assertEqual(data["summary"], {"total": 2, "planned": 2, "moved": 0, "skipped": 0, "conflicts": 0, "errors": 0})
            by_name = {Path(entry["source"]).name: entry for entry in data["files"]}
            self.assertEqual(set(by_name), {"Session A.MKV", "clip.mp4"})
            self.assertEqual(by_name["Session A.MKV"]["status"], "planned")
            self.assertEqual(by_name["Session A.MKV"]["date_source"], "mtime")
            self.assertEqual(
                Path(by_name["Session A.MKV"]["destination"]).relative_to(dest).as_posix(),
                "2026-03-05/Session A.mkv",
            )
            self.assertEqual(
                Path(by_name["clip.mp4"]["destination"]).relative_to(dest).as_posix(),
                "2026-03-05/clip.mp4",
            )

            human = run_cli("recordings", "organize", str(source), "--dest", str(dest))
            self.assertEqual(human.returncode, 0, human.stderr)
            self.assertIn("Dry run", human.stdout)
            self.assertIn("PLANNED Session A.MKV -> 2026-03-05/Session A.mkv", human.stdout)
            self.assertIn("Summary: 2 planned, 0 moved, 0 skipped, 0 conflicts, 0 errors", human.stdout)
            self.assertFalse(dest.exists())

    def test_apply_moves_files_and_preserves_content_and_mtime(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "recordings"
            dest = root / "organized"
            first = make_file(source / "Session A.MKV", b"first")
            second = make_file(source / "clip.mp4", b"second")
            notes = make_file(source / "notes.txt", b"notes")
            res = run_cli("recordings", "organize", str(source), "--dest", str(dest), "--apply")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("Apply: moving planned files.", res.stdout)
            self.assertIn("MOVED Session A.MKV -> 2026-03-05/Session A.mkv", res.stdout)
            self.assertFalse(first.exists())
            self.assertFalse(second.exists())
            self.assertTrue(notes.exists())
            target = dest / "2026-03-05" / "Session A.mkv"
            self.assertEqual(target.read_bytes(), b"first")
            self.assertAlmostEqual(target.stat().st_mtime, FIXED_TS, places=2)
            self.assertEqual((dest / "2026-03-05" / "clip.mp4").read_bytes(), b"second")

            data = organize_recordings(source, dest, apply=False)
            self.assertEqual(data["summary"]["total"], 0)
            self.assertTrue(data["ok"])

    def test_templates_tokens_sanitization_and_filename_date_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "recordings"
            dest = root / "organized"
            make_file(source / "stream.mkv", mtime=FIXED_TS)
            make_file(source / "2026-03-05_fromname.mp4", mtime=datetime.datetime(2020, 1, 2, 3, 4, 5).timestamp())
            make_file(source / "nodate.flv", mtime=datetime.datetime(2020, 1, 2, 3, 4, 5).timestamp())
            pattern = r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})"
            result = organize_recordings(
                source,
                dest,
                template="{year}/{month}/{day}/{time}_{stem}{ext}",
                date_pattern=pattern,
            )
            by_name = {Path(e["source"]).name: e for e in result["files"]}
            self.assertEqual(
                Path(by_name["stream.mkv"]["destination"]).relative_to(dest).as_posix(),
                "2026/03/05/14-30-05_stream.mkv",
            )
            self.assertEqual(by_name["stream.mkv"]["date_source"], "mtime")
            self.assertEqual(
                Path(by_name["2026-03-05_fromname.mp4"]["destination"]).relative_to(dest).as_posix(),
                "2026/03/05/03-04-05_2026-03-05_fromname.mp4",
            )
            self.assertEqual(by_name["2026-03-05_fromname.mp4"]["date_source"], "filename")
            self.assertEqual(
                Path(by_name["nodate.flv"]["destination"]).relative_to(dest).as_posix(),
                "2020/01/02/03-04-05_nodate.flv",
            )
            self.assertEqual(by_name["nodate.flv"]["date_source"], "mtime")

            # Template literals are sanitized for cross-platform file names and
            # reserved Windows device names are prefixed.
            sanitized = organize_recordings(
                source, root / "other", template="CON/{year}:{stem}{ext}", date_pattern=pattern
            )
            target = Path(sanitized["files"][0]["destination"]).relative_to(root / "other").as_posix()
            self.assertTrue(target.startswith("_CON/"), target)
            self.assertIn("_", Path(target).name)

        with self.assertRaisesRegex(ValueError, "year, month and day"):
            organize_recordings(".", ".", date_pattern=r"(?P<year>\d{4})")
        with self.assertRaisesRegex(ValueError, "invalid date pattern"):
            organize_recordings(".", ".", date_pattern="(")

    def test_planning_error_aborts_apply_without_moving_anything(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "recordings"
            dest = root / "organized"
            good = make_file(source / "good.mkv", b"good")
            bad = make_file(source / "2026-13-40_bad.mkv", b"bad")
            pattern = r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})"
            res = run_cli(
                "recordings", "organize", str(source), "--dest", str(dest),
                "--date-pattern", pattern, "--apply", "--json",
            )
            self.assertEqual(res.returncode, 1, res.stderr)
            data = json.loads(res.stdout)
            self.assertTrue(data["apply"])
            self.assertFalse(data["dry_run"])
            self.assertTrue(data["aborted"])
            self.assertFalse(data["ok"])
            bad_entry = next(e for e in data["files"] if Path(e["source"]).name == bad.name)
            self.assertEqual(bad_entry["status"], "error")
            self.assertEqual(bad_entry["reason"], "invalid date in filename")
            good_entry = next(e for e in data["files"] if Path(e["source"]).name == good.name)
            self.assertEqual(good_entry["status"], "planned")
            self.assertEqual(data["summary"]["moved"], 0)
            self.assertEqual(data["summary"]["errors"], 1)
            self.assertTrue(good.exists())
            self.assertTrue(bad.exists())
            self.assertFalse(dest.exists())

            human = run_cli(
                "recordings", "organize", str(source), "--dest", str(dest),
                "--date-pattern", pattern, "--apply",
            )
            self.assertEqual(human.returncode, 1, human.stderr)
            self.assertIn("Apply aborted", human.stdout)
            self.assertIn("No files were moved", human.stdout)
            self.assertTrue(good.exists())

    def test_collisions_never_overwrite_and_duplicate_plan_targets_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "recordings"
            dest = root / "organized"
            existing = make_file(dest / "2026-03-05" / "clip.mp4", b"existing", mtime=FIXED_TS + 100)
            overwrite = make_file(source / "clip.mp4", b"new")
            move_me = make_file(source / "other.mkv", b"other")
            res = run_cli("recordings", "organize", str(source), "--dest", str(dest), "--apply", "--json")
            self.assertEqual(res.returncode, 1, res.stderr)
            data = json.loads(res.stdout)
            by_name = {Path(e["source"]).name: e for e in data["files"]}
            self.assertEqual(by_name["clip.mp4"]["status"], "conflict")
            self.assertEqual(by_name["clip.mp4"]["reason"], "target exists")
            self.assertEqual(by_name["other.mkv"]["status"], "moved")
            self.assertEqual(existing.read_bytes(), b"existing")
            self.assertTrue(overwrite.exists())
            self.assertFalse(move_me.exists())
            self.assertEqual((dest / "2026-03-05" / "other.mkv").read_bytes(), b"other")
            self.assertEqual(data["summary"]["conflicts"], 1)
            self.assertEqual(data["summary"]["moved"], 1)
            self.assertFalse(data["ok"])

            source2 = root / "dupes"
            dest2 = root / "dupes-out"
            make_file(source2 / "a.mkv", b"a")
            make_file(source2 / "b.mkv", b"b")
            res = run_cli(
                "recordings", "organize", str(source2), "--dest", str(dest2),
                "--template", "{date}/same{ext}", "--apply", "--json",
            )
            self.assertEqual(res.returncode, 1, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["files"][0]["status"], "moved")
            self.assertEqual(data["files"][1]["status"], "conflict")
            self.assertEqual(data["files"][1]["reason"], "duplicate destination in plan")
            self.assertEqual((dest2 / "2026-03-05" / "same.mkv").read_bytes(), b"a")
            self.assertTrue((source2 / "b.mkv").exists())
            self.assertFalse((source2 / "a.mkv").exists())

    def test_same_folder_skip_and_symlink_not_followed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "recordings"
            file = make_file(source / "one.mkv", b"one")
            res = run_cli("recordings", "organize", str(source), "--dest", str(source), "--template", "{stem}{ext}", "--apply", "--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["files"][0]["status"], "skipped")
            self.assertEqual(data["files"][0]["reason"], "same folder")
            self.assertEqual(data["summary"]["skipped"], 1)
            self.assertEqual(data["summary"]["moved"], 0)
            self.assertTrue(data["ok"])
            self.assertEqual(file.read_bytes(), b"one")

            external = make_file(root / "outside.mkv", b"outside")
            link = source / "linked.mkv"
            try:
                link.symlink_to(external)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation is not permitted on this system")
            data = organize_recordings(source, root / "out", apply=True)
            link_entry = next(e for e in data["files"] if Path(e["source"]).name == "linked.mkv")
            self.assertEqual(link_entry["status"], "skipped")
            self.assertEqual(link_entry["reason"], "symlink not followed")
            self.assertTrue(external.exists())
            self.assertEqual(external.read_bytes(), b"outside")
            self.assertTrue(link.is_symlink())

    def test_invalid_arguments_and_templates_exit_two_without_changes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "recordings"
            dest = root / "organized"
            file = make_file(source / "one.mkv", b"one")
            missing = root / "missing"
            for args, expected in (
                (("recordings", "organize", str(missing), "--dest", str(dest)), "not found"),
                (("recordings", "organize", str(file), "--dest", str(dest)), "not a folder"),
            ):
                with self.subTest(args=args):
                    res = run_cli(*args)
                    self.assertEqual(res.returncode, 2)
                    self.assertEqual(res.stdout, "")
                    self.assertIn(expected, res.stderr)
            dest_file = root / "dest-file"
            dest_file.write_bytes(b"x")
            res = run_cli("recordings", "organize", str(source), "--dest", str(dest_file))
            self.assertEqual(res.returncode, 2)
            self.assertIn("not a folder", res.stderr)

            for template in ("", "/abs", "C:/abs", "../escape", "a//b", "{unknown}", "{stem!r}", "{stem:>10}", "{stem"):
                with self.subTest(template=template):
                    res = run_cli("recordings", "organize", str(source), "--dest", str(dest), "--template", template)
                    self.assertEqual(res.returncode, 2)
                    self.assertEqual(res.stdout, "")
                    self.assertIn("error:", res.stderr)
                    with self.assertRaises(ValueError):
                        validate_template(template)
            self.assertEqual(file.read_bytes(), b"one")
            self.assertFalse(dest.exists())

            res = run_cli("recordings", "organize", str(source), "--dest", str(dest), "--date-pattern", "(")
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("invalid date pattern", res.stderr)

    def test_cross_device_move_copy_delete_and_failed_copy_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = make_file(root / "src" / "clip.mkv", b"clip-data")
            dest = root / "dst" / "clip.mkv"
            dest.parent.mkdir(parents=True)
            with mock.patch("streamkit.recordings.os.rename", side_effect=OSError(errno.EXDEV, "cross-device link")):
                move_no_overwrite(source, dest)
            self.assertFalse(source.exists())
            self.assertEqual(dest.read_bytes(), b"clip-data")
            self.assertAlmostEqual(dest.stat().st_mtime, FIXED_TS, places=2)

            source2 = make_file(root / "src2" / "clip2.mkv", b"clip2-data")
            dest2 = root / "dst2" / "clip2.mkv"
            dest2.parent.mkdir(parents=True)
            existing = make_file(dest2, b"keep")
            with mock.patch("streamkit.recordings.os.rename", side_effect=OSError(errno.EXDEV, "cross-device link")):
                with self.assertRaises(FileExistsError):
                    move_no_overwrite(source2, dest2)
            self.assertEqual(existing.read_bytes(), b"keep")
            self.assertTrue(source2.exists())

            source3 = make_file(root / "src3" / "clip3.mkv", b"clip3-data")
            dest3 = root / "dst3" / "clip3.mkv"
            dest3.parent.mkdir(parents=True)
            with mock.patch("streamkit.recordings.os.rename", side_effect=OSError(errno.EXDEV, "cross-device link")):
                with mock.patch("streamkit.recordings.shutil.copyfileobj", side_effect=OSError(errno.ENOSPC, "disk full")):
                    with self.assertRaises(OSError):
                        move_no_overwrite(source3, dest3)
            self.assertTrue(source3.exists())
            self.assertEqual(source3.read_bytes(), b"clip3-data")
            self.assertFalse(dest3.exists())

    def test_format_plan_and_library_result_shape(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "src"
            dest = root / "dst"
            make_file(source / "a.mkv", b"a")
            result = organize_recordings(source, dest)
            text = format_recordings_plan(result)
            self.assertIn("Dry run", text)
            self.assertIn("PLANNED a.mkv -> 2026-03-05/a.mkv", text)
            self.assertEqual(
                set(result),
                {"source", "destination", "template", "date_pattern", "apply", "dry_run", "aborted", "files", "summary", "ok"},
            )


if __name__ == "__main__":
    unittest.main()
