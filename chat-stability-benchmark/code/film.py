"""The film of one recording: what the chat looked like at a given time. score.py asks it whether a fault was painted."""

import bisect
import json
import lzma
import pathlib
import statistics
import subprocess

PACKED = "film.xz"  # the small grey pictures the rules looked at, when the film itself is not there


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
