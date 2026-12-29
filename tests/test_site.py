"""Tests for the public multi-page StreamKit website and contributor data."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = (
    "index.html",
    "features.html",
    "downloads.html",
    "getting-started.html",
    "docs.html",
    "contributors.html",
    "changelog.html",
    "roadmap.html",
    "faq.html",
    "404.html",
)


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SiteBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.output = Path(cls.tmp.name) / "site"
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_demo_site.py"), str(cls.output)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise AssertionError(result.stderr)
        cls.data = json.loads((ROOT / "site" / "data" / "contributors.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_pages_build_without_placeholders(self):
        for name in PAGES:
            path = self.output / name
            self.assertTrue(path.is_file(), name)
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("{{", text, name)
            self.assertIn('href="assets/css/site.css"', text, name)
            self.assertIn('src="assets/js/site.js"', text, name)
            self.assertIn("<title>", text, name)
            self.assertIn('name="description"', text, name)

    def test_internal_links_and_local_assets_exist(self):
        pattern = re.compile(r'(?:href|src)="([^"#]+)"')
        for name in PAGES:
            text = (self.output / name).read_text(encoding="utf-8")
            for target in pattern.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "data:")):
                    continue
                if target.startswith("demo/"):
                    self.assertTrue((self.output / "demo" / "index.html").is_file(), (name, target))
                    continue
                if target.endswith("/"):
                    continue
                candidate = target.split("?", 1)[0]
                if candidate.startswith("assets/") or candidate.endswith((".html", ".svg", ".png", ".xml", ".txt")):
                    self.assertTrue((self.output / candidate).is_file(), f"{name} -> {target}")

    def test_no_external_script_or_stylesheet_dependencies(self):
        for name in PAGES:
            text = (self.output / name).read_text(encoding="utf-8")
            for match in re.findall(r'<script[^>]+src="(https?://[^"]+)"', text):
                self.fail(f"{name} loads external script: {match}")
            for match in re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="(https?://[^"]+)"', text):
                self.fail(f"{name} loads external stylesheet: {match}")

    def test_contributors_page_uses_real_data_without_bots(self):
        text = (self.output / "contributors.html").read_text(encoding="utf-8")
        embedded = re.search(
            r'<script id="contributors-data" type="application/json">(.*?)</script>',
            text,
            re.DOTALL,
        )
        self.assertIsNotNone(embedded)
        data = json.loads(embedded.group(1))
        self.assertEqual(data["schema_version"], 1)
        expected = {p["login"] for p in self.data["contributors"] if not p["is_bot"]}
        self.assertEqual({p["login"] for p in data["contributors"]}, expected)
        self.assertIn("saftman", expected)
        self.assertTrue(any(p["is_founder"] for p in data["contributors"]))
        self.assertTrue(any(p["is_lead_designer"] for p in data["contributors"]))
        for login in expected:
            self.assertNotIn(login.lower(), {"github-actions", "github-actions[bot]", "dependabot[bot]"})
            self.assertIn(login, text)
        self.assertIn("contributor-card", text)
        self.assertIn("assets/js/contributors.js", text)
        for person in data["contributors"]:
            self.assertNotIn("Freebuff", json.dumps(person))
            self.assertTrue(person["profile_url"].startswith("https://github.com/"))
            self.assertRegex(str(person["merged_prs"]), r"^\d+$")
            self.assertRegex(str(person["contributions"]), r"^\d+$")
        self.assertEqual(data["totals"]["contributors"], len(data["contributors"]))
        self.assertGreaterEqual(data["totals"]["stars"], 0)
        self.assertGreaterEqual(data["totals"]["issues_patched"], 1)

    def test_home_shows_real_stats_and_real_screens(self):
        text = (self.output / "index.html").read_text(encoding="utf-8")
        self.assertIn(str(self.data["totals"]["contributors"]), text)
        self.assertIn(str(self.data["totals"]["merged_prs"]), text)
        self.assertIn("assets/img/dashboard-desktop.png", text)
        self.assertIn("assets/img/dashboard-mobile.png", text)
        for image in ("dashboard-desktop.png", "dashboard-mobile.png", "live-control.png", "obs-control.png", "setup-wizard.png"):
            self.assertTrue((self.output / "assets" / "img" / image).is_file(), image)
        self.assertIn('data-src="demo/"', text)
        self.assertNotIn("unsafe-eval", text)

    def test_honest_feature_limits_are_present(self):
        text = (self.output / "features.html").read_text(encoding="utf-8")
        self.assertIn("Automatic scene switching", text)
        self.assertIn("on the roadmap", text)
        self.assertIn("manual scene switching is available only after an explicit opt-in", text.lower())

    def test_download_page_has_local_checksum_verifier_with_published_hashes(self):
        text = (self.output / "downloads.html").read_text(encoding="utf-8")
        self.assertIn("data-verifier", text)
        self.assertIn('src="assets/js/verify.js"', text)
        self.assertTrue((self.output / "assets" / "js" / "verify.js").is_file())
        embedded = re.search(
            r'<script id="checksums-data" type="application/json">(.*?)</script>',
            text,
            re.DOTALL,
        )
        self.assertIsNotNone(embedded)
        data = json.loads(embedded.group(1))
        source = json.loads((ROOT / "site" / "data" / "checksums.json").read_text(encoding="utf-8"))
        self.assertEqual(data["release"], "v1.0.0")
        self.assertEqual(data["files"], source["files"])
        self.assertEqual(len(data["files"]), 11)
        self.assertEqual(
            data["files"]["streamkit-v1.0.0-windows-x64-desktop.zip"],
            "9fc6521eb187d0c71daf91b1e6e6f65c429ad84e717170f4ae99b9520b8c1de7",
        )
        for digest in data["files"].values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertTrue((self.output / "data" / "checksums.json").is_file())
        self.assertNotIn("verify.js", (self.output / "index.html").read_text(encoding="utf-8"))

    def test_sitemap_and_llms_list_all_pages(self):
        sitemap = (self.output / "sitemap.xml").read_text(encoding="utf-8")
        llms = (self.output / "llms.txt").read_text(encoding="utf-8")
        for page in PAGES:
            if page == "404.html":
                continue
            suffix = "" if page == "index.html" else page
            self.assertIn("https://saftman.github.io/streamkit/" + suffix, sitemap)
            self.assertIn("https://saftman.github.io/streamkit/demo/", sitemap)
        for name in ("features.html", "downloads.html", "contributors.html", "faq.html", "demo/"):
            self.assertIn("https://saftman.github.io/streamkit/" + name, llms)

    def test_pages_and_contributors_workflows_are_wired(self):
        pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        self.assertIn("python3 scripts/build_demo_site.py _site", pages)
        self.assertIn("'docs/screenshots/**'", pages)
        self.assertIn("'docs/assets/architecture.svg'", pages)
        contributors = (ROOT / ".github" / "workflows" / "contributors.yml").read_text(encoding="utf-8")
        self.assertIn("python scripts/update_site_data.py", contributors)
        self.assertIn("site/data/contributors.json", contributors)
        self.assertIn("git add README.md CONTRIBUTORS.md site/data/contributors.json", contributors)

    def test_site_javascript_has_valid_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for name in ("site.js", "contributors.js", "verify.js"):
            result = subprocess.run(
                [node, "--check", str(ROOT / "site" / "assets" / "js" / name)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_site_data_generator_build_payload(self):
        module = _load_script("update_site_data")
        repo = {
            "full_name": "saftman/streamkit",
            "html_url": "https://github.com/saftman/streamkit",
            "stargazers_count": 7,
            "forks_count": 2,
            "open_issues_count": 3,
            "license": {"spdx_id": "MIT"},
        }
        api_contributors = [
            {"login": "saftman", "type": "User", "contributions": 5, "avatar_url": "https://x/a", "html_url": "https://github.com/saftman"},
            {"login": "github-actions[bot]", "type": "Bot", "contributions": 9, "avatar_url": "https://x/b", "html_url": "https://github.com/apps/github-actions"},
            {"login": "helper", "type": "User", "contributions": 2, "avatar_url": "https://x/c", "html_url": "https://github.com/helper"},
        ]
        nodes = [
            {
                "number": 2,
                "title": "Feature",
                "url": "https://github.com/saftman/streamkit/pull/2",
                "mergedAt": "2026-01-02T10:00:00Z",
                "author": {"login": "helper", "avatarUrl": "https://x/c", "url": "https://github.com/helper"},
                "closingIssuesReferences": {"nodes": [{"number": 9, "title": "Issue", "url": "https://github.com/saftman/streamkit/issues/9"}]},
            },
            {
                "number": 3,
                "title": "Docs",
                "url": "https://github.com/saftman/streamkit/pull/3",
                "mergedAt": "2026-01-03T10:00:00Z",
                "author": {"login": "github-actions[bot]", "avatarUrl": "https://x/b", "url": "https://github.com/apps/github-actions"},
                "closingIssuesReferences": {"nodes": []},
            },
        ]
        payload = module.build_payload(repo, {"tag_name": "v1.0.0", "name": "v1", "html_url": "u", "published_at": "2026-01-03T00:00:00Z"}, api_contributors, nodes)
        logins = [p["login"] for p in payload["contributors"]]
        self.assertEqual(logins, ["saftman", "helper"])
        self.assertEqual(payload["totals"]["contributors"], 2)
        self.assertEqual(payload["totals"]["issues_patched"], 1)
        self.assertEqual(payload["totals"]["stars"], 7)
        self.assertEqual(payload["contributors"][0]["role"], "Founder & maintainer")
        self.assertEqual(payload["contributors"][1]["merged_prs"], 1)
        self.assertEqual(payload["contributors"][1]["issues_patched"], 1)
        self.assertEqual(payload["updated_at"], "2026-01-03")


if __name__ == "__main__":
    unittest.main()
