"""More scripted answers for model.py: a website sign-in, a command that needs an OK, plans with many steps, a job of
hours, notes the model labels itself, and questions about something pasted or attached. scenes.py adds them to its own."""

import random
import re

from scenes import SEARCH, rd, sh

SCENES = {
    # A website asks for a sign-in: the card above the message box, now and when the user comes back.
    "signin": {
        "ask": "Look up my last order in the photo shop.",
        "steps": [
            {"wait": 1.0, "parts": [("tool", "ToolSearch", {"query": "select:mcp__openclaw__browser", "max_results": 2})]},
            {"wait": 0.8, "parts": [("text", "I'll open the shop."), ("tool", "browser", {"action": "open", "target": "host", "targetUrl": "https://example.com/"})]},
            {"wait": 0.8, "parts": [("tool", "browser", {"action": "requestLogin", "target": "host", "targetUrl": "https://example.com/"})]},
            {"wait": 1.0, "parts": [("text", "The shop wants you to sign in first. Please use the sign-in card in this chat.")]},
        ],
    },
    # The card is gone (another chat, a reload). Opening any page brings it back while the user is here.
    "signin-again": {
        "ask": "The sign-in card is gone.",
        "steps": [
            {"wait": 1.0, "parts": [("tool", "browser", {"action": "open", "target": "host", "targetUrl": "https://example.org/", "label": "bring-back"})]},
            {"wait": 1.0, "parts": [("text", "It's back above the message box.")]},
        ],
    },
    # More than one answer is allowed: Slack and Discord show this question as text, without buttons.
    "ask-several": {
        "ask": "Free some space on the NAS.",
        "steps": [
            {"wait": 1.0, "parts": [("text", "Looking at the biggest folders first."), SEARCH]},
            {"wait": 0.7, "parts": [sh("cd homelab && ./space-report --top 12", "List the biggest folders")]},
            {"wait": 1.0, "parts": [("tool", "ask_user", {"questions": [{
                "id": "folders", "header": "Folders", "question": "Which folders may I clean up?", "multiSelect": True,
                "options": [
                    {"label": "Old virtual machines", "description": "Frees 610 GB."},
                    {"label": "Downloads", "description": "Frees 140 GB."},
                    {"label": "Old phone backups", "description": "Frees 85 GB."},
                ],
            }]})]},
            {"wait": 1.0, "parts": [("text", "Done. The folders you picked are in the trash.")],
             "no_answer": "You didn't answer, so I left everything as it is."},
        ],
    },
    # A command that needs the user's OK (set tools.exec.mode to "ask" on the test gateway first).
    "approval": {
        "ask": "Point the photo app at the new drive.",
        "steps": [
            {
                "wait": 1.0,
                "parts": [("text", "Checking which drive the app uses now."), SEARCH],
            },
            {"wait": 2.0, "parts": [rd("homelab/README.md")]},
            {
                "wait": 0.8,
                "parts": [
                    sh(
                        "./switch-app photos",
                        "Point the photo app at the new drive",
                        workdir="homelab",
                        yieldMs=60000,
                    )
                ],
            },
            {
                "wait": 1.0,
                "parts": [
                    (
                        "text",
                        "The photo app now reads from the new drive. All albums opened fine.",
                    )
                ],
            },
        ],
    },  # fmt: skip
}  # fmt: skip

# A plan with twelve steps, more than Telegram and Discord list at once.
SERVER = [
    "Unpack the server", "Install the disks", "Install the system", "Create the users", "Set up the network", "Copy the photos",
    "Copy the videos", "Copy the documents", "Set up the backup", "Test the backup", "Set up the photo app", "Switch the old server off",
]  # fmt: skip


def server_plan(done, running=1):
    """The step list with the first `done` steps finished and the next one (or more) running."""
    return (
        "tool",
        "progress_card",
        {
            "markdown": "**Setting up the new server.**",
            "plan": [
                {
                    "step": step,
                    "status": "completed"
                    if i < done
                    else "in_progress"
                    if i < done + running
                    else "pending",
                }
                for i, step in enumerate(SERVER)
            ],
        },
    )


