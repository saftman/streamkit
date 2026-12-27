#!/usr/bin/env python3
"""Audit and expire inactive issue claims using the GitHub REST API.

The script is standard-library only. It reads the current assignment from issue
timeline events, checks for maintainer waits and linked open pull requests, and
uses hidden markers inside trusted bot reminder comments to persist timestamps
between scheduled runs. Comments are treated as data only; nothing is executed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple


DEFAULT_API_URL = "https://api.github.com"
DEFAULT_BOT_LOGIN = "github-actions[bot]"
REMINDER_MARKER_RE = re.compile(
    r'<!--\s*streamkit:claim-reminder\s+assignee="([A-Za-z0-9-]+)"\s+'
    r'claimed_at="([^"]+)"\s*-->'
)
RELEASE_MARKER_RE = re.compile(
    r'<!--\s*streamkit:claim-release\s+assignee="([A-Za-z0-9-]+)"\s+'
    r'claimed_at="([^"]+)"\s*-->'
)
QUESTION_RE = re.compile(r"[?？]")
MAINTAINER_PHRASE_RE = re.compile(
    r"(?i)\b(?:waiting (?:for|on)|need(?:s)? (?:feedback|guidance|help|review|approval)|"
    r"please (?:review|check|advise|guide)|(?:can|could) you (?:review|check|help)|"
    r"blocked (?:on|by)|awaiting (?:review|feedback|response))\b"
)
EXTENSION_RE = re.compile(
    r"(?i)\b(?:extension|more time|extra time|a few more days|need (?:a )?(?:day|week)|"
    r"a bit longer|running late|delay)\b"
)
MAINTAINER_ASSOCIATIONS = {"OWNER", "COLLABORATOR", "MEMBER"}


class GitHubError(RuntimeError):
    """A GitHub API request failed or returned unexpected data."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _whole_seconds(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(microsecond=0)


def _format_hours(hours: float) -> str:
    return f"{hours:g}"


def login_of(user: Any) -> str:
    if isinstance(user, str):
        return user
    if isinstance(user, dict):
        login = user.get("login")
        return login if isinstance(login, str) else ""
    return ""


def is_bot_user(user: Any) -> bool:
    if not isinstance(user, dict):
        login = login_of(user)
        return login.endswith("[bot]")
    login = login_of(user)
    return user.get("type") == "Bot" or login.endswith("[bot]")


def issue_assignees(issue: Dict[str, Any]) -> List[str]:
    result: List[str] = []
    for item in issue.get("assignees") or []:
        login = login_of(item)
        if login and login not in result:
            result.append(login)
    return result


def label_names(issue: Dict[str, Any]) -> Set[str]:
    result: Set[str] = set()
    for item in issue.get("labels") or []:
        if isinstance(item, str):
            result.add(item)
        elif isinstance(item, dict) and isinstance(item.get("name"), str):
            result.add(item["name"])
    return result


def visible_text(body: Any) -> str:
    """Remove quoted, fenced and HTML-comment text before reading comments."""
    text = body if isinstance(body, str) else ""
    text = re.sub(r"<!--.*?(?:-->|$)", "", text, flags=re.DOTALL)
    text = re.sub(r"```.*?(?:```|$)", "", text, flags=re.DOTALL)
    text = re.sub(r"~~~.*?(?:~~~|$)", "", text, flags=re.DOTALL)
    lines = [line for line in text.splitlines() if not line.lstrip().startswith(">")]
    text = "\n".join(lines)
    text = re.sub(r"https?://\S+", "", text)
    return text


def asks_maintainer(comment: Dict[str, Any]) -> bool:
    if is_bot_user(comment.get("user")):
        return False
    text = visible_text(comment.get("body"))
    if not text.strip():
        return False
    return bool(QUESTION_RE.search(text) or MAINTAINER_PHRASE_RE.search(text))


def requests_extension(comment: Dict[str, Any]) -> bool:
    if is_bot_user(comment.get("user")):
        return False
    return bool(EXTENSION_RE.search(visible_text(comment.get("body"))))


def is_maintainer_comment(comment: Dict[str, Any], maintainers: FrozenSet[str]) -> bool:
    user = comment.get("user")
    login = login_of(user)
    if not login or is_bot_user(user):
        return False
    if login.lower() in maintainers:
        return True
    return str(comment.get("author_association") or "").upper() in MAINTAINER_ASSOCIATIONS


