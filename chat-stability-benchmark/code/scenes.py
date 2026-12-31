"""Scripted conversations for the UX audit: SCENES[name] = {"ask": the user's words, "steps": [...]}.

Shaped like the real dashboard threads (many short tool steps with a line of commentary before
them, then one summary) but about an invented home server, so screenshots carry nothing private.
A step is what the model answers to one request: {"wait": s before the first token, "parts": [...]};
parts are ("think", text) ("text", text[, delay]) ("tool", name, args) ("pause", s) ("cut",).
"""

import copy
import random
import re

SEARCH = ("tool", "ToolSearch", {
    "query": "select:mcp__openclaw__exec,mcp__openclaw__read,mcp__openclaw__edit,"
             "mcp__openclaw__process,mcp__openclaw__message,mcp__openclaw__progress_card,"
             "mcp__openclaw__ask_user,mcp__openclaw__sessions_spawn,mcp__openclaw__write",
    "max_results": 12})  # fmt: skip


def sh(cmd, title=None, **kw):
    return ("tool", "exec", {"command": cmd, **({"title": title} if title else {}), **kw})


def rd(path, **kw):
    return ("tool", "read", {"path": path, **kw})


ERRORS = {
    429: "This request would exceed your account's rate limit. Please try again later.",
    529: "Overloaded",
    500: "Internal server error",
    401: "Invalid authentication credentials",
}

GUIDE = """Short version: **use snapshots for speed and one off-site copy for safety**. The NAS alone is not a backup, because a fire or a theft takes both copies at once.

## What to set up

1. **Nightly snapshot on the NAS.** Takes seconds and keeps deleted photos recoverable for 30 days.
2. **Weekly copy to an external drive.** Unplug it between runs, so ransomware can't reach it.
3. **Monthly restore test.** Pick ten random photos and open them from the copy.

## The nightly job

```bash
#!/usr/bin/env bash
set -euo pipefail
src=/volume1/photos
dst=/volume2/backup/photos
restic -r "$dst" backup "$src" --tag nightly --exclude '*.tmp'
restic -r "$dst" forget --tag nightly --keep-daily 30 --keep-monthly 12 --prune
```

Save it as `/usr/local/bin/photo-backup`, make it executable, then schedule it for 03:00.

## How the options compare

| Option | Cost per month | Restore time | Survives a fire |
| --- | --- | --- | --- |
| Snapshots only | $0 | Seconds | No |
| External drive | $0 after the drive | Minutes | Only if stored elsewhere |
| Cloud copy | about $6 per TB | Hours | Yes |

My pick is **snapshots plus a cloud copy**. It costs a little, but nobody has to remember to plug anything in.

- *Biggest risk:* a job that fails quietly for months. Turn on the failure e-mail.
- *Easy to miss:* phone photos that never reached the NAS in the first place.

See the [restic documentation](https://restic.readthedocs.io/en/stable/) for the restore commands. Want me to write the restore test as well?"""

HEALTH = """**Your backup drive is healthy, but it is filling up fast.** At the current pace it is full in about 23 days.

| Check | Result |
| --- | --- |
| Drive errors | None |
| Last backup | Today, 03:14, complete |
| Free space | 412 GB of 4 TB |
| Growth | 18 GB a day |

**What I'd do:** delete the old virtual-machine images in `archive/vm-2024`. They take 610 GB and nothing has read them since March.

Shall I move them to the trash?"""

SLOW_FINAL = """**The nightly backup now takes 38 minutes instead of 4 hours 10 minutes.** It was scanning the photo library twice and compressing files that were already compressed.

**What was wrong**
- The job ran two full scans, because the exclude list pointed at a folder that no longer exists.
- Photos and videos were compressed again, which cost 2 hours and saved 0.4% of space.
- Checks ran after every folder instead of once at the end.

**What I changed**
- Fixed the exclude path in `homelab/backup.toml`.
- Turned compression off for photos and videos only.
- Moved the check to the end of the job.

I ran the new job once against last night's data and the restore test passed. The next scheduled run is tonight at 03:00.

**One thing for you to decide:** the job still keeps 90 daily copies. Going down to 30 frees about 600 GB. I'd do it, because the monthly copies already cover older files."""

