#!/usr/bin/env python3
"""Scripted, realistically paced stand-in for the Anthropic Messages API (UX audit only).

Streams scenes (scenes.py) the way a real model does: a wait before the first token, thinking,
text in small uneven chunks, tool calls. Which scene plays is decided by the user's own message
text, so the chats on screen read like real ones. Stateless: the step is the number of assistant
turns after the message that started the scene, so retries and resumes replay correctly.

Usage: model.py PORT LOG [--speed 1.0]    (bench.py starts it; LOG keeps the last 2 to 4 MB)
Control while it runs: GET /ctl?fail=529&n=3   answer the next n scene requests with that status
                       GET /ctl?speed=2        play faster or slower
"""

import argparse
import base64
import json
import logging
import os
import random
import re
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from urllib.parse import parse_qs, urlparse

import scenes

LAST_CALL = [time.monotonic()]
STATE = {"speed": 1.0, "fail": 0, "fail_n": 0, "n": 0}
LOCK = threading.Lock()


def blocks_text(content):
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            out.append(b.get("text", ""))
        elif isinstance(b, dict) and b.get("type") == "tool_result":
            c = b.get("content")
            out.append(c if isinstance(c, str) else blocks_text(c))
    return "\n".join(out)


def picture_size(block):
    """'1200 x 800' of an image block (PNG and JPEG), else its type."""
    source = block.get("source") or {}
    data = base64.b64decode(source.get("data") or "")
    if data[:4] == b"\x89PNG":
        return "{} x {}".format(*struct.unpack(">II", data[16:24]))
    at = 2
    while data[:2] == b"\xff\xd8" and at + 9 < len(data):  # JPEG: walk to the frame header
        mark, length = data[at + 1], struct.unpack(">H", data[at + 2 : at + 4])[0]
        if mark in (0xC0, 0xC1, 0xC2):
            return "{1} x {0}".format(*struct.unpack(">HH", data[at + 5 : at + 9]))
        at += 2 + length
    return source.get("media_type") or "a picture"


def find_scene(messages):
    """(scene name, step index, steers seen, what came with the question) for this request; no name when nothing matches."""
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.get("role") != "user":
            continue
        text = blocks_text(m.get("content"))
        name = scenes.match(text)
        if name:
            after = messages[i + 1 :]
            step = sum(1 for x in after if x.get("role") == "assistant")
            blocks = m["content"] if isinstance(m["content"], list) else []
            pictures = [picture_size(b) for b in blocks if b.get("type") == "image"]
            later = [blocks_text(x.get("content")) for x in after if x["role"] == "user"]
            back = next(
                (n for n, x in enumerate(reversed(after)) if x["role"] == "assistant"), len(after)
            )
            new = "\n".join(blocks_text(x.get("content")) for x in after[len(after) - back :])
            said = scenes.scenes_more.SAID_LATER.findall(new)
            return name, step, later, {"text": text, "pictures": pictures, "just_said": said}
    return None, 0, [], {}