def trusted_reminders(
    comments: Sequence[Dict[str, Any]],
    assignee: str,
    assignment_at: datetime,
    bot_login: str,
) -> List[Tuple[datetime, Dict[str, Any]]]:
    """Return reminder comments from the trusted bot for this exact claim."""
    result: List[Tuple[datetime, Dict[str, Any]]] = []
    expected_login = bot_login.lower()
    for comment in comments:
        user = comment.get("user") or {}
        if login_of(user).lower() != expected_login or user.get("type") != "Bot":
            continue
        match = REMINDER_MARKER_RE.search(str(comment.get("body") or ""))
        if not match:
            continue
        if match.group(1).lower() != assignee.lower():
            continue
        marked = parse_time(match.group(2))
        created = parse_time(comment.get("created_at"))
        if marked is None or created is None:
            continue
        if _whole_seconds(marked) != _whole_seconds(assignment_at):
            continue
        if created < _whole_seconds(assignment_at):
            continue
        result.append((created, comment))
    return result


def linked_open_pull_requests(
    issue_number: int,
    open_prs: Sequence[Dict[str, Any]],
    timeline: Sequence[Dict[str, Any]],
) -> List[int]:
    """Find open (including draft) PRs linked from the issue or its timeline."""
    open_numbers: Set[int] = set()
    for pr in open_prs:
        number = pr.get("number")
        if isinstance(number, int):
            open_numbers.add(number)
    matches: Set[int] = set()
    reference = re.compile(rf"(?<![\w/])#{issue_number}\b")
    for pr in open_prs:
        number = pr.get("number")
        if not isinstance(number, int):
            continue
        text = f"{pr.get('title') or ''}\n{pr.get('body') or ''}"
        if reference.search(text):
            matches.add(number)
    for event in timeline:
        if event.get("event") != "cross-referenced":
            continue
        source = (event.get("source") or {}).get("issue") or {}
        number = source.get("number")
        if isinstance(number, int) and source.get("pull_request") and number in open_numbers:
            matches.add(number)
    return sorted(matches)


@dataclass(frozen=True)
class ClaimConfig:
    inactivity_hours: float = 72.0
    deadline_hours: float = 48.0
    maintainers: FrozenSet[str] = frozenset()
    bot_login: str = DEFAULT_BOT_LOGIN
    dry_run: bool = True


