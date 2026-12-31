# Does the Android reading fix make answers finish later?

Data and code behind [this comment](https://github.com/openclaw/openclaw/pull/234850#issuecomment-8266947783) on
[openclaw/openclaw#234850](https://github.com/openclaw/openclaw/pull/234850), which stops chat text from shaking while you
read an answer that is still being written. **In this emulator test it does not finish later: 31 ms earlier on average, 95% interval 58 to 4 ms earlier.**

Side A is `main` at `af6a4d7a107`. Side B is the same commit with the final version of the PR (`c156e0c68b9`).

## Recalculate it

Needs Python 3 and nothing else. From this folder:

    python3 code/judge.py data/counted                     # the posted result
    python3 code/judge.py data/counted --any-position      # with the two left-out pairs
    python3 code/judge.py data/not-used-different-lines --any-position
    python3 code/judge.py data/main-against-main

The output of each set is next to it as `.txt`.

| Set | What it is | Finish time, B minus A |
|---|---|---|
| `counted` | 30 pairs; 28 count, in 2 the builds did not show the same lines | −31 ms (−58 to −4) |
| `not-used-different-lines` | an earlier 30 pairs; the same swipe left the builds at different scroll positions, so it proves nothing. 25 were usable | −5 ms (−30 to +20) |
| `main-against-main` | the same build on both sides, 5 pairs: how much the measurement itself varies | +27 ms (−94 to +148) |

## How it was measured

- **Limit, set before the first comparison:** the whole 95% interval of the mean paired difference stays below +68 ms (20% of
  the 340 ms in the PR's own measurement) and below 20% of the median of side A. Main-thread CPU for the whole answer: below
  +20%. The script prints PASS or FAIL for this. Five pairs vary too much to pass, so `main-against-main` prints FAIL.
- **One run:** new chat, two warm-up answers, the third is measured. The answer has 2,824 characters and arrives in 36 pieces,
  180 ms apart (`code/paced_model.py`). After 8 pieces a finger scrolls up to the start of the answer.
- **Finish time:** from the last piece reaching the phone (sent, plus 30 ms of simulated network) to the end of the last frame
  within 1.5 s. The blinking cursor of the message box is left out.
- **Order:** A B, then B A, and so on. Six pairs per emulator start, API 36 emulator, unmodified Gateway 2026.12.24-beta.3.
- **Placing:** `main` slips when it is dragged again while the answer grows. So A got one long swipe, and B a normal swipe
  plus a correction to the same lines. Pairs more than 16 dp apart are left out. This was settled by looking at positions only.
- The placing changed between the two sets. The limit and the way times are calculated did not.

## What it does not show

- **It is an emulator.** Nobody has measured a physical phone here.
- **CPU for the whole answer** was 22% lower with the fix in `counted`, but about equal in the earlier set. It depends on where
  you read, so it is no gain to claim. CPU during the finish was equal in `counted`, but 26 ms higher in the earlier set.
- **The slowest layout step of the finish** takes longer with the fix: 3.7 ms against 0.2 ms.
- **You cannot repeat the whole run from these files.** `code/pairs.py` is there to read: the scripts that start the emulator
  and the Gateway belong to my test machine.

## Using the timer in your own setup

`code/UxTimer.kt` writes one line per drawn frame, and the main thread's CPU time every 20 ms, to `files/timer.txt`. Copy it to
`apps/android/app/src/debug/java/ai/openclaw/app/` and add this to `<application>` in the debug manifest:

    <provider android:name=".UxTimer" android:authorities="${applicationId}.uxtimer" android:exported="false" />

`f` lines: start of the frame (µs, phone clock), then total, layout, animation and draw time in µs, then lost reports.
`c` lines: time (µs), main-thread CPU so far (ns). `code/UxRecorder.kt` logs what is on screen; it was switched off
(an empty `files/ux.off`) while times were taken.

`arrivals.jsonl.xz` has one line per Gateway message: time (µs, computer clock), size, a flag that is not used, and its kind.
`facts.json` has the clock difference and what was on screen before the measurement.
