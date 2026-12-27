#!/usr/bin/env python3
"""Regenerate the contributor tables in README.md and CONTRIBUTORS.md.

The tables are built from merged pull requests and the issues linked to them
with closing references (for example ``Fixes #12``). Only the Python standard
library and the GitHub GraphQL API are used.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
START_MARKER = "<!-- contributors:start -->"
END_MARKER = "<!-- contributors:end -->"
GRAPHQL_URL = "https://api.github.com/graphql"
DEFAULT_REPO = "saftman/streamkit"
RECENT_PR_LIMIT = 5
ISSUE_LINK_LIMIT = 5

PULL_REQUEST_QUERY = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: MERGED, first: 100, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        number
        title
        url
        headRefName
        mergedAt
        author {
          login
          avatarUrl
          url
        }
        closingIssuesReferences(first: 20) {
          nodes {
            number
            title
            url
          }
        }
      }
    }
  }
}
"""


def resolve_token(explicit: Optional[str] = None) -> str:
    for value in (explicit, os.environ.get("GITHUB_TOKEN"), os.environ.get("GH_TOKEN")):
        if value and value.strip():
            return value.strip()
    raise RuntimeError("Set GITHUB_TOKEN or GH_TOKEN to a token that can read the repository.")


def resolve_repo(explicit: Optional[str] = None) -> str:
    repo = (explicit or os.environ.get("GITHUB_REPOSITORY") or DEFAULT_REPO).strip()
    if repo.count("/") != 1 or not all(part.strip() for part in repo.split("/")):
        raise ValueError(f"Repository must be in owner/name form, got {repo!r}")
    return repo


