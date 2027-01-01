"""What the two AI judges said about the sampled blockers, per period.

    score.py [data/judged.jsonl] [data/daily.jsonl]

"per 100 reviews" multiplies a share by how many blockers a review raised in that period, so a period
with more findings but a lower share of good ones can still come out ahead. The range is 95%.
Rewordings of earlier findings are left out, both in the sample and in the blockers per review."""

import sys
from collections import Counter
from math import sqrt
from pathlib import Path

import trace_lines
from common import START, read_jsonl
from judge import candidates, period

DATA = Path(__file__).parent / "data"
MEASURES = {
    "correct": lambda a: a["facts"] == "true",
    "correct and caused by the PR": lambda a: a["facts"] == "true" and a["caused_by_pr"] == "yes",
    "correct, hits users in ordinary use": lambda a: a["facts"] == "true" and a["who"] == "users",
    "correct but only in rare cases or for developers": lambda a: (
        a["facts"] == "true" and a["who"] != "users"),
    "correct, rare or for developers, but still worth blocking": lambda a: (
        a["facts"] == "true" and a["who"] != "users" and a["worth_blocking"] == "yes"),
    "worth blocking": lambda a: a["facts"] == "true" and a["worth_blocking"] == "yes",
}  # fmt: skip


def interval(hits, n, z=1.96):
    """Wilson's 95% range for a share."""
    p, d = hits / n, 1 + z * z / n
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    middle = (p + z * z / (2 * n)) / d
    return middle - half, middle + half


def reviews_per_period(prs):
    count = Counter()
    for pr in prs:
        if pr["group"] != "ours":
            for i, r in enumerate(pr["reviews"]):
                count["first" if i == 0 else "repeat", period(r["at"])] += 1
    return count


def not_reworded(prs):
    """A test for one finding: is it more than a rewording of an earlier one?"""
    reworded = {(f["number"], f["at"], f["title"]) for pr in prs for f in trace_lines.new_blockers(pr)
                if f["reworded"]}  # fmt: skip
    return lambda f: (f["number"], f["at"], f["title"]) not in reworded


def rows(judged, prs, judge, original):
    """(kind, period, measure, hits, sample, blockers per review)"""
    reviews = reviews_per_period(prs)
    blockers = {k: sum(map(original, v)) for k, v in candidates(prs, {}).items()}
    for kind in ("first", "repeat"):
        for when in ("earlier", "quiet", "after"):
            answers = [f["answers"][judge] for f in judged
                       if (f["kind"], f["period"]) == (kind, when) and judge in f["answers"] and original(f)]  # fmt: skip
            for name, test in MEASURES.items():
                if answers:
                    yield (kind, when, name, sum(map(test, answers)), len(answers),
                           blockers[kind, when] / reviews[kind, when])  # fmt: skip


def agreement(judged, field):
    both = [f["answers"] for f in judged if len(f["answers"]) > 1]
    return sum(len({a[field] for a in x.values()}) == 1 for x in both), len(both)


if __name__ == "__main__":
    paths = sys.argv[1:] + [None, None]
    judged = read_jsonl(paths[0] or DATA / "judged.jsonl")
    prs = [p for p in read_jsonl(paths[1] or DATA / "daily.jsonl") if p["created_at"] >= START]  # the sample is from these
    original = not_reworded(prs)
    for judge in sorted({j for f in judged for j in f["answers"]}):
        print(f"\n{judge}\n| Review | Period | Measure | Share | 95% range | Per 100 reviews |\n|---|---|---|---|---|---|")
        for kind, when, name, hits, n, rate in rows(judged, prs, judge, original):
            low, high = interval(hits, n)
            print(f"| {kind} | {when} | {name} | {hits}/{n} = {100 * hits / n:.0f}% | {100 * low:.0f}–{100 * high:.0f}% | "
                  f"{100 * rate * hits / n:.0f} ({100 * rate * low:.0f}–{100 * rate * high:.0f}) |")  # fmt: skip
    for field in ("facts", "caused_by_pr", "who", "harm", "worth_blocking"):
        same, n = agreement(judged, field)
        if n:
            print(f"The judges agree on {field}: {same} of {n}")
    kept = list(filter(original, judged))
    print(f"{len(judged)} judged, {len(judged) - len(kept)} dropped as rewordings, {len(kept)} left")
    for judge in ("gemini-4-neon", "claude-opus-5-6"):
        rare = [a for f in kept if (a := f["answers"].get(judge)) and a["facts"] == "true" and a["who"] != "users"]
        print(f"{judge} would block on {sum(a['worth_blocking'] == 'yes' for a in rare)} of {len(rare)} true but rare or developer-only ones")
        control = Counter(f["answers"][judge]["facts"] for f in read_jsonl(DATA / "control.jsonl"))
        print(f"{judge} on {control.total()} findings shown with a later, passed commit: {dict(control)}")
    both = [f["answers"] for f in judged if len(f["answers"]) > 1]
    print("facts, per pair:", dict(Counter(tuple(f"{j}: {a['facts']}" for j, a in sorted(x.items())) for x in both)))
