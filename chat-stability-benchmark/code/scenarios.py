"""What a person does in a normal day with the Control UI. Each scenario gets a Person (drive.py) and
starts from its own page load; one that writes uses a chat no other scenario writes in (bench.py CHATS).
The docstring is the scenario's name in the report."""

import inspect
import json

LONG, MID = "Photo archive check", "Wedding films"
GUIDE = "How should I back up our family photos on the NAS?"
SLOW = "The nightly backup takes over four hours. Find out why and fix it."
CHECK = "Run the full integrity check on the archive."
SCRIPT = "Write me a script that sorts new photos by the date they were taken."
SHORT = "Which folder is the biggest?"
HEALTH = "Is my backup drive healthy?"
OFFSITE = "Make the monthly off-site copy and tell me when it's finished."


# Reading and moving around.


async def open_long(me):
    """Open a long chat from a cold start"""
    await me.open("/chat/main/photo-archive", settle=8)
    await me.shot("opened")


async def open_long_job(me):
    """Open a chat whose last answer took dozens of steps"""
    await me.open("/chat/main/server-move", settle=6)
    await me.shot("opened")
    me.mark("scroll up")
    await me.wheel(-900, notches=12)
    await me.rest(2)
    await me.shot("scrolled")


async def click_long(me):
    """Click a long chat in the sidebar"""
    await me.open("/chat/main/short-note")
    await me.open_thread(LONG)
    await me.rest(6)
    await me.shot("opened")


async def read_back(me):
    """Scroll back through a long chat, then jump to the newest message"""
    await me.open("/chat/main/photo-archive", settle=5)
    for n in range(8):
        me.mark(f"scroll up, part {n + 1}")
        await me.wheel(-1400, notches=14)
        await me.rest(1.2)
    await me.shot("scrolled-back")
    me.mark("keep reading, hands off")
    await me.rest(5)
    me.mark("click Latest")
    await me.latest()
    await me.rest(3)
    await me.shot("latest")


async def switch_and_return(me):
    """Leave a chat halfway, look at another one, and come back"""
    await me.open("/chat/main/photo-archive", settle=5)
    me.mark("scroll up to an older answer")
    await me.wheel(-2500, notches=20)
    await me.rest(1.5)
    await me.shot("before")
    await me.open_thread(MID)
    await me.rest(3)
    await me.open_thread(LONG)
    await me.rest(4)
    await me.shot("after")
    me.mark("click Latest")
    await me.latest()
    await me.rest(2)
    await me.open_thread(MID)
    await me.rest(3)
    await me.open_thread(LONG)
    await me.rest(4)
    await me.shot("after-latest")


async def skim_chats(me):
    """Click quickly through several chats, looking for something"""
    await me.open("/chat/main/short-note", settle=4)
    for title in (
        "Guitar lessons",
        LONG,
        "Tax documents",
        MID,
        "Drone footage",
        LONG,
        "Music library",
    ):
        await me.open_thread(title)
        await me.rest(1.1)
    await me.rest(3)
    await me.shot("last")


async def move_the_mouse(me):
    """Move the mouse over the messages and the sidebar without clicking"""
    await me.open("/chat/main/wedding-films", settle=5)
    await me.wheel(-1500, notches=12)
    await me.rest(1.5)
    me.mark("mouse over the messages")
    for y in range(120, 700, 12):
        await me.page.mouse.move(640, y)
        await me.rest(0.05)
    await me.shot("over-a-message")
    me.mark("mouse down the sidebar")
    for y in range(80, 700, 8):
        await me.page.mouse.move(180, y)
        await me.rest(0.05)
    await me.rest(1)
    await me.shot("over-the-sidebar")


async def resize(me):
    """Make the window smaller and larger while reading"""
    await me.open("/chat/main/photo-archive", settle=5)
    await me.wheel(-2600, notches=20)
    await me.rest(1)
    await me.shot("before")
    for width, height in ((760, 878), (1440, 900), (991, 878)):
        me.mark(f"window is now {width} wide")
        await me.page.set_viewport_size({"width": width, "height": height})
        await me.rest(2)
        await me.shot(f"at-{width}")


# Asking and watching.


async def follow_answer(me):
    """Ask something and watch the answer come in"""
    await me.open("/chat/main/scans", settle=3)
    await me.say(GUIDE)
    await me.until_done()
    await me.shot("done")
    await me.rest(3)