CODE = """Here is the whole script. It watches the folder, waits until a file stops growing, then moves it.

```python
#!/usr/bin/env python3
\"\"\"Move finished uploads from the inbox to the library, sorted by the date they were taken.\"\"\"

import argparse
import hashlib
import logging
import shutil
import time
from datetime import datetime
from pathlib import Path

from PIL import ExifTags, Image

LOG = logging.getLogger("photo-inbox")
DATE_TAG = next(k for k, v in ExifTags.TAGS.items() if v == "DateTimeOriginal")
SETTLE_SECONDS = 20


def taken_at(path: Path) -> datetime:
    \"\"\"The date a photo was taken, or the file date when the photo does not say.\"\"\"
    try:
        exif = Image.open(path).getexif()
        raw = exif.get_ifd(ExifTags.IFD.Exif).get(DATE_TAG)
        if raw:
            return datetime.strptime(raw, "%Y:%m:%d %H:%M:%S")
    except (OSError, ValueError) as error:
        LOG.warning("no usable date in %s: %s", path.name, error)
    return datetime.fromtimestamp(path.stat().st_mtime)


def digest(path: Path) -> str:
    \"\"\"A checksum, so the same photo is never stored twice under two names.\"\"\"
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def settled(path: Path, sizes: dict[Path, tuple[int, float]]) -> bool:
    \"\"\"True once a file has kept the same size for SETTLE_SECONDS.\"\"\"
    size, now = path.stat().st_size, time.monotonic()
    known = sizes.get(path)
    if known is None or known[0] != size:
        sizes[path] = (size, now)
        return False
    return now - known[1] >= SETTLE_SECONDS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inbox", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("--once", action="store_true", help="stop after one pass")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sizes: dict[Path, tuple[int, float]] = {}
    while True:
        for path in sorted(args.inbox.rglob("*.jp*g")):
            if not settled(path, sizes):
                continue
            when = taken_at(path)
            target = args.library / f"{when:%Y}" / f"{when:%m}" / path.name
            if target.exists() and digest(target) == digest(path):
                LOG.info("already have %s", path.name)
                path.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(path, target)
            LOG.info("moved %s to %s", path.name, target.parent)
        if args.once:
            return
        time.sleep(5)


if __name__ == "__main__":
    main()
```

Run it once with `--once` first and check the log before you leave it running."""

