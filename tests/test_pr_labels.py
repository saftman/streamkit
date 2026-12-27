import unittest

from scripts.pr_labels import label_changes


class TestPrLabels(unittest.TestCase):
    def changes(self, **overrides):
        pr = dict(
            state="open", user={"type": "User"}, number=99, title="Update docs",
            body="", draft=False, base={"ref": "main"}, additions=8, deletions=0,
            author_association="CONTRIBUTOR", labels=[],
        )
        pr.update(overrides)
        return set(label_changes(pr))

    def test_template_and_quote_are_not_issue_links(self):
        for body in ("<!-- Example: Fixes #123 -->", "> Fixes #123",
                     "```\nFixes #123\n```", "Refs #99"):
            self.assertIn(("add", "needs-linked-issue"), self.changes(body=body))

    def test_partial_contribution_and_first_time_contributor(self):
        changes = self.changes(body="Refs #42", author_association="FIRST_TIME_CONTRIBUTOR",
                               labels=[{"name": "needs-linked-issue"}, {"name": "design"}])
        self.assertEqual(changes, {("add", "has-linked-issue"), ("add", "first-contribution"),
                                   ("add", "size/XS"), ("remove", "needs-linked-issue")})

    def test_no_bot_or_closed_labels(self):
        self.assertEqual(self.changes(user={"type": "Bot"}), set())
        self.assertEqual(self.changes(state="closed"), set())

    def test_draft_removes_stale_hints_and_updates_only_managed_labels(self):
        labels = [{"name": name} for name in ("needs-linked-issue", "needs-tests", "size/XS", "design")]
        self.assertEqual(self.changes(draft=True, additions=400, labels=labels),
                         {("remove", "needs-linked-issue"), ("remove", "needs-tests"),
                          ("remove", "size/XS"), ("add", "size/L")})
