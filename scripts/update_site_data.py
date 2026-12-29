#!/usr/bin/env python3
"""Generate public contributor and repository data for the project website.

Uses only the Python standard library in the default ``urllib`` transport. The
optional ``gh`` transport is for local development where the GitHub CLI is
authenticated. If a refresh fails, the existing JSON file is kept so the website
keeps its last verified data.
"""

from __future__ import annotations

import argparse
import json
import os
import stat as stat_module
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_contributors as contributors_lib  # noqa: E402

DEFAULT_REPO = "saftman/streamkit"
DEFAULT_OUTPUT = ROOT / "site" / "data" / "contributors.json"
API_ROOT = "https://api.github.com"
ROLES = {
    "saftman": "Founder & maintainer",
    "umarcodes": "Lead designer",
}


def _get_json(url: str, token: str) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "User-Agent": "streamkit-site-data",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def _gh_api(endpoint: str, payload: Optional[Dict[str, Any]] = None) -> Any:
    command = ["gh", "api", endpoint]
    if payload is not None:
        command.append("--input")
        command.append("-")
    result = subprocess.run(
        command,
        input=json.dumps(payload) if payload is not None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip()[:300] or "gh api failed")
    return json.loads(result.stdout)


def _fetch_merged_prs_gh(repo: str) -> List[Dict[str, Any]]:
    owner, name = repo.split("/", 1)
    nodes: List[Dict[str, Any]] = []
    cursor: Optional[str] = None
    while True:
        payload = {
            "query": contributors_lib.PULL_REQUEST_QUERY,
            "variables": {"owner": owner, "name": name, "cursor": cursor},
        }
        data = _gh_api("graphql", payload)
        if data.get("errors"):
            raise RuntimeError("GraphQL errors: " + json.dumps(data["errors"])[:300])
        repository = (data.get("data") or {}).get("repository")
        if repository is None:
            raise RuntimeError("GraphQL response missing repository")
        connection = repository["pullRequests"]
        nodes.extend(connection.get("nodes") or [])
        page_info = connection.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")
        if not cursor:
            break
    return nodes


def _is_human(entry: Dict[str, Any], api_type: Optional[str] = None) -> bool:
    login = str(entry.get("login") or "")
    if entry.get("is_bot") or api_type == "Bot":
        return False
    if login.endswith("[bot]") or login in ("github-actions", "dependabot"):
        return False
    return True