def fetch_merged_pull_requests(repo: str, token: str) -> List[Dict[str, Any]]:
    owner, name = repo.split("/", 1)
    nodes: List[Dict[str, Any]] = []
    cursor: Optional[str] = None

    while True:
        payload = {
            "query": PULL_REQUEST_QUERY,
            "variables": {"owner": owner, "name": name, "cursor": cursor},
        }
        request = urllib.request.Request(
            GRAPHQL_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "streamkit-contributors",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"GitHub API request failed ({exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"GitHub API request failed: {exc}") from exc

        if data.get("errors"):
            raise RuntimeError("GitHub API returned errors: " + json.dumps(data["errors"])[:500])

        repository = (data.get("data") or {}).get("repository")
        if not repository:
            raise RuntimeError("GitHub API response did not include the repository.")

        connection = repository["pullRequests"]
        nodes.extend(connection.get("nodes") or [])
        page_info = connection.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")
        if not cursor:
            break

    return nodes


def aggregate_contributors(nodes: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group merged pull requests by author and count linked closing issues."""
    by_login: Dict[str, Dict[str, Any]] = {}

    for pull in nodes:
        if not pull.get("mergedAt"):
            continue
        author = pull.get("author") or {}
        login = author.get("login") or "ghost"
        # Counting our own refresh would cause another table change every night.
        if login in ("github-actions", "github-actions[bot]") and (
            pull.get("headRefName") or ""
        ).startswith("automation/contributors-"):
            continue
        profile_url = author.get("url") or f"https://github.com/{login}"
        entry = by_login.setdefault(
            login,
            {
                "login": login,
                "avatar_url": author.get("avatarUrl") or f"https://github.com/{login}.png?size=64",
                "profile_url": profile_url,
                "prs": [],
                "issues": {},
                "is_bot": login.endswith("[bot]") or "/apps/" in profile_url,
            },
        )
        entry["prs"].append(
            {
                "number": pull.get("number"),
                "title": pull.get("title") or "",
                "url": pull.get("url") or "",
                "merged_at": pull.get("mergedAt") or "",
            }
        )
        closing = pull.get("closingIssuesReferences") or {}
        for issue in closing.get("nodes") or []:
            number = issue.get("number")
            if number is None:
                continue
            entry["issues"][number] = {
                "number": number,
                "title": issue.get("title") or "",
                "url": issue.get("url") or "",
            }

    rows: List[Dict[str, Any]] = []
    for entry in by_login.values():
        entry["prs"].sort(key=lambda item: item["merged_at"], reverse=True)
        entry["issues_list"] = sorted(
            entry.pop("issues").values(), key=lambda item: item["number"], reverse=True
        )
        rows.append(entry)

    rows.sort(
        key=lambda entry: (
            1 if entry["is_bot"] else 0,
            -len(entry["issues_list"]),
            -len(entry["prs"]),
            entry["login"].lower(),
        )
    )
    return rows


def _issue_links(issues: Sequence[Dict[str, Any]]) -> str:
    if not issues:
        return "0"
    shown = issues[:ISSUE_LINK_LIMIT]
    links = ", ".join(
        f'<a href="{html.escape(str(issue["url"]), quote=True)}">#{issue["number"]}</a>'
        for issue in shown
    )
    extra = len(issues) - len(shown)
    suffix = f" +{extra}" if extra > 0 else ""
    return f"{len(issues)}<br><sub>{links}{suffix}</sub>"


def _recent_pr_links(prs: Sequence[Dict[str, Any]]) -> str:
    if not prs:
        return "—"
    shown = prs[:RECENT_PR_LIMIT]
    links = " · ".join(
        f'<a href="{html.escape(str(pull["url"]), quote=True)}">#{pull["number"]}</a>'
        for pull in shown
    )
    extra = len(prs) - len(shown)
    if extra > 0:
        links += f" · +{extra} more"
    return links


def render_block(
    contributors: Sequence[Dict[str, Any]],
    latest_merged_at: Optional[str] = None,
) -> str:
    """Render the generated Markdown block without the surrounding markers."""
    if latest_merged_at:
        through = str(latest_merged_at)[:10]
    else:
        through = "unknown"
    lines = [
        f"_Generated automatically from merged pull requests through {through}. "
        "\"Issues patched\" counts unique issues linked with closing references such as `Fixes #12`._",
        "",
        "| Contributor | Merged PRs | Issues patched | Recent merged PRs |",
        "| --- | ---: | ---: | --- |",
    ]
    for entry in contributors:
        raw_login = entry["login"]
        if entry["is_bot"] and not raw_login.endswith("[bot]"):
            raw_login += "[bot]"
        login = html.escape(raw_login)
        display = login if entry["is_bot"] else "@" + login
        avatar_url = html.escape(str(entry["avatar_url"]), quote=True)
        profile_url = html.escape(str(entry["profile_url"]), quote=True)
        who = f'<img src="{avatar_url}" width="32" height="32" alt=""> <a href="{profile_url}">{display}</a>'
        lines.append(
            "| %s | %d | %s | %s |"
            % (
                who,
                len(entry["prs"]),
                _issue_links(entry["issues_list"]),
                _recent_pr_links(entry["prs"]),
            )
        )
    return "\n".join(lines)


def replace_generated_block(text: str, block: str, path: str = "file") -> str:
    start = text.find(START_MARKER)
    end = text.find(END_MARKER)
    if start == -1 or end == -1 or end < start:
        raise ValueError(f"{path}: missing {START_MARKER} / {END_MARKER} markers")
    if text.count(START_MARKER) != 1 or text.count(END_MARKER) != 1:
        raise ValueError(f"{path}: markers must appear exactly once")
    replacement = f"{START_MARKER}\n{block.strip()}\n{END_MARKER}"
    return text[:start] + replacement + text[end + len(END_MARKER) :]


def update_file(path: Path, block: str, *, check: bool) -> bool:
    original = path.read_text(encoding="utf-8")
    updated = replace_generated_block(original, block, str(path))
    if updated == original:
        return False
    if not check:
        path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=None, help="GitHub repository in owner/name form")
    parser.add_argument("--root", default=str(ROOT), help="Repository root containing README.md and CONTRIBUTORS.md")
    parser.add_argument("--check", action="store_true", help="Fail if the generated tables are out of date")
    args = parser.parse_args(argv)

    try:
        token = resolve_token()
        repo = resolve_repo(args.repo)
        nodes = fetch_merged_pull_requests(repo, token)
        contributors = aggregate_contributors(nodes)
        merged_dates = [node.get("mergedAt") for node in nodes if node.get("mergedAt")]
        block = render_block(contributors, max(merged_dates) if merged_dates else None)

        root = Path(args.root)
        changed = []
        for name in ("README.md", "CONTRIBUTORS.md"):
            if update_file(root / name, block, check=args.check):
                changed.append(name)

        if args.check:
            if changed:
                print("Contributor tables are out of date: " + ", ".join(changed), file=sys.stderr)
                return 1
            print("Contributor tables are up to date.")
            return 0

        if changed:
            print("Updated: " + ", ".join(changed))
        else:
            print("Contributor tables are already up to date.")
        return 0
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
