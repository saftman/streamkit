"""Offline checks for local documentation links and key onboarding content."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def markdown_files():
    roots = [
        ROOT / "README.md",
        ROOT / "CONTRIBUTING.md",
        ROOT / "SECURITY.md",
        ROOT / "SUPPORT.md",
        ROOT / "TROUBLESHOOTING.md",
        ROOT / "ROADMAP.md",
        ROOT / "CHANGELOG.md",
    ]
    roots.extend(sorted((ROOT / "docs").rglob("*.md")))
    return [path for path in roots if path.exists()]


class DocumentationLinksTests(unittest.TestCase):
    def test_local_markdown_links_resolve_inside_repository(self):
        missing = []
        for path in markdown_files():
            text = path.read_text(encoding="utf-8")
            for match in MARKDOWN_LINK.finditer(text):
                target = match.group(1).strip("<>")
                if target.startswith(("http://", "https://", "#", "mailto:")) or " " in target:
                    continue
                relative = target.split("#")[0].split("?")[0]
                if not relative:
                    continue
                base = ROOT if relative.startswith("/") else path.parent
                candidate = (base / relative.lstrip("/")).resolve()
                try:
                    candidate.relative_to(ROOT)
                except ValueError:
                    missing.append((str(path.relative_to(ROOT)), target, "outside repository"))
                    continue
                if not candidate.exists():
                    missing.append((str(path.relative_to(ROOT)), target, "missing"))
        self.assertEqual(missing, [], "Broken local documentation links")

    def test_quickstart_links_and_devcontainer_are_valid(self):
        for name in ("README.md", "CONTRIBUTING.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("docs/quickstart.md", text, name)
        quickstart = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
        for phrase in ("Windows", "Linux", "macOS", "python -m streamkit dashboard", "unittest", "Troubleshooting"):
            self.assertIn(phrase, quickstart)
        config = json.loads((ROOT / ".devcontainer/devcontainer.json").read_text(encoding="utf-8"))
        self.assertIn("image", config)
        self.assertIn(8765, config.get("forwardPorts", []))


if __name__ == "__main__":
    unittest.main()
