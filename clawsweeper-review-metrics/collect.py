"""Collect the raw data again from GitHub (public data, needs a logged-in `gh`). Read only.

    collect.py opened 2026-12-15 2026-12-29 out.csv
    collect.py merged 2026-12-17 2026-12-29 out.jsonl

`opened`: every PR opened in the window, with how many versions ClawSweeper's review comment has.
`merged`: every merged PR with its last review and every earlier version of that comment.
Hours of GitHub API quota for a full run. Later reviews and deleted comments will shift the counts."""

import csv
import json
import sys
from datetime import date, timedelta

from common import BOT, REPO, graphql, group, parse_review, write_jsonl

SEARCH = """{ search(type: ISSUE, first: 25, query: %s, after: %s) {
  issueCount pageInfo { hasNextPage endCursor }
  nodes { ... on PullRequest { %s } } } }"""
HISTORY = """{ node(id: %s) { ... on IssueComment { userContentEdits(first: 40, after: %s) {
  pageInfo { hasNextPage endCursor } nodes { editedAt diff } } } } }"""
OPENED = """number createdAt additions deletions author { login } authorAssociation
  comments(first: 20) { nodes { author { login } body userContentEdits(first: 1) { totalCount } } }"""
MERGED = """number mergedAt headRefOid author { login } authorAssociation
  comments(first: 20) { nodes { id updatedAt author { login } body } }"""


def search(kind, first, last, fields):
    """Six-hour slices keep each search under GitHub's limit of 1,000 results."""
    day = date.fromisoformat(first)
    while day <= date.fromisoformat(last):
        for hour in range(0, 24, 6):
            window = f"{day}T{hour:02d}:00:00Z..{day}T{hour + 5:02d}:59:59Z"
            query = json.dumps(f"repo:{REPO} is:pr {kind}:{window}")
            after, found, page = "null", 0, None
            while page is None or page["pageInfo"]["hasNextPage"]:
                page = graphql(SEARCH % (query, after, fields))["search"]
                after = json.dumps(page["pageInfo"]["endCursor"])
                found += len(page["nodes"])
                yield from page["nodes"]
            if found != page["issueCount"]:
                print(f"{window}: got {found} of {page['issueCount']}", file=sys.stderr)
        day += timedelta(days=1)


def login(item):
    return (item["author"] or {}).get("login")


def bot_reviews(pr, time_field=None):
    """The bot's comments on this PR that hold a verdict about it, with the parsed review."""
    for comment in pr["comments"]["nodes"]:
        if login(comment) == BOT:
            review = parse_review(comment["body"], comment.get(time_field))
            if review and review.pop("item") == pr["number"]:
                yield comment, review


def opened(first, last, out):
    with open(out, "w", newline="") as f:
        table = csv.writer(f, lineterminator="\n")
        table.writerow(["number", "created_at", "group", "lines_changed", "comment_versions"])
        for pr in search("created", first, last, OPENED):
            edits = [c["userContentEdits"]["totalCount"] for c, _ in bot_reviews(pr)]
            table.writerow([pr["number"], pr["createdAt"], group(login(pr), pr["authorAssociation"]),
                            pr["additions"] + pr["deletions"], max(edits, default="")])  # fmt: skip


def history(comment_id):
    """Every review the comment ever showed, oldest first (GitHub keeps each edited version)."""
    reviews, after, page = {}, "null", None
    while page is None or page["pageInfo"]["hasNextPage"]:
        comment = graphql(HISTORY % (json.dumps(comment_id), after))["node"]
        page = comment["userContentEdits"]
        after = json.dumps(page["pageInfo"]["endCursor"])
        for edit in page["nodes"]:
            if review := parse_review(edit["diff"], edit["editedAt"]):
                review.pop("item")
                reviews[review["at"]] = review
    return [reviews[at] for at in sorted(reviews)]


def merged(first, last, out):
    rows = []
    for pr in search("merged", first, last, MERGED):
        if login(pr) == BOT:
            continue
        found = list(bot_reviews(pr, "updatedAt"))
        rows.append({"number": pr["number"], "merged_at": pr["mergedAt"],
                     "group": group(login(pr), pr["authorAssociation"]), "head_sha": pr["headRefOid"],
                     "final_review": found[-1][1] if found else None,
                     "reviews": history(found[0][0]["id"]) if found else None})  # fmt: skip
    write_jsonl(out, rows)


if __name__ == "__main__":
    {"opened": opened, "merged": merged}[sys.argv[1]](*sys.argv[2:5])
