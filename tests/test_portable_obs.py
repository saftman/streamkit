"""Deterministic tests for portable OBS preparation, SHA-256 verification, and safe extraction."""

import hashlib
import http.server
import io
import json
import stat
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from streamkit import cli
from streamkit.portable_obs import (
    OBS_PORTABLE_SHA256,
    OBS_PORTABLE_ZIP_URL,
    PortableObsError,
    build_portable_scene_collection,
    launch_portable_obs,
    prepare_portable_obs,
    safe_extract_zip,
    verify_sha256,
)


def _make_obs_zip(path: Path, entries=None) -> str:
    if entries is None:
        entries = [
            ("bin/64bit/obs64.exe", b"MZ-synthetic-obs-binary"),
            ("data/obs-studio/locale/en-US.ini", b"OK=OK\n"),
        ]
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PortableObsTests(unittest.TestCase):
    def test_pinned_release_constants_are_versioned_windows_x64(self):
        self.assertIn("33.0.3", OBS_PORTABLE_ZIP_URL)
        self.assertTrue(OBS_PORTABLE_ZIP_URL.startswith("https://github.com/obsproject/obs-studio/releases/download/"))
        self.assertTrue(OBS_PORTABLE_ZIP_URL.endswith("Windows-x64.zip"))
        self.assertEqual(len(OBS_PORTABLE_SHA256), 64)

    def test_local_zip_fallback_verifies_sha256_and_prepares_isolated_portable_obs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_path = root / "obs.zip"
            sha = _make_obs_zip(zip_path)
            dest = root / "portable-obs"

            result = prepare_portable_obs(
                dest,
                zip_path=zip_path,
                expected_sha256=sha,
                dashboard_url="http://127.0.0.1:8765",
            )
            self.assertEqual(result["source"], "local_zip")
            self.assertEqual(result["sha256"], sha)
            self.assertTrue(result["executable_present"])
            self.assertTrue((dest / "portable_mode.txt").is_file())
            self.assertTrue((dest / "bin" / "64bit" / "obs64.exe").is_file())

            global_ini = (dest / "config" / "obs-studio" / "global.ini").read_text(encoding="utf-8")
            self.assertIn("Profile=StreamKit", global_ini)
            self.assertIn("ServerEnabled=false", global_ini)
            self.assertIn("AuthRequired=true", global_ini)

            scene_file = dest / "config" / "obs-studio" / "basic" / "scenes" / "StreamKit.json"
            collection = json.loads(scene_file.read_text(encoding="utf-8"))
            scene_names = [s["name"] for s in collection["scene_order"]]
            self.assertEqual(scene_names, ["Live", "Low bitrate", "BRB"])
            sources = {source["name"]: source["settings"] for source in collection["sources"]}
            browser = sources["StreamKit Connection Overlay"]
            self.assertEqual((browser["width"], browser["height"]), (1920, 1080))
            self.assertEqual(sources["Live"]["items"][0]["pos"], {"x": 0.0, "y": 0.0})
            notice, = sources["Low bitrate"]["items"]
            self.assertEqual(notice["align"], 8)
            self.assertEqual(notice["pos"], {"x": 960.0, "y": 999.0})
            self.assertEqual(sources[notice["name"]]["text"], "Low Bitrate")
            self.assertEqual(sources[notice["name"]]["bk_opacity"], 0)
            serialized = json.dumps(collection)
            self.assertIn("http://127.0.0.1:8765/connection-overlay.html", serialized)
            self.assertTrue(Path(result["files"]["fallback_overlay_html"]).is_file())
            self.assertNotIn("twitch", serialized.lower())

    def test_bad_checksum_and_failed_download_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_path = root / "obs.zip"
            sha = _make_obs_zip(zip_path)
            bad_sha = ("0" if sha[0] != "0" else "1") + sha[1:]
            dest = root / "dest"

            with self.assertRaises(PortableObsError):
                verify_sha256(zip_path, bad_sha)
            with self.assertRaises(PortableObsError):
                prepare_portable_obs(dest, zip_path=zip_path, expected_sha256=bad_sha)
            self.assertFalse(dest.exists())

            zip_bytes = zip_path.read_bytes()
            attempts = {"count": 0}

            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    attempts["count"] += 1
                    if attempts["count"] == 1:
                        self.send_response(503)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(zip_bytes)))
                    self.end_headers()
                    self.wfile.write(zip_bytes)

                def log_message(self, format, *args):
                    pass

            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{srv.server_address[1]}/obs.zip"
                with self.assertRaises(PortableObsError):
                    prepare_portable_obs(root / "fail-once", download_url=url, expected_sha256=sha, retries=1)
                self.assertFalse((root / "fail-once").exists())

                attempts["count"] = 0
                ok = prepare_portable_obs(root / "retry-ok", download_url=url, expected_sha256=sha, retries=2)
                self.assertEqual(ok["source"], "official_release")
                self.assertEqual(attempts["count"], 2)
                self.assertTrue((root / "retry-ok" / "portable_mode.txt").is_file())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_safe_extract_rejects_traversal_absolute_symlinks_and_nonempty_dest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            traversal_zip = root / "traversal.zip"
            _make_obs_zip(traversal_zip, [("../escape.txt", b"bad")])
            with self.assertRaises(PortableObsError):
                safe_extract_zip(traversal_zip, root / "out1")

            drive_zip = root / "drive.zip"
            _make_obs_zip(drive_zip, [("C:\\evil.txt", b"bad")])
            with self.assertRaises(PortableObsError):
                safe_extract_zip(drive_zip, root / "out2")

            symlink_zip = root / "symlink.zip"
            with zipfile.ZipFile(symlink_zip, "w") as zf:
                info = zipfile.ZipInfo("link.txt")
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(info, b"/etc/passwd")
            with self.assertRaises(PortableObsError):
                safe_extract_zip(symlink_zip, root / "out3")

            good_zip = root / "good.zip"
            _make_obs_zip(good_zip)
            existing = root / "existing"
            existing.mkdir()
            (existing / "keep.txt").write_text("user-file", encoding="utf-8")
            with self.assertRaises(PortableObsError):
                safe_extract_zip(good_zip, existing, force=False)
            self.assertEqual((existing / "keep.txt").read_text(encoding="utf-8"), "user-file")

            safe_extract_zip(good_zip, existing, force=True)
            self.assertTrue((existing / "bin" / "64bit" / "obs64.exe").is_file())

    def test_launch_requires_confirmation_and_cli_runs_without_auto_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_path = root / "obs.zip"
            sha = _make_obs_zip(zip_path)
            dest = root / "obs-portable"

            stdout = io.StringIO()
            with mock.patch("sys.stdout", stdout):
                code = cli.main(
                    [
                        "setup",
                        "portable-obs",
                        "--dest",
                        str(dest),
                        "--zip-path",
                        str(zip_path),
                        "--sha256",
                        sha,
                    ]
                )
            self.assertEqual(code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertNotIn("launched_pid", payload)

            with self.assertRaises(PortableObsError):
                launch_portable_obs(dest, confirm=False)

            with mock.patch("streamkit.portable_obs.subprocess.Popen") as popen_mock:
                popen_mock.return_value = mock.MagicMock(pid=4242)
                proc = launch_portable_obs(dest, confirm=True)
                self.assertEqual(proc.pid, 4242)
                args, kwargs = popen_mock.call_args
                self.assertEqual(args[0][1:], ["--portable"])
                self.assertTrue(args[0][0].endswith("obs64.exe"))
                self.assertEqual(Path(kwargs["cwd"]).resolve(), (dest / "bin" / "64bit").resolve())

    def test_scene_collection_rejects_remote_non_loopback_dashboard_url(self):
        with self.assertRaises(PortableObsError):
            build_portable_scene_collection(dashboard_url="https://remote.example.com:8765")


if __name__ == "__main__":
    unittest.main()