async def read_while_it_writes(me):
    """Scroll up to read the start of an answer that is still being written"""
    await me.open("/chat/main/letters", settle=3)
    await me.say(GUIDE)
    await me.sees("The nightly job")
    await me.wheel(-400, notches=10)
    me.mark("reading the start, hands off")
    await me.rest(2)
    await me.shot("reading")
    await me.until_done()
    await me.rest(3)
    await me.shot("done")


async def select_while_it_writes(me):
    """Select some text to copy while the answer is still coming in"""
    await me.open("/chat/main/slides", settle=3)
    await me.say(GUIDE)
    await me.sees("Nightly snapshot on the NAS")  # near the top: it must still be on screen
    me.mark("double-click a word, then wait")
    await me.select("Nightly snapshot on the NAS")
    selected = "getSelection().toString()"
    me.mark(f"selected: {await me.page.evaluate(selected)!r}")
    await me.shot("selected")
    await me.until_done()
    me.mark(f"selected at the end: {await me.page.evaluate(selected)!r}")
    await me.shot("done")
    await me.rest(2)


async def long_task(me):
    """Give it a long job in a new chat and watch"""
    await me.open("/chat/main/short-note", settle=3)
    await me.new_chat()
    await me.say(SLOW)
    await me.until_done()
    await me.shot("done")
    await me.rest(3)


async def long_task_in_old_chat(me):
    """Give it a long job in a chat with history"""
    await me.open("/chat/main/holiday-videos", settle=3)
    await me.say(SLOW)
    await me.until_done()
    await me.shot("done")
    await me.rest(3)


async def long_script(me):
    """Ask for a long script and watch the code come in"""
    await me.open("/chat/main/guitar", settle=3)
    await me.say(SCRIPT)
    await me.rest(6)
    await me.shot("during")
    await me.until_done()
    await me.shot("done")
    me.mark("show the hidden lines")
    await me.page.locator(".chat-thread:visible").get_by_text("hidden lines").last.click()
    await me.rest(1.5)
    await me.shot("expanded")


async def picture(me):
    """It sends a picture halfway"""
    await me.open("/chat/main/garden", settle=3)
    await me.say("Show me how the backups grew this year.")
    await me.until_done()
    await me.rest(1)
    await me.shot("done")
    await me.open("/chat/main/garden", settle=5)
    await me.shot("reloaded")


async def progress_updates(me):
    """Ask for updates along the way"""
    await me.open("/chat/main/short-note", settle=3)
    await me.new_chat()
    await me.say("Move the photo library to the new drive, and keep me posted.")
    await me.sees("Both copies match")
    await me.shot("during")
    await me.until_done(quiet=4)
    await me.shot("done")
    await me.open(me.page.url.split("#")[0].removeprefix(me.base), settle=5)
    await me.shot("reloaded")


async def background_result(me):
    """Start something that finishes later, and look at another chat meanwhile"""
    await me.open("/chat/main/phone-photos", settle=3)
    await me.say(OFFSITE)
    await me.until_done()
    await me.shot("answered")
    await me.open_thread(MID)
    await me.rest(20)
    await me.shot("elsewhere")
    await me.open_thread("Phone photos")
    await me.rest(4)
    await me.shot("back")


async def background_result_watched(me):
    """Start something that finishes later, and wait for it"""
    await me.open("/chat/main/music", settle=3)
    await me.say(OFFSITE)
    await me.until_done(quiet=20)
    await me.shot("done")


async def helpers(me):
    """It sends a helper off and works on in the meantime"""
    await me.open("/chat/main/short-note", settle=3)
    await me.new_chat()
    await me.say("Have a helper compare cloud backup prices while you check our upload speed.")
    for n in range(4):
        await me.rest(5)
        await me.shot(f"during-{n}")
    await me.until_done(quiet=12)
    await me.shot("done")


# Writing, stopping, changing one's mind.


async def draft_while_it_works(me):
    """Write the next message while it works"""
    await me.open("/chat/main/drone", settle=3)
    await me.say(SLOW)
    await me.rest(2)
    me.mark("write a draft")
    draft = "Thanks. When this is done, please also look at why the phone photos arrive a day late, and "
    await me.type(draft * 3, delay=110)
    await me.shot("draft")
    await me.until_done()
    await me.rest(2)
    await me.shot("done")
    me.mark("clear the draft")
    await me.clear()
    await me.rest(1)


