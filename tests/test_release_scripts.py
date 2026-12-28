"""Unit tests for the release tooling scripts in scripts/release."""

import importlib.util
import os
import plistlib
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "scripts" / "release"


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, RELEASE_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


make_portable = load_module("make_portable")
make_desktop_archive = load_module("make_desktop_archive")
smoke_test = load_module("smoke_test")
release_meta = load_module("release_meta")

EXPECTED_MEMBERS = {"README.md", "LICENSE", "CHANGELOG.md", "RELEASE_NOTES.md"}
DESKTOP_MEMBERS = EXPECTED_MEMBERS | {"DESKTOP_GUIDE.md"}


class MakePortableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        (self.root / "docs" / "releases").mkdir(parents=True)
        for name in ("README.md", "LICENSE", "CHANGELOG.md"):
            (self.root / name).write_text(name, encoding="utf-8")
        (self.root / "docs" / "releases" / "v1.2.3.md").write_text("notes", encoding="utf-8")
        self.binary = Path(self.tmp.name) / "streamkit-bin"
        self.binary.write_bytes(b"fake-binary")
        patcher = mock.patch.object(make_portable, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_linux_archive_is_tar_gz_with_expected_members(self):
        out = Path(self.tmp.name) / "dist"
        archive = make_portable.build_archive(self.binary, "v1.2.3", "linux-x64", out)
        self.assertEqual(archive.name, "streamkit-v1.2.3-linux-x64-portable.tar.gz")
        with tarfile.open(archive) as tf:
            members = {m.name: m for m in tf.getmembers()}
        self.assertEqual(set(members), EXPECTED_MEMBERS | {"streamkit"})
        self.assertEqual(members["streamkit"].mode & 0o777, 0o755)

    def test_windows_archive_is_zip_with_exe_name(self):
        out = Path(self.tmp.name) / "dist"
        archive = make_portable.build_archive(self.binary, "v1.2.3", "windows-x64", out)
        self.assertEqual(archive.name, "streamkit-v1.2.3-windows-x64-portable.zip")
        with zipfile.ZipFile(archive) as zf:
            self.assertEqual(set(zf.namelist()), EXPECTED_MEMBERS | {"streamkit.exe"})

    def test_missing_binary_raises(self):
        with self.assertRaises(FileNotFoundError):
            make_portable.build_archive(Path(self.tmp.name) / "nope", "v1.2.3", "linux-x64", Path(self.tmp.name))

    def test_missing_release_notes_raises(self):
        with self.assertRaises(FileNotFoundError):
            make_portable.build_archive(self.binary, "v9.9.9", "linux-x64", Path(self.tmp.name))


class MakeDesktopArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        (self.root / "docs" / "releases").mkdir(parents=True)
        (self.root / "streamkit" / "web").mkdir(parents=True)
        for name in ("README.md", "LICENSE", "CHANGELOG.md"):
            (self.root / name).write_text(name, encoding="utf-8")
        (self.root / "docs" / "releases" / "v1.2.3.md").write_text("notes", encoding="utf-8")
        (self.root / "docs" / "releases" / "v0.2.0-alpha.md").write_text("notes", encoding="utf-8")
        (self.root / "docs" / "DESKTOP_GUIDE.md").write_text("desktop guide", encoding="utf-8")
        self.logo = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
        (self.root / "streamkit" / "web" / "streamkit-logo.svg").write_bytes(self.logo)
        self.binary = Path(self.tmp.name) / "StreamKit-bin"
        self.binary.write_bytes(b"fake-desktop-binary")
        patcher = mock.patch.object(make_desktop_archive, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_windows_desktop_archive_contains_desktop_exe_and_docs(self):
        out = Path(self.tmp.name) / "dist"
        archive = make_desktop_archive.build_desktop_archive(self.binary, "v1.2.3", "windows-x64", out)
        self.assertEqual(archive.name, "streamkit-v1.2.3-windows-x64-desktop.zip")
        with zipfile.ZipFile(archive) as zf:
            self.assertEqual(set(zf.namelist()), DESKTOP_MEMBERS | {"StreamKit.exe"})
            self.assertEqual(zf.read("StreamKit.exe"), b"fake-desktop-binary")

    def test_linux_desktop_archive_contains_launchers_and_desktop_entry(self):
        out = Path(self.tmp.name) / "dist"
        archive = make_desktop_archive.build_desktop_archive(self.binary, "v1.2.3", "linux-x64", out)
        self.assertEqual(archive.name, "streamkit-v1.2.3-linux-x64-desktop.tar.gz")
        with tarfile.open(archive) as tf:
            members = {m.name: m for m in tf.getmembers()}
            entry = tf.extractfile("StreamKit.desktop").read().decode("utf-8")
            self.assertEqual(tf.extractfile("streamkit.svg").read(), self.logo)
        self.assertEqual(set(members), DESKTOP_MEMBERS | {"StreamKit", "StreamKit.desktop", "streamkit.svg"})
        self.assertEqual(members["StreamKit"].mode & 0o777, 0o755)
        self.assertEqual(members["StreamKit.desktop"].mode & 0o777, 0o755)
        self.assertIn("Name=StreamKit", entry)
        self.assertIn("exec ./StreamKit", entry)

    def test_macos_desktop_archive_is_app_bundle_with_optional_icon(self):
        out = Path(self.tmp.name) / "dist"
        icon = Path(self.tmp.name) / "StreamKit.icns"
        icon.write_bytes(b"fake-icns")
        archive = make_desktop_archive.build_desktop_archive(
            self.binary, "v0.2.0-alpha", "macos-arm64", out, icon=icon
        )
        self.assertEqual(archive.name, "streamkit-v0.2.0-alpha-macos-arm64-desktop.zip")
        with zipfile.ZipFile(archive) as zf:
            names = set(zf.namelist())
            info = plistlib.loads(zf.read("StreamKit.app/Contents/Info.plist"))
            self.assertEqual(zf.read("StreamKit.app/Contents/MacOS/StreamKit"), b"fake-desktop-binary")
            self.assertEqual(zf.read("StreamKit.app/Contents/Resources/streamkit.svg"), self.logo)
            self.assertEqual(zf.read("StreamKit.app/Contents/Resources/StreamKit.icns"), b"fake-icns")
            self.assertTrue(DESKTOP_MEMBERS.issubset(names))
        self.assertIn("StreamKit.app/Contents/MacOS/StreamKit", names)
        self.assertEqual(info["CFBundleExecutable"], "StreamKit")
        self.assertEqual(info["CFBundleShortVersionString"], "0.2.0")
        self.assertEqual(info["CFBundleIconFile"], "StreamKit")

    def test_missing_desktop_binary_raises(self):
        with self.assertRaises(FileNotFoundError):
            make_desktop_archive.build_desktop_archive(
                Path(self.tmp.name) / "nope", "v1.2.3", "windows-x64", Path(self.tmp.name)
            )

    def test_missing_desktop_notes_raises(self):
        with self.assertRaises(FileNotFoundError):
            make_desktop_archive.build_desktop_archive(self.binary, "v9.9.9", "windows-x64", Path(self.tmp.name))


class SmokeTestTests(unittest.TestCase):
    def test_package_version_reads_init_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "streamkit").mkdir()
            (root / "streamkit" / "__init__.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")
            with mock.patch.object(smoke_test, "ROOT", root):
                self.assertEqual(smoke_test.package_version(), "1.2.3")

    def test_package_version_missing_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "streamkit").mkdir()
            (root / "streamkit" / "__init__.py").write_text("# no version\n", encoding="utf-8")
            with mock.patch.object(smoke_test, "ROOT", root):
                with self.assertRaises(ValueError):
                    smoke_test.package_version()

    def test_clean_env_strips_python_and_secret_vars(self):
        fake = {"PATH": "/evil", "PYTHONPATH": "/evil", "PYTHONHOME": "/evil", "SECRET_TOKEN": "x", "HOME": "/home/test", "LANG": "C.UTF-8"}
        with mock.patch.dict(os.environ, fake, clear=True):
            env = smoke_test.clean_env()
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotIn("PYTHONHOME", env)
        self.assertNotIn("SECRET_TOKEN", env)
        self.assertEqual(env["HOME"], "/home/test")
        self.assertNotEqual(env["PATH"], "/evil")


class ReleaseMetaTests(unittest.TestCase):
    def test_notes_path(self):
        self.assertEqual(release_meta.notes_path("v1.2.3"), release_meta.ROOT / "docs" / "releases" / "v1.2.3.md")

    def test_package_version_from_temp_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "streamkit").mkdir()
            (root / "streamkit" / "__init__.py").write_text("__version__ = '2.0.0rc1'\n", encoding="utf-8")
            self.assertEqual(release_meta.package_version(root), "2.0.0rc1")


if __name__ == "__main__":
    unittest.main()
