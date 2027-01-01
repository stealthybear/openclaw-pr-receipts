"""Every review of every PR opened in a window, open PRs included (public data, needs `gh`). Read only.

    collect_daily.py 2026-12-15 2026-12-29 out.jsonl [texts.jsonl]

Rerunning continues where it stopped. texts.jsonl also keeps each review's full text, for judging
findings. Waits when less than 1,500 of the hourly GitHub GraphQL allowance is left."""

import json
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from collect import bot_reviews, login, search
from common import BOT, graphql, group, parse_review, read_jsonl

FIELDS = """number createdAt mergedAt state additions deletions author { login } authorAssociation
  comments(first: 20) { nodes { id createdAt updatedAt author { login } body } }"""
EDITS = """{ nodes(ids: %s) { ... on IssueComment { id
  userContentEdits(first: 40) { pageInfo { hasNextPage endCursor } nodes { editedAt diff } } } } }"""
MORE = """{ node(id: %s) { ... on IssueComment { userContentEdits(first: 40, after: %s) {
  pageInfo { hasNextPage endCursor } nodes { editedAt diff } } } } }"""


def wait_for_allowance():
    while True:
        run = subprocess.run(["gh", "api", "rate_limit", "--jq", ".resources.graphql.remaining"],
                             capture_output=True, text=True)  # fmt: skip
        if run.stdout.strip().isdigit() and int(run.stdout) > 1500:
            return
        time.sleep(120)


def versions(ids):
    """{comment id: [(time, text)]}, every version of each comment."""
    found = {}
    for comment in graphql(EDITS % json.dumps(ids))["nodes"]:
        page = comment["userContentEdits"]
        edits = list(page["nodes"])
        while page["pageInfo"]["hasNextPage"]:
            cursor = json.dumps(page["pageInfo"]["endCursor"])
            page = graphql(MORE % (json.dumps(comment["id"]), cursor))["node"]["userContentEdits"]
            edits += page["nodes"]
        found[comment["id"]] = [(e["editedAt"], e["diff"]) for e in edits]
    return found


def save(prs, out, texts):
    """One line per PR. A comment never edited has no versions, only its text."""
    comments = {}
    for pr in prs:
        comments[pr["number"]] = next((c for c, _ in bot_reviews(pr, "updatedAt")), None)
    ids = [c["id"] for c in comments.values() if c]
    edits = versions(ids) if ids else {}
    for pr in prs:
        reviews, comment = {}, comments[pr["number"]]
        for at, text in (edits[comment["id"]] or [(comment["createdAt"], comment["body"])]) if comment else []:  # fmt: skip
            review = parse_review(text, at)
            if review and review.pop("item") == pr["number"]:
                reviews[review["at"]] = review
                if texts:
                    row = {"number": pr["number"], "at": review["at"], "text": text}
                    texts.write(json.dumps(row, ensure_ascii=False) + "\n")
        row = {"number": pr["number"], "created_at": pr["createdAt"], "merged_at": pr["mergedAt"],
               "group": group(login(pr), pr["authorAssociation"]),
               "lines_changed": pr["additions"] + pr["deletions"],
               "reviews": [reviews[at] for at in sorted(reviews)]}  # fmt: skip
        out.write(json.dumps(row, ensure_ascii=False) + "\n")
    out.flush()


def main(first, last, out_path, texts_path=None):
    done = {r["number"] for r in read_jsonl(out_path)} if Path(out_path).exists() else set()
    texts = open(texts_path, "a") if texts_path else None
    with open(out_path, "a") as out:
        day = date.fromisoformat(first)
        while day <= date.fromisoformat(last):
            batch = []
            for pr in search("created", str(day), str(day), FIELDS):
                if pr["number"] in done or login(pr) == BOT:
                    continue
                batch.append(pr)
                if len(batch) == 10:
                    wait_for_allowance()
                    save(batch, out, texts)
                    batch = []
            if batch:
                save(batch, out, texts)
            print(day, "done", flush=True)
            day += timedelta(days=1)


if __name__ == "__main__":
    main(*sys.argv[1:])
