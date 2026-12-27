"""Reconcile PR metadata labels without comments or review decisions."""

import json
import re
import sys
from pathlib import Path


SIZE_LABELS = ("size/XS", "size/S", "size/M", "size/L")
MANAGED_LABELS = set(SIZE_LABELS) | {
    "size/XL", "first-contribution", "has-linked-issue",
    "needs-linked-issue", "needs-description", "needs-tests",
}
ISSUE_REFERENCE = re.compile(
    r"(?<![\w/])(?:closes?|closed|fix(?:e[sd])?|resolves?|resolved|refs?)"
    r"\s+#([1-9]\d*)\b",
    re.IGNORECASE,
)


def body_without_examples(body):
    """Keep actual prose and references. Ignore the template and quoted examples."""
    body = re.sub(r"<!--.*?(?:-->|$)", "", body, flags=re.DOTALL)
    body = re.sub(r"^\s*```[^\n]*\n.*?(?:^\s*```[^\n]*|\Z)", "", body,
                  flags=re.MULTILINE | re.DOTALL)
    return "\n".join(line for line in body.splitlines() if not line.lstrip().startswith(">"))


def label_changes(pr):
    if pr["state"] != "open" or pr["user"]["type"] != "User":
        return
    current = {item["name"] for item in pr["labels"]}
    changed = pr["additions"] + pr["deletions"]
    # Keep one size label. The largest PRs share L so no custom labels need creating.
    size = next((name for limit, name in zip((20, 100, 300), SIZE_LABELS) if changed <= limit), "size/L")
    desired = {size}
    if pr["author_association"] in {"FIRST_TIMER", "FIRST_TIME_CONTRIBUTOR"}:
        desired.add("first-contribution")
    body = body_without_examples(pr.get("body") or "")
    if any(int(ref) != pr["number"] for ref in ISSUE_REFERENCE.findall(pr["title"] + "\n" + body)):
        desired.add("has-linked-issue")
    elif not pr["draft"] and pr.get("base", {}).get("ref") == "main":
        desired.add("needs-linked-issue")

    for label in sorted(desired - current):
        yield "add", label
    for label in sorted((current & MANAGED_LABELS) - desired):
        yield "remove", label


if __name__ == "__main__":
    pr = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    for change in label_changes(pr):
        print(*change)
