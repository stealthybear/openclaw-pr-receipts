#!/usr/bin/env python3
"""Pairs of two builds on one emulator: finish.py --copy C --gateway G --apks A B --first N --pairs K. Raw times only; judge.py judges."""

import argparse, json, os, pathlib, sys, time, traceback

# To read, not to run: phone, bench, slow_phone and wan_proxy drive my test machine and are not published.
D = pathlib.Path(__file__).resolve().parent
import phone, slow_phone  # noqa: E402
from wan_proxy import NETWORK_PROFILES, WanProxy  # noqa: E402

phone.HERE = D / "finish"  # its model.py


class Stamp(slow_phone.Hold):
    """Passes everything on at once and notes when each chat message goes to the phone."""

    log, pieces = None, 0

    async def up(self, r, w):
        await self.copy(r, w)

    def deliver(self, w, raw, body):
        w.write(raw)
        self.pieces += b'"assistant"' in body and b'"delta"' in body and len(body) < 1500
        if self.log and len(body) and b"tick" not in body[:60]:
            t = time.time()
            head = body[:20000].decode(errors="replace")
            try:
                m = json.loads(body)
                p = m.get("payload") or {}
                kind = [
                    m.get("type"),
                    m.get("event"),
                    p.get("state") if isinstance(p, dict) else None,
                    p.get("stream") if isinstance(p, dict) else None,
                    (p.get("data") or {}).get("phase")
                    if isinstance(p, dict) and isinstance(p.get("data"), dict)
                    else None,
                ]
            except ValueError:
                kind = [head[:80]]
            self.log.write(
                json.dumps(
                    [round(t * 1e6), len(body), "photograph" in head or "Step 9" in head, *kind]
                )
                + "\n"
            )
            self.log.flush()


def arm(me, stamp, apk, out):
    phone.sh(f"am force-stop {phone.PKG}")
    phone.adb("install", "-r", "-g", apk, check=True)
    phone.as_app("rm -f files/ux.off files/timer.txt")
    me.start(settle=4)
    me.new_chat()
    for turn in (1, 2, 3):
        stamp.pieces = 0
        if turn == 3:
            stamp.log = (out / "arrivals.jsonl").open("w")
        me.say("What is the plan?")
        end = time.time() + (90 if out.name == 'warmup' else 30)
        while stamp.pieces < 8:  # 1.4 s of answer: enough to scroll back to its start
            if time.time() > end:
                raise TimeoutError("the answer did not start")
            time.sleep(0.01)
        me.swipe(-290 if out.name.endswith('A') else -200, ms=700)
        time.sleep(0.6)
        moves, trace = 0, []
        for moves in range(
            5
        ):  # the two builds land elsewhere after the same swipe: bring both to the same lines
            live = [
                a[2]
                for a in me.atoms.values()
                if a[0] == "thread" and a[6].startswith("OpenClaw · Live")
            ]
            off = max(live) - 201 if live else -100
            trace.append([stamp.pieces, live, off])
            if abs(off) <= 8 or out.name.endswith(
                'A'
            ):  # the old build slips when dragged again while the answer grows
                break
            go = off + (12 if off > 0 else -12)  # 12: what a finger moves before the list follows
            y1, y2, x = (
                (290 + go / 2) * me.dpi,
                (290 - go / 2) * me.dpi,
                me.wide / 2 * me.dpi,
            )  # on the text: the message box starts at 490
            steps = "; ".join(
                f"input motionevent MOVE {x:.0f} {y1 + (y2 - y1) * i / 6:.0f}" for i in range(1, 7)
            )
            # The finger rests before it lifts, so the list does not glide on.
            phone.sh(
                f"input motionevent DOWN {x:.0f} {y1:.0f}; {steps}; sleep 0.15; input motionevent UP {x:.0f} {y2:.0f}"
            )
            time.sleep(0.5)
        placed = stamp.pieces
        place = sorted([a[2], a[6][:30]] for a in me.atoms.values() if a[0] == "thread")
        jump = bool(me.find("‹Jump to latest›"))
        if turn < 3:
            me.until_done(40)
            time.sleep(1.5)
            continue
        phone.as_app("touch files/ux.off")  # the screen reader rests while times are taken
        clocks = sorted(me.clock() for _ in range(5))
        time.sleep(8.5)  # the answer has ended about 4 s before this is over
        clocks = sorted(clocks + [me.clock() for _ in range(12)])
        stamp.log.close()
        stamp.log = None
        me.shot("end")
        (out / "end.png").write_bytes((me.out / "end.png").read_bytes())
        (out / "timer.txt").write_text(phone.as_app("cat files/timer.txt"))
        (out / "facts.json").write_text(
            json.dumps(
                {
                    "behind_ms": clocks[0][1],
                    "asked_ms": clocks[0][0] * 1000,
                    "jump_button": jump,
                    "place": place,
                    "moves": moves,
                    "trace": trace,
                    "pieces_when_placed": placed,
                    "load": os.getloadavg()[0],
                }
            )
        )
        phone.as_app("rm -f files/ux.off")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--copy", type=pathlib.Path)
    ap.add_argument("--gateway")
    ap.add_argument("--apks", nargs=2)
    ap.add_argument("--first", type=int)
    ap.add_argument("--pairs", type=int)
    a = ap.parse_args()
    out = pathlib.Path(os.environ["OCFIX_ANDROID_OUT"])
    gateway = phone.Gateway(a.gateway, a.copy, out)
    stamp = Stamp(gateway.port)
    proxy = WanProxy("127.0.0.1", stamp.start(), **NETWORK_PROFILES["good-wan"])
    phone.prepare(gateway, proxy.start())
    phone.Phone.film = lambda self: None
    try:  # the first run after boot is not counted
        (out / "warmup").mkdir(exist_ok=True)
        with phone.Phone(out / "warmup/log", proxy, gateway) as me:
            arm(me, stamp, a.apks[0], out / "warmup")
    except Exception as e:
        stamp.log = None
        print("warm-up run broke:", str(e)[:200], flush=True)
    for n in range(a.first, a.first + a.pairs):
        for side in "AB" if n % 2 else "BA":
            where = out / f"pair{n:02}-{side}"
            where.mkdir(parents=True, exist_ok=True)
            try:
                with phone.Phone(where / "log", proxy, gateway) as me:
                    arm(me, stamp, a.apks["AB".index(side)], where)
                print(f"{where.name} done {time.strftime('%H:%M:%S')}", flush=True)
            except Exception:
                stamp.log = None
                (where / "broke.txt").write_text(traceback.format_exc())
                print(f"!! {where.name} broke: {traceback.format_exc()[-300:]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