class Stream:
    def __init__(self, handler, model, usage):
        self.h, self.model, self.usage, self.index = handler, model, usage, 0
        self.rng = random.Random(7)

    def ev(self, name, data):
        self.h.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
        self.h.wfile.flush()

    def nap(self, s):
        time.sleep(max(0.0, s / STATE["speed"]))

    def start(self):
        self.ev("message_start", {"type": "message_start", "message": {
            "id": f"msg_ux_{int(time.time() * 1000)}", "type": "message", "role": "assistant",
            "model": self.model, "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": self.usage}})  # fmt: skip

    def chunks(self, text):
        """Uneven chunks of one to six words, like a real token stream."""
        words = re.findall(r"\S+\s*|\s+", text)
        i = 0
        while i < len(words):
            n = self.rng.choice((1, 1, 2, 2, 3, 3, 4, 6))
            yield "".join(words[i : i + n])
            i += n

    def block(self, start, deltas, delay):
        self.ev("content_block_start", {"type": "content_block_start", "index": self.index,
                                        "content_block": start})  # fmt: skip
        for d in deltas:
            self.ev("content_block_delta", {"type": "content_block_delta", "index": self.index,
                                            "delta": d})  # fmt: skip
            self.nap(self.rng.uniform(0.4, 1.7) * delay)
        self.ev("content_block_stop", {"type": "content_block_stop", "index": self.index})
        self.index += 1

    def thinking(self, text, delay=0.03, signature="dXgtYXVkaXQ="):
        self.ev("content_block_start", {"type": "content_block_start", "index": self.index,
                "content_block": {"type": "thinking", "thinking": "", "signature": ""}})  # fmt: skip
        for c in self.chunks(text):
            self.ev("content_block_delta", {"type": "content_block_delta", "index": self.index,
                    "delta": {"type": "thinking_delta", "thinking": c}})  # fmt: skip
            self.nap(self.rng.uniform(0.4, 1.7) * delay)
        self.ev("content_block_delta", {"type": "content_block_delta", "index": self.index,
                "delta": {"type": "signature_delta", "signature": signature}})  # fmt: skip
        self.ev("content_block_stop", {"type": "content_block_stop", "index": self.index})
        self.index += 1

    def text(self, text, delay=0.075):
        self.block({"type": "text", "text": ""},
                   ({"type": "text_delta", "text": c} for c in self.chunks(text)), delay)  # fmt: skip

    def tool(self, name, args, call_id):
        raw = json.dumps(args)
        parts = [raw[i : i + 24] for i in range(0, len(raw), 24)] or ["{}"]
        self.block({"type": "tool_use", "id": call_id, "name": name, "input": {}},
                   ({"type": "input_json_delta", "partial_json": p} for p in parts), 0.012)  # fmt: skip

    def stop(self, reason):
        self.ev("message_delta", {"type": "message_delta", "usage": {"output_tokens": 240},
                "delta": {"stop_reason": reason, "stop_sequence": None}})  # fmt: skip
        self.ev("message_stop", {"type": "message_stop"})


def signed_as(kind):
    """A signature that names the kind of its thinking block, at the place where Anthropic puts it (field 2 > 1 > 8)."""

    def field(number, data):
        return bytes([number << 3 | 2, len(data)]) + data

    return base64.b64encode(field(2, field(1, field(8, kind.encode())))).decode()


def resolve_tool(name, offered):
    """Scenes use OpenClaw's bare tool names; Claude Code sees them behind its MCP bridge."""
    if name in offered:
        return name
    mcp = f"mcp__openclaw__{name}"
    return mcp if mcp in offered or any(n.startswith("mcp__openclaw__") for n in offered) else name


def play(stream, step, offered, tag):
    if step.get("wait"):
        stream.nap(step["wait"])
    stream.start()
    for i, part in enumerate(step["parts"]):
        kind = part[0]
        if kind == "pause":
            stream.nap(part[1])
        elif kind == "think":
            stream.thinking(part[1])
        elif (
            kind == "note"
        ):  # what Anthropic calls a progress update: a thinking block labelled as a note for the user
            stream.thinking(part[1], signature=signed_as("narration"))
        elif kind == "text":
            stream.text(part[1], *(part[2:] or ()))
        elif kind == "tool":
            stream.tool(resolve_tool(part[1], offered), part[2], f"toolu_ux_{tag}_{i}")
        elif kind == "cut":
            raise ConnectionAbortedError("scripted mid-stream cut")
    stream.stop("tool_use" if any(p[0] == "tool" for p in step["parts"]) else "end_turn")