async def steer(me):
    """Add something while it works"""
    await me.open("/chat/main/school", settle=3)
    await me.say(CHECK)
    await me.rest(7)
    await me.say("Also check the photos folder")
    for n in range(4):
        await me.rest(2)
        await me.shot(f"after-{n}")
    await me.until_done()
    await me.shot("done")
    await me.rest(3)
    me.mark("reload the page")
    await me.open("/chat/main/school", settle=5)
    await me.shot("reloaded")


async def two_follow_ups(me):
    """Send two more messages quickly while it works"""
    await me.open("/chat/main/drawings", settle=3)
    await me.say(CHECK)
    await me.rest(6)
    await me.say("Also check the photos folder")
    await me.rest(0.5)
    await me.say("And tell me how long it took")
    await me.rest(1)
    await me.shot("after-0")
    await me.rest(6)
    await me.shot("after-1")
    await me.until_done()
    await me.shot("done")
    await me.open("/chat/main/drawings", settle=5)
    await me.shot("reloaded")


async def tap_send_twice(me):
    """Click Send twice by accident, a little slower each time"""
    chats = {0.15: "taxes", 0.3: "school", 0.45: "garden", 0.7: "drone"}
    for gap, chat in chats.items():
        await me.open(f"/chat/main/{chat}", settle=3)
        await me.type(SHORT)
        await me.rest(0.5)
        box = await me.page.locator(".chat-send-btn:visible").last.bounding_box()
        at = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        me.mark(f"click Send twice, {gap} s apart")
        await me.page.mouse.click(*at)
        await me.rest(gap)
        await me.page.mouse.click(*at)
        await me.rest(1)
        await me.shot(f"after-{gap}")
        await me.rest(9)
        await me.shot(f"later-{gap}")


async def stop(me):
    """Stop it halfway and ask something else"""
    await me.open("/chat/main/taxes", settle=3)
    await me.say(GUIDE)
    await me.sees("The nightly job")
    me.mark("click Stop")
    await me.page.locator(".chat-send-btn--stop:visible").first.click()
    await me.rest(3)
    await me.shot("stopped")
    await me.say(SHORT)
    await me.until_done()
    await me.rest(2)
    await me.shot("done")
    await me.open("/chat/main/taxes", settle=5)
    await me.shot("reloaded")


async def a_question_back(me):
    """It asks a question before it goes on"""
    await me.open("/chat/main/old-laptop", settle=3)
    await me.say("Clean up the old backups.")
    await me.page.locator("section.chat-question-panel").wait_for(timeout=60000)
    await me.rest(1.5)
    await me.shot("asked")
    me.mark("start typing something else")
    await me.page.keyboard.type("hm, let me think", delay=80)
    await me.rest(1)
    await me.shot("typing")
    await me.clear()
    me.mark("click an answer")
    await me.page.get_by_text("Keep all 90").first.click()
    await me.rest(1)
    await me.shot("picked")
    submit = me.page.get_by_role("button", name="Submit")
    if await submit.count():
        await submit.first.click()
    await me.rest(1)
    await me.shot("submitted")
    await me.until_done()
    await me.shot("done")


async def typing_when_it_asks(me):
    """It asks a question while you are writing the next message"""
    await me.open("/chat/main/old-laptop", settle=3)
    await me.say("Clean up the old backups.")
    me.mark("write a draft")
    await me.type(
        "And please keep 3 copies of the 2 oldest ones. I still need them for the tax office, so ask me first if you are not sure.",
        delay=110,
    )
    await me.rest(1)
    await me.shot("typed")


async def type_in_long_chat(me):
    """Write a message in a long chat"""
    await me.open("/chat/main/photo-archive", settle=5)
    me.mark("write a draft of several lines")
    await me.type("This is a longer message with a few thoughts in it. " * 9, delay=60)
    await me.shot("draft")
    me.mark("clear the draft")
    await me.clear()
    await me.rest(1)


async def paste_a_lot(me):
    """Paste a long log into the message box"""
    await me.open("/chat/main/photo-archive", settle=4)
    text = "\n".join(
        f"03:{n % 60:02d}:12 scanned photos/2026/{n % 12 + 1:02d}  {n * 311} files"
        for n in range(160)
    )
    await me.ctx.grant_permissions(["clipboard-read", "clipboard-write"])
    await me.page.locator("textarea:visible").first.click()
    me.mark("paste 160 lines")
    await me.page.evaluate("t => navigator.clipboard.writeText(t)", text)
    await me.page.keyboard.press("Control+V")
    await me.rest(2)
    await me.shot("pasted")
    await me.clear()
    await me.rest(1)


