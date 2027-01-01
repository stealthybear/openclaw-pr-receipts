"""Daily review numbers with the same follow-up time for every PR, then totals per period.

    daily.py [data/daily.jsonl]

Each PR counts on the day it was opened, open and closed ones included, with its reviews of the
first 48 hours only. So a newer PR doesn't look better just because it had less time. New blockers
leave out rewordings of earlier findings."""

import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean

import trace_lines
from common import BLOCKING, read_jsonl

HOURS = 48
COLUMNS = ("PRs reviewed", "reviews per PR", "5+ reviews", "first review blocked",
           "blockers in first review", "new blockers per repeat review")  # fmt: skip


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def early_reviews(pr):
    end = when(pr["created_at"]) + timedelta(hours=HOURS)
    return [r for r in pr["reviews"] if when(r["at"]) < end]


def new_blockers(pr, reviews):
    """How many blockers each repeat review added, without rewordings."""
    added = Counter(f["round"] for f in trace_lines.new_blockers(pr | {"reviews": reviews}) if not f["reworded"])
    return [added[n] for n in range(2, len(reviews) + 1)]


def summary(prs):
    early = [(pr, r) for pr in prs if (r := early_reviews(pr))]
    reviews = [r for _, r in early]
    first = [sum(f["priority"] in BLOCKING for f in r[0]["findings"]) for r in reviews]
    repeat = [n for pr, r in early for n in new_blockers(pr, r)]
    return (len(reviews), round(mean(map(len, reviews)), 2),
            f"{100 * mean(len(r) >= 5 for r in reviews):.0f}%",
            f"{100 * mean(n > 0 for n in first):.0f}%", round(mean(first), 2),
            round(mean(repeat), 2) if repeat else "-")  # fmt: skip


def same_mix(before, after):
    """(blocked share, reviews per PR) before, and after if sizes and author groups had stayed as before."""
    def cells(prs):
        out = defaultdict(list)
        for pr in prs:
            if r := early_reviews(pr):
                size = sum(pr["lines_changed"] >= n for n in (50, 200, 800))
                blocked = any(f["priority"] in BLOCKING for f in r[0]["findings"])
                out[pr["group"], size].append((blocked, len(r)))
        return out

    old, new = cells(before), cells(after)
    shared = [k for k in old if k in new]
    total = sum(len(old[k]) for k in shared)
    return [[sum(len(old[k]) * mean(x[i] for x in source[k]) for k in shared) / total for i in (0, 1)]
            for source in (old, new)]  # fmt: skip


def table(rows):
    print("| Opened | " + " | ".join(COLUMNS) + " |\n" + "|---" * (len(COLUMNS) + 1) + "|")
    for name, prs in rows:
        print(f"| {name} | " + " | ".join(map(str, summary(prs))) + " |")


if __name__ == "__main__":
    default = Path(__file__).parent / "data/daily.jsonl"
    days = defaultdict(list)
    for pr in read_jsonl(sys.argv[1] if len(sys.argv) > 1 else default):
        days[pr["created_at"][:10]].append(pr)
    table(sorted(days.items()))

    def between(first, last):
        return [pr for day, prs in days.items() if first <= day <= last for pr in prs]

    # 16 and 23 December are left out: the reviewer changed during those days.
    print()
    table((f"{a} to {b}", between(f"2026-12-{a}", f"2026-12-{b}"))
          for a, b in (("07", "12"), ("13", "15"), ("17", "22"), ("24", "29")))  # fmt: skip
    (blocked, reviews), (blocked2, reviews2) = same_mix(
        between("2026-12-07", "2026-12-22"), between("2026-12-24", "2026-12-29"))  # fmt: skip
    print(f"\nSame sizes and authors as 7-22 December: first review blocked {100 * blocked:.0f}% -> "
          f"{100 * blocked2:.0f}%, reviews per PR {reviews:.1f} -> {reviews2:.1f}")  # fmt: skip