def evaluate_claim(
    *,
    issue: Dict[str, Any],
    assignee: str,
    assignment_at: datetime,
    comments: Sequence[Dict[str, Any]],
    timeline: Sequence[Dict[str, Any]],
    open_prs: Sequence[Dict[str, Any]],
    now: datetime,
    inactivity_hours: float = 72.0,
    deadline_hours: float = 48.0,
    maintainers: FrozenSet[str] = frozenset(),
    bot_login: str = DEFAULT_BOT_LOGIN,
) -> Dict[str, Any]:
    """Classify one claim and return the next allowed action."""
    assignment_at = _whole_seconds(assignment_at)
    now = now.astimezone(timezone.utc)
    number = issue.get("number")
    result: Dict[str, Any] = {
        "issue": number,
        "title": str(issue.get("title") or ""),
        "url": str(issue.get("html_url") or ""),
        "assignee": assignee,
        "action": "none",
        "status": "awaiting_progress",
        "reason": "",
        "assignment_at": format_time(assignment_at),
        "last_activity_at": format_time(assignment_at),
        "last_activity_by": assignee,
        "reminder_at": None,
        "deadline_at": None,
        "active_prs": [],
        "extension_requested": False,
    }
    if issue.get("state") not in (None, "open"):
        result.update(status="closed", reason="Issue is closed.")
        return result
    if not any(_same_login(existing, assignee) for existing in issue_assignees(issue)):
        result.update(status="not_assigned", reason="Assignee is no longer on the issue.")
        return result

    active_prs = linked_open_pull_requests(int(number), open_prs, timeline) if isinstance(number, int) else []
    result["active_prs"] = active_prs
    if active_prs:
        result.update(
            status="active_pr",
            reason="Open pull request protects this claim: "
            + ", ".join(f"#{pr}" for pr in active_prs)
            + ".",
        )
        return result

    relevant: List[Tuple[datetime, Dict[str, Any], str]] = []
    for comment in comments:
        created = parse_time(comment.get("created_at"))
        if created is None or created < assignment_at or created > now:
            continue
        user = comment.get("user") or {}
        if is_bot_user(user):
            continue
        login = login_of(user)
        if not login:
            continue
        if _same_login(login, assignee) or is_maintainer_comment(comment, maintainers):
            relevant.append((created, comment, login))
    relevant.sort(key=lambda item: item[0])

    last_activity = assignment_at
    last_activity_by = assignee
    relevant_by_assignee: List[Tuple[datetime, Dict[str, Any]]] = []
    for created, comment, login in relevant:
        if created >= last_activity:
            last_activity = created
            last_activity_by = login
        if _same_login(login, assignee):
            relevant_by_assignee.append((created, comment))
    result["last_activity_at"] = format_time(last_activity)
    result["last_activity_by"] = last_activity_by
    result["extension_requested"] = any(
        requests_extension(comment) for _, comment in relevant_by_assignee
    )

    if relevant and _same_login(relevant[-1][2], assignee) and asks_maintainer(relevant[-1][1]):
        result.update(
            status="waiting_maintainer",
            reason="Assignee is waiting for a maintainer response; automatic expiry paused.",
        )
        return result

    reminders = trusted_reminders(comments, assignee, assignment_at, bot_login)
    active_reminders = [(created, comment) for created, comment in reminders if created > last_activity]
    if active_reminders:
        sent_at = max(created for created, _ in active_reminders)
        deadline = sent_at + timedelta(hours=deadline_hours)
        result["reminder_at"] = format_time(sent_at)
        result["deadline_at"] = format_time(deadline)
        if now >= deadline:
            result.update(
                action="release",
                status="release_due",
                reason=(
                    f"No response or progress within {_format_hours(deadline_hours)} hours "
                    f"after the reminder sent {format_time(sent_at)}."
                ),
            )
        else:
            result.update(
                status="awaiting_response",
                reason=(
                    f"Reminder sent {format_time(sent_at)}; waiting until "
                    f"{format_time(deadline)} for a response or progress."
                ),
            )
        return result

    inactive = now - last_activity
    inactive_hours = round(inactive.total_seconds() / 3600.0, 1)
    if inactive < timedelta(hours=inactivity_hours):
        result.update(
            status="awaiting_progress",
            reason=(
                f"Inactive for {_format_hours(inactive_hours)} hours; "
                f"reminder threshold is {_format_hours(inactivity_hours)} hours."
            ),
        )
        return result

    deadline_preview = now + timedelta(hours=deadline_hours)
    result.update(
        action="remind",
        status="reminder_due",
        deadline_at=format_time(deadline_preview),
        reason=(
            f"No meaningful activity for {_format_hours(inactive_hours)} hours "
            f"(threshold {_format_hours(inactivity_hours)} hours)."
        ),
    )
    return result


def _same_login(left: str, right: str) -> bool:
    return left.lower() == right.lower()


def build_reminder_comment(
    issue_number: int,
    assignee: str,
    assignment_at: datetime,
    inactivity_hours: float,
    deadline_hours: float,
    now: datetime,
) -> str:
    deadline = now + timedelta(hours=deadline_hours)
    return (
        f"Hi @{assignee} - this is a friendly check-in on #{issue_number}.\n\n"
        f"We have not seen an update on this claim for {_format_hours(inactivity_hours)} hours "
        f"(assigned {format_time(assignment_at)}). If you are still working on it, please reply "
        "with a short status update so we can keep the claim active and help if you are blocked. "
        "If you are waiting for maintainer feedback or have an open pull request, tell us here and "
        "we will keep the claim active.\n\n"
        f"If you need an extension, reply here and say so. If we do not hear back within "
        f"{_format_hours(deadline_hours)} hours (by {format_time(deadline)}), we will release the "
        "claim so another contributor can pick it up. The issue stays open and you are welcome to "
        "claim it again later.\n\n"
        f'<!-- streamkit:claim-reminder assignee="{assignee}" '
        f'claimed_at="{format_time(assignment_at)}" -->\n'
    )


