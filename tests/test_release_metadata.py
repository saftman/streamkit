import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("release_meta", ROOT / "scripts" / "release" / "release_meta.py")
release_meta = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(release_meta)


class ReleaseTagTests(unittest.TestCase):
    def test_prerelease_tags_map_to_pep440(self):
        cases = {
            "v0.1.0-alpha": ("0.1.0a0", True),
            "v0.1.0-alpha.2": ("0.1.0a2", True),
            "v0.2.0-beta": ("0.2.0b0", True),
            "v0.5.0-beta.3": ("0.5.0b3", True),
            "v1.0.0-rc.1": ("1.0.0rc1", True),
            "v1.0.0": ("1.0.0", False),
            "v0.1.0": ("0.1.0", False),
        }
        for tag, (version, prerelease) in cases.items():
            with self.subTest(tag=tag):
                self.assertEqual(release_meta.tag_to_version(tag), version)
                self.assertEqual(release_meta.is_prerelease(tag), prerelease)

    def test_invalid_tags_are_rejected(self):
        for tag in ("0.1.0-alpha", "v0.1", "v0.1.0-gamma", "v0.1.0-alpha.x", "v1.2.3.4", "v1.2.3-"):
            with self.subTest(tag=tag):
                with self.assertRaises(ValueError):
                    release_meta.tag_to_version(tag)

    def test_package_version_is_pep440_and_has_release_notes(self):
        version = release_meta.package_version()
        self.assertRegex(version, r"^\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?$")
        tag = "v" + re.sub(r"a(\d+)$", r"-alpha.\1", re.sub(r"b(\d+)$", r"-beta.\1", re.sub(r"rc(\d+)$", r"-rc.\1", version)))
        for suffix in ("-alpha.0", "-beta.0", "-rc.0"):
            if tag.endswith(suffix):
                tag = tag[: -len(".0")]
                break
        self.assertEqual(release_meta.tag_to_version(tag), version)
        self.assertTrue(release_meta.notes_path(tag).is_file(), f"missing release notes for {tag}")

    def test_notes_path_is_under_docs_releases(self):
        self.assertEqual(
            release_meta.notes_path("v0.1.0-alpha").relative_to(ROOT).as_posix(),
            "docs/releases/v0.1.0-alpha.md",
        )


if __name__ == "__main__":
    unittest.main()
