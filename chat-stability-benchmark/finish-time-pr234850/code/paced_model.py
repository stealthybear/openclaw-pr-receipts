"""The rig's scripted model plus one answer paced as in the maintainers' test: 2,824 characters, 36 pieces, 180 ms apart."""

import pathlib, sys, time

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[2] / "code")
)  # model.py and scenes.py of the benchmark
sys.path = [p for p in sys.path if p != str(pathlib.Path(__file__).resolve().parent)]
sys.modules.pop("model", None)
import model, scenes  # noqa: E402

PARTS = [
    "Copy the photos to a second disk every night, and check the copy once a month by opening a few of the pictures.",
    "Keep **three versions** of every folder, so a picture deleted by mistake can still be found a few weeks later.",
    "Put one more copy *outside the house*, because a fire or a burglar takes both disks at the same time.",
]
text, n = "Start with the nightly plan.\n\n", 0
while len(text) < 2824:
    n += 1
    text += f"## Step {n}\n\n{PARTS[n % 3]}\n\n- {PARTS[(n + 1) % 3]}\n- {PARTS[(n + 2) % 3]}\n\n"
ANSWER = text[:2823].rstrip().ljust(2823, "x") + "."
PIECES = [ANSWER[len(ANSWER) * i // 36 : len(ANSWER) * (i + 1) // 36] for i in range(36)]
scenes.SCENES["finish"] = {
    "ask": "What is the plan?",
    "steps": [{"wait": 1.2, "parts": [("text", ANSWER)]}],
}
real = model.Stream.text


def paced(self, text, delay=0.075):
    if text != ANSWER:
        return real(self, text, delay)
    self.ev(
        "content_block_start",
        {
            "type": "content_block_start",
            "index": self.index,
            "content_block": {"type": "text", "text": ""},
        },
    )
    due = time.monotonic()
    for i, piece in enumerate(PIECES):
        time.sleep(max(0, due + 0.18 * i - time.monotonic()))
        self.ev(
            "content_block_delta",
            {
                "type": "content_block_delta",
                "index": self.index,
                "delta": {"type": "text_delta", "text": piece},
            },
        )
    self.ev("content_block_stop", {"type": "content_block_stop", "index": self.index})
    self.index += 1


model.Stream.text = paced
if __name__ == "__main__":
    assert len(ANSWER) == 2824 and "".join(PIECES) == ANSWER
    model.main()
