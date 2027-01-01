# Does the chat stay still?

A benchmark for the OpenClaw chat on Web, Android and iPhone. It plays the same everyday scenes in each app, films the
screen, and checks whether text that a person has seen flashes, jumps, vanishes, changes order or shows twice.
The goal is a table of zeros. Tracking issue: [openclaw/openclaw#234413](https://github.com/openclaw/openclaw/issues/234413).

I wrote this for my own bug reports; it is not an official OpenClaw benchmark. If you think a rule or a result is wrong,
please say so in the tracking issue.

## Results

| Date | OpenClaw build | Web | Android | iPhone | Files |
|---|---|---|---|---|---|
| 2026-12-31 | unmodified `main`, 17c13055fdb | 11 of 67 failed | not run | not run | [table](results/2026-12-31-main-17c13055fdb/table.txt) |
| 2026-12-31 | unmodified release 2026.12.25 | 22 of 67 failed | not run | not run | [table](results/2026-12-31-release-2026.12.25/table.txt) |
| 2026-12-28 | unmodified `main`, 9de66602e0b | 12 of 67 failed | 22 of 67 failed | 10 of 67 failed | [table](results/2026-12-28-main-9de66602e0b/table.txt) |

Each result names the exact build. A build with extra patches is always labelled as one.

**How to read a table.** A row is a scene, a column is a rule. `2/3` means the rule broke in two of three runs, and any
break counts as a failed check. `-` means the scene doesn't test that rule. `?` is a broken recording, never a pass. The two
rows below the scenes show how long and how far the worst fault of a failed run typically was.

Separate test: [does the Android reading fix make answers finish later?](finish-time-pr234850/README.md) (2026-12-31)

## The rules

| Rule | Promise to the reader |
|---|---|
| stays | Text that was shown doesn't disappear |
| once | No text stands there twice |
| order | Texts don't swap places |
| reading | While you read back, the text doesn't move |
| follow | While you watch an answer, the chat doesn't jump back |
| blank | The chat is never empty without a loading sign |
| opens | A chat opens in its place and doesn't move after its text is there |

A rule breaks when the fault lasts 50 ms, or comes twice within a second. For movement it also has to be at least 8 px
(dp on Android, pt on iPhone). Movement that the person caused by scrolling or sending doesn't count.

The 11 scenes are in [common_scenes.py](code/common_scenes.py): open a chat, ask something, scroll up while the answer comes
in, leave and return, add a message, stop, lose the network, and so on.

## How it measures

1. A test Gateway runs real Claude Code. A script plays the model behind it, so every run gets the same texts and pauses.
2. A recorder inside each app logs which text stands where, frame by frame. The screen is filmed at the same time.
3. [score.py](code/score.py) follows the scripted texts through the log. It uses the same rules for all three apps and doesn't
   look at how an app is built.
4. A fault counts only if the film shows the chat change at that moment. This removes faults that were in the log but never
   on the screen.

## Check it yourself

Score the published recordings again. This needs only a recent Python 3:

    cd results/2026-12-28-main-9de66602e0b
    python3 ../../code/score.py web=web-1,web-2,web-3 android=android-1,android-2,android-3 ios=ios-1,ios-2,ios-3

It should print exactly [table.txt](results/2026-12-28-main-9de66602e0b/table.txt), then list every fault with its time and text.
The two results from 2026-12-31 have Web recordings only: leave out `android=…` and `ios=…` there.

See whether it catches a glitch at all. This plants one glitch per rule in a small chat page in real Chrome, next to four
pages that behave. It needs Chrome, ffmpeg and Python's `playwright`:

    python3 code/planted.py

Expected: `11 of 11 as planted`.

## Limits

- **Not a speed test.** The apps ran in Chrome, an Android emulator and an iPhone simulator on different machines. Don't
  compare "opens after" between them.
- **One agent.** All scenes use Claude Code. Other agents may behave differently.
- **Passing isn't perfect.** The rules follow message text. They don't check pictures, menus, the sidebar or animations.
- **The planted glitches test the Web chain only.** The Android and iPhone recorders are separate code.
- **Not everything is here.** The published film is the part the scorer looked at, shrunk to small grey pictures. The full
  recordings are about 12 GB. The scripts that start the Gateway and tap through the apps depend on my test machine and are
  not included, so you can recheck the results here but not yet record new ones.
- **Why not CLS?** Google's Cumulative Layout Shift works only in browsers, and it can't tell that text vanished, repeated or
  changed order.