def build_release_comment(issue_number: int, assignee: str, assignment_at: datetime) -> str:
    return (
        f"Hi @{assignee} - we are releasing this claim on #{issue_number} because the reminder "
        "window ended without a response or visible progress.\n\n"
        "The issue remains open and is available for someone else, or for you to reclaim, once "
        "all current assignments are cleared. If you were waiting on maintainer feedback or had "
        "work in progress, reply here or open a draft pull request and we can help or reassign it.\n\n"
        f'<!-- streamkit:claim-release assignee="{assignee}" '
        f'claimed_at="{format_time(assignment_at)}" -->\n'
    )


def parse_next_link(link_header: Any) -> Optional[str]:
    if not isinstance(link_header, str) or not link_header.strip():
        return None
    for part in link_header.split(","):
        match = re.search(r'<([^>]+)>\s*;\s*rel="?next"?', part.strip(), flags=re.IGNORECASE)
        if match:
            return match.group(1)
    return None


class GitHubClient:
    """Small REST client with pagination, safe retries and minimal logging."""

    def __init__(
        self,
        repo: str,
        token: str,
        api_url: str = DEFAULT_API_URL,
        opener: Optional[Callable[..., Any]] = None,
        sleep: Callable[[float], None] = time.sleep,
        time_fn: Callable[[], float] = time.time,
        max_retries: int = 3,
        max_wait: float = 60.0,
        timeout: float = 30.0,
    ) -> None:
        if "/" not in repo:
            raise ValueError("repo must be in owner/name form")
        self.repo = repo
        self.token = token
        self.api_url = api_url.rstrip("/")
        self._opener = opener or urllib.request.urlopen
        self._sleep = sleep
        self._time = time_fn
        self.max_retries = max_retries
        self.max_wait = max_wait
        self.timeout = timeout

    def _url(self, url_or_path: str) -> str:
        if url_or_path.startswith(("http://", "https://")):
            return url_or_path
        return f"{self.api_url}/{url_or_path.lstrip('/')}"

    @staticmethod
    def _headers(headers: Any) -> Dict[str, str]:
        result: Dict[str, str] = {}
        try:
            items = headers.items()
        except AttributeError:
            items = []
        for key, value in items:
            result[str(key).lower()] = str(value)
        return result

    def _retry_delay(self, status: int, headers: Dict[str, str], attempt: int) -> Optional[float]:
        if status in (403, 429):
            retry_after = headers.get("retry-after")
            if retry_after:
                try:
                    return min(max(float(retry_after), 0.0), self.max_wait)
                except ValueError:
                    pass
            remaining = headers.get("x-ratelimit-remaining")
            reset = headers.get("x-ratelimit-reset")
            if status == 429 or remaining == "0" or reset:
                if reset:
                    try:
                        delay = float(reset) - self._time() + 1.0
                    except ValueError:
                        delay = 5.0
                    return min(max(delay, 0.0), self.max_wait)
                return min(5.0, self.max_wait)
            return None
        if status in (500, 502, 503, 504):
            return min(float(2 ** attempt), 10.0, self.max_wait)
        return None

    def _request(
        self,
        method: str,
        url_or_path: str,
        *,
        body: Optional[Dict[str, Any]] = None,
        accept: Optional[str] = None,
    ) -> Tuple[Any, Dict[str, str]]:
        url = self._url(url_or_path)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {
            "Accept": accept or "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "streamkit-claim-expiry",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        attempt = 0
        while True:
            request = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                response = self._opener(request, timeout=self.timeout)
                with response as opened:
                    raw = opened.read()
                    response_headers = self._headers(opened.headers)
                    status = getattr(opened, "status", None) or getattr(opened, "code", None) or 200
                if status >= 400:
                    delay = self._retry_delay(int(status), response_headers, attempt)
                    if delay is not None and attempt < self.max_retries:
                        self._sleep(delay)
                        attempt += 1
                        continue
                    raise GitHubError(f"GitHub API {method} {url} returned HTTP {status}.")
                if not raw:
                    return None, response_headers
                try:
                    decoded = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
                    return json.loads(decoded), response_headers
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise GitHubError(f"GitHub API {method} {url} returned invalid JSON.") from exc
            except urllib.error.HTTPError as exc:
                response_headers = self._headers(exc.headers)
                status = int(exc.code)
                delay = self._retry_delay(status, response_headers, attempt)
                if delay is not None and attempt < self.max_retries:
                    self._sleep(delay)
                    attempt += 1
                    continue
                detail = ""
                try:
                    raw_error = exc.read()
                    if raw_error:
                        detail = raw_error.decode("utf-8", errors="replace")[:300].strip()
                except Exception:
                    detail = ""
                message = f"GitHub API {method} {url} returned HTTP {status}."
                if detail:
                    message += f" {detail}"
                raise GitHubError(message) from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt < self.max_retries:
                    self._sleep(min(float(2 ** attempt), 10.0, self.max_wait))
                    attempt += 1
                    continue
                raise GitHubError(f"GitHub API {method} {url} failed: {exc}") from exc

    def paginate(self, path: str, *, accept: Optional[str] = None) -> List[Any]:
        items: List[Any] = []
        url: Optional[str] = path
        pages = 0
        while url:
            pages += 1
            if pages > 100:
                raise GitHubError("GitHub API pagination exceeded 100 pages.")
            data, headers = self._request("GET", url, accept=accept)
            if not isinstance(data, list):
                raise GitHubError(f"GitHub API GET {url} did not return a list.")
            items.extend(data)
            url = parse_next_link(headers.get("link"))
        return items

    def list_open_issues(self) -> List[Dict[str, Any]]:
        return self.paginate(f"/repos/{self.repo}/issues?state=open&per_page=100")

    def list_open_pull_requests(self) -> List[Dict[str, Any]]:
        return self.paginate(f"/repos/{self.repo}/pulls?state=open&per_page=100")

    def list_comments(self, number: int) -> List[Dict[str, Any]]:
        return self.paginate(f"/repos/{self.repo}/issues/{number}/comments?per_page=100")

    def list_timeline(self, number: int) -> List[Dict[str, Any]]:
        return self.paginate(f"/repos/{self.repo}/issues/{number}/timeline?per_page=100")

    def get_issue(self, number: int) -> Dict[str, Any]:
        return self._request("GET", f"/repos/{self.repo}/issues/{number}")[0]

    def add_comment(self, number: int, body: str) -> Any:
        return self._request(
            "POST",
            f"/repos/{self.repo}/issues/{number}/comments",
            body={"body": body},
        )[0]

    def remove_assignee(self, number: int, login: str) -> Any:
        return self._request(
            "DELETE",
            f"/repos/{self.repo}/issues/{number}/assignees",
            body={"assignees": [login]},
        )[0]

    def remove_label(self, number: int, label: str) -> Any:
        encoded = urllib.parse.quote(label, safe="")
        return self._request(
            "DELETE",
            f"/repos/{self.repo}/issues/{number}/labels/{encoded}",
        )[0]


def latest_assignment(
    timeline: Sequence[Dict[str, Any]], assignee: str
) -> Optional[datetime]:
    times: List[datetime] = []
    for event in timeline:
        if event.get("event") != "assigned":
            continue
        event_user = login_of(event.get("assignee"))
        if not _same_login(event_user, assignee):
            continue
        created = parse_time(event.get("created_at"))
        if created is not None:
            times.append(_whole_seconds(created))
    return max(times) if times else None


class ClaimExpiryManager:
    def __init__(
        self,
        client: Any,
        repo: str,
        config: ClaimConfig,
        *,
        now: Optional[datetime] = None,
    ) -> None:
        self.client = client
        self.repo = repo
        self.config = config
        self.now = (now or utcnow()).astimezone(timezone.utc)
        self.results: List[Dict[str, Any]] = []
        self.errors: List[str] = []
        self.report = ""

    def _skip_status(self, login: str) -> Optional[str]:
        if _same_login(login, self.config.bot_login) or login.lower().endswith("[bot]"):
            return "bot_owned"
        if login.lower() in self.config.maintainers:
            return "maintainer_owned"
        return None

    def _base_result(
        self, issue: Dict[str, Any], status: str, action: str, reason: str, assignee: str = ""
    ) -> Dict[str, Any]:
        return {
            "issue": issue.get("number"),
            "title": str(issue.get("title") or ""),
            "url": str(issue.get("html_url") or ""),
            "assignee": assignee,
            "action": action,
            "status": status,
            "reason": reason,
            "active_prs": [],
            "extension_requested": False,
        }

    def _audit_issue(
        self, issue: Dict[str, Any], open_prs: Sequence[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        labels = label_names(issue)
        assignee_objects = issue.get("assignees") or []
        assignees = issue_assignees(issue)
        number = issue.get("number")
        if not assignees:
            if "claimed" in labels:
                return [
                    self._base_result(
                        issue,
                        "orphan_claimed",
                        "remove-label",
                        "The claimed label has no assignee; remove the stale label.",
                    )
                ]
            if "needs-assignment" in labels:
                return [
                    self._base_result(
                        issue,
                        "needs_assignment",
                        "none",
                        "A contributor offer is waiting for maintainer review.",
                    )
                ]
            return []

        results: List[Dict[str, Any]] = []
        external: List[str] = []
        for login in assignees:
            skip = self._skip_status(login)
            if skip:
                reason = (
                    "Assigned to a maintainer; skipped."
                    if skip == "maintainer_owned"
                    else "Assigned to a bot account; skipped."
                )
                results.append(self._base_result(issue, skip, "none", reason, login))
            else:
                external.append(login)
        if not external:
            return results

        if not isinstance(number, int):
            raise GitHubError("Open issue has no numeric number.")
        comments = self.client.list_comments(number)
        timeline = self.client.list_timeline(number)
        for login in external:
            assignment_at = latest_assignment(timeline, login)
            if assignment_at is None:
                results.append(
                    self._base_result(
                        issue,
                        "no_assignment_event",
                        "none",
                        "No matching assignment event was found in the issue timeline; skipped.",
                        login,
                    )
                )
                continue
            decision = evaluate_claim(
                issue=issue,
                assignee=login,
                assignment_at=assignment_at,
                comments=comments,
                timeline=timeline,
                open_prs=open_prs,
                now=self.now,
                inactivity_hours=self.config.inactivity_hours,
                deadline_hours=self.config.deadline_hours,
                maintainers=self.config.maintainers,
                bot_login=self.config.bot_login,
            )
            if not decision.get("title") and issue.get("title"):
                decision["title"] = issue.get("title")
            if not decision.get("url") and issue.get("html_url"):
                decision["url"] = issue.get("html_url")
            results.append(decision)
        return results

    def run(self) -> List[Dict[str, Any]]:
        issues = [
            issue
            for issue in self.client.list_open_issues()
            if not issue.get("pull_request")
        ]
        open_prs = self.client.list_open_pull_requests()
        results: List[Dict[str, Any]] = []
        for issue in sorted(issues, key=lambda item: item.get("number") or 0):
            try:
                results.extend(self._audit_issue(issue, open_prs))
            except GitHubError as exc:
                results.append(self._base_result(issue, "error", "none", str(exc)))
                self.errors.append(str(exc))
        results.sort(
            key=lambda item: (
                item.get("issue") if isinstance(item.get("issue"), int) else 0,
                str(item.get("assignee") or ""),
            )
        )
        if not self.config.dry_run:
            for result in results:
                if result.get("action") == "none":
                    continue
                try:
                    result["outcome"] = self._apply(result)
                except GitHubError as exc:
                    result["outcome"] = "error"
                    result["error"] = str(exc)
                    self.errors.append(str(exc))
        self.results = results
        self.report = render_report(results, self.config, self.now, self.repo)
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            try:
                with open(summary_path, "a", encoding="utf-8") as summary:
                    summary.write(self.report + "\n")
            except OSError as exc:
                self.errors.append(f"Could not write GITHUB_STEP_SUMMARY: {exc}")
        return results

    def _apply(self, result: Dict[str, Any]) -> str:
        action = result["action"]
        number = result["issue"]
        assignee = str(result.get("assignee") or "")
        if action == "remove-label":
            fresh_issue = self.client.get_issue(number)
            if fresh_issue.get("state") not in (None, "open"):
                return "skipped_race"
            if issue_assignees(fresh_issue) or "claimed" not in label_names(fresh_issue):
                return "skipped_race"
            self.client.remove_label(number, "claimed")
            return "applied"
        if action not in ("remind", "release") or not assignee:
            return "none"

        fresh_issue = self.client.get_issue(number)
        if fresh_issue.get("state") not in (None, "open"):
            return "skipped_race"
        if not any(
            _same_login(existing, assignee) for existing in issue_assignees(fresh_issue)
        ):
            return "skipped_race"
        fresh_comments = self.client.list_comments(number)
        fresh_timeline = self.client.list_timeline(number)
        fresh_prs = self.client.list_open_pull_requests()
        fresh_assignment = latest_assignment(fresh_timeline, assignee)
        if fresh_assignment is None:
            return "skipped_race"
        fresh = evaluate_claim(
            issue=fresh_issue,
            assignee=assignee,
            assignment_at=fresh_assignment,
            comments=fresh_comments,
            timeline=fresh_timeline,
            open_prs=fresh_prs,
            now=self.now,
            inactivity_hours=self.config.inactivity_hours,
            deadline_hours=self.config.deadline_hours,
            maintainers=self.config.maintainers,
            bot_login=self.config.bot_login,
        )
        if fresh.get("action") != action:
            return "skipped_race"
        if action == "remind":
            self.client.add_comment(
                number,
                build_reminder_comment(
                    number,
                    assignee,
                    fresh_assignment,
                    self.config.inactivity_hours,
                    self.config.deadline_hours,
                    self.now,
                ),
            )
            return "applied"
        self.client.remove_assignee(number, assignee)
        after = self.client.get_issue(number)
        if not issue_assignees(after) and "claimed" in label_names(after):
            self.client.remove_label(number, "claimed")
        self.client.add_comment(
            number, build_release_comment(number, assignee, fresh_assignment)
        )
        return "applied"


def _format_row(result: Dict[str, Any]) -> str:
    parts = [f"#{result.get('issue')}"]
    assignee = result.get("assignee")
    if assignee:
        parts.append(f"@{assignee}")
    title = str(result.get("title") or "").strip()
    if title:
        parts.append(f"- {title[:140]}")
    details: List[str] = []
    if result.get("reason"):
        details.append(str(result["reason"]))
    if result.get("active_prs"):
        details.append("open PR " + ", ".join(f"#{pr}" for pr in result["active_prs"]))
    if result.get("assignment_at"):
        details.append(f"claimed {result['assignment_at']}")
    if result.get("last_activity_at") and result.get("last_activity_at") != result.get("assignment_at"):
        details.append(f"last activity {result['last_activity_at']}")
    if result.get("deadline_at") and result.get("status") in ("awaiting_response", "reminder_due"):
        details.append(f"deadline {result['deadline_at']}")
    if result.get("extension_requested"):
        details.append("extension requested")
    if result.get("outcome"):
        outcome = str(result["outcome"])
        if result.get("error"):
            outcome += f": {result['error']}"
        details.append(f"outcome: {outcome}")
    line = " ".join(parts)
    if details:
        line += " - " + "; ".join(item.rstrip(".") for item in details if item)
    return "- " + line + "."


def render_report(
    results: Sequence[Dict[str, Any]], config: ClaimConfig, now: datetime, repo: str
) -> str:
    counts = Counter(str(result.get("status") or "unknown") for result in results)
    active = counts["awaiting_progress"] + counts["active_pr"] + counts["waiting_maintainer"]
    skipped_owners = counts["maintainer_owned"] + counts["bot_owned"]
    external_total = len(results) - skipped_owners
    mode = "dry run (no changes made)" if config.dry_run else "live"
    lines = [
        "# StreamKit claim expiry audit" if config.dry_run else "# StreamKit claim expiry run",
        "",
        f"- Time (UTC): {format_time(now)}",
        f"- Repository: {repo}",
        f"- Mode: {mode}",
        f"- Thresholds: {_format_hours(config.inactivity_hours)}h inactivity reminder, "
        f"{_format_hours(config.deadline_hours)}h response window",
        f"- Summary: {external_total} external claim(s) audited, {skipped_owners} maintainer/bot claim(s) skipped; "
        f"active {active}, awaiting response {counts['awaiting_response']}, "
        f"eligible for reminder {counts['reminder_due']}, eligible for release {counts['release_due']}, "
        f"needs assignment {counts['needs_assignment']}, label cleanup {counts['orphan_claimed']}.",
    ]
    if not config.dry_run:
        outcomes = Counter(str(result.get("outcome") or "none") for result in results if result.get("action") != "none")
        lines.append(
            f"- Actions: applied {outcomes['applied']}, skipped after recheck {outcomes['skipped_race']}, "
            f"errors {outcomes['error']}."
        )
    lines.append("")

    sections = [
        (
            "Active claims",
            ("awaiting_progress", "active_pr", "waiting_maintainer"),
            "These claims have recent progress, an open pull request, or are waiting for maintainer feedback.",
        ),
        (
            "Awaiting response",
            ("awaiting_response",),
            "A reminder is active and the response window is still open.",
        ),
        (
            "Eligible for reminder",
            ("reminder_due",),
            "Inactive claims ready for a friendly reminder.",
        ),
        (
            "Eligible for release",
            ("release_due",),
            "Claims whose reminder window ended without response or progress.",
        ),
        ("Available for assignment", ("needs_assignment",), "Contributor offers waiting for maintainer review."),
        ("Label cleanup", ("orphan_claimed",), "Stale claimed labels with no assignee."),
        (
            "Skipped",
            ("maintainer_owned", "bot_owned", "no_assignment_event", "not_assigned", "closed"),
            "Claims not changed by this automation.",
        ),
        ("Needs attention", ("error",), "Errors encountered while auditing or updating."),
    ]
    seen: Set[str] = set()
    for heading, statuses, description in sections:
        rows = [result for result in results if result.get("status") in statuses]
        seen.update(statuses)
        lines.append(f"## {heading} ({len(rows)})")
        if rows:
            lines.append(f"_{description}_")
            lines.append("")
            lines.extend(_format_row(result) for result in rows)
        else:
            lines.append("- None")
        lines.append("")
    remaining = [result for result in results if result.get("status") not in seen]
    if remaining:
        lines.append(f"## Other ({len(remaining)})")
        lines.extend(_format_row(result) for result in remaining)
        lines.append("")
    lines.extend(
        [
            "Notes:",
            "- The assignment timeline timestamp is the baseline, not the issue creation date.",
            "- Reminder timestamps come only from trusted bot comments with a matching assignee and claim timestamp.",
            "- Comments are treated as data and never executed.",
            "- Active or draft pull requests and waiting-for-maintainer comments protect a claim from release.",
        ]
    )
    return "\n".join(lines) + "\n"


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "saftman/streamkit"))
    parser.add_argument("--token", default=None, help="GitHub token (defaults to GITHUB_TOKEN or GH_TOKEN)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=_env_bool("DRY_RUN", False),
        help="Audit only; do not post reminders or release claims",
    )
    parser.add_argument(
        "--inactivity-hours",
        type=float,
        default=_env_float("INACTIVITY_HOURS", 72.0),
        help="Hours without meaningful activity before a reminder (default 72)",
    )
    parser.add_argument(
        "--deadline-hours",
        type=float,
        default=_env_float("DEADLINE_HOURS", 48.0),
        help="Hours to respond after a reminder before release (default 48)",
    )
    parser.add_argument(
        "--maintainers",
        default=os.environ.get("CLAIM_MAINTAINERS", ""),
        help="Comma-separated maintainer logins in addition to the repository owner",
    )
    parser.add_argument("--bot-login", default=os.environ.get("CLAIM_BOT_LOGIN", DEFAULT_BOT_LOGIN))
    parser.add_argument("--now", default=None, help="Override current UTC time for local audits")
    parser.add_argument("--output", default=None, help="Optional path for the Markdown report")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        args = parse_args(argv)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.inactivity_hours <= 0 or args.deadline_hours <= 0:
        print("error: thresholds must be positive numbers", file=sys.stderr)
        return 2
    now = parse_time(args.now) if args.now else utcnow()
    if now is None:
        print("error: --now must be an ISO-8601 timestamp", file=sys.stderr)
        return 2
    token = args.token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        print("error: GitHub token required (GITHUB_TOKEN or GH_TOKEN)", file=sys.stderr)
        return 2
    owner = args.repo.split("/", 1)[0]
    maintainers = {owner.lower()}
    maintainers.update(
        item.strip().lower() for item in args.maintainers.split(",") if item.strip()
    )
    config = ClaimConfig(
        inactivity_hours=args.inactivity_hours,
        deadline_hours=args.deadline_hours,
        maintainers=frozenset(maintainers),
        bot_login=args.bot_login,
        dry_run=args.dry_run,
    )
    try:
        client = GitHubClient(
            args.repo,
            token,
            api_url=os.environ.get("GITHUB_API_URL", DEFAULT_API_URL),
        )
        manager = ClaimExpiryManager(client, args.repo, config, now=now)
        manager.run()
    except (GitHubError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(manager.report, end="")
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as handle:
                handle.write(manager.report)
        except OSError as exc:
            print(f"error: could not write report: {exc}", file=sys.stderr)
            return 1
    return 1 if manager.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
