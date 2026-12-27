import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "update_contributors.py"
SPEC = importlib.util.spec_from_file_location("update_contributors", SCRIPT)
assert SPEC and SPEC.loader
contributors = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(contributors)


class TestContributorAggregation(unittest.TestCase):
    def test_refresh_does_not_count_itself_or_hide_people(self):
        pull = dict(self.fixture()[0], headRefName="automation/contributors-42")
        for login in ("github-actions", "github-actions[bot]"):
            refresh = dict(pull, author={"login": login})
            self.assertEqual(contributors.aggregate_contributors([refresh]), [])
            other = dict(refresh, headRefName="another-change")
            self.assertEqual(len(contributors.aggregate_contributors([other])), 1)
        self.assertEqual(contributors.aggregate_contributors([pull])[0]["login"], "alice")

    def fixture(self):
        return [
            {
                "number": 11,
                "title": "Second fix",
                "url": "https://github.com/example/repo/pull/11",
                "mergedAt": "2026-02-02T00:00:00Z",
                "author": {
                    "login": "alice",
                    "avatarUrl": "https://avatars.example/alice?s=64",
                    "url": "https://github.com/alice",
                },
                "closingIssuesReferences": {
                    "nodes": [
                        {"number": 3, "title": "Third issue", "url": "https://github.com/example/repo/issues/3"}
                    ]
                },
            },
            {
                "number": 10,
                "title": "First fix",
                "url": "https://github.com/example/repo/pull/10",
                "mergedAt": "2026-02-01T00:00:00Z",
                "author": {
                    "login": "alice",
                    "avatarUrl": "https://avatars.example/alice?s=64",
                    "url": "https://github.com/alice",
                },
                "closingIssuesReferences": {
                    "nodes": [
                        {"number": 3, "title": "Third issue", "url": "https://github.com/example/repo/issues/3"},
                        {"number": 2, "title": "Second issue", "url": "https://github.com/example/repo/issues/2"},
                    ]
                },
            },
            {
                "number": 9,
                "title": "Docs fix",
                "url": "https://github.com/example/repo/pull/9",
                "mergedAt": "2026-02-03T00:00:00Z",
                "author": {
                    "login": "bob",
                    "avatarUrl": "https://avatars.example/bob?s=64",
                    "url": "https://github.com/bob",
                },
                "closingIssuesReferences": {"nodes": []},
            },
            {
                "number": 8,
                "title": "Bump action",
                "url": "https://github.com/example/repo/pull/8",
                "mergedAt": "2026-02-04T00:00:00Z",
                "author": {
                    "login": "dependabot[bot]",
                    "avatarUrl": "https://avatars.example/bot?s=64",
                    "url": "https://github.com/apps/dependabot",
                },
                "closingIssuesReferences": {"nodes": []},
            },
            {
                "number": 7,
                "title": "Open pull request",
                "url": "https://github.com/example/repo/pull/7",
                "mergedAt": None,
                "author": {"login": "carol"},
                "closingIssuesReferences": {"nodes": []},
            },
        ]

    def test_counts_and_order(self):
        rows = contributors.aggregate_contributors(self.fixture())
        self.assertEqual([row["login"] for row in rows], ["alice", "bob", "dependabot[bot]"])
        alice, bob, bot = rows
        self.assertEqual(len(alice["prs"]), 2)
        self.assertEqual([issue["number"] for issue in alice["issues_list"]], [3, 2])
        self.assertEqual(len(bob["issues_list"]), 0)
        self.assertTrue(bot["is_bot"])

    def test_render_includes_avatar_counts_and_links(self):
        rows = contributors.aggregate_contributors(self.fixture())
        block = contributors.render_block(rows, "2026-02-04T00:00:00Z")
        self.assertIn("through 2026-02-04", block)
        self.assertIn('width="32" height="32" alt=""', block)
        self.assertIn('<img src="https://avatars.example/alice?s=64"', block)
        self.assertIn('href="https://github.com/alice"', block)
        self.assertIn("@alice", block)
        self.assertIn("| 2 | 2<br><sub>", block)
        self.assertIn(">#3</a>, <a href=\"https://github.com/example/repo/issues/2\">#2</a>", block)
        self.assertIn("dependabot[bot]", block)
        self.assertNotIn("[bot](", block)
        self.assertIn("https://github.com/example/repo/pull/11", block)
        self.assertNotIn("pull/7", block)

    def test_replaces_only_marked_block(self):
        document = (
            "# Title\n\nBefore\n"
            "<!-- contributors:start -->\nold\n<!-- contributors:end -->\n"
            "After\n"
        )
        updated = contributors.replace_generated_block(document, "new table")
        self.assertIn("<!-- contributors:start -->\nnew table\n<!-- contributors:end -->", updated)
        self.assertTrue(updated.startswith("# Title\n\nBefore\n"))
        self.assertTrue(updated.endswith("\nAfter\n"))
        self.assertEqual(contributors.replace_generated_block(updated, "new table"), updated)

    def test_app_account_is_marked_as_bot(self):
        rows = contributors.aggregate_contributors([
            {
                "number": 1,
                "url": "https://github.com/example/repo/pull/1",
                "mergedAt": "2026-01-01T00:00:00Z",
                "author": {
                    "login": "dependabot",
                    "avatarUrl": "https://avatars.example/bot?s=64",
                    "url": "https://github.com/apps/dependabot",
                },
                "closingIssuesReferences": {"nodes": []},
            }
        ])
        self.assertTrue(rows[0]["is_bot"])
        block = contributors.render_block(rows, "2026-01-01T00:00:00Z")
        self.assertIn("dependabot[bot]", block)
        self.assertNotIn("@dependabot", block)

    def test_missing_markers_fail(self):
        with self.assertRaises(ValueError):
            contributors.replace_generated_block("no markers here", "table")


if __name__ == "__main__":
    unittest.main()