def exit_when_idle(seconds, every=60, leave=os._exit):
    """bench.py starts this as a unit of its own; an interrupted run would leave it on for good.
    bench.py up and reset start it again."""
    while time.monotonic() - LAST_CALL[0] < seconds:
        time.sleep(every)
    leave(0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("port", type=int)
    ap.add_argument("log")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--idle-hours", type=float, default=6, help="exit after this long unasked")
    a = ap.parse_args()
    STATE["speed"] = a.speed

    lines = logging.getLogger("model")
    lines.addHandler(RotatingFileHandler(a.log, maxBytes=2_000_000, backupCount=1))
    lines.setLevel(logging.INFO)

    def log(**kw):
        lines.info(json.dumps({"t": round(time.time(), 3), **kw}))

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def js(self, status, obj):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("content-length", "0")
            self.end_headers()

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/ctl":
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                with LOCK:
                    if "speed" in q:
                        STATE["speed"] = float(q["speed"])
                    if "fail" in q:
                        STATE["fail"], STATE["fail_n"] = int(q["fail"]), int(q.get("n", 1))
                return self.js(200, STATE)
            if u.path.rstrip("/").endswith("/models"):
                return self.js(200, {"object": "list", "data": [], "has_more": False})
            self.js(404, {"error": {"type": "not_found_error", "message": "stub: no such path"}})

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            body = json.loads(raw or b"{}")
            path = urlparse(self.path).path.rstrip("/")
            size = max(10, len(raw) // 4)
            if path.endswith("/count_tokens"):
                return self.js(200, {"input_tokens": size})
            if not path.endswith("/messages"):
                log(path=path, status=404)
                return self.js(404, {"error": {"type": "not_found_error", "message": "stub"}})
            msgs = body.get("messages") or []
            offered = {t.get("name") for t in body.get("tools") or [] if isinstance(t, dict)}
            name, idx, later, got = find_scene(msgs)
            last = blocks_text(msgs[-1].get("content")) if msgs else ""
            with LOCK:
                STATE["n"] += 1
                n = STATE["n"]
                fail = STATE["fail"] if name and offered and STATE["fail_n"] > 0 else 0
                if fail:
                    STATE["fail_n"] -= 1
            log(n=n, model=body.get("model"), scene=name, step=idx, tools=len(offered),
                stream=bool(body.get("stream")), fail=fail, last=last[-160:], pictures=got.get("pictures"),
                asked=got["text"][:300] + " ... " + got["text"][-900:] if "answer" in scenes.SCENES.get(name, {}) else None)  # fmt: skip
            if fail:
                kinds = {
                    429: "rate_limit_error",
                    529: "overloaded_error",
                    401: "authentication_error",
                }
                return self.js(fail, {"type": "error", "error": {
                    "type": kinds.get(fail, "api_error"), "message": scenes.ERRORS.get(fail, "stub")}})  # fmt: skip
            usage = {"input_tokens": 12, "cache_read_input_tokens": size,
                     "cache_creation_input_tokens": 900, "output_tokens": 1}  # fmt: skip
            if not offered or not name:
                text = scenes.utility_reply(body, last)
                step = {"wait": 0.4, "parts": [("text", text)]}
            else:
                step = scenes.step(name, idx, later, got)
            if not body.get("stream"):
                text = "".join(p[1] for p in step["parts"] if p[0] == "text") or "ok"
                return self.js(200, {"id": f"msg_ux_{n}", "type": "message", "role": "assistant",
                    "model": body.get("model"), "content": [{"type": "text", "text": text}],
                    "stop_reason": "end_turn", "stop_sequence": None, "usage": usage})  # fmt: skip
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("cache-control", "no-cache")
            self.send_header("connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                play(Stream(self, body.get("model"), usage), step, offered, f"{n}")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError) as e:
                log(n=n, cut=type(e).__name__)

        def parse_request(self):
            LAST_CALL[0] = time.monotonic()
            return super().parse_request()

        def log_message(self, *args):
            pass

    idle = (a.idle_hours * 3600,)
    threading.Thread(target=exit_when_idle, args=idle, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()


if __name__ == "__main__":
    main()