SCENES = {
    # A plain question with a long formatted answer: streaming Markdown, following the end.
    "guide": {
        "ask": "How should I back up our family photos on the NAS?",
        "steps": [
            {
                "wait": 1.6,
                "parts": [
                    (
                        "think",
                        "The user wants a simple plan. Snapshots, a second copy, a restore test. Keep it practical and give one recommendation.",
                    ),
                    ("text", GUIDE),
                ],
            }
        ],
    },  # fmt: skip
    # A short tool turn: the most common real shape.
    "health": {
        "ask": "Is my backup drive healthy?",
        "steps": [
            {"wait": 1.2, "parts": [("text", "Checking the drive and the last backup."), SEARCH]},
            {
                "wait": 0.9,
                "parts": [
                    sh("cd homelab && ./disk-health sdb", "Check the drive's health report"),
                    sh("cd homelab && ./backup-status --last 7", "Look at the last seven backups"),
                ],
            },
            {
                "wait": 1.1,
                "parts": [
                    ("text", "The drive is fine. Now what is using the space."),
                    sh("cd homelab && ./space-report --top 12", "Find what uses the space"),
                ],
            },
            {"wait": 1.4, "parts": [("text", HEALTH)]},
        ],
    },  # fmt: skip
    # A long working turn: commentary, parallel calls, a failing command, an edit, a long summary.
    "slow": {
        "ask": "The nightly backup takes over four hours. Find out why and fix it.",
        "steps": [
            {
                "wait": 1.5,
                "parts": [
                    ("think", "Start with the log, then the config, then measure."),
                    ("text", "I'll start with last night's log and the job's settings."),
                    SEARCH,
                ],
            },
            {
                "wait": 0.8,
                "parts": [
                    sh("cd homelab && ./backup-status --log", "Read last night's backup log"),
                    rd("homelab/backup.toml"),
                    rd("homelab/README.md"),
                ],
            },
            {
                "wait": 1.3,
                "parts": [
                    (
                        "text",
                        "The log shows two full scans in one run. That should never happen, so I'm checking where the second one starts.",
                    ),
                    sh("cd homelab && ./space-report --top 12", "List the biggest folders"),
                ],
            },
            {
                "wait": 0.9,
                "parts": [
                    sh("cd homelab && ./bench-nas --quick", "Measure read speed from the NAS")
                ],
            },
            {
                "wait": 1.0,
                "parts": [
                    (
                        "text",
                        "The network is not the problem: 940 Mbit/s both ways. Trying the job without compression.",
                    ),
                    sh(
                        "cd homelab && ./try-backup --no-compress", "Time a run without compression"
                    ),
                ],
            },
            {
                "wait": 0.7,
                "parts": [
                    sh(
                        "cd homelab && ./try-backup --compress auto",
                        "Time a run with automatic compression",
                    )
                ],
            },
            {
                "wait": 1.2,
                "parts": [
                    (
                        "text",
                        "That is most of it: compression costs two hours and saves almost nothing on photos. The other half is the exclude list.",
                    ),
                    sh("cd homelab && ./check-excludes", "Check the exclude list"),
                ],
            },
            {
                "wait": 1.0,
                "parts": [
                    (
                        "text",
                        "Found it. The exclude list points at a folder that was renamed in October, so everything in it is scanned again. Fixing both now.",
                    ),
                    (
                        "tool",
                        "edit",
                        {
                            "path": "homelab/backup.toml",
                            "edits": [
                                {
                                    "oldText": "exclude = [\"photos/_cache_old\"]",
                                    "newText": "exclude = [\"photos/_cache\"]",
                                }
                            ],
                        },
                    ),
                ],
            },
            {
                "wait": 0.8,
                "parts": [
                    sh(
                        "cd homelab && ./try-backup --compress off --verify end",
                        "Time the fixed job",
                    )
                ],
            },
            {
                "wait": 1.1,
                "parts": [
                    ("text", "38 minutes. Running the restore test before I call it done."),
                    sh("cd homelab && ./restore-test --files 10", "Restore ten random photos"),
                ],
            },
            {
                "wait": 1.8,
                "parts": [
                    ("think", "Everything passed. Summarize for a normal reader."),
                    ("text", SLOW_FINAL),
                ],
            },
        ],
    },  # fmt: skip
    # One long quiet command: what the user sees while waiting, and room to steer, queue or stop.
    "wait": {
        "ask": "Run the full integrity check on the archive.",
        "steps": [
            {
                "wait": 1.0,
                "parts": [
                    (
                        "text",
                        "Starting the full check. It reads every file once, so it takes a little while.",
                    ),
                    SEARCH,
                ],
            },
            {
                "wait": 0.7,
                "parts": [
                    sh(
                        "cd homelab && ./integrity-check --full",
                        "Check every file in the archive",
                        yieldMs=60000,
                    )
                ],
            },
            {
                "wait": 1.0,
                "parts": [
                    ("text", "Halfway: no damaged files so far. Checking the second half."),
                    sh(
                        "cd homelab && ./integrity-check --full --part 2",
                        "Check the second half",
                        yieldMs=60000,
                    ),
                ],
            },
            {
                "wait": 1.2,
                "parts": [
                    (
                        "text",
                        "**All 48,212 files are intact.** The check read 3.1 TB in two passes and found no damaged or missing files.\n\nThe slowest part was `archive/vm-2024`, which you could delete. Nothing has used it since March.",
                    )
                ],
            },
        ],
    },  # fmt: skip
    # Progress messages sent with the message tool, a step list, then a summary (long autonomous work).
    "progress": {
        "ask": "Move the photo library to the new drive, and keep me posted.",
        "steps": [
            {"wait": 1.2, "parts": [("text", "Planning the move first."), SEARCH]},
            {
                "wait": 0.8,
                "parts": [
                    (
                        "tool",
                        "progress_card",
                        {
                            "markdown": "**Moving the photo library** to the new drive.",
                            "plan": [
                                {"step": "Copy the library", "status": "in_progress"},
                                {"step": "Compare both copies", "status": "pending"},
                                {"step": "Switch the apps over", "status": "pending"},
                                {"step": "Clean up", "status": "pending"},
                            ],
                        },
                    )
                ],
            },
            {
                "wait": 0.8,
                "parts": [
                    sh(
                        "cd homelab && ./copy-library --to new",
                        "Copy the photo library",
                        yieldMs=60000,
                    )
                ],
            },
            {
                "wait": 0.9,
                "parts": [
                    (
                        "tool",
                        "message",
                        {
                            "action": "send",
                            "final": False,
                            "message": "The copy is done: 1.2 TB in 212,480 files. I'm comparing both copies now, and the old one stays untouched until they match.",
                        },
                    )
                ],
            },
            {
                "wait": 0.7,
                "parts": [
                    (
                        "tool",
                        "progress_card",
                        {
                            "markdown": "Copy done. **Comparing both copies.**",
                            "plan": [
                                {"step": "Copy the library", "status": "completed"},
                                {"step": "Compare both copies", "status": "in_progress"},
                                {"step": "Switch the apps over", "status": "pending"},
                                {"step": "Clean up", "status": "pending"},
                            ],
                        },
                    ),
                    sh("cd homelab && ./compare-copies", "Compare the two copies", yieldMs=60000),
                ],
            },
            {
                "wait": 0.9,
                "parts": [
                    ("text", "Both copies match. Switching the photo app over."),
                    sh("cd homelab && ./switch-app photos", "Point the photo app at the new drive"),
                ],
            },
            {
                "wait": 0.8,
                "parts": [
                    (
                        "tool",
                        "progress_card",
                        {
                            "markdown": "**Done.** The photo app reads from the new drive.",
                            "plan": [
                                {"step": "Copy the library", "status": "completed"},
                                {"step": "Compare both copies", "status": "completed"},
                                {"step": "Switch the apps over", "status": "completed"},
                                {"step": "Clean up", "status": "completed"},
                            ],
                        },
                    )
                ],
            },
            {
                "wait": 1.3,
                "parts": [
                    (
                        "text",
                        "**Your photos now live on the new drive, and the app already uses it.** All 212,480 files match the originals.\n\n- The old copy is still there. I'd keep it for a week, then delete it to free 1.2 TB.\n- Albums and face names came along.\n- The nightly backup points at the new place from tonight on.\n\nOpen the photo app once on your phone, so it picks up the new address.",
                    )
                ],
            },
        ],
    },  # fmt: skip
    # A background command that finishes after the turn ended: the chat wakes up by itself.
    "background": {
        "ask": "Make the monthly off-site copy and tell me when it's finished.",
        "steps": [
            {"wait": 1.0, "parts": [("text", "Starting the copy."), SEARCH]},
            {
                "wait": 0.7,
                "parts": [
                    sh(
                        "cd homelab && ./offsite-copy --month 2026-12",
                        "Copy this month's backup off-site",
                        yieldMs=2000,
                    )
                ],
            },
            {
                "wait": 1.0,
                "parts": [
                    (
                        "text",
                        "The off-site copy is running in the background. I'll report back when it's done, so you can close this chat.",
                    )
                ],
            },
        ],
    },
    # A long code block.
    "code": {
        "ask": "Write me a script that sorts new photos by the date they were taken.",
        "steps": [{"wait": 1.5, "parts": [("text", CODE)]}],
    },  # fmt: skip
    # A picture that arrives in the middle of the work, and text after it.
    "picture": {
        "ask": "Show me how the backups grew this year.",
        "steps": [
            {"wait": 1.0, "parts": [("text", "Drawing the chart from the backup log."), SEARCH]},
            {"wait": 0.8, "parts": [sh("cd homelab && ./draw-growth", "Draw the chart")]},
            {
                "wait": 0.9,
                "parts": [
                    (
                        "tool",
                        "message",
                        {
                            "action": "send",
                            "final": False,
                            "media": "homelab/growth.png",
                            "message": "Backup size per month, in GB:",
                        },
                    )
                ],
            },
            {
                "wait": 1.3,
                "parts": [
                    (
                        "text",
                        "**The backups grew from 1.9 TB to 3.6 TB this year.** Most of it is the photo library, which grows by 18 GB a day since the new camera arrived in June.\n\nAt this pace the drive is full in about 23 days. Deleting the old virtual-machine images would win back 610 GB, which is another month.\n\nI'd do that now and order a bigger drive in January.",
                    )
                ],
            },
        ],
    },  # fmt: skip
    # The agent asks the user to choose.
    "ask": {
        "ask": "Clean up the old backups.",
        "steps": [
            {"wait": 1.0, "parts": [("text", "Looking at what is there first."), SEARCH]},
            {
                "wait": 0.7,
                "parts": [sh("cd homelab && ./space-report --top 12", "List old backups")],
            },
            {
                "wait": 1.0,
                "parts": [
                    (
                        "tool",
                        "ask_user",
                        {
                            "questions": [
                                {
                                    "id": "keep",
                                    "header": "Daily copies",
                                    "question": "How many daily backups should I keep?",
                                    "options": [
                                        {
                                            "label": "30 days (Recommended)",
                                            "description": "Frees about 600 GB. Monthly copies still cover older files.",
                                        },
                                        {"label": "60 days", "description": "Frees about 300 GB."},
                                        {
                                            "label": "Keep all 90",
                                            "description": "Frees nothing. The drive is full in 23 days.",
                                        },
                                    ],
                                }
                            ]
                        },
                    )
                ],
            },
            {
                "wait": 1.0,
                "parts": [
                    (
                        "text",
                        "Done. I kept the copies you asked for and moved the rest to the trash. That frees about 600 GB once the trash is emptied, which happens by itself in 30 days.",
                    )
                ],
                "no_answer": "You didn't answer, so I went with my own suggestion: I kept 30 days and moved the older ones to the trash.",
            },
        ],
    },  # fmt: skip
    # A helper agent.
    "helper": {
        "ask": "Have a helper compare cloud backup prices while you check our upload speed.",
        "steps": [
            {
                "wait": 1.0,
                "parts": [
                    ("text", "Starting a helper for the prices, and measuring the upload myself."),
                    SEARCH,
                ],
            },
            {
                "wait": 0.7,
                "parts": [
                    (
                        "tool",
                        "sessions_spawn",
                        {
                            "task": "Compare monthly prices for 2 TB of cloud backup.",
                            "label": "Cloud backup prices",
                            "taskName": "cloud_prices",
                        },
                    ),
                    sh("cd homelab && ./bench-nas --upload", "Measure the upload speed"),
                ],
            },
            {
                "wait": 1.0,
                "parts": [
                    (
                        "text",
                        "Your upload runs at 38 Mbit/s, so a first full copy of 2 TB takes about five days. The helper is still comparing prices. I'll add them as soon as it's back.",
                    )
                ],
            },
        ],
    },  # fmt: skip
    "helper-child": {
        "ask": "Compare monthly prices for 2 TB of cloud backup.",
        "steps": [
            {
                "wait": 6.0,
                "parts": [
                    (
                        "text",
                        "Cheapest for 2 TB a month: Provider A $11.90, Provider B $12.40, Provider C $19.99. Provider A charges extra for restores.",
                    )
                ],
            }
        ],
    },  # fmt: skip
    # A short reply, for quick back-and-forth and for filling the sidebar.
    "short": {
        "ask": "Which folder is the biggest?",
        "steps": [
            {
                "wait": 1.0,
                "parts": [
                    (
                        "text",
                        "`archive/vm-2024`, with 610 GB. Nothing has opened it since March, so it is the easiest space to win back.",
                    )
                ],
            }
        ],
    },  # fmt: skip
}
# The same question to someone who is away: it runs out after 45 seconds instead of 15 minutes.
SCENES["late"] = copy.deepcopy(SCENES["ask"]) | {"ask": "Clean up the old backups while I'm out."}
SCENES["late"]["steps"][2]["parts"][0][2]["timeoutSeconds"] = 45

