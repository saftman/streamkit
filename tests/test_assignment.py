import unittest

from scripts.assignment import label_changes


class AssignmentTest(unittest.TestCase):
    def changes(self, body="", labels=(), assigned=False, state="open"):
        event = {"comment": {"body": body}} if body else {}
        issue = dict(labels=[{"name": name} for name in labels],
                     assignees=[{}] if assigned else [], state=state)
        return list(label_changes(event, issue))

    def test_offers_including_a_plan_with_status(self):
        for body in ("Hi! I'd like to claim this issue", "I would like to take this",
                     "I\u2019d love to work on this", "I'd like to tackle the remaining status changes",
                     "Could you assign this issue to me?", "Plan follows.\n/claim",
                     "I would like to take #129"):
            self.assertEqual(self.changes(body), [("add", "needs-assignment")], body)

    def test_other_comments_and_repeat_offers(self):
        for body in ("Setup status", "I am not claiming it", "Tests failing", "CI status?",
                     "I'd like to take a look at the patch", "> I would like to take this",
                     "```\n/claim\n```", "<!-- /claim -->"):
            self.assertEqual(self.changes(body), [])
        self.assertEqual(self.changes("/claim", ["needs-assignment"]), [])
        self.assertEqual(self.changes("/claim", ["claimed"], True), [])

    def test_assignment_release_and_closure_keep_unrelated_labels(self):
        self.assertEqual(self.changes(labels=["needs-assignment", "design"], assigned=True),
                         [("add", "claimed"), ("remove", "needs-assignment")])
        self.assertEqual(self.changes(labels=["claimed"]), [("remove", "claimed")])
        self.assertEqual(self.changes("/claim", ["needs-assignment"], state="closed"),
                         [("remove", "needs-assignment")])
