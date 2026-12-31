#!/usr/bin/env python3
"""The test bench: a throwaway gateway with the build to judge, the scripted model, and finished chats.
Usage: bench.py up --pkg VERSION|TGZ|live    build it, ~5 minutes. "live" is the user's gateway WITH our patches: good for
                                             finding bugs, never for a statement about upstream (ocfix pack makes the TGZ)
       bench.py reset                     back to the saved state (run.py does this before every batch)
       bench.py save                      keep the chats as they are now, for the phone or for later resets
       bench.py down                      remove the gateway, the saved state and the model

Every chat is made by real turns, so it looks and loads like a used one. Options: --gateway NAME (uxaudit)."""

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
OCFIX = HERE.parent / "ocfix"
CACHE = pathlib.Path.home() / ".cache/openclaw-fixes/ux-audit"
MODEL_PORT = 18995
MODEL_UNIT = "ux-audit-model"
SAVED = (
    "agents",
    "state",
    "claude-home",
    "workspace",
)  # what a chat changes in a gateway's profile
NEW_USER = {
    "chatSendShortcut": "modifier-enter"
}  # OpenClaw's defaults, except that the scenarios send with Ctrl+Enter

SEASONS = [f"{y}-{s}" for y in range(2008, 2025) for s in ("spring", "summer", "winter")]
# slug -> (title, folders to check: one question each). A folder named big-* takes dozens of tool calls.
# A scenario that writes has a chat of its own, so no scenario sees another one's messages.
CHATS = {
    "photo-archive": ("Photo archive check", SEASONS[:40]),
    "server-move": ("Server move", ["server-a", "server-b", "big-server-c"]),
    "wedding-films": ("Wedding films", [f"wedding-{n}" for n in range(1, 13)]),
    "scans": ("Old paper scans", ["scans-a", "scans-b", "scans-c", "scans-d"]),
    "holiday-videos": ("Holiday videos", ["italy", "norway", "crete", "camping", "ski-trip"]),
    "phone-photos": ("Phone photos", ["phone-2021", "phone-2022", "phone-2023", "phone-2024"]),
    "slides": ("Grandma's slides", ["slides-1", "slides-2", "slides-3"]),
    "school": ("School recordings", ["concert", "play", "graduation", "sports-day"]),
    "garden": ("Garden time-lapses", ["garden-front", "garden-back", "greenhouse"]),
    "drone": ("Drone footage", ["coast", "vineyard", "harbour", "lake", "old-town"]),
    "music": ("Music library", ["albums", "live-tapes", "podcasts", "mixes"]),
    "letters": ("Scanned letters", ["letters-1", "letters-2", "letters-3"]),
    "taxes": ("Tax documents", ["tax-2021", "tax-2022", "tax-2023", "tax-2024"]),
    "house": ("House renovation", ["kitchen", "bathroom", "attic", "roof", "invoices"]),
    "guitar": ("Guitar lessons", ["lesson-1", "lesson-2", "lesson-3"]),
    "drawings": ("Kids' drawings", ["drawings-a", "drawings-b", "drawings-c", "drawings-d"]),
    "raw-files": ("Camera raw files", ["raw-1", "raw-2", "raw-3", "raw-4", "raw-5"]),
    "old-laptop": ("Old laptop copy", ["desktop", "downloads", "mail-export", "programs"]),
    "short-note": ("Biggest folder", []),
}


def ocfix(*args, timeout=900):
    done = subprocess.run(
        [str(OCFIX), "gw", *args], capture_output=True, text=True, timeout=timeout
    )
    if done.returncode:
        raise RuntimeError(f"ocfix gw {' '.join(args[:3])}: {(done.stderr or done.stdout)[-600:]}")
    return done.stdout


def call(gateway, method, params):
    out = ocfix(
        "oc",
        gateway,
        "--",
        "gateway",
        "call",
        method,
        "--json",
        "--timeout",
        "180000",
        "--params",
        json.dumps(params),
    )
    return json.loads(out[out.index("{") :])


def profile(gateway):
    return pathlib.Path.home() / f".openclaw-ocfix-{gateway}"


def main_checkout():
    """Packed builds and work copies live there, not in a worktree of this project."""
    git = ["git", "-C", str(HERE), "rev-parse", "--path-format=absolute", "--git-common-dir"]
    return pathlib.Path(
        subprocess.run(git, capture_output=True, text=True, check=True).stdout.strip()
    ).parent