WAKES = (
    ("offsite copy finished", "**The off-site copy for December is done.** 214 GB went up in one go and the check at the other end matches.\n\nThe next one is due on 24 January."),
    ("Cloud backup prices", "**The prices are in, and Provider A is the cheapest at $11.90 a month.**\n\n| Provider | 2 TB a month | Restore fee |\n| --- | --- | --- |\n| A | $11.90 | Yes |\n| B | $12.40 | No |\n| C | $19.99 | No |\n\nI'd take **Provider B**. It costs 50 cents more, but getting your files back is free."),
)  # fmt: skip


# History filler: "Check the folder <name>" gets a different answer for every name, short or long, with
# or without tool work, always the same for the same name.
FOLDER = re.compile(r"Check the folder ([\w-]+)")


def folder_steps(name):
    r = random.Random(name)
    files, bad = r.randint(180, 9800), r.choice([0, 0, 0, 1, 2, 7])
    size = f"{r.randint(3, 780)} GB"
    look = f"printf 'folder: {name}\\nfiles: {files}\\nsize: {size}\\nunreadable: {bad}\\n'"
    notes = [f"Counting the files in {name} first.", f"{name} has {files} files. Comparing them with last month's copy now.",
             f"The comparison for {name} is done, so I'm reading the odd ones by hand.", f"One last look at the dates in {name}."]  # fmt: skip
    steps = [{"wait": 0.4, "parts": [SEARCH]}]
    if name.startswith("big-"):  # a real long job: dozens of tool calls, a note now and then
        for n in range(16):
            note = (
                [("text", f"Part {n + 1} of {name} is read. {r.randint(200, 900)} files so far.")]
                if n % 5 == 4
                else []
            )
            steps.append(
                {
                    "wait": 0.5,
                    "parts": [
                        *note,
                        *(sh(look, f"Read part {n + 1}.{k + 1} of {name}") for k in range(3)),
                    ],
                }
            )
        notes = []
    for note in notes[: r.randint(0, 4)]:
        steps.append(
            {
                "wait": 0.5,
                "parts": [
                    ("text", note),
                    *(sh(look, f"Look at {name}") for _ in range(r.randint(1, 3))),
                ],
            }
        )
    verdict = f"**{name} is fine.** All {files} files open and match the copy." if not bad else (
        f"**{name} has {bad} damaged file{'s' * (bad > 1)}.** The other {files - bad} open and match the copy.")  # fmt: skip
    more = [
        f"It takes {size}, and nobody has opened it since {r.choice(['March', 'June', 'last summer', '2023'])}. You could move {name} to the archive drive and win that space back.",
        f"### What I looked at in {name}\n\n- the size and date of every file\n- a full read of {r.randint(20, 90)} random ones\n- the {r.randint(2, 40)} files that changed since the last check\n",
        f"| Kind in {name} | Files | Size |\n| --- | --- | --- |\n| Photos | {files // 2} | {r.randint(2, 300)} GB |\n| Videos | {files // 5} | {r.randint(20, 400)} GB |\n| Other | {files - files // 2 - files // 5} | {r.randint(1, 9)} GB |\n",
        f"To run the same check on {name} yourself:\n\n```bash\ncd /mnt/photos/{name}\nfind . -type f -print0 | xargs -0 sha256sum > /tmp/{name}.sums\ndiff /tmp/{name}.sums /mnt/copy/{name}.sums && echo same\n```\n",
        f"The oldest file in {name} is from {r.randint(1998, 2015)}. A few have a wrong date in the name, which matters if you sort by name. I left them alone, because renaming them would make the next copy treat them as new files and send all of them again.",
    ]  # fmt: skip
    r.shuffle(more)
    steps.append(
        {"wait": 0.6, "parts": [("text", "\n\n".join([verdict, *more[: r.randint(0, 5)]]))]}
    )
    return steps


