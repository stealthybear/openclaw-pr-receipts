# ClawSweeper review numbers: code and data

Everything behind the figures in [openclaw/clawsweeper#2519](https://github.com/openclaw/clawsweeper/issues/2519).
All of it comes from public GitHub pages of `openclaw/openclaw`, collected 29–31 December 2026.

## Check the figures

```
python3 analyze.py
```

This needs only Python 3.10 or newer. It takes seconds, prints every figure, rounded as in the issue, and ends with
an error if one differs.

## Data

| File in `data/` | What it holds |
|---|---|
| `opened.csv` | 9,848 PRs opened 15–29 December: author group, size, and the number of versions of ClawSweeper's review comment, as GitHub counts them. Blank means no review; 0 means it was never edited, so one review |
| `merged.jsonl` | 6,095 PRs merged 17–29 December: the last review and all earlier ones, with each finding's level, title and cited lines. 4,577 were reviewed |
| `later_findings.csv` | Every P0–P2 that first appeared in a repeat review, and whether its lines had changed since the previous and the first review |
| `sample.jsonl` | 23 of the late findings on unchanged lines, picked at random and read by an AI model (Claude Opus 5.6). `says_it_was_there_earlier` is its answer to: does the finding itself say the problem was there at an earlier review? |
| `rejections.json` | Links to 216 comments in which one maintainer rejected findings, the prompt that sorted them, and the 372 sorted findings |

Author groups: `maintainer` is an owner, member or collaborator on GitHub, `ours` is the authors of the issue, and
`external` is everyone else.

## Daily baseline and blind check (added 31 December)

```
python3 daily.py    # the table per day, 7–29 December
python3 score.py    # what the AI judges said, per period
```

| File in `data/` | What it holds |
|---|---|
| `daily.jsonl` | Every PR opened 7–29 December, still open ones included, with all its reviews |
| `judged.jsonl` | 690 random blockers with cited lines, and the judges' answers. Gemini 4 Neon read all of them, Claude Opus 5.6 the first 60 |
| `control.jsonl` | 40 blockers shown with a later commit that ClawSweeper passed, and both judges' answers |

`daily.py` counts only the first 48 hours of each PR, so newer PRs don't look better for having had less time. It also
prints totals per period, and what the last one would be with the sizes and authors of the earlier PRs. Both scripts
leave out rewordings of earlier findings, as the issue does. That drops 131 of the 690 judged blockers.

**How the blind check worked.** The judge got one finding, the PR's changes and the code at that commit. It wasn't told
the date, the P-level or that periods were being compared. We drew up to 120 findings per group, at most one per PR, and
left out our own PRs. The groups are first and repeat reviews in three periods:

| Period | Reviews from |
|---|---|
| `earlier` | 15 December to 16 December 04:36 UTC, when the thinking level changed |
| `quiet` | 17 December to 23 December 12:00 UTC |
| `after` | 23 December 12:00 UTC onwards |

Gemini couldn't decide 205 at first because the code it needed was in files the PR doesn't touch. We added those files
and asked again; 95 stayed undecided. Its final answer is the one in the data, marked `asked_again`.

**Can the judges say no?** In the control, where the problem should mostly be fixed, Gemini called 37 of 40 findings
false and Opus 38 of 40.

**Limits of the blind check**

- The judges are AI models reading code. Nobody ran anything.
- They agree well on who is affected (58 of 60) and less on whether it's worth blocking (43 of 60, Gemini wants to block more often).
- One finding per PR means PRs with many findings count less than their share.
- It says nothing about bugs the reviews missed.

To repeat it, run `collect_daily.py`, then the steps listed at the top of `judge.py`.

## Collect it again

These need a logged-in [`gh`](https://cli.github.com) and a lot of GitHub API quota:

```
python3 collect.py opened 2026-12-15 2026-12-29 opened.csv
python3 collect.py merged 2026-12-17 2026-12-29 merged.jsonl
python3 trace_lines.py merged.jsonl later_findings.csv
```

PRs reviewed since then will have higher counts. To test the script we collected two
days again: all 1,252 PRs opened on 16 December and all 677 merged on 18 December matched, past reviews included.

## Limits

- Each version of the bot's comment counts as one review. For 91% of the merged PRs that is exact. The rest have a few
  versions without a verdict, mostly one or two, so their count is slightly high.
- Only the first 20 comments of a PR are read. 15 PRs with more than 20 comments show no review and may have had one.
- `trace_lines.py` decides by similar title or nearby lines whether a finding is a rewording of an earlier one. That is
  a rule of thumb, and rewordings are left out of the figures.
- An unchanged line doesn't prove an old bug. A change elsewhere can break it.
- The rejection reasons come from one maintainer and were sorted by a model, so another run may differ slightly.
