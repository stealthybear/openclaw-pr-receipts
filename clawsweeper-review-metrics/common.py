"""Shared by the scripts here: GitHub access through `gh`, and how a ClawSweeper review is read."""

import json
import re
import subprocess
import time

REPO = "openclaw/openclaw"
BOT = "clawsweeper"
START = "2026-12-15"
CUT = "2026-12-23T12:00:00Z"  # "before" and "after" in the issue
BLOCKING = ("P0", "P1", "P2")
MAINTAINER = {"OWNER", "MEMBER", "COLLABORATOR"}  # GitHub's authorAssociation
AUTHORS_OF_ISSUE = {"stealthybear", "ts-sso"}

VERDICT = re.compile(r"clawsweeper-verdict:(\S+) item=(\d+) sha=(\w+)([^>]*)")
FINDING = re.compile(r"^\s*- \[ \] \*\*(.+?) \((P[0-3])\)\*\*(.*)$", re.MULTILINE)
REVIEWED_AT = re.compile(r"reviewed_at=(\S+)")
CITED = re.compile(r"`([\w./@+\-\[\]()]+\.\w+:\d+(?:-\d+)?)")  # `path/file.ts:12-34`


def graphql(query, tries=4):
    for attempt in range(tries):
        run = subprocess.run(
            ["gh", "api", "graphql", "-f", "query=" + query], capture_output=True, text=True
        )
        try:
            answer = json.loads(run.stdout)
        except ValueError:
            answer = {}
        if answer.get("data") and not answer.get("errors"):
            return answer["data"]
        time.sleep(5 * (attempt + 1))
    raise SystemExit("GitHub query failed: " + (run.stderr or run.stdout)[:300])


def group(login, association):
    if (login or "").lower() in AUTHORS_OF_ISSUE:
        return "ours"
    return "maintainer" if association in MAINTAINER else "external"


def parse_review(text, fallback_time):
    """One version of the bot's comment as a review, or None if it holds no verdict. A finding keeps
    its title and the first file and lines it cites; its full text is in the PR on GitHub."""
    m = VERDICT.search(text or "")
    if not m:
        return None
    at = REVIEWED_AT.search(m[4])
    findings = [
        {"priority": p, "title": t, "cites": c[1] if (c := CITED.search(x)) else None}
        for t, p, x in FINDING.findall(text)
    ]
    return {"at": at[1] if at else fallback_time, "verdict": m[1], "sha": m[3],
            "item": int(m[2]), "findings": findings}  # fmt: skip


def read_jsonl(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    with open(path, "w") as f:
        f.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
