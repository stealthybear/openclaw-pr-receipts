"""Recompute every figure in the issue from data/ and compare it with what the issue says.

Needs only Python 3.10+. Prints one line per figure; exits 1 if any differs."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from common import BLOCKING, CUT, START, read_jsonl

DATA = Path(__file__).parent / "data"
SIZES = (50, 200, 800, float("inf"))  # under 50, 50-199, 200-799, 800+ changed lines
failures = 0


def check(what, got, expected):
    global failures
    failures += got != expected
    print(f"{'ok  ' if got == expected else 'DIFF'} {what}: {got}"
          + ("" if got == expected else f"  (issue: {expected})"))  # fmt: skip


def pct(part, whole, digits=0):
    return round(100 * part / whole, digits) if digits else round(100 * part / whole)


def rows(name):
    with open(DATA / name, newline="") as f:
        return list(csv.DictReader(f))


def period(time):
    """Long-running PRs also have reviews from before 15 December; those are left out."""
    return "early" if time < START else "before" if time < CUT else "after"


def size(pr):
    return next(i for i, top in enumerate(SIZES) if int(pr["lines_changed"]) < top)


def blockers(review):
    return [f for f in review["findings"] if f["priority"] in BLOCKING]


# PRs opened 15-26 December that got a review.
# The bot edits one comment per PR, so its versions are the reviews. GitHub counts the original as
# a version once there is an edit, and gives 0 for a comment never edited: that is one review.
opened = rows("opened.csv")
check("PRs opened 15-29 December", len(opened), 9848)
seen = [p for p in opened if p["comment_versions"] and p["created_at"] < "2026-12-27"]
for p in seen:
    p["reviews"] = max(1, int(p["comment_versions"]))
per = {w: [p for p in seen if period(p["created_at"]) == w] for w in ("before", "after")}
count = {w: [p["reviews"] for p in per[w]] for w in per}


def share(reviews, least, digits=0):
    return pct(sum(r >= least for r in reviews), len(reviews), digits)


check("reviewed PRs", [len(count[w]) for w in per], [4708, 1399])
check("average reviews", [round(mean(count[w]), 1) for w in per], [2.0, 3.9])
check("median reviews", [median(count[w]) for w in per], [1, 2])
check("% with 5+ reviews", [share(count[w], 5) for w in per], [7, 22])
check("% with 10+ reviews", [share(count[w], 10, 1) for w in per], [1.8, 8.9])
for i, (name, expected) in enumerate(
    (("under 50", [1.3, 1.6]), ("50-199", [1.7, 2.4]), ("200-799", [2.5, 4.9]), ("800+", [4.9, 13.1]))
):  # fmt: skip
    got = [round(mean(p["reviews"] for p in per[w] if size(p) == i), 1) for w in per]
    check(f"average reviews, {name} lines", got, expected)

# The later average if the later PRs had the earlier mix of author group and size.
cells = {w: defaultdict(list) for w in per}
for w in per:
    for p in per[w]:
        cells[w][p["group"], size(p)].append(p["reviews"])
usable = [c for c in cells["before"] if cells["after"][c]]
weight = sum(len(cells["before"][c]) for c in usable)
adjusted = sum(len(cells["before"][c]) * mean(cells["after"][c]) for c in usable) / weight
check("average after, adjusted for author and size", round(adjusted, 1), 3.4)

# PRs merged 17-29 December.
merged = [p for p in read_jsonl(DATA / "merged.jsonl") if p["final_review"]]


def reviews_of(pr):
    """All reviews of a PR; a comment never edited has no history, only its final text."""
    return pr["reviews"] or [pr["final_review"]]


for who, expected in (
    ("maintainer", [(14, 1990), (50, 1401)]),
    ("external", [(20, 566), (43, 282)]),
):
    got = []
    for w in ("before", "after"):
        first = [reviews_of(p)[0] for p in merged if p["group"] == who]
        first = [r for r in first if period(r["at"]) == w]
        got.append((pct(sum(bool(blockers(r)) for r in first), len(first)), len(first)))
    check(f"% of first reviews with a P0-P2, {who}s", got, expected)

got = []
for w in ("before", "after"):
    final = [p for p in merged if p["group"] == "maintainer" and period(p["merged_at"]) == w
             and p["final_review"]["sha"] == p["head_sha"]]  # fmt: skip
    still_open = sum(bool(blockers(p["final_review"])) for p in final)
    got.append((still_open, len(final), pct(still_open, len(final))))
check("maintainer PRs merged with a P0-P2 open", got, [(20, 1683, 1), (218, 1229, 18)])

# New blockers in repeat reviews (traced to lines by trace_lines.py).
repeats = Counter(period(r["at"]) for p in merged for r in (p["reviews"] or [])[1:])
new = [f for f in rows("later_findings.csv") if f["reworded"] == "0"]
known = {(p["number"], i) for p in merged for i in range(2, len(p["reviews"] or []) + 1)}
check("new blockers outside those repeat reviews",
      sum((int(f["number"]), int(f["round"])) not in known for f in new), 0)  # fmt: skip
by = {w: [f for f in new if period(f["at"]) == w] for w in per}
check("new blockers and repeat reviews", [(len(by[w]), repeats[w]) for w in per],
      [(371, 1868), (2148, 3300)])  # fmt: skip
check(
    "new blockers per repeat review", [round(len(by[w]) / repeats[w], 2) for w in per], [0.2, 0.65]
)


def unchanged(findings, since):
    known = [f for f in findings if f[since] != "unknown"]
    return pct(sum(f[since].endswith("identical") for f in known), len(known))


check(
    "% on lines unchanged since previous review",
    [unchanged(by[w], "vs_previous") for w in per],
    [50, 46],
)
check(
    "% on lines unchanged since first review", [unchanged(by[w], "vs_first") for w in per], [33, 23]
)
check("% whose lines could not be traced",
      [pct(sum(f["vs_previous"] == "unknown" for f in by[w]), len(by[w])) for w in per], [18, 4])  # fmt: skip
traced = [f for f in by["before"] if f["vs_previous"] != "unknown"]
same = sum(f["vs_previous"].endswith("identical") for f in traced)
check("lowest and highest possible % unchanged before, counting the untraced ones",
      [pct(same, len(by["before"])), pct(same + len(by["before"]) - len(traced), len(by["before"]))],
      [41, 59])  # fmt: skip
days = [[f for f in new if f["at"].startswith(f"2026-12-{d}")] for d in (26, 27, 28, 29)]
check(
    "% unchanged by day, 26-29 December",
    [unchanged(d, "vs_previous") for d in days],
    [43, 46, 45, 37],
)

sample = read_jsonl(DATA / "sample.jsonl")
late = {
    (f["number"], f["sha"], f["title"])
    for f in by["after"]
    if f["vs_previous"].endswith("identical")
}
check("sampled findings that are not late findings on unchanged lines",
      sum((str(s["number"]), s["sha"], s["title"]) not in late for s in sample), 0)  # fmt: skip
check("sampled findings, and those that say the problem was there earlier",
      (len(sample), sum(s["says_it_was_there_earlier"] for s in sample)), (23, 18))  # fmt: skip

# Findings one maintainer rejected in writing, on PRs merged after the change; sorted by a model.
with open(DATA / "rejections.json") as f:
    rejected = [r for r in json.load(f)["findings"] if period(r["merged_at"]) == "after"]
why, level = (Counter(r[k] for r in rejected) for k in ("reason", "level"))
check("rejected findings", len(rejected), 180)
check("% of those P2, P1", [pct(level[x], len(rejected)) for x in ("P2", "P1")], [49, 26])
check("% wrong, rare or minor, already so or follow-up, intended",
      [pct(why[x], len(rejected)) for x in ("wrong", "true_rare", "true_unchanged", "intended")],
      [4, 41, 34, 21])  # fmt: skip

check("reviews of PR 233655", next(len(p["reviews"]) for p in merged if p["number"] == 233655), 99)
print("\nall figures match" if not failures else f"\n{failures} figure(s) differ")
raise SystemExit(bool(failures))
