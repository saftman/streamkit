import copy
import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts.claim_expiry import (
    ClaimConfig,
    ClaimExpiryManager,
    GitHubClient,
    GitHubError,
    asks_maintainer,
    build_release_comment,
    build_reminder_comment,
    evaluate_claim,
    format_time,
    latest_assignment,
    linked_open_pull_requests,
    parse_next_link,
    parse_time,
    REMINDER_MARKER_RE,
    RELEASE_MARKER_RE,
    render_report,
    trusted_reminders,
)


BASE = datetime(2026, 1, 10, 12, 0, 0, tzinfo=timezone.utc)
OWNER = "owner"
REPO = "owner/repo"
MAINTAINERS = frozenset({OWNER})


def config(**overrides):
    values = dict(
        inactivity_hours=72.0,
        deadline_hours=48.0,
        maintainers=MAINTAINERS,
        bot_login="github-actions[bot]",
        dry_run=True,
    )
    values.update(overrides)
    return ClaimConfig(**values)


def issue(number=1, assignees=("alice",), labels=("claimed",), state="open", title="Fix the widget"):
    return {
        "number": number,
        "title": title,
        "state": state,
        "html_url": f"https://github.com/{REPO}/issues/{number}",
        "created_at": format_time(BASE - timedelta(days=30)),
        "labels": [{"name": name} for name in labels],
        "assignees": [
            {"login": login, "type": "Bot" if login.endswith("[bot]") else "User"}
            for login in assignees
        ],
    }


def comment(author, created, body, *, assoc="NONE", user_type="User"):
    return {
        "user": {"login": author, "type": user_type},
        "author_association": assoc,
        "created_at": format_time(created),
        "body": body,
    }


def assigned_events(*events):
    return [
        {"event": "assigned", "assignee": {"login": login}, "created_at": format_time(at)}
        for login, at in events
    ]


def reminder_comment(assignee, assignment_at, sent_at):
    return comment(
        "github-actions[bot]",
        sent_at,
        build_reminder_comment(1, assignee, assignment_at, 72.0, 48.0, sent_at),
        assoc="NONE",
        user_type="Bot",
    )


class FakeGitHub:
    def __init__(self, now=BASE):
        self.now = now
        self.issues = {}
        self.comments = {}
        self.timelines = {}
        self.open_prs = []
        self.actions = []
        self.on_get_issue = None
        self.comment_calls = 0
        self.timeline_calls = 0

    def add_issue(self, item, timeline=None, comments=None):
        self.issues[item["number"]] = copy.deepcopy(item)
        self.timelines[item["number"]] = copy.deepcopy(timeline or [])
        self.comments[item["number"]] = copy.deepcopy(comments or [])

    def list_open_issues(self):
        return [copy.deepcopy(item) for item in self.issues.values() if item.get("state") == "open"]

    def list_open_pull_requests(self):
        return copy.deepcopy(self.open_prs)

    def list_comments(self, number):
        return copy.deepcopy(self.comments.get(number, []))

    def list_timeline(self, number):
        self.timeline_calls += 1
        return copy.deepcopy(self.timelines.get(number, []))

    def get_issue(self, number):
        if self.on_get_issue is not None:
            callback = self.on_get_issue
            self.on_get_issue = None
            callback(self)
        return copy.deepcopy(self.issues[number])

    def add_comment(self, number, body):
        self.comment_calls += 1
        created = {
            "id": self.comment_calls,
            "user": {"login": "github-actions[bot]", "type": "Bot"},
            "author_association": "NONE",
            "created_at": format_time(self.now),
            "body": body,
        }
        self.comments.setdefault(number, []).append(created)
        self.actions.append(("comment", number, body))
        return created

    def remove_assignee(self, number, login):
        current = self.issues[number]
        current["assignees"] = [
            item for item in current["assignees"] if item["login"].lower() != login.lower()
        ]
        self.actions.append(("remove_assignee", number, login))

    def remove_label(self, number, label):
        current = self.issues[number]
        current["labels"] = [item for item in current["labels"] if item["name"] != label]
        self.actions.append(("remove_label", number, label))


