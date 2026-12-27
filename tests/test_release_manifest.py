"""Tests for scripts/release/validate_manifest.py."""

import contextlib
import hashlib
import importlib.util
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "scripts" / "release"


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, RELEASE_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


validate_manifest = load_module("validate_manifest")
release_meta = load_module("release_meta")

PLATFORMS = ["windows-x64", "linux-x64", "macos-x64"]


def current_tag():
    version = release_meta.package_version()
    tag = "v" + re.sub(r"a(\d+)$", r"-alpha.\1", re.sub(r"b(\d+)$", r"-beta.\1", re.sub(r"rc(\d+)$", r"-rc.\1", version)))
    for suffix in ("-alpha.0", "-beta.0", "-rc.0"):
        if tag.endswith(suffix):
            tag = tag[: -len(".0")]
            break
    return tag


class ReleaseManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "release-assets"
        self.dir.mkdir()
        self.tag = current_tag()
        self.version = release_meta.package_version()

    def create(self, names, content=b"release-payload"):
        for name in names:
            (self.dir / name).write_bytes(content)

    def expected(self, tag=None, version=None, platforms=None):
        return validate_manifest.expected_manifest(
            tag or self.tag,
            version or self.version,
            platforms or PLATFORMS,
        )

    def test_expected_manifest_uses_normalized_python_version(self):
        names = self.expected()
        self.assertEqual(len(names), 11)
        self.assertIn(f"streamkit-{self.version}-py3-none-any.whl", names)
        self.assertIn(f"streamkit-{self.version}.tar.gz", names)
        self.assertNotIn(f"streamkit-{self.tag}-py3-none-any.whl", names)
        self.assertNotIn(f"streamkit-{self.tag}.tar.gz", names)
        self.assertIn(f"streamkit-{self.tag}-windows-x64.exe", names)
        self.assertIn(f"streamkit-{self.tag}-windows-x64-portable.zip", names)
        self.assertIn(f"streamkit-{self.tag}-windows-x64-desktop.zip", names)
        self.assertIn(f"streamkit-{self.tag}-linux-x64", names)
        self.assertIn(f"streamkit-{self.tag}-linux-x64-portable.tar.gz", names)
        self.assertIn(f"streamkit-{self.tag}-linux-x64-desktop.tar.gz", names)
        self.assertIn(f"streamkit-{self.tag}-macos-x64", names)
        self.assertIn(f"streamkit-{self.tag}-macos-x64-portable.tar.gz", names)
        self.assertIn(f"streamkit-{self.tag}-macos-x64-desktop.zip", names)

    def test_expected_manifest_derives_tag_and_version_for_other_releases(self):
        names = self.expected(tag="v1.2.3-beta.2", version="1.2.3b2", platforms=["windows-arm64"])
        self.assertEqual(
            set(names),
            {
                "streamkit-1.2.3b2-py3-none-any.whl",
                "streamkit-1.2.3b2.tar.gz",
                "streamkit-v1.2.3-beta.2-windows-arm64.exe",
                "streamkit-v1.2.3-beta.2-windows-arm64-portable.zip",
                "streamkit-v1.2.3-beta.2-windows-arm64-desktop.zip",
            },
        )

    def test_valid_manifest_passes_and_writes_complete_checksums(self):
        names = self.expected()
        self.create(names)
        validated = validate_manifest.validate_manifest(self.dir, self.tag, self.version, PLATFORMS)
        self.assertEqual(validated, names)
        target = validate_manifest.write_checksums(self.dir, validated)
        self.assertEqual(target.name, "SHA256SUMS.txt")
        entries = validate_manifest.parse_checksums(target)
        self.assertEqual(sorted(name for _, name in entries), sorted(names))
        self.assertEqual([name for _, name in entries].count("SHA256SUMS.txt"), 0)
        for digest, name in entries:
            expected_digest = hashlib.sha256((self.dir / name).read_bytes()).hexdigest()
            self.assertEqual(digest, expected_digest, name)

    def test_existing_checksum_file_is_ignored_and_replaced(self):
        names = self.expected()
        self.create(names)
        (self.dir / "SHA256SUMS.txt").write_text("stale\n", encoding="utf-8")
        validated = validate_manifest.validate_manifest(self.dir, self.tag, self.version, PLATFORMS)
        validate_manifest.write_checksums(self.dir, validated)
        entries = validate_manifest.parse_checksums(self.dir / "SHA256SUMS.txt")
        self.assertEqual(sorted(name for _, name in entries), sorted(names))

    def test_missing_platform_plus_extra_file_is_rejected(self):
        names = self.expected()
        missing = f"streamkit-{self.tag}-linux-x64-desktop.tar.gz"
        self.create([n for n in names if n != missing])
        (self.dir / "unrelated-extra.txt").write_bytes(b"extra")
        with self.assertRaises(validate_manifest.ManifestError) as ctx:
            validate_manifest.validate_manifest(self.dir, self.tag, self.version, PLATFORMS)
        self.assertEqual(ctx.exception.missing, [missing])
        self.assertEqual(ctx.exception.unexpected, ["unrelated-extra.txt"])
        self.assertFalse((self.dir / "SHA256SUMS.txt").exists())

    def test_wrong_tag_is_rejected(self):
        names = self.expected()
        wrong_tag = f"v0.0.0-{self.tag.split('-', 1)[1]}" if "-" in self.tag else "v0.0.0"
        names = [n.replace(f"-{self.tag}-", f"-{wrong_tag}-") for n in names]
        self.create(names)
        with self.assertRaises(validate_manifest.ManifestError) as ctx:
            validate_manifest.validate_manifest(self.dir, self.tag, self.version, PLATFORMS)
        self.assertEqual(len(ctx.exception.missing), 9)
        self.assertEqual(len(ctx.exception.unexpected), 9)

    def test_empty_expected_file_is_rejected(self):
        names = self.expected()
        self.create(names)
        empty = f"streamkit-{self.tag}-windows-x64-desktop.zip"
        (self.dir / empty).write_bytes(b"")
        with self.assertRaises(validate_manifest.ManifestError) as ctx:
            validate_manifest.validate_manifest(self.dir, self.tag, self.version, PLATFORMS)
        self.assertEqual(ctx.exception.empty, [empty])
        self.assertEqual(ctx.exception.missing, [])

    def test_duplicate_variant_extension_is_rejected(self):
        names = self.expected()
        self.create(names)
        variant = f"streamkit-{self.tag}-windows-x64-portable.tar.gz"
        (self.dir / variant).write_bytes(b"another payload")
        with self.assertRaises(validate_manifest.ManifestError) as ctx:
            validate_manifest.validate_manifest(self.dir, self.tag, self.version, PLATFORMS)
        self.assertEqual(ctx.exception.missing, [])
        self.assertEqual(len(ctx.exception.duplicates), 1)
        self.assertIn(variant, ctx.exception.duplicates[0])
        self.assertEqual(ctx.exception.unexpected, [])

    def test_duplicate_platform_architecture_variant_is_rejected(self):
        names = self.expected()
        self.create(names)
        variant = f"streamkit-{self.tag}-windows-arm64-desktop.zip"
        (self.dir / variant).write_bytes(b"another payload")
        with self.assertRaises(validate_manifest.ManifestError) as ctx:
            validate_manifest.validate_manifest(self.dir, self.tag, self.version, PLATFORMS)
        self.assertEqual(len(ctx.exception.duplicates), 1)
        self.assertIn(variant, ctx.exception.duplicates[0])

    def test_duplicate_platform_input_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_manifest.expected_manifest(
                self.tag, self.version, ["windows-x64", "windows-x64"]
            )

    def test_invalid_platform_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_manifest.expected_manifest(self.tag, self.version, ["solaris-x64"])

    def test_tag_version_mismatch_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_manifest.expected_manifest("v1.2.3", "1.2.3b2", PLATFORMS)

    def test_checksum_writer_refuses_checksum_file_as_payload(self):
        with self.assertRaises(ValueError):
            validate_manifest.write_checksums(self.dir, ["SHA256SUMS.txt"])

    def test_cli_success_and_failure(self):
        names = self.expected()
        self.create(names)
        argv = [self.tag, str(self.dir), "--version", self.version]
        for platform in PLATFORMS:
            argv.extend(["--platform", platform])
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(validate_manifest.main(argv), 0)
        self.assertTrue((self.dir / "SHA256SUMS.txt").is_file())
        self.assertIn("validated 11 release files", stdout.getvalue())

        self.dir2 = Path(self.tmp.name) / "broken"
        self.dir2.mkdir()
        self.create(names[:10])
        bad_argv = [self.tag, str(self.dir2), "--version", self.version]
        for platform in PLATFORMS:
            bad_argv.extend(["--platform", platform])
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(validate_manifest.main(bad_argv), 1)
        self.assertIn("error: release manifest check failed", stderr.getvalue())
        self.assertFalse((self.dir2 / "SHA256SUMS.txt").exists())


if __name__ == "__main__":
    unittest.main()
