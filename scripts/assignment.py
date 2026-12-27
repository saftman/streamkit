"""Reconcile assignment labels. Only a maintainer can confirm an offer."""
import json
import re
import sys
from pathlib import Path


OFFER = re.compile(
    r"^/claim\b|\b(?:i(?:'d| would) (?:like|love) to (?:claim|take(?= (?:this\b|it\b|#))|work on|tackle)"
    r"|(?:can|could|may) i (?:take(?= (?:this\b|it\b|#))|claim|work on|tackle)"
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
        body = re.sub(r"<!--.*?(?:-->|$)", "", body, flags=re.DOTALL)
        body = re.sub(r"^\s*```[^\n]*\n.*?(?:^\s*```[^\n]*|\Z)", "", body,
                      flags=re.MULTILINE | re.DOTALL)
        body = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith(">"))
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