SCENES["server"] = {
    "ask": "Set up the new server.",
    "steps": [
        {"wait": 1.2, "parts": [("text", "I'll go through it step by step."), SEARCH]},
        {"wait": 0.8, "parts": [server_plan(1), sh("cd homelab && ./integrity-check --from 2019 --to 2021", "Check the disks", yieldMs=60000)]},
        {"wait": 0.8, "parts": [server_plan(12)]},
        {"wait": 1.0, "parts": [("text", "The new server is ready, and the old one is switched off.")]},
    ],
}  # fmt: skip

# The same plan seen early, with two steps at once in the middle, and near the end: which steps does each app show?
SCENES["server-steps"] = {
    "ask": "Set up the new server, one step after the other.",
    "steps": [
        {"wait": 1.2, "parts": [("text", "I'll go through it step by step."), SEARCH]},
        *(
            {"wait": 0.8, "parts": [plan, sh("cd homelab && ./integrity-check --from 2019 --to 2021", "Check the disks", yieldMs=60000)]}
            for plan in (server_plan(1), server_plan(5, 2), server_plan(10))
        ),
        {"wait": 0.8, "parts": [server_plan(12)]},
        {"wait": 1.0, "parts": [("text", "The new server is ready, and the old one is switched off.")]},
    ],
}  # fmt: skip