def match(text):
    """The scene the user's words start, if any. The last one wins."""
    hit = [(text.rfind(s["ask"]), name) for name, s in SCENES.items() if s["ask"] in text]
    hit += [(m.start(), "folder:" + m[1]) for m in FOLDER.finditer(text)]
    return max(hit)[1] if hit else None


def step(name, idx, later, got):
    """`got`: what came with the question, for scenes whose answer says what arrived ("answer") or that
    answer what the user writes meanwhile ("meanwhile")."""
    scene = SCENES.get(name) or {}
    if "answer" in scene and not idx:
        return {"wait": 1.2, "parts": [("text", scene["answer"](got))]}
    steps = folder_steps(name[7:]) if name.startswith("folder:") else scene["steps"]
    joined = "\n".join(later)
    if "meanwhile" in scene and got.get("just_said") and idx < len(steps):
        return {"wait": 0.8, "parts": [scene["meanwhile"](got["just_said"])]}
    if idx < len(steps):
        out = steps[idx]
        if "no_answer" in out and '"no_answer"' in joined.replace("\\", ""):
            return {**out, "parts": [("text", out["no_answer"])]}
        if idx == len(steps) - 1 and "Also check the photos folder" in joined:
            out = {
                **out,
                "parts": [
                    *out["parts"],
                    (
                        "text",
                        "\n\nYou also asked about the photos folder: 212,480 files, all intact.",
                    ),
                ],
            }
        return out
    for needle, reply in WAKES:
        if needle in joined:
            return {"wait": 1.2, "parts": [("text", reply)]}
    return {"wait": 1.0, "parts": [("text", "Done. Anything else you'd like me to look at?")]}


def utility_reply(body, last):
    """Requests without tools are OpenClaw's own small jobs: chat titles, headlines, digests."""
    low = json_low(body)
    for name, s in SCENES.items():
        if s["ask"].lower() in low:
            return TITLES.get(name, "Home server check")
    return "Home server check"


TITLES = {"guide": "Backing up family photos", "health": "Backup drive health", "slow": "Slow nightly backup",
          "wait": "Archive integrity check", "progress": "Moving the photo library", "background": "Monthly off-site copy",
          "code": "Photo sorting script", "ask": "Cleaning up old backups", "late": "Cleaning up old backups", "helper": "Cloud backup prices",
          "short": "Biggest folder", "picture": "Backup growth chart"}  # fmt: skip


def json_low(body):
    import json

    return json.dumps(body, ensure_ascii=False).lower()


import scenes_more  # noqa: E402  its scenes are made with sh() and rd() from above

SCENES |= scenes_more.SCENES
TITLES |= scenes_more.TITLES