class ClaimDecisionTests(unittest.TestCase):
    def evaluate(self, *, at=BASE, assigned_ago=73, comments=(), timeline=(), open_prs=(), threshold=72, deadline=48):
        item = issue()
        assignment_at = BASE - timedelta(hours=assigned_ago)
        return evaluate_claim(
            issue=item,
            assignee="alice",
            assignment_at=assignment_at,
            comments=list(comments),
            timeline=list(timeline),
            open_prs=list(open_prs),
            now=at,
            inactivity_hours=threshold,
            deadline_hours=deadline,
            maintainers=MAINTAINERS,
        )

    def test_assignment_time_is_used_not_issue_creation_time(self):
        old_issue = issue()
        old_issue["created_at"] = format_time(BASE - timedelta(days=30))
        assignment_at = BASE - timedelta(hours=24)
        decision = evaluate_claim(
            issue=old_issue,
            assignee="alice",
            assignment_at=assignment_at,
            comments=[],
            timeline=[],
            open_prs=[],
            now=BASE,
            maintainers=MAINTAINERS,
        )
        self.assertEqual(decision["status"], "awaiting_progress")
        self.assertEqual(decision["action"], "none")
        self.assertEqual(decision["assignment_at"], format_time(assignment_at))

    def test_reminder_due_after_72_hours_and_marker_is_well_formed(self):
        decision = self.evaluate(assigned_ago=73)
        self.assertEqual(decision["status"], "reminder_due")
        self.assertEqual(decision["action"], "remind")
        assignment_at = BASE - timedelta(hours=73)
        body = build_reminder_comment(7, "alice", assignment_at, 72, 48, BASE)
        self.assertIn("@alice", body)
        self.assertIn("#7", body)
        self.assertIn("72 hours", body)
        self.assertIn("48 hours", body)
        self.assertIn(format_time(BASE + timedelta(hours=48)), body)
        match = REMINDER_MARKER_RE.search(body)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "alice")
        self.assertEqual(match.group(2), format_time(assignment_at))

    def test_reminder_window_release_and_response_reset(self):
        assignment_at = BASE - timedelta(hours=100)
        reminder_at = BASE - timedelta(hours=10)
        reminder = reminder_comment("alice", assignment_at, reminder_at)
        waiting = self.evaluate(assigned_ago=100, comments=[reminder])
        self.assertEqual(waiting["status"], "awaiting_response")
        self.assertEqual(waiting["action"], "none")
        self.assertEqual(waiting["deadline_at"], format_time(reminder_at + timedelta(hours=48)))

        due = self.evaluate(at=BASE + timedelta(hours=39), assigned_ago=100, comments=[reminder])
        self.assertEqual(due["status"], "release_due")
        self.assertEqual(due["action"], "release")

        reply_at = BASE - timedelta(hours=5)
        reply = comment("alice", reply_at, "Still working on this and testing now.")
        after_reply = self.evaluate(at=BASE, assigned_ago=100, comments=[reminder, reply])
        self.assertEqual(after_reply["status"], "awaiting_progress")
        self.assertEqual(after_reply["action"], "none")
        self.assertIsNone(after_reply["reminder_at"])

        next_due = self.evaluate(at=BASE + timedelta(hours=70), assigned_ago=100, comments=[reminder, reply])
        self.assertEqual(next_due["status"], "reminder_due")
        self.assertEqual(next_due["action"], "remind")

    def test_extension_request_resets_timer(self):
        assignment_at = BASE - timedelta(hours=200)
        reminder = reminder_comment("alice", assignment_at, BASE - timedelta(hours=150))
        extension = comment(
            "alice",
            BASE - timedelta(hours=30),
            "I need a few more days to finish the browser checks. Please treat this as an extension request.",
        )
        decision = self.evaluate(assigned_ago=200, comments=[reminder, extension])
        self.assertEqual(decision["status"], "awaiting_progress")
        self.assertEqual(decision["action"], "none")
        self.assertTrue(decision["extension_requested"])
        later = self.evaluate(
            at=BASE + timedelta(hours=43), assigned_ago=200, comments=[reminder, extension]
        )
        self.assertEqual(later["status"], "reminder_due")
        self.assertEqual(later["action"], "remind")

    def test_waiting_for_maintainer_feedback_pauses_expiry(self):
        assignment_at = BASE - timedelta(hours=100)
        reminder = reminder_comment("alice", assignment_at, BASE - timedelta(hours=60))
        question = comment("alice", BASE - timedelta(hours=20), "I am blocked on the API shape. Could you review my approach?")
        decision = self.evaluate(assigned_ago=100, comments=[reminder, question])
        self.assertEqual(decision["status"], "waiting_maintainer")
        self.assertEqual(decision["action"], "none")
        later = self.evaluate(at=BASE + timedelta(hours=100), assigned_ago=100, comments=[reminder, question])
        self.assertEqual(later["status"], "waiting_maintainer")
        self.assertEqual(later["action"], "none")

        answer = comment("owner", BASE - timedelta(hours=10), "Looks good, go ahead.", assoc="OWNER")
        resumed = self.evaluate(assigned_ago=100, comments=[reminder, question, answer])
        self.assertEqual(resumed["status"], "awaiting_progress")
        self.assertEqual(resumed["action"], "none")
        due = self.evaluate(
            at=BASE + timedelta(hours=63), assigned_ago=100, comments=[reminder, question, answer]
        )
        self.assertEqual(due["status"], "reminder_due")
        self.assertEqual(due["action"], "remind")

    def test_question_detection_ignores_quotes_code_and_urls(self):
        self.assertFalse(
            asks_maintainer(
                comment(
                    "alice",
                    BASE,
                    "Example: https://example.com/path?x=1\n```\nCould you review this?\n```\n> Is this right?",
                )
            )
        )
        self.assertTrue(asks_maintainer(comment("alice", BASE, "Could you review this approach?")))
        self.assertTrue(asks_maintainer(comment("alice", BASE, "I am waiting for guidance on the API.")))
        self.assertFalse(asks_maintainer(comment("github-actions[bot]", BASE, "Could you review?", user_type="Bot")))

    def test_active_and_draft_pull_requests_protect_claim(self):
        for pr in (
            {"number": 77, "title": "Fix widget", "body": "Fixes #1", "draft": True},
            {"number": 78, "title": "WIP widget", "body": "Refs #1", "draft": False},
        ):
            decision = self.evaluate(assigned_ago=200, open_prs=[pr])
            self.assertEqual(decision["status"], "active_pr")
            self.assertEqual(decision["action"], "none")
            self.assertEqual(decision["active_prs"], [pr["number"]])
        timeline = [
            {
                "event": "cross-referenced",
                "source": {"issue": {"number": 80, "pull_request": {"url": "x"}}},
            }
        ]
        self.assertEqual(linked_open_pull_requests(1, [{"number": 80, "title": "x", "body": ""}], timeline), [80])
        decision = self.evaluate(assigned_ago=200, timeline=timeline, open_prs=[{"number": 80, "title": "x", "body": ""}])
        self.assertEqual(decision["status"], "active_pr")

    def test_reassignment_ignores_old_reminder_marker(self):
        old_assignment = BASE - timedelta(hours=200)
        new_assignment = BASE - timedelta(hours=10)
        old_reminder = reminder_comment("alice", old_assignment, BASE - timedelta(hours=160))
        timeline = assigned_events(("alice", old_assignment), ("alice", new_assignment))
        self.assertEqual(latest_assignment(timeline, "alice"), new_assignment)
        decision = evaluate_claim(
            issue=issue(),
            assignee="alice",
            assignment_at=new_assignment,
            comments=[old_reminder],
            timeline=timeline,
            open_prs=[],
            now=BASE,
            maintainers=MAINTAINERS,
        )
        self.assertEqual(decision["status"], "awaiting_progress")
        self.assertEqual(decision["action"], "none")
        self.assertEqual(trusted_reminders([old_reminder], "alice", new_assignment, "github-actions[bot]"), [])
        later = evaluate_claim(
            issue=issue(),
            assignee="alice",
            assignment_at=new_assignment,
            comments=[old_reminder],
            timeline=timeline,
            open_prs=[],
            now=BASE + timedelta(hours=63),
            maintainers=MAINTAINERS,
        )
        self.assertEqual(later["status"], "reminder_due")
        self.assertEqual(later["action"], "remind")

    def test_spoofed_or_mismatched_markers_are_ignored(self):
        assignment_at = BASE - timedelta(hours=80)
        spoofed = comment(
            "github-actions[bot]",
            BASE - timedelta(hours=2),
            f'<!-- streamkit:claim-reminder assignee="alice" claimed_at="{format_time(assignment_at)}" -->',
            user_type="User",
        )
        mismatched = comment(
            "github-actions[bot]",
            BASE - timedelta(hours=2),
            '<!-- streamkit:claim-reminder assignee="alice" claimed_at="2020-01-01T00:00:00Z" -->',
            user_type="Bot",
        )
        decision = self.evaluate(assigned_ago=80, comments=[spoofed, mismatched])
        self.assertEqual(decision["status"], "reminder_due")
        self.assertEqual(decision["action"], "remind")

    def test_bot_comments_do_not_reset_timer(self):
        bot_comment = comment(
            "github-actions[bot]", BASE - timedelta(hours=2), "Automated reminder", user_type="Bot"
        )
        decision = self.evaluate(assigned_ago=80, comments=[bot_comment])
        self.assertEqual(decision["status"], "reminder_due")
        self.assertEqual(decision["action"], "remind")

    def test_custom_thresholds(self):
        decision = self.evaluate(assigned_ago=25, threshold=24, deadline=12)
        self.assertEqual(decision["status"], "reminder_due")
        reminder = reminder_comment("alice", BASE - timedelta(hours=25), BASE - timedelta(hours=13))
        released = self.evaluate(
            at=BASE, assigned_ago=25, comments=[reminder], threshold=24, deadline=12
        )
        self.assertEqual(released["status"], "release_due")
        self.assertEqual(released["action"], "release")

    def test_release_comment_is_friendly_and_has_marker(self):
        assigned_at = BASE - timedelta(hours=100)
        body = build_release_comment(9, "alice", assigned_at)
        self.assertIn("@alice", body)
        self.assertIn("#9", body)
        self.assertIn("remains open", body)
        match = RELEASE_MARKER_RE.search(body)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "alice")
        self.assertEqual(match.group(2), format_time(assigned_at))