async def draft_survives_switch(me):
    """Half-write a message, look something up in another chat, come back"""
    await me.open("/chat/main/raw-files", settle=3)
    await me.type("Before you do anything else, please", delay=60)
    await me.open_thread(MID)
    await me.rest(2.5)
    await me.shot("other")
    await me.open_thread("Camera raw files")
    await me.rest(2.5)
    await me.shot("back")
    me.mark("continue typing without clicking")
    await me.page.keyboard.type(" make a copy", delay=60)
    await me.rest(1)
    await me.shot("typed-on")
    await me.clear()
    await me.rest(1)


# Several things at once.


async def leave_a_running_chat(me):
    """Look at another chat while one is working, then come back"""
    await me.open("/chat/main/house", settle=3)
    await me.say(SLOW)
    await me.rest(9)
    await me.shot("before")
    await me.open_thread("Guitar lessons")
    await me.rest(6)
    await me.shot("elsewhere")
    await me.open_thread("House renovation")
    await me.rest(4)
    await me.shot("back")
    await me.open_thread("Guitar lessons")
    me.mark("wait in the other chat until it is done")
    await me.rest(40)
    await me.shot("finished-elsewhere")
    await me.open_thread("House renovation")
    await me.rest(4)
    await me.shot("back-after")


async def busy_sidebar(me):
    """Three chats work at the same time while you read a fourth"""
    await me.open("/chat/main/short-note", settle=3)
    for title, ask in (
        ("Music library", SLOW),
        ("Phone photos", CHECK),
        ("Grandma's slides", SLOW),
    ):
        await me.open_thread(title)
        await me.rest(2)
        await me.say(ask)
        await me.rest(1.5)
    await me.open_thread(MID)
    me.mark("read another chat, hands off")
    await me.page.mouse.move(650, 400)
    for n in range(5):
        await me.rest(9)
        await me.shot(f"reading-{n}")


async def second_window(me):
    """The same chat open in two windows, writing in one"""
    await me.open("/chat/main/letters", settle=3)
    other = await me.second()
    me.mark("send from the other window")
    await other.locator("textarea:visible").first.click()
    await other.keyboard.type(SHORT, delay=30)
    await other.keyboard.press("Control+Enter")
    await me.rest(8)
    await me.shot("this-window")
    await other.screenshot(path=str(me.out / "other-window.png"))


# Finding one's way around.


async def tour_of_the_pages(me):
    """Look at every page behind the icons on the left"""
    await me.open("/chat/main/wedding-films", settle=4)
    for name in (
        "People",
        "Automations",
        "Customize",
        "Usage",
        "Pages",
        "Search",
        "0 notifications",
        "Identity and app menu",
    ):
        me.mark(f"click {name}")
        await me.click(name)
        await me.rest(3)
        await me.shot(f"page-{name.split()[-1].lower()}")
        await me.page.keyboard.press("Escape")
        await me.rest(0.7)
    me.mark("back to the chats")
    await me.click("Sessions")
    await me.rest(3)
    await me.shot("page-sessions")


async def tour_of_the_menus(me):
    """Open every menu around a chat, one after the other"""
    await me.open("/chat/main/wedding-films", settle=4)
    names = (
        "Assistant · Agent menu",
        "Filter & sort",
        "Actions for",
        "Panels",
        "Add attachment",
        "Permissions",
        "Session context",
        "Chat model",
        "Effort",
    )
    for n, name in enumerate(names):
        me.mark(f"click {name}")
        await me.click(name)
        await me.rest(1.5)
        await me.shot(f"menu-{n}")
        await me.page.keyboard.press("Escape")
        await me.rest(0.7)
        if name == "Panels":
            await me.click(name)
    me.mark("right-click a chat in the sidebar")
    await me.page.locator("aside.sidebar").get_by_text("Tax documents").first.click(button="right")
    await me.rest(1.5)
    await me.shot("menu-chat")
    await me.page.keyboard.press("Escape")
    me.mark("click a chat in the Claude Code group")
    await me.page.locator("aside.sidebar").get_by_text("Check the folder").first.click()
    await me.rest(4)
    await me.shot("claude-code-chat")


