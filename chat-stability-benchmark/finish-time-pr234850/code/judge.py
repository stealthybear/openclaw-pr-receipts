#!/usr/bin/env python3
"""judge.py RUN... [--any-position]: finish time and main-thread CPU per pair (A old, B new), and the verdict of the limit in README.md.
Finish = last piece of the answer sent to the phone (+30 ms of simulated network) until the end of the last frame drawn within 1.5 s,
leaving out the message box's blinking cursor: single frames, 500 ms apart, in step with those of the quiet seconds after."""

import json, lzma, math, pathlib, statistics as st, sys

ANYWHERE = "--any-position" in sys.argv  # also count pairs that did not show the same lines
T95 = {
    n: t
    for n, t in zip(
        range(1, 41),
        [
            12.71,
            4.30,
            3.18,
            2.78,
            2.57,
            2.45,
            2.36,
            2.31,
            2.26,
            2.23,
            2.20,
            2.18,
            2.16,
            2.14,
            2.13,
            2.12,
            2.11,
            2.10,
            2.09,
            2.09,
            2.08,
            2.07,
            2.07,
            2.06,
            2.06,
            2.06,
            2.05,
            2.05,
            2.05,
            2.04,
            2.04,
            2.04,
            2.03,
            2.03,
            2.03,
            2.03,
            2.03,
            2.02,
            2.02,
            2.02,
        ],
    )
}


def measure(d):
    if (d / "broke.txt").exists():
        return "broke"
    facts = json.loads((d / "facts.json").read_text())
    if not facts["jump_button"] or not any(
        t.startswith("OpenClaw · Live") for _, t in facts["place"]
    ):
        return "not reading the live answer"
    got = [json.loads(x) for x in lzma.open(d / "arrivals.jsonl.xz", "rt")]
    pieces = [a[0] for a in got if a[4:5] == ["agent"] and a[6] == "assistant" and a[1] < 1500]
    if len(pieces) != 36:
        return f"{len(pieces)} of 36 pieces"
    rows = [x.split() for x in lzma.open(d / "timer.txt.xz", "rt")]
    shift = facts["behind_ms"] * 1000
    frames = sorted(
        (int(r[1]) + shift, int(r[2]), int(r[3])) for r in rows if r[0] == "f" and len(r) == 7
    )
    if any(int(r[6]) for r in rows if r[0] == "f" and len(r) == 7):
        return "frame reports lost"
    cpu = [(int(r[1]) + shift, int(r[2]) / 1e6) for r in rows if r[0] == "c" and len(r) == 3]
    at = lambda t: next(c for when, c in cpu if when >= t)  # noqa: E731
    last = pieces[-1] + 30_000
    quiet = [f[0] for f in frames if last + 1_800_000 < f[0] < last + 4_000_000]
    blink = lambda i: (
        frames[i][0] - frames[i - 1][0] > 50_000
        and any(  # noqa: E731
            min((q - frames[i][0]) % 500_000, (frames[i][0] - q) % 500_000) < 40_000 for q in quiet
        )
    )
    tail = [f for i, f in enumerate(frames) if last <= f[0] < last + 1_500_000 and not blink(i)]
    end = max(f[0] + f[1] for f in tail)
    top = min(y for y, t in facts["place"] if t.startswith("OpenClaw · Live"))
    return {
        "finish": (end - last) / 1000,
        "cpu_all": at(last + 1_500_000) - at(pieces[0]),
        "cpu_finish": at(last + 1_500_000) - at(last),
        "worst": max(f[1] for f in tail) / 1000,
        "layout": max(f[2] for f in tail) / 1000,
        "frames": len(tail),
        "top": top,
    }


def spread(x):
    m, half = st.mean(x), T95.get(len(x) - 1, 2.0) * st.stdev(x) / math.sqrt(len(x))
    return m, m - half, m + half


pairs, void = [], []
for run in map(pathlib.Path, [a for a in sys.argv[1:] if a != "--any-position"]):
    for a in sorted(run.glob("pair*-A")):
        m = measure(a), measure(a.with_name(a.name[:-1] + "B"))
        if any(isinstance(x, str) for x in m):
            void.append((a.name[:-2], [x if isinstance(x, str) else "ok" for x in m]))
            continue
        if not ANYWHERE and abs(m[0]["top"] - m[1]["top"]) > 16:
            void.append((a.name[:-2], [f"not the same lines: {m[0]['top']} and {m[1]['top']}"]))
            continue
        pairs.append(m)
        print(
            a.name[:-2], *("  ".join(f"{k} {v:.0f}" for k, v in x.items()) for x in m), sep="  | "
        )
print(f"{len(pairs)} pairs, void: {void}")
for key in ("finish", "cpu_all", "cpu_finish", "worst", "layout"):
    a, b = [p[0][key] for p in pairs], [p[1][key] for p in pairs]
    m, lo, hi = spread([y - x for x, y in zip(a, b)])
    base = st.mean(a)
    print(
        f"{key:10} old median {st.median(a):.1f}, new median {st.median(b):.1f}; difference {m:+.1f} (95%: {lo:+.1f} to {hi:+.1f}), in percent {100 * m / base:+.1f} ({100 * lo / base:+.1f} to {100 * hi / base:+.1f})"
    )
    if key == "finish":
        ok = hi < 68 and hi < 0.2 * st.median(a)
    if key == "cpu_all":
        ok = ok and hi < 0.2 * base
print("PASS" if ok else "FAIL")
