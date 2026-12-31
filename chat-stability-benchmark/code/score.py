#!/usr/bin/env python3
"""The benchmark: which promises to the reader each app breaks. Same scenes, same rules, same texts for all three.
Usage: score.py web=RUN1,RUN2,RUN3 android=... ios=...    (folders with the bench-* recordings of common_scenes.py)

It follows the scripted paragraphs, never an app's own building blocks, so one glitch is one glitch whether the app
draws the message as one piece or as twenty. What the person was doing comes from the log's "act" lines.

  stays     text that was shown never disappears           once    no text stands there twice
  order     texts never swap places                        reading while you read back, the text does not move
  follow    while you watch, the chat never jumps back     blank   never an empty chat without a loading sign
  opens     a chat opens in its place: once its text is there, it does not move (ms: how long the wrong place stood)

A rule fails when the fault lasted 50 ms or came twice within a second, and moved 8 px/dp/pt where it is about
moving, and only when the film shows the chat change at that moment. "-": the scene does not test that rule.
"?": the recording is broken or missing; that is never a pass.
Look at the film (strip.py) before you publish a failure. The goal is a table of zeros."""

import bisect
import json
import lzma
import pathlib
import re
import statistics
import subprocess
import sys

import scenes
from bench import CHATS
from common_scenes import SCENES

RULES = ("stays", "once", "order", "reading", "follow", "blank", "opens")
LASTS_MS, AGAIN_MS, MOVED = 50, 1000, 8
EDGE = 24  # text this close to the edge of the view may have been scrolled out of it
GLIDE_MS = 1500  # a list glides on after the finger or the wheel has stopped, at least this long
STILL_MS = (
    100  # and as long as it has not once stood still for this long (an iPhone's takes up to 3 s)
)
SWAP_MS = 150  # an iPhone row's text is mounted this soon after the one it replaces has gone
MIXED_MS = 300  # and texts on top of each other are a half-done line only when they are apart again this soon
SENT_MS = 500  # the phone's keyboard closes, the chat goes to its end
KEY = 16  # letters it takes to know which text this is
IOS_TOP = 116
DRAWER = "‹Close navigation menu›"  # Android draws it while its sidebar is open
PACKED = "film.xz"  # the small grey pictures the rules looked at, when the film itself is not there
LOADING = re.compile(r"load|spinner|skeleton|shimmer", re.IGNORECASE)


def plain(text):
    return re.sub(r"[\W_]+", "", text).lower()