class ClaimManagerTests(unittest.TestCase):
    def test_end_to_end_reminder_persists_and_release_cleans_up(self):
        fake = FakeGitHub()
        item = issue(number=10, labels=("claimed", "bug"))
        assignment_at = BASE - timedelta(hours=73)
        fake.add_issue(item, timeline=assigned_events(("alice", assignment_at)))
        manager = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=BASE)
        results = manager.run()
        self.assertEqual(results[0]["status"], "reminder_due")
        self.assertEqual(results[0]["outcome"], "applied")
        self.assertEqual(len(fake.actions), 1)
        self.assertEqual(fake.actions[0][0], "comment")
        self.assertIn("streamkit:claim-reminder", fake.actions[0][2])

        # The hidden marker in the bot comment prevents a duplicate reminder.
        fake.now = BASE + timedelta(hours=1)
        results = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=fake.now).run()
        self.assertEqual(results[0]["status"], "awaiting_response")
        self.assertEqual(len(fake.actions), 1)

        # After the reminder window, only the inactive assignee and claimed label go away.
        fake.now = BASE + timedelta(hours=49)
        manager = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=fake.now)
        results = manager.run()
        self.assertEqual(results[0]["status"], "release_due")
        self.assertEqual(results[0]["outcome"], "applied")
        self.assertEqual([action[0] for action in fake.actions[1:]], ["remove_assignee", "remove_label", "comment"])
        self.assertEqual(fake.issues[10]["state"], "open")
        self.assertEqual(fake.issues[10]["assignees"], [])
        self.assertEqual([label["name"] for label in fake.issues[10]["labels"]], ["bug"])
        self.assertIn("streamkit:claim-release", fake.actions[-1][2])

        # Nothing remains to do on the next run.
        fake.now = BASE + timedelta(hours=50)
        ClaimExpiryManager(fake, REPO, config(dry_run=False), now=fake.now).run()
        self.assertEqual(len(fake.actions), 4)

    def test_multiple_assignees_only_inactive_claim_is_removed(self):
        fake = FakeGitHub()
        item = issue(number=11, assignees=("alice", "bob"), labels=("claimed", "enhancement"))
        alice_at = BASE - timedelta(hours=100)
        bob_at = BASE - timedelta(hours=10)
        reminder = reminder_comment("alice", alice_at, BASE - timedelta(hours=60))
        fake.comments[11] = [reminder]
        fake.add_issue(item, timeline=assigned_events(("alice", alice_at), ("bob", bob_at)), comments=[reminder])
        manager = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=BASE)
        results = manager.run()
        by_assignee = {result["assignee"]: result for result in results}
        self.assertEqual(by_assignee["alice"]["status"], "release_due")
        self.assertEqual(by_assignee["bob"]["status"], "awaiting_progress")
        self.assertEqual(fake.issues[11]["assignees"][0]["login"], "bob")
        self.assertEqual([label["name"] for label in fake.issues[11]["labels"]], ["claimed", "enhancement"])
        self.assertNotIn(("remove_label", 11, "claimed"), fake.actions)
        self.assertIn(("remove_assignee", 11, "alice"), fake.actions)

    def test_race_skips_release_when_contributor_replies_before_apply(self):
        fake = FakeGitHub()
        item = issue(number=12)
        assignment_at = BASE - timedelta(hours=100)
        reminder = reminder_comment("alice", assignment_at, BASE - timedelta(hours=60))
        fake.add_issue(item, timeline=assigned_events(("alice", assignment_at)), comments=[reminder])
        fake.on_get_issue = lambda client: client.comments[12].append(
            comment("alice", BASE, "Still working on this - sorry for the delay!")
        )
        manager = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=BASE)
        results = manager.run()
        self.assertEqual(results[0]["status"], "release_due")
        self.assertEqual(results[0]["outcome"], "skipped_race")
        self.assertEqual(fake.actions, [])
        self.assertEqual(fake.issues[12]["assignees"][0]["login"], "alice")
        self.assertEqual([label["name"] for label in fake.issues[12]["labels"]], ["claimed"])

    def test_race_skips_reminder_when_pr_is_opened_before_apply(self):
        fake = FakeGitHub()
        item = issue(number=13)
        assignment_at = BASE - timedelta(hours=73)
        fake.add_issue(item, timeline=assigned_events(("alice", assignment_at)))
        fake.on_get_issue = lambda client: client.open_prs.append(
            {"number": 91, "title": "WIP", "body": "Refs #13", "draft": True}
        )
        manager = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=BASE)
        results = manager.run()
        self.assertEqual(results[0]["status"], "reminder_due")
        self.assertEqual(results[0]["outcome"], "skipped_race")
        self.assertEqual(fake.actions, [])

    def test_maintainer_and_bot_claims_are_skipped(self):
        fake = FakeGitHub()
        fake.add_issue(issue(number=14, assignees=(OWNER,)), timeline=assigned_events((OWNER, BASE - timedelta(hours=200))))
        fake.add_issue(issue(number=15, assignees=("dependabot[bot]",)), timeline=assigned_events(("dependabot[bot]", BASE - timedelta(hours=200))))
        manager = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=BASE)
        results = manager.run()
        self.assertEqual({result["status"] for result in results}, {"maintainer_owned", "bot_owned"})
        self.assertEqual(fake.actions, [])
        self.assertEqual(fake.timeline_calls, 0)

    def test_orphan_claimed_label_cleanup_and_needs_assignment_report(self):
        fake = FakeGitHub()
        fake.add_issue(issue(number=16, assignees=(), labels=("claimed", "documentation")))
        fake.add_issue(issue(number=17, assignees=(), labels=("needs-assignment",)))
        manager = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=BASE)
        results = manager.run()
        by_number = {result["issue"]: result for result in results}
        self.assertEqual(by_number[16]["status"], "orphan_claimed")
        self.assertEqual(by_number[16]["outcome"], "applied")
        self.assertEqual(by_number[17]["status"], "needs_assignment")
        self.assertEqual(fake.actions, [("remove_label", 16, "claimed")])
        self.assertEqual(fake.issues[16]["state"], "open")
        self.assertEqual([label["name"] for label in fake.issues[16]["labels"]], ["documentation"])
        self.assertIn("Available for assignment (1)", manager.report)
        self.assertIn("Label cleanup (1)", manager.report)

    def test_missing_assignment_event_is_skipped(self):
        fake = FakeGitHub()
        fake.add_issue(issue(number=18), timeline=[])
        manager = ClaimExpiryManager(fake, REPO, config(dry_run=False), now=BASE)
        results = manager.run()
        self.assertEqual(results[0]["status"], "no_assignment_event")
        self.assertEqual(results[0]["action"], "none")
        self.assertEqual(fake.actions, [])


