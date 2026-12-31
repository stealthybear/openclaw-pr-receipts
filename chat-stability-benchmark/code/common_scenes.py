"""The benchmark's scenes: one list of steps, played the same way in the web app, the Android app and the iPhone app.
scenarios.py and phone_scenarios.py explore each app in its own way; only these are compared (score.py).

Every step is written to the log as ["act", ms, "begin|end STEP ARGUMENT"]. score.py takes from it what the person
was doing (typing, scrolling, reading back, watching), so it never has to guess that from an app's scroll numbers.
A scene that writes has a chat no other benchmark scene writes in."""

from scenarios import CHECK, GUIDE, LONG, MID, SHORT, SLOW

LATER = "Also check the photos folder"
UP = -500  # px on the web, dp and pt on the phones: a bit more than half a screen

SCENES = {
    "bench-open": ("Open a long chat", [("open", LONG), ("rest", 6)]),
    "bench-return": (
        "Read back in a chat, look at another one, come back",
        [("open", LONG), ("rest", 4), ("scroll", UP), ("scroll", UP), ("rest", 3), ("open", MID), ("rest", 4),
         ("open", LONG), ("rest", 5)],
    ),
    "bench-read-back": (
        "Scroll back through a long chat, read, jump to the newest message",
        [("open", LONG), ("rest", 4), *[("scroll", UP), ("rest", 2)] * 6, ("rest", 4), ("latest", ""), ("rest", 4)],
    ),
    "bench-answer": (
        "Ask something and watch the answer come in",
        [("open", "Old paper scans"), ("rest", 4), ("say", GUIDE), ("done", ""), ("rest", 4)],
    ),
    "bench-read-while-writing": (
        "Scroll up and read while the answer is still being written",
        [("open", "Scanned letters"), ("rest", 4), ("say", GUIDE), ("sees", "The nightly job"), ("scroll", UP),
         ("done", ""), ("rest", 4)],
    ),
    "bench-long-task": (
        "Give it a job with many steps and watch",
        [("open", "Holiday videos"), ("rest", 4), ("say", SLOW), ("done", ""), ("rest", 4)],
    ),
    "bench-leave-and-return": (
        "Look at another chat while it works, and come back",
        [("open", "House renovation"), ("rest", 4), ("say", SLOW), ("sees", "The log shows two full scans"),
         ("open", MID), ("rest", 4), ("open-busy", "House renovation"), ("done", ""), ("rest", 4)],
    ),
    "bench-add-message": (
        "Add a message while it works",
        [("open", "School recordings"), ("rest", 4), ("say", CHECK), ("sees", "Starting the full check"), ("rest", 2),
         ("say", LATER), ("done", ""), ("rest", 4)],
    ),
    "bench-stop": (
        "Stop it halfway and ask something else",
        [("open", "Tax documents"), ("rest", 4), ("say", GUIDE), ("sees", "The nightly job"), ("stop", ""),
         ("rest", 3), ("say", SHORT), ("done", ""), ("rest", 4)],
    ),
    "bench-network-gap": (
        "Lose the network for ten seconds in the middle of an answer",
        [("open", "Drone footage"), ("rest", 4), ("say", GUIDE), ("sees", "What to set up"), ("offline", ""),
         ("rest", 10), ("online", ""), ("rest", 3), ("sees", "Want me to write"), ("done", ""), ("rest", 4)],
    ),
    "bench-send-offline": (
        "Send a message while the network is gone",
        [("open", "Guitar lessons"), ("rest", 4), ("offline", ""), ("rest", 2), ("say", SHORT), ("rest", 6),
         ("online", ""), ("rest", 6), ("done", ""), ("rest", 4)],
    ),
}  # fmt: skip


def log(me, edge, step, what):
    me.note("act", f"{edge} {step} {what}".strip())


async def on_the_web(me, steps):
    async def network(on):
        await me.wifi(on)

    do = {
        "open": me.open_thread,
        "open-busy": me.open_thread,
        "rest": me.rest,
        "scroll": lambda dy: me.wheel(dy, notches=14),
        "latest": lambda _: me.latest(),
        "say": me.say,
        "sees": lambda text: me.sees(text, 150),
        "done": lambda _: me.until_done(),
        "stop": lambda _: me.page.locator(".chat-send-btn--stop:visible").first.click(),
        "offline": lambda _: network(False),
        "online": lambda _: network(True),
    }
    await me.open("/chat/main/short-note")
    for step, what in steps:
        log(me, "begin", step, what)
        if await do[step](what) is False:
            raise TimeoutError(f"{step} {what}")
        log(me, "end", step, what)
    log(me, "end", "scene", "")


def on_a_phone(me, steps):
    do = {
        "open": me.open_thread,
        "open-busy": me.open_thread,
        "rest": me.rest,
        "scroll": me.swipe,
        "latest": lambda _: me.latest(),
        "say": me.say,
        "sees": lambda text: me.sees(text, timeout=150),
        "done": lambda _: me.until_done(),
        "stop": lambda _: me.tap("‹Stop"),
        "offline": lambda _: me.proxy.network_down(),
        "online": lambda _: me.proxy.network_up(),
    }
    me.start()
    for step, what in steps:
        log(me, "begin", step, what)
        if do[step](what) is False:
            raise TimeoutError(f"{step} {what}")
        log(me, "end", step, what)
    log(me, "end", "scene", "")


def playable(player):
    def scene(title, steps):
        def play(me):
            return player(me, steps)

        play.__doc__ = title
        return play

    return {name: scene(*what) for name, what in SCENES.items()}


WEB, PHONE = playable(on_the_web), playable(on_a_phone)