async def slash_commands(me):
    """Type a slash and look for a command"""
    await me.open("/chat/main/wedding-films", settle=4)
    await me.type("/", delay=50)
    await me.rest(1.5)
    await me.shot("slash")
    await me.page.keyboard.type("sta", delay=150)
    await me.rest(1)
    await me.shot("sta")
    me.mark("Enter")
    await me.page.keyboard.press("Enter")
    await me.rest(1)
    await me.shot("entered")
    await me.page.keyboard.press("Control+Enter")
    await me.rest(5)
    await me.shot("status")


async def search_for_a_chat(me):
    """Look for something said long ago, and open it"""
    await me.open("/chat/main/wedding-films", settle=4)
    me.mark("click Search")
    await me.click("Search")
    await me.rest(1)
    await me.page.keyboard.type("vineyard", delay=90)
    await me.rest(4)
    await me.shot("results")
    me.mark("Enter")
    await me.page.keyboard.press("Enter")
    await me.rest(5)
    await me.shot("opened")


async def keyboard_only(me):
    """Pick a chat, write and go on without touching the mouse"""
    await me.open("/chat/main/wedding-films", settle=4)
    me.mark("click a chat, then just type")
    await me.open_thread("Tax documents")
    await me.rest(3)
    await me.page.keyboard.type("Which one", delay=80)
    await me.rest(1)
    await me.shot("typed-after-click")
    me.mark("open and close a menu, then just type")
    await me.click("Actions for")
    await me.rest(1)
    await me.page.keyboard.press("Escape")
    await me.rest(0.5)
    await me.page.keyboard.type(" is it", delay=80)
    await me.rest(1)
    await me.shot("typed-after-menu")
    me.mark("click on the text of a message, then just type")
    await me.page.mouse.click(650, 300)
    await me.rest(0.5)
    await me.page.keyboard.type(" again", delay=80)
    await me.rest(1)
    await me.shot("typed-after-text")


async def scroll_a_fresh_chat(me):
    """Open a chat and scroll up at once"""
    for chat in ("Drone footage", "Tax documents", "Scanned letters"):
        await me.open("/chat/main/short-note", settle=4)
        await me.open_thread(chat)
        await me.rest(3)
        await me.shot(f"opened-{chat.split()[0].lower()}")
        me.mark("scroll up")
        await me.wheel(-900, notches=12)
        await me.rest(3)
        await me.shot(f"scrolled-{chat.split()[0].lower()}")


async def stop_with_a_draft(me):
    """Want to stop it while the next message is half written"""
    await me.open("/chat/main/school", settle=3)
    await me.say(CHECK)
    await me.rest(4)
    await me.type("Wait, not the archive", delay=80)
    await me.rest(1)
    await me.shot("draft")
    me.mark("Escape")
    await me.page.keyboard.press("Escape")
    await me.rest(3)
    await me.shot("escape")
    await me.until_done()
    await me.shot("done")
    me.mark("reload")
    await me.page.reload(wait_until="commit")
    await me.rest(6)
    await me.shot("reloaded")


async def compact(me):
    """Shorten a long chat with /compact"""
    await me.open("/chat/main/wedding-films", settle=4)
    await me.say("/compact")
    await me.rest(1)
    await me.shot("entered")
    me.mark("send again, the first time only filled the word in")
    await me.page.keyboard.press("Control+Enter")
    for n in range(4):
        await me.rest(3)
        await me.shot(f"after-{n}")
    await me.until_done(60, quiet=5)
    await me.shot("done")


async def dark_mode(me):
    """Open a chat on a computer set to dark mode"""
    await me.page.emulate_media(color_scheme="dark")
    await me.open("/chat/main/wedding-films", settle=4)
    await me.shot("opened")
    await me.open_thread("Tax documents")
    await me.rest(3)
    await me.shot("switched")


async def real_threads(me):
    """Read some of your own chats (real.py copies them; the pictures are private)"""
    for n, key in enumerate(json.loads((me.profile / "real-threads.json").read_text())):
        _agent, agent, rest = key.split(":", 2)
        await me.open(f"/chat/{agent}/{rest}", settle=5)
        await me.shot(f"{n}-a")
        for part in "bcdef":
            me.mark(f"scroll up {part}")
            await me.wheel(-1300, notches=10)
            await me.rest(1.5)
            await me.shot(f"{n}-{part}")


def listed(names):
    return {n.replace("_", "-"): f for n, f in names.items() if inspect.iscoroutinefunction(f)}


ON_REQUEST = ("real-threads",)  # needs more than the standard bench
ALL = listed(globals())