class GitHubClientTests(unittest.TestCase):
    def test_paginate_follows_link_header_and_sends_auth(self):
        requests = []

        class Response:
            def __init__(self, payload, headers=None):
                self.payload = json.dumps(payload).encode("utf-8")
                self.headers = headers or {}
                self.status = 200

            def read(self):
                return self.payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        responses = [
            Response([{"number": 1}, {"number": 2}], {
                "Link": '<https://api.github.com/repositories/1/issues?state=open&per_page=100&page=2>; rel="next"'
            }),
            Response([{"number": 3}]),
        ]

        def opener(request, timeout=30):
            requests.append(request)
            return responses.pop(0)

        client = GitHubClient("owner/repo", "synthetic-token", opener=opener)
        items = client.paginate("/repos/owner/repo/issues?state=open&per_page=100")
        self.assertEqual([item["number"] for item in items], [1, 2, 3])
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0].get_header("Authorization"), "Bearer synthetic-token")
        self.assertIn("page=2", requests[1].full_url)
        self.assertIsNone(parse_next_link(""))

    def test_rate_limit_retry_after_then_success(self):
        sleeps = []
        responses = [
            urllib.error.HTTPError(
                "https://api.github.com/x", 429, "Too Many Requests", {"Retry-After": "3"}, io.BytesIO(b'{"message":"slow"}')
            ),
            type("R", (), {
                "headers": {},
                "status": 200,
                "read": lambda self: b'[{"number": 1}]',
                "__enter__": lambda self: self,
                "__exit__": lambda self, *args: False,
            })(),
        ]

        def opener(request, timeout=30):
            item = responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        client = GitHubClient("owner/repo", "token", opener=opener, sleep=sleeps.append)
        self.assertEqual(client.paginate("/repos/owner/repo/issues"), [{"number": 1}])
        self.assertEqual(sleeps, [3.0])

    def test_rate_limit_reset_and_server_error_retry(self):
        sleeps = []
        responses = [
            urllib.error.HTTPError(
                "https://api.github.com/x", 403, "Forbidden",
                {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1010"}, io.BytesIO(b"rate"),
            ),
            urllib.error.HTTPError(
                "https://api.github.com/x", 503, "Service Unavailable", {}, io.BytesIO(b"later"),
            ),
            type("R", (), {
                "headers": {},
                "status": 200,
                "read": lambda self: b'{"number": 1}',
                "__enter__": lambda self: self,
                "__exit__": lambda self, *args: False,
            })(),
        ]

        def opener(request, timeout=30):
            item = responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        client = GitHubClient(
            "owner/repo", "token", opener=opener, sleep=sleeps.append, time_fn=lambda: 1000.0
        )
        self.assertEqual(client.get_issue(1), {"number": 1})
        self.assertEqual(sleeps, [11.0, 2.0])

    def test_http_error_does_not_leak_token(self):
        sleeps = []
        token = "super-secret-token-value"

        def opener(request, timeout=30):
            raise urllib.error.HTTPError(
                "https://api.github.com/x", 404, "Not Found", {}, io.BytesIO(b'{"message":"Not Found"}')
            )

        client = GitHubClient("owner/repo", token, opener=opener, sleep=sleeps.append)
        with self.assertRaises(GitHubError) as raised:
            client.get_issue(404)
        message = str(raised.exception)
        self.assertIn("HTTP 404", message)
        self.assertNotIn(token, message)
        self.assertEqual(sleeps, [])


class ClaimExpiryStaticTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[1]

    def test_workflow_has_schedule_manual_dry_run_and_minimal_permissions(self):
        text = (self.ROOT / ".github/workflows/claim-expiry.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "0 */6 * * *"', text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("dry_run:", text)
        self.assertIn("contents: read", text)
        self.assertIn("issues: write", text)
        self.assertIn("pull-requests: read", text)
        self.assertNotIn("write-all", text)
        self.assertNotIn("contents: write", text)
        self.assertIn("group: claim-expiry", text)
        self.assertIn("cancel-in-progress: false", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("scripts/claim_expiry.py", text)
        self.assertIn("DRY_RUN", text)

    def test_contributing_documents_claim_expiry_policy(self):
        text = (self.ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        for phrase in ("Claim expiry", "72 hours", "48-hour", "waiting for maintainer feedback", "draft pull request", "reclaim"):
            self.assertIn(phrase, text)

    def test_report_has_requested_sections(self):
        results = [
            evaluate_claim(issue=issue(number=1), assignee="alice", assignment_at=BASE - timedelta(hours=5), comments=[], timeline=[], open_prs=[], now=BASE, maintainers=MAINTAINERS),
            evaluate_claim(issue=issue(number=2), assignee="alice", assignment_at=BASE - timedelta(hours=80), comments=[], timeline=[], open_prs=[], now=BASE, maintainers=MAINTAINERS),
            {"issue": 3, "assignee": "alice", "status": "awaiting_response", "action": "none", "reason": "reminder active", "title": "", "active_prs": []},
            {"issue": 4, "assignee": "alice", "status": "release_due", "action": "release", "reason": "window ended", "title": "", "active_prs": []},
        ]
        report = render_report(results, config(), BASE, REPO)
        for heading in ("Active claims (1)", "Awaiting response (1)", "Eligible for reminder (1)", "Eligible for release (1)"):
            self.assertIn(heading, report)
        self.assertIn("dry run", report)


if __name__ == "__main__":
    unittest.main()
