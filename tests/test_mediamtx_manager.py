"""Tests for managed MediaMTX install, config and process control."""

import functools
import hashlib
import http.server
import io
import json
import os
import stat
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from streamkit import mediamtx_manager as manager
from streamkit.setup import SetupConfig


def free_port():
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class ArchiveServer:
    """Serve a temporary folder over loopback HTTP for download tests."""

    def __init__(self, root: Path):
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def write_checksums(path: Path, asset: str, digest: str):
    path.write_text(f"{digest} *{asset}\n", encoding="utf-8")


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.serve_dir = self.root / "serve"
        self.serve_dir.mkdir()
        self.web = ArchiveServer(self.serve_dir)
        self.addCleanup(self.web.close)

    def _make_tar(self, asset: str, members: dict):
        path = self.serve_dir / asset
        with tarfile.open(path, "w:gz") as tf:
            for name, data in members.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755
                tf.addfile(info, io.BytesIO(data))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        write_checksums(self.serve_dir / "checksums.sha256", asset, digest)
        return digest

    def _make_zip(self, asset: str, members: dict):
        path = self.serve_dir / asset
        with zipfile.ZipFile(path, "w") as zf:
            for name, data in members.items():
                zf.writestr(name, data)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        write_checksums(self.serve_dir / "checksums.sha256", asset, digest)
        return digest

    def test_asset_name_by_platform(self):
        self.assertEqual(manager.asset_name("1.23.0", system="Windows", machine="AMD64"), "mediamtx_v1.23.0_windows_amd64.zip")
        self.assertEqual(manager.asset_name("v1.23.0", system="Linux", machine="x86_64"), "mediamtx_v1.23.0_linux_amd64.tar.gz")
        self.assertEqual(manager.asset_name("1.23.0", system="Darwin", machine="arm64"), "mediamtx_v1.23.0_darwin_arm64.tar.gz")
        with self.assertRaises(manager.MediaMTXManagerError):
            manager.asset_name("1.23.0", system="Plan9", machine="x86_64")
        with self.assertRaises(ValueError):
            manager.asset_name("", system="Linux", machine="x86_64")

    def test_install_tar_verifies_checksum_and_extracts_binary(self):
        asset = "mediamtx_v1.23.0_linux_amd64.tar.gz"
        digest = self._make_tar(
            asset,
            {
                "mediamtx_v1.23.0_linux_amd64/mediamtx": b"fake-mediamtx-binary",
                "mediamtx_v1.23.0_linux_amd64/mediamtx.yml": b"logLevel: info\n",
            },
        )
        dest = self.root / "install"
        result = manager.install_mediamtx(dest, system="Linux", machine="x86_64", base_url=self.web.base_url, retries=1)
        binary = dest / "mediamtx"
        self.assertTrue(binary.is_file())
        self.assertEqual(binary.read_bytes(), b"fake-mediamtx-binary")
        self.assertEqual(result["sha256"], digest)
        self.assertEqual(result["asset"], asset)
        self.assertTrue(result["installed"])
        self.assertEqual(result["binary"], str(binary))
        if os.name != "nt":
            self.assertTrue(binary.stat().st_mode & stat.S_IXUSR)
        self.assertEqual(sorted(p.name for p in dest.iterdir()), ["mediamtx"])

    def test_install_zip_for_windows_extracts_exe(self):
        asset = "mediamtx_v1.23.0_windows_amd64.zip"
        self._make_zip(asset, {"mediamtx.exe": b"MZ-fake", "mediamtx.yml": b"logLevel: info\n"})
        dest = self.root / "win"
        result = manager.install_mediamtx(dest, system="Windows", machine="AMD64", base_url=self.web.base_url, retries=1)
        self.assertEqual(Path(result["binary"]).name, "mediamtx.exe")
        self.assertEqual((dest / "mediamtx.exe").read_bytes(), b"MZ-fake")

    def test_checksum_mismatch_is_rejected(self):
        asset = "mediamtx_v1.23.0_linux_amd64.tar.gz"
        self._make_tar(asset, {"mediamtx": b"tampered"})
        write_checksums(self.serve_dir / "checksums.sha256", asset, "0" * 64)
        dest = self.root / "badhash"
        with self.assertRaises(manager.MediaMTXManagerError) as ctx:
            manager.install_mediamtx(dest, system="Linux", machine="x86_64", base_url=self.web.base_url, retries=1)
        self.assertIn("SHA-256 mismatch", str(ctx.exception))
        self.assertFalse((dest / "mediamtx").exists())

    def test_traversal_archive_is_rejected(self):
        asset = "mediamtx_v1.23.0_linux_amd64.tar.gz"
        self._make_tar(asset, {"../evil": b"x", "mediamtx": b"ok"})
        dest = self.root / "traversal"
        with self.assertRaises(manager.MediaMTXManagerError):
            manager.install_mediamtx(dest, system="Linux", machine="x86_64", base_url=self.web.base_url, retries=1)
        self.assertFalse((dest / "mediamtx").exists())
        self.assertFalse((dest.parent / "evil").exists())

    def test_existing_install_requires_force(self):
        asset = "mediamtx_v1.23.0_linux_amd64.tar.gz"
        self._make_tar(asset, {"mediamtx": b"first"})
        dest = self.root / "existing"
        manager.install_mediamtx(dest, system="Linux", machine="x86_64", base_url=self.web.base_url, retries=1)
        with self.assertRaises(manager.MediaMTXManagerError):
            manager.install_mediamtx(dest, system="Linux", machine="x86_64", base_url=self.web.base_url, retries=1)

    def test_insecure_non_loopback_http_is_rejected(self):
        with self.assertRaises(manager.MediaMTXManagerError):
            manager.install_mediamtx(
                self.root / "x", system="Linux", machine="x86_64", base_url="http://example.org/files", retries=1
            )

    def test_pinned_assets_cover_supported_platforms(self):
        self.assertEqual(len(manager.MEDIAMTX_CHECKSUMS), 10)
        for digest in manager.MEDIAMTX_CHECKSUMS.values():
            self.assertEqual(len(digest), 64)
        self.assertIn("mediamtx_v1.23.0_windows_amd64.zip", manager.MEDIAMTX_CHECKSUMS)


class ConfigureAndProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_configure_writes_relay_yaml(self):
        config = SetupConfig(advertise_host="192.168.1.20", stream_key="live-key")
        target = self.root / "mediamtx.yml"
        result = manager.configure_mediamtx(config, target)
        self.assertEqual(result, target)
        text = target.read_text(encoding="utf-8")
        self.assertIn("rtmpAddress", text)
        self.assertIn("srtAddress", text)
        self.assertIn("127.0.0.1:9997", text)

    def test_status_without_pid_file(self):
        result = manager.mediamtx_status(self.root / "missing.pid", api_port=free_port())
        self.assertFalse(result["running"])
        self.assertFalse(result["api_reachable"])
        self.assertIsNone(result["pid"])

    def test_status_with_invalid_pid_file_is_not_running(self):
        pid_file = self.root / "bad.pid"
        pid_file.write_text("{broken", encoding="utf-8")
        result = manager.mediamtx_status(pid_file, api_port=free_port())
        self.assertFalse(result["running"])
        self.assertIsNone(result["pid"])

    @mock.patch.object(manager, "_matches_binary", return_value=True)
    def test_start_and_stop_managed_process(self, _match):
        port = free_port()
        config = self.root / "mediamtx.yml"
        config.write_text("logLevel: info\n", encoding="utf-8")
        script = (
            "import http.server, json, sys\n"
            "class H(http.server.BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        body = json.dumps({'items': [], 'itemCount': 0}).encode()\n"
            "        self.send_response(200)\n"
            "        self.send_header('Content-Type', 'application/json')\n"
            "        self.send_header('Content-Length', str(len(body)))\n"
            "        self.end_headers()\n"
            "        self.wfile.write(body)\n"
            "    def log_message(self, *a):\n"
            "        return\n"
            f"http.server.ThreadingHTTPServer(('127.0.0.1', {port}), H).serve_forever()\n"
        )
        pid_file = self.root / "mediamtx.pid"
        log_file = self.root / "mediamtx.log"
        binary = self.root / "mediamtx"
        result = manager.start_mediamtx(
            binary,
            config,
            pid_file=pid_file,
            log_file=log_file,
            api_port=port,
            startup_timeout=8.0,
            command=[sys.executable, "-c", script],
        )
        self.assertTrue(result["ready"])
        self.assertTrue(pid_file.is_file())
        info = json.loads(pid_file.read_text(encoding="utf-8"))
        self.assertEqual(info["pid"], result["pid"])
        try:
            status = manager.mediamtx_status(pid_file)
            self.assertTrue(status["running"])
            self.assertTrue(status["api_reachable"])
            self.assertIn(f":{port}/", status["api_url"])
            pid_file.write_text(json.dumps({**info, "process_token": "old"}), encoding="utf-8")
            self.assertFalse(manager.stop_mediamtx(pid_file)["stopped"])
            self.assertFalse(manager.mediamtx_status(pid_file)["running"])
            self.assertTrue(pid_file.exists())
            pid_file.write_text(json.dumps(info), encoding="utf-8")
            with self.assertRaises(manager.MediaMTXManagerError):
                manager.start_mediamtx(
                    binary, config, pid_file=pid_file, log_file=log_file, api_port=port,
                    startup_timeout=2.0, command=[sys.executable, "-c", script],
                )
        finally:
            pid_file.write_text(json.dumps(info), encoding="utf-8")
            stopped = manager.stop_mediamtx(pid_file, timeout=5.0)
        self.assertTrue(stopped["stopped"])
        self.assertFalse(pid_file.exists())
        time.sleep(0.2)

    def test_start_reports_early_exit_with_log_tail(self):
        port = free_port()
        config = self.root / "mediamtx.yml"
        config.write_text("logLevel: info\n", encoding="utf-8")
        pid_file = self.root / "exit.pid"
        log_file = self.root / "exit.log"
        with self.assertRaises(manager.MediaMTXManagerError) as ctx:
            manager.start_mediamtx(
                self.root / "mediamtx",
                config,
                pid_file=pid_file,
                log_file=log_file,
                api_port=port,
                startup_timeout=5.0,
                command=[sys.executable, "-c", "import sys; print('address already in use: secret-key'); sys.exit(3)"],
            )
        self.assertIn("did not become ready", str(ctx.exception))
        self.assertIn("address already in use", str(ctx.exception))
        self.assertNotIn("secret-key", str(ctx.exception))
        self.assertFalse(pid_file.exists())

    def test_start_requires_binary_and_config(self):
        with self.assertRaises(manager.MediaMTXManagerError):
            manager.start_mediamtx(
                self.root / "missing-binary",
                self.root / "missing.yml",
                pid_file=self.root / "p.pid",
                log_file=self.root / "p.log",
            )
        config = self.root / "ok.yml"
        config.write_text("x: 1\n", encoding="utf-8")
        with self.assertRaises(manager.MediaMTXManagerError):
            manager.start_mediamtx(
                self.root / "missing-binary",
                config,
                pid_file=self.root / "p.pid",
                log_file=self.root / "p.log",
            )

    def test_protect_files_and_refuse_busy_or_remote_api(self):
        config = self.root / "relay.yml"
        config.write_text("example", encoding="utf-8")
        pid = self.root / "bad.pid"
        pid.write_text("unrelated", encoding="utf-8")
        self.assertFalse(manager.stop_mediamtx(pid)["stopped"])
        self.assertEqual(pid.read_text(encoding="utf-8"), "unrelated")
        with self.assertRaises(ValueError):
            manager.mediamtx_status(pid, host="example.org")
        with self.assertRaises(ValueError):
            manager.install_mediamtx(self.root, version="../../1.0")
        with mock.patch.object(manager, "port_is_free", return_value=False), mock.patch.object(manager.subprocess, "Popen") as spawn:
            with self.assertRaisesRegex(manager.MediaMTXManagerError, "busy"):
                manager.start_mediamtx(sys.executable, config, pid_file=self.root / "new.pid",
                                      log_file=self.root / "relay.log")
            spawn.assert_not_called()
        with mock.patch.object(manager, "probe_http_json", return_value={"service": "other"}):
            self.assertFalse(manager._api_ready("http://127.0.0.1:9997/v3/paths/list", 1))

    def test_stop_refuses_foreign_pid(self):
        pid_file = self.root / "foreign.pid"
        pid_file.write_text(json.dumps({"pid": os.getpid(), "binary": "x"}), encoding="utf-8")
        with mock.patch.object(manager, "_matches_binary", return_value=False):
            result = manager.stop_mediamtx(pid_file)
        self.assertFalse(result["stopped"])
        self.assertIn("not stopping", result["reason"])
        self.assertTrue(pid_file.exists())


if __name__ == "__main__":
    unittest.main()