def live_build():
    """The packed build the live gateway runs."""
    version = subprocess.run(
        ["openclaw", "--version"], capture_output=True, text=True, check=True
    ).stdout
    commit = re.search(r"\((\w+)\)", version)[1]
    found = sorted(main_checkout().glob(f"store/{commit}*/openclaw-*.tgz"))
    return (
        str(found[0])
        if found
        else sys.exit(
            f"no packed build for {version.strip()} in {main_checkout()}/store: give --pkg"
        )
    )


def model_ctl(query=""):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return json.load(opener.open(f"http://127.0.0.1:{MODEL_PORT}/ctl?{query}", timeout=10))


def model_up():
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", MODEL_UNIT]).returncode:
        CACHE.mkdir(parents=True, exist_ok=True)
        unit = [
            "systemd-run",
            "--user",
            "--collect",
            "--quiet",
            "--unit",
            MODEL_UNIT,
            "-p",
            "MemoryMax=500M",
        ]
        subprocess.run(
            [
                *unit,
                "/usr/bin/python3",
                str(HERE / "model.py"),
                str(MODEL_PORT),
                str(CACHE / "model.jsonl"),
            ],
            check=True,
        )
        time.sleep(1.5)
    model_ctl("speed=1&fail=0&n=0")


def config(home):
    """The settings the user's live gateway has that change what a chat looks like, plus real Claude Code on the scripted model."""
    claude = {"agentRuntime": {"id": "claude-cli"}}
    env = {
        "CLAUDE_CONFIG_DIR": f"{home}/claude-home",
        "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{MODEL_PORT}",
        "ANTHROPIC_AUTH_TOKEN": "ux-audit-stub",
        # OpenClaw's own test hook: without it the two lines above are dropped before Claude Code starts.
        "OPENCLAW_LIVE_CLI_BACKEND_PRESERVE_ENV": '["ANTHROPIC_BASE_URL","ANTHROPIC_AUTH_TOKEN"]',
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    live = json.loads((pathlib.Path.home() / ".openclaw/openclaw.json").read_text())
    prefs = {
        k: v
        for k, v in live.get("ui", {}).get("prefs", {}).items()
        if k.startswith("chat") or k == "sidebarEntries"
    }
    return {
        "agents.defaults.model": {"primary": "anthropic/claude-opus-5-6"},
        "agents.defaults.models": {
            "anthropic/*": claude,
            "anthropic/claude-haiku-5-5": claude,
            "anthropic/claude-opus-5-6": claude,
        },
        "agents.defaults.utilityModel": {"primary": "anthropic/claude-haiku-5-5"},
        "agents.defaults.thinkingDefault": "medium",
        "messages.queue.mode": live.get("messages", {}).get("queue", {}).get("mode", "steer"),
        "messages.responseUsage": live.get("messages", {}).get("responseUsage", "off"),
        "ui.prefs": prefs,
        "tools.profile": "full",
        "tools.loopDetection.enabled": True,
        "tools.exec.backgroundMs": 45000,
        "plugins.entries.workboard.enabled": True,
        **{f"env.vars.{k}": v for k, v in env.items()},
    }


def up(gateway, pkg):
    home = profile(gateway)
    model_up()
    if not home.exists():
        print(
            ocfix(
                "new",
                gateway,
                "--pkg",
                live_build() if pkg == "live" else pkg,
                "--model",
                "stubapi/m1",
                "--cron",
            ).strip()[-400:],
            flush=True,
        )
    (home / "claude-home").mkdir(exist_ok=True)
    (home / "claude-home/.claude.json").write_text(
        json.dumps(
            {
                "hasCompletedOnboarding": True,
                "bypassPermissionsModeAccepted": True,
                "autoUpdates": False,
            }
        )
    )
    shutil.copytree(HERE / "homelab", home / "workspace/homelab", dirs_exist_ok=True)
    for merge in (["--merge"], []):  # a gateway that has them already: only objects can be merged
        batch = [
            {"path": k, "value": v}
            for k, v in config(home).items()
            if isinstance(v, dict) == bool(merge)
        ]
        ocfix("oc", gateway, "--", "config", "set", "--batch-json", json.dumps(batch), *merge)
    if "modelPolicy" in json.loads((home / "openclaw.json").read_text())["agents"]["defaults"]:
        ocfix("oc", gateway, "--", "config", "unset", "agents.defaults.modelPolicy")
    ocfix("start", gateway)
    model_ctl("speed=40")
    try:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda item: chat(gateway, *item), CHATS.items()))
    finally:
        model_ctl("speed=1")
    ocfix("stop", gateway)
    copy_state(home, CACHE / "saved" / gateway)
    ocfix("start", gateway)


