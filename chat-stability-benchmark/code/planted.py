#!/usr/bin/env python3
"""Does the benchmark see a glitch when there is one? A small chat page in real Chrome gets one planted glitch per rule,
and goes through the same recorder.js, film and score.py as OpenClaw. Every glitch has to be found, and nothing on the
pages that behave. Usage: planted.py [OUT]   (needs Python's playwright and Chrome; no gateway, no model)"""

import base64
import json
import pathlib
import sys
import tempfile

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scenes  # noqa: E402
import score  # noqa: E402
from bench import CHATS  # noqa: E402

TITLE, FOLDERS = CHATS["photo-archive"]
# case -> (what the person does, the rules that have to fail). Emptying the chat also takes text away: two rules.
CASES = {
    "calm-open": ("open", ()),
    "calm-loading-sign": ("open", ()),
    "calm-follow": ("say", ()),
    "calm-read": ("scroll", ()),
    "stays": ("say", ("stays",)),
    "once": ("say", ("once",)),
    "order": ("say", ("order",)),
    "reading": ("scroll", ("reading",)),
    "follow": ("say", ("follow",)),
    "blank": ("say", ("stays", "blank")),
    "opens": ("open", ("opens",)),
}


def texts(script, count=40):
    """Lines of the scripted chat that score.py can tell apart, one paragraph each."""
    parts = [
        p[1] for f in FOLDERS for s in scenes.folder_steps(f) for p in s["parts"] if p[0] == "text"
    ]
    lines = [x for part in parts for x in part.split("\n") if script.find(x) and len(x) < 90]
    return list(dict.fromkeys(lines))[:count]


def record(browser, folder, case, step, lines):
    (folder / "frames").mkdir(parents=True)
    with (folder / "log.jsonl").open("w") as log:
        page = browser.new_page(viewport={"width": 991, "height": 600})
        page.expose_binding("__uxSink", lambda _source, text: log.write(text + "\n"))
        page.add_init_script(path=HERE / "recorder.js")
        page.add_init_script(f"window.PLAN = {json.dumps([case, step, TITLE, lines])}")
        film = page.context.new_cdp_session(page)

        def picture(f):
            film.send("Page.screencastFrameAck", {"sessionId": f["sessionId"]})
            name = f"{int(f['metadata']['timestamp'] * 1000)}.jpg"
            (folder / "frames" / name).write_bytes(base64.b64decode(f["data"]))

        film.on("Page.screencastFrame", picture)
        film.send("Page.startScreencast", {"format": "jpeg", "quality": 70, "everyNthFrame": 1})
        page.goto((HERE / "planted.html").as_uri())
        page.wait_for_function("document.title === 'done'", timeout=30000)
        page.wait_for_timeout(400)
        page.close()


def main():
    script, wrong = score.Script(), 0
    lines = texts(script)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tmp)
        browser = p.chromium.launch(
            executable_path="/usr/bin/google-chrome", args=["--headless=new"]
        )
        for case, (step, rules) in CASES.items():
            record(browser, out / case, case, step, lines)
            result = score.judge(out / case, script, "web")
            found = {rule: f for rule, f in result.get("rules", {}).items() if f}
            ok = "rules" in result and set(found) == set(rules)
            wrong += not ok
            seen = ", ".join(f"{rule} ({f['ms']} ms, {f['far']} px)" for rule, f in found.items())
            print(
                "ok   " if ok else "WRONG",
                f"{case:18}",
                result.get("broken") or seen or "nothing found",
            )
        browser.close()
    print(f"{len(CASES) - wrong} of {len(CASES)} as planted")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
