"""Reconcile assignment labels. Only a maintainer can confirm an offer."""
import json
import re
import sys
from pathlib import Path


OFFER = re.compile(
    r"^/claim\b|\b(?:i(?:'d| would) (?:like|love) to (?:claim|take|work on|tackle)"
    r"|(?:can|could|may) i (?:take|claim|work on|tackle)"
    r"|(?:please|can you|could you) assign|assign (?:this )?(?:issue )?to me"
    r"|claiming this (?:one|issue))\b",
    re.MULTILINE,
)


def label_changes(event, issue):
    current = {label["name"] for label in issue["labels"]}
    desired = current & {"needs-assignment", "claimed"}
    if issue["state"] != "open":
        desired.clear()
    elif issue["assignees"]:
        desired = {"claimed"}
    else:
        desired.discard("claimed")
        body = event.get("comment", {}).get("body", "").lower().replace("\u2019", "'")
        if OFFER.search(body):
            desired.add("needs-assignment")
    for label in sorted(desired - current):
        yield "add", label
    for label in sorted((current & {"needs-assignment", "claimed"}) - desired):
        yield "remove", label


if __name__ == "__main__":
    data = [json.loads(Path(path).read_text(encoding="utf-8")) for path in sys.argv[1:]]
    for change in label_changes(*data):
        print(*change)