class Script:
    """Every text the scripted model and the person can write, line by line, and the chats that have it."""

    def __init__(self):
        self.lines = {}  # start of the line -> {line}
        self.chats = {}  # line -> titles of the chats whose history has it
        twice = set()
        for title, folders in CHATS.values():
            seen = set()
            for folder in folders:
                steps = scenes.folder_steps(folder)
                texts = [f"Check the folder {folder} for damaged files."]
                texts += [p[1] for s in steps for p in s["parts"] if p[0] == "text"]
                for line in self.split(texts):
                    if line in seen:
                        twice.add(line)
                    seen.add(line)
                    self.chats.setdefault(line, set()).add(title)
        live = [s["ask"] for s in scenes.SCENES.values()] + ["Also check the photos folder"]
        live += [p[1] for s in scenes.SCENES.values() for x in s.get("steps", ()) for p in x["parts"] if p[0] == "text"]  # fmt: skip
        live.append("You also asked about the photos folder: 212,480 files, all intact.")
        for line in {
            *self.chats,
            *self.split(live),
        } - twice:  # said twice: nobody can tell which one it is
            self.lines.setdefault(line[:KEY], set()).add(line)
        self.known = {}

    @staticmethod
    def split(texts):
        for text in texts:
            for raw in text.split("\n"):
                if not raw.startswith("|") and len(line := plain(re.sub(r"\]\([^)]*\)", "", re.sub(r"^\d+\.", "", raw)))) >= KEY:  # fmt: skip
                    yield line

    def find(self, shown):
        """The scripted line this text is, as far as it is written; None when it is something else or could be two."""
        if shown not in self.known:
            text = plain(shown)
            hits = [
                x
                for x in self.lines.get(text[:KEY], ())
                if x.startswith(text) or text.startswith(x)
            ]
            hits = [max(hits, key=len)] if hits and text.startswith(max(hits, key=len)) else hits
            self.known[shown] = hits[0] if len(hits) == 1 else None
        return self.known[shown]

    def within(self, shown):
        """[line, how far down in the piece it stands (0 to 1)] for each scripted line in one piece of text: the
        iPhone draws all notes of a running answer as one. Only the first one's place is exact."""
        rows = shown.split("\n")
        heights = [1 + len(row) // 45 for row in rows]
        return [
            (line, sum(heights[:n]) / sum(heights))
            for n, row in enumerate(rows)
            if (line := self.find(row))
        ]


def frames_of(lines, empty=lambda start, end: False):
    """[ms, top, bottom, {id: (y, height, text)}, loading sign, anything there] per painted frame that differs."""
    if any(line[0] == "row" for line in lines):
        yield from ios_frames(lines, empty)
        return
    atoms, top, bottom = {}, 0, 10**6
    for line in lines:
        if line[0] != "f":
            continue
        _, t, scroll, changed, gone = line
        for i, *_ in gone:
            atoms.pop(i, None)
        for i, region, _x, y, _w, h, _opacity, op, text in changed:
            was = atoms[i][3] if i in atoms else ""
            atoms[i] = (region, y, h, was + text if op == "+" else text if op == "=" else was)
        if "thread" in scroll:
            _, _, client, top = scroll["thread"]
            bottom = top + client
        thread = {
            i: a[1:] for i, a in atoms.items() if a[0] == "thread" and not a[3].startswith("‹")
        }
        loading = any(
            a[0] in ("thread", "page") and LOADING.search(a[3][:40]) for a in atoms.values()
        )
        # No message box: this is another page. The phone's drawer: it still covers the chat behind it.
        elsewhere = "composer" not in {a[0] for a in atoms.values()} or DRAWER in {
            a[3] for a in atoms.values()
        }
        yield t, top, bottom, thread, loading, bool(thread) or elsewhere


def ios_frames(lines, empty=lambda start, end: False):
    """The app's own probe with ios/add-recorder.py: rows by name, paragraphs as "text/ID" with their words apart.

    When an answer is finished the app swaps its block for a row. A line written in the middle of that is half done:
    the new texts are mounted within SWAP_MS, but their place is known only in the next line, or old and new places are
    mixed and texts lie on each other. The screen never shows that state but goes straight to the next, so
    the next line counts from then on, unless the film is EMPTY in between."""
    held = None
    for frame, mounted in ios_lines(lines):
        if held:
            swap = mounted and mounted - held[0] <= SWAP_MS
            mixed = frame[0] - held[0] <= MIXED_MS and overlap(held[3]) and not overlap(frame[3])
            if not (swap or mixed) or empty(held[0], frame[0]):
                yield held
            else:
                frame = (held[0], *frame[1:])
        held = frame
    if held:
        yield held


def overlap(texts):
    places = sorted((y, y + h) for y, h, _ in texts.values())
    return any(two[0] < one[1] - MOVED for one, two in zip(places, places[1:]))


def ios_lines(lines):
    """(frame, when the first text was mounted since the frame before)."""
    words, started, mounted = {}, False, None
    for line in lines:
        if line[0] != "row":
            continue
        try:
            event = json.loads(line[2])
        except ValueError:
            continue
        started |= event.get("e") == "start"
        if event.get("e") == "text":
            words[event["k"]] = event["v"]
        if event.get("e") == "mount" and event["k"].startswith("text/"):
            mounted = mounted or line[1]
        if not started or "f" not in event:
            continue
        rects = event["f"]
        if "composer" not in rects:
            continue
        top, bottom = IOS_TOP, rects["composer"][0]
        shown = {
            k: r
            for k, r in rects.items()
            if r[1] - r[0] >= 2 and min(r[1], bottom) - max(r[0], top) >= 3
        }
        loading = "loading" in rects
        # While the grey bars stand there, the texts are laid out but still invisible.
        thread = {} if loading else {k: (r[0], r[1] - r[0], words.get(k, "")) for k, r in shown.items() if k.startswith("text/")}  # fmt: skip
        there = any(k not in ("composer", "run-tail", "loading") for k in shown)
        yield (line[1], top, bottom, thread, loading, there), mounted
        mounted = None


class Film:
    """The pictures decide. While an app swaps one row for another, its log can name places that were never painted
    (iPhone, 2026-12-27: 200 ms of texts in the wrong order while the screen stood still)."""

    SLACK_MS = 60  # a picture can be this much earlier than the log says
    LATE_MS = {
        "ios": 60,
        "android": 500,
        "web": 60,
    }  # or later: the emulator's film runs up to 0.4 s behind
    # The part with the messages: no sidebar (a wide picture has one), no header, no message box.
    CHAT = ("crop=w='if(gt(iw,ih),iw*2/3,iw)':h='if(gt(iw,ih),ih*0.72,ih*0.64)':x='if(gt(iw,ih),iw/3,0)':y=ih*0.14,"
            "scale=240:240:flags=area,format=gray")  # fmt: skip
    PART = 0.004  # of the chat has to look different: more than a spinner, less than a line of text

    def __init__(self, folder, app):
        self.late = self.LATE_MS[app]
        self.pictures = sorted(
            (int(p.stem), p) for p in (pathlib.Path(folder) / "frames").glob("*.jpg")
        )
        self.times = [t for t, _ in self.pictures]
        self.seen = {}
        if not self.pictures and (packed := pathlib.Path(folder) / PACKED).exists():
            head, pixels = lzma.decompress(packed.read_bytes()).split(b"\n", 1)
            self.times, kept = json.loads(head)
            size = 240 * 240
            self.seen = {n: pixels[i * size : (i + 1) * size] for i, n in enumerate(kept)}

    def pack(self, folder):
        """Keep only what the rules looked at, so that others can check the table without gigabytes of pictures."""
        kept = sorted(self.seen)
        head = json.dumps([self.times, kept]).encode()
        body = b"".join(self.seen[n] for n in kept)
        (pathlib.Path(folder) / PACKED).write_bytes(lzma.compress(head + b"\n" + body, preset=6))

    def chat(self, n):
        if n not in self.seen:
            if not self.pictures:
                raise LookupError(f"{PACKED} lacks picture {n}: this scorer needs the full film")
            cut = [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(self.pictures[n][1]),
                "-vf",
                self.CHAT,
                "-f",
                "rawvideo",
                "-",
            ]
            self.seen[n] = subprocess.run(cut, capture_output=True, check=True).stdout
        return self.seen[n]

    def empty(self, start, end):
        """Whether the chat went (nearly) empty at any time from START to END: hardly any ink left."""
        first = max(0, bisect.bisect_right(self.times, start - self.SLACK_MS) - 1)
        if not self.times or not (before := self.ink(first)):
            return False
        last = bisect.bisect_right(self.times, end + self.late)
        return any(self.ink(n) < before / 5 for n in range(first + 1, last))

    def ink(self, n):
        paper = statistics.median_low(self.chat(n))
        return sum(abs(p - paper) > 25 for p in self.chat(n))

    def shows(self, start, end):
        """Whether the chat looked different at any time from START to END than just before."""
        if not self.times:
            return True
        first = max(0, bisect.bisect_right(self.times, start - self.SLACK_MS) - 1)
        for n in range(first + 1, bisect.bisect_right(self.times, end + self.late)):
            changed = sum(abs(a - b) > 25 for a, b in zip(self.chat(first), self.chat(n)))
            if changed >= self.PART * 240 * 240:
                return True
        return False


class Faults:
    """Times at which a rule was broken: [from, to, how far, what]."""

    def __init__(self):
        self.open, self.found = {}, []

    def now(self, t, key, broken, far=0, what=""):
        fault = self.open.get(key)
        if broken and not fault:
            self.open[key] = [t, t, far, what]
        elif broken:
            fault[2] = max(fault[2], far)
        elif fault:
            fault[1] = t
            self.found.append(self.open.pop(key))

    def end(self, t, keys=None):
        for key in [k for k in self.open if keys is None or k in keys]:
            self.now(t, key, False)

    def noticed(self):
        """Those that lasted, or came again at once."""
        faults = sorted(self.found)
        seen = [f for f in faults if f[1] - f[0] >= LASTS_MS]
        for one, two in zip(faults, faults[1:]):
            if two[0] - one[0] <= AGAIN_MS:
                seen += [f for f in (one, two) if f not in seen]
        return seen

    def worst(self):
        """What a person would have noticed, or None."""
        seen = self.noticed()
        if not seen:
            return None
        first = max(seen, key=lambda f: (f[1] - f[0], f[2]))
        return {"times": len(seen), "at": first[0], "ms": first[1] - first[0], "far": round(max(f[2] for f in seen)),
                "text": first[3], "all": [[f[0], f[1] - f[0], round(f[2]), f[3]] for f in sorted(seen)]}  # fmt: skip


class Watch:
    def __init__(self, script):
        self.script = script
        self.faults = {rule: Faults() for rule in RULES}
        self.tested = set()
        self.shown = {}  # line -> [(y, height)] now
        self.rough = (
            set()
        )  # lines whose place is only an estimate now: no movement is judged by them
        self.place = {}  # line -> its place in the chat: y without what the whole chat moved
        self.since, self.last = (
            {},
            {},
        )  # line -> when it came (back) into view, when it was last there
        self.moved = 0  # how far the whole chat has moved
        self.gliding, self.stepped, self.step = (
            False,
            0,
            0,
        )  # still on its way; its last step: when, how far
        self.calm = self.high = (
            0  # where it was when the reading began; the furthest up it got while following
        )
        self.above = {}  # (one, two) -> True when one stood above two at first
        self.now_above = {}  # the same, when both were last there
        self.lost = set()  # the texts in view when all of them went at once
        self.live = False  # an answer is coming: new text may fill the whole view
        self.mode, self.until = (
            "start",
            0,
        )  # what the person does, and until when they are the cause of what moves
        self.chat = self.opened = None
        self.begun = False  # since the tap there was something to see
        self.asked, self.opens = None, []
        self.stood = 0  # since when the chat stands where it is now
        self.top, self.bottom = 0, 10**6

    def act(self, t, edge, step, what):
        if edge == "end" and step not in ("open", "open-busy", "say", "scroll", "latest"):
            return
        if step in ("open", "open-busy", "say", "scroll", "latest"):
            for rule in ("stays", "reading", "follow", "opens"):
                self.faults[rule].end(t)
            self.faults["blank"].end(t)
            self.mode, self.until = "busy", 10**15
        if edge == "begin":
            return
        if step.startswith("open"):
            self.chat, self.opened, self.asked, self.begun = what, None, t, False
            self.mode, self.until = step, t
            self.place, self.above, self.now_above, self.since = {}, {}, {}, {}
            self.faults["order"].end(t)
            self.faults["once"].end(t)
        elif step == "say":
            self.mode, self.until, self.live = "follow", t + SENT_MS, True
        elif step == "latest":
            self.mode, self.until, self.live = "follow", t + GLIDE_MS, False
        elif step == "scroll":
            self.mode, self.until = "read", t + GLIDE_MS
        self.gliding = step in ("scroll", "latest")
        self.fresh = True

    def frame(self, t, top, bottom, texts, loading, there):
        before, self.shown = self.shown, {}
        resized, self.top, self.bottom = bottom - self.bottom, top, bottom
        self.rough = set()
        for y, h, text in texts.values():
            for n, (line, down) in enumerate(self.script.within(text)):
                if n and not top <= y + h * down <= bottom:
                    continue
                if n:
                    self.rough.add(line)
                self.shown.setdefault(line, []).append((y + h * down, h))
        if self.mode == "start":
            return
        self.look_blank(t, loading, there)
        if self.mode.startswith("open") and self.opened is None:
            busy = (
                self.mode == "open-busy"
            )  # its running answer may fill the view: no old chat has those lines
            mine = [
                x
                for x in self.shown
                if self.chat in self.script.chats.get(x, [self.chat] if busy else ())
            ]
            if not mine:
                return  # the chat they left may stay until this one is there
            self.opened, self.fresh = t, True
            self.opens.append(t - self.asked)
        self.look_twice(t)
        self.look_order(t)
        self.look_moves(t, resized, before)
        self.look_gone(t)

    def look_blank(self, t, loading, there):
        if self.mode == "busy":
            return
        self.begun |= loading or there
        if not self.begun:
            return  # they came from an empty page: nothing went away. How long it lasts is in "opens after".
        self.tested.add("blank")
        self.faults["blank"].now(t, "", not loading and not there, 0, "nothing there")

    def look_twice(self, t):
        self.tested.add("once")
        for line in {*self.shown, *self.faults["once"].open}:
            places = sorted(y for y, _ in self.shown.get(line, ()))
            self.faults["once"].now(
                t, line, len(places) > 1, places[-1] - places[0] if places else 0, line
            )

    def look_order(self, t):
        self.tested.add("order")
        lines = sorted((at[0][0], line) for line, at in self.shown.items() if len(at) == 1)
        there = {line for _, line in lines}
        self.faults["order"].end(
            t, [p for p in self.faults["order"].open if not there.issuperset(p)]
        )
        for n, (y1, one) in enumerate(lines):
            for y2, two in lines[n + 1 :]:
                if y2 - y1 < MOVED:
                    continue
                pair = (one, two) if one < two else (two, one)
                right = self.above.setdefault(pair, pair[0] == one)
                self.now_above[pair] = pair[0] == one
                self.faults["order"].now(
                    t, pair, right != (pair[0] == one), y2 - y1, f"{one[:40]} / {two[:40]}"
                )

    def look_moves(self, t, resized, before):
        """How far the chat as a whole moved since the frame before, and whether the person wanted that."""
        now = {
            line: at[0][0]
            for line, at in self.shown.items()
            if len(at) == 1 and line not in self.rough
        }
        if not now:
            return
        back = not self.lost.isdisjoint(self.shown)
        if back:  # the view had only jumped away
            self.faults["stays"].open.pop("lost", None)
            self.lost = set()
        known = [y - self.place[line] for line, y in now.items() if line in self.place]
        jumped, was = 0, self.moved
        if known:
            self.moved = statistics.median_low(sorted(known))
        elif self.place and self.mode != "busy" and t >= self.until:
            # Not one of the texts is still there: a whole view further. Fine only for the answer they wait for.
            old = self.higher(max(now, key=now.get)) or all(
                self.chat in self.script.chats.get(line, ()) for line in now
            )
            jumped = self.bottom - self.top if old or not self.live else 0
            self.faults["stays"].end(t)
            if (
                jumped and self.mode == "follow" and not back
            ):  # a fault of "stays" too, unless one of them comes back
                self.lost = set(self.place)
                self.faults["stays"].now(t, "lost", True, 0, max(self.place, key=self.place.get))
            self.place, self.since = {}, {}
        for line, y in now.items():
            if line not in before or line not in self.since:
                self.since[line] = t
            self.place[line], self.last[line] = y - self.moved, t
        if self.mode == "busy":
            return
        if t < self.until or self.fresh:
            if self.moved != was:
                self.stepped, self.step = t, self.moved - was
            self.fresh = t < self.until  # moves until then are the person's own
            self.calm = self.high = self.moved
            self.stood = t
            if self.mode == "follow" and resized:
                self.high = self.moved
            return
        if self.gliding and (step := self.moved - was):
            self.gliding = (
                t - self.stepped <= STILL_MS and (step > 0) == (self.step > 0) and not jumped
            )
            self.stepped, self.step = t, step
            if self.gliding:
                self.calm = self.high = self.moved
        far = self.moved - self.calm
        if (
            self.mode == "open"
        ):  # each move is one fault, as long as the wrong place stood there before it
            self.tested.add("opens")
            if abs(far) > MOVED or jumped:
                self.faults["opens"].found.append(
                    [self.stood, t, jumped or abs(far), min(now, key=now.get)]
                )
                self.stood, self.calm = t, self.moved
            return
        if self.mode == "read":
            rule = "reading"
            self.faults[rule].now(t, "", abs(far) > MOVED, abs(far), min(now, key=now.get))
        else:
            self.high = min(self.high, self.moved)
            back, rule = self.moved - self.high, "follow"
            self.faults[rule].now(t, "", back > MOVED, back, min(now, key=now.get))
        self.tested.add(rule)
        if jumped:  # nothing is left to measure how long it was away: the jump itself is the fault
            self.faults[rule].end(t)
            self.faults[rule].found.append([t, t + LASTS_MS, jumped, min(now, key=now.get)])
            self.calm = self.high = self.moved

    def higher(self, lowest):
        """Whether texts are known that stand below the LOWEST one in view: the view went back up."""
        return any(
            lowest in pair and (pair[0] == lowest) == first and not self.shown.keys() >= {*pair}
            for pair, first in self.now_above.items()
        )

    def look_gone(self, t):
        """Texts that should be in view, judged by where the texts around them are now."""
        if self.mode == "busy" or t < self.until:
            for line in [x for x in self.place if x not in self.shown]:
                del self.place[line]  # scrolled away, or never judged
            self.faults["stays"].end(t)
            return
        self.tested.add("stays")
        there = sorted((at[0][0], line) for line, at in self.shown.items())
        for line in list(self.place):
            gone = line not in self.shown and self.belongs(line, there)
            self.faults["stays"].now(t, line, gone, 0, line)
            if line not in self.shown and not gone:
                del self.place[line]

    def belongs(self, line, there):
        """Whether this text, not drawn now, should be in view: its neighbours are, and nothing pushed it out."""
        sides = [self.now_above.get((x, line), not self.now_above.get((line, x), True)) for _, x in there
                 if (x, line) in self.now_above or (line, x) in self.now_above]  # fmt: skip
        if True in sides and False in sides:
            return True  # a text that stood above it is there, and one that stood below it
        known = [
            (self.place[x], y)
            for y, x in there
            if x in self.place and self.since[x] <= self.last[line]
        ]
        above = [k for k in known if k[0] < self.place[line]]
        below = [k for k in known if k[0] > self.place[line]]
        if not known:
            return (
                not there
            )  # the whole chat is gone; when other texts are there, look_moves calls it a jump
        # At an end of the view: text that came in on that side since then may have pushed it out.
        edge = there[0][1] if below else there[-1][1]
        if self.since.get(edge, 0) > self.last[line]:
            return False
        place, y = min(below) if below else max(above)
        return self.top + EDGE <= y + self.place[line] - place <= self.bottom - EDGE


def from_the_tap(acts, taps):
    """An "open" step begins with looking for the chat in the list. What counts starts with its last tap."""
    begun, out = 0, []
    for t, edge, step, what in acts:
        if edge == "begin":
            begun = t
        elif step.startswith("open"):
            t = max([x for x in taps if begun <= x <= t], default=t)
        out.append((t, edge, step, what))
    return out


def judge(folder, script, app, pack_to=None):
    """{"broken": why} or {"rules": {rule: None or its worst fault}, "opens": [ms], "t0": ms} of one recording."""
    log, packed = pathlib.Path(folder) / "log.jsonl", pathlib.Path(folder) / "log.jsonl.xz"
    if not log.exists() and not packed.exists():
        return {"broken": "not recorded"}
    lines = []
    for raw in (log.read_text() if log.exists() else lzma.decompress(packed.read_bytes()).decode()).splitlines():
        try:
            lines.append(json.loads(raw))
        except ValueError:
            pass  # the page went away in the middle of a write
    acts = [(line[1], *(line[2].split(" ", 2) + [""])[:3]) for line in lines if line[0] == "act"]
    trouble = [
        line[2]
        for line in lines
        if line[0] == "mark" and re.search("broke|gave up|bounced", line[2])
    ]
    if trouble or not any(act[1:3] == ("end", "scene") for act in acts):
        return {"broken": (trouble or ["it never came to its end"])[0]}
    watch = Watch(script)
    acts = from_the_tap(
        acts, [line[1] for line in lines if line[0] == "in" and line[2] == "pointerup"]
    )
    film = Film(folder, app)
    events = [(a[0], 0, a) for a in acts] + [(f[0], 1, f) for f in frames_of(lines, film.empty)]
    frames, last, due = 0, None, None
    for t, kind, event in sorted(events, key=lambda e: e[:2]):
        # Only frames that differ are in the log. A screen that stands still is judged too: after each act, and
        # once more when what moves is no longer the person's doing.
        if last and due is not None and due < t:
            watch.frame(due, *last[1:])
            due = None
        if kind:
            watch.frame(*event)
            last = event
            frames += 1
        else:
            watch.act(*event)
            if last:
                watch.frame(t, *last[1:])
            due = watch.until if watch.until > t and watch.mode != "busy" else None
    unseen = 0
    for rule, faults in watch.faults.items():
        faults.end(acts[-1][0])
        faults.found = faults.noticed()
        # A fault shows when it begins; a chat that opened in the wrong place, when it leaves that place.
        painted = [
            f
            for f in faults.found
            if film.shows(f[0], f[1] if rule == "opens" else min(f[1], f[0] + AGAIN_MS))
        ]
        unseen += len(faults.found) - len(painted)
        faults.found = painted
    if pack_to:
        film.pack(pack_to)
    wanted = sum(act[1] == "end" and act[2].startswith("open") for act in acts)
    if len(watch.opens) < wanted:
        return {"broken": f"saw the text of {len(watch.opens)} of {wanted} opened chats"}
    return {
        "t0": lines[0][1],
        "frames": frames,
        "unseen": unseen,  # faults of the log that the film does not show
        "opens": watch.opens,
        "rules": {rule: watch.faults[rule].worst() for rule in RULES if rule in watch.tested},
    }


def cell(runs, rule):
    good = [r for r in runs if "rules" in r]
    if not good:
        return "?"
    tested = [r for r in good if rule in r["rules"]]
    if not tested:
        return "-"
    failed = [r["rules"][rule] for r in tested if r["rules"][rule]]
    return f"{len(failed)}/{len(tested)}" + ("?" if len(good) < len(runs) else "")


def how_bad(runs_of_scenes):
    """Two rows under the table: how long and how far the worst fault of a failed recording typically was."""
    rows = {"typical length, ms": "ms", "typical jump, px/dp/pt": "far"}
    for name, key in rows.items():
        cells = []
        for rule in RULES:
            worst = [r["rules"][rule][key] for runs in runs_of_scenes for r in runs if r.get("rules", {}).get(rule)]
            cells.append(f"{statistics.median(worst):.0f}" if worst and (key == "ms" or max(worst)) else "-")
        yield f"{name:26}" + "".join(f"{c:>9}" for c in cells)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    script, total = Script(), {}
    for arg in sys.argv[1:]:
        app, folders = arg.split("=", 1)
        print(f"\n{app:26}" + "".join(f"{rule:>9}" for rule in RULES) + "   opens after")
        failing = tested = 0
        for name in SCENES:
            runs = [
                judge(pathlib.Path(folder) / name, script, app) for folder in folders.split(",")
            ]
            total.setdefault(app, {})[name] = runs
            cells = [cell(runs, rule) for rule in RULES]
            tested += sum(c[0] not in "-?" for c in cells)
            failing += sum(c[0] not in "-?0" for c in cells)
            opens = zip(*[r["opens"] for r in runs if "opens" in r])
            print(f"{name:26}" + "".join(f"{c:>9}" for c in cells) + "   "
                  + ", ".join(f"{statistics.median(o):.0f} ms" for o in opens))  # fmt: skip
            for n, r in enumerate(runs):
                if "broken" in r:
                    print(f"    run {n + 1} BROKEN: {r['broken'][:120]}")
        print(*how_bad(total[app].values()), sep="\n")
        print(f"{app}: {failing} of {tested} promises broken (goal: 0)")
        for name, runs in total[app].items():
            for n, r in enumerate(runs):
                for rule, f in r.get("rules", {}).items():
                    if f:
                        print(f"  {name} run {n + 1} {rule}: {f['times']}x, worst {f['ms']} ms {f['far']} px at "
                              f"{(f['at'] - r['t0']) / 1000:.2f}s “{f['text'][:60]}”")  # fmt: skip
    pathlib.Path("score.json").write_text(json.dumps(total, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