def build_payload(
    repo_data: Dict[str, Any],
    release_data: Optional[Dict[str, Any]],
    api_contributors: Iterable[Dict[str, Any]],
    merged_nodes: Iterable[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build the committed site payload from GitHub API data."""
    nodes = [node for node in merged_nodes if node.get("mergedAt")]
    rows = contributors_lib.aggregate_contributors(nodes)
    row_by_login = {str(row["login"]): row for row in rows}
    api_by_login = {
        str(entry.get("login")): entry
        for entry in api_contributors
        if entry.get("login")
    }
    logins = set(row_by_login) | set(api_by_login)
    people: List[Dict[str, Any]] = []
    for login in logins:
        row = row_by_login.get(login, {})
        api = api_by_login.get(login, {})
        combined = {
            "login": login,
            "is_bot": row.get("is_bot") or api.get("type") == "Bot",
        }
        if not _is_human(combined, api.get("type")):
            continue
        prs = list(row.get("prs") or [])
        issues = list(row.get("issues_list") or [])
        people.append(
            {
                "login": login,
                "avatar_url": api.get("avatar_url") or row.get("avatar_url") or f"https://github.com/{login}.png",
                "profile_url": api.get("html_url") or row.get("profile_url") or f"https://github.com/{login}",
                "contributions": int(api.get("contributions") or 0),
                "merged_prs": len(prs),
                "issues_patched": len(issues),
                "role": ROLES.get(login, "Contributor"),
                "is_bot": False,
                "is_founder": login == "saftman",
                "is_lead_designer": login == "umarcodes",
                "recent_prs": [
                    {
                        "number": pull.get("number"),
                        "title": pull.get("title") or "",
                        "url": pull.get("url") or "",
                        "merged_at": pull.get("merged_at") or "",
                    }
                    for pull in prs[:3]
                ],
            }
        )
    people.sort(
        key=lambda person: (
            0 if person["is_founder"] else 1,
            0 if person["is_lead_designer"] else 1,
            -person["merged_prs"],
            -person["contributions"],
            person["login"].lower(),
        )
    )
    issue_numbers = set()
    for row in rows:
        for issue in row.get("issues_list") or []:
            number = issue.get("number") if isinstance(issue, dict) else None
            if number is not None:
                issue_numbers.add(number)
    latest_merged = max((str(node.get("mergedAt") or "") for node in nodes), default="")
    latest_release = None
    if release_data:
        latest_release = {
            "tag_name": release_data.get("tag_name") or "",
            "name": release_data.get("name") or "",
            "url": release_data.get("html_url") or "",
            "published_at": release_data.get("published_at") or "",
        }
    return {
        "schema_version": 1,
        "updated_at": latest_merged[:10],
        "repository": {
            "full_name": repo_data.get("full_name") or DEFAULT_REPO,
            "html_url": repo_data.get("html_url") or f"https://github.com/{DEFAULT_REPO}",
            "description": repo_data.get("description") or "",
            "stars": int(repo_data.get("stargazers_count") or 0),
            "forks": int(repo_data.get("forks_count") or 0),
            "open_issues": int(repo_data.get("open_issues_count") or 0),
            "license": ((repo_data.get("license") or {}).get("spdx_id") or "MIT"),
            "default_branch": repo_data.get("default_branch") or "main",
            "latest_release": latest_release,
        },
        "totals": {
            "contributors": len(people),
            "merged_prs": len(nodes),
            "issues_patched": len(issue_numbers),
            "stars": int(repo_data.get("stargazers_count") or 0),
            "forks": int(repo_data.get("forks_count") or 0),
        },
        "roles": ROLES,
        "contributors": people,
    }


def fetch_remote(repo: str, token: str, transport: str) -> Dict[str, Any]:
    if transport == "gh":
        repo_data = _gh_api(f"repos/{repo}")
        try:
            release_data = _gh_api(f"repos/{repo}/releases/latest")
        except Exception:
            release_data = None
        api_contributors = _gh_api(f"repos/{repo}/contributors?per_page=100&anon=0")
        merged_nodes = _fetch_merged_prs_gh(repo)
    else:
        encoded = urllib.parse.quote(repo, safe="/")
        repo_data = _get_json(f"{API_ROOT}/repos/{encoded}", token)
        try:
            release_data = _get_json(f"{API_ROOT}/repos/{encoded}/releases/latest", token)
        except Exception:
            release_data = None
        api_contributors = _get_json(
            f"{API_ROOT}/repos/{encoded}/contributors?per_page=100&anon=0", token
        )
        merged_nodes = contributors_lib.fetch_merged_pull_requests(repo, token)
    return build_payload(repo_data, release_data, api_contributors, merged_nodes)


def write_json_atomic(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    handle, temp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.chmod(temp_name, stat_module.S_IRUSR | stat_module.S_IWUSR | stat_module.S_IRGRP | stat_module.S_IROTH)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY") or DEFAULT_REPO)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--transport", choices=("urllib", "gh"), default="urllib")
    args = parser.parse_args(argv)
    repo = contributors_lib.resolve_repo(args.repo)
    try:
        token = "" if args.transport == "gh" else contributors_lib.resolve_token()
        payload = fetch_remote(repo, token, args.transport)
        write_json_atomic(args.output, payload)
    except Exception as exc:
        existing_ok = False
        if args.output.is_file():
            try:
                existing = json.loads(args.output.read_text(encoding="utf-8"))
                existing_ok = isinstance(existing, dict) and bool(existing.get("contributors"))
            except Exception:
                existing_ok = False
        if existing_ok:
            print(f"warning: keeping existing site data ({type(exc).__name__}: {exc})", file=sys.stderr)
            return 0
        print(f"error: could not generate site data ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1
    print(
        f"Wrote {args.output}: {payload['totals']['contributors']} contributors, "
        f"{payload['totals']['merged_prs']} merged PRs, {payload['totals']['stars']} stars"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
