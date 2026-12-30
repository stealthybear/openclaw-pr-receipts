"""Were the lines behind each new blocker already there at the earlier reviews?

    trace_lines.py data/merged.jsonl out.csv [cache-folder]

For every P0-P2 that first appears in a repeat review, compares the cited lines in the reviewed
commit with the same file at the previous and at the first reviewed commit. Reads the files from
raw.githubusercontent.com (about 8,000) and keeps them in the cache folder."""

import csv
import difflib
import hashlib
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import BLOCKING, REPO, read_jsonl

FIELDS = ["number", "round", "at", "priority", "title", "path", "line_from", "line_to", "sha", "previous_sha", "first_sha", "reworded", "vs_previous", "vs_first"]  # fmt: skip
FAILED = object()
CACHE = Path(sys.argv[3] if len(sys.argv) > 3 else "cache")


def words(title):
    return re.sub("[^a-z0-9]+", " ", title.lower()).strip()


def cited(finding):
    if not finding["cites"]:
        return None
    path, lines = finding["cites"].rsplit(":", 1)
    first, _, last = lines.partition("-")
    return path, int(first), int(last or first)


def new_blockers(pr):
    """Blockers no earlier review listed. "reworded": a similar title, or within 15 lines of an
    earlier finding in the same file, so probably the same problem again; the issue leaves these out."""
    reviews, titles, places = pr["reviews"], [], []
    for i, review in enumerate(reviews):
        for f in review["findings"]:
            title, place = words(f["title"]), cited(f)
            if i and f["priority"] in BLOCKING and title not in titles:
                reworded = any(
                    difflib.SequenceMatcher(None, title, t).ratio() > 0.75 for t in titles
                ) or (
                    place and any(place[0] == q[0] and abs(place[1] - q[1]) <= 15 for q in places)
                )
                yield {"number": pr["number"], "round": i + 1, "at": review["at"],
                       "priority": f["priority"], "title": f["title"], "place": place,
                       "sha": review["sha"], "previous_sha": reviews[i - 1]["sha"],
                       "first_sha": reviews[0]["sha"], "reworded": int(bool(reworded))}  # fmt: skip
        for f in review["findings"]:
            titles.append(words(f["title"]))
            if place := cited(f):
                places.append(place)


def source(sha, path):
    """The file at a commit; None if it didn't exist, FAILED if it couldn't be read."""
    file = CACHE / hashlib.sha1((sha + path).encode()).hexdigest()
    if file.exists():
        text = file.read_text(errors="replace")
        return None if text == "\0MISSING" else text
    url = f"https://raw.githubusercontent.com/{REPO}/{sha}/{urllib.parse.quote(path)}"
    for attempt in range(3):
        try:
            text = urllib.request.urlopen(url, timeout=30).read().decode("utf8", "replace")
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                text = "\0MISSING"
                break
        except OSError:
            pass
        time.sleep(2 * (attempt + 1))
    else:
        return FAILED
    part = file.with_name(f"{file.name}.{threading.get_ident()}")
    part.write_text(text)
    part.replace(file)  # whole files only: another thread may be reading this one
    return None if text == "\0MISSING" else text


def compare(old_sha, new_sha, path, first, last):
    old, new = source(old_sha, path), source(new_sha, path)
    if old is FAILED or new is FAILED or new is None:
        return "unknown"
    if old is None:  # the file is new, unless the whole commit is gone after a force-push
        return "changed" if isinstance(source(old_sha, "package.json"), str) else "unknown"
    if old == new:
        return "file identical"
    a, b = old.split("\n"), new.split("\n")
    if last > len(b):
        return "unknown"
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    kept = any(tag == "equal" and j1 <= first - 1 and last <= j2 for tag, _, _, j1, j2 in blocks)
    return "lines identical" if kept else "changed"


def trace(row):
    place = row.pop("place")
    row["path"], row["line_from"], row["line_to"] = place or ("", "", "")
    if not place:
        return row | {"vs_previous": "unknown", "vs_first": "unknown"}
    for field, sha in (("vs_previous", "previous_sha"), ("vs_first", "first_sha")):
        row[field] = compare(row[sha], row["sha"], *place)
    return row


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    found = [
        f
        for pr in read_jsonl(sys.argv[1])
        if len(pr["reviews"] or []) > 1
        for f in new_blockers(pr)
    ]
    with ThreadPoolExecutor(16) as pool, open(sys.argv[2], "w", newline="") as out:
        table = csv.DictWriter(out, FIELDS, lineterminator="\n")
        table.writeheader()
        table.writerows(pool.map(trace, found))