# The same plan in a job of ten minutes. Slack closes a live message after ten, so OpenClaw starts another one after eight.
SCENES["server-long"] = {
    "ask": "Set up the new server and test every disk.",
    "steps": [
        {"wait": 1.2, "parts": [("text", "I'll go through it step by step."), SEARCH]},
        *(
            {"wait": 0.8, "parts": [*([server_plan(i // 3)] if i % 3 == 0 else []), sh(" && ".join(["cd homelab"] + ["./integrity-check --from 2019 --to 2021"] * 3), f"Test disk {i + 1}", yieldMs=110000)]}
            for i in range(13)
        ),
        {"wait": 0.8, "parts": [server_plan(12)]},
        {"wait": 1.0, "parts": [("text", "The new server is ready, and every disk passed its test.")]},
    ],
}  # fmt: skip

# The agent hands the work to a helper and ends its turn until the helper is back: Discord and Telegram keep the status card.
SCENES["handoff"] = {
    "ask": "Let a helper find the cheapest cloud backup.",
    "steps": [
        {"wait": 1.0, "parts": [("text", "I'll send a helper to compare the prices."), ("tool", "ToolSearch", {"query": "select:mcp__openclaw__sessions_spawn,mcp__openclaw__sessions_yield", "max_results": 3})]},
        {"wait": 0.7, "parts": [("tool", "sessions_spawn", {"task": "Compare monthly prices for 2 TB of cloud backup.", "label": "Cloud backup prices", "taskName": "cloud_prices"})]},
        {"wait": 0.7, "parts": [("tool", "sessions_yield", {"acknowledgment": "Waiting for the helper's prices."})]},
    ],
}  # fmt: skip

# A scheduled job that finds nothing new: it reports no change to OpenClaw, and what it writes then must not stay in the chat.
SCENES["quiet-job"] = {
    "ask": "Look for new errors in the backup log.",
    "steps": [
        {"wait": 1.0, "parts": [("text", "Reading last night's log first."), sh("cd homelab && ./work 5 'Read the log'", "Read the log")]},
        {"wait": 0.7, "parts": [("tool", "ToolSearch", {"query": "select:mcp__openclaw__automations", "max_results": 1})]},
        {"wait": 0.7, "parts": [("tool", "automations", {"action": "record_result", "outcome": "no_change"})]},
        {"wait": 1.0, "parts": [("text", "No new errors since yesterday. The three warnings are the known ones about the old camera folder.")]},
    ],
}  # fmt: skip

# The answer to a question asked meanwhile ("By the way, are the videos included?") comes as a labelled note: see model.py.
SCENES["labelled"] = {
    "ask": "Check the photo backup against the originals.",
    "steps": [
        {"wait": 1.2, "parts": [("text", "I'll compare the two drives folder by folder."), SEARCH]},
        {"wait": 0.8, "parts": [sh("cd homelab && ./integrity-check --from 2019 --to 2021", "Compare 2019 to 2021", yieldMs=60000)]},
        {"wait": 1.0, "parts": [("note", "Yes, the videos are included: 1,877 files, 214 GB. Next I'm comparing 2022 to 2024."), sh("cd homelab && ./compare-copies --from 2022 --to 2024", "Compare 2022 to 2024", yieldMs=60000)]},
        {"wait": 1.0, "parts": [("text", "The photo backup is complete. All 48,210 files match the originals.")]},
    ],
}  # fmt: skip

# A turn that runs for hours: over a hundred short steps, an update now and then, and the user writing in the middle.
# What the user writes is answered with a message at the next step, as the real assistant does.
MARATHON = "Go through everything on the NAS and fix what you can. Take all the time you need."
MARATHON_NOTES = (
    "Checking {0} next.",
    "{0} looks fine. Comparing its dates with the list.",
    "Two files in {0} have the wrong owner, so I'm fixing those.",
    "{0} is done. Reading the notes of the last run.",
    "The check of {0} was slow. Trying it with fewer files at a time.",
    "{0} has a second copy nobody uses. Looking at which one is newer.",
    "That worked for {0}. Now the same for its older versions.",
)
MARATHON_FOLDERS = ("photos", "videos", "music", "documents", "scans", "backups", "projects", "receipts", "manuals", "archive")  # fmt: skip
MARATHON_PLAN = (
    "Check the folders",
    "Fix wrong owners",
    "Remove double copies",
    "Test the backups",
    "Write the summary",
)
SAID_LATER = re.compile(r"By the way, [^\n<]+")  # how the user's later messages in this scene begin


def tell(text):
    return ("tool", "message", {"action": "send", "final": False, "message": text})


def tell_included(said):
    asked = " and ".join(f"“{t.strip()}”" for t in said)
    return tell(
        f"You asked: {asked}\n\nYes, that's included. I'll come back to it once this folder is done."
    )


def marathon_steps(total=120):
    r = random.Random("marathon")
    steps = [
        {"wait": 0.6, "parts": [("text", "I'll load my tools and make a plan first."), SEARCH]}
    ]
    for n in range(1, total):
        folder = f"{r.choice(MARATHON_FOLDERS)}/{2009 + n % 18}"
        look = f"printf 'folder: {folder}\\nfiles: {r.randint(90, 9000)}\\nwrong owner: {r.choice([0, 0, 2])}\\n'"
        done = n * len(MARATHON_PLAN) // total
        if n % 24 == 1:
            plan = [{"step": t, "status": "completed" if i < done else "in_progress" if i == done else "pending"}
                    for i, t in enumerate(MARATHON_PLAN)]  # fmt: skip
            steps.append(
                {
                    "wait": 0.4,
                    "parts": [
                        (
                            "tool",
                            "progress_card",
                            {"markdown": f"**{n} folders checked.**", "plan": plan},
                        )
                    ],
                }
            )
        elif n % 24 == 0:
            steps.append(
                {
                    "wait": 0.4,
                    "parts": [
                        tell(
                            f"{n} folders are checked so far. Nothing is lost, and I fixed {n // 9} wrong owners. Carrying on."
                        )
                    ],
                }
            )
        else:
            steps.append(
                {
                    "wait": 0.5,
                    "parts": [
                        ("text", r.choice(MARATHON_NOTES).format(folder)),
                        sh(look, f"Look at {folder}"),
                    ],
                }
            )
    end = "**The NAS is in order.** I checked 115 folders, fixed 13 wrong owners and removed 4 double copies.\n\n- **Backups:** the last three can be restored.\n- **For you:** the drive in slot 2 is getting old. Plan a new one this spring."
    return [*steps, {"wait": 0.8, "parts": [("text", end)]}]


SCENES["marathon"] = {"ask": MARATHON, "steps": marathon_steps(), "meanwhile": tell_included}


# Questions about something pasted or attached. The answer says what arrived, so a line, a picture or a file that was
# lost on the way shows on screen.
LOG_LINE = re.compile(r"^\d\d:\d\d:\d\d .*$", re.M)


def about_log(got):
    lines = LOG_LINE.findall(got["text"])
    if not lines:
        return "I don't see a log in your message, only the question. Can you send it again?"
    bad = next((n for n, line in enumerate(lines, 1) if "ERROR" in line), None)
    where = f"Line {bad} says so: `{lines[bad - 1]}`" if bad else "I found no error in it."
    return (
        f"**The copy stopped because the drive was full.** {where}\n\nYour log has {len(lines)} lines, "
        f"from `{lines[0][:8]}` to `{lines[-1][:8]}`."
    )


def about_picture(got):
    n = len(got["pictures"])
    if not n:
        return "I don't see a picture in your message, only the text. Can you send it again?"
    if n == 1:
        return f"**That's the backup drive filling up.** Your picture came through ({got['pictures'][0]} pixels): at this pace the drive is full in 23 days."
    return f"**Those are {n} pictures of the backup drive.** They came through as {', '.join(got['pictures'])} pixels."


def about_file(got):
    names = re.findall(r"[\w ()-]+\.(?:csv|txt|pdf|md|zip|log|json|xlsx)\b", got["text"])
    names = list(dict.fromkeys(n.strip() for n in names))
    rows = len(re.findall(r"^\w[\w ./-]*,\d+,", got["text"], re.M))
    if not names and not rows:
        return "I don't see a file in your message, only the question. Can you send it again?"
    inside = f" I can read all {rows} rows of it." if rows else ""
    return f"**Nothing is missing.** I have your file ({', '.join(names) or 'without a name'}).{inside}"


# What a notification has to turn into plain text. The pause leaves time to put the app away.
SCENES["formatted"] = {
    "ask": "How did last night's backup go?",
    "steps": [
        {
            "wait": 9.0,
            "parts": [
                (
                    "text",
                    "**The backup is finished.** Details are in `backup.log`.\n\nIt took ~~45 minutes~~ 38 minutes.\n\n"
                    "- [x] Back up the photos\n- [ ] Test the restore\n\n---\n\nWant me to test the restore now?",
                )
            ],
        }
    ],
}

for name, ask, answer in (
    ("log", "What went wrong in this log?", about_log),
    ("photo", "What do you see in this picture?", about_picture),
    ("list", "Is anything missing in this list?", about_file),
):
    SCENES[name] = {"ask": ask, "answer": answer, "steps": [{"wait": 1.2, "parts": []}]}


LONG_READ = "Write me the full guide to cleaning up the NAS."


def long_read_text(sections=12):
    """About 2,000 words with lists, tables and code: does a long answer stay as smooth as a short one?"""
    said = ["Here is the whole guide. Each part stands on its own."]
    for n, folder in enumerate((MARATHON_FOLDERS * sections)[:sections], 1):
        said.append(
            f"## {n}. {folder.capitalize()}\n\n"
            f"Start with the folder **{folder}**. Most of what lies there was copied more than once over the years, "
            "so look for double files before you buy a bigger drive. Nothing is deleted in this step. You only make "
            "a list, read it in peace and decide what may go.\n\n"
            f"- Count the files in `/mnt/{folder}` and write the number down\n"
            "- Compare it with last month's copy, *not* with the one from last night\n"
            "- Open ten of the oldest files by hand, because a damaged file still has a name and a size\n\n"
            f"| Kind in {folder} | Files | Size |\n|---|---|---|\n"
            f"| Photos | {n * 911} | {n * 13} GB |\n| Videos | {n * 57} | {n * 88} GB |\n\n"
            f"```bash\ncd /mnt/{folder}\nfind . -type f -print0 | xargs -0 sha256sum > /tmp/{folder}-{n}.sums\n```\n\n"
            "When both lists agree, move the double files to the archive drive and leave them there for a month. If "
            "nobody asks for them, they can go. That wait is boring, and it has saved more family pictures than any "
            "backup software."
        )
    return "\n\n".join(said)


SCENES["long-read"] = {
    "ask": LONG_READ,
    "steps": [{"wait": 0.6, "parts": [("text", long_read_text())]}],
}

TITLES = {"handoff": "Cloud backup prices", "quiet-job": "Backup log check", "formatted": "Last night's backup", "log": "Failed copy", "photo": "Backup drive picture", "list": "Photo list", "marathon": "NAS clean-up", "long-read": "Clean-up guide",
          "labelled": "Photo backup check", "server": "New server", "server-steps": "New server"}  # fmt: skip
