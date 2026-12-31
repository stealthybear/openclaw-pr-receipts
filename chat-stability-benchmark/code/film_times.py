"""When was each picture of an iPhone film painted? The simulator's recorder says 1/60 s after the one before while anything
moves, however long it really took: up to 6 s off after a minute (2026-12-28). ios/add-recorder.py therefore draws the
log's clock into the picture: 20 cells of 6 pt, black or white: 1, 0, 16 bits of (ms / 50), 2 bits of check."""

import subprocess

STEP = 50  # ms
AROUND = STEP << 16  # after 54 minutes the clock starts anew
CELLS = "crop=360:12:48:165,format=gray,scale=20:1:flags=area"  # the film has 3 px per pt


def decode(cells):
    """ms (without the part above 54 minutes), or None when there is no clock in the picture."""
    if any(60 < c < 195 for c in cells):
        return None
    bits = [int(c > 127) for c in cells]
    value = int("".join(map(str, bits[2:18])), 2)
    good = bits[:2] == [1, 0] and bits[18] * 2 + bits[19] == value.bit_count() & 3
    return value * STEP if good else None


def right(stamps, clocks):
    """STAMPS: the film's own times in Unix ms. CLOCKS: what decode() read in each picture. Returns the true times."""
    out, base, shown = [], None, None  # base: (film's time, true time) where the clock last changed
    for stamp, clock in zip(stamps, clocks):
        if clock is not None and clock != shown:
            guess = base[1] + stamp - base[0] if base else stamp
            base, shown = (stamp, clock + round((guess - clock) / AROUND) * AROUND), clock
        if base is None:
            out.append(None)
            continue
        since = stamp - base[0]
        out.append(
            max(
                base[1] + (min(since, STEP - 1) if clock is not None else since),
                ((out or [0])[-1] or 0) + 1,
            )
        )
    if base is None:
        raise ValueError("no clock in the film: was the app built with ios/add-recorder.py?")
    first = next(n for n, t in enumerate(out) if t is not None)
    for n in range(first):  # before the app was there
        out[n] = out[first] - (stamps[first] - stamps[n]) - (first - n)
    return out


def clocks(video, options):
    """decode() of every picture that ffmpeg makes of VIDEO with these OPTIONS."""
    cut = ["ffmpeg", "-v", "error", "-i", str(video), *options, "-vf", CELLS, "-f", "rawvideo", "-"]
    raw = subprocess.run(cut, capture_output=True, check=True).stdout
    return [decode(raw[n : n + 20]) for n in range(0, len(raw), 20)]