def chat(gateway, slug, what):
    title, folders = what
    key = f"agent:main:{slug}"
    call(gateway, "sessions.create", {"agentId": "main", "key": key, "label": title})
    asks = [f"Check the folder {f} for damaged files." for f in folders] or [
        "Which folder is the biggest?"
    ]
    for n, ask in enumerate(asks):
        run = f"history-{slug}-{n}"
        call(gateway, "chat.send", {"sessionKey": key, "message": ask, "idempotencyKey": run})
        call(gateway, "agent.wait", {"runId": run, "timeoutMs": 170000})
    print(f"{title}: {len(asks)} questions", flush=True)


def copy_state(source, target):
    target.mkdir(parents=True, exist_ok=True)
    for name in SAVED:
        shutil.rmtree(target / name, ignore_errors=True)
        subprocess.run(
            ["cp", "-a", "--reflink=auto", str(source / name), str(target / name)], check=True
        )


def drop_old_phone_copies(days=2):
    """Copies whose run was killed before it could remove them. ctime: cp -a keeps the old mtime."""
    for copy in (CACHE / "phone").glob("*/"):
        if time.time() - copy.stat().st_ctime > days * 86400:
            shutil.rmtree(copy, ignore_errors=True)


def phone_copy(gateway, run):
    """The profile with the saved chats once more, for the gateway that runs next to the emulator."""
    drop_old_phone_copies()
    copy = CACHE / "phone" / run
    shutil.rmtree(copy, ignore_errors=True)
    copy.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cp", "-a", "--reflink=auto", str(profile(gateway)), str(copy)], check=True)
    shutil.rmtree(
        copy / "tmp"
    )  # holds the locks of the running gateway: with them the second one refuses to start
    (copy / "tmp").mkdir(mode=0o700)
    copy_state(CACHE / "saved" / gateway, copy)
    conf = json.loads((copy / "openclaw.json").read_text())
    conf["gateway"]["auth"] = {"mode": "none"}  # the phone gets in by pairing, not with a token
    for channel in conf.get("channels", {}).values():  # the first gateway is signed in there
        channel["enabled"] = False
    # With the stand-in key every chat on the phone has a warning box about OpenAI's list of models.
    conf["plugins"]["entries"]["openai"] = {"enabled": False}
    (copy / "openclaw.json").write_text(json.dumps(conf, indent=2))
    return copy


def reset(gateway, new_user=False, look=None):
    """Back to the saved chats, seen with the user's own display settings or with those of somebody new.
    look: display settings to try on top, such as {"chatShowToolCalls": True}."""
    saved = CACHE / "saved" / gateway
    if not saved.exists():
        sys.exit(f"no saved state for {gateway}: run bench.py up first")
    model_up()
    ocfix("stop", gateway)
    copy_state(saved, profile(gateway))
    look = (NEW_USER if new_user else config(profile(gateway))["ui.prefs"]) | (look or {})
    ocfix(
        "oc",
        gateway,
        "--",
        "config",
        "set",
        "ui.prefs",
        json.dumps(look),
        "--strict-json",
        "--replace",
    )
    ocfix("start", gateway)


def save(gateway):
    ocfix("stop", gateway)
    copy_state(profile(gateway), CACHE / "saved" / gateway)
    ocfix("start", gateway)


def down(gateway):
    ocfix("rm", gateway)
    for kept in ("saved", "phone"):
        shutil.rmtree(CACHE / kept / gateway, ignore_errors=True)
    subprocess.run(["systemctl", "--user", "stop", MODEL_UNIT], check=False)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("what", choices=["up", "reset", "save", "down"])
    ap.add_argument("--gateway", default="uxaudit")
    ap.add_argument("--pkg")
    a = ap.parse_args()
    if a.what == "up" and not a.pkg and not profile(a.gateway).exists():
        ap.error("up needs --pkg: say which build you judge (live = the user's, with our patches)")
    os.umask(0o077)
    up(a.gateway, a.pkg) if a.what == "up" else {"reset": reset, "save": save, "down": down}[
        a.what
    ](a.gateway)


if __name__ == "__main__":
    sys.exit(main())
