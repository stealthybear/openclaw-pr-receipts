# Does a message reach the running agent?

You write to an agent that is already working. In OpenClaw's `steer` mode, the
[docs](https://docs.openclaw.ai/concepts/queue-steering) say when your message joins the running work and when it waits for
a turn of its own. This table checks each promise: where you write, in which chat, and what started the work.

## Results

| Date | OpenClaw | Passed | Rows |
|---|---|---|---|
| 2026-12-31 | unmodified `main`, c94e8c98378 | 95 of 109 | [rows](results/2026-12-31-main-c94e8c98378/rows.txt) |

Each row is one sentence, such as "the same person in a Slack thread steers a Claude Code turn started by a background
command". It fails when the message waits though it should join, or joins though it should wait.

## Run it

The table is a patch with tests only. It changes nothing in OpenClaw itself. In a checkout of `openclaw/openclaw`:

    git checkout c94e8c98378
    git apply steering-checklist.patch
    pnpm install --frozen-lockfile
    pnpm test src/auto-reply/reply/agent-runner-steer-checklist.test.ts
    pnpm test src/gateway/server-methods/chat-send-steering-checklist.test.ts

On a newer commit the patch may need small updates, because it uses internal test helpers.

## What it doesn't show

- It tests the decision (join or wait), with a stand-in for the agent and the chat services. It doesn't show that a real
  Telegram, Slack or Discord server delivers the message.
- Expected results come from the docs. Two kinds of row go further and name the issue they come from in the test: work handed
  over by another chat (openclaw/openclaw#232045), and jobs that report to another chat (openclaw/openclaw#234467).
- "Codex, ACPX or built-in" is one group: they save the same thing in the part tested here.
- One Discord row passes for the wrong reason. The owner rightly waits for a job that reports to another chat, but only
  because Discord channels hold back every message sent during a job.

Mistakes in the table or a missing situation: please open an issue here.
